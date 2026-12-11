"""Bringing an older SQLite file up to today's tables (D305).

The tool's own SQLite files upgrade themselves: a file made by an earlier
version is given the columns and tables added since, in place, the first
time a session is asked for on it (``dbSession.ensureSchema``). Every step
here is plain SQL on a sqlite3 connection, as it was written when the change
it serves was made, and it is the only place the tool speaks to SQLite
directly. Nothing here runs on any other database, and nothing here makes a
new file: the table classes make that, and whatever tables an older file
still lacks, once the tables it has are as they are today.

A file already at today's version is read and left exactly as it is.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3

# ---------------------------------------------------------- the register ---

#: the account opening requests as they were before the current fields: a
#: table from then is rebuilt into this one
_ACCOUNT_REQUESTS = """
CREATE TABLE IF NOT EXISTS accountRequests (
    requestId          TEXT PRIMARY KEY,
    proposalId         TEXT NOT NULL REFERENCES proposals(proposalId),
    submittedAt        TEXT NOT NULL,
    submittedBy        TEXT NOT NULL,
    mandateName        TEXT NOT NULL,
    clientRelationship TEXT NOT NULL DEFAULT '',
    accountType        TEXT NOT NULL,
    mifidClass         TEXT NOT NULL DEFAULT '',
    capitalIncomeSplit TEXT NOT NULL DEFAULT '',
    taxDomicile        TEXT NOT NULL,
    ukRndClient        TEXT NOT NULL DEFAULT '',
    gsAffiliate        TEXT NOT NULL DEFAULT '',
    custodyPlatform    TEXT NOT NULL DEFAULT '',
    custodianName      TEXT NOT NULL DEFAULT '',
    -- asked by the form before it took the fields above; NULL on every
    -- request recorded since
    bookingCentre      TEXT,
    fundingAmount      REAL,
    fundingSource      TEXT,
    fundingDate        TEXT,
    kycReference       TEXT,
    notes              TEXT,
    -- asked since the form took the offering entity and the phasing; NULL on
    -- every request recorded before. A register already open is given them
    -- in place.
    offeringEntity     TEXT,
    phasingTimeline    TEXT,
    allocationInfo     TEXT,
    restrictions       TEXT,
    smaDetails         TEXT
);
"""

# A table from before the current fields is rebuilt into the one above in one
# transaction, every request kept and in the same order.
_REBUILD = """
BEGIN;
ALTER TABLE accountRequests RENAME TO accountRequestsBefore;
DROP INDEX IF EXISTS ar_proposal;
DROP INDEX IF EXISTS ar_at;
{schema}
INSERT INTO accountRequests (requestId, proposalId, submittedAt, submittedBy, mandateName,
                             accountType, taxDomicile, bookingCentre, fundingAmount,
                             fundingSource, fundingDate, kycReference, notes)
    SELECT requestId, proposalId, submittedAt, submittedBy, clientName, accountType,
           taxResidency, bookingCentre, fundingAmount, fundingSource, fundingDate,
           kycReference, notes
    FROM accountRequestsBefore ORDER BY rowid;
DROP TABLE accountRequestsBefore;
COMMIT;
"""

#: the columns the account opening form has taken since, added in place
_REQUESTS_SINCE = ('offeringEntity', 'phasingTimeline', 'allocationInfo', 'restrictions', 'smaDetails')

#: each table's indexes, for a file from before one of them
_PROPOSAL_INDEXES = """
CREATE INDEX IF NOT EXISTS p_at  ON proposals (exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_by  ON proposals (exportedBy, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_pwa ON proposals (primaryPwa, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_ccy ON proposals (currency, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_var ON proposals (variant, exportedAt DESC);
CREATE INDEX IF NOT EXISTS p_sc  ON proposals (scenarioId, sequence);
"""
_PIN_INDEXES = """
CREATE INDEX IF NOT EXISTS ps_sleeve ON proposalSleeves (sleeveId);
"""
_REQUEST_INDEXES = """
CREATE INDEX IF NOT EXISTS ar_proposal ON accountRequests (proposalId, submittedAt);
CREATE INDEX IF NOT EXISTS ar_at ON accountRequests (submittedAt DESC);
"""


def _tables(conn) -> set:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


# ------------------------------------------------------- the PMGPT names ---

#: each table's name before version 19 of the library and 17 of the
#: register, and the name it has had since (D308); a store's meta table last
_LIBRARY_NAMES = (('sleeves', 'PMGPTSleeve'), ('sleeveProducts', 'PMGPTSleeveProduct'),
                  ('sleeveRules', 'PMGPTSleeveRule'), ('sleeveHistory', 'PMGPTSleeveHistory'),
                  ('sleeveSwitches', 'PMGPTSleeveSwitch'), ('products', 'PMGPTProduct'),
                  ('productHistory', 'PMGPTProductHistory'), ('policies', 'PMGPTPolicy'),
                  ('policyHistory', 'PMGPTPolicyHistory'), ('meta', 'PMGPTRepositoryMeta'))
_REGISTER_NAMES = (('proposals', 'PMGPTProposal'), ('proposalSleeves', 'PMGPTProposalSleeve'),
                   ('accountRequests', 'PMGPTAccountRequest'), ('meta', 'PMGPTRegisterMeta'))
#: the indexes the tables had under their old names: the classes make them
#: again, under the new
_LIBRARY_INDEXES = ('sleeves_by_home', 'sleeves_live', 'sleeves_live_edition', 'sleeves_live_name',
                    'history_by_sleeve', 'sleeve_switches_at', 'products_live', 'product_history_at')
_REGISTER_INDEXES = ('p_at', 'p_by', 'p_pwa', 'p_ccy', 'p_var', 'p_sc', 'ps_sleeve', 'ar_proposal', 'ar_at')
#: the versions the names came with
LIBRARY_NAMED, REGISTER_NAMED = 19, 17


def _renamed(conn, names) -> bool:
    """Whether a table of the store already has its PMGPT name."""
    held = _tables(conn)
    return any(new in held for _, new in names)


def _underOldNames(conn, names, work) -> None:
    """Run *work* - the steps written for a store's tables under the names
    they had - on a store that still has them so. Workers start together:
    where another has given the tables their names already, or gives them
    while this one works, there is nothing left for these steps to do."""
    if _renamed(conn, names):
        return
    try:
        work()
    except sqlite3.OperationalError:
        conn.rollback()
        if not _renamed(conn, names):
            raise


def _rename(conn, names, indexes, version) -> None:
    """Give a store's tables their PMGPT names (D308), in one transaction:
    each table renamed - SQLite carries its rows, its keys and every foreign
    key that names it - the indexes it had dropped, for the classes to make
    again under their new names, and the version moved. Asked again holding
    the file's write lock, so workers starting together rename once; a table
    one of them made again under its old name meanwhile, with nothing in
    it, is taken away."""
    if not any(old in _tables(conn) for old, _ in names):
        return
    conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    try:
        held = _tables(conn)
        for old, new in names:
            if old in held and new not in held:
                conn.execute('ALTER TABLE "{}" RENAME TO "{}"'.format(old, new))
        # children before what they refer to: the list names parents first
        for old, new in reversed(names):
            if old in held and new in held and conn.execute(
                    'SELECT 1 FROM "{}" LIMIT 1'.format(old)).fetchone() is None:
                conn.execute('DROP TABLE "{}"'.format(old))
        for index in indexes:
            conn.execute('DROP INDEX IF EXISTS "{}"'.format(index))
        meta = names[-1][1]
        if meta in _tables(conn):
            conn.execute('UPDATE "{}" SET value = ? WHERE key = ?'.format(meta), (str(version), 'schemaVersion'))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _columns(conn, table) -> set:
    return {row[1] for row in conn.execute('PRAGMA table_info({})'.format(table))}


def register(path) -> None:
    """Bring the tables the register at *path* has up to today's, then to
    the names they have now. Nothing to do where there is no file yet."""
    if not os.path.isfile(path):
        return
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        def older():
            held = _tables(conn)
            if 'proposals' in held:
                _proposals(conn)
            if 'proposalSleeves' in held:
                _proposalSleeves(conn)
            if 'accountRequests' in held:
                _accountRequests(conn)
            conn.commit()

        _underOldNames(conn, _REGISTER_NAMES, older)
        _rename(conn, _REGISTER_NAMES, _REGISTER_INDEXES, REGISTER_NAMED)
        _groupAccount(conn)
    finally:
        conn.close()


def _groupAccount(conn) -> None:
    """17 -> 18 (D323): an account request names its group account number;
    NULL, for every request already here, means it was never asked. Workers
    starting together may both ask: the one that finds the column made
    meanwhile has nothing left to do."""
    table = 'PMGPTAccountRequest'
    if table not in _tables(conn) or 'groupAccountNumber' in _columns(conn, '"{}"'.format(table)):
        return
    try:
        conn.execute('ALTER TABLE "{}" ADD COLUMN "groupAccountNumber" VARCHAR(50)'.format(table))
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()
        if 'groupAccountNumber' not in _columns(conn, '"{}"'.format(table)):
            raise


def _proposals(conn) -> None:
    held = _columns(conn, 'proposals')
    # a register opened before the column existed gains it here (D96)
    if 'customFees' not in held:
        conn.execute('ALTER TABLE proposals ADD COLUMN customFees TEXT')
    # and the deck that is delivered with every workbook (D123); a row from
    # before it keeps NULLs, which is the truth about it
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
    conn.executescript(_PROPOSAL_INDEXES)
    conn.commit()


def _proposalSleeves(conn) -> None:
    held = _columns(conn, 'proposalSleeves')
    # what a custom sleeve held (D170)
    if 'custom' not in held:
        conn.execute('ALTER TABLE proposalSleeves ADD COLUMN custom TEXT')
    # 15 -> 16 (D305): the order a proposal's sleeves were recorded in, a
    # column of its own. They were read back in the order SQLite numbered
    # its rows, which only SQLite has; every row already here is given the
    # number it had, so the order stays exactly as it was. The column and
    # its numbers are one transaction: a file is never left with the column
    # and no order in it.
    if 'rowOrder' not in held:
        conn.commit()
        conn.execute('BEGIN IMMEDIATE')
        try:
            if 'rowOrder' not in _columns(conn, 'proposalSleeves'):
                conn.execute('ALTER TABLE proposalSleeves ADD COLUMN rowOrder INTEGER NOT NULL DEFAULT 0')
                conn.execute('UPDATE proposalSleeves SET rowOrder = rowid')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    conn.executescript(_PIN_INDEXES)
    conn.commit()


def _accountRequests(conn) -> None:
    if 'clientName' in _columns(conn, 'accountRequests'):
        conn.executescript(_REBUILD.format(schema=_ACCOUNT_REQUESTS))
    held = _columns(conn, 'accountRequests')
    for column in _REQUESTS_SINCE:
        if column not in held:
            conn.execute('ALTER TABLE accountRequests ADD COLUMN {} TEXT'.format(column))
    conn.executescript(_REQUEST_INDEXES)
    conn.commit()


# ----------------------------------------------------------- the library ---

#: the last version of the library a script made: the classes make a new one
LIBRARY_SCRIPTED = 18

#: the actions that made a new version of a sleeve, as version 5 read them
_VERSION_ACTIONS = ('baseline', 'created', 'updated', 'reverted', 'imported', 'seeded')


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def library(path) -> None:
    """Bring the tables the library at *path* has up to the last version a
    script made, then to the names they have now. Nothing to do where there
    is no file, or no library in it yet."""
    if not os.path.isfile(path):
        return
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        def older():
            if _tableExists(conn, 'sleeves'):
                _libraryTables(conn)
                conn.executescript(_LIBRARY_SCRIPT)
            conn.commit()

        _underOldNames(conn, _LIBRARY_NAMES, older)
        _rename(conn, _LIBRARY_NAMES, _LIBRARY_INDEXES, LIBRARY_NAMED)
        _ruleSwitch(conn)
    finally:
        conn.close()


def _ruleSwitch(conn) -> None:
    """19 -> 20 (D312): a rule may name whether the allocation's Exclude
    Real Assets switch is ticked; blank, for every rule already here, means
    either. Workers starting together may both ask: the one that finds the
    column made meanwhile has nothing left to do."""
    if 'PMGPTSleeveRule' not in _tables(conn) or 'excludeRealAssets' in _columns(conn, '"PMGPTSleeveRule"'):
        return
    try:
        conn.execute('ALTER TABLE "PMGPTSleeveRule" ADD COLUMN "excludeRealAssets" VARCHAR(20) '
                     "NOT NULL DEFAULT ''")
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()
        if 'excludeRealAssets' not in _columns(conn, '"PMGPTSleeveRule"'):
            raise


#: the library's tables as version 18 made them: what an older file is
#: brought to, and what its upgrade steps are written against
_SLEEVES_TABLE = """
CREATE TABLE IF NOT EXISTS {name} (
    id        INTEGER PRIMARY KEY,
    variant   TEXT NOT NULL,
    category  TEXT NOT NULL,
    name      TEXT NOT NULL,
    label     TEXT NOT NULL DEFAULT '',
    note      TEXT NOT NULL DEFAULT '',
    createdBy TEXT NOT NULL DEFAULT '',
    createdAt TEXT NOT NULL,
    updatedBy TEXT NOT NULL DEFAULT '',
    updatedAt TEXT NOT NULL,
    deletedBy TEXT NOT NULL DEFAULT '',
    deletedAt TEXT NOT NULL DEFAULT '',
    firstCreatedAt TEXT NOT NULL DEFAULT '',
    supersededBy   INTEGER NOT NULL DEFAULT 0,
    disabledBy     TEXT NOT NULL DEFAULT '',
    disabledAt     TEXT NOT NULL DEFAULT ''
)
"""

_LIBRARY_SCRIPT = """
CREATE TABLE IF NOT EXISTS sleeveProducts (
    sleeveId  INTEGER NOT NULL REFERENCES sleeves(id) ON DELETE CASCADE,
    position  INTEGER NOT NULL,
    productId TEXT NOT NULL,
    weight    REAL NOT NULL,
    alternative TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (sleeveId, productId)
);
CREATE TABLE IF NOT EXISTS sleeveRules (
    sleeveId       INTEGER NOT NULL REFERENCES sleeves(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL,
    currency       TEXT NOT NULL DEFAULT '',
    riskLevel      TEXT NOT NULL DEFAULT '',
    allocationType TEXT NOT NULL DEFAULT '',
    entity         TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (sleeveId, position)
);
CREATE TABLE IF NOT EXISTS sleeveHistory (
    id        INTEGER PRIMARY KEY,
    sleeveId  INTEGER NOT NULL,
    revision  INTEGER NOT NULL,
    action    TEXT NOT NULL,
    variant   TEXT NOT NULL,
    category  TEXT NOT NULL,
    name      TEXT NOT NULL,
    label     TEXT NOT NULL DEFAULT '',
    note      TEXT NOT NULL DEFAULT '',
    products  TEXT NOT NULL,
    rules     TEXT NOT NULL DEFAULT '[]',
    actor     TEXT NOT NULL DEFAULT '',
    at        TEXT NOT NULL,
    UNIQUE (sleeveId, revision)
);
CREATE INDEX IF NOT EXISTS sleeves_by_home ON sleeves (variant, category);
CREATE INDEX IF NOT EXISTS sleeves_live ON sleeves (deletedAt);
CREATE UNIQUE INDEX IF NOT EXISTS sleeves_live_edition
    ON sleeves (variant, category, name, label) WHERE deletedAt = '';
CREATE INDEX IF NOT EXISTS history_by_sleeve ON sleeveHistory (sleeveId, revision);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policies (
    kind      TEXT NOT NULL,
    scope     TEXT NOT NULL,
    body      TEXT NOT NULL,
    revision  INTEGER NOT NULL,
    updatedBy TEXT NOT NULL DEFAULT '',
    updatedAt TEXT NOT NULL,
    PRIMARY KEY (kind, scope)
);
CREATE TABLE IF NOT EXISTS policyHistory (
    id       INTEGER PRIMARY KEY,
    kind     TEXT NOT NULL,
    scope    TEXT NOT NULL,
    revision INTEGER NOT NULL,
    action   TEXT NOT NULL,
    body     TEXT NOT NULL,
    note     TEXT NOT NULL DEFAULT '',
    actor    TEXT NOT NULL DEFAULT '',
    at       TEXT NOT NULL,
    UNIQUE (kind, scope, revision)
);
CREATE TABLE IF NOT EXISTS products (
    productId         TEXT PRIMARY KEY,
    position          INTEGER NOT NULL,
    name              TEXT NOT NULL,
    provider          TEXT NOT NULL DEFAULT '',
    ticker            TEXT NOT NULL DEFAULT '',
    assetClass        TEXT NOT NULL DEFAULT '',
    category          TEXT NOT NULL DEFAULT '',
    style             TEXT NOT NULL DEFAULT '',
    vehicle           TEXT NOT NULL DEFAULT '',
    shareClass        TEXT NOT NULL DEFAULT '',
    source            TEXT NOT NULL DEFAULT '',
    liquidity         TEXT NOT NULL DEFAULT '',
    exposureCurrency  TEXT NOT NULL DEFAULT '',
    issueCurrency     TEXT NOT NULL DEFAULT '',
    productCost       REAL NOT NULL,
    feeGroup          TEXT NOT NULL,
    distributionYield REAL,
    minimumInvestment REAL,
    currencies        TEXT NOT NULL DEFAULT '',
    mandates          TEXT NOT NULL DEFAULT '',
    benchmark         TEXT NOT NULL DEFAULT '',
    listings          TEXT NOT NULL DEFAULT '',
    revision          INTEGER NOT NULL,
    createdBy         TEXT NOT NULL DEFAULT '',
    createdAt         TEXT NOT NULL,
    updatedBy         TEXT NOT NULL DEFAULT '',
    updatedAt         TEXT NOT NULL,
    withdrawnBy       TEXT NOT NULL DEFAULT '',
    withdrawnAt       TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS productHistory (
    id        INTEGER PRIMARY KEY,
    productId TEXT NOT NULL,
    revision  INTEGER NOT NULL,
    action    TEXT NOT NULL,
    body      TEXT NOT NULL,
    note      TEXT NOT NULL DEFAULT '',
    source    TEXT NOT NULL DEFAULT '',
    actor     TEXT NOT NULL DEFAULT '',
    at        TEXT NOT NULL,
    UNIQUE (productId, revision)
);
CREATE TABLE IF NOT EXISTS sleeveSwitches (
    id        INTEGER PRIMARY KEY,
    sleeveId  INTEGER NOT NULL,
    action    TEXT NOT NULL,
    variant   TEXT NOT NULL,
    category  TEXT NOT NULL,
    name      TEXT NOT NULL,
    label     TEXT NOT NULL DEFAULT '',
    actor     TEXT NOT NULL DEFAULT '',
    at        TEXT NOT NULL,
    detail    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS sleeve_switches_at ON sleeveSwitches (at);
CREATE INDEX IF NOT EXISTS products_live ON products (withdrawnAt);
CREATE INDEX IF NOT EXISTS product_history_at ON productHistory (at);
"""


def _tableExists(conn, name) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (name,)).fetchone() is not None


def _libraryTables(conn) -> None:
    """Bring the tables an older library has up to version 18, the last a
    script made. A no-op on one already there; the first step is the one-way
    move from 1 to 2.

    Version 1 kept uniqueness as a table constraint over every row, which a
    soft delete cannot live with - a deleted sleeve would hold its name for
    ever. SQLite cannot drop a table constraint, so the table is rebuilt: new
    shape, copy, drop, rename, which is the procedure the SQLite manual sets
    out. legacy_alter_table keeps the final rename from rewriting the foreign
    key in sleeveProducts, and foreign keys are off on this connection so the
    child rows sit patiently through the swap.
    """
    columns = {r['name'] for r in conn.execute('PRAGMA table_info(sleeves)')}
    if 'deletedAt' not in columns:
        conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute('PRAGMA legacy_alter_table = ON')
        try:
            with conn:
                conn.executescript(_SLEEVES_TABLE.format(name='sleevesNew'))
                conn.execute(
                    'INSERT INTO sleevesNew (id, variant, category, name, note, createdBy, '
                    'createdAt, updatedBy, updatedAt, deletedBy, deletedAt) '
                    "SELECT id, variant, category, name, note, createdBy, createdAt, "
                    "updatedBy, updatedAt, '', '' FROM sleeves")
                conn.execute('DROP TABLE sleeves')
                conn.execute('ALTER TABLE sleevesNew RENAME TO sleeves')
                conn.executescript(_LIBRARY_SCRIPT)
                _baseline(conn)
                conn.execute("INSERT OR REPLACE INTO meta VALUES ('schemaVersion', ?)",
                             (str(LIBRARY_SCRIPTED),))
                conn.execute("INSERT OR REPLACE INTO meta VALUES ('migratedAt', ?)", (_now(),))
        finally:
            conn.execute('PRAGMA legacy_alter_table = OFF')
        columns = {r['name'] for r in conn.execute('PRAGMA table_info(sleeves)')}

    # 2 -> 3 (D89): the edition label on the sleeve and its revisions, the
    # rules on the revisions, and uniqueness widened from the name to the
    # edition. Additive, so ALTER TABLE does it and no row is rewritten -
    # every existing sleeve is the fallback edition of its name, which is
    # exactly what a blank label and no rules mean. The rules table and the
    # new index come from the script, run after this.
    if 'label' not in columns:
        history = {r['name'] for r in conn.execute('PRAGMA table_info(sleeveHistory)')}
        with conn:
            conn.execute("ALTER TABLE sleeves ADD COLUMN label TEXT NOT NULL DEFAULT ''")
            if 'label' not in history:
                conn.execute("ALTER TABLE sleeveHistory ADD COLUMN label TEXT NOT NULL DEFAULT ''")
            if 'rules' not in history:
                conn.execute("ALTER TABLE sleeveHistory ADD COLUMN rules TEXT NOT NULL DEFAULT '[]'")
            conn.execute('DROP INDEX IF EXISTS sleeves_live_name')
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('schemaVersion', ?)",
                         (str(LIBRARY_SCRIPTED),))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('migratedAt', ?)", (_now(),))

    # 4 -> 5 (D152): every sleeve carries the moment its CURRENT version was
    # created (createdAt, now re-stamped on every save) beside the moment the
    # sleeve itself first was (firstCreatedAt), and a version a save replaced
    # is kept in the archive pointing at the sleeve that replaced it
    # (supersededBy). Backfilled from the history: a live sleeve's version
    # was created by its latest revision that changed what it holds, and a
    # sleeve with no such revision keeps the stamp it has.
    if 'supersededBy' not in columns:
        with conn:
            conn.execute("ALTER TABLE sleeves ADD COLUMN firstCreatedAt TEXT NOT NULL DEFAULT ''")
            conn.execute('ALTER TABLE sleeves ADD COLUMN supersededBy INTEGER NOT NULL DEFAULT 0')
            conn.execute('UPDATE sleeves SET firstCreatedAt = createdAt')
            if _tableExists(conn, 'sleeveHistory'):
                conn.execute(
                    "UPDATE sleeves SET createdAt = COALESCE((SELECT h.at FROM sleeveHistory h "
                    "WHERE h.sleeveId = sleeves.id AND h.action IN ({}) "
                    "ORDER BY h.revision DESC LIMIT 1), createdAt)".format(
                        ','.join("'{}'".format(a) for a in _VERSION_ACTIONS)))

    # 7 -> 8 (D169): a sleeve can be disabled - in the library, not offered.
    # Additive: every sleeve already here is offered, which is what the
    # blank stamp says. The record of the switches is a table of its own,
    # from the script, so a switch is not a revision and no pinned proposal
    # reads it as the sleeve having moved.
    if 'disabledAt' not in columns:
        with conn:
            conn.execute("ALTER TABLE sleeves ADD COLUMN disabledBy TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE sleeves ADD COLUMN disabledAt TEXT NOT NULL DEFAULT ''")

    # 8 -> 9 (D178): a product's own category. Additive and blank for every
    # product already here, which the catalogue bands by its sleeves as before
    # until a file or the form gives it one.
    productColumns = {r['name'] for r in conn.execute('PRAGMA table_info(products)')}
    if productColumns and 'category' not in productColumns:
        with conn:
            conn.execute("ALTER TABLE products ADD COLUMN category TEXT NOT NULL DEFAULT ''")

    # 9 -> 10 (D179): a switch names the type it acted on. The sleeves
    # themselves need nothing: a sleeve under one type is stored as it was.
    if _tableExists(conn, 'sleeveSwitches'):
        switchColumns = {r['name'] for r in conn.execute('PRAGMA table_info(sleeveSwitches)')}
        if 'detail' not in switchColumns:
            with conn:
                conn.execute("ALTER TABLE sleeveSwitches ADD COLUMN detail TEXT NOT NULL DEFAULT ''")

    # 10 -> 11 (D180): a product's ticker and minimum by base currency, blank
    # for every product already here, which reads its main ones everywhere
    if productColumns and 'currencies' not in productColumns:
        with conn:
            conn.execute("ALTER TABLE products ADD COLUMN currencies TEXT NOT NULL DEFAULT ''")

    # 11 -> 12 (D184): the currency a product is issued in, blank for every
    # product already here until a file gives it
    if productColumns and 'issueCurrency' not in productColumns:
        with conn:
            conn.execute("ALTER TABLE products ADD COLUMN issueCurrency TEXT NOT NULL DEFAULT ''")

    # 12 -> 13 (D192): a product in a sleeve may name the product held instead
    # where the amount reaching it is below its minimum; blank for every row
    # already here, which holds its own product whatever the amount
    if _tableExists(conn, 'sleeveProducts'):
        held = {r['name'] for r in conn.execute('PRAGMA table_info(sleeveProducts)')}
        if 'alternative' not in held:
            with conn:
                conn.execute("ALTER TABLE sleeveProducts ADD COLUMN alternative TEXT NOT NULL DEFAULT ''")

    # 13 -> 14 (D193): a rule may name the custodians / entities an edition
    # is for; blank for every rule already here, which is for any entity
    if _tableExists(conn, 'sleeveRules'):
        ruleColumns = {r['name'] for r in conn.execute('PRAGMA table_info(sleeveRules)')}
        if 'entity' not in ruleColumns:
            with conn:
                conn.execute("ALTER TABLE sleeveRules ADD COLUMN entity TEXT NOT NULL DEFAULT ''")

    # 14 -> 15 (D197): a separate account's SMA mandates, blank for every
    # product already here until a mandate file or its form gives it some
    if productColumns and 'mandates' not in productColumns:
        with conn:
            conn.execute("ALTER TABLE products ADD COLUMN mandates TEXT NOT NULL DEFAULT ''")

    # 15 -> 16 (D204): a product's benchmark, blank for every product already
    # here until its form or a product file gives it one
    if productColumns and 'benchmark' not in productColumns:
        with conn:
            conn.execute("ALTER TABLE products ADD COLUMN benchmark TEXT NOT NULL DEFAULT ''")

    # 16 -> 17 (D207): a product's listings. Each product with values by base
    # currency or SMA mandates is listed as they read - its main values a
    # listing, each currency's own a listing ranked first there, each mandate
    # a listing - and the catalogue's version moves once, since what some
    # proposals hold moves with it; every other product is one listing, its
    # main values, which a blank column says. No revision is written: each
    # version the history holds reads as it is listed. The columns the move
    # reads are left as they were, unread from now on, so the code from
    # before listings still reads the store until a product is saved again.
    if productColumns and 'listings' not in productColumns:
        _listProducts(conn)

    # 17 -> 18 (D218): the three levels. Each product is rebuilt with its
    # listings carrying the share class's values and the listing's own, as a
    # revision by the upgrade: a ticker shaped like an ISIN is the ISIN, the
    # Acc/Dist share class is the income, the asset class moves up to the
    # product, a hedged class's exposure is the currency it is hedged to,
    # and a UCITS or ICAV vehicle is a fund's with the word kept as the
    # regulation. The provider column is the mark of the move, and what
    # moved is kept, product by product, for the console to show.
    if productColumns and 'provider' not in productColumns:
        _levelProducts(conn)

    # 3 -> 4 (D148): the policies and their history. New tables only, which
    # the script creates; the version is all there is to move.
    version = conn.execute("SELECT value FROM meta WHERE key = 'schemaVersion'").fetchone()
    if version is not None and int(version[0]) < LIBRARY_SCRIPTED:
        with conn:
            conn.execute("UPDATE meta SET value = ? WHERE key = 'schemaVersion'",
                         (str(LIBRARY_SCRIPTED),))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('migratedAt', ?)", (_now(),))


def _listProducts(conn) -> None:
    """The move to listings (D207), in one transaction: the column, and each
    product that had more than its main values listed whole - the values it
    was listed from left where they were."""
    from . import products
    with conn:
        conn.execute("ALTER TABLE products ADD COLUMN listings TEXT NOT NULL DEFAULT ''")
        moved = 0
        for row in conn.execute("SELECT * FROM products WHERE currencies != '' OR mandates != ''").fetchall():
            record = products._record(row)
            conn.execute('UPDATE products SET listings = ? WHERE productId = ?',
                         (json.dumps(record['listings']), row['productId']))
            moved += 1
        if moved and conn.execute("SELECT 1 FROM meta WHERE key = 'catalogueRevision'").fetchone():
            conn.execute("UPDATE meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) "
                         "WHERE key = 'catalogueRevision'")


def _levelProducts(conn) -> None:
    """The move to three levels (D218), in one transaction: the provider
    column, and every product rewritten as the levels read it, one revision
    each, with what moved noted on the revision and kept in the report."""
    from . import products
    with conn:
        conn.execute("ALTER TABLE products ADD COLUMN provider TEXT NOT NULL DEFAULT ''")
        if not _tableExists(conn, 'productHistory'):
            return
        stamp, report, moved = _now(), [], 0
        for row in conn.execute('SELECT * FROM products ORDER BY position').fetchall():
            notes = []
            record = products._record(row, notes=notes)
            revision = row['revision'] + 1
            conn.execute(
                'UPDATE products SET listings = ?, provider = ?, ticker = ?, assetClass = ?, vehicle = ?, '
                'shareClass = ?, exposureCurrency = ?, issueCurrency = ?, productCost = ?, '
                'distributionYield = ?, minimumInvestment = ?, benchmark = ?, revision = ?, updatedBy = ?, '
                'updatedAt = ? WHERE productId = ?',
                (json.dumps(record['listings']), record.get('provider') or '', '',
                 record['assetClass'], record['vehicle'], record['shareClass'] or '',
                 record['exposureCurrency'], record.get('issueCurrency') or '', record['productCost'],
                 record['distributionYield'], record['minimumInvestment'], record.get('benchmark') or '',
                 revision, 'upgrade', stamp, row['productId']))
            note = ('Rebuilt in three levels: ' + '; '.join(notes)) if notes else \
                'Rebuilt in three levels: the share class and its listings'
            conn.execute('INSERT INTO productHistory (productId, revision, action, body, note, source, '
                         'actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (row['productId'], revision, 'upgraded', json.dumps(record), note, '', 'upgrade', stamp))
            moved += 1
            if notes:
                report.append({'productId': row['productId'], 'name': row['name'], 'notes': notes})
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('levelsReport', ?)", (json.dumps(report),))
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('levelsMovedAt', ?)", (stamp,))
        if moved and conn.execute("SELECT 1 FROM meta WHERE key = 'catalogueRevision'").fetchone():
            conn.execute("UPDATE meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) "
                         "WHERE key = 'catalogueRevision'")


def _baseline(conn) -> None:
    """Give every sleeve already in the store a first revision.

    It is deliberately called *baseline* and not *created*: these are the
    sleeves as they stood the day history started being kept, and whatever
    they looked like before that was never recorded. Claiming otherwise would
    be the one lie in the whole table. The stamp is the sleeve's own creation
    stamp, which is the most that is honestly known about it.
    """
    from . import sleeveRepo
    for row in conn.execute('SELECT * FROM sleeves ORDER BY id').fetchall():
        rows = conn.execute(
            'SELECT productId, weight FROM sleeveProducts WHERE sleeveId = ? ORDER BY position',
            (row['id'],)).fetchall()
        conn.execute(
            'INSERT INTO sleeveHistory (sleeveId, revision, action, variant, category, name, '
            'note, products, actor, at) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)',
            (row['id'], 'baseline', row['variant'], row['category'], row['name'], row['note'],
             sleeveRepo._packProducts([(r['productId'], r['weight']) for r in rows]),
             row['createdBy'], row['createdAt']))
