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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "7a0cb7785def0989263d72347012f53c5db3adc213b664541d9be4465ca8dd50", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "dbe73f522b121de5e5b5450ef8615c918a7577805a95e83769732a0e45252755", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f5031bf9e3af86bc0ac55e6d9cbb3a557ad4b0f3086c0446c5a7fbbe1f083c71", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "32fdfcbfe042664eb04a790dd35387b3aeb799702ec794a5eb2a63b70e1bfa7c", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "52ea6c0c0d680bef6aa40a8fb99ba298a7925f43d9510e612ea016c69e043a0e", "package/mandateCodes.py": "146976726d8ea2efe37ad748f0abf3b795badbb2885709b5b332b44963039eb9", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "06060d774220c29cc65b2c6917b7ac3cbb37c303fbe50142473a26753fe44d0c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "da800bf2b59cc37e2dc6da5b513e12971ed70d9470b80caf30cf7e26b11c1610", "package/proposalRegister.py": "234258512b83b96ac40cf7e5c7fafa11bcb246f04d7a21d817ac49fdc01e7acc", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/repositoryFeed.py": "d4241dc9136c98d6216be6d0c4ace45062ed97a1937080ea63d9b03a159bd558", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "d058a6fc87c23734be22e38a9b9f71207a7347499bb795d5a42828cad391d1ef", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "225f02e3be6d554c4e5069c9fb287b53c4b5da9e08036124b8855a79719d706b", "package/sheetDoc.py": "b959cad0c87cbb5bcd9cd56a070ffbfc377782fc74f5cba9fc988d5e8418c88b", "package/sleeveRepo.py": "6794682dd3f9bd81c1dad0cbbbc3916c7af4a9dad7fb56be9c49f66003b31a90", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "a59abd88c54755267f0daa59188756a4687a48a9cb29c9256a55c90fac4445c6", "page/proposalTool.html": "07834491e82f22aa6394f3265772782ebebdda08a8858ca28625af4420f4a397", "page/static/css/proposalTool.css": "3d8b9994b0d987e991789c4f159f9452398017c9243fdd23d799da026d428e2c", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "8a4cdd82f9bbbecbdb9da472a4553a1e85c0cca6c621f3e7929ea991b91ee98e"}''')
TARGET = json.loads(r'''{"package/products.py": "bdda5d43cd884dcd54ff875f629638974b5f5cabc2842c04ae817736c4eec59b", "page/static/css/proposalTool.css": "281a2b3291716a752be2ee29fffbcd0e1b634019937a0864637e70923cfde500", "page/static/js/proposalTool.js": "e8d531affcc7a98f1c497c7a967d816a6e2fc16d8eea98be6a5591600f0d5a3e"}''')
WRITE = json.loads(r'''["package/products.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "e93e94ffc564335c", "changed": true, "target": "7820788f63261d44"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('97')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"withdraw the ticked products together"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
UEsFBgAAAAACAAIAeAAAANxuAAAAAA==
"""

if __name__ == '__main__':
    sys.exit(main())
