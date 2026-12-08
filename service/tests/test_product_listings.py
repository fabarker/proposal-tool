"""A product's listings (D207, D208, D214): the ways it can be bought - a
share class of a fund, a mandate code of a separate account - each with its
own identifiers, issue currency, hedging and figures, as facts only. They are kept
in an order the console sets by dragging them, and a proposal holds the
first, whatever its currency or its amount; nothing is ever "not offered".
The file gives a product a row per listing in their order, reads no Rank
columns, and still reads the layout before listings, a row per base
currency; a store from before listings is listed as it read, without the
rankings it once kept."""
import base64
import csv
import json
import sqlite3

import pytest

from cyrus_pmg.pmgService import dashboardRouter
from cyrus_pmg.pmgService.scenario import products, proposalRegister, rules, sleeveRepo, sleeves
from cyrus_pmg.pmgService.scenario.fixturesAdapter import FixturesScenarioPort
from cyrus_pmg.pmgService.scenario.types import BasisInput, PortfolioKey, ValidationError
from cyrus_pmg.pmgService.scenario.workbook import IMPL_COLUMNS, buildImplementationRows, implColumns

MA = sleeves.VARIANTS[0]


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    products.reload()
    yield tmp_path
    products.reload()


def _caller(kerberos='alice'):
    from cyrus_pmg.pmgService.core import accessControl
    return accessControl.UserData(kerberos, accessControl._rolesFor(kerberos))


def _held():
    """A fund an ordinary Multi-Asset sleeve holds - chosen, not attached by
    an overlay, and offered for every portfolio - with the sleeve's category
    and name."""
    for entry in sleeveRepo.listAll(MA):
        if (entry['products'] and not entry.get('problems') and not entry.get('label')
                and entry['category'] not in rules.AUTO_SLEEVE_CATEGORIES
                and entry['category'] == rules.sleeveCategory(entry['category'])):
            for row in entry['products']:
                if not products.isSma(products.get(row['productId'])):
                    return row['productId'], entry['category'], entry['name']
    raise AssertionError('no sleeve holds a fund')


def _main(pid):
    entry = products.entry(pid)
    return {k: entry['listings'][0][k] for k in products.LISTING_FIELDS}


def _list(pid, *listings, **over):
    """Save *pid* with *listings*, each its main listing's values but those
    given."""
    entry = products.entry(pid)
    fields = {k: entry[k] for k in products.PRODUCT_FIELDS}
    fields['category'] = entry['category']
    fields.update(over)
    main = _main(pid)
    fields['listings'] = [dict(main, **l) for l in listings]
    return products.update(pid, fields, user='alice', base=entry['revision'])


def _file(tmp_path, rows, name='products.csv'):
    path = tmp_path / name
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows(rows)
    return str(path)


def _upload(path):
    with open(path, 'rb') as fh:
        return base64.b64encode(fh.read()).decode('ascii')


def _rowsFor(pid, listings, base=False):
    """The export with *pid*'s one row replaced by one per entry of
    *listings*: [{column: value}], the rest of each row as the export wrote
    it - or, with *base*, in the layout before listings, each entry naming
    its BaseCurrency."""
    rows = products.exportRows()
    head = rows[0]
    at = next(n for n, r in enumerate(rows) if r[0] == pid)
    if base:
        head2 = head + ['BaseCurrency']
        lines = []
        for columns in listings:
            line = rows[at] + ['']
            for column, value in columns.items():
                line[head2.index(column)] = value
            lines.append(line)
        return [head2] + [r + [''] for r in rows[1:at]] + lines + [r + [''] for r in rows[at + 1:]]
    lines = []
    for columns in listings:
        line = list(rows[at])
        for column, value in columns.items():
            line[head.index(column)] = value
        lines.append(line)
    return rows[:at] + lines + rows[at + 1:]


def _model(port, currency, category, name, mandate=5e7):
    basis = BasisInput(currency=currency, hedging='Hedged')
    result = port.resolve_portfolio(basis, PortfolioKey(currency, 'Moderate', 'Full', False))
    chosen = {}
    for c in result['categories']:
        if c['name'] in rules.AUTO_SLEEVE_CATEGORIES:
            continue
        under = rules.sleeveCategory(c['name'])
        library = sleeves.listSleeves(under, MA)
        chosen.setdefault(under, name if under == category else library[0]['name'])
    return result, chosen, buildImplementationRows(
        result, chosen, rules.AUTO_SLEEVE_CATEGORIES, mandate, MA, False, None, None, mandate, False, currency)


def _line(model, pid):
    return next(i for g in model['groups'] for i in g['items'] if i['productId'] == pid)


# ---------------------------------------------------------------- the file ---

def test_a_file_gives_a_product_a_row_per_listing_in_its_order(store, tmp_path):
    pid, _, _ = _held()
    rows = _rowsFor(pid, [
        {'SEDOL': 'BGF0011', 'IssueCurrency': 'USD', 'Hedging': 'Unhedged'},
        {'SEDOL': 'BGF0011', 'IssueCurrency': 'GBP', 'Hedging': 'Unhedged'},
        {'SEDOL': 'BGF0022', 'IssueCurrency': 'GBP', 'Hedging': 'Hedged', 'MinimumInvestment': '1000000'}])
    byId, order = products.readFile(_file(tmp_path, rows))
    record = byId[pid]
    assert [(l['sedol'], l['issueCurrency'], l['hedging']) for l in record['listings']] == [
        ('BGF0011', 'USD', 0.0), ('BGF0011', 'GBP', 0.0), ('BGF0022', 'GBP', 100.0)]
    assert not any('ranks' in l for l in record['listings']), 'a listing is facts only (D214)'
    # the product carries its first listing's values at the top
    assert (record['sedol'], record['issueCurrency']) == ('BGF0011', 'USD')
    assert len(order) == len(set(order)), 'a product is one product, whatever its rows'


def test_rank_columns_are_not_read(store, tmp_path):
    """A file kept while listings were ranked (D207) still loads: its Rank
    columns are not read, the rows' order is the listings' order, and the
    preview says so (D214)."""
    pid, _, _ = _held()
    rows = _rowsFor(pid, [{'SEDOL': 'BXK0011', 'IssueCurrency': 'USD'}, {'SEDOL': 'BXK0022', 'IssueCurrency': 'GBP'}])
    rows[0] += ['Rank USD', 'Rank GBP']
    for r in rows[1:]:
        r += ['', '1' if r[0] == pid and 'BXK0022' in r else 'first']
    path = _file(tmp_path, rows)
    byId, _ = products.readFile(path)
    assert [l['sedol'] for l in byId[pid]['listings']] == ['BXK0011', 'BXK0022']
    preview = products.importPreview(path, _upload(path))
    assert preview['ranksIgnored']
    # and beside a BaseCurrency column, as the layout before listings
    rows = _rowsFor(pid, [{'BaseCurrency': 'All'}], base=True)
    rows[0].append('Rank GBP')
    for r in rows[1:]:
        r.append('2')
    assert pid in products.readFile(_file(tmp_path, rows, 'old.csv'))[0]


@pytest.mark.parametrize('rows, words', [
    ([{'SEDOL': 'BXK0011'}, {'SEDOL': 'BXK0011'}], 'same listing'),
    ([{'SEDOL': 'BXK0011'}, {'SEDOL': 'BXK0022', 'Style': 'Passive2'}], 'may differ between them'),
    ([{'SEDOL': 'BXK0011', 'Hedging': 'ISG Hedged'}], 'separate account'),
    ([{'SEDOL': 'BXK0011', 'RIC': 'BXK 11'}], 'RIC'),
])
def test_rows_that_cannot_be_one_product_are_refused_naming_the_row(store, tmp_path, rows, words):
    pid, _, _ = _held()
    with pytest.raises(products.BadCatalogue, match=words):
        products.readFile(_file(tmp_path, _rowsFor(pid, rows)))


def test_a_sedol_repeats_within_a_product_but_not_across_two(store, tmp_path):
    pid, _, _ = _held()
    other = next(p['productId'] for p in products.all() if p['productId'] != pid
                 and not products.isSma(p))
    rows = _rowsFor(pid, [{'SEDOL': 'B111111', 'IssueCurrency': 'USD'}, {'SEDOL': 'B111111', 'IssueCurrency': 'GBP'}])
    assert len(products.readFile(_file(tmp_path, rows))[0][pid]['listings']) == 2
    head = rows[0]
    at = next(n for n, r in enumerate(rows) if r[0] == other)
    rows[at][head.index('SEDOL')] = 'B111111'
    with pytest.raises(products.BadCatalogue, match='SEDOL B111111 is on'):
        products.readFile(_file(tmp_path, rows, 'two.csv'))
    # and a save gives another product's SEDOL no more than a file does
    _list(pid, {'sedol': 'B999999'})
    entry = products.entry(other)
    fields = {k: entry[k] for k in products.KEYS}
    fields['sedol'] = 'B999999'
    with pytest.raises(ValidationError, match='belongs to') as refused:
        products.update(other, fields, user='alice', base=entry['revision'])
    assert refused.value.field == 'listing0sedol'


def test_the_layout_before_listings_is_read_a_currency_row_a_listing(store, tmp_path):
    """D182's file: an All row, and a row per currency with values of its
    own - each read as a listing after the All row's, the name's currency
    taken off, a blank word the All row's, two alike one listing."""
    pid, _, _ = _held()
    name = products.get(pid)['name']
    rows = _rowsFor(pid, [
        {'BaseCurrency': 'All', 'SEDOL': 'BMXN001'},
        {'BaseCurrency': 'GBP', 'SEDOL': 'BGBX001', 'Strategy': name + ' (GBP)', 'ExposureCurrency': '',
         'IssueCurrency': 'GBP'},
        {'BaseCurrency': 'CHF', 'SEDOL': 'BGBX001', 'Strategy': name + ' (CHF)', 'ExposureCurrency': '',
         'IssueCurrency': 'GBP'},
        {'BaseCurrency': 'EUR', 'SEDOL': 'BMXN001', 'MinimumInvestment': '250000'}], base=True)
    found = set()
    byId, _ = products._load(_file(tmp_path, rows), strict=False, found=found)
    listed = byId[pid]['listings']
    assert 'BaseCurrency' in found
    assert [(l['sedol'], l['issueCurrency']) for l in listed] == [
        ('BMXN001', products.get(pid)['issueCurrency'] or ''), ('BGBX001', 'GBP'), ('BMXN001', 'EUR')]
    assert listed[1]['exposureCurrency'] == listed[0]['exposureCurrency'], 'a blank word is the main row\'s'
    assert listed[2]['minimumInvestment'] == 250000.0
    assert byId[pid]['name'] == name


def test_an_export_loads_back_with_nothing_to_do(store, tmp_path):
    pid, _, _ = _held()
    _list(pid, {}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged'})
    rows = products.exportRows()
    assert rows[0] == products.EXPORT_COLUMNS
    assert not [c for c in rows[0] if c.startswith('Rank')]
    mine = [r for r in rows if r[0] == pid]
    assert len(mine) == 2 and mine[1][rows[0].index('Hedging')] == '100%'
    path = _file(tmp_path, rows)
    preview = products.importPreview(path, _upload(path))
    assert not preview['added'] and not preview['changed'] and not preview['restored']
    assert not preview['legacy'] and not preview['kept'] and not preview['ranksIgnored']


def test_a_file_without_a_column_keeps_what_the_catalogue_holds_of_it(store, tmp_path):
    """No Benchmark or Hedging column: each listing keeps its own, matched
    to the one it is (D204, D207)."""
    pid, _, _ = _held()
    _list(pid, {'benchmark': 'Bench A'},
          {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged', 'benchmark': 'Bench B'})
    rows = products.exportRows()
    head = rows[0]
    keep = [n for n, c in enumerate(head) if c not in ('Benchmark', 'Hedging')]
    trimmed = [[r[n] for n in keep] for r in rows]
    path = _file(tmp_path, trimmed)
    preview = products.importPreview(path, _upload(path))
    assert not preview['changed'], preview['changed']


def test_a_file_without_mandate_codes_leaves_an_smas_coded_listings_whole(store, tmp_path):
    sma = next(p for p in products.all() if products.isSma(p) and p['ownCategory'] != products.EQUITY_CATEGORY)
    pid = sma['productId']
    _list(pid, {'code': 'C-USD', 'issueCurrency': 'USD'}, {'code': 'C-GBP', 'issueCurrency': 'GBP'})
    rows = products.exportRows()
    head = rows[0]
    keep = [n for n, c in enumerate(head) if c != 'MandateCode']
    # the file's one row for the SMA, its name changed
    lines = [[r[n] for n in keep] for r in rows if r[0] != pid]
    first = next(r for r in rows if r[0] == pid)
    first = [first[n] for n in keep]
    first[[head[n] for n in keep].index('Strategy')] = 'Renamed SMA'
    path = _file(tmp_path, lines[:1] + [first] + lines[1:])
    preview = products.importPreview(path, _upload(path))
    assert [k['productId'] for k in preview['kept']] == [pid]
    products.importFile(path, _upload(path), user='alice', base=preview['revision'])
    after = products.entry(pid)
    assert after['name'] == 'Renamed SMA'
    assert [l['code'] for l in after['listings']] == ['C-USD', 'C-GBP']


# -------------------------------------------------------------- the checks ---

def test_a_listing_says_its_hedging_as_a_percentage(store):
    """D224: the hedging is the proportion hedged, 0 to 100, on any fund's
    class or any SMA's mandate; the words it was read as their percentage;
    either may be ticked ISG (D226), and ISG Hedged is an SMA's word."""
    pid, _, _ = _held()
    for given, level in (('Hedged', 100.0), ('50%', 50.0), (' 75 ', 75.0), (0, 0.0), (33.3, 33.3),
                         ('Unhedged', 0.0), ('', None)):
        assert _list(pid, {'hedging': given})['listings'][0]['hedging'] == level, given
    for given in ('120', '-5%', 'half', True):
        with pytest.raises(ValidationError, match='a percentage from 0 to 100') as refused:
            _list(pid, {'hedging': given})
        assert refused.value.field == 'listing0hedging'
    with pytest.raises(ValidationError, match='ISG Hedged is a separate account') as refused:
        _list(pid, {'hedging': 'ISG Hedged'})
    out = _list(pid, {'hedging': '100', 'isg': 'Yes'})
    assert (out['listings'][0]['hedging'], out['listings'][0]['isg']) == (100.0, 'Yes')
    equity = next(p for p in products.all() if products.isSma(p) and p['ownCategory'] == products.EQUITY_CATEGORY)
    out = _list(equity['productId'], {'code': 'EQ-1', 'hedging': 'ISG Hedged'})
    assert (out['listings'][0]['hedging'], out['listings'][0]['isg']) == (50.0, 'Yes')
    out = _list(equity['productId'], {'code': 'EQ-1', 'hedging': '80%', 'isg': 'x'},
                {'code': 'EQ-1', 'hedging': '80%', 'isg': ''})
    assert [(l['hedging'], l['isg']) for l in out['listings']] == [(80.0, 'Yes'), (80.0, '')], \
        'the ISG tick tells two mandates apart'
    assert products.hedgingText(out['listings'][0]) == '80% \u00b7 ISG'
    # any SMA may give its hedging now, not only a Public Equity one
    bond = next(p for p in products.all() if products.isSma(p) and p['ownCategory'] != products.EQUITY_CATEGORY)
    assert _list(bond['productId'], {'hedging': '100'})['listings'][0]['hedging'] == 100.0


def test_a_mandate_code_is_an_smas_and_one_products_withdrawn_or_not(store):
    pid, _, _ = _held()
    # a fund's listing may carry a mandate code too (D225)
    assert _list(pid, {'code': 'X1'})['listings'][0]['code'] == 'X1'
    smas = [p['productId'] for p in products.all() if products.isSma(p)
            and p['ownCategory'] != products.EQUITY_CATEGORY]
    _list(smas[0], {'code': 'M34', 'issueCurrency': 'USD'}, {'code': 'M34', 'issueCurrency': 'EUR'},
          {'code': 'M34', 'issueCurrency': 'GBP'})
    assert [l['code'] for l in products.entry(smas[0])['listings']] == ['M34'] * 3, 'one code, three currencies'
    with pytest.raises(ValidationError, match='belongs to'):
        _list(smas[1], {'code': 'm34'})


def test_a_save_that_says_nothing_of_the_listings_keeps_them(store):
    pid, _, _ = _held()
    _list(pid, {}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP'})
    entry = products.entry(pid)
    fields = {k: entry[k] for k in products.KEYS}
    fields['productCost'] = 0.77
    out = products.update(pid, fields, user='alice', base=entry['revision'])
    assert [l['sedol'] for l in out['listings']] == [entry['listings'][0]['sedol'], 'BGBX001']
    assert out['listings'][0]['productCost'] == 0.77 and out['productCost'] == 0.77
    assert out['listings'][1]['productCost'] == entry['listings'][1]['productCost']


def test_ranks_given_with_a_listing_are_not_kept(store):
    pid, _, _ = _held()
    out = _list(pid, {'ranks': {'GBP': 5}}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'ranks': {'GBP': 1}})
    assert [l['sedol'] for l in out['listings']][1] == 'BGBX001', 'the order given, not a ranking'
    assert not any('ranks' in l for l in out['listings'])


def test_the_listings_are_put_in_a_new_order_and_the_first_is_held(store):
    """The card's drag (D214): a new version with the listings in the order
    asked, the first's values at the top, and nothing else moved."""
    pid, _, _ = _held()
    first = _main(pid)['sedol'] or products.NO_TICKER
    _list(pid, {}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged', 'productCost': 0.31},
          {'sedol': 'BXVX001', 'issueCurrency': 'EUR'})
    entry = products.entry(pid)
    out = products.reorder(pid, [1, 2, 0], user='alice', base=entry['revision'])
    assert [l['sedol'] for l in out['listings']][:2] == ['BGBX001', 'BXVX001']
    assert (out['sedol'], out['issueCurrency'], out['hedging'], out['productCost']) == ('BGBX001', 'GBP', 100.0, 0.31)
    assert out['revision'] == entry['revision'] + 1
    assert products.asHeld(products.get(pid))['sedol'] == 'BGBX001'
    words = products.history(pid)[0]['changeWords']
    assert words == ['Listing order {} → BGBX001, then BXVX001, then {}'.format(
        ', then '.join([first, 'BGBX001', 'BXVX001']), first)], words
    for order, said in (([0, 1, 2], 'already'), ([0, 1], 'once'), ([0, 0, 1], 'once'), ([2, 1, True], 'once'),
                        ('2,1,0', 'once')):
        with pytest.raises(ValidationError, match='order the listings are in' if said == 'already' else said):
            products.reorder(pid, order, user='alice', base=out['revision'])
    with pytest.raises(products.StaleError):
        products.reorder(pid, [1, 0, 2], user='alice', base=entry['revision'])
    # the route says the same
    body = dashboardRouter.reorderRepositoryProduct({'productId': pid, 'order': [2, 1, 0], 'base': out['revision']},
                                                    caller=_caller())
    assert [l['sedol'] for l in body['product']['listings']][-1] == 'BGBX001'


def test_the_history_names_listings_and_their_order(store):
    pid, _, _ = _held()
    before = products.entry(pid)['listings'][0]['sedol'] or '—'
    _list(pid, {}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged'})
    words = products.history(pid)[0]['changeWords']
    assert any(w.startswith('Listing BGBX001 — → GBP · 100% hedged') for w in words), words
    assert not [w for w in words if w.startswith('Listing order')], 'one added at the end moves nothing'
    _list(pid, {'productCost': 0.61}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged'})
    words = products.history(pid)[0]['changeWords']
    assert any(w.startswith('Total expense ratio of {} '.format(before)) for w in words), words
    # one put first is the one held: the order is said
    main = _main(pid)
    _list(pid, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged'}, main)
    words = products.history(pid)[0]['changeWords']
    assert 'Listing order {}, then BGBX001 → BGBX001, then {}'.format(before, before) in words, words


# -------------------------------------------------------- what is held ---

def test_a_proposal_holds_the_first_listing_whatever_its_currency(store):
    pid, _, _ = _held()
    _list(pid, {'sedol': 'BMXN001'}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP'},
          {'sedol': 'BGBY001', 'issueCurrency': 'GBP', 'hedging': 'Hedged'})
    held = products.asHeld(products.get(pid))
    assert (held['sedol'], held['listing']) == ('BMXN001', 'BMXN001')
    assert 'ranked' not in held and 'offered' not in held
    assert not hasattr(products, 'inCurrency') and not hasattr(products, 'pickListing')


def test_the_library_a_proposal_is_served_holds_the_first_listing(store):
    pid, category, name = _held()
    _list(pid, {'sedol': 'BMXN001'}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged'})

    def served(currency):
        body = dashboardRouter.listSleeves(category, MA, currency=currency)
        sleeve = next(s for s in body['sleeves'] if s['name'] == name)
        return next(p for p in sleeve['products'] if p['productId'] == pid)
    assert served('GBP')['sedol'] == served('CHF')['sedol'] == 'BMXN001'
    products.reorder(pid, [1, 0], user='alice', base=products.entry(pid)['revision'])
    gbp, usd = served('GBP'), served('USD')
    assert (gbp['sedol'], gbp['hedging'], gbp['issueCurrency']) == ('BGBX001', 100.0, 'GBP')
    assert usd['sedol'] == 'BGBX001', 'the first listing, in any currency'


def test_below_the_first_listings_minimum_a_line_does_not_step_down(store):
    """D214: the line holds the first listing whatever its amount - one
    after it with a smaller minimum plays no part - and is flagged below its
    minimum, as before."""
    port = FixturesScenarioPort()
    pid, category, name = _held()
    _list(pid, {'sedol': 'BBGG001', 'minimumInvestment': 1e12},
          {'sedol': 'BSML001', 'issueCurrency': 'GBP', 'hedging': 'Hedged', 'minimumInvestment': 1000,
           'productCost': 0.9})
    _, _, gbp = _model(port, 'GBP', category, name)
    line = _line(gbp, pid)
    assert line['sedol'] == 'BBGG001' and line['belowMinimum'] and 'steppedFrom' not in line
    products.reorder(pid, [1, 0], user='alice', base=products.entry(pid)['revision'])
    _, _, gbp = _model(port, 'GBP', category, name)
    line = _line(gbp, pid)
    assert (line['sedol'], line['hedging'], line['productCost']) == ('BSML001', 100.0, 0.9)
    assert not line['belowMinimum']


def test_the_model_has_nothing_not_offered_and_the_sheet_shows_the_listing(store):
    port = FixturesScenarioPort()
    pid, category, name = _held()
    _list(pid, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'hedging': 'Hedged'})
    _, _, chf = _model(port, 'CHF', category, name)
    assert 'unavailable' not in chf
    line = _line(chf, pid)
    assert (line['issueCurrency'], line['hedging']) == ('GBP', 100.0)
    # the workbook's sheet names the issue currency beside the income, and no
    # longer the class letter or the hedging (D242); the deck neither
    assert IMPL_COLUMNS.index('Issue Currency') == IMPL_COLUMNS.index('Income') + 1
    assert 'Issue Currency' in implColumns(True) and 'Hedging' not in implColumns(False)
    assert 'Issue Currency' not in implColumns(True, deck=True)
    assert 'Hedging' not in implColumns(False, deck=True)


def test_the_register_records_the_listing_a_line_held(store):
    fields = proposalRegister._ITEM_FIELDS
    for field in ('issueCurrency', 'hedging', 'code', 'listing', 'steppedFrom'):
        assert field in fields
    # and the share class and listing it held (D218)
    for field in ('isin', 'income', 'shareClass', 'ukReporting', 'domicile', 'ucits',
                  'exchange', 'cusip', 'sedol'):
        assert field in fields
    assert 'quotationUnit' not in fields, 'D219'
    assert 'ticker' not in fields and 'regulation' not in fields, 'D220'
    # never a cost
    assert not {'productCost', 'distributionYield', 'minimumInvestment'} & set(fields)


def test_the_mandate_file_and_its_routes_are_gone(store):
    paths = {r.path for r in dashboardRouter.router.routes}
    assert not [p for p in paths if '/mandates' in p and 'repository' in p]
    assert not hasattr(products, 'mandatePreview') and not hasattr(products, 'offeredIn')


# --------------------------------------------- a store from before them ---

def _legacyStore(path):
    """A sleeve store of schema 16 with a product's values by currency and
    an SMA's mandates - the shape the move to listings reads."""
    conn = sleeveRepo.connection()
    conn.close()
    raw = sqlite3.connect(str(path))
    raw.row_factory = sqlite3.Row
    return raw


def test_a_store_from_before_listings_is_listed_as_it_read(store):
    pid, _, _ = _held()
    sma = next(p for p in products.all() if products.isSma(p) and p['ownCategory'] == products.EQUITY_CATEGORY)
    raw = _legacyStore(store / 'sleeves.db')
    with raw:
        raw.execute("UPDATE products SET listings = '', currencies = ?, ticker = 'BMXN001' WHERE productId = ?",
                    (json.dumps({'GBP': {'ticker': 'GBX', 'minimumInvestment': 750000.0, 'offered': True},
                                 'CHF': {'offered': False}}), pid))
        raw.execute("UPDATE products SET listings = '', mandates = ? WHERE productId = ?", (json.dumps([
            {'code': 'EQ-U', 'currency': 'USD', 'hedging': 'Unhedged', 'productCost': None,
             'minimumInvestment': None, 'distributionYield': None, 'benchmark': ''},
            {'code': 'EQ-H', 'currency': 'USD', 'hedging': 'Hedged', 'productCost': 0.7,
             'minimumInvestment': None, 'distributionYield': None, 'benchmark': 'MSCI H'}]), sma['productId']))
        revision = int(raw.execute("SELECT value FROM meta WHERE key = 'catalogueRevision'").fetchone()[0])
        # as a store of schema 16 had it: no listings column at all
        raw.execute('ALTER TABLE products DROP COLUMN listings')
        raw.execute("UPDATE meta SET value = '16' WHERE key = 'schemaVersion'")
    raw.close()
    products.reload()
    # read before the move, through a read-only connection: listed as it reads
    early = products.get(pid)
    assert [l['minimumInvestment'] for l in early['listings']][1] == 750000.0 and len(early['listings']) == 2
    assert not any('ticker' in l for l in early['listings']), 'a ticker is not kept (D220)'
    assert not any('ranks' in l for l in early['listings'])
    # the move: the column, each product with more than its main values listed
    conn = sleeveRepo.connection()
    try:
        assert int(conn.execute("SELECT value FROM meta WHERE key = 'schemaVersion'").fetchone()[0]) == sleeveRepo.SCHEMA_VERSION
        stored = conn.execute('SELECT listings, currencies, ticker FROM products WHERE productId = ?', (pid,)).fetchone()
        assert json.loads(stored['listings'])[1]['minimumInvestment'] == 750000.0
        # what it was listed from is left where it was, for the code before listings
        assert json.loads(stored['currencies'])['GBP']['ticker'] == 'GBX' and stored['ticker'] == 'BMXN001'
        assert int(conn.execute("SELECT value FROM meta WHERE key = 'catalogueRevision'").fetchone()[0]) == revision + 1
    finally:
        conn.close()
    products.reload()
    equity = products.entry(sma['productId'])
    assert [(l['code'], l['hedging']) for l in equity['listings']] == [('EQ-H', 100.0), ('EQ-U', 0.0)], \
        'the words it was stored as read as the percentage (D224)'
    assert equity['listings'][0]['productCost'] == 0.7 and equity['listings'][0]['benchmark'] == 'MSCI H'
    assert equity['listings'][1]['productCost'] == sma['productCost'], 'a figure the mandate left blank is the product\'s'
    # an older version reads as it is listed, so the history shows no move
    assert all(not h['changeWords'] or h['action'] != 'seeded' for h in products.history(pid))
    # the next save writes the listings alone
    _list(pid, {'sedol': 'BMXN001'}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'minimumInvestment': 750000.0},
          {'sedol': 'BGBY001', 'issueCurrency': 'EUR'})
    conn = sleeveRepo.connection()
    try:
        assert conn.execute('SELECT currencies FROM products WHERE productId = ?', (pid,)).fetchone()[0] == ''
    finally:
        conn.close()


def test_the_vocabulary_offers_every_listings_words(store):
    pid, _, _ = _held()
    _list(pid, {}, {'sedol': 'BGBX001', 'issueCurrency': 'GBP', 'benchmark': 'A New Index'},
          assetClass='A Brand New Class')
    vocab = products.vocabulary()
    assert 'A Brand New Class' in vocab['assetClass'] and 'A New Index' in vocab['benchmark']
    assert 'GBP' in vocab['issueCurrency']
    assert 'hedging' not in vocab, 'the hedging is a percentage (D224)'


# --------------------------------------------------- the catalogue line ---

def test_the_catalogue_line_reads_the_first_listing():
    """D214, D218: a line is its product at the first listing of its first
    share class, the one a proposal holds - named by its ISIN, else its
    SEDOL (D220) - with a count, the cells its listings differ in, a search
    that names another listing by its SEDOL or its ISIN, its classes counted,
    and a flag when the held listing is above the open mandate. There is no
    View as and no ranking."""
    import os
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'generator', 'js', 'repository.js')
    with open(path, encoding='utf-8') as fh:
        source = fh.read()
    helpers = source[source.index('/* catalogue-helpers-begin'):source.index('/* catalogue-helpers-end */')]
    edited = source[source.index('var CAT_EDITED'):source.index('/* product-editor-helpers-end */')]
    script = helpers + edited + '''
var L = function (isin, t, i, h, min) { return { isin: isin, sedol: t, cusip: '', code: '', issueCurrency: i, hedging: h, income: 'Accumulating',
  shareClass: '', classCurrency: h === 100 ? i : 'USD', exposureCurrency: h === 100 ? i : 'USD', domicile: 'IE',
  productCost: 0.5, distributionYield: null, minimumInvestment: min, benchmark: '', exchange: 'LSE' }; };
var gef = { productId: 'gef', name: 'GEF', vehicle: 'ETF', liquidity: 'Daily', category: 'Equity', provider: 'GSAM',
  listings: [L('IE0000000021', 'BGF0011', 'USD', 0, 3000000), L('IE0000000021', 'BGF0033', 'GBP', 0, 3000000),
             L('IE0000000039', 'BGF0022', 'GBP', 100, 1000000), L('', 'BGF0044', 'EUR', 100, 3000000)] };
var one = { productId: 'one', name: 'One', vehicle: 'ETF', liquidity: 'Daily', category: 'Equity',
  listings: [L('', 'BXN0001', 'USD', '', 5000)] };
one.listings[0].domicile = '';
var out = {};
out.rows = catEnrich([gef, one], [], 2000000).map(function (r) {
  return { t: r.v.ident, tooBig: r.tooBig, count: r.count, classes: r.classes, varies: Object.keys(r.varies).sort(),
           keys: Object.keys(r).sort() };
});
var row = catEnrich([gef, one], [], 2000000)[0];
var hit = catMatched(row, 'bgf0022', 2000000);
out.matched = [hit.v.ident, hit.v.sedol, hit.matched, hit.tooBig, catMatched(row, 'bgf0011', null).matched,
               catMatched(row, 'ie0000000039', null).v.sedol];
out.values = [catValuesOf(row, 'hedging'), catValuesOf(row, 'issueCurrency'), catValuesOf(row, 'classes'),
              catValuesOf(row, 'income'), catValuesOf(row, 'provider'), catValuesOf(row, 'shareClass'),
              catValuesOf(catEnrich([one], [], null)[0], 'domicile'), catValuesOf(catEnrich([one], [], null)[0], 'provider')];
out.search = catFilter(catEnrich([gef, one], [], null), { query: 'bgf0044', filters: {} }).map(function (r) { return r.p.productId; });
out.isin = catFilter(catEnrich([gef, one], [], null), { query: 'ie0000000039', filters: {} }).map(function (r) { return r.p.productId; });
out.groups = catClasses(gef).map(function (g) { return g.listings.map(function (l) { return l.sedol; }); });
process.stdout.write(JSON.stringify(out));
'''
    got = json.loads(subprocess.run([node, '-e', script], capture_output=True, text=True, check=True).stdout)
    gefRow, oneRow = got['rows']
    assert (gefRow['t'], oneRow['t']) == ('IE0000000021', '—'), 'the held class\'s ISIN, else a dash (D236)'
    assert gefRow['tooBig'], 'the first listing needs more than the mandate, whatever the others take'
    assert not oneRow['tooBig'] and oneRow['count'] == 1 and oneRow['varies'] == []
    assert (gefRow['count'], gefRow['classes'], oneRow['classes']) == (4, 3, 1)
    assert gefRow['varies'] == ['classCurrency', 'exposureCurrency', 'hedging', 'ident', 'isin', 'issueCurrency',
                                'minimumInvestment', 'sedol']
    assert gefRow['keys'] == ['books', 'categories', 'classes', 'count', 'listing', 'matched', 'net', 'p', 'tooBig',
                              'used', 'v', 'varies']
    assert got['matched'] == ['IE0000000039', 'BGF0022', True, True, False, 'BGF0022'], \
        'a matched listing shows, by its SEDOL or its ISIN; the flag is still the first\'s'
    assert got['values'] == [['0%', '100%'], ['USD', 'GBP', 'EUR'], ['Several classes'], ['Accumulating'],
                             ['GSAM'], ['Not stated'], ['Not stated'], ['Not stated']]
    assert got['search'] == ['gef'] and got['isin'] == ['gef']
    assert got['groups'] == [['BGF0011', 'BGF0033'], ['BGF0022'], ['BGF0044']], 'one ISIN is one class'
    assert "key: 'unranked'" not in source and 'data-catview' not in source, 'no Unranked in filter, no View as'


def _catalogueHelpers(script):
    """The catalogue's pure helpers run through node, with *script* after them."""
    import os
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'generator', 'js', 'repository.js')
    with open(path, encoding='utf-8') as fh:
        source = fh.read()
    helpers = source[source.index('/* catalogue-helpers-begin'):source.index('/* catalogue-helpers-end */')]
    edited = source[source.index('var CAT_EDITED'):source.index('/* product-editor-helpers-end */')]
    fixture = r"""
var L = function (isin, t, i, h, min, cost) { return { isin: isin, sedol: t, cusip: '', code: '', issueCurrency: i, hedging: h,
  income: 'Accumulating', shareClass: '', classCurrency: h === 100 ? i : 'USD', exposureCurrency: h === 100 ? i : 'USD',
  domicile: 'IE', productCost: cost, distributionYield: null, minimumInvestment: min, benchmark: '', exchange: 'LSE' }; };
var gef = { productId: 'gef', name: 'GEF', vehicle: 'ETF', liquidity: 'Daily', category: 'Equity', provider: 'GSAM',
  listings: [L('IE0000000021', 'BGF0011', 'USD', 0, 3000000, 0.30), L('IE0000000021', 'BGF0033', 'GBP', 0, 3000000, 0.30),
             L('IE0000000039', 'BGF0022', 'GBP', 100, 1000000, 0.10), L('', 'BGF0044', 'EUR', 100, 3000000, 0.20)] };
gef.listings[2].className = 'GBP Hedged Acc';
var sma = { productId: 'sma', name: 'SMA', vehicle: 'SMA', liquidity: 'Daily', category: 'Equity',
  listings: [L('', '', 'USD', 0, 1000, 0.40), L('', '', 'GBP', 100, 1000, 0.05)] };
var one = { productId: 'one', name: 'One', vehicle: 'ETF', liquidity: 'Daily', category: 'Equity',
  listings: [L('', 'BXN0001', 'USD', '', 5000, 0.25)] };
var products = catEnrich([gef, sma, one], [], 2000000);
var lines = catListingRows(products, 2000000);
/* a row by its product and its listing's place, to read by */
var at = function (r) { return r.one ? r.p.productId + '#' + catListings(r.p).indexOf(r.listing) : r.p.productId; };
var ids = function (rs) { return rs.map(at); };
var line = function (name) { return lines.filter(function (r) { return at(r) === name; })[0]; };
var none = { query: '', filters: {} };
var out = {};
"""
    got = subprocess.run([node, '-e', helpers + edited + fixture + script + '\nprocess.stdout.write(JSON.stringify(out));'],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(got), source


def test_the_catalogue_listed_by_listing_searches_filters_and_sorts_each_listing():
    """D300. Listed by listing, every listing of every product is a row of
    its own, in its product's class order: named by its class (a mandate's
    code place for an SMA), the held one marked, its own minimum flagged.
    The search, the facets and their counts and the sort read the row's own
    listing alone - a product's other listings neither pass it nor count -
    while the product view still reads every listing of a product. The view
    is a link, and the file it exports has a row per listing."""
    got, source = _catalogueHelpers(r"""
out.rows = lines.map(function (r) {
  return [at(r), catListingTag(r), r.isHeld, r.tooBig, r.v.ident, r.v.sedol, r.one, Object.keys(r.varies).length];
});
out.hedged = ids(catFilter(lines, { query: '', filters: { hedging: ['100%'] } }));
out.hedgedProducts = ids(catFilter(products, { query: '', filters: { hedging: ['100%'] } }));
out.gbp = ids(catFilter(lines, { query: '', filters: { issueCurrency: ['GBP'] } }));
out.isin = ids(catFilter(lines, { query: 'ie0000000021', filters: {} }));
out.name = ids(catFilter(lines, { query: 'gef', filters: {} }));
out.sorted = ids(catSort(catFilter(lines, none), { key: 'productCost', dir: 'asc' }));
out.own = ids(catSort(catFilter(lines, none), null));
out.counts = catFacets(lines, [{ key: 'hedging', byLevel: true }, { key: 'vehicle' }], none, null);
out.values = [catValuesOf(lines[0], 'hedging'), catValuesOf(lines[0], 'issueCurrency'), catValuesOf(products[0], 'hedging')];
out.words = [catCountWords(7, 7, 3, true, false), catCountWords(3, 7, 1, true, false), catCountWords(1, 1, 1, true, true),
             catCountWords(3, 3, 3, false, false), catCountWords(2, 3, 2, false, false), catCountWords(1, 1, 1, false, true)];
""")
    assert got['rows'] == [
        ['gef#0', 'class 1', True, True, 'IE0000000021', 'BGF0011', True, 0],
        ['gef#1', 'class 1', False, True, 'IE0000000021', 'BGF0033', True, 0],
        ['gef#2', 'GBP Hedged Acc', False, False, 'IE0000000039', 'BGF0022', True, 0],
        ['gef#3', 'class 3', False, True, '—', 'BGF0044', True, 0],
        ['sma#0', 'code 1', True, False, '—', '', True, 0],
        ['sma#1', 'code 2', False, False, '—', '', True, 0],
        ['one#0', 'class 1', True, False, '—', 'BXN0001', True, 0],
    ], 'a row per listing in class order, each at its own listing, its own minimum flagged'
    assert got['hedged'] == ['gef#2', 'gef#3', 'sma#1'], 'a facet keeps the listings that say it'
    assert got['hedgedProducts'] == ['gef', 'sma'], 'the product view still reads any of a product\'s listings'
    assert got['gbp'] == ['gef#1', 'gef#2', 'sma#1']
    assert got['isin'] == ['gef#0', 'gef#1'], 'a search for an ISIN keeps its class\'s listings alone'
    assert got['name'] == ['gef#0', 'gef#1', 'gef#2', 'gef#3'], 'a search for the strategy keeps all its listings'
    assert got['sorted'] == ['sma#1', 'gef#2', 'gef#3', 'one#0', 'gef#0', 'gef#1', 'sma#0'], 'sorted listing by listing'
    assert got['own'] == ['gef#0', 'gef#1', 'gef#2', 'gef#3', 'sma#0', 'sma#1', 'one#0']
    assert {c['value']: c['count'] for c in got['counts']['hedging']} == {'100%': 3, '0%': 3, 'Not stated': 1}
    assert {c['value']: c['count'] for c in got['counts']['vehicle']} == {'ETF': 5, 'SMA': 2}, 'counts are listings'
    assert got['values'] == [['0%'], ['USD'], ['0%', '100%']]
    assert got['words'] == ['7 listings · 3 products', 'Showing 3 of 7 listings · 1 product', '1 withdrawn listing · 1 product',
                            '3 products', 'Showing 2 of 3', '1 withdrawn product']
    # the view is a link, and the file it exports leads with the listing's class
    assert "if (cat.listings) q.set('group', 'listings');" in source
    assert "cat.listings = q.get('group') === 'listings';" in source
    assert 'data-catgroup="listings"' in source


def test_a_listings_row_keeps_its_name_wherever_it_stands_in_the_order():
    """D300. A listing's row is named by its product's ID and a short key of
    what makes the listing the one it is - never its place - so a pin, the
    cursor and a link still name it after the product's listings are put in
    another order. The name cannot be read as a product's: a tab divides it,
    and a product ID cannot hold one. Two listings alike in every value that
    names them are told apart by their place."""
    got, _ = _catalogueHelpers(r"""
var names = {}; lines.forEach(function (r) { names[at(r)] = r.lid; });
out.lids = lines.map(function (r) { return r.lid; });
out.keys = catListingKeys(gef);
/* the same product with its listings turned round */
var turned = { productId: 'gef', name: 'GEF', vehicle: 'ETF', liquidity: 'Daily', category: 'Equity', provider: 'GSAM',
               listings: gef.listings.slice().reverse() };
var again = catListingRows(catEnrich([turned], [], null), null);
out.kept = gef.listings.map(function (l, i) {
  return again.filter(function (r) { return r.listing === l; })[0].lid === names['gef#' + i];
});
out.twins = catListingKeys({ productId: 't', vehicle: 'ETF', listings: [L('', 'A', 'USD', 0, 1, 1), L('', 'A', 'USD', 0, 1, 1)] });
out.odd = [catPinProduct('a#b,c'), catPinProduct('a#b' + CAT_LID_SEP + 'k')];
""")
    lids = got['lids']
    assert len(set(lids)) == 7 and all(lid.count('\t') == 1 for lid in lids)
    assert [lid.split('\t')[0] for lid in lids] == ['gef'] * 4 + ['sma'] * 2 + ['one']
    assert all(k.replace('.', '').isalnum() for k in got['keys']), 'a key is safe in a link'
    assert got['kept'] == [True, True, True, True], 'the name follows the listing, not its place'
    assert got['twins'][1] == got['twins'][0] + '.2'
    assert got['odd'] == ['a#b,c', 'a#b'], 'only the tab divides a row\'s name'


def test_a_tick_is_a_products_or_one_listings_and_compare_reads_each_at_its_own():
    """D300. A pin names a product - read at the listing a proposal holds -
    or one listing of it. A product's line is ticked by any pin of the
    product and takes them all with it; a listing's row by its own pin, or,
    the held one, by its product's. The tick-all box ticks every row shown,
    or with all ticked none. Compare reads each pin's own row, so two
    listings of one product stand side by side and each is marked best on
    its own; the ticks withdrawn together are their products, once each."""
    got, source = _catalogueHelpers(r"""
var g0 = line('gef#0'), g2 = line('gef#2'), s1 = line('sma#1'), gp = products[0];
var show = function (pins) { return pins.map(function (pin) { var r = catPinnedRows([pin], products, lines)[0]; return r ? at(r) : '?'; }); };
var pins = catPinsToggled([], g2);
out.one = [show(pins), catRowPinned(pins, g2), catRowPinned(pins, g0), catRowPinned(pins, gp)];
pins = catPinsToggled(pins, s1);
out.two = show(pins);
out.offProduct = show(catPinsToggled(pins, gp));          /* the product's line takes its listing's pin */
out.offListing = show(catPinsToggled(pins, g2));
/* a product's pin ticks its held listing's row, and that row unticks it */
out.held = [catRowPinned(['gef'], g0), catRowPinned(['gef'], g2), show(catPinsToggled(['gef'], g0)), show(catPinsToggled(['gef'], g2))];
out.all = show(catPinsAll(pins, lines));
out.none = show(catPinsAll(catPinsAll(pins, lines), lines));
out.allProducts = show(catPinsAll([], products));
out.someProducts = show(catPinsAll(pins, products));     /* two of three ticked: the third joins them */
out.gone = show(['gef', 'no-such', 'gef' + CAT_LID_SEP + 'zz', g2.lid]);
out.products = catPinProducts([g2.lid, 'gef', s1.lid, g0.lid]);
var compared = catPinnedRows([g0.lid, g2.lid, 'sma'], products, lines);
out.compared = compared.map(at);
var best = catBest(compared);
out.best = [best.productCost === g2.lid, best.productCost === catPinOf(compared[1]), catPinOf(compared[2])];
""")
    assert got['one'] == [['gef#2'], True, False, True]
    assert got['two'] == ['gef#2', 'sma#1']
    assert got['offProduct'] == ['sma#1'] and got['offListing'] == ['sma#1']
    assert got['held'] == [True, False, [], ['gef', 'gef#2']]
    assert got['all'] == ['gef#2', 'sma#1', 'gef#0', 'gef#1', 'gef#3', 'sma#0', 'one#0'], 'the ticks stand, the rest join them'
    assert got['none'] == []
    assert got['allProducts'] == ['gef', 'sma', 'one']
    assert got['someProducts'] == ['gef#2', 'sma#1', 'one']
    assert got['gone'] == ['gef', '?', '?', 'gef#2'], 'a pin whose product or listing has gone names no row'
    assert got['products'] == ['gef', 'sma']
    assert got['compared'] == ['gef#0', 'gef#2', 'sma'], 'two listings of one product, and a product at its held listing'
    assert got['best'] == [True, True, 'sma'], 'the cheaper listing is marked, not its product twice'
    for wired in ('catPinnedRows(cat.pins, catRows(), catListingLines())', "data-catpin=\"' + esc(catPinOf(row))",
                  'catPinProducts(cat.pins).map(prdEntry)', 'cat.pins = catPinsAll(cat.pins, catVisible());',
                  'return prdViewHtml(catCardRow(row))'):
        assert wired in source, wired


def test_the_catalogues_rows_follow_rules_said_once():
    """D300. What a click, the g key and a change of rows do is said in
    functions of their own, so the page and this suite read one rule: a
    click on the open product's row shuts its card - listed by listing only
    that very listing's, another listing's moving the card's mark; g goes
    round the three kinds of rows; a change of rows brings the columns those
    rows start with unless a choice was made; and a draw reaches whole parts
    of the rows, not counting a shut band's."""
    got, source = _catalogueHelpers(r"""
var s = function (o) { var b = { detail: 'gef', cursor: 'gef', cursorListing: 'L1', listings: true }; for (var k in o) b[k] = o[k]; return b; };
out.click = [catClickShuts(s({}), 'gef', 'L1'), catClickShuts(s({}), 'gef', 'L2'), catClickShuts(s({}), 'sma', 'L9'),
             catClickShuts(s({ detail: null }), 'gef', 'L1'), catClickShuts(s({ cursor: 'sma' }), 'gef', 'L1'),
             catClickShuts(s({ listings: false }), 'gef', undefined), catClickShuts(s({ listings: false, detail: 'sma' }), 'gef', undefined)];
out.round = [catNextRows({ group: true, listings: false }), catNextRows({ group: false, listings: false }),
             catNextRows({ group: false, listings: true })];
var start = ['provider', 'className', 'shareClass', 'exchange', 'sedol', 'code'];
var listed = catHiddenAtStart(true, start);
out.columns = [listed, catHiddenAtStart(false, start).length,
               catHiddenAfter(start, false, true, start), catHiddenAfter(listed, true, false, start),
               catHiddenAfter(['provider'], false, true, start), catHiddenAfter([], true, false, start),
               catHiddenAfter(start, false, false, start) === start];
var es = [{ shut: false }, { shut: true }, { shut: true }, { shut: false }];
out.need = [catDrawNeed(es, 0), catDrawNeed(es, 3), CAT_CHUNK,
            catDrawNeed(new Array(CAT_CHUNK + 1).fill({ shut: false }), CAT_CHUNK)];
""")
    assert got['click'] == [True, False, False, False, False, True, False]
    assert got['round'] == ['flat', 'listings', 'category']
    listed, n, toListed, back, chosen, shownAll, same = got['columns']
    assert listed == ['provider', 'shareClass', 'code'] and n == 6
    assert toListed == listed and back == ['provider', 'className', 'shareClass', 'exchange', 'sedol', 'code']
    assert chosen == ['provider'] and shownAll == [] and same, 'a choice of columns is kept'
    assert got['need'] == [300, 300, 300, 600]
    for wired in ('var shut = catClickShuts(cat, ds.catrow, lid);', 'catSetRows(catNextRows(cat));',
                  'cat.hidden = catHiddenAfter(cat.hidden, was, cat.listings, CAT_HIDDEN);',
                  "catCountWords(n, all, cat.listings ? catShownIds().length : n, cat.listings, cat.withdrawn)",
                  'entries.slice(0, limit)', "if (el.id === 'catSearch') { cat.query = el.value; catTyped(); return; }",
                  'catNearEnd(e.target)'):
        assert wired in source, wired


def test_every_column_filters_from_its_header():
    """D301. Every column of the catalogue has its own filter: a column the
    rail has ticks the rail's own values, so the two agree; a short list of
    values the rail does not have (asset class, source, exchange, exchange
    country, benchmark) ticks its own; a name or a code filters by the text
    it contains; a figure by a lowest and a highest, typed as 0.25, $5m or
    250k. A product's line passes where one of its listings passes every
    listing column's filter at once, and shows that listing, as a search
    does; a listing's row reads its own. A blank figure is never in range."""
    got, source = _catalogueHelpers(r"""
gef.assetClass = 'Government'; gef.source = 'Internal'; sma.source = 'External';
products = catEnrich([gef, sma, one], [], 2000000);
lines = catListingRows(products, 2000000);
var st = function (where, filters) { return { query: '', filters: filters || {}, where: where }; };
var pass = function (rows, where, filters) { return ids(catFilter(rows, st(where, filters))); };
out.kinds = Object.keys(CAT_COLUMN_FILTERS).map(function (k) { return k + ':' + catColumnKind(k); });
out.facets = ['vehicle', 'lastEditedAt', 'hedging', 'assetClass', 'benchmark', 'ident', 'productCost'].map(catColumnFacet);
out.amounts = ['0.25', ' 1,000 ', '$5m', '250k', '1.5bn', '.5', '', 'abc', '5mm', '-0.1'].map(function (t) { var n = catAmount(t); return n === null ? null : isNaN(n) ? 'NaN' : n; });
out.on = [catWhereOn({ text: ' ' }), catWhereOn({ text: 'x' }), catWhereOn({ min: '', max: '' }), catWhereOn({ min: 'abc', max: '' }), catWhereOn({ min: '', max: '0.2' })];
out.cheap = pass(lines, { productCost: { min: '', max: '0.2' } });
out.cheapProducts = pass(products, { productCost: { min: '', max: '0.2' } });
out.shown = catFilter(products, st({ productCost: { min: '', max: '0.2' } })).map(function (r) { var s = catShownAt(r, st({ productCost: { min: '', max: '0.2' } }), 2000000); return [r.p.productId, s.v.sedol || s.v.productCost, !!s.matched]; });
/* one listing must pass both at once: none of gef's is GBP-issued and under 0.1 */
out.together = pass(products, { productCost: { min: '', max: '0.1' }, ident: { text: 'ie0000000021' } });
out.isin = pass(lines, { ident: { text: '039' } });
out.name = pass(products, { name: { text: 'ma' } });
out.blankYield = pass(lines, { distributionYield: { min: '0', max: '' } });
out.used = pass(products, { used: { min: '1', max: '' } });
out.min = pass(lines, { minimumInvestment: { min: '2m', max: '' } });
out.bad = pass(products, { productCost: { min: 'abc', max: '' } });
out.asset = [catValuesOf(products[0], 'assetClass'), catValuesOf(products[1], 'assetClass'), catValuesOf(products[1], 'source'), catValuesOf(lines[0], 'exchange')];
out.assetTick = pass(products, {}, { assetClass: ['Not stated'] });
out.counts = catFacets(lines, [{ key: 'source' }], st({ productCost: { min: '', max: '0.2' } }), null).source;
out.params = catWhereParams({ ident: { text: ' IE00 ' }, productCost: { min: '', max: '0.2' }, minimumInvestment: { min: 'abc', max: '' }, nope: { text: 'x' } });
out.back = catWhereFrom(out.params.concat([['w.productCost2', '1~2'], ['f.vehicle', 'ETF'], ['w.ident', '']]));
out.dropped = catDropHidden({ vehicle: ['ETF'], assetClass: ['Government'], exchange: ['LSE'], edited: ['Last 7 days'] },
                            { sedol: { text: 'B0' }, productCost: { min: '', max: '1' } },
                            ['vehicle', 'exchange', 'sedol', 'lastEditedAt'], ['vehicle', 'edited', 'hedging']);
""")
    kinds = dict(k.split(':') for k in got['kinds'])
    import re
    columns = re.findall(r"\{ key: '(\w+)'", source[source.index('var CAT_COLUMNS = ['):source.index('var CAT_NUMERIC')])
    assert len(columns) == 30 and sorted(kinds) == sorted(columns), 'every column has a filter'
    assert [k for k, v in kinds.items() if v == 'text'] == ['name', 'ident', 'className', 'ric', 'cusip', 'sedol', 'code']
    assert [k for k, v in kinds.items() if v == 'range'] == ['productCost', 'distributionYield', 'net', 'minimumInvestment', 'used']
    assert got['facets'] == ['vehicle', 'edited', 'hedging', 'assetClass', 'benchmark', None, None]
    assert got['amounts'] == [0.25, 1000, 5e6, 250e3, 1.5e9, 0.5, None, 'NaN', 'NaN', -0.1]
    assert got['on'] == [False, True, False, False, True]
    assert got['cheap'] == ['gef#2', 'gef#3', 'sma#1'], 'TER up to 0.20, 0.20 itself included'
    assert got['cheapProducts'] == ['gef', 'sma']
    assert got['shown'] == [['gef', 'BGF0022', True], ['sma', 0.05, True]], 'the line moves to the listing the filter names'
    assert got['together'] == [], 'one listing must pass every listing column at once'
    assert got['isin'] == ['gef#2']
    assert got['name'] == ['sma'], 'a product column reads the product'
    assert got['blankYield'] == [], 'a blank figure is never in range'
    assert got['used'] == []
    assert got['min'] == ['gef#0', 'gef#1', 'gef#3']
    assert got['bad'] == ['gef', 'sma', 'one'], 'a bound that cannot be read filters nothing'
    assert got['asset'] == [['Government'], ['Not stated'], ['External'], ['LSE']]
    assert got['assetTick'] == ['sma', 'one']
    assert {c['value']: c['count'] for c in got['counts']} == {'Internal': 2, 'External': 1, 'Not stated': 0}, \
        'a list of values counts what the other filters leave'
    assert got['params'] == [['w.ident', 'IE00'], ['w.productCost', '~0.2']]
    assert got['back'] == {'ident': {'text': 'IE00'}, 'productCost': {'min': '', 'max': '0.2'}}
    assert got['dropped'] == {'filters': {'vehicle': ['ETF'], 'assetClass': ['Government'], 'edited': ['Last 7 days']},
                              'where': {'productCost': {'min': '', 'max': '1'}}}, \
        'a column taken away lets go of its own filter; the rail keeps what it shows'
    for wired in ('catWherePasses(row, state.where)', 'catShownAt(row, cat, mandate)', 'catFiltButtonHtml(c)',
                  'catWhereParams(cat.where).forEach', 'cat.where = catWhereFrom(pairs);', '+ catFiltPopHtml()',
                  "cat.query = ''; cat.filters = {}; cat.where = {};", 'catLetGoHidden(); render(); return;',
                  "if (e.key === 'Escape' && catFiltOpenKey())", '.cat-chipwrap, .cat-fpop'):
        assert wired in source, wired


def test_a_columns_list_of_values_selects_all_at_once():
    """D301. A column's menu of values has Select all: every value it lists -
    or, narrowed by its find box, every one found - ticked at once, keeping
    the ticks there; with all of them ticked, unticking it takes them off
    and leaves any other tick. It reads all, some or none."""
    got, source = _catalogueHelpers(r"""
out.add = catTickAll(['ETF'], ['SMA', 'ETF', 'LP'], true);
out.off = catTickAll(['ETF', 'Ltd', 'SMA'], ['SMA', 'ETF', 'LP'], false);
out.none = catTickAll([], ['A'], false);
out.states = [catTickedOf(['A', 'B'], ['A', 'B']), catTickedOf(['A'], ['A', 'B']), catTickedOf([], ['A', 'B']),
              catTickedOf(['C'], ['A', 'B']), catTickedOf(['A'], [])];
""")
    assert got['add'] == ['ETF', 'SMA', 'LP'], 'the ticks there keep their place, the rest join them'
    assert got['off'] == ['Ltd'], 'a tick outside the list stays'
    assert got['none'] == []
    assert got['states'] == ['all', 'some', 'none', 'none', 'none']
    for wired in ('data-catfall="', "(fv.find ? 'Select all found' : 'Select all')",
                  'catTickAll(fv.chosen, fv.found.map(function (v) { return v.value; }), e.target.checked)',
                  "box.indeterminate = box.getAttribute('data-mixed') === '1';"):
        assert wired in source, wired
