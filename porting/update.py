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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "0660cdfd377550dbec93a3dfd7cf71e8339d17f8a3a0f8bb56617631f072babf", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "af56daa303f714281019b08f4e60c6347e2d259b65203888a000249e3bc19d8c", "package/implementationTypes.py": "2d82a1368f7fc9f633d986a6ab05d678c64359901a021b4ec00e71b586b77aaa", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "649f3f07ceed21c4950990edb48f2703929e5bb9dceb3e427f29f4c2cf665847", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "ac7443da0f5ab1667d270d96442e0656ad521872f51bffb7991298c99fd0577c", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "c08dc6b3659fe9dbf52a3c9441fc62b5a021893512e2ba824522e27403394496", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "010b173c31ac18286eb49a9eb62f459b7f11bad873421e6a30d2d4011d2b0d3b", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "83da61a455112d391b3993f216e982be4697013bea2c20b941379a0c4fb1a019", "page/proposalTool.html": "f8363bb9f06941355ee1fd9f452f3ca6942fa7f56babe39e1b2c4346290bb174", "page/static/css/proposalTool.css": "da4d7777556f75273b5b14ffb95cb525246e73965dbdb6d7f017b67206d6a667", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "b02e13067c9b428f4c0ddaacd7edbee827928349958cefc9efecbfa859411a7c"}''')
TARGET = json.loads(r'''{"package/feeCard.py": "5534fc607bb0e0c138409fc14e7f32b0f1ee965f933a9b7e188ddb04793bf8e7", "package/products.py": "c54a05e33fc7a5ddbcce20c439459e620abceb64ed883c88dcb46aaf244970ec", "page/static/css/proposalTool.css": "04976176a22bc54d1fdd5c9c1a45c54d64e53db64c6decdfd68800cc7f8197c5", "page/static/js/proposalTool.js": "05ba94a60ccd75c86366f0415bc51a5b6d0edb7c708e29e640e5514d3c3c5d5f"}''')
WRITE = json.loads(r'''["package/feeCard.py", "package/products.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "d75f5b12c1660414", "changed": false, "target": "d75f5b12c1660414"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('103')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"account form restrictions folded away, a fee group for each SMA mandate"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
BQYAAAAAAQABADoAAADuGgAAAAA=
"""

if __name__ == '__main__':
    sys.exit(main())
