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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "7a0cb7785def0989263d72347012f53c5db3adc213b664541d9be4465ca8dd50", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "dbe73f522b121de5e5b5450ef8615c918a7577805a95e83769732a0e45252755", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f5031bf9e3af86bc0ac55e6d9cbb3a557ad4b0f3086c0446c5a7fbbe1f083c71", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "32fdfcbfe042664eb04a790dd35387b3aeb799702ec794a5eb2a63b70e1bfa7c", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "52ea6c0c0d680bef6aa40a8fb99ba298a7925f43d9510e612ea016c69e043a0e", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "06060d774220c29cc65b2c6917b7ac3cbb37c303fbe50142473a26753fe44d0c", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "bdda5d43cd884dcd54ff875f629638974b5f5cabc2842c04ae817736c4eec59b", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d4241dc9136c98d6216be6d0c4ace45062ed97a1937080ea63d9b03a159bd558", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "f6b86dfbf693d3048f77c17ccc398b36689b1ceb52e81930b2d51380f70c366b", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "b959cad0c87cbb5bcd9cd56a070ffbfc377782fc74f5cba9fc988d5e8418c88b", "package/sleeveRepo.py": "9f9e1fa5112220ba3c8cd368f1f210e5b85f1506ddfb145f40dbab2baf0c570c", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "a59abd88c54755267f0daa59188756a4687a48a9cb29c9256a55c90fac4445c6", "page/proposalTool.html": "07834491e82f22aa6394f3265772782ebebdda08a8858ca28625af4420f4a397", "page/static/css/proposalTool.css": "6cea410d7d04e902220ca7e905df87b38979b1a5d57efb917f5d88eaaa4fa194", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "c1368d3cecda5c0a40afb43c9a59f4f00958d7b80c72013a8c0ee2f728f13565"}''')
TARGET = json.loads(r'''{"package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/pptWriter.py": "53c1100d579309212efec701ac0bb806c2d820bc3e9d26f83179d7939596c677", "package/products.py": "ac7443da0f5ab1667d270d96442e0656ad521872f51bffb7991298c99fd0577c", "package/workbook.py": "1d0e39742d81bfb4da802837b96c8ad13e5ae839b6470fb8faf550d508ff9a5a", "page/static/js/proposalTool.js": "dbe3dff685a9e0a4d76743848429bb4124d9d309c9d43c12dbb12c12ee414bec"}''')
WRITE = json.loads(r'''["package/customPortfolio.py", "package/pptWriter.py", "package/products.py", "package/workbook.py", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "7820788f63261d44", "changed": true, "target": "bc2bafcd5f754df1"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('97')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"a proposal holds the class its category's rule chooses"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
AAAAAA==
"""

if __name__ == '__main__':
    sys.exit(main())
