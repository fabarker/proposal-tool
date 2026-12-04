"""The implementation types, kept by an admin (D241).

A type was a line of code (sleeveRepo.VARIANTS) with three settings beside
it: the allocations it offers (rules.VARIANT_ALLOCATIONS), whether it leaves
real assets out (rules.VARIANTS_EXCLUDING_RE) and whether it asks for a
custodian (entities.CUSTODY_TYPES). They are data now, kept in the
repository's Models > Implementation Types page: each type its name, its
place in the selector, those three settings, the base currencies it is
offered in (D259), whether PWAs are offered it, and whether it has been
removed.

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
- A type is offered in EVERY base currency unless an admin names the ones
  it is for (D259): UK Tax-Efficient in GBP alone, say. Kept as a list, and
  an empty one is every currency, those the strategic universe adds later
  too. A PWA is offered the type only in a scenario of one of its
  currencies; the service refuses it in any other; and a scenario moving to
  a currency its type is not offered in chooses another type with the move.
- A type is RENAMED on its own, not with a save of the list (D287,
  ``rename``): everywhere its name is stored - the sleeves offered under it
  and their history, the settings kept for it (its overlay rules and funding
  split), the mandate code groups that name it, the proposal register - takes
  the new name at once, and the old one is kept here, so anything that still
  says it, a sleeve file or a saved scenario, is read as the new
  (``renames.current``). A name another type has had is not given again.
  The last type offered cannot be withdrawn or removed.

The lists the code reads them through - sleeveRepo.VARIANTS (every type
not removed, in order), rules.VARIANT_ALLOCATIONS,
rules.VARIANTS_EXCLUDING_RE and rules.VARIANT_CURRENCIES,
entities.CUSTODY_TYPES - are filled in place
from what is saved, whenever the repository's file has moved (``sync``,
called as the file is opened), so every worker follows a change.

Storage: the ``policies`` and ``policyHistory`` tables (sleeveRepo) under the
kind 'implementationTypes' and the one scope '*': {types: [...], renamed:
{old: new}}, the types in order.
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
_shape = None        # the live types' names and allocations the lists were last filled with


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _text(value) -> str:
    return ' '.join(str(value if value is not None else '').split())


def _codes(value) -> list:
    """Currency codes, upper case, each once, in the order given."""
    out = []
    for code in value if isinstance(value, (list, tuple)) else []:
        code = _text(code).upper()
        if code and code not in out:
            out.append(code)
    return out


def baseCurrencies() -> list:
    """The base currencies a scenario may be in: the strategic universe's,
    in its order. None where the universe cannot be read."""
    from . import rules
    try:
        return list(rules._derived()['CURRENCIES'])
    except Exception:
        return None


def _clean(t) -> dict:
    """A type as kept, every field in place."""
    return {'name': _text(t.get('name')),
            'allocations': [a for a in ALLOCATIONS if a in (t.get('allocations') or [])]
            if t.get('allocations') is not None else [],
            'excludesRealAssets': bool(t.get('excludesRealAssets')),
            'custodian': bool(t.get('custodian')),
            # the base currencies it is offered in; none named, every one (D259)
            'currencies': _codes(t.get('currencies')),
            'offered': True if t.get('offered') is None else bool(t.get('offered')),
            'removed': bool(t.get('removed')),
            'createdBy': t.get('createdBy') or '', 'createdAt': t.get('createdAt') or ''}


def _seeded() -> dict:
    types = []
    for t in SEED:
        row = _clean(dict(t, offered=True))
        row['allocations'] = list(t['allocations'])      # the seed's own order
        types.append(row)
    return {'types': types, 'renamed': {}, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}


def _fromRow(row) -> dict:
    body = json.loads(row['body'])
    types = []
    for t in body.get('types') or []:
        clean = _clean(t)
        # the order a saved type's allocations were given in stays
        clean['allocations'] = [a for a in (t.get('allocations') or []) if a in ALLOCATIONS]
        types.append(clean)
    renamed = body.get('renamed') if isinstance(body.get('renamed'), dict) else {}
    return {'types': types, 'renamed': {str(k): str(v) for k, v in renamed.items()},
            'revision': row['revision'], 'updatedBy': row['updatedBy'], 'updatedAt': row['updatedAt']}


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
    rules.VARIANT_CURRENCIES.clear()
    rules.VARIANT_CURRENCIES.update({t['name']: list(t['currencies']) for t in live if t['currencies']})
    # the mandate codes' portfolios on offer are kept from the types: worked
    # out again when a type comes, goes, is renamed or offers other allocations
    global _shape
    shape = tuple((t['name'], tuple(t['allocations']), t['excludesRealAssets']) for t in live)
    if shape != _shape:
        from . import mandateCodes
        mandateCodes._offered.cache_clear()
        _shape = shape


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


def renamed() -> dict:
    """The types renamed here (D287): each old name -> the name it goes by
    now."""
    return dict(sync().get('renamed') or {})


def _formerOf(name, entry):
    """The type *name* was a name of, by the name it goes by now - here
    (D287) or in the code (D235) - or None."""
    from . import renames
    gone = {k.lower(): v for k, v in renames.RENAMED.items()}
    gone.update({k.lower(): v for k, v in (entry.get('renamed') or {}).items()})
    now = gone.get(name.lower())
    if now is None:
        return None
    return (entry.get('renamed') or {}).get(now, now)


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
    known = baseCurrencies()
    if known is None:
        known = sorted({c for t in entry['types'] for c in t['currencies']})
    return {'types': [dict(t, sleeves=counts.get(t['name'], 0)) for t in entry['types']],
            'allocations': list(ALLOCATIONS),
            # what a type's base currencies are ticked from (D259)
            'currencies': known, 'revision': entry['revision'],
            'updatedBy': entry['updatedBy'], 'updatedAt': entry['updatedAt'],
            'seeded': entry['revision'] == 0}


def _check(types, before) -> list:
    if not isinstance(types, list) or not types:
        raise ValidationError('types', 'Send every type, in order.')
    if len(types) > TYPES_MAX:
        raise ValidationError('types', 'Keep to {} implementation types.'.format(TYPES_MAX))
    old = {t['name'].lower(): t for t in before['types']}
    known = baseCurrencies()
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
            raise ValidationError('types', 'A type keeps its name: {} cannot become {}. Rename it on its own.'
                                  .format(was['name'], name))
        if was is None and _formerOf(name, before) is not None:
            raise ValidationError('types', '{} was a name of {}: choose another, so nothing that still says it '
                                           'is read as the wrong type.'.format(name, _formerOf(name, before)))
        if not t['removed'] and not t['allocations']:
            raise ValidationError('types', '{} offers no allocation: tick at least one.'.format(name))
        if t['currencies'] and known is not None:
            # in the universe's order; every one of them is every currency (D259)
            named = t['currencies']
            t['currencies'] = [c for c in known if c in named]
            if not t['currencies']:
                raise ValidationError('types', '{} is offered in no base currency: tick at least one.'
                                      .format(name))
            if len(t['currencies']) == len(known):
                t['currencies'] = []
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
        if was['currencies'] != t['currencies']:
            words.append('{} offered in {}'.format(t['name'], currencyWords(t['currencies']) + ' only'
                                                    if t['currencies'] else 'every base currency'))
    if [t['name'] for t in before if not t['removed']] != [t['name'] for t in after if not t['removed']] \
            and not any('added' in w or 'removed' in w or 'put back' in w for w in words):
        words.append('Order: ' + ', '.join(t['name'] for t in after if not t['removed']))
    return words


def currencyWords(codes) -> str:
    """*GBP*, *GBP and EUR*, *USD, GBP and EUR*."""
    codes = list(codes)
    return codes[0] if len(codes) == 1 else ', '.join(codes[:-1]) + ' and ' + codes[-1]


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
            text = json.dumps({'types': clean, 'renamed': before['renamed']})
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


# ------------------------------------------------------------ a rename ---

#: the setting whose stored body names types: the mandate code groups
_NAMED_IN_BODY = 'mandateCodes'


def _mandateBody(text, old, new):
    """A mandate codes body with *old* renamed: each group's types, and the
    portfolio cells a revision from before groups kept codes by."""
    from . import renames
    try:
        body = json.loads(text)
    except (TypeError, ValueError):
        return text
    if not isinstance(body, dict):
        return text
    for group in body.get('groups') or []:
        if isinstance(group, dict) and isinstance(group.get('types'), list):
            group['types'] = [new if t == old else t for t in group['types']]
    for key in ('codes', 'given'):
        if isinstance(body.get(key), dict):
            body[key] = {renames.inTypes(k, old, new): v for k, v in body[key].items()}
    again = json.dumps(body, separators=(',', ':'))
    return again if json.loads(again) != json.loads(text) else text


def _renameStored(conn, old, new) -> int:
    """Every place the repository's file stores *old* as a type, renamed:
    the sleeves offered under it, their history and their switches; the
    settings kept for it (a scope of its own: overlay rules, funding split);
    the mandate code groups. Inside the caller's transaction. How many
    values changed."""
    from . import renames
    changed = 0
    for table, key in (('sleeves', 'id'), ('sleeveHistory', 'id'), ('sleeveSwitches', 'id')):
        rows = conn.execute('SELECT {k}, variant FROM {t} WHERE instr(variant, ?) > 0'.format(k=key, t=table),
                            (old,)).fetchall()
        for row in rows:
            now = renames.inTypes(row['variant'], old, new)
            if now != row['variant']:
                conn.execute('UPDATE {t} SET variant = ? WHERE {k} = ?'.format(k=key, t=table), (now, row[key]))
                changed += 1
    for table in ('policies', 'policyHistory'):
        changed += conn.execute('UPDATE {} SET scope = ? WHERE scope = ?'.format(table), (new, old)).rowcount
    rows = conn.execute('SELECT scope, body FROM policies WHERE kind = ?', (_NAMED_IN_BODY,)).fetchall()
    for row in rows:
        now = _mandateBody(row['body'], old, new)
        if now != row['body']:
            conn.execute('UPDATE policies SET body = ? WHERE kind = ? AND scope = ?',
                         (now, _NAMED_IN_BODY, row['scope']))
            changed += 1
    rows = conn.execute('SELECT id, body FROM policyHistory WHERE kind = ?', (_NAMED_IN_BODY,)).fetchall()
    for row in rows:
        now = _mandateBody(row['body'], old, new)
        if now != row['body']:
            conn.execute('UPDATE policyHistory SET body = ? WHERE id = ?', (now, row['id']))
            changed += 1
    return changed


def _renameRegister(old, new) -> int:
    """The proposals the register holds under *old*, under *new*: the
    register's type, which its filters and the account opening requests
    read. What was delivered - the files - is as it was."""
    from . import proposalRegister, renames
    conn = proposalRegister._connect()
    try:
        with conn:
            rows = conn.execute('SELECT proposalId, variant FROM proposals WHERE instr(variant, ?) > 0',
                                (old,)).fetchall()
            changed = 0
            for row in rows:
                now = renames.inTypes(row['variant'], old, new)
                if now != row['variant']:
                    conn.execute('UPDATE proposals SET variant = ? WHERE proposalId = ?', (now, row['proposalId']))
                    changed += 1
            return changed
    finally:
        conn.close()


def rename(old, new, base=None, user='', note='') -> dict:
    """Give the type *old* the name *new* (D287), everywhere it is stored,
    as a new revision of the types. *base* the revision the admin started
    from: one saved since is refused (409)."""
    from . import sleeveRepo
    note = _text(note)
    if len(note) > NOTE_MAX:
        raise ValidationError('note', 'Keep the note to {} characters.'.format(NOTE_MAX))
    old, new = _text(old), _text(new)
    if not new:
        raise ValidationError('name', 'Give the type its new name.')
    if len(new) > NAME_MAX:
        raise ValidationError('name', 'Keep the name to {} characters.'.format(NAME_MAX))
    if _SEP in new or new.lower() in _RESERVED:
        raise ValidationError('name', 'A type cannot be called {!r}: files use it for every type, '
                                      'and | separates a shared sleeve\'s types.'.format(new))
    conn = sleeveRepo.connection()
    try:
        with conn:
            before = _readOn(conn)
            if base is not None and int(base) != before['revision']:
                raise sleeveRepo.StaleError('types', 'Someone saved the implementation types since you opened '
                                                     'them. Reload to see theirs.')
            held = next((t for t in before['types'] if t['name'] == old), None)
            if held is None:
                raise ValidationError('name', 'There is no implementation type called {}.'.format(old))
            if new == old:
                raise ValidationError('name', '{} is its name already.'.format(old))
            other = next((t for t in before['types'] if t['name'].lower() == new.lower() and t is not held), None)
            if other is not None:
                raise ValidationError('name', 'There is a type called {} already{}.'.format(
                    other['name'], ', removed' if other['removed'] else ''))
            former = _formerOf(new, before)
            if former is not None and former != old:
                raise ValidationError('name', '{} was a name of {}: choose another, so nothing that still says '
                                              'it is read as the wrong type.'.format(new, former))
            types = [dict(t, name=new) if t is held else dict(t) for t in before['types']]
            # what each old name goes by now: the type's former names follow
            # it, and a name it is given back is no longer a former one
            renamedNow = {k: (new if v == old else v) for k, v in before['renamed'].items() if k != new}
            renamedNow[old] = new
            _renameStored(conn, old, new)
            stamp = _now()
            top = conn.execute('SELECT COALESCE(MAX(revision), 0) FROM policyHistory WHERE kind = ? '
                               'AND scope = ?', (KIND, SCOPE)).fetchone()[0]
            text = json.dumps({'types': types, 'renamed': renamedNow})
            conn.execute('INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedBy, updatedAt) '
                         'VALUES (?, ?, ?, ?, ?, ?)', (KIND, SCOPE, text, top + 1, user or '', stamp))
            conn.execute('INSERT INTO policyHistory (kind, scope, revision, action, body, note, actor, at) '
                         'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (KIND, SCOPE, top + 1, 'renamed', text,
                          '{} renamed {}'.format(old, new) + ('. ' + note if note else ''), user or '', stamp))
    finally:
        conn.close()
    sync(force=True)
    _renameRegister(old, new)
    return describe()
