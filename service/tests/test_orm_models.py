"""The table classes and the sessions (D303).

The tool's fourteen tables are declared once, as classes, and every module
reaches them on a session from ``dbSession``. What is pinned here is what
the rest of the move stands on: the classes ARE today's tables - a file the
classes make and a file today's own scripts make have the same shape, and
every row of a real file reads the same through a class as it does through
sqlite3 - nothing in them belongs to SQLite alone, an empty string survives
a server that cannot store one, and a change takes the library's write lock
and moves its stamp.
"""

import os
import shutil
import sqlite3
import subprocess
import sys
import threading

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

import olderStores
from cyrus_pmg.dataModel.sqlAlchemyModel import ptModelBase, ptModels
from cyrus_pmg.pmgService.scenario import dbSession, dbUpgrades, proposalRegister, sleeveRepo

LIBRARY = [ptModels.PMGPTSleeve, ptModels.PMGPTSleeveProduct, ptModels.PMGPTSleeveRule,
           ptModels.PMGPTSleeveHistory, ptModels.PMGPTSleeveSwitch, ptModels.PMGPTProduct,
           ptModels.PMGPTProductHistory, ptModels.PMGPTPolicy, ptModels.PMGPTPolicyHistory,
           ptModels.PMGPTRepositoryMeta]
REGISTER = [ptModels.PMGPTProposal, ptModels.PMGPTProposalSleeve, ptModels.PMGPTAccountRequest,
            ptModels.PMGPTRegisterMeta]
SERVICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------ the shape of a SQLite file ---

def _affinity(declared) -> str:
    """The storage class SQLite gives a column declared *declared* (its own
    rules, in its own order)."""
    kind = (declared or '').upper()
    if 'INT' in kind:
        return 'INTEGER'
    if 'CHAR' in kind or 'CLOB' in kind or 'TEXT' in kind:
        return 'TEXT'
    if 'BLOB' in kind or not kind:
        return 'BLOB'
    if 'REAL' in kind or 'FLOA' in kind or 'DOUB' in kind:
        return 'REAL'
    return 'NUMERIC'


def _where(sql) -> str:
    """A partial index's condition, however its names are quoted."""
    if not sql or ' WHERE ' not in sql.upper():
        return ''
    return ''.join(sql[sql.upper().index(' WHERE ') + 7:].replace('"', '').split())


def _shape(path) -> dict:
    """{table: (columns, indexes, foreign keys)} of the file at *path*: each
    column's storage class, whether it may be null, its default and its
    place in the key; each index's columns, order, uniqueness and condition.
    A key column is never null - SQLite alone lets a text key be."""
    conn = sqlite3.connect(path)
    try:
        out = {}
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                     "AND name NOT LIKE 'sqlite_%'").fetchall():
            columns = {name: (_affinity(kind), bool(notnull) or pk > 0, default, pk)
                       for _, name, kind, notnull, default, pk
                       in conn.execute('PRAGMA table_info("{}")'.format(table))}
            indexes = {}
            for _, name, unique, origin, _partial in conn.execute(
                    'PRAGMA index_list("{}")'.format(table)).fetchall():
                keyed = tuple((r[2], bool(r[3])) for r in conn.execute(
                    'PRAGMA index_xinfo("{}")'.format(name)) if r[5])
                sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
                                   (name,)).fetchone()
                # an index SQLite made for a key is known by what it is on
                indexes[name if origin == 'c' else (origin, keyed)] = (
                    bool(unique), keyed, _where(sql[0] if sql else ''))
            foreign = sorted((r[2], r[3], r[4], r[6]) for r in conn.execute(
                'PRAGMA foreign_key_list("{}")'.format(table)))
            out[table] = (columns, indexes, foreign)
        return out
    finally:
        conn.close()


def _made(base, path) -> str:
    engine = create_engine('sqlite:///' + str(path))
    base.metadata.create_all(engine)
    engine.dispose()
    return str(path)


def test_an_older_library_brought_up_to_date_is_what_the_classes_build(tmp_path, monkeypatch):
    """A library whose tables the last scripted version made, opened now:
    the same tables as one the classes make - each column, storage class,
    default, key, index and foreign key - and filled as a new one is."""
    old = tmp_path / 'old.db'
    conn = sqlite3.connect(str(old))
    conn.executescript(dbUpgrades._SLEEVES_TABLE.format(name='sleeves'))
    conn.executescript(dbUpgrades._LIBRARY_SCRIPT)
    conn.execute("INSERT INTO meta VALUES ('schemaVersion', '18')")
    conn.commit()
    conn.close()
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(old))
    try:
        dbSession.ensureSchema('library')
        upgraded = _shape(old)
        classes = _shape(_made(ptModelBase.LibraryBase, tmp_path / 'classes.db'))
        assert sorted(classes) == sorted(upgraded) and len(classes) == 10
        for table in upgraded:
            assert classes[table] == upgraded[table], table
        assert sleeveRepo.describe()['sleeves'] > 50, 'filled, as a new one is'
        # and opened again it is left as it is
        dbSession.ensureSchema('library', again=True)
        assert _shape(old) == upgraded
    finally:
        monkeypatch.undo()
        from cyrus_pmg.pmgService.scenario import implementationTypes
        implementationTypes.sync(force=True)


def test_an_older_register_brought_up_to_date_is_what_the_classes_build(tmp_path, monkeypatch):
    """A register as the last scripted version left it, opened now: the same
    tables as one the classes make - each column, storage class, default,
    key, index and foreign key - at today's version, and every proposal's
    sleeves still in the order they were recorded."""
    old = tmp_path / 'old.db'
    conn = sqlite3.connect(str(old))
    conn.executescript(olderStores.REGISTER_15)
    conn.execute("INSERT INTO meta VALUES ('schemaVersion', '15')")
    # two proposals' sleeves recorded turn about, neither in the key's order
    conn.executemany('INSERT INTO proposalSleeves (proposalId, category, sleeveId, revision, sleeveName) '
                     'VALUES (?, ?, ?, 1, ?)',
                     [('pr_a', 'Public Equity', 1, 'One'), ('pr_b', 'Hedge Funds', 2, 'Two'),
                      ('pr_a', 'Investment Grade Fixed Income', 3, 'Three'), ('pr_b', 'Cash', 4, 'Four'),
                      ('pr_a', 'Hedge Funds', 5, 'Five')])
    conn.commit()
    conn.close()
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(old))
    dbSession.ensureSchema('register')
    upgraded = _shape(old)
    classes = _shape(_made(ptModelBase.RegisterBase, tmp_path / 'classes.db'))
    assert sorted(classes) == sorted(upgraded) and len(classes) == 4
    for table in upgraded:
        assert classes[table] == upgraded[table], table
    assert proposalRegister.describe()['schemaVersion'] == proposalRegister.SCHEMA_VERSION == 18
    with dbSession.transaction('register', write=False) as session:
        assert [p.sleeveName for p in proposalRegister._pins(session, 'pr_a')] == ['One', 'Three', 'Five']
        assert [p.sleeveName for p in proposalRegister._pins(session, 'pr_b')] == ['Two', 'Four']
    # and opened again it is left as it is
    dbSession.ensureSchema('register', again=True)
    assert _shape(old) == upgraded


def test_a_new_register_is_made_by_the_classes_at_todays_version(tmp_path, monkeypatch):
    new = tmp_path / 'new' / 'proposals.db'
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(new))
    assert proposalRegister.listProposals()['total'] == 0
    assert _shape(new) == _shape(_made(ptModelBase.RegisterBase, tmp_path / 'classes.db'))
    held = proposalRegister.describe()
    assert held['schemaVersion'] == proposalRegister.SCHEMA_VERSION and held['proposals'] == 0
    with dbSession.transaction('register', write=False) as session:
        opened = dbSession.metaValue(session, ptModels.PMGPTRegisterMeta, 'openedAt')
    dbSession.ensureSchema('register', again=True)
    with dbSession.transaction('register', write=False) as session:
        assert dbSession.metaValue(session, ptModels.PMGPTRegisterMeta, 'openedAt') == opened, 'said once'


# ------------------------------------------------- nothing is SQLite's alone ---

def _postgres(base) -> str:
    dialect = postgresql.dialect()
    lines = []
    for table in base.metadata.sorted_tables:
        lines.append(str(CreateTable(table).compile(dialect=dialect)))
        lines += [str(CreateIndex(index).compile(dialect=dialect)) for index in sorted(
            table.indexes, key=lambda i: i.name)]
    return '\n'.join(lines)


def test_every_class_compiles_for_postgresql_with_its_names_quoted():
    for base, count in ((ptModelBase.LibraryBase, 10), (ptModelBase.RegisterBase, 4)):
        ddl = _postgres(base)
        assert ddl.count('CREATE TABLE') == count
        assert '"deletedAt"' in ddl or '"exportedAt"' in ddl      # mixed case is kept by quoting
    library = _postgres(ptModelBase.LibraryBase)
    # the one-live-edition rule goes with the tables, as a partial unique index
    assert 'CREATE UNIQUE INDEX "PMGPTSleeve_liveEdition"' in library and 'WHERE "deletedAt" = \'\'' in library


_UNQUOTED = """
import sys
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable
from cyrus_pmg.dataModel.sqlAlchemyModel import ptModelBase
ptModelBase._QUOTE_ID = False            # before the classes are declared
from cyrus_pmg.dataModel.sqlAlchemyModel import ptModels   # noqa: E402,F401
dialect = postgresql.dialect()
reserved = dialect.preparer.reserved_words
for base in (ptModelBase.LibraryBase, ptModelBase.RegisterBase):
    for table in base.metadata.sorted_tables:
        print(CreateTable(table).compile(dialect=dialect))
        for index in table.indexes:
            print(CreateIndex(index).compile(dialect=dialect))
        taken = [c.name for c in table.columns if c.name.lower() in reserved]
        if taken:
            sys.exit('reserved in PostgreSQL: {} {}'.format(table.name, taken))
"""


def test_unquoted_every_name_is_lower_case_and_none_is_a_word_postgresql_reserves():
    """Where identifiers are not quoted - Aurora - a table's name is written
    lower-case and nothing is quoted, so no column may be a reserved word.
    The quoting is fixed as the classes are declared, so this asks a process
    of its own."""
    done = subprocess.run([sys.executable, '-c', _UNQUOTED], cwd=SERVICE, capture_output=True, text=True,
                          env=dict(os.environ, PYTHONPATH=SERVICE))
    assert done.returncode == 0, done.stderr or done.stdout
    ddl = done.stdout
    assert ddl.count('CREATE TABLE') == 14 and '"' not in ddl
    names = [line.split()[2] for line in ddl.splitlines() if line.startswith('CREATE TABLE')]
    assert all(name == name.lower() for name in names), names


def test_no_column_type_belongs_to_one_database():
    """Every column is one of SQLAlchemy's generic types, or a Blank over
    one: what the classes say, any dialect can make."""
    for model in LIBRARY + REGISTER:
        for column in model.__table__.columns:
            kind = column.type
            kind = getattr(kind, 'impl', kind)
            assert type(kind).__module__ == 'sqlalchemy.sql.sqltypes', (model.__name__, column.name)


# ------------------------------------------ a real file reads the same rows ---

def _rawRows(path, table):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute('SELECT * FROM "{}" ORDER BY rowid'.format(table))]
    finally:
        conn.close()


def _classRows(path, model):
    session = dbSession._maker(str(path))()
    try:
        keys = [c.key for c in model.__table__.columns]
        order = [c for c in model.__table__.primary_key.columns]
        return [{k: getattr(row, k) for k in keys} for row in session.query(model).order_by(*order)]
    finally:
        session.close()


def _sameRows(path, models):
    count = 0
    for model in models:
        raw = _rawRows(path, model.__table__.name)
        keys = [c.key for c in model.__table__.primary_key.columns]
        raw.sort(key=lambda r: tuple(r[k] for k in keys))
        assert _classRows(path, model) == raw, model.__name__
        count += len(raw)
    return count


def test_every_row_of_the_library_reads_through_its_class_as_it_is_stored(tmp_path):
    dbSession.ensureSchema('library')
    copy = tmp_path / 'sleeves.db'
    shutil.copyfile(sleeveRepo.dbPath(), copy)
    assert _sameRows(copy, LIBRARY) > 300          # the seeded library, catalogue and settings


def test_every_row_of_the_register_reads_through_its_class_as_it_is_stored(tmp_path):
    dbSession.ensureSchema('register')
    copy = tmp_path / 'proposals.db'
    shutil.copyfile(proposalRegister.dbPath(), copy)
    assert _sameRows(copy, REGISTER) >= 2          # its meta rows, and whatever the session delivered


@pytest.mark.parametrize('name, models, store, setting', [
    ('sleeves.db', LIBRARY, 'library', 'SCENARIO_SLEEVES_DB'),
    ('proposals.db', REGISTER, 'register', 'SCENARIO_REGISTER_DB')])
def test_this_machines_own_files_read_the_same_where_there_are_any(tmp_path, monkeypatch, name, models,
                                                                   store, setting):
    """The developer's own store, copied and brought up to date: real
    history, real proposals with their files. Skipped where there is none."""
    own = os.path.join(SERVICE, 'var', name)
    if not os.path.isfile(own):
        pytest.skip('no {} on this machine'.format(name))
    copy = tmp_path / name
    shutil.copyfile(own, copy)
    monkeypatch.setenv(setting, str(copy))
    try:
        dbSession.ensureSchema(store)
    finally:
        monkeypatch.undo()
    held = {r[0] for r in sqlite3.connect(str(copy)).execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not all(m.__table__.name in held for m in models):
        pytest.skip('{} is from before today\'s tables'.format(name))
    _sameRows(copy, models)


# ------------------------------------------------------ the empty string ---

def _blankColumns():
    return [(model, column) for model in LIBRARY + REGISTER for column in model.__table__.columns
            if isinstance(column.type, ptModelBase._Blank)]


def test_every_string_with_an_empty_default_is_a_blank_type():
    for model in LIBRARY + REGISTER:
        for column in model.__table__.columns:
            default = column.server_default.arg if column.server_default is not None else None
            if default == '':
                assert isinstance(column.type, ptModelBase._Blank), (model.__name__, column.name)
    assert len(_blankColumns()) > 40


def test_a_lone_space_reads_back_as_the_empty_string_from_every_blank_column():
    """A server that cannot store an empty string keeps one space; read
    through the class it is the empty string again, so a sleeve whose
    ``deletedAt`` came back as a space is still live."""
    for model, column in _blankColumns():
        kind = column.type
        assert kind.process_result_value(' ', None) == ''
        assert kind.process_result_value('', None) == ''
        assert kind.process_result_value('  ', None) == '  '
        assert kind.process_result_value('a b', None) == 'a b'
        assert kind.process_result_value(None, None) is None


def test_a_space_stored_in_place_of_an_empty_stamp_leaves_the_sleeve_live(tmp_path):
    path = _made(ptModelBase.LibraryBase, tmp_path / 'spaced.db')
    conn = sqlite3.connect(path)
    conn.execute('INSERT INTO "{}" (variant, category, name, label, note, createdBy, createdAt, '
                 "updatedBy, updatedAt, deletedBy, deletedAt, firstCreatedAt, disabledBy, disabledAt) "
                 "VALUES ('T', 'C', 'N', ' ', ' ', 'a', '2026', 'a', '2026', ' ', ' ', ' ', ' ', ' ')".format(
                     ptModels.PMGPTSleeve.__tablename__))
    conn.commit()
    conn.close()
    session = dbSession._maker(path)()
    try:
        row = dbSession.rowDict(session.query(ptModels.PMGPTSleeve).one())
    finally:
        session.close()
    assert (row['label'], row['note'], row['deletedBy'], row['deletedAt'], row['disabledAt']) == ('',) * 5
    assert row['name'] == 'N' and row['supersededBy'] == 0


# --------------------------------------------- the write lock and the stamp ---

def _token():
    with dbSession.transaction('library', write=False) as session:
        return dbSession.metaValue(session, ptModels.PMGPTRepositoryMeta, dbSession.STAMP_KEY)


def test_a_change_moves_the_stamp_and_a_read_does_not():
    with dbSession.transaction('library'):
        pass
    first, stamp = _token(), dbSession.changeStamp()
    assert first and stamp == first, 'the stamp is the token the change wrote'
    with dbSession.transaction('library', write=False):
        pass
    assert _token() == first and dbSession.changeStamp() == stamp
    with dbSession.transaction('library'):
        pass
    assert _token() != first and dbSession.changeStamp() != stamp


def test_a_change_that_fails_leaves_nothing_behind_not_even_the_stamp():
    with dbSession.transaction('library'):
        pass
    before = _token()
    with pytest.raises(RuntimeError):
        with dbSession.transaction('library') as session:
            dbSession.setMeta(session, ptModels.PMGPTRepositoryMeta, 'scratch', 'x')
            raise RuntimeError('the save was refused')
    with dbSession.transaction('library', write=False) as session:
        assert dbSession.metaValue(session, ptModels.PMGPTRepositoryMeta, 'scratch', None) is None
    assert _token() == before


def test_a_second_change_waits_for_the_first_to_commit():
    """Check-then-write is one step: a change holds the write lock from its
    first statement, so the second sees what the first committed."""
    with dbSession.transaction('library') as session:
        dbSession.setMeta(session, ptModels.PMGPTRepositoryMeta, 'tally', '0')
    entered, order = threading.Event(), []

    def add(name, wait):
        with dbSession.transaction('library') as session:
            if wait:
                entered.set()
                threading.Event().wait(0.3)             # hold the lock while the other arrives
            seen = int(dbSession.metaValue(session, ptModels.PMGPTRepositoryMeta, 'tally'))
            dbSession.setMeta(session, ptModels.PMGPTRepositoryMeta, 'tally', str(seen + 1))
            order.append((name, seen))

    first = threading.Thread(target=add, args=('first', True))
    first.start()
    assert entered.wait(5)
    second = threading.Thread(target=add, args=('second', False))
    second.start()
    first.join(15)
    second.join(15)
    assert order == [('first', 0), ('second', 1)]


def test_the_register_takes_a_change_and_keeps_no_stamp():
    with dbSession.transaction('register') as session:
        dbSession.setMeta(session, ptModels.PMGPTRegisterMeta, 'scratch', 'kept')
    with dbSession.transaction('register', write=False) as session:
        assert dbSession.metaValue(session, ptModels.PMGPTRegisterMeta, 'scratch') == 'kept'
        assert dbSession.metaValue(session, ptModels.PMGPTRegisterMeta, dbSession.STAMP_KEY, None) is None
    with dbSession.transaction('register') as session:
        session.query(ptModels.PMGPTRegisterMeta).filter_by(key='scratch').delete()


# ------------------------------------------------------------- the sessions ---

def test_reading_makes_nothing_and_says_so_when_there_is_no_store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'none.db'))
    try:
        with dbSession.reading('library') as session:
            assert session is None
        assert not os.path.exists(tmp_path / 'none.db')
    finally:
        monkeypatch.undo()


def test_reading_takes_a_store_as_it_stands(tmp_path, monkeypatch):
    """``reading`` makes nothing ready: a library an earlier version left is
    read as it is - its tables not there under today's names, which the
    reads kept in memory take as *read it the full way* - and left as it
    was. The full way brings it up to date."""
    from sqlalchemy.exc import SQLAlchemyError
    old = tmp_path / 'old.db'
    conn = sqlite3.connect(str(old))
    conn.executescript(dbUpgrades._SLEEVES_TABLE.format(name='sleeves'))
    conn.executescript(dbUpgrades._LIBRARY_SCRIPT)
    conn.execute("INSERT INTO meta VALUES ('schemaVersion', '18')")
    conn.commit()
    conn.close()
    before = _shape(old)
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(old))
    monkeypatch.setenv('SCENARIO_SLEEVES_SEED', str(tmp_path / 'absent.csv'))
    try:
        with dbSession.reading('library') as session:
            with pytest.raises(SQLAlchemyError):
                session.query(ptModels.PMGPTPolicy).count()
        assert _shape(old) == before and dbSession.changeStamp() is None
        assert sleeveRepo.describe()['schemaVersion'] == sleeveRepo.SCHEMA_VERSION
        with dbSession.reading('library') as session:
            assert session.query(ptModels.PMGPTPolicy).count() >= 1
        assert dbSession.changeStamp()
    finally:
        monkeypatch.undo()
        from cyrus_pmg.pmgService.scenario import implementationTypes
        implementationTypes.sync(force=True)


def test_a_row_leaves_its_session_as_plain_values_without_its_files():
    assert dbSession.rowDict(None) is None
    with dbSession.transaction('library', write=False) as session:
        row = session.query(ptModels.PMGPTSleeve).first()
        plain = dbSession.rowDict(row)
        assert 'PMGPTSleeve(' in repr(row) and repr(plain['name']) in repr(row)
    assert set(plain) == {c.key for c in ptModels.PMGPTSleeve.__table__.columns}
    assert isinstance(plain['id'], int) and plain['deletedAt'] == ''
    # a proposal's workbook and deck are read only when asked for
    unread = {a.key for a in inspect(ptModels.PMGPTProposal).column_attrs if a.deferred}
    assert unread == {'workbook', 'deck'}


def test_a_new_store_is_made_and_filled_by_its_first_session(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'fresh' / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'fresh' / 'proposals.db'))
    try:
        with dbSession.transaction('library', write=False) as session:
            assert session.query(ptModels.PMGPTSleeve).count() > 50
            assert session.query(ptModels.PMGPTProduct).count() > 50
            assert dbSession.metaValue(session, ptModels.PMGPTRepositoryMeta, 'seededAt')
            assert dbSession.metaValue(session, ptModels.PMGPTRepositoryMeta, 'schemaVersion') == str(
                sleeveRepo.SCHEMA_VERSION)
        assert _shape(tmp_path / 'fresh' / 'sleeves.db') == _shape(
            _made(ptModelBase.LibraryBase, tmp_path / 'classes.db'))
        with dbSession.transaction('register', write=False) as session:
            assert session.query(ptModels.PMGPTProposal).count() == 0
            assert dbSession.metaValue(session, ptModels.PMGPTRegisterMeta, 'schemaVersion')
    finally:
        monkeypatch.undo()
        from cyrus_pmg.pmgService.scenario import implementationTypes
        implementationTypes.sync(force=True)


# ------------------------------------------- every kind of change, one stamp ---

def test_every_kind_of_change_moves_the_stamp(tmp_path, monkeypatch):
    """What is kept in memory is kept against the library's change stamp, so
    a change that did not move it would be a change a cache never saw. One
    change of each kind - a switch, a list of rules, a split, a notice, a
    type, the fee card, a product, a sleeve made, saved, switched off, shared,
    archived and put back, a file of sleeves - and after each the stamp is
    one it has never been. (That each takes the write lock is asked of the
    whole suite, in conftest.)"""
    import copy
    from cyrus_pmg.pmgService.scenario import (customAccess, exportLock, feeCard, fundingSplit,
                                               implementationTypes, notices, overlayRules, products)
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    products.reload()
    try:
        seen = [dbSession.changeStamp()]

        def moved(what):
            now = dbSession.changeStamp()
            assert now and now not in seen, what
            seen.append(now)

        sleeveRepo.listAll()
        moved('a new library, made and filled')
        exportLock.setLocked(not exportLock.describe()['locked'], user='alice')
        moved('the export lock')
        customAccess.setPwas(not customAccess.describe()['pwas'], user='alice')
        moved('the custom workflows switch')
        house = overlayRules.current()['rules']
        overlayRules.save('*', [house[0], dict(house[1], size=5.0)], 'smaller', 'alice')
        moved('the overlay rules')
        split = fundingSplit.describe()['house']['destinations']
        fundingSplit.save('PMG ESG', split, 'its own', 'alice')
        moved('a funding split')
        fundingSplit.removeOverride('PMG ESG', 'back on the default', 'alice')
        moved('a funding split taken away')
        notices.save({'notices': [dict(n, active=not n.get('active', True)) for n in notices.current()['notices']]},
                     '', user='alice')
        moved('the notices')
        types = implementationTypes.describe()
        implementationTypes.save(types['types'] + [{'name': 'Stamp Test', 'allocations': list(
            types['types'][0]['allocations'])}], base=types['revision'], user='alice')
        moved('the implementation types')
        card = copy.deepcopy(feeCard.describe()['card'])
        card['rates']['RDR']['Passive']['T1']['PMG Ceiling'] += 0.01
        feeCard.save(card, 'a rate', user='alice', base=1)
        moved('the fee card')
        held = {row['productId'] for e in sleeveRepo.listAll() for row in e['products']}
        free = next(p['productId'] for p in products.all() if p['productId'] not in held)
        products.update(free, dict(products.get(free), productCost=0.99), user='alice', note='dearer')
        moved('a product')
        products.withdraw(free, user='alice')
        moved('a product withdrawn')
        products.restore(free, user='alice')
        moved('a product put back')
        some = [{'productId': p, 'weight': 0.5} for p in sorted(held)[:2]]
        made = sleeveRepo.createSleeve('PMG ESG', 'Public Equity', 'Stamp Test', some, user='alice')
        moved('a sleeve made')
        saved = sleeveRepo.updateSleeve(made['id'], 'Stamp Test Two', some[::-1], user='alice')
        moved('a sleeve saved')
        sleeveRepo.setOffered(made['id'], False, user='alice')
        moved('a sleeve switched off')
        sleeveRepo.offerUnder(made['id'], 'PMG Standard', user='alice')
        moved('a sleeve shared')
        sleeveRepo.deleteSleeve(made['id'], user='alice')
        moved('a sleeve archived')
        sleeveRepo.restoreSleeve(made['id'], user='alice')
        moved('a sleeve put back')
        sleeveRepo.importRows([('PMG ESG', 'Public Equity', 'From A File', '', some[0]['productId'], 1.0, '')],
                              user='alice')
        moved('a file of sleeves')
        assert saved['revisions'] == 2 and len(seen) == len(set(seen))
    finally:
        monkeypatch.undo()
        products.reload()
        from cyrus_pmg.pmgService.scenario import implementationTypes as types_
        types_.sync(force=True)


def test_workers_that_race_the_renaming_leave_one_set_of_tables(tmp_path, monkeypatch):
    """Workers start together on a library an earlier version left. One
    gives the tables their names; another, a step behind, still works on the
    old ones. Whatever it finds - the old tables gone under it, or made
    again empty by its own script - the library ends with its tables once,
    under their names, and every row where it was."""
    old = tmp_path / 'old.db'
    conn = sqlite3.connect(str(old))
    conn.executescript(dbUpgrades._SLEEVES_TABLE.format(name='sleeves'))
    conn.executescript(dbUpgrades._LIBRARY_SCRIPT)
    conn.execute("INSERT INTO meta VALUES ('schemaVersion', '18')")
    conn.execute("INSERT INTO meta VALUES ('seededAt', 'then')")
    conn.execute("INSERT INTO sleeves (variant, category, name, createdAt, updatedAt) "
                 "VALUES ('PMG ESG', 'Public Equity', 'Kept', 'then', 'then')")
    conn.commit()
    conn.close()
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(old))
    monkeypatch.setenv('SCENARIO_SLEEVES_SEED', str(tmp_path / 'absent.csv'))
    try:
        # the first worker, whole
        dbUpgrades.library(str(old))
        named = {r[0] for r in sqlite3.connect(str(old)).execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert 'PMGPTSleeve' in named and 'sleeves' not in named
        # a worker a step behind made the old tables again, empty: its script ran after the renaming
        conn = sqlite3.connect(str(old))
        conn.executescript(dbUpgrades._SLEEVES_TABLE.format(name='sleeves'))
        conn.executescript(dbUpgrades._LIBRARY_SCRIPT)
        conn.commit()
        conn.close()
        dbUpgrades.library(str(old))
        conn = sqlite3.connect(str(old))
        named = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        conn.close()
        assert not named & {name for name, _ in dbUpgrades._LIBRARY_NAMES}, 'none left under an old name'
        # a worker whose steps find the old tables gone under them: nothing left for it to do
        def gone():
            raise sqlite3.OperationalError('no such table: sleeves')
        dbUpgrades._underOldNames(sqlite3.connect(str(old)), dbUpgrades._LIBRARY_NAMES, gone)
        fresh = sqlite3.connect(str(tmp_path / 'other.db'))
        fresh.execute('CREATE TABLE sleeves (id INTEGER PRIMARY KEY)')
        with pytest.raises(sqlite3.OperationalError):                 # a real failure is still one
            dbUpgrades._underOldNames(fresh, dbUpgrades._LIBRARY_NAMES, gone)
        fresh.close()
        # and the library reads as it was
        held = sleeveRepo.describe()
        assert held['schemaVersion'] == sleeveRepo.SCHEMA_VERSION and held['sleeves'] == 1
        assert [e['name'] for e in sleeveRepo.listAll()] == ['Kept']
        assert _shape(old) == _shape(_made(ptModelBase.LibraryBase, tmp_path / 'classes.db'))
    finally:
        monkeypatch.undo()
        from cyrus_pmg.pmgService.scenario import implementationTypes
        implementationTypes.sync(force=True)
