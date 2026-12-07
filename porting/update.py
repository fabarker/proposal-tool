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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "e58bb8412e41ebdd52dbda8a20b8db564576175e3ba784410b1569bc6813e922", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "348624f9746abc9fb292579b4e826c3529475a325ea9fca5def2c6a13a58421b", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "bb8695e77f3473f144ed41a89f7fd062b55e870af8d5289a49cd6f684d7e6063", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "68d618dfbe007db3eb62f94a8319757e77ccfe8f3f5ef7744d354fd728b31d2c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "3e65a81a3b4bb9f3ffd35d92c656f8545086ba0ec0c317bba5bca4033a668f19", "package/proposalRegister.py": "139f98b8d3d5970229411a984661601048a29fc7167a133b686fdd42f76a660a", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "4f4898d43c6546e8f0f35c8228ec620b030d1410ef60efec645f1ce7aeb0c350", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/seedFiles.py": "93b16aca3e51a30bef5d09fc12bc468f56bcd2997f326aaad6eb771b7403b9f7", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "7f3b4f83f618870769d476ec36bcbfd686b6baaff50a816bcf3354b1c28ac564", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "dec5637d69e4321f09a826488ef76f9dc20bf00c4e89d8bc18374edb59881ae0", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/css/proposalTool.css": "dd83681430fc1627fc1ab5d96481831b07932ee6a98bc3c471ff8439bc5fd6ad", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "6a6615ca26b649384c4669119c7a197b63ba5cf61c2df1191e8a66e6221650bf", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "bed0ad7422d90f7c52b6fb1da3c0cb348ca2cc805a01e86acfec44917a7a0ca1", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "748c100673499cec9fac4595b0e0c5cbe6a920cb0e7e65e9baaf5846c50da7b5"}''')
TARGET = json.loads(r'''{"package/customSleeves.py": "fa4033fa0146bfad32bea7b2deba86bc0ab637326c4fed6649dab150eff431b7", "page/static/js/implementation.js": "1261469b62e52bb34eb7778214b2eb7d4e5a7d4328c4c468113fbfae98d57b10"}''')
WRITE = json.loads(r'''["package/customSleeves.py", "page/static/js/implementation.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "b5886147ff1e97fb", "changed": true, "target": "5d131c04db11601f"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "seedFiles": ["from", "cyrus_pmg.pmgService.scenario", "seedFiles", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('110')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"custom sleeves offer every product in their category"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
