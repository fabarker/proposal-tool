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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "7d79da581768ced7672ebf593c8bca36e64e32103e27c67c66b6e65cb0742bd4", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "e58bb8412e41ebdd52dbda8a20b8db564576175e3ba784410b1569bc6813e922", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "348624f9746abc9fb292579b4e826c3529475a325ea9fca5def2c6a13a58421b", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "bb8695e77f3473f144ed41a89f7fd062b55e870af8d5289a49cd6f684d7e6063", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "68d618dfbe007db3eb62f94a8319757e77ccfe8f3f5ef7744d354fd728b31d2c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "3692b388b35a694296b313e13a4c9ff498eb3cbe4849c75b118647b2e77696b7", "package/proposalRegister.py": "139f98b8d3d5970229411a984661601048a29fc7167a133b686fdd42f76a660a", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "4f4898d43c6546e8f0f35c8228ec620b030d1410ef60efec645f1ce7aeb0c350", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "93b16aca3e51a30bef5d09fc12bc468f56bcd2997f326aaad6eb771b7403b9f7", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "7f3b4f83f618870769d476ec36bcbfd686b6baaff50a816bcf3354b1c28ac564", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "c4073446e4704123ea95891b93a869a26aef03ae7b6d41b4f1d07eacc2e3ee95", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "f7943879820c027288885abb08118c1f18e6ba796dcb8377d9cd6cc796099e01", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "6a6615ca26b649384c4669119c7a197b63ba5cf61c2df1191e8a66e6221650bf", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "05f95f94e3d8d437573c014a8cdab7de62c41f0168705aee396b791f8bd584ef", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "4579262e009c986fd2c519ebbea23ebdea7f51676e25fe4d72e844497c70a00f"}''')
TARGET = json.loads(r'''{"page/static/css/proposalTool.css": "9ff4e01bf28874691d3e55853b0932db09494b3d9869073195967489cef3df5d", "page/static/js/repository.js": "09ce5d35b4432073309ddf0f5114958c885826f916f42bc49821f3e4e3bcdc01"}''')
WRITE = json.loads(r'''["page/static/css/proposalTool.css", "page/static/js/repository.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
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
TITLE = json.loads(r'''"the catalogue can be listed by listing"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
