"""The order asset classes are listed in within each category (D240).

A proposal's tables - the implementation screen, the workbook, the deck and
the register's picture of it - list a category's lines by asset class in
this order, and within one asset class in the sleeve's own row order (D201).
The order is one for every implementation type, kept by category: the
sleeve categories, the line Private Equity and Other Private Assets share
under its one name.

The asset classes a category lists are every one its products carry: the
catalogue's products of that category, each SMA mandate's own (D230), and
every product its sleeves hold. Until an admin saves an order it is SEEDED:
by currency (USD, EUR, GBP, CHF, then the rest), then kind (for fixed
income: government, municipal, aggregate, investment grade, short,
inflation-linked, green and social, multi-sector, high yield, emerging
market debt, private credit), then region (the US, global, developed,
Europe, the UK, Japan, Asia, emerging markets), then name. An asset class that turns up after
the order was saved goes at the end of its category's, in the seed's order,
until it is placed. Nothing is written by a read.

Storage: the ``policies`` and ``policyHistory`` tables (sleeveRepo) under the
kind 'assetClassOrder' and the one scope '*', the body {category: [asset
class, ...]}. Every save is a revision with who, when and a note.
"""

from __future__ import annotations

import datetime
import json
import re
import threading

from . import sleeveRepo
from .types import ValidationError

KIND = 'assetClassOrder'
SCOPE = '*'
NOTE_MAX = 240
#: an asset class's name, as a product's is held to
NAME_MAX = 120
LIST_MAX = 500

_CURRENCIES = ('usd', 'eur', 'gbp', 'chf', 'jpy', 'cad', 'aud', 'sgd', 'hkd')
_REGIONS = (('us', 'usa', 'u.s.', 'north america', 'america', 'american'),
            ('global', 'world', 'acwi', 'all country'),
            ('developed', 'intl', 'international', 'eafe', 'ex-us', 'ex us'),
            ('europe', 'european', 'eurozone', 'euro'),
            ('uk', 'united kingdom', 'british', 'britain'),
            ('japan', 'japanese'),
            ('asia', 'asian', 'pacific', 'china', 'chinese'),
            ('emerging', 'em', 'frontier'))
_KINDS = (('government', 'treasury', 'treasuries', 'sovereign', 'gilt', 'gilts', 'agency'),
          ('municipal', 'municipals', 'muni', 'munis'),
          ('aggregate', 'core'),
          ('investment grade', 'ig', 'corporate', 'corporates'),
          ('short duration', 'ultra short', 'short'),
          ('inflation', 'linker', 'linkers', 'tips'),
          ('green', 'social', 'impact', 'sustainable'),
          ('multi-sector', 'multi sector', 'strategic'),
          ('high yield', 'hy'),
          ('em debt', 'emerging market debt', 'emerging markets debt'),
          ('private credit', 'direct lending'))

_lock = threading.Lock()
_cache = None        # (the file's stamp, the catalogue's version, entry)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _text(value) -> str:
    return ' '.join(str(value if value is not None else '').split())


def _rankIn(words, name) -> int:
    """The place of the first group in *words* one of whose words *name*
    holds, whole; past the last where none does."""
    padded = ' ' + re.sub(r'[^a-z0-9.\-]+', ' ', name.lower()) + ' '
    for i, group in enumerate(words):
        if any(' ' + w + ' ' in padded for w in group):
            return i
    return len(words)


def seedKey(name) -> tuple:
    """Where an asset class goes before anyone has placed it."""
    low = _text(name).lower()
    first = low.split(' ')[0] if low else ''
    currency = _CURRENCIES.index(first) if first in _CURRENCIES else len(_CURRENCIES)
    return currency, _rankIn(_KINDS, low), _rankIn(_REGIONS, low), low


def _known(carriers=None) -> dict:
    """{category: [asset class, ...]} - every asset class a category's
    products carry, the catalogue's and its sleeves'. *carriers*, a dict,
    is filled with {(category, asset class lowered): {productId, ...}}."""
    from . import products, rules
    out = {}
    carriers = {} if carriers is None else carriers

    def add(category, assetClass, productId):
        category, assetClass = _text(category), _text(assetClass)
        if not category or not assetClass:
            return
        category = rules.sleeveCategory(category)
        seen = out.setdefault(category, [])
        if assetClass.lower() not in (a.lower() for a in seen):
            seen.append(assetClass)
        carriers.setdefault((category, assetClass.lower()), set()).add(productId)

    def addProduct(category, product):
        add(category, product.get('assetClass'), product.get('productId'))
        for listing in product.get('listings') or []:
            add(category, listing.get('assetClass'), product.get('productId'))

    for product in products.all():
        addProduct(product.get('ownCategory') or product.get('category'), product)
    conn = sleeveRepo.connection()
    try:
        rows = conn.execute('SELECT DISTINCT s.category, p.productId FROM sleeves s '
                            'JOIN sleeveProducts p ON p.sleeveId = s.id '
                            "WHERE s.deletedAt = ''").fetchall()
    finally:
        conn.close()
    for row in rows:
        product = products.get(row['productId'])
        if product:
            addProduct(row['category'], product)
    return out


def _read(conn):
    row = conn.execute('SELECT * FROM policies WHERE kind = ? AND scope = ?', (KIND, SCOPE)).fetchone()
    if row is None:
        return {'saved': {}, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}
    body = json.loads(row['body'])
    saved = {c: [a for a in v if isinstance(a, str)] for c, v in (body.get('categories') or {}).items()
             if isinstance(v, list)}
    return {'saved': saved, 'revision': row['revision'], 'updatedBy': row['updatedBy'],
            'updatedAt': row['updatedAt']}


def _stored() -> dict:
    conn = sleeveRepo.connection()
    try:
        return _read(conn)
    finally:
        conn.close()


def describe() -> dict:
    """What the console is told: each category in the repository's order
    with its asset classes in order - each marked whether an admin placed
    it, and whether any product carries it now - and the revision."""
    from . import products
    global _cache
    stamp = (sleeveRepo.fileStamp(sleeveRepo.dbPath()), products.describeSource().get('revision'))
    with _lock:
        if _cache is not None and _cache[0] == stamp:
            return json.loads(json.dumps(_cache[1]))
    carriers = {}
    stored, known = _stored(), _known(carriers)
    names = list(sleeveRepo.categories())
    names += sorted(c for c in set(known) | set(stored['saved']) if c not in names)
    categories = []
    for name in names:
        carried = {a.lower() for a in known.get(name, [])}
        placed = [a for a in stored['saved'].get(name, [])]
        lower = {a.lower() for a in placed}
        rest = sorted((a for a in known.get(name, []) if a.lower() not in lower), key=seedKey)
        count = lambda a: len(carriers.get((name, a.lower()), ()))
        rows = ([{'name': a, 'placed': True, 'carried': a.lower() in carried, 'products': count(a)} for a in placed]
                + [{'name': a, 'placed': False, 'carried': True, 'products': count(a)} for a in rest])
        if rows:
            categories.append({'category': name, 'assetClasses': rows})
    entry = {'categories': categories, 'revision': stored['revision'],
             'updatedBy': stored['updatedBy'], 'updatedAt': stored['updatedAt'],
             'seeded': not stored['saved']}
    with _lock:
        _cache = (stamp, entry)
    return json.loads(json.dumps(entry))


def orders() -> dict:
    """{category: [asset class, ...]} in order - what the tables sort by,
    and what the page is served."""
    return {c['category']: [a['name'] for a in c['assetClasses']] for c in describe()['categories']}


def sortLines(category, items, key='assetClass', table=None) -> list:
    """*items*, a category's lines, in its asset classes' order, those of one
    asset class in the order they came (the sleeve's, D201); a line whose
    asset class the order does not hold after the rest, as they came."""
    from . import rules
    order = (table if table is not None else orders()).get(rules.sleeveCategory(_text(category)))
    if not order:
        return list(items)
    rank = {a.lower(): i for i, a in enumerate(order)}
    indexed = list(enumerate(items))
    indexed.sort(key=lambda pair: (rank.get(_text(pair[1].get(key)).lower(), len(rank)), pair[0]))
    return [item for _, item in indexed]


def save(categories, base=None, user='', note='') -> dict:
    """Put *categories* - {category: [asset class, ...]} - in force as the
    order, a new revision. *base* the revision the admin started from: one
    saved since is refused. Each category's list must name each asset class
    once; one not listed keeps its seeded place after the listed ones."""
    if not isinstance(categories, dict):
        raise ValidationError('categories', 'Send each category with its asset classes in order.')
    note = _text(note)
    if len(note) > NOTE_MAX:
        raise ValidationError('note', 'Keep the note to {} characters.'.format(NOTE_MAX))
    clean = {}
    for category, names in categories.items():
        category = _text(category)
        if not category or not isinstance(names, list):
            raise ValidationError('categories', 'Each category needs a list of asset classes.')
        if len(names) > LIST_MAX:
            raise ValidationError('categories', '{} lists more than {} asset classes.'.format(category, LIST_MAX))
        seen, row = set(), []
        for name in names:
            name = _text(name)
            if not name or len(name) > NAME_MAX:
                raise ValidationError('categories', 'An asset class in {} has no name, or one over {} '
                                                    'characters.'.format(category, NAME_MAX))
            if name.lower() in seen:
                raise ValidationError('categories', '{} lists {} twice.'.format(category, name))
            seen.add(name.lower())
            row.append(name)
        if row:
            clean[category] = row
    conn = sleeveRepo.connection()
    try:
        with conn:
            now = _read(conn)
            if base is not None and int(base) != now['revision']:
                raise sleeveRepo.StaleError('assetClassOrder', 'Someone saved the asset class order since you '
                                                             'opened it. Reload to see theirs.')
            if clean == now['saved']:
                raise ValidationError('categories', 'That is the order already in force.')
            top = conn.execute('SELECT COALESCE(MAX(revision), 0) FROM policyHistory WHERE kind = ? '
                               'AND scope = ?', (KIND, SCOPE)).fetchone()[0]
            moved = sorted(c for c in set(clean) | set(now['saved']) if clean.get(c) != now['saved'].get(c))
            text = json.dumps({'categories': clean})
            stamp = _now()
            words = note or 'Asset class order: ' + ', '.join(moved)
            conn.execute('INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedBy, updatedAt) '
                         'VALUES (?, ?, ?, ?, ?, ?)', (KIND, SCOPE, text, top + 1, user or '', stamp))
            conn.execute('INSERT INTO policyHistory (kind, scope, revision, action, body, note, actor, at) '
                         'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (KIND, SCOPE, top + 1, 'updated', text, words, user or '', stamp))
    finally:
        conn.close()
    return describe()
