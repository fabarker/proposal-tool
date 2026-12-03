"""The conditions (D264): what a product needs to be told
before a proposal holds it, and the mandate each answer leads to.

Some products have a mandate for one kind of client and another for the
rest, and nothing the tool knows about a proposal says which applies. A
CONDITION is defined for one product: the question a PWA is
asked, the answers on offer, and for each answer the one of that product's
mandate codes - or, for a fund, of its share classes, by ISIN - a proposal
then holds. Several answers may stand for the same one. The map is the
desk's: a PWA is shown the question and its answers, never what each
stands for.

The question is asked when the product goes into a proposal - a sleeve
holding it attached, the product added to a custom sleeve or a custom
portfolio - and at no other time: a proposal that holds no such product is
asked nothing. It is asked once a product; the answer is kept on the
proposal as the signed-in user and the server's time, may be changed, and
there is no answer nobody gave: the download refuses while a product the
proposal holds waits for one. The register keeps each condition a delivered
proposal answered, with the answer and who gave it.

The answer names a mandate CODE (or a share class). Where that code is run
in several currencies, the rule that has always chosen a listing (D239)
chooses among its rows; a code not run in the proposal's base currency is
held all the same, since the answer has said which mandate applies.

A product has at most one condition. Every answer stands for a mandate the
product has, so a save of the product that would take one away is refused,
naming the condition - but a code or an ISIN that is only renamed carries
the condition with it, in the same write (``keepInStep``). A mandate no
answer stands for is allowed, and said on the product's card.

The admin keeps them on the console's Conditions screen. Every
change is a revision of the whole list, with who, when and an optional note,
and an earlier revision can be put back. A condition is Active or Disabled,
and may be removed; a condition's id, and an answer's within it, is never
given to another.

Storage. The ``policies`` and ``policyHistory`` tables (sleeveRepo, schema 4),
under the kind 'constructionConditions' and the one scope '*'. Until the
first save the list is empty, at revision 0, and nothing is written: a read
never writes.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import threading

from . import sleeveRepo
from .types import ValidationError

KIND = 'constructionConditions'
SCOPE = '*'
WORDS_MAX = 200
HELP_MAX = 300
CONTEXT_MAX = 400   # the lines of context above the question (D265)
LABEL_MAX = 80
NOTE_MAX = 240
MAX_CONDITIONS = 200
MIN_ANSWERS = 2
MAX_ANSWERS = 12

_ID = re.compile(r'^c([1-9][0-9]{0,5})$')
_ANSWER_ID = re.compile(r'^a([1-9][0-9]{0,3})$')


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec='seconds')


def _text(value) -> str:
    return ' '.join(str(value or '').split())


# --------------------------------------------------------------- storage ---

def _row(conn):
    return conn.execute('SELECT * FROM policies WHERE kind = ? AND scope = ?',
                        (KIND, SCOPE)).fetchone()


def _parse(text) -> dict:
    body = json.loads(text) if isinstance(text, str) else (text or {})
    return {'conditions': [dict(q, answers=[dict(a) for a in q.get('answers') or []])
                          for q in body.get('conditions') or []],
            'nextId': int(body.get('nextId') or 1)}


def _empty() -> dict:
    return {'conditions': [], 'nextId': 1}


_lock = threading.Lock()
_cache = None            # (file stamp, the row as read, or None for none)


def _stored(path):
    """The row in force as plain values, read through a plain read-only
    connection and kept against the file's stamp, as the notices are: the
    schema carries the conditions and is read on every change a PWA makes."""
    global _cache
    stamp = sleeveRepo.fileStamp(path)
    if stamp is None:
        return None
    with _lock:
        if _cache is not None and _cache[0] == stamp:
            return _cache[1]
    found = None
    conn = sleeveRepo.readOnly(path)
    if conn is not None:
        try:
            row = _row(conn)
            found = ({k: row[k] for k in ('body', 'revision', 'updatedBy', 'updatedAt')}
                     if row is not None else None)
        except Exception:                      # noqa: BLE001 - an older file: nothing yet
            found = None
        finally:
            conn.close()
    with _lock:
        _cache = (stamp, found)
    return found


def _forget() -> None:
    global _cache
    with _lock:
        _cache = None


def current() -> dict:
    """The list in force: {revision, conditions, nextId, updatedBy,
    updatedAt}, a fresh copy on every call. Revision 0 is the empty list,
    before the first save. A read never writes."""
    path = sleeveRepo.dbPath()
    row = _stored(path) if os.path.exists(path) else None
    if row is not None:
        return dict(_parse(row['body']), revision=row['revision'], updatedBy=row['updatedBy'],
                    updatedAt=row['updatedAt'])
    return dict(_empty(), revision=0, updatedBy='', updatedAt='')


def forProduct(productId, table=None):
    """The Active condition of *productId*, or None. *table* is a list
    read before (``current``), for a caller asking about many products."""
    table = current() if table is None else table
    return next((dict(q) for q in table['conditions']
                 if q['productId'] == productId and q.get('active', True)), None)


# ------------------------------------------------------------ the targets ---

def targetOf(listing, sma) -> str:
    """What an answer may stand for on *listing*: an SMA's mandate code, a
    fund's share class by its ISIN. '' for a listing with neither, which no
    answer can name."""
    return _text((listing or {}).get('code' if sma else 'isin'))


def targetsOf(product) -> list:
    """What the answers to *product*'s condition may stand for, in its
    listings' order: [{value, label}] - each of an SMA's mandate codes once,
    with its name and the currencies it is run in; each of a fund's share
    classes that has an ISIN, with what the class is called."""
    from . import products
    if not product:
        return []
    sma = products.isSma(product)
    out, at = [], {}
    for listing in products.modernise(product).get('listings') or []:
        value = targetOf(listing, sma)
        if not value:
            continue
        key = value.lower()
        if key not in at:
            at[key] = {'value': value, 'name': _text(listing.get('className')), 'currencies': []}
            out.append(at[key])
        ccy = _text(listing.get('issueCurrency')).upper()
        if ccy and ccy not in at[key]['currencies']:
            at[key]['currencies'].append(ccy)
    for t in out:
        bits = [t['value']] + ([t['name']] if t['name'] else []) + (
            [', '.join(t['currencies'])] if t['currencies'] else [])
        t['label'] = ' · '.join(bits)
    return [{'value': t['value'], 'label': t['label']} for t in out]


def _targetIn(product, value):
    """*value* as *product* spells the mandate code or ISIN it names, or
    None when the product has none such."""
    wanted = _text(value).lower()
    return next((t['value'] for t in targetsOf(product) if t['value'].lower() == wanted), None)


# ------------------------------------------------------- what a page sees ---

def served(table=None) -> list:
    """The Active conditions as a page asks them: [{id, productId, words,
    help, context, answers: [{id, label}], revision}] - with nothing of what an
    answer stands for. One whose product has left the catalogue is not
    asked."""
    from . import products
    table = current() if table is None else table
    try:
        live = {p['productId'] for p in products.all()}
    except products.BadCatalogue:
        live = set()
    return [_asked(q, table['revision']) for q in table['conditions']
            if q.get('active', True) and q['productId'] in live]


def _asked(condition, revision) -> dict:
    return {'id': condition['id'], 'productId': condition['productId'], 'words': condition['words'],
            'help': condition.get('help') or '', 'context': condition.get('context') or '', 'revision': revision,
            'answers': [{'id': a['id'], 'label': a['label']} for a in condition['answers']]}


# ------------------------------------------------------------- the record ---

def recordOf(state) -> dict:
    """A scenario's answers: {productId: {condition, answer, label, words, by,
    at, revision}}."""
    return {k: dict(v) for k, v in ((state or {}).get('answers') or {}).items() if isinstance(v, dict)}


def answered(productId, record, table=None):
    """The answer *record* holds for *productId*'s condition as it stands
    now - {condition, answer, label, target, by, at} - or None: no
    condition, none given, or one given to a condition, or with an answer,
    the list no longer has."""
    from . import products
    condition = forProduct(productId, table)
    if condition is None:
        return None
    mine = (record or {}).get(productId) or {}
    if mine.get('condition') != condition['id']:
        return None
    answer = next((a for a in condition['answers'] if a['id'] == mine.get('answer')), None)
    if answer is None:
        return None
    target = _targetIn(products.get(productId), answer.get('target'))
    if target is None:
        return None
    return {'condition': condition['id'], 'words': condition['words'], 'answer': answer['id'],
            'label': answer['label'], 'target': target, 'by': mine.get('by') or '', 'at': mine.get('at') or ''}


def targets(record, table=None) -> dict:
    """{productId: the mandate code or ISIN its answer stands for} for every
    answer in *record* that still holds - what ``products.asHeld`` narrows a
    product's listings by."""
    table = current() if table is None else table
    out = {}
    for productId in (record or {}):
        found = answered(productId, record, table)
        if found is not None:
            out[productId] = found['target']
    return out


def respond(state, productId, answerId, user) -> dict:
    """The scenario's answers after *user* answers *productId*'s question
    with *answerId*. Refused, naming ``condition``, for a product that asks
    nothing or an answer its condition does not offer. An answer already
    given is replaced: it may be changed."""
    condition = forProduct(productId) if isinstance(productId, str) else None
    if condition is None:
        raise ValidationError('condition', 'That product has no condition.')
    answer = next((a for a in condition['answers'] if a['id'] == answerId), None)
    if answer is None:
        raise ValidationError('condition', 'Choose one of the answers to: {}'.format(condition['words']))
    record = recordOf(state)
    record[productId] = {'condition': condition['id'], 'answer': answer['id'], 'label': answer['label'],
                         'words': condition['words'], 'by': user or '', 'at': _now(),
                         'revision': current()['revision']}
    return record


def decorate(product, record, table=None):
    """*product*, as served to a page, saying what it asks and what was
    answered: ``question`` {id, words, help, answers} and ``answer`` {id,
    label, by, at} - or neither, for a product that asks nothing. The
    product it names below a minimum (D192) the same."""
    if not isinstance(product, dict):
        return product
    table = current() if table is None else table
    condition = forProduct(product.get('productId'), table)
    if condition is not None:
        product['question'] = _asked(condition, table['revision'])
        found = answered(product['productId'], record, table)
        product['answer'] = ({'id': found['answer'], 'label': found['label'], 'by': found['by'],
                              'at': found['at']} if found else None)
    if isinstance(product.get('alternative'), dict):
        decorate(product['alternative'], record, table)
    return product


def raisedByModel(model, record, table=None) -> list:
    """The conditions the lines of an implemented model come under, each
    once, in the model's order: [{productId, name, condition, words, answer, label,
    by, at}] - *answer* None where the proposal has yet to say."""
    table = current() if table is None else table
    out, seen = [], set()
    for group in (model or {}).get('groups') or []:
        for item in group.get('items') or []:
            pid = item.get('productId')
            if pid in seen:
                continue
            condition = forProduct(pid, table)
            if condition is None:
                continue
            seen.add(pid)
            found = answered(pid, record, table) or {}
            out.append({'productId': pid, 'name': item.get('name') or pid, 'condition': condition['id'],
                        'words': condition['words'], 'answer': found.get('answer'),
                        'label': found.get('label') or '', 'by': found.get('by') or '',
                        'at': found.get('at') or ''})
    return out


def unanswered(raised) -> list:
    return [r for r in raised if not r.get('answer')]


# ------------------------------------------------------------ validation ---

def vocabulary() -> list:
    """The products a condition may be defined for, with what an answer may
    stand for on each: [{id, name, vehicle, sma, targets: [{value, label}]}],
    in the catalogue's order."""
    from . import products
    try:
        live = products.entries()
    except products.BadCatalogue:
        return []
    return [{'id': p['productId'], 'name': p['name'], 'vehicle': p.get('vehicle') or '',
             'sma': products.isSma(p), 'targets': targetsOf(p)} for p in live]


def normalise(body, previous, catalogue) -> dict:
    """The canonical list, or a ValidationError naming ``conditions``.
    *catalogue* is ``vocabulary`` as read before the write began."""
    if not isinstance(body, dict) or not isinstance(body.get('conditions'), (list, tuple)):
        raise ValidationError('conditions', 'Send the conditions as a list.')
    given = body['conditions']
    if len(given) > MAX_CONDITIONS:
        raise ValidationError('conditions', 'Keep to {} conditions.'.format(MAX_CONDITIONS))
    products = {p['id']: p for p in catalogue}
    before = {q['id']: q for q in previous['conditions']}
    nextId = previous['nextId']
    for q in previous['conditions']:
        m = _ID.match(q['id'])
        if m:
            nextId = max(nextId, int(m.group(1)) + 1)
    out, seen, asked = [], set(), {}
    for position, raw in enumerate(given, start=1):
        if not isinstance(raw, dict):
            raise ValidationError('conditions', 'Item {} is not a condition.'.format(position))
        qid = str(raw.get('id') or '').strip()
        if qid and qid not in before:
            raise ValidationError('conditions', 'There is no condition {!r} to change.'.format(qid))
        if not qid:
            qid = 'c{}'.format(nextId)
            nextId += 1
        if qid in seen:
            raise ValidationError('conditions', 'Condition {} appears twice.'.format(position))
        seen.add(qid)
        productId = str(raw.get('productId') or '').strip()
        product = products.get(productId)
        was = before.get(qid)
        if not productId:
            raise ValidationError('conditions', 'Condition {}: choose the product it is for.'.format(position))
        if product is None and not (was and was['productId'] == productId and _same(was, raw)):
            raise ValidationError('conditions', 'Condition {}: there is no product {!r} in the '
                                               'catalogue.'.format(position, productId))
        name = product['name'] if product else productId
        if productId in asked:
            raise ValidationError('conditions', '{} already has a condition: a product has one, whose '
                                               'answers say everything it turns on.'.format(name))
        asked[productId] = qid
        if product is None:
            # a condition whose product has been withdrawn, left as it is
            out.append(dict(was, answers=[dict(a) for a in was['answers']]))
            continue
        words = _text(raw.get('words'))
        if not words:
            raise ValidationError('conditions', '{}: give the question, as the PWA reads it.'.format(name))
        if len(words) > WORDS_MAX:
            raise ValidationError('conditions', 'Keep the question for {} to {} characters.'.format(
                name, WORDS_MAX))
        note = _text(raw.get('help'))
        if len(note) > HELP_MAX:
            raise ValidationError('conditions', 'Keep the line of help for {} to {} characters.'.format(
                name, HELP_MAX))
        context = _text(raw.get('context'))
        if len(context) > CONTEXT_MAX:
            raise ValidationError('conditions', 'Keep the context for {} to {} characters.'.format(
                name, CONTEXT_MAX))
        out.append({'id': qid, 'productId': productId, 'active': raw.get('active', True) is not False,
                    'words': words, 'help': note, 'context': context,
                    **_answers(raw.get('answers'), was, product, name)})
    return {'conditions': out, 'nextId': nextId}


def _same(was, raw) -> bool:
    """Whether a condition sent back says what it said: one whose product has
    left the catalogue may stay in the list, untouched."""
    return (_text(raw.get('words')) == was['words'] and _text(raw.get('help')) == (was.get('help') or '')
            and _text(raw.get('context')) == (was.get('context') or '')
            and (raw.get('active', True) is not False) == bool(was.get('active', True))
            and [(_text(a.get('label')), _text(a.get('target'))) for a in raw.get('answers') or []
                 if isinstance(a, dict)] == [(a['label'], a['target']) for a in was['answers']])


def _answers(given, was, product, name) -> dict:
    """{answers, nextAnswer}: each answer with an id of its own in the
    condition, never given to another, and the mandate it stands for as the
    product spells it."""
    if not isinstance(given, (list, tuple)):
        raise ValidationError('conditions', '{}: give the answers as a list.'.format(name))
    if len(given) < MIN_ANSWERS:
        raise ValidationError('conditions', '{}: a condition needs at least {} answers.'.format(
            name, MIN_ANSWERS))
    if len(given) > MAX_ANSWERS:
        raise ValidationError('conditions', '{}: keep to {} answers.'.format(name, MAX_ANSWERS))
    held = {a['id'] for a in (was or {}).get('answers') or []}
    nextAnswer = int((was or {}).get('nextAnswer') or 1)
    for a in (was or {}).get('answers') or []:
        m = _ANSWER_ID.match(a['id'])
        if m:
            nextAnswer = max(nextAnswer, int(m.group(1)) + 1)
    offered = {t['value'].lower(): t['value'] for t in product['targets']}
    what = 'mandate code' if product['sma'] else 'share class'
    out, seen, labels = [], set(), set()
    for raw in given:
        if not isinstance(raw, dict):
            raise ValidationError('conditions', '{}: an answer is not an answer.'.format(name))
        aid = str(raw.get('id') or '').strip()
        if aid and aid not in held:
            raise ValidationError('conditions', '{}: there is no answer {!r} to change.'.format(name, aid))
        if not aid:
            aid = 'a{}'.format(nextAnswer)
            nextAnswer += 1
        if aid in seen:
            raise ValidationError('conditions', '{}: an answer appears twice.'.format(name))
        seen.add(aid)
        label = _text(raw.get('label'))
        if not label:
            raise ValidationError('conditions', '{}: every answer needs its words.'.format(name))
        if len(label) > LABEL_MAX:
            raise ValidationError('conditions', '{}: keep an answer to {} characters.'.format(name, LABEL_MAX))
        if label.lower() in labels:
            raise ValidationError('conditions', '{}: two answers say {}.'.format(name, label))
        labels.add(label.lower())
        target = _text(raw.get('target'))
        if not target:
            raise ValidationError('conditions', '{}: say which {} the answer {} stands for.'.format(
                name, what, label))
        if target.lower() not in offered:
            raise ValidationError(
                'conditions', '{} has no {} {}: the answer {} must stand for one of {}.'.format(
                    name, what, target, label,
                    ', '.join(t['value'] for t in product['targets']) or 'its own, and it has none yet'))
        out.append({'id': aid, 'label': label, 'target': offered[target.lower()]})
    return {'answers': out, 'nextAnswer': nextAnswer}


# ------------------------------------------------------------ the record ---

def _note(note) -> str:
    if note is not None and not isinstance(note, str):
        raise ValidationError('note', 'A note is words.')
    note = ' '.join((note or '').split())
    if len(note) > NOTE_MAX:
        raise ValidationError('note', 'Keep the note to {} characters.'.format(NOTE_MAX))
    return note


def _write(conn, body, action, note, user, stamp=None) -> None:
    top = conn.execute('SELECT COALESCE(MAX(revision), 0) FROM policyHistory WHERE kind = ? '
                       'AND scope = ?', (KIND, SCOPE)).fetchone()[0]
    revision = top + 1
    text = json.dumps(body)
    stamp = stamp or _now()
    conn.execute('INSERT OR REPLACE INTO policies (kind, scope, body, revision, updatedBy, '
                 'updatedAt) VALUES (?, ?, ?, ?, ?, ?)',
                 (KIND, SCOPE, text, revision, user or '', stamp))
    conn.execute('INSERT INTO policyHistory (kind, scope, revision, action, body, note, actor, at) '
                 'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                 (KIND, SCOPE, revision, action, text, note, user or '', stamp))


def _refuseStale(conn, base) -> None:
    if base is None:
        return
    try:
        base = int(base)
    except (TypeError, ValueError):
        raise ValidationError('base', 'The revision the change was made against is a number.')
    row = _row(conn)
    now = row['revision'] if row is not None else 0
    if now != base:
        raise sleeveRepo.StaleError(
            'base', 'The conditions were changed by {} since you opened them. Reload to see the '
            'change.'.format((row['updatedBy'] if row is not None else '') or 'someone'))


def _previous(conn) -> dict:
    existing = _row(conn)
    return _parse(existing['body']) if existing is not None else _empty()


def save(body, note='', user='', base=None) -> dict:
    """Put a new list in force: {conditions: [{id?, productId, active, words,
    help, answers: [{id?, label, target}]}]}. A condition without an id is
    new; one the list leaves out is removed, and stays in the history.
    Refused, naming the field, when the list is invalid, someone saved in
    between (*base*) or nothing would change."""
    note = _note(note)
    catalogue = vocabulary()
    conn = sleeveRepo.connection()
    try:
        conn.commit()
        conn.execute('BEGIN IMMEDIATE')
        try:
            _refuseStale(conn, base)
            previous = _previous(conn)
            cleaned = normalise(body, previous, catalogue)
            if cleaned['conditions'] == previous['conditions']:
                raise ValidationError('conditions', 'Those are the conditions already in force.')
            _write(conn, cleaned, 'updated', note, user)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return current()
    finally:
        conn.close()
        _forget()


def _names(catalogue=None) -> dict:
    return {p['id']: p['name'] for p in (vocabulary() if catalogue is None else catalogue)}


def _changes(before, after, names) -> list:
    """What moved between two revisions, in the words the console shows."""
    had = {q['id']: q for q in (before or _empty())['conditions']}
    out, kept = [], set()
    for q in after['conditions']:
        old = had.get(q['id'])
        kept.add(q['id'])
        name = names.get(q['productId'], q['productId'])
        if old is None:
            out.append('Added the condition for {}'.format(name))
            continue
        if old.get('active', True) != q.get('active', True):
            out.append('{}: {}'.format(name, 'made active' if q.get('active', True) else 'disabled'))
        if (old['words'], old.get('help') or '', old.get('context') or '') != (
                q['words'], q.get('help') or '', q.get('context') or ''):
            out.append('{}: words changed'.format(name))
        was = {a['id']: a for a in old['answers']}
        now = {a['id']: a for a in q['answers']}
        for aid, a in now.items():
            if aid not in was:
                out.append('{}: answer {} added, for {}'.format(name, a['label'], a['target']))
            else:
                if was[aid]['label'] != a['label']:
                    out.append('{}: answer {} now reads {}'.format(name, was[aid]['label'], a['label']))
                if was[aid]['target'] != a['target']:
                    out.append('{}: answer {} now stands for {}, was {}'.format(
                        name, a['label'], a['target'], was[aid]['target']))
        for aid, a in was.items():
            if aid not in now:
                out.append('{}: answer {} removed'.format(name, a['label']))
        if [a['id'] for a in old['answers'] if a['id'] in now] != [a['id'] for a in q['answers'] if a['id'] in was]:
            out.append('{}: answers put in another order'.format(name))
    for q in (before or _empty())['conditions']:
        if q['id'] not in kept:
            out.append('Removed the condition for {}'.format(names.get(q['productId'], q['productId'])))
    return out


def history() -> list:
    """Every revision, newest first, each with what it changed."""
    names = _names()
    conn = sleeveRepo.connection()
    try:
        rows = conn.execute('SELECT * FROM policyHistory WHERE kind = ? AND scope = ? '
                            'ORDER BY revision', (KIND, SCOPE)).fetchall()
    finally:
        conn.close()
    out, previous = [], _empty() if rows else None
    top = rows[-1]['revision'] if rows else None
    for r in rows:
        body = _parse(r['body'])
        out.append(dict(body, revision=r['revision'], action=r['action'], note=r['note'],
                        actor=r['actor'], at=r['at'], changes=_changes(previous, body, names),
                        current=r['revision'] == top))
        previous = body
    return list(reversed(out))


def revert(revision, note='', user='', base=None) -> dict:
    """Put an earlier revision's list back in force, as a new revision -
    checked again, since the products' mandates may have moved since. An id
    is still never given to another."""
    note = _note(note)
    catalogue = vocabulary()
    conn = sleeveRepo.connection()
    try:
        conn.commit()
        conn.execute('BEGIN IMMEDIATE')
        try:
            _refuseStale(conn, base)
            try:
                number = int(revision)
            except (TypeError, ValueError):
                raise ValidationError('revision', 'Name the revision by its number.')
            row = conn.execute('SELECT * FROM policyHistory WHERE kind = ? AND scope = ? AND '
                               'revision = ?', (KIND, SCOPE, number)).fetchone()
            if row is None:
                raise ValidationError('revision', 'There is no revision {} of the conditions.'.format(number))
            previous = _previous(conn)
            wanted = _parse(row['body'])
            # a condition, or an answer, removed since may come back with its own id
            held = {q['id']: q for q in previous['conditions']}
            known = dict(previous, conditions=[
                dict(held[q['id']], answers=held[q['id']]['answers'] + [
                    a for a in q['answers'] if a['id'] not in {x['id'] for x in held[q['id']]['answers']}])
                if q['id'] in held else q for q in wanted['conditions']] + [
                    q for q in previous['conditions'] if q['id'] not in {w['id'] for w in wanted['conditions']}])
            cleaned = normalise(wanted, known, catalogue)
            cleaned['nextId'] = max(cleaned['nextId'], previous['nextId'])
            # an answer's id is never given to another, whatever revision the
            # condition comes back from: the highest any revision reached
            reached = {}
            for past in conn.execute('SELECT body FROM policyHistory WHERE kind = ? AND scope = ?',
                                     (KIND, SCOPE)):
                for q in _parse(past['body'])['conditions']:
                    reached[q['id']] = max(reached.get(q['id'], 1), int(q.get('nextAnswer') or 1))
            for q in cleaned['conditions']:
                q['nextAnswer'] = max(q['nextAnswer'], reached.get(q['id'], 1))
            if cleaned['conditions'] == previous['conditions']:
                raise ValidationError('revision', 'Those conditions are already in force.')
            _write(conn, cleaned, 'reverted', note or 'Restored revision {}'.format(number), user)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return current()
    finally:
        conn.close()
        _forget()


def describe() -> dict:
    """Everything the console's Conditions screen shows: the list
    in force with what each answer stands for, and the products a condition may be
    defined for, each with its mandate codes or share classes."""
    return dict(current(), products=vocabulary(), wordsMax=WORDS_MAX, helpMax=HELP_MAX, contextMax=CONTEXT_MAX,
                labelMax=LABEL_MAX, noteMax=NOTE_MAX, minAnswers=MIN_ANSWERS, maxAnswers=MAX_ANSWERS,
                maxConditions=MAX_CONDITIONS)


# ------------------------------------------- kept in step with the product ---

def keepInStep(conn, before, after, user, stamp, write=True) -> list:
    """Called inside a product's own save, on its connection, with the
    product as it stood and as it is about to be stored: the product's
    condition must still have a mandate for every answer. One whose code or
    ISIN was only renamed carries the condition with it, as a revision of the
    list in the same write, and the changes are returned in words. One taken
    away refuses the save, naming the condition. Without *write* nothing is
    stored: the check a preview makes."""
    from . import products
    if not before or not after:
        return []
    table = _previous(conn)
    condition = next((q for q in table['conditions'] if q['productId'] == after.get('productId')), None)
    if condition is None:
        return []
    sma = products.isSma(after)
    was = products.modernise(before).get('listings') or []
    now = products.modernise(after).get('listings') or []
    still = {targetOf(l, sma).lower(): targetOf(l, sma) for l in now if targetOf(l, sma)}
    had = {targetOf(l, products.isSma(before)).lower() for l in was}
    what = 'mandate code' if sma else 'share class'
    moved = {}
    for answer in condition['answers']:
        key = answer['target'].lower()
        if key in still or key in moved:
            continue
        # renamed: every listing that carried it is paired with one that
        # carries one new name, and no listing still carries the old
        pairs, _gone, _came = products._pairListings(was, now, sma)
        named = {targetOf(b, sma) for a, b in pairs
                 if targetOf(a, products.isSma(before)).lower() == key}
        named.discard('')
        if len(named) == 1 and next(iter(named)).lower() not in had:
            moved[key] = next(iter(named))
            continue
        raise ValidationError(
            'listings', 'The {} {} is what the answer {} stands for in this product\'s construction '
            'condition ({}). Change it on the Conditions screen first, or keep the {}.'.format(
                what, answer['target'], answer['label'], condition['words'], what))
    if not moved:
        return []
    said = []
    for answer in condition['answers']:
        new = moved.get(answer['target'].lower())
        if new is not None:
            said.append('{} renamed {}'.format(answer['target'], new))
            answer['target'] = new
    said = list(dict.fromkeys(said))
    if write:
        _write(conn, table, 'updated', '{} of {}: {}'.format(
            what.capitalize(), after.get('name') or after.get('productId'), '; '.join(said)), user, stamp)
    return said
