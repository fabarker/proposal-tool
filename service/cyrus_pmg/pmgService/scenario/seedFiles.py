"""The seed files: the repository as the files a new install starts from.

The first time the service opens a repository file that does not exist yet,
it fills it from files kept together in the project folder's resources (D302):

    resources/feeRates.csv              the fee card
    resources/products.csv              the product catalogue
    resources/sleeves.csv               the sleeves, edition by edition
    resources/sleeveRules.csv           where each edition applies
    resources/repositorySettings.json   every setting kept in the console -
                                        the implementation types, the asset
                                        class order, notices, conditions,
                                        overlays, the funding split, mandate
                                        codes, MAP benchmarks, restrictions
                                        and the rest - and the sleeves that
                                        are switched off for PWAs

write() puts the repository as it stands into those files, at the places a
new install reads them, so an install made from the project starts where this
one is now (D295). Each file is the shape its own loader reads: the catalogue
and the fee card as their console exports, the sleeves as sleeveTools
--export writes them, and the settings as one JSON file holding each setting
exactly as it is stored.

What the files do not carry: the record of changes, which a new install
starts for itself, and the proposal register, which holds client proposals
and never leaves the machine it was made on.

Loading. seedSettings() runs on every connection, before the fee card, the
catalogue and the library are loaded: a sleeve may sit under a type that only
the settings file holds, and a product name a group only the card prices. It
loads the file once, into a repository with nothing in it, and only then;
a repository already in use is marked and left as it is.
"""

from __future__ import annotations

import csv
import datetime
import io
import json
import os

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import PMGPTPolicy, PMGPTSleeve

from . import dbSession, feeCard, fees, products, sleeveRepo

SETTINGS_FILE = 'repositorySettings.json'
RULES_FILE = 'sleeveRules.csv'

#: the settings a seed file of their own carries: the fee card is loaded
#: from feeRates.csv, as it always has been
_OWN_FILE_KINDS = ('feeCard',)

_HERE = os.path.dirname(os.path.abspath(__file__))
#: the project folder, which the default seed paths are found from
_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..', '..', '..'))


def settingsPath() -> str:
    """The settings file read when a repository is first filled:
    SCENARIO_SETTINGS_SEED, else repositorySettings.json beside the sleeves'
    seed."""
    named = os.getenv('SCENARIO_SETTINGS_SEED', '')
    if named:
        return os.path.abspath(named)
    return os.path.join(os.path.dirname(sleeveRepo.seedPath()), SETTINGS_FILE)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _meta(conn, key):
    row = conn.execute('SELECT value FROM meta WHERE key = ?', (key,)).fetchone()
    return row[0] if row is not None else None


# ------------------------------------------------------------- writing ---

def targets() -> list:
    """(what, path) for each seed file, at the place an install with no
    settings of its own reads it."""
    sleevesDir = os.path.dirname(os.path.abspath(sleeveRepo._DEFAULT_SEED))
    return [('fee card', os.path.abspath(fees._DEFAULT_RATES)),
            ('catalogue', os.path.abspath(products._DEFAULT)),
            ('sleeves', os.path.abspath(sleeveRepo._DEFAULT_SEED)),
            ('rules', os.path.join(sleevesDir, RULES_FILE)),
            ('settings', os.path.join(sleevesDir, SETTINGS_FILE))]


def _csvText(rows) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator='\n').writerows(rows)
    return buf.getvalue()


def settingsBody() -> dict:
    """Every setting as stored, in a steady order, and the sleeves switched
    off: what repositorySettings.json holds."""
    with dbSession.transaction('library', write=False) as session:
        held = [{'kind': kind, 'scope': scope, 'body': json.loads(body)}
                for kind, scope, body in session.query(
                    PMGPTPolicy.kind, PMGPTPolicy.scope, PMGPTPolicy.body).order_by(
                    PMGPTPolicy.kind, PMGPTPolicy.scope)
                if kind not in _OWN_FILE_KINDS]
        off = [{'types': sleeveRepo.fileTypes(variant), 'category': category, 'sleeve': name,
                'edition': label}
               for variant, category, name, label in session.query(
                   PMGPTSleeve.variant, PMGPTSleeve.category, PMGPTSleeve.name, PMGPTSleeve.label).filter(
                   PMGPTSleeve.deletedAt == '', PMGPTSleeve.disabledAt != '').order_by(PMGPTSleeve.id)]
    return {'settings': held, 'sleevesSwitchedOff': off}


def _contents() -> list:
    """(what, path, text, count) for each file, all read before any is
    written."""
    paths = dict(targets())
    sleeves = sleeveRepo.exportRows()
    rules = sleeveRepo.exportRuleRows()
    catalogue = products.exportRows()
    card = feeCard.exportRows()
    settings = settingsBody()
    return [
        ('fee card', paths['fee card'], _csvText(card), len(card) - 1),
        ('catalogue', paths['catalogue'], _csvText(catalogue), len({r[0] for r in catalogue[1:]})),
        ('sleeves', paths['sleeves'],
         _csvText([sleeveRepo.SEED_COLUMNS_EDITIONS + [sleeveRepo.ALTERNATIVE_COLUMN]] + sleeves),
         len({r[:4] for r in sleeves})),
        ('rules', paths['rules'],
         _csvText([sleeveRepo.RULE_COLUMNS + [sleeveRepo.ENTITY_COLUMN]] + rules), len(rules)),
        ('settings', paths['settings'],
         json.dumps(settings, indent=1, ensure_ascii=False) + '\n', len(settings['settings'])),
    ]


def _replace(path, text) -> None:
    """Write *path* whole or not at all: a temporary file beside it, then a
    rename over it."""
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    temporary = path + '.writing'
    with open(temporary, 'w', newline='', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(temporary, path)


def write() -> dict:
    """Write every seed file from the repository as it stands. Returns what
    went where: each file's path within the project folder, what it holds and
    how many of it, and how many sleeves are switched off."""
    contents = _contents()
    for _, path, text, _ in contents:
        _replace(path, text)
    off = len(json.loads(contents[-1][2])['sleevesSwitchedOff'])
    return {'files': [{'what': what, 'path': os.path.relpath(path, _ROOT).replace(os.sep, '/'),
                       'count': count} for what, path, _, count in contents],
            'switchedOff': off, 'writtenAt': _now()}


# ------------------------------------------------------------- loading ---

def _read(path) -> dict:
    with open(path, encoding='utf-8-sig') as fh:
        body = json.load(fh)
    if not isinstance(body, dict) or not isinstance(body.get('settings', []), list):
        raise ValueError('it is not a settings file: it has no list of settings')
    return body


def _empty(conn) -> bool:
    """Nothing in the repository yet: no setting, product or sleeve, and the
    library never filled."""
    if _meta(conn, 'seededAt') is not None or _meta(conn, 'productsSeededAt') is not None:
        return False
    for table in ('policies', 'products', 'sleeves'):
        if conn.execute('SELECT 1 FROM {} LIMIT 1'.format(table)).fetchone() is not None:
            return False
    return True


def seedSettings(conn) -> bool:
    """Fill a new repository's settings from the settings file, once.
    True when settings were loaded. A repository already in use is marked
    and left alone; a new one with no file starts on the tool's defaults. A
    file that cannot be read stops the repository opening, with the reason:
    an install half set up is worse than one that says what is wrong.

    Race-safe the way the library's seed is (sleeveRepo._seedOnce): asked
    again inside a write transaction."""
    if _meta(conn, 'settingsSeededAt') is not None:
        return False
    conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    try:
        if _meta(conn, 'settingsSeededAt') is not None:
            conn.rollback()
            return False
        stamp = _now()
        path = settingsPath()
        loaded = []
        if _empty(conn) and os.path.exists(path):
            try:
                body = _read(path)
            except (OSError, ValueError) as exc:
                raise ValueError('The repository settings could not be loaded from {}: {}'
                                 .format(path, exc)) from exc
            note = 'Loaded from {}'.format(os.path.basename(path))
            for item in body.get('settings') or []:
                kind, scope = str(item.get('kind') or ''), str(item.get('scope') or '')
                if not kind or kind in _OWN_FILE_KINDS:
                    continue
                text = json.dumps(item.get('body'))
                conn.execute('INSERT OR IGNORE INTO policies (kind, scope, body, revision, '
                             'updatedBy, updatedAt) VALUES (?, ?, ?, 1, ?, ?)',
                             (kind, scope, text, 'seed', stamp))
                conn.execute('INSERT OR IGNORE INTO policyHistory (kind, scope, revision, action, '
                             'body, note, actor, at) VALUES (?, ?, 1, ?, ?, ?, ?, ?)',
                             (kind, scope, 'seeded', text, note, 'seed', stamp))
                loaded.append(kind)
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('settingsSeededAt', ?)", (stamp,))
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('settingsSeededFrom', ?)",
                     (path if loaded else '',))
        conn.commit()
        return bool(loaded)
    except Exception:
        conn.rollback()
        raise


def switchOff(conn, stamp) -> int:
    """Switch off, in a library just filled from its seed, the sleeves the
    settings file names - inside the library's own seed transaction, which
    commits. Only for a repository whose settings came from that file. The
    number switched off."""
    if not _meta(conn, 'settingsSeededFrom'):
        return 0
    path = settingsPath()
    if not os.path.exists(path):
        return 0
    wanted = {(e.get('types'), e.get('category'), e.get('sleeve'), e.get('edition') or '')
              for e in _read(path).get('sleevesSwitchedOff') or []}
    done = 0
    for row in conn.execute("SELECT id, variant, category, name, label FROM sleeves "
                            "WHERE deletedAt = '' AND disabledAt = ''").fetchall():
        if (sleeveRepo.fileTypes(row['variant']), row['category'], row['name'], row['label']) in wanted:
            conn.execute("UPDATE sleeves SET disabledBy = 'seed', disabledAt = ? WHERE id = ?",
                         (stamp, row['id']))
            conn.execute('INSERT INTO sleeveSwitches (sleeveId, action, variant, category, name, '
                         'label, actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (row['id'], 'disabled', row['variant'], row['category'], row['name'],
                          row['label'], 'seed', stamp))
            done += 1
    return done
