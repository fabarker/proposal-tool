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
BASE = json.loads(r'''{"db/createProposalToolTables.py": "164ed409866b7ee0bee4bd33af096ee65135bf0d4fcf8b2d1b4c9d1a2d2e19c2", "models/ptModelBase.py": "b7e5019b5acba6c65154c5552e0993b2a876847cfcca6de88fbccfc30de1d3ba", "models/ptModels.py": "ba65e4c72b2dd8ea38cdb21583d238af3412b828dab246f34dde47275a82d79a", "package/__init__.py": "c9fa2f31d1c716e37135a3ea90e1891c86efddae77ade68526a0b50d362abc23", "package/accountRequests.py": "74747fac009492d2e3a6a4af4a3f14561d34fb021e8112e6c10bcd28ede0d915", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "1c45fce91af7471a1f385829fa4eb186e8750767f5a71e4d7a60ddd6159802d0", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5fa81d38d48b142465e1c3e4b03b6da5bb5628a6b09dc639c970c3658c2657f1", "package/constructionParameters.py": "a5895ebdcbee7ce13861b9be8d5c1b27d295e179ee009628d46c7d25572a15a7", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "f1c415fd7419d4e25a636a1b98cf548f02eed30c7fc114ec74068a41fcd70e1b", "package/customPortfolio.py": "64ff738fca2a0bf5f10e000da29bf55b1cd278e9899789bb28cedea8a5c2b93e", "package/customSleeves.py": "b7f2e364962a19f9c25ccd4540b5f59456faa377434d8f39658b23f9cab83556", "package/dbSession.py": "6fb23834e162db8729cd9c5976e63cd3e05fbd321d8f6ffb68db2d105925f9dc", "package/dbUpgrades.py": "6a25ae66d2b4d6ff32fb7b0a86f20627c379104964f748eb05d5795941778f2b", "package/entities.py": "d7c6f8905d97fe97e7c46a364c8a3e15e077f64c1099288d09e72f5c4691f9e3", "package/exportLock.py": "b72b7f8e8944198fff7e6c93562ab5270b6748ce5fddba1a578a4e06b2ec3b6d", "package/feeCard.py": "6fde89bdf6cfc8a3b6124cff883a5224a3643acbabc14071f20f692055e50a8f", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "b67e1bd5ac37b53951366322553721ced4b6208946977337bde7d72eb43ebd20", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "49dc4b25d3c08d315c6960092da9129652e5533d4a3910713f2ef6b19b230e7c", "package/fxHedging.py": "1d8dbcc22cd3b2e701e3b21711d565ab3ff37a4ace0d8ef575c6a381df2215e7", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "d2def423e56a6b3e18e3019257fcb975edbebe01d2ecdf7d472b906f46253fd5", "package/implementationTypes.py": "36c79685ad0d3befe38f1749739a81483b8c074fb4d464eb8eb31559a71a6331", "package/mandateCodes.py": "98b616dd3dcf692119c807e5b02f3d361076768525fbb5a8ed95b855fc9a32fa", "package/marketing.py": "32deeec7b7affef346fcaaa21042e3da1beddde1e22beb439743ef3640acbe52", "package/notices.py": "93b0fb3dbb13708f35897b9a6f8b2b55120094dbfffaf721ec4ed4e733f0c1ee", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "7d5d67d61b75c084d6f6e5d04ec063f9c1a1b211bcafc5fc57a69f5303e8e258", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/policyStore.py": "a7dd208969874d2d0b0a897a17da533100fc71ef35ab39598ccb73f7df7fe440", "package/portfolioBenchmarks.py": "c32aceb1583dd3e2942e74f034ca6e29fd14d370b558f2c513c08971ed454046", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "18064d74c41d2fd34d282acfd2236259a0fe55b0b432d862236e9f1a116df379", "package/privateMarkets.py": "caf0b1df3c6655d497c26f041693783d5da51b0fb01d46952ec37a230392cb62", "package/products.py": "925e65e2b9e7a433113ec862d863657df299373ee16a66d460d8079902d23d0f", "package/proposalRegister.py": "a80a5b671e892dc4dcafd91d8b7d50b42688c9accf8a41a8b79fa710318f6869", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a47090f90185bc1f1a584062409f058744252e592c9c0c08b90be3003ff18f9c", "package/repositoryFeed.py": "e1672ad24c3325d3c60cf46f50d7744bf096c04ce2f35807ec437b42c0be8617", "package/restrictions.py": "44e1f29d453444a0e7d66210c357d57b9cd8d9ecc0e828f09633676ee19606a6", "package/rules.py": "dd0b7ac93d73bd0c771c5d268824e64f6dba3b11f73d86a6bbbb7c185bf0af79", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "2fa2275a872d16048b8dfea591fc2d35f0236f251a56902609badd2bba11ed51", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "3841ee517aad38acad0b86b1b476705ff4689364bcd0df97eca0aab267b9be21", "package/sleeveRules.py": "c8c2527866b5d3a1ecf131e9df6a2a03f94557a69187a2fa809b28f1e5f69670", "package/sleeveTools.py": "f3890a6e9bbf6f7861c26969859e9a3aa65618fb7b1b087917d1a523214d041c", "package/sleeves.py": "5e3a76dfaf6d058b036b230308b416c207ce602f18b516c062bddb3a7e20af54", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "fbc0d8210815458f98d439932bf5f3cee53d04b91c07ab77d2eaa07bc9f9c002", "page/proposalTool.html": "9f9cf0e18ab49d48bfdf1c3f5b4e99ff2d29559e28cfb563ab89f207ab1f064e", "page/static/css/proposalTool.css": "20ff515476b4046395992a78e5a1ae6ef9a3abdd107fed35bb01f37defcd1f1e", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "775f274196df8501442d7d1368eea18adfe3c87069bf6e666a1cbe9950d7ca11", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "b960c1e113cf194f22f0aa5bddfa0c7f5c90505065de89be052a55fa1e5a141f", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "8fde57cd7a50574ba099e47990a12f858a5f324fa44255f8f5cf177ebd65bb75"}''')
TARGET = json.loads(r'''{"package/mandateCodes.py": "81617ab5339fb0860c84ad26d6bb7d2a00b27fec0ed4200e6f15845f8bc83bfe", "page/static/css/proposalTool.css": "47d97b48ebd71e77b633c6ec5b1a92bfaa36db167b13bce7781969b1481a89f4", "page/static/js/repository.js": "0a68a62d8be2e1a0110bd4892146446584bd2e3a6fe92b080314c0062900c555"}''')
WRITE = json.loads(r'''["package/mandateCodes.py", "page/static/css/proposalTool.css", "page/static/js/repository.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx", "feeRates.csv"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "f9326929e65c0144", "changed": false, "target": "f9326929e65c0144"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "constructionParameters": ["from", "cyrus_pmg.pmgService.scenario", "constructionParameters", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('113')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"Mandate code groups of lines"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
