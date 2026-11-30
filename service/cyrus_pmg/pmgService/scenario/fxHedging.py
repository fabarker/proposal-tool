"""The FX hedging a proposal's deck states (D244).

The deck's Defining the Mandate slide says how much of each asset group's
currency exposure is hedged: fixed income, equities, hedge funds and private
assets, each a percentage that follows the proposal's hedging policy. The
table is the desk's, kept by an admin in the repository (Proposals > FX
Hedging), every save a revision:

    policy              fixed income  equities  hedge funds  private assets
    Hedged                  100          100        100            0
    ISG Hedged              100           50        100            0
    Equity Not Hedged       100            0        100            0
    Unhedged                100            0          0            0

Unhedged keeps fixed income hedged: only the equities and the hedge funds
move. These are words for the client, not the analytics' own ratios (the
bake's per-asset figures hedge private assets where this says they are not).

Storage: the ``policies`` and ``policyHistory`` tables (sleeveRepo) under the
kind 'fxHedging' and the one scope '*': {ratios: {policy: {group: pct}}}.
Until the first save the table above is in force, at revision 0.
"""

from __future__ import annotations

import datetime
import json
import threading

from . import sleeveRepo
from .types import ValidationError

KIND = 'fxHedging'
SCOPE = '*'
NOTE_MAX = 240
#: the asset groups the slide names, in its order: (key, the slide's words)
GROUPS = (('fixedIncome', 'Fixed income'), ('equities', 'Equities'),
          ('hedgeFunds', 'Hedge funds'), ('privateAssets', 'Private assets'))
#: the categories of a proposal's lines each group is
GROUP_CATEGORIES = {
    'fixedIncome': ('Investment Grade Fixed Income', 'Hybrid Fixed Income', 'Other Fixed Income'),
    'equities': ('Public Equity',),
    'hedgeFunds': ('Hedge Funds',),
    'privateAssets': ('Private Equity & Other Private Assets', 'Private Equity', 'Other Private Assets'),
}
#: the table before the first save
SEED = {
    'Hedged': {'fixedIncome': 100, 'equities': 100, 'hedgeFunds': 100, 'privateAssets': 0},
    'ISG Hedged': {'fixedIncome': 100, 'equities': 50, 'hedgeFunds': 100, 'privateAssets': 0},
    'Equity Not Hedged': {'fixedIncome': 100, 'equities': 0, 'hedgeFunds': 100, 'privateAssets': 0},
    'Unhedged': {'fixedIncome': 100, 'equities': 0, 'hedgeFunds': 0, 'privateAssets': 0},
}

_lock = threading.Lock()
_cache = None        # (the file's stamp, entry)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def policies() -> list:
    """The hedging policies, in the order the table lists them: the seed's,
    then any other the rules offer."""
    from . import rules
    return list(SEED) + [p for p in rules.HEDGING_POLICIES if p not in SEED]


def _full(ratios) -> dict:
    """*ratios* with every policy and group in place: the seed's where it
    says nothing, 0 for a policy the seed does not know."""
    out = {}
    for policy in policies():
        given = (ratios or {}).get(policy) or {}
        seed = SEED.get(policy) or {}
        out[policy] = {key: float(given[key]) if isinstance(given.get(key), (int, float))
                       and not isinstance(given.get(key), bool) else float(seed.get(key, 0))
                       for key, _ in GROUPS}
    return out


def _read(conn) -> dict:
    row = conn.execute('SELECT * FROM policies WHERE kind = ? AND scope = ?', (KIND, SCOPE)).fetchone()
    if row is None:
        return {'ratios': _full(None), 'revision': 0, 'updatedBy': '', 'updatedAt': ''}
    return {'ratios': _full(json.loads(row['body']).get('ratios')), 'revision': row['revision'],
            'updatedBy': row['updatedBy'], 'updatedAt': row['updatedAt']}


def current() -> dict:
    """The table in force. From memory while the file has not moved."""
    global _cache
    stamp = sleeveRepo.fileStamp(sleeveRepo.dbPath())
    with _lock:
        if stamp is not None and _cache is not None and _cache[0] == stamp:
            return json.loads(json.dumps(_cache[1]))
    conn = sleeveRepo.connection()
    try:
        stamp = sleeveRepo.fileStamp(sleeveRepo.dbPath())
        entry = _read(conn)
    finally:
        conn.close()
    with _lock:
        _cache = (stamp, entry)
    return json.loads(json.dumps(entry))


def describe() -> dict:
    """What the console is told: the table, its policies and groups in
    order, and the revision."""
    entry = current()
    return dict(entry, policies=policies(), groups=[{'key': k, 'label': w} for k, w in GROUPS],
                seeded=entry['revision'] == 0)


def text(pct) -> str:
    """A ratio as the slide prints it: 100%, 50%, 12.5%."""
    return '{:g}%'.format(round(float(pct), 2))


def linesFor(policy, categories) -> dict:
    """{group key: its ratio as text, or None} for a proposal under *policy*
    holding lines of *categories*: None for a group it holds nothing of,
    whose line the slide leaves out."""
    ratios = current()['ratios'].get(policy)
    if ratios is None:
        raise ValidationError('fxHedging', 'The FX hedging table has no row for {}.'.format(policy))
    held = {str(c) for c in categories}
    return {key: text(ratios[key]) if held & set(GROUP_CATEGORIES[key]) else None for key, _ in GROUPS}


def save(ratios, base=None, user='', note='') -> dict:
    """Put *ratios* - {policy: {group: percent}} - in force, a new revision.
    *base* the revision the admin started from: one saved since is refused."""
    if not isinstance(ratios, dict):
        raise ValidationError('ratios', 'Send each policy with its four percentages.')
    note = ' '.join(str(note or '').split())
    if len(note) > NOTE_MAX:
        raise ValidationError('note', 'Keep the note to {} characters.'.format(NOTE_MAX))
    known, labels = policies(), dict(GROUPS)
    clean = {}
    for policy, row in ratios.items():
        if policy not in known:
            raise ValidationError('ratios', '{!r} is not a hedging policy.'.format(policy))
        if not isinstance(row, dict):
            raise ValidationError('ratios', '{} needs its four percentages.'.format(policy))
        clean[policy] = {}
        for key, _ in GROUPS:
            value = row.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
                raise ValidationError('ratios', '{} · {}: a percentage from 0 to 100.'.format(policy, labels[key]))
            clean[policy][key] = round(float(value), 2)
    conn = sleeveRepo.connection()
    try:
        with conn:
            before = _read(conn)
            if base is not None and int(base) != before['revision']:
                raise sleeveRepo.StaleError('fxHedging', 'Someone saved the FX hedging table since you opened '
                                                         'it. Reload to see theirs.')
            after = _full(dict(before['ratios'], **clean))
            moved = ['{} · {} {} (was {})'.format(p, labels[k], text(after[p][k]), text(before['ratios'][p][k]))
                     for p in known for k, _ in GROUPS if after[p][k] != before['ratios'][p][k]]
            if not moved:
                raise ValidationError('ratios', 'That is the table already in force.')
            top = conn.execute('SELECT COALESCE(MAX(revision), 0) FROM policyHistory WHERE kind = ? '
                               'AND scope = ?', (KIND, SCOPE)).fetchone()[0]
            body, stamp = json.dumps({'ratios': after}), _now()
            conn.execute('INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedBy, updatedAt) '
                         'VALUES (?, ?, ?, ?, ?, ?)', (KIND, SCOPE, body, top + 1, user or '', stamp))
            conn.execute('INSERT INTO policyHistory (kind, scope, revision, action, body, note, actor, at) '
                         'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (KIND, SCOPE, top + 1, 'updated', body, '; '.join(moved) + ('. ' + note if note else ''),
                          user or '', stamp))
    finally:
        conn.close()
    return describe()
