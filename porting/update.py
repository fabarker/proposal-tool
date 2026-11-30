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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "7a0cb7785def0989263d72347012f53c5db3adc213b664541d9be4465ca8dd50", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "dbe73f522b121de5e5b5450ef8615c918a7577805a95e83769732a0e45252755", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "52ea6c0c0d680bef6aa40a8fb99ba298a7925f43d9510e612ea016c69e043a0e", "package/implementationTypes.py": "b08e61d9cc8c1caa6fd84324c7b7313613c6dcdddfbdfa85008d845b0156161d", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "53c1100d579309212efec701ac0bb806c2d820bc3e9d26f83179d7939596c677", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "ac7443da0f5ab1667d270d96442e0656ad521872f51bffb7991298c99fd0577c", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "c2ddc89904af9f735d542c0cdba31244b71eaf2388ffe633b1d142bf125426c0", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "19a80488177ccc4a431ba5b1c6b90e07edc7fef8b75a24db627daaf4019bc4a8", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "b959cad0c87cbb5bcd9cd56a070ffbfc377782fc74f5cba9fc988d5e8418c88b", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "c3d6bd744c253fc8a177e16681a02de690a6230c2e170bfb3581bb8a3cc3abb3", "page/proposalTool.html": "07834491e82f22aa6394f3265772782ebebdda08a8858ca28625af4420f4a397", "page/static/css/proposalTool.css": "e7f546c5c78b5c6c4b450d7a5f511ed14902b0dc388924e45506649c1114b419", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "8a06f3e19526deaa6095fbdbdc07771a6d02fbca43128fd6846df23e90b15111"}''')
TARGET = json.loads(r'''{"package/fxHedging.py": "9c5dc55ac8614e64f49144398cfd004c45c7a5b3e17cd554854dd5f6f8b29653", "package/houseTemplate.py": "469d70e80d7f646006a9940e2378fa6afaf1158ede2ed370352c5e574eecbde7", "package/pptWriter.py": "56fd045635cf04e2ac61bc593aee6a9c752bef4159a3fb8c356fae42b80647e1", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/sheetDoc.py": "010b173c31ac18286eb49a9eb62f459b7f11bad873421e6a30d2d4011d2b0d3b", "package/workbook.py": "83da61a455112d391b3993f216e982be4697013bea2c20b941379a0c4fb1a019", "page/static/css/proposalTool.css": "73e2ec3f0b9544246b6bd4d8913a32adeeee0121301f56ccae2ffdce3360850e", "page/static/js/proposalTool.js": "e3bed032f9511ce6e06ff509ff0d9d387b5e25cb57801a58c73e1dc4eebb8199"}''')
WRITE = json.loads(r'''["package/fxHedging.py", "package/houseTemplate.py", "package/pptWriter.py", "package/repositoryFeed.py", "package/sheetDoc.py", "package/workbook.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "a8097e561adfe656", "changed": true, "target": "30b24d798c809303"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('103')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"deck slides from the template, FX hedging and the implementation columns"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
