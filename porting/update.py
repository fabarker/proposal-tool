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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "7a0cb7785def0989263d72347012f53c5db3adc213b664541d9be4465ca8dd50", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "dbe73f522b121de5e5b5450ef8615c918a7577805a95e83769732a0e45252755", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "9c5dc55ac8614e64f49144398cfd004c45c7a5b3e17cd554854dd5f6f8b29653", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "e4aacc20d98aa09d8d92cd7f9c4c1370a443ce1d18c6c008a1349e50d81e6459", "package/implementationTypes.py": "b08e61d9cc8c1caa6fd84324c7b7313613c6dcdddfbdfa85008d845b0156161d", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "649f3f07ceed21c4950990edb48f2703929e5bb9dceb3e427f29f4c2cf665847", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "ac7443da0f5ab1667d270d96442e0656ad521872f51bffb7991298c99fd0577c", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "19a80488177ccc4a431ba5b1c6b90e07edc7fef8b75a24db627daaf4019bc4a8", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "010b173c31ac18286eb49a9eb62f459b7f11bad873421e6a30d2d4011d2b0d3b", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "83da61a455112d391b3993f216e982be4697013bea2c20b941379a0c4fb1a019", "page/proposalTool.html": "07834491e82f22aa6394f3265772782ebebdda08a8858ca28625af4420f4a397", "page/static/css/proposalTool.css": "73e2ec3f0b9544246b6bd4d8913a32adeeee0121301f56ccae2ffdce3360850e", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "e3bed032f9511ce6e06ff509ff0d9d387b5e25cb57801a58c73e1dc4eebb8199"}''')
TARGET = json.loads(r'''{"package/accountRequests.py": "27818670afd485b8f07e31943c71110a09a43242469a3b132175318f29372b7a", "package/houseTemplate.py": "af56daa303f714281019b08f4e60c6347e2d259b65203888a000249e3bc19d8c", "page/proposalTool.html": "f8363bb9f06941355ee1fd9f452f3ca6942fa7f56babe39e1b2c4346290bb174", "page/static/css/proposalTool.css": "4a8a4150f9aecca3f2c4911a256125d7f53509f9f836f1688bbb71390861eceb", "page/static/js/proposalTool.js": "7abc77b5d0491ee02428e5084449d8a5117dc756b5318ea926579869af34c5e6"}''')
WRITE = json.loads(r'''["package/accountRequests.py", "package/houseTemplate.py", "page/proposalTool.html", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "30b24d798c809303", "changed": true, "target": "ace642fd20702306"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('104')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"account form downloads its proposal, ESG custody filled in, template marks checked, a way home from any scenario"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
eAAAANN0AAAAAA==
"""

if __name__ == '__main__':
    sys.exit(main())
