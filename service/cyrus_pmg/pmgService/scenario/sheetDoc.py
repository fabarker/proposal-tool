"""The report as data - every layout and styling decision, no openpyxl (D119).

Phase 1 of the PowerPoint export plan (proposals/powerpoint-export-plan.html):
each of the workbook's four sheets is built here as a ``SheetDoc`` - rows of
cells carrying values, number-format strings and neutral style attributes -
and ``workbook.py`` renders those Docs onto openpyxl sheets. The renderer is
mechanical; this module is where the report IS decided, once, so a second
renderer (the deck) reads the same decisions rather than reimplementing them.

The one hard rule, pinned by a test: nothing in this module imports openpyxl
or any other file format. A style here is a dict of plain values - face,
points, bold, hex ink, hex fill, border kinds, alignment words - that each
renderer maps to its own classes.

The builders are transcriptions of the writers they replace, comment for
comment where the comment explains a decision. The golden workbook test
(``compareSheets``) held every cell of three sheets steady through the move;
the production styling tests held the fourth.
"""

from __future__ import annotations

import datetime
from decimal import Decimal, ROUND_HALF_UP

from . import fees
from . import portfolio_weights as pw
from .fontMetrics import METRICS as _METRICS

# House palette from the existing report (spec 14.3). The UI navy differs by
# design - open item 2 keeps each surface on its own until the theme decision.
NAVY = '0F243E'
HEADER_NAVY = '092532'
SUBHEAD_NAVY = '092539'           # the bold section labels on the risk sheet
BAND = 'D3DDEA'
WHITE = 'FFFFFF'
BLACK = '000000'
#: the initial allocation's own colours (D136): a deep teal against the house
#: navy, so a long-term figure and its initial one are never mistaken
INITIAL_HEAD = '0B5345'
#: the initial columns' grounds, a band's and a line's: the teal washed
#: 40% further toward white than D136's D5ECE4 and EAF5F1, so it reads as a
#: lighter, more transparent shade on the slide and the sheet alike (D147)
INITIAL_BAND = 'E6F4EF'
INITIAL_TINT = 'F2F9F7'
BREACH_FILL = 'FDE8E8'            # a position below its product's minimum
BREACH_INK = '9B1C1C'
PREMIA_LOW = 'C00000'             # assumptions: the low end of a range, red
PREMIA_HIGH = '039644'            # ...and the high end, green
HEADING_INK = '092C61'            # a category heading's ink (D79)
#: the stress rule's inks: red below zero, green above (the report's own)
STRESS_NEG = '9C0006'
STRESS_POS = '006100'

# Border kinds, as (style, colour) pairs a renderer turns into its own edges.
DOTTED = ('dotted', 'A9A9A9')
THIN = ('thin', None)
#: the rule that closes a table: solid, thin, black (D78)
BLACK_THIN = ('thin', '000000')
#: the heavier rule that brackets the strategic table (D79)
BLACK_THICK = ('thick', '000000')
#: the rule that parts the navy metric bars on the allocation table (D127)
WHITE_THICK = ('thick', WHITE)
#: the vertical rule between portfolios on the risk table: the dotted grey
#: that parts its blocks across (D137; D130 drew it thin, light silver)
DIVIDER = DOTTED
HAIR = ('hair', None)

# The house faces (D125). The builders below write the faces the library's
# workbook was set in - the golden comparison holds them cell for cell - and
# a delivered proposal is then re-set in the firm's own: GS Sans for the
# report's text, GS Sans Condensed wherever the workbook used a narrow face.
SANS = 'GS Sans'
SANS_LIGHT = 'GS Sans Light'
CONDENSED = 'GS Sans Condensed'
HOUSE_FACES = {'Calibri': SANS, 'Calibri Light': SANS_LIGHT, 'Grotesque': SANS,
               'Arial': SANS, 'Aptos Narrow': CONDENSED}


def _metricsKey(face: str, bold: bool) -> str:
    key = '{}|{}'.format(face, 'b' if bold else 'r')
    if key in _METRICS:
        return key
    # every delivered Doc is in the house faces (houseFaces), so this is a
    # face nothing measured; GS Sans stands in for its widths
    return '{}|{}'.format(SANS, 'b' if bold else 'r')


def textWidth(text: str, face: str, bold: bool, size: float) -> float:
    """*text*'s advance width in points, set in *face* at *size*, from the
    metrics measured off the very font files the deck embeds (D125)."""
    widths = _METRICS[_metricsKey(face, bold)]['widths']
    fallback = widths.get('n', 500)
    return sum(widths.get(ch, fallback) for ch in text) * size / 1000.0


def _excelCharacters(cell) -> float:
    """The Excel width, in characters, that *cell*'s text needs on one line:
    measured in its own face and converted to Excel's unit, the Normal
    style's digit - Calibri 11, 7px (D125) - less a cell's padding; an Excel
    indent level is about 9px."""
    font = cell.font or {}
    pixels = (textWidth(renderNumber(cell.value, cell.fmt), font.get('name', SANS),
                        bool(font.get('bold')), font.get('size', 11)) * 96 / 72
              + ((cell.align or {}).get('indent') or 0) * 9)
    return (pixels + 1) / 7.0


def _atLeast(floor: float, need: float) -> float:
    return floor if need <= floor else float(int(need) + 1)


def excelLabelWidth(doc, floor: float) -> float:
    """Column A's width in Excel characters: *floor*, or wider if a label
    that shares its row with a figure or a head would otherwise be cut off
    by it (D130). A label with nothing beside it may run on into the empty
    cells, as Excel lets it, and is not counted."""
    need = 0.0
    for row in doc.rows.values():
        label = row.cells.get(1)
        if label is None or label.value in (None, '') or not label.font:
            continue
        if all(cell.value in (None, '') for column, cell in row.cells.items() if column > 1):
            continue
        need = max(need, _excelCharacters(label))
    return _atLeast(floor, need)


def excelColumnWidth(doc, column: int, floor: float, fromRow: int = 1) -> float:
    """One column's width in Excel characters: *floor*, or wider if any of
    its cells from *fromRow* down - a header, a name, a figure - would be cut
    off by its neighbour (D132). Wrapping cells may take more lines instead,
    and are not counted."""
    need = 0.0
    for index, row in doc.rows.items():
        cell = row.cells.get(column)
        if (index < fromRow or cell is None or cell.value in (None, '')
                or not cell.font or (cell.align or {}).get('wrap')):
            continue
        need = max(need, _excelCharacters(cell))
    return _atLeast(floor, need)


def columnLetter(index: int) -> str:
    """1 -> A, 27 -> AA. Local so the module needs no spreadsheet library."""
    letters = ''
    while index > 0:
        index, rem = divmod(index - 1, 26)
        letters = chr(ord('A') + rem) + letters
    return letters


class Cell:
    """One cell's value and the style attributes the writer would set.

    Every field is optional and None means "the writer did not touch this
    attribute" - which a renderer must honour by not touching it either, so
    an untouched cell keeps the format's own defaults exactly as today.
    """

    __slots__ = ('value', 'fmt', 'font', 'fill', 'border', 'align')

    def __init__(self, value=None, fmt=None, font=None, fill=None,
                 border=None, align=None):
        self.value = value
        self.fmt = fmt              # a number-format string, e.g. '0.0%'
        self.font = font            # {'name','size','bold','color','underline'} - set keys only
        self.fill = fill            # solid fill, hex
        self.border = border        # {'top': (style, colour), 'bottom': ...}
        self.align = align          # {'horizontal','vertical','indent','wrap'}


class Row:
    __slots__ = ('cells', 'height')

    def __init__(self):
        self.cells = {}             # column (1-based) -> Cell
        self.height = None

    def cell(self, column: int) -> Cell:
        found = self.cells.get(column)
        if found is None:
            found = self.cells[column] = Cell()
        return found


class SheetDoc:
    """One sheet, decided: rows of cells, merges, widths, the freeze line,
    and the sign rules a renderer projects as conditional formatting or as
    resolved ink. ``sections`` marks the rows a paginator may break above."""

    __slots__ = ('name', 'rows', 'merges', 'widths', 'freeze', 'signRules',
                 'sections')

    def __init__(self, name: str):
        self.name = name
        self.rows = {}              # row (1-based) -> Row
        self.merges = []            # (row1, col1, row2, col2)
        self.widths = {}            # column letter -> width (Excel characters)
        self.freeze = None          # e.g. 'B2'
        self.signRules = []         # (col1, row1, col2, row2, negInk, posInk)
        self.sections = set()       # row numbers a page may start at

    def row(self, index: int) -> Row:
        found = self.rows.get(index)
        if found is None:
            found = self.rows[index] = Row()
        return found

    def cell(self, row: int, column: int) -> Cell:
        return self.row(row).cell(column)

    def maxRow(self) -> int:
        return max(self.rows) if self.rows else 0


# --------------------------------------------------------------------- #
# Shared row-order helpers (moved verbatim from workbook.py).
# --------------------------------------------------------------------- #

def _categoryOrder(results, engineParity: bool = False):
    """Every category in the SUPPLIED UNIVERSE'S order, unioned with anything
    the payloads add; within one, its assets in the order the page's table
    lists them - first seen across the portfolios, the proposed one first
    (D284).

    The universe leads rather than the payloads so that columns line up: a
    category one book holds and another does not still gets its row, and the
    book without it prints a zero against the book with it. That is the
    report's zero-fill convention (D13) and it is what makes two portfolios
    comparable row by row.

    A category no column holds AT ALL is a different thing, and it is dropped
    (D68). *engineParity* keeps the empty rows, which is how the analytics
    library laid the sheet out; the golden test uses it and nothing else
    should - workbook.py says the rest.
    """
    order, assets = [], {}
    for _, reportingName, category in pw.ASSET_METADATA:
        if category not in order:
            order.append(category)
            assets[category] = []
        if reportingName not in assets[category]:
            assets[category].append(reportingName)
    for result in results:
        for category in result['categories']:
            if category['name'] not in order:
                order.append(category['name'])
                assets[category['name']] = []
            for asset in category['assets']:
                if asset['reportingName'] not in assets[category['name']]:
                    assets[category['name']].append(asset['reportingName'])
    if engineParity:
        return order, assets

    # Within a category, the assets in the order the page's table lists them
    # (D284): first seen across the portfolios, the proposed one first, as
    # the payloads give them - the universe's own list only for the rest.
    for category in order:
        seen = []
        for result in results:
            for held in result['categories']:
                if held['name'] != category:
                    continue
                for asset in held['assets']:
                    if asset['reportingName'] not in seen:
                        seen.append(asset['reportingName'])
        assets[category] = seen + [name for name in assets[category] if name not in seen]

    # Keep a row only where SOME column carries weight (D68).
    kept, keptAssets = [], {}
    for category in order:
        live = [name for name in assets[category]
                if any(_weight(result, category, name) for result in results)]
        if not live and not any(_weight(result, category) for result in results):
            continue
        kept.append(category)
        keptAssets[category] = live
    return kept, keptAssets


def _weight(result, categoryName, assetName=None):
    """The weight a column carries. Absent means zero, not blank: the whole
    asset set is padded, which is what lets columns with different holdings
    line up row for row (D13)."""
    for category in result['categories']:
        if category['name'] != categoryName:
            continue
        if assetName is None:
            return category['weightPct']
        for asset in category['assets']:
            if asset['reportingName'] == assetName:
                return asset['weightPct']
        return 0.0
    return 0.0


def _asDate(value):
    """An ISO date string as a datetime, so ``mmm-yy`` has something to format."""
    if isinstance(value, datetime.datetime):
        return value
    try:
        return datetime.datetime.strptime(str(value)[:10], '%Y-%m-%d')
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------- #
# portfolios
# --------------------------------------------------------------------- #

def houseFaces(doc: SheetDoc) -> SheetDoc:
    """Re-set *doc* in the house faces, in place. GS Sans Light has no bold
    of its own, so a bold Light cell takes GS Sans Bold rather than letting
    Office embolden the Light."""
    for row in doc.rows.values():
        for cell in row.cells.values():
            font = cell.font
            face = HOUSE_FACES.get(font.get('name')) if font else None
            if face is None:
                continue
            if face == SANS_LIGHT and font.get('bold'):
                face = SANS
            cell.font = dict(font, name=face)        # fonts are shared dicts
    return doc


#: the allocation table's one face and size in a delivered proposal (D127)
ALLOCATION_FONT = {'name': SANS, 'size': 11}
#: the line under Estimated Mean Return that says what it assumes (D127)
RISK_FREE_LINE = 'with 2.5% Risk Free Rate'


def _styleAllocationRow(doc, columns, row, font, fill=WHITE, fmt=None, rule=None,
                        vertical='center') -> None:
    """One row of an allocation table *columns* figures wide: every row is
    16pt, a label left in column A and figures right, set in four, beside
    it."""
    doc.row(row).height = 16
    for index in range(1, columns + 2):
        cell = doc.cell(row, index)
        cell.font = font
        cell.fill = fill
        if rule is not None:
            cell.border = rule
        if index == 1:
            cell.align = {'horizontal': 'left', 'vertical': vertical}
        else:
            cell.align = {'horizontal': 'right', 'vertical': vertical, 'indent': 4}
            if fmt:
                cell.fmt = fmt


def _styleAllocationNames(doc, columns, font) -> None:
    """The names, bold and centred over a thick rule; a long name takes the
    row's second line rather than being cut off by its neighbour (D125)."""
    _styleAllocationRow(doc, columns, 1, font, rule={'bottom': BLACK_THICK})
    doc.row(1).height = 37
    doc.cell(1, 1).align = {'vertical': 'center'}
    for index in range(2, columns + 2):
        doc.cell(1, index).align = {'horizontal': 'center', 'vertical': 'center',
                                    'wrap': True}


def _allocationTotal(doc, columns, row, font) -> None:
    """TOTAL closes the table under a thick rule, the one row set to the
    bottom."""
    doc.cell(row, 1).value = 'TOTAL'
    for index in range(2, columns + 2):
        doc.cell(row, index).value = 1.0
    _styleAllocationRow(doc, columns, row, font, fmt='0.0%', rule={'top': BLACK_THICK},
                        vertical='bottom')
    doc.cell(row, 1).align = {'vertical': 'bottom'}


def _allocationFonts():
    """The allocation tables' faces: (plain, header, heading, metric)."""
    plain = dict(ALLOCATION_FONT, color=BLACK)
    return (plain, dict(plain, bold=True), dict(ALLOCATION_FONT, bold=True, color=NAVY),
            dict(ALLOCATION_FONT, color=WHITE))


def buildPortfoliosDoc(results, engineParity: bool = False) -> SheetDoc:
    """The strategic allocation, one column per portfolio.

    Note the scale asymmetry, which is the report's own: a CATEGORY row is a
    fraction formatted ``0.0%``, an ASSET row is already x100 and formatted
    ``0.0``. They print identically and store differently.

    A delivered proposal is dressed to the house table spec (D127);
    *engineParity* keeps the library's own dress, which is what the golden
    workbook was captured with."""
    if engineParity:
        return _libraryPortfoliosDoc(results)
    doc = SheetDoc('portfolios')
    columns = len(results)
    plain, header, heading, metric = _allocationFonts()

    for index, result in enumerate(results, start=2):
        doc.cell(1, index).value = result['name']
    _styleAllocationNames(doc, columns, header)

    # each asset class on the blue band, parted from the one above by a thin
    # rule; the first needs none, sitting on the header's thick one
    row = 1
    order, assets = _categoryOrder(results)
    for position, categoryName in enumerate(order):
        row += 1
        doc.sections.add(row)
        doc.cell(row, 1).value = categoryName
        for index, r in enumerate(results, start=2):
            w = _weight(r, categoryName)
            doc.cell(row, index).value = None if w is None else w / 100.0
        _styleAllocationRow(doc, columns, row, heading, BAND, '0.0%',
                            rule={'top': BLACK_THIN} if position else None)
        for assetName in assets[categoryName]:
            row += 1
            doc.cell(row, 1).value = '  ' + assetName
            for index, r in enumerate(results, start=2):
                w = _weight(r, categoryName, assetName)
                doc.cell(row, index).value = None if w is None else w
            _styleAllocationRow(doc, columns, row, plain, fmt='0.0')
    row += 1
    _allocationTotal(doc, columns, row, heading)

    # the metrics as one navy block straight under TOTAL. The mean return's
    # label runs to a second line that names the risk-free rate its figures
    # sit on; thick white rules part the three metrics inside the block.
    for label, field, fmt, rule in (
            ('Estimated Mean Return', None, '0.0%', None),
            (RISK_FREE_LINE, 'estimatedReturnPct', '0.0%', None),
            ('Sharpe Ratio', 'sharpe', '0.00', {'top': WHITE_THICK}),
            ('Volatility', 'volatilityPct', '0.0%', {'top': WHITE_THICK})):
        row += 1
        doc.cell(row, 1).value = label
        if field:
            scale = 100.0 if fmt == '0.0%' else 1.0
            for index, r in enumerate(results, start=2):
                doc.cell(row, index).value = r['metrics'][field] / scale
        _styleAllocationRow(doc, columns, row, metric, NAVY, fmt, rule=rule)
        if label == RISK_FREE_LINE:
            doc.cell(row, 1).align['indent'] = 1

    # the spec's 34 holds every name the universe has today; a longer one
    # widens it rather than being cut off by its figures (D130)
    doc.widths['A'] = excelLabelWidth(doc, 34)
    for index in range(2, columns + 2):
        doc.widths[columnLetter(index)] = 19
    doc.freeze = 'B2'                                          # enhancement
    return doc


# --------------------------------------------------------------------- #
# a custom portfolio's allocation (D171)
# --------------------------------------------------------------------- #

#: what a custom portfolio's column is headed
CUSTOM_COLUMN = 'Custom portfolio'


def customLines(model) -> list:
    """The custom portfolio's lines as delivered: ``[(line, weightPct,
    [(assetClass, weightPct)])]``, from the printed weights, each line's
    asset classes in the order its products first carry them."""
    out = []
    for group in model['groups']:
        classes, order = {}, []
        for item in group['items']:
            name = item.get('assetClass') or ''
            if name not in classes:
                classes[name] = 0.0
                order.append(name)
            classes[name] += float(item.get('printedPct') or 0.0)
        weight = sum(float(item.get('printedPct') or 0.0) for item in group['items'])
        if weight:
            out.append((group['category'], weight, [(n, classes[n]) for n in order]))
    return out


def customNotes(model) -> list:
    """What the files say of a custom portfolio, beneath its allocation: how
    it was built, what its figures are and are not, and who approved it."""
    custom = model['customPortfolio']
    figures = custom.get('figures') or {}
    notes = ['Built product by product with the {} risk profile{}.'.format(
        custom['profileLabel'], ' by ' + custom['builtBy'] if custom.get('builtBy') else '')]
    if custom.get('approvedBy'):
        notes.append('Approved by {}{}, outside the profile\'s usual range.'.format(
            custom['approvedBy'], ' on ' + custom['approvedAt'][:10] if custom.get('approvedAt') else ''))
    if figures.get('estimatedReturnPct') is not None:
        notes.append('Nobody analysed this mix. Its mean return is the long-term estimates weighted '
                     'by its categories; its volatility is indicative, {} analysed figure scaled, '
                     'and at most {:.1f}%. It has no Sharpe ratio, stress tests or risk '
                     'dashboard.'.format(
                         (custom.get('anchorName') + '\'s') if custom.get('anchorName') else 'the profile\'s',
                         figures.get('volatilityLimitPct') or 0.0))
    return notes


def _customLineOrder(lines, others, custom) -> list:
    """Every line either the custom portfolio or a comparison holds, in the
    order the rules give the lines."""
    order = [name for name, _, _ in lines]
    for weights in others:
        for name in weights:
            if name not in order and weights[name]:
                order.append(name)
    rank = {name: i for i, name in enumerate(custom.get('order') or [])}
    order.sort(key=lambda name: rank.get(name, len(rank)))
    return order


def _customMetrics(doc, columns, row, results, figures, font) -> int:
    """The metrics block under TOTAL; returns its last row. The custom
    column's figures are estimates and say so in their label; it has no
    Sharpe ratio to give."""
    estimate = figures.get('estimatedReturnPct')
    volatility = figures.get('volatilityPct')
    for label, field, mine, fmt, rule in (
            ('Estimated Mean Return', None, None, '0.0%', None),
            (RISK_FREE_LINE, 'estimatedReturnPct', estimate, '0.0%', None),
            ('Sharpe Ratio', 'sharpe', None, '0.00', {'top': WHITE_THICK}),
            ('Volatility (custom: indicative)', 'volatilityPct', volatility, '0.0%',
             {'top': WHITE_THICK})):
        row += 1
        doc.cell(row, 1).value = label
        if field:
            scale = 100.0 if fmt == '0.0%' else 1.0
            doc.cell(row, 2).value = None if mine is None else mine / scale
            for index, r in enumerate(results, start=3):
                doc.cell(row, index).value = r['metrics'][field] / scale
        _styleAllocationRow(doc, columns, row, font, NAVY, fmt, rule=rule)
        if label == RISK_FREE_LINE:
            doc.cell(row, 1).align['indent'] = 1
    return row


def buildCustomAllocationDoc(model, results, notes: bool = False) -> SheetDoc:
    """A custom portfolio's allocation (D171), dressed as the strategic one
    is (D127): its own column first, by category, each category's asset
    classes beneath it as its products carry them; then each strategic
    portfolio set beside it on the allocation step, by category, with its
    analysed figures. The comparisons' asset rows are another taxonomy, so
    they print no figure against the custom portfolio's asset classes.

    Named ``portfolios`` so the deck dresses it as it dresses that table.
    The comparisons' weights by line and the lines' order come with the
    model (``customPortfolio.compared`` and ``order``), worked out where the
    rules are. *notes* puts ``customNotes`` beneath the table, as the sheet
    has them; the deck carries them as the slide's footnotes instead."""
    doc = SheetDoc('portfolios')
    custom = model['customPortfolio']
    figures = custom.get('figures') or {}
    lines = customLines(model)
    columns = 1 + len(results)
    plain, header, heading, metric = _allocationFonts()
    others = list(custom.get('compared') or [{} for _ in results])
    order = _customLineOrder(lines, others, custom)
    byLine = {name: (weight, classes) for name, weight, classes in lines}

    doc.cell(1, 2).value = '{} ({} risk profile)'.format(CUSTOM_COLUMN, custom['profileLabel'])
    for index, result in enumerate(results, start=3):
        doc.cell(1, index).value = result['name']
    _styleAllocationNames(doc, columns, header)

    row = 1
    for position, name in enumerate(order):
        row += 1
        doc.sections.add(row)
        doc.cell(row, 1).value = name
        doc.cell(row, 2).value = byLine.get(name, (0.0, []))[0] / 100.0
        for index, weights in enumerate(others, start=3):
            doc.cell(row, index).value = weights.get(name, 0.0) / 100.0
        _styleAllocationRow(doc, columns, row, heading, BAND, '0.0%',
                            rule={'top': BLACK_THIN} if position else None)
        for assetName, weight in byLine.get(name, (0.0, []))[1]:
            row += 1
            doc.cell(row, 1).value = '  ' + assetName
            doc.cell(row, 2).value = weight
            _styleAllocationRow(doc, columns, row, plain, fmt='0.0')
    row += 1
    _allocationTotal(doc, columns, row, heading)
    row = _customMetrics(doc, columns, row, results, figures, metric)

    # the label column fits the table's labels; the notes, set after it is
    # measured, run on across the columns beside them
    doc.widths['A'] = excelLabelWidth(doc, 34)
    for index in range(2, columns + 2):
        doc.widths[columnLetter(index)] = 19 if index > 2 else 24
    doc.freeze = 'B2'
    if notes:
        row += 1
        for note in customNotes(model):
            row += 1
            doc.cell(row, 1).value = note
            doc.cell(row, 1).font = dict(ALLOCATION_FONT, size=10, italic=True, color=BLACK)
            doc.cell(row, 1).align = {'horizontal': 'left', 'vertical': 'center'}
    return doc


def _libraryPortfoliosDoc(results) -> SheetDoc:
    """The strategic allocation as the analytics library laid it out: blue
    bands, dotted rules and hairline spacers between the metric bands, in its
    own faces. Only the golden comparison asks for it (``engineParity``)."""
    doc = SheetDoc('portfolios')
    light = {'name': 'Calibri Light', 'size': 12.5}
    spacerFont = {'name': 'Arial', 'size': 12.5}
    metricFont = {'name': 'Calibri', 'size': 12.5, 'color': WHITE}
    right = {'horizontal': 'right', 'vertical': 'center', 'indent': 4}
    columns = len(results)

    def style(row, font, fill=WHITE, fmt=None, border=None, height=None,
              labelAlign='left', vertical='center'):
        if height is not None:
            doc.row(row).height = height
        for index in range(1, columns + 2):
            cell = doc.cell(row, index)
            cell.font = font
            cell.fill = fill
            if border is not None:
                cell.border = border
            if index == 1:
                cell.align = {'horizontal': labelAlign, 'vertical': vertical}
            else:
                cell.align = (right if vertical
                              else {'horizontal': 'right', 'indent': 4})
                if fmt:
                    cell.fmt = fmt

    row = 1
    for index, result in enumerate(results, start=2):
        doc.cell(row, index).value = result['name']
    style(1, light, border={'bottom': DOTTED}, height=37, labelAlign=None)
    for index in range(2, columns + 2):
        doc.cell(1, index).align = {'horizontal': 'center', 'vertical': 'center'}

    order, assets = _categoryOrder(results, engineParity=True)
    for categoryName in order:
        row += 1
        doc.sections.add(row)
        doc.cell(row, 1).value = categoryName
        for index, r in enumerate(results, start=2):
            w = _weight(r, categoryName)
            doc.cell(row, index).value = None if w is None else w / 100.0
        style(row, light, BAND, '0.0%', height=17)
        for assetName in assets[categoryName]:
            row += 1
            doc.cell(row, 1).value = '  ' + assetName
            for index, r in enumerate(results, start=2):
                w = _weight(r, categoryName, assetName)
                doc.cell(row, index).value = None if w is None else w
            style(row, light, fmt='0.0', height=17)

    row += 1
    doc.cell(row, 1).value = 'TOTAL'
    for index in range(2, columns + 2):
        doc.cell(row, index).value = 1.0
    style(row, light, fmt='0.0%', border={'top': DOTTED}, height=23,
          labelAlign=None, vertical=None)

    for label, field, fmt in (('Estimated Mean Return', 'estimatedReturnPct', '0.0%'),
                              ('Sharpe Ratio', 'sharpe', '0.00'),
                              ('Volatility', 'volatilityPct', '0.0%')):
        if label != 'Sharpe Ratio':
            # a hairline spacer above the return and the volatility bands -
            # but not above the Sharpe ratio, which is how the report has it
            row += 1
            for index in range(2, columns + 2):
                doc.cell(row, index).value = 0
            style(row, spacerFont, height=3, labelAlign=None, vertical=None)
            for index in range(2, columns + 2):
                doc.cell(row, index).align = {}
                doc.cell(row, index).fmt = 'General'
        scale = 100.0 if fmt == '0.0%' else 1.0
        row += 1
        doc.cell(row, 1).value = label
        for index, r in enumerate(results, start=2):
            doc.cell(row, index).value = r['metrics'][field] / scale
        style(row, metricFont, NAVY, fmt, height=23, labelAlign=None)
        doc.cell(row, 1).fmt = '0.0%'

    doc.widths['A'] = 40
    for index in range(2, columns + 2):
        doc.widths[columnLetter(index)] = 18
    doc.freeze = 'B2'                                          # enhancement
    return doc


# --------------------------------------------------------------------- #
# risk_dashboard
# --------------------------------------------------------------------- #

class _RiskSheet:
    """Writes the risk sheet row by row: one PAIR of columns per portfolio,
    nominal and real, merged on the summary rows. *row* is the last row
    written; *bands* the navy ones the portfolio rules stay off."""

    def __init__(self, results, engineParity):
        self.doc = SheetDoc('risk_dashboard')
        self.results = results
        self.engineParity = engineParity
        self.columns = len(results)
        self.span = self.columns * 2
        self.row = 1
        self.bands = set()
        # The library set this sheet in Aptos Narrow; a delivered proposal
        # sets it in the house body face, GS Sans, rather than the condensed
        # one (D128).
        face = 'Aptos Narrow' if engineParity else SANS
        self.narrow = {'name': face, 'size': 12}
        # The category and metric labels take the strategic sheet's heading
        # ink (D80), in this sheet's own face. The LABEL only.
        self.headingFont = self.narrow if engineParity else {'name': face, 'size': 12,
                                                             'bold': True, 'color': HEADING_INK}
        self.onNavy = {'name': face, 'size': 12, 'color': WHITE}
        self.section = {'name': face, 'size': 12, 'bold': True, 'color': SUBHEAD_NAVY}
        self.centre = {'horizontal': 'center'}

    def paint(self, row, font, fill=WHITE, fmt=None, height=16, labelAlign=None,
              border=None, vertical=None, indent=0) -> None:
        self.doc.row(row).height = height
        for index in range(1, self.span + 2):
            cell = self.doc.cell(row, index)
            cell.font = font
            cell.fill = fill
            if border is not None:
                cell.border = border
            if index == 1:
                cell.align = {'horizontal': labelAlign, 'vertical': vertical,
                              'indent': indent}
            else:
                cell.align = ({'horizontal': 'center', 'vertical': vertical}
                              if vertical else self.centre)
                if fmt:
                    cell.fmt = fmt

    def merge(self, row) -> None:
        for column in range(self.columns):
            first = 2 + column * 2
            self.doc.merges.append((row, first, row, first + 1))

    def header(self) -> None:
        for index, result in enumerate(self.results):
            self.doc.cell(1, 2 + index * 2).value = result['name']
        # Every row of this table is 16 high on request (D78). engineParity
        # restores the library's three taller ones for the golden comparison.
        self.paint(1, self.onNavy, HEADER_NAVY, height=35 if self.engineParity else 16,
                   vertical='center')
        self.merge(1)

    def allocation(self) -> None:
        order, _ = _categoryOrder(self.results, self.engineParity)
        for categoryName in order:
            self.row += 1
            row = self.row
            self.doc.cell(row, 1).value = categoryName
            for index, result in enumerate(self.results):
                weight = _weight(result, categoryName)
                self.doc.cell(row, 2 + index * 2).value = (None if weight is None
                                                           else weight / 100.0)
            self.paint(row, self.narrow, fmt='0.0%',
                       height=20 if self.engineParity and row == 2 else 16)
            self.doc.cell(row, 1).font = self.headingFont
            self.merge(row)

    def metrics(self) -> None:
        # The library's four unlabelled rows print "0.0%" against a blank
        # label; they go in production (D68) and engineParity restores them.
        metrics = [('Estimated Mean Return', 'estimatedReturnPct', '0.0%'),
                   ('Sharpe Ratio', 'sharpe', '0.00'),
                   ('Volatility', 'volatilityPct', '0.0%')]
        if self.engineParity:
            metrics = ([(None, None, None)] * 2 + metrics[:2]
                       + [(None, None, None)] * 2 + metrics[2:])
        for label, field, fmt in metrics:
            self.row += 1
            row = self.row
            if label is None:
                for index in range(self.columns):
                    self.doc.cell(row, 2 + index * 2).value = 0
                self.paint(row, self.narrow, fmt='0.0%')
            else:
                scale = 100.0 if fmt == '0.0%' else 1.0
                self.doc.cell(row, 1).value = label
                for index, result in enumerate(self.results):
                    self.doc.cell(row, 2 + index * 2).value = result['metrics'][field] / scale
                self.paint(row, self.narrow, fmt=fmt,
                           border={'top': DOTTED} if field == 'estimatedReturnPct' else None)
                self.doc.cell(row, 1).font = self.headingFont
            self.merge(row)

    def band(self, title) -> None:
        self.row += 1
        self.bands.add(self.row)
        self.doc.sections.add(self.row)
        self.doc.cell(self.row, 1).value = title
        self.paint(self.row, self.onNavy, HEADER_NAVY, vertical='center')

    def subhead(self, title, heads=False) -> None:
        self.row += 1
        row = self.row
        self.doc.sections.add(row)
        self.doc.cell(row, 1).value = title
        if heads:
            for index in range(self.columns):
                self.doc.cell(row, 2 + index * 2).value = 'Nominal'
                self.doc.cell(row, 3 + index * 2).value = 'Real'
        self.paint(row, self.section, border={'top': DOTTED})
        # the Nominal / Real heads are underlined in a delivered proposal (D129)
        headFont = (self.narrow if self.engineParity or not heads
                    else dict(self.narrow, underline='single'))
        for index in range(2, self.span + 2):
            self.doc.cell(row, index).font = headFont

    def pairs(self, entries, read, indent='  ') -> None:
        """A row per entry, each portfolio's nominal and real figure as
        *read* gives them."""
        for entry in entries:
            self.row += 1
            row = self.row
            self.doc.cell(row, 1).value = indent + entry
            for index, result in enumerate(self.results):
                nominal, real = read(result, entry)
                self.doc.cell(row, 2 + index * 2).value = nominal
                self.doc.cell(row, 3 + index * 2).value = real
            # the report gives the first stress row a taller band and the
            # rest a plain one; nothing else on the sheet varies
            self.paint(row, self.narrow, fmt='0.0%', labelAlign='left', indent=1,
                       height=20 if self.engineParity and row == 18 else 16)

    def divideByPortfolio(self) -> None:
        """A rule between one portfolio's pair and the next, down the whole
        table but never across a navy row - the header and the band - and
        never between a portfolio's own Nominal and Real (D130). Drawn as the
        dotted grey that parts the blocks across, so the table's rules read
        as one set (D137; D130's was a thin light silver). Stated on both
        cells either side, and on a merged pair's first cell too, because
        Excel and PowerPoint both read a merged cell's edges from there."""
        merged = {(r, c) for r, c, _, _ in self.doc.merges}
        for r in sorted(self.doc.rows):
            if r == 1 or r in self.bands:
                continue
            for index in range(self.columns - 1):
                last, following = 3 + index * 2, 4 + index * 2
                for column, edge in ((last, 'right'), (following, 'left')):
                    cell = self.doc.cell(r, column)
                    cell.border = dict(cell.border or {}, **{edge: DIVIDER})
                if (r, last - 1) in merged:
                    cell = self.doc.cell(r, last - 1)
                    cell.border = dict(cell.border or {}, right=DIVIDER)


def _readStress(result, period):
    for entry in result['stress']:
        if entry['period'] == period:
            return entry['nominalPct'] / 100.0, entry['realPct'] / 100.0
    return None, None


def _premiaReader(group):
    """Reads one premia block's figures, stored negated for the screen and
    printed positive here."""
    def read(result, horizon):
        for entry in result['premia']:
            if entry['group'] == group and entry['horizon'] == horizon:
                sign = -1.0 if entry.get('kind') == 'loss' else 1.0
                return (sign * entry['nominalPct'] / 100.0,
                        sign * entry['realPct'] / 100.0)
        return None, None
    return read


def buildRiskDoc(results, engineParity: bool = False) -> SheetDoc:
    """Risk, one PAIR of columns per portfolio - nominal and real.

    The pair is merged on the summary rows and split from the stress block
    down. VaR and CVaR are printed POSITIVE: the payload stores them negated
    because the screen reads them as losses, and the sheet does not."""
    sheet = _RiskSheet(results, engineParity)
    doc, span = sheet.doc, sheet.span
    sheet.header()
    sheet.allocation()
    sheet.metrics()

    sheet.band('Factor Based Risk Analytics')
    sheet.subhead('Predicted Performance Over Stress Periods', heads=True)
    stressStart = sheet.row + 1
    sheet.pairs([s['period'] for s in (results[0]['stress'] if results else [])], _readStress)
    stressEnd = sheet.row
    horizons = ['Over 1 Month', 'Over 1 Year', 'Over 3 Years']
    for group in ('Value at Risk with 99% Confidence',
                  'Conditional Value at Risk with 99% Confidence',
                  'Probability of Loss'):
        sheet.subhead(group)
        sheet.pairs(horizons, _premiaReader(group))

    # The library closed the sheet with a navy band naming the premia blocks
    # above it. It goes (D78): the table ends on its last figure, ruled off
    # in solid black. engineParity keeps the band for the golden comparison.
    if engineParity:
        sheet.band('Portfolio Risk Premia')
    else:
        for index in range(1, span + 2):
            doc.cell(sheet.row, index).border = {'bottom': BLACK_THIN}

    # red below zero, green above - the report's own rule over the stress
    # block. Declared once here; the Excel renderer projects it as the same
    # CellIsRule as ever, and a deck resolves it per cell from the raw value
    # (strict inequalities: exact zero keeps the base ink).
    doc.signRules.append((2, stressStart, span + 1, stressEnd,
                          STRESS_NEG, STRESS_POS))
    if not engineParity:
        sheet.divideByPortfolio()

    doc.widths['A'] = 40 if engineParity else excelLabelWidth(doc, RISK_LABEL_WIDTH)
    for index in range(2, span + 2):
        doc.widths[columnLetter(index)] = 15
    doc.freeze = 'B2'                                          # enhancement
    return doc if engineParity else houseFaces(doc)


#: the risk sheet's label column in a delivered proposal, in Excel characters:
#: wide enough that 'Predicted Performance Over Stress Periods', bold GS Sans
#: at 12pt, sits beside its Nominal/Real heads uncut (D128) - about 47 by the
#: face's own metrics. It is the floor: ``excelLabelWidth`` widens the column
#: for any longer label that shares a row with figures (D130).
RISK_LABEL_WIDTH = 48


# --------------------------------------------------------------------- #
# assumptions
# --------------------------------------------------------------------- #

#: the assumptions sheet's columns: (header, key, number format, alignment,
#: font colour). The two range ends are coloured because the sheet is read as
#: "low - mid - high" across, and the colour is what makes that legible.
ASSUMPTION_COLUMNS = [
    ('Risk Premia\n with Estimated Range', 'lower', '0.0%', 'right', PREMIA_LOW),
    ('Mean', 'mean', '0.0%', 'center', None),
    ('Upper Range', 'upper', '0.0%', 'left', PREMIA_HIGH),
    ('Volatility', 'volatility', '0.0%', 'center', None),
    ('Sharpe Ratio', 'sharpe', '0.00', 'center', None),
    ('Estimated Mean Return\n(2.5% Risk Free Rate)', 'totalReturn', '0.0%', 'center', None),
    ('Hedging Ratio', 'hedgingRatio', '0%', 'center', None),
    ('From', 'from', 'mmm-yy', 'center', None),
    ('To', 'to', 'mmm-yy', 'center', None),
]

ASSUMPTION_WIDTHS = [('A', 40), ('B', 7), ('C', 7), ('D', 7), ('E', 12),
                     ('F', 14.5), ('G', 26), ('H', 16.5), ('I', 11), ('J', 11)]


def _writeAssumptionHeads(doc, body, plain, thinBottom, centred) -> None:
    """The two header rows: the groups' names, then the columns'."""
    doc.cell(1, 1)                                   # materialised, value None
    doc.cell(1, 2).value = 'Long-Term Estimates'
    doc.cell(1, 9).value = 'Modelling Dates'
    doc.merges.append((1, 2, 1, 7))
    doc.merges.append((1, 9, 1, 10))
    for index in range(1, 11):
        cell = doc.cell(1, index)
        letter = columnLetter(index)
        cell.font = plain if letter in ('C', 'D', 'E', 'F', 'G', 'J') else body
        if letter not in ('C', 'D', 'E', 'F', 'G', 'J'):
            cell.fill = WHITE
        cell.align = centred if index > 1 else {'vertical': 'center'}
        if letter not in ('A', 'H'):
            cell.border = thinBottom
    doc.row(1).height = 20

    doc.cell(2, 1)                                   # materialised, value None
    doc.merges.append((2, 2, 2, 4))
    for offset, (header, _, _, _, _) in enumerate(ASSUMPTION_COLUMNS):
        if offset in (1, 2):
            continue                       # inside the merged range-of-three
        doc.cell(2, 2 + offset).value = header
    doc.cell(2, 2).value = ASSUMPTION_COLUMNS[0][0]
    for index in range(1, 11):
        cell = doc.cell(2, index)
        cell.font = body
        cell.fill = WHITE
        cell.border = thinBottom
        wrap = index in (2, 7)
        cell.align = ({'horizontal': 'center', 'vertical': 'center', 'wrap': True}
                      if wrap else (centred if index > 1 else {'vertical': 'center'}))
    doc.row(2).height = 49


def _assetsAsTheStrategicSheetsShowThem(assets, results) -> list:
    """The same rows the strategic sheets kept, in the same order. The bake
    hands its estimates over in whatever order it recorded them, which is not
    the order the strategic sheets print - and it can interleave categories,
    so a naive "insert a header the first time you see a new category" walk
    would file the second occurrence of a category under whichever
    category's header was written most recently (D68). Re-group by category
    up front, follow the canonical order, and every asset lands under its OWN
    category header and every category prints in the same order as
    ``portfolios`` / ``risk_dashboard`` / ``Implementation``."""
    order, keptAssets = _categoryOrder(results)
    byCategory = {}
    for entry in (assets or []):
        byCategory.setdefault(entry.get('category'), {})[
            entry.get('reportingName')] = entry
    kept = []
    for category in order:
        bucket = byCategory.get(category, {})
        for name in keptAssets[category]:
            entry = bucket.get(name)
            if entry is not None:
                kept.append(entry)
    return kept


def _writeAssumptionCategory(doc, row, category, first, heading) -> None:
    """A category's header row. A category header is bold navy, except the
    upper end of the range, which keeps its green from the second header down
    - the range ends stay red and green all the way."""
    doc.sections.add(row)
    doc.cell(row, 1).value = category
    for index in range(1, 11):
        cell = doc.cell(row, index)
        cell.fill = WHITE
        if not first:
            cell.border = {'top': HAIR}
        if index == 1:
            cell.font = heading
            continue
        _, _, fmt, align, colour = ASSUMPTION_COLUMNS[index - 2]
        keepsGreen = colour == PREMIA_HIGH and not first
        cell.font = {'name': 'Grotesque', 'size': 11, 'bold': True,
                     'color': PREMIA_HIGH if keepsGreen else NAVY}
        if first:
            # the first header row sits directly under the column heads and
            # takes their plain treatment - bar the Sharpe column, which
            # keeps its format throughout
            cell.fmt = fmt if fmt == '0.00' else 'General'
            cell.align = {'horizontal': 'center'}
        else:
            cell.fmt = fmt
            cell.align = {'horizontal': align}
    doc.row(row).height = 17


def _writeAssumptionRow(doc, row, entry, body) -> None:
    """One asset's estimates."""
    doc.cell(row, 1).value = '    ' + str(entry.get('reportingName', ''))
    doc.cell(row, 1).font = body
    doc.cell(row, 1).fill = WHITE
    for offset, (_, key, fmt, align, colour) in enumerate(ASSUMPTION_COLUMNS):
        cell = doc.cell(row, 2 + offset)
        value = entry.get(key)
        cell.value = _asDate(value) if fmt == 'mmm-yy' else value
        cell.font = ({'name': 'Grotesque', 'size': 11, 'color': colour}
                     if colour else body)
        cell.fill = WHITE
        cell.fmt = fmt
        cell.align = {'horizontal': align}
    doc.row(row).height = 17


def buildAssumptionsDoc(assets, results=None, engineParity: bool = False) -> SheetDoc:
    """The long-term estimates behind the analytics, one row per asset (D67).

    Filtered to the rows the strategic sheets show (D68): an assumption
    printed against an asset no portfolio in the lineup holds explains
    nothing. Given no assets, the sheet still appears and says why it is
    empty."""
    doc = SheetDoc('assumptions')
    body = {'name': 'Grotesque', 'size': 11}
    plain = {'name': 'Calibri', 'size': 11}
    heading = {'name': 'Grotesque', 'size': 11, 'bold': True, 'color': NAVY}
    _writeAssumptionHeads(doc, body, plain, {'bottom': THIN},
                          {'horizontal': 'center', 'vertical': 'center'})
    if results and not engineParity:
        assets = _assetsAsTheStrategicSheetsShowThem(assets, results)

    row = 3
    if not assets:
        doc.cell(row, 1).value = (
            'The asset estimates for this basis are not in the baked store. '
            'Re-run the bake to record them.')
        doc.cell(row, 1).font = heading
        doc.row(row).height = 17
    else:
        seen = set()
        for entry in assets:
            category = entry.get('category') or ''
            if category and category not in seen:
                _writeAssumptionCategory(doc, row, category, not seen, heading)
                seen.add(category)
                row += 1
            _writeAssumptionRow(doc, row, entry, body)
            row += 1

    if row > 3:
        # a closing rule under the table, as the report has it
        for index in range(1, 11):
            doc.cell(row - 1, index).border = {'bottom': THIN}
    for letter, width in ASSUMPTION_WIDTHS:
        doc.widths[letter] = width
    doc.freeze = 'A3'                                          # enhancement
    return doc if engineParity else houseFaces(doc)


# --------------------------------------------------------------------- #
# the strategic slides in a template (D174)
# --------------------------------------------------------------------- #
#
# Two deck-only tables, laid out as the reference slides lay them out: the
# allocation by the scenario's own groups - the categories and assets the
# allocation table on the page shows, in its order (``_categoryOrder``) -
# and the risk and return of the same portfolios. Their colours are the
# template's: each names a theme colour ("scheme:<slot>", or
# "scheme:<slot>:<lighter by>"), so a house template's theme dresses them.
# The workbook never reads them.

#: theme colours, by what they do on the strategic slides
DECK_TEXT = 'scheme:tx1'
DECK_NAMES = 'scheme:tx2'
DECK_RULE = ('thin', 'scheme:tx1')
DECK_HAIR = ('hair', 'scheme:tx1:0.75')
# the proposed portfolio's column, 242:246:250, from Proposed Allocation down (D276)
DECK_TINT = 'F2F6FA'
DECK_FONT = {'name': SANS, 'size': 11}
#: the stress periods' dates, as the reference prints them; a period without
#: one prints its name alone
STRESS_DATES = {'Oil Embargo': 'Jan 73 – Sep 74',
                'US Inflation / Iranian Revolution': 'Nov 78 – Mar 80',
                'US Stagflation': 'Nov 80 – Jul 82',
                'Black Monday': 'Sep 87 – Oct 87',
                'Tech Meltdown': 'Mar 00 – Sep 02',
                'Financial Crisis': 'Oct 07 – Feb 09',
                'Covid-19': 'Jan 20 – Mar 20'}
MEAN_RETURN_LABEL = 'Estimated Mean Return (2.5% Risk-Free Rate)'
VAR_YEAR_LABEL = 'Value at risk with 99% confidence over 1 year'
VAR_HORIZONS = ('Over 1 Month', 'Over 1 Year', 'Over 3 Years')


def portfolioLines(result):
    """A portfolio's name on two lines, as the page splits it: the risk
    level, then the allocation type."""
    key = result.get('key') or {}
    header = str(result.get('header') or result.get('name') or '')
    kind = key.get('allocationType') or ''
    if kind and key.get('excludeRealAssets'):
        kind += ' ex-RAs'
    if kind and header.endswith(' ' + kind):
        return header[:-len(kind) - 1], kind
    return header, ''


def _varOf(result, horizon):
    """The nominal value at risk over *horizon*, as a loss's size."""
    for premium in result.get('premia') or []:
        if str(premium.get('group', '')).startswith('Value at Risk') \
                and premium.get('horizon') == horizon:
            return abs(premium['nominalPct']) / 100.0
    return None


def _roundedTo(values, total, places=1):
    """*values* rounded to *places* so they add to *total* exactly: the
    largest remainders take the last units (each group's lines add to the
    group as printed, which plain rounding does not promise)."""
    scale = 10 ** places
    target = int(round(total * scale))
    floors = [int(v * scale // 1) for v in values]
    order = sorted(range(len(values)), key=lambda i: -(values[i] * scale - floors[i]))
    for i in order[:max(0, target - sum(floors))]:
        floors[i] += 1
    return [f / float(scale) for f in floors]


def _deckRow(doc, row, columns, font, fill=None, fmt=None, border=None, label=None,
             tintFrom=2, tintTo=2):
    """One row of a strategic table: its label left, its figures centred, the
    proposed portfolio's columns tinted."""
    for index in range(1, columns + 1):
        cell = doc.cell(row, index)
        cell.font = font
        cell.border = dict(border) if border else None
        if index == 1:
            cell.align = {'horizontal': 'left', 'vertical': 'center'}
            if label is not None:
                cell.value = label
        else:
            cell.align = {'horizontal': 'center', 'vertical': 'center'}
            if fmt:
                cell.fmt = fmt
            cell.fill = DECK_TINT if tintFrom <= index <= tintTo else fill


def _deckHeader(doc, results, span):
    """The three header rows both strategic tables share: the band, Proposed
    Allocation over the first portfolio and For Comparison over the rest; the
    risk levels; the allocation types. *span* columns to a portfolio."""
    columns = 1 + span * len(results)
    # the risk level and the allocation type as Proposed Allocation is set:
    # bold, black, the table's one size (D276)
    band = dict(DECK_FONT, bold=True, color=DECK_TEXT)
    for row in (1, 2, 3):
        _deckRow(doc, row, columns, band, tintTo=1 + span)
    doc.cell(1, 2).value = 'Proposed Allocation'
    if span > 1:
        doc.merges.append((1, 2, 1, 1 + span))
    if len(results) > 1:
        doc.cell(1, 2 + span).value = 'For Comparison'
        if columns > 2 + span:
            doc.merges.append((1, 2 + span, 1, columns))
        for index in range(2 + span, columns + 1):
            doc.cell(1, index).border = {'bottom': DECK_RULE}
    for position, result in enumerate(results):
        first = 2 + span * position
        level, kind = portfolioLines(result)
        doc.cell(2, first).value = level
        doc.cell(3, first).value = kind
        if span > 1:
            doc.merges.append((2, first, 2, first + span - 1))
            doc.merges.append((3, first, 3, first + span - 1))
    for index in range(1, columns + 1):
        doc.cell(3, index).border = {'bottom': DECK_RULE}
    return columns


#: what a weight of nothing prints on Comparing Allocations, in place of 0.0% (D283)
NIL_WEIGHT = '-'


def buildComparingDoc(results) -> SheetDoc:
    """Strategic Asset Allocation · Comparing Allocations (D174): each of the
    scenario's groups - a category of the page's allocation table - bold
    with its share of the portfolio, its assets beneath, each group's lines
    rounded together so they add to it as printed; the total; then the mean
    return, volatility, Sharpe ratio and one-year value at risk. A group
    whose one line carries its own name prints once. Weights to one place;
    a column without a group or asset - or one that rounds to nothing -
    prints a dash, so the columns compare row for row (D13, D283)."""
    doc = SheetDoc('comparing')
    columns = _deckHeader(doc, results, 1)
    plain = dict(DECK_FONT, color=DECK_TEXT)
    bold = dict(plain, bold=True)
    row = 3
    order, assets = _categoryOrder(results)
    for name in order:
        row += 1
        doc.sections.add(row)
        shown = [round(_weight(r, name) or 0.0, 1) for r in results]
        _deckRow(doc, row, columns, bold, fmt='0.0%', border={'bottom': DECK_HAIR}, label=name)
        for index, value in enumerate(shown, start=2):
            doc.cell(row, index).value = value / 100.0 if value else NIL_WEIGHT
        lines = assets[name]
        if lines == [name]:
            continue
        rounded = [_roundedTo([_weight(r, name, a) or 0.0 for a in lines], shown[i])
                   for i, r in enumerate(results)]
        for position, asset in enumerate(lines):
            row += 1
            _deckRow(doc, row, columns, plain, fmt='0.0%', border={'bottom': DECK_HAIR},
                     label='  ' + asset)
            for index in range(len(results)):
                weight = rounded[index][position]
                doc.cell(row, index + 2).value = weight / 100.0 if weight else NIL_WEIGHT
    row += 1
    _deckRow(doc, row, columns, bold, fmt='0%', border={'top': DECK_RULE, 'bottom': DECK_RULE},
             label='Total')
    for index in range(2, columns + 1):
        doc.cell(row, index).value = 1.0
    # a blank row, unshaded, as on Risk and Return Analysis (D276)
    row += 1
    _deckRow(doc, row, columns, plain, tintTo=1)
    doc.sections.add(row + 1)
    # the four figures one bold block, as on Risk and Return Analysis (D276)
    for label, value, font, fmt in (
            (MEAN_RETURN_LABEL, lambda r: r['metrics']['estimatedReturnPct'] / 100.0, bold, '0.0%'),
            ('Volatility', lambda r: r['metrics']['volatilityPct'] / 100.0, bold, '0.0%'),
            ('Sharpe Ratio', lambda r: r['metrics']['sharpe'], bold, '0.00'),
            (VAR_YEAR_LABEL, lambda r: _varOf(r, 'Over 1 Year'), bold, '0.0%')):
        row += 1
        _deckRow(doc, row, columns, font, fmt=fmt, border={'bottom': DECK_HAIR}, label=label)
        for index, result in enumerate(results, start=2):
            doc.cell(row, index).value = value(result)
    return doc


def buildReturnRiskDoc(results) -> SheetDoc:
    """Strategic Asset Allocation · Risk and Return Analysis (D174): the same
    portfolios and groups, each group's weight only; the mean return,
    volatility and Sharpe ratio; the predicted performance over every stress
    period the analytics deliver, nominal and real, losses red and gains
    green, each period with its dates where they are known; and the value at
    risk with 99% confidence over one month, one year and three years, as
    the size of the loss, nominal."""
    doc = SheetDoc('return_risk')
    columns = _deckHeader(doc, results, 2)
    plain = dict(DECK_FONT, color=DECK_TEXT)
    bold = dict(plain, bold=True)
    head = dict(DECK_FONT, bold=True, color=DECK_TEXT)            # the table's one size (D276)

    def merged(row, values, fmt, font):
        _deckRow(doc, row, columns, font, fmt=fmt, border={'bottom': DECK_HAIR}, tintTo=3)
        for position, value in enumerate(values):
            first = 2 + 2 * position
            doc.cell(row, first).value = value
            doc.merges.append((row, first, row, first + 1))

    row = 3
    order, _ = _categoryOrder(results)
    doc.sections.add(row + 1)
    for name in order:
        row += 1
        merged(row, [round(_weight(r, name) or 0.0, 1) / 100.0 for r in results], '0.0%', plain)
        doc.cell(row, 1).value = name
    # a rule between the last asset class and the mean return (D276)
    for index in range(1, columns + 1):
        doc.cell(row, index).border = {'bottom': DECK_RULE}
    for label, field, font, fmt, scale in (
            (MEAN_RETURN_LABEL, 'estimatedReturnPct', bold, '0.0%', 100.0),
            ('Volatility', 'volatilityPct', bold, '0.0%', 100.0),
            ('Sharpe Ratio', 'sharpe', bold, '0.00', 1.0)):
        row += 1
        merged(row, [r['metrics'][field] / scale for r in results], fmt, font)
        doc.cell(row, 1).value = label
    # a blank row, unshaded, then the heading, unshaded too (D276)
    row += 1
    _deckRow(doc, row, columns, plain, tintTo=1)
    row += 1
    doc.sections.add(row)
    _deckRow(doc, row, columns, head, border={'bottom': DECK_RULE}, tintTo=1,
             label='Predicted Performance over Stress Periods')
    doc.cell(row, 1).font = bold
    for position in range(len(results)):
        doc.cell(row, 2 + 2 * position).value = 'Nominal'
        doc.cell(row, 3 + 2 * position).value = 'Real'
    first = row + 1
    periods = [s['period'] for s in results[0].get('stress') or []] if results else []
    for period in periods:
        row += 1
        dates = STRESS_DATES.get(period)
        _deckRow(doc, row, columns, plain, fmt='0.0%', border={'bottom': DECK_HAIR}, tintTo=3,
                 label='  ' + period + (' ({})'.format(dates) if dates else ''))
        for position, result in enumerate(results):
            found = next((s for s in result.get('stress') or [] if s['period'] == period), None)
            if found is not None:
                doc.cell(row, 2 + 2 * position).value = found['nominalPct'] / 100.0
                doc.cell(row, 3 + 2 * position).value = found['realPct'] / 100.0
    if periods:
        doc.signRules.append((2, first, columns, row, STRESS_NEG, STRESS_POS))
    row += 1
    _deckRow(doc, row, columns, plain, tintTo=1)
    row += 1
    doc.sections.add(row)
    _deckRow(doc, row, columns, bold, border={'bottom': DECK_RULE}, tintTo=1,
             label='Value at Risk with 99% Confidence')
    for horizon in VAR_HORIZONS:
        row += 1
        merged(row, [_varOf(r, horizon) for r in results], '0.0%', plain)
        doc.cell(row, 1).value = '  ' + horizon
    return doc


# --------------------------------------------------------------------- #
# the fee slides in a template (D176)
# --------------------------------------------------------------------- #

FEE_STRUCTURE_NOTE = '¹ Each weight times the product cost plus the management fee.'
#: the fee structure's dress (D271), as the implementation slide's (D277):
#: every word black, a category's row shaded 242:246:250 under a light rule,
#: a black rule under each group's name and above the total (none below it),
#: and a white gap parting the groups
FEE_BAND = 'F2F6FA'
FEE_BAND_INK = '000000'
FEE_BAND_TOP = ('class', 'BFC9D6')
FEE_GROUP_RULE = ('names', '000000')
FEE_GAP = ('gap', 'FFFFFF')


def toOnePlace(pct) -> float:
    """A weight in percent rounded to one place, each figure on its own and
    halves away from zero as Excel rounds: 1.35 is 1.4 and 2.25 is 2.3
    (D285). A sum of two-place weights is cleared of its float noise first,
    so 16.00 and 8.05 make 24.05 and round to 24.1."""
    return float(_fixed(round(float(pct), 6), 1))


def _feeStructureGroups(weights, costs, priced) -> list:
    """Three groups (D271): each pair of figures named above it - Allocation,
    Cost/Fees, Weighted Average Cost¹ (D268) - its columns named beneath, and
    a gap parting one group from the next; a column standing alone is named
    itself. Returns ``[(heading, [column names])]``."""
    groups = [('Allocation', ['Initial', 'Target']) if len(weights) > 1
              else (None, [weights[0][0]])]
    if priced:
        groups.append(('Cost/Fees', ['Product Cost', 'Mgmt Fee']))
    if len(costs) > 1:
        groups.append(('Weighted Average Cost¹', ['Initial', 'Target']))
    elif costs:
        groups.append((None, ['Weighted Average Cost¹']))
    return groups


class _FeeStructureSheet:
    """Writes Portfolio Fee Structure: *columns* wide, its groups starting at
    *starts* and parted from one another at *gaps*."""

    def __init__(self, groups):
        self.doc = SheetDoc('fee_structure')
        self.groups = groups
        self.heads = [''] * 2 + [name for _, names in groups for name in names]
        self.columns = len(self.heads)
        self.starts, at = [], 3
        for _, names in groups:
            self.starts.append(at)
            at += len(names)
        self.gaps = self.starts[1:]

    def dress(self, row, font, border=None, parted=False) -> None:
        for index in range(1, self.columns + 1):
            cell = self.doc.cell(row, index)
            cell.font = font
            edges = dict(border) if border else {}
            if parted and index in self.gaps:
                edges['left'] = FEE_GAP
            if parted and index + 1 in self.gaps:
                edges['right'] = FEE_GAP
            cell.border = edges or None
            cell.align = {'horizontal': 'left' if index <= 2 else 'center',
                          'vertical': 'center', 'wrap': True}

    def groupHeadings(self, row, font) -> None:
        self.dress(row, font, parted=True)
        for start, (heading, names) in zip(self.starts, self.groups):
            if not heading:
                continue
            self.doc.cell(row, start).value = heading
            for index in range(start, start + len(names)):
                self.doc.cell(row, index).border = dict(self.doc.cell(row, index).border or {},
                                                        bottom=FEE_GROUP_RULE)
            self.doc.merges.append((row, start, row, start + len(names) - 1))

    def columnNames(self, row, font) -> None:
        # a thick black rule between the column names and the first category (D283)
        self.dress(row, font, {'bottom': FEE_GROUP_RULE}, parted=True)
        for index, text in enumerate(self.heads, start=1):
            self.doc.cell(row, index).value = text or None

    def band(self, row, group, font, weights, first) -> None:
        """A category's band, under a light rule; the first under the column
        names' own hairline."""
        doc = self.doc
        doc.sections.add(row)
        self.dress(row, font, {'top': FEE_GROUP_RULE if first else FEE_BAND_TOP}, parted=True)
        for index in range(1, self.columns + 1):
            doc.cell(row, index).fill = FEE_BAND
        doc.cell(row, 1).value = group['category']
        doc.merges.append((row, 1, row, 2))
        for offset, (_, field) in enumerate(weights):
            # the category's own weight rounded, not its rounded lines added
            total = sum(i.get(field) or 0.0 for i in group['items'])
            if total:
                cell = doc.cell(row, 3 + offset)
                cell.value, cell.fmt = toOnePlace(total) / 100.0, '0.0%'

    def product(self, row, item, font, weights, costs, shown, priced) -> None:
        doc = self.doc
        self.dress(row, font, {'bottom': DECK_HAIR})
        doc.cell(row, 1).value = '  ' + str(item.get('assetClass') or '')
        doc.cell(row, 2).value = item['name']
        for offset, (_, field) in enumerate(weights):
            if item.get(field):
                cell = doc.cell(row, 3 + offset)
                cell.value, cell.fmt = shown[field][id(item)] / 100.0, '0.0%'
        if not priced:
            return
        at = 3 + len(weights)
        for offset, value in enumerate((float(item['productCost']), item.get('managementFee'))):
            if value is not None:
                cell = doc.cell(row, at + offset)
                cell.value, cell.fmt = value / 100.0, '0.00%'
        firstCost = self.columns - len(costs) + 1
        for offset, (_, field) in enumerate(costs):
            weightField = weights[offset][1] if len(weights) > 1 else 'printedPct'
            if item.get(field) is not None and item.get(weightField):
                cell = doc.cell(row, firstCost + offset)
                cell.value, cell.fmt = item[field] / 100.0 / 100.0, '0.00%'

    def closeBands(self, firstBand, lastRow) -> None:
        """Each rule stated from both sides of its edge: the row above a band
        meets its light rule, the last above the total its black one."""
        doc = self.doc
        for band in sorted(doc.sections):
            if band > firstBand:
                for index in range(1, self.columns + 1):
                    doc.cell(band - 1, index).border = dict(doc.cell(band - 1, index).border or {},
                                                            bottom=FEE_BAND_TOP)
        for index in range(1, self.columns + 1):
            doc.cell(lastRow, index).border = dict(doc.cell(lastRow, index).border or {},
                                                   bottom=FEE_GROUP_RULE)

    def total(self, row, font, weightCount, totals, costCount) -> None:
        doc = self.doc
        self.dress(row, font, {'top': FEE_GROUP_RULE})
        doc.cell(row, 1).value = 'Total Portfolio'
        doc.merges.append((row, 1, row, 2))
        for offset in range(weightCount):
            cell = doc.cell(row, 3 + offset)
            cell.value, cell.fmt = 1.0, '0.0%'
        firstCost = self.columns - costCount + 1
        for offset, value in enumerate(totals[:costCount]):
            if value is not None:
                cell = doc.cell(row, firstCost + offset)
                cell.value, cell.fmt = value / 100.0 / 100.0, '0.00%'


def buildFeeStructureDoc(model: dict, includeFees: bool = True) -> SheetDoc:
    """Portfolio Fee Structure (D176): every product under its category, with
    the catalogue's asset class, its weights - initial and target for a
    private-markets book, one otherwise - its product cost and management
    fee, and what each weight costs (weight times product cost plus fee),
    two places, in percent. Weights rounded to one place, each figure on its
    own - a product's weight and a category's alike - so a column need not
    add to the 100.0% its total reads (D285). Unpriced, it is the weights alone,
    which only a private-markets book needs: the Implemented Model already
    prints a book's one weight, so None is returned for the rest."""
    initial = model.get('initial')
    priced = includeFees and (model.get('total') or {}).get('wtdFeeBp') is not None
    if not priced and not initial:
        return None
    weights = [('Initial Allocation', 'initialPct'), ('Target Allocation', 'printedPct')] \
        if initial else [('Allocation', 'printedPct')]
    costs = ([('Initial Allocation', 'initialWtdFeeBp'), ('Target Allocation', 'wtdFeeBp')]
             if initial else [(None, 'wtdFeeBp')]) if priced else []
    sheet = _FeeStructureSheet(_feeStructureGroups(weights, costs, priced))
    # every word black and one size, the deck setting it at 8pt (D277)
    plain = dict(DECK_FONT, color=FEE_BAND_INK)
    bold = dict(plain, bold=True)

    row = 0
    if any(heading for heading, _ in sheet.groups):
        row += 1
        sheet.groupHeadings(row, bold)
    row += 1
    sheet.columnNames(row, bold)

    firstBand = row + 1
    items = [item for group in model['groups'] for item in group['items']]
    shown = {field: {id(i): toOnePlace(i.get(field) or 0.0) for i in items}
             for _, field in weights}
    for group in model['groups']:
        if not group['items']:
            continue
        row += 1
        sheet.band(row, group, bold, weights, row == firstBand)
        for item in group['items']:
            row += 1
            sheet.product(row, item, plain, weights, costs, shown, priced)
    sheet.closeBands(firstBand, row)
    totals = ([(initial or {}).get('total', {}).get('wtdFeeBp'), model['total'].get('wtdFeeBp')]
              if initial else [model['total'].get('wtdFeeBp')])
    sheet.total(row + 1, bold, len(weights), totals, len(costs))
    return sheet.doc


def _millionsWords(amount) -> str:
    return '${:g} million'.format(amount / 1e6)


def ladderLabels(tierList) -> list:
    """The tiers as the reference words them: First $10 million, Next $15
    million, ..., >$100 million."""
    out = []
    for position, tier in enumerate(tierList):
        low, high = tier['min'], tier['max']
        if high is None:
            out.append('>' + _millionsWords(low))
        elif position == 0:
            out.append('First ' + _millionsWords(high))
        else:
            out.append('Next ' + _millionsWords(high - low))
    return out


def buildFeeLadderDoc(model: dict, feeSchedule: str, feeLevel: str) -> SheetDoc:
    """The fee by asset tier for Advisory Fee Schedule (D176): under CASP,
    each of the fee card's tiers, worded as the reference words them, at
    the rate the card gives the proposal's level; at the custom level, the
    one rate agreed for the proposal, on every dollar. None where the
    proposal is not priced by CASP."""
    if feeSchedule is None or not fees.isMarginal(feeSchedule):
        return None
    # the level the model was priced at, where no caller says (D185)
    feeLevel = feeLevel or model.get('feeLevel')
    doc = SheetDoc('fee_ladder')
    plain = dict(DECK_FONT, color=DECK_TEXT)
    head = dict(DECK_FONT, bold=True, color=DECK_NAMES)
    if fees.isCustom(feeLevel):
        rate = next((i.get('managementFee') for g in model.get('groups', []) for i in g['items']
                     if i.get('managementFee') is not None), None)
        rows = [('Every dollar', rate)]
    else:
        source, point = fees.splitLevel(feeLevel or fees.DEFAULT_LEVEL)
        tierList = fees.tiers()
        rows = list(zip(ladderLabels(tierList),
                        [fees._rate(feeSchedule, None, t['id'], source, point) for t in tierList]))
    doc.cell(1, 1).value, doc.cell(1, 2).value = 'Asset Tier', '{} Fee'.format(feeSchedule)
    for index in (1, 2):
        cell = doc.cell(1, index)
        cell.font, cell.border = head, {'bottom': DECK_RULE}
        cell.align = {'horizontal': 'left' if index == 1 else 'center', 'vertical': 'center'}
    for row, (label, rate) in enumerate(rows, start=2):
        for index, value in ((1, label), (2, None if rate is None else rate / 100.0)):
            cell = doc.cell(row, index)
            cell.value, cell.font, cell.border = value, plain, {'bottom': DECK_HAIR}
            cell.align = {'horizontal': 'left' if index == 1 else 'center', 'vertical': 'center'}
            if index == 2:
                cell.fmt = '0.00%'
    return doc


# --------------------------------------------------------------------- #
# Implementation
# --------------------------------------------------------------------- #

def _feeCardLine() -> str:
    """Which card priced the model (D55): its version and when it was last
    edited (D166), so the register and the sheet name the same card."""
    card = fees.deliveryInfo()
    edited = ''
    if card.get('lastEditedAt'):
        try:
            edited = datetime.datetime.strptime(card['lastEditedAt'][:10], '%Y-%m-%d') \
                .strftime('%d %b %Y').lstrip('0')
        except ValueError:
            edited = card['lastEditedAt'][:10]
    return ' · '.join(x for x in (
        card.get('version') or 'unversioned',
        'last edited ' + edited if edited else '',
        'placeholder' if card.get('placeholder') else '') if x)


def _implementationPreamble(model, variant, feeSchedule, feeLevel, proposalId,
                            customFeesBy, customFeesAt) -> list:
    """The label-value lines above the implementation table."""
    preamble = []
    # The UID first, at A1: the one place in the file a reader finds it
    # without knowing where to look (D75).
    if proposalId:
        preamble.append(['Proposal UID', proposalId])
    if variant:
        preamble.append(['Implementation Type', variant])
    if model.get('customPortfolio'):
        # a portfolio built product by product names its kind (D171)
        preamble.append(['Portfolio', 'Custom, {} risk profile'.format(
            model['customPortfolio']['profileLabel'])])
    if model.get('benchmark'):
        # the portfolio's benchmark: its risk level, currency and hedging
        # policy's, or the one chosen for a custom portfolio (D211)
        preamble.append(['Benchmark', model['benchmark']])
    if not model['priced']:
        return preamble
    preamble.append(['Fee Schedule', feeSchedule])
    preamble.append(['Fee Level', feeLevel or model.get('feeLevel') or fees.DEFAULT_LEVEL])
    # Under the custom level the rates are the PWA's, one per row (D96).
    # Under a marginal schedule the blended rate is what a reader needs
    # (D83). A flat one names its tier.
    if model.get('custom'):
        for feeRow, rate in model.get('customRates') or []:
            preamble.append(['Custom Rate' + (' · ' + feeRow if feeRow else ''),
                             '{:.2f}%'.format(rate) if rate is not None else 'not set'])
        if customFeesBy or customFeesAt:
            when = (datetime.datetime.fromtimestamp(customFeesAt).strftime('%Y-%m-%d')
                    if customFeesAt else '')
            preamble.append(['Custom Rates Entered By',
                             ' · '.join(x for x in (customFeesBy, when) if x)])
    elif model.get('marginal'):
        preamble.append(['Effective Rate', '{:.4f}%'.format(model['effectiveRate'])])
    elif model.get('tier'):
        preamble.append(['Account Size Tier',
                         '{} ({})'.format(model['tier']['id'], model['tier']['label'])])
    preamble.append(['Fee Card', _feeCardLine()])
    return preamble


def _writePreamble(doc, preamble, labelFont, valueFont) -> int:
    """Each label-value line from the top of the sheet, the value in the
    label's face, not whatever the reader's default is; returns the last row
    written (0 for none)."""
    row = 0
    for label, value in preamble:
        row += 1
        doc.cell(row, 1).value = label
        doc.cell(row, 1).font = labelFont
        doc.cell(row, 2).value = value
        doc.cell(row, 2).font = valueFont
    return row


class _ImplementationFigures:
    """How the implementation sheet writes a figure: the weights to
    *weightPlaces*, and the weighted fee and cost only where the sheet has
    their columns."""
    COST = 'Wtd cost (bp)'

    def __init__(self, doc, at, includeFees, weightPlaces):
        self.doc, self.at = doc, at
        self.includeFees, self.weightPlaces = includeFees, weightPlaces

    def weight(self, cell, pct) -> None:
        if self.weightPlaces == 1:
            cell.value = toOnePlace(pct) / 100.0
            cell.fmt = '0.0%'
            return
        cell.value = pct / 100.0
        cell.fmt = '0.00%'

    @staticmethod
    def fee(cell, pct) -> None:
        if pct is None:                     # unpriced: the cell stays empty
            return
        cell.value = pct / 100.0
        cell.fmt = '0.00%'

    @staticmethod
    def bp(cell, bp) -> None:
        if bp is None:
            return
        cell.value = bp
        cell.fmt = '0.0'

    def wtdFee(self, rowIndex, value) -> None:
        """The weighted-fee cell, when the sheet has one."""
        if self.includeFees:
            self.bp(self.doc.cell(rowIndex, self.at['Wtd fee (bp)']), value)

    def cost(self, rowIndex, value) -> None:
        """Unpriced, the workbook weights the product cost alone (D152)."""
        if self.COST in self.at:
            self.bp(self.doc.cell(rowIndex, self.at[self.COST]), value)

    def notional(self, rowIndex, value):
        cell = self.doc.cell(rowIndex, self.at['Notional'])
        cell.value = value
        cell.fmt = '$#,##0'
        return cell


def _itemCost(item) -> float:
    return item['printedPct'] * float(item['productCost'])


def _writeImplementationHeader(doc, row, columns, headFont) -> None:
    for index, name in enumerate(columns, start=1):
        cell = doc.cell(row, index)
        cell.value = name
        cell.font = headFont
        cell.fill = HEADER_NAVY
        # every head left-aligned, as every column is (D143; D137 aligned
        # the figures' heads right, over right-aligned figures)
        cell.align = {'horizontal': 'left', 'vertical': 'center'}
    doc.row(row).height = 20


def _writeCategoryBand(doc, row, group, columnCount, figures, font, priced) -> None:
    """The category alone: the Products cell of a band row is left empty on
    request (D78) - the band names the category the products beneath it
    belong to."""
    doc.sections.add(row)
    doc.cell(row, 1).value = group['category']
    for column in range(1, columnCount + 1):
        cell = doc.cell(row, column)
        cell.fill = BAND
        cell.font = font
    figures.weight(doc.cell(row, figures.at['Allocation (%)']),
                   sum(i['printedPct'] for i in group['items'])
                   if group['items'] else group['weightPct'])
    if group['items']:
        figures.wtdFee(row, sum(i['wtdFeeBp'] for i in group['items'])
                       if priced else None)
        figures.cost(row, sum(_itemCost(i) for i in group['items']))
        figures.notional(row, sum(i['notional'] for i in group['items']))


def _writeProductLine(doc, row, item, columnCount, figures, font) -> None:
    at = figures.at
    # by column name, so the order of the columns is theirs alone to decide
    # (D134); a figure is written below with its format
    words = {'Categories & Asset Classes': '  ' + item['assetClass'],
             'Products': item['name'], 'ISIN': item.get('isin') or None,
             'Style': item['style'],
             'Vehicle': item['vehicle'],
             # the share class and the listing it holds (D208, D218);
             # no class letter, hedging or UK reporting (D242)
             'Income': item.get('income') or None,
             'Issue Currency': item.get('issueCurrency') or None,
             'Source': item['source'], 'Liquidity': item['liquidity']}
    for name, value in words.items():
        if name in at:
            doc.cell(row, at[name]).value = value
    for column in range(1, columnCount + 1):
        cell = doc.cell(row, column)
        cell.font = font
        # The table stands on white rather than on the sheet's default
        # nothing, so the grid does not show through it and the block reads
        # as one object (D78).
        cell.fill = WHITE
    figures.weight(doc.cell(row, at['Allocation (%)']), item['printedPct'])
    if 'Product Cost' in at:
        figures.fee(doc.cell(row, at['Product Cost']), float(item['productCost']))
    if figures.includeFees:
        figures.fee(doc.cell(row, at['Mgmt fee']), item['managementFee'])
    figures.wtdFee(row, item['wtdFeeBp'])
    figures.cost(row, _itemCost(item))
    notional = figures.notional(row, item['notional'])
    if item.get('belowMinimum'):
        # the sheet says so too: a workbook read away from the page must not
        # look clean when the page refused to export it (D78)
        notional.font = {'name': 'Calibri', 'size': 11, 'bold': True,
                         'color': BREACH_INK}
        notional.fill = BREACH_FILL


def _writeImplementationTotal(doc, row, model, columnCount, figures, font) -> None:
    doc.cell(row, 1).value = 'Total'
    for column in range(1, columnCount + 1):
        cell = doc.cell(row, column)
        cell.font = font
        cell.fill = WHITE
        # ruled above and below: the total closes the table, solid black and
        # thin, so the close is a rule rather than another separator (D78)
        cell.border = {'top': BLACK_THIN, 'bottom': BLACK_THIN}
    figures.weight(doc.cell(row, figures.at['Allocation (%)']), model['total']['weightPct'])
    # the blend every row carries, restated where a reader looks for a total
    if figures.includeFees and model.get('marginal') and model.get('effectiveRate') is not None:
        figures.fee(doc.cell(row, figures.at['Mgmt fee']), model['effectiveRate'])
    figures.wtdFee(row, model['total']['wtdFeeBp'])
    figures.cost(row, sum(_itemCost(i) for g in model['groups'] for i in g['items']))
    figures.notional(row, model['total']['notional'])


def buildImplementationDoc(model: dict, columns, widths,
                           variant=None, feeSchedule=None, feeLevel=None,
                           includeFees: bool = True, proposalId=None,
                           customFeesBy=None, customFeesAt=None, weightPlaces: int = 2):
    """The implementation sheet as a Doc: the preamble, the header, grouped
    categories with product line items, subtotals and a grand total.

    *weightPlaces* is how the weights print: two places, as the workbook and
    the page hold them, or one, as the deck's slide prints them - each figure
    rounded on its own, the cell holding the rounded weight (D285).

    Returns ``(doc, headerRow, totalRow)`` - the two rows the Excel side
    still needs, for the freeze line's sake and for anchoring the doughnut
    charts beneath the table. *model* is the prebuilt implementation model
    (D69); this function decides only presentation."""
    doc = SheetDoc('Implementation')
    at = {name: index for index, name in enumerate(columns, start=1)}
    # the house body face, GS Sans, rather than the condensed one (D132)
    headFont = {'name': SANS, 'size': 12, 'bold': True, 'color': WHITE}
    bodyFont = {'name': SANS, 'size': 12}
    boldFont = {'name': SANS, 'size': 12, 'bold': True}

    preamble = _implementationPreamble(model, variant, feeSchedule, feeLevel, proposalId,
                                       customFeesBy, customFeesAt)
    row = _writePreamble(doc, preamble, boldFont, bodyFont)
    if preamble:
        row += 1                                     # the blank line beneath
    headerRow = row + 1
    _writeImplementationHeader(doc, headerRow, columns, headFont)
    doc.freeze = 'A' + str(headerRow + 1)

    figures = _ImplementationFigures(doc, at, includeFees, weightPlaces)
    row = headerRow
    for group in model['groups']:
        row += 1
        _writeCategoryBand(doc, row, group, len(columns), figures, boldFont, model['priced'])
        for item in group['items']:
            row += 1
            _writeProductLine(doc, row, item, len(columns), figures, bodyFont)
    totalRow = row + 1
    _writeImplementationTotal(doc, totalRow, model, len(columns), figures, boldFont)

    # one justification throughout, on request: every column left-aligned,
    # its figures included (D143)
    for rowIndex in range(headerRow + 1, totalRow + 1):
        for column in range(1, len(columns) + 1):
            doc.cell(rowIndex, column).align = {'horizontal': 'left'}
    doc = houseFaces(doc)
    # each column at its given width, or wider for its widest header or
    # entry in the wider face - the preamble above runs across empty cells
    # and is not counted (D132)
    for index, name in enumerate(columns, start=1):
        doc.widths[columnLetter(index)] = excelColumnWidth(doc, index, widths[name],
                                                           fromRow=headerRow)
    return doc, headerRow, totalRow


# --------------------------------------------------------------------- #
# The initial allocation (D136, D141)
# --------------------------------------------------------------------- #

#: the Initial Allocation table's figures: each measure's name over its pair
#: of columns, Long-term then Initial, with the key the model holds it by
INITIAL_MEASURES = [('Allocation (%)', 'pct'), ('Notional', 'notional'),
                    ('Weighted fee (bp)', 'fee')]
#: unpriced, the workbook weights the product cost alone in the fee's place
#: (D152); the deck shows neither
COST_MEASURE = ('Weighted cost (bp)', 'cost')
#: the rule that parts one measure's pair from the next (D142)
MEASURE_RULE = ('thin', 'C0C0C0')
#: the sheet's column widths, in Excel characters: the floors
#: ``excelColumnWidth`` widens from
INITIAL_WIDTHS = {'names': 34, 'products': 32, 'pct': 12, 'notional': 15, 'fee': 12,
                  'cost': 13}


def initialMeasures(includeFees: bool = True, deck: bool = False):
    """The measures the Initial Allocation table compares: allocation and
    notional always; priced, the weighted fee; unpriced, the weighted product
    cost in the workbook and nothing more in the deck (D152)."""
    if includeFees:
        return list(INITIAL_MEASURES)
    kept = [m for m in INITIAL_MEASURES if m[1] != 'fee']
    return kept if deck else kept + [COST_MEASURE]


def _writeMeasureNames(doc, row, measures, span) -> None:
    """Each measure's name over its pair, ruled off beneath, in the header's
    size (D142; it was 10)."""
    doc.row(row).height = 18
    for k, (label, _) in enumerate(measures):
        first = 3 + span * k
        for column in range(first, first + span):
            cell = doc.cell(row, column)
            cell.font = {'name': SANS, 'size': 12, 'bold': True, 'color': NAVY}
            cell.align = {'horizontal': 'center', 'vertical': 'center'}
            cell.border = {'bottom': ('thin', NAVY)}
        doc.cell(row, first).value = label
        doc.merges.append((row, first, row, first + span - 1))


def _writeInitialHeader(doc, row, measures, deck, headFont, initialHead) -> None:
    heads = ['Categories & Asset Classes', 'Products'] + (
        ['Long-term', 'Initial'] + (['Change'] if deck else [])) * len(measures)
    for column, name in enumerate(heads, start=1):
        cell = doc.cell(row, column)
        cell.value = name
        cell.font = headFont
        cell.fill = initialHead if name == 'Initial' else HEADER_NAVY
        cell.align = {'horizontal': 'left' if column <= 2 else 'right', 'vertical': 'center'}
    doc.row(row).height = 20


def _summedOrNone(items, field):
    values = [i.get(field) for i in items]
    return None if not items or any(v is None for v in values) else sum(values)


def _weightedCost(items, field) -> float:
    """The product cost weighted by *field*'s allocation, in bp."""
    return sum(i.get(field, 0.0) * float(i['productCost']) for i in items)


class _InitialFigures:
    """How the initial allocation sheet writes one row's figures: per
    measure, the long-term figure, the initial one and, on the slide, the
    change between them."""
    FORMATS = {'pct': '0.00%', 'notional': '$#,##0', 'fee': '0.0', 'cost': '0.0'}
    UP_INK, DOWN_INK = '1F5FBF', 'B45309'

    def __init__(self, doc, measures, span, deck, bandFill, tint, fonts):
        self.doc, self.measures, self.span, self.deck = doc, measures, span, deck
        self.bandFill, self.tint = bandFill, tint
        self.bodyFont, self.boldFont, self.initialBold, self.breachFont = fonts

    def delta(self, cell, key, now, target, band) -> None:
        """Initial less long-term, signed, in the measure's unit: points,
        dollars or bp; a dash where they agree."""
        cell.fill = BAND if band else WHITE
        cell.align = {'horizontal': 'right'}
        small = 0.5 if key == 'notional' else 1e-6
        if now is None or target is None or abs(now - target) <= small:
            cell.value = '–'
            cell.font = {'name': SANS, 'size': 12, 'color': '5B6B7C'}
            return
        d = now - target
        sign = '+' if d > 0 else '−'
        magnitude = ('${:,.0f}'.format(abs(d)) if key == 'notional'
                     else '{:.2f}'.format(abs(d)) if key == 'pct' else '{:.1f}'.format(abs(d)))
        cell.value = sign + magnitude
        cell.font = {'name': SANS, 'size': 12, 'bold': True,
                     'color': self.UP_INK if d > 0 else self.DOWN_INK}

    def write(self, rowIndex, longTerm, first, band=False, total=False,
              breaches=(False, False)) -> None:
        """One row's pairs: the initial figure first, on the teal - bold
        where it differs from the long-term one - and the long-term one on
        the row's own ground (D142); a notional below its product's minimum
        flagged in either. *breaches* is (long-term, initial)."""
        for k, (_, key) in enumerate(self.measures):
            column = 3 + self.span * k
            if self.deck:
                self.delta(self.doc.cell(rowIndex, column + 2), key, first[key], longTerm[key], band)
            # long-term first, then initial (D154; D142 put initial first)
            for offset, value, flagged in ((0, longTerm[key], breaches[0]),
                                           (1, first[key], breaches[1])):
                cell = self.doc.cell(rowIndex, column + offset)
                if value is not None:
                    cell.value = value / 100.0 if key == 'pct' else value
                    cell.fmt = self.FORMATS[key]
                cell.align = {'horizontal': 'right'}
                if offset == 0:
                    cell.fill = BAND if band else WHITE
                    cell.font = self.boldFont if band or total else self.bodyFont
                else:
                    cell.fill = self.bandFill if band else self.tint
                    moved = (value is not None and longTerm[key] is not None
                             and abs(value - longTerm[key]) > 1e-9)
                    cell.font = self.initialBold if band or total or moved else self.bodyFont
                if key == 'notional' and flagged:
                    cell.fill = BREACH_FILL
                    cell.font = self.breachFont


def _writeInitialGroup(doc, row, group, figures) -> int:
    """A category's band and its products' rows from *row*; returns the
    last row written."""
    doc.sections.add(row)
    doc.cell(row, 1).value = group['category']
    for column in (1, 2):
        doc.cell(row, column).font = figures.boldFont
        doc.cell(row, column).fill = BAND
    items = group['items']
    figures.write(row, {'pct': _summedOrNone(items, 'printedPct') if items else group['weightPct'],
                        'notional': sum(i['notional'] for i in items),
                        'fee': _summedOrNone(items, 'wtdFeeBp'),
                        'cost': _weightedCost(items, 'printedPct')},
                  {'pct': _summedOrNone(items, 'initialPct') if items
                   else group.get('initialWeightPct', 0.0),
                   'notional': sum(i.get('initialNotional', 0.0) for i in items),
                   'fee': _summedOrNone(items, 'initialWtdFeeBp'),
                   'cost': _weightedCost(items, 'initialPct')}, band=True)
    for item in items:
        row += 1
        doc.cell(row, 1).value = '  ' + item['assetClass']
        doc.cell(row, 2).value = item['name']
        for column in (1, 2):
            doc.cell(row, column).font = figures.bodyFont
            doc.cell(row, column).fill = WHITE
        figures.write(row, {'pct': item['printedPct'], 'notional': item['notional'],
                            'fee': item.get('wtdFeeBp'),
                            'cost': _weightedCost([item], 'printedPct')},
                      {'pct': item['initialPct'], 'notional': item['initialNotional'],
                       'fee': item.get('initialWtdFeeBp'),
                       'cost': _weightedCost([item], 'initialPct')},
                      breaches=(bool(item.get('belowMinimum')),
                                bool(item.get('initialBelowMinimum'))))
    return row


def _ruleMeasures(doc, headerRow, totalRow, measureCount, span) -> None:
    """A light silver rule between one measure's pair and the next, from the
    measures' names down through the header to the total (D147; it once
    stopped at the header) - stated on both cells either side, and on a merged
    name's first cell too, because Excel and PowerPoint both read a merged
    cell's edges from there."""
    for rowIndex in range(headerRow - 1, totalRow + 1):
        for k in range(measureCount - 1):
            last = 2 + span * (k + 1)
            following = last + 1
            columns = [(last, 'right'), (following, 'left')]
            if rowIndex == headerRow - 1:
                columns.append((last - span + 1, 'right'))           # the merged name's origin
            for column, edge in columns:
                cell = doc.cell(rowIndex, column)
                cell.border = dict(cell.border or {}, **{edge: MEASURE_RULE})


def buildInitialAllocationDoc(model: dict, includeFees: bool = True, proposalId=None,
                              deck: bool = False):
    """A private-markets book's initial allocation against its long-term
    target, as its own table (D141; D136 put the initial figures beside the
    long-term ones in one table): per category and product, each measure -
    allocation, notional and, priced, the weighted fee - as an Initial and a
    Long-term column under the measure's name (D142: initial first), the
    measures parted by a light silver rule. No descriptive columns: the
    long-term table beside it carries those.

    Returns ``(doc, headerRow, totalRow)`` like ``buildImplementationDoc``;
    the measures' row sits directly above the header. The preamble names the
    commitment and where it is held until called. *model* must carry an
    initial allocation (``model['initial']``)."""
    initial = model['initial']
    committed = initial['commitment']
    measures = initialMeasures(includeFees, deck)
    # the slide drops the green the workbook and the screen keep (D152)
    band, tint, head = ((BAND, WHITE, HEADER_NAVY) if deck
                        else (INITIAL_BAND, INITIAL_TINT, INITIAL_HEAD))
    doc = SheetDoc('Initial Allocation')
    headFont = {'name': SANS, 'size': 12, 'bold': True, 'color': WHITE}
    bodyFont = {'name': SANS, 'size': 12}
    boldFont = {'name': SANS, 'size': 12, 'bold': True}
    initialBold = ({'name': SANS, 'size': 12, 'bold': True} if deck
                   else {'name': SANS, 'size': 12, 'bold': True, 'color': INITIAL_HEAD})
    breachFont = {'name': SANS, 'size': 11, 'bold': True, 'color': BREACH_INK}
    # the slide gives each measure a third column, the change from long-term
    # to initial, in place of the green (D152, style 3 of
    # proposals/initial-allocation-slide-styles.html)
    span = 3 if deck else 2
    count = 2 + span * len(measures)

    preamble = []
    if proposalId:
        preamble.append(['Proposal UID', proposalId])
    preamble.append(['Private Markets Commitment',
                     '${:,.0f} ({:.2f}%), invested as capital is called'.format(
                         committed['notional'], committed['weightPct'])])
    preamble.append(['Held Until Called', ' · '.join(
        '{:.2f}% {} (${:,.0f})'.format(h['weightPct'], h['category'], h['notional'])
        for h in committed['held'])])
    row = _writePreamble(doc, preamble, boldFont, bodyFont)
    row += 2                                         # a blank line, then the measures
    _writeMeasureNames(doc, row, measures, span)
    headerRow = row + 1
    _writeInitialHeader(doc, headerRow, measures, deck, headFont, head)
    doc.freeze = 'A' + str(headerRow + 1)

    figures = _InitialFigures(doc, measures, span, deck, band, tint,
                              (bodyFont, boldFont, initialBold, breachFont))
    row = headerRow
    for group in model['groups']:
        row = _writeInitialGroup(doc, row + 1, group, figures)
    row += 1
    allItems = [i for g in model['groups'] for i in g['items']]
    doc.cell(row, 1).value = 'Total'
    figures.write(row, {'pct': model['total']['weightPct'], 'notional': model['total']['notional'],
                        'fee': model['total'].get('wtdFeeBp'),
                        'cost': _weightedCost(allItems, 'printedPct')},
                  {'pct': initial['total']['weightPct'], 'notional': initial['total']['notional'],
                   'fee': initial['total'].get('wtdFeeBp'),
                   'cost': _weightedCost(allItems, 'initialPct')},
                  total=True)
    for column in range(1, count + 1):
        cell = doc.cell(row, column)
        cell.border = {'top': BLACK_THIN, 'bottom': BLACK_THIN}
        if column <= 2:
            cell.font = boldFont
            cell.fill = WHITE
    totalRow = row
    _ruleMeasures(doc, headerRow, totalRow, len(measures), span)

    doc = houseFaces(doc)
    floors = [INITIAL_WIDTHS['names'], INITIAL_WIDTHS['products']] + [
        INITIAL_WIDTHS[key] for _, key in measures for _ in range(span)]
    for column, floor in enumerate(floors, start=1):
        doc.widths[columnLetter(column)] = excelColumnWidth(doc, column, floor,
                                                            fromRow=headerRow)
    return doc, headerRow, totalRow


# --------------------------------------------------------------------- #
# Phase 2 (D120): the two pieces a second renderer needs and Excel does
# not - rendering a number format to text, and cutting a Doc into pages.
# --------------------------------------------------------------------- #

#: every number format a builder is allowed to use. renderNumber covers
#: exactly this set and refuses anything else, so a new format cannot slip
#: into the report without the deck learning to display it.
NUMBER_FORMATS = ('General', '0.00%', '0.0%', '0%', '0.0', '0.00',
                  '$#,##0', 'mmm-yy')

#: English month abbreviations, spelt out so 'mmm-yy' cannot drift with the
#: server's locale the way strftime('%b') would.
_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
           'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _fixed(value, places: int) -> str:
    """*value* to *places* decimal places, rounding halves away from zero -
    which is Excel's rounding, and not Python's round(). Scaling and
    quantising happen in Decimal via repr, so 0.2405 x 100 is 24.05 and not
    24.049999999999997."""
    quantum = Decimal(1).scaleb(-places)
    return str(Decimal(repr(float(value))).quantize(quantum, rounding=ROUND_HALF_UP))


def renderNumber(value, fmt) -> str:
    """The text Excel displays for *value* under *fmt* (D120).

    A PowerPoint table cell holds text, so what Excel resolves at display
    time this function resolves at build time. None renders as the empty
    string; a str passes through whatever the format says (as in Excel,
    where text ignores a numeric format); an unknown format raises, because
    silently guessing a display is how the two files would drift apart.

    The sign rides the value, digits ride the rounded magnitude - so a tiny
    negative that rounds to nothing still shows its minus ('-0.0%'), exactly
    as Excel prints it, and exactly why the stress rule reads the raw value
    rather than the printed one.
    """
    if value is None:
        return ''
    if isinstance(value, str):
        return value
    if fmt is None or fmt == 'General':
        if isinstance(value, bool):
            return 'TRUE' if value else 'FALSE'
        if isinstance(value, float) and value == int(value):
            return str(int(value))
        return str(value)
    if fmt == 'mmm-yy':
        if isinstance(value, datetime.date):
            return '{}-{:02d}'.format(_MONTHS[value.month - 1], value.year % 100)
        return str(value)
    if fmt in ('0.00%', '0.0%', '0%'):
        places = len(fmt) - 3 if '.' in fmt else 0
        scaled = Decimal(repr(float(value))) * 100
        quantum = Decimal(1).scaleb(-places)
        return str(scaled.quantize(quantum, rounding=ROUND_HALF_UP)) + '%'
    if fmt in ('0.0', '0.00'):
        return _fixed(value, len(fmt) - 2)
    if fmt == '$#,##0':
        magnitude = Decimal(repr(abs(float(value)))).quantize(
            Decimal(1), rounding=ROUND_HALF_UP)
        return ('-' if float(value) < 0 else '') + '$' + '{:,}'.format(int(magnitude))
    raise ValueError('renderNumber does not know the format {!r}'.format(fmt))


#: Excel's default row height, for a row the builder left unsized.
DEFAULT_ROW_PT = 15.0


class Page:
    """One slide's worth of a Doc: the header rows a page repeats, and the
    body rows it shows, both in reading order."""

    __slots__ = ('header', 'body')

    def __init__(self, header, body):
        self.header = list(header)
        self.body = list(body)


def paginate(doc: SheetDoc, budgetPt: float, headerRows=(1,),
             defaultRowPt: float = DEFAULT_ROW_PT, costOf=None):
    """Cut a Doc into pages of at most *budgetPt* points of rows (D120).

    The workbook's own convention, made explicit: *headerRows* repeat at the
    top of every page (``print_title_rows``), and a page breaks only above a
    row the builder marked as a section start - a category band, a risk
    subhead - so a break never separates a heading from its first line. A
    stretch with no mark that outgrows the budget splits where it must
    rather than overflowing the canvas.

    Pure: the Doc is read, never changed, and the same call returns the
    same pages. Row cost is the builder's height or *defaultRowPt* - or, given
    *costOf*, whatever it returns for a row index: the deck costs rows at the
    size it will actually set them in (D124). The budget includes the
    repeated headers.
    """
    header = list(headerRows)
    headSet = set(header)

    def cost(index):
        if costOf is not None:
            return costOf(index)
        row = doc.rows.get(index)
        height = row.height if row is not None and row.height is not None else None
        return height if height is not None else defaultRowPt

    body = [index for index in sorted(doc.rows) if index not in headSet]
    if not body:
        return [Page(header, [])]
    headCost = sum(cost(index) for index in header)

    pages, current = [], []
    used = headCost
    position = 0
    while position < len(body):
        index = body[position]
        rowCost = cost(index)
        if current and used + rowCost > budgetPt:
            # break above the LAST section mark inside the page, so the page
            # ends where a section ended; a page whose only mark is its own
            # first row has none to give and splits hard
            split = None
            for k in range(len(current) - 1, 0, -1):
                if current[k] in doc.sections:
                    split = k
                    break
            carry = current[split:] if split is not None else []
            page = current[:split] if split is not None else current
            pages.append(Page(header, page))
            current = list(carry)
            used = headCost + sum(cost(x) for x in current)
            continue                     # the row that overflowed goes again
        current.append(index)
        used += rowCost
        position += 1
    if current:
        pages.append(Page(header, current))
    return pages
