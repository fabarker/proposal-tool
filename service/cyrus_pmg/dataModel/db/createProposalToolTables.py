"""Make the Proposal Tool's tables in a database: for the database's owner,
run once before the tool is pointed at it (D309).

From Python, with an Engine, a Connection or a Session:

    from createProposalToolTables import createTables
    createTables(DefaultSessionFactory().getSession())

From a shell, with a database URL, or with none to use the session factory
SCENARIO_DB_SESSION names, as the service does:

    python createProposalToolTables.py ["<database url>"]

The tables come from the tool's own classes (ptModels), so they are exactly
what its code expects, named as its code names them: run this with the
SCENARIO_DB_QUOTE and SCENARIO_DB_SCHEMA settings the service runs with.
Tables and indexes already there are left as they are, so a second run
changes nothing. It records each store's schemaVersion, which the tool
checks when it starts, and loads no data.

One rule is not an ordinary index: a sleeve's type, category, name and label
are unique among live sleeves only, so a deleted sleeve does not hold its
name. Where the database has partial indexes (SQLite, PostgreSQL) the rule
is one; on SAP ASE it is a trigger; on any other database it is left out,
and this says so.
"""

import sys

from sqlalchemy import DDL, create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from cyrus_pmg.dataModel.sqlAlchemyModel import ptModels
from cyrus_pmg.dataModel.sqlAlchemyModel.ptModelBase import LibraryBase, RegisterBase, fromSetting

#: the version of each store these classes make: the sleeve library's and
#: the proposal register's (sleeveRepo and proposalRegister SCHEMA_VERSION)
VERSIONS = ((ptModels.PMGPTRepositoryMeta, '20'), (ptModels.PMGPTRegisterMeta, '17'))

#: the databases that keep the live-edition rule as a partial index
PARTIAL = ('sqlite', 'postgresql')


def _liveEdition():
    """The live-edition index; its name is lower-case where names are not quoted."""
    return next(index for index in ptModels.PMGPTSleeve.__table__.indexes
                if str(index.name).lower().endswith('_liveedition'))


def _aseTrigger(dialect, index):
    """The live-edition rule as an ASE trigger, its names written as the tables' are."""
    table = ptModels.PMGPTSleeve.__table__
    quote = dialect.identifier_preparer
    column = lambda name: quote.quote(table.c[name].name)     # noqa: E731 - a short local spelling
    same = ' and '.join('s.{0} = i.{0}'.format(column(name)) for name in ('variant', 'category', 'name', 'label'))
    return DDL(
        'create trigger {name} on {table} for insert, update as\n'
        'begin\n'
        '    if exists (select 1 from {table} s, inserted i\n'
        "               where i.{deleted} = '' and s.{deleted} = '' and s.{id} <> i.{id} and {same})\n"
        '        rollback trigger with raiserror 20001 '
        "'A live sleeve with this type, category, name and edition already exists'\n"
        'end'.format(name=quote.quote(index.name), table=quote.format_table(table),
                     deleted=column('deletedAt'), id=column('id'), same=same))


def _make(conn, echo) -> None:
    dialect = conn.dialect.name
    table, index = ptModels.PMGPTSleeve.__table__, _liveEdition()
    partial = dialect in PARTIAL
    if not partial:
        # made as a plain unique index it would hold every deleted sleeve's name
        table.indexes.discard(index)
    try:
        for base in (LibraryBase, RegisterBase):
            base.metadata.create_all(conn, checkfirst=True)
    finally:
        table.indexes.add(index)
    if dialect == 'sybase':
        held = conn.execute(text("select 1 from sysobjects where name = :name and type = 'TR'"),
                            {'name': index.name}).first()
        if held is None:
            conn.execute(_aseTrigger(conn.dialect, index))
    elif not partial:
        echo("Not made: {} - {} has no partial index. Keep the rule another way: a live sleeve's variant, "
             'category, name and label are unique where deletedAt is empty.'.format(index.name, dialect))
    for model, version in VERSIONS:
        meta = model.__table__
        if conn.execute(meta.select().where(meta.c.key == 'schemaVersion')).first() is None:
            conn.execute(meta.insert().values(key='schemaVersion', value=version))
    echo('The Proposal Tool tables are ready ({}): {}.'.format(dialect, ', '.join(
        t.name for base in (LibraryBase, RegisterBase) for t in base.metadata.sorted_tables)))


def createTables(bind, echo=print) -> None:
    """Make the tables, indexes and keys the tool needs that *bind* - an
    Engine, a Connection or a Session - does not have yet, record the
    versions, and commit; a Connection already in a transaction is left for
    its caller to commit."""
    if isinstance(bind, Session):
        _make(bind.connection(), echo)
        bind.commit()
    elif isinstance(bind, Engine):
        with bind.begin() as conn:
            _make(conn, echo)
    elif isinstance(bind, Connection):
        if bind.in_transaction():
            _make(bind, echo)
        else:
            with bind.begin():
                _make(bind, echo)
    else:
        raise TypeError('createTables takes an Engine, a Connection or a Session, not {!r}'.format(bind))


def main(argv) -> int:
    if len(argv) > 1:
        sys.stderr.write(__doc__)
        return 2
    if argv:
        createTables(create_engine(argv[0]))
        return 0
    factory = fromSetting('SCENARIO_DB_SESSION')
    if factory is None:
        sys.stderr.write('Give a database URL, or set SCENARIO_DB_SESSION to the session factory, '
                         'written package.module:name.\n')
        return 2
    session = factory.getSession()
    try:
        createTables(session)
    finally:
        session.close()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
