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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "e9409e2ed9d382a22365592b7dea2f5ef4cd9b53ebd2e7a1dbb7f987301c9e38", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "5534fc607bb0e0c138409fc14e7f32b0f1ee965f933a9b7e188ddb04793bf8e7", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "af56daa303f714281019b08f4e60c6347e2d259b65203888a000249e3bc19d8c", "package/implementationTypes.py": "2d82a1368f7fc9f633d986a6ab05d678c64359901a021b4ec00e71b586b77aaa", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "649f3f07ceed21c4950990edb48f2703929e5bb9dceb3e427f29f4c2cf665847", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "341e975e47e35cd947b3dd65b5684841133b38edaa3a0e4cfc095555209df6d9", "package/proposalRegister.py": "762c0c93fd82789098122c5da7f14da00817bdd97e3078afb9bccb765eafbc47", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "c83d24e3255a3062142cd06efd21f1066e9c8f5e44f438f235ce2775d23d49dc", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "aeedee5241f267b06ca7166d025b55d62db039d6af848e06f1656d2d7a235299", "package/sheetDoc.py": "010b173c31ac18286eb49a9eb62f459b7f11bad873421e6a30d2d4011d2b0d3b", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "acf773f051abf566984029cc06b9512c887096632dc906e79e362a1f7d4f7f36", "page/proposalTool.html": "b4592f8aeae0d34fdfeff746470f55bcae4a2b1fd18d4ba8ee8a67ac4825b391", "page/static/css/proposalTool.css": "bfd627033d7c843c9d4c5d3e07edcf77299dd5281daf7c7b1e9ca101f7dfd274", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "e6d52deb5a3b8c90cab0b4d0e649e1c7924d2de2530e442ebc0fee9a31d86e54"}''')
TARGET = json.loads(r'''{"package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "page/static/css/proposalTool.css": "aac9459121b1d4ed4d8fad4ae87680761b92ce4063f45ff5d673b08769d8a535", "page/static/js/proposalTool.js": "f1b1defa2fd6abfd4be73b85be97a24ee264793bf3a61b57fe2f80af78776f9b"}''')
WRITE = json.loads(r'''["package/constructionConditions.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "e0e95d912f7db5f6", "changed": true, "target": "c7907bda567a7fc2"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('107')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"a condition's context above its question; weighted cost and fee on the total row"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
