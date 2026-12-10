"""What a delivered proposal asks to be constructed, by its UID (D316), and
what has changed since that bears on trading it (D317).

The register under test is the per-session temporary database conftest
points SCENARIO_REGISTER_DB at; nothing here changes the library or the
catalogue - a change since delivery is put in front of the check, not made.
"""

import copy
import json

import pytest
from test_proposal_register import _deliver

from cyrus_pmg.pmgService import dashboardRouter
from cyrus_pmg.pmgService.scenario import accountRequests, constructionParameters, products, proposalRegister
from cyrus_pmg.pmgService.scenario.types import ValidationError


def _lines(answer):
    return [line for group in answer['implementation'] for line in group['lines']]


# ------------------------------------------------------------ the answer ---

def test_a_uid_answers_with_everything_the_proposal_asks_to_be_constructed():
    entry, _, model = _deliver()
    answer = constructionParameters.forProposal(entry['proposalId'])
    assert answer['format'] == constructionParameters.FORMAT == 1
    assert answer['proposalId'] == entry['proposalId']
    assert answer['deliveredBy'] == 'alice' and answer['deliveredAt'] == entry['exportedAt']
    assert answer['mandate'] == {
        'mandateSize': 50_000_000.0, 'topAccountSize': 50_000_000.0, 'currency': 'USD',
        'hedging': 'Hedged', 'implementationType': entry['variant'], 'custodian': 'gsi',
        'custodianName': entry['entityName'] or None, 'benchmark': entry.get('benchmark') or None,
        'benchmarkMnemonic': entry.get('benchmarkMnemonic') or None}
    assert answer['portfolio']['kind'] == 'strategic'
    assert answer['portfolio']['key'] == 'USD|Moderate|Full|0'
    assert answer['portfolio']['riskLevel'] == 'Moderate'
    assert answer['portfolio']['excludeRealAssets'] is False
    # both allocations as delivered: the strategic one by asset class, the
    # implemented one line by line in the files' order
    assert answer['strategicAllocation'] == entry['allocation']
    assert [g['category'] for g in answer['implementation']] == [g['category'] for g in model['groups']]
    for group, built in zip(answer['implementation'], model['groups']):
        assert group['sleeve']['name'] == built['sleeve']
        assert [l['productId'] for l in group['lines']] == [i['productId'] for i in built['items']]
    assert answer['fees']['included'] and answer['fees']['schedule'] == entry['feeSchedule']
    assert answer['changedSince'] == []
    # the whole answer is plain data: it travels as JSON unchanged
    assert json.loads(json.dumps(answer)) == answer


def test_each_line_carries_the_delivered_weight_and_the_exact_one_beside_it():
    entry, _, model = _deliver()
    lines = _lines(constructionParameters.forProposal(entry['proposalId']))
    built = [i for g in model['groups'] for i in g['items']]
    assert lines and len(lines) == len(built)
    for line, item in zip(lines, built):
        assert line['weightPct'] == item['printedPct'] and line['notional'] == item['notional']
        assert line['exactWeightPct'] == item['exactPct']
        # the delivered weight is the exact one to the hundredth, give or
        # take the hundredth largest remainder moves to close on 100
        assert abs(line['weightPct'] - line['exactWeightPct']) <= 0.01 + 1e-9
    assert abs(sum(l['exactWeightPct'] for l in lines) - 100.0) < 1e-6
    assert any(l['exactWeightPct'] != l['weightPct'] for l in lines), 'nothing was rounded'


def test_each_line_carries_every_listing_of_its_product_and_marks_the_one_held():
    entry, _, _ = _deliver()
    lines = _lines(constructionParameters.forProposal(entry['proposalId']))
    for line in lines:
        product = products.get(line['productId'])
        every = products.modernise(product)['listings']
        assert line['listingsAsOf'] == 'delivery'
        assert len(line['listings']) == len(every) >= 1
        held = [l for l in line['listings'] if l['held']]
        assert len(held) == 1, line['productId']
        # the one marked is the one the files named
        for field in ('isin', 'cusip', 'sedol', 'code', 'issueCurrency'):
            assert (held[0].get(field) or None) == (line['held'].get(field) or None), field
        assert held[0]['listing'] == line['held']['listing']
        for listing in line['listings']:
            assert listing['offered'] is True
            assert not {'productCost', 'feeGroup', 'distributionYield'} & set(listing)


def test_what_is_not_a_uid_and_a_uid_nobody_has_are_told_apart():
    entry, _, _ = _deliver()
    with pytest.raises(ValidationError):
        constructionParameters.forProposal('not-a-uid')
    with pytest.raises(constructionParameters.UnknownProposal):
        constructionParameters.forProposal('PMG-000000000000')
    # typed in either case, it is the same proposal
    lower = constructionParameters.forProposal(entry['proposalId'].lower())
    assert lower['proposalId'] == entry['proposalId']


def test_the_address_gives_the_answer_the_function_gives():
    entry, _, _ = _deliver()
    served = dashboardRouter.constructionOfProposal(entry['proposalId'])
    assert served == constructionParameters.forProposal(entry['proposalId'])
    assert dashboardRouter.constructionOfProposal('nonsense').status_code == 422
    missing = dashboardRouter.constructionOfProposal('PMG-000000000000')
    assert missing.status_code == 404
    assert json.loads(missing.body)['field'] == 'proposalId'


def test_a_proposal_delivered_before_listings_were_kept_is_given_them_as_they_are_now():
    entry, _, _ = _deliver()
    old = copy.deepcopy(proposalRegister.getProposal(entry['proposalId']))
    for group in old['implemented']:
        for item in group['items']:
            for since in ('listings', 'exactPct', 'isg'):
                item.pop(since)
    answer = constructionParameters.fromEntry(old)
    for line in _lines(answer):
        assert line['exactWeightPct'] is None and line['weightPct'] is not None
        assert line['listingsAsOf'] == 'now'
        assert len([l for l in line['listings'] if l['held']]) == 1
    # with no minimum on record, a line below today's is taken to have been
    # above the one it had; nothing else reads as changed
    assert {c['kind'] for c in answer['changedSince']} <= {'belowMinimum'}


# ------------------------------------------------- changed since delivery ---

def _changed(monkeypatch, alter):
    """What changedSince reports for a fresh proposal once *alter* has had
    its way with the first line's product as the catalogue reads it."""
    entry, _, _ = _deliver()
    held = proposalRegister.getProposal(entry['proposalId'])
    first = held['implemented'][0]['items'][0]
    real = products.entry

    def entryNow(productId):
        product = real(productId)
        return alter(product, first) if productId == first['productId'] else product
    monkeypatch.setattr(constructionParameters.products, 'entry', entryNow)
    return held, first, constructionParameters.changedSince(held)


def test_nothing_has_changed_the_moment_a_proposal_is_delivered():
    entry, _, _ = _deliver()
    assert constructionParameters.changedSince(proposalRegister.getProposal(entry['proposalId'])) == []


def test_a_sleeve_changed_or_removed_since_is_reported():
    entry, _, _ = _deliver()
    held = proposalRegister.getProposal(entry['proposalId'])
    pins = [p for p in held['sleeves'] if p['sleeveId'] is not None]
    assert len(pins) >= 2
    pins[0].update(moved=True, nowRevision=pins[0]['revision'] + 2)
    pins[1].update(archived=True)
    changes = constructionParameters.changedSince(held)
    assert [c['kind'] for c in changes] == ['sleeveChanged', 'sleeveRemoved']
    assert changes[0]['was'] == pins[0]['revision'] and changes[0]['now'] == pins[0]['revision'] + 2
    assert pins[0]['sleeve'] in changes[0]['text'] and 'changed since' in changes[0]['text']
    assert pins[1]['sleeve'] in changes[1]['text'] and 'removed' in changes[1]['text']


def test_a_product_withdrawn_or_gone_since_is_reported(monkeypatch):
    _, first, changes = _changed(monkeypatch, lambda product, line: dict(product, withdrawn=True))
    assert [c['kind'] for c in changes] == ['productWithdrawn']
    assert changes[0]['productId'] == first['productId'] and first['name'] in changes[0]['text']
    monkeypatch.undo()
    _, first, changes = _changed(monkeypatch, lambda product, line: None)
    assert [c['kind'] for c in changes] == ['productMissing']


def test_a_listing_gone_or_identified_differently_since_is_reported(monkeypatch):
    def without(product, line):
        # the listing it held gives way to another: a different class or
        # mandate, in another currency
        out = dict(product)
        held = products.findListing(product, line)
        out['listings'] = [dict(l, isin='XS0000000009', code='ZZ9', issueCurrency='JPY')
                           if products.sameListing(l, held) else dict(l)
                           for l in products.modernise(product)['listings']]
        return out
    _, first, changes = _changed(monkeypatch, without)
    assert [c['kind'] for c in changes] == ['listingRemoved']
    assert first['name'] in changes[0]['text']
    monkeypatch.undo()

    def recoded(product, line):
        out = dict(product)
        held = products.findListing(product, line)
        out['listings'] = [dict(l, sedol='B0NEW01') if products.sameListing(l, held) else dict(l)
                           for l in products.modernise(product)['listings']]
        return out
    entry, _, _ = _deliver()
    held = proposalRegister.getProposal(entry['proposalId'])
    first = held['implemented'][0]['items'][0]
    first['sedol'] = 'B0OLD01'           # as if the record had named one
    real = products.entry
    monkeypatch.setattr(constructionParameters.products, 'entry',
                        lambda pid: recoded(real(pid), dict(first, sedol=None))
                        if pid == first['productId'] else real(pid))
    changes = constructionParameters.changedSince(held)
    assert [c['kind'] for c in changes] == ['listingChanged']
    assert changes[0]['field'] == 'sedol'
    assert changes[0]['was'] == 'B0OLD01' and changes[0]['now'] == 'B0NEW01'
    assert 'SEDOL' in changes[0]['text']


def test_a_minimum_now_above_the_amount_held_is_reported(monkeypatch):
    def raised(product, line):
        out = dict(product)
        held = products.findListing(product, line)
        out['listings'] = [dict(l, minimumInvestment=_above(line, l))
                           if products.sameListing(l, held) else dict(l)
                           for l in products.modernise(product)['listings']]
        return out

    def _above(line, listing):
        # above the amount held, and above the minimum it had at delivery
        return float(max(line['notional'], listing.get('minimumInvestment') or 0)) + 1.0
    _, first, changes = _changed(monkeypatch, raised)
    assert [c['kind'] for c in changes] == ['belowMinimum']
    assert changes[0]['minimum'] > first['notional'] and changes[0]['notional'] == first['notional']
    # a minimum the line was already under at delivery has not changed
    monkeypatch.undo()
    assert _changed(monkeypatch, lambda product, line: product)[2] == []


# ------------------------------------------------- where the changes show ---

def test_the_account_form_and_the_register_are_told_what_has_changed():
    entry, _, _ = _deliver()
    assert accountRequests.lookup(entry['proposalId'])['changedSince'] == []
    from test_proposal_register import _caller
    served = dashboardRouter.getRegisterProposal(entry['proposalId'], caller=_caller('alice'))
    assert served['proposal']['changedSince'] == []


def test_a_scenario_knows_the_proposal_it_delivered_last():
    assert proposalRegister.latestForScenario('sc_never_delivered') is None
    assert dashboardRouter.deliveredFromScenario('sc_never_delivered') == {'proposal': None, 'changedSince': []}
    _deliver(scenarioId='sc_delivered_twice')
    second, _, _ = _deliver(scenarioId='sc_delivered_twice', user='carol')
    latest = proposalRegister.latestForScenario('sc_delivered_twice')
    assert latest['proposalId'] == second['proposalId'] and latest['delivered'] == 2
    served = dashboardRouter.deliveredFromScenario('sc_delivered_twice')
    assert served['proposal'] == {'proposalId': second['proposalId'], 'exportedAt': second['exportedAt'],
                                  'exportedBy': 'carol', 'delivered': 2}
    assert served['changedSince'] == []
