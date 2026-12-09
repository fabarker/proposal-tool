"""The settings kept beside the sleeves, one store for every kind (D304).

Each admin screen - the funding split, the overlay rules, the fee card, the
implementation types, the notices and the rest - keeps what is in force as
one row of ``policies``: its kind, the scope it is for, and its body as JSON.
Every change is a revision in ``policyHistory``, numbered within its kind
and scope, and nothing there is ever rewritten. What each kind's body means
is its own module's business; reading a row, listing its revisions and
writing the next one is the same for all of them, and is here.

Every function takes the session its caller is working in and commits
nothing: a setting's check and its write are one transaction, the caller's
(``dbSession.transaction``). Rows are handed back as plain values.

Until the sleeve library and the catalogue have moved onto sessions too, a
function here is also handed the sqlite3 connection of a module that has
not: the catalogue keeps a product's condition in step inside its own save,
and the library fills a new file's settings on its own connection. It reads
and writes the same rows there with the statements it always did.
"""

from __future__ import annotations

import sqlite3

from sqlalchemy import func

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import PMGPTPolicy, PMGPTPolicyHistory

from .dbSession import rowDict, rowDicts


def _legacy(db) -> bool:
    return isinstance(db, sqlite3.Connection)


def _plain(row):
    return dict(row) if row is not None else None


def row(db, kind, scope):
    """The setting in force for *kind* and *scope*, or None."""
    if _legacy(db):
        return _plain(db.execute('SELECT * FROM policies WHERE kind = ? AND scope = ?',
                                 (kind, scope)).fetchone())
    return rowDict(db.query(PMGPTPolicy).filter_by(kind=kind, scope=scope).first())


def rows(db, kind, without=None) -> list:
    """Every setting of *kind* in force, by scope - all but the one for the
    scope *without*, where one is named."""
    if _legacy(db):
        found = [dict(r) for r in db.execute('SELECT * FROM policies WHERE kind = ? ORDER BY scope',
                                             (kind,)).fetchall()]
    else:
        found = rowDicts(db.query(PMGPTPolicy).filter_by(kind=kind).order_by(PMGPTPolicy.scope), PMGPTPolicy)
    return [r for r in found if without is None or r['scope'] != without]


def history(db, kind, scope=None) -> list:
    """Every revision of *kind* - of one *scope*, or of them all - oldest
    first."""
    if _legacy(db):
        if scope is None:
            return [dict(r) for r in db.execute(
                'SELECT * FROM policyHistory WHERE kind = ? ORDER BY revision, id', (kind,)).fetchall()]
        return [dict(r) for r in db.execute(
            'SELECT * FROM policyHistory WHERE kind = ? AND scope = ? ORDER BY revision, id',
            (kind, scope)).fetchall()]
    query = db.query(PMGPTPolicyHistory).filter_by(kind=kind)
    if scope is not None:
        query = query.filter_by(scope=scope)
    return rowDicts(query.order_by(PMGPTPolicyHistory.revision, PMGPTPolicyHistory.id), PMGPTPolicyHistory)


def revision(db, kind, scope, number):
    """One revision of a setting, or None."""
    if _legacy(db):
        return _plain(db.execute('SELECT * FROM policyHistory WHERE kind = ? AND scope = ? AND '
                                 'revision = ?', (kind, scope, number)).fetchone())
    return rowDict(db.query(PMGPTPolicyHistory).filter_by(kind=kind, scope=scope, revision=number).first())


def top(db, kind, scope) -> int:
    """The number of the latest revision of a setting; 0 before its first."""
    if _legacy(db):
        return db.execute('SELECT COALESCE(MAX(revision), 0) FROM policyHistory WHERE kind = ? '
                          'AND scope = ?', (kind, scope)).fetchone()[0]
    found = db.query(func.max(PMGPTPolicyHistory.revision)).filter_by(kind=kind, scope=scope).scalar()
    return found or 0


def record(db, kind, scope, number, action, body, note, user, stamp) -> None:
    """Add revision *number* to a setting's history, and nothing else."""
    if _legacy(db):
        db.execute('INSERT INTO policyHistory (kind, scope, revision, action, body, note, actor, at) '
                   'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                   (kind, scope, number, action, body, note or '', user or '', stamp))
        return
    db.add(PMGPTPolicyHistory(kind=kind, scope=scope, revision=number, action=action, body=body,
                              note=note or '', actor=user or '', at=stamp))
    db.flush()


def write(db, kind, scope, body, action, note, user, stamp, recorded=None) -> int:
    """Put *body* in force for *kind* and *scope* as the next revision, and
    record it - as *recorded*, where the revision keeps more than what is
    in force; the revision's number."""
    number = top(db, kind, scope) + 1
    if _legacy(db):
        db.execute('INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedBy, updatedAt) '
                   'VALUES (?, ?, ?, ?, ?, ?)', (kind, scope, body, number, user or '', stamp))
    else:
        held = db.query(PMGPTPolicy).filter_by(kind=kind, scope=scope).first()
        if held is None:
            db.add(PMGPTPolicy(kind=kind, scope=scope, body=body, revision=number,
                               updatedBy=user or '', updatedAt=stamp))
        else:
            held.body, held.revision, held.updatedBy, held.updatedAt = body, number, user or '', stamp
    record(db, kind, scope, number, action, body if recorded is None else recorded, note, user, stamp)
    return number


def remove(db, kind, scope) -> None:
    """Take the setting for *scope* out of force. Its history stays."""
    if _legacy(db):
        db.execute('DELETE FROM policies WHERE kind = ? AND scope = ?', (kind, scope))
        return
    held = db.query(PMGPTPolicy).filter_by(kind=kind, scope=scope).first()
    if held is not None:
        db.delete(held)
        db.flush()
