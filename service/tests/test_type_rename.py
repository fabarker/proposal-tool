"""The implementation type PMG Multi-Asset Portfolio is PMG Standard (D235).

The name is stored - by the sleeves and their history, the settings beside
them and the proposal register - so each file is renamed once when it is
opened, and what may still say the old name, a sleeve file or a scenario
saved before, is read as the new."""

import json
import shutil

import storeTools
from cyrus_pmg.dataModel.sqlAlchemyModel.ptModelBase import LibraryBase
from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import (PMGPTPolicy, PMGPTRegisterMeta, PMGPTRepositoryMeta,
                                                          PMGPTSleeve, PMGPTSleeveHistory)
from cyrus_pmg.pmgService.scenario import dbSession, policyStore, renames, rules, scenarioStore, sleeveRepo

OLD, NEW = 'PMG Multi-Asset Portfolio', 'PMG Standard'


def test_the_type_is_named_pmg_standard_everywhere_it_is_offered():
    assert renames.RENAMED == {OLD: NEW}
    assert sleeveRepo.VARIANTS[0] == NEW and OLD not in sleeveRepo.VARIANTS
    assert NEW in rules.VARIANT_ALLOCATIONS and OLD not in rules.VARIANT_ALLOCATIONS
    assert sleeveRepo.parseTypes('{}|PMG ESG'.format(OLD)) == [NEW, 'PMG ESG'], 'a file may say the old name'
    assert sleeveRepo.typesText(OLD) == NEW
    assert sleeveRepo.currentVariant(OLD) == NEW and sleeveRepo.currentVariant('PMG ESG') == 'PMG ESG'


def test_a_store_kept_under_the_old_name_is_renamed_once_when_opened(tmp_path, monkeypatch):
    # a library as Poros keeps it before the update: the old name stored
    fresh = tmp_path / 'sleeves.db'
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(fresh))
    with dbSession.transaction('library') as session:
        held = session.query(PMGPTSleeve).filter_by(variant=NEW).count()
        assert held
        for model in (PMGPTSleeve, PMGPTSleeveHistory):
            for row in session.query(model).all():
                row.variant = row.variant.replace(NEW, OLD)
        session.add(PMGPTPolicy(kind='probeKind', scope=OLD, body=json.dumps({'into': OLD}), revision=1,
                                updatedAt='now'))
        session.query(PMGPTRepositoryMeta).filter_by(key='typesRenamed').delete()
    old = tmp_path / 'before.db'
    shutil.copy(str(fresh), str(old))
    # opened by the service at its next start: renamed, wherever it was
    storeTools.restart()
    with dbSession.transaction('library', write=False) as session:
        assert session.query(PMGPTSleeve).filter_by(variant=NEW).count() == held
        assert not session.query(PMGPTSleeve).filter(PMGPTSleeve.variant.contains(OLD)).count()
        assert not session.query(PMGPTSleeveHistory).filter(PMGPTSleeveHistory.variant.contains(OLD)).count()
        assert json.loads(policyStore.row(session, 'probeKind', NEW)['body']) == {'into': NEW}
    assert {e['variant'] for e in sleeveRepo.listAll()} >= {NEW}
    assert sleeveRepo.listSleeves(sleeveRepo.categories()[0], NEW) is not None
    # once: a value written with the old name after the rename is a new fact, left alone
    with dbSession.transaction('library') as session:
        dbSession.setMeta(session, PMGPTRepositoryMeta, 'probe', OLD)
    storeTools.restart()
    assert storeTools.meta('probe') == OLD
    # the copy taken before, opened directly by the renamer, says how many it changed
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(old))
    session = dbSession._factory('library').getSession()
    try:
        dbSession._claimWrite(session, 'library')
        assert renames.renameStored(session, LibraryBase, PMGPTRepositoryMeta) >= held + 1
        assert renames.renameStored(session, LibraryBase, PMGPTRepositoryMeta) == 0
        session.commit()
    finally:
        session.close()


def test_the_register_is_renamed_and_a_saved_scenario_reads_the_new_name(tmp_path, monkeypatch):
    path = tmp_path / 'proposals.db'
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(path))
    with dbSession.transaction('register') as session:
        dbSession.setMeta(session, PMGPTRegisterMeta, 'probe', '{}|PMG ESG'.format(OLD))
        session.query(PMGPTRegisterMeta).filter_by(key='typesRenamed').delete()
    # as the next start finds it
    dbSession.ensureSchema('register', again=True)
    with dbSession.transaction('register', write=False) as session:
        assert dbSession.metaValue(session, PMGPTRegisterMeta, 'probe') == NEW + '|PMG ESG'
    # a scenario saved under the old name carries on under the new
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'scenarios'))
    (tmp_path / 'scenarios').mkdir()
    (tmp_path / 'scenarios' / 'sc_probe1.json').write_text(json.dumps({'id': 'sc_probe1', 'variant': OLD}))
    assert scenarioStore.getScenario('sc_probe1')['variant'] == NEW
