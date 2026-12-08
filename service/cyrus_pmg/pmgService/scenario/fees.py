"""The management fee framework: CASP and RDR pricing (deviations D51, D55).

A product's management fee is not a property of the product. It is resolved
from four inputs at pricing time:

  fee schedule     CASP or RDR. CASP applies one rate to every product; RDR
                   prices each product by its fee group.
  top account size sets the account-size tier. Tiers are half-open [min, max)
                   in dollars and cover every non-negative size.
  fee level        one of six: {Management, PMG} x {Floor, Target, Ceiling}.
                   The level id is the source and the point joined by a space,
                   e.g. 'PMG Target'.
  fee group        the product's group under RDR; ignored under CASP.

A ROW WITHOUT A SOURCE (D185). A row of the card - CASP's one, or a fee
group's under RDR - may leave out every rate of a source other than
Management: a fee group the PMG schedule does not price carries a - in each
of its PMG boxes. That source's levels are then not offered to a portfolio
the row prices, and a portfolio on one is priced at the same point on
Management instead (levelInForce). Management is never left out: it is what
such a portfolio falls back to, and what bounds a custom rate.

A FEE GROUP WITH NO RATES YET (D187). A fee group may have a - in every box:
it is on the card, so a product may be put in it, but nothing prices it. Its
products are unpriced at every level, the custom level included, and a
priced proposal holding one is not delivered until the group has its rates.

WHERE THE DATA LIVES (D55, D166). The rate card - every rate, at every
tier, for every schedule and, under RDR, every fee group - is kept in the
repository's own database and maintained from the console's Fees tab
(feeCard.py): one version in force, every earlier one on the record. It was
delivered as a long CSV at SCENARIO_FEES_SOURCE - one row per cell, every
coordinate stated: schedule, feeGroup, tier, tierMin, tierMax, source, point,
rate - and that file is what the card is loaded from once, on the first open
after the upgrade, and the shape an import or an export takes. The tiers and
the fee groups are derived from the card, so nothing here is a list that can
drift from it. fees.json beside this module holds only what is not the card's
to say - the schedules, the level vocabulary in its order (which a row cannot
supply), the default level, the placeholder flag of the packaged card - and
the packaged card's provenance.

The card is read here, never written: a change is a new version, saved
through feeCard's checks, and reaches the next price without a restart. The
reads are kept in memory against the repository file's stamp, so pricing
costs what it always did; each public entry point below takes the card once
and prices from that one snapshot, so one answer never mixes two versions.

Rates are annual management fees in percent (0.30 means 0.30%), the same unit
as productCost, so cost + fee is the all-in rate and the workbook's
"percent x percent = bp" weighted-fee arithmetic is unchanged.

Nothing here defaults a missing input. An unknown schedule, level or fee
group raises rather than pricing at a guess (spec 8.1). The fee level has a
prescribed default, 'PMG Target', which the store applies when it creates a
scenario; this module only names it.
"""

from __future__ import annotations

import csv
import io
import json
import os
from numbers import Real

_HERE = os.path.dirname(os.path.abspath(__file__))
_CONFIG_PATH = os.path.join(_HERE, 'fees.json')
#: the card a new repository starts from, with the other seed files in the
#: project folder's resources (D302)
_DEFAULT_RATES = os.path.join(_HERE, '..', '..', '..', '..', 'resources', 'feeRates.csv')


def ratesPath() -> str:
    """The delivered card: SCENARIO_FEES_SOURCE, else resources/feeRates.csv."""
    return os.path.abspath(os.getenv('SCENARIO_FEES_SOURCE', '') or _DEFAULT_RATES)


def levelId(source: str, point: str) -> str:
    """The id of a fee level: the source and the point joined by a space."""
    return '{} {}'.format(source, point)


def tierLabel(low, high) -> str:
    """'Under $10m', '$10m – $25m', '$100m and up' - presentation, derived;
    a card of one tier covers every account size. Account sizes are in
    dollars whatever the proposal's currency (D183)."""
    def m(v):
        return '${:g}m'.format(v / 1e6)
    if low <= 0:
        return 'Every account size' if high is None else 'Under {}'.format(m(high))
    if high is None:
        return '{} and up'.format(m(low))
    return '{} – {}'.format(m(low), m(high))


class BadRateCard(ValueError):
    """The delivered card is not one this framework can price from."""


#: how a file or a box says a cell has no rate: the row does not price that
#: source (D185); a blank says the same in a file
NO_RATE = '-'


def isNoRate(text) -> bool:
    """Whether *text* is a cell left without a rate: '-', a dash, or blank."""
    return str(text if text is not None else '').strip() in ('', '-', '\u2013', '\u2014')


def _readDelivery(path: str, text: str = None) -> dict:
    """The delivered rows -> cells, tiers, fee groups. Rejects, never guesses.
    *text*, when given, is the file's content (an upload named *path*)."""
    cells, tiers, groups, empty = {}, {}, [], set()
    # utf-8-sig transparently drops a BOM if the delivery was saved from Excel
    # or similar; without it the first field name is '\ufeffschedule' and the
    # column check below rejects a card whose header actually reads 'schedule'.
    with (io.StringIO(text, newline='') if text is not None
          else open(path, newline='', encoding='utf-8-sig')) as fh:
        reader = csv.DictReader(fh)
        need = {'schedule', 'feeGroup', 'tier', 'tierMin', 'tierMax', 'source', 'point', 'rate'}
        if not need.issubset(set(reader.fieldnames or [])):
            raise BadRateCard('{} lacks columns {}'.format(
                path, sorted(need - set(reader.fieldnames or []))))
        for n, row in enumerate(reader, start=2):
            schedule = row['schedule'].strip()
            group = row['feeGroup'].strip() or None
            tier = row['tier'].strip()
            try:
                low = float(row['tierMin'])
                # A BLANK tierMax is how the top tier says "and up": it becomes
                # None, and tierLabel reads it back as "$100m and up".
                high = float(row['tierMax']) if row['tierMax'].strip() else None
                # a - is a cell the row does not price (D185)
                rate = None if isNoRate(row['rate']) else float(row['rate'])
            except ValueError:
                raise BadRateCard('{} row {}: a number is not a number'.format(path, n))
            # Infinity is NOT the way to say "and up". float() takes 'inf' and a
            # huge number alike, and each then prints as a bounded band with
            # nonsense in it - "$10m - $infm" - on the rail, in the workbook and
            # in the fee card viewer. Refused here rather than shown to a client
            # (D82). Checked outside the try: BadRateCard IS a ValueError, so a
            # raise inside it would come back out as "a number is not a number".
            for edge, value in (('tierMin', low), ('tierMax', high)):
                if value is not None and (value != value or value - value != 0):
                    raise BadRateCard(
                        '{} row {}: {} is {!r}. Leave tierMax EMPTY for the top tier - that '
                        'is how a tier says "and up".'.format(path, n, edge, row[edge]))
            if rate is not None and rate < 0:
                raise BadRateCard('{} row {}: negative rate'.format(path, n))
            edges = (low, high)
            if tier in tiers and tiers[tier] != edges:
                raise BadRateCard('{} row {}: tier {} edges disagree with an earlier row'
                                  .format(path, n, tier))
            tiers[tier] = edges
            if group and group not in groups:
                groups.append(group)
            key = (schedule, group, tier, row['source'].strip(), row['point'].strip())
            if key in cells or key in empty:
                raise BadRateCard('{} row {}: duplicate cell {}'.format(path, n, key))
            if rate is None:
                empty.add(key)
            else:
                cells[key] = rate
    ordered = sorted(tiers.items(), key=lambda kv: kv[1][0])
    return {
        'cells': cells,
        'tiers': [{'id': tid, 'label': tierLabel(low, high), 'min': low, 'max': high}
                  for tid, (low, high) in ordered],
        'feeGroups': groups,
        'rows': len(cells),
    }


_CONFIG = json.load(open(_CONFIG_PATH, encoding='utf-8'))

#: whether the PACKAGED card is a placeholder (fees.json). The card in force
#: carries its own flag: the seed takes this one, and a card an admin saves or
#: imports is theirs, not a placeholder.
PLACEHOLDER = bool(_CONFIG.get('placeholder'))
SCHEDULES = [s['id'] for s in _CONFIG['schedules']]
SCHEDULE_NOTES = {s['id']: s['note'] for s in _CONFIG['schedules']}
_BY_GROUP = {s['id']: bool(s['byGroup']) for s in _CONFIG['schedules']}
_MARGINAL = {s['id']: bool(s.get('marginal')) for s in _CONFIG['schedules']}
SOURCES = list(_CONFIG['sources'])
POINTS = list(_CONFIG['points'])
LEVELS = [levelId(s, p) for s in SOURCES for p in POINTS]
DEFAULT_LEVEL = _CONFIG['defaultLevel']
# A seventh level the card does not price (D96): the rates are the PWA's, one
# per row of the schedule chosen - the whole book under a uniform schedule,
# each fee group under a grouped one - and each is held between the bounding
# source's first and last points as this mandate prices them. The name and
# the source are fees.json's to say; the points are the vocabulary's ends.
_CUSTOM = dict(_CONFIG.get('custom') or {})
CUSTOM_LEVEL = str(_CUSTOM.get('level') or 'Custom')
CUSTOM_BOUNDS_SOURCE = str(_CUSTOM.get('boundsSource') or SOURCES[0])
#: the source every row must price (D185): what a portfolio falls back to
#: when a row leaves another out, and what bounds a custom rate
REQUIRED_SOURCE = CUSTOM_BOUNDS_SOURCE


def _card(card=None) -> dict:
    """The card in force: {cells, tiers, feeGroups, revision, ...}, from
    memory while the repository's file has not moved (feeCard.current). A
    caller that already holds one passes it straight through."""
    if card is not None:
        return card
    from . import feeCard
    return feeCard.current()


def tiers(card=None) -> list:
    """The account-size tiers, lowest first: {id, label, min, max}."""
    return [dict(t) for t in _card(card)['tiers']]


def feeGroups(card=None) -> list:
    """The fee groups the card prices, in its order."""
    return list(_card(card)['feeGroups'])


def isPlaceholder(card=None) -> bool:
    return bool(_card(card)['placeholder'])


def splitLevel(level: str) -> tuple:
    """(source, point) for a level id; KeyError when it is not one of LEVELS."""
    if level not in LEVELS:
        raise KeyError('Unknown fee level: {!r}'.format(level))
    source, point = level.split(' ', 1)
    return source, point


def tierFor(topAccountSize, card=None) -> dict:
    """The account-size tier containing *topAccountSize* (half-open [min, max)).

    ValueError for a missing, non-numeric or negative size; a tier is a
    statement about a real account and a guess would price it wrong.
    """
    if isinstance(topAccountSize, bool) or not isinstance(topAccountSize, Real):
        raise ValueError('Top account size must be a number, got {!r}'.format(topAccountSize))
    if topAccountSize < 0:
        raise ValueError('Top account size cannot be negative: {!r}'.format(topAccountSize))
    for tier in _card(card)['tiers']:
        if tier['min'] <= topAccountSize and (tier['max'] is None or topAccountSize < tier['max']):
            return dict(tier)
    raise ValueError('No account-size tier covers {!r}'.format(topAccountSize))


def byGroup(schedule: str) -> bool:
    """Whether *schedule* prices by fee group (RDR) or uniformly (CASP)."""
    if schedule not in _BY_GROUP:
        raise KeyError('Unknown fee schedule: {!r}'.format(schedule))
    return _BY_GROUP[schedule]


def isMarginal(schedule: str) -> bool:
    """Whether *schedule* is priced progressively across the tiers (D83).

    A marginal schedule does not read one tier. The mandate fills the tiers in
    turn, each band pays its own tier's rate, and the blended result is the
    single rate every product carries. CASP is marginal; RDR reads one tier as
    it always has. Which is which is `fees.json`'s to say, not this module's.
    """
    if schedule not in _MARGINAL:
        raise KeyError('Unknown fee schedule: {!r}'.format(schedule))
    return _MARGINAL[schedule]


# ------------------------------------------- a row without a source (D185) -

def rowSources(schedule: str, feeGroup=None, card=None) -> list:
    """The sources a row of the card prices, in the vocabulary's order: all
    of them, or fewer where the row leaves one out. *feeGroup* is ignored
    under a uniform schedule."""
    cells = _card(card)['cells']
    group = feeGroup if byGroup(schedule) else None
    held = {k[3] for k in cells if k[0] == schedule and k[1] == group}
    return [s for s in SOURCES if s in held]


def unrated(schedule: str, feeGroup, card=None) -> bool:
    """Whether *feeGroup* is on the card with no rates yet under a grouped
    *schedule* (D187). A uniform schedule's row always has its rates."""
    return byGroup(schedule) and not rowSources(schedule, feeGroup, card)


def unratedGroups(card=None) -> list:
    """The fee groups on the card with no rates yet, in its order."""
    card = _card(card)
    return [g for g in card['feeGroups']
            if any(unrated(s, g, card) for s in SCHEDULES if byGroup(s))]


def rowLevels(schedule: str, feeGroup=None, card=None) -> list:
    """The levels a row prices: every level of each source it has."""
    return [levelId(s, p) for s in rowSources(schedule, feeGroup, card) for p in POINTS]


def absent(card=None) -> dict:
    """{schedule: {row: [sources]}} for every row that leaves a source out,
    the row '' for a uniform schedule's one; {} for a whole card. What the
    page reads to offer a portfolio only the levels its rows price."""
    card = _card(card)
    out = {}
    for schedule in SCHEDULES:
        for group in ([None] if not byGroup(schedule) else card['feeGroups']):
            missing = [s for s in SOURCES if s not in rowSources(schedule, group, card)]
            if missing:
                out.setdefault(schedule, {})[group or ''] = missing
    return out


def levelInForce(schedule: str, level: str, feeGroups=(), card=None) -> tuple:
    """(the level a portfolio is priced at, the rows that moved it there).

    A level is offered to a portfolio only where every row pricing it has
    the level's source: under a grouped schedule, the fee group of every
    product held; under a uniform one, the schedule's one row. Where one
    does not, the portfolio is priced at the same point on Management, and
    the rows that lack the source come back - the fee groups, or [None] for
    a uniform schedule - so the page can say why. The custom level, an
    unknown one or no schedule pass through as they are."""
    if not schedule or isCustom(level) or level not in LEVELS:
        return level, []
    card = _card(card)
    source, point = splitLevel(level)
    if byGroup(schedule):
        # a group with no rates yet prices at no level, so it moves none (D187)
        rows = [g for g in dict.fromkeys(feeGroups or []) if g in card['feeGroups']
                and not unrated(schedule, g, card)]
    else:
        rows = [None]
    lacking = [g for g in rows if source not in rowSources(schedule, g, card)]
    if not lacking:
        return level, []
    return levelId(REQUIRED_SOURCE, point), lacking


# ------------------------------------------- marginal pricing (D83) --------

def marginalBands(amount, card=None) -> list:
    """How *amount* fills the tier ladder: one entry per band it reaches.

    Each carries the tier it belongs to, the band's own edges and the money in
    it. The bands always cover [0, amount] exactly, because a card is refused
    unless its tiers are contiguous from zero with an open top (checkCard),
    so the blend below never divides by a partial fill.
    """
    if isinstance(amount, bool) or not isinstance(amount, Real):
        raise ValueError('The amount must be a number, got {!r}'.format(amount))
    if amount <= 0:
        raise ValueError('The amount must be above zero, got {!r}'.format(amount))
    bands, filled = [], 0.0
    for tier in _card(card)['tiers']:
        low = tier['min']
        high = amount if tier['max'] is None else min(float(tier['max']), float(amount))
        if high <= low:
            continue
        bands.append({'tier': tier['id'], 'label': tier['label'],
                      'from': float(low), 'to': float(high),
                      'amount': float(high - low)})
        filled += high - low
        if tier['max'] is not None and amount <= tier['max']:
            break
    if abs(filled - amount) > 1e-6:
        raise BadRateCard(
            'the tiers fill {:,.2f} of {:,.2f}: the ladder has a gap'.format(filled, amount))
    return bands


def effectiveRate(schedule: str, amount, level: str, feeGroup: str = None, card=None) -> float:
    """The blended rate *amount* pays across the ladder, in percent (D83).

    Money in each band pays that band's tier rate; the blend is the total
    divided by the amount. Only for a marginal schedule - a flat one has a
    rate, not a blend, and asking for one here is a caller's mistake.
    """
    if not isMarginal(schedule):
        raise KeyError('{} is not priced marginally; read its tier rate '
                       'with managementFee()'.format(schedule))
    card = _card(card)
    source, point = splitLevel(level)
    group = feeGroup if byGroup(schedule) else None
    if byGroup(schedule) and group not in card['feeGroups']:
        raise KeyError('Unknown fee group: {!r}'.format(feeGroup))
    paid = sum(band['amount'] * _rate(schedule, group, band['tier'], source, point, card)
               for band in marginalBands(amount, card))
    return paid / float(amount)


def marginalPayload(schedule: str, amount, feeGroup: str = None, card=None) -> dict:
    """The build-up behind a marginal blend: the bands, and the blended rate
    at every level. What the API serves and what a reader checks a number
    against."""
    card = _card(card)
    bands = marginalBands(amount, card)
    group = feeGroup if byGroup(schedule) else None
    # a source the row leaves out has no rate to show (D185)
    levels = rowLevels(schedule, group, card)
    source = {}
    for band in bands:
        source[band['tier']] = {level: _rate(schedule, group, band['tier'], *splitLevel(level),
                                             card=card)
                                for level in levels}
    return {
        'schedule': schedule,
        'amount': float(amount),
        'bands': [dict(band, rates=source[band['tier']]) for band in bands],
        'effective': {level: effectiveRate(schedule, amount, level, feeGroup, card)
                      for level in levels},
    }


# ------------------------------------------------ the rates ---------------

def _rate(schedule, group, tier, source, point, card=None) -> float:
    try:
        return float(_card(card)['cells'][(schedule, group, tier, source, point)])
    except KeyError:
        raise KeyError('No rate for {} {} {} {} {}'.format(schedule, group, tier, source, point))


def managementFee(schedule: str, topAccountSize, level: str, feeGroup: str = None,
                  card=None) -> float:
    """The annual management fee, in percent, for one product.

    Under CASP the fee group is ignored; under RDR it is required and must be
    one of the card's fee groups. Unknown inputs raise (KeyError for a
    schedule, level or group; ValueError for the account size).
    """
    card = _card(card)
    tierId = tierFor(topAccountSize, card)['id']
    source, point = splitLevel(level)
    if not byGroup(schedule):
        return _rate(schedule, None, tierId, source, point, card)
    if feeGroup not in card['feeGroups']:
        raise KeyError('Unknown fee group: {!r}'.format(feeGroup))
    return _rate(schedule, feeGroup, tierId, source, point, card)


def productFee(schedule: str, level: str, feeGroup, topAccountSize, mandateSize,
               customFees=None, card=None):
    """What one product's management fee is, whichever way its schedule prices.

    The one entry point the implementation model uses, because the two
    schedules read different inputs: a marginal schedule blends the MANDATE
    across the ladder and ignores the top account size entirely (D83), while a
    flat one reads the single tier the TOP ACCOUNT SIZE falls in (D51). Under
    the custom level neither is read: the rate is the one entered for the
    product's row, or None when that row has none - an unpriced product,
    never a guessed one (D96).
    """
    # a fee group with no rates yet prices at no level (D187)
    if byGroup(schedule) and feeGroup in feeGroups(card) and unrated(schedule, feeGroup, card):
        return None
    if isCustom(level):
        return customRate(customFees, schedule, feeGroup if byGroup(schedule) else None)
    if isMarginal(schedule):
        return effectiveRate(schedule, mandateSize, level,
                             feeGroup if byGroup(schedule) else None, card)
    return managementFee(schedule, topAccountSize, level, feeGroup, card)


# ------------------------------------------------ custom rates (D96) -------

def isCustom(level) -> bool:
    """Whether *level* is the custom level rather than one the card prices."""
    return level == CUSTOM_LEVEL


def customRows(schedule: str, card=None) -> list:
    """The rows a custom column has under *schedule*: [None] for a uniform
    schedule, the fee groups for a grouped one - those with rates, since a
    custom rate is bounded by the card's (D187)."""
    if not byGroup(schedule):
        return [None]
    card = _card(card)
    return [g for g in card['feeGroups'] if not unrated(schedule, g, card)]


def customBounds(schedule: str, topAccountSize, mandateSize, feeGroup=None, card=None) -> tuple:
    """(floor, ceiling) a custom rate may take on one row, in percent.

    The bounding source's first and last points, priced the way the schedule
    prices: blended for this mandate under a marginal schedule, at the top
    account size's tier under a flat one. So the room a PWA has is the room
    the card gives that source, at this mandate, on that row.
    """
    card = _card(card)
    low = levelId(CUSTOM_BOUNDS_SOURCE, POINTS[0])
    high = levelId(CUSTOM_BOUNDS_SOURCE, POINTS[-1])
    group = feeGroup if byGroup(schedule) else None
    if isMarginal(schedule):
        return (effectiveRate(schedule, mandateSize, low, group, card),
                effectiveRate(schedule, mandateSize, high, group, card))
    return (managementFee(schedule, topAccountSize, low, group, card),
            managementFee(schedule, topAccountSize, high, group, card))


def customRate(customFees, schedule: str, feeGroup=None):
    """The custom rate entered for one row, or None when there is none.

    *customFees* is {schedule: rate} for a uniform schedule and
    {schedule: {feeGroup: rate}} for a grouped one; each schedule keeps its
    own, so switching between them loses nothing.
    """
    held = (customFees or {}).get(schedule)
    if byGroup(schedule):
        value = held.get(feeGroup) if isinstance(held, dict) else None
    else:
        value = held
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    return float(value)


def ratesAtTier(tierId: str, card=None) -> dict:
    """Both schedules' rates at one tier, flattened to level ids.

    Shape: {schedule: {'byGroup': bool, 'levels': {level: rate}}} for a
    uniform schedule and {schedule: {'byGroup': bool, 'groups': {group:
    {level: rate}}}} for a grouped one. The client's mirror resolver reads
    exactly this and never learns the schedule names.
    """
    card = _card(card)

    # only the levels the row prices: a source it leaves out is absent (D185)
    def flatten(group):
        return {level: _rate(schedule, group, tierId, *splitLevel(level), card=card)
                for level in rowLevels(schedule, group, card)}

    out = {}
    for schedule in SCHEDULES:
        if byGroup(schedule):
            out[schedule] = {'byGroup': True,
                             'groups': {g: flatten(g) for g in card['feeGroups']}}
        else:
            out[schedule] = {'byGroup': False, 'levels': flatten(None)}
    return out


def deliveryInfo(card=None) -> dict:
    """Which card is in force, for describe(), the workbook and the viewers:
    its version, when it was last edited and by whom, where it came from,
    and whether it is the packaged placeholder."""
    card = _card(card)
    return {'version': 'Version {}'.format(card['revision']), 'revision': card['revision'],
            'lastEditedAt': card['lastEditedAt'], 'lastEditedBy': card['lastEditedBy'],
            'source': card['source'], 'cells': len(card['cells']),
            'placeholder': bool(card['placeholder'])}


def ratesFor(topAccountSize=None, mandateSize=None, card=None) -> dict:
    """The rates the client prices with - the same shape as `ratesAtTier`.

    A marginal schedule's numbers are ALREADY BLENDED here (D83), so the
    client's resolver stays the lookup it has always been and cannot drift
    from this module by doing arithmetic of its own. A flat schedule reads its
    tier. Either may be missing: without a mandate size a marginal schedule
    has nothing to blend, and without a top account size a flat one has no
    tier; that schedule is then absent and the client shows it unpriced.
    """
    card = _card(card)
    tier = tierFor(topAccountSize, card) if topAccountSize is not None else None
    out = {}
    for schedule in SCHEDULES:
        if isMarginal(schedule):
            if mandateSize is None or mandateSize <= 0:
                continue
            if byGroup(schedule):
                out[schedule] = {'byGroup': True, 'marginal': True, 'groups': {
                    g: {level: effectiveRate(schedule, mandateSize, level, g, card)
                        for level in rowLevels(schedule, g, card)} for g in card['feeGroups']}}
            else:
                out[schedule] = {'byGroup': False, 'marginal': True, 'levels': {
                    level: effectiveRate(schedule, mandateSize, level, card=card)
                    for level in rowLevels(schedule, None, card)}}
        elif tier is not None:
            out[schedule] = dict(ratesAtTier(tier['id'], card)[schedule], marginal=False)
    return out or None


def feePayload(topAccountSize=None, mandateSize=None) -> dict:
    """The 'fees' block of the schema payload (spec 4.3: schema is data).

    Without a top account size there is no tier, and without a mandate size no
    marginal blend; a schedule that cannot be priced is simply absent from
    `rates` and the client shows its fee columns unpriced.
    """
    card = _card()
    tier = tierFor(topAccountSize, card) if topAccountSize is not None else None
    marginal = {s: marginalPayload(s, mandateSize, card=card) for s in SCHEDULES
                if isMarginal(s) and not byGroup(s) and mandateSize and mandateSize > 0}
    info = deliveryInfo(card)
    return {
        'placeholder': info['placeholder'],
        'schedules': [{'id': s, 'note': SCHEDULE_NOTES[s], 'byGroup': byGroup(s),
                       'marginal': isMarginal(s)} for s in SCHEDULES],
        'marginal': marginal or None,
        'sources': SOURCES,
        'points': POINTS,
        'levels': [{'id': levelId(s, p), 'source': s, 'point': p} for s in SOURCES for p in POINTS],
        'defaultLevel': DEFAULT_LEVEL,
        # the rows that leave a source out, and the one every row has (D185)
        'absent': absent(card),
        'requiredSource': REQUIRED_SOURCE,
        # the fee groups with no rates yet (D187)
        'unrated': unratedGroups(card),
        'customLevel': CUSTOM_LEVEL,
        'customBounds': {'source': CUSTOM_BOUNDS_SOURCE,
                         'floor': levelId(CUSTOM_BOUNDS_SOURCE, POINTS[0]),
                         'ceiling': levelId(CUSTOM_BOUNDS_SOURCE, POINTS[-1])},
        'feeGroups': list(card['feeGroups']),
        'tiers': [dict(t) for t in card['tiers']],
        'tier': tier,
        'rates': ratesFor(topAccountSize, mandateSize, card),
        'delivery': {k: info[k] for k in ('version', 'revision', 'lastEditedAt', 'lastEditedBy')},
    }


# ------------------------------------------------ the rates viewer (D55) ---

def card() -> dict:
    """Every cell at every tier, flat. The viewer pivots this in the client -
    by tier (a tier's fee groups) or by fee group (a group's tier ladder) -
    so flipping the axes is not a round trip. 180 cells is a small payload."""
    held = _card()
    groups = []
    for schedule in SCHEDULES:
        for group in ([None] if not byGroup(schedule) else held['feeGroups']):
            groups.append({'schedule': schedule, 'feeGroup': group})
    cells = {'|'.join([k[0], k[1] or '', k[2], k[3], k[4]]): float(v)
             for k, v in held['cells'].items()}
    return {'tiers': [dict(t) for t in held['tiers']], 'groups': groups,
            'levels': list(LEVELS), 'sources': SOURCES, 'points': POINTS,
            'cells': cells, 'delivery': deliveryInfo(held)}


def grid(tierId: str) -> dict:
    """Every cell at one tier: a row per schedule and fee group, a column per
    level."""
    held = _card()
    if tierId not in {t['id'] for t in held['tiers']}:
        raise KeyError('Unknown tier: {!r}'.format(tierId))
    rows = []
    for schedule in SCHEDULES:
        for group in ([None] if not byGroup(schedule) else held['feeGroups']):
            # None where the row leaves the source out (D185)
            rows.append({'schedule': schedule, 'feeGroup': group,
                         'cells': {levelId(s, p): held['cells'].get((schedule, group, tierId, s, p))
                                   for s in SOURCES for p in POINTS}})
    return {'tier': dict(next(t for t in held['tiers'] if t['id'] == tierId)),
            'levels': list(LEVELS), 'sources': SOURCES, 'points': POINTS,
            'rows': rows, 'delivery': deliveryInfo(held)}


def _checkBands(cells, touched) -> None:
    """floor <= target <= ceiling on every band an edit touched."""
    for (schedule, group, tier, source, _point) in touched:
        band = [cells[(schedule, group, tier, source, p)] for p in POINTS]
        if any(a > b for a, b in zip(band, band[1:])):
            where = '{} {} {} {}'.format(schedule, group or '', tier, source).replace('  ', ' ')
            raise ValueError('{}: floor <= target <= ceiling fails ({})'.format(
                where, ' / '.join('{:g}'.format(x) for x in band)))


# ------------------------------------------------ a card, checked ----------

def checkConfig() -> None:
    """Fail at import if fees.json cannot describe a card: exactly two
    schedules, one uniform and one grouped; the default level a level; the
    points including the three a band is made of."""
    if sorted(_BY_GROUP.values()) != [False, True]:
        raise BadRateCard('fees.json must describe one uniform and one grouped schedule')
    if DEFAULT_LEVEL not in LEVELS:
        raise BadRateCard('defaultLevel {!r} is not a level'.format(DEFAULT_LEVEL))
    if {'Floor', 'Target', 'Ceiling'} - set(POINTS):
        raise BadRateCard('points must include Floor, Target and Ceiling')
    if REQUIRED_SOURCE not in SOURCES:
        raise BadRateCard('custom.boundsSource {!r} is not a source'.format(REQUIRED_SOURCE))


def checkCard(tierList, groups, cells) -> None:
    """Refuse a card the framework cannot price from - the check a delivery
    always had, now made of every version before it is stored: tiers
    contiguous from zero and open at the top; at least one fee group; every
    cell the framework will ever ask for present - a row may leave out every
    rate of a source but Management, and none of one it has (D185), and a
    fee group may have no rates at all yet (D187); at
    every cell floor <=
    target <= ceiling, since a level is a point on a band and a band that
    crosses itself is a data error; and nothing outside the vocabulary."""
    if not tierList or tierList[0]['min'] != 0 or tierList[-1]['max'] is not None:
        raise BadRateCard('tiers must start at 0 and the last must be open-ended')
    for earlier, later in zip(tierList, tierList[1:]):
        if earlier['max'] is None or earlier['max'] != later['min']:
            raise BadRateCard('tiers {} and {} are not contiguous'.format(earlier['id'], later['id']))
        if earlier['max'] <= earlier['min']:
            raise BadRateCard('tier {} is empty'.format(earlier['id']))
    if not groups:
        raise BadRateCard('the card names no fee group')
    for schedule in SCHEDULES:
        for group in ([None] if not byGroup(schedule) else groups):
            if group is not None and not any(k[0] == schedule and k[1] == group for k in cells):
                continue                      # a group with no rates yet (D187)
            for source in SOURCES:
                wanted = [(schedule, group, tier['id'], source, point)
                          for tier in tierList for point in POINTS]
                gaps = [k for k in wanted if k not in cells]
                if not gaps or (len(gaps) == len(wanted) and source != REQUIRED_SOURCE):
                    continue
                k = gaps[0]
                raise BadRateCard('no rate for {} {} {} {} {}: {}'.format(
                    schedule, group or '', k[2], source, k[4],
                    'every row prices {}'.format(REQUIRED_SOURCE) if source == REQUIRED_SOURCE
                    else 'a row gives every {} rate or none'.format(source)))
    _checkBands(cells, set(cells))
    stray = {k for k in cells if k[3] not in SOURCES or k[4] not in POINTS
             or k[0] not in SCHEDULES}
    if stray:
        raise BadRateCard('rows outside the framework vocabulary: {}'.format(sorted(stray)[:3]))


checkConfig()
