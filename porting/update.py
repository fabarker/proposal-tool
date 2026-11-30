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
BASE = json.loads(r'''{"package/__init__.py": "d13f9cc8dde33a81a4df3f863ab9680bcae7d21a86d02a4e87c2b7490a666e1f", "package/accountRequests.py": "0660cdfd377550dbec93a3dfd7cf71e8339d17f8a3a0f8bb56617631f072babf", "package/advisors.py": "9b3b950a5b3d345c6dcddeb17e666a9834cb7543b7147d308331202064835180", "package/advisors.xlsx": "95db123b1ff9a8055a26705af4044c8dd40a84635a1ce2f5af5da19343469fb1", "package/assetClassOrder.py": "7e9b2c1af477d793c9ee0626158258c68905278f1746b0d0458820def59703fd", "package/assetEstimates.json": "8eeea1f1c14cf0b1369881df2b745e0820a7cada16645ae36030a6810bb1a5f9", "package/assetEstimates.py": "3f4738bdc9583e3d27761a513b05391554088a277100f5e9a0e991089c8e72a8", "package/bake.py": "392629c8ca7636f1fb45b71d9d60b33742146041d920623224cac53571840bfa", "package/bakedAdapter.py": "dbe73f522b121de5e5b5450ef8615c918a7577805a95e83769732a0e45252755", "package/csvText.py": "e08f8d719a838cc91246e687608b86e07e08b888ea58d323b68ef4de83c7ca3d", "package/customAccess.py": "44dab81cf3574c2f9875f77de3c85f14cdd05e9ac1809e407f29fd61c120d3d1", "package/customPortfolio.py": "f50c231add0dd1627831107dc6567c6b454b36b9952e68e1fb7bda6146ffbcdb", "package/customSleeves.py": "c3bf83add0c582558bf348ba3081a1df62c375e9dd866007ffa6ae527bd7c8eb", "package/entities.py": "442aafa01f56b8bf94ee3d95866c390263f1b51b16a70fad253128e152e08960", "package/feeCard.py": "343c6363c39679810fca4f1498ec3dbf8cbd76361ceccafb5d04723616a634d9", "package/feeRates.csv": "22ceeccb67e0f2cde08a10e7d9989e1ee6076dc811a70381676db9c9c952076d", "package/feeTools.py": "75654c95ec9ef8770517393df78a4c0a5e806dc23378ccae2a1c74ed421edd95", "package/fees.json": "370d27a15d69661d89c6041e005f91200ac73f0a12b73a43e709a3c3da28caad", "package/fees.py": "75e173df01b41481358257ab4e7f05f25f1b177006658ee1cdfaae61db974144", "package/fixturesAdapter.py": "ec7501805601226357435c297d2001d7c9216c45b2610f98e108c058fd070a94", "package/fontMetrics.py": "bd984b1c56f77eec18ad5cb9d2ef9371dd047806cb1f0179814320577c09b744", "package/fonts/GSSans-Bold.ttf": "f30f53070ae396c2a22fbe70f236946a13a6aeeb1ce3c2889e68812ee17d7693", "package/fonts/GSSans-Light.ttf": "6b270df7012edb2ef15c37c5c2be4a486038a45f201cf142ed0949b893e9690e", "package/fonts/GSSans-Regular.ttf": "40ad741ede6a44df7b26e28384f13e23f51548639d58787e9ddf2cc49f2f13e4", "package/fonts/GSSansCondensed-Bold.ttf": "06c8d9e929c4b68a23410fb05d62b88ed140d11d7d0fbd1a204375f706c9fc89", "package/fonts/GSSansCondensed-Regular.ttf": "df158dc273631a04cfeeac7e8d4fa9762b7ee4290572a8a444ce516218ab5c26", "package/fundingSplit.py": "7e0d39c670eb6683d75dd9e27e2927246b629a2d97725f9bbed4a6d0ce8f798e", "package/fxHedging.py": "9c5dc55ac8614e64f49144398cfd004c45c7a5b3e17cd554854dd5f6f8b29653", "package/houseFonts.py": "afe5e3c00a5601cc3088f996932a4a9226ec0def557a889078ab4e2cc1a602be", "package/houseTemplate.py": "af56daa303f714281019b08f4e60c6347e2d259b65203888a000249e3bc19d8c", "package/implementationTypes.py": "2d82a1368f7fc9f633d986a6ab05d678c64359901a021b4ec00e71b586b77aaa", "package/mandateCodes.py": "928a4a5cf6596f23bf15ec6df3de3c9ecb5cea2922f805836a20055441a609d1", "package/marketing.py": "6731d20f22b044de32892585cdf50a72b205f445251c327525d32a3bb9c525fe", "package/notices.py": "240dbbad53a5a3ed174ab6e8b6afad411d686f5d4f36db35ec0cb4ac43d05d90", "package/otherCharges.py": "2559db2093b8240638998f250e9c805461719319b9a2bcf4104878d6b7e81914", "package/overlayRules.py": "28f7f58859f55ab8a4032b6ef4ef05bf1eb4f48b263697298694bc10bd4abd69", "package/payloads.py": "3e62f31e9dc76a7095595013bb4026a155b939c0e8806b220f43869b8bfe39cd", "package/portfolioBenchmarks.py": "ebe9397b17e439914f706fad1e0a59fb7481f429f39c09e1584993eb24d295cb", "package/portfolio_weights.py": "4804d1fe11a7ebec8c15bfd9c51c788f2e9bc5688e40ac80d2cb051e785aecb9", "package/pptWriter.py": "649f3f07ceed21c4950990edb48f2703929e5bb9dceb3e427f29f4c2cf665847", "package/privateMarkets.py": "640e1397105e083812943eae67124e50915f6b74e5f5b95999690b9b75db2c01", "package/products.py": "ac7443da0f5ab1667d270d96442e0656ad521872f51bffb7991298c99fd0577c", "package/proposalRegister.py": "39ea41432bd3d83e41e48e6a6a084f8e2c9eb7fc352f74291e225d8a691374ea", "package/registry.py": "8714a3b1041b5c0d87fd94c5e540c62324b288c5e5d3a7d452320a10adae58b5", "package/renames.py": "219714438e2c93ed6cdc493b09d0dc074ec30e467929d7a16ce54e694fbe4da9", "package/repositoryFeed.py": "d56fd931ddebd5616b4bbfa7576f44e512f247e86b520f6cb4e7e9d435cbfcd1", "package/restrictions.py": "0d73b8ea7866bbf84416a65b10e915d3a4a0aed88bc14f8209d1d224a066533f", "package/rules.py": "32757ba7bac48f58f57c55fec2ca969ffe53f368ff7aa1a1ef016431b515b7b5", "package/saaKeys.py": "50038eff679f5834812930b0e142a26f039313d116718fe256215e1d52e16863", "package/scenarioPort.py": "92b3918327dd9c93b8e8d8d95583d4e059dacaa19990f2683c14271492ee6b13", "package/scenarioStore.py": "a22b3d4b6d082403445ed415f900ab61582eedb16a73a7d6643968dc4ead855e", "package/sheetDoc.py": "010b173c31ac18286eb49a9eb62f459b7f11bad873421e6a30d2d4011d2b0d3b", "package/sleeveRepo.py": "5bf1d42a1498d2fd2fe042e1ae636703e851bcd04e99bb745076d5384acf86f8", "package/sleeveRules.py": "087f7ad77fba37a0a1d0955a9078e50b92d97f4b3d3227dd0d5a4558b8425f2f", "package/sleeveTools.py": "f34beced7034b22a736f34dce335e8db74054499cf1aa4ee244ef0add8277ad3", "package/sleeves.py": "3489d09570a664f51fa6d472219d4eedff2c1e918f90c3661bf42bbc77ce371c", "package/types.py": "4a00b650ec251bc37f8dd75870e7bda94a1c6cb726027cf12c0f3b1a305f34e5", "package/universe.py": "7c379bfca46e9837d8849117059a6a502ecf501ba561ef0d9602c88bc25d4611", "package/workbook.py": "83da61a455112d391b3993f216e982be4697013bea2c20b941379a0c4fb1a019", "page/proposalTool.html": "f8363bb9f06941355ee1fd9f452f3ca6942fa7f56babe39e1b2c4346290bb174", "page/static/css/proposalTool.css": "ba8b1fd36cd4bdcf76a9c0cfa3afb1302054096ac2406b0398301ae08cabea4a", "page/static/fonts/goldman-sans-regular.woff2": "b179269bb1ad16de0f55b5ee817786bd8caf97f2acd1c845508daebc5b3b3a4d", "page/static/fonts/gs-sans-condensed-variable.woff2": "908d9f6f0b1a54696e8c5248e552a211a5eec1f0274ba4f03bd4c8e1a8f4c498", "page/static/fonts/gs-sans-variable.woff2": "874e4006d1d1f33326e3eaeb4139111655edf46a9fd94aa6de712b85fafba739", "page/static/fonts/roboto-medium.woff2": "3a0fd062d0e8a03061c589536ac7d11f51635d0ca7c626bd48e315bfb4a104c7", "page/static/fonts/roboto-regular.woff2": "77bfc801d1366174a49f7ec56426950a0b6ad749dadfa23f901a5e786500ef59", "page/static/js/proposalTool.js": "53a6fa07520972fa613f86e286337c07925330e9c17d31cecee24a89ed649433"}''')
TARGET = json.loads(r'''{"package/bakedAdapter.py": "63da8fad485e428949e7d90c7015f8ad093bbd7f5ceb005682217788da2bf8c5", "package/fxHedging.py": "87f4d151720f3da0e4cd2a41f719939200a8a3e3370a12d800c39e4527c0e7cf", "package/rules.py": "c08dc6b3659fe9dbf52a3c9441fc62b5a021893512e2ba824522e27403394496", "page/static/css/proposalTool.css": "da4d7777556f75273b5b14ffb95cb525246e73965dbdb6d7f017b67206d6a667", "page/static/js/proposalTool.js": "b02e13067c9b428f4c0ddaacd7edbee827928349958cefc9efecbfa859411a7c"}''')
WRITE = json.loads(r'''["package/bakedAdapter.py", "package/fxHedging.py", "package/rules.py", "page/static/css/proposalTool.css", "page/static/js/proposalTool.js"]''')
DELETE = json.loads(r'''[]''')
HOST_OWNED = json.loads(r'''["advisors.xlsx"]''')
BAKE = json.loads(r'''{"from": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'var', 'baked')", "to": "os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'var', 'baked')"}''')
ROUTER_BLOCK = json.loads(r'''{"base": "558ae8dee347f431", "changed": true, "target": "d75f5b12c1660414"}''')
ROUTER_DROP = json.loads(r'''[]''')
ROUTER_DROP_AFTER_BLANK = json.loads(r'''[]''')
NEEDS = json.loads(r'''{"APIRouter": ["from", "fastapi", "APIRouter", null], "AnalyticsError": ["from", "cyrus_pmg.pmgService.scenario.types", "AnalyticsError", null], "BasisInput": ["from", "cyrus_pmg.pmgService.scenario.types", "BasisInput", null], "Body": ["from", "fastapi", "Body", null], "Depends": ["from", "fastapi", "Depends", null], "JSONResponse": ["from", "fastapi.responses", "JSONResponse", null], "MandateInput": ["from", "cyrus_pmg.pmgService.scenario.types", "MandateInput", null], "PortfolioKey": ["from", "cyrus_pmg.pmgService.scenario.types", "PortfolioKey", null], "Request": ["from", "fastapi", "Request", null], "Response": ["from", "fastapi", "Response", null], "ScenarioNotFound": ["from", "cyrus_pmg.pmgService.scenario.types", "ScenarioNotFound", null], "ValidationError": ["from", "cyrus_pmg.pmgService.scenario.types", "ValidationError", null], "_otherCharges": ["from", "cyrus_pmg.pmgService.scenario", "otherCharges", "_otherCharges"], "accountRequests": ["from", "cyrus_pmg.pmgService.scenario", "accountRequests", null], "assetClassOrder": ["from", "cyrus_pmg.pmgService.scenario", "assetClassOrder", null], "customAccess": ["from", "cyrus_pmg.pmgService.scenario", "customAccess", null], "customPortfolio": ["from", "cyrus_pmg.pmgService.scenario", "customPortfolio", null], "customSleeves": ["from", "cyrus_pmg.pmgService.scenario", "customSleeves", null], "entities": ["from", "cyrus_pmg.pmgService.scenario", "entities", null], "exportFilename": ["from", "cyrus_pmg.pmgService.scenario.rules", "exportFilename", null], "feeCard": ["from", "cyrus_pmg.pmgService.scenario", "feeCard", null], "fees": ["from", "cyrus_pmg.pmgService.scenario", "fees", null], "fundingSplit": ["from", "cyrus_pmg.pmgService.scenario", "fundingSplit", null], "fxHedging": ["from", "cyrus_pmg.pmgService.scenario", "fxHedging", null], "getScenarioPort": ["from", "cyrus_pmg.pmgService.scenario.registry", "getScenarioPort", null], "implementationTypes": ["from", "cyrus_pmg.pmgService.scenario", "implementationTypes", null], "io": ["import", "io", null], "isAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "isAdmin", null], "json": ["import", "json", null], "mandateCodes": ["from", "cyrus_pmg.pmgService.scenario", "mandateCodes", null], "notices": ["from", "cyrus_pmg.pmgService.scenario", "notices", null], "overlayRules": ["from", "cyrus_pmg.pmgService.scenario", "overlayRules", null], "portfolioBenchmarks": ["from", "cyrus_pmg.pmgService.scenario", "portfolioBenchmarks", null], "privateMarkets": ["from", "cyrus_pmg.pmgService.scenario", "privateMarkets", null], "products": ["from", "cyrus_pmg.pmgService.scenario", "products", null], "proposalRegister": ["from", "cyrus_pmg.pmgService.scenario", "proposalRegister", null], "repositoryFeed": ["from", "cyrus_pmg.pmgService.scenario", "repositoryFeed", null], "requireAdmin": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAdmin", null], "requireAuth": ["from", "cyrus_pmg.pmgService.core.accessControl", "requireAuth", null], "restrictions": ["from", "cyrus_pmg.pmgService.scenario", "restrictions", null], "scenarioStore": ["from", "cyrus_pmg.pmgService.scenario", "scenarioStore", null], "sleeveExists": ["from", "cyrus_pmg.pmgService.scenario.sleeves", "sleeveExists", null], "sleeveRepo": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRepo", null], "sleeveRules": ["from", "cyrus_pmg.pmgService.scenario", "sleeveRules", null], "validateBasis": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateBasis", null], "validateCustomFees": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateCustomFees", null], "validateFeeLevel": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeLevel", null], "validateFeeSchedule": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateFeeSchedule", null], "validateKey": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateKey", null], "validateVariant": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariant", null], "validateVariantCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "validateVariantCurrency", null], "variantOffersCurrency": ["from", "cyrus_pmg.pmgService.scenario.rules", "variantOffersCurrency", null], "zipfile": ["import", "zipfile", null]}''')
#: history notes an earlier version wrote, and how they read now
NOTES = json.loads(r'''[]''')
ROUTES = int('103')
#: what this update carries, and a short id from the files it writes, so each
#: run says which update it is
TITLE = json.loads(r'''"implementation categories in the allocation table's order, FX Hedging as policy cards"''')
UPDATE_ID = hashlib.sha256(json.dumps(TARGET, sort_keys=True).encode('ascii')).hexdigest()[:8]
PAYLOAD = """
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
"""

if __name__ == '__main__':
    sys.exit(main())
