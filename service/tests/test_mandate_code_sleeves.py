"""Mandate codes by Public Equity sleeve, and a sleeve that keeps its identity
through a replacing import (D318).

A mandate code group may name the Public Equity sleeves it holds. A portfolio
some such group holds takes its code by its sleeve or not at all - a group of
All sleeves reached after one does not give it a code - and a sleeve is named
by what it is, so renaming it changes nothing.
"""

import base64
import csv

import pytest

from cyrus_pmg.pmgService.scenario import accountRequests, mandateCodes, sleeveRepo
from cyrus_pmg.pmgService.scenario.types import ValidationError

ESG = 'PMG ESG'
MA = 'PMG Standard'


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    sleeveRepo.describe()
    yield tmp_path


def _family(name):
    return next(f for f in mandateCodes.families() if f['name'] == name)


def _group(name, code, sleeves=(), **chosen):
    out = dict({'name': name, 'code': code}, **{d: chosen.get(d, []) for d in mandateCodes.GROUP_DIMENSIONS})
    if sleeves:
        out['sleeves'] = [_family(s)['id'] for s in sleeves]
    return out


def _esgCell():
    return next(c for c in mandateCodes.cells() if c.startswith(ESG + '|'))


def _maCell():
    return next(c for c in mandateCodes.cells() if c.startswith(MA + '|'))


def _save(*groups):
    mandateCodes.save({'groups': list(groups)}, user='alice', base=mandateCodes.current()['revision'])


A, B, C = 'ESG Screened ETFs', 'ESG SRI ETFs', 'Active Passive Funds ESG'


def _desk():
    _save(_group('ESG – A', 'G3', [A], types=[ESG]),
          _group('ESG – B', 'G5', [B], types=[ESG]),
          _group('Everything else', '7L'))


# ------------------------------------------------------------ the codes ---

def test_a_group_naming_sleeves_gives_its_code_by_the_sleeve(store):
    _desk()
    cell = _esgCell()
    assert mandateCodes.codeForProposal(cell, _family(A)['id']) == ('G3', None)
    assert mandateCodes.codeForProposal(cell, _family(B)['id']) == ('G5', None)
    # a portfolio no group naming sleeves holds takes its code as before
    assert mandateCodes.codeForProposal(_maCell(), _family(A)['id']) == ('7L', None)
    assert mandateCodes.codeForProposal(_maCell(), None) == ('7L', None)


def test_a_sleeve_no_group_names_has_no_code_rather_than_falling_through(store):
    """The user's option 2: the request waits for a group that names it."""
    _desk()
    cell = _esgCell()
    assert mandateCodes.codeForProposal(cell, _family(C)['id']) == (None, 'sleeve')
    assert mandateCodes.codeForProposal(cell, None) == (None, 'sleeve'), 'a custom sleeve, or none'
    # what the console counts: every ESG portfolio with C is a gap, and so is
    # nothing else
    gaps = mandateCodes.gaps()
    assert gaps['noCode'] == []
    missing = {g['sleeve'] for g in gaps['noAccountCode']}
    assert A not in missing and B not in missing and C in missing
    assert all(g['cell'].startswith(ESG + '|') for g in gaps['noAccountCode'])


def test_a_group_of_all_sleeves_above_the_sleeve_groups_still_takes_everything(store):
    """Order still means what it did: a wide group first wins, and the
    groups naming sleeves below it give nothing, so they are refused."""
    with pytest.raises(ValidationError) as err:
        _save(_group('Everything', '7L'), _group('ESG – A', 'G3', [A], types=[ESG]))
    assert 'taken by a group above it' in err.value.message


def test_a_renamed_sleeve_keeps_its_code(store):
    _desk()
    cell, sleeveId = _esgCell(), _family(A)['id']
    sleeveRepo.renameEditions(sleeveId, 'ESG Screened ETFs (renamed)', user='alice')
    assert mandateCodes.codeForProposal(cell, sleeveId) == ('G3', None)
    group = mandateCodes.current()['groups'][0]
    assert group['sleeves'] == [sleeveId]
    assert 'ESG Screened ETFs (renamed)' in mandateCodes.groupWords(group)


def test_a_sleeve_taken_out_of_the_library_is_refused_on_the_next_save(store):
    _desk()
    sleeveRepo.deleteSleeve(_family(B)['id'], user='alice')
    groups = mandateCodes.current()['groups']
    words = mandateCodes.describe()
    assert any(o.get('removed') and B in o['label'] for o in words['options']['sleeves'])
    with pytest.raises(ValidationError) as err:
        mandateCodes.save({'groups': groups + [_group('Spare', 'X1', types=['US Onshore'])]},
                          user='alice', base=mandateCodes.current()['revision'])
    assert B in err.value.message and 'taken out of the library' in err.value.message


def test_the_changes_and_the_history_name_the_sleeves(store):
    _desk()
    history = mandateCodes.history()[0]
    assert any('Public Equity sleeve ' + A in c for c in history['changes'])


def test_the_file_carries_the_sleeves_by_name_and_loads_back(store, tmp_path):
    _desk()
    rows = mandateCodes.exportRows()
    assert rows[0][-3] == 'PublicEquitySleeve'
    assert [r[-3] for r in rows[1:]] == [A, B, 'All']
    path = tmp_path / 'codes.csv'
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows(rows)
    content = base64.b64encode(path.read_bytes()).decode('ascii')
    again = mandateCodes.preview('codes.csv', content)
    assert again['problems'] == [] and again['changed'] == 0
    rows[1][-3] = 'No Such Sleeve'
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows(rows)
    bad = mandateCodes.preview('codes.csv', base64.b64encode(path.read_bytes()).decode('ascii'))
    assert any('No Such Sleeve' in p for p in bad['problems'])


# ------------------------------------------------- the account request ---

def test_the_account_request_reads_the_sleeve_the_proposal_was_delivered_with(store, monkeypatch):
    from cyrus_pmg.pmgService.scenario import proposalRegister
    from test_proposal_register import _deliver
    cell = _esgCell()
    # whatever portfolio the delivered proposal is, read it as an ESG one
    monkeypatch.setattr(accountRequests.mandateCodes, 'keyOf', lambda *a, **k: cell)
    entry, _, _ = _deliver(scenarioId='sc_by_sleeve')
    held = proposalRegister.getProposal(entry['proposalId'])
    pin = next(p for p in held['sleeves'] if p['category'] == 'Public Equity')
    assert pin['sleeveId'] is not None and pin['sleeve']

    def mandateRow():
        rows = accountRequests.smaDetails(held)['rows']
        return next(r for r in rows if r['kind'] == 'mandate')

    # a group names the sleeve it was delivered with: that group's code
    _save(_group('ESG – delivered', 'G9', [pin['sleeve']], types=[ESG]), _group('Everything else', '7L'))
    assert mandateRow()['code'] == 'G9'
    # no group names it: no code, and the request says why
    other = next(f['name'] for f in mandateCodes.families() if f['name'] != pin['sleeve'] and ESG in f['types'])
    _save(_group('ESG – other', 'G3', [other], types=[ESG]), _group('Everything else', '7L'))
    row = mandateRow()
    assert row['code'] == ''
    assert 'with the Public Equity sleeve ' + pin['sleeve'] in row['problem']
    assert 'no group names this one' in row['problem']


# --------------------------------------------- identity through an import ---

def test_a_replacing_import_keeps_a_sleeve_it_holds_as_the_same_sleeve(store):
    kept = _family(A)
    before = sleeveRepo.getSleeve(kept['id'])
    rows = [(v, 'Public Equity', A, '', p['productId'], p['weight'])
            for v in [sleeveRepo.typesText(sleeveRepo.getSleeve(kept['id'])['variant'])]
            for p in before['products']]
    sleeveRepo.importRows(rows, replace=True, user='importer')
    after = sleeveRepo.getSleeve(kept['id'])
    assert after is not None and not after.get('archived'), 'the same sleeve, still live'
    assert after['revisions'] == before['revisions'], 'nothing changed, so no new version'
    assert len(sleeveRepo.listAll()) == 1, 'every sleeve the file does not hold is retired'
    # changed products in the file: the same sleeve takes them as its next version
    first = before['products'][0]
    changed = [(rows[0][0], 'Public Equity', A, '', first['productId'], 1.0)]
    sleeveRepo.importRows(changed, replace=True, user='importer')
    again = sleeveRepo.getSleeve(kept['id'])
    assert again['revisions'] == before['revisions'] + 1
    assert [p['productId'] for p in again['products']] == [first['productId']]
