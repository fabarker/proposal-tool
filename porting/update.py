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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "5534fc607bb0e0c138409fc14e7f32b0f1ee965f933a9b7e188ddb04793bf8e7", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "24ea6deb3c7a05c739ae4e6caf93f942dd6bf176eb4bd0f3b65eb820f157b7d8", "package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "640ed13157093a0c71f8890c1cf274e62f7d49f2a0622179cfa85a8aa0bbcf51", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "341e975e47e35cd947b3dd65b5684841133b38edaa3a0e4cfc095555209df6d9", "package/proposalRegister.py": "762c0c93fd82789098122c5da7f14da00817bdd97e3078afb9bccb765eafbc47", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "c83d24e3255a3062142cd06efd21f1066e9c8f5e44f438f235ce2775d23d49dc", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "package/sheetDoc.py": "1408d802fcdd809b32da47dc6b034a84a7a8f6a0865b1f094a5dc4b593243b44", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "864e617cb38c59510767d43cec26fb8a04e87233c9e71be7a9dd5c8767cf50ce", "page/proposalTool.html": "b4592f8aeae0d34fdfeff746470f55bcae4a2b1fd18d4ba8ee8a67ac4825b391", "page/static/css/proposalTool.css": "dcbaddc5ad4465599d6e7c17db75a031d11544584344f6f44a8349e6ffe900ae", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "419cbff4e52c789902e382554000f8644716b98be6691dfcef2bc85aa7e751ee"}''')
TARGET = json.loads(r'''{"page/static/css/proposalTool.css": "dd83681430fc1627fc1ab5d96481831b07932ee6a98bc3c471ff8439bc5fd6ad", "page/static/js/proposalTool.js": "091a12f80821896ab1d3e937a58a02d927e3c80b70c11c5d76beee61d33439dd"}''')
WRITE = json.loads(r'''["page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "32d2e73f0836c969", "changed": false, "target": "32d2e73f0836c969"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('109')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"Include Fees waits for every sleeve, and the custom fees card with a total and a solver"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
