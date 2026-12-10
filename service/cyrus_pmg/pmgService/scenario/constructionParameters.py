"""What a delivered proposal asks to be constructed, for a Proposal UID (D316),
and what has changed since it was delivered that bears on trading it (D317).

A proposal is agreed on the day it is delivered and constructed on a later
one. Whatever constructs it works from the register's record - what the
files said - and from nothing the tool would work out again today:

  ``forProposal(uid)``   the record in one structured answer, with a format
                         number a reader checks before it reads the rest.
                         The dashboard's router serves the same answer at
                         ``GET /scenario/proposals/{uid}/construction``, so a
                         module inside the service calls the function and one
                         outside it asks the address; the two never differ.
  ``changedSince(e)``    what the library and the catalogue have done since
                         that a constructor or a reader should know: a sleeve
                         changed or removed, a product withdrawn, the listing
                         a line held gone or identified differently, a
                         minimum now above the line's amount.

Nothing here writes, and nothing is recalculated: a weight is the one
delivered, and beside it the weight before it was rounded for print, where
the record holds it. A product's listings are the ones the record kept at
delivery; a proposal delivered before they were kept is given the
catalogue's as they are now, and says so (``listingsAsOf``).
"""

from __future__ import annotations

import json

from . import products, proposalRegister
from .types import PortfolioKey, ValidationError

#: The shape of ``forProposal``'s answer. It goes up when a field is renamed,
#: removed or changes meaning; a field added leaves it as it is.
FORMAT = 1

#: the kinds of change ``changedSince`` reports
SLEEVE_CHANGED = 'sleeveChanged'
SLEEVE_REMOVED = 'sleeveRemoved'
PRODUCT_WITHDRAWN = 'productWithdrawn'
PRODUCT_MISSING = 'productMissing'
LISTING_REMOVED = 'listingRemoved'
LISTING_CHANGED = 'listingChanged'
BELOW_MINIMUM = 'belowMinimum'

#: what identifies a listing to whoever trades it, and the words for each
_IDENTIFIERS = (('isin', 'ISIN'), ('cusip', 'CUSIP'), ('sedol', 'SEDOL'), ('code', 'mandate code'),
                ('exchange', 'exchange'), ('issueCurrency', 'issue currency'))

_NOT_A_UID = 'A Proposal UID is PMG- followed by twelve letters or digits.'


class UnknownProposal(LookupError):
    """No proposal in the register has this UID."""


def _text(value) -> str:
    return '' if value is None else str(value).strip()


# ------------------------------------------------- changed since delivery ---

def _sleeveChanges(entry) -> list:
    out = []
    for pin in entry.get('sleeves') or []:
        if pin.get('sleeveId') is None:
            continue                     # a custom sleeve: never in the library
        base = {'category': pin['category'], 'sleeve': pin['sleeve'], 'sleeveId': pin['sleeveId'],
                'was': pin.get('revision'), 'now': pin.get('nowRevision')}
        if pin.get('archived') or pin.get('nowRevision') is None:
            out.append(dict(base, kind=SLEEVE_REMOVED, text='{}: the sleeve {} has been removed from '
                            'the library since.'.format(pin['category'], pin['sleeve'])))
        elif pin.get('moved'):
            out.append(dict(base, kind=SLEEVE_CHANGED, text='{}: the sleeve {} has changed since '
                            '(version {} then, {} now).'.format(pin['category'], pin['sleeve'],
                                                               pin.get('revision'), pin.get('nowRevision'))))
    return out


def _findNow(product, item):
    """(the listing *item* held as *product* has it now, the identifiers that
    differ): the listing itself where every identifier still matches; the
    same one of the product's listings with what changed, where it is still
    told apart the same way; else (None, [])."""
    # a line recorded before ISG's tick was kept is read either way
    reads = [item] if 'isg' in item else [dict(item, isg=''), dict(item, isg=products.ISG)]
    for read in reads:
        found = products.findListing(product, read)
        if found is not None:
            return found, []
    sma = products.isSma(product)
    for read in reads:
        for listing in products.modernise(product).get('listings') or []:
            if products.sameKey(listing, read, sma):
                differs = [(field, words) for field, words in _IDENTIFIERS
                           if _text(item.get(field))
                           and _text(listing.get(field)).lower() != _text(item.get(field)).lower()]
                return listing, differs
    return None, []


def _raised(item, minimum) -> bool:
    """Whether *minimum* is above the one the line's listing had at
    delivery, where the record kept it; a line recorded before it did is
    taken to have met the minimum it had, as a delivered line does."""
    if item.get('listings') is None:
        return True
    then = next((l.get('minimumInvestment') for l in item['listings'] if l.get('held')), None)
    return not then or minimum > float(then)


def _lineChanges(category, item) -> list:
    pid, name = item.get('productId'), item.get('name') or item.get('productId')
    base = {'category': category, 'productId': pid, 'name': name}
    known = products.entry(pid) if pid else None
    if known is None:
        return [dict(base, kind=PRODUCT_MISSING,
                     text='{}: {} is no longer in the Catalogue.'.format(category, name))]
    if known.get('withdrawn'):
        return [dict(base, kind=PRODUCT_WITHDRAWN,
                     text='{}: {} has been withdrawn from the Catalogue since.'.format(category, name))]
    out = []
    listing, differs = _findNow(known, item)
    held = _text(item.get('listing')) or 'the listing it held'
    if listing is None:
        return [dict(base, kind=LISTING_REMOVED, listing=_text(item.get('listing')),
                     text='{}: {} no longer has {}.'.format(category, name, held))]
    for field, words in differs:
        out.append(dict(base, kind=LISTING_CHANGED, field=field, was=_text(item.get(field)),
                        now=_text(listing.get(field)),
                        text='{}: {} - the {} of {} was {} and is {} now.'.format(
                            category, name, words, held, _text(item.get(field)),
                            _text(listing.get(field)) or 'blank')))
    minimum, amount = listing.get('minimumInvestment'), item.get('notional')
    if minimum and amount is not None and float(item.get('printedPct') or 0) > 0 \
            and float(amount) < float(minimum) and _raised(item, float(minimum)):
        out.append(dict(base, kind=BELOW_MINIMUM, minimum=float(minimum), notional=float(amount),
                        text='{}: {} now has a minimum of {:,.0f}, above the {:,.0f} this proposal '
                             'holds.'.format(category, name, float(minimum), float(amount))))
    return out


def changedSince(entry: dict) -> list:
    """What has changed since *entry* - a proposal as ``getProposal`` reads
    it - was delivered, that bears on trading it: one {kind, category, text,
    ...} a change, the sleeves' first and then the lines' in the proposal's
    order. Empty where nothing has. The record itself is never changed."""
    out = _sleeveChanges(entry)
    for group in entry.get('implemented') or []:
        for item in group.get('items') or []:
            out.extend(_lineChanges(group['category'], item))
    return out


# ------------------------------------------------------- the parameters ---

def _listingsOf(item) -> tuple:
    """(a line's listings, when they are as of): the ones recorded at
    delivery, else the catalogue's as they are now with the one held found
    among them, else none."""
    if item.get('listings') is not None:
        return [dict(l) for l in item['listings']], 'delivery'
    product = products.entry(item.get('productId')) if item.get('productId') else None
    if not product:
        return [], None
    every = products.modernise(product).get('listings') or []
    held, _ = _findNow(product, item)
    out = []
    for listing in every:
        kept = {field: listing.get(field) for field in proposalRegister.LISTING_KEPT}
        kept['listing'] = products.listingLabel(listing, every)
        kept['held'] = held is not None and products.sameListing(listing, held)
        kept['offered'] = True
        out.append(kept)
    return out, 'now'


#: a line's own values, as the answer names them: (the answer's, the record's)
_LINE = (('productId', 'productId'), ('name', 'name'), ('vehicle', 'vehicle'), ('assetClass', 'assetClass'),
         ('style', 'style'), ('source', 'source'), ('liquidity', 'liquidity'),
         ('weightPct', 'printedPct'), ('exactWeightPct', 'exactPct'), ('notional', 'notional'),
         ('initialWeightPct', 'initialPct'), ('initialNotional', 'initialNotional'),
         ('standsIn', 'standsIn'))
#: the listing a line held, as the files named it
_HELD = ('listing', 'isin', 'cusip', 'sedol', 'code', 'exchange', 'issueCurrency', 'hedging', 'shareClass',
         'income', 'classCurrency', 'exposureCurrency', 'provider', 'domicile', 'ucits', 'benchmark')


def _line(item) -> dict:
    out = {mine: item.get(theirs) for mine, theirs in _LINE}
    out['held'] = {field: item.get(field) for field in _HELD}
    out['listings'], out['listingsAsOf'] = _listingsOf(item)
    return out


def _group(group) -> dict:
    custom = group.get('custom')
    return {
        'category': group['category'],
        'weightPct': group['weightPct'],
        'strategicWeightPct': group.get('strategicWeightPct', group['weightPct']),
        'sleeve': {'name': group.get('sleeve'), 'id': group.get('sleeveId'),
                   'revision': group.get('revision'), 'custom': bool(custom),
                   'definition': custom or None},
        'lines': [_line(item) for item in group.get('items') or []],
    }


def _portfolio(entry) -> dict:
    custom = entry.get('customPortfolio')
    out = {'tacticalTilt': bool(entry.get('tacticalTilt')), 'volPremium': bool(entry.get('volPremium')),
           # the strategic allocation left out of the files, where a custom
           # sleeve moved a category's weight away from it
           'departsFromStrategic': bool(entry.get('departs'))}
    if custom:
        out.update(kind='custom', key=None, riskLevel=custom.get('profile'), allocationType='Custom',
                   excludeRealAssets=None, custom=custom)
    else:
        key = PortfolioKey.fromStr(entry['baseKey'])
        out.update(kind='strategic', key=entry['baseKey'], riskLevel=key.riskLevel,
                   allocationType=key.allocationType, excludeRealAssets=bool(key.excludeRealAssets),
                   custom=None)
    return out


def _customRates(entry):
    """The PWA's own rates where they priced it, as {schedule: rate or
    {fee group: rate}}; the register keeps them as text."""
    held = entry.get('customFees')
    if isinstance(held, str):
        held = json.loads(held) if held.strip() else None
    return held or None


def fromEntry(entry: dict) -> dict:
    """*entry* - a proposal as ``getProposal`` reads it - as ``forProposal``
    answers."""
    priced = bool(entry.get('includeFees'))
    return {
        'format': FORMAT,
        'proposalId': entry['proposalId'],
        'scenarioId': entry['scenarioId'],
        'sequence': entry['sequence'],
        'deliveredAt': entry['exportedAt'],
        'deliveredBy': entry['exportedBy'],
        'createdBy': entry.get('createdBy') or '',
        'primaryPwa': entry.get('primaryPwa') or '',
        'mandate': {
            'mandateSize': entry['mandateSize'], 'topAccountSize': entry['topAccountSize'],
            'currency': entry['currency'], 'hedging': entry['hedging'],
            'implementationType': entry['variant'],
            'custodian': entry.get('entity') or None, 'custodianName': entry.get('entityName') or None,
            'benchmark': entry.get('benchmark') or None,
            'benchmarkMnemonic': entry.get('benchmarkMnemonic') or None,
        },
        'portfolio': _portfolio(entry),
        'overlays': entry.get('overlays'),
        'strategicAllocation': entry.get('allocation'),
        'implementation': [_group(group) for group in entry.get('implemented') or []],
        'fundingSplit': entry.get('fundingSplit'),
        'fees': {'included': priced,
                 'schedule': entry.get('feeSchedule') if priced else None,
                 'level': entry.get('feeLevel') if priced else None,
                 'customRates': _customRates(entry) if priced else None,
                 'feeCardRevision': entry.get('feeCardRevision')},
        'conditions': entry.get('constructionConditions'),
        'catalogueRevision': entry.get('catalogueRevision'),
        'changedSince': changedSince(entry),
    }


def forProposal(proposalId) -> dict:
    """Everything the delivered proposal *proposalId* asks to be constructed.

    Raises ``ValidationError`` for something that is not a Proposal UID and
    ``UnknownProposal`` for one the register does not hold: an answer is
    always a proposal, never an empty one."""
    uid = proposalRegister.canonicalProposalId(proposalId)
    if not proposalRegister.isProposalId(uid):
        raise ValidationError('proposalId', _NOT_A_UID)
    entry = proposalRegister.getProposal(uid)
    if entry is None:
        raise UnknownProposal(uid)
    return fromEntry(entry)
