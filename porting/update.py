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
TARGET = json.loads(r'''{"package/accountRequests.py": "df99f4e331ae830ea5f85133b4b221b1690886a8377c87323abbc5c05169eb12", "package/constructionConditions.py": "3f82fe9bd0da4bff4b9f2e158479f64492b078e37f91ca2b3af72890c0b55c40", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/products.py": "51ad086e49b1cd45114353fe0fdd419e62241c1699642c08005fea0eaf5fe705", "package/proposalRegister.py": "74c9801512f9a53ab39ea09b345b42dd88103a7502413c58ef547fed92a32e1b", "package/rules.py": "e3b0c6b4974f16c69eff2c4f89e449c00b323894d2348e5996baf62b421173f6", "package/scenarioStore.py": "0dd91ccea96361b77b78b8576bcec52e3e0ab78f491b085e61d3fa59bf515149", "package/workbook.py": "acf773f051abf566984029cc06b9512c887096632dc906e79e362a1f7d4f7f36", "page/proposalTool.html": "4246ac6bfbaf2e08dd0bbe6ce27e40e201f5aaa42671644897aec915a9553504", "page/static/css/proposalTool.css": "02b46ac0a4049ede44d3fb72d7c19ce2f97df7fd3a73bb207efda18ddacb1932", "page/static/js/proposalTool.js": "4760b279c2384e2bc936f2532b0d934a8554f5487f54e3c316e153f1985000f3"}''')
WRITE = json.loads(r'''["package/accountRequests.py", "package/constructionConditions.py", "package/customPortfolio.py", "package/products.py", "package/proposalRegister.py", "package/rules.py", "package/scenarioStore.py", "package/workbook.py", "page/proposalTool.html", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "d75f5b12c1660414", "changed": true, "target": "2d8c42c89b4b1e59"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('107')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"construction conditions: a question on a product picks the mandate a proposal holds"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
