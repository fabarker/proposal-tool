"""Excel writers - the whole workbook, with no analytics library behind it.

Four sheets, and none of them needs ``Reporting`` or a ``SAAPortfolio``
(D67). Every figure on ``portfolios`` and ``risk_dashboard`` was already
carried by the resolved payloads the export passes in; ``assumptions`` reads
the per-asset estimates the bake now records beside them; ``Implementation``
was always the tool's own work. That is what lets the service run where the
analytics library is not installed.

Three jobs live here:

* ``buildImplementationRows`` + ``writeImplementationSheet`` - the
  implementation model as a sheet (spec 14.4), with the rounding rule of spec
  8.4 applied exactly as on screen: every printed figure derives from the
  printed weight, so the workbook hand-reconciles against the page.
  ``buildImplementationRows`` is the single Python source of those numbers -
  the real adapter and the fixtures adapter both use it, and the test suite
  checks it against the page's JavaScript mirror.

* ``writePortfoliosSheet`` / ``writeRiskDashboardSheet`` /
  ``writeAssumptionsSheet`` - the three sheets the analytics library used to
  lay out, reproduced from the payloads cell for cell. Layout, fonts, fills,
  number formats, merges, row heights and the one conditional-formatting rule
  are the house report's own (spec 14.3), taken from a captured reference
  workbook rather than guessed at. Two conventions are deliberate and easy to
  break: asset rows carry weights x100 with format ``0.0`` while category and
  total rows carry fractions with ``0.0%``; and VaR and CVaR are stored
  NEGATED in the payload (the screen reads them as losses) but printed
  positive here.

* ``writeWorkbook`` - the four sheets in order, the only export path.
"""

from __future__ import annotations

import datetime
import io
import zipfile
from xml.etree import ElementTree

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from openpyxl.chart import DoughnutChart, Reference
from openpyxl.chart.series import DataPoint
from openpyxl.chart.text import RichText
from openpyxl.drawing.text import (CharacterProperties, Font as DrawingFont,
                                   Paragraph, ParagraphProperties)
from openpyxl.formatting.rule import CellIsRule

from . import assetClassOrder as _assetClassOrder
from . import customSleeves as _custom
from . import products as _products
from . import constructionConditions as _conditions
from . import exportLock as _exportLock
from . import fees, fundingSplit, overlayRules, rules
from . import portfolio_weights as pw
from .payloads import roundWeightsLargestRemainder
from .rules import sleeveCategory
from .types import PortfolioKey
from .sleeves import listSleeves

# The palette, the border kinds and every layout decision now live in
# sheetDoc (D119): this module is the Excel RENDERER. The aliases keep every
# name the tests and older callers reach for.
from . import sheetDoc
from .sheetDoc import (buildAssumptionsDoc, buildCustomAllocationDoc, buildImplementationDoc,
                       buildInitialAllocationDoc, buildPortfoliosDoc, buildRiskDoc,
                       _asDate, _categoryOrder, _weight)

_NAVY = sheetDoc.NAVY
_HEADER_NAVY = sheetDoc.HEADER_NAVY
_SUBHEAD_NAVY = sheetDoc.SUBHEAD_NAVY
_BAND = sheetDoc.BAND
_WHITE = sheetDoc.WHITE
_BREACH_FILL = sheetDoc.BREACH_FILL
_BREACH_INK = sheetDoc.BREACH_INK
_PREMIA_LOW = sheetDoc.PREMIA_LOW
_PREMIA_HIGH = sheetDoc.PREMIA_HIGH
_HEADING_INK = sheetDoc.HEADING_INK
_ASSUMPTION_WIDTHS = sheetDoc.ASSUMPTION_WIDTHS
_ASSUMPTION_COLUMNS = sheetDoc.ASSUMPTION_COLUMNS

# The composition doughnuts under the implementation table, and the palette
# the page draws them in (--cat-1..7). A slice takes its colour from where its
# name falls in the ALPHABETICAL order of that dimension's names, then the
# slices are ordered biggest-first to read - the same two steps the page's
# breakdown() does, so a chart in the workbook is the chart on the screen.
# The exposure currency's chart is titled short in the files, Exp. Currency,
# where the page spells it out (D286).
DONUT_DIMENSIONS = [('style', 'Style'), ('vehicle', 'Vehicle'), ('source', 'Source'),
                    ('liquidity', 'Liquidity'), ('exposureCurrency', 'Exp. Currency')]
# the brand's Data Visualization and Sequencing colours, its first seven (D270)
DONUT_PALETTE = ['092C61', '7297C5', 'A6428C', '159788', 'E0731A', '7537AD', 'B03030']
_CHART_SHEET = 'chartData'

# The columns of spec 9.3, less the two that left the sheet on request while
# staying on the screen: Ticker and Minimum Investment (D78, and see D74 on
# the screen and the sheet keeping their own header lists). Notional follows
# the products and Exposure ccy has left the table - its doughnut stays, drawn
# from the model rather than from a column (D134).
IMPL_COLUMNS = [
    'Categories & Asset Classes', 'Products', 'Notional', 'Allocation (%)', 'ISIN',
    'Style', 'Vehicle', 'Income', 'Issue Currency',
    'Source', 'Liquidity', 'Product Cost', 'Mgmt fee', 'Wtd fee (bp)',
]
# The share class and the listing a line holds (D208, D218): its ISIN, and
# beside the income (Accumulating or Distributing, the column called Share
# Class before the levels) the currency it is dealt in. The class letter,
# the hedging and UK reporting status left the sheet on request (D242), as
# they had left the screen (D237). The sheet's alone: the deck keeps the
# income where its share class was, and nothing else of them.
LISTING_COLUMNS = ('ISIN', 'Issue Currency')
# The two the sheet loses when the proposal excludes fees (D52). A proposal
# that does not show fees must not ship a sheet with empty columns and a
# header saying which schedule priced them: the columns go, and so do the fee
# rows above the header.
FEE_COLUMNS = ('Mgmt fee', 'Wtd fee (bp)')
# An unpriced proposal's workbook still carries the product cost, and weights
# it on its own in place of the all-in weighted fee (D152). The deck of an
# unpriced proposal carries no cost column at all.
COST_COLUMN = 'Wtd cost (bp)'
# Ticker and Minimum Investment are not here: both left the SHEET on request
# (D78) while staying on the screen, in the catalogue and in the register.
_WIDTHS = {
    'Categories & Asset Classes': 34, 'Products': 32, 'Allocation (%)': 12,
    'ISIN': 15, 'Style': 9, 'Vehicle': 12, 'Income': 12, 'Issue Currency': 10,
    'Source': 10, 'Liquidity': 11,
    'Product Cost': 12, 'Mgmt fee': 10,
    'Wtd fee (bp)': 12, 'Notional': 14, COST_COLUMN: 13,
}

#: The sheet a private-markets book's initial allocation is written on, after
#: the Implementation sheet (D141; D136 carried it in the Implementation
#: table's own columns).
INITIAL_SHEET = 'Initial Allocation'


def implColumns(includeFees: bool = True, deck: bool = False) -> list:
    """The sheet's columns, in order, for a priced or an unpriced proposal:
    the long-term target's, whatever the book holds - a private-markets
    book's initial allocation has a sheet of its own (D141).

    Unpriced, the workbook keeps the product cost and weights it alone
    (``COST_COLUMN``), and the deck drops every cost column (D152). The deck
    has no listing columns (D208)."""
    columns = [name for name in IMPL_COLUMNS if not (deck and name in LISTING_COLUMNS)]
    if includeFees:
        return columns
    kept = [name for name in columns if name not in FEE_COLUMNS]
    if deck:
        return [name for name in kept if name != 'Product Cost']
    return kept + [COST_COLUMN]


def _holdAlternatives(groups, currency, mandateSize) -> list:
    """Put what a line can hold in place of a listing the amount reaching it
    falls short of, group by group; returns the line items as they now
    stand. The product a sleeve names below the minimum (D192) steps in, at
    its own first listing (D214); failing that, the line keeps its listing
    and is flagged below its minimum, as before.

    The amount is the line's long-term notional, from its printed weight -
    the figure the minimum check has always read - so the switches and a
    custom weight count, and the initial allocation holds the same product
    and listing. The alternative takes the whole line: its weight, its share
    of the sleeve. Where the sleeve holds the alternative too, the two lines
    are one, at the first one's place. ``standsIn`` names the product each
    held line stands in for."""
    out = []
    for group in groups:
        lines = []
        for item in group['items']:
            alternative = item.pop('alternative', None)
            minimum = item.get('minimumInvestment')
            short = (minimum and item['printedPct'] > 0
                     and item['notional'] < float(minimum))
            if not short:
                lines.append(item)
                continue
            if not alternative:
                lines.append(item)
                continue
            held = dict(alternative)
            held.pop('alternative', None)
            for field in ('weight', 'exactPct', 'printedPct', 'notional'):
                held[field] = item[field]
            held['standsIn'] = [{'productId': item['productId'], 'name': item.get('name'),
                                 'minimumInvestment': float(minimum),
                                 'notional': item['notional']}]
            lines.append(held)
        merged, at = [], {}
        for line in lines:
            first = at.get(line['productId'])
            if first is None:
                at[line['productId']] = line
                merged.append(line)
                continue
            for field in ('weight', 'exactPct'):
                first[field] = float(first[field]) + float(line[field])
            # two printed weights make one, still to the hundredth
            first['printedPct'] = round(float(first['printedPct']) + float(line['printedPct']), 2)
            first['notional'] = round(mandateSize * first['printedPct'] / 100.0 / 100.0) * 100.0
            first['standsIn'] = (first.get('standsIn') or []) + (line.get('standsIn') or [])
        group['items'] = merged
        out.extend(merged)
    return out


def _shareSleeveLines(categories) -> list:
    """Categories that share one sleeve share one LINE. Private Equity and
    Other Private Assets are a single choice in the rail (D60) and a single
    sleeve in the repository; showing them as two rows against the same
    sleeve printed that sleeve twice and split a position that is bought
    once. The combined weight is the sum of theirs, and the row takes the
    group's own name. Driven off SLEEVE_GROUPS, so a second group needs no
    code here."""
    combined, order = {}, []
    for category in categories:
        key = sleeveCategory(category['name'])
        if key not in combined:
            combined[key] = {'name': key, 'weightPct': 0.0}
            order.append(key)
        combined[key]['weightPct'] += float(category['weightPct'])
    return [combined[key] for key in order]


def _sleeveFor(name, sleevesMap, autoCategories, customSleeves, variant, baseKey, entity):
    """The sleeve a category's line is built from, as ``(sleeve, auto,
    setsWeight)``: an automatic category's library sleeve, the one chosen,
    or the proposal's custom sleeve where none is. *setsWeight* is true for a
    custom sleeve weighted as a share of the portfolio, whose total is then
    the category's weight."""
    # grouped categories share one choice, stored under the group (D60)
    pickedUnder = sleeveCategory(name)
    if name in autoCategories:
        # at the custodian / entity the account is held at (D193)
        library = listSleeves(pickedUnder, variant, baseKey, entity)
        return (library[0] if library else None), True, False
    chosen = (sleevesMap or {}).get(pickedUnder)
    if chosen:
        return next((s for s in listSleeves(pickedUnder, variant, baseKey, entity)
                     if s['name'] == chosen), None), False, False
    # a custom sleeve (D170): products as the library serves them, each with
    # its share of the sleeve; weighted as a share of the portfolio, its
    # total is the category's weight
    customDef = _custom.activeFor(pickedUnder, sleevesMap, customSleeves)
    sleeve = _custom.hydrate(customDef) if customDef else None
    return sleeve, False, bool(sleeve and sleeve['mode'] == 'portfolio')


def _implementationGroups(categories, sleevesMap, autoCategories, customSleeves, variant,
                          baseKey, entity, heldCurrency, hedging, targets):
    """One group per category line, with its sleeve's products as line items
    at their exact weights; returns ``(groups, lineItems)``, the line items in
    the table's order. The sleeves are resolved for the portfolio being
    implemented: a name may hold several editions and only the one for this
    book is built (D89)."""
    groups, lineItems = [], []
    classOrder = _assetClassOrder.orders()
    for category in categories:
        name = category['name']
        strategicWeight = float(category['weightPct'])
        sleeve, auto, setsWeight = _sleeveFor(name, sleevesMap, autoCategories, customSleeves,
                                              variant, baseKey, entity)
        catWeight = sleeve['totalPct'] if setsWeight else strategicWeight
        items = []
        if sleeve:
            for product in sleeve['products']:
                # the listing it holds, by the line's category, the base
                # currency and the hedging policy (D239) - within the share
                # class a custom sleeve chose for it, where it chose one (D297)
                chosen = product.get('chosenListing')
                held = dict(targets or {}, **{product['productId']: chosen}) if chosen else targets
                item = _products.asHeld(product, heldCurrency, hedging, name, held)
                item['exactPct'] = catWeight * float(product['weight'])
                items.append(item)
            # by the category's asset class order, the sleeve's own order
            # within an asset class (D240)
            items = _assetClassOrder.sortLines(name, items, table=classOrder)
            lineItems.extend(items)
        group = {
            'category': name,
            'weightPct': catWeight,
            'strategicWeightPct': strategicWeight,
            'sleeve': sleeve['name'] if sleeve else None,
            'auto': auto,
            'items': items,
        }
        if sleeve and sleeve.get('custom'):
            group['custom'] = dict(sleeve['definition'], totalPct=sleeve['totalPct'])
        groups.append(group)
    return groups, lineItems


def _effectiveRate(feeSchedule, feeLevel, marginal, custom, customFees, mandateSize):
    """The one rate a marginal schedule blends to across its ladder, or None
    for a flat one. Under the custom level the ladder is not read at all: the
    one rate a uniform schedule carries is the PWA's (D96), so that is the
    "blend"."""
    if marginal and custom:
        return fees.customRate(customFees, feeSchedule)
    if marginal:
        return fees.effectiveRate(feeSchedule, mandateSize, feeLevel)
    return None


def _priceLines(groups, lineItems, currency, mandateSize, closes, priced, feeSchedule,
                feeLevel, topAccountSize, customFees) -> list:
    """Print, place and price every line item; returns them as they then
    stand. Weights print to two places, by largest remainder across the
    whole table where it *closes* (every line has its sleeve and the book
    adds to 100%), and the notional and weighted fee derive from the printed
    weight."""
    if closes:
        printed = roundWeightsLargestRemainder([i['exactPct'] for i in lineItems])
    else:
        printed = [round(i['exactPct'], 2) for i in lineItems]
    for item, weight in zip(lineItems, printed):
        item['printedPct'] = weight
        item['notional'] = round(mandateSize * weight / 100.0 / 100.0) * 100.0
    # A product the amount reaching it falls short of gives way to the
    # one its sleeve names below its minimum (D192), before anything is
    # priced or flagged: the line is then that product's.
    lineItems = _holdAlternatives(groups, currency, mandateSize)
    for item in lineItems:
        weight = item['printedPct']
        if priced:
            item['managementFee'] = fees.productFee(
                feeSchedule, feeLevel, item['feeGroup'],
                topAccountSize=topAccountSize, mandateSize=mandateSize,
                customFees=customFees)
            if item['managementFee'] is None:        # a custom row not yet set
                item['wtdFeeBp'] = None
            else:
                allIn = float(item['productCost']) + item['managementFee']
                item['wtdFeeBp'] = allIn * weight    # percent x percent = bp
        else:
            item['managementFee'] = None
            item['wtdFeeBp'] = None
        # A position smaller than the product will accept is not a
        # position (item 3). Flagged per line here; the export refuses
        # while any survives, so the block cannot be walked past. A line
        # the long-term book does not hold at all is not a position either
        # - it is kept only for its initial figures (D136).
        minimum = item.get('minimumInvestment')
        item['belowMinimum'] = (bool(minimum) and weight > 0
                                and item['notional'] < float(minimum))
    return lineItems


def _parkInitial(groups, lineItems, parked, mandateSize, closes) -> None:
    """Give every group and line item its initial figures (D136): the
    private line's weight as *parked* spreads it, by each sleeve's product
    shares, rounded as its own column so it too closes on 100.00 where the
    long-term one does, priced at the very rates the long-term line
    carries."""
    byName = {line['name']: line['weightPct'] for line in parked}
    for group in groups:
        group['initialWeightPct'] = byName.get(group['category'], 0.0)
        for item in group['items']:
            item['initialExactPct'] = group['initialWeightPct'] * float(item['weight'])
    exact = [i['initialExactPct'] for i in lineItems]
    printed = (roundWeightsLargestRemainder(exact) if closes
               else [round(w, 2) for w in exact])
    for item, weight in zip(lineItems, printed):
        item['initialPct'] = weight
        item['initialNotional'] = round(mandateSize * weight / 100.0 / 100.0) * 100.0
        item['initialWtdFeeBp'] = (
            None if item.get('managementFee') is None
            else (float(item['productCost']) + item['managementFee']) * weight)
        minimum = item.get('minimumInvestment')
        item['initialBelowMinimum'] = (bool(minimum) and weight > 0
                                       and item['initialNotional'] < float(minimum))


def _dropEmptyRows(groups) -> list:
    """Nothing that prints as zero earns a line (D68). Dropped AFTER the
    rounding, so the largest-remainder pass still closes the column on
    100.00 exactly - a row worth 0.00 contributes nothing to that sum and
    taking it out cannot move it. A category keeps its row while it has
    weight, sleeve or no sleeve: an unimplemented category with an
    allocation is the thing the page is asking a PWA to fix."""
    for group in groups:
        group['items'] = [item for item in group['items']
                          if item.get('printedPct', 0.0) != 0
                          or item.get('initialPct', 0.0) != 0]
    # a category the tilt emptied keeps its row while the initial allocation
    # holds it (D136)
    return [group for group in groups
            if group['weightPct'] != 0 or group.get('initialWeightPct', 0.0) != 0]


def _uplift(groups, name):
    """What the initial allocation holds in category *name* over the
    long-term book, as ``(weight, notional)``."""
    group = next((g for g in groups if g['category'] == name), None)
    if group is None:
        return 0.0, 0.0
    return (sum(i.get('initialPct', 0.0) for i in group['items'])
            - sum(i.get('printedPct', 0.0) for i in group['items']),
            sum(i.get('initialNotional', 0.0) for i in group['items'])
            - sum(i.get('notional', 0.0) for i in group['items']))


def _initialModel(groups, lineItems, funding, split, mandateSize, priced, unpricedGroups) -> dict:
    """The initial allocation of a private-markets book (D136): its total,
    what is committed and where it waits until called, the split that
    parked it, and the lines it holds below their minimum."""
    private = next((g for g in groups if g['category'] == rules.PRIVATE_FUNDED_FROM), None)
    return {
        'total': {
            'weightPct': sum(i.get('initialPct', 0.0) for i in lineItems),
            'notional': sum(i.get('initialNotional', 0.0) for i in lineItems),
            'wtdFeeBp': (sum(i.get('initialWtdFeeBp') or 0.0 for i in lineItems)
                         if priced and not unpricedGroups else None),
        },
        # what is committed and where it waits: the long-term private
        # line, and the uplift each destination carries
        # a private line with no sleeve yet commits its own weight, as its
        # band shows it
        'commitment': {
            'weightPct': (sum(i['printedPct'] for i in private['items']) if private and private['items']
                          else private['weightPct'] if private else 0.0),
            'notional': (sum(i['notional'] for i in private['items']) if private and private['items']
                         else round(mandateSize * private['weightPct'] / 100.0 / 100.0) * 100.0
                         if private else 0.0),
            'held': [{'category': name, 'share': share,
                      'weightPct': _uplift(groups, name)[0],
                      'notional': _uplift(groups, name)[1]}
                     for name, share in funding],
        },
        # which split parked it: what the register records (D148)
        'split': {'scope': split['scope'], 'revision': split['revision'],
                  'destinations': split['destinations']},
        'breaches': [{'category': g['category'], 'name': i.get('name'),
                      'notional': i['initialNotional'],
                      'minimumInvestment': float(i['minimumInvestment'])}
                     for g in groups for i in g['items'] if i.get('initialBelowMinimum')],
    }


def _overlayRecord(overlayEntry, resolved) -> dict:
    """Which overlay rules made the book, and what each did: what the
    register records (D155); a rule the type has no sleeve for was not
    applied (D191), nor one the custodian does not take (D310)."""
    return {'scope': overlayEntry['scope'], 'revision': overlayEntry['revision'],
            'rules': [dict(rule, status=step['status'], amount=step['amount'])
                      for rule, step in zip(overlayEntry['rules'], resolved['steps'])]
            + [dict(rule, status='custodian' if rule.get('custodian') else 'nosleeve', amount=0.0)
               for rule in overlayEntry.get('withheld') or []]}


def buildImplementationRows(baseResult: dict, sleevesMap: dict,
                            autoCategories, mandateSize: float,
                            variant: str = None, tacticalTilt: bool = False,
                            feeSchedule: str = None, feeLevel: str = None,
                            topAccountSize: float = None,
                            volPremium: bool = False,
                            currency: str = None,
                            customFees: dict = None,
                            overlayEntry: dict = None,
                            customSleeves: dict = None,
                            entity: str = None,
                            hedging: str = None,
                            answers: dict = None) -> dict:
    """The implementation model's numbers, derived per spec 8.4.

    Returns {'groups': [...], 'total': {...}, 'complete': bool, 'priced': bool,
    'tier': {...} | None}. Each group is a category: its sleeve name (auto
    categories take their single library sleeve), product line items with
    printed weight, weighted fee in bp and notional, and group subtotals.
    Weights are rounded to 2dp by largest remainder across the WHOLE table so
    the column sums to exactly 100.00; notional and weighted fee derive from
    that printed weight.

    The management fee is resolved per product from *feeSchedule*, the tier
    that *topAccountSize* falls in, *feeLevel* and the product's fee group
    (D51). Without a schedule the model is unpriced: ``managementFee`` and
    ``wtdFeeBp`` are None on every item and in the total. The level defaults
    to the framework's prescribed one, as the store does; the schedule never
    defaults.

    *customSleeves* holds the proposal's custom sleeves by the name they are
    chosen under (D170). One is in force where no library sleeve is chosen;
    weighted as a percentage of the portfolio, its total replaces the
    category's weight, and nothing else moves. ``balanced`` says whether the
    implemented portfolio still adds to 100%, and ``departs`` whether a custom
    sleeve has changed a category's weight from the strategic one.

    *answers* is the proposal's answers under its products' construction
    conditions (D264): a product that has one is held at the mandate its
    answer stands for, and until it is answered as it always was.
    """
    autoCategories = set(autoCategories or [])
    # what each answer stands for, read once for the whole model
    targets = _conditions.targets(answers) if answers else None
    priced = feeSchedule is not None
    # A marginal schedule reads the MANDATE across the whole ladder and never
    # the top account size; a flat one reads the single tier the top account
    # size falls in. The tier is carried only where it means something (D83).
    marginal = priced and fees.isMarginal(feeSchedule)
    tier = fees.tierFor(topAccountSize) if priced and not marginal else None
    feeLevel = feeLevel or fees.DEFAULT_LEVEL
    custom = priced and fees.isCustom(feeLevel)

    # The implemented book, not the strategic one: the overlay rules in force
    # for this type, top to bottom (D155) - with the seeded list, the tilt
    # takes 8% of the portfolio from IGFI and appends its category (D50), then
    # the premium takes 7.5% of what IGFI has left and follows it (D53). The
    # currency goes in because a rule may name the currencies it is held in
    # (the premium: USD and GBP), and the rule belongs where the model is
    # built, not only where the toggle is drawn. The list is read once, so the
    # figures and the record of which list made them agree.
    if overlayEntry is None:
        overlayEntry = overlayRules.current(variant, entity)
    resolved = rules.resolveOverlays(baseResult['categories'], overlayEntry['rules'],
                                     {'tacticalTilt': tacticalTilt, 'volPremium': volPremium},
                                     currency)
    categories = _shareSleeveLines(resolved['categories'])
    baseKey = PortfolioKey.fromStr(baseResult['keyStr']) if baseResult.get('keyStr') else None
    groups, lineItems = _implementationGroups(
        categories, sleevesMap, autoCategories, customSleeves, variant, baseKey, entity,
        currency or (baseKey.currency if baseKey else None), hedging, targets)

    complete = all(group['sleeve'] for group in groups) and bool(groups)
    # A level is offered only where every row pricing the book has its
    # source: a product whose fee group the card leaves without PMG rates
    # prices the book at the same point on Management (D185). The groups are
    # those the sleeves could hold: their products and the ones they name
    # below a minimum (D192), so the level does not turn on the amounts.
    levelMovedBy = []
    if priced:
        feeLevel, levelMovedBy = fees.levelInForce(feeSchedule, feeLevel, [
            i['feeGroup'] for i in lineItems] + [
            i['alternative']['feeGroup'] for i in lineItems if i.get('alternative')])
    effectiveRate = _effectiveRate(feeSchedule, feeLevel, marginal, custom, customFees,
                                   mandateSize)
    # A custom sleeve weighted against the portfolio sets its category's
    # weight and nothing makes room for it: the person decides where any
    # difference goes, and until the book adds to 100% again it is neither
    # rounded closed nor delivered (D170).
    implementedPct = sum(group['weightPct'] for group in groups)
    balanced = abs(implementedPct - 100.0) < _custom.BALANCE_TOLERANCE
    departs = any(group.get('custom') and group['custom']['mode'] == 'portfolio'
                  and abs(group['weightPct'] - group['strategicWeightPct']) >= 0.005
                  for group in groups)
    if lineItems:
        lineItems = _priceLines(groups, lineItems, currency, mandateSize, complete and balanced,
                                priced, feeSchedule, feeLevel, topAccountSize, customFees)

    # The initial allocation (D136): the private line's weight parked one
    # third in IGFI and two thirds in Public Equity. The split in force for
    # this type is read once for the whole model, so the figures and the
    # record of which split made them agree (D148). None for a book that
    # holds no private markets.
    split = fundingSplit.current(variant)
    funding = [(d['category'], d['weightPct'] / 100.0) for d in split['destinations']]
    parked = rules.initialLines([{'name': group['category'], 'weightPct': group['weightPct']}
                                 for group in groups], funding)
    if parked is not None and lineItems:
        _parkInitial(groups, lineItems, parked, mandateSize, complete and balanced)

    # the rows the custom level has not priced, named so the export can say
    # which - one unpriced product makes the total unpriced, never smaller
    # the fee groups held that the card has no rates for yet (D187)
    unratedGroups = sorted({i['feeGroup'] for i in lineItems
                            if priced and fees.unrated(feeSchedule, i['feeGroup'])})
    unpricedGroups = sorted({
        i['feeGroup'] if fees.byGroup(feeSchedule) else feeSchedule
        for i in lineItems if priced and i.get('managementFee') is None})
    total = {
        'weightPct': sum(i.get('printedPct', 0.0) for i in lineItems),
        'wtdFeeBp': (sum(i.get('wtdFeeBp') or 0.0 for i in lineItems)
                     if priced and not unpricedGroups else None),
        'notional': sum(i.get('notional', 0.0) for i in lineItems),
    }
    groups = _dropEmptyRows(groups)
    initialModel = (_initialModel(groups, lineItems, funding, split, mandateSize, priced,
                                  unpricedGroups)
                    if parked is not None and lineItems else None)

    breaches = [{'category': group['category'], 'name': item.get('name'),
                 'productId': item.get('productId'), 'notional': item['notional'],
                 'minimumInvestment': float(item['minimumInvestment'])}
                for group in groups for item in group['items']
                if item.get('belowMinimum')]

    # what the sheet's header states under the custom level: the row (or
    # rows) and the rate each carries, in the card's own order - only the
    # fee groups this book holds a product of, as the card and the rail list
    # them (D314); a uniform schedule's one row always stands
    customRates = None
    if custom:
        held = {item.get('feeGroup') for group in groups for item in group['items']}
        customRates = [(row, fees.customRate(customFees, feeSchedule, row))
                       for row in fees.customRows(feeSchedule)
                       if row is None or row in held]

    return {'groups': groups, 'total': total, 'complete': complete,
            # the custom sleeves (D170): whether the book adds to 100%, what it
            # adds to, and whether it departs from the strategic allocation -
            # which takes the strategic allocation out of the delivered files
            'balanced': balanced, 'implementedPct': implementedPct, 'departs': departs,
            'priced': priced, 'tier': tier, 'marginal': marginal,
            # the level it is priced at, and the rows that moved it there (D185)
            'feeLevel': feeLevel if priced else None, 'feeLevelMovedBy': levelMovedBy,
            'effectiveRate': effectiveRate, 'breaches': breaches,
            'custom': custom, 'customRates': customRates,
            'unpricedGroups': unpricedGroups, 'unratedGroups': unratedGroups,
            # the initial allocation of a private-markets book, or None (D136)
            'initial': initialModel,
            'overlays': _overlayRecord(overlayEntry, resolved)}


SHEET_PASSWORD = 'PA55WORD'
"""The workbook's sheet-protection password (D104).

Not a secret and not a security control: Excel's sheet protection is a
convention, the hash it stores is trivially stripped, and the file is a zip
besides. It is here so that unprotecting a delivered sheet is deliberate
rather than accidental, which is the whole of what this mechanism can do.
Nothing is encrypted, so nothing in the workbook is confidential by virtue
of it - the register's stored copy (D69) remains the record of what was
actually delivered.
"""


def protectSheet(sheet) -> None:
    """Lock the figures, leave the presentation alone (D98, D104).

    Every cell is already locked; protection is what makes that mean
    anything. The flags read backwards - True BLOCKS the action - so the
    three that are set False are the ones a reader is invited to use:
    formatting cells, column widths and row heights. Sorting and filtering
    are allowed too, because neither changes a value.

    The password is set on every sheet, including the hidden chart data, so
    the protection is uniform: a sheet left open would be the one a figure
    got edited on. openpyxl hashes it on assignment; the plaintext is never
    written to the file.
    """
    protection = sheet.protection
    protection.sheet = True          # the values are read only
    protection.password = SHEET_PASSWORD
    protection.formatCells = False   # fonts, fills, borders, number formats
    protection.formatColumns = False # column widths
    protection.formatRows = False    # row heights
    protection.sort = False
    protection.autoFilter = False


def _renderDoc(sheet, doc) -> None:
    """Transcribe one SheetDoc onto an openpyxl sheet - mechanically (D119).

    Every decision was made by the builder: this function maps neutral style
    attributes to openpyxl objects and holds no literal of its own. A None
    attribute means the builder did not touch it, so neither does this."""
    for rowIndex in sorted(doc.rows):
        rowSpec = doc.rows[rowIndex]
        if rowSpec.height is not None:
            sheet.row_dimensions[rowIndex].height = rowSpec.height
        for column in sorted(rowSpec.cells):
            spec = rowSpec.cells[column]
            cell = sheet.cell(row=rowIndex, column=column)
            if spec.value is not None:
                cell.value = spec.value
            if spec.fmt is not None:
                cell.number_format = spec.fmt
            if spec.font is not None:
                cell.font = Font(**spec.font)
            if spec.fill is not None:
                cell.fill = PatternFill('solid', fgColor=spec.fill)
            if spec.border is not None:
                cell.border = Border(**{
                    edge: (Side(style=style, color=colour) if colour
                           else Side(style=style))
                    for edge, (style, colour) in spec.border.items()})
            if spec.align is not None:
                cell.alignment = Alignment(**{
                    ('wrap_text' if key == 'wrap' else key): value
                    for key, value in spec.align.items()})
    for row1, col1, row2, col2 in doc.merges:
        sheet.merge_cells(start_row=row1, start_column=col1,
                          end_row=row2, end_column=col2)
    for letter, width in doc.widths.items():
        sheet.column_dimensions[letter].width = width
    if doc.freeze:
        sheet.freeze_panes = doc.freeze
    for col1, row1, col2, row2, negInk, posInk in doc.signRules:
        area = '{}{}:{}{}'.format(get_column_letter(col1), row1,
                                  get_column_letter(col2), row2)
        sheet.conditional_formatting.add(
            area, CellIsRule(operator='lessThan', formula=['0'],
                             font=Font(color=negInk)))
        sheet.conditional_formatting.add(
            area, CellIsRule(operator='greaterThan', formula=['0'],
                             font=Font(color=posInk)))


def roundSharesOneDp(exact) -> list:
    """Round shares to 1dp so they sum to exactly 100.0. Mirrors the page's
    roundSharesOneDp(); the two must agree or the export contradicts the UI."""
    units = [int(share * 10 + 1e-9) for share in exact]
    short = 1000 - sum(units)
    order = sorted(range(len(exact)),
                   key=lambda i: (-(exact[i] * 10 - units[i]), i))
    for n in range(max(short, 0)):
        if not order:
            break
        units[order[n % len(order)]] += 1
    return [unit / 10.0 for unit in units]


def donutBreakdown(items, key) -> list:
    """One doughnut's slices: share of what is attached, biggest first, each
    keeping the colour its name earns alphabetically. Mirrors the page's
    breakdown() exactly - see DONUT_PALETTE."""
    byValue, total = {}, 0.0
    for item in items:
        value = item.get(key)
        if value is None or value == '':
            value = '\u2014'
        byValue[value] = byValue.get(value, 0.0) + float(item.get('printedPct') or 0.0)
        total += float(item.get('printedPct') or 0.0)
    names = sorted(byValue)
    slot = {name: index % len(DONUT_PALETTE) for index, name in enumerate(names)}
    slices = [{'name': name, 'weight': byValue[name], 'slot': slot[name],
               'share': (byValue[name] / total) if total > 0 else 0.0}
              for name in names]
    slices.sort(key=lambda entry: (-entry['weight'], entry['name']))
    # printed shares close on 100.0 exactly, the way the page prints them
    printed = roundSharesOneDp([entry['share'] * 100 for entry in slices])
    for entry, pct in zip(slices, printed):
        entry['pct'] = pct
    return slices


def writeDonutCharts(book, sheet, model, firstRow: int) -> None:
    """The five composition doughnuts, under the implementation table.

    Native charts rather than pictures, so the figures stay live and the file
    stays small. Excel charts must read from cells, and those cells have no
    business on a sheet a client reads, so they go on a hidden sheet.
    """
    items = [item for group in model.get('groups', []) for item in group['items']]
    if not items:
        return
    data = book.create_sheet(_CHART_SHEET)
    data.sheet_state = 'hidden'

    sheet.cell(row=firstRow, column=1).value = 'Composition of the Implemented Model'
    sheet.cell(row=firstRow, column=1).font = Font(name=sheetDoc.SANS, size=12, bold=True,
                                                   color=_NAVY)
    sheet.cell(row=firstRow + 1, column=1).value = (
        'Share of allocation by product attribute.')
    sheet.cell(row=firstRow + 1, column=1).font = Font(name=sheetDoc.SANS, size=10,
                                                       color='5B6B7C')

    column = 1
    for index, (key, label) in enumerate(DONUT_DIMENSIONS):
        slices = donutBreakdown(items, key)
        if not slices:
            continue
        data.cell(row=1, column=column).value = label
        data.cell(row=1, column=column + 1).value = 'Share'
        for offset, entry in enumerate(slices, start=1):
            data.cell(row=1 + offset, column=column).value = entry['name']
            share = data.cell(row=1 + offset, column=column + 1)
            share.value = entry['pct'] / 100.0
            share.number_format = '0.0%'

        chart = DoughnutChart(holeSize=55)
        chart.title = label
        chart.height, chart.width = 7.4, 7.4
        chart.add_data(Reference(data, min_col=column + 1, min_row=1,
                                 max_row=1 + len(slices)), titles_from_data=True)
        chart.set_categories(Reference(data, min_col=column, min_row=2,
                                       max_row=1 + len(slices)))
        # one point per slice, in the palette the page uses
        series = chart.series[0]
        for offset, entry in enumerate(slices):
            point = DataPoint(idx=offset)
            point.graphicalProperties.solidFill = DONUT_PALETTE[entry['slot']]
            point.graphicalProperties.line.solidFill = 'FFFFFF'
            series.data_points.append(point)
        chart.dataLabels = None
        # a chart's text follows the theme's face unless told otherwise, and
        # the theme is Excel's: the title and legend name the house face
        # (openpyxl writes no chart-wide text properties, so each gets its own)
        for paragraph in chart.title.tx.rich.p:
            paragraph.pPr.defRPr.latin = DrawingFont(typeface=sheetDoc.SANS)
        chart.legend.txPr = RichText(p=[Paragraph(
            pPr=ParagraphProperties(defRPr=CharacterProperties(
                latin=DrawingFont(typeface=sheetDoc.SANS))),
            endParaRPr=CharacterProperties())])
        # laid out across the sheet, in the order the page shows them
        sheet.add_chart(chart, '{}{}'.format(
            get_column_letter(1 + index * 4), firstRow + 3))
        column += 2


def writeImplementationSheet(book, baseResult: dict, sleevesMap: dict,
                             autoCategories, mandateSize: float,
                             variant: str = None,
                             tacticalTilt: bool = False,
                             feeSchedule: str = None, feeLevel: str = None,
                             topAccountSize: float = None,
                             includeFees: bool = True,
                             volPremium: bool = False,
                             currency: str = None,
                             model: dict = None,
                             proposalId: str = None,
                             customFees: dict = None,
                             customFeesBy: str = None,
                             customFeesAt=None,
                             hedging: str = None) -> None:
    """Append the implementation sheet: the columns of ``implColumns``, in
    order, grouped by category with subtotals and a grand total.

    Presentation is decided by ``sheetDoc.buildImplementationDoc`` (D119);
    what this function still owns is Excel: creating the sheet, rendering
    the Doc onto it, and the doughnut charts beneath the table. The variant,
    schedule, level and tier ride in the Doc's preamble for the reasons D29,
    D51, D52 and D96 give; ``buildImplementationDoc`` keeps those words.

    With *includeFees* false the proposal does not show fees at all (D52):
    the fee columns and fee header rows are absent, and the model is built
    unpriced whatever schedule the scenario happens to remember.
    """
    if not includeFees:
        feeSchedule = None
    # A caller that has already built the model passes it in, so that what
    # the sheet prints and what the register records are the SAME model
    # rather than two builds a few microseconds apart (D69).
    if model is None:
        model = buildImplementationRows(baseResult, sleevesMap, autoCategories,
                                        mandateSize, variant, tacticalTilt,
                                        feeSchedule, feeLevel, topAccountSize,
                                        volPremium, currency, customFees, hedging=hedging)
    columns = implColumns(includeFees)
    sheet = book.create_sheet('Implementation')
    doc, headerRow, totalRow = buildImplementationDoc(
        model, columns, _WIDTHS,
        variant=variant, feeSchedule=feeSchedule, feeLevel=feeLevel,
        includeFees=includeFees, proposalId=proposalId,
        customFeesBy=customFeesBy, customFeesAt=customFeesAt)
    _renderDoc(sheet, doc)
    # a private-markets book's initial allocation, on the sheet after (D141)
    if model.get('initial'):
        writeInitialAllocationSheet(book, model, includeFees, proposalId)

    # the composition doughnuts, under the table the page draws them under
    writeDonutCharts(book, sheet, model, totalRow + 3)


def writeInitialAllocationSheet(book, model: dict, includeFees: bool = True,
                                proposalId: str = None):
    """The initial allocation against the long-term target, on a sheet of
    its own - decided by ``sheetDoc.buildInitialAllocationDoc`` (D141),
    rendered here. Only for a book that holds private markets."""
    sheet = book.create_sheet(INITIAL_SHEET)
    doc, _, _ = buildInitialAllocationDoc(model, includeFees, proposalId)
    _renderDoc(sheet, doc)
    return sheet


# --------------------------------------------------------------------- #
# The three sheets the analytics library used to lay out (D67).
#
# Each is written from the resolved payloads alone. The layout is not
# invented: it was read cell by cell off a workbook the engine produced, and
# the test suite compares what these functions emit against captured golden
# files so a change here cannot drift away from the house report unnoticed.
# --------------------------------------------------------------------- #

def writePortfoliosSheet(book, results, engineParity: bool = False):
    """The strategic allocation, one column per portfolio - decided by
    ``sheetDoc.buildPortfoliosDoc`` (D119), rendered here."""
    sheet = book.create_sheet('portfolios')
    _renderDoc(sheet, buildPortfoliosDoc(results, engineParity))
    return sheet


def writeRiskDashboardSheet(book, results, engineParity: bool = False):
    """Risk, one pair of columns per portfolio - decided by
    ``sheetDoc.buildRiskDoc`` (D119), rendered here, the stress block's
    red/green rule included: the Doc declares it once and the renderer
    projects it as the same ``CellIsRule`` as ever."""
    sheet = book.create_sheet('risk_dashboard')
    _renderDoc(sheet, buildRiskDoc(results, engineParity))
    return sheet


def writeAssumptionsSheet(book, assets, results=None, engineParity: bool = False):
    """The long-term estimates behind the analytics, one row per asset (D67)
    - decided by ``sheetDoc.buildAssumptionsDoc`` (D119), rendered here."""
    sheet = book.create_sheet('assumptions')
    _renderDoc(sheet, buildAssumptionsDoc(assets, results, engineParity))
    return sheet


CUSTOM_SHEET = 'Custom Allocation'


def writeCustomAllocationSheet(book, model, results):
    """A custom portfolio's allocation and what is said of it (D171) -
    decided by ``sheetDoc.buildCustomAllocationDoc``, rendered here, its
    notes beneath the table."""
    sheet = book.create_sheet(CUSTOM_SHEET)
    _renderDoc(sheet, buildCustomAllocationDoc(model, results, notes=True))
    return sheet


def writeWorkbook(basis, mandate, results, sleevesMap, autoCategories,
                  variant: str = None, tacticalTilt: bool = False,
                  feeSchedule: str = None, feeLevel: str = None,
                  includeFees: bool = True, volPremium: bool = False,
                  assets=None, engineParity: bool = False, model: dict = None,
                  proposalId: str = None, customFees: dict = None,
                  customFeesBy: str = None, customFeesAt=None) -> bytes:
    """The proposal workbook: four sheets, no analytics library (D67), and a
    fifth, ``Initial Allocation``, for a book that holds private markets
    (D141).

    ``portfolios``, ``risk_dashboard`` and ``assumptions`` reproduce what the
    engine's reporting object used to lay out; ``Implementation`` and
    ``Initial Allocation`` are the tool's own. *assets* is the per-asset estimate block for
    this basis, which the adapter supplies.

    *engineParity* restores the empty universe rows the library used to print
    (see ``_categoryOrder``). It exists for the golden test and should not be
    set by a caller producing a proposal.

    *proposalId* is the Proposal UID minted for this delivery (D75). It is
    written where a reader looks first (the Implementation sheet's first row),
    where a printed page shows it (every sheet's header) and where a program
    reads it (``dc:identifier``, see ``stampedProposalId``). Absent for a
    workbook that is not a delivery - the golden test, a unit test.

    A *model* whose custom sleeves move a category's weight away from the
    strategic allocation (``departs``, D170) is delivered WITHOUT it: the
    portfolios, the risk dashboard and the assumptions describe the strategic
    allocation, which this proposal no longer implements, so the workbook is
    the implementation alone.
    """
    book = Workbook()
    book.remove(book.active)                      # the writers name their own

    # A custom portfolio (D171) leads with its own allocation, its
    # comparisons beside it; there is no strategic allocation to describe.
    custom = bool(model and model.get('customPortfolio'))
    strategic = not (model and model.get('departs')) and not custom
    if custom:
        writeCustomAllocationSheet(book, model, results)
    if strategic:
        writePortfoliosSheet(book, results, engineParity)
        writeRiskDashboardSheet(book, results, engineParity)
        writeAssumptionsSheet(book, assets, results, engineParity)
    writeImplementationSheet(book, results[0] if results else None, sleevesMap, autoCategories,
                             mandate.mandateSize, variant, tacticalTilt,
                             feeSchedule, feeLevel, mandate.topAccountSize,
                             includeFees, volPremium, basis.currency,
                             model=model, proposalId=proposalId,
                             customFees=customFees, customFeesBy=customFeesBy,
                             customFeesAt=customFeesAt, hedging=basis.hedging)

    # Enhancements that add nothing to the grid and cost nothing to read: a
    # coloured tab per sheet, a sensible print setup, and the proposal's own
    # identity in the file's properties.
    # locked unless an admin has switched the lock off (D272)
    locked = _exportLock.locked()
    for name in book.sheetnames:
        sheet = book[name]
        # the figures are ours; the presentation is the reader's (D98). Every
        # sheet, the hidden chart data included - editing that would leave the
        # doughnuts disagreeing with the table they were drawn from.
        if locked:
            protectSheet(sheet)
        sheet.sheet_properties.tabColor = _NAVY
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.print_title_rows = '1:1'
        if proposalId:
            sheet.oddHeader.right.text = 'Proposal UID ' + proposalId
    book.properties.title = 'PMG Proposal - {} {}'.format(basis.currency, basis.hedging)
    book.properties.creator = 'PMG Proposal Tool'
    book.properties.description = (
        'Strategic allocation, risk dashboard, long-term estimates and the '
        'implemented model.' if strategic
        else 'A custom portfolio\'s allocation and the implemented model.' if custom
        else 'The implemented model.')
    if proposalId:
        book.properties.title = 'PMG Proposal {} - {} {}'.format(
            proposalId, basis.currency, basis.hedging)
        book.properties.identifier = proposalId
        book.properties.keywords = proposalId

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def stampedProposalId(content: bytes):
    """The Proposal UID a workbook was written with, or None.

    Read from the file's own properties (``dc:identifier``) without opening a
    sheet, so it costs a zip entry rather than a load. None for bytes that are
    not a workbook, or a workbook written with no UID. The register compares
    this with the id it is about to record, and refuses a mismatch (D75).
    """
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            core = archive.read('docProps/core.xml')
    except (zipfile.BadZipFile, KeyError, ValueError):
        return None
    try:
        root = ElementTree.fromstring(core)
    except ElementTree.ParseError:
        return None
    node = root.find('{http://purl.org/dc/elements/1.1/}identifier')
    text = (node.text or '').strip() if node is not None else ''
    return text or None


#: The name this had while it was only the fixtures adapter's writer. It is
#: every adapter's writer now; the old name stays so nothing has to change at
#: once.
writeFixturesWorkbook = writeWorkbook
