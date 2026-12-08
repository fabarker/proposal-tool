"""The seed files (D295): the repository written out as the files a new
install starts from, and a new install started from them.

The test that matters is the round trip: change a repository the ways an
admin does, write its seed files, open a brand new repository from those
files alone, and find the same repository - settings, catalogue, fee card,
sleeves, rules and the sleeves switched off. A type that only the settings
file holds is the hard case, because a sleeve under it is checked against the
types before the library is filled.
"""

import json
import os

import pytest

from cyrus_pmg.pmgService import dashboardRouter
from cyrus_pmg.pmgService.scenario import (customAccess, exportLock, feeCard, fees,
                                           implementationTypes, products, seedFiles, sleeveRepo)

A_PRODUCT = 'gs-us-corporate-bond-fund'
ANOTHER = 'ashfield-global-credit-fund'
NEW_TYPE = 'Seed Round Trip'


def _policies():
    conn = sleeveRepo.connection()
    try:
        return {(r['kind'], r['scope']): json.loads(r['body'])
                for r in conn.execute('SELECT kind, scope, body FROM policies')
                if r['kind'] != 'feeCard'}
    finally:
        conn.close()


def _switchedOff():
    conn = sleeveRepo.connection()
    try:
        return sorted((sleeveRepo.fileTypes(r['variant']), r['category'], r['name'], r['label'])
                      for r in conn.execute("SELECT * FROM sleeves WHERE deletedAt = '' "
                                            "AND disabledAt != ''"))
    finally:
        conn.close()


def _picture():
    """Everything a seed carries, as comparable values."""
    return {'settings': _policies(), 'off': _switchedOff(),
            'catalogue': products.exportRows(), 'card': feeCard.exportRows(),
            'sleeves': sorted(map(tuple, sleeveRepo.exportRows())),
            'rules': sorted(map(tuple, sleeveRepo.exportRuleRows()))}


@pytest.fixture
def twoStores(tmp_path, monkeypatch):
    """A scratch repository to change, seed files written to the scratch
    folder, and the switch to a second, brand new repository read from
    them. The session's own store is put back, and its types read again,
    afterwards."""
    for name in ('SCENARIO_FEES_SOURCE', 'SCENARIO_PRODUCTS_SOURCE', 'SCENARIO_SLEEVES_SEED',
                 'SCENARIO_SLEEVES_RULES', 'SCENARIO_SETTINGS_SEED'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'first.db'))
    sleeveRepo.connection().close()           # seeded from the packaged files

    seeds = tmp_path / 'project'
    (seeds / 'resources').mkdir(parents=True)

    def writeThere():
        monkeypatch.setattr(seedFiles, '_ROOT', str(seeds))
        monkeypatch.setattr(fees, '_DEFAULT_RATES', str(seeds / 'resources' / 'feeRates.csv'))
        monkeypatch.setattr(products, '_DEFAULT', str(seeds / 'resources' / 'products.csv'))
        monkeypatch.setattr(sleeveRepo, '_DEFAULT_SEED', str(seeds / 'resources' / 'sleeves.csv'))
        return seedFiles.write()

    def openSecond():
        monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'second.db'))
        sleeveRepo.connection().close()

    yield writeThere, openSecond
    monkeypatch.undo()
    implementationTypes.sync(force=True)


def test_a_new_install_from_the_seed_files_is_the_repository_they_were_written_from(twoStores):
    writeThere, openSecond = twoStores
    # what an admin changes: a type of their own with a sleeve under it,
    # two switches, a sleeve switched off
    held = implementationTypes.entries()
    implementationTypes.save(held + [{'name': NEW_TYPE, 'allocations': list(held[0]['allocations'])}],
                             user='alice')
    made = sleeveRepo.createSleeve(NEW_TYPE, 'Public Equity', 'Only Here',
                                   [{'productId': A_PRODUCT, 'weight': 0.5},
                                    {'productId': ANOTHER, 'weight': 0.5}], user='alice')
    exportLock.setLocked(False, user='alice')
    customAccess.setPwas(True, user='alice')
    conn = sleeveRepo.connection()
    try:
        switchable = conn.execute(
            "SELECT id FROM sleeves WHERE deletedAt = '' AND category = 'Public Equity' "
            "AND id != ? ORDER BY id LIMIT 1", (made['id'],)).fetchone()['id']
    finally:
        conn.close()
    sleeveRepo.setOffered(switchable, False, user='alice')
    before = _picture()
    assert before['off'] and NEW_TYPE in json.dumps(list(before['settings'].values()))

    written = writeThere()

    assert [f['what'] for f in written['files']] == ['fee card', 'catalogue', 'sleeves', 'rules', 'settings']
    assert [f['path'] for f in written['files']] == [
        'resources/feeRates.csv', 'resources/products.csv', 'resources/sleeves.csv',
        'resources/sleeveRules.csv', 'resources/repositorySettings.json']
    assert written['switchedOff'] == 1

    openSecond()
    after = _picture()
    assert after == before
    assert implementationTypes.names()[-1] == NEW_TYPE


def test_the_seed_carries_every_setting_but_the_fee_card_which_has_its_own_file(twoStores):
    writeThere, _ = twoStores
    exportLock.setLocked(False, user='alice')
    written = writeThere()
    path = os.path.join(seedFiles._ROOT, 'resources', 'repositorySettings.json')
    body = json.load(open(path, encoding='utf-8'))
    kinds = {s['kind'] for s in body['settings']}
    assert 'feeCard' not in kinds and 'exportLock' in kinds
    assert next(f['count'] for f in written['files'] if f['what'] == 'settings') == len(body['settings'])


def test_a_repository_already_in_use_never_takes_the_settings_file(twoStores, tmp_path, monkeypatch):
    writeThere, _ = twoStores
    exportLock.setLocked(False, user='alice')
    writeThere()
    exportLock.setLocked(True, user='bob')
    # the store in use is opened again with a settings file present: nothing moves
    monkeypatch.setenv('SCENARIO_SETTINGS_SEED',
                       os.path.join(seedFiles._ROOT, 'resources', 'repositorySettings.json'))
    assert exportLock.describe()['locked'] is True


def test_a_settings_file_that_cannot_be_read_stops_a_new_repository_with_the_reason(tmp_path, monkeypatch):
    bad = tmp_path / 'settings.json'
    bad.write_text('{not json', encoding='utf-8')
    monkeypatch.setenv('SCENARIO_SETTINGS_SEED', str(bad))
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'new.db'))
    try:
        with pytest.raises(ValueError) as exc:
            sleeveRepo.connection()
        assert 'could not be loaded from' in str(exc.value) and 'settings.json' in str(exc.value)
    finally:
        monkeypatch.undo()
        implementationTypes.sync(force=True)


def test_the_button_is_for_admins_and_says_what_it_wrote(twoStores, monkeypatch):
    writeThere, _ = twoStores
    route = next(r for r in dashboardRouter.router.routes
                 if getattr(r, 'path', '') == '/scenario/repository/seed-files')
    assert 'POST' in route.methods
    assert any(d.call.__name__ == 'requireAdmin' for d in route.dependant.dependencies)
    calls = []
    monkeypatch.setattr(seedFiles, 'write', lambda: calls.append(1) or {'files': [], 'switchedOff': 0})
    assert dashboardRouter.writeSeedFiles(caller=None) == {'seedFiles': {'files': [], 'switchedOff': 0}}
    assert calls == [1]


def test_every_seed_file_is_kept_in_the_project_folders_resources(monkeypatch):
    """D302. The five seed files sit together, flat, in the project folder's
    resources - beside the deck template on Poros - wherever the package is:
    the folder is found from the package, four levels up. Each loader reads
    its own there when no SCENARIO_* variable names another, and Write seed
    files writes them there."""
    for name in ('SCENARIO_FEES_SOURCE', 'SCENARIO_PRODUCTS_SOURCE', 'SCENARIO_SLEEVES_SEED',
                 'SCENARIO_SLEEVES_RULES', 'SCENARIO_SETTINGS_SEED'):
        monkeypatch.delenv(name, raising=False)
    root = seedFiles._ROOT
    rel = lambda path: os.path.relpath(path, root).replace(os.sep, '/')
    assert [rel(path) for _, path in seedFiles.targets()] == [
        'resources/feeRates.csv', 'resources/products.csv', 'resources/sleeves.csv',
        'resources/sleeveRules.csv', 'resources/repositorySettings.json']
    assert [rel(p) for p in (fees.ratesPath(), products.sourcePath(), sleeveRepo.seedPath(),
                             sleeveRepo.rulesPath(), seedFiles.settingsPath())] == [
        'resources/feeRates.csv', 'resources/products.csv', 'resources/sleeves.csv',
        'resources/sleeveRules.csv', 'resources/repositorySettings.json']
    for name in ('feeRates.csv', 'products.csv', 'sleeves.csv'):
        assert os.path.isfile(os.path.join(root, 'resources', name)), name
    assert not os.path.exists(os.path.join(os.path.dirname(fees.__file__), 'feeRates.csv')), \
        'the fee card is no longer kept beside the package'
