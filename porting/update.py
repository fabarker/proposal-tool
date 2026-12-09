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
BASE = json.loads(r'''{"db/createProposalToolTables.py": "164ed409866b7ee0bee4bd33af096ee65135bf0d4fcf8b2d1b4c9d1a2d2e19c2", "models/ptModelBase.py": "b7e5019b5acba6c65154c5552e0993b2a876847cfcca6de88fbccfc30de1d3ba", "models/ptModels.py": "ba65e4c72b2dd8ea38cdb21583d238af3412b828dab246f34dde47275a82d79a", "package/__init__.py": "c9fa2f31d1c716e37135a3ea90e1891c86efddae77ade68526a0b50d362abc23", "package/accountRequests.py": "7efcb702c5c1979bbc9cf379ba6a9b843f930fc7da102f38616fefc47be90aab", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "1c45fce91af7471a1f385829fa4eb186e8750767f5a71e4d7a60ddd6159802d0", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5fa81d38d48b142465e1c3e4b03b6da5bb5628a6b09dc639c970c3658c2657f1", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "f1c415fd7419d4e25a636a1b98cf548f02eed30c7fc114ec74068a41fcd70e1b", "package/customPortfolio.py": "64ff738fca2a0bf5f10e000da29bf55b1cd278e9899789bb28cedea8a5c2b93e", "package/customSleeves.py": "b7f2e364962a19f9c25ccd4540b5f59456faa377434d8f39658b23f9cab83556", "package/dbSession.py": "6fb23834e162db8729cd9c5976e63cd3e05fbd321d8f6ffb68db2d105925f9dc", "package/dbUpgrades.py": "6a25ae66d2b4d6ff32fb7b0a86f20627c379104964f748eb05d5795941778f2b", "package/entities.py": "d7c6f8905d97fe97e7c46a364c8a3e15e077f64c1099288d09e72f5c4691f9e3", "package/exportLock.py": "b72b7f8e8944198fff7e6c93562ab5270b6748ce5fddba1a578a4e06b2ec3b6d", "package/feeCard.py": "6fde89bdf6cfc8a3b6124cff883a5224a3643acbabc14071f20f692055e50a8f", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "b67e1bd5ac37b53951366322553721ced4b6208946977337bde7d72eb43ebd20", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "49dc4b25d3c08d315c6960092da9129652e5533d4a3910713f2ef6b19b230e7c", "package/fxHedging.py": "1d8dbcc22cd3b2e701e3b21711d565ab3ff37a4ace0d8ef575c6a381df2215e7", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "d2def423e56a6b3e18e3019257fcb975edbebe01d2ecdf7d472b906f46253fd5", "package/implementationTypes.py": "36c79685ad0d3befe38f1749739a81483b8c074fb4d464eb8eb31559a71a6331", "package/mandateCodes.py": "d51dd3154e19fd91a99912ca0ae6e658da947e42e404b08ad04b75a9051a267c", "package/marketing.py": "32deeec7b7affef346fcaaa21042e3da1beddde1e22beb439743ef3640acbe52", "package/notices.py": "93b0fb3dbb13708f35897b9a6f8b2b55120094dbfffaf721ec4ed4e733f0c1ee", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "7d5d67d61b75c084d6f6e5d04ec063f9c1a1b211bcafc5fc57a69f5303e8e258", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/policyStore.py": "a7dd208969874d2d0b0a897a17da533100fc71ef35ab39598ccb73f7df7fe440", "package/portfolioBenchmarks.py": "c32aceb1583dd3e2942e74f034ca6e29fd14d370b558f2c513c08971ed454046", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "18064d74c41d2fd34d282acfd2236259a0fe55b0b432d862236e9f1a116df379", "package/privateMarkets.py": "caf0b1df3c6655d497c26f041693783d5da51b0fb01d46952ec37a230392cb62", "package/products.py": "5f0816d0b7a242bf4044e3db7334d5becefc036d88ece146f94dc3f55effdb8b", "package/proposalRegister.py": "a49ea278a109054b3d3316dd4820c8e6dca43ca1b9d92f8908718382537bafdc", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a47090f90185bc1f1a584062409f058744252e592c9c0c08b90be3003ff18f9c", "package/repositoryFeed.py": "e1672ad24c3325d3c60cf46f50d7744bf096c04ce2f35807ec437b42c0be8617", "package/restrictions.py": "44e1f29d453444a0e7d66210c357d57b9cd8d9ecc0e828f09633676ee19606a6", "package/rules.py": "dd0b7ac93d73bd0c771c5d268824e64f6dba3b11f73d86a6bbbb7c185bf0af79", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "2fa2275a872d16048b8dfea591fc2d35f0236f251a56902609badd2bba11ed51", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "156a7c1249824e71b63c82873bb77e6f4c71cfe3136015f4d3805b6942ab8793", "package/sleeveRules.py": "c8c2527866b5d3a1ecf131e9df6a2a03f94557a69187a2fa809b28f1e5f69670", "package/sleeveTools.py": "f3890a6e9bbf6f7861c26969859e9a3aa65618fb7b1b087917d1a523214d041c", "package/sleeves.py": "5e3a76dfaf6d058b036b230308b416c207ce602f18b516c062bddb3a7e20af54", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "f1ceb1dc39276357c38d3bb985918065877bc22b68bfda7b2086f6d597b7f571", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "6625b945055b8c19b3bb680da3497c5b712bf212f34ea1bce00a1c7794d298c8", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "68992b486204bf98d27613724608069ea8597fb98753d6df0e7a1a21bff3f8e3", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "48bef9b5d008f7085d22f5f53c279d48b6046c65a519d6565874aca838f5427c", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "9a183475f63d058b23fb69ebd946248352e43f3b75df62b849f6aa93a1814976"}''')
TARGET = json.loads(r'''{"package/sleeveRepo.py": "6805b2ca61842f441cfcf9564bad39641de4dafee92cb280a3015252fe4d626b", "page/static/css/proposalTool.css": "9e84198e9f80f2984e182de120d7ed884304deb49687b8138bee7acff0bb0dcd", "page/static/js/repository.js": "3ad6221f5a692e36e12e87faa215165ed16394578bf203668d585b39e2536c01"}''')
WRITE = json.loads(r'''["package/sleeveRepo.py", "page/static/css/proposalTool.css", "page/static/js/repository.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx", "feeRates.csv"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "27159fe590df2b00", "changed": true, "target": "1f2c78028d7bc372"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('111')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"a sleeve and all its editions renamed together"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
AAA=
"""

if __name__ == '__main__':
    sys.exit(main())
