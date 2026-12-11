"""The Proposal Tool's tables (D303): the sleeve library, the product
catalogue and the settings beside them, and the proposal register.

Fourteen tables on two bases (ptModelBase.py). Each class is one table as it
is stored: every column, key and index, and nothing else - no relationship
is declared, and a query that needs two tables joins them itself. A string
that may be empty is a ``Blank`` type, and a column's length is what a
server holds it in; SQLite keeps the text whatever its length.

Text a person types - a name, a note, a label - is Unicode. Codes, ids,
stamps and JSON are plain strings: the JSON is written with every character
outside ASCII escaped.
"""

from sqlalchemy import (Column, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, Unicode,
                        UnicodeText, UniqueConstraint, text)
from sqlalchemy.orm import deferred

from .ptModelBase import (SCHEMA, _QUOTE_ID, BigIntegerType, Blank, BlankText, BlankUnicode,
                          BlankUnicodeText, LibraryBase, RegisterBase, _fk, _tbl, auto_repr)


def _index(name, *columns, **kw):
    """An index, its name written as the tables' are."""
    return Index(_tbl(name), *columns, quote=_QUOTE_ID, **kw)


# ------------------------------------------------------- the sleeve library ---

@auto_repr
class PMGPTSleeve(LibraryBase):
    """A sleeve in the library: where it is offered (its types and category),
    its name and its edition label. A deleted sleeve stays, stamped; a version
    a save replaced stays too, pointing at the sleeve that replaced it."""
    __tablename__ = _tbl('PMGPTSleeve')

    id = Column('id', BigIntegerType, primary_key=True, nullable=False, autoincrement=True,
                quote=_QUOTE_ID)
    variant = Column('variant', Unicode(200), nullable=False, quote=_QUOTE_ID)
    category = Column('category', String(100), nullable=False, quote=_QUOTE_ID)
    name = Column('name', Unicode(100), nullable=False, quote=_QUOTE_ID)
    label = Column('label', BlankUnicode(100), nullable=False, default='', server_default='',
                   quote=_QUOTE_ID)
    note = Column('note', BlankUnicodeText, nullable=False, default='', server_default='',
                  quote=_QUOTE_ID)
    createdBy = Column('createdBy', Blank(64), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    createdAt = Column('createdAt', String(32), nullable=False, quote=_QUOTE_ID)
    updatedBy = Column('updatedBy', Blank(64), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    updatedAt = Column('updatedAt', String(32), nullable=False, quote=_QUOTE_ID)
    deletedBy = Column('deletedBy', Blank(64), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    deletedAt = Column('deletedAt', Blank(32), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    firstCreatedAt = Column('firstCreatedAt', Blank(32), nullable=False, default='',
                            server_default='', quote=_QUOTE_ID)
    supersededBy = Column('supersededBy', BigIntegerType, nullable=False, default=0,
                          server_default=text('0'), quote=_QUOTE_ID)
    disabledBy = Column('disabledBy', Blank(64), nullable=False, default='', server_default='',
                        quote=_QUOTE_ID)
    disabledAt = Column('disabledAt', Blank(32), nullable=False, default='', server_default='',
                        quote=_QUOTE_ID)

    __table_args__ = (
        _index('PMGPTSleeve_home', 'variant', 'category'),
        _index('PMGPTSleeve_live', 'deletedAt'),
        # One live edition per type, category, name and label: a deleted
        # sleeve must not hold its name for ever, so the rule is a partial
        # unique index. A database with no partial index keeps the rule with
        # a trigger instead, and is not given this index.
        _index('PMGPTSleeve_liveEdition', 'variant', 'category', 'name', 'label', unique=True,
               sqlite_where=deletedAt == '', postgresql_where=deletedAt == ''),
        {'schema': SCHEMA},
    )


@auto_repr
class PMGPTSleeveProduct(LibraryBase):
    """A product a sleeve holds, its weight, and the product held instead
    where the amount reaching it is below its minimum."""
    __tablename__ = _tbl('PMGPTSleeveProduct')
    __table_args__ = {'schema': SCHEMA}

    sleeveId = Column('sleeveId', BigIntegerType, ForeignKey(_fk('PMGPTSleeve', 'id'), ondelete='CASCADE'),
                      primary_key=True, nullable=False, quote=_QUOTE_ID)
    position = Column('position', Integer, nullable=False, quote=_QUOTE_ID)
    productId = Column('productId', String(80), primary_key=True, nullable=False, quote=_QUOTE_ID)
    weight = Column('weight', Float, nullable=False, quote=_QUOTE_ID)
    alternative = Column('alternative', Blank(80), nullable=False, default='', server_default='',
                         quote=_QUOTE_ID)


@auto_repr
class PMGPTSleeveRule(LibraryBase):
    """One rule saying which portfolios an edition of a sleeve is for."""
    __tablename__ = _tbl('PMGPTSleeveRule')
    __table_args__ = {'schema': SCHEMA}

    sleeveId = Column('sleeveId', BigIntegerType, ForeignKey(_fk('PMGPTSleeve', 'id'), ondelete='CASCADE'),
                      primary_key=True, nullable=False, quote=_QUOTE_ID)
    position = Column('position', Integer, primary_key=True, nullable=False, quote=_QUOTE_ID)
    currency = Column('currency', Blank(255), nullable=False, default='', server_default='',
                      quote=_QUOTE_ID)
    riskLevel = Column('riskLevel', Blank(255), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    allocationType = Column('allocationType', Blank(255), nullable=False, default='',
                            server_default='', quote=_QUOTE_ID)
    # whether the allocation's Exclude Real Assets switch is ticked: Yes, No,
    # Yes|No or blank for either (D312)
    excludeRealAssets = Column('excludeRealAssets', Blank(20), nullable=False, default='',
                               server_default='', quote=_QUOTE_ID)
    entity = Column('entity', Blank(255), nullable=False, default='', server_default='',
                    quote=_QUOTE_ID)


@auto_repr
class PMGPTSleeveHistory(LibraryBase):
    """A revision of a sleeve: what it held and who made it so. Kept for a
    sleeve that has since changed or gone, so it names no sleeve by key."""
    __tablename__ = _tbl('PMGPTSleeveHistory')

    id = Column('id', BigIntegerType, primary_key=True, nullable=False, autoincrement=True,
                quote=_QUOTE_ID)
    sleeveId = Column('sleeveId', BigIntegerType, nullable=False, quote=_QUOTE_ID)
    revision = Column('revision', Integer, nullable=False, quote=_QUOTE_ID)
    action = Column('action', String(20), nullable=False, quote=_QUOTE_ID)
    variant = Column('variant', Unicode(200), nullable=False, quote=_QUOTE_ID)
    category = Column('category', String(100), nullable=False, quote=_QUOTE_ID)
    name = Column('name', Unicode(100), nullable=False, quote=_QUOTE_ID)
    label = Column('label', BlankUnicode(100), nullable=False, default='', server_default='',
                   quote=_QUOTE_ID)
    note = Column('note', BlankUnicodeText, nullable=False, default='', server_default='',
                  quote=_QUOTE_ID)
    products = Column('products', Text, nullable=False, quote=_QUOTE_ID)
    rules = Column('rules', Text, nullable=False, default='[]', server_default='[]', quote=_QUOTE_ID)
    actor = Column('actor', Blank(64), nullable=False, default='', server_default='', quote=_QUOTE_ID)
    at = Column('at', String(32), nullable=False, quote=_QUOTE_ID)

    __table_args__ = (
        UniqueConstraint('sleeveId', 'revision'),
        _index('PMGPTSleeveHistory_sleeve', 'sleeveId', 'revision'),
        {'schema': SCHEMA},
    )


@auto_repr
class PMGPTSleeveSwitch(LibraryBase):
    """A sleeve switched off or on, or moved between types: on the record,
    and not a revision of the sleeve."""
    __tablename__ = _tbl('PMGPTSleeveSwitch')

    id = Column('id', BigIntegerType, primary_key=True, nullable=False, autoincrement=True,
                quote=_QUOTE_ID)
    sleeveId = Column('sleeveId', BigIntegerType, nullable=False, quote=_QUOTE_ID)
    action = Column('action', String(20), nullable=False, quote=_QUOTE_ID)
    variant = Column('variant', Unicode(200), nullable=False, quote=_QUOTE_ID)
    category = Column('category', String(100), nullable=False, quote=_QUOTE_ID)
    name = Column('name', Unicode(100), nullable=False, quote=_QUOTE_ID)
    label = Column('label', BlankUnicode(100), nullable=False, default='', server_default='',
                   quote=_QUOTE_ID)
    actor = Column('actor', Blank(64), nullable=False, default='', server_default='', quote=_QUOTE_ID)
    at = Column('at', String(32), nullable=False, quote=_QUOTE_ID)
    detail = Column('detail', BlankUnicode(400), nullable=False, default='', server_default='',
                    quote=_QUOTE_ID)

    __table_args__ = (
        _index('PMGPTSleeveSwitch_at', 'at'),
        {'schema': SCHEMA},
    )


# ------------------------------------------------------ the product catalogue ---

@auto_repr
class PMGPTProduct(LibraryBase):
    """A product in the catalogue. Its listings - share classes, each with
    its own - are JSON; ``currencies`` and ``mandates`` are what listings
    replaced, kept as they were and no longer read."""
    __tablename__ = _tbl('PMGPTProduct')

    productId = Column('productId', String(80), primary_key=True, nullable=False, quote=_QUOTE_ID)
    position = Column('position', Integer, nullable=False, quote=_QUOTE_ID)
    name = Column('name', Unicode(120), nullable=False, quote=_QUOTE_ID)
    provider = Column('provider', BlankUnicode(120), nullable=False, default='', server_default='',
                      quote=_QUOTE_ID)
    ticker = Column('ticker', Blank(40), nullable=False, default='', server_default='', quote=_QUOTE_ID)
    assetClass = Column('assetClass', BlankUnicode(60), nullable=False, default='', server_default='',
                        quote=_QUOTE_ID)
    category = Column('category', Blank(100), nullable=False, default='', server_default='',
                      quote=_QUOTE_ID)
    style = Column('style', BlankUnicode(60), nullable=False, default='', server_default='',
                   quote=_QUOTE_ID)
    vehicle = Column('vehicle', BlankUnicode(60), nullable=False, default='', server_default='',
                     quote=_QUOTE_ID)
    shareClass = Column('shareClass', BlankUnicode(40), nullable=False, default='', server_default='',
                        quote=_QUOTE_ID)
    source = Column('source', BlankUnicode(60), nullable=False, default='', server_default='',
                    quote=_QUOTE_ID)
    liquidity = Column('liquidity', BlankUnicode(60), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    exposureCurrency = Column('exposureCurrency', BlankUnicode(60), nullable=False, default='',
                              server_default='', quote=_QUOTE_ID)
    issueCurrency = Column('issueCurrency', Blank(10), nullable=False, default='', server_default='',
                           quote=_QUOTE_ID)
    productCost = Column('productCost', Float, nullable=False, quote=_QUOTE_ID)
    feeGroup = Column('feeGroup', Unicode(40), nullable=False, quote=_QUOTE_ID)
    distributionYield = Column('distributionYield', Float, nullable=True, quote=_QUOTE_ID)
    minimumInvestment = Column('minimumInvestment', Float, nullable=True, quote=_QUOTE_ID)
    currencies = Column('currencies', Blank(255), nullable=False, default='', server_default='',
                        quote=_QUOTE_ID)
    mandates = Column('mandates', Blank(255), nullable=False, default='', server_default='',
                      quote=_QUOTE_ID)
    benchmark = Column('benchmark', BlankUnicode(200), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    listings = Column('listings', BlankText, nullable=False, default='', server_default='',
                      quote=_QUOTE_ID)
    revision = Column('revision', Integer, nullable=False, quote=_QUOTE_ID)
    createdBy = Column('createdBy', Blank(64), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    createdAt = Column('createdAt', String(32), nullable=False, quote=_QUOTE_ID)
    updatedBy = Column('updatedBy', Blank(64), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    updatedAt = Column('updatedAt', String(32), nullable=False, quote=_QUOTE_ID)
    withdrawnBy = Column('withdrawnBy', Blank(64), nullable=False, default='', server_default='',
                         quote=_QUOTE_ID)
    withdrawnAt = Column('withdrawnAt', Blank(32), nullable=False, default='', server_default='',
                         quote=_QUOTE_ID)

    __table_args__ = (
        _index('PMGPTProduct_live', 'withdrawnAt'),
        {'schema': SCHEMA},
    )


@auto_repr
class PMGPTProductHistory(LibraryBase):
    """A version of a product, whole, as JSON."""
    __tablename__ = _tbl('PMGPTProductHistory')

    id = Column('id', BigIntegerType, primary_key=True, nullable=False, autoincrement=True,
                quote=_QUOTE_ID)
    productId = Column('productId', String(80), nullable=False, quote=_QUOTE_ID)
    revision = Column('revision', Integer, nullable=False, quote=_QUOTE_ID)
    action = Column('action', String(20), nullable=False, quote=_QUOTE_ID)
    body = Column('body', Text, nullable=False, quote=_QUOTE_ID)
    note = Column('note', BlankUnicodeText, nullable=False, default='', server_default='',
                  quote=_QUOTE_ID)
    source = Column('source', BlankUnicode(255), nullable=False, default='', server_default='',
                    quote=_QUOTE_ID)
    actor = Column('actor', Blank(64), nullable=False, default='', server_default='', quote=_QUOTE_ID)
    at = Column('at', String(32), nullable=False, quote=_QUOTE_ID)

    __table_args__ = (
        UniqueConstraint('productId', 'revision'),
        _index('PMGPTProductHistory_at', 'at'),
        {'schema': SCHEMA},
    )


# ------------------------------------------------- the settings beside them ---

@auto_repr
class PMGPTPolicy(LibraryBase):
    """A setting in force: its kind, the scope it is for, and its body as
    JSON. The fee card, the overlay rules and each admin screen keep theirs
    here."""
    __tablename__ = _tbl('PMGPTPolicy')
    __table_args__ = {'schema': SCHEMA}

    kind = Column('kind', String(40), primary_key=True, nullable=False, quote=_QUOTE_ID)
    scope = Column('scope', Unicode(80), primary_key=True, nullable=False, quote=_QUOTE_ID)
    body = Column('body', Text, nullable=False, quote=_QUOTE_ID)
    revision = Column('revision', Integer, nullable=False, quote=_QUOTE_ID)
    updatedBy = Column('updatedBy', Blank(64), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    updatedAt = Column('updatedAt', String(32), nullable=False, quote=_QUOTE_ID)


@auto_repr
class PMGPTPolicyHistory(LibraryBase):
    """Every revision of every setting, in the order they were made."""
    __tablename__ = _tbl('PMGPTPolicyHistory')

    id = Column('id', BigIntegerType, primary_key=True, nullable=False, autoincrement=True,
                quote=_QUOTE_ID)
    kind = Column('kind', String(40), nullable=False, quote=_QUOTE_ID)
    scope = Column('scope', Unicode(80), nullable=False, quote=_QUOTE_ID)
    revision = Column('revision', Integer, nullable=False, quote=_QUOTE_ID)
    action = Column('action', String(20), nullable=False, quote=_QUOTE_ID)
    body = Column('body', Text, nullable=False, quote=_QUOTE_ID)
    note = Column('note', BlankUnicodeText, nullable=False, default='', server_default='',
                  quote=_QUOTE_ID)
    actor = Column('actor', Blank(64), nullable=False, default='', server_default='', quote=_QUOTE_ID)
    at = Column('at', String(32), nullable=False, quote=_QUOTE_ID)

    __table_args__ = (
        UniqueConstraint('kind', 'scope', 'revision'),
        {'schema': SCHEMA},
    )


@auto_repr
class PMGPTRepositoryMeta(LibraryBase):
    """What the repository records about itself, by key: its schema version,
    what it was first filled from and when, the catalogue's version."""
    __tablename__ = _tbl('PMGPTRepositoryMeta')
    __table_args__ = {'schema': SCHEMA}

    key = Column('key', String(64), primary_key=True, nullable=False, quote=_QUOTE_ID)
    value = Column('value', Text, nullable=False, quote=_QUOTE_ID)


# ------------------------------------------------------ the proposal register ---

@auto_repr
class PMGPTProposal(RegisterBase):
    """A delivered proposal: what it was built from, the pictures of what it
    allocated and implemented, and the files themselves. The files are read
    only when asked for, so listing proposals leaves them where they are."""
    __tablename__ = _tbl('PMGPTProposal')

    proposalId = Column('proposalId', String(32), primary_key=True, nullable=False, quote=_QUOTE_ID)
    scenarioId = Column('scenarioId', String(32), nullable=False, quote=_QUOTE_ID)
    sequence = Column('sequence', Integer, nullable=False, quote=_QUOTE_ID)
    exportedAt = Column('exportedAt', String(32), nullable=False, quote=_QUOTE_ID)
    exportedBy = Column('exportedBy', String(64), nullable=False, quote=_QUOTE_ID)
    createdBy = Column('createdBy', Blank(64), nullable=False, default='', server_default='',
                       quote=_QUOTE_ID)
    primaryPwa = Column('primaryPwa', Unicode(120), nullable=False, quote=_QUOTE_ID)
    topAccountSize = Column('topAccountSize', Float, nullable=False, quote=_QUOTE_ID)
    mandateSize = Column('mandateSize', Float, nullable=False, quote=_QUOTE_ID)
    currency = Column('currency', String(10), nullable=False, quote=_QUOTE_ID)
    hedging = Column('hedging', String(40), nullable=False, quote=_QUOTE_ID)
    variant = Column('variant', Unicode(120), nullable=False, quote=_QUOTE_ID)
    baseKey = Column('baseKey', String(200), nullable=False, quote=_QUOTE_ID)
    tacticalTilt = Column('tacticalTilt', Integer, nullable=False, quote=_QUOTE_ID)
    volPremium = Column('volPremium', Integer, nullable=False, quote=_QUOTE_ID)
    includeFees = Column('includeFees', Integer, nullable=False, quote=_QUOTE_ID)
    feeSchedule = Column('feeSchedule', String(40), nullable=True, quote=_QUOTE_ID)
    feeLevel = Column('feeLevel', String(80), nullable=True, quote=_QUOTE_ID)
    customFees = Column('customFees', Text, nullable=True, quote=_QUOTE_ID)
    allocation = Column('allocation', Text, nullable=False, quote=_QUOTE_ID)
    implemented = Column('implemented', Text, nullable=False, quote=_QUOTE_ID)
    workbook = deferred(Column('workbook', LargeBinary, nullable=False, quote=_QUOTE_ID))
    workbookName = Column('workbookName', Unicode(255), nullable=False, quote=_QUOTE_ID)
    workbookSha = Column('workbookSha', String(64), nullable=False, quote=_QUOTE_ID)
    workbookBytes = Column('workbookBytes', BigIntegerType, nullable=False, quote=_QUOTE_ID)
    deck = deferred(Column('deck', LargeBinary, nullable=True, quote=_QUOTE_ID))
    deckName = Column('deckName', Unicode(255), nullable=True, quote=_QUOTE_ID)
    deckSha = Column('deckSha', String(64), nullable=True, quote=_QUOTE_ID)
    deckBytes = Column('deckBytes', BigIntegerType, nullable=True, quote=_QUOTE_ID)
    fundingSplit = Column('fundingSplit', Text, nullable=True, quote=_QUOTE_ID)
    overlays = Column('overlays', Text, nullable=True, quote=_QUOTE_ID)
    catalogueRevision = Column('catalogueRevision', Integer, nullable=True, quote=_QUOTE_ID)
    feeCardRevision = Column('feeCardRevision', Integer, nullable=True, quote=_QUOTE_ID)
    departs = Column('departs', Integer, nullable=True, quote=_QUOTE_ID)
    customPortfolio = Column('customPortfolio', Text, nullable=True, quote=_QUOTE_ID)
    otherCharges = Column('otherCharges', Text, nullable=True, quote=_QUOTE_ID)
    entity = Column('entity', String(40), nullable=True, quote=_QUOTE_ID)
    marketing = Column('marketing', Text, nullable=True, quote=_QUOTE_ID)
    hedgeFundNotice = Column('hedgeFundNotice', Text, nullable=True, quote=_QUOTE_ID)
    notices = Column('notices', Text, nullable=True, quote=_QUOTE_ID)
    benchmark = Column('benchmark', Unicode(200), nullable=True, quote=_QUOTE_ID)
    benchmarkMnemonic = Column('benchmarkMnemonic', String(80), nullable=True, quote=_QUOTE_ID)
    constructionConditions = Column('constructionConditions', Text, nullable=True, quote=_QUOTE_ID)

    __table_args__ = (
        UniqueConstraint('scenarioId', 'sequence'),
        _index('PMGPTProposal_at', exportedAt.desc()),
        _index('PMGPTProposal_by', 'exportedBy', exportedAt.desc()),
        _index('PMGPTProposal_pwa', 'primaryPwa', exportedAt.desc()),
        _index('PMGPTProposal_ccy', 'currency', exportedAt.desc()),
        _index('PMGPTProposal_var', 'variant', exportedAt.desc()),
        _index('PMGPTProposal_sc', 'scenarioId', 'sequence'),
        {'schema': SCHEMA},
    )


@auto_repr
class PMGPTProposalSleeve(RegisterBase):
    """The sleeve a proposal held in a category, pinned to the revision it
    was delivered with - or, for a custom sleeve, what it held. A proposal's
    sleeves are read in ``rowOrder``, the order they were recorded in."""
    __tablename__ = _tbl('PMGPTProposalSleeve')

    proposalId = Column('proposalId', String(32), ForeignKey(_fk('PMGPTProposal', 'proposalId')),
                        primary_key=True, nullable=False, quote=_QUOTE_ID)
    category = Column('category', String(100), primary_key=True, nullable=False, quote=_QUOTE_ID)
    sleeveId = Column('sleeveId', BigIntegerType, nullable=True, quote=_QUOTE_ID)
    revision = Column('revision', Integer, nullable=True, quote=_QUOTE_ID)
    sleeveName = Column('sleeveName', Unicode(160), nullable=False, quote=_QUOTE_ID)
    custom = Column('custom', Text, nullable=True, quote=_QUOTE_ID)
    rowOrder = Column('rowOrder', Integer, nullable=False, default=0, server_default=text('0'),
                      quote=_QUOTE_ID)

    __table_args__ = (
        _index('PMGPTProposalSleeve_sleeve', 'sleeveId'),
        {'schema': SCHEMA},
    )


@auto_repr
class PMGPTAccountRequest(RegisterBase):
    """A request to open the account a delivered proposal is for. The
    columns from ``bookingCentre`` to ``notes`` are what an earlier form
    asked, kept on the requests recorded then."""
    __tablename__ = _tbl('PMGPTAccountRequest')

    requestId = Column('requestId', String(32), primary_key=True, nullable=False, quote=_QUOTE_ID)
    proposalId = Column('proposalId', String(32), ForeignKey(_fk('PMGPTProposal', 'proposalId')),
                        nullable=False, quote=_QUOTE_ID)
    submittedAt = Column('submittedAt', String(32), nullable=False, quote=_QUOTE_ID)
    submittedBy = Column('submittedBy', String(64), nullable=False, quote=_QUOTE_ID)
    mandateName = Column('mandateName', Unicode(200), nullable=False, quote=_QUOTE_ID)
    clientRelationship = Column('clientRelationship', BlankUnicode(100), nullable=False, default='',
                                server_default='', quote=_QUOTE_ID)
    accountType = Column('accountType', Unicode(100), nullable=False, quote=_QUOTE_ID)
    mifidClass = Column('mifidClass', BlankUnicode(100), nullable=False, default='', server_default='',
                        quote=_QUOTE_ID)
    capitalIncomeSplit = Column('capitalIncomeSplit', BlankUnicode(100), nullable=False, default='',
                                server_default='', quote=_QUOTE_ID)
    taxDomicile = Column('taxDomicile', Unicode(100), nullable=False, quote=_QUOTE_ID)
    ukRndClient = Column('ukRndClient', Blank(10), nullable=False, default='', server_default='',
                         quote=_QUOTE_ID)
    gsAffiliate = Column('gsAffiliate', Blank(10), nullable=False, default='', server_default='',
                         quote=_QUOTE_ID)
    custodyPlatform = Column('custodyPlatform', BlankUnicode(100), nullable=False, default='',
                             server_default='', quote=_QUOTE_ID)
    custodianName = Column('custodianName', BlankUnicode(200), nullable=False, default='',
                           server_default='', quote=_QUOTE_ID)
    bookingCentre = Column('bookingCentre', Unicode(255), nullable=True, quote=_QUOTE_ID)
    fundingAmount = Column('fundingAmount', Float, nullable=True, quote=_QUOTE_ID)
    fundingSource = Column('fundingSource', Unicode(255), nullable=True, quote=_QUOTE_ID)
    fundingDate = Column('fundingDate', String(40), nullable=True, quote=_QUOTE_ID)
    kycReference = Column('kycReference', Unicode(255), nullable=True, quote=_QUOTE_ID)
    notes = Column('notes', UnicodeText, nullable=True, quote=_QUOTE_ID)
    offeringEntity = Column('offeringEntity', Unicode(100), nullable=True, quote=_QUOTE_ID)
    phasingTimeline = Column('phasingTimeline', Unicode(100), nullable=True, quote=_QUOTE_ID)
    allocationInfo = Column('allocationInfo', Text, nullable=True, quote=_QUOTE_ID)
    restrictions = Column('restrictions', Text, nullable=True, quote=_QUOTE_ID)
    smaDetails = Column('smaDetails', Text, nullable=True, quote=_QUOTE_ID)
    groupAccountNumber = Column('groupAccountNumber', Unicode(50), nullable=True, quote=_QUOTE_ID)

    __table_args__ = (
        _index('PMGPTAccountRequest_proposal', 'proposalId', 'submittedAt'),
        _index('PMGPTAccountRequest_at', submittedAt.desc()),
        {'schema': SCHEMA},
    )


@auto_repr
class PMGPTRegisterMeta(RegisterBase):
    """What the register records about itself, by key."""
    __tablename__ = _tbl('PMGPTRegisterMeta')
    __table_args__ = {'schema': SCHEMA}

    key = Column('key', String(64), primary_key=True, nullable=False, quote=_QUOTE_ID)
    value = Column('value', String(255), nullable=False, quote=_QUOTE_ID)
