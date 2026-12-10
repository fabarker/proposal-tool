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
TARGET = json.loads(r'''{"package/accountRequests.py": "f82ac8fdfe50767edd6f0ca59a0555a96f69122b08554708b953fe28c894b5f3", "package/constructionParameters.py": "a5895ebdcbee7ce13861b9be8d5c1b27d295e179ee009628d46c7d25572a15a7", "package/mandateCodes.py": "1444caf70dfb34d73d379d218a924a6e7d568395062ec988855a01e040c73c72", "package/products.py": "925e65e2b9e7a433113ec862d863657df299373ee16a66d460d8079902d23d0f", "package/proposalRegister.py": "a80a5b671e892dc4dcafd91d8b7d50b42688c9accf8a41a8b79fa710318f6869", "package/sleeveRepo.py": "3841ee517aad38acad0b86b1b476705ff4689364bcd0df97eca0aab267b9be21", "package/workbook.py": "fbc0d8210815458f98d439932bf5f3cee53d04b91c07ab77d2eaa07bc9f9c002", "page/proposalTool.html": "9f9cf0e18ab49d48bfdf1c3f5b4e99ff2d29559e28cfb563ab89f207ab1f064e", "page/static/css/proposalTool.css": "54e21b9eb9acba91c5a6a0429a226251a0e25a57fe6738626af55f58392af283", "page/static/js/core.js": "9b0224ba8d124cd3e0efb931d0f71236e9975c6fd15ec84015b68cf5af33f6a5", "page/static/js/implementation.js": "b960c1e113cf194f22f0aa5bddfa0c7f5c90505065de89be052a55fa1e5a141f", "page/static/js/repository.js": "52a883ee0c2618344dae93f00fde7c7016471148cb24fac1699aa9cbcee5c1b2"}''')
WRITE = json.loads(r'''["package/accountRequests.py", "package/constructionParameters.py", "package/mandateCodes.py", "package/products.py", "package/proposalRegister.py", "package/sleeveRepo.py", "package/workbook.py", "page/proposalTool.html", "page/static/css/proposalTool.css", "page/static/js/core.js", "page/static/js/implementation.js", "page/static/js/repository.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx", "feeRates.csv"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "1f2c78028d7bc372", "changed": true, "target": "f9326929e65c0144"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "constructionParameters": ["from", "cyrus_pmg.pmgService.scenario", "constructionParameters", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('113')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"Custom rates for the fee groups held, Proposal UIDs that start PMG-, construction parameters by UID, changes since delivery and mandate codes by Public Equity sleeve"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
