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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "7d79da581768ced7672ebf593c8bca36e64e32103e27c67c66b6e65cb0742bd4", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "e58bb8412e41ebdd52dbda8a20b8db564576175e3ba784410b1569bc6813e922", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "348624f9746abc9fb292579b4e826c3529475a325ea9fca5def2c6a13a58421b", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "bb8695e77f3473f144ed41a89f7fd062b55e870af8d5289a49cd6f684d7e6063", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "68d618dfbe007db3eb62f94a8319757e77ccfe8f3f5ef7744d354fd728b31d2c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "3e65a81a3b4bb9f3ffd35d92c656f8545086ba0ec0c317bba5bca4033a668f19", "package/proposalRegister.py": "139f98b8d3d5970229411a984661601048a29fc7167a133b686fdd42f76a660a", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "4f4898d43c6546e8f0f35c8228ec620b030d1410ef60efec645f1ce7aeb0c350", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "93b16aca3e51a30bef5d09fc12bc468f56bcd2997f326aaad6eb771b7403b9f7", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "7f3b4f83f618870769d476ec36bcbfd686b6baaff50a816bcf3354b1c28ac564", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "c4073446e4704123ea95891b93a869a26aef03ae7b6d41b4f1d07eacc2e3ee95", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "dd83681430fc1627fc1ab5d96481831b07932ee6a98bc3c471ff8439bc5fd6ad", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "6a6615ca26b649384c4669119c7a197b63ba5cf61c2df1191e8a66e6221650bf", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "3d4d4aad8b12c5a66964cf7af0df3ed3cb59e59e6f3f72bfde5e96a2721c9c44", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "748c100673499cec9fac4595b0e0c5cbe6a920cb0e7e65e9baaf5846c50da7b5"}''')
TARGET = json.loads(r'''{"package/products.py": "3692b388b35a694296b313e13a4c9ff498eb3cbe4849c75b118647b2e77696b7", "page/static/js/implementation.js": "05f95f94e3d8d437573c014a8cdab7de62c41f0168705aee396b791f8bd584ef"}''')
WRITE = json.loads(r'''["package/products.py", "page/static/js/implementation.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "41be27398163b9ff", "changed": true, "target": "27159fe590df2b00"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('110')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"Public Equity SMAs hold their mandate by three steps, or say there is none"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
dFBLBQYAAAAAAgACAHgAAADjegAAAAA=
"""

if __name__ == '__main__':
    sys.exit(main())
