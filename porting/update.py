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
BASE = json.loads(r'''{"package/__init__.py": "c9fa2f31d1c716e37135a3ea90e1891c86efddae77ade68526a0b50d362abc23", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "7d79da581768ced7672ebf593c8bca36e64e32103e27c67c66b6e65cb0742bd4", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "e58bb8412e41ebdd52dbda8a20b8db564576175e3ba784410b1569bc6813e922", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "b67e1bd5ac37b53951366322553721ced4b6208946977337bde7d72eb43ebd20", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "348624f9746abc9fb292579b4e826c3529475a325ea9fca5def2c6a13a58421b", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "bb8695e77f3473f144ed41a89f7fd062b55e870af8d5289a49cd6f684d7e6063", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "68d618dfbe007db3eb62f94a8319757e77ccfe8f3f5ef7744d354fd728b31d2c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "e99118f3e4a1161e0b264489ecbfc8961424250b67eedb1bec14dd36b400b833", "package/proposalRegister.py": "139f98b8d3d5970229411a984661601048a29fc7167a133b686fdd42f76a660a", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "4f4898d43c6546e8f0f35c8228ec620b030d1410ef60efec645f1ce7aeb0c350", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "4b3ff161fa0a4d56c9a7d74cbcdd064c990733de67a75a83edcabea75b2d8ae5", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "19ccd5b3625df84800ead0fa69f720e69a9e7e9b35f40b21d65bbb980cb710bc", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "5e3a76dfaf6d058b036b230308b416c207ce602f18b516c062bddb3a7e20af54", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "c4073446e4704123ea95891b93a869a26aef03ae7b6d41b4f1d07eacc2e3ee95", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "6625b945055b8c19b3bb680da3497c5b712bf212f34ea1bce00a1c7794d298c8", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "6a6615ca26b649384c4669119c7a197b63ba5cf61c2df1191e8a66e6221650bf", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "05f95f94e3d8d437573c014a8cdab7de62c41f0168705aee396b791f8bd584ef", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "133c7087822457207b66c229381ce21ca3f6bbfeb288d764e0692d4f76f48acf"}''')
TARGET = json.loads(r'''{"db/createProposalToolTables.py": "164ed409866b7ee0bee4bd33af096ee65135bf0d4fcf8b2d1b4c9d1a2d2e19c2", "models/ptModelBase.py": "b7e5019b5acba6c65154c5552e0993b2a876847cfcca6de88fbccfc30de1d3ba", "models/ptModels.py": "ba65e4c72b2dd8ea38cdb21583d238af3412b828dab246f34dde47275a82d79a", "package/accountRequests.py": "7efcb702c5c1979bbc9cf379ba6a9b843f930fc7da102f38616fefc47be90aab", "package/assetClassOrder.py": "1c45fce91af7471a1f385829fa4eb186e8750767f5a71e4d7a60ddd6159802d0", "package/constructionConditions.py": "5fa81d38d48b142465e1c3e4b03b6da5bb5628a6b09dc639c970c3658c2657f1", "package/customAccess.py": "f1c415fd7419d4e25a636a1b98cf548f02eed30c7fc114ec74068a41fcd70e1b", "package/customPortfolio.py": "64ff738fca2a0bf5f10e000da29bf55b1cd278e9899789bb28cedea8a5c2b93e", "package/customSleeves.py": "b7f2e364962a19f9c25ccd4540b5f59456faa377434d8f39658b23f9cab83556", "package/dbSession.py": "6fb23834e162db8729cd9c5976e63cd3e05fbd321d8f6ffb68db2d105925f9dc", "package/dbUpgrades.py": "6a25ae66d2b4d6ff32fb7b0a86f20627c379104964f748eb05d5795941778f2b", "package/entities.py": "d7c6f8905d97fe97e7c46a364c8a3e15e077f64c1099288d09e72f5c4691f9e3", "package/exportLock.py": "b72b7f8e8944198fff7e6c93562ab5270b6748ce5fddba1a578a4e06b2ec3b6d", "package/feeCard.py": "6fde89bdf6cfc8a3b6124cff883a5224a3643acbabc14071f20f692055e50a8f", "package/fundingSplit.py": "49dc4b25d3c08d315c6960092da9129652e5533d4a3910713f2ef6b19b230e7c", "package/fxHedging.py": "1d8dbcc22cd3b2e701e3b21711d565ab3ff37a4ace0d8ef575c6a381df2215e7", "package/houseTemplate.py": "d2def423e56a6b3e18e3019257fcb975edbebe01d2ecdf7d472b906f46253fd5", "package/implementationTypes.py": "36c79685ad0d3befe38f1749739a81483b8c074fb4d464eb8eb31559a71a6331", "package/mandateCodes.py": "d51dd3154e19fd91a99912ca0ae6e658da947e42e404b08ad04b75a9051a267c", "package/marketing.py": "32deeec7b7affef346fcaaa21042e3da1beddde1e22beb439743ef3640acbe52", "package/notices.py": "93b0fb3dbb13708f35897b9a6f8b2b55120094dbfffaf721ec4ed4e733f0c1ee", "package/overlayRules.py": "7d5d67d61b75c084d6f6e5d04ec063f9c1a1b211bcafc5fc57a69f5303e8e258", "package/policyStore.py": "a7dd208969874d2d0b0a897a17da533100fc71ef35ab39598ccb73f7df7fe440", "package/portfolioBenchmarks.py": "c32aceb1583dd3e2942e74f034ca6e29fd14d370b558f2c513c08971ed454046", "package/pptWriter.py": "18064d74c41d2fd34d282acfd2236259a0fe55b0b432d862236e9f1a116df379", "package/privateMarkets.py": "caf0b1df3c6655d497c26f041693783d5da51b0fb01d46952ec37a230392cb62", "package/products.py": "5f0816d0b7a242bf4044e3db7334d5becefc036d88ece146f94dc3f55effdb8b", "package/proposalRegister.py": "a49ea278a109054b3d3316dd4820c8e6dca43ca1b9d92f8908718382537bafdc", "package/renames.py": "a47090f90185bc1f1a584062409f058744252e592c9c0c08b90be3003ff18f9c", "package/repositoryFeed.py": "e1672ad24c3325d3c60cf46f50d7744bf096c04ce2f35807ec437b42c0be8617", "package/restrictions.py": "44e1f29d453444a0e7d66210c357d57b9cd8d9ecc0e828f09633676ee19606a6", "package/rules.py": "dd0b7ac93d73bd0c771c5d268824e64f6dba3b11f73d86a6bbbb7c185bf0af79", "package/seedFiles.py": "2fa2275a872d16048b8dfea591fc2d35f0236f251a56902609badd2bba11ed51", "package/sleeveRepo.py": "156a7c1249824e71b63c82873bb77e6f4c71cfe3136015f4d3805b6942ab8793", "package/sleeveRules.py": "c8c2527866b5d3a1ecf131e9df6a2a03f94557a69187a2fa809b28f1e5f69670", "package/sleeveTools.py": "f3890a6e9bbf6f7861c26969859e9a3aa65618fb7b1b087917d1a523214d041c", "package/workbook.py": "f1ceb1dc39276357c38d3bb985918065877bc22b68bfda7b2086f6d597b7f571", "page/static/js/core.js": "68992b486204bf98d27613724608069ea8597fb98753d6df0e7a1a21bff3f8e3", "page/static/js/implementation.js": "48bef9b5d008f7085d22f5f53c279d48b6046c65a519d6565874aca838f5427c", "page/static/js/repository.js": "9a183475f63d058b23fb69ebd946248352e43f3b75df62b849f6aa93a1814976"}''')
WRITE = json.loads(r'''["db/createProposalToolTables.py", "models/ptModelBase.py", "models/ptModels.py", "package/accountRequests.py", "package/assetClassOrder.py", "package/constructionConditions.py", "package/customAccess.py", "package/customPortfolio.py", "package/customSleeves.py", "package/dbSession.py", "package/dbUpgrades.py", "package/entities.py", "package/exportLock.py", "package/feeCard.py", "package/fundingSplit.py", "package/fxHedging.py", "package/houseTemplate.py", "package/implementationTypes.py", "package/mandateCodes.py", "package/marketing.py", "package/notices.py", "package/overlayRules.py", "package/policyStore.py", "package/portfolioBenchmarks.py", "package/pptWriter.py", "package/privateMarkets.py", "package/products.py", "package/proposalRegister.py", "package/renames.py", "package/repositoryFeed.py", "package/restrictions.py", "package/rules.py", "package/seedFiles.py", "package/sleeveRepo.py", "package/sleeveRules.py", "package/sleeveTools.py", "package/workbook.py", "page/static/js/core.js", "page/static/js/implementation.js", "page/static/js/repository.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx", "feeRates.csv"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "27159fe590df2b00", "changed": false, "target": "27159fe590df2b00"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('110')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"the tool's data kept through SQLAlchemy table classes, the table-making script, GSCO dropped with no tactical tilt at GSBZ and GSLU, template slides by implementation type, and sleeve rules by the Exclude Real Assets switch"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
