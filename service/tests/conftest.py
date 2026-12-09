"""Session-wide fixtures.

The sleeve repository is a database the service writes (D57). The suite must
never touch the developer's own store, so every test session gets a fresh
file under pytest's temp root, seeded from the packaged extract exactly as a
first run would be. Tests that exercise saves get the same library everyone
else does and leave it behind for the next session to discard.
"""

import os
import tempfile

import pytest

# Before any test module is even imported: a module that reads the
# repository as it loads - the implementation types an admin keeps (D241)
# are read from the file - must read a scratch one, never the developer's
# store, whatever types they have added there. The session's own files
# below take over once it starts.
_COLLECTING = tempfile.mkdtemp(prefix='pt-collect-')
os.environ['SCENARIO_SLEEVES_DB'] = os.path.join(_COLLECTING, 'sleeves.db')
os.environ['SCENARIO_REGISTER_DB'] = os.path.join(_COLLECTING, 'proposals.db')
os.environ['SCENARIO_STORE_DIR'] = os.path.join(_COLLECTING, 'store')


@pytest.fixture(scope='session', autouse=True)
def _isolatedSleeveStore(tmp_path_factory):
    path = tmp_path_factory.mktemp('sleeves') / 'sleeves.db'
    previous = os.environ.get('SCENARIO_SLEEVES_DB')
    os.environ['SCENARIO_SLEEVES_DB'] = str(path)
    # and an isolated proposal register beside it (D69)
    register = tmp_path_factory.mktemp('register') / 'proposals.db'
    previousRegister = os.environ.get('SCENARIO_REGISTER_DB')
    os.environ['SCENARIO_REGISTER_DB'] = str(register)
    yield str(path)
    if previous is None:
        os.environ.pop('SCENARIO_SLEEVES_DB', None)
    else:
        os.environ['SCENARIO_SLEEVES_DB'] = previous
    if previousRegister is None:
        os.environ.pop('SCENARIO_REGISTER_DB', None)
    else:
        os.environ['SCENARIO_REGISTER_DB'] = previousRegister


@pytest.fixture(scope='session', autouse=True)
def _everyChangeTakesTheLock():
    """Every write to a store takes its lock (D303, D308), whatever makes
    it: through the whole session, a statement that changes a row of the
    library or the register must come from a transaction that took the
    store's write lock first - ``dbSession.transaction`` - which is what
    queues two saves and what moves the library's change stamp. A write
    that slipped past it, in any module, fails the test that made it."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    from cyrus_pmg.pmgService.scenario import dbSession

    claim = dbSession._claimWrite

    def claiming(session, store):
        session.connection().info['claimed'] = store
        claim(session, store)

    def check(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip()[:6].upper() not in ('INSERT', 'UPDATE', 'DELETE'):
            return
        ours = {maker.kw['bind'] for maker in list(dbSession._makers.values())}
        if conn.engine in ours and not conn.info.get('claimed'):
            raise AssertionError('a store was changed outside dbSession.transaction: ' + statement[:160])

    dbSession._claimWrite = claiming
    event.listen(Engine, 'before_cursor_execute', check)
    yield
    event.remove(Engine, 'before_cursor_execute', check)
    dbSession._claimWrite = claim
