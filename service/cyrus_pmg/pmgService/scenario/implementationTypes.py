"""The implementation types, kept by an admin (D241).

A type was a line of code (sleeveRepo.VARIANTS) with three settings beside
it: the allocations it offers (rules.VARIANT_ALLOCATIONS), whether it leaves
real assets out (rules.VARIANTS_EXCLUDING_RE) and whether it asks for a
custodian (entities.CUSTODY_TYPES). They are data now, kept in the
repository's Models > Implementation Types page: each type its name, its
place in the selector, those three settings, whether PWAs are offered it,
and whether it has been removed.

- A NEW type starts with no sleeves and is not offered to PWAs: an admin
  builds or shares its sleeves in the repository, then offers it. Anything
  that holds every type - a mandate code group of All types, the default
  overlay rules and funding split - holds it from the start.
- A type NOT OFFERED is kept out of the PWA's selector; the repository still
  lists it, so its sleeves can be built.
- A REMOVED type is gone from the selector and the repository, kept so it
  can be put back. Its sleeves stay where they are: one only it held is
  hidden until it comes back; a shared one is offered under the rest, and
  drops it for good if saved meanwhile. A proposal delivered under it keeps
  its name; one still open on it is asked to choose another.
- A type's name is fixed once made (a rename is a code change, renames.py).
  The last type offered cannot be withdrawn or removed.

The three lists the code reads them through - sleeveRepo.VARIANTS (every
type not removed, in order), rules.VARIANT_ALLOCATIONS and
rules.VARIANTS_EXCLUDING_RE, entities.CUSTODY_TYPES - are filled in place
from what is saved, whenever the repository's file has moved (``sync``,
called as the file is opened), so every worker follows a change.

Storage: the ``policies`` and ``policyHistory`` tables (sleeveRepo) under the
kind 'implementationTypes' and the one scope '*': {types: [...]} in order.
Until the first save the types are the four that were in the code, at
revision 0.
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import threading

from .types import ValidationError

KIND = 'implementationTypes'
SCOPE = '*'
NOTE_MAX = 240
NAME_MAX = 60
TYPES_MAX = 40
#: the allocations a type may offer, in the order the selector shows them
ALLOCATIONS = ['Full', 'Core', 'ex-HFs', 'ex-Alts']
#: the types before the first save: the four that were in the code
SEED = [
    {'name': 'PMG Standard', 'allocations': ['Full', 'Core', 'ex-HFs', 'ex-Alts'],
     'excludesRealAssets': False, 'custodian': False},
    {'name': 'PMG ESG', 'allocations': ['ex-Alts', 'ex-HFs'], 'excludesRealAssets': True, 'custodian': True},
    {'name': 'US Onshore', 'allocations': ['ex-Alts'], 'excludesRealAssets': False, 'custodian': False},
    {'name': 'Irish Onshore', 'allocations': ['ex-Alts'], 'excludesRealAssets': False, 'custodian': False},
]
#: words a name may not be: the files' word for every type, and the
#: separator of a shared sleeve's types
_RESERVED = ('all',)
_SEP = '|'

_lock = threading.RLock()
_synced = None       # the file's stamp the lists were last filled from
_entry = None        # what was read then


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _text(value) -> str:
    return ' '.join(str(value if value is not None else '').split())


def _clean(t) -> dict:
    """A type as kept, every field in place."""
    return {'name': _text(t.get('name')),
            'allocations': [a for a in ALLOCATIONS if a in (t.get('allocations') or [])]
            if t.get('allocations') is not None else [],
            'excludesRealAssets': bool(t.get('excludesRealAssets')),
            'custodian': bool(t.get('custodian')),
            'offered': True if t.get('offered') is None else bool(t.get('offered')),
            'removed': bool(t.get('removed')),
            'createdBy': t.get('createdBy') or '', 'createdAt': t.get('createdAt') or ''}


def _seeded() -> dict:
    types = []
    for t in SEED:
        row = _clean(dict(t, offered=True))
        row['allocations'] = list(t['allocations'])      # the seed's own order
        types.append(row)
    return {'types': types, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}


def _fromRow(row) -> dict:
    body = json.loads(row['body'])
    types = []
    for t in body.get('types') or []:
        clean = _clean(t)
        # the order a saved type's allocations were given in stays
        clean['allocations'] = [a for a in (t.get('allocations') or []) if a in ALLOCATIONS]
        types.append(clean)
    return {'types': types, 'revision': row['revision'], 'updatedBy': row['updatedBy'],
            'updatedAt': row['updatedAt']}


def _readOn(conn) -> dict:
    try:
        row = conn.execute('SELECT * FROM policies WHERE kind = ? AND scope = ?', (KIND, SCOPE)).fetchone()
    except sqlite3.Error:
        return _seeded()
    return _fromRow(row) if row is not None else _seeded()


def _fill(entry) -> None:
    """Put *entry*'s types in the lists the code reads, in place."""
    from . import entities, rules, sleeveRepo
    live = [t for t in entry['types'] if not t['removed']]
    sleeveRepo.VARIANTS[:] = [t['name'] for t in live]
    rules.VARIANT_ALLOCATIONS.clear()
    rules.VARIANT_ALLOCATIONS.update({t['name']: list(t['allocations']) for t in live})
    rules.VARIANTS_EXCLUDING_RE[:] = [t['name'] for t in live if t['excludesRealAssets']]
    entities.CUSTODY_TYPES[:] = [t['name'] for t in live if t['custodian']]


def sync(force=False) -> dict:
    """Fill the lists from the repository's file where it has moved since
    they were last filled; the entry read. A read costs a stat while the
    file stays put."""
    global _synced, _entry
    from . import sleeveRepo
    path = sleeveRepo.dbPath()
    stamp = sleeveRepo.fileStamp(path)
    with _lock:
        if not force and _entry is not None and stamp == _synced:
            return _entry
        entry = None
        if stamp is not None:
            try:
                conn = sqlite3.connect('file:{}?mode=ro'.format(path), uri=True, timeout=10)
                conn.row_factory = sqlite3.Row
                try:
                    entry = _readOn(conn)
                finally:
                    conn.close()
            except sqlite3.Error:
                entry = None
        if entry is None:
            entry = _seeded()
        _fill(entry)
        _synced, _entry = stamp, entry
        return entry


def entries() -> list:
    """Every type, removed ones too, in order."""
    return [dict(t) for t in sync()['types']]


def names() -> list:
    """Every type not removed, in order: the repository's."""
    return [t['name'] for t in sync()['types'] if not t['removed']]


def offered() -> list:
    """The types a PWA is offered, in order."""
    return [t['name'] for t in sync()['types'] if not t['removed'] and t['offered']]


def isRemoved(name) -> bool:
    return any(t['name'] == name and t['removed'] for t in sync()['types'])


def describe() -> dict:
    """What the console is told: every type in order, with how many live
    sleeves each is offered under, and the revision."""
    from . import sleeveRepo
    entry = sync()
    conn = sleeveRepo.connection()
    try:
        rows = conn.execute("SELECT variant FROM sleeves WHERE deletedAt = ''").fetchall()
    finally:
        conn.close()
    counts = {}
    for row in rows:
        for name in str(row['variant'] or '').split(_SEP):
            if name:
                counts[name] = counts.get(name, 0) + 1
    return {'types': [dict(t, sleeves=counts.get(t['name'], 0)) for t in entry['types']],
            'allocations': list(ALLOCATIONS), 'revision': entry['revision'],
            'updatedBy': entry['updatedBy'], 'updatedAt': entry['updatedAt'],
            'seeded': entry['revision'] == 0}


def _check(types, before) -> list:
    if not isinstance(types, list) or not types:
        raise ValidationError('types', 'Send every type, in order.')
    if len(types) > TYPES_MAX:
        raise ValidationError('types', 'Keep to {} implementation types.'.format(TYPES_MAX))
    old = {t['name'].lower(): t for t in before['types']}
    seen, out = set(), []
    for raw in types:
        if not isinstance(raw, dict):
            raise ValidationError('types', 'Each type is a name with its settings.')
        t = _clean(raw)
        name = t['name']
        if not name:
            raise ValidationError('types', 'Every type needs a name.')
        if len(name) > NAME_MAX:
            raise ValidationError('types', '{} is longer than {} characters.'.format(name, NAME_MAX))
        if _SEP in name or name.lower() in _RESERVED:
            raise ValidationError('types', 'A type cannot be called {!r}: files use it for every type, '
                                           'and | separates a shared sleeve\'s types.'.format(name))
        if name.lower() in seen:
            raise ValidationError('types', 'Two types are called {}.'.format(name))
        seen.add(name.lower())
        was = old.get(name.lower())
        if was is not None and was['name'] != name:
            raise ValidationError('types', 'A type keeps its name: {} cannot become {}.'.format(was['name'], name))
        if not t['removed'] and not t['allocations']:
            raise ValidationError('types', '{} offers no allocation: tick at least one.'.format(name))
        t['createdBy'] = was['createdBy'] if was else ''
        t['createdAt'] = was['createdAt'] if was else ''
        if was is not None and set(was['allocations']) == set(t['allocations']):
            t['allocations'] = list(was['allocations'])      # the same, in the order it had
        out.append(t)
    for name, was in old.items():
        if name not in seen:
            raise ValidationError('types', '{} is missing: a type is removed, not left out.'.format(was['name']))
    if not any(t['offered'] and not t['removed'] and t['name'].lower() in old for t in out):
        raise ValidationError('types', 'At least one type must be offered to PWAs.')
    return out


def _changes(before, after) -> list:
    """What moved, in words."""
    old = {t['name']: t for t in before}
    words = []
    for t in after:
        was = old.get(t['name'])
        if was is None:
            words.append('{} added, not offered yet'.format(t['name']) if not t['offered'] else
                         '{} added'.format(t['name']))
            continue
        if was['removed'] != t['removed']:
            words.append('{} {}'.format(t['name'], 'removed' if t['removed'] else 'put back'))
        if was['offered'] != t['offered']:
            words.append('{} {}'.format(t['name'], 'offered to PWAs' if t['offered'] else 'no longer offered to PWAs'))
        if set(was['allocations']) != set(t['allocations']):
            words.append('{} offers {}'.format(t['name'], ', '.join(t['allocations']) or 'nothing'))
        if was['excludesRealAssets'] != t['excludesRealAssets']:
            words.append('{} {}'.format(t['name'], 'leaves real assets out' if t['excludesRealAssets']
                                        else 'no longer leaves real assets out'))
        if was['custodian'] != t['custodian']:
            words.append('{} {}'.format(t['name'], 'asks for a custodian' if t['custodian']
                                        else 'no longer asks for a custodian'))
    if [t['name'] for t in before if not t['removed']] != [t['name'] for t in after if not t['removed']] \
            and not any('added' in w or 'removed' in w or 'put back' in w for w in words):
        words.append('Order: ' + ', '.join(t['name'] for t in after if not t['removed']))
    return words


def save(types, base=None, user='', note='') -> dict:
    """Put *types* - every type, removed ones too, in order - in force, a new
    revision. *base* the revision the admin started from: one saved since
    is refused (409)."""
    from . import sleeveRepo
    note = _text(note)
    if len(note) > NOTE_MAX:
        raise ValidationError('note', 'Keep the note to {} characters.'.format(NOTE_MAX))
    conn = sleeveRepo.connection()
    try:
        with conn:
            before = _readOn(conn)
            if base is not None and int(base) != before['revision']:
                raise sleeveRepo.StaleError('types', 'Someone saved the implementation types since you opened '
                                                     'them. Reload to see theirs.')
            clean = _check(types, before)
            stamp = _now()
            known = {t['name'] for t in before['types']}
            for t in clean:
                if t['name'] not in known:
                    # a new type has no sleeves yet: not offered until an admin says
                    t['createdBy'], t['createdAt'] = user or '', stamp
                    t['offered'] = False
            words = _changes(before['types'], clean)
            if not words:
                raise ValidationError('types', 'That is what is in force already.')
            top = conn.execute('SELECT COALESCE(MAX(revision), 0) FROM policyHistory WHERE kind = ? '
                               'AND scope = ?', (KIND, SCOPE)).fetchone()[0]
            text = json.dumps({'types': clean})
            conn.execute('INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedBy, updatedAt) '
                         'VALUES (?, ?, ?, ?, ?, ?)', (KIND, SCOPE, text, top + 1, user or '', stamp))
            conn.execute('INSERT INTO policyHistory (kind, scope, revision, action, body, note, actor, at) '
                         'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (KIND, SCOPE, top + 1, 'updated', text, '; '.join(words) + ('. ' + note if note else ''),
                          user or '', stamp))
    finally:
        conn.close()
    sync(force=True)
    return describe()
