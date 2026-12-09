"""Where the Proposal Tool's sessions come from (D303, D308).

The tool keeps two stores: the ``library`` - the sleeves, the product
catalogue and the settings beside them - and the ``register`` of delivered
proposals. Every module reads and writes their tables through the classes in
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

WHERE THE STORES ARE. Unless told otherwise each store is a SQLite file of
the tool's own (``SCENARIO_SLEEVES_DB``, ``SCENARIO_REGISTER_DB``), which the
tool makes, upgrades and fills itself (``ensureSchema``). A connection opens
and closes with its session - no pool - so nothing is left holding a file
between operations.

``SCENARIO_DB_SESSION`` hands the stores to a database of someone else's: it
names, as ``package.module:name``, a session factory - anything with a
``getSession()``, or a class of such - and every session then comes from it,
both stores in the one database. With it set the tool makes nothing,
upgrades nothing and fills nothing: the tables and what is in them are that
database's owner's. It asks only that each store's meta table records the
version this code expects, and stops, saying why, where it does not.
``SCENARIO_DB_QUOTE`` and ``SCENARIO_DB_SCHEMA`` say how that database writes
the tables' names (ptModelBase.py).

THE WRITE LOCK AND THE CHANGE STAMP. A change to the library holds its write
lock from the first statement to the commit: two saves cannot both check and
then both write. The lock is one row of the library's meta table, which the
change's first statement writes a fresh token into - on any database a row
held until the commit - and on SQLite the transaction opens with ``BEGIN
IMMEDIATE`` as well, as it always did. The token is the library's change
stamp (``changeStamp``): the settings, the catalogue and the fee card are
each kept in memory against it and read again when it moves, and since
``transaction`` writes it no change can forget to.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import threading

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine.url import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModelBase import LibraryBase, RegisterBase, fromSetting
from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import PMGPTRegisterMeta, PMGPTRepositoryMeta

STORES = ('library', 'register')

#: the row of the library's meta table a change claims first
STAMP_KEY = 'changeStamp'

_lock = threading.RLock()
_makers = {}             # path -> a session maker on that SQLite file
_ready = {}              # (store, path) -> the file made ready, by what identifies it
_making = threading.local()    # .stores: the stores this thread is making ready now
_configured = {}         # what SCENARIO_DB_SESSION says -> the factory it names
_tokens = {}             # path -> (the file's state, the library's token when it stood so)


class StoreNotReady(RuntimeError):
    """A database of someone else's does not hold the tool's tables at the
    version this code expects."""


def configured():
    """The session factory ``SCENARIO_DB_SESSION`` names, or None while the
    tool keeps its own SQLite files."""
    named = os.environ.get('SCENARIO_DB_SESSION', '').strip()
    if not named:
        return None
    with _lock:
        if named not in _configured:
            _configured[named] = fromSetting('SCENARIO_DB_SESSION')
        return _configured[named]


def _path(store) -> str:
    """The SQLite file *store* is kept in."""
    if store == 'library':
        from . import sleeveRepo
        return sleeveRepo.dbPath()
    if store == 'register':
        from . import proposalRegister
        return proposalRegister.dbPath()
    raise ValueError('no such store: {!r}'.format(store))


def _maker(path):
    """The session maker for the SQLite file at *path*. Each session opens a
    connection of its own and closes it. The driver's own transaction
    handling is switched off, so a read holds no lock between statements and
    a change begins where ``transaction`` says it does."""
    with _lock:
        maker = _makers.get(path)
        if maker is not None:
            return maker
        address = URL.create('sqlite', database=path) if hasattr(URL, 'create') else URL('sqlite', database=path)
        engine = create_engine(address, poolclass=NullPool, connect_args={'timeout': 10})

        @event.listens_for(engine, 'connect')
        def opened(connection, record):                # noqa: ARG001 - the event's signature
            connection.isolation_level = None
            connection.execute('PRAGMA foreign_keys = ON')

        maker = _makers[path] = sessionmaker(bind=engine, expire_on_commit=False)
        return maker


class SqliteSessionFactory:
    """Sessions on one of the tool's own SQLite files, found afresh on every
    call - the file may be named differently from one operation to the next."""

    def __init__(self, store):
        self.store = store

    def getSession(self):
        path = _path(self.store)
        directory = os.path.dirname(path)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        return _maker(path)()


def _factory(store):
    """Where *store*'s sessions come from: the factory configured, or the
    tool's own on its SQLite file."""
    return configured() or SqliteSessionFactory(store)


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
    on the next operation, and says why until it is.

    With a factory configured nothing is made: the store's version is
    checked, once (``StoreNotReady``)."""
    if configured() is not None:
        _checkConfigured(store, again)
        return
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


def _checkConfigured(store, again=False) -> None:
    """With a factory of someone else's, the tables and what is in them are
    theirs. The version *store*'s meta table records is asked once, and the
    tool stops, saying why, where the table cannot be read, says nothing, or
    is behind this code."""
    key = (store, os.environ.get('SCENARIO_DB_SESSION', ''))
    if not again and _ready.get(key):
        return
    if store == 'library':
        from . import sleeveRepo
        model, wanted = PMGPTRepositoryMeta, sleeveRepo.SCHEMA_VERSION
    elif store == 'register':
        from . import proposalRegister
        model, wanted = PMGPTRegisterMeta, proposalRegister.SCHEMA_VERSION
    else:
        raise ValueError('no such store: {!r}'.format(store))
    table = model.__table__.name
    session = configured().getSession()
    try:
        held = metaValue(session, model, 'schemaVersion', None)
    except SQLAlchemyError as exc:
        raise StoreNotReady("The Proposal Tool's tables are not in the database SCENARIO_DB_SESSION names: "
                            "{} could not be read ({}). They are made, and filled, by that database's "
                            "owner; this code expects the {} at version {}.".format(
                                table, str(exc).splitlines()[0], store, wanted)) from exc
    finally:
        session.rollback()
        session.close()
    try:
        version = int(held)
    except (TypeError, ValueError):
        version = None
    if version is None:
        raise StoreNotReady('{} records no schemaVersion: this code expects the {} at version {}.'.format(
            table, store, wanted))
    if version < wanted:
        raise StoreNotReady('{} records version {} of the {}; this code expects {}. Bring the tables up to '
                            'date, then set schemaVersion to {}.'.format(table, version, store, wanted, wanted))
    _ready[key] = True


def _isReady(key, path) -> bool:
    found = _identity(path)
    return found is not None and _ready.get(key) == found


def _makeTables(session, base) -> None:
    """Make the tables and indexes of *base* its file lacks. Asked first
    without the file's write lock and done holding it: workers starting
    together each find them missing, and one makes them while the rest wait
    and then find them there."""
    def missing(bind):
        """(any table missing, [each index missing from a table that is there])"""
        def plain(name):
            return str(name).lower()                    # SQLite's names have no case
        found = inspect(bind)
        held = {plain(name) for name in found.get_table_names()}
        tables = [table for table in base.metadata.sorted_tables if plain(table.name) not in held]
        indexes = [index for table in base.metadata.sorted_tables if plain(table.name) in held
                   for index in table.indexes
                   if plain(index.name) not in {plain(i['name']) for i in found.get_indexes(table.name)}]
        return tables, indexes

    if not any(missing(session.connection())):
        return
    session.rollback()
    session.execute(text('BEGIN IMMEDIATE'))
    bind = session.connection()
    _, indexes = missing(bind)
    base.metadata.create_all(bind)
    for index in indexes:
        index.create(bind)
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
                or metaValue(session, PMGPTRepositoryMeta, STAMP_KEY, None) is None
                or not renames.renamesDone(session, PMGPTRepositoryMeta)):
            # a library never changed through here is given its first token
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
    if configured() is None and not os.path.isfile(_path(store)):
        yield None
        return
    session = _factory(store).getSession()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def changeStamp():
    """What identifies one state of the library: the token its last change
    wrote, which moves with every change committed. None where there is no
    library to read; '' for one no change has been made to yet. The
    settings, the catalogue and the fee card are each kept in memory against
    it and read again when it moves.

    On the tool's own SQLite file the token is read again only when the file
    has changed (``_fileState``): asking is then a look at the file, as it
    always was, not a read of the database. With a factory configured every
    call reads it."""
    if configured() is not None:
        return _token()
    path = _path('library')
    state = _fileState(path)
    if state is None:
        return None
    held = _tokens.get(path)
    if held is not None and held[0] == state:
        return held[1]
    # the state before the token: a change landing between the two is read
    # again on the next call, never missed
    token = _token()
    _tokens[path] = (state, token)
    return token


def _token():
    """The token the library's last change wrote; '' where none has yet,
    None where the library's meta table is not there to read."""
    try:
        with reading('library') as session:
            if session is None:
                return None
            return metaValue(session, PMGPTRepositoryMeta, STAMP_KEY, '')
    except SQLAlchemyError:
        return None


# -------------------------------------------- the state of a SQLite file ---

#: POSIX: one handle per file, held open for reading the header (_fileState)
_stateHandles = {}
_stateOrder = []
_stateLock = threading.Lock()
_STATE_HANDLES = 16


def _header(path, inode) -> bytes:
    """The first 28 bytes of *path*, without closing a handle on it while the
    process may hold SQLite's locks on the file. On POSIX, closing ANY
    descriptor of a file releases every lock the process holds on it - the
    read here is asked for inside a write transaction (a save checks the
    catalogue) - so the file is read through a handle kept open, by offset.
    Windows locks per handle, and has no pread: it reads as it always has."""
    if not hasattr(os, 'pread') or os.name != 'posix':
        with open(path, 'rb') as handle:
            return handle.read(28)
    with _stateLock:
        held = _stateHandles.get(path)
        if held is None or held[0] != inode:
            if held is not None:
                _closeQuietly(held[1])
            fd = os.open(path, os.O_RDONLY)
            _stateHandles[path] = (inode, fd)
            if path in _stateOrder:
                _stateOrder.remove(path)
            _stateOrder.append(path)
            while len(_stateOrder) > _STATE_HANDLES:
                gone = _stateHandles.pop(_stateOrder.pop(0), None)
                if gone is not None:
                    _closeQuietly(gone[1])
        return os.pread(_stateHandles[path][1], 28, 0)


def _closeQuietly(fd) -> None:
    try:
        os.close(fd)
    except OSError:
        pass


def _fileState(path):
    """What tells one state of the SQLite file at *path* from the next: its
    identity, size and modification time, and SQLite's own file change
    counter (header offset 24), which every committed write increments - the
    counter is what a coarse or cached modification time on a network share
    cannot hide. None when there is no file. While it has not moved nothing
    in the file has, so the library's token need not be read again (D155,
    D165). The header is read without dropping the process's locks on the
    file (``_header``, D193)."""
    try:
        st = os.stat(path)
        header = _header(path, st.st_ino)
    except OSError:
        return None
    counter = int.from_bytes(header[24:28], 'big') if len(header) >= 28 else -1
    return (path, st.st_ino, st.st_size, st.st_mtime_ns, counter)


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
