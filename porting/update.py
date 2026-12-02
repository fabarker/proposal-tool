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


def _newContent(path, key):
    """The file as the update writes it: whole from the payload, or this
    machine's copy - checked to be the base - with the changed lines put in,
    in the line ends it already had."""
    ops = _patches().get(key)
    if ops is None:
        data = _payload(key)
    else:
        old, _ = _bakeNeutral(key, _read(path))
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
        for action, key in plan['files']:
            path = _hostPath(src, key)
            if action == 'delete':
                os.remove(path)
                continue
            data = _newContent(path, key)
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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "0660cdfd377550dbec93a3dfd7cf71e8339d17f8a3a0f8bb56617631f072babf", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "5534fc607bb0e0c138409fc14e7f32b0f1ee965f933a9b7e188ddb04793bf8e7", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "af56daa303f714281019b08f4e60c6347e2d259b65203888a000249e3bc19d8c", "package/implementationTypes.py": "2d82a1368f7fc9f633d986a6ab05d678c64359901a021b4ec00e71b586b77aaa", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "649f3f07ceed21c4950990edb48f2703929e5bb9dceb3e427f29f4c2cf665847", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "c54a05e33fc7a5ddbcce20c439459e620abceb64ed883c88dcb46aaf244970ec", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "c08dc6b3659fe9dbf52a3c9441fc62b5a021893512e2ba824522e27403394496", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "010b173c31ac18286eb49a9eb62f459b7f11bad873421e6a30d2d4011d2b0d3b", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "83da61a455112d391b3993f216e982be4697013bea2c20b941379a0c4fb1a019", "page/proposalTool.html": "f8363bb9f06941355ee1fd9f452f3ca6942fa7f56babe39e1b2c4346290bb174", "page/static/css/proposalTool.css": "04976176a22bc54d1fdd5c9c1a45c54d64e53db64c6decdfd68800cc7f8197c5", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "05ba94a60ccd75c86366f0415bc51a5b6d0edb7c708e29e640e5514d3c3c5d5f"}''')
TARGET = json.loads(r'''{"package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/constructionConditions.py": "e9409e2ed9d382a22365592b7dea2f5ef4cd9b53ebd2e7a1dbb7f987301c9e38", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/products.py": "341e975e47e35cd947b3dd65b5684841133b38edaa3a0e4cfc095555209df6d9", "package/proposalRegister.py": "762c0c93fd82789098122c5da7f14da00817bdd97e3078afb9bccb765eafbc47", "package/rules.py": "c83d24e3255a3062142cd06efd21f1066e9c8f5e44f438f235ce2775d23d49dc", "package/scenarioStore.py": "aeedee5241f267b06ca7166d025b55d62db039d6af848e06f1656d2d7a235299", "package/workbook.py": "acf773f051abf566984029cc06b9512c887096632dc906e79e362a1f7d4f7f36", "page/proposalTool.html": "b4592f8aeae0d34fdfeff746470f55bcae4a2b1fd18d4ba8ee8a67ac4825b391", "page/static/css/proposalTool.css": "bfd627033d7c843c9d4c5d3e07edcf77299dd5281daf7c7b1e9ca101f7dfd274", "page/static/js/proposalTool.js": "e6d52deb5a3b8c90cab0b4d0e649e1c7924d2de2530e442ebc0fee9a31d86e54"}''')
WRITE = json.loads(r'''["package/accountRequests.py", "package/constructionConditions.py", "package/customPortfolio.py", "package/products.py", "package/proposalRegister.py", "package/rules.py", "package/scenarioStore.py", "package/workbook.py", "page/proposalTool.html", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "d75f5b12c1660414", "changed": true, "target": "e0e95d912f7db5f6"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('107')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"conditions: a question on a product picks the mandate a proposal holds"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
