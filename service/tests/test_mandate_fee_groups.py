"""An SMA's mandates each name the fee group they are priced by (D263): a
strategy's USD mandate may be priced by one group of the fee card and its
GBP mandate by another, so a proposal is priced by the group of the mandate
it holds. Every mandate names one; a fund's listings all have the
product's; a mandate stored before reads at the product's; and the fee
card knows a group one mandate alone is priced by."""
import base64
import copy
import csv
import json
import os
import shutil
import sqlite3
import subprocess

import pytest

from cyrus_pmg.pmgService.scenario import feeCard, fees, products, rules, sleeveRepo, sleeves
from cyrus_pmg.pmgService.scenario.fixturesAdapter import FixturesScenarioPort
from cyrus_pmg.pmgService.scenario.types import BasisInput, PortfolioKey, ValidationError
from cyrus_pmg.pmgService.scenario.workbook import buildImplementationRows

MA = sleeves.VARIANTS[0]
HERE = os.path.dirname(os.path.abspath(__file__))
JS = os.path.join(HERE, '..', '..', 'generator', 'js')
BONDS = 'Investment Grade Fixed Income'


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    products.reload()
    feeCard._forget()
    yield tmp_path
    products.reload()
    feeCard._forget()


def _heldSma():
    """A bond SMA an ordinary Multi-Asset sleeve holds, and the sleeve's name."""
    for entry in sleeveRepo.listAll(MA):
        if entry['category'] == BONDS and entry['products'] and not entry.get('problems') \
                and not entry.get('label'):
            for row in entry['products']:
                if products.isSma(products.get(row['productId'])):
                    return row['productId'], entry['name']
    raise AssertionError('no bond sleeve holds an SMA')


def _fund():
    return next(p['productId'] for p in products.all() if p['vehicle'] == 'ETF')


def _list(pid, *listings, **over):
    """Save *pid* with *listings*, each its main listing's values but those
    given, and the product's values but *over*."""
    entry = products.entry(pid)
    fields = {k: entry[k] for k in products.PRODUCT_FIELDS}
    fields['category'] = entry['category']
    fields.update(over)
    main = {k: entry['listings'][0][k] for k in products.LISTING_FIELDS}
    fields['listings'] = [dict(main, **l) for l in listings]
    return products.update(pid, fields, user='alice', base=entry['revision'])


USD = {'code': 'CM-USD', 'issueCurrency': 'USD', 'exposureCurrency': 'USD', 'feeGroup': 'Core Active'}
GBP = {'code': 'CM-GBP', 'issueCurrency': 'GBP', 'exposureCurrency': 'GBP', 'feeGroup': 'Passive'}


def _file(tmp_path, rows, name='products.csv'):
    path = tmp_path / name
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows(rows)
    return str(path)


def _upload(path):
    with open(path, 'rb') as fh:
        return base64.b64encode(fh.read()).decode('ascii')


def _rowsFor(pid, listings):
    """The export with *pid*'s rows replaced by one per entry of *listings*."""
    rows = products.exportRows()
    head = rows[0]
    at = next(n for n, r in enumerate(rows) if r[0] == pid)
    end = at
    while end < len(rows) and rows[end][0] == pid:
        end += 1
    lines = []
    for columns in listings:
        line = list(rows[at])
        for column, value in columns.items():
            line[head.index(column)] = value
        lines.append(line)
    return rows[:at] + lines + rows[end:]


def _node(script):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    done = subprocess.run([node, '-e', script], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def _js(name):
    with open(os.path.join(JS, name), encoding='utf-8') as fh:
        return fh.read()


# ------------------------------------------------------------ the catalogue ---

def test_each_mandate_of_an_sma_names_the_fee_group_it_is_priced_by(store):
    """The mandates of one strategy may be priced by different groups; the
    product carries its first mandate's, as it does every value of a
    listing; and the history says which mandate moved."""
    sma, _ = _heldSma()
    assert products.LISTING_FIELDS[-1] == 'feeGroup' and 'feeGroup' not in products.PRODUCT_FIELDS
    assert 'feeGroup' in products.FUND_PRODUCT_FIELDS, 'a fund\'s is still the product\'s'
    out = _list(sma, USD, GBP)
    assert [l['feeGroup'] for l in out['listings']] == ['Core Active', 'Passive']
    assert out['feeGroup'] == 'Core Active', 'the product carries its first mandate\'s'
    assert products.get(sma)['listings'][1]['feeGroup'] == 'Passive'
    words = products.history(sma)[0]['changeWords']
    assert any(w.startswith('Listing CM-GBP') and w.endswith('fee group Passive') for w in words), words
    # one mandate moved to another group: the others stay, and the line names it
    out = _list(sma, USD, dict(GBP, feeGroup='Specialist Active'))
    assert products.history(sma)[0]['changeWords'] == ['Fee group of CM-GBP Passive → Specialist Active']
    assert [l['feeGroup'] for l in out['listings']] == ['Core Active', 'Specialist Active']
    # a value at the top level is the first mandate's, as every listing value is
    entry = products.entry(sma)
    whole = dict({k: entry[k] for k in products.PRODUCT_FIELDS}, category=entry['category'], feeGroup='Passive')
    out = products.update(sma, whole, user='alice', base=entry['revision'])
    assert [l['feeGroup'] for l in out['listings']] == ['Passive', 'Specialist Active']
    assert products.history(sma)[0]['changeWords'] == ['Fee group of CM-USD Core Active → Passive']


def test_a_mandate_that_names_no_fee_group_or_one_off_the_card_is_refused(store):
    sma, _ = _heldSma()
    with pytest.raises(ValidationError) as refused:
        _list(sma, USD, dict(GBP, feeGroup=''))
    assert refused.value.field == 'listing1feeGroup'
    assert 'Choose the fee group of listing 2 (CM-GBP)' in refused.value.message
    assert 'each mandate of an SMA names' in refused.value.message
    with pytest.raises(ValidationError) as refused:
        _list(sma, USD, dict(GBP, feeGroup='Bespoke'))
    assert refused.value.field == 'listing1feeGroup' and 'not on the fee card' in refused.value.message
    assert 'listing 2 (CM-GBP)' in refused.value.message
    with pytest.raises(ValidationError) as refused:
        _list(sma, USD, dict(GBP, feeGroup='passive'))
    assert 'spelled Passive' in refused.value.message
    # nothing was saved
    assert len(products.entry(sma)['listings']) == 1


def test_a_funds_listings_all_have_the_products_fee_group(store):
    pid = _fund()
    was = products.entry(pid)['feeGroup']
    other = next(g for g in fees.feeGroups() if g != was)
    out = _list(pid, {'issueCurrency': 'USD', 'exchange': 'LSE'},
                {'issueCurrency': 'EUR', 'exchange': 'Xetra', 'feeGroup': other}, feeGroup=was)
    assert [l['feeGroup'] for l in out['listings']] == [was, was]
    # the product's moved: every listing follows, and it is said once
    out = _list(pid, {'issueCurrency': 'USD', 'exchange': 'LSE'},
                {'issueCurrency': 'EUR', 'exchange': 'Xetra'}, feeGroup=other)
    assert [l['feeGroup'] for l in out['listings']] == [other, other] and out['feeGroup'] == other
    assert products.history(pid)[0]['changeWords'] == ['Fee group {} → {}'.format(was, other)]


def test_a_mandate_stored_before_it_named_a_fee_group_reads_at_the_products(store):
    """Nothing is priced differently until someone gives a mandate another
    group: a product kept before reads each mandate at the product's, and
    reading it is no change."""
    sma, _ = _heldSma()
    _list(sma, dict(USD, feeGroup='Core Active'), dict(GBP, feeGroup='Core Active'))
    conn = sqlite3.connect(os.environ['SCENARIO_SLEEVES_DB'])
    kept = json.loads(conn.execute('SELECT listings FROM products WHERE productId = ?', (sma,)).fetchone()[0])
    assert all(l['feeGroup'] == 'Core Active' for l in kept), 'a save keeps each mandate\'s'
    for listing in kept:
        del listing['feeGroup']
    conn.execute('UPDATE products SET listings = ? WHERE productId = ?', (json.dumps(kept), sma))
    conn.commit()
    conn.close()
    products.reload()
    entry = products.entry(sma)
    assert [l['feeGroup'] for l in entry['listings']] == ['Core Active', 'Core Active']
    assert products.asHeld(products.get(sma), 'GBP', category=BONDS)['feeGroup'] == 'Core Active'
    with pytest.raises(ValidationError, match='Nothing has changed'):
        _list(sma, *[{k: l[k] for k in products.LISTING_FIELDS} for l in entry['listings']])
    # and a version from before goes back in force as it reads
    out = _list(sma, USD, GBP)
    assert [l['feeGroup'] for l in out['listings']] == ['Core Active', 'Passive']
    first = products.history(sma)[-1]['revision']
    back = products.revert(sma, first, user='alice', base=out['revision'])
    assert [l['feeGroup'] for l in back['listings']] == ['Core Active']


# ------------------------------------------------------------------ the file ---

def test_an_smas_rows_may_differ_in_fee_group_and_a_funds_may_not(store, tmp_path):
    sma, _ = _heldSma()
    mine = [{'MandateCode': 'CM-USD', 'IssueCurrency': 'USD', 'ExposureCurrency': 'USD', 'FeeGroup': 'Core Active'},
            {'MandateCode': 'CM-GBP', 'IssueCurrency': 'GBP', 'ExposureCurrency': 'GBP', 'FeeGroup': 'Passive'}]
    path = _file(tmp_path, _rowsFor(sma, mine))
    byId, _ = products.readFile(path)
    assert [l['feeGroup'] for l in byId[sma]['listings']] == ['Core Active', 'Passive']
    assert byId[sma]['feeGroup'] == 'Core Active'
    preview = products.importPreview(path, _upload(path))
    moved = next(c for c in preview['changed'] if c['productId'] == sma)
    assert any('fee group Passive' in w for w in moved['changeWords'])
    products.importFile(path, _upload(path), user='alice', base=preview['revision'])
    assert [l['feeGroup'] for l in products.entry(sma)['listings']] == ['Core Active', 'Passive']
    # the export writes each mandate's on its row, and loads back as it is
    rows = products.exportRows()
    written = [dict(zip(rows[0], r)) for r in rows[1:] if r[0] == sma]
    assert [r['FeeGroup'] for r in written] == ['Core Active', 'Passive']
    again = _file(tmp_path, rows, 'again.csv')
    assert not products.importPreview(again, _upload(again))['changed']
    # every row names one, and one the card prices
    with pytest.raises(products.BadCatalogue, match='Choose a fee group'):
        products.readFile(_file(tmp_path, _rowsFor(sma, [mine[0], dict(mine[1], FeeGroup='')]), 'blank.csv'))
    with pytest.raises(products.BadCatalogue, match='not on the fee card'):
        products.readFile(_file(tmp_path, _rowsFor(sma, [mine[0], dict(mine[1], FeeGroup='Bespoke')]), 'off.csv'))
    # a fund's rows share the product's
    pid = _fund()
    was = products.entry(pid)['feeGroup']
    other = next(g for g in fees.feeGroups() if g != was)
    rows = _rowsFor(pid, [{'IssueCurrency': 'USD', 'Exchange': 'LSE'},
                          {'IssueCurrency': 'EUR', 'Exchange': 'Xetra', 'FeeGroup': other}])
    with pytest.raises(products.BadCatalogue, match='fee group') as refused:
        products.readFile(_file(tmp_path, rows, 'fund.csv'))
    assert 'an SMA\'s mandates\' asset class and fee group' in str(refused.value)


def test_a_file_without_mandate_codes_keeps_each_mandates_fee_group(store, tmp_path):
    """Such a file cannot say which row is which mandate, so the mandates
    stay as they are - priced apart, each by its own group; priced by one
    group, by the one the file gives the product."""
    sma, _ = _heldSma()
    _list(sma, USD, GBP)
    rows = products.exportRows()
    at = rows[0].index('MandateCode')
    group = rows[0].index('FeeGroup')
    bare, seen = [], set()
    for n, row in enumerate(rows):
        if n and row[0] == sma:
            if sma in seen:
                continue
            seen.add(sma)
            row = list(row)
            row[group] = 'Specialist Active'
        bare.append([c for k, c in enumerate(row) if k != at])
    path = _file(tmp_path, bare, 'no-codes.csv')
    preview = products.importPreview(path, _upload(path))
    assert sma not in [c['productId'] for c in preview['changed']], 'priced apart: each keeps its own'
    assert sma in [k['productId'] for k in preview['kept']]
    # priced by one group: the file's moves them all
    entry = products.entry(sma)
    _list(sma, dict(USD, feeGroup='Core Active'), dict(GBP, feeGroup='Core Active'))
    preview = products.importPreview(path, _upload(path))
    moved = next(c for c in preview['changed'] if c['productId'] == sma)
    assert moved['changeWords'] == ['Fee group of CM-USD Core Active → Specialist Active',
                                    'Fee group of CM-GBP Core Active → Specialist Active']
    assert entry['revision'] < products.entry(sma)['revision']


# ------------------------------------------------------------ the proposal ---

def _model(name, currency):
    basis = BasisInput(currency=currency, hedging='Hedged')
    result = FixturesScenarioPort().resolve_portfolio(basis, PortfolioKey(currency, 'Moderate', 'Full', False))
    chosen = {}
    for c in result['categories']:
        if c['name'] in rules.AUTO_SLEEVE_CATEGORIES:
            continue
        under = rules.sleeveCategory(c['name'])
        chosen.setdefault(under, name if under == BONDS else sleeves.listSleeves(under, MA)[0]['name'])
    return buildImplementationRows(result, chosen, rules.AUTO_SLEEVE_CATEGORIES, 5e7, MA,
                                   False, 'RDR', None, 5e7, False, currency)


def test_a_proposal_is_priced_by_the_fee_group_of_the_mandate_it_holds(store):
    """A proposal in USD holds the USD mandate and is priced by its group;
    one in GBP holds the GBP mandate and is priced by that one's. The page
    holds and prices as the server does."""
    sma, name = _heldSma()
    _list(sma, USD, GBP)
    product = products.get(sma)
    assert products.asHeld(product, 'USD', category=BONDS)['feeGroup'] == 'Core Active'
    assert products.asHeld(product, 'GBP', category=BONDS)['feeGroup'] == 'Passive'
    assert products.asHeld(product, 'CHF', category=BONDS)['feeGroup'] == 'Core Active', 'none in CHF: the first'
    rates = {g: fees.productFee('RDR', fees.DEFAULT_LEVEL, g, topAccountSize=5e7, mandateSize=5e7)
             for g in ('Core Active', 'Passive')}
    assert rates['Core Active'] != rates['Passive'], 'the card prices the two apart'
    for currency, code, group in (('USD', 'CM-USD', 'Core Active'), ('GBP', 'CM-GBP', 'Passive')):
        model = _model(name, currency)
        line = next(i for g in model['groups'] for i in g['items'] if i['productId'] == sma)
        assert (line['code'], line['feeGroup']) == (code, group)
        assert line['managementFee'] == rates[group]
    # the page: the line holds the mandate's fee group with its other values
    source = _js('implementation.js')
    start = source.index('var HELD_FIELDS = ')
    page = source[start:source.index('\nfunction implItem(', start)]
    old = dict(product, listings=[{k: v for k, v in l.items() if k != 'feeGroup'} for l in product['listings']])
    got = _node(page + "\nvar BASE = 'USD', App = { basis: function () { return { currency: BASE }; } };\n"
                + 'var sma = ' + json.dumps(product) + ', old = ' + json.dumps(old) + ', cat = ' + json.dumps(BONDS) + ';\n'
                + "var out = [HELD_FIELDS.indexOf('feeGroup') !== -1, heldProduct(sma, cat).feeGroup];\n"
                + "BASE = 'GBP'; out.push(heldProduct(sma, cat).feeGroup, heldProduct(sma, cat).code, heldProduct(old, cat).feeGroup);\n"
                + 'process.stdout.write(JSON.stringify(out));')
    assert got == [True, 'Core Active', 'Passive', 'CM-GBP', 'Core Active'], \
        'a listing served without a fee group keeps the product\'s'
    assert sorted(json.loads(json.dumps(list(products.LISTING_FIELDS)))) == sorted(
        _node(page + '\nprocess.stdout.write(JSON.stringify(HELD_FIELDS));')), 'the page holds what the server does'


# ------------------------------------------------------------ the fee card ---

def _card():
    return copy.deepcopy(feeCard.describe()['card'])


def _probe(*mandates):
    return {'productId': 'probe-sma', 'name': 'Probe SMA', 'assetClass': 'Global Equity', 'style': 'Active',
            'vehicle': 'SMA', 'source': 'Internal', 'liquidity': 'Daily',
            'listings': [dict({'exposureCurrency': 'USD', 'productCost': 0.2}, **m) for m in mandates]}


def test_the_fee_card_knows_a_group_one_mandate_is_priced_by(store):
    """A group a mandate names cannot be removed, and the refusal names the
    product and the mandate; renamed, it takes the mandate with it and
    leaves the product's others; and a withdrawn product whose mandate's
    group has gone cannot come back as it was."""
    card = _card()
    card['feeGroups'].append('Thematic')
    card['rates']['RDR']['Thematic'] = copy.deepcopy(card['rates']['RDR']['Passive'])
    feeCard.save(card, 'New group', user='alice', base=1)
    made = products.create(_probe({'code': 'P-USD', 'issueCurrency': 'USD', 'feeGroup': 'Passive'},
                                  {'code': 'P-EUR', 'issueCurrency': 'EUR', 'feeGroup': 'Thematic'}), user='alice')
    assert made['feeGroup'] == 'Passive' and [l['feeGroup'] for l in made['listings']] == ['Passive', 'Thematic']
    usage = feeCard.describe()['usage']
    assert usage['Thematic'] == [{'productId': 'probe-sma', 'name': 'Probe SMA', 'mandates': ['P-EUR']}]
    assert {'productId': 'probe-sma', 'name': 'Probe SMA', 'mandates': ['P-USD']} in usage['Passive']
    assert all(not h['mandates'] for h in usage['Passive'] if h['productId'] != 'probe-sma'), \
        'a product priced by the one group names no mandate'
    assert 'probe-sma' in products.feeGroupUsage()['Thematic'] and 'probe-sma' in products.feeGroupUsage()['Passive']
    gone = _card()
    gone['feeGroups'].remove('Thematic')
    del gone['rates']['RDR']['Thematic']
    with pytest.raises(ValidationError) as refused:
        feeCard.save(gone, 'drop it', user='alice', base=2)
    assert refused.value.field == 'feeGroups'
    assert 'prices 1 product: Probe SMA (P-EUR)' in refused.value.message
    # renamed: the mandate follows, the product's other stays
    named = _card()
    named['feeGroups'][named['feeGroups'].index('Thematic')] = 'Satellite'
    named['rates']['RDR']['Satellite'] = named['rates']['RDR'].pop('Thematic')
    saved = feeCard.save(named, 'Say Satellite', user='alice', base=2, renames=[['Thematic', 'Satellite']])
    assert saved['productsMoved'] == 1
    entry = products.entry('probe-sma')
    assert [l['feeGroup'] for l in entry['listings']] == ['Passive', 'Satellite'] and entry['feeGroup'] == 'Passive'
    top = products.history('probe-sma')[0]
    assert 'renamed from Thematic to Satellite' in top['note']
    assert top['changeWords'] == ['Fee group of P-EUR Thematic → Satellite']
    # a product's first mandate's group renamed: the product carries the new name
    again = _card()
    again['feeGroups'][again['feeGroups'].index('Passive')] = 'Index'
    again['rates']['RDR']['Index'] = again['rates']['RDR'].pop('Passive')
    feeCard.save(again, 'Say Index', user='alice', base=3, renames=[['Passive', 'Index']])
    entry = products.entry('probe-sma')
    assert [l['feeGroup'] for l in entry['listings']] == ['Index', 'Satellite'] and entry['feeGroup'] == 'Index'
    assert all(l['feeGroup'] == 'Index' for p in products.all() if not products.isSma(p)
               and p['feeGroup'] == 'Index' for l in p['listings']), 'a fund moves whole'
    assert 'Passive' not in products.feeGroupUsage()
    # withdrawn, its mandate's group may go; then it cannot come back as it was
    products.withdraw('probe-sma', user='alice')
    last = _card()
    last['feeGroups'].remove('Satellite')
    del last['rates']['RDR']['Satellite']
    feeCard.save(last, 'drop it', user='alice', base=4)
    with pytest.raises(ValidationError) as refused:
        products.restore('probe-sma', user='alice')
    assert refused.value.field == 'feeGroup'
    assert 'fee group Satellite, which is no longer on the fee card' in refused.value.message


# ------------------------------------------------------------- the console ---

def _helpers():
    source = _js('repository.js')
    start = source.index('/* product-editor-helpers-begin')
    return source[start:source.index('/* product-editor-helpers-end */')]


SMA = {'productId': 'probe-sma', 'name': 'Probe SMA', 'provider': 'GSAM', 'category': BONDS,
       'assetClass': 'US Fixed Income', 'style': 'Active', 'vehicle': 'SMA', 'source': 'Internal',
       'liquidity': 'Daily', 'feeGroup': 'Core Active',
       'listings': [
           {'code': 'P-USD', 'className': '', 'issueCurrency': 'USD', 'assetClass': 'US Fixed Income',
            'hedging': None, 'isg': '', 'income': None, 'exposureCurrency': 'USD', 'productCost': 0.2,
            'distributionYield': None, 'minimumInvestment': None, 'benchmark': '', 'feeGroup': 'Core Active'},
           {'code': 'P-GBP', 'className': '', 'issueCurrency': 'GBP', 'assetClass': 'US Fixed Income',
            'hedging': None, 'isg': '', 'income': None, 'exposureCurrency': 'GBP', 'productCost': 0.2,
            'distributionYield': None, 'minimumInvestment': None, 'benchmark': '', 'feeGroup': 'Passive'}]}
CTX = {'isNew': False, 'feeGroups': ['Passive', 'Core Active', 'Specialist Active'], 'categories': [BONDS]}


def test_the_form_gives_each_mandate_its_fee_group_and_the_product_none():
    """The draft holds each mandate's group in its own box; the payload
    sends them, the product's being its first mandate's; a mandate without
    one, or with one off the card, is a problem on its box and the product
    has no fee group problem of its own; and what moved is named by
    mandate."""
    old = dict(SMA, listings=[{k: v for k, v in l.items() if k != 'feeGroup'} for l in SMA['listings']])
    fund = {'productId': 'probe-etf', 'name': 'Probe ETF', 'assetClass': 'Equity', 'style': 'Passive',
            'vehicle': 'ETF', 'source': 'Internal', 'liquidity': 'Daily', 'feeGroup': 'Passive',
            'listings': [{'isin': 'IE0000000021', 'income': 'Accumulating', 'exposureCurrency': 'USD',
                          'productCost': 0.12, 'issueCurrency': 'USD', 'exchange': 'LSE', 'feeGroup': 'Passive'},
                         {'isin': 'IE0000000021', 'income': 'Accumulating', 'exposureCurrency': 'USD',
                          'productCost': 0.12, 'issueCurrency': 'GBP', 'exchange': 'LSE', 'feeGroup': 'Passive'}]}
    got = _node(_helpers() + '''
var p = %s, old = %s, fund = %s, ctx = %s, out = {};
var d = prdDraftFrom(p);
out.boxes = d.classes.map(function (c) { return c.feeGroup; });
out.same = prdChanges(p, d);
out.payload = [prdPayload(d).feeGroup, prdPayload(d).listings.map(function (l) { return l.feeGroup; })];
out.clean = prdProblems(d, ctx);
d.classes[1].feeGroup = 'Specialist Active';
out.moved = prdChanges(p, d);
d.classes[0].feeGroup = 'Passive';
out.first = [prdPayload(d).feeGroup, prdChanges(p, d).map(function (c) { return c.label; })];
d = prdDraftFrom(p); d.classes[1].feeGroup = ''; d.feeGroup = '';
out.blank = prdProblems(d, ctx);
d = prdDraftFrom(p); d.classes[0].feeGroup = 'Bespoke';
out.off = prdProblems(d, ctx);
out.one = (function () { var q = JSON.parse(JSON.stringify(p)); q.listings = [q.listings[0]];
  var e = prdDraftFrom(q); e.classes[0].feeGroup = ''; return prdProblems(e, ctx); })();
out.old = (function () { var e = prdDraftFrom(old); return [e.classes.map(function (c) { return c.feeGroup; }), prdChanges(old, e)]; })();
out.boxOf = [prdBoxOf(d, 'listing1feeGroup'), prdBoxOf(d, 'feeGroup'), prdBoxOf(prdDraftFrom(fund), 'feeGroup')];
out.groups = [prdFeeGroups(p), prdFeeGroups(old), prdFeeGroups(fund)];
var f = prdDraftFrom(fund);
out.fund = { boxes: f.classes.map(function (c) { return c.feeGroup; }),
  payload: prdPayload(f).listings.map(function (l) { return l.feeGroup; }), same: prdChanges(fund, f) };
f.feeGroup = '';
out.fundBlank = prdProblems(f, Object.assign({}, ctx, { categories: null }));
f = prdDraftFrom(fund); f.feeGroup = 'Core Active';
out.fundMoved = prdChanges(fund, f);
f.vehicle = 'SMA'; prdSplitClasses(f);
out.madeSma = f.classes.map(function (c) { return c.feeGroup; });
f.classes[0].feeGroup = 'Specialist Active'; f.vehicle = 'ETF'; prdJoinFeeGroups(f);
out.madeFund = [f.feeGroup, f.classes.map(function (c) { return c.feeGroup; })];
out.fields = prdBoxFields(d).filter(function (x) { return x.base === 'feeGroup'; }).map(function (x) { return x.key; });
process.stdout.write(JSON.stringify(out));
''' % (json.dumps(SMA), json.dumps(old), json.dumps(fund), json.dumps(CTX)))
    assert got['boxes'] == ['Core Active', 'Passive'] and got['same'] == []
    assert got['payload'] == ['Core Active', ['Core Active', 'Passive']]
    assert got['clean'] == {}
    assert got['moved'] == [{'key': 'listing:P-GBP:feeGroup', 'label': 'Fee group of P-GBP',
                             'before': 'Passive', 'after': 'Specialist Active'}]
    assert got['first'] == ['Passive', ['Fee group of P-USD', 'Fee group of P-GBP']], \
        'the product carries its first mandate\'s, and is not said to have moved apart from it'
    assert list(got['blank']) == ['class1feeGroup'], 'an SMA has no fee group of the product\'s to choose'
    assert got['blank']['class1feeGroup'] == ('Choose the fee group of mandate code 2: each mandate names the one '
                                              'the fee card prices it by.')
    assert got['off'] == {'class0feeGroup': 'The fee group Bespoke of mandate code 1 is not on the fee card.'}
    assert got['one'] == {'class0feeGroup': 'Choose the fee group: each mandate names the one the fee card '
                                            'prices it by.'}
    assert got['old'] == [['Core Active', 'Core Active'], []], 'a mandate kept before has the product\'s'
    assert got['boxOf'] == ['class1feeGroup', 'class0feeGroup', 'feeGroup']
    assert got['groups'] == [['Core Active', 'Passive'], ['Core Active'], ['Passive']]
    assert got['fund'] == {'boxes': [''], 'payload': ['Passive', 'Passive'], 'same': []}, \
        'a fund\'s class has no fee group of its own: its listings are sent the product\'s'
    assert got['fundBlank'] == {'feeGroup': 'Choose a fee group: it is how the fee card prices the product.'}
    assert got['fundMoved'] == [{'key': 'feeGroup', 'label': 'Fee group', 'before': 'Passive', 'after': 'Core Active'}]
    assert got['madeSma'] == ['Core Active', 'Core Active'], 'made an SMA, its mandates take the group it had'
    assert got['madeFund'] == ['Specialist Active', ['', '']], 'made a fund, it has its first mandate\'s'
    assert got['fields'] == ['class0feeGroup', 'class1feeGroup']


def test_the_form_and_the_cards_show_each_mandates_fee_group():
    source = _js('repository.js')
    form = source[source.index('function prdMandatesFormHtml('):source.index('\nfunction prdNewWordHint(')]
    assert "cbox('feeGroup', 'w2')" in form, 'a box on every mandate'
    assert 'Each mandate names the fee group the fee card prices it by' in form
    shell = source[source.index('function prdFormHtml('):source.index('\nfunction prdStatusText(')]
    assert "PRD_FIELDS.filter(function (f) { return !(sma && f.key === 'feeGroup'); })" in shell, \
        'an SMA has no fee group box of the product\'s'
    box = source[source.index('function prdBoxHtml('):source.index('\nfunction prdHeldText(')]
    assert "if (f.kind === 'group') {" in box and '>Choose…</option>' in box, 'picked from the fee card\'s groups'
    add = source[source.index("if (act === 'clsadd' && prd.draft) {"):source.index("if (act === 'clsremove' && prd.draft) {")]
    assert "cls.feeGroup = '';" in add, 'a new mandate names its own'
    card = source[source.index('function prdMandatesHtml('):source.index('\nfunction prdHeldHtml(')]
    assert "['Fee group', function (l) { return esc(prdText(l.feeGroup) || p.feeGroup || '—'); }, 'fg']," in card
    assert source.count('+ prdFeeGroupFact(p, fact)') == 2, 'the catalogue\'s card and the sleeve\'s look at it'
    held = source[source.index('function svProdDlgHtml('):source.index('function svProdDlgHtml(') + 6000]
    assert '<th scope="col">Asset class</th><th scope="col">Fee group</th>' in held
