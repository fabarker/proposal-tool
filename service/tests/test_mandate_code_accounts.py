"""Mandate codes by offering entity and custodian (D319).

A mandate code group may name the offering entities and custodians (custody
platforms) it holds. They are the account's, chosen on the account opening
request, so the request fills the mandate's code the moment its choices
settle it - at once where every entity and custodian still open gives one
code - and waits otherwise. The server works it out again on Submit.
"""

import base64
import csv

import pytest
from test_proposal_register import _deliver

from cyrus_pmg.pmgService.scenario import accountRequests, mandateCodes, proposalRegister, sleeveRepo
from cyrus_pmg.pmgService.scenario.types import ValidationError


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    sleeveRepo.describe()
    yield tmp_path


def _group(name, code, **chosen):
    return dict({'name': name, 'code': code}, **{d: chosen.get(d, []) for d in mandateCodes.GROUP_DIMENSIONS},
                **{d: chosen[d] for d in mandateCodes.ACCOUNT_DIMENSIONS if d in chosen})


def _save(*groups):
    mandateCodes.save({'groups': list(groups)}, user='alice', base=mandateCodes.current()['revision'])


def _payload(uid, **over):
    return dict({'proposalId': uid, 'mandateName': 'Herrera Family Trust', 'groupAccountNumber': 'C8123456', 'clientRelationship': 'New',
                 'accountType': 'Trust', 'mifidClass': 'Professional', 'taxDomicile': 'Spain',
                 'ukRndClient': 'No', 'gsAffiliate': 'No', 'offeringEntity': 'GSBE',
                 'phasingTimeline': '3 months', 'custodyPlatform': 'GSI', 'restrictions': []}, **over)


def _mandateRow(entry, **chosen):
    rows = accountRequests.smaDetails(entry, **chosen)['rows']
    return next(r for r in rows if r['kind'] == 'mandate')


# ------------------------------------------------------------ the codes ---

def test_a_group_naming_entities_gives_its_code_only_at_those(store):
    cell = mandateCodes.cells()[0]
    variant = cell.split('|')[0]
    _save(_group('At GSI', 'E1', types=[variant], entities=['GSI']), _group('Everything else', '7L'))
    assert mandateCodes.codeForProposal(cell, entity='GSI', custodian='GSCO') == ('E1', None)
    assert mandateCodes.codeForProposal(cell, entity='GSBE', custodian='GSCO') == ('7L', None)
    # not chosen yet: the entities still open give different codes, so it waits
    assert mandateCodes.codeForProposal(cell) == (None, 'account')
    assert mandateCodes.codeForProposal(cell, custodian='GSCO') == (None, 'account')
    # a portfolio no such group holds has its code at once
    other = next(c for c in mandateCodes.cells() if not c.startswith(variant + '|'))
    assert mandateCodes.codeForProposal(other) == ('7L', None)


def test_where_every_choice_still_open_gives_one_code_it_is_given_at_once(store):
    cell = mandateCodes.cells()[0]
    variant = cell.split('|')[0]
    # two groups that give the same code whichever entity: no wait
    _save(_group('At GSI', 'X1', types=[variant], entities=['GSI']),
          _group('Elsewhere', 'X1', types=[variant], entities=['GSBE', 'GSBZ']), _group('Rest', '7L'))
    assert mandateCodes.codeForProposal(cell) == ('X1', None)
    # no group holds it at any entity: no code, whatever is chosen
    _save(_group('At GSI', 'X1', types=[variant], entities=['GSI']),
          _group('Others', 'O1', types=[t for t in mandateCodes.types() if t != variant]))
    assert mandateCodes.codeForProposal(cell, entity='GSBE') == (None, 'portfolio')
    assert mandateCodes.codeForProposal(cell) == (None, 'account')


def test_the_custodian_rules_as_the_entity_does_and_both_together(store):
    cell = mandateCodes.cells()[0]
    variant = cell.split('|')[0]
    _save(_group('GSI at GSLU', 'B1', types=[variant], entities=['GSI'], custodians=['GSLU']),
          _group('At GSLU', 'B2', types=[variant], custodians=['GSLU']), _group('Rest', '7L'))
    assert mandateCodes.codeForProposal(cell, entity='GSI', custodian='GSLU') == ('B1', None)
    assert mandateCodes.codeForProposal(cell, entity='GSBE', custodian='GSLU') == ('B2', None)
    assert mandateCodes.codeForProposal(cell, entity='GSI', custodian='GSCO') == ('7L', None)
    by = mandateCodes.current()['byAccount'][cell]
    assert by['|GSI|GSLU'] == 'B1' and by['|GSBE|GSLU'] == 'B2' and by['|GSI|GSCO'] == '7L'
    assert len(by) == len(mandateCodes.entities()) * len(mandateCodes.custodians())
    assert mandateCodes.gaps()['noAccountCode'] == []


def test_a_group_every_account_of_which_a_group_above_takes_is_refused(store):
    with pytest.raises(ValidationError) as err:
        _save(_group('Everything', '7L'), _group('At GSI', 'E1', entities=['GSI']))
    assert 'taken by a group above it' in err.value.message


def test_an_entity_or_custodian_not_on_offer_is_refused(store):
    with pytest.raises(ValidationError) as err:
        _save(_group('Nowhere', 'N1', entities=['XX']), _group('Rest', '7L'))
    assert "'XX' is not one of the offering entities" in err.value.message


def test_the_gaps_name_the_entity_and_custodian_without_a_code(store):
    cell = mandateCodes.cells()[0]
    variant = cell.split('|')[0]
    _save(_group('At GSI', 'E1', types=[variant], entities=['GSI']),
          _group('Others', 'O1', types=[t for t in mandateCodes.types() if t != variant]))
    missing = [g for g in mandateCodes.gaps()['noAccountCode'] if g['cell'] == cell]
    assert {g['entity'] for g in missing} == set(mandateCodes.entities()) - {'GSI'}
    assert all(g['sleeve'] is None and g['custodian'] is None for g in missing)


def test_the_file_carries_the_entities_and_custodians_and_loads_back(store, tmp_path):
    _save(_group('At GSI', 'E1', entities=['GSI'], custodians=['GSCO', 'GSLU']), _group('Rest', '7L'))
    rows = mandateCodes.exportRows()
    assert rows[0][-2:] == ['OfferingEntity', 'Custodian']
    assert [r[-2:] for r in rows[1:]] == [['GSI', 'GSLU, GSCO'], ['All', 'All']]
    path = tmp_path / 'codes.csv'

    def upload(table):
        with open(path, 'w', newline='', encoding='utf-8') as fh:
            csv.writer(fh).writerows(table)
        return base64.b64encode(path.read_bytes()).decode('ascii')
    again = mandateCodes.preview('codes.csv', upload(rows))
    assert again['problems'] == [] and again['changed'] == 0
    rows[1][-2] = 'Atlantis'
    bad = mandateCodes.preview('codes.csv', upload(rows))
    assert any('OfferingEntity "Atlantis"' in p for p in bad['problems'])


def test_the_history_says_what_moved(store):
    _save(_group('At GSI', 'E1', entities=['GSI']), _group('Rest', '7L'))
    changes = mandateCodes.history()[0]['changes']
    assert any('offering entity GSI' in c for c in changes)
    assert any('take another code' in c for c in changes)


# ------------------------------------------------- the account request ---

def test_the_request_waits_for_the_entity_then_fills_and_submits_with_it(store, monkeypatch):
    # a benchmark to hand, so the code alone decides the row
    monkeypatch.setattr(accountRequests, 'mandateBenchmark', lambda entry: ('MSCI World', 'MXWO', 'table'))
    entry, _, _ = _deliver(scenarioId='sc_by_entity')
    held = proposalRegister.getProposal(entry['proposalId'])
    variant = held['variant']
    _save(_group('At GSI', 'E1', types=[variant], entities=['GSI']), _group('Rest', '7L'))
    # at the lookup nothing is chosen: the code waits, every answer to hand
    row = _mandateRow(held)
    assert row['waiting'] and row['code'] == '' and row['problem'] == ''
    assert row['byAccount']['GSI|GSCO'] == {'code': 'E1', 'problem': ''}
    assert row['byAccount']['GSBE|GSCO'] == {'code': '7L', 'problem': ''}
    assert len(row['byAccount']) == len(mandateCodes.entities()) * len(mandateCodes.custodians())
    # the rest of the row is filled all the same
    assert row['funding'] == held['mandateSize']
    # chosen, it is the code
    assert _mandateRow(held, entity='GSI', custodian='GSCO')['code'] == 'E1'
    # and the request records the code for the entity it was made at; the
    # separate accounts' own codes are the Catalogue's, not under test here
    real = accountRequests.smaDetails

    def mandateOnly(entry, *a, **k):
        out = real(entry, *a, **k)
        return dict(out, rows=[r for r in out['rows'] if r['kind'] == 'mandate'])
    monkeypatch.setattr(accountRequests, 'smaDetails', mandateOnly)
    made = accountRequests.record('alice', _payload(entry['proposalId'], offeringEntity='GSI'))
    mandate = next(r for r in made['smaDetails'] if r['kind'] == 'mandate')
    assert mandate['code'] == 'E1'


def test_a_code_the_choices_do_not_turn_on_is_filled_at_the_lookup(store):
    entry, _, _ = _deliver(scenarioId='sc_by_entity_elsewhere')
    held = proposalRegister.getProposal(entry['proposalId'])
    others = [t for t in mandateCodes.types() if t != held['variant']]
    _save(_group('Others at GSI', 'E1', types=others, entities=['GSI']), _group('Rest', '7L'))
    row = _mandateRow(held)
    assert row['code'] == '7L' and not row.get('waiting') and 'byAccount' not in row


def test_a_request_at_an_entity_no_group_holds_is_refused_naming_why(store):
    entry, _, _ = _deliver(scenarioId='sc_by_entity_none')
    held = proposalRegister.getProposal(entry['proposalId'])
    others = [t for t in mandateCodes.types() if t != held['variant']]
    _save(_group('At GSI', 'E1', types=[held['variant']], entities=['GSI']), _group('Others', 'O1', types=others))
    row = _mandateRow(held)
    assert row['byAccount']['GSBE|GSI']['problem'].endswith('An admin adds it to a group there.')
    assert 'at the offering entity and custodian chosen' in row['byAccount']['GSBE|GSI']['problem']
    with pytest.raises(ValidationError) as err:
        accountRequests.record('alice', _payload(entry['proposalId'], offeringEntity='GSBE'))
    assert err.value.field == 'smaDetails' and 'No mandate code' in err.value.message


def test_a_custodian_the_proposal_fixes_counts_as_chosen(store, monkeypatch):
    entry, _, _ = _deliver(scenarioId='sc_by_custodian')
    held = dict(proposalRegister.getProposal(entry['proposalId']), variant='PMG ESG')
    fixed = accountRequests.fixedCustody(held)
    assert fixed == 'GSI'
    _save(_group('ESG at GSI', 'C1', types=['PMG ESG'], custodians=['GSI']),
          _group('ESG elsewhere', 'C2', types=['PMG ESG']), _group('Rest', '7L'))
    monkeypatch.setattr(accountRequests.mandateCodes, 'keyOf', lambda *a, **k: next(
        c for c in mandateCodes.cells() if c.startswith('PMG ESG|')))
    row = _mandateRow(held)
    assert row['code'] == 'C1' and not row.get('waiting')


def test_the_form_settles_the_code_as_the_server_does():
    """The page's acSettled reads the answers it was sent as the server
    would: the one code, or the one reason, of every choice still open."""
    import json
    import os
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'generator', 'js', 'core.js')
    source = open(path, encoding='utf-8').read()
    start = source.index('function acSettled(')
    fn = source[start:source.index('\n}\n', start)] + '\n}\n'
    row = {'kind': 'mandate', 'code': '', 'problem': 'no benchmark', 'waiting': True,
           'byAccount': {'GSI|GSCO': {'code': 'E1', 'problem': ''}, 'GSI|GSLU': {'code': 'E1', 'problem': ''},
                         'GSBE|GSCO': {'code': '7L', 'problem': ''}, 'GSBE|GSLU': {'code': '', 'problem': 'none'}}}
    script = fn + '''
var account = { fields: {} }, out = [];
[['', ''], ['GSI', ''], ['GSBE', ''], ['GSBE', 'GSLU'], ['', 'GSCO']].forEach(function (p) {
  account.fields = { offeringEntity: p[0], custodyPlatform: p[1] };
  var r = acSettled(%s);
  out.push([r.code, r.problem, r.waiting]);
});
process.stdout.write(JSON.stringify(out));
''' % json.dumps(row)
    got = json.loads(subprocess.run([node, '-e', script], capture_output=True, text=True, check=True).stdout)
    # a problem of the row's own (its benchmark) stands; the code's own goes first
    assert got == [['', 'no benchmark', True], ['E1', 'no benchmark', False], ['', 'no benchmark', True],
                   ['', 'none', False], ['', 'no benchmark', True]]


# ------------------------------------------------ GSCO no longer on offer ---

def test_gsco_is_no_longer_an_offering_entity(store):
    """D322: GSCO is not an offering entity - not on the form, not a choice a
    request or a mandate code group may make - though it is still a custody
    platform."""
    assert 'GSCO' not in accountRequests.OFFERING_ENTITIES and 'GSCO' not in mandateCodes.entities()
    assert 'GSCO' in accountRequests.CUSTODY_PLATFORMS
    with pytest.raises(ValidationError) as exc:
        accountRequests.validate(_payload('PMG-0000000000AA', offeringEntity='GSCO'))
    assert exc.value.field == 'offeringEntity'
    with pytest.raises(ValidationError, match="'GSCO' is not one of the offering entities on offer"):
        _save(_group('At GSCO', 'C1', entities=['GSCO']), _group('Rest', '7L'))


def test_groups_saved_naming_gsco_are_read_without_it(store):
    """A group or line saved naming GSCO before D322: GSCO is left out of it;
    one that named only GSCO held no account a request can open now, so it
    goes; the history keeps them as they were."""
    cell = mandateCodes.cells()[0]
    variant = cell.split('|')[0]
    mandateCodes._put({'groups': [
        _group('Only GSCO', 'C1', types=[variant], entities=['GSCO']),
        _group('GSCO or GSBE', 'C2', types=[variant], entities=['GSCO', 'GSBE']),
        dict(_group('Lines', 'C3', types=[variant]), lines=[{'entities': ['GSCO'], 'custodians': ['GSI']},
                                                            {'entities': ['GSI'], 'custodians': ['GSLU']},
                                                            {'entities': ['GSBZ'], 'custodians': ['GSBZ']}]),
        _group('Rest', '7L')]}, 'updated', '', 'alice', None)
    groups = mandateCodes.current()['groups']
    assert [g['name'] for g in groups] == ['GSCO or GSBE', 'Lines', 'Rest']
    assert groups[0]['entities'] == ['GSBE']
    assert groups[1]['lines'] == [{'entities': ['GSI'], 'custodians': ['GSLU']}, {'entities': ['GSBZ'], 'custodians': ['GSBZ']}]
    assert mandateCodes.codeForProposal(cell, entity='GSBE', custodian='GSI') == ('C2', None)
    assert mandateCodes.codeForProposal(cell, entity='GSI', custodian='GSI') == ('7L', None)
    assert all('GSCO' not in row[-2] for row in mandateCodes.exportRows()[1:])
    assert any('GSCO' in c for c in mandateCodes.history()[0]['changes'])
    # saved again from the console, the groups as read are kept
    mandateCodes.save({'groups': groups}, user='alice', base=mandateCodes.current()['revision'])
    assert [g['name'] for g in mandateCodes.current()['groups']] == ['GSCO or GSBE', 'Lines', 'Rest']
