"""Whether a delivered proposal is locked (D272).

Only the proposal itself: the workbook and the deck that Download proposal
delivers together (D123), the one place either is locked. The repository's
own exports - the product file, the sleeve library, mandate codes,
benchmarks, minimums, the registers and the activity - are never locked and
do not read this switch. While the lock is on - as it
starts, and as every proposal was delivered before there was a switch - the
workbook's sheets are protected with their password (D98, D104) and the deck
carries a password to modify and is marked final (D123). With it off, both
are delivered open: no sheet protection, no password, not marked final, every
cell and every slide editable.

One switch, an admin's, in the Repository's header. It is a policy kind in
the repository's ``PMGPTPolicy`` table, one scope, every change a revision in
``PMGPTPolicyHistory`` shown in the Activity tab. It is read when a proposal is
built, so it decides the files downloaded from then on; files already
delivered are as they were.
"""

from __future__ import annotations

import datetime
import json
import threading

from . import dbSession, policyStore
from .types import ValidationError

KIND = 'exportLock'
SCOPE = '*'

_lock = threading.Lock()
_cache = None        # (the library's stamp, entry)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _defaults() -> dict:
    return {'locked': True, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}


def _entryFrom(row) -> dict:
    body = json.loads(row['body'])
    return {'locked': body.get('locked') is not False, 'revision': row['revision'],
            'updatedBy': row['updatedBy'], 'updatedAt': row['updatedAt']}


def _read(session):
    row = policyStore.row(session, KIND, SCOPE)
    return _entryFrom(row) if row is not None else _defaults()


def settings() -> dict:
    """The switch in force, with who set it last. From memory while the
    library has not changed, through a plain read of it as it stands; locked
    when there is no repository to read."""
    global _cache
    stamp = dbSession.changeStamp()
    if stamp is None:
        return _defaults()
    with _lock:
        if _cache is not None and _cache[0] == stamp:
            return dict(_cache[1])
    entry = None
    with dbSession.reading('library') as session:
        if session is not None:
            try:
                entry = _read(session)
            except Exception:                  # noqa: BLE001 - an older file: nothing yet
                entry = None
    if entry is None:
        entry = _defaults()
    with _lock:
        _cache = (stamp, entry)
    return dict(entry)


def locked() -> bool:
    """Whether a proposal built now is delivered locked."""
    return settings()['locked']


def setLocked(lock: bool, user='') -> dict:
    """Lock what is delivered from now on, or deliver it open."""
    if not isinstance(lock, bool):
        raise ValidationError('locked', 'Say whether exports are locked: true or false.')
    with dbSession.transaction('library') as session:
        if _read(session)['locked'] == lock:
            raise ValidationError('settings', 'That is the setting already in force.')
        note = ('Exported workbooks and decks locked' if lock
                else 'Exported workbooks and decks delivered open to editing')
        policyStore.write(session, KIND, SCOPE, json.dumps({'locked': lock}),
                          'enabled' if lock else 'disabled', note, user, _now())
    global _cache
    with _lock:
        _cache = None
    return settings()


def describe() -> dict:
    """What the console is told."""
    return settings()
