"""D272: Lock exported content.

One admin switch in the Repository's header. On - as it starts - a download's
workbook has every sheet protected and its deck carries a password to modify
and is marked final, as every download was (D98, D123). Off, both are
delivered open: no protection, no password, not final. Each change is a
revision on the record, shown in the Activity tab, and the page's export card
says which.
"""
import io
import os
import zipfile

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from cyrus_pmg.pmgService import dashboardRouter
from cyrus_pmg.pmgService.scenario import exportLock, repositoryFeed, sleeveRepo
from cyrus_pmg.pmgService.scenario.types import ValidationError

HERE = os.path.dirname(os.path.abspath(__file__))
JS = os.path.join(HERE, '..', '..', 'generator', 'js')


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    sleeveRepo.describe()
    yield tmp_path


def _caller(kerberos='alice'):
    from cyrus_pmg.pmgService.core import accessControl
    return accessControl.UserData(kerberos, accessControl._rolesFor(kerberos))


def _js(name):
    with open(os.path.join(JS, name), encoding='utf-8') as fh:
        return fh.read()


def _deckLocks(deck: bytes):
    with zipfile.ZipFile(io.BytesIO(deck)) as z:
        presentation = z.read('ppt/presentation.xml').decode('utf-8')
        custom = z.read('docProps/custom.xml').decode('utf-8') if 'docProps/custom.xml' in z.namelist() else ''
    final = Presentation(io.BytesIO(deck)).core_properties.content_status == 'Final'
    return ('p:modifyVerifier' in presentation, '_MarkAsFinal' in custom, final)


def test_it_starts_locked_and_each_change_is_on_the_record(store):
    assert exportLock.describe() == {'locked': True, 'revision': 0, 'updatedBy': '', 'updatedAt': ''}
    assert exportLock.locked()
    got = dashboardRouter.setExportLock({'locked': False}, caller=_caller())
    assert got['exportLock']['locked'] is False and got['exportLock']['updatedBy'] == 'alice'
    assert not exportLock.locked()
    with pytest.raises(ValidationError, match='already in force'):
        exportLock.setLocked(False, user='bob')
    with pytest.raises(ValidationError, match='true or false'):
        exportLock.setLocked('no', user='bob')
    exportLock.setLocked(True, user='bob')
    assert exportLock.locked() and exportLock.describe()['revision'] == 2
    # the console and the page are told
    assert dashboardRouter.getRepository(caller=_caller())['exportLock']['locked'] is True
    # the Activity tab shows both changes
    feed = repositoryFeed.activity(areas=['exportLock'], limit=10)
    mine = [e for e in feed['entries'] if e['area'] == 'exportLock']
    assert [e['action'] for e in mine] == ['enabled', 'disabled'], 'newest first'
    assert {e['changes'][0] for e in mine} == {'Exported workbooks and decks locked',
                                              'Exported workbooks and decks delivered open to editing'}
    assert repositoryFeed.AREA_LABELS['exportLock'] == 'Locking of exports'


def test_off_the_workbook_and_the_deck_are_delivered_open(store):
    from test_scenario_backend import _builtWorkbook
    from test_deck import _deck
    book = load_workbook(io.BytesIO(_builtWorkbook()))
    assert all(book[name].protection.sheet for name in book.sheetnames), 'locked, as it starts'
    assert _deckLocks(_deck()) == (True, True, True)
    exportLock.setLocked(False, user='alice')
    book = load_workbook(io.BytesIO(_builtWorkbook()))
    assert not any(book[name].protection.sheet for name in book.sheetnames)
    assert _deckLocks(_deck()) == (False, False, False), 'no password, not marked final'


def test_the_header_carries_the_switch_and_the_export_card_says_which():
    repo, core, impl = _js('repository.js'), _js('core.js'), _js('implementation.js')
    assert "header += exportLockHtml(d)\n      + '<span class=\"repo-src\">Catalogue last edited '" in repo
    assert "'Lock exported content: <b>' + (on ? 'On' : 'Off') + '</b>" in repo
    assert "api('POST', '/scenario/repository/export-lock', { locked: lock })" in repo
    assert "if (ds.exportlock !== undefined) { setExportLock(ds.to === '1'); return; }" in repo
    assert "exportLocked: function () { return opt('options.exportLocked', true) !== false; }," in core
    assert "(App.exportLocked() ? 'both protected.' : 'both open to editing.')" in impl


def test_only_the_download_proposal_files_are_ever_locked():
    """The switch touches the proposal alone: the workbook and the deck are
    locked in their writers and nowhere else, those writers are reached only
    by Download proposal, and no other export reads the switch."""
    import glob
    import re
    root = os.path.join(HERE, '..', 'cyrus_pmg', 'pmgService')
    sources = {os.path.relpath(p, root): open(p, encoding='utf-8').read()
               for p in glob.glob(os.path.join(root, '*.py')) + glob.glob(os.path.join(root, 'scenario', '*.py'))}
    lockers = {name for name, text in sources.items()
               if re.search(r'protectSheet\(sheet\)|_protectDeck\(presentation\)', text)}
    assert lockers == {'scenario/workbook.py', 'scenario/pptWriter.py'}
    readers = {name for name, text in sources.items() if re.search(r'exportLock\.locked\(\)|_exportLock\.locked\(\)', text)}
    assert readers == {'scenario/workbook.py', 'scenario/pptWriter.py', 'dashboardRouter.py'}
    router = sources['dashboardRouter.py']
    assert router.count('port.build_export(') == 1 and router.count('port.build_export_deck(') == 1
    export = router[router.index("@router.post('/scenario/{scenarioId}/export')"):]
    export = export[:export.index('\n@router.', 10)] if '\n@router.' in export[10:] else export
    assert 'port.build_export(' in export and 'port.build_export_deck(' in export, 'Download proposal alone'
