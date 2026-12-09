"""An implementation type renamed by an admin in the repository (D287).

The rename is its own action, not part of a save of the list: everywhere the
repository stores the type's name takes the new one at once - the sleeves
offered under it, their history and switches, the settings kept for it alone
(overlay rules, funding split), the mandate code groups - and the register's
proposals. The old name is kept with the types, so whatever still says it, a
sleeve file or a saved scenario, is read as the new. A name that merely
contains the type's, a sleeve's 'Funds US Onshore', is left alone."""

import json
import os

import pytest

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import (PMGPTPolicy, PMGPTPolicyHistory, PMGPTProposal,
                                                          PMGPTSleeve, PMGPTSleeveHistory,
                                                          PMGPTSleeveSwitch)
from cyrus_pmg.pmgService.scenario import (dbSession, implementationTypes, mandateCodes, policyStore,
                                           renames, rules, scenarioStore, sleeveRepo)
from cyrus_pmg.pmgService.scenario.types import ValidationError

OLD, NEW = 'US Onshore', 'US Domestic'


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    from cyrus_pmg.pmgService.scenario import products
    products.reload()
    sleeveRepo.listAll()
    yield tmp_path
    products.reload()
    implementationTypes.sync(force=True)


def _client(monkeypatch):
    from fastapi.testclient import TestClient
    from cyrus_pmg.pmgService.isgPMGService import app
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    return TestClient(app), {'X-Kerberos': 'bob'}, {'X-Kerberos': 'alice'}


def _plant():
    """What the repository and the register may hold under the type: a sleeve
    shared with another type, a setting of its own, a mandate code group
    naming it, a proposal delivered under it."""
    with dbSession.transaction('library') as session:
        held = session.query(PMGPTSleeve).filter_by(variant=OLD).first()
        held.variant, held.name = 'PMG ESG|' + OLD, 'Funds ' + OLD
        shared = held.id
        for kind, body in (('overlay', '[]'), ('funding', '[]')):
            session.merge(PMGPTPolicy(kind=kind, scope=OLD, body=body, revision=1, updatedBy='alice',
                                      updatedAt='now'))
            policyStore.record(session, kind, OLD, 1, 'updated', body, '', 'alice', 'now')
        groups = {'groups': [{'name': OLD, 'code': 'U1', 'types': [OLD, 'Irish Onshore'], 'forms': [],
                              'risks': [], 'currencies': [], 'hedgings': []},
                             {'name': 'Everything else', 'code': '7L', 'types': [], 'forms': [], 'risks': [],
                              'currencies': [], 'hedgings': []}]}
        session.merge(PMGPTPolicy(kind='mandateCodes', scope='*', body=json.dumps(groups), revision=1,
                                  updatedBy='alice', updatedAt='now'))
        old = {'codes': {OLD + '|ex-Alts|Moderate|USD|Unhedged': 'U0'}}
        policyStore.record(session, 'mandateCodes', '*', 1, 'updated', json.dumps(old), '', 'alice', 'now')
    with dbSession.transaction('register') as session:
        values = {c.key: '' for c in PMGPTProposal.__table__.columns if not c.nullable}
        values.update(proposalId='PMG-TEST-0001', sequence=1, topAccountSize=1.0, mandateSize=1.0,
                      tacticalTilt=0, volPremium=0, includeFees=0, workbook=b'', workbookBytes=0, variant=OLD)
        session.add(PMGPTProposal(**values))
    implementationTypes.sync(force=True)
    return shared


def test_a_rename_reaches_everywhere_the_name_is_stored(store):
    shared = _plant()
    alone = len(sleeveRepo.listAll(OLD))
    allocations = rules.VARIANT_ALLOCATIONS[OLD]
    before = implementationTypes.describe()
    out = implementationTypes.rename(OLD, NEW, base=before['revision'], user='alice', note='new desk name')
    names = [t['name'] for t in out['types']]
    assert names == ['PMG Standard', 'PMG ESG', NEW, 'Irish Onshore'], 'in its place'
    held = next(t for t in out['types'] if t['name'] == NEW)
    assert held['sleeves'] == alone and held['offered']
    assert OLD not in sleeveRepo.VARIANTS and NEW in sleeveRepo.VARIANTS
    assert rules.VARIANT_ALLOCATIONS[NEW] == allocations and OLD not in rules.VARIANT_ALLOCATIONS
    assert len(sleeveRepo.listAll(NEW)) == alone
    with dbSession.transaction('library', write=False) as session:
        for model in (PMGPTSleeve, PMGPTSleeveHistory, PMGPTSleeveSwitch):
            assert not [v for (v,) in session.query(model.variant) if OLD in str(v).split('|')], model.__name__
        row = session.query(PMGPTSleeve).filter_by(id=shared).one()
        assert (row.variant, row.name) == ('PMG ESG|' + NEW, 'Funds ' + OLD), \
            'the shared sleeve follows; a name that contains the type is left alone'
        for kind in ('overlay', 'funding'):
            assert session.query(PMGPTPolicy).filter_by(kind=kind, scope=NEW).count() == 1
            assert not session.query(PMGPTPolicy).filter_by(scope=OLD).count()
            assert not session.query(PMGPTPolicyHistory).filter_by(scope=OLD).count()
        groups = json.loads(policyStore.row(session, 'mandateCodes', '*')['body'])['groups']
        assert groups[0]['types'] == [NEW, 'Irish Onshore'] and groups[0]['name'] == OLD, \
            "the group holds the new name; the group's own name is the admin's to change"
        first = json.loads(policyStore.revision(session, 'mandateCodes', '*', 1)['body'])
        assert first == {'codes': {NEW + '|ex-Alts|Moderate|USD|Unhedged': 'U0'}}
        last = policyStore.history(session, 'implementationTypes')[-1]
        assert (last['action'], last['note'], last['actor']) == (
            'renamed', '{} renamed {}. new desk name'.format(OLD, NEW), 'alice')
    assert mandateCodes.types() == names and any(c.startswith(NEW + '|') for c in mandateCodes.cells())
    with dbSession.transaction('register', write=False) as session:
        assert session.query(PMGPTProposal.variant).filter(
            PMGPTProposal.proposalId == 'PMG-TEST-0001').scalar() == NEW
    # whatever still says the old name is read as the new
    assert implementationTypes.renamed() == {OLD: NEW}
    assert renames.current(OLD) == NEW and renames.current('PMG ESG') == 'PMG ESG'
    assert sleeveRepo.parseTypes(OLD + '|PMG ESG') == [NEW, 'PMG ESG']
    path = os.path.join(str(store / 'store'), 'sc_0123456789ab.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'id': 'sc_0123456789ab', 'variant': OLD}, fh)
    assert scenarioStore.getScenario('sc_0123456789ab')['variant'] == NEW


def test_a_save_after_a_rename_keeps_it_and_names_follow_the_type(store):
    d = implementationTypes.describe()
    out = implementationTypes.rename(OLD, NEW, base=d['revision'])
    out = implementationTypes.rename(NEW, 'US Core', base=out['revision'])
    assert implementationTypes.renamed() == {OLD: 'US Core', NEW: 'US Core'}, 'every former name reads as the latest'
    assert renames.current(OLD) == 'US Core'
    types = [dict(t, offered=False) if t['name'] == 'Irish Onshore' else t for t in out['types']]
    out = implementationTypes.save(types, base=out['revision'])
    assert implementationTypes.renamed() == {OLD: 'US Core', NEW: 'US Core'}, 'a save keeps the renames'
    # given back its first name, that name is no longer a former one
    out = implementationTypes.rename('US Core', OLD, base=out['revision'])
    assert implementationTypes.renamed() == {NEW: OLD, 'US Core': OLD}
    assert OLD in sleeveRepo.VARIANTS and renames.current(NEW) == OLD
    # a change of case is a rename too
    out = implementationTypes.rename(OLD, 'US onshore', base=out['revision'])
    assert 'US onshore' in sleeveRepo.VARIANTS and renames.current(OLD) == 'US onshore'


def test_what_a_rename_refuses(store):
    d = implementationTypes.describe()
    base = d['revision']
    refused = [
        (OLD, '', 'new name'),
        (OLD, 'x' * 61, '60 characters'),
        (OLD, 'All', 'cannot be called'),
        (OLD, 'A|B', 'cannot be called'),
        (OLD, OLD, 'its name already'),
        (OLD, 'pmg esg', 'There is a type called PMG ESG'),
        ('No Such Type', 'Anything', 'no implementation type called'),
        (OLD, 'PMG Multi-Asset Portfolio', 'was a name of PMG Standard'),
    ]
    for old, new, words in refused:
        with pytest.raises(ValidationError, match=words):
            implementationTypes.rename(old, new, base=base)
    out = implementationTypes.rename(OLD, NEW, base=base)
    with pytest.raises(sleeveRepo.StaleError):
        implementationTypes.rename(NEW, 'Later', base=base)
    with pytest.raises(ValidationError, match='was a name of ' + NEW):
        implementationTypes.rename('Irish Onshore', OLD, base=out['revision'])
    with pytest.raises(ValidationError, match='was a name of ' + NEW):
        implementationTypes.save(out['types'] + [{'name': OLD, 'allocations': ['ex-Alts']}], base=out['revision'])
    with pytest.raises(ValidationError, match='Rename it on its own'):
        implementationTypes.save([dict(t, name='us domestic') if t['name'] == NEW else t for t in out['types']],
                                 base=out['revision'])
    # a removed type's name is still taken
    gone = [dict(t, removed=True, offered=False) if t['name'] == 'Irish Onshore' else t for t in out['types']]
    out = implementationTypes.save(gone, base=out['revision'])
    with pytest.raises(ValidationError, match='Irish Onshore already, removed'):
        implementationTypes.rename(NEW, 'Irish Onshore', base=out['revision'])


def test_the_route_and_the_page(store, monkeypatch):
    client, pwa, admin = _client(monkeypatch)
    url = '/api/v1/scenario/repository/implementation-types/rename'
    got = client.get('/api/v1/scenario/repository/implementation-types', headers=admin).json()
    assert client.post(url, headers=pwa, json={'from': OLD, 'to': NEW}).status_code == 403
    bad = client.post(url, headers=admin, json={'from': OLD, 'to': 'PMG ESG', 'base': got['revision']})
    assert bad.status_code == 422 and 'already' in bad.json()['error']
    r = client.post(url, headers=admin, json={'from': OLD, 'to': NEW, 'base': got['revision'], 'note': 'trial'})
    assert r.status_code == 200 and NEW in [t['name'] for t in r.json()['types']['types']]
    stale = client.post(url, headers=admin, json={'from': NEW, 'to': 'Later', 'base': got['revision']})
    assert stale.status_code == 409
    repo = client.get('/api/v1/scenario/repository', headers=admin).json()
    assert NEW in repo['variants'] and OLD not in repo['variants']
    feed = client.get('/api/v1/scenario/repository/activity?areas=types', headers=admin).json()['entries']
    assert any(e['action'] == 'renamed' for e in feed)
    path = os.path.join(os.path.dirname(__file__), '..', '..', 'generator', 'js', 'repository.js')
    with open(path, encoding='utf-8') as fh:
        page = fh.read()
    for words in ("'/scenario/repository/implementation-types/rename'", 'data-typren="', 'data-typrengo',
                  'id="typRenameIn"', "renamed: 'Renamed'", 'App.renameType(from, to);',
                  '[data-typren],[data-typrengo],[data-typrencancel]'):
        assert words in page
