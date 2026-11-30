"""The way back to the start page from a scenario (D256).

The rail's brand goes home once every change has landed; Back and Forward
move between the start page and the scenario; and the start page offers the
scenario this browser last left, while the service still keeps it. The
markup is read from the built page and the behaviour run in node from the
page's own source.
"""

import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as fh:
        return fh.read()


def test_the_brand_is_the_way_home_and_the_start_page_has_room_for_the_way_back():
    page = _read('proposalTool', 'proposalTool.html')
    brand = page[page.index('<div class="rail-brand">'):page.index('id="railtoggle"')]
    # the link comes first, so the name beside it can show it is one
    assert brand.index('id="railhome"') < brand.index('<b>Portfolio Management Group</b>')
    assert 'href="proposalTool.html"' in brand and 'aria-label="Back to the start page"' in brand
    landing = page[page.index('class="lp-doors"'):]
    assert landing.index('id="lpaccount"') < landing.index('id="lpresume"')
    assert '<p class="lp-resume" id="lpresume" hidden></p>' in landing
    css = _read('proposalTool', 'static', 'css', 'proposalTool.css')
    # folded, the house sits under the fold control, on its axis
    assert 'body.rail-collapsed .rail-home{left:auto;right:10px;top:50px' in css


def test_a_new_scenario_is_a_page_of_its_own_in_the_history():
    source = _read('generator', 'js', 'core.js')
    assert "history.pushState(null, '', '?scenario=' + encodeURIComponent(created.id))" in source
    assert "history.replaceState(null, '', '?scenario=" not in source


def _run(body):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    source = _read('generator', 'js', 'core.js')
    region = source[source.index('var LAST_SCENARIO_KEY'):source.index('async function boot()')]
    script = r'''
const listeners = {};
const stored = {};
const log = [];
var window = {
  addEventListener: (name, fn) => { listeners[name] = fn; },
  localStorage: { getItem: k => (k in stored ? stored[k] : null), setItem: (k, v) => { stored[k] = v; },
                  removeItem: k => { delete stored[k]; } },
  location: { search: '', pathname: '/proposalTool/proposalTool.html',
              assign: href => log.push('assign ' + href), reload: () => log.push('reload') },
  setTimeout: (fn) => fn()
};
var URLSearchParams = globalThis.URLSearchParams;
const nodes = { lpresume: { hidden: true, innerHTML: '' },
                startbtn: { focus: () => log.push('focus start') } };
var document = { getElementById: id => nodes[id] || null };
function esc(v) { return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;'); }
function whenText(iso) { return 'at ' + iso; }
function showAlert(kind, msg) { log.push('alert ' + kind + ': ' + msg); }
function announce(kind, msg) { log.push('announce: ' + msg); }
var settle = Promise.resolve();
function writesSettled() { log.push('settling'); return settle; }
var answers = {};
async function apiFetch(path) {
  log.push('GET ' + path);
  if (answers[path] === 404) { const e = new Error('gone'); e.status = 404; throw e; }
  return {};
}
var state = { phase: 'workspace', scenarioId: 'sc_abc', exporting: { status: 'idle' },
  columns: [{ role: 'base', data: { name: 'GBP Moderate Core' } }],
  basis: { currency: 'GBP' }, mandate: { primaryPwa: 'P. Whitfield' }, customPortfolio: null };
''' + region + r'''
(async () => {
''' + body + r'''
  process.stdout.write(JSON.stringify({ log, stored, resume: nodes.lpresume }));
})();
'''
    return json.loads(subprocess.run([node, '-e', script], capture_output=True, text=True,
                                     check=True).stdout)


def test_home_waits_for_every_change_then_leaves_and_remembers_the_scenario():
    got = _run(r'''
  await goHome({ getAttribute: () => 'proposalTool.html' });
''')
    assert got['log'] == ['settling', 'assign proposalTool.html']
    last = json.loads(got['stored']['pt.lastScenario'])
    assert last['id'] == 'sc_abc' and last['label'] == 'GBP Moderate Core · P. Whitfield'


def test_a_change_that_could_not_be_saved_keeps_the_scenario_open():
    got = _run(r'''
  settle = Promise.reject(new Error('Your latest changes could not be saved.'));
  await goHome({ getAttribute: () => 'proposalTool.html' });
''')
    assert not any(line.startswith('assign') for line in got['log'])
    assert 'alert error: Your latest changes could not be saved.' in got['log']


def test_the_start_page_offers_the_scenario_back_while_it_is_kept():
    got = _run(r'''
  rememberScenario();
  state.phase = 'landing';
  await offerResume();
''')
    assert 'GET /scenario/sc_abc' in got['log']
    assert got['resume']['hidden'] is False
    assert got['resume']['innerHTML'].startswith(
        '<span>Return to <a id="lpresumelink" href="?scenario=sc_abc">GBP Moderate Core · P. Whitfield</a>, left at ')
    # and its way out (D257)
    assert got['resume']['innerHTML'].endswith(
        '<button type="button" class="lp-resume-x" id="lpresumeclear" '
        'aria-label="Remove this from the start page" title="Remove">\u00d7</button>')
    # gone from the service: nothing offered, and nothing kept to offer
    gone = _run(r'''
  rememberScenario();
  state.phase = 'landing';
  answers['/scenario/sc_abc'] = 404;
  await offerResume();
''')
    assert gone['resume']['hidden'] is True and 'pt.lastScenario' not in gone['stored']


def test_back_and_forward_load_the_page_only_when_the_scenario_changes():
    got = _run(r'''
  window.location.search = '';                       // Back, to the start page
  listeners.popstate();
  state.phase = 'landing'; state.scenarioId = null;
  window.location.search = '#impl';                  // a view within the page
  listeners.popstate();
  window.location.search = '?scenario=sc_abc';       // Forward, to the scenario
  listeners.popstate();
''')
    assert got['log'] == ['reload', 'reload']


def test_the_cross_takes_the_line_away_and_forgets_the_scenario_only():
    # the scenario stays on the service: nothing is asked of it (D257)
    got = _run(r'''
  rememberScenario();
  state.phase = 'landing';
  await offerResume();
  log.length = 0;
  forgetResume();
''')
    assert got['resume'] == {'hidden': True, 'innerHTML': ''}
    assert 'pt.lastScenario' not in got['stored']
    assert got['log'] == ['announce: Removed from the start page.', 'focus start']
    css = _read('proposalTool', 'static', 'css', 'proposalTool.css')
    assert '.lp-resume[hidden]{display:none}' in css
