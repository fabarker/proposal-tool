"""D278: the benchmark's split between bonds and equity.

Each MAP Benchmarks row may carry its benchmark's Bonds % and Equity %,
adding to 100 - one given, the other is the rest. The Defining the Mandate
slide's own chart named ``tool: benchmark-mix`` keeps its look and takes the
proposal's split, and ``{{benchmarkBonds}}`` / ``{{benchmarkEquity}}`` print
it; a proposal whose benchmark has none is refused, naming why, as the
benchmark itself is.
"""
import io
import os

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from cyrus_pmg.pmgService.scenario import houseTemplate, portfolioBenchmarks as pb, sleeveRepo
from cyrus_pmg.pmgService.scenario.types import ValidationError

import test_house_template as house
from test_house_template import BENCHMARK, _deck, _template, _titles


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    sleeveRepo.describe()
    yield tmp_path


def _one(**over):
    cell = pb.cells()[0]
    risk, currency, hedging = cell.split('|')
    return dict({'benchmark': 'MAP test', 'currency': currency, 'risk': risk, 'hedging': hedging,
                 'mnemonic': 'M1'}, **over), cell


def test_a_row_may_carry_its_benchmarks_split_adding_to_100(store):
    row, cell = _one(bonds='60', equity='40%')
    saved = pb.save({'rows': [row]}, user='alice', base=0)
    assert (saved['rows'][0]['bonds'], saved['rows'][0]['equity']) == ('60', '40')
    assert pb.entryFor(cell)['mix'] == (60.0, 40.0) and pb.mixOf('MAP test') == (60.0, 40.0)
    # one given, the other is the rest; none given, none
    again = pb.save({'rows': [dict(row, bonds='', equity='32.5')]}, user='alice', base=1)
    assert (again['rows'][0]['bonds'], again['rows'][0]['equity']) == ('67.5', '32.5')
    assert 'bonds/equity 60/40 → 67.5/32.5' in pb.history()[0]['changes'][0]
    none = pb.save({'rows': [dict(row, bonds='', equity='')]}, user='alice', base=2)
    assert pb.entryFor(cell)['mix'] is None and none['rows'][0]['bonds'] == ''
    for bonds, equity, words in (('60', '50', 'add to 110, not 100'), ('abc', '', 'are numbers'),
                                 ('120', '-20', 'between 0 and 100')):
        with pytest.raises(ValidationError, match=words):
            pb.save({'rows': [dict(row, bonds=bonds, equity=equity)]}, user='alice', base=3)
    # the file carries the two columns, and loads back
    assert pb.COLUMNS[-2:] == ('Bonds %', 'Equity %')
    pb.save({'rows': [dict(row, bonds='55', equity='45')]}, user='alice', base=3)
    head, line = pb.exportRows()
    assert head[-2:] == ['Bonds %', 'Equity %'] and line[-2:] == [55.0, 45.0]
    read = pb.readFile('b.xlsx', pb.exportWorkbook())
    assert read['problems'] == [] and read['table']['rows'][0]['bonds'] == '55'


def _withChart(labels=('Bonds', 'Equity'), fields=True):
    """The placeholder template's Defining the Mandate slide with a doughnut
    of its own named tool: benchmark-mix, and the two fields."""
    def edit(prs):
        for slide in prs.slides:
            if any('{{benchmark}}' in (s.text_frame.text if s.has_text_frame else '') for s in slide.shapes):
                data = CategoryChartData()
                data.categories = list(labels)
                data.add_series('Mix', (0.5, 0.5))
                frame = slide.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(6), Inches(3), Inches(2),
                                               Inches(2), data)
                frame.name = 'tool: benchmark-mix'
                # the template's own look: a colour of its choosing on the first slice
                point = frame.chart.plots[0].series[0].points[0]
                point.format.fill.solid()
                from pptx.dml.color import RGBColor
                point.format.fill.fore_color.rgb = RGBColor(0x09, 0x2C, 0x61)
                if fields:
                    house._textbox(slide, 'Mix words', [('Bonds {{benchmarkBonds}} · Equity {{benchmarkEquity}}', False, None)])
                return
        raise AssertionError('no Defining the Mandate slide')
    return edit


def _mandateSlide(prs):
    return next(s for s, t in zip(prs.slides, _titles(prs)) if t == 'Defining the Mandate')


def test_the_template_chart_takes_the_benchmarks_split_and_keeps_its_look(tmp_path, monkeypatch):
    path = _template(tmp_path, _withChart(labels=('Equity', 'Bonds')))
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    found = houseTemplate.report(path)
    assert found['problems'] == []
    assert any(s.get('charts') == ['benchmark-mix'] for s in found['slides'])
    monkeypatch.setattr(pb, 'entryForPortfolio',
                        lambda keyStr, hedging, table=None: {'benchmark': BENCHMARK, 'mix': (60.0, 40.0)})
    prs = Presentation(io.BytesIO(_deck()))
    slide = _mandateSlide(prs)
    chart = next(s for s in slide.shapes if s.has_chart)
    assert chart.name == 'Benchmark mix', 'the tool: name comes off'
    plot = chart.chart.plots[0]
    # by the slices' names, whatever their order
    assert list(plot.categories) == ['Equity', 'Bonds']
    assert [round(v, 4) for v in plot.series[0].values] == [0.4, 0.6]
    from pptx.oxml.ns import qn
    assert plot.series[0]._element.findall(qn('c:dPt')), 'the slice colours the template gave stay'
    text = ' '.join(s.text_frame.text for s in slide.shapes if s.has_text_frame)
    assert 'Bonds 60% · Equity 40%' in text


def test_a_benchmark_without_a_split_is_refused_naming_why(tmp_path, monkeypatch):
    path = _template(tmp_path, _withChart(fields=False))
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    monkeypatch.setattr(pb, 'entryForPortfolio',
                        lambda keyStr, hedging, table=None: {'benchmark': BENCHMARK, 'mix': None})
    monkeypatch.setattr(pb, 'mixOf', lambda benchmark, table=None: None)
    with pytest.raises(houseTemplate.TemplateError, match='no bonds/equity split'):
        _deck()


def test_an_empty_shape_so_named_is_where_the_tool_draws_its_doughnut(tmp_path, monkeypatch):
    """(D280) A rectangle named tool: benchmark-mix, not a chart, is replaced
    by the tool's own doughnut in its place and size: Bonds in the brand's
    navy, Equity in its blue, each share in the legend beneath."""
    from pptx.oxml.ns import qn
    box = {}

    def edit(prs):
        for slide in prs.slides:
            if any('{{benchmark}}' in (s.text_frame.text if s.has_text_frame else '') for s in slide.shapes):
                shape = slide.shapes.add_shape(1, Inches(6.5), Inches(3), Inches(2.5), Inches(2.2))
                shape.name = 'tool: benchmark-mix'
                box['at'] = (shape.left, shape.top, shape.width, shape.height)
                return
        raise AssertionError('no Defining the Mandate slide')
    path = _template(tmp_path, edit)
    assert houseTemplate.report(path)['problems'] == []
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    monkeypatch.setattr(pb, 'entryForPortfolio',
                        lambda keyStr, hedging, table=None: {'benchmark': BENCHMARK, 'mix': (62.5, 37.5)})
    prs = Presentation(io.BytesIO(_deck()))
    slide = _mandateSlide(prs)
    assert not any('tool:' in s.name for s in slide.shapes), 'the rectangle is gone'
    frame = next(s for s in slide.shapes if s.has_chart)
    assert frame.name == 'Benchmark mix' and (frame.left, frame.top, frame.width, frame.height) == box['at']
    chart = frame.chart
    assert chart.chart_type == XL_CHART_TYPE.DOUGHNUT and chart.has_legend
    plot = chart.plots[0]
    assert list(plot.categories) == ['Bonds 62.5%', 'Equity 37.5%']
    assert [round(v, 4) for v in plot.series[0].values] == [0.625, 0.375]
    colours = [p.format.fill.fore_color.rgb for p in plot.series[0].points]
    assert [str(c) for c in colours] == ['092C61', '7297C5']
    assert chart._chartSpace.find('.//' + qn('c:holeSize')).get('val') == str(houseTemplate.MIX_HOLE)
    frame_fill = chart._chartSpace.find(qn('c:spPr'))
    assert frame_fill is not None and frame_fill.find(qn('a:noFill')) is not None, 'no frame of its own'


def test_the_console_fills_a_split_from_the_benchmarks_name():
    """(D279) Fill from the names: each row with no split takes the one its
    benchmark's name states; a bracket's percentage is not a share, and a
    name it cannot read is left blank and counted."""
    import json
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node not available')
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'generator', 'js',
                           'repository.js'), encoding='utf-8') as fh:
        source = fh.read()

    def fn(name):
        start = source.index('function ' + name + '(')
        return source[start:source.index('\n}\n', start)] + '\n}\n'
    words = source[source.index('var PBM_EQUITY_WORDS'):source.index('function pbmKind(')]
    names = {
        '40% JPM GBI UK 1-10 year / 60% MSCI All Country World Index (50% GBP hedged)': ['40', '60'],
        'Placeholder: 80% Bloomberg US Aggregate / 20% MSCI ACWI (USD hedged)': ['80', '20'],
        '45% Bloomberg Global Aggregate (USD hedged) / 55% MSCI ACWI': ['45', '55'],
        'Placeholder: MSCI ACWI (USD hedged)': ['0', '100'],
        '32.5% ICE BofA Gilts + 67.5% FTSE All-World': ['32.5', '67.5'],
        'Placeholder: 80% SBI AAA-BBB / 20% MSCI ACWI (CHF hedged)': ['80', '20'],
        '50% MSCI World / 40% Bloomberg Aggregate / 10% Gold': None,
        '60% MSCI ACWI / 30% Bloomberg Aggregate': None,
        'House multi-asset index': None,
    }
    script = ('function aocTidy(v) { return String(v == null ? "" : v).trim(); }\n'
              'var PBM_FIELDS = ["benchmark","currency","risk","hedging","mnemonic","bonds","equity"];\n'
              + words + ''.join(fn(n) for n in ('pbmShown', 'pbmKind', 'pbmSplitFromName', 'pbmBlank',
                                                'pbmEnsureDraft', 'pbmFillFromNames')) + '''
var names = %s, out = {};
names.forEach(function (n) { var g = pbmSplitFromName(n); out[n] = g ? [g.bonds, g.equity] : null; });
var pbm = { data: { rows: [{ benchmark: '60%% Bloomberg Aggregate / 40%% MSCI ACWI', bonds: '', equity: '' },
                            { benchmark: '70%% Bloomberg Aggregate / 30%% MSCI ACWI', bonds: '50', equity: '50' },
                            { benchmark: 'House index', bonds: '', equity: '' }] }, draft: null };
var got = pbmFillFromNames();
process.stdout.write(JSON.stringify({ out: out, got: got, rows: pbm.draft.map(function (r) { return [r.bonds, r.equity]; }) }));
''' % json.dumps(list(names)))
    got = json.loads(subprocess.run([node, '-e', script], capture_output=True, text=True, check=True).stdout)
    assert got['out'] == names
    assert got['got'] == {'filled': 1, 'unread': ['House index']}
    assert got['rows'] == [['60', '40'], ['50', '50'], ['', '']], 'a split already given is kept'
    page = source[source.index('data-pbm="fillnames"') - 300:source.index('data-pbm="fillnames"') + 400]
    assert 'Fill Bonds % / Equity % from the names' in page
