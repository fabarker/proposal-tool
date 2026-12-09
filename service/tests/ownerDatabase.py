"""A database of someone else's, for the test of the handoff.

What the three handoff settings point at, standing in for a host's own
objects: a session factory with a ``getSession()``, the answer to *are names
quoted?* and the schema the tables are in. The database is one SQLite file -
both stores' tables in it, as a server holds them - named by ``OWNER_DB``.
Names are not quoted, so the tables are written lower-case, and the schema
is SQLite's own name for the file it opened, ``main``.
"""

import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

#: SCENARIO_DB_SCHEMA=ownerDatabase:SCHEMA
SCHEMA = 'main'


def quoted() -> bool:
    """SCENARIO_DB_QUOTE=ownerDatabase:quoted"""
    return False


def engine():
    made = create_engine('sqlite:///' + os.environ['OWNER_DB'], poolclass=NullPool, connect_args={'timeout': 10})

    @event.listens_for(made, 'connect')
    def opened(connection, record):                    # noqa: ARG001 - the event's signature
        connection.isolation_level = None
        connection.execute('PRAGMA foreign_keys = ON')
    return made


class SessionFactory:
    """SCENARIO_DB_SESSION=ownerDatabase:SessionFactory - a class, made once
    and asked for a session for every operation, as a host's own is."""
    made = 0

    def __init__(self):
        type(self).made += 1
        self._maker = sessionmaker(bind=engine(), expire_on_commit=False)

    def getSession(self):
        return self._maker()
