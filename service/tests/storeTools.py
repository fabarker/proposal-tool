"""Writing straight to a store, for the tests that need a state the tool's
own functions would not leave: a setting as an earlier version saved it, a
row nothing would write, a file an older version left behind.

Everything current is written through the table classes, on a session, so
these follow the tables wherever they are kept. Only an older file is made
with SQL of its own - that is what an older file is.
"""

import json
import sqlite3

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import (PMGPTPolicy, PMGPTProduct, PMGPTRepositoryMeta,
                                                          PMGPTSleeve, PMGPTSleeveRule)
from cyrus_pmg.pmgService.scenario import dbSession, policyStore, proposalRegister, sleeveRepo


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
    *statements* run on it as they are, its version set back, and the file
    forgotten, so the next operation brings it up to date as a new start
    does."""
    _asLeftBy(sleeveRepo.dbPath(), version, statements)


def registerAsLeftBy(version, *statements) -> None:
    """The same for the register."""
    _asLeftBy(proposalRegister.dbPath(), version, statements)


def _asLeftBy(path, version, statements) -> None:
    conn = sqlite3.connect(path)
    try:
        for statement in statements:
            if isinstance(statement, str):
                conn.executescript(statement) if ';' in statement else conn.execute(statement)
            else:
                conn.execute(*statement)
        conn.execute("UPDATE meta SET value = ? WHERE key = 'schemaVersion'", (str(version),))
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


def count(model, **where) -> int:
    """How many rows of *model* the library holds, with *where* true."""
    with dbSession.transaction('library', write=False) as session:
        return session.query(model).filter_by(**where).count()
