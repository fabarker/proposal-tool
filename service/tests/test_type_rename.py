"""The implementation type PMG Multi-Asset Portfolio is PMG Standard (D235).

The name is stored - by the sleeves and their history, the settings beside
them and the proposal register - so each file is renamed once when it is
opened, and what may still say the old name, a sleeve file or a scenario
saved before, is read as the new."""

import json
import shutil
import sqlite3

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import PMGPTRegisterMeta
from cyrus_pmg.pmgService.scenario import dbSession, renames, rules, scenarioStore, sleeveRepo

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
    sleeveRepo.connection().close()
    raw = sqlite3.connect(str(fresh))
    held = raw.execute('SELECT count(*) FROM sleeves WHERE variant = ?', (NEW,)).fetchone()[0]
    assert held
    for table in ('sleeves', 'sleeveHistory'):
        raw.execute('UPDATE {} SET variant = replace(variant, ?, ?)'.format(table), (NEW, OLD))
    raw.execute("INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedAt) "
                "VALUES ('probeKind', ?, ?, 1, 'now')", (OLD, json.dumps({'into': OLD})))
    raw.execute("DELETE FROM meta WHERE key = 'typesRenamed'")
    raw.commit()
    raw.close()
    old = tmp_path / 'before.db'
    shutil.copy(str(fresh), str(old))
    # opened by the service: renamed, wherever it was
    conn = sleeveRepo.connection()
    try:
        assert conn.execute('SELECT count(*) FROM sleeves WHERE variant = ?', (NEW,)).fetchone()[0] == held
        assert not conn.execute('SELECT count(*) FROM sleeves WHERE instr(variant, ?)', (OLD,)).fetchone()[0]
        assert not conn.execute('SELECT count(*) FROM sleeveHistory WHERE instr(variant, ?)', (OLD,)).fetchone()[0]
        body = conn.execute("SELECT body FROM policies WHERE kind = 'probeKind' AND scope = ?", (NEW,)).fetchone()
        assert json.loads(body[0]) == {'into': NEW}
    finally:
        conn.close()
    assert {e['variant'] for e in sleeveRepo.listAll()} >= {NEW}
    assert sleeveRepo.listSleeves(sleeveRepo.categories()[0], NEW) is not None
    # once: a value written with the old name after the rename is a new fact, left alone
    conn = sleeveRepo.connection()
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('probe', ?)", (OLD,))
    conn.commit()
    conn.close()
    conn = sleeveRepo.connection()
    assert conn.execute("SELECT value FROM meta WHERE key = 'probe'").fetchone()[0] == OLD
    conn.close()
    # the copy taken before, opened directly by the renamer, says how many it changed
    raw = sqlite3.connect(str(old))
    assert renames.renameStored(raw) >= held + 1
    assert renames.renameStored(raw) == 0
    raw.close()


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
