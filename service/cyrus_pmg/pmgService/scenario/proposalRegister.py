"""The proposal register - every delivered proposal, kept for ever (D69).

A scenario is a working session and expires in a day. A PROPOSAL is what a
session produced the moment someone pressed Download Excel, and it is kept
permanently in this store: who, for which PWA, at what mandate, the strategic
allocation that was proposed, the implemented model it became once sleeves
were attached, and the workbook itself, byte for byte.

The allocation is the PROPOSAL PORTFOLIO alone - the base column, the one the
implementation is built on. The columns it was compared against on screen are
analysis, not the proposal, and are not recorded.

Two pictures and one artefact. The pictures are JSON and are what the
register can be QUERIED on; the workbook is an opaque blob and is what it can
HAND BACK. Analytics and pricing have no columns here by decision - they are
inside the file, un-indexed, and that is the intended line.

Three properties the design holds to:

* Append-only. There is no update and no delete. A row is written once, in
  the same transaction as its file, and never touched again. If a proposal
  must ever be withdrawn that is a new row saying so, not a deletion.
* Self-contained. Product names, identifiers and vehicles are written into the
  implemented picture at export time, and every sleeve is pinned to the
  revision it was at (D65). A snapshot resolved against next year's library
  is a re-run, not a record.
* Record first, deliver second. The export endpoint writes here BEFORE it
  returns the bytes, and a failed write is a failed export. A register with
  silent holes is worse than none, because it will be trusted.

The store is a SQLite file the tool owns, on the same pattern as the sleeve
repository: SCENARIO_REGISTER_DB names it, a schema version lives in meta,
and a file from an earlier version is brought up to date before its first
session (dbSession, dbUpgrades). Sizes: ~13 KB of pictures and ~17 KB of
workbook per proposal, so ten thousand of them is ~300 MB. Reads are
primary-key lookups and stay flat with size; the panel's list names its
columns so the blobs are never read for rows nobody asked to download.
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import secrets

from sqlalchemy import and_, distinct, exists, false, func, or_

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import (PMGPTAccountRequest, PMGPTProposal,
                                                          PMGPTProposalSleeve, PMGPTRegisterMeta)

from . import dbSession
from . import entities as _entities
from . import fees, rules, sleeveRepo, sleeves
from . import products as _products
from .types import PortfolioKey, ValidationError
from .workbook import stampedProposalId

SCHEMA_VERSION = 18         # 2: customFees (D96); 3: the deck (D123); 4: the funding split (D148);
                            # 5: the overlay rules (D155); 6: the catalogue and fee card versions (D165, D166);
                            # 7: custom sleeves, and whether the strategic allocation was left out (D170);
                            # 8: custom portfolios (D171); 9: the other charges (D177);
                            # 10: the custodian / entity (D193);
                            # 11: the marketing warnings (D196);
                            # 12: the hedge fund notice confirmed (D198);
                            # 13: the notices raised and confirmed (D199);
                            # 14: the portfolio's benchmark and its mnemonic (D211);
                            # 15: the conditions its products came under, and the answers (D264);
                            # 16: the order a proposal's sleeves were recorded in (D305);
                            # 17: the tables take their PMGPT names (D308);
                            # 18: the account request's group account number (D323)
LIST_LIMIT_MAX = 500

_DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '..', '..', '..', 'var', 'proposals.db')

#: the list view's columns - named, never the whole row, so the files stay
#: where they are
_LIST_COLUMNS = ('proposalId', 'scenarioId', 'sequence', 'exportedAt', 'exportedBy', 'createdBy',
                 'primaryPwa', 'topAccountSize', 'mandateSize', 'currency', 'hedging', 'variant',
                 'baseKey', 'tacticalTilt', 'volPremium', 'includeFees',
                 'feeSchedule', 'feeLevel', 'customFees', 'workbookName', 'workbookBytes', 'workbookSha',
                 'deckName', 'deckBytes', 'deckSha', 'fundingSplit', 'overlays', 'catalogueRevision',
                 'feeCardRevision', 'departs', 'customPortfolio', 'entity', 'marketing', 'hedgeFundNotice',
                 'notices', 'benchmark', 'benchmarkMnemonic', 'constructionConditions')

#: what the implemented picture keeps of a product: identity and description,
#: never a fee or a cost
_ITEM_FIELDS = ('productId', 'name', 'assetClass', 'style', 'vehicle',
                'shareClass', 'source', 'liquidity', 'exposureCurrency',
                'printedPct', 'notional',
                # the weight before it was rounded for print (D316): kept for
                # whoever constructs the portfolio, never printed; None on
                # anything delivered before it
                'exactPct',
                # ISG's tick on the listing it held (D316), which tells one
                # mandate from another at the same currency and hedging
                'isg',
                # the initial allocation's figures, for a private-markets book
                # (D136); absent - None - on anything delivered before it
                'initialPct', 'initialNotional',
                # what a line holds its product in place of, below that one's
                # minimum (D192); None on anything delivered before it
                'standsIn',
                # the listing it held (D207, D208): its issue currency, hedging
                # and mandate code, its name, and - while lines stepped down
                # below a minimum - the one it stepped down from; None on
                # anything delivered before
                'issueCurrency', 'hedging', 'code', 'listing', 'steppedFrom',
                # the share class and listing it held (D218): the provider,
                # the class's ISIN and facts, and the listing's exchange,
                # CUSIP and SEDOL, with UCITS compliance for the regulation
                # and no ticker (D220); None on anything delivered before,
                # which is read as it reads now below
                'provider', 'isin', 'income', 'classCurrency', 'domicile', 'ucits',
                'replication', 'ukReporting', 'benchmark', 'exchange', 'cusip', 'sedol')

def dbPath() -> str:
    return os.path.abspath(os.getenv('SCENARIO_REGISTER_DB', '') or _DEFAULT_DB)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


@contextlib.contextmanager
def _reading(session=None):
    """The session a read is handed, or one of its own."""
    if session is not None:
        yield session
        return
    with dbSession.transaction('register', write=False) as own:
        yield own


# --------------------------------------------------------------- pictures ---

def allocationPicture(results) -> dict:
    """Picture one: the proposal portfolio's strategic allocation, with the
    analytics left out.

    Only the base column is kept. The results list arrives with the base
    first by construction and any comparisons after it; the comparisons were
    the analysis a PWA did on the way to this proposal, and the register is
    a record of the proposal, not of the analysis."""
    base = results[0] if results else {}
    return {
        'keyStr': base.get('keyStr'),
        'name': base.get('name'),
        'header': base.get('header'),
        'categories': [
            {'name': c['name'], 'weightPct': c['weightPct'],
             'assets': [{'reportingName': a['reportingName'], 'weightPct': a['weightPct']}
                        for a in c.get('assets', [])]}
            for c in base.get('categories', [])],
    }


def customAllocationPicture(model) -> dict:
    """Picture one for a custom portfolio (D171): its own allocation, by
    category, each category's asset classes as its products carry them, in
    the shape a strategic allocation is kept in."""
    from .sheetDoc import customLines
    custom = model['customPortfolio']
    return {
        'keyStr': None, 'kind': 'custom',
        'name': 'Custom portfolio ({} risk profile)'.format(custom['profileLabel']),
        'header': 'Custom portfolio',
        'categories': [
            {'name': name, 'weightPct': weight,
             'assets': [{'reportingName': a, 'weightPct': w} for a, w in classes]}
            for name, weight, classes in customLines(model)],
    }


def _pinSleeve(category: str, sleeveName, variant: str, key=None):
    """The (sleeveId, revision) a sleeve name resolves to right now, for the
    portfolio being implemented - the edition and version this proposal is
    being made against (D89)."""
    if not sleeveName:
        return None, None
    under = rules.sleeveCategory(category)
    for entry in sleeves.listSleeves(under, variant, key):
        if entry['name'] == sleeveName:
            full = sleeveRepo.getSleeve(entry['id'])
            return entry['id'], (full['revisions'] if full else None)
    return None, None


#: what the record keeps of a listing (D316): everything that identifies and
#: describes it, and - as for the line itself - never a fee, a cost or a yield
LISTING_KEPT = tuple(f for f in _products.LISTING_FIELDS
                     if f not in ('productCost', 'feeGroup', 'distributionYield'))


def _listingsAtDelivery(item) -> list:
    """Every listing of a line's product as the catalogue holds it at
    delivery (D316): each with its facts and the name it goes by, ``held``
    on the one the line holds, and ``offered`` false on one an answer under
    a condition set aside. Whoever constructs the portfolio chooses among
    them; the files name only the one held."""
    product = _products.get(item.get('productId'))
    every = _products.modernise(product)['listings'] if product else []
    held = _products.findListing(product, item) if product else None
    offered = item.get('listings')
    out = []
    for listing in every:
        kept = {field: listing.get(field) for field in LISTING_KEPT}
        kept['listing'] = _products.listingLabel(listing, every)
        kept['held'] = held is not None and _products.sameListing(listing, held)
        kept['offered'] = (offered is None
                           or any(_products.sameListing(listing, one) for one in offered))
        out.append(kept)
    return out


def implementedPicture(model: dict, variant: str, key=None, customSleeves=None) -> list:
    """Picture two: the implemented model, sleeves pinned to their revision,
    products carried by name, and no fee field anywhere. A custom sleeve
    (D170) pins to nothing - it was never in the library - and carries its
    products and weights as built, and who built it, instead; every line
    carries the strategic weight it began from beside the one implemented."""
    out = []
    builtByHand = bool(model.get('customPortfolio'))
    for group in model.get('groups', []):
        custom = group.get('custom')
        if builtByHand:
            # a custom portfolio has no sleeves to pin (D171)
            sleeveId = revision = None
        elif custom:
            sleeveId = revision = None
            built = (customSleeves or {}).get(rules.sleeveCategory(group['category'])) or {}
            custom = dict(custom, builtBy=built.get('builtBy') or '')
        else:
            sleeveId, revision = _pinSleeve(group['category'], group.get('sleeve'), variant, key)
        out.append({
            'category': group['category'],
            'weightPct': group['weightPct'],
            'strategicWeightPct': group.get('strategicWeightPct', group['weightPct']),
            'auto': bool(group.get('auto')),
            'sleeve': group.get('sleeve'),
            'sleeveId': sleeveId,
            'revision': revision,
            'custom': custom,
            'items': [dict({field: item.get(field) for field in _ITEM_FIELDS},
                           listings=_listingsAtDelivery(item))
                      for item in group.get('items', [])],
        })
    return out


# ------------------------------------------------------------ the UID ---

#: The shape of a Proposal UID: the desk's ``PMG-`` and twelve upper-case
#: hex digits (D315). The prefix keeps a letter and a hyphen at the front, so
#: Excel never reads one as a number. Filename-safe, URL-safe, and the
#: register's primary key. The earlier shape, ``pr_`` and twelve lower-case
#: hex digits, is still accepted: proposals delivered under it keep their id.
PROPOSAL_ID = re.compile(r'^(?:PMG-[0-9A-F]{12}|pr_[0-9a-f]{12})$')
PROPOSAL_PREFIX = 'PMG-'

#: how many fresh ids minting tries before it gives up; with 48 random bits
#: a second try is already a once-in-a-lifetime event
_MINT_TRIES = 20


def newProposalId() -> str:
    """Mint a Proposal UID that no proposal in the register already has.

    Minted BEFORE the workbook is written, not by the insert: the one id has
    to land in the file, in the file's name and in the row (D75), and only an
    id that exists before any of the three are made can be in all of them.
    A random id is checked against the register and drawn again if taken
    (D315); the primary key is the last word, refusing a second row for an
    id rather than overwriting the first."""
    for _ in range(_MINT_TRIES):
        candidate = PROPOSAL_PREFIX + secrets.token_hex(6).upper()
        if not _idTaken(candidate):
            return candidate
    raise RuntimeError('Could not mint an unused Proposal UID in {} tries.'.format(_MINT_TRIES))


def _idTaken(proposalId: str) -> bool:
    """Whether the register already holds a proposal under *proposalId*."""
    with dbSession.transaction('register', write=False) as session:
        return session.query(PMGPTProposal.proposalId).filter(
            PMGPTProposal.proposalId == proposalId).first() is not None


def canonicalProposalId(value) -> str:
    """A UID as someone typed or pasted it, in the case its shape is kept
    in: a PMG- id upper case, an earlier pr_ id lower case (D315)."""
    text = str(value or '').strip()
    return text.upper() if text.upper().startswith(PROPOSAL_PREFIX) else text.lower()


def isProposalId(value) -> bool:
    return isinstance(value, str) and bool(PROPOSAL_ID.match(value))


# ------------------------------------------------------------------ write ---

def _refuseUnmatchedFiles(proposalId, workbook, filename, deck, deckName) -> None:
    """The register checks rather than trusts: a workbook and a deck, each
    stamped with this UID and named with it (D75, D123)."""
    if not workbook:
        raise ValidationError('workbook', 'Nothing to record: the export produced no file.')
    if not isProposalId(proposalId):
        raise ValidationError('proposalId', 'Not a Proposal UID: {!r}.'.format(proposalId))
    stamped = stampedProposalId(workbook)
    if stamped != proposalId:
        raise ValidationError(
            'proposalId', 'The workbook is stamped {} but would be recorded as {}: a proposal '
            'has one UID.'.format(stamped or 'with no UID', proposalId))
    if proposalId not in filename:
        raise ValidationError(
            'proposalId', 'The filename {!r} does not carry the Proposal UID {}.'.format(
                filename, proposalId))
    if not deck or not deckName:
        raise ValidationError('deck', 'Nothing to record: a proposal is delivered as its '
                              'workbook and its deck together, and the deck is missing.')
    deckStamp = stampedProposalId(deck)
    if deckStamp != proposalId:
        raise ValidationError(
            'proposalId', 'The deck is stamped {} but would be recorded as {}: a proposal '
            'has one UID.'.format(deckStamp or 'with no UID', proposalId))
    if proposalId not in deckName:
        raise ValidationError(
            'proposalId', 'The deck name {!r} does not carry the Proposal UID {}.'.format(
                deckName, proposalId))


def _pricingColumns(implementation) -> dict:
    """What priced the proposal, where fees did."""
    priced = bool(implementation.get('includeFees'))
    return {
        'includeFees': 1 if priced else 0,
        'feeSchedule': implementation.get('feeSchedule') if priced else None,
        'feeLevel': implementation.get('feeLevel') if priced else None,
        # the PWA's rates go on the record only when they priced it (D96)
        'customFees': (json.dumps(implementation.get('customFees') or {})
                       if priced and fees.isCustom(implementation.get('feeLevel')) else None),
    }


def _fileColumns(workbook, filename, deck, deckName) -> dict:
    """Both files, each with its name, digest and size."""
    return {'workbook': bytes(workbook), 'workbookName': filename,
            'workbookSha': hashlib.sha256(workbook).hexdigest(), 'workbookBytes': len(workbook),
            'deck': bytes(deck), 'deckName': deckName,
            'deckSha': hashlib.sha256(deck).hexdigest(), 'deckBytes': len(deck)}


def _recordColumns(model, implementation, mandate, raised, builtByHand) -> dict:
    """What the files were made from beyond the choices: the split, the
    overlays, the custom build, the charges, the custodian, the notices, the
    benchmark and the conditions."""
    initial = model.get('initial') or {}
    return {
        # the split that parked the commitment, for a book with one (D148)
        'fundingSplit': json.dumps(initial.get('split')) if initial.get('split') else None,
        # the overlay rules in force and what each did (D155)
        'overlays': json.dumps(model['overlays']) if model.get('overlays') else None,
        # the strategic allocation left out of the files (D170)
        'departs': 1 if model.get('departs') else 0,
        # a portfolio built product by product (D171)
        'customPortfolio': json.dumps(builtByHand) if builtByHand else None,
        # the charges quoted beside the fees, when fees priced it (D177)
        'otherCharges': (json.dumps(implementation.get('otherCharges'))
                         if implementation.get('includeFees') and implementation.get('otherCharges')
                         else None),
        # the custodian / entity the account is held at (D193)
        'entity': getattr(mandate, 'entity', '') or None,
        # the notices raised and their confirmations (D199)
        'notices': json.dumps(raised) if raised else None,
        # the portfolio's benchmark the files named (D211)
        'benchmark': implementation.get('benchmark') or None,
        'benchmarkMnemonic': implementation.get('benchmarkMnemonic') or None,
        # the conditions its products came under and the answers given (D264)
        'constructionConditions': (json.dumps(implementation.get('constructionConditions'))
                                   if implementation.get('constructionConditions') else None),
    }


def record(proposalId: str, scenarioId: str, user: str, createdBy: str, basis, mandate,
           results, implementation: dict, model: dict, workbook: bytes, filename: str,
           deck: bytes = None, deckName: str = None) -> dict:
    """Write one delivered proposal. One transaction, one row, both files.

    A delivery is the workbook AND the deck, or nothing (D123): the deck is
    held to the workbook's own checks - stamped with this UID, named with
    it - and the row is refused without it. Keyword arguments only so the
    old call shape fails loudly rather than recording half a delivery.

    Raises on any failure, and the export endpoint lets that propagate: a
    proposal that could not be recorded is not delivered.

    *proposalId* is the UID the caller minted with ``newProposalId`` and wrote
    into the workbook and its name. There is only ever one UID for a finished
    proposal (D75), so the register checks rather than trusts: the workbook
    must be stamped with this id and the filename must carry it, or nothing is
    written. The column is the primary key, so an id can never take two rows."""
    _refuseUnmatchedFiles(proposalId, workbook, filename, deck, deckName)
    builtByHand = model.get('customPortfolio')
    allocation = customAllocationPicture(model) if builtByHand else allocationPicture(results)
    baseKey = (PortfolioKey.fromStr(results[0]['keyStr'])
               if results and results[0].get('keyStr') and not builtByHand else None)
    implemented = implementedPicture(model, implementation.get('variant'), baseKey,
                                     implementation.get('customSleeves'))
    # the versions it was priced with (D165, D166): a delivered proposal says
    # which catalogue and which fee card, now that both change in the console
    from . import products
    catalogueRevision = products.describeSource()['revision']
    feeCardRevision = fees.deliveryInfo()['revision'] if implementation.get('includeFees') else None
    # the notices it raised, each with who confirmed it, when, the words
    # ticked and the revision (D199) - the marketing warnings (D196) and the
    # hedge fund notice (D198) are notices now, so their columns stay for
    # what was delivered before
    from . import notices as _notices
    raised = _notices.delivered(implementation.get('raisedNotices') or [],
                                {'notices': implementation.get('notices') or {}})
    stamp = _now()
    with dbSession.transaction('register') as session:
        top = session.query(func.max(PMGPTProposal.sequence)).filter(
            PMGPTProposal.scenarioId == scenarioId).scalar()
        row = {'proposalId': proposalId, 'scenarioId': scenarioId, 'sequence': (top or 0) + 1,
               'exportedAt': stamp, 'exportedBy': user or '', 'createdBy': createdBy or '',
               'primaryPwa': mandate.primaryPwa,
               'topAccountSize': float(mandate.topAccountSize),
               'mandateSize': float(mandate.mandateSize),
               'currency': basis.currency, 'hedging': basis.hedging,
               'variant': implementation.get('variant') or '',
               'baseKey': allocation.get('keyStr') or '',
               'tacticalTilt': 1 if implementation.get('tacticalTilt') else 0,
               'volPremium': 1 if implementation.get('volPremium') else 0}
        row.update(_pricingColumns(implementation))
        row.update(allocation=json.dumps(allocation), implemented=json.dumps(implemented))
        row.update(_fileColumns(workbook, filename, deck, deckName))
        row.update(catalogueRevision=catalogueRevision, feeCardRevision=feeCardRevision)
        row.update(_recordColumns(model, implementation, mandate, raised, builtByHand))
        session.add(PMGPTProposal(**row))
        session.flush()
        pinned = [g for g in implemented if g.get('sleeve') and not builtByHand]
        for order, g in enumerate(pinned, start=1):
            session.add(PMGPTProposalSleeve(
                proposalId=proposalId, category=g['category'], sleeveId=g['sleeveId'],
                revision=g['revision'], sleeveName=g['sleeve'] or '',
                custom=json.dumps(g['custom']) if g.get('custom') else None, rowOrder=order))
        session.flush()
        return getProposal(proposalId, session=session)


# ------------------------------------------------------------------- read ---

def _rowToEntry(row) -> dict:
    entry = {key: row[key] for key in row if key not in ('allocation', 'implemented')}
    for flag in ('tacticalTilt', 'volPremium', 'includeFees'):
        entry[flag] = bool(entry[flag])
    if 'departs' in entry:
        entry['departs'] = bool(entry['departs'])
    if 'fundingSplit' in entry:
        entry['fundingSplit'] = json.loads(entry['fundingSplit']) if entry['fundingSplit'] else None
    if 'overlays' in entry:
        entry['overlays'] = json.loads(entry['overlays']) if entry['overlays'] else None
    if 'customPortfolio' in entry:
        entry['customPortfolio'] = (json.loads(entry['customPortfolio'])
                                    if entry['customPortfolio'] else None)
    if 'entity' in entry:
        # the id as recorded, and the name it goes by now (D193)
        entry['entityName'] = _entities.name(entry['entity']) if entry['entity'] else ''
    if 'marketing' in entry:
        entry['marketing'] = json.loads(entry['marketing']) if entry['marketing'] else None
    if 'hedgeFundNotice' in entry:
        entry['hedgeFundNotice'] = (json.loads(entry['hedgeFundNotice'])
                                    if entry['hedgeFundNotice'] else None)
    if 'notices' in entry:
        entry['notices'] = json.loads(entry['notices']) if entry['notices'] else None
    if 'constructionConditions' in entry:
        entry['constructionConditions'] = (json.loads(entry['constructionConditions'])
                                           if entry['constructionConditions'] else None)
    return entry


def fundingSplitText(split) -> str:
    """A recorded split in one line: ``r2 (default) Investment Grade Fixed
    Income 33.3333% · Public Equity 66.6667%``. Blank for none."""
    if not split:
        return ''
    return 'r{} ({}) {}'.format(
        split.get('revision'), 'default' if split.get('scope') == '*' else split.get('scope'),
        ' · '.join('{} {:g}%'.format(d['category'], d['weightPct'])
                   for d in split.get('destinations') or []))


#: a recorded rule's status as the register's text says it (D191, D310)
_STATUS_WORDS = {'nosleeve': 'no sleeve', 'custodian': 'not offered at {custodian}'}


def overlaysText(overlays) -> str:
    """A recorded overlay list in one line: ``r1 (default) 1 Tactical Tilts
    applied 8% · 2 Strategic Volatility Premium off``. Blank for none."""
    if not overlays:
        return ''
    return 'r{} ({}) {}'.format(
        overlays.get('revision'), 'default' if overlays.get('scope') == '*' else overlays.get('scope'),
        ' · '.join('{} {} {}{}'.format(i, r.get('name'), _STATUS_WORDS.get(r.get('status'),
                                                                           r.get('status') or '')
                                       .format(custodian=r.get('custodian') or 'the custodian'),
                                         ' {:.4g}%'.format(r['amount'])
                                         if r.get('status') == 'applied' and r.get('amount') is not None
                                         else '')
                   for i, r in enumerate(overlays.get('rules') or [], start=1)))


def _pins(session, proposalId) -> list:
    """A proposal's pinned sleeves as recorded, in the order they were."""
    return session.query(PMGPTProposalSleeve).filter_by(proposalId=proposalId).order_by(
        PMGPTProposalSleeve.rowOrder).all()


def _sleevesFor(session, proposalId) -> list:
    """The pinned sleeves, each carrying where the library is NOW - which is
    the one thing the register computes rather than stores."""
    out = []
    for row in _pins(session, proposalId):
        entry = {'category': row.category, 'sleeveId': row.sleeveId,
                 'revision': row.revision, 'sleeve': row.sleeveName,
                 'custom': json.loads(row.custom) if row.custom else None,
                 'nowRevision': None, 'archived': None, 'moved': False}
        if row.sleeveId is not None:
            current = sleeveRepo.getSleeve(row.sleeveId)
            if current is not None:
                entry['nowRevision'] = current['revisions']
                entry['archived'] = bool(current.get('archived'))
                entry['moved'] = (row.revision is not None
                                  and current['revisions'] != row.revision)
        out.append(entry)
    return out


def _heldAsNow(item) -> dict:
    """A recorded line as the levels read it (D218). One delivered before
    them named its Accumulating or Distributing as its share class, and its
    ISIN as its ticker: they are read as its income and its ISIN. The record
    itself is never changed."""
    if 'income' in item:
        return item
    out = dict(item)
    was = (out.get('shareClass') or '').strip()
    income = _products.INCOME_SHORT.get(was, was)
    out['income'] = income if income in _products.INCOMES else None
    if out['income']:
        out['shareClass'] = None
    ticker = (out.get('ticker') or '').strip()
    if ticker and _products.ISIN_RE.match(ticker.upper()):
        out['isin'], out['ticker'] = ticker.upper(), _products.NO_TICKER
    return out


def getProposal(proposalId: str, session=None):
    """One proposal with both pictures and its sleeve pins - and no blob."""
    with _reading(session) as session:
        row = session.query(PMGPTProposal).filter_by(proposalId=proposalId).first()
        if row is None:
            return None
        entry = _rowToEntry({name: getattr(row, name) for name in _LIST_COLUMNS})
        entry['allocation'] = json.loads(row.allocation)
        entry['implemented'] = json.loads(row.implemented)
        for group in entry['implemented']:
            group['items'] = [_heldAsNow(item) for item in group.get('items') or []]
        entry['sleeves'] = _sleevesFor(session, proposalId)
        return entry


def latestForScenario(scenarioId: str):
    """The proposal a scenario delivered last, as ``getProposal`` reads it,
    with ``delivered`` - how many it has delivered - or None for a scenario
    that has delivered none (D317)."""
    with dbSession.transaction('register', write=False) as session:
        rows = session.query(PMGPTProposal.proposalId).filter(
            PMGPTProposal.scenarioId == scenarioId).order_by(PMGPTProposal.sequence.desc()).all()
        if not rows:
            return None
        entry = getProposal(rows[0].proposalId, session)
    entry['delivered'] = len(rows)
    return entry


def deck(proposalId: str):
    """The delivered deck, or None - for an unknown proposal, and for one
    delivered before decks were (D123), which never had one."""
    with dbSession.transaction('register', write=False) as session:
        row = session.query(PMGPTProposal.deck, PMGPTProposal.deckName, PMGPTProposal.deckSha).filter(
            PMGPTProposal.proposalId == proposalId).first()
    if row is None or row.deck is None:
        return None
    return {'bytes': bytes(row.deck), 'name': row.deckName, 'sha': row.deckSha}


def workbook(proposalId: str):
    """The delivered file, or None. Fetched only when someone asks for it."""
    with dbSession.transaction('register', write=False) as session:
        row = session.query(PMGPTProposal.workbook, PMGPTProposal.workbookName,
                            PMGPTProposal.workbookSha).filter(
            PMGPTProposal.proposalId == proposalId).first()
    if row is None:
        return None
    return {'bytes': bytes(row.workbook), 'name': row.workbookName, 'sha': row.workbookSha}


def _where(exportedBy=None, primaryPwa=None, currency=None, variant=None,
           since=None, until=None, query='', exclude=None) -> list:
    """The filters in force, as what a query of the proposals is filtered
    by - all of them but the one on *exclude*."""
    held = PMGPTProposal
    clauses = []
    if exportedBy and exclude != 'exportedBy':
        clauses.append(held.exportedBy == exportedBy)
    if primaryPwa and exclude != 'primaryPwa':
        clauses.append(held.primaryPwa == primaryPwa)
    if currency and exclude != 'currency':
        clauses.append(held.currency == currency)
    if variant and exclude != 'variant':
        clauses.append(held.variant == variant)
    if since:
        clauses.append(held.exportedAt >= since)
    if until:
        clauses.append(held.exportedAt < until)
    if query:
        # in any case, on whatever database: both sides lower-cased
        like = '%' + query.lower() + '%'

        def has(column):
            return func.lower(column).like(like)
        pinned = exists().where(and_(PMGPTProposalSleeve.proposalId == held.proposalId,
                                     has(PMGPTProposalSleeve.sleeveName)))
        clauses.append(or_(has(held.primaryPwa), has(held.exportedBy), has(held.createdBy), has(held.baseKey),
                           has(held.variant), has(held.proposalId), has(held.customPortfolio), pinned))
    return clauses


def customIds(session=None) -> set:
    """The proposals delivered with a custom sleeve (D170)."""
    with _reading(session) as session:
        return {r[0] for r in session.query(PMGPTProposalSleeve.proposalId).filter(
            PMGPTProposalSleeve.custom.isnot(None)).distinct()}


def portfolioIds(session=None) -> set:
    """The proposals delivered as a custom portfolio (D171)."""
    with _reading(session) as session:
        return {r[0] for r in session.query(PMGPTProposal.proposalId).filter(
            PMGPTProposal.customPortfolio.isnot(None))}


def _computed(session, movedOnly=False, noAccountOnly=False, customOnly=False, portfolioOnly=False) -> list:
    """The two views that cannot be a filter on a column (D116): sleeves the
    library has moved past, and proposals with no account opening request.
    Both resolve to a set of ids, so they become one filter that every
    part of the answer - the page, the total, the facets, the summary and the
    CSV - is built with, rather than a filter applied to the page alone."""
    if not movedOnly and not noAccountOnly and not customOnly and not portfolioOnly:
        return []
    ids = set(movedCounts(session)) if movedOnly else None
    if noAccountOnly:
        without = {r[0] for r in session.query(PMGPTProposal.proposalId)} - requestedIds(session)
        ids = without if ids is None else (ids & without)
    if customOnly:
        held = customIds(session)
        ids = held if ids is None else (ids & held)
    if portfolioOnly:
        held = portfolioIds(session)
        ids = held if ids is None else (ids & held)
    if not ids:
        return [false()]
    return [PMGPTProposal.proposalId.in_(sorted(ids))]


def _cursorClause(before) -> list:
    if not before or '|' not in before:
        return []
    at, _, ident = before.partition('|')
    return [or_(PMGPTProposal.exportedAt < at,
                and_(PMGPTProposal.exportedAt == at, PMGPTProposal.proposalId < ident))]


#: the saved views the console offers, in the order it shows them (D116).
#: Each is a predicate over the register as a whole, not another filter on
#: the one in force - pressing one replaces the filters rather than adding to
#: them, which is what makes the counts readable.
VIEW_KEYS = ('recent', 'week', 'mine', 'moved', 'noAccount', 'custom', 'portfolios', 'all')


def movedCounts(session=None) -> dict:
    """proposalId -> how many of its pinned sleeves the library has moved past
    or archived since delivery. One read of the pins against one map of the
    library, rather than a lookup per pin (D116)."""
    with _reading(session) as session:
        current = sleeveRepo.revisionMap()
        out = {}
        for proposalId, sleeveId, revision in session.query(
                PMGPTProposalSleeve.proposalId, PMGPTProposalSleeve.sleeveId, PMGPTProposalSleeve.revision):
            if sleeveId is None or revision is None:
                continue
            now = current.get(sleeveId)
            if now is None:
                continue
            revisions, archived = now
            if archived or revisions != revision:
                out[proposalId] = out.get(proposalId, 0) + 1
        return out


def requestedIds(session=None) -> set:
    """The proposals that already have an account opening request (D76). The
    requests are kept beside the proposals, so this is a read rather than a
    call."""
    with _reading(session) as session:
        return {r[0] for r in session.query(PMGPTAccountRequest.proposalId).distinct()}


def _summarise(session, where) -> dict:
    """What the rows in force come to: how many, the mandate they total, how
    many advisors, and the span of dates. A mandate is in dollars whatever
    its base currency (D183), so one total adds them all."""
    held = PMGPTProposal
    n, pwas, mandate, first, last = session.query(
        func.count(held.proposalId), func.count(distinct(held.primaryPwa)), func.sum(held.mandateSize),
        func.min(held.exportedAt), func.max(held.exportedAt)).filter(*where).one()
    return {'proposals': n, 'pwas': pwas, 'mandate': mandate,
            'earliest': first or '', 'latest': last or ''}


def viewCounts(user: str = '') -> dict:
    """How many proposals each saved view holds, over the whole register. The
    counts are the point: *3 with sleeves moved* is worth reading before it is
    pressed (D116)."""
    with dbSession.transaction('register', write=False) as session:
        def ago(days):
            return (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec='seconds')

        def count(*where):
            return session.query(func.count(PMGPTProposal.proposalId)).filter(*where).scalar()
        ids = {r[0] for r in session.query(PMGPTProposal.proposalId)}
        return {
            'recent': count(PMGPTProposal.exportedAt >= ago(90)),
            'week': count(PMGPTProposal.exportedAt >= ago(7)),
            'mine': count(PMGPTProposal.exportedBy == user) if user else 0,
            'moved': len(movedCounts(session)),
            'noAccount': len(ids - requestedIds(session)),
            'custom': len(customIds(session)),
            'portfolios': len(portfolioIds(session)),
            'all': count(),
        }


def listProposals(exportedBy=None, primaryPwa=None, currency=None, variant=None,
                  since=None, until=None, query='', limit=100, before=None,
                  movedOnly=False, noAccountOnly=False, customOnly=False,
                  portfolioOnly=False) -> dict:
    """A page of the register, newest first, with the counts that frame it.
    Facets count over the rows that pass every OTHER filter (D63)."""
    limit = max(1, min(int(limit or 100), LIST_LIMIT_MAX))
    query = (query or '').strip()
    held = PMGPTProposal
    with dbSession.transaction('register', write=False) as session:
        extra = _computed(session, movedOnly, noAccountOnly, customOnly, portfolioOnly)
        where = _where(exportedBy, primaryPwa, currency, variant, since, until, query) + extra
        # the columns by name, never the whole row: the files stay where they are
        rows = session.query(*[getattr(held, name) for name in _LIST_COLUMNS]).filter(
            *(where + _cursorClause(before))).order_by(
            held.exportedAt.desc(), held.proposalId.desc()).limit(limit + 1).all()
        entries = [_rowToEntry(dict(zip(_LIST_COLUMNS, r))) for r in rows[:limit]]
        for entry in entries:
            entry['cursor'] = '{}|{}'.format(entry['exportedAt'], entry['proposalId'])
            entry['sleeves'] = [
                {'category': s.category, 'sleeve': s.sleeveName, 'revision': s.revision,
                 'custom': json.loads(s.custom) if s.custom else None}
                for s in _pins(session, entry['proposalId'])]
        # what has happened since delivery, for the whole page at once: which
        # pins the library has moved past, and which proposals have an account
        # opening request. Both were readable only inside one record (D116).
        moved = movedCounts(session)
        requested = requestedIds(session)
        for entry in entries:
            entry['moved'] = moved.get(entry['proposalId'], 0)
            entry['accountRequested'] = entry['proposalId'] in requested
        nextCursor = entries[-1]['cursor'] if len(rows) > limit and entries else None

        def count(dimension):
            column, n = getattr(held, dimension), func.count(held.proposalId)
            among = _where(exportedBy, primaryPwa, currency, variant, since, until, query,
                           exclude=dimension) + extra
            return dict(session.query(column, n).filter(*among).group_by(column).order_by(
                n.desc(), column).all())

        total = session.query(func.count(held.proposalId)).filter(*where).scalar()
        return {'entries': entries, 'next': nextCursor, 'total': total,
                'summary': _summarise(session, where),
                'facets': {d: count(d) for d in ('exportedBy', 'primaryPwa', 'currency', 'variant')}}


def describe() -> dict:
    with dbSession.transaction('register', write=False) as session:
        n, size, first, last = session.query(
            func.count(PMGPTProposal.proposalId), func.coalesce(func.sum(PMGPTProposal.workbookBytes), 0),
            func.min(PMGPTProposal.exportedAt), func.max(PMGPTProposal.exportedAt)).one()
        version = dbSession.metaValue(session, PMGPTRegisterMeta, 'schemaVersion', SCHEMA_VERSION)
    return {'path': dbPath(), 'proposals': n, 'workbookBytes': size,
            'earliest': first or '', 'latest': last or '', 'schemaVersion': int(version)}


# ----------------------------------------------------------------- export ---

EXPORT_COLUMNS = ['ProposalId', 'ScenarioId', 'Sequence', 'ExportedAt', 'ExportedBy', 'CreatedBy',
                  'PrimaryPwa', 'TopAccountSize', 'MandateSize', 'Currency', 'Hedging', 'Variant',
                  'BasePortfolio', 'TacticalTilt', 'VolPremium', 'IncludeFees',
                  'FeeSchedule', 'FeeLevel', 'CustomFees', 'Sleeves', 'WorkbookName',
                  'WorkbookBytes', 'WorkbookSha', 'FundingSplit', 'Overlays',
                  'CatalogueVersion', 'FeeCardVersion', 'CustomSleeves', 'StrategicAllocation',
                  'CustomPortfolio', 'Entity', 'MarketingWarnings', 'HedgeFundNotice', 'Notices',
                  'Benchmark', 'BenchmarkMnemonic', 'ConstructionConditions']


def marketingText(warnings) -> str:
    """The marketing warnings in one line (D196): ``Hedge Funds 10% - not by
    GSBE, Middle East - acknowledged by jtaylor 2026-10-22 14:05``. Blank for
    none."""
    out = []
    for w in warnings or []:
        held = ', '.join('{} {:g}%'.format(m['name'], round(float(m['weightPct']), 2))
                         for m in w.get('matched') or [])
        ack = ('acknowledged by {} {}'.format(w['acknowledgedBy'] or 'someone',
                                              (w.get('acknowledgedAt') or '').replace('T', ' ')[:16])
               if w.get('acknowledgedAt') else 'not acknowledged')
        out.append('{} - not by {} - {}'.format(held, ', '.join(w.get('bannedNames') or w.get('banned') or []),
                                               ack))
    return '; '.join(out)


def hedgeFundNoticeText(notice) -> str:
    """The hedge fund notice in one line (D198): ``confirmed by jtaylor
    2026-10-23 14:05 (wording r3) - holds Ashfield Select Equity L/S``.
    Blank for a proposal that holds no hedge fund."""
    if not notice:
        return ''
    said = ('confirmed by {} {} (wording r{})'.format(
        notice.get('by') or 'someone', (notice.get('at') or '').replace('T', ' ')[:16],
        notice.get('revision', 0)) if notice.get('at') else 'not confirmed')
    return '{} - holds {}'.format(said, ', '.join(notice.get('holds') or []))


def noticesText(raised) -> str:
    """The notices a proposal raised in one line (D199): ``Hedge funds ·
    DNE eligibility - confirmed by jtaylor 2026-10-23 14:05 (r3, ticked) -
    raised by HFM & ART``. Blank for none."""
    out = []
    for n in raised or []:
        done = n.get('confirmed') or {}
        said = ('confirmed by {} {} (r{}{})'.format(
            done.get('by') or 'someone', (done.get('at') or '').replace('T', ' ')[:16],
            done.get('revision', 0), ', ticked' if done.get('ticked') else '')
            if done.get('at') else 'not confirmed')
        out.append('{} - {} - raised by {}'.format(n.get('name'), said, ', '.join(n.get('holds') or [])))
    return '; '.join(out)


def conditionsText(asked) -> str:
    """The conditions a proposal's products came under in one line (D264):
    ``Strategy X SMA - Who is this proposal for? A partner (jtaylor
    2026-12-02 14:05)``. Blank for none."""
    return '; '.join('{} - {} {} ({} {})'.format(
        q.get('name'), q.get('words'), q.get('label') or 'not answered', q.get('by') or 'someone',
        (q.get('at') or '').replace('T', ' ')[:16]) for q in asked or [])


def customPortfolioText(custom) -> str:
    """A custom portfolio in one line (D171): ``Moderate risk profile -
    built by jtaylor - approved by fbarker``. Blank for a strategic one."""
    if not custom:
        return ''
    return ' - '.join(x for x in (
        '{} risk profile'.format(custom.get('profileLabel') or custom.get('profile')),
        'built by ' + custom['builtBy'] if custom.get('builtBy') else '',
        'approved by ' + custom['approvedBy'] if custom.get('approvedBy') else '') if x)


def customText(category, custom) -> str:
    """A custom sleeve in one line: ``Investment Grade Fixed Income: 50% of the
    portfolio - GSAM Intermediate Credit SMA 30% · ...``."""
    if custom.get('mode') == 'portfolio':
        how = '{:g}% of the portfolio'.format(round(float(custom.get('totalPct') or 0.0), 4))
    else:
        how = '% of the sleeve'
    return '{}: {} - {}'.format(category, how, ' · '.join(
        '{} {:g}%'.format(p['productId'], p['weightPct']) for p in custom.get('products') or []))


def exportRows(**filters) -> list:
    """The register as a table under the same filters, every page of it."""
    out, before = [], None
    while True:
        page = listProposals(limit=LIST_LIMIT_MAX, before=before, **filters)
        for e in page['entries']:
            pins = '; '.join('{}={}{}'.format(s['category'], s['sleeve'],
                                              ' (custom)' if s.get('custom')
                                              else '@r{}'.format(s['revision']))
                             for s in e['sleeves'])
            built = '; '.join(customText(s['category'], s['custom'])
                              for s in e['sleeves'] if s.get('custom'))
            out.append((e['proposalId'], e['scenarioId'], e['sequence'], e['exportedAt'],
                        e['exportedBy'], e['createdBy'], e['primaryPwa'], e['topAccountSize'],
                        e['mandateSize'], e['currency'], e['hedging'], e['variant'],
                        'Custom' if e.get('customPortfolio') else e['baseKey'],
                        int(e['tacticalTilt']), int(e['volPremium']),
                        int(e['includeFees']), e['feeSchedule'] or '', e['feeLevel'] or '',
                        e.get('customFees') or '', pins,
                        e['workbookName'], e['workbookBytes'], e['workbookSha'],
                        fundingSplitText(e.get('fundingSplit')),
                        overlaysText(e.get('overlays')),
                        e.get('catalogueRevision') or '', e.get('feeCardRevision') or '',
                        built, 'Left out' if e.get('departs') or e.get('customPortfolio')
                        else 'Included', customPortfolioText(e.get('customPortfolio')),
                        _entities.name(e['entity']) if e.get('entity') else '',
                        marketingText(e.get('marketing')),
                        hedgeFundNoticeText(e.get('hedgeFundNotice')),
                        noticesText(e.get('notices')),
                        # the portfolio's benchmark the files named (D211)
                        e.get('benchmark') or '', e.get('benchmarkMnemonic') or '',
                        # the conditions its products came under, and the answers (D264)
                        conditionsText(e.get('constructionConditions'))))
        if not page['next'] or not page['entries']:
            return out
        before = page['next']
