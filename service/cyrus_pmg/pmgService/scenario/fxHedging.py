"""The FX hedging a proposal's deck states (D244).

The deck's Defining the Mandate slide says how much of each asset group's
currency exposure is hedged: fixed income, equities, hedge funds and private
assets, each a percentage that follows the proposal's hedging policy. The
table is the desk's, four policies and their figures, and the repository
shows it (Proposals > FX Hedging), a card a policy; it is not edited there
(D261):

    policy              fixed income  equities  hedge funds  private assets
    Hedged                  100          100        100            0
    ISG Hedged              100           50        100            0
    Equity Not Hedged       100            0        100            0
    Unhedged                100            0          0            0

Unhedged keeps fixed income hedged: only the equities and the hedge funds
move. These are words for the client, not the analytics' own ratios (the
bake's per-asset figures hedge private assets where this says they are not).

Storage: a table saved while the repository could edit it stays in force,
in the ``policies`` table (sleeveRepo) under the kind 'fxHedging' and the
one scope '*': {ratios: {policy: {group: pct}}}, its saves in
``policyHistory``. Where none was saved the table above is in force, at
revision 0.
"""

from __future__ import annotations

import json
import threading

from . import sleeveRepo
from .types import ValidationError

KIND = 'fxHedging'
SCOPE = '*'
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
#: the desk's table
SEED = {
    'Hedged': {'fixedIncome': 100, 'equities': 100, 'hedgeFunds': 100, 'privateAssets': 0},
    'ISG Hedged': {'fixedIncome': 100, 'equities': 50, 'hedgeFunds': 100, 'privateAssets': 0},
    'Equity Not Hedged': {'fixedIncome': 100, 'equities': 0, 'hedgeFunds': 100, 'privateAssets': 0},
    'Unhedged': {'fixedIncome': 100, 'equities': 0, 'hedgeFunds': 0, 'privateAssets': 0},
}

_lock = threading.Lock()
_cache = None        # (the file's stamp, entry)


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
