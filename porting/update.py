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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "70c066bd2bf89771bf8f24743c3ea735129e01e5673ca93181ec37791bcf6cfc", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/constructionConditions.py": "5d84a7166a49474b988b7ac18dec9047f870937f4bc05396449a4f74241e67a9", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "3e292b720da1aaa8449ab8d828d05175acc3f3bfb549bf803ba45efcb2d60ccd", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/exportLock.py": "62f50c2603151264d913ac6532df7c34172f1878c1efdddf41c999f96d47311b", "package/feeCard.py": "5534fc607bb0e0c138409fc14e7f32b0f1ee965f933a9b7e188ddb04793bf8e7", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "24ea6deb3c7a05c739ae4e6caf93f942dd6bf176eb4bd0f3b65eb820f157b7d8", "package/implementationTypes.py": "2d82a1368f7fc9f633d986a6ab05d678c64359901a021b4ec00e71b586b77aaa", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "1a410fe0af47fecb9eef28b58800bbb31294caf8d95ddc647809656aac7456ca", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "640ed13157093a0c71f8890c1cf274e62f7d49f2a0622179cfa85a8aa0bbcf51", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "341e975e47e35cd947b3dd65b5684841133b38edaa3a0e4cfc095555209df6d9", "package/proposalRegister.py": "762c0c93fd82789098122c5da7f14da00817bdd97e3078afb9bccb765eafbc47", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "7be36e494828fb6596acc0a11e1287d98d57dad66e9e7a6d81af4ed831a90a65", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "c83d24e3255a3062142cd06efd21f1066e9c8f5e44f438f235ce2775d23d49dc", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "aeedee5241f267b06ca7166d025b55d62db039d6af848e06f1656d2d7a235299", "package/sheetDoc.py": "1408d802fcdd809b32da47dc6b034a84a7a8f6a0865b1f094a5dc4b593243b44", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "864e617cb38c59510767d43cec26fb8a04e87233c9e71be7a9dd5c8767cf50ce", "page/proposalTool.html": "b4592f8aeae0d34fdfeff746470f55bcae4a2b1fd18d4ba8ee8a67ac4825b391", "page/static/css/proposalTool.css": "cb89058b72d8b0a39205fb5a71765b618e990f17b715861d18fce23c95fcbee5", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "f4c283e544da5ff3cb96053aeb7545e3a678bffc8763c926040e454095d5918f"}''')
TARGET = json.loads(r'''{"package/implementationTypes.py": "7323469529899108a385ca7ff142a676f367ef746d1c7751360e715a5afa0800", "package/renames.py": "a3ed4e821032aafa92c65ded1d3a47b475604066cf21c8b15cac0828bee92df4", "package/scenarioStore.py": "02b4ab28d7acc458c259657681b23b55093ecb358cd732fc39254d3bed3e9c26", "page/static/css/proposalTool.css": "dcbaddc5ad4465599d6e7c17db75a031d11544584344f6f44a8349e6ffe900ae", "page/static/js/proposalTool.js": "21a74f1965cf810e3750e3984a8b95a71298a2123d87ed8674fd84c671457a21"}''')
WRITE = json.loads(r'''["package/implementationTypes.py", "package/renames.py", "package/scenarioStore.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "35b1ccd298b67a1a", "changed": true, "target": "32d2e73f0836c969"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "constructionConditions": ["from", "cyrus_pmg.pmgService.scenario", "constructionConditions", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "exportLock": ["from", "cyrus_pmg.pmgService.scenario", "exportLock", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('109')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"an implementation type renamed from the repository"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
