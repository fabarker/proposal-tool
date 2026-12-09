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
         'page': os.path.join('cyrus_pmg', 'dashboard', 'proposalTool'),
         'models': os.path.join('cyrus_pmg', 'dataModel', 'sqlAlchemyModel'),
         'db': os.path.join('cyrus_pmg', 'dataModel', 'db')}
#: the files that are code: a change to one needs the service restarted
CODE = ('package/', 'models/')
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


#: the tables asked about here, and the names they take once the service
#: has started on the code that names them so; a file has one or the other
_NAMED_SINCE = {'sleeves': 'PMGPTSleeve', 'proposals': 'PMGPTProposal', 'policyHistory': 'PMGPTPolicyHistory',
                'meta': ('PMGPTRepositoryMeta', 'PMGPTRegisterMeta')}


def _table(conn, name):
    """The table *name* as this file has it: under that name, or the one
    it has taken since."""
    held = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if name in held:
        return name
    since = _NAMED_SINCE.get(name, ())
    return next((n for n in ((since,) if isinstance(since, str) else since) if n in held), name)


def dbState(path, table):
    if not os.path.isfile(path):
        return None
    conn = sqlite3.connect('file:{}?mode=ro'.format(path.replace('\\', '/')), uri=True)
    try:
        version = conn.execute('SELECT value FROM "{}" WHERE key = \'schemaVersion\''.format(
            _table(conn, 'meta'))).fetchone()
        rows = conn.execute('SELECT COUNT(*) FROM "{}"'.format(_table(conn, table))).fetchone()[0]
        return {'version': version[0] if version else '?', 'rows': rows}
    except sqlite3.Error as exc:
        return {'error': str(exc)}
    finally:
        conn.close()


def _notesToReword(path):
    conn = sqlite3.connect('file:{}?mode=ro'.format(path.replace('\\', '/')), uri=True)
    try:
        return conn.execute('SELECT COUNT(*) FROM "{}" WHERE note IN ({})'.format(
            _table(conn, 'policyHistory'), ', '.join('?' * len(NOTES))), [old for old, _ in NOTES]).fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def _rewordNotes(path):
    conn = sqlite3.connect(path)
    try:
        table = _table(conn, 'policyHistory')
        done = sum(conn.execute('UPDATE "{}" SET note = ? WHERE note = ?'.format(table), (new, old)).rowcount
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
sleeveRepo.describe()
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

    plan['code'] = any(k.startswith(CODE) for _, k in files) or router.get('work', False)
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
BASE = json.loads(r'''{"db/createProposalToolTables.py": "164ed409866b7ee0bee4bd33af096ee65135bf0d4fcf8b2d1b4c9d1a2d2e19c2", "models/ptModelBase.py": "b7e5019b5acba6c65154c5552e0993b2a876847cfcca6de88fbccfc30de1d3ba", "models/ptModels.py": "ba65e4c72b2dd8ea38cdb21583d238af3412b828dab246f34dde47275a82d79a", "package/__init__.py": "c9fa2f31d1c716e37135a3ea90e1891c86efddae77ade68526a0b50d362abc23", "package/accountRequests.py": "7efcb702c5c1979bbc9cf379ba6a9b843f930fc7da102f38616fefc47be90aab", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "1c45fce91af7471a1f385829fa4eb186e8750767f5a71e4d7a60ddd6159802d0", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5fa81d38d48b142465e1c3e4b03b6da5bb5628a6b09dc639c970c3658c2657f1", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "f1c415fd7419d4e25a636a1b98cf548f02eed30c7fc114ec74068a41fcd70e1b", "package/customPortfolio.py": "64ff738fca2a0bf5f10e000da29bf55b1cd278e9899789bb28cedea8a5c2b93e", "package/customSleeves.py": "b7f2e364962a19f9c25ccd4540b5f59456faa377434d8f39658b23f9cab83556", "package/dbSession.py": "6fb23834e162db8729cd9c5976e63cd3e05fbd321d8f6ffb68db2d105925f9dc", "package/dbUpgrades.py": "6a25ae66d2b4d6ff32fb7b0a86f20627c379104964f748eb05d5795941778f2b", "package/entities.py": "d7c6f8905d97fe97e7c46a364c8a3e15e077f64c1099288d09e72f5c4691f9e3", "package/exportLock.py": "b72b7f8e8944198fff7e6c93562ab5270b6748ce5fddba1a578a4e06b2ec3b6d", "package/feeCard.py": "6fde89bdf6cfc8a3b6124cff883a5224a3643acbabc14071f20f692055e50a8f", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "b67e1bd5ac37b53951366322553721ced4b6208946977337bde7d72eb43ebd20", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "49dc4b25d3c08d315c6960092da9129652e5533d4a3910713f2ef6b19b230e7c", "package/fxHedging.py": "1d8dbcc22cd3b2e701e3b21711d565ab3ff37a4ace0d8ef575c6a381df2215e7", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "d2def423e56a6b3e18e3019257fcb975edbebe01d2ecdf7d472b906f46253fd5", "package/implementationTypes.py": "36c79685ad0d3befe38f1749739a81483b8c074fb4d464eb8eb31559a71a6331", "package/mandateCodes.py": "d51dd3154e19fd91a99912ca0ae6e658da947e42e404b08ad04b75a9051a267c", "package/marketing.py": "32deeec7b7affef346fcaaa21042e3da1beddde1e22beb439743ef3640acbe52", "package/notices.py": "93b0fb3dbb13708f35897b9a6f8b2b55120094dbfffaf721ec4ed4e733f0c1ee", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "7d5d67d61b75c084d6f6e5d04ec063f9c1a1b211bcafc5fc57a69f5303e8e258", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/policyStore.py": "a7dd208969874d2d0b0a897a17da533100fc71ef35ab39598ccb73f7df7fe440", "package/portfolioBenchmarks.py": "c32aceb1583dd3e2942e74f034ca6e29fd14d370b558f2c513c08971ed454046", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "18064d74c41d2fd34d282acfd2236259a0fe55b0b432d862236e9f1a116df379", "package/privateMarkets.py": "caf0b1df3c6655d497c26f041693783d5da51b0fb01d46952ec37a230392cb62", "package/products.py": "5f0816d0b7a242bf4044e3db7334d5becefc036d88ece146f94dc3f55effdb8b", "package/proposalRegister.py": "a49ea278a109054b3d3316dd4820c8e6dca43ca1b9d92f8908718382537bafdc", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a47090f90185bc1f1a584062409f058744252e592c9c0c08b90be3003ff18f9c", "package/repositoryFeed.py": "e1672ad24c3325d3c60cf46f50d7744bf096c04ce2f35807ec437b42c0be8617", "package/restrictions.py": "44e1f29d453444a0e7d66210c357d57b9cd8d9ecc0e828f09633676ee19606a6", "package/rules.py": "dd0b7ac93d73bd0c771c5d268824e64f6dba3b11f73d86a6bbbb7c185bf0af79", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "2fa2275a872d16048b8dfea591fc2d35f0236f251a56902609badd2bba11ed51", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "6805b2ca61842f441cfcf9564bad39641de4dafee92cb280a3015252fe4d626b", "package/sleeveRules.py": "c8c2527866b5d3a1ecf131e9df6a2a03f94557a69187a2fa809b28f1e5f69670", "package/sleeveTools.py": "f3890a6e9bbf6f7861c26969859e9a3aa65618fb7b1b087917d1a523214d041c", "package/sleeves.py": "5e3a76dfaf6d058b036b230308b416c207ce602f18b516c062bddb3a7e20af54", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "f1ceb1dc39276357c38d3bb985918065877bc22b68bfda7b2086f6d597b7f571", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "9e84198e9f80f2984e182de120d7ed884304deb49687b8138bee7acff0bb0dcd", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "68992b486204bf98d27613724608069ea8597fb98753d6df0e7a1a21bff3f8e3", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "48bef9b5d008f7085d22f5f53c279d48b6046c65a519d6565874aca838f5427c", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "3ad6221f5a692e36e12e87faa215165ed16394578bf203668d585b39e2536c01"}''')
TARGET = json.loads(r'''{"package/accountRequests.py": "8d2b6b0d23458a08430354ad0714fba877ec7f1a2fc566675cba9c4cb9bcc68e", "package/proposalRegister.py": "baca03885ab177bce21a184c052363e124692b9b1b9fa235a7ef569f19cce4c1", "package/workbook.py": "fbc0d8210815458f98d439932bf5f3cee53d04b91c07ab77d2eaa07bc9f9c002", "page/static/js/core.js": "3d7997985bf92f8fe7adee0c8e9b514b5778e0109e0e2a9e42da08716de387a0", "page/static/js/implementation.js": "e3b546b91dc262f0ff14dadaca11d9341d94a1b2d70d86d153d2bc2a1cb1239b"}''')
WRITE = json.loads(r'''["package/accountRequests.py", "package/proposalRegister.py", "package/workbook.py", "page/static/js/core.js", "page/static/js/implementation.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx", "feeRates.csv"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "1f2c78028d7bc372", "changed": true, "target": "d983a95539098b61"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('111')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"Custom rates for the fee groups held; Proposal UIDs start PMG-"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
