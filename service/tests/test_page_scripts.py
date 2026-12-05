"""The page's scripts (D292): one file per part of the page, loaded in order.

The page used to load one script built by joining the files in generator/js/.
It now loads each of them as it stands, so the files a reader opens are the
files that run. These tests pin the order the page loads them in, that each
shipped file is its source unchanged in both copies of the page, and that each
stands on its own: it parses alone and shares nothing with the others but App
and api.js's helpers.
"""
import os
import re
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SOURCES = os.path.join(ROOT, 'generator', 'js')
PAGES = (os.path.join(ROOT, 'proposalTool'),
         os.path.join(ROOT, 'service', 'cyrus_pmg', 'dashboard', 'proposalTool'))

# api.js first: every call to the service goes through it. core.js defines App,
# the files after it attach to App, and boot.js starts the page.
ORDER = ['api.js', 'core.js', 'picker.js', 'implementation.js',
         'customPortfolio.js', 'repository.js', 'boot.js']


def _read(*parts):
    with open(os.path.join(*parts), encoding='utf-8') as fh:
        return fh.read()


@pytest.mark.parametrize('page', PAGES)
def test_the_page_loads_each_script_in_order_and_nothing_else(page):
    html = _read(page, 'proposalTool.html')
    local = re.findall(r'<script src="static/js/([^"]+)"></script>', html)
    assert local == ORDER
    # the dashboard's own two come first, as on every dashboard page
    assert html.index('/static/js/globals.js') < html.index('static/js/api.js')
    # the scripts are the last thing in the body, so the page is parsed when they run
    assert html.rstrip().endswith('<script src="static/js/boot.js"></script>\n</body>\n</html>')
    assert sorted(os.listdir(os.path.join(page, 'static', 'js'))) == sorted(ORDER)


@pytest.mark.parametrize('name', ORDER)
def test_each_shipped_script_is_its_source_unchanged(name):
    source = _read(SOURCES, name)
    for page in PAGES:
        assert _read(page, 'static', 'js', name) == source, (page, name)


@pytest.mark.parametrize('name', ORDER)
def test_each_script_parses_alone_and_runs_strict(name):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    path = os.path.join(SOURCES, name)
    done = subprocess.run([node, '--check', path], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    # strict for the whole file, or for the one block the file is
    head = '\n'.join(_read(path).split('\n')[:40])
    assert "'use strict';" in head


def test_each_script_after_api_is_one_block_that_shares_only_app():
    """Separate files are not one file: a function a later file declares is
    not there while an earlier one runs. So no file may declare anything at
    its top level but core.js's App; api.js alone keeps its helpers there."""
    for name in ORDER[1:]:
        code = _read(SOURCES, name)
        # a comment may sit over the block; the code is the block alone
        code = re.sub(r'^\s*(?:/\*.*?\*/\s*|//[^\n]*\n\s*)*', '', code, flags=re.S)
        if name == 'core.js':
            assert code.startswith("var App = (function () {\n'use strict';")
        else:
            assert code.startswith('(function '), name
        assert code.rstrip().endswith('})();'), name
    api = _read(SOURCES, 'api.js')
    for helper in ('function resolveApiBase(', 'function showAlert(', 'function clearAlert(',
                   'async function apiFetch('):
        assert '\n' + helper in api, helper
