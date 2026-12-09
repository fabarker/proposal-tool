"""Stores as earlier versions of the tool left them.

Each is the script that version made its file with, kept here word for word:
what an older file is, for the tests that bring one up to date.
"""

#: the register at version 15 - the last a script made
REGISTER_15 = """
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
CREATE INDEX IF NOT EXISTS ar_proposal ON accountRequests (proposalId, submittedAt);
CREATE INDEX IF NOT EXISTS ar_at ON accountRequests (submittedAt DESC);
"""
