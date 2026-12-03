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
the repository's ``policies`` table, one scope, every change a revision in
``policyHistory`` shown in the Activity tab. It is read when a proposal is
built, so it decides the files downloaded from then on; files already
delivered are as they were.
"""

from __future__ import annotations

import datetime
import json
import threading

from . import sleeveRepo
from .types import ValidationError

KIND = 'exportLock'
SCOPE = '*'

_lock = threading.Lock()
_cache = None        # (the file's stamp, entry)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _defaults() -> dict:
    return {'locked': True, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}


def _entryFrom(row) -> dict:
    body = json.loads(row['body'])
    return {'locked': body.get('locked') is not False, 'revision': row['revision'],
            'updatedBy': row['updatedBy'], 'updatedAt': row['updatedAt']}


def _read(conn):
    row = conn.execute('SELECT * FROM policies WHERE kind = ? AND scope = ?', (KIND, SCOPE)).fetchone()
    return _entryFrom(row) if row is not None else _defaults()


def settings() -> dict:
    """The switch in force, with who set it last. From memory while the file
    has not moved, through a plain read-only connection; locked when there is
    no repository to read."""
    global _cache
    path = sleeveRepo.dbPath()
    stamp = sleeveRepo.fileStamp(path)
    if stamp is None:
        return _defaults()
    with _lock:
        if _cache is not None and _cache[0] == stamp:
            return dict(_cache[1])
    entry = None
    conn = sleeveRepo.readOnly(path)
    if conn is not None:
        try:
            entry = _read(conn)
        except Exception:                      # noqa: BLE001 - an older file: nothing yet
            entry = None
        finally:
            conn.close()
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
    conn = sleeveRepo.connection()
    try:
        with conn:
            if _read(conn)['locked'] == lock:
                raise ValidationError('settings', 'That is the setting already in force.')
            top = conn.execute('SELECT COALESCE(MAX(revision), 0) FROM policyHistory WHERE kind = ? '
                               'AND scope = ?', (KIND, SCOPE)).fetchone()[0]
            text = json.dumps({'locked': lock})
            stamp = _now()
            note = ('Exported workbooks and decks locked' if lock
                    else 'Exported workbooks and decks delivered open to editing')
            conn.execute('INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedBy, '
                         'updatedAt) VALUES (?, ?, ?, ?, ?, ?)',
                         (KIND, SCOPE, text, top + 1, user or '', stamp))
            conn.execute('INSERT INTO policyHistory (kind, scope, revision, action, body, note, actor, '
                         'at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (KIND, SCOPE, top + 1, 'enabled' if lock else 'disabled', text, note,
                          user or '', stamp))
    finally:
        conn.close()
    global _cache
    with _lock:
        _cache = None
    return settings()


def describe() -> dict:
    """What the console is told."""
    return settings()
