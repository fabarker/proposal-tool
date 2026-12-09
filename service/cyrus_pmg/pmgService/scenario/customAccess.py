"""Who may enter the custom workflows (D172).

There are two kinds of user: admins and everyone else, the PWAs. The custom
workflows - a custom sleeve on the implementation page (D170) and a custom
portfolio chosen as Custom in the Allocation selector (D171) - are always
open to admins. To PWAs they are open only while an admin has switched them
on, one switch for both, in the Repository's Sleeves tab. It starts off: a
PWA sees neither "Build a custom sleeve…" nor "Custom", and cannot put either
in force. Something an admin built stays on its proposal, shown to a PWA as it
is; changing it is an admin's.

The switch is a policy kind in the repository's ``PMGPTPolicy`` table, one
scope, every change a revision in ``PMGPTPolicyHistory`` shown in the Activity tab.
"""

from __future__ import annotations

import datetime
import json
import threading

from . import dbSession, policyStore
from .types import ValidationError

KIND = 'customAccess'
SCOPE = '*'
ACTIONS = ['enabled', 'disabled']

_lock = threading.Lock()
_cache = None        # (the library's stamp, entry)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _defaults() -> dict:
    return {'pwas': False, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}


def _entryFrom(row) -> dict:
    body = json.loads(row['body'])
    return {'pwas': bool(body.get('pwas')), 'revision': row['revision'],
            'updatedBy': row['updatedBy'], 'updatedAt': row['updatedAt']}


def _read(session):
    row = policyStore.row(session, KIND, SCOPE)
    return _entryFrom(row) if row is not None else _defaults()


def settings() -> dict:
    """The switch in force, with who set it last. From memory while the
    library has not changed, through a plain read of it as it stands."""
    global _cache
    stamp = dbSession.changeStamp()
    with _lock:
        if stamp is not None and _cache is not None and _cache[0] == stamp:
            return dict(_cache[1])
    entry = None
    if stamp is not None:
        with dbSession.reading('library') as session:
            if session is not None:
                try:
                    entry = _read(session)
                except Exception:              # noqa: BLE001 - read again the full way
                    entry = None
    if entry is None:
        with dbSession.transaction('library', write=False) as session:
            stamp = dbSession.changeStamp()
            entry = _read(session)
    with _lock:
        _cache = (stamp, entry)
    return dict(entry)


def pwasMay() -> bool:
    """Whether PWAs may enter the custom workflows."""
    return settings()['pwas']


def may(admin: bool) -> bool:
    """Whether a caller may enter the custom workflows: an admin always."""
    return bool(admin) or pwasMay()


def setPwas(open_: bool, user='') -> dict:
    """Open the custom workflows to PWAs, or close them. A proposal that
    already holds a custom sleeve or portfolio keeps it when they close."""
    if not isinstance(open_, bool):
        raise ValidationError('open', 'Say whether PWAs may: true or false.')
    with dbSession.transaction('library') as session:
        if _read(session)['pwas'] == open_:
            raise ValidationError('settings', 'That is the setting already in force.')
        note = ('Custom sleeves and custom portfolios opened to PWAs' if open_
                else 'Custom sleeves and custom portfolios closed to PWAs')
        policyStore.write(session, KIND, SCOPE, json.dumps({'pwas': open_}),
                          'enabled' if open_ else 'disabled', note, user, _now())
    return settings()


def describe() -> dict:
    """What the console is told."""
    return settings()
