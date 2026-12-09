"""The sleeve repository and the product catalogue (D56, D57).

The store under test is the per-session temporary database conftest points
SCENARIO_SLEEVES_DB at, seeded from the packaged extract exactly as a first
run would be. Tests that write clean up after themselves.
"""

import csv
import os
import re

import pytest
import storeTools
from starlette.requests import Request

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import (PMGPTPolicyHistory, PMGPTProduct,
                                                          PMGPTProductHistory, PMGPTRepositoryMeta,
                                                          PMGPTSleeve, PMGPTSleeveHistory,
                                                          PMGPTSleeveProduct)
from cyrus_pmg.pmgService import dashboardRouter
from cyrus_pmg.pmgService.core import accessControl
from cyrus_pmg.pmgService.scenario import (dbSession, fees, products, rules, sleeveRepo, sleeveTools,
                                           sleeves)
from cyrus_pmg.pmgService.scenario.types import ValidationError


def _caller(kerberos='alice'):
    """The identity a router dependency hands a handler.

    Both the mirror and the host pass a UserData now, so a test that calls a
    handler directly has to build one. Direct calls to the stores still pass
    the kerberos itself - that is what their TEXT columns hold.
    """
    from cyrus_pmg.pmgService.core import accessControl
    return accessControl.UserData(kerberos, accessControl._rolesFor(kerberos))

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = os.path.join(HERE, '..', '..', 'resources', 'sleeves.csv')
CATALOGUE = os.path.join(HERE, '..', '..', 'resources', 'products.csv')

A_PRODUCT = 'gs-us-corporate-bond-fund'
ANOTHER = 'ashfield-global-credit-fund'


def _aPlacedProduct():
    """A product some sleeve actually holds. Chosen from the library rather
    than named, because which products are placed is the seed's business and
    the seed is data - it changed once already (D9's authored sleeves for
    PMG's own names) and will change again when PMG's real library lands."""
    for entry in sleeveRepo.listAll():
        for row in entry['products']:
            return row['productId']
    raise AssertionError('the library is empty')


import contextlib


@contextlib.contextmanager
def _outOfTheCatalogue(productId):
    """The catalogue without *productId* while the block runs - the state a
    first load leaves when the file it was loaded from lacked a product the
    library named. Written straight to the store, because the catalogue's
    own withdraw is refused while a sleeve holds the product (D165)."""
    storeTools.storeProduct(productId, withdrawnAt='2026-01-01T00:00:00', withdrawnBy='test')
    products.reload()
    try:
        yield
    finally:
        storeTools.storeProduct(productId, withdrawnAt='', withdrawnBy='')
        products.reload()


def _seedRows():
    """The delivered seed in the interchange shape - the seed predates
    editions, so every row is a fallback (edition '') (D89), and names no
    alternative below a minimum (D192)."""
    with open(SEED, newline='', encoding='utf-8') as fh:
        reader = csv.reader(fh)
        next(reader)
        return [(v, c, s, '', p, float(w), '') for v, c, s, p, w in reader]


def _request(kerberos=None):
    headers = [(b'x-kerberos', kerberos.encode())] if kerberos else []
    return Request({'type': 'http', 'method': 'GET', 'path': '/', 'query_string': b'',
                    'headers': headers})


# ---- the catalogue (D56) -----------------------------------------------------

def test_catalogue_serves_the_delivered_table_in_the_product_shape():
    """One row per product, every field a sleeve product has always carried,
    the fee left out and the group in its place; no ticker (D220). Beside them, the currency it is issued in
    (D184), its benchmark (D204), its main listing's mandate code and hedging
    and its listings, each ranked by base currency (D207)."""
    rows = products.all()
    assert len(rows) == 73
    expected = {'productId', 'name', 'provider', 'assetClass', 'style', 'vehicle', 'shareClass',
                'source', 'liquidity', 'exposureCurrency', 'issueCurrency', 'productCost', 'feeGroup',
                'distributionYield', 'minimumInvestment', 'ownCategory', 'benchmark', 'code', 'hedging',
                'listings',
                # the share class's and the listing's own fields (D218)
                'isin', 'income', 'classCurrency', 'domicile', 'ucits', 'replication', 'ukReporting',
                'exchange', 'cusip', 'sedol',
                # an SMA mandate's own name (D222)
                'className', 'exchangeCountry', 'ric', 'isg'}
    for p in rows:
        assert set(p) == expected, p['productId']
        assert 'managementFee' not in p
        assert p['feeGroup'] in fees.feeGroups()
        assert p['productCost'] >= 0
    sma = products.get('gsam-core-municipal-sma')
    assert sma['sedol'] == '' and sma['isin'] == ''
    # the two figures the catalogue compares on (D63): a number, or None
    # where the delivery leaves the cell blank - an ETF has no minimum
    assert isinstance(sma['distributionYield'], float) and sma['minimumInvestment'] == 5_000_000.0
    # and the income, a word from a closed pair or None (D81; the share class before D218)
    assert {p['income'] for p in rows} <= set(products.INCOMES) | {None}
    assert sma['income'] == 'Distributing' and sma['shareClass'] == ''
    assert products.get('gs-access-ig-corporate-etf')['minimumInvestment'] is None
    assert products.get('nope') is None and not products.has('nope')
    assert products.describeSource()['products'] == 73


def test_an_extract_without_the_optional_figures_still_loads(tmp_path):
    """The two figures are optional in the file (D63): a delivery from before
    they existed loads, and reads them as None rather than refusing - read
    the way the first load and an import read a file (D165)."""
    with open(CATALOGUE, newline='', encoding='utf-8') as fh:
        rows = list(csv.reader(fh))
    keep = [i for i, h in enumerate(rows[0]) if h not in ('DistributionYield', 'MinimumInvestment')]
    path = tmp_path / 'products.csv'
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows([[r[i] for i in keep] for r in rows])
    byId, order = products.readFile(str(path))
    p = byId['gsam-core-municipal-sma']
    assert p['distributionYield'] is None and p['minimumInvestment'] is None
    assert len(order) == 73


@pytest.mark.parametrize('bad, message', [
    ('FeeGroup', 'fee group'),
    ('ProductCost', 'not a number'),
    # a repeated id is another listing of that product (D207): the product
    # it is must read the same on both rows
    ('ProductId', 'gives strategy'),
    ('DistributionYield', 'not a number'),
    ('MinimumInvestment', 'negative'),
])
def test_catalogue_rejects_a_bad_extract_at_load(tmp_path, bad, message):
    """A wrong fee group would otherwise fail at export under RDR; a bad
    cost or a repeated id would corrupt every sleeve that used it. All are
    refused, naming the row, before anything is loaded - the first load and
    every import read a file this way (D165)."""
    with open(CATALOGUE, newline='', encoding='utf-8') as fh:
        rows = list(csv.reader(fh))
    head, body = rows[0], rows[1:]
    col = head.index(bad)
    if bad == 'ProductId':
        body[1][col] = body[0][col]
    elif bad == 'FeeGroup':
        body[0][col] = 'Made Up'
    elif bad == 'MinimumInvestment':
        body[0][col] = '-1'
    else:
        body[0][col] = 'free'
    path = tmp_path / 'products.csv'
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows([head] + body)
    with pytest.raises(products.BadCatalogue) as exc:
        products.readFile(str(path))
    assert message in str(exc.value)
    assert 'row ' in str(exc.value), 'the refusal names the row'
    assert len(products.all()) == 73, 'nothing was loaded from it' 


# ---- the seed and the served shape (D57) --------------------------------------

def test_seed_equals_the_extract_sleeve_for_sleeve_and_weight_for_weight():
    """The parity that lets the rest of the suite pass unchanged: what the
    repository serves is what the tables used to say."""
    want = {}
    for v, c, s, _, p, w, _ in _seedRows():
        want.setdefault((v, c, s), {})[p] = w
    got = {}
    for variant in sleeves.VARIANTS:
        for category in sleeveRepo.categories():
            for sleeve in sleeves.listSleeves(category, variant):
                for product in sleeve['products']:
                    got.setdefault((variant, category, sleeve['name']), {})[product['productId']] = product['weight']
    assert got == want
    assert len(got) == 102
    counts = {}
    for (v, _, _) in got:
        counts[v] = counts.get(v, 0) + 1
    assert counts == {'PMG Standard': 22, 'PMG ESG': 31,
                      'US Onshore': 26, 'Irish Onshore': 23}
    # every book can be completed: no category is empty under any type
    for variant in sleeves.VARIANTS:
        for category in sleeveRepo.categories():
            assert sleeves.listSleeves(category, variant), (variant, category)


def test_served_sleeve_keeps_the_shape_every_consumer_reads():
    sleeve = sleeves.listSleeves('Investment Grade Fixed Income', sleeves.VARIANTS[0])[0]
    assert set(sleeve) == {'id', 'name', 'note', 'products'}
    assert abs(sum(p['weight'] for p in sleeve['products']) - 1.0) < 1e-9
    for p in sleeve['products']:
        assert 'managementFee' not in p and 'feeGroup' in p and 'weight' in p
    assert sleeves.sleeveExists('Investment Grade Fixed Income', sleeve['name'], sleeves.VARIANTS[0])
    assert not sleeves.sleeveExists('Investment Grade Fixed Income', sleeve['name'], 'Not A Type')
    assert sleeves.listSleeves('Public Equity', 'Not A Type') == []


def test_categories_follow_the_implementation_table_order():
    """The universe's categories, the volatility premium's after the category
    that funds it, the tilt's last - the order the table renders them in."""
    cats = sleeveRepo.categories()
    universe = rules.categoriesInUniverseOrder()
    assert cats.index(rules.VOL_PREMIUM_CATEGORY) == cats.index(rules.VOL_PREMIUM_FUNDED_FROM) + 1
    assert cats[-1] == rules.TACTICAL_TILT_CATEGORY
    # the universe's order, with grouped categories collapsed to their one
    # name and appearing where the first of them did (D60)
    seen = []
    for c in universe:
        under = rules.sleeveCategory(c)
        if under not in seen:
            seen.append(under)
    assert [c for c in cats if c in seen] == seen
    assert set(sleeveRepo.fixedCategories()) == set(rules.AUTO_SLEEVE_CATEGORIES)
    # a grouped category is never offered on its own
    for group in rules.SLEEVE_GROUPS:
        assert group['name'] in cats
        for member in group['categories']:
            assert member not in cats


def test_every_fixed_category_holds_exactly_one_sleeve_under_every_type():
    """As seeded; a type may hold none instead (D191), never two."""
    for variant in sleeves.VARIANTS:
        for category in sleeveRepo.fixedCategories():
            assert len(sleeves.listSleeves(category, variant)) == 1, (variant, category)
    assert sleeveRepo.census()['fixedCategoryProblems'] == []
    assert sleeveRepo.census()['overlaysWithheld'] == []


# ---- writing -----------------------------------------------------------------

def test_create_update_delete_round_trip_with_provenance():
    variant, category = 'PMG ESG', 'Public Equity'
    before = [s['name'] for s in sleeves.listSleeves(category, variant)]
    made = sleeveRepo.createSleeve(
        variant, category, '  Round Trip  ',
        [{'productId': A_PRODUCT, 'weight': 0.6}, {'productId': ANOTHER, 'weight': 0.4}],
        note='temporary', user='alice')
    try:
        assert made['name'] == 'Round Trip' and made['createdBy'] == 'alice'
        assert made['problems'] == [] and made['fixed'] is False
        assert [p['productId'] for p in made['products']] == [A_PRODUCT, ANOTHER]
        assert made['products'][0]['product']['name'] == 'GS US Corporate Bond Fund'
        served = [s['name'] for s in sleeves.listSleeves(category, variant)]
        assert served == before + ['Round Trip']

        upd = sleeveRepo.updateSleeve(made['id'], 'Round Trip 2',
                                      [{'productId': ANOTHER, 'weight': 1.0}], user='bob')
        assert upd['name'] == 'Round Trip 2' and upd['updatedBy'] == 'bob'
        # the version is bob's; the sleeve was alice's first (D152)
        assert upd['createdBy'] == 'bob' and upd['firstCreatedAt'] == made['createdAt']
        assert len(upd['products']) == 1
        assert sleeveRepo.getSleeve(made['id'])['name'] == 'Round Trip 2'
    finally:
        gone = sleeveRepo.deleteSleeve(made['id'], user='alice')
    assert gone['name'] == 'Round Trip 2'
    assert [s['name'] for s in sleeves.listSleeves(category, variant)] == before
    # out of the library, still on the record (D65)
    kept = sleeveRepo.getSleeve(made['id'])
    assert kept is not None and kept['archived'] is True and kept['archivedBy'] == 'alice'
    assert made['id'] not in [e['id'] for e in sleeveRepo.listAll()]
    assert made['id'] in [e['id'] for e in sleeveRepo.listArchived()]


@pytest.mark.parametrize('field, kwargs', [
    ('variant',  dict(variant='Not A Type')),
    ('category', dict(category='Cash')),
    ('name',     dict(name='   ')),
    ('name',     dict(name='x' * 81)),
    ('name',     dict(name='Passive')),                               # already there
    ('products', dict(products=[])),
    ('products', dict(products=[{'productId': 'nope', 'weight': 1}])),
    ('products', dict(products=[{'productId': A_PRODUCT, 'weight': .5},
                                {'productId': A_PRODUCT, 'weight': .5}])),
    ('weights',  dict(products=[{'productId': A_PRODUCT, 'weight': .98}])),
    ('weights',  dict(products=[{'productId': A_PRODUCT, 'weight': 'lots'}])),
    ('weights',  dict(products=[{'productId': A_PRODUCT, 'weight': 0},
                                {'productId': ANOTHER, 'weight': 1}])),
    ('category', dict(category='Hybrid Fixed Income')),                # fixed: already has its one
])
def test_every_rule_refuses_naming_its_field(field, kwargs):
    args = dict(variant='PMG ESG', category='Public Equity', name='Should Not Save',
                products=[{'productId': A_PRODUCT, 'weight': 1.0}])
    args.update(kwargs)
    total = sleeveRepo.census()['total']
    with pytest.raises(ValidationError) as exc:
        sleeveRepo.createSleeve(args['variant'], args['category'], args['name'], args['products'])
    assert exc.value.field == field
    assert sleeveRepo.census()['total'] == total, 'nothing may be written on refusal'


def test_a_fixed_category_sleeve_can_be_edited_and_archived():
    """A type that is not to offer an overlay archives its sleeve; the
    overlay is then not applied under it (D191), and restoring it brings
    it back."""
    variant = sleeves.VARIANTS[0]
    entry = [e for e in sleeveRepo.listAll(variant)
             if e['category'] == rules.VOL_PREMIUM_CATEGORY][0]
    assert entry['fixed'] is True
    # edits are fine - the products and weights are the admin's to maintain
    original = [{'productId': p['productId'], 'weight': p['weight']} for p in entry['products']]
    upd = sleeveRepo.updateSleeve(entry['id'], entry['name'], original, note='checked', user='alice')
    assert upd['note'] == 'checked'
    sleeveRepo.updateSleeve(entry['id'], entry['name'], original, note=entry['note'])
    sleeveRepo.deleteSleeve(entry['id'], user='alice')
    try:
        assert not sleeveRepo.hasSleeve(rules.VOL_PREMIUM_CATEGORY, variant)
        assert sleeveRepo.census()['fixedCategoryProblems'] == []
    finally:
        sleeveRepo.restoreSleeves([entry['id']], user='alice')
    assert sleeveRepo.hasSleeve(rules.VOL_PREMIUM_CATEGORY, variant)


def test_renaming_onto_an_existing_name_is_refused():
    variant, category = 'PMG ESG', 'Public Equity'
    names = [s['name'] for s in sleeves.listSleeves(category, variant)]
    mine = sleeveRepo.createSleeve(variant, category, 'Rename Me',
                                   [{'productId': A_PRODUCT, 'weight': 1}])
    try:
        with pytest.raises(ValidationError) as exc:
            sleeveRepo.updateSleeve(mine['id'], names[0], [{'productId': A_PRODUCT, 'weight': 1}])
        assert exc.value.field == 'name'
        # renaming onto its own name is not a clash
        sleeveRepo.updateSleeve(mine['id'], 'Rename Me', [{'productId': A_PRODUCT, 'weight': 1}])
    finally:
        sleeveRepo.deleteSleeve(mine['id'])


def test_a_sleeve_whose_product_left_the_catalogue_is_withheld_but_listed(tmp_path, monkeypatch):
    """A new product extract without a product breaks every sleeve holding
    it: gone from the pickers, present in the console with the reason."""
    dropped = _aPlacedProduct()
    with _outOfTheCatalogue(dropped):
        holders = [e for e in sleeveRepo.listAll()
                   if any(p['productId'] == dropped for p in e['products'])]
        assert holders, 'the fixture product is in at least one sleeve'
        for e in holders:
            assert any(dropped in problem for problem in e['problems'])
            assert not sleeves.sleeveExists(e['category'], e['name'], e['variant'])
        assert len(sleeveRepo.census()['broken']) == len(holders)
    assert sleeveRepo.census()['broken'] == []


# ---- interchange ---------------------------------------------------------------

def test_export_returns_the_seed_and_import_round_trips(tmp_path, monkeypatch):
    assert sorted(sleeveRepo.exportRows()) == sorted(_seedRows())
    out = tmp_path / 'out.csv'
    assert sleeveTools.main(['--export', str(out)]) == 0
    # import the export into a fresh store: the same library comes back
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'fresh.db'))
    monkeypatch.setenv('SCENARIO_SLEEVES_SEED', str(tmp_path / 'absent.csv'))
    assert sleeveRepo.describe()['sleeves'] == 0
    assert sleeveTools.main(['--import', str(out)]) == 0
    assert sleeveRepo.describe()['sleeves'] == 102
    assert sorted(sleeveRepo.exportRows()) == sorted(_seedRows())
    assert sleeveTools.main(['--census']) == 0


def test_import_refuses_a_bad_library_wholesale(tmp_path, monkeypatch):
    bad = tmp_path / 'bad.csv'
    with open(bad, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(sleeveRepo.SEED_COLUMNS)
        w.writerow(['PMG ESG', 'Public Equity', 'Fine', A_PRODUCT, 1.0])
        w.writerow(['PMG ESG', 'Public Equity', 'Short', A_PRODUCT, 0.9])
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'fresh.db'))
    monkeypatch.setenv('SCENARIO_SLEEVES_SEED', str(tmp_path / 'absent.csv'))
    assert sleeveTools.main(['--import', str(bad)]) == 1
    assert sleeveRepo.describe()['sleeves'] == 0, 'a single bad sleeve aborts the whole load'


# ---- the admin role --------------------------------------------------------------

def test_admin_is_a_third_role_gating_the_repository(monkeypatch):
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice,carol')
    assert accessControl.isAdmin('alice')
    assert not accessControl.isAdmin('bob'), 'a PWA is not an admin'
    assert not accessControl.isAdmin('carol'), 'an admin must also be on the access list'
    assert accessControl.requireAdmin(_request('alice')).kerberos == 'alice'
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        accessControl.requireAdmin(_request('bob'))
    assert exc.value.status_code == 403 and 'error' in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        accessControl.requireAdmin(_request(None))
    assert exc.value.status_code == 401


def test_schema_tells_the_page_whether_the_caller_is_an_admin(monkeypatch):
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    admin = dashboardRouter.getScenarioSchema(_request('alice'), caller=_caller('alice'))
    editor = dashboardRouter.getScenarioSchema(_request('bob'), caller=_caller('bob'))
    assert admin['capabilities']['canAdmin'] is True
    assert editor['capabilities']['canAdmin'] is False
    assert admin['capabilities']['canEdit'] is True, 'the existing capabilities survive'
    # ...and who they are, so the landing page can name the session it is
    # offering the library to (D106). The repository payload carried this
    # already, but that is only fetched once the console is open.
    assert admin['capabilities']['user'] == 'alice'
    assert editor['capabilities']['user'] == 'bob'
    # and neither stamp leaked into whatever the port hands back
    again = dashboardRouter.getScenarioSchema(_request('bob'), caller=_caller('bob'))
    assert again['capabilities']['canAdmin'] is False
    assert again['capabilities']['user'] == 'bob'


def test_every_repository_route_requires_the_admin_role():
    found = {}
    for route in dashboardRouter.router.routes:
        if '/scenario/repository' in route.path:
            names = [d.call.__name__ for d in route.dependant.dependencies]
            found[(route.path, tuple(sorted(route.methods)))] = names
    assert set(found) == {
        ('/scenario/repository', ('GET',)),
        ('/scenario/repository/sleeves', ('POST',)),
        ('/scenario/repository/sleeves/{sleeveId}', ('PUT',)),
        ('/scenario/repository/sleeves/{sleeveId}', ('DELETE',)),
        ('/scenario/repository/sleeves/{sleeveId}/offered', ('POST',)),
        # where a sleeve is offered (D179)
        ('/scenario/repository/sleeves/{sleeveId}/types', ('POST',)),
        # the custom portfolios waiting for approval (D171)
        ('/scenario/repository/custom-portfolios/awaiting', ('GET',)),
        # the one switch for PWAs (D172)
        ('/scenario/repository/custom-access', ('POST',)),
        ('/scenario/repository/export-lock', ('POST',)),
        ('/scenario/repository/seed-files', ('POST',)),             # D295
        ('/scenario/repository/sleeves/{sleeveId}/history', ('GET',)),
        ('/scenario/repository/sleeves/{sleeveId}/restore', ('POST',)),
        ('/scenario/repository/sleeves/{sleeveId}/revert', ('POST',)),
        ('/scenario/repository/sleeves/{sleeveId}/editions', ('POST',)),
        ('/scenario/repository/sleeves/{sleeveId}/rename', ('POST',)),      # every edition at once (D313)
        ('/scenario/repository/sleeves/restore', ('POST',)),
        ('/scenario/repository/applicability', ('POST',)),
        ('/scenario/repository/activity', ('GET',)),
        ('/scenario/repository/archive.csv', ('GET',)),
        # the library as a long table, for the table view's Export to Excel
        ('/scenario/repository/sleeves.xlsx', ('GET',)),
        ('/scenario/repository/activity.csv', ('GET',)),
        ('/scenario/repository/proposals', ('GET',)),
        ('/scenario/repository/proposals.csv', ('GET',)),
        ('/scenario/repository/proposals/views', ('GET',)),
        ('/scenario/repository/proposals/{proposalId}', ('GET',)),
        ('/scenario/repository/proposals/{proposalId}/workbook', ('GET',)),
        ('/scenario/repository/proposals/{proposalId}/deck', ('GET',)),
        # the private-markets funding split (D148)
        ('/scenario/repository/funding', ('GET',)),
        ('/scenario/repository/funding', ('PUT',)),
        ('/scenario/repository/funding/remove', ('POST',)),
        ('/scenario/repository/funding/history', ('GET',)),
        ('/scenario/repository/funding/revert', ('POST',)),
        # the overlay rules (D155)
        ('/scenario/repository/overlays', ('GET',)),
        ('/scenario/repository/overlays', ('PUT',)),
        ('/scenario/repository/overlays/remove', ('POST',)),
        ('/scenario/repository/overlays/history', ('GET',)),
        ('/scenario/repository/overlays/revert', ('POST',)),
        # the notices (D199), where the marketing lists were (D196)
        ('/scenario/repository/notices', ('GET',)),
        ('/scenario/repository/notices', ('PUT',)),
        ('/scenario/repository/notices/history', ('GET',)),
        ('/scenario/repository/notices/revert', ('POST',)),
        # the construction conditions (D264)
        ('/scenario/repository/construction-conditions', ('GET',)),
        ('/scenario/repository/construction-conditions', ('PUT',)),
        ('/scenario/repository/construction-conditions/history', ('GET',)),
        ('/scenario/repository/construction-conditions/revert', ('POST',)),
        # the private markets minimums (D200)
        ('/scenario/repository/pm-minimums', ('GET',)),
        ('/scenario/repository/pm-minimums', ('PUT',)),
        ('/scenario/repository/pm-minimums/history', ('GET',)),
        ('/scenario/repository/pm-minimums/revert', ('POST',)),
        ('/scenario/repository/pm-minimums/import/preview', ('POST',)),
        ('/scenario/repository/pm-minimums/import', ('POST',)),
        ('/scenario/repository/pm-minimums.xlsx', ('GET',)),
        # the investment restrictions (D203)
        ('/scenario/repository/restrictions', ('GET',)),
        ('/scenario/repository/restrictions', ('PUT',)),
        ('/scenario/repository/restrictions/history', ('GET',)),
        ('/scenario/repository/restrictions/revert', ('POST',)),
        # the mandate codes (D205)
        ('/scenario/repository/mandate-codes', ('GET',)),
        ('/scenario/repository/mandate-codes', ('PUT',)),
        ('/scenario/repository/mandate-codes/history', ('GET',)),
        ('/scenario/repository/mandate-codes/revert', ('POST',)),
        ('/scenario/repository/mandate-codes/import/preview', ('POST',)),
        ('/scenario/repository/mandate-codes/import', ('POST',)),
        ('/scenario/repository/mandate-codes.xlsx', ('GET',)),
        # the portfolio benchmarks (D211)
        ('/scenario/repository/portfolio-benchmarks', ('GET',)),
        ('/scenario/repository/portfolio-benchmarks', ('PUT',)),
        ('/scenario/repository/portfolio-benchmarks/history', ('GET',)),
        ('/scenario/repository/portfolio-benchmarks/revert', ('POST',)),
        ('/scenario/repository/portfolio-benchmarks/import/preview', ('POST',)),
        ('/scenario/repository/portfolio-benchmarks/import', ('POST',)),
        ('/scenario/repository/portfolio-benchmarks.xlsx', ('GET',)),
        # the product catalogue (D165)
        ('/scenario/repository/products', ('POST',)),
        ('/scenario/repository/products', ('PUT',)),
        ('/scenario/repository/products/order', ('POST',)),
        ('/scenario/repository/products/withdraw', ('POST',)),
        ('/scenario/repository/products/withdraw-many', ('POST',)),
        # the asset class order (D240) and the implementation types (D241)
        ('/scenario/repository/asset-class-order', ('GET',)),
        ('/scenario/repository/asset-class-order', ('PUT',)),
        ('/scenario/repository/implementation-types', ('GET',)),
        ('/scenario/repository/implementation-types', ('PUT',)),
        # a type renamed (D287)
        ('/scenario/repository/implementation-types/rename', ('POST',)),
        # the deck's FX hedging table (D244), shown and not edited (D261)
        ('/scenario/repository/fx-hedging', ('GET',)),
        ('/scenario/repository/products/restore', ('POST',)),
        ('/scenario/repository/products/revert', ('POST',)),
        ('/scenario/repository/products/history', ('GET',)),
        ('/scenario/repository/products/import/preview', ('POST',)),
        ('/scenario/repository/products/import', ('POST',)),
        ('/scenario/repository/products.csv', ('GET',)),
        # the fee card (D166)
        ('/scenario/repository/fees', ('GET',)),
        ('/scenario/repository/fees', ('PUT',)),
        ('/scenario/repository/fees/history', ('GET',)),
        ('/scenario/repository/fees/revert', ('POST',)),
        ('/scenario/repository/fees/import/preview', ('POST',)),
        ('/scenario/repository/fees/import', ('POST',)),
        ('/scenario/repository/fees.csv', ('GET',)),
    }
    for key, names in found.items():
        assert 'requireAdmin' in names, key


def test_the_console_payload_and_the_write_handlers(monkeypatch):
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    body = dashboardRouter.getRepository(caller=_caller('alice'))
    assert body['variants'] == sleeves.VARIANTS
    assert body['categories'] == sleeveRepo.categories()
    assert len(body['products']) == 73 and len(body['sleeves']) == 102
    assert body['user'] == 'alice' and body['store']['sleeves'] == 102

    made = dashboardRouter.createRepositorySleeve(
        {'variant': 'PMG ESG', 'category': 'Public Equity', 'name': 'Via Route',
         'products': [{'productId': A_PRODUCT, 'weight': 1}]}, caller=_caller('alice'))
    sleeveId = made['sleeve']['id']
    try:
        refused = dashboardRouter.updateRepositorySleeve(
            sleeveId, {'name': 'Via Route', 'products': [{'productId': A_PRODUCT, 'weight': .5}]},
            caller=_caller('alice'))
        assert refused.status_code == 422
        import json
        assert json.loads(refused.body)['field'] == 'weights'
        ok = dashboardRouter.updateRepositorySleeve(
            sleeveId, {'name': 'Via Route 2', 'products': [{'productId': A_PRODUCT, 'weight': 1}]},
            caller=_caller('alice'))
        assert ok['sleeve']['name'] == 'Via Route 2'
    finally:
        gone = dashboardRouter.deleteRepositorySleeve(sleeveId, caller=_caller('alice'))
    assert gone['deleted']['id'] == sleeveId


# ---- the catalogue view (D58) ----------------------------------------------------

def test_no_orphans_in_the_seed_and_the_payload_carries_the_field(monkeypatch):
    assert sleeveRepo.orphanProducts() == []
    assert sleeveRepo.census()['orphans'] == []
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    assert dashboardRouter.getRepository(caller=_caller('alice'))['orphans'] == []


def test_a_dropped_product_is_reported_by_product_with_the_sleeves_it_breaks(tmp_path, monkeypatch, capsys):
    """The other side of a broken sleeve: gathered by product, which is the
    question the catalogue view answers, and printed by the census."""
    dropped = _aPlacedProduct()
    with _outOfTheCatalogue(dropped):
        orphans = sleeveRepo.orphanProducts()
        assert [o['productId'] for o in orphans] == [dropped]
        breaks = orphans[0]['sleeves']
        assert breaks and all(set(s) == {'id', 'variant', 'variants', 'category', 'name'}
                              for s in breaks)
        broken = {e['id'] for e in sleeveRepo.census()['broken']}
        assert {s['id'] for s in breaks} == broken, 'the two views of the same failure agree'
        assert sleeveTools.main(['--census']) == 1
        out = capsys.readouterr().out
        assert 'NOT IN THE CATALOGUE (1)' in out and dropped in out


def test_catalogue_helpers_mirror_the_rules_they_implement():
    """The view's pure functions - the join, the enrichment, the derived
    figures, the faceted counts, the filter, the sort, the best-per-row
    marking and the banding by category (D100) - run through node against
    fixture data, the way the rounding and tilt mirrors are proved (D63)."""
    import json
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    jsPath = os.path.join(HERE, '..', '..', 'generator', 'js', 'repository.js')
    with open(jsPath, encoding='utf-8') as fh:
        source = fh.read()
    start = source.index('/* catalogue-helpers-begin')
    end = source.index('/* catalogue-helpers-end */')
    helpers = source[start:end]
    productsFx = [
        {'productId': 'a', 'name': 'Alpha ETF', 'ticker': 'ALP', 'assetClass': 'IG Corporate', 'style': 'Passive',
         'vehicle': 'ETF', 'source': 'Internal', 'liquidity': 'Daily', 'exposureCurrency': 'USD',
         'productCost': 0.14, 'feeGroup': 'Passive', 'distributionYield': 4.62, 'minimumInvestment': None},
        {'productId': 'b', 'name': 'Beta SMA', 'ticker': '—', 'assetClass': 'IG Corporate', 'style': 'Active',
         'vehicle': 'SMA', 'source': 'Internal', 'liquidity': 'Daily', 'exposureCurrency': 'USD',
         'productCost': 0.28, 'feeGroup': 'Core Active', 'distributionYield': 4.85, 'minimumInvestment': 5_000_000},
        {'productId': 'c', 'name': 'Gamma Fund', 'ticker': 'GAM', 'assetClass': 'Multi-Strategy', 'style': 'Active',
         'vehicle': 'Mutual Fund', 'source': 'External', 'liquidity': 'Quarterly', 'exposureCurrency': 'Local',
         'productCost': 0.90, 'feeGroup': 'Alternatives', 'distributionYield': None, 'minimumInvestment': 1000},
    ]
    sleevesFx = [
        {'id': 1, 'variant': 'T1', 'category': 'Fixed Income', 'name': 'S1',
         'products': [{'productId': 'a', 'weight': 0.6}, {'productId': 'b', 'weight': 0.4}]},
        {'id': 2, 'variant': 'T2', 'category': 'Fixed Income', 'name': 'S2',
         'products': [{'productId': 'a', 'weight': 1.0}]},
    ]
    facets = [{'key': 'category'}, {'key': 'vehicle'}, {'key': 'liquidity'}, {'key': 'book'}]
    script = helpers + '''
const products = %s, sleeves = %s, facets = %s;
const rows = catEnrich(products, sleeves, 2000000);
const ids = rs => rs.map(r => r.p.productId);
const run = (state, sort) => ids(catSort(catFilter(rows, state), sort));
const none = { query: '', filters: {} };
// the banded view (D100): in rows2, product a is held by an Equity sleeve as well
const sleeves2 = sleeves.concat([{ id: 3, variant: 'T1', category: 'Equity', name: 'S3',
                                  products: [{ productId: 'a', weight: 1.0 }] }]);
const rows2 = catEnrich(products, sleeves2, 2000000);
const onlyEquity = { query: '', filters: { category: ['Equity'] } };
// D178: a product's own category bands it, whatever its sleeves' are
const own = products.map(p => p.productId === 'c' ? Object.assign({}, p, { category: 'Hedge Funds' })
                             : p.productId === 'a' ? Object.assign({}, p, { category: 'Equity' }) : p);
const rows3 = catEnrich(own, sleeves2, 2000000);
const bands = (rs, order, chosen) => catGroups(rs, order, chosen).map(g => ({
  key: g.key, ids: ids(g.rows), lo: +g.lo.toFixed(2), hi: +g.hi.toFixed(2), notDaily: g.notDaily }));
process.stdout.write(JSON.stringify({
  join: catJoin(sleeves),
  enriched: rows.map(r => ({ id: r.p.productId, used: r.used, cats: r.categories, books: r.books,
                              keys: Object.keys(r).sort(), net: r.net === null ? null : +r.net.toFixed(2), tooBig: r.tooBig })),
  noMandate: catEnrich(products, sleeves, null).map(r => r.tooBig),
  facets: catFacets(rows, facets, none, { book: ['T1', 'T2', 'Not yet placed'] }),
  facetsOtherFilters: catFacets(rows, facets, { query: '', filters: { vehicle: ['ETF'] } }, {}),
  byVehicle: run({ query: '', filters: { vehicle: ['SMA', 'ETF'] } }, null),
  byBook: run({ query: '', filters: { book: ['T2'] } }, null),
  unplaced: run({ query: '', filters: { category: ['No category'] } }, null),
  bySearch: run({ query: 'gam', filters: {} }, null),
  costAsc: run(none, { key: 'productCost', dir: 'asc' }),
  yieldDesc: run(none, { key: 'distributionYield', dir: 'desc' }),
  yieldAsc: run(none, { key: 'distributionYield', dir: 'asc' }),
  minAsc: run(none, { key: 'minimumInvestment', dir: 'asc' }),
  best: catBest(rows),
  banded: bands(catSort(rows, { key: 'productCost', dir: 'desc' }), ['Fixed Income', 'No category']),
  bandOrder: bands(rows, ['No category', 'Fixed Income']).map(g => g.key),
  twice: bands(rows2, ['Equity', 'Fixed Income', 'No category']),
  chosen: bands(catFilter(rows2, onlyEquity), ['Equity', 'Fixed Income', 'No category'], ['Equity']),
  unlisted: bands(rows2, ['No category']).map(g => g.key),
  ownBands: bands(rows3, ['Equity', 'Fixed Income', 'Hedge Funds', 'No category']).map(g => [g.key, g.ids]),
  ownFacet: catFacets(rows3, [{ key: 'category' }], none, {}).category,
  ownSearch: ids(catFilter(rows3, { query: 'hedge', filters: {} })),
  nothing: catGroups([], ['Fixed Income']),
}));
''' % (json.dumps(productsFx), json.dumps(sleevesFx), json.dumps(facets))
    out = subprocess.run([node, '-e', script], capture_output=True, text=True, check=True)
    got = json.loads(out.stdout)
    assert got['join'] == {'a': {'used': 2, 'categories': ['Fixed Income'], 'books': ['T1', 'T2']},
                           'b': {'used': 1, 'categories': ['Fixed Income'], 'books': ['T1']}}
    a, b, c = got['enriched']
    # product fees only (D114): net is the yield less the product's own cost,
    # and a row carries no management or all-in figure at all
    assert a['keys'] == ['books', 'categories', 'classes', 'count', 'listing', 'matched', 'net', 'p',
                         'tooBig', 'used', 'v', 'varies'], 'each line read at its first listing (D207, D214, D218)'
    assert a['net'] == 4.48
    assert (b['net'], b['tooBig']) == (4.57, True), 'a $5m minimum is above a $2m mandate'
    assert (c['net'], c['used'], c['cats'], c['books']) == (None, 0, [], []), 'no yield means no net; unplaced means empty joins'
    assert got['noMandate'] == [False, False, False], 'no mandate open: nothing flagged'
    f = got['facets']
    assert f['category'] == [{'value': 'Fixed Income', 'count': 2}, {'value': 'No category', 'count': 1}]
    assert f['book'] == [{'value': 'T1', 'count': 2}, {'value': 'T2', 'count': 1}, {'value': 'Not yet placed', 'count': 1}]
    assert f['liquidity'] == [{'value': 'Daily', 'count': 2}, {'value': 'Quarterly', 'count': 1}]
    # with Vehicle = ETF in force, every OTHER facet counts only the ETF, and
    # the vehicle facet itself still counts everything - so a choice can be widened
    g = got['facetsOtherFilters']
    assert g['liquidity'] == [{'value': 'Daily', 'count': 1}, {'value': 'Quarterly', 'count': 0}]
    assert g['vehicle'] == [{'value': 'ETF', 'count': 1}, {'value': 'Mutual Fund', 'count': 1}, {'value': 'SMA', 'count': 1}]
    assert got['byVehicle'] == ['a', 'b'] and got['byBook'] == ['a'] and got['unplaced'] == ['c']
    assert got['bySearch'] == ['c']
    assert got['costAsc'] == ['a', 'b', 'c']
    assert got['yieldDesc'] == ['b', 'a', 'c'] and got['yieldAsc'] == ['a', 'b', 'c'], 'a blank sorts last either way'
    assert got['minAsc'] == ['c', 'b', 'a']
    assert got['best'] == {'productCost': 'a', 'distributionYield': 'b', 'net': 'b'}
    # banded by category (D100): the bands in the order given, the rows in the
    # order they came in - so a sort applies within a band - and each band with
    # its count, its product-cost range and how many of its products are not daily
    assert got['banded'] == [
        {'key': 'Fixed Income', 'ids': ['b', 'a'], 'lo': 0.14, 'hi': 0.28, 'notDaily': 0},
        {'key': 'No category', 'ids': ['c'], 'lo': 0.90, 'hi': 0.90, 'notDaily': 1}]
    assert got['bandOrder'] == ['No category', 'Fixed Income'], 'the order is the one handed in, not first come'
    # category is a join: a product two categories hold stands in both bands ...
    assert [(g['key'], g['ids']) for g in got['twice']] == [
        ('Equity', ['a']), ('Fixed Income', ['a', 'b']), ('No category', ['c'])]
    # ... and with a category filter in force, only the chosen categories make bands
    assert [(g['key'], g['ids']) for g in got['chosen']] == [('Equity', ['a'])]
    assert got['unlisted'] == ['No category', 'Equity', 'Fixed Income'], 'a category the order does not name comes after, by name'
    # D178: a product's own category is its one band - a, held by Equity and
    # Fixed Income sleeves, stands only under its own; c, in no sleeve, under
    # its own; b, with none of its own, still by its sleeves
    assert got['ownBands'] == [['Equity', ['a']], ['Fixed Income', ['b']], ['Hedge Funds', ['c']]]
    assert got['ownFacet'] == [{'value': 'Equity', 'count': 1}, {'value': 'Fixed Income', 'count': 1},
                               {'value': 'Hedge Funds', 'count': 1}]
    assert got['ownSearch'] == ['c'], 'the search reads the category too'
    assert got['nothing'] == []


def test_the_catalogue_opens_by_category_and_shows_product_fees_only():
    """D114. The catalogue describes products; a management fee depends on a
    proposal's schedule, tier and level, so it has no place there. No column,
    facet, figure, label or link in the catalogue refers to one - and the view
    opens banded by category, sorted by product cost."""
    jsPath = os.path.join(HERE, '..', '..', 'generator', 'js', 'repository.js')
    with open(jsPath, encoding='utf-8') as fh:
        source = fh.read()
    state = source[source.index('var cat = {'):source.index('};', source.index('var cat = {'))]
    assert "group: true," in state, 'the catalogue opens by category'
    assert "sort: { key: 'productCost', dir: 'asc' }" in state
    columns = source[source.index('var CAT_COLUMNS'):source.index('var CAT_NUMERIC')]
    facets = source[source.index('var CAT_FACETS'):source.index('var CAT_COLUMNS')]
    for gone in ("key: 'mgmt'", "key: 'allIn'"):
        assert gone not in columns, gone
    assert "key: 'feeGroup'" not in facets
    for gone in ('App.managementFee', 'data-catfee', 'catTierId', 'catPricedLabel', 'Net of all-in',
                 'Fee card ·', "'<span class=\"rng\">all-in '"):
        assert gone not in source, gone
    # a flat view is the one a link now has to name
    assert "if (!cat.group) q.set('group', 'flat');" in source
    assert "cat.group = q.get('group') !== 'flat';" in source
# ---- creating under several books, and copying between them (D61) ----------------

def test_one_definition_can_be_created_under_several_types_at_once():
    """The console's Create with several types ticked: a sleeve is defined
    once and offered wherever it is wanted, rather than typed out per book -
    and since D179 it is ONE sleeve, shared by them, not a copy per type."""
    made = sleeveRepo.createSleeves(
        ['Irish Onshore', 'PMG ESG'], 'Public Equity', 'Shared Definition',
        [{'productId': A_PRODUCT, 'weight': 0.6}, {'productId': ANOTHER, 'weight': 0.4}],
        note='one definition', user='alice')
    try:
        assert len(made) == 1
        m = made[0]
        assert m['variants'] == ['PMG ESG', 'Irish Onshore'], 'VARIANTS order'
        assert m['shared'] and m['variant'] == 'PMG ESG, Irish Onshore'
        assert m['name'] == 'Shared Definition' and m['note'] == 'one definition'
        assert [p['productId'] for p in m['products']] == [A_PRODUCT, ANOTHER]
        assert m['offeredUnder'] == ['PMG ESG', 'Irish Onshore']
        # and it reaches the pickers of both, but not of the books not asked for
        for variant in ('PMG ESG', 'Irish Onshore'):
            assert sleeves.sleeveExists('Public Equity', 'Shared Definition', variant)
        for variant in ('PMG Standard', 'US Onshore'):
            assert not sleeves.sleeveExists('Public Equity', 'Shared Definition', variant)
    finally:
        for m in made:
            sleeveRepo.deleteSleeve(m['id'])


def test_a_clash_in_one_type_writes_none_of_them():
    """All or nothing. A half-applied create would leave the library saying
    something nobody asked for, and the admin with no way to tell."""
    # a name PMG ESG offers and Irish Onshore does not, so the refusal comes
    # from one of the two and the other is left provably untouched
    irish = {s['name'] for s in sleeves.listSleeves('Public Equity', 'Irish Onshore')}
    clashing = next(s['name'] for s in sleeves.listSleeves('Public Equity', 'PMG ESG')
                    if s['name'] not in irish)
    before = sleeveRepo.describe()['sleeves']
    with pytest.raises(ValidationError) as exc:
        sleeveRepo.createSleeves(
            ['Irish Onshore', 'PMG ESG'], 'Public Equity', clashing,
            [{'productId': A_PRODUCT, 'weight': 1.0}])
    assert exc.value.field == 'name'
    assert sleeveRepo.describe()['sleeves'] == before
    assert not sleeves.sleeveExists('Public Equity', clashing, 'Irish Onshore')


@pytest.mark.parametrize('variants, field', [
    ([], 'variants'),
    (['Not A Type'], 'variant'),
    (['PMG ESG', 'Not A Type'], 'variant'),
])
def test_the_type_list_itself_is_validated(variants, field):
    """An unknown type is named, never quietly dropped - a caller that asks
    for a book that does not exist has made a mistake worth hearing about."""
    with pytest.raises(ValidationError) as exc:
        sleeveRepo.createSleeves(variants, 'Public Equity', 'Should Not Save',
                                 [{'productId': A_PRODUCT, 'weight': 1.0}])
    assert exc.value.field == field


def test_a_fixed_category_refuses_a_second_sleeve_however_it_arrives():
    """Copying into a book whose fixed category already holds its one sleeve
    is the same refusal as building a second one by hand."""
    variant = sleeves.VARIANTS[1]
    with pytest.raises(ValidationError) as exc:
        sleeveRepo.createSleeves([variant], rules.VOL_PREMIUM_CATEGORY, 'A Second One',
                                 [{'productId': A_PRODUCT, 'weight': 1.0}])
    assert exc.value.field == 'category'


def test_the_route_takes_a_list_of_types_and_reports_them_all(monkeypatch):
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    body = dashboardRouter.createRepositorySleeve(
        {'variants': ['US Onshore', 'PMG Standard'], 'category': 'Hedge Funds',
         'name': 'Route Shared', 'products': [{'productId': A_PRODUCT, 'weight': 1}]},
        caller=_caller('alice'))
    made = body['sleeves']
    try:
        assert len(made) == 1 and body['sleeve'] == made[0]
        assert made[0]['variants'] == ['PMG Standard', 'US Onshore']
        # the single-type form still works, for callers that send one
        one = dashboardRouter.createRepositorySleeve(
            {'variant': 'PMG ESG', 'category': 'Hedge Funds', 'name': 'Route Shared',
             'products': [{'productId': A_PRODUCT, 'weight': 1}]}, caller=_caller('alice'))
        made.append(one['sleeve'])
        assert one['sleeve']['variant'] == 'PMG ESG'
    finally:
        for m in made:
            sleeveRepo.deleteSleeve(m['id'])


# ---- the built stylesheet carries every section the console needs ----------------

def test_the_built_stylesheet_still_carries_every_console_section():
    """A splice that replaces one stylesheet section by its neighbours' markers
    can take a whole section with it and nothing fails - the page renders,
    unstyled. It happened once (D62 took the catalogue's styles). The built
    CSS is what the host serves, so that is what is checked: one selector
    from each section of the console's stylesheet, and the page's own."""
    css = os.path.join(HERE, '..', '..', 'proposalTool', 'static', 'css', 'proposalTool.css')
    with open(css, encoding='utf-8') as fh:
        built = fh.read()
    sections = {
        'console frame':      ['.dialog.repo{', '.repo-h{', '.repo-seg button[aria-selected="true"]'],
        # the three panes became the cards and the table (D156)
        'sleeves view':       ['.sv-mode button[aria-pressed="true"]', '.sv-tile{', '.sv-card{', '.sv-sect{',
                               '.sv-editbar{', '.sv-tbl th{', '.sv-drawer{', '.sv-cmp{', '.repo-fixed{'],
        'editor':             ['.repo-prods .pr{', '.repo-search{', '.repo-menu li[aria-selected="true"]', '.repo-tot{'],
        'creation and menu':  ['.sv-new{', '.repo-vars{', '.repo-ctx{', '.repo-mi.danger{'],
        'catalogue view':     ['.cat-tools{', '.cat-facets{', '.cat-fo.on{', '.cat-menu{', '.cat-tbl th{',
                               '.cat-tbl td.nm{', '.cat-tbl tr.pin td{', '.cat-tbl tr.cur td{', '.cat-tbl td.used.zero{',
                               '.liq.slow{', '.cat-tray{', '.cat-cmp td.best{', '.cat-detail{', '.cat-usedin .r{',
                               '.cat-link{'],
        'admin entry points': ['.rail-admin-bar{', '.rail-admin-btn{', 'body.rail-collapsed .rail-admin-bar{',
                               '.tier-admin{'],
        'the record (D65)':   ['.repo-hist{', '.repo-histh{', '.rev-h{', '.rev.now .rev-n{', '.rev-changes{',
                               '.rev-products{', '.rev-put{'],
        'archive and feed':   ['.arc-sel{', '.arc-sel select{', '.arc-tbl tr.pin td{', '.arc-badge.gone{',
                               '.arc-detail{', '.arc-db{', '.act-chip.on{', '.act-day{', '.act-ev{',
                               '.act-badge.deleted{', '.act-more{'],
        'proposal register':  ['.dialog.repo.register{', '.reg-tbl tr[data-regrow]{', '.arc-badge.warn{',
                               '.reg-detail{', '.reg-pic tr.grp td{', '.reg-pic td.sub{'],
        'fee card':           ['.dialog.rc{', '.rc-seg button[aria-selected="true"]', '.rate-grid .rc-grp{',
                               '.rate-grid td.ring{', '.rc-legend i.k-ring{'],
    }
    missing = {name: [s for s in selectors if s not in built] for name, selectors in sections.items()}
    missing = {name: gone for name, gone in missing.items() if gone}
    assert not missing, 'stylesheet sections missing from the build: {}'.format(missing)
    # and the mirror the host serves is the same file
    mirror = os.path.join(HERE, '..', 'cyrus_pmg', 'dashboard', 'proposalTool', 'static', 'css', 'proposalTool.css')
    with open(mirror, encoding='utf-8') as fh:
        assert fh.read() == built, 'the service mirror has drifted from the page'


# ---- surviving an outage: the degraded banner and the cold-landing page (D64) ----

def test_the_shell_carries_both_outage_surfaces():
    """Two mutually exclusive states, and each needs its markup in the shell:
    the banner for a page that survived on its cache, the full page for a cold
    landing with nothing to show."""
    html = os.path.join(HERE, '..', '..', 'proposalTool', 'proposalTool.html')
    with open(html, encoding='utf-8') as fh:
        shell = fh.read()
    for needed in ('id="degraded"', 'id="degraded-retry"', 'id="degraded-now"',
                   'id="view-schema-error"', 'id="down-safe"', 'id="down-retry"',
                   'id="down-more"', 'id="schema-error-reason"', 'id="schema-retry"'):
        assert needed in shell, 'the shell is missing {}'.format(needed)
    mirror = os.path.join(HERE, '..', 'cyrus_pmg', 'dashboard', 'proposalTool', 'proposalTool.html')
    with open(mirror, encoding='utf-8') as fh:
        assert fh.read() == shell, 'the service mirror has drifted from the page'


def test_the_proxy_says_which_outage_it_is():
    """The page's two messages are only honest because the proxy distinguishes
    an unreachable backend from a slow one. Pinned here because the wording is
    quoted to the user (D64)."""
    front = os.path.join(HERE, '..', 'cyrus_pmg', 'dashboard', 'dashboardFrontend.py')
    with open(front, encoding='utf-8') as fh:
        source = fh.read()
    assert "'The scenario service is not reachable. '" in source and '502' in source
    assert "'The scenario service timed out.'" in source and '504' in source
    # and apiFetch has to report both to the page, or nothing goes read only
    js = os.path.join(HERE, '..', '..', 'proposalTool', 'static', 'js', 'api.js')
    with open(js, encoding='utf-8') as fh:
        built = fh.read()
    assert 'App.noteService(resp.status !== 502 && resp.status !== 504' in built
    assert 'App.noteService(false, 0)' in built, 'a failed fetch must count as down too'


def test_the_outage_state_machine_runs():
    """The backoff, the read-only gate and the snapshot round trip, exercised
    in node against the built page - no DOM, just the rules."""
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'core.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()
    start = source.index('var RETRY_STEPS')
    end = source.index('function noteService(')
    backoff = source[start:end]
    script = backoff + '''
const seen = [0,1,2,3,4,5,6,7,20].map(retryDelay);
process.stdout.write(JSON.stringify({
  steps: seen,
  monotonic: seen.every((v, i, a) => i === 0 || v >= a[i - 1]),
  capped: seen[seen.length - 1] === seen[6],
}));
'''
    out = subprocess.run([node, '-e', script], capture_output=True, text=True, check=True)
    import json
    got = json.loads(out.stdout)
    assert got['steps'][:6] == [3000, 5000, 8000, 13000, 21000, 30000]
    assert got['monotonic'], 'a backoff that shortens is not a backoff'
    assert got['capped'], 'the interval has to stop growing or an outage stops being watched'


def test_read_only_is_one_gate_not_many():
    """canEdit is what every control in the rail, the pickers and the dialogs
    asks before enabling itself. Degraded mode works by failing that one
    question, so nothing can be changed that could not be saved (D64)."""
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'core.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()
    assert "function canEdit() { return state.service !== 'down'" in source
    assert "function canExport() { return state.service !== 'down'" in source
    # and recovery must not leave the restored columns beside their refetch
    assert 'state.columns = [];' in source[source.index('async function recover()'):
                                           source.index('async function recover()') + 600]


# --------------------------------------------------------------------------
# The running history (D65)
#
# The rule the whole table exists to keep: a sleeve's earlier versions are
# readable for ever, and a delete takes a sleeve out of the LIBRARY without
# taking it off the record. Everything below is a way of trying to break that.
# --------------------------------------------------------------------------

def _sleeve(name='History Test', products_=None, **kw):
    return sleeveRepo.createSleeve(
        kw.pop('variant', 'PMG ESG'), kw.pop('category', 'Public Equity'), name,
        products_ or [{'productId': A_PRODUCT, 'weight': 0.6},
                      {'productId': ANOTHER, 'weight': 0.4}],
        user=kw.pop('user', 'alice'), **kw)


def test_every_seeded_sleeve_starts_with_a_baseline_revision():
    entry = sleeveRepo.listAll()[0]
    trail = sleeveRepo.history(entry['id'])
    assert trail, 'a seeded sleeve has a history from the first connection'
    assert trail[-1]['revision'] == 1
    assert trail[-1]['action'] in ('baseline', 'seeded')
    assert trail[-1]['changes'] == [], 'the first revision has nothing to compare against'


def test_an_edit_keeps_the_version_it_replaced():
    made = _sleeve('Keeps What It Replaced')
    try:
        sleeveRepo.updateSleeve(made['id'], 'Renamed',
                                [{'productId': A_PRODUCT, 'weight': 1.0}], user='bob')
        trail = sleeveRepo.history(made['id'])
        assert [e['revision'] for e in trail] == [2, 1], 'newest first'

        was, now = trail[1], trail[0]
        assert was['name'] == 'Keeps What It Replaced' and now['name'] == 'Renamed'
        assert [p['productId'] for p in was['products']] == [A_PRODUCT, ANOTHER]
        assert [p['productId'] for p in now['products']] == [A_PRODUCT]
        assert was['products'][0]['weight'] == 0.6, 'the earlier weights survive the edit'
        assert now['actor'] == 'bob' and was['actor'] == 'alice'
        assert now['current'] is True and was['current'] is False
    finally:
        sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_the_history_says_what_moved():
    made = _sleeve('Says What Moved')
    try:
        sleeveRepo.updateSleeve(made['id'], 'Says What Moved',
                                [{'productId': A_PRODUCT, 'weight': 0.75},
                                 {'productId': ANOTHER, 'weight': 0.25}], user='bob')
        changes = sleeveRepo.history(made['id'])[0]['changes']
        assert any('60% to 75%' in c for c in changes), changes
        assert any('40% to 25%' in c for c in changes), changes
        assert all('gs-us-corporate' not in c for c in changes), 'products read by name'

        sleeveRepo.updateSleeve(made['id'], 'Third Name',
                                [{'productId': A_PRODUCT, 'weight': 1.0}], user='bob')
        changes = sleeveRepo.history(made['id'])[0]['changes']
        assert 'Renamed from Says What Moved' in changes
        assert any(c.startswith('Removed ') for c in changes), changes
    finally:
        sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_a_delete_leaves_the_library_but_not_the_record():
    made = _sleeve('Leaves The Library')
    sleeveRepo.deleteSleeve(made['id'], user='dave')

    assert made['id'] not in [e['id'] for e in sleeveRepo.listAll()]
    assert 'Leaves The Library' not in [
        s['name'] for s in sleeves.listSleeves('Public Equity', 'PMG ESG')]

    gone = [e for e in sleeveRepo.listArchived() if e['id'] == made['id']]
    assert len(gone) == 1 and gone[0]['archivedBy'] == 'dave'
    assert gone[0]['archived'] is True

    trail = sleeveRepo.history(made['id'])
    assert [e['action'] for e in trail] == ['deleted', 'created']
    assert [p['productId'] for p in trail[0]['products']] == [A_PRODUCT, ANOTHER], \
        'the deleting revision holds what the sleeve looked like when it went'


def test_a_deleted_sleeve_frees_its_name_and_can_still_come_back():
    first = _sleeve('Freed Name')
    sleeveRepo.deleteSleeve(first['id'], user='dave')

    second = _sleeve('Freed Name')                       # the name is available again
    assert second['id'] != first['id']
    with pytest.raises(ValidationError):
        sleeveRepo.restoreSleeve(first['id'], user='dave')   # ...so the restore is refused

    sleeveRepo.deleteSleeve(second['id'], user='dave')
    back = sleeveRepo.restoreSleeve(first['id'], user='dave')
    try:
        assert back['archived'] is False and back['id'] == first['id']
        assert [e['action'] for e in sleeveRepo.history(first['id'])] == \
            ['restored', 'deleted', 'created']
        assert 'Freed Name' in [s['name'] for s in sleeves.listSleeves('Public Equity', 'PMG ESG')]
    finally:
        sleeveRepo.deleteSleeve(first['id'], user='dave')


def test_a_deleted_sleeve_cannot_be_edited_or_deleted_twice():
    made = _sleeve('Not Editable Once Gone')
    sleeveRepo.deleteSleeve(made['id'], user='dave')
    with pytest.raises(ValidationError):
        sleeveRepo.updateSleeve(made['id'], 'Nope',
                                [{'productId': A_PRODUCT, 'weight': 1.0}], user='dave')
    with pytest.raises(ValidationError):
        sleeveRepo.deleteSleeve(made['id'], user='dave')


def test_a_revert_puts_a_version_back_without_rewinding_the_record():
    made = _sleeve('Reverts Cleanly')
    try:
        sleeveRepo.updateSleeve(made['id'], 'Reverts Cleanly',
                                [{'productId': A_PRODUCT, 'weight': 1.0}], user='bob')
        back = sleeveRepo.revertSleeve(made['id'], 1, user='carol')

        assert [(p['productId'], p['weight']) for p in back['products']] == \
            [(A_PRODUCT, 0.6), (ANOTHER, 0.4)], 'the original composition is in force again'

        trail = sleeveRepo.history(made['id'])
        assert [e['revision'] for e in trail] == [3, 2, 1]
        assert trail[0]['action'] == 'reverted' and trail[0]['actor'] == 'carol'
        assert trail[1]['action'] == 'updated', 'the revision it replaced is still there'
        assert len(trail[1]['products']) == 1
    finally:
        sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_a_revert_is_validated_like_any_other_save():
    made = _sleeve('Validated Revert')
    try:
        with pytest.raises(ValidationError):
            sleeveRepo.revertSleeve(made['id'], 99, user='carol')
    finally:
        sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_history_is_append_only_across_a_whole_life():
    """The property that matters: no operation ever shortens the trail."""
    made = _sleeve('Append Only')
    depth = len(sleeveRepo.history(made['id']))
    for step in (lambda: sleeveRepo.updateSleeve(
                     made['id'], 'Append Only', [{'productId': A_PRODUCT, 'weight': 1.0}],
                     user='bob'),
                 lambda: sleeveRepo.revertSleeve(made['id'], 1, user='carol'),
                 lambda: sleeveRepo.deleteSleeve(made['id'], user='dave'),
                 lambda: sleeveRepo.restoreSleeve(made['id'], user='dave')):
        step()
        grown = len(sleeveRepo.history(made['id']))
        assert grown == depth + 1, 'every write appends exactly one revision'
        depth = grown
    revisions = [e['revision'] for e in sleeveRepo.history(made['id'])]
    assert revisions == sorted(revisions, reverse=True)
    assert len(set(revisions)) == len(revisions), 'revision numbers are unique and dense'
    sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_the_console_payload_and_the_endpoints_carry_the_record(monkeypatch):
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    made = _sleeve('Reaches The Console')
    sleeveRepo.updateSleeve(made['id'], 'Reaches The Console',
                            [{'productId': A_PRODUCT, 'weight': 1.0}], user='alice')

    body = dashboardRouter.getRepository(caller=_caller('alice'))
    assert 'archived' in body and isinstance(body['archived'], list)
    mine = [s for s in body['sleeves'] if s['id'] == made['id']][0]
    assert mine['revisions'] == 2

    trail = dashboardRouter.getRepositorySleeveHistory(made['id'], caller=_caller('alice'))
    assert trail['sleeveId'] == made['id'] and len(trail['history']) == 2

    dashboardRouter.deleteRepositorySleeve(made['id'], caller=_caller('alice'))
    after = dashboardRouter.getRepository(caller=_caller('alice'))
    assert made['id'] in [s['id'] for s in after['archived']]
    assert made['id'] not in [s['id'] for s in after['sleeves']]
    assert len(dashboardRouter.getRepositorySleeveHistory(made['id'], caller=_caller('alice'))['history']) == 3

    restored = dashboardRouter.restoreRepositorySleeve(made['id'], caller=_caller('alice'))
    assert restored['sleeve']['archived'] is False
    reverted = dashboardRouter.revertRepositorySleeve(
        made['id'], {'revision': 1}, caller=_caller('alice'))
    assert len(reverted['sleeve']['products']) == 2
    sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_a_replacing_import_retires_the_library_rather_than_erasing_it():
    before = {e['id'] for e in sleeveRepo.listAll()}
    rows = [('PMG ESG', 'Public Equity', 'Only Survivor', '', A_PRODUCT, 1.0)]
    sleeveRepo.importRows(rows, replace=True, user='importer')
    try:
        assert len(sleeveRepo.listAll()) == 1
        retired = {e['id'] for e in sleeveRepo.listArchived()}
        assert before <= retired, 'every retired sleeve is still on the record'
        one = sorted(before)[0]
        assert sleeveRepo.history(one)[0]['action'] == 'deleted'
        assert sleeveRepo.history(one)[0]['actor'] == 'importer'
    finally:
        # put the library back the way the rest of the session expects it
        sleeveRepo.importRows(_seedRows(), replace=True, user='seed')


# --------------------------------------------------------------------------
# The archive and the feed (D66)
# --------------------------------------------------------------------------

def test_the_feed_is_the_whole_record_newest_first_and_pages_without_overlap():
    made = _sleeve('Feed Subject')
    sleeveRepo.updateSleeve(made['id'], 'Feed Subject',
                            [{'productId': A_PRODUCT, 'weight': 1.0}], user='bob')
    sleeveRepo.deleteSleeve(made['id'], user='dave')

    page = sleeveRepo.activity(limit=2)
    assert [e['action'] for e in page['entries']] == ['deleted', 'updated']
    assert page['entries'][0]['sleeveId'] == made['id']
    assert page['entries'][0]['sleeveArchived'] is True
    assert page['next'], 'more than two rows on record'

    rest = sleeveRepo.activity(limit=500, before=page['next'])
    seen = {e['cursor'] for e in page['entries']}
    assert not (seen & {e['cursor'] for e in rest['entries']}), 'no row appears on two pages'
    assert page['total'] == len(page['entries']) + len(rest['entries']) + (1 if rest['next'] else 0) \
        or page['total'] >= len(page['entries']) + len(rest['entries'])


def test_the_feed_filters_and_its_facets_count_what_the_other_filters_leave():
    made = _sleeve('Feed Filter', user='zed')
    sleeveRepo.deleteSleeve(made['id'], user='zed')
    only = sleeveRepo.activity(actions=['deleted'], actor='zed')
    assert all(e['action'] == 'deleted' and e['actor'] == 'zed' for e in only['entries'])
    assert only['entries'] and only['entries'][0]['sleeveId'] == made['id']
    # the action facet is counted with the action filter left out, so the
    # other actions zed performed are still offered from here
    assert 'created' in only['facets']['action']
    # and the actor facet, with the actor left out, still offers everyone
    assert 'alice' in only['facets']['actor']


def test_the_feed_text_query_reaches_product_names_and_change_lines():
    made = _sleeve('Feed Query Target')
    sleeveRepo.updateSleeve(made['id'], 'Feed Query Target',
                            [{'productId': A_PRODUCT, 'weight': 1.0}], user='bob')
    byProduct = sleeveRepo.activity(query='corporate bond', limit=500)
    assert made['id'] in {e['sleeveId'] for e in byProduct['entries']}
    byChange = sleeveRepo.activity(query='Removed', actions=['updated'], limit=500)
    assert any(e['sleeveId'] == made['id'] for e in byChange['entries'])
    nothing = sleeveRepo.activity(query='zzz-no-such-thing-zzz')
    assert nothing['entries'] == [] and nothing['next'] is None
    sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_a_batch_restore_is_all_or_nothing_and_checks_itself():
    a = _sleeve('Batch A'); b = _sleeve('Batch B')
    sleeveRepo.deleteSleeve(a['id'], user='dave'); sleeveRepo.deleteSleeve(b['id'], user='dave')
    # a live sleeve now takes B's name, so the batch cannot come back clean
    blocker = _sleeve('Batch B')
    with pytest.raises(ValidationError):
        sleeveRepo.restoreSleeves([a['id'], b['id']], user='dave')
    assert a['id'] in [e['id'] for e in sleeveRepo.listArchived()], 'A was not restored alone'
    sleeveRepo.deleteSleeve(blocker['id'], user='dave')

    back = sleeveRepo.restoreSleeves([a['id'], b['id']], user='dave')
    assert sorted(e['name'] for e in back) == ['Batch A', 'Batch B']
    assert all(e['archived'] is False for e in back)
    for sleeveId in (a['id'], b['id']):
        assert sleeveRepo.history(sleeveId)[0]['action'] == 'restored'
        sleeveRepo.deleteSleeve(sleeveId, user='alice')


def test_a_batch_restore_refuses_two_sleeves_that_would_collide_with_each_other():
    a = _sleeve('Same Name')
    sleeveRepo.deleteSleeve(a['id'], user='dave')
    b = _sleeve('Same Name')                       # the name is free again
    sleeveRepo.deleteSleeve(b['id'], user='dave')
    with pytest.raises(ValidationError):
        sleeveRepo.restoreSleeves([a['id'], b['id']], user='dave')
    assert {a['id'], b['id']} <= {e['id'] for e in sleeveRepo.listArchived()}
    with pytest.raises(ValidationError):
        sleeveRepo.restoreSleeves([], user='dave')


def test_the_exports_carry_the_archive_and_the_feed_as_tables():
    made = _sleeve('Exported')
    sleeveRepo.deleteSleeve(made['id'], user='dave')
    archive = sleeveRepo.archiveRows()
    row = [r for r in archive if r[0] == made['id']][0]
    assert dict(zip(sleeveRepo.ARCHIVE_COLUMNS, row))['Sleeve'] == 'Exported'
    assert 'gs-us-corporate-bond-fund 60.00%' in row[-1]
    feed = sleeveRepo.activityRows(actions=['deleted'], actor='dave')
    assert feed and all(r[1] == 'deleted' and r[2] == 'dave' for r in feed)
    assert len(feed) == sleeveRepo.activity(actions=['deleted'], actor='dave')['total']


def test_the_feed_and_export_endpoints_answer_as_the_console_expects(monkeypatch):
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    made = _sleeve('Endpoint Feed')
    sleeveRepo.deleteSleeve(made['id'], user='alice')

    page = dashboardRouter.getRepositoryActivity(actions='deleted,created', actor='alice',
                                                 limit=5, caller=_caller('alice'))
    assert page['entries'] and set(e['action'] for e in page['entries']) <= {'deleted', 'created'}
    assert 'facets' in page and 'total' in page

    csv_ = dashboardRouter.exportRepositoryArchive(caller=_caller('alice'))
    assert csv_.media_type.startswith('text/csv')
    body = csv_.body.decode('utf-8')
    assert body.splitlines()[0] == ','.join(sleeveRepo.ARCHIVE_COLUMNS)
    assert 'Endpoint Feed' in body

    feedCsv = dashboardRouter.exportRepositoryActivity(actions='deleted', caller=_caller('alice'))
    assert 'Endpoint Feed' in feedCsv.body.decode('utf-8')

    back = dashboardRouter.restoreRepositorySleeves({'ids': [made['id']]}, caller=_caller('alice'))
    assert back['sleeves'][0]['archived'] is False
    sleeveRepo.deleteSleeve(made['id'], user='alice')


def test_four_workers_cold_starting_together_seed_the_library_once(tmp_path, monkeypatch):
    """The host runs several uvicorn workers against one store file, so the
    first request after a deployment can find four processes creating and
    seeding an empty database at the same moment.

    Both halves of that were broken and are asserted here. The sleeves table
    was created without IF NOT EXISTS behind a check-then-create, so three
    workers in four failed outright; and the seed itself was a second
    check-then-act, which let two workers both fill the library - the live-name
    index refused the duplicate sleeves, but sleeveHistory has no such index
    and ended up with one *seeded* revision per worker.

    The window between the check and the seed is widened deliberately: at real
    speed the four processes stagger themselves and the second race almost
    never fires, which is exactly what would have let it reach the host.
    """
    import subprocess
    import sys
    import time

    rows = list(sleeveRepo.readSeedRows(sleeveRepo.seedPath()))
    wantedSleeves = len({(variant, category, name, label)
                         for variant, category, name, label, _, _, _ in rows})
    wantedProducts = len(rows)

    database = tmp_path / 'cold.db'
    worker = tmp_path / 'worker.py'
    worker.write_text(
        'import os, sys, time\n'
        'os.environ["SCENARIO_SLEEVES_DB"] = sys.argv[1]\n'
        'from cyrus_pmg.pmgService.scenario import sleeveRepo\n'
        'realSeed = sleeveRepo._seed\n'
        'def slowSeed(session):\n'
        '    time.sleep(1.0)\n'
        '    return realSeed(session)\n'
        'sleeveRepo._seed = slowSeed\n'
        'while time.time() < float(sys.argv[2]):\n'
        '    pass\n'
        'print(len(sleeveRepo.listAll()))\n')

    environment = dict(os.environ, PYTHONPATH=os.path.abspath(os.path.join(HERE, '..')))
    environment.pop('SCENARIO_SLEEVES_DB', None)
    startAt = repr(time.time() + 3)
    running = [subprocess.Popen([sys.executable, str(worker), str(database), startAt],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=environment)
               for _ in range(4)]
    finished = [(process, ) + process.communicate() for process in running]

    for process, out, err in finished:
        assert process.returncode == 0, err[-2000:]
        assert int(out.strip()) == wantedSleeves

    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(database))
    assert storeTools.count(PMGPTSleeve) == wantedSleeves
    assert storeTools.count(PMGPTSleeveProduct) == wantedProducts
    # one 'seeded' revision per sleeve, not one per sleeve per worker
    assert storeTools.count(PMGPTSleeveHistory) == wantedSleeves
    assert storeTools.count(PMGPTRepositoryMeta, key='seededAt') == 1
    # and the catalogue and the settings beside them, once each
    assert storeTools.count(PMGPTProductHistory, action='seeded') == storeTools.count(PMGPTProduct)
    assert storeTools.count(PMGPTPolicyHistory, kind='feeCard') == 1
    assert storeTools.count(PMGPTPolicyHistory, kind='overlay') == 1


def test_the_mirror_hands_out_the_shape_the_host_hands_out(monkeypatch):
    """The mirror's dependencies must return what the host's return.

    The host's pmgEntitlement builds a UserData and hands it to the endpoint;
    this mirror once handed back a bare kerberos string instead. The whole
    suite passed against that divergence while three write paths crashed on
    the host's shape - a TypeError on every scenario created and an
    InterfaceError on every export and every sleeve save - and it took
    simulating the object by hand to find them.

    So the shape is asserted here directly: the five attributes the host's own
    code reads, all of which it reads through getattr with a default, and the
    two role helpers the entitlement gate is built on. What the stores persist
    is still the kerberos - that is checked wherever an actor or exportedBy is
    asserted, not here.
    """
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')

    admin = accessControl.requireAuth(_request('alice'))
    pwa = accessControl.requireAuth(_request('bob'))

    # the five attributes cyrus_pmg.pmgService.core.pmgEntitlement ever reads
    for who in (admin, pwa):
        assert isinstance(who.kerberos, str) and who.kerberos
        assert isinstance(who.role, str)
        assert isinstance(who.roles, list)
        assert isinstance(who.permissions, dict)
        assert isinstance(who.actionsAllowed, list)

    assert admin.role == accessControl.ROLE_ADMIN
    assert pwa.role == accessControl.ROLE_VIEWER, "the access list alone is PROD's grant: view"
    assert accessControl.hasRole(admin, accessControl.ROLE_ADMIN)
    assert not accessControl.hasRole(pwa, accessControl.ROLE_ADMIN)

    # the grants as the host expresses them: an allowlisted PWA holds
    # pmgapi:view and nothing more, which is all the proposal flow asks (D77)
    for who in (admin, pwa):
        assert accessControl.can(who, accessControl.RESOURCE_PMGAPI, accessControl.ACTION_VIEW)
    assert accessControl.can(admin, accessControl.RESOURCE_PMGAPI, accessControl.ACTION_MODIFY)
    assert not accessControl.can(pwa, accessControl.RESOURCE_PMGAPI, accessControl.ACTION_MODIFY)
    # post is PMGEditor's alone - neither of these holds it, per the policy
    for who in (admin, pwa):
        assert not accessControl.can(who, accessControl.RESOURCE_PMGAPI, accessControl.ACTION_POST)

    # and every write endpoint receives that object, not an id
    made = dashboardRouter.createRepositorySleeve(
        {'variant': 'PMG ESG', 'category': 'Public Equity', 'name': 'Caller Shape Probe',
         'products': [{'productId': _aPlacedProduct(), 'weight': 1.0}]},
        caller=admin)
    try:
        entry = made['sleeve']
        assert entry['createdBy'] == 'alice', 'the store keeps the kerberos, not the object'
        assert isinstance(sleeveRepo.history(entry['id'])[0]['actor'], str)
    finally:
        sleeveRepo.deleteSleeve(entry['id'], user='alice')


def test_a_currency_change_moves_the_columns_it_can_and_falls_back_for_the_rest():
    """A portfolio key carries its currency, so changing the base currency
    re-keys every column (D102).

    The old code asked whether the OLD key was available under the NEW
    currency's schema - "USD|Moderate|Core|0" against a CHF availability set -
    which never matched, so a currency change dropped every column including
    the proposed portfolio, and removing that is the one thing the store
    refuses. The rules the fix rests on, in node: the same combination in the
    new currency, and the nearest risk level offering it when it has none."""
    import json
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'core.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()

    def pull(name):
        start = source.index('function ' + name + '(')
        return source[start:source.index('\n}\n', start) + 3]

    helpers = ''.join(pull(n) for n in
                      ('keyStr', 'typesForRisk', 'isAllEquityRisk', 'reAllowed',
                       'buildKey', 'nearestAvailable'))
    # Low Vol and Moderate are offered in GBP; Moderate-Aggressive is not, and
    # All Equity holds no allocation type at all, so it keys without one.
    schema = {
        'options': {
            'riskLevels': ['LowVol', 'Moderate', 'ModAgg', 'All Equity'],
            'allocations': ['Core', 'Full'],
            'allocationTypesByRisk': {'LowVol': ['Core', 'Full'], 'Moderate': ['Core', 'Full'],
                                      'ModAgg': ['Core', 'Full'], 'All Equity': []},
            'reAllowed': ['Full'],
        },
        'availability': ['GBP|LowVol|Core|0', 'GBP|Moderate|Core|0', 'GBP|Full|NA|NA',
                         'GBP|Moderate|Full|1', 'GBP|All Equity|NA|NA', 'USD|ModAgg|Core|0'],
    }
    script = helpers + '''
const SCHEMA = %s;
var state = { basis: { currency: 'GBP' } };
function opt(path, fallback) {
  var at = SCHEMA;
  var parts = path.split('.');
  for (var i = 0; i < parts.length; i++) {
    if (at === null || at === undefined || !(parts[i] in at)) return fallback;
    at = at[parts[i]];
  }
  return at === undefined ? fallback : at;
}
const AVAIL = {};
SCHEMA.availability.forEach(function (k) { AVAIL[k] = 1; });
function available(k) { return !!AVAIL[keyStr(k)]; }
/* the move confirmBasisChange makes: the same combination, new currency */
const move = k => buildKey(k.allocationType, k.excludeRealAssets, k.riskLevel);
const usd = (risk, alloc, ex) => ({ currency: 'USD', riskLevel: risk,
                                    allocationType: alloc, excludeRealAssets: !!ex });
process.stdout.write(JSON.stringify({
  oldKeyIsNeverAvailable: available(usd('Moderate', 'Core')),
  moved: keyStr(move(usd('Moderate', 'Core'))),
  movedIsAvailable: available(move(usd('Moderate', 'Core'))),
  exclusionKept: keyStr(move(usd('Moderate', 'Full', true))),
  allEquityKeepsNoAllocation: keyStr(move({ currency: 'USD', riskLevel: 'All Equity',
                                            allocationType: null, excludeRealAssets: null })),
  withdrawn: available(move(usd('ModAgg', 'Core'))),
  fellTo: keyStr(nearestAvailable(move(usd('ModAgg', 'Core')))),
  nothingOffersIt: nearestAvailable({ currency: 'GBP', riskLevel: 'Moderate',
                                      allocationType: 'Nonesuch', excludeRealAssets: false }),
}));
''' % json.dumps(schema)
    out = subprocess.run([node, '-e', script], capture_output=True, text=True, check=True)
    got = json.loads(out.stdout)
    assert got['oldKeyIsNeverAvailable'] is False, \
        'the old currency\'s key cannot be found in the new currency: this was the bug'
    assert got['moved'] == 'GBP|Moderate|Core|0' and got['movedIsAvailable'] is True
    assert got['exclusionKept'] == 'GBP|Moderate|Full|1', 'the exclusion travels with the column'
    assert got['allEquityKeepsNoAllocation'] == 'GBP|All Equity|NA|NA'
    # a combination the new currency does not offer falls to the nearest level
    assert got['withdrawn'] is False
    assert got['fellTo'] == 'GBP|LowVol|Core|0', 'the first risk level the combination offers'
    assert got['nothingOffersIt'] is None, 'and nothing is invented when none does'


def test_the_page_never_asks_the_store_to_remove_the_proposed_portfolio():
    """The store refuses it (spec 2.7), so every request is a 422 in the
    user's face. Three paths used to send one: a basis change, a prune, and a
    base edit that promoted a comparison - the last racing its own POST, which
    already drops the duplicate in the same write (D102)."""
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'core.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()

    def body(name):
        start = source.index('function ' + name + '(')
        return source[start:source.index('\n}\n', start)]

    # a basis change removes the stale COMPARISON keys only
    basis = body('confirmBasisChange')
    assert 'state.columns.slice(1).map(function (col) { return col.key; })' in basis
    assert basis.count('deleteColumnOnServer') == 1, \
        'one removal path, over the comparisons, and nothing else'
    # the two sweeps that drop unavailable columns skip index 0
    for name in ('pruneUnavailableColumns', 'setVariant'):
        for line in body(name).splitlines():
            if 'deleteColumnOnServer' in line:
                assert 'i > 0' in line, name + ' must not remove the proposed portfolio'
    # promoting a comparison is a single recorded write
    assert 'deleteColumnOnServer' not in body('setBase'), \
        'recording a base drops a comparison that duplicates it; sending both raced'


def test_a_sleeve_says_what_it_holds_and_costs_before_it_is_chosen():
    """Choosing between SMA Only, Mutual Funds and Passive is the central act
    of step 2, and it was made blind: the consequence appeared only after the
    choice, in a table whose cost columns are off the right edge (D103).

    The picker now states, per sleeve, what it holds and what it would cost at
    the category's current weight - built from the same product costs and the
    same managementFee the table's own weighted fee is built from. Run in node
    against the extracted source."""
    import json
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'implementation.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()
    start = source.index('function sleeveShape(')
    fn = source[start:source.index('\n}\n', start) + 3]

    # A $10m mandate and a category at 40%, so the sleeve holds $4m: the 5% leg
    # is $200,000 against a $1m minimum and breaches it; the 45% leg is
    # $1,800,000 and clears its $250,000 minimum - but would not at a tenth of
    # the weight, which is the point of asking per category.
    sleeve = {'products': [
        {'weight': 0.50, 'productCost': 0.10, 'feeGroup': 'Passive', 'minimumInvestment': None},
        {'weight': 0.45, 'productCost': 0.30, 'feeGroup': 'Core Active', 'minimumInvestment': 250_000},
        {'weight': 0.05, 'productCost': 0.90, 'feeGroup': 'Alternatives', 'minimumInvestment': 1_000_000},
    ]}
    script = fn + '''
const MGMT = { Passive: 0.09, 'Core Active': 0.38, Alternatives: 0.76 };
function managementFee(group) { return group in MGMT ? MGMT[group] : null; }
function levelInForceWith() { return null; }
const SLEEVE = %s;
let priced = true, schedule = 'RDR';
var App = { includeFees: () => priced, feeSchedule: () => schedule, mandateSize: () => 10000000 };
const on = sleeveShape(SLEEVE, 40);
priced = false;
const off = sleeveShape(SLEEVE, 40);
priced = true;
const small = sleeveShape(SLEEVE, 4);           /* the whole sleeve is $400k */
process.stdout.write(JSON.stringify({
  on: { count: on.count, cost: +on.cost.toFixed(4), priced: on.priced, below: on.below },
  off: { cost: +off.cost.toFixed(4), priced: off.priced, below: off.below },
  smallBelow: small.below,
  empty: sleeveShape({ products: [] }, 40),
  unpriced: sleeveShape({ products: [{ weight: 1, productCost: 0.1, feeGroup: 'Nonesuch' }] }, 40).cost,
}));
''' % json.dumps(sleeve)
    got = json.loads(subprocess.run([node, '-e', script], capture_output=True,
                                    text=True, check=True).stdout)
    # all-in is the weight-weighted sum of product cost plus its management fee
    allIn = 0.50 * (0.10 + 0.09) + 0.45 * (0.30 + 0.38) + 0.05 * (0.90 + 0.76)
    assert got['on'] == {'count': 3, 'cost': round(allIn, 4), 'priced': True, 'below': 1}
    # unpriced, it is the product cost alone - and says so by not being "all-in"
    assert got['off']['priced'] is False
    assert got['off']['cost'] == round(0.50 * 0.10 + 0.45 * 0.30 + 0.05 * 0.90, 4)
    assert got['off']['below'] == 1, 'a minimum does not depend on the fee level'
    # at a tenth of the weight, the leg that cleared its $250,000 minimum no longer does
    assert got['smallBelow'] == 2
    assert got['empty'] is None, 'a sleeve with no products has nothing to say'
    assert got['unpriced'] is None, 'an unresolvable fee gives no figure, never a guessed one'


def test_step_two_says_its_state_once_and_in_three_places():
    """The head, the strip under the table and the export card all report the
    same gate (D103). It used to be worked out inline where the card is drawn,
    so the head could only repeat the sleeve count and the one fact that
    mattered - that the file cannot be produced - sat below five doughnuts."""
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'implementation.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()
    view = source[source.index('function renderView()'):]
    assert view.count('exportGate(') == 1, 'worked out once'
    for used in ('gate.headline', 'gate.html', 'gate.tone', 'gate.disabled'):
        assert used in view, used
    # the head, the strip and the card each read it
    assert 'cs-state ' in view and 'impl-state ' in view and 'export-gate ' in view
    # nothing is truncated out of the blocked list any more, and the remedy it
    # names has to be one this page can actually carry out
    gate = source[source.index('function exportGate('):source.index('function renderView()')]
    assert 'and 1 more' not in gate and "' more'" not in gate
    assert 'drop the product' not in gate, 'nothing here can drop a product from a sleeve'
    assert 'data-implgo=' in gate, 'each named product is the way to its row'


def test_the_register_prints_every_proposal_in_dollars():
    """The mandate and the top account size are entered in dollars whatever
    the base currency (D183), so the register prints a GBP mandate as
    $200.0m, with GBP beside it as its basis - not as £200.0m, which D105
    had it print when mandates were taken to be in their own currency.

    Run in node against the extracted source."""
    import json
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'repository.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()
    start = source.index('function money(n) {')
    fn = source[start:source.index('\n}\n', start) + 3]
    script = fn + '''
process.stdout.write(JSON.stringify({
  m: [money(200000000), money(52400000), money(7700), money(120), money(5e14)],
  blank: money(null),
}));
'''
    got = json.loads(subprocess.run([node, '-e', script], capture_output=True,
                                    text=True, check=True).stdout)
    assert got['m'] == ['$200.0m', '$52.4m', '$8k', '$120', '$500.0tn']
    assert got['blank'] == '—'
    assert 'CURRENCY_MARK' not in source and not re.search(r'\bmoney\([^()]*,', source), \
        'no figure in the register takes a currency'


def test_an_unsaved_sleeve_survives_the_exit_that_was_not_guarded():
    """Switching view, closing the dialog and moving to another sleeve were
    all guarded; a reload was not, and lost the draft silently (D105).

    The kept copy is written while there is something to lose and cleared only
    by the three things that mean it is no longer wanted - a save, a discard,
    and the admin turning the offer down. Clearing it whenever the draft in
    hand is clean would erase it on the first render after the reload it
    exists for, which is how it was first written."""
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'repository.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()

    def body(name):
        start = source.index('function ' + name + '(')
        return source[start:source.index('\n}\n', start)]

    assert "window.addEventListener('beforeunload'" in source
    keep = body('keepDraft')
    assert '!repo.dirty) return' in keep, 'written only while there is something to lose'
    assert 'removeItem' not in keep, 'a clean draft must not erase the kept copy'
    # the three that do clear it
    assert 'forgetKeptDraft()' in body('resolveLeaving'), 'discarding discards'
    assert 'forgetKeptDraft()' in source[source.index('async function saveDraft('):
                                         source.index('async function deleteCurrent(')], 'a save means it is in the store'
    turnedDown = source.index('ds.repokeptdrop')
    assert 'forgetKeptDraft()' in source[turnedDown:turnedDown + 200], 'turning it down clears it'
    # storage throws in a private window, and the console must still work
    assert keep.count('try {') == 1 and 'catch' in keep


def test_the_landing_offers_the_library_to_an_admin_and_to_nobody_else():
    """The console never needed a scenario - it opens cold at #repository and
    works - but the only visible entry was the rail's admin bar, and the rail
    is display:none on the landing page (D106).

    The strip that fixes that is gated the way the rail's bar is: rendered
    whole or not at all, so a non-admin's landing page has no gap where it
    would have been."""
    js = os.path.join(HERE, '..', '..', 'generator', 'js', 'repository.js')
    with open(js, encoding='utf-8') as fh:
        source = fh.read()
    start = source.index('function renderLandingAdmin(')
    body = source[start:source.index('\n}\n', start)]
    # gated on the role, and on being on the landing page rather than in a
    # workspace where the rail already carries the same entry points
    assert "App.phase() !== 'workspace'" in body
    assert 'host.hidden = !on' in body and "host.innerHTML = ''" in body, \
        'hidden AND emptied: a strip with nothing in it is worse than no strip'
    # one way in, the Repository, whose header's menus reach every view
    # (D212, D213) - a real anchor at the hash the console answers to, so a
    # middle click opens a second tab and a copied link still works
    assert '<a href="#repository" data-repoopen="repository">Repository</a>' in body
    assert body.count('<a href=') == 1 and 'LANDING_VIEWS' not in source

    shell = os.path.join(HERE, '..', '..', 'generator', 'build_styles.py')
    with open(shell, encoding='utf-8') as fh:
        page = fh.read()
    assert '<div class="lp-admin" id="lpadmin" hidden></div>' in page, \
        'it starts hidden, so it can never flash before the schema says who is asking'


def _otherProcessCanWrite(path) -> bool:
    import subprocess
    import sys
    code = ('import sqlite3, sys\n'
            'c = sqlite3.connect(sys.argv[1], timeout=0.2)\n'
            'try:\n'
            '    c.execute("BEGIN IMMEDIATE"); print("wrote")\n'
            'except sqlite3.OperationalError as exc:\n'
            '    print(exc)\n')
    out = subprocess.run([sys.executable, '-c', code, str(path)], capture_output=True, text=True)
    return 'wrote' in out.stdout


@pytest.mark.skipif(os.name != 'posix', reason='the hazard is POSIX locking')
def test_reading_the_file_stamp_inside_a_write_keeps_its_lock(tmp_path, monkeypatch):
    """A save that checks the catalogue reads the file's stamp while it holds
    the write lock. On POSIX, closing any handle on a file drops every lock
    the process holds on it, so a stamp read by open-and-close let another
    process write in between; read through a handle kept open, the lock
    holds."""
    import sqlite3
    path = tmp_path / 'held.db'
    conn = sqlite3.connect(str(path))
    conn.execute('CREATE TABLE t (x)')
    conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    conn.execute('INSERT INTO t VALUES (1)')
    try:
        assert not _otherProcessCanWrite(path), 'the write lock is held'
        for _ in range(3):
            assert dbSession._fileState(str(path)) is not None
        assert not _otherProcessCanWrite(path), 'reading the stamp kept it'
        # the way it was read before: open, read, close - and the lock is gone
        monkeypatch.setattr(dbSession.os, 'name', 'nt')
        dbSession._fileState(str(path))
        assert _otherProcessCanWrite(path)
    finally:
        conn.rollback()
        conn.close()


def test_every_button_in_the_console_is_one_its_click_handler_answers():
    """The console's click handler answers only to the attributes it names;
    a button carrying none of them does nothing when clicked (D211)."""
    with open(os.path.join(HERE, '..', '..', 'generator', 'js', 'repository.js'), encoding='utf-8') as fh:
        source = fh.read()
    start = source.index("var el = e.target.closest ? e.target.closest(\n    '[data-repoclose]")
    named = set(re.findall(r'\[data-([a-z0-9]+)\]', source[start:source.index(') : null;', start)]))
    named.add('repoopen')
    deaf = []
    for m in re.finditer(r'<(?:button|a)\b([^>]*)', source):
        carried = set(re.findall(r'data-([a-z0-9]+)', m.group(1)))
        if carried and not carried & named:
            deaf.append((source.count('\n', 0, m.start()) + 1, sorted(carried)))
    assert 'pbm' in named
    assert not deaf


# ---- Export to Excel: the library as a long table ---------------------------

def _workbook(content):
    import io
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(content), data_only=True)


def test_the_library_exports_as_a_long_table_a_row_per_product():
    live = sleeveRepo.listAll()
    book = _workbook(sleeveRepo.libraryWorkbook())
    assert book.sheetnames == [sleeveRepo.SEED_SHEET, sleeveRepo.RULES_SHEET]
    rows = list(book[sleeveRepo.SEED_SHEET].iter_rows(values_only=True))
    assert list(rows[0]) == sleeveRepo.LIBRARY_COLUMNS
    assert len(rows) - 1 == sum(len(e['products']) for e in live)
    first = live[0]
    mine = [r for r in rows[1:] if r[13] == first['id']]
    assert [r[4] for r in mine] == [p['productId'] for p in first['products']]
    assert abs(sum(r[5] for r in mine) - 1.0) < 1e-6
    assert all(r[2] == first['name'] and r[1] == first['category'] for r in mine)


def test_the_export_keeps_only_the_sleeves_asked_for_and_their_rules():
    live = sleeveRepo.listAll()
    chosen = [live[0]['id'], live[-1]['id']]
    rows = sleeveRepo.libraryRows(chosen)
    assert {r[13] for r in rows} == set(chosen)
    assert sleeveRepo.libraryRows([]) == []
    book = _workbook(sleeveRepo.libraryWorkbook(chosen))
    names = {(r[0], r[1], r[2], r[3]) for r in rows}
    for r in list(book[sleeveRepo.RULES_SHEET].iter_rows(values_only=True))[1:]:
        assert tuple('' if v is None else v for v in r[:4]) in names


def test_the_exported_sheet_reads_back_as_the_interchange_shape(tmp_path):
    path = tmp_path / 'library.xlsx'
    path.write_bytes(sleeveRepo.libraryWorkbook())
    read = list(sleeveRepo.readSeedRows(str(path)))
    expected = [tuple(r) for r in sleeveRepo.exportRows()]
    assert [r[:5] for r in read] == [r[:5] for r in expected]
    assert all(abs(a[5] - b[5]) < 1e-9 and a[6] == b[6] for a, b in zip(read, expected))


def test_the_endpoint_serves_the_workbook_and_refuses_bad_ids(monkeypatch):
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    some = sleeveRepo.listAll()[0]['id']
    found = dashboardRouter.exportRepositorySleeves(ids=str(some), caller=_caller('alice'))
    assert found.media_type.startswith('application/vnd.openxmlformats')
    assert 'sleeve-library-' in found.headers['content-disposition']
    rows = list(_workbook(found.body)[sleeveRepo.SEED_SHEET].iter_rows(values_only=True))[1:]
    assert rows and {r[13] for r in rows} == {some}
    bad = dashboardRouter.exportRepositorySleeves(ids='1,x', caller=_caller('alice'))
    assert bad.status_code == 400


# ------------------------------------------------- one change, or nothing ---

def test_a_save_that_fails_part_way_leaves_the_sleeve_as_it_was(monkeypatch):
    """A save is one change to the library (D307): the version it replaces,
    its products, its rules and its revision are written together or not at
    all, whatever the store - nothing is left half saved, and nothing is in
    the archive that the history does not know of."""
    made = _sleeve('All Or Nothing')
    try:
        archived = len(sleeveRepo.listArchived())
        stamp = dbSession.changeStamp()

        def fails(*args, **kwargs):
            raise RuntimeError('after the sleeve and its products were written')
        with monkeypatch.context() as patched:
            patched.setattr(sleeveRepo, '_recordHistory', fails)
            with pytest.raises(RuntimeError):
                sleeveRepo.updateSleeve(made['id'], 'Renamed', [{'productId': ANOTHER, 'weight': 1.0}],
                                        user='bob', base=made['revisions'])
            with pytest.raises(RuntimeError):
                sleeveRepo.createSleeve('PMG ESG', 'Public Equity', 'Never Made',
                                        [{'productId': A_PRODUCT, 'weight': 1.0}], user='bob')
            with pytest.raises(RuntimeError):
                sleeveRepo.deleteSleeve(made['id'], user='bob')
        now = sleeveRepo.getSleeve(made['id'])
        assert now == made and len(sleeveRepo.history(made['id'])) == 1
        assert len(sleeveRepo.listArchived()) == archived, 'no version kept for a save that never was'
        assert 'Never Made' not in [e['name'] for e in sleeveRepo.listAll('PMG ESG')]
        assert storeTools.count(PMGPTSleeve, name='Never Made') == 0
        assert dbSession.changeStamp() == stamp, 'and the library says nothing changed'
        # the same save, allowed to finish
        saved = sleeveRepo.updateSleeve(made['id'], 'Renamed', [{'productId': ANOTHER, 'weight': 1.0}],
                                        user='bob', base=made['revisions'])
        assert saved['name'] == 'Renamed' and saved['revisions'] == 2 and dbSession.changeStamp() != stamp
    finally:
        sleeveRepo.deleteSleeve(made['id'], user='cleanup')


def test_a_list_of_sleeves_reads_as_each_one_read_alone():
    """The lists read every sleeve's products and rules once for them all;
    what each says of a sleeve is what the sleeve says read alone."""
    listed = sleeveRepo.listAll()
    assert listed and listed[::9] == [sleeveRepo.getSleeve(e['id']) for e in listed[::9]]
    with dbSession.transaction('library', write=False) as session:
        ids = [e['id'] for e in listed]
        together = sleeveRepo._productsOf(session, ids)
        assert all(together[i] == sleeveRepo._productRows(session, i) for i in ids[::9])
        rules = sleeveRepo._rulesOf(session)
        assert all(rules.get(i, []) == sleeveRepo._ruleRows(session, i) for i in ids[::9])
        # past the most it names one by one, a read takes them all and keeps the ones asked for
        many = sleeveRepo._productsOf(session, ids + list(range(10 ** 6, 10 ** 6 + sleeveRepo._NAMED_MAX)))
        assert all(many[i] == together[i] for i in ids) and many[10 ** 6] == []
