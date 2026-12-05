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
and a migration runs on connect. Sizes: ~13 KB of pictures and ~17 KB of
workbook per proposal, so ten thousand of them is ~300 MB. Reads are
primary-key lookups and stay flat with size; the panel's list names its
columns so the blobs are never read for rows nobody asked to download.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading

from . import entities as _entities
from . import fees, rules, sleeveRepo, sleeves
from . import products as _products
from .types import PortfolioKey, ValidationError
from .workbook import stampedProposalId

SCHEMA_VERSION = 15         # 2: customFees (D96); 3: the deck (D123); 4: the funding split (D148);
                            # 5: the overlay rules (D155); 6: the catalogue and fee card versions (D165, D166);
                            # 7: custom sleeves, and whether the strategic allocation was left out (D170);
                            # 8: custom portfolios (D171); 9: the other charges (D177);
                            # 10: the custodian / entity (D193);
                            # 11: the marketing warnings (D196);
                            # 12: the hedge fund notice confirmed (D198);
                            # 13: the notices raised and confirmed (D199);
                            # 14: the portfolio's benchmark and its mnemonic (D211);
                            # 15: the conditions its products came under, and the answers (D264)
LIST_LIMIT_MAX = 500

_DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '..', '..', '..', 'var', 'proposals.db')

_SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
    proposalId     TEXT PRIMARY KEY,
    scenarioId     TEXT NOT NULL,
    sequence       INTEGER NOT NULL,
    exportedAt     TEXT NOT NULL,
    exportedBy     TEXT NOT NULL,
    createdBy      TEXT NOT NULL DEFAULT '',
    primaryPwa     TEXT NOT NULL,
    topAccountSize REAL NOT NULL,
    mandateSize    REAL NOT NULL,
    currency       TEXT NOT NULL,
    hedging        TEXT NOT NULL,
    variant        TEXT NOT NULL,
    baseKey        TEXT NOT NULL,
    tacticalTilt   INTEGER NOT NULL,
    volPremium     INTEGER NOT NULL,
    includeFees    INTEGER NOT NULL,
    feeSchedule    TEXT,
    feeLevel       TEXT,
    customFees     TEXT,
    allocation     TEXT NOT NULL,
    implemented    TEXT NOT NULL,
    workbook       BLOB NOT NULL,
    workbookName   TEXT NOT NULL,
    workbookSha    TEXT NOT NULL,
    workbookBytes  INTEGER NOT NULL,
    deck           BLOB,
    deckName       TEXT,
    deckSha        TEXT,
    deckBytes      INTEGER,
    fundingSplit   TEXT,
    overlays       TEXT,
    catalogueRevision INTEGER,
    feeCardRevision   INTEGER,
    departs           INTEGER,
    customPortfolio   TEXT,
    otherCharges      TEXT,
    entity            TEXT,
    marketing         TEXT,
    hedgeFundNotice   TEXT,
    notices           TEXT,
    benchmark         TEXT,
    benchmarkMnemonic TEXT,
    constructionConditions TEXT,
    UNIQUE (scenarioId, sequence)
);
CREATE TABLE IF NOT EXISTS proposalSleeves (
    proposalId TEXT NOT NULL REFERENCES proposals(proposalId),
    category   TEXT NOT NULL,
    sleeveId   INTEGER,
    revision   INTEGER,
    sleeveName TEXT NOT NULL,
    custom     TEXT,
    PRIMARY KEY (proposalId, category)
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS p_at  ON proposals (exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_by  ON proposals (exportedBy, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_pwa ON proposals (primaryPwa, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_ccy ON proposals (currency, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_var ON proposals (variant, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_sc  ON proposals (scenarioId, sequence);
CREATE INDEX IF NOT EXISTS ps_sleeve ON proposalSleeves (sleeveId);
"""

#: the list view's columns - named, never SELECT *, so the blobs stay on disk
_LIST_COLUMNS = ('proposalId, scenarioId, sequence, exportedAt, exportedBy, createdBy, '
                 'primaryPwa, topAccountSize, mandateSize, currency, hedging, variant, '
                 'baseKey, tacticalTilt, volPremium, includeFees, '
                 'feeSchedule, feeLevel, customFees, workbookName, workbookBytes, workbookSha, '
                 'deckName, deckBytes, deckSha, fundingSplit, overlays, catalogueRevision, '
                 'feeCardRevision, departs, customPortfolio, entity, marketing, hedgeFundNotice, notices, '
                 'benchmark, benchmarkMnemonic, constructionConditions')

#: what the implemented picture keeps of a product: identity and description,
#: never a fee or a cost
_ITEM_FIELDS = ('productId', 'name', 'assetClass', 'style', 'vehicle',
                'shareClass', 'source', 'liquidity', 'exposureCurrency',
                'printedPct', 'notional',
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

_lock = threading.Lock()


def dbPath() -> str:
    return os.path.abspath(os.getenv('SCENARIO_REGISTER_DB', '') or _DEFAULT_DB)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _connect() -> sqlite3.Connection:
    path = dbPath()
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    with _lock:
        conn.executescript(_SCHEMA)
        # a renamed implementation type's old name, once (D235)
        from . import renames
        renames.renameStored(conn)
        # a register opened before the column existed gains it here (D96);
        # CREATE IF NOT EXISTS leaves an existing table alone
        held = {row[1] for row in conn.execute('PRAGMA table_info(proposals)')}
        if 'customFees' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN customFees TEXT')
        # and the deck that is delivered with every workbook from D123 on;
        # a row from before keeps NULLs, which is the truth about it
        for column, kind in (('deck', 'BLOB'), ('deckName', 'TEXT'),
                             ('deckSha', 'TEXT'), ('deckBytes', 'INTEGER')):
            if column not in held:
                conn.execute('ALTER TABLE proposals ADD COLUMN {} {}'.format(column, kind))
        # and, from D148, which revision of the private-markets funding split
        # parked a private-markets book's commitment; NULL for any other book,
        # and for anything delivered before - the split was then D136's thirds
        if 'fundingSplit' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN fundingSplit TEXT')
        # and, from D155, which overlay rules made the implemented book and
        # what each did; NULL for anything delivered before - then the tilt
        # and the premium were the code's, as the two flags record
        if 'overlays' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN overlays TEXT')
        # and the versions of the product catalogue and of the fee card it
        # was priced with (D165, D166) - the fee card's only when fees priced
        # it; NULL for anything delivered before, when both were files
        for column in ('catalogueRevision', 'feeCardRevision'):
            if column not in held:
                conn.execute('ALTER TABLE proposals ADD COLUMN {} INTEGER'.format(column))
        # and whether its custom sleeves moved a category's weight and so left
        # the strategic allocation out of the files, and each custom sleeve's
        # products and weights (D170); NULL for anything delivered before
        # custom sleeves existed
        if 'departs' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN departs INTEGER')
        # a proposal built product by product: its profile, who built and
        # who approved it, its limits and figures (D171); NULL for every
        # strategic proposal
        if 'customPortfolio' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN customPortfolio TEXT')
        # the charges the PWA quoted beside the fees (D177); NULL for an
        # unpriced proposal and for anything delivered before
        if 'otherCharges' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN otherCharges TEXT')
        # the custodian / entity the account is held at, by id (D193); NULL
        # for anything delivered before it
        if 'entity' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN entity TEXT')
        # the marketing warnings the allocation raised and who acknowledged
        # each (D196); NULL for none, and for anything delivered before
        if 'marketing' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN marketing TEXT')
        # the hedge fund notice confirmed, for a proposal holding a hedge fund
        # (D198); NULL for one that holds none, and for anything delivered before
        if 'hedgeFundNotice' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN hedgeFundNotice TEXT')
        # the notices the delivered proposal raised and who confirmed each
        # (D199); NULL for none, and for anything delivered before
        if 'notices' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN notices TEXT')
        # the conditions the delivered proposal's products came under, each with
        # its answer and who gave it (D264); NULL for none, and for anything
        # delivered before
        if 'constructionConditions' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN constructionConditions TEXT')
        # the portfolio's benchmark the files named (D211); NULL for none,
        # and for anything delivered before
        if 'benchmark' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN benchmark TEXT')
        if 'benchmarkMnemonic' not in held:
            conn.execute('ALTER TABLE proposals ADD COLUMN benchmarkMnemonic TEXT')
        pins = {row[1] for row in conn.execute('PRAGMA table_info(proposalSleeves)')}
        if 'custom' not in pins:
            conn.execute('ALTER TABLE proposalSleeves ADD COLUMN custom TEXT')
        conn.execute("INSERT OR IGNORE INTO meta VALUES ('schemaVersion', ?)",
                     (str(SCHEMA_VERSION),))
        conn.execute("UPDATE meta SET value = ? WHERE key = 'schemaVersion'",
                     (str(SCHEMA_VERSION),))
        conn.execute("INSERT OR IGNORE INTO meta VALUES ('openedAt', ?)", (_now(),))
        conn.commit()
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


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
            'items': [{field: item.get(field) for field in _ITEM_FIELDS}
                      for item in group.get('items', [])],
        })
    return out


# ------------------------------------------------------------ the UID ---

#: The shape of a Proposal UID: ``pr_`` and twelve hex digits. Lower case,
#: filename-safe, URL-safe, and the register's primary key.
PROPOSAL_ID = re.compile(r'^pr_[0-9a-f]{12}$')


def newProposalId() -> str:
    """Mint a Proposal UID.

    Minted BEFORE the workbook is written, not by the insert: the one id has
    to land in the file, in the file's name and in the row (D75), and only an
    id that exists before any of the three are made can be in all of them."""
    return 'pr_' + secrets.token_hex(6)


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
    return {'workbook': sqlite3.Binary(workbook), 'workbookName': filename,
            'workbookSha': hashlib.sha256(workbook).hexdigest(), 'workbookBytes': len(workbook),
            'deck': sqlite3.Binary(deck), 'deckName': deckName,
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
    conn = _connect()
    try:
        with conn:
            sequence = conn.execute(
                'SELECT COALESCE(MAX(sequence), 0) + 1 FROM proposals WHERE scenarioId = ?',
                (scenarioId,)).fetchone()[0]
            row = {'proposalId': proposalId, 'scenarioId': scenarioId, 'sequence': sequence,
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
            conn.execute('INSERT INTO proposals ({}) VALUES ({})'.format(
                ', '.join(row), ','.join('?' * len(row))), tuple(row.values()))
            conn.executemany(
                'INSERT INTO proposalSleeves (proposalId, category, sleeveId, revision, sleeveName, '
                'custom) VALUES (?,?,?,?,?,?)',
                [(proposalId, g['category'], g['sleeveId'], g['revision'], g['sleeve'] or '',
                  json.dumps(g['custom']) if g.get('custom') else None)
                 for g in implemented if g.get('sleeve') and not builtByHand])
        return getProposal(proposalId, conn=conn)
    finally:
        conn.close()


# ------------------------------------------------------------------- read ---

def _rowToEntry(row) -> dict:
    entry = {key: row[key] for key in row.keys() if key not in ('allocation', 'implemented')}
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


#: a recorded rule's status as the register's text says it (D191)
_STATUS_WORDS = {'nosleeve': 'no sleeve'}


def overlaysText(overlays) -> str:
    """A recorded overlay list in one line: ``r1 (default) 1 Tactical Tilts
    applied 8% · 2 Strategic Volatility Premium off``. Blank for none."""
    if not overlays:
        return ''
    return 'r{} ({}) {}'.format(
        overlays.get('revision'), 'default' if overlays.get('scope') == '*' else overlays.get('scope'),
        ' · '.join('{} {} {}{}'.format(i, r.get('name'), _STATUS_WORDS.get(r.get('status'),
                                                                           r.get('status') or ''),
                                         ' {:.4g}%'.format(r['amount'])
                                         if r.get('status') == 'applied' and r.get('amount') is not None
                                         else '')
                   for i, r in enumerate(overlays.get('rules') or [], start=1)))


def _sleevesFor(conn, proposalId) -> list:
    """The pinned sleeves, each carrying where the library is NOW - which is
    the one thing the register computes rather than stores."""
    out = []
    for row in conn.execute('SELECT category, sleeveId, revision, sleeveName, custom '
                            'FROM proposalSleeves WHERE proposalId = ? ORDER BY rowid',
                            (proposalId,)):
        entry = {'category': row['category'], 'sleeveId': row['sleeveId'],
                 'revision': row['revision'], 'sleeve': row['sleeveName'],
                 'custom': json.loads(row['custom']) if row['custom'] else None,
                 'nowRevision': None, 'archived': None, 'moved': False}
        if row['sleeveId'] is not None:
            current = sleeveRepo.getSleeve(row['sleeveId'])
            if current is not None:
                entry['nowRevision'] = current['revisions']
                entry['archived'] = bool(current.get('archived'))
                entry['moved'] = (row['revision'] is not None
                                  and current['revisions'] != row['revision'])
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


def getProposal(proposalId: str, conn=None):
    """One proposal with both pictures and its sleeve pins - and no blob."""
    own = conn is None
    conn = conn or _connect()
    try:
        row = conn.execute(
            'SELECT {}, allocation, implemented FROM proposals WHERE proposalId = ?'.format(
                _LIST_COLUMNS), (proposalId,)).fetchone()
        if row is None:
            return None
        entry = _rowToEntry(row)
        entry['allocation'] = json.loads(row['allocation'])
        entry['implemented'] = json.loads(row['implemented'])
        for group in entry['implemented']:
            group['items'] = [_heldAsNow(item) for item in group.get('items') or []]
        entry['sleeves'] = _sleevesFor(conn, proposalId)
        return entry
    finally:
        if own:
            conn.close()


def deck(proposalId: str):
    """The delivered deck, or None - for an unknown proposal, and for one
    delivered before decks were (D123), which never had one."""
    conn = _connect()
    try:
        row = conn.execute('SELECT deck, deckName, deckSha FROM proposals '
                           'WHERE proposalId = ?', (proposalId,)).fetchone()
        if row is None or row['deck'] is None:
            return None
        return {'bytes': bytes(row['deck']), 'name': row['deckName'], 'sha': row['deckSha']}
    finally:
        conn.close()


def workbook(proposalId: str):
    """The delivered file, or None. Fetched only when someone asks for it."""
    conn = _connect()
    try:
        row = conn.execute('SELECT workbook, workbookName, workbookSha FROM proposals '
                           'WHERE proposalId = ?', (proposalId,)).fetchone()
        if row is None:
            return None
        return {'bytes': bytes(row['workbook']), 'name': row['workbookName'],
                'sha': row['workbookSha']}
    finally:
        conn.close()


def _where(exportedBy=None, primaryPwa=None, currency=None, variant=None,
           since=None, until=None, query='', exclude=None):
    clauses, args = [], []
    if exportedBy and exclude != 'exportedBy':
        clauses.append('p.exportedBy = ?'); args.append(exportedBy)
    if primaryPwa and exclude != 'primaryPwa':
        clauses.append('p.primaryPwa = ?'); args.append(primaryPwa)
    if currency and exclude != 'currency':
        clauses.append('p.currency = ?'); args.append(currency)
    if variant and exclude != 'variant':
        clauses.append('p.variant = ?'); args.append(variant)
    if since:
        clauses.append('p.exportedAt >= ?'); args.append(since)
    if until:
        clauses.append('p.exportedAt < ?'); args.append(until)
    if query:
        like = '%' + query + '%'
        clauses.append('(p.primaryPwa LIKE ? OR p.exportedBy LIKE ? OR p.createdBy LIKE ? '
                       'OR p.baseKey LIKE ? OR p.variant LIKE ? OR p.proposalId LIKE ? '
                       'OR p.customPortfolio LIKE ? '
                       'OR EXISTS (SELECT 1 FROM proposalSleeves s WHERE s.proposalId = p.proposalId '
                       'AND s.sleeveName LIKE ?))')
        args.extend([like] * 8)
    return (' AND '.join(clauses) or '1 = 1'), args


def customIds(conn=None) -> set:
    """The proposals delivered with a custom sleeve (D170)."""
    own = conn is None
    conn = conn or _connect()
    try:
        return {r[0] for r in conn.execute(
            'SELECT DISTINCT proposalId FROM proposalSleeves WHERE custom IS NOT NULL')}
    finally:
        if own:
            conn.close()


def portfolioIds(conn=None) -> set:
    """The proposals delivered as a custom portfolio (D171)."""
    own = conn is None
    conn = conn or _connect()
    try:
        return {r[0] for r in conn.execute(
            'SELECT proposalId FROM proposals WHERE customPortfolio IS NOT NULL')}
    finally:
        if own:
            conn.close()


def _computed(conn, movedOnly=False, noAccountOnly=False, customOnly=False, portfolioOnly=False):
    """The two views that cannot be a WHERE on a column (D116): sleeves the
    library has moved past, and proposals with no account opening request.
    Both resolve to a set of ids, so they become one IN clause that every
    part of the answer - the page, the total, the facets, the summary and the
    CSV - is built with, rather than a filter applied to the page alone."""
    if not movedOnly and not noAccountOnly and not customOnly and not portfolioOnly:
        return '', []
    ids = set(movedCounts(conn)) if movedOnly else None
    if noAccountOnly:
        without = {r[0] for r in conn.execute('SELECT proposalId FROM proposals')} - requestedIds(conn)
        ids = without if ids is None else (ids & without)
    if customOnly:
        held = customIds(conn)
        ids = held if ids is None else (ids & held)
    if portfolioOnly:
        held = portfolioIds(conn)
        ids = held if ids is None else (ids & held)
    if not ids:
        return ' AND 0 = 1', []
    return ' AND p.proposalId IN ({})'.format(','.join('?' * len(ids))), sorted(ids)


def _cursorClause(before):
    if not before or '|' not in before:
        return '1 = 1', []
    at, _, ident = before.partition('|')
    return '(p.exportedAt < ? OR (p.exportedAt = ? AND p.proposalId < ?))', [at, at, ident]


#: the saved views the console offers, in the order it shows them (D116).
#: Each is a predicate over the register as a whole, not another filter on
#: the one in force - pressing one replaces the filters rather than adding to
#: them, which is what makes the counts readable.
VIEW_KEYS = ('recent', 'week', 'mine', 'moved', 'noAccount', 'custom', 'portfolios', 'all')


def movedCounts(conn=None) -> dict:
    """proposalId -> how many of its pinned sleeves the library has moved past
    or archived since delivery. One read of the pins against one map of the
    library, rather than a lookup per pin (D116)."""
    own = conn is None
    conn = conn or _connect()
    try:
        current = sleeveRepo.revisionMap()
        out = {}
        for row in conn.execute('SELECT proposalId, sleeveId, revision FROM proposalSleeves'):
            if row['sleeveId'] is None or row['revision'] is None:
                continue
            now = current.get(row['sleeveId'])
            if now is None:
                continue
            revisions, archived = now
            if archived or revisions != row['revision']:
                out[row['proposalId']] = out.get(row['proposalId'], 0) + 1
        return out
    finally:
        if own:
            conn.close()


def requestedIds(conn=None) -> set:
    """The proposals that already have an account opening request (D76). The
    requests live in this same file, so this is a read rather than a call -
    and an empty set while no request has ever been made, because the table is
    created by the module that writes it."""
    own = conn is None
    conn = conn or _connect()
    try:
        try:
            return {r[0] for r in conn.execute('SELECT DISTINCT proposalId FROM accountRequests')}
        except sqlite3.OperationalError:
            return set()
    finally:
        if own:
            conn.close()


def _summarise(conn, where, args) -> dict:
    """What the rows in force come to: how many, the mandate they total, how
    many advisors, and the span of dates. A mandate is in dollars whatever
    its base currency (D183), so one total adds them all."""
    row = conn.execute(
        'SELECT COUNT(*) AS n, COUNT(DISTINCT p.primaryPwa) AS pwas, '
        'SUM(p.mandateSize) AS mandate, '
        'MIN(p.exportedAt) AS first, MAX(p.exportedAt) AS last '
        'FROM proposals p WHERE {}'.format(where), args).fetchone()
    return {'proposals': row['n'], 'pwas': row['pwas'], 'mandate': row['mandate'],
            'earliest': row['first'] or '', 'latest': row['last'] or ''}


def viewCounts(user: str = '') -> dict:
    """How many proposals each saved view holds, over the whole register. The
    counts are the point: *3 with sleeves moved* is worth reading before it is
    pressed (D116)."""
    conn = _connect()
    try:
        def ago(days):
            return (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec='seconds')
        week = ago(7)
        total = conn.execute('SELECT COUNT(*) FROM proposals').fetchone()[0]
        ids = {r[0] for r in conn.execute('SELECT proposalId FROM proposals')}
        return {
            'recent': conn.execute('SELECT COUNT(*) FROM proposals WHERE exportedAt >= ?',
                                   (ago(90),)).fetchone()[0],
            'week': conn.execute('SELECT COUNT(*) FROM proposals WHERE exportedAt >= ?',
                                 (week,)).fetchone()[0],
            'mine': conn.execute('SELECT COUNT(*) FROM proposals WHERE exportedBy = ?',
                                 (user,)).fetchone()[0] if user else 0,
            'moved': len(movedCounts(conn)),
            'noAccount': len(ids - requestedIds(conn)),
            'custom': len(customIds(conn)),
            'portfolios': len(portfolioIds(conn)),
            'all': total,
        }
    finally:
        conn.close()


def listProposals(exportedBy=None, primaryPwa=None, currency=None, variant=None,
                  since=None, until=None, query='', limit=100, before=None,
                  movedOnly=False, noAccountOnly=False, customOnly=False,
                  portfolioOnly=False) -> dict:
    """A page of the register, newest first, with the counts that frame it.
    Facets count over the rows that pass every OTHER filter (D63)."""
    limit = max(1, min(int(limit or 100), LIST_LIMIT_MAX))
    query = (query or '').strip()
    where, args = _where(exportedBy, primaryPwa, currency, variant, since, until, query)
    cursorSql, cursorArgs = _cursorClause(before)
    conn = _connect()
    try:
        extra, extraArgs = _computed(conn, movedOnly, noAccountOnly, customOnly, portfolioOnly)
        where, args = where + extra, args + extraArgs
        rows = conn.execute(
            'SELECT {} FROM proposals p WHERE {} AND {} ORDER BY p.exportedAt DESC, '
            'p.proposalId DESC LIMIT ?'.format(
                ', '.join('p.' + c.strip() for c in _LIST_COLUMNS.split(',')), where, cursorSql),
            args + cursorArgs + [limit + 1]).fetchall()
        entries = [_rowToEntry(r) for r in rows[:limit]]
        for entry in entries:
            entry['cursor'] = '{}|{}'.format(entry['exportedAt'], entry['proposalId'])
            entry['sleeves'] = [
                {'category': s['category'], 'sleeve': s['sleeveName'], 'revision': s['revision'],
                 'custom': json.loads(s['custom']) if s['custom'] else None}
                for s in conn.execute('SELECT category, sleeveName, revision, custom '
                                      'FROM proposalSleeves WHERE proposalId = ? ORDER BY rowid',
                                      (entry['proposalId'],))]
        # what has happened since delivery, for the whole page at once: which
        # pins the library has moved past, and which proposals have an account
        # opening request. Both were readable only inside one record (D116).
        moved = movedCounts(conn)
        requested = requestedIds(conn)
        for entry in entries:
            entry['moved'] = moved.get(entry['proposalId'], 0)
            entry['accountRequested'] = entry['proposalId'] in requested
        nextCursor = entries[-1]['cursor'] if len(rows) > limit and entries else None

        def count(dimension):
            w, a = _where(exportedBy, primaryPwa, currency, variant, since, until, query,
                          exclude=dimension)
            w, a = w + extra, a + extraArgs
            return {r['k']: r['n'] for r in conn.execute(
                'SELECT p.{} AS k, COUNT(*) AS n FROM proposals p WHERE {} '
                'GROUP BY k ORDER BY n DESC, k'.format(dimension, w), a)}

        total = conn.execute('SELECT COUNT(*) FROM proposals p WHERE {}'.format(where),
                             args).fetchone()[0]
        return {'entries': entries, 'next': nextCursor, 'total': total,
                'summary': _summarise(conn, where, args),
                'facets': {d: count(d) for d in ('exportedBy', 'primaryPwa', 'currency', 'variant')}}
    finally:
        conn.close()


def describe() -> dict:
    conn = _connect()
    try:
        meta = {r['key']: r['value'] for r in conn.execute('SELECT key, value FROM meta')}
        row = conn.execute('SELECT COUNT(*) AS n, COALESCE(SUM(workbookBytes), 0) AS b, '
                           'MIN(exportedAt) AS first, MAX(exportedAt) AS last FROM proposals').fetchone()
        return {'path': dbPath(), 'proposals': row['n'], 'workbookBytes': row['b'],
                'earliest': row['first'] or '', 'latest': row['last'] or '',
                'schemaVersion': int(meta.get('schemaVersion', SCHEMA_VERSION))}
    finally:
        conn.close()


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
