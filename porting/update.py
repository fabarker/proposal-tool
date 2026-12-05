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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "5534fc607bb0e0c138409fc14e7f32b0f1ee965f933a9b7e188ddb04793bf8e7", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "24ea6deb3c7a05c739ae4e6caf93f942dd6bf176eb4bd0f3b65eb820f157b7d8", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "640ed13157093a0c71f8890c1cf274e62f7d49f2a0622179cfa85a8aa0bbcf51", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "341e975e47e35cd947b3dd65b5684841133b38edaa3a0e4cfc095555209df6d9", "package/proposalRegister.py": "762c0c93fd82789098122c5da7f14da00817bdd97e3078afb9bccb765eafbc47", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "c83d24e3255a3062142cd06efd21f1066e9c8f5e44f438f235ce2775d23d49dc", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/sheetDoc.py": "1408d802fcdd809b32da47dc6b034a84a7a8f6a0865b1f094a5dc4b593243b44", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "864e617cb38c59510767d43cec26fb8a04e87233c9e71be7a9dd5c8767cf50ce", "page/proposalTool.html": "b4592f8aeae0d34fdfeff746470f55bcae4a2b1fd18d4ba8ee8a67ac4825b391", "page/static/css/proposalTool.css": "dd83681430fc1627fc1ab5d96481831b07932ee6a98bc3c471ff8439bc5fd6ad", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "091a12f80821896ab1d3e937a58a02d927e3c80b70c11c5d76beee61d33439dd"}''')
TARGET = json.loads(r'''{"package/feeCard.py": "e58bb8412e41ebdd52dbda8a20b8db564576175e3ba784410b1569bc6813e922", "package/overlayRules.py": "bb8695e77f3473f144ed41a89f7fd062b55e870af8d5289a49cd6f684d7e6063", "package/pptWriter.py": "184d3c29a36a109694d3586273b0761e66ca1b5ca28805ca95f94ec158bc7a4d", "package/products.py": "3e65a81a3b4bb9f3ffd35d92c656f8545086ba0ec0c317bba5bca4033a668f19", "package/proposalRegister.py": "139f98b8d3d5970229411a984661601048a29fc7167a133b686fdd42f76a660a", "package/rules.py": "4f4898d43c6546e8f0f35c8228ec620b030d1410ef60efec645f1ce7aeb0c350", "package/sheetDoc.py": "742849ffe72d46511c68f3f3ce0d389e109054df4d9754d9b8be46f9fd555230", "package/sleeveRepo.py": "b9bdb15c7b7f090576691d3ec7a67e159914996b84211f3d5e17e8ba1840c0ad", "package/workbook.py": "dec5637d69e4321f09a826488ef76f9dc20bf00c4e89d8bc18374edb59881ae0", "page/proposalTool.html": "f279586a77119586c407dbad8654466845283db82cc98cba3ed14ac7eda84b34", "page/static/js/api.js": "c61c76edf9e3e51ed3d04a38ebaa190107730d465b446ebb52b3874add2f0e5f", "page/static/js/boot.js": "2a40811162f6d232945c1934db34412993b3184505ac2322ad849422fc15927d", "page/static/js/core.js": "6a6615ca26b649384c4669119c7a197b63ba5cf61c2df1191e8a66e6221650bf", "page/static/js/customPortfolio.js": "eb63c195903e3579b0eb0c67d09af8c9eaab548fdef5432744e591395bf76bb8", "page/static/js/implementation.js": "bed0ad7422d90f7c52b6fb1da3c0cb348ca2cc805a01e86acfec44917a7a0ca1", "page/static/js/picker.js": "4848434d913777768a5c47993c64e752355fb0a2cbfadebc36e91ef5446f77c8", "page/static/js/repository.js": "8d54b61500a502657ee165f937e7cb5a8c335cb919904c81d4cad324cdad6ac0"}''')
WRITE = json.loads(r'''["package/feeCard.py", "package/overlayRules.py", "package/pptWriter.py", "package/products.py", "package/proposalRegister.py", "package/rules.py", "package/sheetDoc.py", "package/sleeveRepo.py", "package/workbook.py", "page/proposalTool.html", "page/static/js/api.js", "page/static/js/boot.js", "page/static/js/core.js", "page/static/js/customPortfolio.js", "page/static/js/implementation.js", "page/static/js/picker.js", "page/static/js/repository.js"]''')
DELETE = json.loads(r'''["page/static/js/proposalTool.js"]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "32d2e73f0836c969", "changed": true, "target": "2cc06eb868f20708"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('109')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"The page's scripts as seven files, and the longest functions broken into named steps"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
BQYAAAAAAgACAHgAAACJ6QAAAAA=
"""

if __name__ == '__main__':
    sys.exit(main())
