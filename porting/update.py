#!/usr/bin/env python3
"""Update the Proposal Tool on this machine, and undo it if need be.

    python update.py           look: what it would change; changes nothing
    python update.py go        change it
    python update.py undo      put back what the last 'go' changed

It carries the files that changed and nothing else. Before it changes
anything it checks that every file it will replace is exactly what it was
built to replace, and stops - naming the file - if one was edited here. It
backs up what it replaces, and the databases, into a folder beside this file,
then writes the code, upgrades the databases if the new code needs it, and
checks that the package imports and the router carries every endpoint.

It writes nothing into the project but the code itself: no record of the
update, no comment, no marker. The bake's manifest keeps the name of each
file the bake was made from, but not the folder. Its backups and its report
stay beside this file.

Python 3.8 or later, standard library only.
"""
import argparse
import ast
import base64
import datetime
import glob
import hashlib
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import textwrap
import xml.etree.ElementTree as ET
import zipfile

DEFAULT_SRC = r'H:\cyrus-repo\isg-cyrus-pmg\src'
HERE = os.path.dirname(os.path.abspath(__file__))
BACKUPS = os.path.join(HERE, 'backups')
AREAS = {'package': os.path.join('cyrus_pmg', 'pmgService', 'scenario'),
         'page': os.path.join('cyrus_pmg', 'dashboard', 'proposalTool')}
ROUTER = os.path.join('cyrus_pmg', 'pmgService', 'dashboardRouter.py')
SERVICE_PORT = 8002
FACES = ['GS Sans', 'GS Sans Condensed', 'GS Sans Light']
#: modules the new block may import from when the router lacks a name
IMPORTABLE = ('cyrus_pmg.pmgService.scenario', 'fastapi')

_report = []


def say(text=''):
    print(text)
    _report.append(text)


def _saveReport():
    path = os.path.join(HERE, 'update-report.txt')
    try:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(_report) + '\n')
        print('(saved to {})'.format(path))
    except OSError as exc:
        print('(could not save the report: {})'.format(exc))


# ------------------------------------------------------------------ files ---

def _norm(data):
    return data.replace(b'\r\n', b'\n')


def _hash(data):
    return hashlib.sha256(_norm(data)).hexdigest()


def _read(path):
    with open(path, 'rb') as fh:
        return fh.read()


def _hostPath(src, key):
    area, rel = key.split('/', 1)
    return os.path.join(src, AREAS[area], *rel.split('/'))


def _bakeNeutral(key, data):
    """bake.py as the repository has it: this machine keeps the bake one
    folder higher, a one-line difference that is its own and is kept."""
    if key == 'package/bake.py' and BAKE['to'].encode() in data:
        return data.replace(BAKE['to'].encode(), BAKE['from'].encode(), 1), True
    return data, False


# ----------------------------------------------------------------- router ---

def _readText(path):
    raw = _read(path)
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = (raw[3:] if bom else raw).decode('utf-8')
    parts = text.split('\n')
    return ([p[:-1] if p.endswith('\r') else p for p in parts],
            ['\r' if p.endswith('\r') else '' for p in parts], bom)


def _writeText(path, lines, ends, bom):
    data = '\n'.join(l + e for l, e in zip(lines, ends)).encode('utf-8')
    with open(path, 'wb') as fh:
        fh.write((b'\xef\xbb\xbf' if bom else b'') + data)


def _whole(lines):
    return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()[:16]


def _blockRange(lines):
    starts = [i for i, l in enumerate(lines) if l.startswith('_XLSX = ')]
    exports = [i for i, l in enumerate(lines) if l.startswith('def exportScenario')]
    if len(starts) != 1 or len(exports) != 1 or exports[0] < starts[0]:
        return None
    end = exports[0] + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][:1] in (' ', '\t')):
        end += 1
    while end > exports[0] and not lines[end - 1].strip():
        end -= 1
    return starts[0], end


def _dropped(lines, ends):
    """The router without the lines this update takes out, and how many."""
    keep, keepEnds, gone = [], [], 0
    for line, end in zip(lines, ends):
        if line in ROUTER_DROP:
            gone += 1
            if line in ROUTER_DROP_AFTER_BLANK and keep and not keep[-1].strip():
                keep.pop()
                keepEnds.pop()
                gone += 1
            continue
        keep.append(line)
        keepEnds.append(end)
    return keep, keepEnds, gone


def _bindings(tree, skip):
    out = {}

    def imports(node):
        if isinstance(node, ast.Import):
            for a in node.names:
                out[a.asname or a.name.split('.')[0]] = ('import', a.name, a.asname)
        elif isinstance(node, ast.ImportFrom):
            module = '.' * node.level + (node.module or '')
            for a in node.names:
                out[a.asname or a.name] = ('from', module, a.name, a.asname)

    for node in tree.body:
        if skip[0] <= node.lineno <= skip[1]:
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out[node.name] = ('defined',)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        out[n.id] = ('defined',)
        else:
            for sub in ast.walk(node):
                imports(sub)
    return out


def _importLines(specs):
    lines = ['import ' + s[1] + (' as ' + s[2] if s[2] else '')
             for s in sorted({s for s in specs if s[0] == 'import'})]
    modules = {}
    for s in specs:
        if s[0] == 'from':
            modules.setdefault(s[1], set()).add(s[2] + (' as ' + s[3] if s[3] else ''))
    for module in sorted(modules):
        names = ', '.join(sorted(modules[module]))
        line = 'from {} import {}'.format(module, names)
        if len(line) > 99:
            head = 'from {} import ('.format(module)
            line = '\n'.join(textwrap.wrap(head + names + ')', 99, subsequent_indent=' ' * len(head),
                                           break_on_hyphens=False))
        lines += line.split('\n')
    return lines


def routerPlan(path, newBlock):
    """What the router needs, or why it cannot be done."""
    try:
        lines, ends, bom = _readText(path)
    except (OSError, UnicodeDecodeError) as exc:
        return {'problem': 'cannot read the router: {}'.format(exc)}
    lines, ends, gone = _dropped(lines, ends)
    found = _blockRange(lines)
    if found is None:
        return {'problem': 'the router has no endpoint block: no single line starts "_XLSX = " '
                           'followed by "def exportScenario"'}
    start, end = found
    current = _whole(lines[start:end])
    if newBlock is None:
        state = 'unchanged'
    elif current == ROUTER_BLOCK['target']:
        state = 'current'
    elif current == ROUTER_BLOCK['base']:
        state = 'replace'
    else:
        return {'problem': 'the endpoint block (lines {}-{}) was edited here, so it is left '
                           'alone'.format(start + 1, end)}
    block = newBlock if state == 'replace' else lines[start:end]
    try:
        tree = ast.parse('\n'.join(lines))
        used = {n.id for n in ast.walk(ast.parse('\n'.join(block))) if isinstance(n, ast.Name)}
    except SyntaxError as exc:
        return {'problem': 'the router does not parse: {}'.format(exc)}
    have = _bindings(tree, (start + 1, end))
    missing, refused = [], []
    for name in sorted(used & set(NEEDS)):
        if name in have:
            continue
        spec = tuple(NEEDS[name])
        if spec[0] == 'import' or spec[1].startswith(IMPORTABLE):
            missing.append(spec)
        else:
            refused.append('{} (from {})'.format(name, spec[1]))
    if refused:
        return {'problem': 'the new block needs names the router lacks and this update must not '
                           'add: ' + ', '.join(refused)}
    after = max([n.end_lineno for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
                 and n.lineno - 1 < start] or [start])
    work = state == 'replace' or missing or gone
    return {'state': state, 'lines': lines, 'ends': ends, 'bom': bom, 'range': found,
            'block': block, 'imports': _importLines(missing) if missing else [], 'at': after,
            'dropped': gone, 'work': bool(work)}


def applyRouter(path, plan):
    lines, ends = list(plan['lines']), list(plan['ends'])
    eol = '\r' if ends.count('\r') * 2 > len(ends) else ''
    start, end = plan['range']
    if plan['state'] == 'replace':
        lines[start:end] = plan['block']
        ends[start:end] = [eol] * len(plan['block'])
    if plan['imports']:
        lines[plan['at']:plan['at']] = plan['imports']
        ends[plan['at']:plan['at']] = [eol] * len(plan['imports'])
    compile('\n'.join(lines), path, 'exec')
    _writeText(path, lines, ends, plan['bom'])


# ------------------------------------------------------------------- bake ---

def _isFolder(value):
    return value.startswith(('/', '\\')) or (len(value) > 2 and value[1] == ':'
                                               and value[2] in '/\\')


def _fileName(value):
    return value.replace('\\', '/').rsplit('/', 1)[-1]


def _named(data, fix=False):
    """Every `path` in the manifest that names a folder; with *fix*, cut to its file name."""
    found = []
    if isinstance(data, dict):
        for key, value in data.items():
            if key == 'path' and isinstance(value, str) and _isFolder(value):
                found.append(value)
                if fix:
                    data[key] = _fileName(value)
            else:
                found += _named(value, fix)
    elif isinstance(data, list):
        for value in data:
            found += _named(value, fix)
    return found


def bakeDirs(src):
    """Every folder the service may read the bake from: the setting, then the
    default the host's bake.py names."""
    dirs = [os.getenv('SCENARIO_BAKED_DIR', '')] + sorted(_runConfigs(src).get('SCENARIO_BAKED_DIR', ()))
    package = os.path.join(src, AREAS['package'])
    try:
        line = BAKE['to'] if BAKE['to'].encode() in _read(os.path.join(package, 'bake.py')) else BAKE['from']
    except OSError:
        line = BAKE['from']
    dirs.append(os.path.join(package, *(['..'] * line.count("'..'") + ['var', 'baked'])))
    out = []
    for d in dirs:
        if d and os.path.abspath(d) not in out:
            out.append(os.path.abspath(d))
    return out


def manifestPlan(path):
    """The bake's manifest as the update leaves it: the folders a file was
    read from where the bake was made, cut to the file's name."""
    raw = _read(path)
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = (raw[3:] if bom else raw).decode('utf-8')
    data = json.loads(text)
    found = _named(data, fix=True)
    if not found:
        return None
    new = text
    for value in set(found):
        new = new.replace(json.dumps(value), json.dumps(_fileName(value)))
    if json.loads(new) != data:                  # written some other way: written as the bake writes
        new = json.dumps(data, separators=(',', ':'))
    return {'path': path, 'count': len(found),
            'data': (b'\xef\xbb\xbf' if bom else b'') + new.encode('utf-8')}


def applyManifest(item):
    tmp = item['path'] + '.tmp'
    try:
        with open(tmp, 'wb') as fh:
            fh.write(item['data'])
        os.replace(tmp, item['path'])
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ------------------------------------------------------- service settings ---

def _runConfigs(src):
    """{variable: value} from PyCharm's Python run configurations for this
    project: where the service's settings come from on this machine."""
    found, here = [], src
    for _ in range(3):
        found += [(here, p) for p in [os.path.join(here, '.idea', 'workspace.xml')]
                  + sorted(glob.glob(os.path.join(here, '.idea', 'runConfigurations', '*.xml')))
                  + sorted(glob.glob(os.path.join(here, '.run', '*.xml'))) if os.path.isfile(p)]
        here = os.path.dirname(here)
    values = {}
    for project, path in found:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            continue
        for conf in root.iter('configuration'):
            if conf.get('type') != 'PythonConfigurationType' or conf.get('default') == 'true':
                continue
            node = conf.find("option[@name='WORKING_DIRECTORY']")
            workdir = os.path.normpath((node.get('value', '') if node is not None else '')
                                       .replace('$PROJECT_DIR$', project) or project)
            envs = conf.find('envs')
            for env in (envs.findall('env') if envs is not None else []):
                name, value = env.get('name', ''), env.get('value', '').replace('$PROJECT_DIR$', project)
                if name.startswith('SCENARIO_') and value:
                    if name.endswith(('_DB', '_DIR', '_SOURCE', '_SEED')):
                        value = os.path.normpath(os.path.join(workdir, value))
                    values.setdefault(name, set()).add(value)
    return values


def dbPaths(src):
    configs = _runConfigs(src)
    out, problems = [], []
    for title, var, default, table in (
            ('the sleeve library', 'SCENARIO_SLEEVES_DB', 'sleeves.db', 'sleeves'),
            ('the register', 'SCENARIO_REGISTER_DB', 'proposals.db', 'proposals')):
        chosen = configs.get(var, set())
        if os.getenv(var):
            path = os.getenv(var)
        elif len(chosen) > 1:
            problems.append('the run configurations name different files for {}'.format(var))
            continue
        elif chosen:
            path = next(iter(chosen))
        else:
            path = os.path.join(src, 'var', default)
        out.append((title, var, os.path.abspath(path), table))
    return out, problems


#: the files the service reads its first catalogue and fee card from, which
#: the upgrade must read too, or it loads the packaged stand-ins instead
SOURCES = (('the product file', 'SCENARIO_PRODUCTS_SOURCE'),
           ('the fee card file', 'SCENARIO_FEES_SOURCE'))


def sourcePaths(src):
    """{variable: path} for each file the service is set to read, as the
    upgrade must see it - this shell's setting first, else the run
    configurations' - and what is wrong with them."""
    configs = _runConfigs(src)
    out, problems = {}, []
    for title, var in SOURCES:
        chosen = configs.get(var, set())
        if os.getenv(var):
            path = os.getenv(var)
        elif len(chosen) > 1:
            problems.append('the run configurations name different files for {}'.format(var))
            continue
        elif chosen:
            path = next(iter(chosen))
        else:
            continue
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            problems.append('{} names {} for {}, and there is no such file'.format(var, path, title))
            continue
        out[var] = path
    return out, problems


def dbState(path, table):
    if not os.path.isfile(path):
        return None
    conn = sqlite3.connect('file:{}?mode=ro'.format(path.replace('\\', '/')), uri=True)
    try:
        version = conn.execute("SELECT value FROM meta WHERE key = 'schemaVersion'").fetchone()
        rows = conn.execute('SELECT COUNT(*) FROM "{}"'.format(table)).fetchone()[0]
        return {'version': version[0] if version else '?', 'rows': rows}
    except sqlite3.Error as exc:
        return {'error': str(exc)}
    finally:
        conn.close()


def _notesToReword(path):
    conn = sqlite3.connect('file:{}?mode=ro'.format(path.replace('\\', '/')), uri=True)
    try:
        return conn.execute('SELECT COUNT(*) FROM policyHistory WHERE note IN ({})'.format(
            ', '.join('?' * len(NOTES))), [old for old, _ in NOTES]).fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def _rewordNotes(path):
    conn = sqlite3.connect(path)
    try:
        done = sum(conn.execute('UPDATE policyHistory SET note = ? WHERE note = ?', (new, old)).rowcount
                   for old, new in NOTES)
        conn.commit()
        return done
    finally:
        conn.close()


def _serviceRunning():
    try:
        with socket.create_connection(('127.0.0.1', SERVICE_PORT), timeout=1):
            return True
    except OSError:
        return False


def _python(src, code, env=None, timeout=300):
    full = dict(os.environ)
    full['PYTHONPATH'] = src + (os.pathsep + full['PYTHONPATH'] if full.get('PYTHONPATH') else '')
    full.update(env or {})
    try:
        out = subprocess.run([sys.executable, '-c', code], cwd=src, env=full, capture_output=True,
                             text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, 'did not finish in {} seconds'.format(timeout)
    if out.returncode != 0:
        tail = [l for l in out.stderr.strip().splitlines() if l.strip()][-3:]
        return False, ' | '.join(tail) or 'exit code {}'.format(out.returncode)
    lines = [l for l in out.stdout.strip().splitlines() if l.strip()]
    return True, lines[-1] if lines else ''


_MODULES = '''
import importlib, pkgutil
import cyrus_pmg.pmgService.scenario as p
bad = []
for m in pkgutil.iter_modules(p.__path__):
    try:
        importlib.import_module('cyrus_pmg.pmgService.scenario.' + m.name)
    except Exception as exc:
        bad.append('{}: {}: {}'.format(m.name, type(exc).__name__, exc))
print('; '.join(bad) or 'OK')
'''
_FONTS = 'import cyrus_pmg.pmgService.scenario.houseFonts as h; print(sorted(h.FACES))'
_ROUTES = ("from cyrus_pmg.pmgService.dashboardRouter import router; "
           "print(len([r for r in router.routes if getattr(r, 'path', '').startswith('/scenario')]))")
_UPGRADE = '''
import json
from cyrus_pmg.pmgService.scenario import accountRequests, fees, products, proposalRegister, sleeveRepo
c = sleeveRepo.connection()
c.close()
proposalRegister.describe()
accountRequests.describe()
out = {}
try:
    d = products.describeSource()
    out.update(products=d['products'], productsFrom=d['seededFrom'])
except Exception as exc:
    out['productsProblem'] = str(exc)
try:
    f = fees.deliveryInfo()
    out.update(feeCard=f['version'], feeCardFrom=f['source'])
except Exception as exc:
    out['feeCardProblem'] = str(exc)
print(json.dumps(out))
'''


# ------------------------------------------------------------------ survey ---

def survey(src):
    problems, warnings = [], []
    plan = {'src': src}
    say('Proposal Tool update: {} file(s) to write, {} to delete{}'.format(
        len(WRITE), len(DELETE), ', the endpoint block' if ROUTER_BLOCK['changed'] else ''))
    say('Project: {}'.format(src))
    for area, rel in AREAS.items():
        if not os.path.isdir(os.path.join(src, rel)):
            problems.append('no {} folder at {}'.format(area, os.path.join(src, rel)))
    if problems:
        return plan, problems, warnings

    files, current, bakeKept = [], 0, False
    for key in sorted(set(BASE) | set(WRITE) | set(DELETE)):
        path = _hostPath(src, key)
        if key.rsplit('/', 1)[-1] in HOST_OWNED:
            continue
        here = os.path.isfile(path)
        data, kept = _bakeNeutral(key, _read(path)) if here else (None, False)
        bakeKept = bakeKept or kept
        now = _hash(data) if here else None
        if key in WRITE:
            if now == TARGET[key]:
                current += 1
            elif key not in BASE and not here:
                files.append(('new', key))
            elif now == BASE.get(key):
                files.append(('write', key))
            else:
                problems.append('{} was edited here - the update would overwrite it'.format(key))
        elif key in DELETE:
            if not here:
                current += 1
            elif now == BASE[key]:
                files.append(('delete', key))
            else:
                problems.append('{} was edited here - the update would delete it'.format(key))
        elif here and now != BASE[key]:
            warnings.append('{} was edited here; this update leaves it as it is'.format(key))
    # a new file made from another needs that one here, exactly as built from
    for action, key in files:
        fromKey = _madeFrom(key) if action == 'new' else None
        if fromKey is None:
            continue
        basePath = _hostPath(src, fromKey)
        if not os.path.isfile(basePath) or _hash(_bakeNeutral(fromKey, _read(basePath))[0]) != BASE.get(fromKey):
            problems.append('{} is made from {}, which is missing or was edited here'.format(key, fromKey))
    plan['files'], plan['bakeKept'] = files, bakeKept
    say('')
    say('== Files: {} to write, {} new, {} to delete, {} already current'.format(
        sum(1 for a, _ in files if a == 'write'), sum(1 for a, _ in files if a == 'new'),
        sum(1 for a, _ in files if a == 'delete'), current))
    for action, key in files:
        say('   {}: {}'.format(action, key))

    router = routerPlan(os.path.join(src, ROUTER),
                        _payload('router/block.txt').decode('utf-8').split('\n')
                        if ROUTER_BLOCK['changed'] else None)
    plan['router'] = router
    say('')
    if 'problem' in router:
        problems.append('router: ' + router['problem'])
        say('== The router: ' + router['problem'])
    else:
        say('== The router: {}'.format({'replace': 'the endpoint block is replaced',
                                        'current': 'the endpoint block is already current',
                                        'unchanged': 'the endpoint block is unchanged'}[router['state']]))
        for line in router['imports']:
            say('   import added: ' + line)
        if router['dropped']:
            say('   {} line(s) taken out that are not part of the code'.format(router['dropped']))

    plan['manifests'] = []
    say('')
    say('== The bake')
    for folder in bakeDirs(src):
        path = os.path.join(folder, 'manifest.json')
        if not os.path.isfile(path):
            continue
        try:
            item = manifestPlan(path)
        except (OSError, ValueError) as exc:
            problems.append('the bake\'s manifest cannot be read: {} ({})'.format(path, exc))
            continue
        if item:
            plan['manifests'].append(item)
            say('   {}: {} folder name(s) cut to the file name'.format(path, item['count']))
        else:
            say('   {}: names no folder'.format(path))

    dbs, dbProblems = dbPaths(src)
    problems += dbProblems
    plan['sources'], sourceProblems = sourcePaths(src)
    problems += sourceProblems
    plan['dbs'] = [(t, v, p, table, dbState(p, table)) for t, v, p, table in dbs]
    say('')
    say('== The databases')
    for title, var, path, table, state in plan['dbs']:
        if state is None:
            say('   {}: not found at {} - not touched'.format(title, path))
        elif 'error' in state:
            problems.append('{} cannot be read: {}'.format(title, state['error']))
        else:
            say('   {}: schema {}, {} {} ({})'.format(title, state['version'], state['rows'], table, path))

    for title, var in SOURCES:
        if var in plan['sources']:
            say('   {}: {} ({})'.format(title, plan['sources'][var], var))

    plan['reword'] = 0
    for title, var, path, table, state in plan['dbs']:
        if table == 'sleeves' and state and 'error' not in state and NOTES:
            plan['reword'] = _notesToReword(path)
    if plan['reword']:
        say('   {} history note(s) to reword'.format(plan['reword']))

    plan['code'] = any(k.startswith('package/') for _, k in files) or router.get('work', False)
    running = _serviceRunning()
    if plan['code'] and running:
        problems.append('the service answers on port {}: stop isgPMGService first'.format(SERVICE_PORT))
    say('')
    say('== The service on port {}: {}'.format(SERVICE_PORT, 'running' if running else 'stopped'))
    for w in warnings:
        say('   note: ' + w)
    return plan, problems, warnings


# --------------------------------------------------------------------- go ---

def _payload(name):
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(''.join(PAYLOAD.split())))) as zf:
        return zf.read(name)


def _patches():
    global _PATCHES
    if _PATCHES is None:
        _PATCHES = json.loads(_payload('patches.json').decode('utf-8'))
    return _PATCHES


_PATCHES = None


def _madeFrom(key):
    """The file a new one is made from, where it is not sent whole: the one
    it was split from, which this machine has (None otherwise)."""
    entry = _patches().get(key)
    return entry['from'] if isinstance(entry, dict) else None


def _newContent(src, path, key):
    """The file as the update writes it: whole from the payload, or this
    machine's copy - checked to be the base - with the changed lines put in,
    in the line ends it already had. A new file split from one this machine
    has is made from that file's lines, the same way."""
    entry = _patches().get(key)
    if entry is None:
        data = _payload(key)
    else:
        fromKey, ops = (entry['from'], entry['ops']) if isinstance(entry, dict) else (key, entry)
        old, _ = _bakeNeutral(fromKey, _read(path if fromKey == key else _hostPath(src, fromKey)))
        if fromKey != key and _hash(old) != BASE.get(fromKey):
            raise RuntimeError('{} is made from {}, which is not as this update expects - nothing '
                               'of it was written'.format(key, fromKey))
        crlf = old.count(b'\r\n') * 2 > old.count(b'\n')
        lines = _norm(old).decode('utf-8').split('\n')
        for i1, i2, new in sorted(ops, key=lambda op: op[0], reverse=True):
            lines[i1:i2] = new
        data = '\n'.join(lines).encode('utf-8')
        if crlf:
            data = data.replace(b'\n', b'\r\n')
    if _hash(data) != TARGET[key]:
        raise RuntimeError('{} did not come out as built - nothing of it was written'.format(key))
    return data


def go(plan):
    src = plan['src']
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = os.path.join(BACKUPS, stamp)
    os.makedirs(dest)
    saved = []
    for action, key in plan['files']:
        path = _hostPath(src, key)
        if os.path.isfile(path):
            os.makedirs(os.path.join(dest, os.path.dirname(key)), exist_ok=True)
            shutil.copyfile(path, os.path.join(dest, *key.split('/')))
        saved.append({'key': key, 'existed': os.path.isfile(path)})
    router = plan['router']
    if router['work']:
        shutil.copyfile(os.path.join(src, ROUTER), os.path.join(dest, 'dashboardRouter.py'))
    manifests = []
    for n, item in enumerate(plan['manifests']):
        to = os.path.join(dest, 'manifest-{}.json'.format(n))
        shutil.copyfile(item['path'], to)
        manifests.append([item['path'], to])
    dbs = []
    for title, var, path, table, state in (plan['dbs'] if plan['code'] or plan['reword'] else []):
        if state is None:
            continue
        copies = []
        for suffix in ('', '-wal', '-shm'):
            if os.path.isfile(path + suffix):
                to = os.path.join(dest, table + '.db' + suffix)
                shutil.copyfile(path + suffix, to)
                if _hash(_read(to)) != _hash(_read(path + suffix)):
                    raise RuntimeError('the copy of {} does not match it'.format(path + suffix))
                copies.append([path + suffix, to])
        dbs.append({'title': title, 'path': path, 'copies': copies})
    with open(os.path.join(dest, 'backup.json'), 'w', encoding='utf-8') as fh:
        json.dump({'src': src, 'files': saved, 'router': router['work'], 'manifests': manifests,
                   'dbs': dbs, 'complete': True}, fh, indent=2)
    say('')
    say('== Backed up to {}'.format(dest))

    step = 'the files'
    try:
        # every file's new content first, from the files as they stand, so a
        # file made from one this update deletes is made before that one goes
        made = {key: _newContent(src, _hostPath(src, key), key)
                for action, key in plan['files'] if action != 'delete'}
        for action, key in plan['files']:
            path = _hostPath(src, key)
            if action == 'delete':
                os.remove(path)
                continue
            data = made[key]
            if key == 'package/bake.py' and plan['bakeKept']:
                data = data.replace(BAKE['from'].encode(), BAKE['to'].encode(), 1)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as fh:
                fh.write(data)
        say('== Files: done')
        step = 'the router'
        if router['work']:
            applyRouter(os.path.join(src, ROUTER), router)
            say('== The router: done')
        step = 'the bake\'s manifest'
        for item in plan['manifests']:
            applyManifest(item)
        if plan['manifests']:
            say('== The bake\'s manifest: done')
        step = 'the databases'
        present = [d for d in plan['dbs'] if d[4] is not None]
        if plan['code'] and len(present) == len(plan['dbs']):
            env = {d[1]: d[2] for d in plan['dbs']}
            env.update(plan.get('sources') or {})
            ok, out = _python(src, _UPGRADE, env)
            if not ok:
                raise RuntimeError('opening them with the new code failed: ' + out)
            try:
                loaded = json.loads(out)
            except ValueError:
                raise RuntimeError('opening them with the new code said: ' + out)
            for key in ('productsProblem', 'feeCardProblem'):
                if loaded.get(key):
                    raise RuntimeError(loaded[key])
            say('== The product catalogue: {} products in the database (first loaded from {})'.format(
                loaded['products'], os.path.basename(loaded['productsFrom'] or '') or 'nothing'))
            say('== The fee card: {} in the database ({})'.format(
                loaded['feeCard'], loaded['feeCardFrom'] or 'edited since it was loaded'))
            for title, var, path, table, before in plan['dbs']:
                now = dbState(path, table)
                if now is None or 'error' in now or now['rows'] != before['rows']:
                    raise RuntimeError('{} changed its rows: {} before, {} after'.format(
                        title, before, now))
                say('== {}: schema {}{}, all {} {} kept'.format(
                    title, before['version'],
                    '' if now['version'] == before['version'] else ' -> ' + now['version'],
                    now['rows'], table))
        if plan['reword']:
            title, var, path, table, before = next(d for d in plan['dbs'] if d[3] == 'sleeves')
            done = _rewordNotes(path)
            now = dbState(path, table)
            if now is None or 'error' in now or now['rows'] != before['rows']:
                raise RuntimeError('{} changed its rows: {} before, {} after'.format(title, before, now))
            say('== {}: {} history note(s) reworded'.format(title, done))
    except Exception as exc:                          # noqa: BLE001 - reported with the way back
        say('')
        say('STOPPED at {}: {}'.format(step, exc))
        say('To put everything back:  python {} undo'.format(os.path.join(HERE, 'update.py')))
        return 1

    if plan['code']:
        ok, out = _python(src, _MODULES)
        say('== Every package module imports: ' + ('yes' if ok and out == 'OK' else 'NO - ' + out))
        ok, out = _python(src, _FONTS)
        say('== The deck\'s fonts: ' + ('yes' if ok and out == str(FACES) else 'NO - ' + out))
        ok, out = _python(src, _ROUTES, timeout=120)
        say('== The router\'s endpoints: ' + ('{} of {}'.format(out, ROUTES) if ok else
                                             'not checked here ({})'.format(out)))
    say('')
    say('Done. ' + ('Start isgPMGService, then press' if plan['code'] else 'Press')
        + ' Ctrl+F5 on the page.')
    return 0


# ------------------------------------------------------------------- undo ---

def undo():
    backups = sorted(d for d in (os.listdir(BACKUPS) if os.path.isdir(BACKUPS) else [])
                     if not d.endswith('-undone')
                     and os.path.isfile(os.path.join(BACKUPS, d, 'backup.json')))
    if not backups:
        say('No backup beside this file: nothing to put back.')
        return 1
    dest = os.path.join(BACKUPS, backups[-1])
    with open(os.path.join(dest, 'backup.json'), encoding='utf-8') as fh:
        record = json.load(fh)
    if _serviceRunning():
        say('The service answers on port {}: stop isgPMGService, then run this again.'.format(
            SERVICE_PORT))
        return 1
    src = record['src']
    for item in record['files']:
        path = _hostPath(src, item['key'])
        if item['existed']:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            shutil.copyfile(os.path.join(dest, *item['key'].split('/')), path)
        elif os.path.isfile(path):
            os.remove(path)
    if record['router']:
        shutil.copyfile(os.path.join(dest, 'dashboardRouter.py'), os.path.join(src, ROUTER))
    for live, saved in record.get('manifests', []):
        shutil.copyfile(saved, live)
    for db in record['dbs']:
        for suffix in ('-wal', '-shm'):
            if os.path.isfile(db['path'] + suffix):
                os.remove(db['path'] + suffix)
        for live, saved in db['copies']:
            shutil.copyfile(saved, live)
    shutil.move(dest, dest + '-undone')
    say('Put back as it was before the update ({} file(s){}{}{}).'.format(
        len(record['files']), ', the router' if record['router'] else '',
        ', the bake\'s manifest' if record.get('manifests') else '',
        ', the databases' if record['dbs'] else ''))
    say('Start isgPMGService, then press Ctrl+F5 on the page.')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('action', nargs='?', default='look', choices=('look', 'go', 'undo'))
    ap.add_argument('--src', default=DEFAULT_SRC, help="the folder holding cyrus_pmg")
    args = ap.parse_args(argv)
    try:
        say('This update: {} (id {})'.format(TITLE, UPDATE_ID))
        if args.action == 'undo':
            return undo()
        plan, problems, warnings = survey(os.path.abspath(args.src))
        say('')
        if problems:
            say('NOT DONE - nothing was changed:')
            for p in problems:
                say('  - ' + p)
            return 1
        if not (plan['files'] or plan['router']['work'] or plan['manifests'] or plan['reword']):
            say('Nothing to do: this machine already has this update ({}).'.format(UPDATE_ID))
            return 0
        if args.action == 'look':
            say('Ready. Nothing was changed. To update:  python {} go'.format(
                os.path.join(HERE, 'update.py')))
            return 0
        return go(plan)
    finally:
        _saveReport()


#: every file of the package and the page this update was built against, by
#: content (line ends aside), and every file it writes, as it writes it
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "e58bb8412e41ebdd52dbda8a20b8db564576175e3ba784410b1569bc6813e922", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "348624f9746abc9fb292579b4e826c3529475a325ea9fca5def2c6a13a58421b", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "bb8695e77f3473f144ed41a89f7fd062b55e870af8d5289a49cd6f684d7e6063", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "68d618dfbe007db3eb62f94a8319757e77ccfe8f3f5ef7744d354fd728b31d2c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "3e65a81a3b4bb9f3ffd35d92c656f8545086ba0ec0c317bba5bca4033a668f19", "package/proposalRegister.py": "139f98b8d3d5970229411a984661601048a29fc7167a133b686fdd42f76a660a", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "4f4898d43c6546e8f0f35c8228ec620b030d1410ef60efec645f1ce7aeb0c350", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "b9bdb15c7b7f090576691d3ec7a67e159914996b84211f3d5e17e8ba1840c0ad", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "dec5637d69e4321f09a826488ef76f9dc20bf00c4e89d8bc18374edb59881ae0", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "dd83681430fc1627fc1ab5d96481831b07932ee6a98bc3c471ff8439bc5fd6ad", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "6a6615ca26b649384c4669119c7a197b63ba5cf61c2df1191e8a66e6221650bf", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "bed0ad7422d90f7c52b6fb1da3c0cb348ca2cc805a01e86acfec44917a7a0ca1", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "8d54b61500a502657ee165f937e7cb5a8c335cb919904c81d4cad324cdad6ac0"}''')
TARGET = json.loads(r'''{"package/seedFiles.py": "93b16aca3e51a30bef5d09fc12bc468f56bcd2997f326aaad6eb771b7403b9f7", "package/sleeveRepo.py": "7f3b4f83f618870769d476ec36bcbfd686b6baaff50a816bcf3354b1c28ac564", "page/static/js/repository.js": "748c100673499cec9fac4595b0e0c5cbe6a920cb0e7e65e9baaf5846c50da7b5"}''')
WRITE = json.loads(r'''["package/seedFiles.py", "package/sleeveRepo.py", "page/static/js/repository.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "2cc06eb868f20708", "changed": true, "target": "b5886147ff1e97fb"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('110')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"a button that writes the seed files a new install starts from"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
UEsFBgAAAAADAAMAugAAANyAAAAAAA==
"""

if __name__ == '__main__':
    sys.exit(main())
