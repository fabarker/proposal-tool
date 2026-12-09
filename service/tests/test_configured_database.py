"""The tool on a database of someone else's (D308).

Three settings hand the tool's stores to another database: where its
sessions come from, whether names are quoted, and the schema. With them set
the tool makes nothing and fills nothing - the tables and their rows are
that database's owner's - and asks only that the versions recorded are the
ones this code expects. The quoting is fixed as the table classes are
declared, so all of it is asked of a process of its own: an owner's database
(ownerDatabase.py) with the tables made from the classes and the rows of a
library and a register copied in, then the main paths run on it.
"""

import json
import os
import subprocess
import sys

import pytest

from cyrus_pmg.dataModel.sqlAlchemyModel import ptModelBase
from cyrus_pmg.pmgService.scenario import dbSession, proposalRegister, sleeveRepo

HERE = os.path.dirname(os.path.abspath(__file__))

_OWNER = r'''
import json, os, sqlite3, sys
library, register = sys.argv[1], sys.argv[2]
from sqlalchemy import text
import ownerDatabase
from cyrus_pmg.dataModel.sqlAlchemyModel import ptModelBase, ptModels
from cyrus_pmg.pmgService.scenario import (dbSession, exportLock, feeCard, products, proposalRegister,
                                           sleeveRepo)
out = {'quoted': ptModelBase._QUOTE_ID, 'schema': ptModelBase.SCHEMA,
       'table': ptModels.PMGPTSleeve.__table__.fullname,
       'foreignKey': str(list(ptModels.PMGPTSleeveProduct.__table__.foreign_keys)[0].target_fullname)}


def refused(work):
    try:
        work()
    except dbSession.StoreNotReady as exc:
        return str(exc)
    return ''


# before the owner has made anything: the tool says what is missing, and makes nothing
out['noTables'] = refused(sleeveRepo.describe)

# the owner makes the tables, from the classes
engine = ownerDatabase.engine()
for base in (ptModelBase.LibraryBase, ptModelBase.RegisterBase):
    base.metadata.create_all(engine)
out['noVersion'] = refused(sleeveRepo.describe)

# and loads the data: every row of the tool's two SQLite files
with engine.begin() as conn:
    for base, source in ((ptModelBase.LibraryBase, library), (ptModelBase.RegisterBase, register)):
        raw = sqlite3.connect(source)
        raw.row_factory = sqlite3.Row
        for table in base.metadata.sorted_tables:
            rows = [dict(r) for r in raw.execute('SELECT * FROM "{}"'.format(table.name))]
            if rows:
                conn.execute(table.insert(), rows)
        raw.close()

# a database behind the code is refused, by name and number
session = ownerDatabase.SessionFactory().getSession()
meta = ptModels.PMGPTRegisterMeta
held = session.query(meta).filter_by(key='schemaVersion').one()
kept, held.value = held.value, '16'
session.commit()
out['behind'] = refused(proposalRegister.describe)
held.value = kept
session.commit()
session.close()

# the main paths
out['products'] = len(products.all())
out['sleeves'] = len(sleeveRepo.listAll())
out['card'] = feeCard.current()['revision']
stamp = dbSession.changeStamp()
entry = sleeveRepo.listAll()[0]
saved = sleeveRepo.updateSleeve(entry['id'], entry['name'], [
    {'productId': p['productId'], 'weight': p['weight']} for p in entry['products']],
    note='saved on the owner\'s database', user='alice', base=entry['revisions'])
out['sleeveSaved'] = [saved['revisions'], entry['revisions'], saved['note']]
after = dbSession.changeStamp()
out['stampMoved'] = bool(stamp) and bool(after) and after != stamp
locked = exportLock.describe()['locked']
out['settingSaved'] = exportLock.setLocked(not locked, user='alice')['locked'] == (not locked)
from test_proposal_register import _deliver
delivered, _, _ = _deliver()
listed = proposalRegister.listProposals()
out['proposal'] = [delivered['proposalId'] in [e['proposalId'] for e in listed['entries']], listed['total'],
                   len(proposalRegister.workbook(delivered['proposalId'])['bytes']) > 1000]
with engine.connect() as conn:
    out['tables'] = sorted(r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")))
out['factoriesMade'] = ownerDatabase.SessionFactory.made
out['ownFiles'] = [os.path.exists(os.environ['SCENARIO_SLEEVES_DB']), os.path.exists(os.environ['SCENARIO_REGISTER_DB'])]
print('RESULT ' + json.dumps(out))
'''


def test_the_main_paths_run_on_a_database_of_someone_elses(tmp_path, monkeypatch):
    # a library and a register as the tool keeps them, for the owner to load from
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    try:
        sleeves = len(sleeveRepo.listAll())
        proposalRegister.describe()
    finally:
        monkeypatch.undo()
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.join(HERE, '..'), HERE]),
                       OWNER_DB=str(tmp_path / 'owner.db'),
                       SCENARIO_DB_SESSION='ownerDatabase:SessionFactory',
                       SCENARIO_DB_QUOTE='ownerDatabase:quoted',
                       SCENARIO_DB_SCHEMA='ownerDatabase:SCHEMA',
                       # where the tool's own files would be, were it to make any
                       SCENARIO_SLEEVES_DB=str(tmp_path / 'never' / 'sleeves.db'),
                       SCENARIO_REGISTER_DB=str(tmp_path / 'never' / 'proposals.db'),
                       SCENARIO_STORE_DIR=str(tmp_path / 'store'))
    done = subprocess.run([sys.executable, '-c', _OWNER, str(tmp_path / 'sleeves.db'), str(tmp_path / 'proposals.db')],
                          cwd=os.path.join(HERE, '..'), capture_output=True, text=True, env=environment)
    assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(next(line for line in done.stdout.splitlines() if line.startswith('RESULT '))[7:])

    # names as that database writes them: lower-case, unquoted, in its schema
    assert out['quoted'] is False and out['schema'] == 'main'
    assert out['table'] == 'main.pmgptsleeve' and out['foreignKey'] == 'main.pmgptsleeve.id'
    assert len(out['tables']) == 14 and all(name == name.lower() and name.startswith('pmgpt') for name in out['tables'])
    # nothing is made or filled there by the tool, and it says what it needs
    assert 'pmgptrepositorymeta could not be read' in out['noTables'] and 'owner' in out['noTables']
    assert 'records no schemaVersion' in out['noVersion'] and str(sleeveRepo.SCHEMA_VERSION) in out['noVersion']
    assert 'records version 16 of the register; this code expects {}'.format(
        proposalRegister.SCHEMA_VERSION) in out['behind']
    assert out['ownFiles'] == [False, False], 'and no file of its own either'
    # the main paths: a catalogue read, a sleeve save, a settings save, a proposal written and listed
    assert out['products'] > 50 and out['sleeves'] == sleeves and out['card'] == 1
    assert out['sleeveSaved'][0] == out['sleeveSaved'][1] + 1 and out['sleeveSaved'][2].startswith('saved on')
    assert out['stampMoved'] and out['settingSaved']
    assert out['proposal'] == [True, 1, True]
    assert out['factoriesMade'] == 2, 'the factory named is made once; the other is the test\'s own'


def test_the_handoff_settings_name_a_module_and_a_name(monkeypatch):
    assert ptModelBase.fromSetting('SCENARIO_DB_NOT_SET') is None
    assert ptModelBase.fromSetting('SCENARIO_DB_NOT_SET', 'unset') == 'unset'
    monkeypatch.setenv('SCENARIO_DB_PROBE', 'os.path:sep')
    assert ptModelBase.fromSetting('SCENARIO_DB_PROBE') == os.sep, 'a value is taken as it is'
    monkeypatch.setenv('SCENARIO_DB_PROBE', 'os:getcwd')
    assert ptModelBase.fromSetting('SCENARIO_DB_PROBE') == os.getcwd(), 'a function is called for it'
    monkeypatch.setenv('SCENARIO_DB_PROBE', 'os:path.sep')
    assert ptModelBase.fromSetting('SCENARIO_DB_PROBE') == os.sep, 'a name may be an attribute\'s'
    monkeypatch.setenv('SCENARIO_DB_PROBE', 'os.path.sep')
    with pytest.raises(ValueError, match='package.module:name'):
        ptModelBase.fromSetting('SCENARIO_DB_PROBE')
    # unset, the tool keeps its own files: names quoted, no schema, its own factory
    assert ptModelBase._QUOTE_ID is True and ptModelBase.SCHEMA is None and dbSession.configured() is None
    assert isinstance(dbSession._factory('library'), dbSession.SqliteSessionFactory)
