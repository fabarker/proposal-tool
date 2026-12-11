"""Mandate code groups of lines (D320).

A group may hold one of several lines: its own choices hold for every line,
and each line chooses more of its own, so the group holds what its own
choices and any one of its lines hold - GBP or USD at offering entity GSBZ
with custodian GSBZ, or at GSBE with custodian GSLU, is one group of two
lines. The order rules as before, a group taken whole.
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


def _group(name, code, lines=None, **chosen):
    g = dict({'name': name, 'code': code}, **{d: chosen.get(d, []) for d in mandateCodes.GROUP_DIMENSIONS},
             **{d: chosen[d] for d in mandateCodes.EXTRA if d in chosen})
    if lines is not None:
        g['lines'] = lines
    return g


def _save(*groups):
    mandateCodes.save({'groups': list(groups)}, user='alice', base=mandateCodes.current()['revision'])


def _upload(tmp_path, rows, name='codes.csv'):
    path = tmp_path / name
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows(rows)
    return base64.b64encode(path.read_bytes()).decode('ascii')


PAIRS = [{'entities': ['GSBZ'], 'custodians': ['GSBZ']}, {'entities': ['GSBE'], 'custodians': ['GSLU']}]


def _cell(currency):
    return next(c for c in mandateCodes.cells() if c.startswith(ESG + '|') and c.split('|')[3] == currency)


# ------------------------------------------------------------ the codes ---

def test_a_group_of_lines_holds_each_pair_and_no_other(store):
    _save(_group('ESG pairs', '3A7P', types=[ESG], currencies=['GBP', 'USD'], lines=PAIRS), _group('Rest', '7L'))
    gbp, usd, eur = _cell('GBP'), _cell('USD'), _cell('EUR')
    for cell in (gbp, usd):
        assert mandateCodes.codeForProposal(cell, entity='GSBZ', custodian='GSBZ') == ('3A7P', None)
        assert mandateCodes.codeForProposal(cell, entity='GSBE', custodian='GSLU') == ('3A7P', None)
        # the pairs crossed are not held: one line must hold both
        assert mandateCodes.codeForProposal(cell, entity='GSBZ', custodian='GSLU') == ('7L', None)
        assert mandateCodes.codeForProposal(cell, entity='GSBE', custodian='GSBZ') == ('7L', None)
        # not chosen yet: it waits
        assert mandateCodes.codeForProposal(cell) == (None, 'account')
        assert mandateCodes.codeForProposal(cell, entity='GSI') == ('7L', None)
    assert mandateCodes.codeForProposal(eur, entity='GSBZ', custodian='GSBZ') == ('7L', None)
    # the table keys the accounts by entity and custodian, and counts them
    table = mandateCodes.current()
    assert table['byAccount'][gbp]['|GSBZ|GSBZ'] == '3A7P' and table['byAccount'][gbp]['|GSBZ|GSLU'] == '7L'
    assert table['given'][0]['gives'] > 0 and mandateCodes.gaps(table) == {'noCode': [], 'noAccountCode': []}


def test_lines_may_choose_the_portfolio_too(store):
    _save(_group('Two ways', 'X1', types=[MA], lines=[{'risks': ['Moderate'], 'currencies': ['EUR']},
                                                       {'risks': ['Conservative'], 'currencies': ['GBP']}]),
          _group('Rest', '7L'))
    codes = mandateCodes.current()['codes']
    for cell, code in codes.items():
        variant, _, risk, currency, _ = cell.split('|')
        held = variant == MA and (risk, currency) in (('Moderate', 'EUR'), ('Conservative', 'GBP'))
        assert code == ('X1' if held else '7L'), cell
    assert not mandateCodes.current()['byAccount']


def test_a_line_naming_a_sleeve_or_none_gives_the_group_its_code(store):
    """A group is taken whole: where a line names the portfolio's sleeve, or
    names none, it gives the code - nothing falls through between its own
    lines."""
    named = next(f for f in mandateCodes.families() if ESG in f['types'])
    other = next((f for f in mandateCodes.families() if ESG in f['types'] and f['id'] != named['id']), None)
    _save(_group('Sleeve or GSI', 'S1', types=[ESG], lines=[{'sleeves': [named['id']]}, {'entities': ['GSI']}]),
          _group('Rest', '7L'))
    cell = _cell('GBP')
    assert mandateCodes.codeForProposal(cell, named['id'], entity='GSBE', custodian='GSI') == ('S1', None)
    assert mandateCodes.codeForProposal(cell, None, entity='GSI', custodian='GSI') == ('S1', None)
    # another sleeve, at another entity: the group named sleeves and not this
    # one, so it does not fall through to the group of All (D318)
    if other is not None:
        assert mandateCodes.codeForProposal(cell, other['id'], entity='GSBE', custodian='GSI') == (None, 'sleeve')


# ------------------------------------------------------- the stored form ---

def test_a_choice_alike_on_every_line_is_the_groups_and_one_line_is_no_lines(store):
    made = mandateCodes.normalise({'groups': [
        _group('Same custodian', 'C1', types=[ESG], lines=[{'entities': ['GSBZ'], 'custodians': ['GSBZ']},
                                                            {'entities': ['GSBE'], 'custodians': ['GSBZ']},
                                                            {'entities': ['GSBZ'], 'custodians': ['GSBZ']}]),
        _group('One line', 'C2', types=[MA], lines=[{'currencies': ['GBP']}]),
        _group('Rest', '7L')]})['groups']
    assert made[0]['custodians'] == ['GSBZ'] and made[0]['lines'] == [{'entities': ['GSBZ']}, {'entities': ['GSBE']}]
    assert made[1]['currencies'] == ['GBP'] and 'lines' not in made[1]
    # a line left with nothing of its own holds all the group holds
    made = mandateCodes.normalise({'groups': [
        _group('Wide', 'W1', types=[ESG], lines=[{'currencies': ['GBP']}, {'currencies': ['GBP'], 'entities': ['GSI']}]),
        _group('Rest', '7L')]})['groups']
    assert made[0]['currencies'] == ['GBP'] and 'lines' not in made[0] and 'entities' not in made[0]


def test_a_line_choosing_nothing_or_what_the_group_chose_is_refused(store):
    with pytest.raises(ValidationError, match='line 2 chooses nothing'):
        mandateCodes.normalise({'groups': [_group('Pairs', 'P1', lines=[{'entities': ['GSI']}, {}]),
                                           _group('Rest', '7L')]})
    with pytest.raises(ValidationError, match='currencies is chosen for the whole group already'):
        mandateCodes.normalise({'groups': [
            _group('Pairs', 'P1', currencies=['GBP'], lines=[{'currencies': ['USD']}, {'entities': ['GSI']}]),
            _group('Rest', '7L')]})
    with pytest.raises(ValidationError, match='is not one of the offering entities'):
        mandateCodes.normalise({'groups': [_group('Pairs', 'P1', lines=[{'entities': ['Nowhere']}, {}]),
                                           _group('Rest', '7L')]})


def test_the_history_tells_a_change_of_lines(store):
    _save(_group('ESG pairs', '3A7P', types=[ESG], currencies=['GBP', 'USD'], lines=PAIRS), _group('Rest', '7L'))
    _save(_group('ESG pairs', '3A7P', types=[ESG], currencies=['GBP', 'USD'],
                 lines=PAIRS + [{'entities': ['GSCO'], 'custodians': ['GSCO']}]), _group('Rest', '7L'))
    changes = mandateCodes.history()[0]['changes']
    assert ('ESG pairs: either [offering entity GSBZ · custodian GSBZ] or [offering entity GSBE · custodian GSLU] → '
            'either [offering entity GSBZ · custodian GSBZ] or [offering entity GSBE · custodian GSLU] or '
            '[offering entity GSCO · custodian GSCO]') in changes
    added = mandateCodes.history()[1]['changes'][0]
    assert added.startswith('Group ESG pairs added: 3A7P · PMG ESG · All allocations') and 'either [' in added
    # restored, the lines come back
    mandateCodes.revert(1, user='alice', base=mandateCodes.current()['revision'])
    assert mandateCodes.current()['groups'][0]['lines'] == PAIRS


# ------------------------------------------------------------- the file ---

def test_a_group_of_lines_is_a_row_a_line_and_reads_back_the_same(store, tmp_path):
    _save(_group('ESG pairs', '3A7P', types=[ESG], currencies=['GBP', 'USD'], lines=PAIRS), _group('Rest', '7L'))
    rows = mandateCodes.exportRows()
    assert [r[:2] for r in rows[1:]] == [['ESG pairs', '3A7P'], ['ESG pairs', '3A7P'], ['Rest', '7L']]
    assert [r[-2:] for r in rows[1:3]] == [['GSBZ', 'GSBZ'], ['GSBE', 'GSLU']]
    assert rows[1][5] == rows[2][5] and set(rows[1][5].split(', ')) == {'GBP', 'USD'}
    preview = mandateCodes.preview('codes.csv', _upload(tmp_path, rows))
    assert preview['problems'] == [] and preview['groups'] == 2 and preview['changed'] == 0
    with pytest.raises(ValidationError, match='already in force'):
        mandateCodes.importFile('codes.csv', _upload(tmp_path, rows), user='alice',
                                base=mandateCodes.current()['revision'])


def test_rows_of_one_group_with_two_codes_or_a_row_of_nothing_are_problems(store, tmp_path):
    head = list(mandateCodes.COLUMNS)
    row = lambda name, code, entity, custodian: [name, code, ESG, 'All', 'All', 'All', 'All', 'All', entity, custodian]
    rest = ['Rest', '7L'] + ['All'] * 8
    problems = mandateCodes.preview('codes.csv', _upload(tmp_path, [
        head, row('Pairs', 'P1', 'GSBZ', 'GSBZ'), row('Pairs', 'P2', 'GSBE', 'GSLU'), rest]))['problems']
    assert 'Rows 2 and 3 are both the group Pairs, with codes P1 and P2: a group gives one code.' in problems
    problems = mandateCodes.preview('codes.csv', _upload(tmp_path, [
        head, row('Pairs', 'P1', 'GSBZ', 'GSBZ'), ['Pairs', 'P1'] + ['All'] * 8, rest]))['problems']
    assert problems == ['Rows 2, 3: Pairs, line 2 chooses nothing: choose what it holds, or take it off.']
    # a row holding all the group's other rows do: the group is that row
    read = mandateCodes.readFile('codes.csv', _upload(tmp_path, [
        head, row('Pairs', 'P1', 'GSBZ', 'GSBZ'), row('Pairs', 'P1', 'All', 'All'), rest]))
    assert read['problems'] == [] and read['table']['groups'][0] == _group('Pairs', 'P1', types=[ESG])
    # rows apart in the file are one group, where its first row stands
    read = mandateCodes.readFile('codes.csv', _upload(tmp_path, [
        head, row('Pairs', 'P1', 'GSBZ', 'GSBZ'), rest, row('Pairs', 'P1', 'GSBE', 'GSLU')]))
    assert read['problems'] == [] and [g['name'] for g in read['table']['groups']] == ['Pairs', 'Rest']
    assert read['table']['groups'][0]['lines'] == PAIRS


# ----------------------------------------------------- the account form ---

def test_the_account_form_waits_for_the_pair_and_then_fills_the_code(store):
    _save(_group('ESG pairs', '3A7P', types=[ESG], currencies=['GBP', 'USD'], lines=PAIRS), _group('Rest', '7L'))
    entry = {'variant': ESG, 'sleeves': []}
    waiting = accountRequests.mandateCode(entry, _cell('GBP'))
    assert waiting['waiting'] and waiting['byAccount']['GSBZ|GSBZ']['code'] == '3A7P'
    assert waiting['byAccount']['GSBE|GSLU']['code'] == '3A7P' and waiting['byAccount']['GSBE|GSBZ']['code'] == '7L'
    assert accountRequests.mandateCode(entry, _cell('GBP'), 'GSBZ', 'GSBZ') == {'code': '3A7P', 'problem': ''}


# ---------------------------------------------------------- the console ---

def test_the_console_finds_an_accounts_code_by_index_as_the_server_does(store):
    """D321: the change count at review looks each account up in an index of
    the portfolio's accounts, not by searching them; it finds the code the
    server's ``_codeAt`` does, accounts keyed by part or by blank alike."""
    import json
    import os
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'generator', 'js', 'repository.js')
    with open(path, encoding='utf-8') as fh:
        source = fh.read()

    def fn(name):
        start = source.index('function ' + name + '(')
        return source[start:source.index('\n}\n', start)] + '\n}\n'
    named = next(f for f in mandateCodes.families() if ESG in f['types'])
    was = [_group('ESG pairs', '3A7P', types=[ESG], lines=PAIRS), _group('Rest', '7L')]
    now = [_group('ESG sleeve or GSI', 'S1', types=[ESG], lines=[{'sleeves': [named['id']]}, {'entities': ['GSI']}]),
           _group('Rest', '7L')]
    a = mandateCodes._accountCodesOf(was, mandateCodes.resolveAccounts(was))
    b = mandateCodes._accountCodesOf(now, mandateCodes.resolveAccounts(now))
    cases = [(c, list(u)) for c in sorted(set(a) | set(b))[:40] for u in mandateCodes._unitsAcross(a.get(c), b.get(c))]
    script = (fn('aocUnitParts') + fn('aocUnitIndex') + fn('aocCodeAtUnit')
              + 'var a = %s, b = %s, cases = %s;\n' % (json.dumps(a), json.dumps(b), json.dumps(cases))
              + 'process.stdout.write(JSON.stringify(cases.map(function (x) { return ['
                'aocCodeAtUnit(aocUnitIndex(a[x[0]]), "plain", x[1]), aocCodeAtUnit(aocUnitIndex(b[x[0]]), "plain", x[1])]; })));')
    got = json.loads(subprocess.run([node], input=script, capture_output=True, text=True, check=True).stdout)
    assert cases and len(got) == len(cases)
    for (cell, unit), pair in zip(cases, got):
        want = [mandateCodes._codeAt(side.get(cell), 'plain', tuple(unit)) or '' for side in (a, b)]
        assert pair == want, (cell, unit)
