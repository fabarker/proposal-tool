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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "7a0cb7785def0989263d72347012f53c5db3adc213b664541d9be4465ca8dd50", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "dbe73f522b121de5e5b5450ef8615c918a7577805a95e83769732a0e45252755", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "32fdfcbfe042664eb04a790dd35387b3aeb799702ec794a5eb2a63b70e1bfa7c", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "52ea6c0c0d680bef6aa40a8fb99ba298a7925f43d9510e612ea016c69e043a0e", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "53c1100d579309212efec701ac0bb806c2d820bc3e9d26f83179d7939596c677", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "ac7443da0f5ab1667d270d96442e0656ad521872f51bffb7991298c99fd0577c", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d4241dc9136c98d6216be6d0c4ace45062ed97a1937080ea63d9b03a159bd558", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "f6b86dfbf693d3048f77c17ccc398b36689b1ceb52e81930b2d51380f70c366b", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "b959cad0c87cbb5bcd9cd56a070ffbfc377782fc74f5cba9fc988d5e8418c88b", "package/sleeveRepo.py": "9f9e1fa5112220ba3c8cd368f1f210e5b85f1506ddfb145f40dbab2baf0c570c", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "1d0e39742d81bfb4da802837b96c8ad13e5ae839b6470fb8faf550d508ff9a5a", "page/proposalTool.html": "07834491e82f22aa6394f3265772782ebebdda08a8858ca28625af4420f4a397", "page/static/css/proposalTool.css": "6cea410d7d04e902220ca7e905df87b38979b1a5d57efb917f5d88eaaa4fa194", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "dbe3dff685a9e0a4d76743848429bb4124d9d309c9d43c12dbb12c12ee414bec"}''')
TARGET = json.loads(r'''{"package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/implementationTypes.py": "b08e61d9cc8c1caa6fd84324c7b7313613c6dcdddfbdfa85008d845b0156161d", "package/repositoryFeed.py": "c2ddc89904af9f735d542c0cdba31244b71eaf2388ffe633b1d142bf125426c0", "package/rules.py": "19a80488177ccc4a431ba5b1c6b90e07edc7fef8b75a24db627daaf4019bc4a8", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/workbook.py": "c3d6bd744c253fc8a177e16681a02de690a6230c2e170bfb3581bb8a3cc3abb3", "page/static/css/proposalTool.css": "e7f546c5c78b5c6c4b450d7a5f511ed14902b0dc388924e45506649c1114b419", "page/static/js/proposalTool.js": "8a06f3e19526deaa6095fbdbdc07771a6d02fbca43128fd6846df23e90b15111"}''')
WRITE = json.loads(r'''["package/assetClassOrder.py", "package/entities.py", "package/implementationTypes.py", "package/repositoryFeed.py", "package/rules.py", "package/sleeveRepo.py", "package/workbook.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "bc2bafcd5f754df1", "changed": true, "target": "a8097e561adfe656"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('101')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"asset class order and implementation types"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
qwAAAAA=
"""

if __name__ == '__main__':
    sys.exit(main())
