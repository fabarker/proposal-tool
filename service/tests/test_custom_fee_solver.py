"""The custom fee card's solver (D291): under a schedule priced by fee group,
the PWA gives a total management fee and the card sets a rate for each fee
group, every one inside its floor and ceiling, a held one left where it is.
Three rules share the total out. The solver lives in the page and is run here
through node; the card it sits on is checked from the page's source."""
import json
import os
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')


def _source(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as fh:
        return fh.read()


def _run(body):
    """Run *body* in node after the solver's own block; it prints one JSON value."""
    js = _source('generator', 'js', 'implementation.js')
    helpers = js[js.index('/* fee-solver-helpers-begin'):js.index('/* fee-solver-helpers-end */')]
    done = subprocess.run(['node', '-e', helpers + '\n' + body], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# six fee groups, one of them with no room: floor and ceiling the same
LINES = """
function lines() { return [
  {key: 'core', weight: 12, low: 0.10, high: 0.30, ref: 0.25, rate: 0.25},
  {key: 'hedge', weight: 8, low: 0.50, high: 0.50, ref: 0.50, rate: 0.50},
  {key: 'nonig', weight: 9, low: 0.25, high: 0.60, ref: 0.45, rate: 0.45},
  {key: 'sma', weight: 14, low: 0.60, high: 0.95, ref: 0.80, rate: 0.80},
  {key: 'etf', weight: 38, low: 0.10, high: 0.60, ref: 0.40, rate: 0.40},
  {key: 'gilts', weight: 19, low: 0.19, high: 0.55, ref: 0.30, rate: 0.30}]; }
"""
ROOM = {'core': (0.10, 0.30), 'hedge': (0.50, 0.50), 'nonig': (0.25, 0.60),
        'sma': (0.60, 0.95), 'etf': (0.10, 0.60), 'gilts': (0.19, 0.55)}


def test_the_total_is_the_rates_weighted_by_share():
    got = _run(LINES + """
var unset = lines(); unset[2].rate = null;
console.log(JSON.stringify({total: feeSolveTotal(lines()), span: feeSolveSpan(lines()),
                            unset: feeSolveTotal(unset)}));""")
    assert got['total'] == pytest.approx(0.4315)
    # every floor, and every ceiling
    assert got['span']['min'] == pytest.approx(0.2326)
    assert got['span']['max'] == pytest.approx(0.5955)
    assert got['unset'] is None


@pytest.mark.parametrize('rule', ['even', 'shift', 'scale'])
@pytest.mark.parametrize('target', [0.24, 0.30, 0.38, 0.4315, 0.45, 0.50, 0.59])
def test_every_rule_meets_the_total_inside_the_floors_and_ceilings(rule, target):
    got = _run(LINES + 'console.log(JSON.stringify(feeSolve(lines(), {}, "{}")));'.format(target, rule))
    assert got['total'] == pytest.approx(target, abs=5e-5)
    for key, rate in got['rates'].items():
        low, high = ROOM[key]
        assert low - 1e-9 <= rate <= high + 1e-9
        assert round(rate, 2) == pytest.approx(rate, abs=1e-9)      # held to two places
    assert got['rates']['hedge'] == pytest.approx(0.50)             # no room: it never moves


def test_each_rule_shares_the_total_out_its_own_way():
    """Totals chosen so each rule's answer is whole to two places: nothing is
    nudged, and the rule shows plainly."""
    got = _run("""
function two() { return [{key: 'a', weight: 50, low: 0.10, high: 0.30, ref: 0.20, rate: null},
                         {key: 'b', weight: 50, low: 0.20, high: 0.60, ref: 0.40, rate: null}]; }
console.log(JSON.stringify({
  even: feeSolve(two(), 0.375, 'even').rates,       /* three quarters of the way up each range */
  shift: feeSolve(two(), 0.35, 'shift').rates,      /* five basis points over each ref */
  scale: feeSolve(two(), 0.375, 'scale').rates}));  /* a quarter over each ref */""")
    assert got['even'] == {'a': pytest.approx(0.25), 'b': pytest.approx(0.50)}
    assert got['shift'] == {'a': pytest.approx(0.25), 'b': pytest.approx(0.45)}
    assert got['scale'] == {'a': pytest.approx(0.25), 'b': pytest.approx(0.50)}


def test_a_step_or_a_proportion_stops_at_the_floor_and_the_others_carry_on():
    got = _run("""
function two() { return [{key: 'near', weight: 50, low: 0.24, high: 0.60, ref: 0.25, rate: null},
                         {key: 'far', weight: 50, low: 0.10, high: 0.60, ref: 0.40, rate: null}]; }
console.log(JSON.stringify({shift: feeSolve(two(), 0.22, 'shift'), scale: feeSolve(two(), 0.22, 'scale')}));""")
    for rule in ('shift', 'scale'):
        assert got[rule]['rates']['near'] == pytest.approx(0.24)    # at its floor
        assert got[rule]['rates']['far'] == pytest.approx(0.20)     # the rest of the way
        assert got[rule]['total'] == pytest.approx(0.22)


def test_a_held_rate_stays_and_narrows_what_can_be_reached():
    got = _run(LINES + """
var held = lines(); held[4].held = true;                  /* the largest, at 0.40 */
console.log(JSON.stringify({span: feeSolveSpan(held), solved: feeSolve(held, 0.40, 'even'),
                            beyond: feeSolve(held, 0.30, 'even')}));""")
    assert got['span']['min'] == pytest.approx(0.3466)
    assert got['span']['max'] == pytest.approx(0.5195)
    assert 'etf' not in got['solved']['rates']             # the solver leaves it alone
    assert got['solved']['total'] == pytest.approx(0.40, abs=5e-5)
    # reachable with every fee group free, not with this one held
    assert got['beyond'] == {'unreachable': True, 'min': pytest.approx(0.3466), 'max': pytest.approx(0.5195)}


def test_a_hold_needs_a_rate_and_room():
    got = _run(LINES + """
var l = lines(); l[1].held = true;                         /* no room: fixed, not held */
l[0].held = true; l[0].rate = null;                        /* nothing entered: nothing to hold */
var out = feeSolve(l, 0.45, 'even');
console.log(JSON.stringify({held: l.map(feeSolveHeld), rates: out.rates, total: out.total}));""")
    assert got['held'] == [False] * 6
    assert got['rates']['core'] is not None and got['rates']['hedge'] == pytest.approx(0.50)
    assert got['total'] == pytest.approx(0.45, abs=5e-5)


def test_a_total_out_of_reach_is_refused_with_the_range():
    got = _run(LINES + """
var all = lines().map(function (l) { l.held = true; return l; });
console.log(JSON.stringify({high: feeSolve(lines(), 0.70, 'even'), low: feeSolve(lines(), 0.10, 'shift'),
                            none: feeSolve(all, 0.4315, 'even')}));""")
    for case in ('high', 'low'):
        assert got[case]['unreachable'] is True and 'rates' not in got[case]
        assert got[case]['min'] == pytest.approx(0.2326) and got[case]['max'] == pytest.approx(0.5955)
    # every line held or fixed: only the fixed one is free, and it cannot move the total
    assert got['none'].get('unreachable') is True or got['none']['total'] == pytest.approx(0.4315)


def test_a_floor_finer_than_two_places_is_never_undercut():
    got = _run("""
var l = [{key: 'a', weight: 60, low: 0.4417, high: 0.9458, ref: 0.69, rate: null},
         {key: 'b', weight: 40, low: 0.10, high: 0.30, ref: 0.20, rate: null}];
console.log(JSON.stringify({room: feeSolveRoom(l[0]), lowest: feeSolve(l, feeSolveSpan(l).min, 'even')}));""")
    assert got['room'] == {'low': pytest.approx(0.45), 'high': pytest.approx(0.94)}
    assert got['lowest']['rates'] == {'a': pytest.approx(0.45), 'b': pytest.approx(0.10)}


def test_many_fee_groups_and_awkward_shares_still_solve():
    got = _run("""
function many(n) { var out = []; for (var i = 0; i < n; i++) out.push(
  {key: 'k' + i, weight: 3.07 + i * 1.37, low: 0.10 + (i % 3) * 0.05, high: 0.70 + (i % 4) * 0.05, ref: 0.40, rate: null});
  return out; }
var start = Date.now();
var out = [5, 7, 9, 14, 22].map(function (n) { var l = many(n), r = feeSolve(l, 0.4567, 'shift');
  return {n: n, total: r.total, inside: l.every(function (x) { return r.rates[x.key] >= x.low - 1e-9 && r.rates[x.key] <= x.high + 1e-9; })}; });
console.log(JSON.stringify({out: out, ms: Date.now() - start}));""")
    for row in got['out']:
        assert row['inside'] is True
        # five or more rates of two places land within a hair of any total
        assert row['total'] == pytest.approx(0.4567, abs=2e-4)
    assert got['ms'] < 2000                                 # the slider solves on every step


# --------------------------------------------------------------- the card ---

def test_the_card_names_the_schedule_once_and_keeps_no_row_for_the_other():
    js = _source('generator', 'js', 'implementation.js')
    card = js[js.index('function renderCustomPanel()'):js.index('function customSoft(')]
    assert "This proposal is priced on <b>' + App.esc(schedule) + '</b>" in card
    # the pill and the tag that sat on the first row only, and the other schedule's rows
    assert 'this proposal</span>' not in card and 'rc-tag' not in card
    assert "feeSchedules().map" not in card and 'class="off"' not in card
    assert '<th class="cf-holdh">Hold</th>' in card
    assert 'Total management fee' in card and 'Where it comes from' in card and 'Meet a total' in card


def test_every_control_on_the_card_is_one_its_handlers_answer():
    js = _source('generator', 'js', 'implementation.js')
    card = js[js.index('function renderCustomPanel()'):js.index('function customSoft(')]
    for attr in ('data-cfillfrom', 'data-cclear', 'data-cunhold', 'data-ccopy'):
        assert attr + '=' in card or attr + '>' in card, attr
        assert "closest('[data-cfillfrom],[data-cclear],[data-cunhold],[data-ccopy]')" in js
    for field in ('cfslide', 'cftotal', 'cfrule'):
        assert 'id="' + field + '"' in card
        assert "e.target.id === '" + field + "'" in js
    assert 'data-chold="' in card and 'e.target.dataset.chold !== undefined' in js
    # the old card's controls are gone with it
    for old in ('data-cfsrc', 'data-cfpt', 'data-cfill]', 'fillSrc', 'fillPt'):
        assert old not in js, old


def test_the_holds_and_the_total_asked_for_go_when_the_card_closes():
    js = _source('generator', 'js', 'implementation.js')
    close = js[js.index('function closeCustomPanel('):js.index('function customRenderSoon(')]
    assert 'customPanel.hold = {}' in close and 'customPanel.target = null' in close
    opened = js[js.index('function openCustomPanel('):js.index('function closeCustomPanel(')]
    assert 'customPanel.hold = {}' in opened and 'customPanel.target = null' in opened
    # nothing of a solve is written anywhere but the draft's rates: Apply sends the map alone
    assert 'if (apply) App.setCustomFees(draft);' in close


def test_the_card_is_styled_in_both_copies_of_the_page():
    for parts in (('proposalTool', 'static', 'css', 'proposalTool.css'),
                  ('service', 'cyrus_pmg', 'dashboard', 'proposalTool', 'static', 'css', 'proposalTool.css')):
        css = _source(*parts)
        for rule in ('.cf-body{', '.cf-list{', '.cf-rail{', '.cf-track input[type=range]{',
                     '.cf-list tr.held td.cust .cf-in{', '.cf-mark{'):
            assert rule in css, rule
        for gone in ('.cf-grid', '.rc-id-blank', '.rate-grid tr.off'):
            assert gone not in css, gone
    for parts in (('proposalTool', 'static', 'js', 'implementation.js'),
                  ('service', 'cyrus_pmg', 'dashboard', 'proposalTool', 'static', 'js', 'implementation.js')):
        page = _source(*parts)
        assert 'function feeSolve(' in page and 'id="cfslide"' in page
