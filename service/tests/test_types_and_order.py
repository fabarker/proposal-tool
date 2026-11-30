"""The asset class order within each category (D240) and the implementation
types kept by an admin (D241)."""

import json
import os
import shutil
import subprocess

import pytest

from cyrus_pmg.pmgService.scenario import (assetClassOrder, entities, implementationTypes, mandateCodes,
                                           rules, sleeveRepo, sleeves)
from cyrus_pmg.pmgService.scenario.fixturesAdapter import FixturesScenarioPort
from cyrus_pmg.pmgService.scenario.types import BasisInput, PortfolioKey, ValidationError
from cyrus_pmg.pmgService.scenario.workbook import buildImplementationRows


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    from cyrus_pmg.pmgService.scenario import products
    products.reload()
    sleeveRepo.listAll()                      # the file made, the lists filled from it
    yield tmp_path
    products.reload()


def _client(monkeypatch):
    from fastapi.testclient import TestClient
    from cyrus_pmg.pmgService.isgPMGService import app
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    return TestClient(app), {'X-Kerberos': 'bob'}, {'X-Kerberos': 'alice'}


def _page(name):
    path = os.path.join(os.path.dirname(__file__), '..', '..', 'generator', 'js', name)
    with open(path, encoding='utf-8') as fh:
        return fh.read()


# ----------------------------------------------------- asset class order ---

def test_the_seed_orders_by_currency_then_kind_then_region():
    names = ['GBP Fixed Income', 'High Yield', 'EUR Fixed Income', 'Government', 'USD Fixed Income',
             'EM Debt', 'Emerging Markets', 'US Large Cap', 'Europe', 'Global Developed']
    assert sorted(names, key=assetClassOrder.seedKey) == [
        'USD Fixed Income', 'EUR Fixed Income', 'GBP Fixed Income', 'Government', 'High Yield', 'EM Debt',
        'US Large Cap', 'Global Developed', 'Europe', 'Emerging Markets']


def test_an_order_is_seeded_then_saved_and_new_ones_go_last(store):
    first = assetClassOrder.describe()
    assert first['seeded'] and first['revision'] == 0
    byCat = {c['category']: [a['name'] for a in c['assetClasses']] for c in first['categories']}
    category = next(c for c, v in byCat.items() if len(v) >= 3)
    wanted = list(reversed(byCat[category]))[:-1]           # one left unplaced
    out = assetClassOrder.save({category: wanted}, base=0, user='alice', note='reverse')
    now = next(c for c in out['categories'] if c['category'] == category)
    assert [a['name'] for a in now['assetClasses']] == wanted + [byCat[category][0]]
    assert [a['placed'] for a in now['assetClasses']] == [True] * len(wanted) + [False]
    assert not out['seeded'] and out['revision'] == 1
    with pytest.raises(sleeveRepo.StaleError):
        assetClassOrder.save({category: byCat[category]}, base=0)
    with pytest.raises(ValidationError, match='twice'):
        assetClassOrder.save({category: [wanted[0], wanted[0]]}, base=1)
    with pytest.raises(ValidationError, match='already in force'):
        assetClassOrder.save({category: wanted}, base=1)
    # a category's lines by that order, one asset class's as they came, the
    # unknown last
    lines = [{'assetClass': wanted[-1], 'n': 1}, {'assetClass': 'Nowhere', 'n': 2},
             {'assetClass': wanted[0], 'n': 3}, {'assetClass': wanted[-1], 'n': 4}]
    assert [x['n'] for x in assetClassOrder.sortLines(category, lines)] == [3, 1, 4, 2]
    assert [x['n'] for x in assetClassOrder.sortLines('No such category', lines)] == [1, 2, 3, 4]


def test_the_page_sorts_as_the_server_does():
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    source = _page('implementation.js')
    fn = source[source.index('function byAssetClassOrder('):source.index('/* one line of the table, as the library')]
    orders = {'Public Equity': ['US Large Cap', 'Europe', 'Emerging Markets']}
    lines = [{'assetClass': 'Emerging Markets', 'n': 1}, {'assetClass': 'Japan', 'n': 2},
             {'assetClass': ' us  large cap', 'n': 3}, {'assetClass': 'Europe', 'n': 4},
             {'assetClass': 'Emerging Markets', 'n': 5}]
    probe = ("var App = { assetClassOrders: function () { return " + json.dumps(orders) + "; } };\n"
             "function sleeveCategory(c) { return c; }\n" + fn
             + "console.log(JSON.stringify(byAssetClassOrder('Public Equity', " + json.dumps(lines) + ")"
             ".map(function (x) { return x.n; })));")
    got = json.loads(subprocess.run([node, '-e', probe], capture_output=True, text=True, check=True).stdout)
    want = [x['n'] for x in assetClassOrder.sortLines('Public Equity', lines, table=orders)]
    assert got == want == [3, 4, 1, 5, 2]
    assert 'items = byAssetClassOrder(category.name, items);' in source
    assert "'assetClassOrders': _assetClassOrder.orders()" in open(rules.__file__).read()


def test_the_workbook_lists_a_categorys_lines_by_the_order(store):
    variant = sleeves.VARIANTS[0]
    basis = BasisInput(currency='USD', hedging='Hedged')
    result = FixturesScenarioPort().resolve_portfolio(basis, PortfolioKey('USD', 'Moderate', 'Full', False))
    chosen = {}
    for c in result['categories']:
        under = rules.sleeveCategory(c['name'])
        if under not in rules.AUTO_SLEEVE_CATEGORIES:
            chosen.setdefault(under, sleeves.listSleeves(under, variant)[0]['name'])

    def build():
        return buildImplementationRows(result, chosen, rules.AUTO_SLEEVE_CATEGORIES, 5e7, variant,
                                       False, None, None, 5e7, False, 'USD', hedging='Hedged')
    before = build()
    group = next(g for g in before['groups'] if len({i['assetClass'] for i in g['items']}) >= 2)
    seen = []
    for item in group['items']:
        if item['assetClass'] not in seen:
            seen.append(item['assetClass'])
    assetClassOrder.save({group['category']: list(reversed(seen))}, base=0)
    after = next(g for g in build()['groups'] if g['category'] == group['category'])
    rank = {a: i for i, a in enumerate(reversed(seen))}
    got = [i['assetClass'] for i in after['items']]
    assert got == sorted(got, key=lambda a: rank[a]), 'by the saved order'
    for a in seen:
        assert [i['productId'] for i in after['items'] if i['assetClass'] == a] == \
            [i['productId'] for i in group['items'] if i['assetClass'] == a], 'the sleeve\'s order within one'
    assert sorted((i['productId'], i['exactPct']) for i in after['items']) == \
        sorted((i['productId'], i['exactPct']) for i in group['items']), 'the same lines, only moved'


# ---------------------------------------------------- implementation types ---

def test_the_types_start_as_the_four_the_code_had(store):
    d = implementationTypes.describe()
    assert d['seeded'] and [t['name'] for t in d['types']] == ['PMG Standard', 'PMG ESG', 'US Onshore', 'Irish Onshore']
    assert sleeveRepo.VARIANTS == implementationTypes.offered() == implementationTypes.names()
    assert rules.VARIANT_ALLOCATIONS == {'PMG Standard': ['Full', 'Core', 'ex-HFs', 'ex-Alts'],
                                         'PMG ESG': ['ex-Alts', 'ex-HFs'], 'US Onshore': ['ex-Alts'],
                                         'Irish Onshore': ['ex-Alts']}
    assert rules.VARIANTS_EXCLUDING_RE == ['PMG ESG'] and entities.CUSTODY_TYPES == ['PMG ESG']
    assert all(t['sleeves'] > 0 for t in d['types'])


def _with(types, **changes):
    out = [dict(t) for t in types]
    for name, fields in changes.items():
        name = name.replace('_', ' ')
        hit = next((t for t in out if t['name'] == name), None)
        if hit is None:
            out.append(dict({'name': name}, **fields))
        else:
            hit.update(fields)
    return out


def test_a_new_type_starts_with_no_sleeves_and_not_offered(store):
    d = implementationTypes.describe()
    out = implementationTypes.save(_with(d['types'], PMG_Lite={'allocations': ['ex-Alts', 'Core'], 'offered': True,
                                                              'custodian': True, 'excludesRealAssets': True}),
                                   base=0, user='alice', note='a trial')
    lite = out['types'][-1]
    assert (lite['name'], lite['offered'], lite['sleeves'], lite['allocations']) == ('PMG Lite', False, 0, ['Core', 'ex-Alts'])
    assert lite['createdBy'] == 'alice'
    assert 'PMG Lite' in sleeveRepo.VARIANTS and sleeveRepo.variantExists('PMG Lite')
    assert 'PMG Lite' not in implementationTypes.offered()
    assert sleeveRepo.listAll('PMG Lite') == [] and sleeves.listSleeves('Public Equity', 'PMG Lite') == []
    assert rules.VARIANT_ALLOCATIONS['PMG Lite'] == ['Core', 'ex-Alts']
    assert rules.variantForcesExcludeRE('PMG Lite') and entities.needed('PMG Lite')
    assert 'PMG Lite' in mandateCodes.types(), 'a group of All types holds it'
    # offered once an admin says, then in the PWA's list
    out = implementationTypes.save(_with(out['types'], PMG_Lite={'offered': True}), base=out['revision'])
    assert implementationTypes.offered()[-1] == 'PMG Lite'
    # a sleeve may be made under it
    assert sleeveRepo.typesText(['PMG Lite', 'PMG Standard']) == 'PMG Standard|PMG Lite'


def test_a_removed_type_leaves_and_comes_back_with_its_sleeves(store):
    d = implementationTypes.describe()
    irish = len(sleeveRepo.listAll('Irish Onshore'))
    total = len(sleeveRepo.listAll())
    onlyIrish = [s for s in sleeveRepo.listAll() if s['variants'] == ['Irish Onshore']]
    shared = [s for s in sleeveRepo.listAll() if 'Irish Onshore' in s['variants'] and len(s['variants']) > 1]
    out = implementationTypes.save(_with(d['types'], Irish_Onshore={'removed': True}), base=0)
    assert 'Irish Onshore' not in sleeveRepo.VARIANTS + implementationTypes.offered()
    assert 'Irish Onshore' not in rules.VARIANT_ALLOCATIONS
    with pytest.raises(ValidationError, match='no longer offered'):
        rules.validateVariant('Irish Onshore')
    assert len(sleeveRepo.listAll()) == total - len(onlyIrish), 'one only it held is hidden'
    for s in shared:
        again = next(x for x in sleeveRepo.listAll() if x['id'] == s['id'])
        assert 'Irish Onshore' not in again['variants'] and again['variants']
    assert next(t for t in out['types'] if t['name'] == 'Irish Onshore')['removed']
    out = implementationTypes.save(_with(out['types'], Irish_Onshore={'removed': False}), base=out['revision'])
    assert len(sleeveRepo.listAll('Irish Onshore')) == irish and len(sleeveRepo.listAll()) == total


def test_what_a_save_refuses(store):
    types = implementationTypes.describe()['types']
    refused = [
        ([dict(t, name='PMG Green') if t['name'] == 'PMG ESG' else t for t in types], 'PMG ESG is missing'),
        ([dict(t, name='pmg esg') if t['name'] == 'PMG ESG' else t for t in types], 'keeps its name'),
        (types[:3], 'missing'),
        (_with(types, US_Onshore={'allocations': []}), 'no allocation'),
        (_with(types, All={'allocations': ['Full']}), 'cannot be called'),
        (_with(types, **{'A|B': {'allocations': ['Full']}}), 'cannot be called'),
        (types + [dict(types[0])], 'Two types'),
        ([dict(t, offered=False) for t in types], 'At least one'),
        ([dict(t, removed=True) for t in types], 'At least one'),
        (types, 'already'),
    ]
    for payload, words in refused:
        with pytest.raises(ValidationError, match=words):
            implementationTypes.save(payload, base=0)
    implementationTypes.save(_with(types, US_Onshore={'offered': False}), base=0)
    with pytest.raises(sleeveRepo.StaleError):
        implementationTypes.save(types, base=0)
    assert 'US Onshore' in sleeveRepo.VARIANTS and 'US Onshore' not in implementationTypes.offered()


def test_the_pages_and_routes(store, monkeypatch):
    client, pwa, admin = _client(monkeypatch)
    assert client.get('/api/v1/scenario/repository/implementation-types', headers=pwa).status_code == 403
    got = client.get('/api/v1/scenario/repository/implementation-types', headers=admin).json()
    types = got['types'] + [{'name': 'Wealth Lite', 'allocations': ['ex-Alts']}]
    r = client.put('/api/v1/scenario/repository/implementation-types', headers=admin,
                   json={'types': types, 'base': got['revision'], 'note': 'trial'})
    assert r.status_code == 200 and r.json()['types']['types'][-1]['name'] == 'Wealth Lite'
    again = client.put('/api/v1/scenario/repository/implementation-types', headers=admin,
                       json={'types': types, 'base': got['revision']})
    assert again.status_code == 409
    repo = client.get('/api/v1/scenario/repository', headers=admin).json()
    assert repo['variants'][-1] == 'Wealth Lite' and repo['variantsNotOffered'] == ['Wealth Lite']
    order = client.get('/api/v1/scenario/repository/asset-class-order', headers=admin).json()
    first = order['categories'][0]
    r = client.put('/api/v1/scenario/repository/asset-class-order', headers=admin,
                   json={'categories': {first['category']: list(reversed([a['name'] for a in first['assetClasses']]))},
                         'base': order['revision']})
    assert r.status_code == 200 and r.json()['orders'][first['category']][0] == first['assetClasses'][-1]['name']
    assert client.put('/api/v1/scenario/repository/asset-class-order', headers=pwa,
                      json={'categories': {}}).status_code == 403
    feed = client.get('/api/v1/scenario/repository/activity?areas=types,classOrder', headers=admin)
    assert feed.status_code == 200
    assert {'types', 'classOrder'} <= {e['area'] for e in feed.json()['entries']}
    assert all('products' in a for a in order['categories'][0]['assetClasses']), 'how many carry each'
    page = _page('repository.js')
    for words in ("view: 'types', label: 'Implementation Types'", "view: 'classOrder', label: 'Asset Class Order'",
                  "class=\"aco-rail\"", 'data-acocat="', 'draggable="true" data-acorow="', "'over-bottom' : 'over-top'",
                  "'/scenario/repository/implementation-types'", "'/scenario/repository/asset-class-order'",
                  'App.setAssetClassOrders(r.body.orders)'):
        assert words in page


# ------------------------------------------- a type's base currencies (D259) ---

UK = 'UK_Tax-Efficient'          # _with's way of writing UK Tax-Efficient


def _ukTaxEfficient(currencies=('GBP',)):
    d = implementationTypes.describe()
    out = implementationTypes.save(_with(d['types'], **{UK: {'allocations': ['Full', 'ex-Alts'],
                                                                     'currencies': list(currencies)}}),
                                   base=d['revision'], user='alice')
    return implementationTypes.save(_with(out['types'], **{UK: {'offered': True}}), base=out['revision'])


def test_a_type_is_offered_in_the_base_currencies_an_admin_names(store):
    d = implementationTypes.describe()
    assert d['currencies'] == ['USD', 'GBP', 'CHF', 'EUR'], 'what the page ticks from: the universe\'s'
    assert all(t['currencies'] == [] for t in d['types']), 'the four came offered in every currency'
    out = _ukTaxEfficient(['gbp'])
    uk = out['types'][-1]
    assert (uk['name'], uk['currencies'], uk['offered']) == ('UK Tax-Efficient', ['GBP'], True)
    assert rules.VARIANT_CURRENCIES == {'UK Tax-Efficient': ['GBP']}
    assert rules.variantOffersCurrency('UK Tax-Efficient', 'GBP')
    assert not rules.variantOffersCurrency('UK Tax-Efficient', 'USD')
    assert rules.variantOffersCurrency('PMG Standard', 'CHF'), 'none named, every one'
    rules.validateVariant('UK Tax-Efficient', 'GBP')
    rules.validateVariant('UK Tax-Efficient')                    # no currency, no question asked
    with pytest.raises(ValidationError, match='UK Tax-Efficient is offered in GBP only: choose another '
                                              'implementation type for USD.'):
        rules.validateVariant('UK Tax-Efficient', 'USD')
    # two currencies, in the universe's order; every one is none named
    out = implementationTypes.save(_with(out['types'], **{UK: {'currencies': ['EUR', 'GBP']}}),
                                   base=out['revision'])
    assert out['types'][-1]['currencies'] == ['GBP', 'EUR']
    with pytest.raises(ValidationError, match='offered in GBP and EUR only'):
        rules.validateVariant('UK Tax-Efficient', 'CHF')
    out = implementationTypes.save(_with(out['types'], **{UK: {'currencies': ['EUR', 'CHF', 'USD', 'GBP']}}),
                                   base=out['revision'])
    assert out['types'][-1]['currencies'] == [] and rules.VARIANT_CURRENCIES == {}
    with pytest.raises(ValidationError, match='offered in no base currency'):
        implementationTypes.save(_with(out['types'], **{UK: {'currencies': ['XYZ']}}), base=out['revision'])
    assert implementationTypes.currencyWords(['USD', 'GBP', 'EUR']) == 'USD, GBP and EUR'


def test_the_history_names_the_currencies(store):
    out = _ukTaxEfficient()
    out = implementationTypes.save(_with(out['types'], PMG_Standard={'currencies': ['USD', 'EUR']}),
                                   base=out['revision'], note='trial')
    conn = sleeveRepo.connection()
    try:
        notes = [r['note'] for r in conn.execute("SELECT note FROM policyHistory WHERE kind = 'implementationTypes' "
                                                 "ORDER BY revision")]
    finally:
        conn.close()
    assert notes[-1] == 'PMG Standard offered in USD and EUR only. trial'
    out = implementationTypes.save(_with(out['types'], PMG_Standard={'currencies': []}), base=out['revision'])
    conn = sleeveRepo.connection()
    try:
        last = conn.execute("SELECT note FROM policyHistory WHERE kind = 'implementationTypes' "
                            "ORDER BY revision DESC").fetchone()['note']
    finally:
        conn.close()
    assert last == 'PMG Standard offered in every base currency'


def test_a_scenario_keeps_its_type_and_its_currency_together(store, monkeypatch):
    from test_scenario_backend import BASIS, PORT, _sleeveMap   # noqa: F401  (the fixtures' port)
    _ukTaxEfficient()
    client, pwa, admin = _client(monkeypatch)
    schema = client.get('/api/v1/scenario/schema?currency=USD', headers=pwa).json()
    assert 'UK Tax-Efficient' in schema['options']['implementationVariants']
    assert schema['options']['variantCurrencies'] == {'UK Tax-Efficient': ['GBP']}

    def made(currency):
        r = client.post('/api/v1/scenario', headers=pwa, json={
            'mandate': {'topAccountSize': 1e9, 'mandateSize': 1e9, 'primaryPwa': 'A. Castellanos — Madrid'},
            'basis': {'currency': currency, 'hedging': 'Hedged'}})
        assert r.status_code == 200, r.text
        return '/api/v1/scenario/' + r.json()['id']

    # not chosen in a currency it is not offered in
    usd = made('USD')
    refused = client.put(usd, headers=pwa, json={'variant': 'UK Tax-Efficient'})
    assert refused.status_code == 422 and refused.json()['field'] == 'variant'
    assert refused.json()['error'] == ('UK Tax-Efficient is offered in GBP only: choose another '
                                       'implementation type for USD.')
    # chosen in GBP; a move to USD before any portfolio drops it, to choose again
    gbp = made('GBP')
    assert client.put(gbp, headers=pwa, json={'variant': 'UK Tax-Efficient'}).json()['variant'] == 'UK Tax-Efficient'
    moved = client.put(gbp, headers=pwa, json={'basis': {'currency': 'USD', 'hedging': 'Hedged'}})
    assert moved.status_code == 200 and moved.json()['variant'] in ('', None)
    assert moved.json()['basis']['currency'] == 'USD'
    # and its library is not served in USD
    lib = client.get('/api/v1/scenario/sleeves?category=Public%20Equity&variant=UK%20Tax-Efficient'
                     '&currency=USD&hedging=Hedged', headers=pwa)
    assert lib.status_code == 422 and 'GBP only' in lib.json()['error']
    # holding a portfolio, the move names the new type in the same write
    assert client.put(gbp, headers=pwa, json={'basis': {'currency': 'GBP', 'hedging': 'Hedged'},
                                             'variant': 'UK Tax-Efficient'}).status_code == 200
    key = {'currency': 'GBP', 'riskLevel': 'Moderate', 'allocationType': 'ex-Alts', 'excludeRealAssets': False}
    built = client.post(gbp + '/portfolio', headers=pwa, json={'key': key, 'role': 'base'})
    assert built.status_code == 200, built.text
    alone = client.put(gbp, headers=pwa, json={'basis': {'currency': 'USD', 'hedging': 'Hedged'}})
    assert alone.status_code == 422 and alone.json()['field'] == 'variant'
    assert client.get(gbp, headers=pwa).json()['basis']['currency'] == 'GBP', 'nothing kept of a refused write'
    both = client.put(gbp, headers=pwa, json={'basis': {'currency': 'USD', 'hedging': 'Hedged'},
                                             'variant': 'PMG Standard'})
    assert both.status_code == 200 and both.json()['variant'] == 'PMG Standard'
    # a type limited after a proposal was built on it: the export refuses, and says why
    eur = made('EUR')
    assert client.put(eur, headers=pwa, json={'variant': 'PMG Standard'}).status_code == 200
    key = {'currency': 'EUR', 'riskLevel': 'Moderate', 'allocationType': 'ex-Alts', 'excludeRealAssets': False}
    assert client.post(eur + '/portfolio', headers=pwa, json={'key': key, 'role': 'base'}).status_code == 200
    d = implementationTypes.describe()
    implementationTypes.save(_with(d['types'], PMG_Standard={'currencies': ['USD', 'GBP']}), base=d['revision'])
    exported = client.post(eur + '/export', headers=pwa)
    assert exported.status_code == 422 and exported.json()['field'] == 'variant'
    assert 'PMG Standard is offered in USD and GBP only' in exported.json()['error']


def test_the_pages_offer_a_type_in_its_currencies_only():
    core, repo = _page('core.js'), _page('repository.js')
    for words in ("function variantOffersCurrency(name, currency)", "dropTypeOutside(state.basis.currency);",
                  "' only') + '</option>'", 'id="basistype"', "write = { basis: state.basis, variant: newType }",
                  "(needType && !state.basisType ? ' disabled' : '')"):
        assert words in core, words
    for words in ("'<th scope=\"col\">Base currencies</th>", "data-typccy=\"",
                  "currencies: ccys.length === every.length ? [] :", "' is offered in no base currency: tick at least one.'"):
        assert words in repo, words
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    region = core[core.index('function variantCurrencies(name)'):core.index('async function fetchSchema()')]
    script = r'''
const log = [];
var state = { variant: 'UK Tax-Efficient', basis: { currency: 'USD' }, mandate: { entity: 'gsi' },
  sleeves: { 'Public Equity': 'X' }, customSleeves: {}, sleeveLib: { a: 1 }, customLib: {}, cpLib: {}, cpConfirm: 1,
  baseDraft: {}, schema: { options: { variantCurrencies: { 'UK Tax-Efficient': ['GBP'] } } } };
function opt(path, fallback) { var n = state.schema; path.split('.').forEach(function (p) { n = n && n[p]; });
  return n == null ? fallback : n; }
function custodyNeeded() { return false; }
function announce(kind, msg) { log.push(msg); }
''' + region + r'''
const out = { gbp: variantOffersCurrency('UK Tax-Efficient', 'GBP'), usd: variantOffersCurrency('UK Tax-Efficient', 'USD'),
  other: variantOffersCurrency('PMG Standard', 'USD'), words: currencyWords(['USD', 'GBP', 'EUR']) };
dropTypeOutside('GBP'); out.keptInGbp = state.variant;
dropTypeOutside('USD');
out.after = { variant: state.variant, sleeves: state.sleeves, entity: state.mandate.entity };
out.log = log;
process.stdout.write(JSON.stringify(out));
'''
    got = json.loads(subprocess.run([node, '-e', script], capture_output=True, text=True, check=True).stdout)
    assert (got['gbp'], got['usd'], got['other'], got['words']) == (True, False, True, 'USD, GBP and EUR')
    assert got['keptInGbp'] == 'UK Tax-Efficient'
    assert got['after'] == {'variant': None, 'sleeves': {}, 'entity': ''}
    assert got['log'] == ['UK Tax-Efficient is offered in GBP only: choose an implementation type for USD.']


# ----------------------------------------------------- category order (D260) ---

def test_a_portfolio_comes_in_the_universe_order_whatever_the_bakes(tmp_path):
    """Poros's bake is its own: one that lists a portfolio's categories largest
    first must still reach the implementation table, its rail and the files in
    the allocation table's order."""
    from cyrus_pmg.pmgService.scenario import bake
    from cyrus_pmg.pmgService.scenario.bakedAdapter import BakedScenarioPort
    directory = str(tmp_path / 'baked')
    bake.bakeSlice(FixturesScenarioPort(), 'USD', 'Hedged', directory, verbose=False)
    path = bake.slicePath(directory, 'USD', 'Hedged')
    held = json.load(open(path))
    for payload in held.values():
        payload['categories'].sort(key=lambda c: -c['weightPct'])
    json.dump(held, open(path, 'w'))

    universe = rules.categoriesInUniverseOrder()
    assert universe[:6] == ['Investment Grade Fixed Income', 'Other Fixed Income', 'Public Equity',
                            'Hedge Funds', 'Private Equity', 'Other Private Assets']
    port = BakedScenarioPort(storeDirectory=directory)
    basis = BasisInput(currency='USD', hedging='Hedged')
    shuffled = 0
    for keyStr in rules.availability(basis, None):
        names = [c['name'] for c in held[keyStr]['categories']]
        got = [c['name'] for c in port.resolve_portfolio(basis, PortfolioKey.fromStr(keyStr))['categories']]
        assert got == [n for n in universe if n in names]
        shuffled += names != got
    assert shuffled, 'the largest-first bake differs from the universe order somewhere'

    # one the universe does not hold keeps its place, after those it does
    mixed = [{'name': 'Public Equity'}, {'name': 'Something New'}, {'name': 'Investment Grade Fixed Income'}]
    assert [c['name'] for c in rules.inCategoryOrder(mixed)] == \
        ['Investment Grade Fixed Income', 'Public Equity', 'Something New']


def test_the_page_orders_the_implementation_lines_as_the_server_does():
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    source = _page('core.js')
    fn = source[source.index('function inCategoryOrder('):]
    fn = fn[:fn.index('\n}\n') + 3]
    universe = rules.categoriesInUniverseOrder()
    entries = [{'name': n} for n in ['Public Equity', 'Hedge Funds', 'Something New',
                                     'Investment Grade Fixed Income', 'Other Private Assets',
                                     'Other Fixed Income', 'Private Equity']]
    probe = ("function opt(p, f) { return p === 'categories' ? " + json.dumps(universe) + " : f; }\n" + fn
             + "console.log(JSON.stringify(inCategoryOrder(" + json.dumps(entries) + ")"
             ".map(function (c) { return c.name; })));")
    got = json.loads(subprocess.run([node, '-e', probe], capture_output=True, text=True, check=True).stdout)
    assert got == [c['name'] for c in rules.inCategoryOrder(entries)] == [
        'Investment Grade Fixed Income', 'Other Fixed Income', 'Public Equity', 'Hedge Funds',
        'Private Equity', 'Other Private Assets', 'Something New']
    # the table and the rail both come from baseCategories, sorted before the overlays go in
    assert 'App.resolveOverlays(App.inCategoryOrder(base.data.categories), App.overlayList(),' \
        in _page('implementation.js')
