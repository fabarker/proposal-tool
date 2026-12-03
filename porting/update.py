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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "5534fc607bb0e0c138409fc14e7f32b0f1ee965f933a9b7e188ddb04793bf8e7", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "af56daa303f714281019b08f4e60c6347e2d259b65203888a000249e3bc19d8c", "package/implementationTypes.py": "2d82a1368f7fc9f633d986a6ab05d678c64359901a021b4ec00e71b586b77aaa", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "2370cd617ab3dd901aef968fcf21726b580d3a9a0321d000bce08f3fe5d9fb23", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "341e975e47e35cd947b3dd65b5684841133b38edaa3a0e4cfc095555209df6d9", "package/proposalRegister.py": "762c0c93fd82789098122c5da7f14da00817bdd97e3078afb9bccb765eafbc47", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "c83d24e3255a3062142cd06efd21f1066e9c8f5e44f438f235ce2775d23d49dc", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "aeedee5241f267b06ca7166d025b55d62db039d6af848e06f1656d2d7a235299", "package/sheetDoc.py": "f57fad3fae8659f0a7d20be061d1eac212409cd782668d8bab0f760a519946d8", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "baae2b63485f917f8fc4b922190ac8d382cc0c0dcda981a7f9c83f47fdd3da7f", "page/proposalTool.html": "b4592f8aeae0d34fdfeff746470f55bcae4a2b1fd18d4ba8ee8a67ac4825b391", "page/static/css/proposalTool.css": "e23a615b7207d66ea4b405b2c82191ba0814d24e77a05cb8be68b57854c40efb", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "8e0177b27cff2d11fc5c2fad692ed951c01dd1873bdd51a57902b4c9dd0c932c"}''')
TARGET = json.loads(r'''{"package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/pptWriter.py": "9809ec8c865574061e76b33b25f5d25e6762b6bd35bf13da861962850d026953", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/workbook.py": "055ba9385e0039ff1608e65c898ef7db1757662cce0da0f3e9ecab402898aaef", "page/static/css/proposalTool.css": "bc95355890e0c159b2f91d2baa88b63f26063c43e2567d9278543480bafa0aa9", "page/static/js/proposalTool.js": "a3b0e7275872c0f3a91101ca7b4dac493105c4b15ac121cca43e6e4883569d2d"}''')
WRITE = json.loads(r'''["package/exportLock.py", "package/pptWriter.py", "package/repositoryFeed.py", "package/workbook.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "c7907bda567a7fc2", "changed": true, "target": "35b1ccd298b67a1a"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('108')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"a switch to deliver the proposal's workbook and deck unlocked"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
