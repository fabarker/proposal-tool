"""The settings kept beside the sleeves, one store for every kind (D304).

Each admin screen - the funding split, the overlay rules, the fee card, the
implementation types, the notices and the rest - keeps what is in force as
one row of ``PMGPTPolicy``: its kind, the scope it is for, and its body as JSON.
Every change is a revision in ``PMGPTPolicyHistory``, numbered within its kind
and scope, and nothing there is ever rewritten. What each kind's body means
is its own module's business; reading a row, listing its revisions and
writing the next one is the same for all of them, and is here.

Every function takes the session its caller is working in and commits
nothing: a setting's check and its write are one transaction, the caller's
(``dbSession.transaction``). Rows are handed back as plain values.
"""

from __future__ import annotations

from sqlalchemy import func

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import PMGPTPolicy, PMGPTPolicyHistory

from .dbSession import rowDict, rowDicts


def row(session, kind, scope):
    """The setting in force for *kind* and *scope*, or None."""
    return rowDict(session.query(PMGPTPolicy).filter_by(kind=kind, scope=scope).first())


def rows(session, kind, without=None) -> list:
    """Every setting of *kind* in force, by scope - all but the one for the
    scope *without*, where one is named."""
    found = rowDicts(session.query(PMGPTPolicy).filter_by(kind=kind).order_by(PMGPTPolicy.scope), PMGPTPolicy)
    return [r for r in found if without is None or r['scope'] != without]


def history(session, kind, scope=None) -> list:
    """Every revision of *kind* - of one *scope*, or of them all - oldest
    first."""
    query = session.query(PMGPTPolicyHistory).filter_by(kind=kind)
    if scope is not None:
        query = query.filter_by(scope=scope)
    return rowDicts(query.order_by(PMGPTPolicyHistory.revision, PMGPTPolicyHistory.id), PMGPTPolicyHistory)


def revision(session, kind, scope, number):
    """One revision of a setting, or None."""
    return rowDict(session.query(PMGPTPolicyHistory).filter_by(kind=kind, scope=scope, revision=number).first())


def top(session, kind, scope) -> int:
    """The number of the latest revision of a setting; 0 before its first."""
    held = PMGPTPolicyHistory
    found = session.query(func.max(held.revision)).filter(held.kind == kind, held.scope == scope).scalar()
    return found or 0


def record(session, kind, scope, number, action, body, note, user, stamp) -> None:
    """Add revision *number* to a setting's history, and nothing else."""
    session.add(PMGPTPolicyHistory(kind=kind, scope=scope, revision=number, action=action, body=body,
                                   note=note or '', actor=user or '', at=stamp))
    session.flush()


def write(session, kind, scope, body, action, note, user, stamp, recorded=None) -> int:
    """Put *body* in force for *kind* and *scope* as the next revision, and
    record it - as *recorded*, where the revision keeps more than what is
    in force; the revision's number."""
    number = top(session, kind, scope) + 1
    held = session.query(PMGPTPolicy).filter_by(kind=kind, scope=scope).first()
    if held is None:
        session.add(PMGPTPolicy(kind=kind, scope=scope, body=body, revision=number,
                                updatedBy=user or '', updatedAt=stamp))
    else:
        held.body, held.revision, held.updatedBy, held.updatedAt = body, number, user or '', stamp
    record(session, kind, scope, number, action, body if recorded is None else recorded, note, user, stamp)
    return number


def remove(session, kind, scope) -> None:
    """Take the setting for *scope* out of force. Its history stays."""
    held = session.query(PMGPTPolicy).filter_by(kind=kind, scope=scope).first()
    if held is not None:
        session.delete(held)
        session.flush()
