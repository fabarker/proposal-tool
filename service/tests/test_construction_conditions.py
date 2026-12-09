"""D264: the conditions.

A condition is defined for one product: the question a PWA is
asked, the answers on offer, and for each answer the one of the product's mandate codes (a
fund's share classes, by ISIN) a proposal then holds - a map the PWA never
sees. It is asked when the product goes into a proposal, once a product; the
answer is recorded as the signed-in user and may be changed; the download
refuses while a product the proposal holds waits for one, and the register
keeps each answer. A save of the product that would take a mandate an answer
stands for away is refused, and one that only renames it carries the
condition with it. The admin keeps them on the Conditions screen: Active or
Disabled, removed into the history, every save a revision.
"""

import base64
import csv
import json
import os
import shutil
import subprocess

import pytest

from cyrus_pmg.pmgService import dashboardRouter
from cyrus_pmg.pmgService.scenario import (accountRequests, constructionConditions, notices, products,
                                           proposalRegister, scenarioStore, sleeveRepo)
from cyrus_pmg.pmgService.scenario.types import MandateInput, PortfolioKey, ValidationError

MA = 'PMG Standard'
USD_MOD_FULL = PortfolioKey('USD', 'Moderate', 'Full', False)
BONDS = 'Investment Grade Fixed Income'
SMA = 'gsam-core-municipal-sma'          # held by the bond sleeve a scenario here attaches
HERE = os.path.dirname(os.path.abspath(__file__))
JS = os.path.join(HERE, '..', '..', 'generator', 'js')
WORDS = 'Who is this proposal for?'


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    products.reload()
    constructionConditions._forget()
    sleeveRepo.describe()
    yield tmp_path
    products.reload()
    constructionConditions._forget()


def _caller(kerberos='alice'):
    from cyrus_pmg.pmgService.core import accessControl
    return accessControl.UserData(kerberos, accessControl._rolesFor(kerberos))


def _mandates(*listings, pid=SMA):
    """Give *pid* these mandates, each its first's values but those given."""
    entry = products.entry(pid)
    fields = {k: entry[k] for k in products.PRODUCT_FIELDS}
    fields['category'] = entry['category']
    main = {k: entry['listings'][0][k] for k in products.LISTING_FIELDS}
    fields['listings'] = [dict(main, **l) for l in listings]
    return products.update(pid, fields, user='alice', base=entry['revision'])


#: code B run in dollars and in sterling, for everyone; code A in dollars, priced apart
B_USD = {'code': 'B', 'issueCurrency': 'USD', 'exposureCurrency': 'USD'}
B_GBP = {'code': 'B', 'issueCurrency': 'GBP', 'exposureCurrency': 'GBP'}
A_USD = {'code': 'A', 'issueCurrency': 'USD', 'exposureCurrency': 'USD', 'feeGroup': 'Passive'}


def _question(**over):
    q = {'productId': SMA, 'active': True, 'words': WORDS, 'help': 'Partners and employees have their own terms.',
         'answers': [{'label': 'A partner', 'target': 'A'}, {'label': 'An employee', 'target': 'A'},
                     {'label': 'Any other client', 'target': 'B'}]}
    q.update(over)
    return q


def _asked(**over):
    """The SMA in its three mandates, with its question in force."""
    _mandates(B_USD, B_GBP, A_USD)
    return constructionConditions.save({'conditions': [_question(**over)]}, 'first', user='alice', base=0)


def _scenario():
    from test_scenario_backend import BASIS, PORT, _sleeveMap
    state = scenarioStore.createScenario(
        MandateInput(topAccountSize=1e9, mandateSize=1e9, primaryPwa='A. Castellanos — Madrid'),
        BASIS, createdBy='alice')
    result = PORT.resolve_portfolio(BASIS, USD_MOD_FULL)
    scenarioStore.updateScenario(state['id'], variant=MA)
    scenarioStore.recordColumn(state['id'], USD_MOD_FULL, 'base')
    chosen = _sleeveMap(result['categories'], MA)
    assert chosen[BONDS] == 'SMA Only', 'the bond sleeve that holds the SMA'
    scenarioStore.updateScenario(state['id'], sleeves=chosen)
    return state['id']


def _quiet():
    """No notice stands in a download's way."""
    notices.save({'notices': [dict(n, active=False) for n in notices.current()['notices']]}, '',
                 user='alice', base=0)


def _answer(scenarioId, answer, user='alice', product=SMA):
    return dashboardRouter.updateScenario(scenarioId, {'conditionAnswer': {'product': product, 'answer': answer}},
                                          caller=_caller(user))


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


# --------------------------------------------------------------- the list ---

def test_a_question_is_a_product_its_words_its_answers_and_what_each_stands_for(store):
    assert constructionConditions.current() == {'conditions': [], 'nextId': 1, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}
    assert constructionConditions.served() == [] and constructionConditions.history() == []
    saved = _asked()
    q = saved['conditions'][0]
    assert saved['revision'] == 1 and saved['updatedBy'] == 'alice'
    assert (q['id'], q['productId'], q['active'], q['words']) == ('c1', SMA, True, WORDS)
    assert [(a['id'], a['label'], a['target']) for a in q['answers']] == [
        ('a1', 'A partner', 'A'), ('a2', 'An employee', 'A'), ('a3', 'Any other client', 'B')], \
        'three answers, two standing for the same mandate code'
    # what the product offers an answer: each code once, with the currencies it is run in
    assert constructionConditions.targetsOf(products.get(SMA)) == [{'value': 'B', 'label': 'B · USD, GBP'},
                                                      {'value': 'A', 'label': 'A · USD'}]
    described = constructionConditions.describe()
    mine = next(p for p in described['products'] if p['id'] == SMA)
    assert mine['sma'] and [t['value'] for t in mine['targets']] == ['B', 'A']
    # an answer reworded keeps its id; a new one takes the next; a removed id is never given again
    again = constructionConditions.save({'conditions': [dict(q, answers=[
        dict(q['answers'][0], label='A partner of the firm'), q['answers'][2],
        {'label': 'A charity', 'target': 'b'}])]}, 'reworded', user='bob', base=1)
    now = again['conditions'][0]['answers']
    assert [(a['id'], a['label'], a['target']) for a in now] == [
        ('a1', 'A partner of the firm', 'A'), ('a3', 'Any other client', 'B'), ('a4', 'A charity', 'B')]
    top = constructionConditions.history()[0]
    assert top['actor'] == 'bob' and top['note'] == 'reworded' and top['current']
    assert 'GSAM Core Municipal SMA: answer A partner now reads A partner of the firm' in top['changes']
    assert 'GSAM Core Municipal SMA: answer An employee removed' in top['changes']
    assert 'GSAM Core Municipal SMA: answer A charity added, for B' in top['changes']
    with pytest.raises(ValidationError, match='already in force'):
        constructionConditions.save({'conditions': again['conditions']}, '', user='alice', base=2)
    with pytest.raises(sleeveRepo.StaleError):
        constructionConditions.save({'conditions': []}, '', user='alice', base=1)
    # removed, it stays in the history and comes back with its ids
    gone = constructionConditions.save({'conditions': []}, 'no longer needed', user='alice', base=2)
    assert gone['conditions'] == [] and constructionConditions.history()[0]['changes'] == [
        'Removed the condition for GSAM Core Municipal SMA']
    back = constructionConditions.revert(1, '', user='alice', base=3)
    assert [a['id'] for a in back['conditions'][0]['answers']] == ['a1', 'a2', 'a3']
    assert back['conditions'][0]['id'] == 'c1' and back['conditions'][0]['nextAnswer'] == 5
    assert constructionConditions.history()[0]['action'] == 'reverted'


def test_a_condition_may_set_the_scene_above_its_question(store):
    """(D265) A line or two of context, above the question on the PWA's card."""
    context = 'UK TACs offers   preferential fees for Partners of Goldman Sachs.'
    saved = _asked(context=context)
    assert saved['conditions'][0]['context'] == 'UK TACs offers preferential fees for Partners of Goldman Sachs.'
    assert constructionConditions.served()[0]['context'] == saved['conditions'][0]['context']
    assert constructionConditions.describe()['contextMax'] == 400
    q = saved['conditions'][0]
    again = constructionConditions.save({'conditions': [dict(q, context='')]}, '', user='bob', base=1)
    assert again['conditions'][0]['context'] == ''
    assert constructionConditions.history()[0]['changes'] == ['GSAM Core Municipal SMA: words changed']
    # the card says it under the eyebrow, before the question; the console's preview the same
    core, repo = _js('core.js'), _js('repository.js')
    card = core[core.index('function renderQuestionDialog('):core.index('function commitQuestion(') if 'function commitQuestion(' in core else None]
    eyebrow = card.index('Additional info needed')
    assert eyebrow < card.index("'<p class=\"qst-context\">' + esc(q.context)") < card.index('<h2 id=\"qsTitle\">')
    preview = repo[repo.index('function qstPreviewHtml('):repo.index('function qstEditorHtml(')]
    assert preview.index('Additional info needed') < preview.index('qst-context') < preview.index('<h5>')
    assert 'One detail' not in core + repo + _js('implementation.js')


@pytest.mark.parametrize('over, words', [
    ({'productId': ''}, 'choose the product'),
    ({'productId': 'no-such-product'}, 'no product'),
    ({'words': '  '}, 'give the question'),
    ({'words': 'x' * 201}, '200 characters'),
    ({'context': 'x' * 401}, 'context for GSAM Core Municipal SMA to 400 characters'),
    ({'answers': [{'label': 'Yes', 'target': 'A'}]}, 'at least 2 answers'),
    ({'answers': [{'label': 'Yes', 'target': 'A'}, {'label': 'yes', 'target': 'B'}]}, 'two answers say'),
    ({'answers': [{'label': 'Yes', 'target': 'A'}, {'label': '', 'target': 'B'}]}, 'needs its words'),
    ({'answers': [{'label': 'Yes', 'target': 'A'}, {'label': 'No', 'target': ''}]}, 'which mandate code'),
    ({'answers': [{'label': 'Yes', 'target': 'A'}, {'label': 'No', 'target': 'ZZ'}]}, 'has no mandate code ZZ'),
    ({'answers': [{'id': 'a9', 'label': 'Yes', 'target': 'A'}, {'label': 'No', 'target': 'B'}]}, 'no answer'),
])
def test_a_question_that_is_not_one_is_refused(store, over, words):
    _mandates(B_USD, B_GBP, A_USD)
    with pytest.raises(ValidationError, match=words) as refused:
        constructionConditions.save({'conditions': [_question(**over)]}, '', user='alice', base=0)
    assert refused.value.field == 'conditions'
    assert constructionConditions.current()['revision'] == 0, 'nothing was saved'


def test_a_product_asks_one_question_and_a_fund_asks_by_share_class(store):
    _asked()
    held = constructionConditions.current()['conditions']
    with pytest.raises(ValidationError, match='already has a condition'):
        constructionConditions.save({'conditions': held + [_question(words='Another?')]}, '', user='alice', base=1)
    # a fund's answers stand for its share classes, by ISIN
    fund = next(p['productId'] for p in products.all() if p['vehicle'] == 'ETF')
    main = {'exchange': 'LSE', 'issueCurrency': 'USD', 'exposureCurrency': 'USD', 'classCurrency': 'USD'}
    _mandates(dict(main, isin='IE0000000021', income='Distributing'),
              dict(main, isin='IE0000000039', income='Accumulating'), pid=fund)
    assert [t['value'] for t in constructionConditions.targetsOf(products.get(fund))] == ['IE0000000021', 'IE0000000039']
    saved = constructionConditions.save({'conditions': held + [{
        'productId': fund, 'words': 'Does the client want income paid out?',
        'answers': [{'label': 'Yes', 'target': 'ie0000000021'}, {'label': 'No', 'target': 'IE0000000039'}]}]},
        '', user='alice', base=1)
    assert [a['target'] for a in saved['conditions'][1]['answers']] == ['IE0000000021', 'IE0000000039'], \
        'as the product spells them'
    record = constructionConditions.respond({}, fund, 'a2', 'bob')
    assert products.asHeld(products.get(fund), 'USD', targets=constructionConditions.targets(record))['isin'] == 'IE0000000039'
    with pytest.raises(ValidationError, match='has no share class'):
        constructionConditions.save({'conditions': held + [{'productId': fund, 'words': 'x?', 'answers': [
            {'label': 'Yes', 'target': 'B'}, {'label': 'No', 'target': 'IE0000000039'}]}]}, '', user='alice', base=2)


def test_the_console_routes_save_and_restore_as_the_signed_in_admin(store):
    _mandates(B_USD, B_GBP, A_USD)
    assert dashboardRouter.getConstructionConditions(caller=_caller())['revision'] == 0
    made = dashboardRouter.saveConstructionConditions({'conditions': [_question()], 'note': 'first', 'base': 0}, caller=_caller('bob'))
    assert made['constructionConditions']['revision'] == 1 and made['constructionConditions']['updatedBy'] == 'bob'
    refused = dashboardRouter.saveConstructionConditions({'conditions': [_question(words='')], 'base': 1}, caller=_caller())
    assert refused.status_code == 422 and json.loads(refused.body)['field'] == 'conditions'
    stale = dashboardRouter.saveConstructionConditions({'conditions': [], 'base': 0}, caller=_caller())
    assert stale.status_code == 409
    dashboardRouter.saveConstructionConditions({'conditions': [], 'base': 1}, caller=_caller())
    history = dashboardRouter.getConstructionConditionsHistory(caller=_caller())['history']
    assert [h['revision'] for h in history] == [2, 1]
    back = dashboardRouter.revertConstructionConditions({'revision': 1, 'base': 2}, caller=_caller())
    assert back['constructionConditions']['revision'] == 3 and len(back['constructionConditions']['conditions']) == 1
    # the repository's data carries the list, and the schema only what a PWA is asked
    assert dashboardRouter.getRepository(caller=_caller())['constructionConditions']['revision'] == 3
    asked = constructionConditions.served()
    assert asked == [{'id': 'c1', 'productId': SMA, 'words': WORDS,
                      'help': 'Partners and employees have their own terms.', 'context': '', 'revision': 3,
                      'answers': [{'id': 'a1', 'label': 'A partner'}, {'id': 'a2', 'label': 'An employee'},
                                  {'id': 'a3', 'label': 'Any other client'}]}]
    assert 'target' not in json.dumps(asked), 'what an answer stands for never leaves the service'


# ------------------------------------------------- the mandate a proposal holds ---

def test_the_answer_decides_the_mandate_and_the_base_currency_its_row(store):
    """The answer names a code; among that code's rows the usual rule
    chooses - the one in the base currency, else the first - and a code not
    run in the base currency is held all the same. Unanswered, the product
    is held as it always was."""
    _asked()
    product = products.get(SMA)
    partner = constructionConditions.targets(constructionConditions.respond({}, SMA, 'a1', 'bob'))
    employee = constructionConditions.targets(constructionConditions.respond({}, SMA, 'a2', 'bob'))
    other = constructionConditions.targets(constructionConditions.respond({}, SMA, 'a3', 'bob'))
    assert partner == employee == {SMA: 'A'} and other == {SMA: 'B'}

    def held(ccy, targets=None):
        got = products.asHeld(product, ccy, 'Hedged', BONDS, targets=targets)
        return got['code'], got['issueCurrency'], got['feeGroup'], [l['code'] for l in got['listings']]
    for ccy in ('USD', 'GBP', 'EUR'):
        assert held(ccy, partner) == ('A', 'USD', 'Passive', ['A']), 'the answer has said which mandate'
    assert held('USD', other) == ('B', 'USD', 'Core Active', ['B', 'B'])
    assert held('GBP', other) == ('B', 'GBP', 'Core Active', ['B', 'B']), 'the base currency picks the row'
    assert held('EUR', other) == ('B', 'USD', 'Core Active', ['B', 'B']), 'none in EUR: its first'
    assert held('GBP') == ('B', 'GBP', 'Core Active', ['B', 'B', 'A']), 'unanswered: as before'
    # as served to a page: what it asks and what was answered, never the map; fewer listings, never more
    record = constructionConditions.respond({}, SMA, 'a1', 'bob')
    served = constructionConditions.decorate(products.asHeld(product, 'GBP', 'Hedged', BONDS, targets=partner), record)
    assert served['question']['words'] == WORDS and [a['label'] for a in served['question']['answers']] == [
        'A partner', 'An employee', 'Any other client']
    assert served['answer']['id'] == 'a1' and served['answer']['label'] == 'A partner' and served['answer']['by'] == 'bob'
    assert 'target' not in json.dumps(served['question']) and 'target' not in served['answer']
    waiting = constructionConditions.decorate(products.asHeld(product, 'GBP', 'Hedged', BONDS), {})
    assert waiting['question']['id'] == 'c1' and waiting['answer'] is None
    plain = next(p for p in products.all() if p['productId'] != SMA)
    assert 'question' not in constructionConditions.decorate(products.asHeld(plain), record)
    # the page holds as the service does, among the listings it is served
    source = _js('implementation.js')
    start = source.index('var HELD_FIELDS = ')
    page = source[start:source.index('\nfunction implItem(', start)]
    got = _node(page + "\nvar BASE = 'GBP', App = { basis: function () { return { currency: BASE }; } };\n"
                + 'var answered = ' + json.dumps(served) + ', waiting = ' + json.dumps(waiting) + ', cat = ' + json.dumps(BONDS) + ';\n'
                + 'process.stdout.write(JSON.stringify([heldProduct(answered, cat).code, heldProduct(answered, cat).feeGroup, '
                + 'heldProduct(waiting, cat).code, heldProduct(waiting, cat).issueCurrency]));')
    assert got == ['A', 'Passive', 'B', 'GBP']


def test_an_answer_no_longer_good_is_no_answer(store):
    _asked()
    record = constructionConditions.respond({}, SMA, 'a2', 'bob')
    assert constructionConditions.answered(SMA, record)['target'] == 'A'
    held = constructionConditions.current()['conditions'][0]
    # the answer removed from the question: the proposal is asked again
    constructionConditions.save({'conditions': [dict(held, answers=[held['answers'][0], held['answers'][2]])]}, '',
                   user='alice', base=1)
    assert constructionConditions.answered(SMA, record) is None and constructionConditions.targets(record) == {}
    # the question disabled: nothing is asked, and nothing narrowed
    now = constructionConditions.current()['conditions'][0]
    constructionConditions.save({'conditions': [dict(now, active=False)]}, '', user='alice', base=2)
    assert constructionConditions.served() == [] and constructionConditions.forProduct(SMA) is None
    assert 'question' not in constructionConditions.decorate(products.asHeld(products.get(SMA)), record)
    with pytest.raises(ValidationError, match='has no condition'):
        constructionConditions.respond({}, SMA, 'a1', 'bob')


# ------------------------------------------- the product and its question ---

def test_a_mandate_an_answer_stands_for_cannot_be_taken_away_and_a_rename_carries(store, tmp_path):
    _asked()
    with pytest.raises(ValidationError) as refused:
        _mandates(B_USD, B_GBP)
    assert refused.value.field == 'listings'
    assert 'The mandate code A is what the answer A partner stands for' in refused.value.message
    assert WORDS in refused.value.message and 'Conditions screen' in refused.value.message
    assert len(products.entry(SMA)['listings']) == 3, 'nothing was saved'
    # renamed, the question follows in the same write, as a revision of its own
    _mandates(B_USD, B_GBP, dict(A_USD, code='A2'))
    now = constructionConditions.current()
    assert now['revision'] == 2 and [a['target'] for a in now['conditions'][0]['answers']] == ['A2', 'A2', 'B']
    top = constructionConditions.history()[0]
    assert top['note'] == 'Mandate code of GSAM Core Municipal SMA: A renamed A2' and top['actor'] == 'alice'
    assert constructionConditions.answered(SMA, constructionConditions.respond({}, SMA, 'a1', 'bob'))['target'] == 'A2'
    # a code run in two currencies loses one row: it is still there
    _mandates(B_USD, dict(A_USD, code='A2'))
    assert constructionConditions.current()['revision'] == 2
    # a mandate no answer stands for is allowed
    _mandates(B_USD, dict(A_USD, code='A2'), {'code': 'C', 'issueCurrency': 'EUR', 'exposureCurrency': 'EUR'})
    assert [t['value'] for t in constructionConditions.targetsOf(products.get(SMA))] == ['B', 'A2', 'C']
    # a file that would take one away is refused whole, at its preview
    rows = products.exportRows()
    code = rows[0].index('MandateCode')
    kept = [r for r in rows if not (r[0] == SMA and r[code] == 'A2')]
    path = tmp_path / 'products.csv'
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows(kept)
    with open(path, 'rb') as fh:
        upload = base64.b64encode(fh.read()).decode('ascii')
    with pytest.raises(products.BadCatalogue, match='is what the answer A partner stands for'):
        products.importPreview(str(path), upload)
    # and one that renames it carries the question
    renamed = [[('A3' if (r[0] == SMA and c == code and v == 'A2') else v) for c, v in enumerate(r)] for r in rows]
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        csv.writer(fh).writerows(renamed)
    with open(path, 'rb') as fh:
        upload = base64.b64encode(fh.read()).decode('ascii')
    preview = products.importPreview(str(path), upload)
    products.importFile(str(path), upload, user='bob', base=preview['revision'])
    assert [a['target'] for a in constructionConditions.current()['conditions'][0]['answers']] == ['A3', 'A3', 'B']


# ------------------------------------------------------------ the proposal ---

def test_an_answer_is_recorded_on_the_proposal_as_the_signed_in_user_and_may_be_changed(store):
    _asked()
    scenarioId = _scenario()
    assert dashboardRouter.getScenario(scenarioId)['answers'] is None
    said = _answer(scenarioId, 'a1', user='bob')
    mine = said['answers'][SMA]
    assert (mine['condition'], mine['answer'], mine['label'], mine['words'], mine['by']) == (
        'c1', 'a1', 'A partner', WORDS, 'bob')
    assert mine['at'] and mine['revision'] == 1
    changed = _answer(scenarioId, 'a3', user='alice')['answers'][SMA]
    assert (changed['answer'], changed['label'], changed['by']) == ('a3', 'Any other client', 'alice')
    for bad in ({'product': SMA, 'answer': 'a9'}, {'product': 'gs-access-treasury-0-1-etf', 'answer': 'a1'}, 'a1'):
        refused = dashboardRouter.updateScenario(scenarioId, {'conditionAnswer': bad}, caller=_caller())
        assert refused.status_code == 422 and json.loads(refused.body)['field'] == 'condition'
    assert scenarioStore.getScenario(scenarioId)['answers'][SMA]['answer'] == 'a3', 'a refusal changes nothing'
    # the library is read for the proposal: the product at its answered mandate
    def served(scenario=None, currency='USD'):
        body = dashboardRouter.listSleeves(BONDS, MA, currency, 'Hedged', None, None, scenario)
        sleeve = next(s for s in body['sleeves'] if s['name'] == 'SMA Only')
        return next(p for p in sleeve['products'] if p['productId'] == SMA)
    mine = served(scenarioId, 'GBP')
    assert (mine['code'], mine['issueCurrency'], [l['code'] for l in mine['listings']]) == ('B', 'GBP', ['B', 'B'])
    assert mine['answer']['label'] == 'Any other client' and mine['question']['words'] == WORDS
    _answer(scenarioId, 'a2')
    mine = served(scenarioId, 'GBP')
    assert (mine['code'], mine['feeGroup'], [l['code'] for l in mine['listings']]) == ('A', 'Passive', ['A'])
    nobody = served(None, 'GBP')
    assert nobody['answer'] is None and nobody['code'] == 'B' and len(nobody['listings']) == 3
    assert served('sc_nosuchscenario', 'GBP')['answer'] is None
    # a custom sleeve's products, and a custom portfolio's, the same way
    built = dashboardRouter.listCategoryProducts(BONDS, MA, 'USD', scenarioId, caller=_caller())
    assert next(p for p in built['products'] if p['productId'] == SMA)['answer']['label'] == 'An employee'
    whole = dashboardRouter.getCustomPortfolioCatalogue(MA, 'USD', 'Hedged', scenarioId, caller=_caller())
    assert next(p for p in whole['products'] if p['productId'] == SMA)['listings'][0]['code'] == 'A'


def test_the_download_waits_for_every_answer_and_the_register_keeps_them(store):
    _asked()
    _quiet()
    scenarioId = _scenario()
    refused = dashboardRouter.exportScenario(scenarioId, caller=_caller())
    said = json.loads(refused.body)
    assert refused.status_code == 422 and said['field'] == 'condition'
    assert said['error'] == 'Additional info is needed before downloading: GSAM Core Municipal SMA ({}).'.format(WORDS)
    _answer(scenarioId, 'a2', user='bob')
    done = dashboardRouter.exportScenario(scenarioId, caller=_caller())
    assert done.status_code == 200, done.body
    kept = proposalRegister.getProposal(done.headers['X-Proposal-Id'])
    assert [(q['productId'], q['name'], q['condition'], q['words'], q['answer'], q['label'], q['by'])
            for q in kept['constructionConditions']] == [(SMA, 'GSAM Core Municipal SMA', 'c1', WORDS, 'a2', 'An employee', 'bob')]
    assert kept['constructionConditions'][0]['at']
    # the line it delivered holds the mandate the answer stands for
    line = next(i for g in kept['implemented'] for i in g['items'] if i['productId'] == SMA)
    assert line['code'] == 'A' and line['issueCurrency'] == 'USD'
    rows = [dict(zip(proposalRegister.EXPORT_COLUMNS, r)) for r in proposalRegister.exportRows()]
    assert rows[0]['ConstructionConditions'].startswith('GSAM Core Municipal SMA - {} An employee (bob '.format(WORDS))
    assert proposalRegister.describe()['schemaVersion'] == 16
    # the account opening form is told, and its SMA row is the answered mandate's
    summary = accountRequests.proposalSummary(kept)
    assert [(q['name'], q['words'], q['label'], q['by']) for q in summary['constructionConditions']] == [
        ('GSAM Core Municipal SMA', WORDS, 'An employee', 'bob')]
    row = next(r for r in summary['smaDetails']['rows'] if r.get('name') == 'GSAM Core Municipal SMA')
    assert row['code'] == 'A'
    # another answer, another delivery: the other mandate, and the first record is unmoved
    _answer(scenarioId, 'a3')
    again = dashboardRouter.exportScenario(scenarioId, caller=_caller())
    second = proposalRegister.getProposal(again.headers['X-Proposal-Id'])
    assert next(i for g in second['implemented'] for i in g['items'] if i['productId'] == SMA)['code'] == 'B'
    assert proposalRegister.getProposal(done.headers['X-Proposal-Id'])['constructionConditions'][0]['label'] == 'An employee'


def test_a_proposal_that_holds_no_such_product_is_asked_nothing(store):
    _asked()
    _quiet()
    from test_scenario_backend import BASIS, PORT, _sleeveMap
    state = scenarioStore.createScenario(
        MandateInput(topAccountSize=1e9, mandateSize=1e9, primaryPwa='A. Castellanos — Madrid'),
        BASIS, createdBy='alice')
    result = PORT.resolve_portfolio(BASIS, USD_MOD_FULL)
    scenarioStore.updateScenario(state['id'], variant=MA)
    scenarioStore.recordColumn(state['id'], USD_MOD_FULL, 'base')
    chosen = dict(_sleeveMap(result['categories'], MA), **{BONDS: 'ETFs Only'})
    scenarioStore.updateScenario(state['id'], sleeves=chosen)
    done = dashboardRouter.exportScenario(state['id'], caller=_caller())
    assert done.status_code == 200, done.body
    kept = proposalRegister.getProposal(done.headers['X-Proposal-Id'])
    assert kept['constructionConditions'] is None
    assert accountRequests.proposalSummary(kept)['constructionConditions'] == []


# ---------------------------------------------------------------- the page ---

def test_the_page_asks_once_a_product_and_knows_an_answer_from_none():
    source = _js('core.js')
    start = source.index('function answerRecord(')
    region = source[start:source.index('/* true when a card stands in the way: *proceed* runs once every question')]
    question = {'id': 'c1', 'words': WORDS, 'help': '', 'answers': [{'id': 'a1', 'label': 'A partner'},
                                                                   {'id': 'a3', 'label': 'Any other client'}]}
    got = _node('var state = { answers: {} };\n' + region + '''
var q = %s;
var sma = { productId: 'x-sma', name: 'X SMA', question: q }, plain = { productId: 'y-etf', name: 'Y ETF' };
var out = { asks: [!!productQuestion(sma), !!productQuestion(plain), !!productQuestion({ productId: 'z', question: { id: 'q9', answers: [] } })] };
out.open = questionsOpen([sma, plain, sma]).map(function (p) { return p.productId; });
out.none = productAnswer(sma);
state.answers = { 'x-sma': { condition: 'c1', answer: 'a3', by: 'bob', at: '2026-12-02T14:05:00' } };
out.given = productAnswer(sma);
out.closed = questionsOpen([sma, plain]).length;
state.answers = { 'x-sma': { condition: 'c0', answer: 'a3' } };
out.otherQuestion = productAnswer(sma);
state.answers = { 'x-sma': { condition: 'c1', answer: 'a2' } };
out.answerGone = productAnswer(sma);
process.stdout.write(JSON.stringify(out));
''' % json.dumps(question))
    assert got['asks'] == [True, False, False]
    assert got['open'] == ['x-sma'], 'once a product, and only one that asks'
    assert got['none'] is None
    assert got['given'] == {'id': 'a3', 'label': 'Any other client', 'by': 'bob', 'at': '2026-12-02T14:05:00'}
    assert got['closed'] == 0
    assert got['otherQuestion'] is None and got['answerGone'] is None, 'an answer to what is no longer asked is none'


def test_the_page_asks_on_attach_shows_the_answer_and_holds_the_download():
    core, impl, custom = _js('core.js'), _js('implementation.js'), _js('customPortfolio.js')
    with open(os.path.join(HERE, '..', '..', 'generator', 'build_styles.py'), encoding='utf-8') as fh:
        skeleton = fh.read()
    assert '<div id="questionDialog" hidden></div>' in skeleton
    assert "'custodyDialog', 'noticeDialog', 'questionDialog'];" in core
    # a library sleeve, a custom sleeve and a custom portfolio's products all pass the same gate
    assert 'if (attachGate(category, name, picked ? picked.products : [], function () { attachSleeve(category, name); })) return;' in core
    assert 'var gated = attachGate(category, customSleeveName(definition), customProductsOf(category, definition),' in core
    assert custom.count("App.attachGateFor(items, 'Custom portfolio',") == 2 and 'App.noticeGateFor(' not in custom
    # the answer goes to the service as the proposal's own write, and every library is read again
    commit = core[core.index('async function commitQuestion('):core.index('function declineQuestion(')]
    assert "body: JSON.stringify({ conditionAnswer: { product: card.product.productId, answer: card.chosen } })" in commit
    assert 'state.sleeveLib = {}; state.customLib = {};' in commit
    assert core.count('+ entityQuery() + scenarioQuery())') == 3, 'each library is read for this proposal'
    # no answer nobody gave: the card needs a choice, and Cancel attaches nothing
    assert "card.err = 'Choose an answer.';" in commit
    decline = core[core.index('function declineQuestion('):core.index('/* the rail\'s lines for them on the implementation step: each product')]
    assert 'if (card.cancel) card.cancel();' in decline and 'card.proceed()' not in decline
    # the account opening form says them with the proposal's other terms, and the register's record too
    form = core[core.index('function accountProposalMarkup('):core.index('function accountFieldsMarkup(')]
    assert "(q.label || 'Not answered') + (q.by ? ' · answered by ' + q.by : '')" in form
    assert "'<p class=\"repo-prov reg-mkt\"><b>Condition</b> '" in _js('repository.js')
    # the rail's lines, the line's mark, and the download
    assert 'html += App.questionsNoteHtml(askingProducts());' in impl
    assert "'>Change</button></div>'" in core and "'>Answer</button></div>'" in core
    assert 'needs an answer</span>' in impl and '<span class="bdg b-bind sm"' in impl
    gate = impl[impl.index('function exportGate('):impl.index('  var tone, headline, html;')]
    assert 'else if (unansweredLines(groups).length) {' in gate
    assert gate.index('unansweredLines(groups)') < gate.index('pmShort.length'), 'before the hard blocks'


# ------------------------------------------------------------- the console ---

def test_the_console_keeps_the_construction_conditions_on_a_screen_of_their_own():
    source = _js('repository.js')
    assert "{ view: 'fees', label: 'Fees' }, { view: 'conditions', label: 'Conditions' }] }," in source, 'under Products'
    assert "if (view === 'conditions') return '#conditions';" in source
    assert source.count("'notices', 'conditions', 'minimums'") == 2
    assert 'data-qstnew>+ New condition</button>' in source and 'Condition <small>' in source
    assert '/scenario/repository/construction-conditions' in source and '/scenario/repository/questions' not in source
    assert "body = questionsViewHtml();" in source and 'if (qstClick(ds)) return;' in source
    assert 'if (qstChange(ds, e.target)) return;' in source and 'if (qstInput(eds, el)) return;' in source
    for attr in ('qstgo', 'qstnew', 'qstedit', 'qsttoggle', 'qstback', 'qstsave', 'qstremove', 'qstunask',
                 'qstremoveyes', 'qstrestore', 'qstadd', 'qstrm', 'qstmv'):
        assert '[data-{}]'.format(attr) in source, attr
    # the form: the product, the words, the answers and what each holds
    editor = source[source.index('function qstEditorHtml('):source.index('/* ---- a product\'s card: its condition')]
    for needle in ('data-qstf="productId"', 'data-qstf="context"', 'data-qstf="words"', 'data-qstf="help"', '|label"', '|target"',
                   'hidden from the PWA', 'data-qstadd', 'As the PWA sees it'):
        assert needle in editor, needle
    # the product's card says what it asks, and the sleeve's look at it lists every answer
    assert '    + prdHeldHtml(p)\n    + prdQuestionHtml(p)\n' in source
    assert "held.push({ answer: a.label, ccy: r.ccy, policy: r.policy, listing: r.listing });" in source
    start = source.index('var qst = {')
    helpers = source[start:source.index('/* ---- rendering: the tiles ---- */', start)]
    data = {'revision': 1, 'conditions': [{'id': 'c1', 'productId': 'x', 'active': True, 'words': WORDS, 'help': '',
                                          'nextAnswer': 3, 'answers': [{'id': 'a1', 'label': 'A partner', 'target': 'A'},
                                                                       {'id': 'a2', 'label': 'Other', 'target': 'B'}]}],
            'products': [{'id': 'x', 'name': 'X SMA', 'vehicle': 'SMA', 'sma': True,
                          'targets': [{'value': 'B', 'label': 'B · USD'}, {'value': 'A', 'label': 'A · USD'},
                                      {'value': 'C', 'label': 'C · EUR'}]},
                         {'id': 'f', 'name': 'F Fund', 'vehicle': 'ETF', 'sma': False, 'targets': []}]}
    problem = source[source.index('function qstProblem('):source.index('async function qstSave(')]
    got = _node('var repo = { data: { constructionConditions: %s } }, sv = {};\nfunction esc(s) { return String(s); }\n' % json.dumps(data)
                + helpers + problem + '''
var q = qstStored('c1'), out = {};
out.left = qstUnmappedWords(q);
out.what = [qstWhat('x'), qstWhat('f')];
out.draft = qstDraftOf(q);
out.forX = qstFor('x').id; out.forF = qstFor('f');
var d = qstDraftOf(q);
out.ok = qstProblem(d);
d.answers[1].target = ''; out.noTarget = qstProblem(d);
d.answers[1].label = 'a partner'; out.twice = qstProblem(d);
d.words = ' '; out.noWords = qstProblem(d);
out.blank = qstProblem(qstBlank());
process.stdout.write(JSON.stringify(out));
''')
    assert got['left'] == 'C is the answer to nothing, so no proposal holds it while the condition is in force.'
    assert got['what'] == ['mandate code', 'share class']
    assert got['draft'] == {'id': 'c1', 'productId': 'x', 'active': True, 'context': '', 'words': WORDS, 'help': '',
                            'answers': [{'id': 'a1', 'label': 'A partner', 'target': 'A'},
                                        {'id': 'a2', 'label': 'Other', 'target': 'B'}]}, 'what the admin may change, no more'
    assert got['forX'] == 'c1' and got['forF'] is None
    assert got['ok'] == '' and got['noTarget'] == 'Say which mandate code the answer Other holds.'
    assert got['twice'] == 'Two answers say a partner.' and got['noWords'] == 'Give the question, as the PWA reads it.'
    assert got['blank'] == 'Choose the product the condition is for.'
