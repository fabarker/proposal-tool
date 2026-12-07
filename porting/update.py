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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "fa4033fa0146bfad32bea7b2deba86bc0ab637326c4fed6649dab150eff431b7", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "e58bb8412e41ebdd52dbda8a20b8db564576175e3ba784410b1569bc6813e922", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "348624f9746abc9fb292579b4e826c3529475a325ea9fca5def2c6a13a58421b", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "bb8695e77f3473f144ed41a89f7fd062b55e870af8d5289a49cd6f684d7e6063", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "68d618dfbe007db3eb62f94a8319757e77ccfe8f3f5ef7744d354fd728b31d2c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "3e65a81a3b4bb9f3ffd35d92c656f8545086ba0ec0c317bba5bca4033a668f19", "package/proposalRegister.py": "139f98b8d3d5970229411a984661601048a29fc7167a133b686fdd42f76a660a", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "4f4898d43c6546e8f0f35c8228ec620b030d1410ef60efec645f1ce7aeb0c350", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "93b16aca3e51a30bef5d09fc12bc468f56bcd2997f326aaad6eb771b7403b9f7", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "7f3b4f83f618870769d476ec36bcbfd686b6baaff50a816bcf3354b1c28ac564", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "dec5637d69e4321f09a826488ef76f9dc20bf00c4e89d8bc18374edb59881ae0", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "dd83681430fc1627fc1ab5d96481831b07932ee6a98bc3c471ff8439bc5fd6ad", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "6a6615ca26b649384c4669119c7a197b63ba5cf61c2df1191e8a66e6221650bf", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "1261469b62e52bb34eb7778214b2eb7d4e5a7d4328c4c468113fbfae98d57b10", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "748c100673499cec9fac4595b0e0c5cbe6a920cb0e7e65e9baaf5846c50da7b5"}''')
TARGET = json.loads(r'''{"package/customSleeves.py": "7d79da581768ced7672ebf593c8bca36e64e32103e27c67c66b6e65cb0742bd4", "package/workbook.py": "c4073446e4704123ea95891b93a869a26aef03ae7b6d41b4f1d07eacc2e3ee95", "page/static/js/implementation.js": "3d4d4aad8b12c5a66964cf7af0df3ed3cb59e59e6f3f72bfde5e96a2721c9c44"}''')
WRITE = json.loads(r'''["package/customSleeves.py", "package/workbook.py", "page/static/js/implementation.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "5d131c04db11601f", "changed": true, "target": "41be27398163b9ff"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('110')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"custom sleeves hold the share class searched for by its ISIN"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
