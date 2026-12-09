"""The script a database's owner runs to make the tool's tables (D309).

createProposalToolTables makes every table, index and key from the tool's
classes in whatever it is given - an Engine, a Connection or a Session -
records the versions the tool checks on start, and can be run again. The
live-edition rule is a partial index where the database has them, a trigger
on SAP ASE, and on any other database left out with a word saying so. Run
from a shell it takes a URL, or the session factory SCENARIO_DB_SESSION
names; on a database of someone else's the tool then starts on the tables
it made.
"""

import json
import os
import sqlite3
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from cyrus_pmg.dataModel.db import createProposalToolTables as script
from cyrus_pmg.dataModel.sqlAlchemyModel import ptModelBase, ptModels
from cyrus_pmg.pmgService.scenario import proposalRegister, sleeveRepo

from test_orm_models import _made, _shape

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.abspath(script.__file__)


def _versions(path):
    conn = sqlite3.connect(str(path))
    try:
        return [conn.execute('SELECT value FROM "{}" WHERE key = \'schemaVersion\''.format(model.__table__.name))
                .fetchone() for model, _ in script.VERSIONS]
    finally:
        conn.close()


def _quiet(*_):
    pass


def test_the_tables_are_what_the_classes_build_and_a_second_run_changes_nothing(tmp_path):
    path = tmp_path / 'owner.db'
    engine = create_engine('sqlite:///' + str(path))
    said = []
    script.createTables(engine, echo=said.append)
    first = _shape(str(path))
    script.createTables(engine, echo=said.append)
    engine.dispose()
    assert _shape(str(path)) == first
    # both stores' tables in the one database, each as the tool's own file has it
    expected = dict(_shape(_made(ptModelBase.LibraryBase, tmp_path / 'library.db')))
    expected.update(_shape(_made(ptModelBase.RegisterBase, tmp_path / 'register.db')))
    assert first == expected and len(first) == 14
    assert len(said) == 2 and said[0].startswith('The Proposal Tool tables are ready (sqlite)')


def test_the_versions_recorded_are_the_ones_the_tool_checks(tmp_path):
    path = tmp_path / 'owner.db'
    script.createTables(create_engine('sqlite:///' + str(path)), echo=_quiet)
    assert _versions(path) == [(str(sleeveRepo.SCHEMA_VERSION),), (str(proposalRegister.SCHEMA_VERSION),)]


def test_a_version_already_recorded_is_left_as_it_is(tmp_path):
    path = tmp_path / 'owner.db'
    engine = create_engine('sqlite:///' + str(path))
    script.createTables(engine, echo=_quiet)
    with engine.begin() as conn:
        table = ptModels.PMGPTRegisterMeta.__table__
        conn.execute(table.update().where(table.c.key == 'schemaVersion').values(value='16'))
    script.createTables(engine, echo=_quiet)
    assert _versions(path)[1] == ('16',), 'the owner\'s own record is theirs'


def test_a_live_sleeve_name_is_unique_and_a_deleted_one_holds_nothing(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'owner.db'))
    script.createTables(engine, echo=_quiet)
    table = ptModels.PMGPTSleeve.__table__
    row = dict(variant='PMG ESG', category='Public Equity', name='Core', createdAt='t', updatedAt='t')
    with engine.begin() as conn:
        conn.execute(table.insert().values(deletedAt='then', **row))
        conn.execute(table.insert().values(**row))
    with pytest.raises(Exception, match='UNIQUE'):
        with engine.begin() as conn:
            conn.execute(table.insert().values(**row))


@pytest.mark.parametrize('kind', ['engine', 'connection', 'session'])
def test_it_takes_an_engine_a_connection_or_a_session(tmp_path, kind):
    path = tmp_path / 'owner.db'
    engine = create_engine('sqlite:///' + str(path))
    if kind == 'engine':
        script.createTables(engine, echo=_quiet)
    elif kind == 'connection':
        with engine.connect() as conn:
            script.createTables(conn, echo=_quiet)
    else:
        session = sessionmaker(bind=engine)()
        script.createTables(session, echo=_quiet)
        session.close()
    assert len(inspect(engine).get_table_names()) == 14
    assert _versions(path)[0] == (str(sleeveRepo.SCHEMA_VERSION),)


def test_a_connection_in_a_transaction_is_left_for_its_caller_to_commit(tmp_path):
    path = tmp_path / 'owner.db'
    engine = create_engine('sqlite:///' + str(path))
    with engine.connect() as conn:
        held = conn.begin()
        script.createTables(conn, echo=_quiet)
        held.rollback()
    # the versions went with the caller's rollback (SQLite's driver commits the tables as it makes them)
    assert _versions(path) == [None, None]


def test_anything_else_is_refused():
    with pytest.raises(TypeError, match='an Engine, a Connection or a Session'):
        script.createTables('sqlite:///owner.db', echo=_quiet)


def test_a_database_without_partial_indexes_is_told_the_rule_and_given_no_full_index(tmp_path, monkeypatch):
    monkeypatch.setattr(script, 'PARTIAL', ())
    engine = create_engine('sqlite:///' + str(tmp_path / 'owner.db'))
    said = []
    script.createTables(engine, echo=said.append)
    indexes = {i['name'] for i in inspect(engine).get_indexes(ptModels.PMGPTSleeve.__table__.name)}
    assert not any(name.lower().endswith('_liveedition') for name in indexes)
    assert said[0].startswith('Not made: PMGPTSleeve_liveEdition - sqlite has no partial index')
    assert 'unique where deletedAt is empty' in said[0]
    # and the classes keep the index for every database that has them
    assert script._liveEdition() in ptModels.PMGPTSleeve.__table__.indexes


def test_on_ase_the_rule_is_a_trigger_on_the_sleeve_table(tmp_path):
    dialect = create_engine('sqlite://').dialect
    trigger = str(script._aseTrigger(dialect, script._liveEdition()))
    assert trigger.startswith('create trigger "PMGPTSleeve_liveEdition" on "PMGPTSleeve" for insert, update')
    assert 'i."deletedAt" = \'\' and s."deletedAt" = \'\' and s."id" <> i."id"' in trigger
    assert all('s."{0}" = i."{0}"'.format(name) in trigger for name in ('variant', 'category', 'name', 'label'))
    assert 'rollback trigger with raiserror 20001' in trigger


def test_from_a_shell_it_wants_a_url_or_the_session_setting(monkeypatch, capsys):
    monkeypatch.delenv('SCENARIO_DB_SESSION', raising=False)
    assert script.main([]) == 2 and 'SCENARIO_DB_SESSION' in capsys.readouterr().err
    assert script.main(['one', 'two']) == 2


_OWNER = r'''
import json, os, subprocess, sys
from sqlalchemy import text
import ownerDatabase
from cyrus_pmg.pmgService.scenario import dbSession, exportLock, proposalRegister, sleeveRepo
out = {}
def refused(work):
    try:
        work()
    except dbSession.StoreNotReady as exc:
        return str(exc)
    return ''
out['before'] = refused(sleeveRepo.describe)
# the owner runs the script as it is shipped, from a shell, with no URL: the factory the service uses
for _ in range(2):
    done = subprocess.run([sys.executable, sys.argv[1]], capture_output=True, text=True, env=os.environ)
    out.setdefault('runs', []).append([done.returncode, done.stdout.strip(), done.stderr[-2000:]])
with ownerDatabase.engine().connect() as conn:
    out['tables'] = sorted(r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")))
    out['liveEdition'] = conn.execute(text(
        "SELECT sql FROM sqlite_master WHERE name = 'pmgptsleeve_liveedition'")).scalar()
# and the tool starts on them: both stores read, a setting saved
out['library'] = sleeveRepo.describe()['schemaVersion']
out['register'] = proposalRegister.describe()['schemaVersion']
locked = exportLock.describe()['locked']
out['settingSaved'] = exportLock.setLocked(not locked, user='alice')['locked'] == (not locked)
out['ownFiles'] = [os.path.exists(os.environ['SCENARIO_SLEEVES_DB']), os.path.exists(os.environ['SCENARIO_REGISTER_DB'])]
print('RESULT ' + json.dumps(out))
'''


def test_on_a_database_of_someone_elses_the_tool_starts_on_the_tables_it_made(tmp_path):
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.join(HERE, '..'), HERE]),
                       OWNER_DB=str(tmp_path / 'owner.db'),
                       SCENARIO_DB_SESSION='ownerDatabase:SessionFactory',
                       SCENARIO_DB_QUOTE='ownerDatabase:quoted',
                       SCENARIO_DB_SCHEMA='ownerDatabase:SCHEMA',
                       SCENARIO_SLEEVES_DB=str(tmp_path / 'never' / 'sleeves.db'),
                       SCENARIO_REGISTER_DB=str(tmp_path / 'never' / 'proposals.db'),
                       SCENARIO_STORE_DIR=str(tmp_path / 'store'))
    done = subprocess.run([sys.executable, '-c', _OWNER, SCRIPT], cwd=os.path.join(HERE, '..'),
                          capture_output=True, text=True, env=environment)
    assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(next(line for line in done.stdout.splitlines() if line.startswith('RESULT '))[7:])

    assert 'could not be read' in out['before'], 'nothing there until the owner runs the script'
    assert [run[0] for run in out['runs']] == [0, 0], out['runs']
    assert out['runs'][0][1].startswith('The Proposal Tool tables are ready (sqlite): pmgpt')
    # named as that database writes them: lower-case, unquoted
    assert len(out['tables']) == 14 and all(name.startswith('pmgpt') for name in out['tables'])
    assert out['liveEdition'].endswith("WHERE deletedAt = ''")
    assert [out['library'], out['register']] == [sleeveRepo.SCHEMA_VERSION, proposalRegister.SCHEMA_VERSION]
    assert out['settingSaved'] is True
    assert out['ownFiles'] == [False, False]
