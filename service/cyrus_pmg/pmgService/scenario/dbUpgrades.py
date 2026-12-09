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


def _columns(conn, table) -> set:
    return {row[1] for row in conn.execute('PRAGMA table_info({})'.format(table))}


def register(path) -> None:
    """Bring the tables the register at *path* has up to today's. Nothing
    to do where there is no file yet."""
    if not os.path.isfile(path):
        return
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        held = _tables(conn)
        if 'meta' in held:
            # a renamed implementation type's old name, once (D235)
            from . import renames
            renames.renameStored(conn)
        if 'proposals' in held:
            _proposals(conn)
        if 'proposalSleeves' in held:
            _proposalSleeves(conn)
        if 'accountRequests' in held:
            _accountRequests(conn)
        conn.commit()
    finally:
        conn.close()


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
