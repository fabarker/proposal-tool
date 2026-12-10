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
BASE = json.loads(r'''{"db/createProposalToolTables.py": "164ed409866b7ee0bee4bd33af096ee65135bf0d4fcf8b2d1b4c9d1a2d2e19c2", "models/ptModelBase.py": "b7e5019b5acba6c65154c5552e0993b2a876847cfcca6de88fbccfc30de1d3ba", "models/ptModels.py": "ba65e4c72b2dd8ea38cdb21583d238af3412b828dab246f34dde47275a82d79a", "package/__init__.py": "c9fa2f31d1c716e37135a3ea90e1891c86efddae77ade68526a0b50d362abc23", "package/accountRequests.py": "f82ac8fdfe50767edd6f0ca59a0555a96f69122b08554708b953fe28c894b5f3", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "1c45fce91af7471a1f385829fa4eb186e8750767f5a71e4d7a60ddd6159802d0", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5fa81d38d48b142465e1c3e4b03b6da5bb5628a6b09dc639c970c3658c2657f1", "package/constructionParameters.py": "a5895ebdcbee7ce13861b9be8d5c1b27d295e179ee009628d46c7d25572a15a7", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "f1c415fd7419d4e25a636a1b98cf548f02eed30c7fc114ec74068a41fcd70e1b", "package/customPortfolio.py": "64ff738fca2a0bf5f10e000da29bf55b1cd278e9899789bb28cedea8a5c2b93e", "package/customSleeves.py": "b7f2e364962a19f9c25ccd4540b5f59456faa377434d8f39658b23f9cab83556", "package/dbSession.py": "6fb23834e162db8729cd9c5976e63cd3e05fbd321d8f6ffb68db2d105925f9dc", "package/dbUpgrades.py": "6a25ae66d2b4d6ff32fb7b0a86f20627c379104964f748eb05d5795941778f2b", "package/entities.py": "d7c6f8905d97fe97e7c46a364c8a3e15e077f64c1099288d09e72f5c4691f9e3", "package/exportLock.py": "b72b7f8e8944198fff7e6c93562ab5270b6748ce5fddba1a578a4e06b2ec3b6d", "package/feeCard.py": "6fde89bdf6cfc8a3b6124cff883a5224a3643acbabc14071f20f692055e50a8f", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "b67e1bd5ac37b53951366322553721ced4b6208946977337bde7d72eb43ebd20", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "49dc4b25d3c08d315c6960092da9129652e5533d4a3910713f2ef6b19b230e7c", "package/fxHedging.py": "1d8dbcc22cd3b2e701e3b21711d565ab3ff37a4ace0d8ef575c6a381df2215e7", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "d2def423e56a6b3e18e3019257fcb975edbebe01d2ecdf7d472b906f46253fd5", "package/implementationTypes.py": "36c79685ad0d3befe38f1749739a81483b8c074fb4d464eb8eb31559a71a6331", "package/mandateCodes.py": "1444caf70dfb34d73d379d218a924a6e7d568395062ec988855a01e040c73c72", "package/marketing.py": "32deeec7b7affef346fcaaa21042e3da1beddde1e22beb439743ef3640acbe52", "package/notices.py": "93b0fb3dbb13708f35897b9a6f8b2b55120094dbfffaf721ec4ed4e733f0c1ee", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "7d5d67d61b75c084d6f6e5d04ec063f9c1a1b211bcafc5fc57a69f5303e8e258", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/policyStore.py": "a7dd208969874d2d0b0a897a17da533100fc71ef35ab39598ccb73f7df7fe440", "package/portfolioBenchmarks.py": "c32aceb1583dd3e2942e74f034ca6e29fd14d370b558f2c513c08971ed454046", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "18064d74c41d2fd34d282acfd2236259a0fe55b0b432d862236e9f1a116df379", "package/privateMarkets.py": "caf0b1df3c6655d497c26f041693783d5da51b0fb01d46952ec37a230392cb62", "package/products.py": "925e65e2b9e7a433113ec862d863657df299373ee16a66d460d8079902d23d0f", "package/proposalRegister.py": "a80a5b671e892dc4dcafd91d8b7d50b42688c9accf8a41a8b79fa710318f6869", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a47090f90185bc1f1a584062409f058744252e592c9c0c08b90be3003ff18f9c", "package/repositoryFeed.py": "e1672ad24c3325d3c60cf46f50d7744bf096c04ce2f35807ec437b42c0be8617", "package/restrictions.py": "44e1f29d453444a0e7d66210c357d57b9cd8d9ecc0e828f09633676ee19606a6", "package/rules.py": "dd0b7ac93d73bd0c771c5d268824e64f6dba3b11f73d86a6bbbb7c185bf0af79", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "2fa2275a872d16048b8dfea591fc2d35f0236f251a56902609badd2bba11ed51", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "3841ee517aad38acad0b86b1b476705ff4689364bcd0df97eca0aab267b9be21", "package/sleeveRules.py": "c8c2527866b5d3a1ecf131e9df6a2a03f94557a69187a2fa809b28f1e5f69670", "package/sleeveTools.py": "f3890a6e9bbf6f7861c26969859e9a3aa65618fb7b1b087917d1a523214d041c", "package/sleeves.py": "5e3a76dfaf6d058b036b230308b416c207ce602f18b516c062bddb3a7e20af54", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "fbc0d8210815458f98d439932bf5f3cee53d04b91c07ab77d2eaa07bc9f9c002", "page/proposalTool.html": "9f9cf0e18ab49d48bfdf1c3f5b4e99ff2d29559e28cfb563ab89f207ab1f064e", "page/static/css/proposalTool.css": "54e21b9eb9acba91c5a6a0429a226251a0e25a57fe6738626af55f58392af283", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "9b0224ba8d124cd3e0efb931d0f71236e9975c6fd15ec84015b68cf5af33f6a5", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "b960c1e113cf194f22f0aa5bddfa0c7f5c90505065de89be052a55fa1e5a141f", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "52a883ee0c2618344dae93f00fde7c7016471148cb24fac1699aa9cbcee5c1b2"}''')
TARGET = json.loads(r'''{"package/accountRequests.py": "74747fac009492d2e3a6a4af4a3f14561d34fb021e8112e6c10bcd28ede0d915", "package/mandateCodes.py": "98b616dd3dcf692119c807e5b02f3d361076768525fbb5a8ed95b855fc9a32fa", "page/static/css/proposalTool.css": "20ff515476b4046395992a78e5a1ae6ef9a3abdd107fed35bb01f37defcd1f1e", "page/static/js/core.js": "775f274196df8501442d7d1368eea18adfe3c87069bf6e666a1cbe9950d7ca11", "page/static/js/repository.js": "8fde57cd7a50574ba099e47990a12f858a5f324fa44255f8f5cf177ebd65bb75"}''')
WRITE = json.loads(r'''["package/accountRequests.py", "package/mandateCodes.py", "page/static/css/proposalTool.css", "page/static/js/core.js", "page/static/js/repository.js"]''')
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
TITLE = json.loads(r'''"Mandate codes by offering entity and custodian, filled on the account opening request once its choices settle them"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
