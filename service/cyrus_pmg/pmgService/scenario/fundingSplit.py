"""The private-markets funding split, held in the repository (D148).

A private-markets commitment is called over years. Until it is, the money
earmarked for it is held in other categories, and this module says which and
in what proportion: a short list of DESTINATIONS, each a category and a
weight in percent, the weights adding up to exactly 100. D136 wrote it as a
constant in rules.py, a third Investment Grade Fixed Income and two thirds
Public Equity. It is now a repository setting the desk changes in the
console, with a note, a history and a restore, like a sleeve.

Scopes. The default split (scope '*') applies to every implementation type. A
type may carry an OVERRIDE of its own, which then applies to it alone;
removing the override puts the type back on the default split. None is set on
first open.

Weights. Percentages with at most four decimal places, each above zero,
adding up to exactly 100.0000. Four places lets a third be written as
33.3333, so the seeded default split, 33.3333 and 66.6667, reproduces D136's
thirds to within a millionth of a percentage point, which no printed figure
can show.

Destinations. A category every private-markets book holds (the recommendation
the desk took, proposals/allocation-rules-and-funding-split.html §7):
otherwise a book without it would have nowhere to put its share. Judged
against the strategic universe as loaded, so it moves with the data - today
Investment Grade Fixed Income, Other Fixed Income and Public Equity, each held
by all 112 private-markets books, and not Hedge Funds, held by 56. The private
categories themselves and the two automatic categories are never destinations.

Storage. Two tables in the repository's own file (sleeveRepo, schema
revision 4): ``PMGPTPolicy`` holds the split in force per scope, and
``PMGPTPolicyHistory`` one append-only row per revision - the split in full, the
note, who and when. A restore adds a revision; nothing is rewritten. The
default split is seeded, once, the first time anything reads it: a *baseline*
revision recording D136's thirds, so an upgrade changes no figure.

Reads open a session per call, like the sleeves: the split is read when
a model or a schema is built, a handful of rows, and a save from one admin is
seen by the next request from anyone - which is decision 5: a change reaches
scenarios in progress at once. A delivered proposal keeps the split it was
built with; the register records it (proposalRegister, schema 4).
"""

from __future__ import annotations

import contextlib
import datetime
import json
import threading

from . import dbSession, policyStore, sleeveRepo, universe
from .types import ValidationError

KIND = 'funding'
HOUSE = '*'
PLACES = 4
MAX_DESTINATIONS = 3
_SCALE = 10 ** PLACES
_WHOLE = 100 * _SCALE

#: D136's thirds, as percentages to four places: what the default split is
#: seeded with, and what it was before this module existed
BASELINE = [('Investment Grade Fixed Income', 33.3333), ('Public Equity', 66.6667)]

ACTIONS = ['baseline', 'updated', 'reverted', 'removed']

_lock = threading.Lock()
_eligibleCache = None        # (universe generation, [entries])
_splitsCache = None          # (the file's stamp, {scope: entry}) - every split on the file


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


# ----------------------------------------------------------- eligibility ---

def _privateCategories() -> set:
    from .rules import SLEEVE_GROUPS
    return {c for g in SLEEVE_GROUPS for c in g['categories']}


def eligible() -> list:
    """Every category a split could name, in the universe's order, with how
    many of the private-markets books hold it: ``{category, heldBy, of,
    eligible}``. A category is eligible when every private-markets book holds
    it. Cached against the universe's generation."""
    global _eligibleCache
    generation = universe.generation()
    with _lock:
        if _eligibleCache is not None and _eligibleCache[0] == generation:
            return [dict(e) for e in _eligibleCache[1]]
    from .rules import AUTO_SLEEVE_CATEGORIES, categoriesInUniverseOrder
    private = _privateCategories()
    books, held = 0, {}
    for key in universe.keys():
        rows = universe.categoryRows(key)
        holds = {r['name'] for r in rows if float(r.get('weightPct') or 0.0) > 0}
        if not holds & private:
            continue
        books += 1
        for name in holds:
            held[name] = held.get(name, 0) + 1
    out = []
    for name in categoriesInUniverseOrder():
        if name in private or name in AUTO_SLEEVE_CATEGORIES:
            continue
        count = held.get(name, 0)
        out.append({'category': name, 'heldBy': count, 'of': books,
                    'eligible': books > 0 and count == books})
    with _lock:
        _eligibleCache = (generation, [dict(e) for e in out])
    return out


# ------------------------------------------------------------ validation ---

def _places(value: float) -> bool:
    """Whether *value* has at most PLACES decimal places."""
    return abs(value * _SCALE - round(value * _SCALE)) < 1e-6


def normalise(destinations) -> list:
    """The canonical form of a split, ``[{category, weightPct}]`` in the
    order given, or a ValidationError naming ``destinations``."""
    if not isinstance(destinations, (list, tuple)) or not destinations:
        raise ValidationError('destinations', 'Name at least one category to hold the money.')
    if len(destinations) > MAX_DESTINATIONS:
        raise ValidationError('destinations', 'At most {} categories can hold the money.'.format(
            MAX_DESTINATIONS))
    known = {e['category']: e for e in eligible()}
    private = _privateCategories()
    out, seen, units = [], set(), 0
    for position, entry in enumerate(destinations, start=1):
        if not isinstance(entry, dict):
            raise ValidationError('destinations', 'Destination {} is not a category and a weight.'
                                  .format(position))
        name = str(entry.get('category') or '').strip()
        if not name:
            raise ValidationError('destinations', 'Destination {} names no category.'.format(position))
        if name in seen:
            raise ValidationError('destinations', '{} is named twice.'.format(name))
        seen.add(name)
        if name in private:
            raise ValidationError('destinations', '{} is where the commitment goes; it cannot also '
                                  'hold it until it is called.'.format(name))
        if name not in known:
            raise ValidationError('destinations', '{} is not a category the strategic portfolios hold.'
                                  .format(name))
        if not known[name]['eligible']:
            e = known[name]
            raise ValidationError(
                'destinations', '{} is held by only {} of the {} private-markets portfolios; the other {} '
                'would have nowhere to put its share.'.format(name, e['heldBy'], e['of'],
                                                                e['of'] - e['heldBy']))
        if isinstance(entry.get('weightPct'), bool):
            raise ValidationError('destinations', 'Give {} a weight in percent.'.format(name))
        try:
            weight = float(entry.get('weightPct'))
        except (TypeError, ValueError):
            raise ValidationError('destinations', 'Give {} a weight in percent.'.format(name))
        if not weight > 0:
            raise ValidationError('destinations', "{}'s weight must be above zero.".format(name))
        if weight > 100:
            raise ValidationError('destinations', "{}'s weight is over 100%.".format(name))
        if not _places(weight):
            raise ValidationError('destinations', "{}'s weight has more than {} decimal places."
                                  .format(name, PLACES))
        units += int(round(weight * _SCALE))
        out.append({'category': name, 'weightPct': round(weight, PLACES)})
    if units != _WHOLE:
        raise ValidationError('destinations', 'The weights add up to {:.{p}f}%; they must add up '
                              'to exactly 100%.'.format(units / _SCALE, p=PLACES))
    return out


def _scope(scope) -> str:
    if scope is not None and not isinstance(scope, str):
        raise ValidationError('scope', 'Name the scope: the default split or an implementation type.')
    scope = (scope or '').strip()
    if scope == HOUSE:
        return HOUSE
    if scope not in sleeveRepo.VARIANTS:
        raise ValidationError('scope', 'Unknown implementation type {!r}.'.format(scope))
    return scope


def _note(note) -> str:
    if note is not None and not isinstance(note, str):
        raise ValidationError('note', 'Say why, in words: every change to the split carries a note.')
    note = (note or '').strip()
    if not note:
        raise ValidationError('note', 'Say why: every change to the split carries a note.')
    return note


# --------------------------------------------------------------- storage ---

def _row(session, scope):
    return policyStore.row(session, KIND, scope)


def _seedHouse() -> None:
    """The default split's baseline, once - race-safe the way the library's
    seed is: asked again inside a write transaction."""
    with dbSession.transaction('library') as session:
        if _row(session, HOUSE) is None:
            policyStore.write(
                session, KIND, HOUSE, json.dumps([{'category': c, 'weightPct': w} for c, w in BASELINE]),
                'baseline',
                'The original split: a third in Investment Grade Fixed Income, two thirds in Public Equity',
                'system', _now())


@contextlib.contextmanager
def _session(write=False):
    """A session on the library with the default split's baseline in place:
    written first, in a transaction of its own, where it is not there yet."""
    with dbSession.transaction('library', write=write) as session:
        if _row(session, HOUSE) is not None:
            yield session
            return
    _seedHouse()
    with dbSession.transaction('library', write=write) as session:
        yield session


def _entry(row, inherited=False) -> dict:
    return {'scope': row['scope'], 'revision': row['revision'],
            'destinations': json.loads(row['body']), 'updatedBy': row['updatedBy'],
            'updatedAt': row['updatedAt'], 'inherited': inherited}


def _splits() -> dict:
    """Every split in the library by scope, from memory while the library
    has not changed (its stamp, which every committed write moves): the
    schema asks on every open and every mandate change, so it reads the
    library as it stands, not through the session that checks the schema and
    every seed. A library without the default split yet goes the full way,
    which writes it."""
    global _splitsCache
    stamp = dbSession.changeStamp()
    with _lock:
        if stamp is not None and _splitsCache is not None and _splitsCache[0] == stamp:
            return _splitsCache[1]
    found = None
    if stamp is not None:
        with dbSession.reading('library') as session:
            if session is not None:
                try:
                    found = {r['scope']: _entry(r) for r in policyStore.rows(session, KIND)}
                except Exception:              # noqa: BLE001 - read again the full way
                    found = None
    if not found or HOUSE not in found:
        with _session() as session:
            stamp = dbSession.changeStamp()
            found = {r['scope']: _entry(r) for r in policyStore.rows(session, KIND)}
    with _lock:
        _splitsCache = (stamp, found)
    return found


def current(variant=None) -> dict:
    """The split in force for *variant*: its override, or the default split
    (``inherited`` True). No variant means the default split."""
    splits = _splits()
    entry = splits.get(variant) if variant and variant != HOUSE else None
    entry = dict(entry or splits[HOUSE], inherited=entry is None and bool(variant) and variant != HOUSE)
    entry['destinations'] = [dict(d) for d in entry['destinations']]
    return entry


def shares(variant=None) -> list:
    """The split in force as ``[(category, share)]``, shares as fractions:
    what the initial allocation parks the commitment by."""
    return [(d['category'], d['weightPct'] / 100.0) for d in current(variant)['destinations']]


def summary(variant=None) -> dict:
    """What a delivered proposal records of the split it was built with."""
    entry = current(variant)
    return {'scope': entry['scope'], 'revision': entry['revision'],
            'destinations': entry['destinations']}


def describe() -> dict:
    """Everything the console shows: the default split, every override, the
    categories and whether each may hold the money, and the types."""
    with _session() as session:
        byScope = {r['scope']: _entry(r) for r in policyStore.rows(session, KIND)}
    return {'house': byScope.get(HOUSE),
            'overrides': {s: e for s, e in byScope.items() if s != HOUSE},
            'variants': list(sleeveRepo.VARIANTS), 'eligible': eligible(),
            'places': PLACES, 'maxDestinations': MAX_DESTINATIONS}


def history(scope) -> list:
    """Every revision of one scope's split, newest first."""
    scope = _scope(scope)
    with _session() as session:
        rows = policyStore.history(session, KIND, scope)
    return [{'scope': r['scope'], 'revision': r['revision'], 'action': r['action'],
             'destinations': json.loads(r['body']) if r['body'] else None,
             'note': r['note'], 'actor': r['actor'], 'at': r['at']} for r in reversed(rows)]


def _write(session, scope, destinations, action, note, user) -> None:
    """Put *destinations* in force for *scope* as a new revision."""
    policyStore.write(session, KIND, scope, json.dumps(destinations), action, note, user, _now())


def save(scope, destinations, note, user='') -> dict:
    """Put a new split in force for *scope* ('*' or a type). Refused, naming
    the field, when the split is invalid, the note is missing, or nothing
    would change."""
    scope = _scope(scope)
    cleaned = normalise(destinations)
    note = _note(note)
    with _session(write=True) as session:
        existing = _row(session, scope)
        if existing is not None and json.loads(existing['body']) == cleaned:
            raise ValidationError('destinations', 'That is the split already in force.')
        _write(session, scope, cleaned, 'updated', note, user)
        return _entry(_row(session, scope))


def removeOverride(scope, note, user='') -> dict:
    """Put *scope* back on the default split. The override's revisions stay on
    the record, closed by a *removed* revision."""
    scope = _scope(scope)
    if scope == HOUSE:
        raise ValidationError('scope', 'The default split cannot be removed, only changed.')
    note = _note(note)
    with _session(write=True) as session:
        if _row(session, scope) is None:
            raise ValidationError('scope', '{} has no override to remove.'.format(scope))
        top = policyStore.top(session, KIND, scope)
        policyStore.remove(session, KIND, scope)
        policyStore.record(session, KIND, scope, top + 1, 'removed', '', note, user, _now())
        return _entry(_row(session, HOUSE), inherited=True)


def revert(scope, revision, note, user='') -> dict:
    """Put an earlier revision of *scope*'s split back in force, as a new
    revision - the restore is itself on the record."""
    scope = _scope(scope)
    note = _note(note)
    with _session(write=True) as session:
        row = policyStore.revision(session, KIND, scope, int(revision))
        if row is None:
            raise ValidationError('revision', 'There is no revision {} of this split.'.format(
                revision))
        if not row['body']:
            raise ValidationError('revision', 'Revision {} removed the override; there is '
                                  'no split in it to restore.'.format(revision))
        # re-validated: the universe may have moved since it was saved
        cleaned = normalise(json.loads(row['body']))
        existing = _row(session, scope)
        if existing is not None and json.loads(existing['body']) == cleaned:
            raise ValidationError('revision', 'That split is already in force.')
        _write(session, scope, cleaned, 'reverted', note, user)
        return _entry(_row(session, scope))
