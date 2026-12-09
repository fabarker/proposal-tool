"""What the Proposal Tool's table classes are declared with (D303).

The Proposal Tool keeps tables of its own - the sleeve library, the product
catalogue and the settings beside them, and the proposal register. Their
classes (ptModels.py) are declared as the data layer's other models are: a
decorated class, the table's name through ``_tbl``, the schema in
``__table_args__``, and every column given its physical name and
``quote=_QUOTE_ID``.

The tables have a declarative base of their own, and two of them: where the
tool keeps its own SQLite files the library's ten tables are one file and
the register's four another, and each file is given only its own.
"""

from sqlalchemy import BigInteger, Integer, String, Text, Unicode, UnicodeText
from sqlalchemy.types import TypeDecorator

try:
    from sqlalchemy.orm import declarative_base
except ImportError:                                   # SQLAlchemy 1.3
    from sqlalchemy.ext.declarative import declarative_base

#: whether identifiers are quoted. Quoted, a name keeps the case it is
#: written in; unquoted, a table's name is written lower-case.
_QUOTE_ID = True

#: the schema the tables are in, or None for the database's own
SCHEMA = None

#: the sleeve library, the catalogue and the settings beside them
LibraryBase = declarative_base()
#: the proposal register and its account opening requests
RegisterBase = declarative_base()

#: a row id: 64 bits on a server, and SQLite's own counting INTEGER key
BigIntegerType = BigInteger().with_variant(Integer, 'sqlite')


def _tbl(name):
    """The table (or index) *name* as this database writes it, for
    ``__tablename__`` and foreign keys: as given where identifiers are
    quoted, lower-case where they are not."""
    return name if _QUOTE_ID else name.lower()


def _fk(tableName, columnName):
    """A foreign key's target, with the schema where there is one."""
    target = '{}.{}'.format(_tbl(tableName), columnName)
    return '{}.{}'.format(SCHEMA, target) if SCHEMA else target


def auto_repr(cls):
    """Give *cls* a ``__repr__`` that reads the columns it has loaded - and
    only those, so printing a row never reads the database."""
    def __repr__(self):
        held = ', '.join('{}={!r}'.format(c.key, self.__dict__[c.key])
                         for c in self.__table__.columns if c.key in self.__dict__)
        return '{}({})'.format(type(self).__name__, held)
    cls.__repr__ = __repr__
    return cls


class _Blank(TypeDecorator):
    """A string that may be empty. Some servers cannot store an empty
    string and keep a single space in its place; read back, that space is
    the empty string it stood for, so ``deletedAt == ''`` means the same on
    every database. No value the tool stores is a lone space."""

    def process_result_value(self, value, dialect):
        return '' if value == ' ' else value


class Blank(_Blank):
    impl = String
    cache_ok = True


class BlankUnicode(_Blank):
    impl = Unicode
    cache_ok = True


class BlankText(_Blank):
    impl = Text
    cache_ok = True


class BlankUnicodeText(_Blank):
    impl = UnicodeText
    cache_ok = True
