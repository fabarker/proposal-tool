"""The deck built in a template (D174).

The deck opens the template SCENARIO_DECK_TEMPLATE names, adds its slides
from the template's layout, and puts them where the template's marks say.
These hold it to that: the placeholder template end to end, and small
templates made here from it - with slides of their own, fields, conditions,
sections and a sensitivity label - for what a house template may carry.
"""

import io
import json
import os
import zipfile

import pytest
import storeTools
from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Cm, Inches, Pt

from cyrus_pmg.dataModel.sqlAlchemyModel.ptModels import PMGPTProposal
from cyrus_pmg.pmgService.scenario import assetEstimates, dbSession, houseTemplate, pptWriter, rules
from cyrus_pmg.pmgService.scenario.houseTemplate import TemplateError
from cyrus_pmg.pmgService.scenario.pptWriter import renderNumber, writeDeck
from cyrus_pmg.pmgService.scenario.types import BasisInput, MandateInput, ValidationError
from cyrus_pmg.pmgService.scenario.workbook import buildImplementationRows, stampedProposalId

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN = os.path.join(HERE, 'golden')
PLACEHOLDER = os.path.join(HERE, '..', '..', 'deckTemplate', 'ProposalDeck_Template.pptx')
SLIDES_FILE = os.path.join(HERE, '..', '..', 'deckTemplate', 'ProposalDeck_Slides.pptx')
UID = 'pr_0123456789ab'
BASIS = BasisInput(currency='USD', hedging='Hedged')
MANDATE = MandateInput(topAccountSize=10_000_000.0, mandateSize=25_000_000.0,
                       primaryPwa='J. Mercer', entity='gsi')
_SECTIONS_URI = '{521415D9-36F7-43E2-AB2F-B90AF26B5E84}'
#: the charges a PWA enters for the Fees Summary slide (D177)
CHARGES = {'fxHighEdge': 5e6, 'fxLowEdge': 1e6, 'fxHighBps': 10, 'fxMidBps': 10, 'fxLowBps': 20,
           'equityTradeBps': 35, 'custodyFee': 5000}
_P14 = 'http://schemas.microsoft.com/office/powerpoint/2010/main'


def _golden():
    with open(os.path.join(GOLDEN, 'engine_USD_Hedged_2col.results.json'), encoding='utf-8') as f:
        results = json.load(f)
    with open(os.path.join(GOLDEN, 'engine_USD_Hedged_2col.impl.json'), encoding='utf-8') as f:
        implementation = json.load(f)
    return results, implementation


def _deck(includeFees=True, cover=True, charges=CHARGES, schedule=None, results=None):
    golden, implementation = _golden()
    results = golden if results is None else results
    return writeDeck(BASIS, MANDATE, results, implementation['sleeves'],
                     rules.AUTO_SLEEVE_CATEGORIES, implementation['variant'],
                     implementation['tacticalTilt'], schedule or implementation['feeSchedule'],
                     implementation['feeLevel'], includeFees, implementation['volPremium'],
                     assets=assetEstimates.forSlice('USD', 'Hedged'), proposalId=UID, cover=cover,
                     otherCharges=charges)


def _model(includeFees=True):
    results, implementation = _golden()
    return buildImplementationRows(
        results[0], implementation['sleeves'], rules.AUTO_SLEEVE_CATEGORIES,
        MANDATE.mandateSize, implementation['variant'], implementation['tacticalTilt'],
        implementation['feeSchedule'] if includeFees else None, implementation['feeLevel'],
        MANDATE.topAccountSize, implementation['volPremium'], 'USD')


def _titles(prs):
    out = []
    for slide in prs.slides:
        title = next((ph for ph in slide.placeholders
                      if ph.placeholder_format.type is not None
                      and 'TITLE' in str(ph.placeholder_format.type)), None)
        out.append(title.text_frame.text if title is not None else None)
    return out


def _notes(slide):
    if not slide.has_notes_slide:
        return ''
    return slide.notes_slide.notes_text_frame.text


def _ownSlide(prs, title, notes=None):
    """A slide of the template's own, from its layout: a title and a text
    box, and *notes* in its speaker notes."""
    layout = next(layout for layout in prs.slide_layouts if layout.name == 'Content')
    slide = prs.slides.add_slide(layout)
    for ph in list(slide.placeholders):
        if ph.placeholder_format.idx == 0:
            ph.text = title
        else:
            ph._element.getparent().remove(ph._element)
    if notes is not None:
        slide.notes_slide.notes_text_frame.text = notes
    return slide


def _textbox(slide, name, runs):
    """A text box whose one paragraph is *runs*: (text, bold, colour)."""
    box = slide.shapes.add_textbox(Inches(0.5), Inches(2), Inches(6), Inches(0.5))
    box.name = name
    paragraph = box.text_frame.paragraphs[0]
    for text, bold, colour in runs:
        run = paragraph.add_run()
        run.text = text
        run.font.bold = bold
        if colour:
            run.font.color.rgb = RGBColor.from_string(colour)
    return box


def _template(tmp_path, edit=None, name='template.pptx'):
    """The placeholder template, changed by *edit*, saved as a file."""
    prs = Presentation(PLACEHOLDER)
    if edit:
        edit(prs)
    path = str(tmp_path / name)
    prs.save(path)
    return path


def _moveSlide(prs, fromIndex, toIndex):
    ids = prs.slides._sldIdLst
    element = list(ids)[fromIndex]
    ids.remove(element)
    ids.insert(toIndex, element)


def _dropMarker(prs, mark):
    for element, slide in zip(list(prs.slides._sldIdLst), list(prs.slides)):
        if _notes(slide).strip() == 'tool: ' + mark:
            rId = element.get(qn('r:id'))
            prs.slides._sldIdLst.remove(element)
            prs.part.drop_rel(rId)


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A repository of its own, for a test that saves to it."""
    monkeypatch.setenv('SCENARIO_SLEEVES_DB', str(tmp_path / 'sleeves.db'))
    monkeypatch.setenv('SCENARIO_REGISTER_DB', str(tmp_path / 'proposals.db'))
    monkeypatch.setenv('SCENARIO_STORE_DIR', str(tmp_path / 'store'))
    from cyrus_pmg.pmgService.scenario import products
    products.reload()
    yield tmp_path
    products.reload()


BENCHMARK = '40% JPM GBI UK 1-10 year / 60% MSCI All Country World Index (50% GBP hedged)'


@pytest.fixture(autouse=True)
def _benchmarked(monkeypatch):
    """The MAP Benchmarks table has a benchmark for the golden portfolio:
    Defining the Mandate asks for it (D244), and a scratch table has none."""
    from cyrus_pmg.pmgService.scenario import portfolioBenchmarks
    monkeypatch.setattr(portfolioBenchmarks, 'entryForPortfolio',
                        lambda keyStr, hedging, table=None: {'benchmark': BENCHMARK})


@pytest.fixture
def placeholder(monkeypatch):
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, PLACEHOLDER)
    monkeypatch.delenv(houseTemplate.LAYOUT_SETTING, raising=False)
    return PLACEHOLDER


# ---- the placeholder, end to end -------------------------------------------------

def test_the_check_reads_the_placeholder_clean():
    found = houseTemplate.report(PLACEHOLDER)
    assert found['problems'] == []
    assert found['layout'] == 'Content'
    assert {role: ph['idx'] for role, ph in found['roles'].items()} == {
        'title': 0, 'subtitle': 10, 'content': 11, 'footnotes': 12, 'page': 14}
    assert found['size'] == (720.0, 540.0)                     # 10 x 7.5 in: 4:3
    assert [s['marker'] for s in found['slides'][1:] if s['marker']] == list(houseTemplate.SLIDES)
    own = [s for s in found['slides'] if not s['marker'] and not s['templateOnly']]
    # Defining the Mandate; Fees Summary for any pricing (D247); the CASP three (D244)
    assert [(s['conditions'], s['areas']) for s in own] == [
        ([], []), (['fees'], []), (['casp'], []), (['casp'], ['fee-ladder']), (['casp'], [])]
    assert found['slides'][0]['templateOnly']
    assert found['unmarked'] == []
    assert found['theme']['faces'] == {'headings': 'GS Sans', 'body': 'GS Sans'}


def test_without_the_setting_the_deck_is_drawn_as_before(monkeypatch):
    monkeypatch.delenv(houseTemplate.TEMPLATE_SETTING, raising=False)
    prs = Presentation(io.BytesIO(_deck()))
    assert round(prs.slide_width / 914400.0, 3) == pptWriter.SLIDE_W_IN


def test_the_deck_is_built_in_the_template_in_the_marks_order(placeholder):
    data = _deck()
    prs = Presentation(io.BytesIO(data))
    template = Presentation(PLACEHOLDER)
    assert (prs.slide_width, prs.slide_height) == (template.slide_width, template.slide_height)
    # priced by CASP: Fees Summary (D247) and the CASP set (D244); the two
    # strategic tables a slide each, whatever the count (D251)
    assert _titles(prs) == [
        'Investment Proposal', 'Defining the Mandate', 'Strategic Asset Allocation',
        'Strategic Asset Allocation', 'Implemented Model', 'Composition of the Implemented Model',
        'Fees Summary', 'Portfolio Fee Structure', 'Fee Summary', 'Advisory Fee Schedule',
        'Portfolio Fee Structure: Notes', 'Long-Term Capital Market Assumptions']
    for slide in prs.slides:
        # every slide from the template's layout; no marker, no style slide
        assert slide.slide_layout.name == 'Content'
        assert not _notes(slide).strip()
        assert not any(shape.name.startswith('Style ·') for shape in slide.shapes)
    assert stampedProposalId(data) == UID


def test_placeholder_text_carries_no_formatting_of_its_own(placeholder):
    prs = Presentation(io.BytesIO(_deck()))
    for slide in prs.slides:
        for ph in slide.placeholders:
            for run in ph._element.iter(qn('a:rPr')):
                assert set(run.keys()) <= {'lang', 'dirty'}
                assert len(run) == 0                    # no fill, no face


def test_every_slide_has_its_page_number_and_no_uid(placeholder):
    prs = Presentation(io.BytesIO(_deck()))
    for number, slide in enumerate(prs.slides, 1):
        byIdx = {ph.placeholder_format.idx: ph for ph in slide.placeholders}
        assert 13 not in byIdx
        assert not any(UID in (sh.text_frame.text if sh.has_text_frame else '')
                       for sh in slide.shapes)
        fields = [f for f in byIdx[14]._element.iter(qn('a:fld'))]
        assert [f.get('type') for f in fields] == ['slidenum']
        assert fields[0].find(qn('a:t')).text == str(number)


def test_a_slide_has_a_short_subtitle_and_its_long_line_opens_the_footnotes(placeholder):
    prs = Presentation(io.BytesIO(_deck()))
    allocation = prs.slides[2]
    byIdx = {ph.placeholder_format.idx: ph for ph in allocation.placeholders}
    assert byIdx[10].text_frame.text == 'Comparing Allocations'
    assert byIdx[12].text_frame.paragraphs[0].text.startswith('USD · Hedged — ')


def test_the_tables_fit_the_templates_content_box_and_name_its_body_face(placeholder):
    template = houseTemplate.Template(PLACEHOLDER)
    left, top, width, height = template.box
    prs = Presentation(io.BytesIO(_deck()))
    tables = [shape for slide in prs.slides for shape in slide.shapes if shape.has_table]
    assert tables
    for shape in tables:
        assert shape.left / 12700.0 >= left - 0.01
        assert (shape.left + shape.width) / 12700.0 <= left + width + 0.01
        assert (shape.top + shape.height) / 12700.0 <= top + height + 0.01
        faces = {latin.get('typeface') for latin in shape._element.iter(qn('a:latin'))}
        assert faces == {'+mn-lt'}


def test_the_templates_theme_and_fonts_are_left_alone(placeholder):
    prs = Presentation(io.BytesIO(_deck()))
    template = Presentation(PLACEHOLDER)
    theme = prs.slide_master.part.part_related_by(RT.THEME).blob
    assert theme == template.slide_master.part.part_related_by(RT.THEME).blob
    fonts = prs.part._element.find(qn('p:embeddedFontLst'))
    original = template.part._element.find(qn('p:embeddedFontLst'))
    assert len(fonts) == len(original)                  # no second copy of a face


def test_the_deck_is_locked_in_the_template_too(placeholder):
    data = _deck()
    prs = Presentation(io.BytesIO(data))
    assert prs.part._element.find(qn('p:modifyVerifier')) is not None
    custom = prs.part.package.part_related_by(RT.CUSTOM_PROPERTIES)
    assert b'_MarkAsFinal' in custom.blob
    assert prs.core_properties.content_status == 'Final'


def test_the_cover_is_made_only_at_its_marker(tmp_path, monkeypatch):
    path = _template(tmp_path, lambda prs: _dropMarker(prs, 'cover'))
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    prs = Presentation(io.BytesIO(_deck()))
    assert 'Investment Proposal' not in _titles(prs)


def test_a_template_with_gaps_in_its_slide_files_makes_a_sound_file(tmp_path, monkeypatch):
    # the cover's marker out: the template's slide files now skip a number,
    # and a new slide named by the count would take an existing one's name
    path = _template(tmp_path, lambda prs: _dropMarker(prs, 'cover'))
    with zipfile.ZipFile(path) as archive:
        assert 'ppt/slides/slide2.xml' not in archive.namelist()
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    with zipfile.ZipFile(io.BytesIO(_deck())) as archive:
        names = archive.namelist()
    assert len(names) == len(set(names))


# ---- the marks -----------------------------------------------------------------------

def test_the_templates_own_slides_stay_and_the_tool_goes_where_marked(tmp_path, monkeypatch):
    def edit(prs):
        intro = _ownSlide(prs, 'About us', 'Speak to the history.\ntool: when fees')
        _textbox(intro, 'Words', [('We have been here since 1869.', False, None)])
        _moveSlide(prs, len(prs.slides) - 1, 2)          # after the cover's marker
        _ownSlide(prs, 'Closing thoughts')
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    assert titles[:3] == ['Investment Proposal', 'About us', 'Defining the Mandate']
    assert titles[-1] == 'Closing thoughts'
    about = prs.slides[1]
    assert [s.name for s in about.shapes if s.name == 'Words']
    assert next(s for s in about.shapes if s.name == 'Words').text_frame.text == \
        'We have been here since 1869.'
    # the tool's own line comes off the notes; the presenter's stays
    assert _notes(about).strip() == 'Speak to the history.'


def test_a_slide_whose_condition_fails_is_taken_out(tmp_path, monkeypatch):
    def edit(prs):
        _ownSlide(prs, 'Fees at a glance', 'tool: when fees')
        _ownSlide(prs, 'CASP only', 'tool: when casp')
        _ownSlide(prs, 'Private markets', 'tool: when private markets')
        _ownSlide(prs, 'Never', 'tool: template only')
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    priced = _titles(Presentation(io.BytesIO(_deck())))
    assert priced[-3:] == ['Fees at a glance', 'CASP only', 'Private markets']
    unpriced = _titles(Presentation(io.BytesIO(_deck(includeFees=False))))
    assert unpriced[-1] == 'Private markets'
    assert 'Fees at a glance' not in unpriced and 'CASP only' not in unpriced
    assert 'Never' not in priced + unpriced


def test_private_markets_slides_go_from_a_proposal_that_holds_none(tmp_path, monkeypatch):
    """A set of slides marked `tool: when private markets` is for a proposal
    whose Private Equity & Other Private Assets line has weight. One whose
    allocation leaves it out - ex-Alts - is delivered without any of them,
    and the slides around them close up."""
    import test_initial_allocation as ia

    def edit(prs):
        _ownSlide(prs, 'Private markets: the commitment', 'tool: when private markets')
        _ownSlide(prs, 'Private markets: how capital is called',
                  'Keep this short.\ntool: when private markets')
        _ownSlide(prs, 'Closing thoughts')
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    held = _titles(Presentation(io.BytesIO(_deck())))
    assert held[-3:] == ['Private markets: the commitment', 'Private markets: how capital is called',
                         'Closing thoughts']

    basis, plain = ia._book('USD', 'USD|Moderate|ex-Alts|0')
    private = sum(c['weightPct'] for c in plain['categories']
                  if rules.sleeveCategory(c['name']) == rules.PRIVATE_FUNDED_FROM)
    assert private == 0
    deck = writeDeck(basis, MANDATE, [plain], ia._sleeves(plain), rules.AUTO_SLEEVE_CATEGORIES,
                     ia.VARIANT, False, 'CASP', 'PMG Target', True, False,
                     assets=assetEstimates.forSlice('USD', 'Hedged'), proposalId=UID,
                     otherCharges=CHARGES)
    none = _titles(Presentation(io.BytesIO(deck)))
    assert not [t for t in none if t and t.startswith('Private markets')]
    assert none[-1] == 'Closing thoughts'


def test_a_slide_for_a_base_currency_goes_to_proposals_in_it_alone(tmp_path, monkeypatch):
    """D294: `tool: when base currency USD` keeps a slide for a proposal whose
    base currency is USD, and takes it out of every other; a line may name
    several, in any case, with or without commas."""
    import test_initial_allocation as ia

    def edit(prs):
        _ownSlide(prs, 'Our USD platform', 'tool: when base currency USD')
        _ownSlide(prs, 'Our GBP platform', 'tool: when base currency GBP')
        _ownSlide(prs, 'Our EUR platform', 'Say it in euros.\ntool: when base currency eur')
        _ownSlide(prs, 'Dollar or sterling', 'tool: when base currency USD, GBP')
        _ownSlide(prs, 'Closing thoughts')
    path = _template(tmp_path, edit)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    found = houseTemplate.report(path)
    assert found['problems'] == []
    conditions = [c for slide in found['slides'] for c in slide['conditions']
                  if c.startswith('base currency')]
    assert conditions == ['base currency USD', 'base currency GBP', 'base currency EUR',
                          'base currency USD, GBP']

    usd = _titles(Presentation(io.BytesIO(_deck())))
    assert usd[-3:] == ['Our USD platform', 'Dollar or sterling', 'Closing thoughts']
    assert 'Our GBP platform' not in usd and 'Our EUR platform' not in usd

    basis, book = ia._book('EUR', 'EUR|Higher Risk|Full|0')
    deck = writeDeck(basis, MANDATE, [book], ia._sleeves(book), rules.AUTO_SLEEVE_CATEGORIES,
                     ia.VARIANT, False, 'CASP', 'PMG Target', True, False,
                     assets=assetEstimates.forSlice('EUR', 'Hedged'), proposalId=UID,
                     otherCharges=CHARGES)
    eur = Presentation(io.BytesIO(deck))
    titles = _titles(eur)
    assert titles[-2:] == ['Our EUR platform', 'Closing thoughts']
    assert not [t for t in titles if t in ('Our USD platform', 'Our GBP platform',
                                           'Dollar or sterling')]
    # the tool's line comes off the notes, the slide's own stays
    kept = next(s for s, t in zip(eur.slides, titles) if t == 'Our EUR platform')
    assert _notes(kept).strip() == 'Say it in euros.'


def test_a_base_currency_the_tool_does_not_offer_is_named_by_the_check(tmp_path):
    def edit(prs):
        _ownSlide(prs, 'Typo', 'tool: when base currency USDD')
        _ownSlide(prs, 'Nothing named', 'tool: when base currency')
    found = houseTemplate.report(_template(tmp_path, edit))
    assert any('USDD - not a base currency the tool offers: it offers' in p and 'USD' in p
               for p in found['problems'])
    assert any('names no base currency' in p for p in found['problems'])


def test_a_slide_can_be_kept_from_or_for_an_implementation_type(tmp_path, monkeypatch):
    """D311: `tool: unless type PMG ESG` keeps a slide out of a deck under
    that type and in every other; `tool: when type ...` the other way round.
    A name is read in any case, and several may be named."""
    def edit(prs):
        _ownSlide(prs, 'Not for ESG', 'tool: unless type pmg esg')
        _ownSlide(prs, 'Not for Standard', 'Keep it.\ntool: unless type PMG Standard')
        _ownSlide(prs, 'ESG only', 'tool: when type PMG ESG')
        _ownSlide(prs, 'Standard or ESG', 'tool: when type PMG Standard, PMG ESG')
        _ownSlide(prs, 'Closing thoughts')
    path = _template(tmp_path, edit)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    found = houseTemplate.report(path)
    assert found['problems'] == []
    assert [c for slide in found['slides'] for c in slide['conditions'] if 'type' in c] == [
        'unless type PMG ESG', 'unless type PMG Standard', 'type PMG ESG', 'type PMG Standard, PMG ESG']

    golden, implementation = _golden()
    assert implementation['variant'] == 'PMG Standard'
    standard = Presentation(io.BytesIO(_deck()))
    titles = _titles(standard)
    assert titles[-3:] == ['Not for ESG', 'Standard or ESG', 'Closing thoughts']
    assert 'Not for Standard' not in titles and 'ESG only' not in titles

    # the same template for an ESG proposal: every condition turned the other way
    slides = [s for s in houseTemplate.Template(path).slides if any('type' in c for c in s.conditions)]
    context = pptWriter.deckContext({}, None, 'USD', 'PMG ESG')
    assert [s.conditions for s in slides if s.keepFor(context)] == [
        ['unless type PMG Standard'], ['type PMG ESG'], ['type PMG Standard, PMG ESG']]
    # and a deck with no type known keeps only the "unless" slides
    assert [s.keepFor(pptWriter.deckContext({}, None, 'USD')) for s in slides] == [
        True, True, False, False]


def test_a_type_condition_reads_a_former_name_as_the_new(tmp_path, monkeypatch):
    """A template written before a type was renamed still finds it (D287)."""
    from cyrus_pmg.pmgService.scenario import renames
    monkeypatch.setitem(renames.RENAMED, 'PMG Sustainable', 'PMG ESG')
    found = houseTemplate.report(_template(tmp_path, lambda prs: _ownSlide(
        prs, 'Old name', 'tool: unless type PMG Sustainable')))
    assert found['problems'] == []
    assert found['slides'][-1]['conditions'] == ['unless type PMG ESG']


def test_a_type_the_tool_does_not_have_is_named_by_the_check(tmp_path):
    def edit(prs):
        _ownSlide(prs, 'Typo', 'tool: unless type ESGG')
        _ownSlide(prs, 'Nothing named', 'tool: when type')
        _ownSlide(prs, 'Not a type', 'tool: unless fees')
    found = houseTemplate.report(_template(tmp_path, edit))
    assert any('esgg - not an implementation type the tool has: it has' in p and 'PMG ESG' in p
               for p in found['problems'])
    assert any('names no implementation type' in p for p in found['problems'])
    assert any('"tool: unless fees" is not a condition the tool knows' in p for p in found['problems'])


def test_the_marks_order_is_the_decks_order(tmp_path, monkeypatch):
    # the assumptions' marker moved up to sit before the allocation's
    path = _template(tmp_path, lambda prs: _moveSlide(prs, 12, 2))
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    titles = _titles(Presentation(io.BytesIO(_deck())))
    assert titles[1] == 'Long-Term Capital Market Assumptions'
    assert titles[2:4] == ['Defining the Mandate', 'Strategic Asset Allocation']


def test_a_tool_slide_with_no_marker_goes_at_the_end(tmp_path, monkeypatch):
    def edit(prs):
        _ownSlide(prs, 'Appendix')
        _dropMarker(prs, 'composition')
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    titles = _titles(Presentation(io.BytesIO(_deck())))
    assert titles[-2:] == ['Appendix', 'Composition of the Implemented Model']
    assert houseTemplate.report(str(tmp_path / 'template.pptx'))['unmarked'] == ['composition']


def test_a_marker_that_does_not_apply_takes_its_slides_out_with_it(tmp_path, monkeypatch):
    def edit(prs):
        for slide in prs.slides:
            if _notes(slide).strip() == 'tool: composition':
                slide.notes_slide.notes_text_frame.text = 'tool: composition\ntool: when casp'
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    titles = _titles(Presentation(io.BytesIO(_deck(includeFees=False))))
    assert 'Composition of the Implemented Model' not in titles
    assert titles[-1] == 'Long-Term Capital Market Assumptions'


def test_fields_take_their_own_formatting_even_across_runs(tmp_path, monkeypatch):
    def edit(prs):
        slide = _ownSlide(prs, 'Fee Summary', 'tool: when fees')
        _textbox(slide, 'Total', [('Total cost ', False, None), ('{{tot', True, 'FFFFFF'),
                                  ('alCost}}', False, None), (' a year', False, None)])
        _textbox(slide, 'Mandate', [('Based on a {{mandateSize}} portfolio for {{primaryPwa}}',
                                     False, None)])
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    prs = Presentation(io.BytesIO(_deck()))
    slide = prs.slides[len(prs.slides) - 1]
    total = next(s for s in slide.shapes if s.name == 'Total').text_frame.paragraphs[0]
    expected = pptWriter.fieldValues(_model(), MANDATE, UID)['totalCost']
    assert total.text == 'Total cost {} a year'.format(expected)
    figure = next(r for r in total.runs if r.text == expected)
    assert figure.font.bold and str(figure.font.color.rgb) == 'FFFFFF'
    mandate = next(s for s in slide.shapes if s.name == 'Mandate').text_frame.text
    assert mandate == 'Based on a $25m portfolio for J. Mercer'


def test_a_cover_of_the_templates_own_takes_the_month_and_year_of_the_export(tmp_path, monkeypatch):
    # the house cover's date is a field: the month and year the deck is made (D248)
    import datetime

    def edit(prs):
        slide = _ownSlide(prs, 'Investment Proposal')
        _textbox(slide, 'Date', [('{{monthYear}}', False, 'FFFFFF')])
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    prs = Presentation(io.BytesIO(_deck()))
    slide = prs.slides[len(prs.slides) - 1]
    date = next(s for s in slide.shapes if s.name == 'Date').text_frame.paragraphs[0]
    assert date.text == datetime.date.today().strftime('%B %Y')
    assert str(date.runs[0].font.color.rgb) == 'FFFFFF'


def test_the_fee_fields_are_the_models_own_figures():
    model = _model()
    values = pptWriter.fieldValues(model, MANDATE, UID)
    items = [i for g in model['groups'] for i in g['items']]
    fee = sum(i['printedPct'] * i['managementFee'] for i in items) / 100.0
    cost = sum(i['printedPct'] * float(i['productCost']) for i in items) / 100.0
    assert values['advisoryFee'] == '{:.2f}%'.format(fee)
    assert values['productCost'] == '{:.2f}%'.format(cost)
    assert values['totalCost'] == values['weightedCost'] == '{:.2f}%'.format(
        model['total']['wtdFeeBp'] / 100.0)
    assert values['initialCost'] == '{:.2f}%'.format(model['initial']['total']['wtdFeeBp'] / 100.0)
    assert values['mandateSize'] == '$25m' and 'proposalUid' not in values
    unpriced = pptWriter.fieldValues(_model(includeFees=False), MANDATE, UID, priced=False)
    assert 'totalCost' not in unpriced and 'advisoryFee' not in unpriced


def test_a_field_with_no_figure_refuses_the_export(placeholder):
    # the PWA has entered every charge but the equity one: Fees Summary
    # quotes it, so the deck is refused with the slide and the charge named
    short = dict(CHARGES)
    short.pop('equityTradeBps')
    with pytest.raises(TemplateError) as raised:
        _deck(charges=short, schedule='RDR')
    assert 'Slide 8' in raised.value.message and '{{equityTradeBps}}' in raised.value.message
    with pytest.raises(TemplateError):
        _deck(charges=short)                          # CASP quotes it too (D247)
    assert 'the PWA has not entered the equity transaction charge' in raised.value.message
    # the custody fee stands at its default, the trade sizes are fixed
    _deck(schedule='RDR', charges={k: v for k, v in CHARGES.items()
                                   if k not in ('custodyFee', 'fxHighEdge', 'fxLowEdge')})
    # unpriced, Fees Summary is not delivered and nothing is asked for
    _deck(includeFees=False, charges={})


@pytest.mark.parametrize('notes,words', [
    ('tool: comparing allocations', 'not a slide the tool makes'),
    ('tool: when rdr', 'condition the tool does not know'),
])
def test_a_mark_the_tool_does_not_know_is_refused_with_its_slide(tmp_path, monkeypatch, notes, words):
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING,
                       _template(tmp_path, lambda prs: _ownSlide(prs, 'Odd', notes)))
    with pytest.raises(TemplateError) as raised:
        _deck()
    assert 'Slide 14' in raised.value.message and words in raised.value.message


def test_an_unknown_field_or_area_is_refused(tmp_path):
    def edit(prs):
        slide = _ownSlide(prs, 'Odd')
        _textbox(slide, 'Field', [('{{advisoryFees}}', False, None)])
        _textbox(slide, 'tool: fee ladder', [('', False, None)])
    found = houseTemplate.report(_template(tmp_path, edit))
    assert any('{{advisoryFees}}' in p for p in found['problems'])
    assert any('"tool: fee ladder"' in p for p in found['problems'])


def test_an_area_with_nothing_to_draw_takes_its_slide_out(tmp_path, monkeypatch):
    # the schedule's own condition off: priced by RDR, its tier table has
    # nothing to draw, and the slide goes all the same
    def edit(prs):
        for slide in prs.slides:
            if any(shape.name == 'tool: fee-ladder' for shape in slide.shapes):
                slide.notes_slide.notes_text_frame.text = 'For the presenter.'
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    results, implementation = _golden()
    rdr = writeDeck(BASIS, MANDATE, results, implementation['sleeves'],
                    rules.AUTO_SLEEVE_CATEGORIES, implementation['variant'],
                    implementation['tacticalTilt'], 'RDR', implementation['feeLevel'], True,
                    implementation['volPremium'], assets=assetEstimates.forSlice('USD', 'Hedged'),
                    proposalId=UID, otherCharges=CHARGES)
    assert 'Advisory Fee Schedule' not in _titles(Presentation(io.BytesIO(rdr)))
    assert 'Advisory Fee Schedule' in _titles(Presentation(io.BytesIO(_deck())))


def _assumptionsArea(prs):
    """The assumptions marker made the template's own slide, with its own
    disclaimer and a rectangle named for the table (D249)."""
    for slide in prs.slides:
        if _notes(slide).strip() == 'tool: assumptions':
            slide.notes_slide.notes_text_frame.text = ''
            for ph in slide.placeholders:
                if ph.placeholder_format.idx == 0:
                    ph.text = 'Long-Term Capital Market Assumptions (house)'
            _textbox(slide, 'Disclaimer', [('Past performance is no guarantee.', False, None)])
            area = slide.shapes.add_shape(1, Inches(0.4), Inches(1.4), Inches(9.2), Inches(4.6))
            area.name = 'tool: assumptions'


def test_the_assumptions_table_can_be_drawn_on_the_templates_own_slide(tmp_path, monkeypatch):
    path = _template(tmp_path, _assumptionsArea)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    found = houseTemplate.report(path)
    assert found['unmarked'] == [] and found['problems'] == []
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    assert 'Long-Term Capital Market Assumptions' not in titles
    slide = prs.slides[titles.index('Long-Term Capital Market Assumptions (house)')]
    names = [shape.name for shape in slide.shapes]
    assert 'Disclaimer' in names and 'tool: assumptions' not in names
    table, = [shape for shape in slide.shapes if shape.has_table]
    assert (table.left, table.top) == (Inches(0.4), Inches(1.4))
    assert table.width <= Inches(9.2) + 12700 and table.height <= Inches(4.6) + 12700
    heads = [cell.text_frame.text for cell in table.table.rows[1].cells]
    assert 'Volatility' in heads and 'Hedging Ratio' in heads


def test_a_custom_portfolio_takes_the_assumptions_slide_out_with_its_area(tmp_path, monkeypatch):
    # nobody analysed a custom portfolio: no assumptions, and the house slide
    # that would carry them goes too (D249, as D171)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, _assumptionsArea))
    golden, implementation = _golden()
    template = houseTemplate.Template(houseTemplate.configuredPath())
    model = dict(_model(), customPortfolio={'profileLabel': 'Moderate'})
    slides = pptWriter.planDeck(
        BASIS, MANDATE, golden, model, assetEstimates.forSlice('USD', 'Hedged'),
        True, implementation['variant'], implementation['feeSchedule'],
        implementation['feeLevel'], UID, box=template.box, restyle=True, areas=template.areas)
    assert not [s for s in slides if s.get('mark') == 'assumptions']


def _houseStrategic(prs):
    """The two strategic markers made the template's own slides, each with
    its disclaimer and its table's rectangle (D250)."""
    for slide in prs.slides:
        mark = _notes(slide).strip()
        if mark in ('tool: comparing-allocations', 'tool: risk-return'):
            name = mark[len('tool: '):]
            slide.notes_slide.notes_text_frame.text = ''
            for ph in slide.placeholders:
                if ph.placeholder_format.idx == 0:
                    ph.text = name + ' (house)'
            _textbox(slide, 'Disclaimer', [('Disclaimer for ' + name, False, None)])
            shape = slide.shapes.add_shape(1, Inches(0.4), Inches(1.4), Inches(9.2), Inches(4.9))
            shape.name = 'tool: ' + name


@pytest.mark.parametrize('count', [1, 4])
def test_each_strategic_table_on_its_own_house_slide_disclaimers_kept(tmp_path, monkeypatch, count):
    path = _template(tmp_path, _houseStrategic)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    found = houseTemplate.report(path)
    assert found['problems'] == [] and found['unmarked'] == []
    golden, _ = _golden()
    prs = Presentation(io.BytesIO(_deck(results=_four(golden)[:count])))
    titles = _titles(prs)
    assert 'Strategic Asset Allocation' not in titles
    for title in ('comparing-allocations (house)', 'risk-return (house)'):
        slide = prs.slides[titles.index(title)]
        names = [shape.name for shape in slide.shapes]
        assert 'Disclaimer' in names and not any(n.startswith('tool:') for n in names)
        table, = [shape for shape in slide.shapes if shape.has_table]
        assert (table.left, table.top) == (Inches(0.4), Inches(1.4))


def test_the_pairs_area_is_not_one_the_tool_knows(tmp_path):
    # the combined slide is gone from templates (D251), its area with it
    def edit(prs):
        slide = _ownSlide(prs, 'Both')
        slide.shapes.add_shape(1, Inches(1), Inches(1), Inches(4), Inches(3)).name = \
            'tool: allocation-and-risk'
    found = houseTemplate.report(_template(tmp_path, edit))
    assert any('allocation-and-risk' in p for p in found['problems'])


def _houseModel(tmp_path, height=4.9, logo=True, field=True):
    """The implemented-model and composition markers made the template's own
    slides, each with its footnote, a logo and a rectangle for the tool (D252)."""
    from PIL import Image
    png = str(tmp_path / 'logo.png')
    Image.new('RGB', (20, 10), (200, 30, 30)).save(png)

    def edit(prs):
        for slide in prs.slides:
            mark = _notes(slide).strip()
            if mark in ('tool: implemented-model', 'tool: composition'):
                name = mark[len('tool: '):]
                slide.notes_slide.notes_text_frame.text = 'For the presenter.'
                for ph in slide.placeholders:
                    if ph.placeholder_format.idx == 0:
                        ph.text = name + ' (house)'
                _textbox(slide, 'Footnote', [('Footnote for ' + name
                                              + (' as at {{date}}' if field else ''), False, None)])
                if logo:
                    slide.shapes.add_picture(png, Inches(9), Inches(0.2), Inches(0.4), Inches(0.2))
                shape = slide.shapes.add_shape(1, Inches(0.4), Inches(1.4), Inches(9.2),
                                               Inches(height if name == 'implemented-model' else 4.9))
                shape.name = 'tool: ' + name
    return edit


def _pages(prs, title):
    return [slide for slide, t in zip(prs.slides, _titles(prs)) if t == title]


def test_the_implemented_model_and_composition_draw_on_the_templates_own_slides(tmp_path, monkeypatch):
    path = _template(tmp_path, _houseModel(tmp_path))
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    found = houseTemplate.report(path)
    assert found['problems'] == [] and found['unmarked'] == []
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    assert 'Implemented Model' not in titles and 'Composition of the Implemented Model' not in titles
    model, = _pages(prs, 'implemented-model (house)')
    names = [shape.name for shape in model.shapes]
    assert 'Footnote' in names and not any(n.startswith('tool:') for n in names)
    table, = [shape for shape in model.shapes if shape.has_table]
    assert (table.left, table.top) == (Inches(0.4), Inches(1.4))
    assert table.table.rows[0].cells[0].text_frame.text == 'Categories & Asset Classes'
    charts, = _pages(prs, 'composition (house)')
    frames = [shape for shape in charts.shapes if shape.has_chart]
    assert len(frames) == 5
    for frame in frames:
        assert frame.left >= Inches(0.4) - 12700 and frame.left + frame.width <= Inches(9.6) + 12700
        assert frame.top >= Inches(1.4) - 12700 and frame.top + frame.height <= Inches(6.3) + 12700
    assert 'Footnote' in [shape.name for shape in charts.shapes]


def test_a_long_implementation_runs_on_over_copies_of_the_house_slide(tmp_path, monkeypatch):
    def edit(prs):
        _houseModel(tmp_path, height=1.6)(prs)
        _addSections(prs)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    data = _deck()
    prs = Presentation(io.BytesIO(data))
    pages = _pages(prs, 'implemented-model (house)')
    assert len(pages) > 1
    titles = _titles(prs)
    first = titles.index('implemented-model (house)')
    assert titles[first:first + len(pages)] == ['implemented-model (house)'] * len(pages)
    import datetime
    footnote = 'Footnote for implemented-model as at ' + datetime.date.today().strftime('%d %B %Y')
    rows = 0
    for page in pages:
        # each copy as the slide was: its footnote, its field filled, its logo
        texts = {shape.name: shape.text_frame.text for shape in page.shapes if shape.has_text_frame}
        assert texts['Footnote'] == footnote
        picture, = [shape for shape in page.shapes if shape.shape_type == 13]
        assert picture.image.blob
        table, = [shape for shape in page.shapes if shape.has_table]
        assert (table.left, table.top) == (Inches(0.4), Inches(1.4))
        assert table.table.rows[0].cells[0].text_frame.text == 'Categories & Asset Classes'
        rows += len(table.table.rows) - 1
        assert not page.has_notes_slide or 'tool:' not in page.notes_slide.notes_text_frame.text
    assert rows > len(_pages(prs, 'implemented-model (house)')[0].shapes[-1].table.rows) - 1
    # every slide in a section once, in order; page numbers run on
    slideIds = [e.get('id') for e in prs.slides._sldIdLst]
    sections = prs.part._element.findall('.//{%s}section' % _P14)
    assert sum([[e.get('id') for e in s.iter('{%s}sldId' % _P14)] for s in sections], []) == slideIds
    for number, slide in enumerate(prs.slides, 1):
        fields = [f for f in slide._element.iter(qn('a:fld')) if f.get('type') == 'slidenum']
        assert all(f.find(qn('a:t')).text == str(number) for f in fields)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        for name in names:
            if name.startswith('ppt/slides/_rels/'):
                for rel in etree.fromstring(archive.read(name)):
                    if rel.get('TargetMode') != 'External':
                        target = os.path.normpath(os.path.join('ppt/slides', rel.get('Target')))
                        assert target in names, (name, target)


def test_the_area_of_one_slide_only_runs_on_where_it_has_the_slide_to_itself(tmp_path, monkeypatch):
    def edit(prs):
        _houseModel(tmp_path, height=1.6)(prs)
        for slide in prs.slides:
            if any(shape.name == 'tool: implemented-model' for shape in slide.shapes):
                slide.shapes.add_shape(1, Inches(0.4), Inches(6.4), Inches(3), Inches(0.5)).name = \
                    'tool: assumptions'
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    with pytest.raises(TemplateError) as raised:
        _deck()
    assert 'runs onto a second slide' in raised.value.message


def _houseFees(height):
    """The fee-structure marker made the template's own slide, its footnote
    and a rectangle for the table (D253)."""
    def edit(prs):
        for slide in prs.slides:
            if _notes(slide).strip() == 'tool: fee-structure':
                slide.notes_slide.notes_text_frame.text = ''
                for ph in slide.placeholders:
                    if ph.placeholder_format.idx == 0:
                        ph.text = 'fee-structure (house)'
                _textbox(slide, 'Footnote', [('¹ Each weight times the cost.', False, None)])
                shape = slide.shapes.add_shape(1, Inches(0.4), Inches(1.4), Inches(9.2), Inches(height))
                shape.name = 'tool: fee-structure'
    return edit


def test_the_fee_structure_runs_on_over_copies_of_the_house_slide(tmp_path, monkeypatch):
    path = _template(tmp_path, _houseFees(1.6))
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    assert houseTemplate.report(path)['unmarked'] == []
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    assert 'Portfolio Fee Structure' not in titles
    pages = _pages(prs, 'fee-structure (house)')
    assert len(pages) > 1
    first = titles.index('fee-structure (house)')
    assert titles[first:first + len(pages)] == ['fee-structure (house)'] * len(pages)
    for page in pages:
        assert 'Footnote' in [shape.name for shape in page.shapes]
        table, = [shape for shape in page.shapes if shape.has_table]
        assert (table.left, table.top) == (Inches(0.4), Inches(1.4))
        heads = [cell.text_frame.text for row in list(table.table.rows)[:2] for cell in row.cells]
        assert 'Weighted Average Cost¹' in heads


def test_unpriced_the_house_fee_slide_shows_the_weights_or_its_condition_takes_it_out(
        tmp_path, monkeypatch):
    # a private-markets book unpriced: its weights alone in the rectangle
    # (D176), unless the slide's notes keep it for priced proposals
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, _houseFees(4.9)))
    prs = Presentation(io.BytesIO(_deck(includeFees=False, charges={})))
    page, = _pages(prs, 'fee-structure (house)')
    table, = [shape for shape in page.shapes if shape.has_table]
    heads = [cell.text_frame.text for row in list(table.table.rows)[:2] for cell in row.cells]
    assert 'Allocation' in heads and 'Target' in heads and 'Product Cost' not in heads

    def fees(prs):
        _houseFees(4.9)(prs)
        for slide in prs.slides:
            if any(shape.name == 'tool: fee-structure' for shape in slide.shapes):
                slide.notes_slide.notes_text_frame.text = 'tool: when fees'
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, fees, name='fees.pptx'))
    assert not _pages(Presentation(io.BytesIO(_deck(includeFees=False, charges={}))),
                      'fee-structure (house)')


def test_a_slide_with_both_a_marker_and_a_rectangle_is_refused_by_name(tmp_path, monkeypatch):
    # the marker would replace the slide whole and the rectangle never be
    # drawn: the slide left the deck unseen (D254)
    def edit(prs):
        _houseStrategic(prs)
        for slide in prs.slides:
            if any(shape.name == 'tool: risk-return' for shape in slide.shapes):
                slide.notes_slide.notes_text_frame.text = 'tool: risk-return'
    path = _template(tmp_path, edit)
    problems = houseTemplate.report(path)['problems']
    assert len(problems) == 1
    assert 'take the "tool: risk-return" line out of its notes' in problems[0]
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    with pytest.raises(TemplateError) as raised:
        _deck()
    assert 'replaces the whole slide' in raised.value.message


# ---- what a house template may carry ----------------------------------------------------

def _addSections(prs):
    """Two sections: the cover's marker alone, then everything else."""
    ids = [e.get('id') for e in prs.slides._sldIdLst]
    sections = ''.join(
        '<p14:section name="{}" id="{{{}}}"><p14:sldIdLst>{}</p14:sldIdLst></p14:section>'.format(
            name, guid, ''.join('<p14:sldId id="{}"/>'.format(i) for i in members))
        for name, guid, members in (('Opening', '6A0A3A57-0000-4000-8000-000000000001', ids[:2]),
                                    ('Body', '6A0A3A57-0000-4000-8000-000000000002', ids[2:])))
    root = prs.part._element
    extLst = root.find(qn('p:extLst'))
    if extLst is None:
        extLst = etree.SubElement(root, qn('p:extLst'))
    extLst.append(parse_xml(
        '<p:ext xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" uri="{}">'
        '<p14:sectionLst xmlns:p14="{}">{}</p14:sectionLst></p:ext>'.format(
            _SECTIONS_URI, _P14, sections)))


def test_the_templates_sections_stay_true(tmp_path, monkeypatch):
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, _addSections))
    prs = Presentation(io.BytesIO(_deck()))
    slideIds = [e.get('id') for e in prs.slides._sldIdLst]
    sections = prs.part._element.findall('.//{%s}section' % _P14)
    members = [[e.get('id') for e in s.iter('{%s}sldId' % _P14)] for s in sections]
    assert sum(members, []) == slideIds                  # every slide once, in order
    assert members[0] == slideIds[:1]                    # the style slide left; the cover stayed


def test_a_templates_own_custom_properties_are_kept(tmp_path, monkeypatch):
    label = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties '
             'xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
             'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
             '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" '
             'name="Classification"><vt:lpwstr>Internal</vt:lpwstr></property></Properties>')

    def edit(prs):
        package = prs.part.package
        part = Part(PackURI('/docProps/custom.xml'),
                    'application/vnd.openxmlformats-officedocument.custom-properties+xml',
                    package, label.encode('utf-8'))
        package.relate_to(part, RT.CUSTOM_PROPERTIES)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    prs = Presentation(io.BytesIO(_deck()))
    custom = prs.part.package.part_related_by(RT.CUSTOM_PROPERTIES).blob
    assert b'Classification' in custom and b'_MarkAsFinal' in custom
    assert b'pid="3"' in custom
    parts = [str(p.partname) for p in prs.part.package.iter_parts()]
    assert parts.count('/docProps/custom.xml') == 1


def test_a_stock_layout_is_read_by_its_placeholders_types(tmp_path, monkeypatch):
    """Office's own Title and Content layout: no subtitle and no footnotes
    placeholder, a title, an object box, a footer and a slide number. The
    roles are found all the same, and the ones it lacks are left out."""
    stock = Presentation()
    path = str(tmp_path / 'stock.pptx')
    layout = stock.slide_layouts[1]
    marker = stock.slides.add_slide(layout)
    marker.notes_slide.notes_text_frame.text = 'tool: implemented-model'
    stock.save(path)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, path)
    monkeypatch.setenv(houseTemplate.LAYOUT_SETTING, layout.name)
    found = houseTemplate.report(path)
    assert found['problems'] == []
    assert found['roles']['subtitle'] is None and found['roles']['footnotes'] is None
    assert 'uid' not in found['roles']
    titles = _titles(Presentation(io.BytesIO(_deck())))
    assert titles[0] == 'Implemented Model'
    assert 'Investment Proposal' not in titles           # no cover marker, no cover


def test_a_missing_layout_is_named_with_the_ones_there_are(tmp_path, monkeypatch):
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, PLACEHOLDER)
    monkeypatch.setenv(houseTemplate.LAYOUT_SETTING, 'Content Slide')
    with pytest.raises(TemplateError) as raised:
        _deck()
    assert 'no layout named "Content Slide"' in raised.value.message
    assert '"Content"' in raised.value.message


def test_a_template_that_is_not_there_is_refused(monkeypatch, tmp_path):
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, str(tmp_path / 'missing.pptx'))
    with pytest.raises(TemplateError):
        _deck()


# ---- the strategic slides (step 2 of the plan) -------------------------------------------

def _four(results):
    return list(results) + [dict(r, name=r['name'] + ' (B)', header=r['header']) for r in results]


def _templatePlan(results=None):
    golden, implementation = _golden()
    template = houseTemplate.Template(PLACEHOLDER)
    return pptWriter.planDeck(
        BASIS, MANDATE, results or golden, _model(), assetEstimates.forSlice('USD', 'Hedged'),
        True, implementation['variant'], implementation['feeSchedule'],
        implementation['feeLevel'], UID, box=template.box, restyle=True)


def _labels(doc):
    return [str(doc.rows[r].cells[1].value or '').strip() for r in sorted(doc.rows)
            if 1 in doc.rows[r].cells]


@pytest.mark.parametrize('count', [1, 2, 3, 4])
def test_each_strategic_table_has_a_slide_of_its_own_whatever_the_count(count):
    # one portfolio too: the user's rule, no combined slide in a template (D251)
    golden, _ = _golden()
    results = _four(golden)[:count]
    slides = _templatePlan(results)
    strategic = [s for s in slides if s.get('mark') in ('comparing-allocations', 'risk-return')]
    assert [(s['heading'], s['short']) for s in strategic] == [
        ('Strategic Asset Allocation', 'Comparing Allocations'),
        ('Strategic Asset Allocation', 'Risk and Return Analysis')]
    for slide in strategic:
        plan, = slide['tables']
        assert plan.font >= pptWriter.MIN_PT
        assert sum(plan.heights) <= plan.box[3] + 1e-6


def test_a_template_area_for_either_table_keeps_them_apart():
    golden, implementation = _golden()
    template = houseTemplate.Template(PLACEHOLDER)
    slides = pptWriter.planDeck(
        BASIS, MANDATE, golden, _model(), assetEstimates.forSlice('USD', 'Hedged'),
        True, implementation['variant'], implementation['feeSchedule'],
        implementation['feeLevel'], UID, box=template.box, restyle=True,
        areas={'comparing-allocations': template.box})
    strategic = [(s['kind'], s['mark']) for s in slides
                 if s.get('mark') in ('comparing-allocations', 'risk-return')]
    assert strategic == [('area', 'comparing-allocations'), ('table', 'risk-return')]


def test_the_delivered_deck_opens_without_a_repair(placeholder):
    # a shape tree after its extension list is a file PowerPoint repairs, and
    # the repair takes the layout: every placeholder loses its place (D245)
    order = ('bg', 'spTree', 'custDataLst', 'controls', 'extLst')
    for data in (open(PLACEHOLDER, 'rb').read(), open(SLIDES_FILE, 'rb').read(), _deck()):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if not name.endswith('.xml') or not name.startswith('ppt/') or '_rels' in name:
                    continue
                root = etree.fromstring(archive.read(name))
                for csld in root.iter(qn('p:cSld')):
                    kids = [etree.QName(k).localname for k in csld if isinstance(k.tag, str)]
                    assert kids == sorted(kids, key=order.index), name
            rels = archive.read('ppt/_rels/presentation.xml.rels').decode()
            presentation = archive.read('ppt/presentation.xml').decode()
            if 'relationships/notesMaster"' in rels:
                assert '<p:notesMasterIdLst>' in presentation


def test_the_allocation_is_the_scenarios_own_groups_and_lines():
    from cyrus_pmg.pmgService.scenario import sheetDoc
    golden, _ = _golden()
    doc = sheetDoc.buildComparingDoc(golden)
    order, assets = sheetDoc._categoryOrder(golden)
    labels = _labels(doc)
    assert labels[:3] == ['', '', '']                       # the three header rows
    expected = []
    for name in order:
        expected.append(name)
        if assets[name] != [name]:
            expected += assets[name]
    assert labels[3:3 + len(expected)] == expected
    assert labels[3 + len(expected):] == ['Total', '', sheetDoc.MEAN_RETURN_LABEL, 'Volatility',
                                          'Sharpe Ratio', sheetDoc.VAR_YEAR_LABEL]   # '' the spacer
    assert 'Hybrid Fixed Income' not in labels             # the table's groups, not the model's
    # every group's lines add up to it as printed, in every column
    rows = sorted(doc.rows)
    groups = [r for r in rows if r in doc.sections][:len(order)]
    for start, end in zip(groups, groups[1:] + [rows[3 + len(expected)]]):
        for column in range(2, 2 + len(golden)):
            group = round(doc.rows[start].cells[column].value * 100, 1)
            lines = [doc.rows[r].cells[column].value * 100 for r in range(start + 1, end)]
            if lines:
                assert round(sum(lines), 1) == group
    names = [doc.rows[2].cells[c].value for c in range(2, 2 + len(golden))]
    kinds = [doc.rows[3].cells[c].value for c in range(2, 2 + len(golden))]
    assert names == ['Moderate', 'Conservative'] and kinds == ['Full', 'Full']
    assert doc.rows[1].cells[2].value == 'Proposed Allocation'
    assert doc.rows[1].cells[3].value == 'For Comparison'
    var = next(r for r in rows if 1 in doc.rows[r].cells
               and doc.rows[r].cells[1].value == sheetDoc.VAR_YEAR_LABEL)
    premium = next(p for p in golden[0]['premia'] if p['group'].startswith('Value at Risk')
                   and p['horizon'] == 'Over 1 Year')
    assert doc.rows[var].cells[2].value == pytest.approx(abs(premium['nominalPct']) / 100.0)


def test_a_group_whose_one_line_is_itself_prints_once():
    from cyrus_pmg.pmgService.scenario import sheetDoc
    golden, _ = _golden()
    lonely = json.loads(json.dumps(golden))
    for result in lonely:
        result['categories'].append({'name': 'Asset Allocation Strategies', 'weightPct': 0.0,
                                     'assets': [{'reportingName': 'Asset Allocation Strategies',
                                                 'weightPct': 0.0}]})
    lonely[0]['categories'][-1]['weightPct'] = 2.0
    lonely[0]['categories'][-1]['assets'][0]['weightPct'] = 2.0
    labels = _labels(sheetDoc.buildComparingDoc(lonely))
    assert labels.count('Asset Allocation Strategies') == 1


def test_the_risk_slide_has_the_groups_metrics_every_period_and_three_horizons():
    from cyrus_pmg.pmgService.scenario import sheetDoc
    golden, _ = _golden()
    doc = sheetDoc.buildReturnRiskDoc(golden)
    labels = _labels(doc)
    order, _ = sheetDoc._categoryOrder(golden)
    assert labels[3:3 + len(order)] == order
    periods = [s['period'] for s in golden[0]['stress']]
    shown = [l for l in labels if l.split(' (')[0] in periods]
    assert [l.split(' (')[0] for l in shown] == periods       # every period, in order
    assert 'Oil Embargo (Jan 73 – Sep 74)' in shown and 'Bond Crisis' in shown
    assert labels[-4:] == ['Value at Risk with 99% Confidence', 'Over 1 Month', 'Over 1 Year',
                           'Over 3 Years']
    assert not any('Conditional' in l or 'Probability' in l for l in labels)
    assert doc.signRules and doc.signRules[0][4:] == (sheetDoc.STRESS_NEG, sheetDoc.STRESS_POS)


def test_the_strategic_tables_take_the_templates_colours(placeholder):
    golden, _ = _golden()
    prs = Presentation(io.BytesIO(_deck(results=_four(golden))))
    allocation = next(shape for shape in prs.slides[2].shapes if shape.has_table)
    xml = etree.tostring(allocation._element).decode()
    # every colour the theme's, bar the proposed column's 242:246:250 (D276)
    assert {e.get('val') for e in allocation._element.iter(qn('a:srgbClr'))} == {'F2F6FA'}
    risk = next(shape for shape in prs.slides[2].shapes if shape.has_table)
    inks = {e.get('val') for e in risk._element.iter(qn('a:srgbClr'))}
    from cyrus_pmg.pmgService.scenario import sheetDoc
    assert inks <= {sheetDoc.STRESS_NEG, sheetDoc.STRESS_POS, 'F2F6FA'}   # but losses, gains and the shading (D276)



# ---- the fee slides from what the tool holds (step 3 of the plan) --------------------------

def _rows(table):
    return [[cell.text_frame.text for cell in row.cells] for row in table.rows]


def test_the_implemented_model_has_no_fee_columns_in_a_template(placeholder):
    prs = Presentation(io.BytesIO(_deck()))
    model = prs.slides[_titles(prs).index('Implemented Model')]
    table = next(shape for shape in model.shapes if shape.has_table).table
    heads = [cell.text_frame.text for cell in table.rows[0].cells]
    assert 'Product Cost' not in heads and 'Mgmt fee' not in heads
    assert not any(h.startswith('Wtd') for h in heads)
    assert 'Allocation (%)' in heads


def test_portfolio_fee_structure_totals_100_and_carries_the_fees(placeholder):
    from cyrus_pmg.pmgService.scenario import sheetDoc
    model = _model()
    doc = sheetDoc.buildFeeStructureDoc(model)
    heads = [doc.rows[2].cells[c].value for c in sorted(doc.rows[2].cells)]
    assert heads == [None, None, 'Initial', 'Target', 'Product Cost', 'Mgmt Fee', 'Initial', 'Target']
    # (D268, D271) three groups, each named above its pair: Allocation,
    # Cost/Fees, Weighted Average Cost¹, a white gap before the second and third
    groups = [(doc.rows[1].cells[c].value, c) for c in (3, 5, 7)]
    assert groups == [('Allocation', 3), ('Cost/Fees', 5), ('Weighted Average Cost¹', 7)]
    assert {(1, 3, 1, 4), (1, 5, 1, 6), (1, 7, 1, 8)} <= set(doc.merges)
    for row in (1, 2):
        assert doc.rows[row].cells[5].border['left'] == doc.rows[row].cells[4].border['right'] \
            == sheetDoc.FEE_GAP
        assert doc.rows[row].cells[7].border['left'] == sheetDoc.FEE_GAP
        assert 'left' not in (doc.rows[row].cells[3].border or {}), 'no gap before the first group'
    assert all(doc.rows[1].cells[c].border['bottom'] == sheetDoc.FEE_GROUP_RULE for c in range(3, 9))
    band = min(doc.sections)
    assert doc.rows[band].cells[1].fill == sheetDoc.FEE_BAND == 'F2F6FA', 'lighter, as the implementation slide (D277)'
    assert doc.rows[band].cells[1].font['bold'] and doc.rows[band].cells[3].font['color'] == '000000'
    later = sorted(doc.sections)[1]
    assert doc.rows[later].cells[3].border['top'] == sheetDoc.FEE_BAND_TOP == doc.rows[later - 1].cells[3].border['bottom']
    assert {c.font['color'] for row in doc.rows.values() for c in row.cells.values() if c.font} == {'000000'}
    assert doc.rows[band].cells[5].border['left'] == sheetDoc.FEE_GAP
    total = doc.rows[max(doc.rows)].cells
    assert total[5].border == {'top': sheetDoc.FEE_GROUP_RULE} and sheetDoc.FEE_GROUP_RULE[1] == '000000', \
        'one black rule above the total, unbroken, none beneath (D277)'
    lines = [r for r in sorted(doc.rows) if r > 2 and 1 in doc.rows[r].cells
             and str(doc.rows[r].cells[1].value or '').startswith('  ')]
    last = doc.rows[max(doc.rows)]
    assert last.cells[1].value == 'Total Portfolio'
    # the total reads 100.0% whatever the rounded weights above add to (D285)
    assert [renderNumber(last.cells[c].value, last.cells[c].fmt) for c in (3, 4)] == ['100.0%'] * 2
    assert lines
    assert last.cells[7].value == pytest.approx(model['initial']['total']['wtdFeeBp'] / 1e4)
    assert last.cells[8].value == pytest.approx(model['total']['wtdFeeBp'] / 1e4)
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    assert 'Implemented Portfolio: Initial Allocation' not in titles
    # at its marker, after Fees Summary (D247), before the template's own CASP slides (D244)
    assert titles.index('Portfolio Fee Structure') == titles.index('Fees Summary') + 1
    assert titles.index('Fee Summary') == titles.index('Portfolio Fee Structure') + 1
    # on the slide, each group's name one cell across its pair, its columns under it,
    # and the gap drawn in white (D268, D271)
    fee = prs.slides[titles.index('Portfolio Fee Structure')]
    grid = next(shape for shape in fee.shapes if shape.has_table).table
    top, under = list(grid.rows)[:2]
    spanned = [c for c in top.cells if c.is_merge_origin]
    assert [(c.text_frame.text, c.span_width) for c in spanned] == [
        ('Allocation', 2), ('Cost/Fees', 2), ('Weighted Average Cost¹', 2)]
    assert [c.text_frame.text for c in under.cells][2:] == [
        'Initial', 'Target', 'Product Cost', 'Mgmt Fee', 'Initial', 'Target']
    gap, = list(under.cells)[4]._tc.get_or_add_tcPr().findall(qn('a:lnL'))
    assert gap.find(qn('a:solidFill')).find(qn('a:srgbClr')).get('val') == 'FFFFFF'


def test_without_fees_it_is_the_weights_alone_or_not_there():
    from cyrus_pmg.pmgService.scenario import sheetDoc
    unpriced = _model(includeFees=False)
    doc = sheetDoc.buildFeeStructureDoc(unpriced, includeFees=False)
    assert doc.rows[1].cells[3].value == 'Allocation'
    heads = [doc.rows[2].cells[c].value for c in sorted(doc.rows[2].cells)]
    assert heads == [None, None, 'Initial', 'Target']
    long = dict(unpriced)
    long.pop('initial')
    assert sheetDoc.buildFeeStructureDoc(long, includeFees=False) is None
    priced = dict(_model())
    priced.pop('initial')
    single = sheetDoc.buildFeeStructureDoc(priced)
    # one allocation and one cost name themselves; Cost/Fees still heads its pair
    assert single.rows[1].cells[4].value == 'Cost/Fees' and single.rows[1].cells[3].value is None
    assert [single.rows[2].cells[c].value for c in sorted(single.rows[2].cells)] == [
        None, None, 'Allocation', 'Product Cost', 'Mgmt Fee', 'Weighted Average Cost¹']


def test_the_fee_ladder_is_the_cards_tiers_at_the_proposals_level():
    from cyrus_pmg.pmgService.scenario import fees, sheetDoc
    _, implementation = _golden()
    model = _model()
    level = implementation['feeLevel']
    doc = sheetDoc.buildFeeLadderDoc(model, 'CASP', level)
    tiers = fees.tiers()
    source, point = fees.splitLevel(level)
    labels = [doc.rows[r].cells[1].value for r in sorted(doc.rows)][1:]
    rates = [doc.rows[r].cells[2].value for r in sorted(doc.rows)][1:]
    assert labels == sheetDoc.ladderLabels(tiers)
    assert labels[0].startswith('First $') and labels[-1].startswith('>$')
    assert rates == [pytest.approx(fees._rate('CASP', None, t['id'], source, point) / 100.0)
                     for t in tiers]
    assert doc.rows[1].cells[2].value == 'CASP Fee'
    assert sheetDoc.buildFeeLadderDoc(model, 'RDR', level) is None
    assert sheetDoc.buildFeeLadderDoc(model, None, level) is None
    custom = sheetDoc.buildFeeLadderDoc(model, 'CASP', fees.CUSTOM_LEVEL)
    assert [custom.rows[r].cells[1].value for r in sorted(custom.rows)][1:] == ['Every dollar']


def test_the_tier_table_is_drawn_in_its_area_and_the_figures_in_their_fields(placeholder):
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    schedule = prs.slides[titles.index('Advisory Fee Schedule')]
    assert not any(shape.name.startswith('tool:') for shape in schedule.shapes)
    table = next(shape for shape in schedule.shapes if shape.has_table)
    template = Presentation(PLACEHOLDER)
    area = next(shape for slide in template.slides for shape in slide.shapes
                if shape.name == 'tool: fee-ladder')
    assert (table.left, table.top) == (area.left, area.top)
    assert table.width <= area.width + 12700 and table.height <= area.height + 12700
    assert _rows(table.table)[1][0].startswith('First $')
    summary = prs.slides[titles.index('Fee Summary')]
    text = ' '.join(f.text for f in houseTemplate._textFrames(summary.shapes))
    values = pptWriter.fieldValues(_model(), MANDATE, UID)
    for name in ('advisoryFee', 'productCost', 'totalCost'):
        assert values[name] in text
    assert 'Based on a $25m portfolio' in text and '{{' not in text
    assert UID not in text


def test_the_fee_slides_follow_the_proposals_pricing(placeholder):
    unpriced = _titles(Presentation(io.BytesIO(_deck(includeFees=False))))
    assert 'Fee Summary' not in unpriced and 'Advisory Fee Schedule' not in unpriced
    assert 'Portfolio Allocation' in unpriced                # a private-markets book
    results, implementation = _golden()
    rdr = writeDeck(BASIS, MANDATE, results, implementation['sleeves'],
                    rules.AUTO_SLEEVE_CATEGORIES, implementation['variant'],
                    implementation['tacticalTilt'], 'RDR', implementation['feeLevel'], True,
                    implementation['volPremium'], assets=assetEstimates.forSlice('USD', 'Hedged'),
                    proposalId=UID, otherCharges=CHARGES)
    titles = _titles(Presentation(io.BytesIO(rdr)))
    # priced product by product: Fees Summary, and none of the CASP set (D244)
    assert titles.index('Portfolio Fee Structure') == titles.index('Fees Summary') + 1
    assert not {'Fee Summary', 'Advisory Fee Schedule', 'Portfolio Fee Structure: Notes'} & set(titles)
    casp = _titles(Presentation(io.BytesIO(_deck())))
    # priced by CASP: Fees Summary too (D247), and the CASP set
    assert casp.index('Portfolio Fee Structure') == casp.index('Fees Summary') + 1
    assert casp[casp.index('Portfolio Fee Structure') + 1:][:3] == [
        'Fee Summary', 'Advisory Fee Schedule', 'Portfolio Fee Structure: Notes']


def test_an_area_too_small_for_its_table_is_refused(tmp_path, monkeypatch):
    def edit(prs):
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.name == 'tool: fee-ladder':
                    shape.height = Inches(0.4)
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    with pytest.raises(TemplateError) as raised:
        _deck()
    assert '"tool: fee-ladder" is too small' in raised.value.message



# ---- the other charges (step 4 of the plan) ---------------------------------------------

def test_the_fees_summary_quotes_the_charges_the_pwa_entered(placeholder):
    prs = Presentation(io.BytesIO(_deck(schedule='RDR')))
    titles = _titles(prs)
    summary = prs.slides[titles.index('Fees Summary')]
    text = '\n'.join(f.text for f in houseTemplate._textFrames(summary.shapes))
    assert '▪ Trades over $5M (or currency equivalent): 10 bps' in text
    assert '▪ Trades between $1M - $5M (or currency equivalent): 10 bps' in text
    assert '▪ Trades under $1M (or currency equivalent): 20 bps' in text
    assert 'we charge 35 bps' in text and 'annual custody fee of $5,000.' in text
    import re
    assert re.search(r'advisory fees\) is \d+\.\d\d%\.', text), 'the weighted cost, as RDR prices it'


def test_the_charges_are_checked_on_the_way_in():
    from cyrus_pmg.pmgService.scenario import otherCharges
    from cyrus_pmg.pmgService.scenario.types import ValidationError
    # emptied, the custody fee goes back to its default; GSBZ Custody is $0
    assert otherCharges.clean(dict(CHARGES, custodyFee=None)) == CHARGES
    assert otherCharges.clean(dict(CHARGES, custodyFee=0))['custodyFee'] == 0
    # the trade sizes are the house's, whatever is sent
    assert otherCharges.clean({'fxHighEdge': 1e6, 'fxLowEdge': 5e6}) == {
        'fxHighEdge': 5e6, 'fxLowEdge': 1e6, 'custodyFee': 5000}
    for bad in ({'fxHighBps': -1}, {'custodyFee': 'a lot'}, {'brokerage': 3},
                {'equityTradeBps': 900}, {'custodyFee': -1}):
        with pytest.raises(ValidationError):
            otherCharges.clean(bad)
    # what is left for the PWA: the commissions
    assert otherCharges.missing({}) == [
        f['label'] for f in otherCharges.FIELDS if f['id'] in (
            'fxHighBps', 'fxMidBps', 'fxLowBps', 'equityTradeBps')]
    assert otherCharges.required({}, includeFees=False)['custodyFee'] == 5000
    with pytest.raises(ValidationError) as raised:
        otherCharges.required({'fxHighBps': 10}, includeFees=True)
    assert raised.value.field == 'otherCharges' and 'Buying or selling' in str(raised.value.message)
    described = {f['id']: f for f in otherCharges.describe()}
    assert described['fxHighEdge']['fixed'] == 5e6 and described['fxLowEdge']['fixed'] == 1e6
    assert described['custodyFee']['default'] == 5000
    assert described['custodyFee']['zero'] == 'Remove custody for GSBZ Custody'


def test_the_charges_go_from_the_scenario_to_the_deck_and_the_register(monkeypatch, placeholder):
    """Over HTTP: the PWA's charges are checked on the way in, kept with the
    scenario, quoted on the Fees Summary slide and recorded with the
    proposal; a priced export whose deck quotes a charge still unset is
    refused with it named."""
    import zipfile
    from fastapi.testclient import TestClient
    from cyrus_pmg.pmgService.isgPMGService import app
    from cyrus_pmg.pmgService.scenario import sleeves
    from cyrus_pmg.pmgService.scenario.sleeves import listSleeves
    from cyrus_pmg.pmgService.scenario.types import PortfolioKey
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'bob')
    client = TestClient(app)
    pwa = {'X-Kerberos': 'bob'}
    sid = client.post('/api/v1/scenario', headers=pwa, json={
        'mandate': {'topAccountSize': 1e9, 'mandateSize': 1e9, 'primaryPwa': 'A. Castellanos — Madrid', 'entity': 'gsi'},
        'basis': {'currency': 'USD', 'hedging': 'Hedged'}}).json()['id']
    assert client.put('/api/v1/scenario/' + sid, headers=pwa,
                      json={'variant': sleeves.VARIANTS[0]}).status_code == 200
    key = {'currency': 'USD', 'riskLevel': 'Moderate', 'allocationType': 'Full',
           'excludeRealAssets': False}
    resolved = client.post('/api/v1/scenario/' + sid + '/portfolio', headers=pwa,
                           json={'key': key, 'role': 'base'})
    chosen = {}
    for category in resolved.json()['portfolio']['categories']:
        if category['name'] in rules.AUTO_SLEEVE_CATEGORIES:
            continue
        under = rules.sleeveCategory(category['name'])
        chosen.setdefault(under, listSleeves(under, sleeves.VARIANTS[0],
                                             PortfolioKey.fromDict(key))[0]['name'])
    assert client.put('/api/v1/scenario/' + sid, headers=pwa, json={
        'sleeves': chosen, 'includeFees': True, 'feeSchedule': 'RDR'}).status_code == 200

    bad = client.put('/api/v1/scenario/' + sid, headers=pwa,
                     json={'otherCharges': {'custodyFee': -5}})
    assert bad.status_code == 422 and bad.json()['field'] == 'otherCharges'
    # a new scenario stands at the house's trade sizes and the default custody
    assert client.get('/api/v1/scenario/' + sid, headers=pwa).json()['otherCharges'] == {
        'fxHighEdge': 5e6, 'fxLowEdge': 1e6, 'custodyFee': 5000}
    # the notice the hedge funds it holds raise comes first (D198, D199)
    refused = client.post('/api/v1/scenario/' + sid + '/export', headers=pwa)
    assert refused.status_code == 422 and refused.json()['field'] == 'notice', refused.text
    assert client.put('/api/v1/scenario/' + sid, headers=pwa, json={'noticeAction': {'notice': 'n1', 'action': 'confirm', 'ticked': True, 'category': 'Hedge Funds', 'sleeve': ''}}).status_code == 200
    refused = client.post('/api/v1/scenario/' + sid + '/export', headers=pwa)
    assert refused.status_code == 422, refused.text
    assert refused.json()['field'] == 'otherCharges'
    assert 'Enter the other charges before downloading' in refused.json()['error']

    stored = client.put('/api/v1/scenario/' + sid, headers=pwa, json={'otherCharges': CHARGES})
    assert stored.status_code == 200
    assert client.get('/api/v1/scenario/' + sid, headers=pwa).json()['otherCharges'] == {
        k: (round(v) if k in ('fxHighEdge', 'fxLowEdge', 'custodyFee') else v)
        for k, v in CHARGES.items()}
    delivered = client.post('/api/v1/scenario/' + sid + '/export', headers=pwa)
    assert delivered.status_code == 200, delivered.text
    uid = delivered.headers['x-proposal-id']
    archive = zipfile.ZipFile(io.BytesIO(delivered.content))
    deck = next(archive.read(n) for n in archive.namelist() if n.endswith('.pptx'))
    prs = Presentation(io.BytesIO(deck))
    titles = _titles(prs)
    text = ' '.join(f.text for f in houseTemplate._textFrames(prs.slides[titles.index('Fees Summary')].shapes))
    assert 'Trades over $5M' in text and 'annual custody fee of $5,000.' in text
    with dbSession.transaction('register', write=False) as session:
        held = session.query(PMGPTProposal.otherCharges).filter(PMGPTProposal.proposalId == uid).scalar()
    assert json.loads(held)['custodyFee'] == 5000


def test_the_check_takes_a_template_without_a_cover_marker_to_have_its_own(tmp_path):
    _template(tmp_path, lambda prs: _dropMarker(prs, 'cover'))
    assert houseTemplate.report(str(tmp_path / 'template.pptx'))['unmarked'] == []


# ---- Defining the Mandate and the pricing sets (D244) -----------------------------

def _mandateSlide(data):
    prs = Presentation(io.BytesIO(data))
    slide = prs.slides[_titles(prs).index('Defining the Mandate')]
    return {shape.name: [p.text for p in shape.text_frame.paragraphs if p.text.strip()]
            for shape in slide.shapes if shape.has_text_frame}, slide


def test_defining_the_mandate_is_filled_from_the_proposal(placeholder):
    boxes, slide = _mandateSlide(_deck())
    subtitle = next(ph for ph in slide.placeholders if ph.placeholder_format.idx == 10)
    assert subtitle.text_frame.text.endswith('we show a portfolio with a Moderate Full risk profile')
    assert boxes['Base Currency'][-1] == 'The base currency for the mandate will be USD'
    assert boxes['Time Horizon'][-1].endswith('a minimum of 7 years')
    # Hedged: everything but the private assets
    assert boxes['FX Hedging'][-4:] == ['Fixed income : 100%', 'Equities : 100%', 'Hedge funds : 100%',
                                        'Private assets : 0%']
    assert boxes['Benchmarks'][-1] == BENCHMARK
    text = ' '.join(t for lines in boxes.values() for t in lines)
    assert '{{' not in text
    # a figure prints as the text around it: white in the navy box, no colour of its own
    box = next(s for s in slide.shapes if s.name == 'FX Hedging')
    colours = {r.font.color.theme_color for p in box.text_frame.paragraphs for r in p.runs if r.text.strip()}
    assert len(colours) == 1


def test_the_fx_hedging_follows_the_policy_and_drops_what_is_not_held(store):
    from cyrus_pmg.pmgService.scenario import fxHedging
    every = ['Investment Grade Fixed Income', 'Public Equity', 'Hedge Funds', 'Private Equity & Other Private Assets']
    assert fxHedging.linesFor('ISG Hedged', every) == {
        'fixedIncome': '100%', 'equities': '50%', 'hedgeFunds': '100%', 'privateAssets': '0%'}
    assert fxHedging.linesFor('Equity Not Hedged', every)['equities'] == '0%'
    # unhedged keeps fixed income hedged: only the equities and the hedge funds move
    assert fxHedging.linesFor('Unhedged', every) == {
        'fixedIncome': '100%', 'equities': '0%', 'hedgeFunds': '0%', 'privateAssets': '0%'}
    # an ex-Alts book holds no hedge funds or private assets: no line for them
    assert fxHedging.linesFor('Hedged', ['Other Fixed Income', 'Public Equity']) == {
        'fixedIncome': '100%', 'equities': '100%', 'hedgeFunds': None, 'privateAssets': None}
    model = {'groups': [{'category': 'Other Fixed Income', 'weightPct': 40.0},
                        {'category': 'Public Equity', 'weightPct': 60.0},
                        {'category': 'Hedge Funds', 'weightPct': 0.0}]}
    results, _ = _golden()
    values = pptWriter.fieldValues(model, MANDATE, UID, priced=False,
                                   basis=BasisInput(currency='GBP', hedging='Unhedged'), results=results)
    assert (values['baseCurrency'], values['fxFixedIncome'], values['fxEquities']) == ('GBP', '100%', '0%')
    assert values['fxHedgeFunds'] is houseTemplate.DROP and values['fxPrivateAssets'] is houseTemplate.DROP
    # a custom portfolio is a Bespoke Allocation at its profile
    custom = dict(model, customPortfolio={'profileLabel': 'Moderate'}, benchmark='A custom benchmark')
    values = pptWriter.fieldValues(custom, MANDATE, UID, priced=False, basis=BASIS, results=results)
    assert values['riskProfile'] == 'Moderate Bespoke Allocation' and values['benchmark'] == 'A custom benchmark'
    # the table is shown, not edited (D261): nothing saves it, and one saved while
    # the repository could edit it is still the one in force
    assert not hasattr(fxHedging, 'save')
    assert fxHedging.describe()['seeded']
    kept = {'ratios': {'ISG Hedged': {'fixedIncome': 100, 'equities': 60, 'hedgeFunds': 100, 'privateAssets': 0}}}
    storeTools.putSetting(fxHedging.KIND, fxHedging.SCOPE, json.dumps(kept), at='2026-11-12T10:00:00',
                          recorded=False)
    assert fxHedging.linesFor('ISG Hedged', every)['equities'] == '60%'
    told = fxHedging.describe()
    assert (told['revision'], told['seeded'], told['updatedBy']) == (1, False, 'alice')
    assert told['ratios']['Unhedged'] == {'fixedIncome': 100, 'equities': 0, 'hedgeFunds': 0, 'privateAssets': 0}


def test_a_line_whose_group_is_not_held_leaves_the_slide(tmp_path, monkeypatch, placeholder):
    monkeypatch.setattr(pptWriter, '_mandateWords', lambda model, basis, results: {
        'baseCurrency': 'GBP', 'riskProfile': 'Moderate ex-Alts', 'benchmark': BENCHMARK,
        'fxFixedIncome': '100%', 'fxEquities': '50%',
        'fxHedgeFunds': houseTemplate.DROP, 'fxPrivateAssets': houseTemplate.DROP})
    boxes, _ = _mandateSlide(_deck())
    assert boxes['FX Hedging'][-2:] == ['Fixed income : 100%', 'Equities : 50%']
    assert not any('Hedge funds' in line or 'Private assets' in line for line in boxes['FX Hedging'])


def test_a_table_row_whose_group_is_not_held_leaves_the_table(tmp_path, monkeypatch):
    """(D281) The FX hedging lines as a table of the template's own - Asset
    class, Hedge ratio - lose the rows of the groups the proposal holds
    nothing of, label and all, and the table's frame is as tall as the rows
    left: an ex-Alts proposal shows fixed income and equities alone."""
    lines = [('Fixed income', '{{fxFixedIncome}}'), ('Equities', '{{fxEquities}}'),
             ('Hedge funds', '{{fxHedgeFunds}}'), ('Private assets', '{{fxPrivateAssets}}')]

    def edit(prs):
        for slide in prs.slides:
            if any('{{benchmark}}' in (sh.text_frame.text if sh.has_text_frame else '') for sh in slide.shapes):
                frame = slide.shapes.add_table(5, 2, Inches(0.5), Inches(4), Inches(5), Inches(2.5))
                table = frame.table
                table.cell(0, 0).text, table.cell(0, 1).text = 'Asset class', 'Hedge ratio'
                for row, (label, field) in enumerate(lines, start=1):
                    table.cell(row, 0).text, table.cell(row, 1).text = label, field
                frame.name = 'FX table'
                return
        raise AssertionError('no Defining the Mandate slide')
    monkeypatch.setenv(houseTemplate.TEMPLATE_SETTING, _template(tmp_path, edit))
    monkeypatch.setattr(pptWriter, '_mandateWords', lambda model, basis, results: {
        'baseCurrency': 'GBP', 'riskProfile': 'Moderate ex-Alts', 'benchmark': BENCHMARK,
        'fxFixedIncome': '100%', 'fxEquities': '50%',
        'fxHedgeFunds': houseTemplate.DROP, 'fxPrivateAssets': houseTemplate.DROP})
    prs = Presentation(io.BytesIO(_deck()))
    slide = next(sl for sl, t in zip(prs.slides, _titles(prs)) if t == 'Defining the Mandate')
    frame = next(sh for sh in slide.shapes if sh.name == 'FX table')
    rows = [[c.text for c in row.cells] for row in frame.table.rows]
    assert rows == [['Asset class', 'Hedge ratio'], ['Fixed income', '100%'], ['Equities', '50%']]
    assert frame.height == sum(row.height for row in frame.table.rows), 'the frame as tall as the rows left'


def test_the_slides_file_holds_the_five_alone():
    path = SLIDES_FILE
    found = houseTemplate.report(path)
    assert [s['conditions'] for s in found['slides']] == [[], ['fees'], ['casp'], ['casp'], ['casp']]
    assert _titles(Presentation(path)) == ['Defining the Mandate', 'Fees Summary', 'Fee Summary',
                                          'Advisory Fee Schedule', 'Portfolio Fee Structure: Notes']
    assert not any(s['marker'] or s['templateOnly'] for s in found['slides'])
    assert [p for p in found['problems'] if 'marker' not in p] == []


def test_the_fx_hedging_page_and_routes(store, monkeypatch):
    from fastapi.testclient import TestClient
    from cyrus_pmg.pmgService.isgPMGService import app
    monkeypatch.setenv('PMG_ALLOWED_KERBEROS', 'alice,bob')
    monkeypatch.setenv('PMG_ADMIN_KERBEROS', 'alice')
    client, pwa, admin = TestClient(app), {'X-Kerberos': 'bob'}, {'X-Kerberos': 'alice'}
    assert client.get('/api/v1/scenario/repository/fx-hedging', headers=pwa).status_code == 403
    got = client.get('/api/v1/scenario/repository/fx-hedging', headers=admin).json()
    assert got['seeded'] and got['policies'][:4] == ['Hedged', 'ISG Hedged', 'Equity Not Hedged', 'Unhedged']
    assert [g['label'] for g in got['groups']] == ['Fixed income', 'Equities', 'Hedge funds', 'Private assets']
    assert got['ratios']['ISG Hedged'] == {'fixedIncome': 100, 'equities': 50, 'hedgeFunds': 100, 'privateAssets': 0}
    # shown, not edited (D261): the table has no write, and its saves of before stay in the feed's areas
    ratios = dict(got['ratios'], Hedged={'fixedIncome': 100, 'equities': 90, 'hedgeFunds': 100, 'privateAssets': 0})
    assert client.put('/api/v1/scenario/repository/fx-hedging', headers=admin,
                      json={'ratios': ratios, 'base': 0, 'note': 'a trial'}).status_code == 405
    assert client.get('/api/v1/scenario/repository/fx-hedging', headers=admin).json()['seeded']
    assert client.get('/api/v1/scenario/repository/activity?areas=fxHedging', headers=admin).status_code == 200
    with open(os.path.join(HERE, '..', '..', 'generator', 'js', 'repository.js'), encoding='utf-8') as fh:
        page = fh.read()
    for words in ("view: 'fxHedging', label: 'FX Hedging'", "'/scenario/repository/fx-hedging'",
                  '<section class="fxh-card"', 'They are shown here, not edited.'):
        assert words in page
    # a card a policy, its figures as text: no box, no note, no Save
    for words in ('data-fxhsave', 'data-fxh=', 'fxhNote', "api('PUT', '/scenario/repository/fx-hedging'"):
        assert words not in page


def test_the_strategic_tables_rows_are_half_a_centimetre_or_as_tall_as_one_slide_allows(placeholder):
    """(D274) Comparing Allocations and Risk and Return Analysis: every row one
    height, 0.5 cm, or just short enough to keep the table on one slide."""
    from cyrus_pmg.pmgService.scenario import pptWriter, sheetDoc
    results = _golden()[0]
    doc = sheetDoc.buildComparingDoc(results)
    roomy = pptWriter.halfCmRows(doc, (0, 0, 700, 2000))
    assert all(v == pytest.approx(0.5 / 2.54 * 72) for v in roomy.values())
    assert not any(pptWriter._isSpacer(doc, r) for r in roomy)
    tight = pptWriter.halfCmRows(doc, (0, 0, 700, 300))
    spacers = sum(doc.rows[r].height for r in doc.rows if pptWriter._isSpacer(doc, r))
    assert len(set(tight.values())) == 1 and sum(tight.values()) + spacers == pytest.approx(300)
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    assert titles.count('Strategic Asset Allocation') == 2, 'each table on one slide'
    for slide in [s for s, t in zip(prs.slides, titles) if t == 'Strategic Asset Allocation']:
        table, = [shape.table for shape in slide.shapes if shape.has_table]
        heights = {row.height for row in table.rows if row.height > Pt(3.5)}
        assert len(heights) == 1 and max(heights) <= Cm(0.5) + 1


def test_the_strategic_tables_are_set_as_the_risk_table_was_reformatted(placeholder):
    """(D276) Both strategic tables: one size throughout - Moderate and Core
    bold and black like Proposed Allocation above them - the proposed column
    shaded 242:246:250 from Proposed Allocation down, its spacers too; on
    Risk and Return Analysis a rule between the last asset class and the mean
    return and Sharpe Ratio bold; on Comparing Allocations the four figures
    bold. Set at 9pt wherever the rows hold it."""
    from cyrus_pmg.pmgService.scenario import sheetDoc
    golden, _ = _golden()
    for doc in (sheetDoc.buildComparingDoc(golden), sheetDoc.buildReturnRiskDoc(golden)):
        sizes = {cell.font.get('size') for row in doc.rows.values() for cell in row.cells.values() if cell.font}
        assert sizes == {None} or sizes == {sheetDoc.DECK_FONT['size']}, (doc.name, sizes)
        for r in (1, 2, 3):
            assert doc.rows[r].cells[2].font['bold'] and doc.rows[r].cells[2].font['color'] == sheetDoc.DECK_TEXT
            assert doc.rows[r].cells[2].fill == sheetDoc.DECK_TINT == 'F2F6FA'
        # a blank row, unshaded, before each block of figures after the first
        blanks = [r for r in sorted(doc.rows)[3:] if all(c.value is None for c in doc.rows[r].cells.values())]
        assert blanks and all(doc.rows[r].cells[2].fill is None and doc.rows[r].height is None for r in blanks)
    risk = sheetDoc.buildReturnRiskDoc(golden)
    labels = _labels(risk)
    mean = labels.index(sheetDoc.MEAN_RETURN_LABEL)
    assert risk.rows[sorted(risk.rows)[mean - 1]].cells[1].border['bottom'] == sheetDoc.DECK_RULE
    sharpe = risk.rows[sorted(risk.rows)[labels.index('Sharpe Ratio')]]
    assert sharpe.cells[1].font['bold'] and sharpe.cells[2].font['bold']
    # the stress and value-at-risk headings unshaded, their figures shaded
    for heading in ('Predicted Performance over Stress Periods', 'Value at Risk with 99% Confidence'):
        at = sorted(risk.rows)[labels.index(heading)]
        assert risk.rows[at].cells[2].fill is None and risk.rows[at + 1].cells[2].fill == 'F2F6FA'
        assert all(c.value is None for c in risk.rows[at - 1].cells.values()), 'a blank row before it'
    comparing = sheetDoc.buildComparingDoc(golden)
    labels = _labels(comparing)
    for label in (sheetDoc.MEAN_RETURN_LABEL, 'Volatility', 'Sharpe Ratio', sheetDoc.VAR_YEAR_LABEL):
        assert comparing.rows[sorted(comparing.rows)[labels.index(label)]].cells[1].font['bold'], label
    # on the slide: 9pt throughout wherever the rows hold it (the risk table's here)
    prs = Presentation(io.BytesIO(_deck()))
    titles = _titles(prs)
    slides = [s for s, t in zip(prs.slides, titles) if t == 'Strategic Asset Allocation']
    table, = [shape.table for shape in slides[-1].shapes if shape.has_table]
    sizes = {run.font.size.pt for row in table.rows for c in row.cells
             for p in c.text_frame.paragraphs for run in p.runs if run.font.size}
    assert sizes == {9.0}


def test_a_nil_weight_prints_a_dash_and_the_fee_table_opens_on_a_thick_rule():
    """(D283) Comparing Allocations: a weight of nothing - a group or asset a
    portfolio does not hold - prints a dash, not 0.0%. Portfolio Fee
    Structure: a thick black rule between the column names and the first
    category, stated from both sides."""
    import copy
    from cyrus_pmg.pmgService.scenario import sheetDoc
    golden = copy.deepcopy(_golden()[0])
    other = golden[1]
    dropped = other['categories'][-1]['name']
    other['categories'] = other['categories'][:-1]
    doc = sheetDoc.buildComparingDoc(golden)
    labels = _labels(doc)
    at = sorted(doc.rows)[labels.index(dropped)]
    assert doc.rows[at].cells[3].value == sheetDoc.NIL_WEIGHT == '-'
    assert doc.rows[at].cells[2].value not in (None, '-'), 'the proposed column holds it'
    from cyrus_pmg.pmgService.scenario.pptWriter import renderNumber
    assert renderNumber('-', '0.0%') == '-'
    fee = sheetDoc.buildFeeStructureDoc(_model())
    first = min(fee.sections)
    assert fee.rows[first].cells[3].border['top'] == sheetDoc.FEE_GROUP_RULE == fee.rows[first - 1].cells[3].border['bottom']
    assert sheetDoc.FEE_GROUP_RULE == ('names', '000000')


def test_the_slides_weights_are_rounded_to_one_place_each_on_its_own(placeholder):
    """(D285) The Implemented Model's and Portfolio Fee Structure's weights
    are rounded to one decimal place - rounded, halves away from zero, each
    figure on its own: 1.35 prints 1.4% and 2.25 prints 2.3%, where rounding
    a column together to close on 100.0% printed 1.3% and 2.2%. A category
    prints its own weight rounded, and the total 100.0%. The cell holds the
    rounded weight, and the workbook's sheet keeps two places."""
    from decimal import Decimal, ROUND_HALF_UP
    from cyrus_pmg.pmgService.scenario import sheetDoc, workbook

    def half(pct):
        return str(Decimal(repr(round(pct, 6))).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)) + '%'

    assert [sheetDoc.toOnePlace(v) for v in (1.35, 2.25, 4.05, 3.15, 1.34, 16.0 + 8.05, 0.0)] == [
        1.4, 2.3, 4.1, 3.2, 1.3, 24.1, 0.0]
    model = _model()
    items = [item for group in model['groups'] for item in group['items']]
    byName = {item['name']: item for item in items}
    assert any(round(i['printedPct'] * 100) % 10 == 5 for i in items), 'the case holds a weight ending in 5'

    # Portfolio Fee Structure: Initial and Target
    fee = sheetDoc.buildFeeStructureDoc(model)
    seen = 0
    for r in sorted(fee.rows):
        cells = fee.rows[r].cells
        name = cells[2].value if 2 in cells else None
        if name in byName:
            for column, field in ((3, 'initialPct'), (4, 'printedPct')):
                if byName[name].get(field):
                    cell = cells[column]
                    assert renderNumber(cell.value, cell.fmt) == half(byName[name][field]), (name, field)
                    assert round(cell.value * 100, 9) == sheetDoc.toOnePlace(byName[name][field]), \
                        'the cell holds the rounded weight, not a longer one shown short'
                    seen += 1
    assert seen > len(items)
    bands = sorted(fee.sections)
    groups = [g for g in model['groups'] if g['items']]
    for band, group in zip(bands, groups):
        assert fee.rows[band].cells[1].value == group['category']
        assert renderNumber(fee.rows[band].cells[4].value, '0.0%') == half(sum(i['printedPct'] for i in group['items']))

    # the Implemented Model's slide
    prs = Presentation(io.BytesIO(_deck()))
    slide = prs.slides[_titles(prs).index('Implemented Model')]
    rows = _rows(next(shape for shape in slide.shapes if shape.has_table).table)
    at, product = rows[0].index('Allocation (%)'), rows[0].index('Products')
    printed = {row[product]: row[at] for row in rows[1:] if row[product] in byName}
    assert printed == {name: half(item['printedPct']) for name, item in byName.items() if name in printed}
    assert len(printed) == len(byName)
    assert all(len(row[at].split('.')[1]) == 2 for row in rows[1:]), 'one place and the percent sign'
    assert rows[-1][0] == 'Total' and rows[-1][at] == '100.0%'
    bandRows = {row[0]: row[at] for row in rows[1:-1] if not row[product]}
    assert bandRows == {g['category']: half(sum(i['printedPct'] for i in g['items'])) for g in groups}

    # the same figures on the fee slide
    feeSlide = prs.slides[_titles(prs).index('Portfolio Fee Structure')]
    feeRows = _rows(next(shape for shape in feeSlide.shapes if shape.has_table).table)
    target = {row[1]: row[3] for row in feeRows if row[1] in byName}
    assert target == printed

    # the workbook's sheet keeps its two places
    columns = workbook.implColumns(True)
    doc, header, _ = sheetDoc.buildImplementationDoc(model, columns, workbook._WIDTHS)
    weightAt = columns.index('Allocation (%)') + 1
    assert {doc.rows[r].cells[weightAt].fmt for r in doc.rows if r > header} == {'0.00%'}


def test_the_decks_assets_follow_the_pages_order():
    """(D284) Within a category the strategic tables - Comparing Allocations,
    Risk and Return, the assumptions - list the assets as the page's table
    does: first seen across the portfolios, the proposed one first, not the
    universe's own list."""
    import copy
    from cyrus_pmg.pmgService.scenario import sheetDoc
    golden = copy.deepcopy(_golden()[0])
    for result in golden:
        for category in result['categories']:
            if category['name'] == 'Public Equity':
                category['assets'] = list(reversed(category['assets']))
    page = [a['reportingName'] for c in golden[0]['categories'] if c['name'] == 'Public Equity' for a in c['assets']]
    order, assets = sheetDoc._categoryOrder(golden)
    assert assets['Public Equity'] == [a for a in page if a in assets['Public Equity']]
    labels = _labels(sheetDoc.buildComparingDoc(golden))
    at = labels.index('Public Equity')
    assert labels[at + 1:at + 1 + len(assets['Public Equity'])] == assets['Public Equity']
    # the analytics library's own layout keeps the universe's order
    universe, _ = sheetDoc._categoryOrder(golden, engineParity=True)
    assert universe[:3] == order[:3]
