"""Writing straight to a store, for the tests that need a state the tool's
own functions would not leave: a setting as an earlier version saved it, a
row nothing would write, a file an older version left behind.

Everything current is written through the table classes, on a session, so
these follow the tables wherever they are kept. Only an older file is made
with SQL of its own - that is what an older file is.
"""

import json
import sqlite3

import sqlalchemy

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import (PMGPTPolicy, PMGPTProduct, PMGPTRepositoryMeta,
                                                          PMGPTSleeve, PMGPTSleeveRule)
from cyrus_pmg.pmgService.scenario import dbSession, dbUpgrades, policyStore, proposalRegister, sleeveRepo


def restart() -> None:
    """Forget which stores this process has made ready: the next operation
    on each finds its file as a new start would."""
    dbSession._ready.clear()


def putSetting(kind, scope, body, user='alice', at='2026-10-24T10:00:00', action='updated', note='',
               recorded=True) -> None:
    """Put *body* (text) in force for *kind* and *scope* as revision 1, in
    place of whatever is - with its line in the history unless *recorded* is
    False - without any of the kind's own checks."""
    with dbSession.transaction('library') as session:
        session.merge(PMGPTPolicy(kind=kind, scope=scope, body=body, revision=1, updatedBy=user,
                                  updatedAt=at))
        if recorded:
            policyStore.record(session, kind, scope, 1, action, body, note, user, at)


def setSettingBody(kind, body) -> None:
    """Replace the body in force for every scope of *kind*, as text."""
    with dbSession.transaction('library') as session:
        for row in session.query(PMGPTPolicy).filter_by(kind=kind):
            row.body = body


def settingNotes(kind) -> list:
    """The note of every revision of *kind*, oldest first."""
    with dbSession.transaction('library', write=False) as session:
        return [r['note'] for r in policyStore.history(session, kind)]


def meta(key, default=None):
    """What the library's meta table holds under *key*."""
    with dbSession.transaction('library', write=False) as session:
        return dbSession.metaValue(session, PMGPTRepositoryMeta, key, default)


def libraryAsLeftBy(version, *statements) -> None:
    """Turn the library into the file version *version* of the tool left:
    its tables under the names they had then, *statements* run on it as they
    are, its version set back, and the file forgotten, so the next operation
    brings it up to date as a new start does."""
    _asLeftBy(sleeveRepo.dbPath(), version, statements, dbUpgrades._LIBRARY_NAMES, dbUpgrades.LIBRARY_NAMED)


def registerAsLeftBy(version, *statements) -> None:
    """The same for the register."""
    _asLeftBy(proposalRegister.dbPath(), version, statements, dbUpgrades._REGISTER_NAMES,
              dbUpgrades.REGISTER_NAMED)


def _asLeftBy(path, version, statements, names, named) -> None:
    conn = sqlite3.connect(path)
    try:
        if version < named:
            # before the tables took their names (D308): back under the old
            # ones, without the indexes the classes made
            held = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            for old, new in names:
                if new in held:
                    conn.execute('ALTER TABLE "{}" RENAME TO "{}"'.format(new, old))
            for (index,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' "
                                         "AND name LIKE 'PMGPT%'").fetchall():
                conn.execute('DROP INDEX "{}"'.format(index))
        for statement in statements:
            if isinstance(statement, str):
                conn.executescript(statement) if ';' in statement else conn.execute(statement)
            else:
                conn.execute(*statement)
        meta = 'meta' if version < named else names[-1][1]
        conn.execute('UPDATE "{}" SET value = ? WHERE key = ?'.format(meta), (str(version), 'schemaVersion'))
        conn.commit()
    finally:
        conn.close()
    restart()


def productRow(productId) -> dict:
    """A product's row as it is stored."""
    with dbSession.transaction('library', write=False) as session:
        return dbSession.rowDict(session.query(PMGPTProduct).filter_by(productId=productId).one())


def storedListings(productId) -> list:
    """A product's listings as its row holds them."""
    return json.loads(productRow(productId)['listings'])


def storeListings(productId, listings, **columns) -> None:
    """Put *listings* in a product's row as they are, with any other column
    given - unchecked, the way an earlier version of the tool stored them."""
    storeProduct(productId, listings=json.dumps(listings), **columns)


def storeProduct(productId, **columns) -> None:
    """Set columns of a product's row as given, unchecked."""
    with dbSession.transaction('library') as session:
        row = session.query(PMGPTProduct).filter_by(productId=productId).one()
        for key, value in columns.items():
            setattr(row, key, value)


def storeSleeve(sleeveId, **columns) -> None:
    """Set columns of a sleeve's row as given, unchecked."""
    with dbSession.transaction('library') as session:
        row = session.query(PMGPTSleeve).filter_by(id=sleeveId).one()
        for key, value in columns.items():
            setattr(row, key, value)


def storeRules(sleeveId, **columns) -> None:
    """Set columns of every rule of an edition as given, past its checks."""
    with dbSession.transaction('library') as session:
        for row in session.query(PMGPTSleeveRule).filter_by(sleeveId=sleeveId):
            for key, value in columns.items():
                setattr(row, key, value)


def count(model, store='library', **where) -> int:
    """How many rows of *model* its store holds, with *where* true."""
    with dbSession.transaction(store, write=False) as session:
        return session.query(model).filter_by(**where).count()


def columnsOf(model, store='library') -> list:
    """The columns the table of *model* has in its store, in the store's
    own order - what is there, not what the class says."""
    with dbSession.transaction(store, write=False) as session:
        return [c['name'] for c in sqlalchemy.inspect(session.connection()).get_columns(model.__tablename__)]


def tablesOf(store='library') -> set:
    """Every table and index *store* holds, by name."""
    with dbSession.transaction(store, write=False) as session:
        found = sqlalchemy.inspect(session.connection())
        names = set(found.get_table_names())
        return names | {i['name'] for name in names for i in found.get_indexes(name)}
