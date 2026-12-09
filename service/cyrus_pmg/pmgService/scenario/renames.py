"""Implementation types renamed (D235, D287).

An implementation type's name is stored wherever a sleeve, a setting or a
proposal names it - the sleeves and their history, the settings kept beside
them, the proposal register - and a file or a saved scenario may still say
the old one. RENAMED maps each old name to its new one: what is stored is
renamed once per store, and what is read is renamed on the way in, so a
library or a proposal made under the old name carries on under the new.

An admin renames a type in the repository too (D287,
``implementationTypes.rename``): what is stored is renamed then and there,
and the old name is kept with the types, so ``current`` reads it as the new
one in whatever still says it - a sleeve file, a saved scenario.
"""

import json

from sqlalchemy import String, and_

from . import dbSession

#: old name -> new name
RENAMED = {'PMG Multi-Asset Portfolio': 'PMG Standard'}

#: the meta key a store records the renames it has had under
_META_KEY = 'typesRenamed'


def _renamedHere() -> dict:
    """The types renamed in the repository (D287): old name -> new."""
    try:
        from . import implementationTypes
        return implementationTypes.renamed()
    except Exception:                      # noqa: BLE001 - no repository to read: none
        return {}


def current(name):
    """The name an implementation type goes by now: *name*, or what it was
    renamed to - in the code (D235) or in the repository (D287)."""
    if not isinstance(name, str):
        return name
    name = RENAMED.get(name, name)
    return _renamedHere().get(name, name)


def inTypes(text, old, new):
    """*text* with *old* replaced by *new* wherever it stands as a whole
    type: the whole text, or one of the parts a ``|`` separates - a shared
    sleeve's 'A|B', a mandate code cell's 'type|form|risk|currency|hedging'.
    A name that merely contains it, a sleeve's 'Funds US Onshore', is left
    alone."""
    if not isinstance(text, str) or old not in text:
        return text
    return '|'.join(new if part == old else part for part in text.split('|'))


def currentText(text):
    """*text* with every old name in it replaced by the new - a stored
    variant naming several types, 'A|B', or a JSON body."""
    if not isinstance(text, str):
        return text
    for old, new in RENAMED.items():
        text = text.replace(old, new)
    return text


def renamesDone(session, metaModel) -> bool:
    """Whether the store *session* is on has had every rename there is."""
    return _done(session, metaModel) == sorted(RENAMED.items())


def renameStored(session, base, metaModel) -> int:
    """Rename every old name in every text value of every table of *base*,
    once: the store's meta table (*metaModel*) records the renames done, so
    a later start only reads that row. Each value is read, changed and
    written back through its table. Returns how many values changed. Runs
    in the caller's change, holding its write lock."""
    if renamesDone(session, metaModel):
        return 0
    changed = 0
    for table in base.metadata.sorted_tables:
        key = list(table.primary_key.columns)
        for column in table.columns:
            if not isinstance(getattr(column.type, 'impl', column.type), String):
                continue
            for old, new in RENAMED.items():
                found = session.query(*(key + [column])).filter(column.contains(old, autoescape=True)).all()
                for row in found:
                    value = row[-1]
                    if old not in value:
                        continue                   # found without regard to case
                    session.execute(table.update().where(and_(*[k == v for k, v in zip(key, row)])).values(
                        {column: value.replace(old, new)}))
                    changed += 1
    dbSession.setMeta(session, metaModel, _META_KEY, json.dumps(sorted(RENAMED.items())))
    return changed


def _done(session, metaModel):
    held = dbSession.metaValue(session, metaModel, _META_KEY, None)
    if not held:
        return None
    try:
        return [tuple(pair) for pair in json.loads(held)]
    except ValueError:
        return None
