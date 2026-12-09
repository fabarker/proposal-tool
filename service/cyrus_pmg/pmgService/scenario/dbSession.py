"""Where the Proposal Tool's sessions come from (D303).

The tool keeps two stores: the ``library`` - the sleeves, the product
catalogue and the settings beside them - and the ``register`` of delivered
proposals. Each is a SQLite file of the tool's own (``SCENARIO_SLEEVES_DB``,
``SCENARIO_REGISTER_DB``), which the tool makes, upgrades and fills itself.
Every module reads and writes its tables through the classes in
``dataModel/sqlAlchemyModel/ptModels.py``, on a session it is handed here and
never opens for itself:

    with dbSession.transaction('library') as session:              a change
    with dbSession.transaction('library', write=False) as session: a read
    with dbSession.reading('library') as session:    a read of the store as
                                                     it stands, or None

One session per operation: ``transaction`` commits a change as it leaves and
rolls back a read or a failure, and closes the session either way. What a
function is handed, it never commits. What leaves a session is plain values
(``rowDict``), so nothing is read from an object after its session closed.

A change to the library holds its write lock from the first statement to the
commit: two saves cannot both check and then both write. On SQLite that is
``BEGIN IMMEDIATE``, as it always was. The same step writes a fresh token
into one row of the library's ``meta`` table, which on any database is a row
lock held until the commit; the token is the library's change stamp.

A connection opens and closes with its session - no pool - so nothing is left
holding a file between operations.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import sqlite3
import threading

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModelBase import LibraryBase, RegisterBase
from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import PMGPTRegisterMeta, PMGPTRepositoryMeta

STORES = ('library', 'register')

#: the row of the library's meta table a change claims first
STAMP_KEY = 'changeStamp'

_lock = threading.RLock()
_makers = {}             # (path, read-only) -> a session maker on that file
_ready = {}              # (store, path) -> the file made ready, by what identifies it
_making = threading.local()    # .stores: the stores this thread is making ready now


def _path(store) -> str:
    """The SQLite file *store* is kept in."""
    if store == 'library':
        from . import sleeveRepo
        return sleeveRepo.dbPath()
    if store == 'register':
        from . import proposalRegister
        return proposalRegister.dbPath()
    raise ValueError('no such store: {!r}'.format(store))


def _maker(path, readOnly=False):
    """The session maker for the SQLite file at *path*. Each session opens a
    connection of its own and closes it: sqlite3's own transaction handling
    is switched off, so a read holds no lock between statements and a change
    begins where ``transaction`` says it does."""
    with _lock:
        maker = _makers.get((path, readOnly))
        if maker is not None:
            return maker

        def connect():
            if readOnly:
                return sqlite3.connect('file:{}?mode=ro'.format(path), uri=True, timeout=10)
            return sqlite3.connect(path, timeout=10)

        engine = create_engine('sqlite://', creator=connect, poolclass=NullPool)

        @event.listens_for(engine, 'connect')
        def opened(connection, record):                # noqa: ARG001 - the event's signature
            connection.isolation_level = None
            connection.execute('PRAGMA foreign_keys = ON')

        maker = _makers[(path, readOnly)] = sessionmaker(bind=engine, expire_on_commit=False)
        return maker


class SqliteSessionFactory:
    """Sessions on one of the tool's own SQLite files, found afresh on every
    call - the file may be named differently from one operation to the next."""

    def __init__(self, store, readOnly=False):
        self.store, self.readOnly = store, readOnly

    def getSession(self):
        path = _path(self.store)
        if not self.readOnly:
            directory = os.path.dirname(path)
            if directory and not os.path.isdir(directory):
                os.makedirs(directory, exist_ok=True)
        return _maker(path, self.readOnly)()


def _factory(store, readOnly=False):
    return SqliteSessionFactory(store, readOnly)


def _identity(path):
    """What tells one file at *path* from the next one put there, or None
    when there is none."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, getattr(st, 'st_birthtime', st.st_ctime))


def ensureSchema(store, again=False) -> None:
    """Make *store* ready before a session opens on it: the file there,
    brought up to today's version, its tables made and - the first time -
    filled. Asked on every operation and done once for a file - or *again*,
    for a read that found missing what every store is filled with. A fill
    that could not be made (the file it loads is not there) is tried again
    on the next operation, and says why until it is."""
    path = _path(store)
    key = (store, path)
    if not again and _isReady(key, path):
        return
    if key in getattr(_making, 'stores', ()):
        # asked by the making itself, which opens sessions of its own
        return
    with _lock:
        if not again and _isReady(key, path):
            return
        _making.stores = getattr(_making, 'stores', ()) + (key,)
        try:
            filled = _makeLibrary(path) if store == 'library' else _makeRegister(path)
        finally:
            _making.stores = tuple(k for k in _making.stores if k != key)
        if filled:
            _ready[key] = _identity(path)
        else:
            _ready.pop(key, None)


def _isReady(key, path) -> bool:
    found = _identity(path)
    return found is not None and _ready.get(key) == found


def _makeTables(session, base) -> None:
    """Make the tables of *base* its file lacks. Asked first without the
    file's write lock and done holding it: workers starting together each
    find the tables missing, and one makes them while the rest wait and
    then find them there."""
    def lacking():
        held = set(inspect(session.connection()).get_table_names())
        return any(table.name not in held for table in base.metadata.sorted_tables)

    if not lacking():
        return
    session.rollback()
    session.execute(text('BEGIN IMMEDIATE'))
    base.metadata.create_all(session.connection())
    session.commit()


def _makeLibrary(path) -> bool:
    """The library's file made ready: one from an earlier version brought up
    to today's tables, the tables it lacks made, its version recorded, and a
    new one filled - its settings first, then the fee card, the catalogue,
    the sleeves and the overlay rules, each once, each a change of its own.
    Whether everything a new library is filled with is there."""
    from . import (dbUpgrades, feeCard, implementationTypes, overlayRules, products, renames, seedFiles,
                   sleeveRepo)
    dbUpgrades.library(path)
    session = _factory('library').getSession()
    try:
        _makeTables(session, LibraryBase)
        version = str(sleeveRepo.SCHEMA_VERSION)
        if (metaValue(session, PMGPTRepositoryMeta, 'schemaVersion', None) != version
                or not renames.renamesDone(session, PMGPTRepositoryMeta)):
            _claimWrite(session, 'library')
            setMeta(session, PMGPTRepositoryMeta, 'schemaVersion', version)
            # a renamed type's old name, wherever it is stored, once (D235)
            renames.renameStored(session, LibraryBase, PMGPTRepositoryMeta)
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
    # a new library's settings first (D295): a sleeve may sit under a type
    # only the settings file holds, so the types are read into the code's
    # lists before anything is checked
    if seedFiles.seedSettings():
        implementationTypes.sync(force=True)
    # the fee card, then the catalogue (D165, D166): a product must name a
    # group the card prices, and a sleeve names products
    feeCard.seed()
    products.seed()
    sleeveRepo.seed()
    # the overlay rules' default list (D155)
    overlayRules.seed()
    return feeCard._seedProblem is None and products._seedProblem is None


def _makeRegister(path) -> bool:
    """The register's file made ready: one from an earlier version brought
    up to today's tables, the tables it lacks made, and its version
    recorded."""
    from . import dbUpgrades, proposalRegister, renames
    dbUpgrades.register(path)
    version = str(proposalRegister.SCHEMA_VERSION)
    session = _factory('register').getSession()
    try:
        _makeTables(session, RegisterBase)
        held = {row.key: row.value for row in session.query(PMGPTRegisterMeta)}
        if (held.get('schemaVersion') != version or 'openedAt' not in held
                or not renames.renamesDone(session, PMGPTRegisterMeta)):
            _claimWrite(session, 'register')
            setMeta(session, PMGPTRegisterMeta, 'schemaVersion', version)
            if metaValue(session, PMGPTRegisterMeta, 'openedAt', None) is None:
                setMeta(session, PMGPTRegisterMeta, 'openedAt', proposalRegister._now())
            # a renamed type's old name, wherever it is stored, once (D235)
            renames.renameStored(session, RegisterBase, PMGPTRegisterMeta)
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
    return True


def _claimWrite(session, store) -> None:
    """Take the write lock for a change, as its first statement."""
    if session.get_bind().dialect.name == 'sqlite':
        session.execute(text('BEGIN IMMEDIATE'))
    if store != 'library':
        return
    token = secrets.token_hex(8)
    held = session.query(PMGPTRepositoryMeta).filter_by(key=STAMP_KEY).update(
        {'value': token}, synchronize_session=False)
    if not held:
        session.add(PMGPTRepositoryMeta(key=STAMP_KEY, value=token))
        session.flush()


@contextlib.contextmanager
def transaction(store, write=True):
    """One session on *store* for one operation: committed as it leaves when
    it is a change, rolled back when it is a read or it failed, and closed.
    A change holds the store's write lock from here to its commit."""
    ensureSchema(store)
    if store == 'library':
        # the types as saved, in the lists the code reads
        from . import implementationTypes
        implementationTypes.sync()
    session = _factory(store).getSession()
    try:
        if write:
            _claimWrite(session, store)
        yield session
        if write:
            session.commit()
        else:
            session.rollback()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


@contextlib.contextmanager
def reading(store):
    """A session for reading *store* as it stands - nothing made, upgraded
    or filled first - or None when there is no store to read. For the reads
    kept in memory, which fall back to ``transaction`` when what they need is
    not there yet."""
    if not os.path.isfile(_path(store)):
        yield None
        return
    session = _factory(store, readOnly=True).getSession()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def changeStamp():
    """What identifies one state of the library: it moves with every change
    committed, and is None when there is no library. The settings, the
    catalogue and the fee card are each kept in memory against it and read
    again when it moves."""
    from . import sleeveRepo
    return sleeveRepo.fileStamp(sleeveRepo.dbPath())


def rowDict(row) -> dict:
    """A row as plain values, by column - what leaves a session. A column
    not read with the row (a proposal's files) is left out, not fetched."""
    if row is None:
        return None
    unloaded = inspect(row).unloaded
    return {c.key: getattr(row, c.key) for c in row.__table__.columns if c.key not in unloaded}


def rowDicts(query, model) -> list:
    """Every row of *model* that *query* finds, each as plain values by
    column: a list is read as rows, with no object made of each."""
    columns = list(model.__table__.columns)
    keys = [c.key for c in columns]
    return [dict(zip(keys, row)) for row in query.with_entities(*columns)]


def metaValue(session, model, key, default=''):
    """What a store's meta table (*model*) holds under *key*."""
    row = session.query(model).filter_by(key=key).first()
    return row.value if row is not None else default


def setMeta(session, model, key, value) -> None:
    """Record *value* under *key* in a store's meta table (*model*)."""
    row = session.query(model).filter_by(key=key).first()
    if row is None:
        session.add(model(key=key, value=value))
    else:
        row.value = value
    session.flush()
