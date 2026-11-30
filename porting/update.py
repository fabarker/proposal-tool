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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "0660cdfd377550dbec93a3dfd7cf71e8339d17f8a3a0f8bb56617631f072babf", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "dbe73f522b121de5e5b5450ef8615c918a7577805a95e83769732a0e45252755", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "9c5dc55ac8614e64f49144398cfd004c45c7a5b3e17cd554854dd5f6f8b29653", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "af56daa303f714281019b08f4e60c6347e2d259b65203888a000249e3bc19d8c", "package/implementationTypes.py": "b08e61d9cc8c1caa6fd84324c7b7313613c6dcdddfbdfa85008d845b0156161d", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "649f3f07ceed21c4950990edb48f2703929e5bb9dceb3e427f29f4c2cf665847", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "ac7443da0f5ab1667d270d96442e0656ad521872f51bffb7991298c99fd0577c", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "19a80488177ccc4a431ba5b1c6b90e07edc7fef8b75a24db627daaf4019bc4a8", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "010b173c31ac18286eb49a9eb62f459b7f11bad873421e6a30d2d4011d2b0d3b", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "83da61a455112d391b3993f216e982be4697013bea2c20b941379a0c4fb1a019", "page/proposalTool.html": "f8363bb9f06941355ee1fd9f452f3ca6942fa7f56babe39e1b2c4346290bb174", "page/static/css/proposalTool.css": "ff41d0a1b3df800c9267b13ac5df75f19a0b7dad188e2d84802d219f18554a2f", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "8a07c37118d3ec6f9f5fb5d6eeb78600334b31c5d8df16fc9c66be6ea5c6284f"}''')
TARGET = json.loads(r'''{"package/implementationTypes.py": "2d82a1368f7fc9f633d986a6ab05d678c64359901a021b4ec00e71b586b77aaa", "package/rules.py": "32757ba7bac48f58f57c55fec2ca969ffe53f368ff7aa1a1ef016431b515b7b5", "page/static/css/proposalTool.css": "ba8b1fd36cd4bdcf76a9c0cfa3afb1302054096ac2406b0398301ae08cabea4a", "page/static/js/proposalTool.js": "53a6fa07520972fa613f86e286337c07925330e9c17d31cecee24a89ed649433"}''')
WRITE = json.loads(r'''["package/implementationTypes.py", "package/rules.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "ace642fd20702306", "changed": true, "target": "558ae8dee347f431"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('104')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"implementation types by base currency"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
