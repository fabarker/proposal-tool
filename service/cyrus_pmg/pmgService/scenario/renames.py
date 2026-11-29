"""Implementation types renamed (D235).

An implementation type's name is stored wherever a sleeve, a setting or a
proposal names it - the sleeves and their history, the settings kept beside
them, the proposal register - and a file or a saved scenario may still say
the old one. RENAMED maps each old name to its new one: what is stored is
renamed once per file, and what is read is renamed on the way in, so a
library or a proposal made under the old name carries on under the new.
"""

import json

#: old name -> new name
RENAMED = {'PMG Multi-Asset Portfolio': 'PMG Standard'}

#: the meta key a file records the renames it has had under
_META_KEY = 'typesRenamed'


def current(name):
    """The name an implementation type goes by now: *name*, or what it was
    renamed to."""
    return RENAMED.get(name, name) if isinstance(name, str) else name


def currentText(text):
    """*text* with every old name in it replaced by the new - a stored
    variant naming several types, 'A|B', or a JSON body."""
    if not isinstance(text, str):
        return text
    for old, new in RENAMED.items():
        text = text.replace(old, new)
    return text


def renameStored(conn) -> int:
    """Rename every old name in every text value of every table of *conn*'s
    file, once: the file's meta table records the renames done, so a later
    open only reads that row. Returns how many values changed. Runs inside
    the caller's lock; commits."""
    done = _done(conn)
    if done == sorted(RENAMED.items()):
        return 0
    changed = 0
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    for table in tables:
        columns = [r[1] for r in conn.execute('PRAGMA table_info("{}")'.format(table))
                   if 'TEXT' in str(r[2] or '').upper()]
        for column in columns:
            for old, new in RENAMED.items():
                changed += conn.execute(
                    'UPDATE "{t}" SET "{c}" = replace("{c}", ?, ?) WHERE instr("{c}", ?) > 0'.format(
                        t=table, c=column), (old, new, old)).rowcount
    conn.execute('INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)',
                 (_META_KEY, json.dumps(sorted(RENAMED.items()))))
    conn.commit()
    return changed


def _done(conn):
    try:
        row = conn.execute('SELECT value FROM meta WHERE key = ?', (_META_KEY,)).fetchone()
    except Exception:
        return None
    if not row:
        return None
    try:
        return [tuple(pair) for pair in json.loads(row[0])]
    except ValueError:
        return None
