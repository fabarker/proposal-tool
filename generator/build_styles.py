#!/usr/bin/env python3
"""
Generate 20 visual-direction explorations for the Portfolio Analytics UI.

Every file renders the SAME screen with the SAME data so the directions can be
compared fairly: the scenario parameter form (showing the cascade and a disabled
dependent field), the allocation table, and the three-section risk dashboard with
its mixed column span.

Run:  python3 build_styles.py
Then: open index.html
"""
import os
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))

# ─────────────────────────────────────────────────────────────── mock content ──
PORTFOLIOS = ["USD Core Mod", "USD Full Mod Agg", "GBP Ex Alts Cons ex RE"]

ALLOCATION = [
    ("Cash & Equivalents", 4.0, [
        ("Cash", 2.5, 1.5, 6.0), ("Short Duration Credit", 1.5, 1.0, 4.0)]),
    ("Fixed Income", 31.0, [
        ("Government Bonds", 12.0, 8.0, 26.0), ("Investment Grade Credit", 11.0, 8.5, 18.0),
        ("High Yield Credit", 5.0, 4.5, 4.0), ("Emerging Market Debt", 3.0, 3.0, 2.0)]),
    ("Equities", 45.0, [
        ("US Equity", 22.0, 26.0, 24.0), ("Europe Equity", 9.0, 11.0, 10.0),
        ("Japan Equity", 4.0, 5.0, 4.0), ("Emerging Market Equity", 10.0, 12.0, 6.0)]),
    ("Alternatives", 14.0, [
        ("Hedge Funds", 6.0, 8.0, 0.0), ("Private Equity", 8.0, 11.0, 0.0)]),
    ("Real Estate", 6.0, [
        ("Listed Real Estate", 2.5, 3.0, 0.0), ("Direct Real Estate", 3.5, 5.0, 0.0)]),
]
CATEGORY_TOTALS = {"Cash & Equivalents": (4.0, 2.5, 10.0), "Fixed Income": (31.0, 24.0, 50.0),
                   "Equities": (45.0, 54.0, 44.0), "Alternatives": (14.0, 19.0, 0.0),
                   "Real Estate": (6.0, 8.0, 0.0)}
METRICS = [("Estimated Mean Return", "5.84%", "6.51%", "4.62%"),
           ("Sharpe Ratio", "0.42", "0.45", "0.38"),
           ("Volatility", "9.71%", "11.24%", "7.08%")]
CRISES = [("Global Financial Crisis 2008", ["-28.14%", "-31.02%", "-30.88%", "-33.41%", "-21.05%", "-24.60%"]),
          ("European Debt Crisis 2011", ["-11.42%", "-12.88%", "-13.20%", "-14.51%", "-8.31%", "-9.77%"]),
          ("COVID-19 Drawdown 2020", ["-16.73%", "-17.09%", "-18.94%", "-19.30%", "-12.44%", "-12.80%"]),
          ("Rates Repricing 2022", ["-14.08%", "-20.55%", "-15.31%", "-21.78%", "-13.02%", "-19.49%"])]
RISK_PREMIA = [("Value at Risk · 99% · 1 Month", ["-6.42%", "-6.71%", "-7.38%", "-7.67%", "-4.83%", "-5.12%"]),
               ("Value at Risk · 99% · 1 Year", ["-14.80%", "-17.22%", "-17.05%", "-19.47%", "-10.91%", "-13.33%"]),
               ("Value at Risk · 99% · 3 Years", ["-19.36%", "-25.94%", "-22.30%", "-28.88%", "-14.02%", "-20.60%"]),
               ("Conditional VaR · 99% · 1 Year", ["-18.55%", "-21.04%", "-21.36%", "-23.85%", "-13.70%", "-16.19%"]),
               ("Probability of Loss · 1 Year", ["21.4%", "27.8%", "23.9%", "30.1%", "18.2%", "24.6%"]),
               ("Probability of Loss · 3 Years", ["11.7%", "19.3%", "13.1%", "21.0%", "9.4%", "16.8%"])]

# ────────────────────────────────────────────────────────────────── markup ─────
def fmt(v):
    return "—" if v == 0.0 else "{:.1f}%".format(v)

def allocation_table():
    rows = []
    for cat, _, assets in ALLOCATION:
        t = CATEGORY_TOTALS[cat]
        rows.append('<tr class="cat"><th scope="row">{}</th>{}</tr>'.format(
            cat, "".join('<td class="num">{}</td>'.format(fmt(x)) for x in t)))
        for name, a, b, c in assets:
            alt = " alt" if len([r for r in rows if 'class="asset' in r]) % 2 else ""
            rows.append('<tr class="asset{}"><th scope="row">{}</th>{}</tr>'.format(
                alt, name, "".join('<td class="num">{}</td>'.format(fmt(x)) for x in (a, b, c))))
    rows.append('<tr class="total"><th scope="row">Total</th>'
                '<td class="num">100.0%</td><td class="num">100.0%</td><td class="num">100.0%</td></tr>')
    for label, *vals in METRICS:
        rows.append('<tr class="metric"><th scope="row">{}</th>{}</tr>'.format(
            label, "".join('<td class="num">{}</td>'.format(v) for v in vals)))
    heads = "".join('<th scope="col" class="num">{}{}</th>'.format(
        p, '<span class="base-tag">Base</span>' if i == 0 else "") for i, p in enumerate(PORTFOLIOS))
    return ('<table class="tbl alloc"><caption class="sr-only">Portfolio allocation and metrics</caption>'
            '<thead><tr><th scope="col" class="rowhead">Asset</th>{}</tr></thead>'
            '<tbody>{}</tbody></table>'.format(heads, "".join(rows)))

def risk_table():
    top = "".join('<th scope="colgroup" colspan="2" class="num">{}{}</th>'.format(
        p, '<span class="base-tag">Base</span>' if i == 0 else "") for i, p in enumerate(PORTFOLIOS))
    sub = "".join('<th scope="col" class="num sub">Nominal</th><th scope="col" class="num sub">Real</th>'
                  for _ in PORTFOLIOS)
    rows = ['<tr class="band"><th scope="rowgroup" colspan="7">Factor Based Risk Analytics</th></tr>']
    for cat, _, _ in ALLOCATION:
        t = CATEGORY_TOTALS[cat]
        rows.append('<tr class="cat"><th scope="row">{}</th>{}</tr>'.format(
            cat, "".join('<td class="num span2" colspan="2">{}</td>'.format(fmt(x)) for x in t)))
    for label, *vals in METRICS:
        rows.append('<tr class="metric"><th scope="row">{}</th>{}</tr>'.format(
            label, "".join('<td class="num span2" colspan="2">{}</td>'.format(v) for v in vals)))
    rows.append('<tr class="band"><th scope="rowgroup" colspan="7">Predicted Performance Over Stress Periods</th></tr>')
    for i, (label, vals) in enumerate(CRISES):
        rows.append('<tr class="asset{}"><th scope="row">{}</th>{}</tr>'.format(
            " alt" if i % 2 else "", label,
            "".join('<td class="num neg">{}</td>'.format(v) for v in vals)))
    rows.append('<tr class="band"><th scope="rowgroup" colspan="7">Portfolio Risk Premia</th></tr>')
    for i, (label, vals) in enumerate(RISK_PREMIA):
        cls = "num" if label.startswith("Prob") else "num neg"
        rows.append('<tr class="asset{}"><th scope="row">{}</th>{}</tr>'.format(
            " alt" if i % 2 else "", label,
            "".join('<td class="{}">{}</td>'.format(cls, v) for v in vals)))
    return ('<table class="tbl risk"><caption class="sr-only">Risk dashboard</caption><thead>'
            '<tr><th scope="col" rowspan="2" class="rowhead">Measure</th>{}</tr><tr>{}</tr></thead>'
            '<tbody>{}</tbody></table>'.format(top, sub, "".join(rows)))

FIELDS_GATE = [("Top Account Size", "input", "$48,500,000"), ("Mandate Size", "input", "$26,000,000"),
               ("Primary PWA", "typeahead", "M. Aldridge — Zurich")]
FIELDS_MODEL = [("Hedging Policy", "select", ["Hedged", "ISG Hedged", "Unhedged", "Equity Not Hedged"]),
                ("Currency", "select", ["USD", "CHF", "GBP", "EUR"]),
                ("Risk Level", "select", ["Mod", "Low Vol", "Cons", "Cons Mod", "Mod Agg", "Agg", "All Equity"]),
                ("AA Type", "select", ["Core", "Full", "Ex HFs", "Ex Alts"])]

def form_markup():
    gate = []
    for label, kind, val in FIELDS_GATE:
        fid = label.lower().replace(" ", "-")
        extra = ('<span class="ta-hint">3 matches</span>' if kind == "typeahead" else "")
        gate.append('<div class="field"><label for="{0}">{1}</label>'
                    '<input id="{0}" type="text" value="{2}" spellcheck="false">{3}</div>'
                    .format(fid, label, val, extra))
    model = []
    for label, _, opts in FIELDS_MODEL:
        fid = label.lower().replace(" ", "-")
        o = "".join('<option>{}</option>'.format(x) for x in opts)
        model.append('<div class="field"><label for="{0}">{1}</label>'
                     '<select id="{0}">{2}</select></div>'.format(fid, label, o))
    model.append('<div class="field is-disabled"><label for="include-re">Include Real Estate</label>'
                 '<div class="toggle" role="switch" aria-checked="false" aria-disabled="true" '
                 'aria-labelledby="include-re"><span class="knob"></span></div>'
                 '<span class="field-note">Unavailable for AA Type “Core”</span></div>')
    return ('<form class="scenario" novalidate>'
            '<fieldset class="grp grp-gate"><legend><span class="grp-idx">Mandate</span>'
            '<span class="grp-hint">Required before the model can be defined</span></legend>'
            '<div class="fieldgrid">{}</div></fieldset>'
            '<fieldset class="grp grp-model"><legend><span class="grp-idx">Model</span>'
            '<span class="grp-hint">Defines the portfolio to look up</span></legend>'
            '<div class="fieldgrid">{}</div></fieldset>'
            '<div class="formactions"><button type="button" class="btn btn-primary">Build portfolio</button>'
            '<button type="button" class="btn btn-ghost">Reset</button></div>'
            '</form>'.format("".join(gate), "".join(model)))

# ──────────────────────────────────────────────────────────────── base css ─────
def caret(c):
    c = c.replace("#", "%23")
    return ("url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='11' height='7'%3E"
            "%3Cpath d='M1 1l4.5 4.5L10 1' stroke='" + c + "' stroke-width='1.6' fill='none' "
            "stroke-linecap='round'/%3E%3C/svg%3E\")")

BASE_CSS = """
/* ── house typefaces, served locally: no network, no fallback surprise ──
   GS Sans and GS Sans Condensed are variable; the weight ranges below let the
   browser interpolate rather than synthesising. Goldman Sans ships regular only,
   so it is used at 400 for the wordmark and nowhere a bold is asked for.
   Roboto is the fallback: 1250 glyphs against GS Sans's 500. */
@font-face{font-family:"GS Sans";src:url("../fonts/gs-sans-variable.woff2") format("woff2");
  font-weight:250 700;font-style:normal;font-display:swap}
@font-face{font-family:"GS Sans Condensed";
  src:url("../fonts/gs-sans-condensed-variable.woff2") format("woff2");
  font-weight:300 900;font-style:normal;font-display:swap}
@font-face{font-family:"Goldman Sans";src:url("../fonts/goldman-sans-regular.woff2") format("woff2");
  font-weight:400;font-style:normal;font-display:swap}
@font-face{font-family:"Roboto";src:url("../fonts/roboto-regular.woff2") format("woff2");
  font-weight:400;font-style:normal;font-display:swap}
@font-face{font-family:"Roboto";src:url("../fonts/roboto-medium.woff2") format("woff2");
  font-weight:500;font-style:normal;font-display:swap}
*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--f-body);
  font-size:17px;line-height:1.5;-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}
/* The UA rule for [hidden] is display:none at low precedence, so any author rule
   that sets display - .steps{display:flex}, #view-landing{display:flex} - silently
   beats it and the element stays visible. */
[hidden]{display:none!important}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;
  clip:rect(0 0 0 0);white-space:nowrap;border:0}
/* No topbar: the workspace opens straight onto the step nav. The top padding
   is what the topbar used to contribute - enough that the first control is
   not flush against the viewport edge. */
.shell{max-width:1500px;margin:0 auto;padding:clamp(14px,2vw,24px) clamp(16px,3vw,44px) 96px}

.sec{margin-bottom:clamp(26px,4vw,50px)}
/* The charts close with a rule, so the Risk Dashboard title below reads as a
   new part of the document rather than as a caption to them. Padding holds it
   off the cards; .sec's own margin carries the space beneath it. */
.sec.viz{padding-bottom:clamp(26px,4vw,50px);border-bottom:1px solid var(--line-strong)}
.sec-head{display:flex;align-items:baseline;justify-content:space-between;gap:16px;
  margin-bottom:14px;flex-wrap:wrap}
h1,h2{margin:0;font-family:var(--f-display);font-weight:var(--head-weight,600);color:var(--ink)}
h1{font-size:clamp(28.5px,3.5vw,41.5px);letter-spacing:var(--head-ls,-.015em);line-height:1.15}
h2{font-size:clamp(18.5px,1.9vw,23px);letter-spacing:var(--head-ls,-.01em)}
/* The stage title over the allocation table, matching proposalToolv2's
   .stage-heading h1 declaration for declaration: GS Sans Condensed - which is
   this page's --f-num - at 39px/1.08, weight 480, -.012em, no margin. The
   condensed face is variable across 300-900, so 480 is a real weight here
   rather than a synthesised one. Colour is not in v2's rule either; it
   inherits, and ours inherits the same near-black navy from the theme.
   Specificity (0,1,1) carries it over the h1,h2 and h2 rules above. */
h2.stage-title{font-family:var(--f-num);font-size:26px;font-weight:480;
  letter-spacing:-.008em;line-height:1.15;margin:0}
/* Its standfirst, from the same v2 rule set (.stage-heading>div>p:last-child):
   750px measure, 10px above, 16px, muted - our --ink-2 in place of v2's
   --muted, the two being the same grey to within a point per channel. */
/* The standfirst rides the title's own line (B3): this is a working surface
   opened again and again, and its title is wayfinding, not a headline. */
.stage-sub{max-width:750px;margin:6px 0 0;color:var(--ink-2);font-size:15px}
.stage-title .stage-sub{margin:0 0 0 10px;color:var(--ink-3);font-weight:400;letter-spacing:0;white-space:nowrap}
/* v2's .eyebrow, with its .stage-heading margin override folded in - ours only
   ever appears above a stage title. --accent stands in for v2's --blue-600,
   the two being the same mid blue in the same role. */
.eyebrow{margin:0 0 8px;color:var(--accent);font-family:var(--f-num);font-size:12px;
  font-weight:720;letter-spacing:.115em;text-transform:uppercase}
/* The stage heading stands off its table further than a section head does:
   it is a 39px title with a standfirst under it, not a 23px label. Scoped so
   At a glance and Risk dashboard keep the 14px of .sec-head. */
.sec-head.stage-head{margin-bottom:14px;position:relative}
/* The waiting indicator. Absolutely positioned on purpose: the pill it
   replaces lived in the notices strip, which is hidden when empty, so every
   resolve grew the strip - its own height plus a 20-30px margin - and pushed
   the whole document down and back. That shift above the table was the flash.
   Taken out of flow, this cannot move anything. */
.resolving{position:absolute;right:0;bottom:6px;width:18px;height:18px;
  border:2px solid var(--line-strong);border-top-color:var(--accent);
  border-radius:50%;animation:resolvespin .7s linear infinite}
@keyframes resolvespin{to{transform:rotate(360deg)}}
@media (max-width:640px){h2.stage-title{font-size:22px}.stage-sub{font-size:13.5px}.stage-title .stage-sub{display:block;margin:2px 0 0;white-space:normal}}
.sec-note{font-size:14.5px;color:var(--ink-3);max-width:52ch}
.lede{font-size:16.5px;color:var(--ink-2);max-width:62ch;margin:10px 0 0}

.panel{background:var(--surface);border:var(--panel-border,1px solid var(--line));
  border-radius:var(--radius);box-shadow:var(--shadow);padding:clamp(18px,2.6vw,30px)}

.scenario{display:grid;gap:clamp(18px,2.4vw,26px)}
.grp{border:0;padding:0;margin:0;min-width:0}
.grp+.grp{border-top:1px dashed var(--line-strong);padding-top:clamp(18px,2.4vw,26px)}
legend{padding:0;margin-bottom:13px;display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;width:100%}
.grp-idx{font-family:var(--f-num);font-size:12px;letter-spacing:.18em;text-transform:uppercase;
  color:var(--accent);font-weight:700}
.grp-hint{font-size:14px;color:var(--ink-3)}
.fieldgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(205px,1fr));gap:14px 18px}
.field{display:flex;flex-direction:column;gap:6px;position:relative;min-width:0}
.field label{font-size:13px;letter-spacing:.03em;color:var(--ink-2);font-weight:600}
input[type=text],select{font:inherit;font-family:var(--f-num);font-size:15.5px;color:var(--ink);
  background:var(--input-bg);border:1px solid var(--line-strong);border-radius:var(--radius-sm);
  padding:9px 11px;width:100%;appearance:none;transition:border-color .15s,box-shadow .15s}
select{background-image:var(--caret);background-repeat:no-repeat;
  background-position:right 11px center;background-size:11px 7px;padding-right:30px}
input[type=text]:hover,select:hover{border-color:var(--accent)}
input:focus-visible,select:focus-visible,.btn:focus-visible,.toggle:focus-visible{
  outline:2px solid var(--accent);outline-offset:2px}
.ta-hint{position:absolute;right:11px;top:32px;font-family:var(--f-num);font-size:11.5px;
  letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);pointer-events:none}
.field-note{font-size:12.5px;color:var(--ink-3);line-height:1.35}
.is-disabled{opacity:.48}
.toggle{width:42px;height:23px;border-radius:99px;background:var(--surface-2);
  border:1px solid var(--line-strong);position:relative}
.knob{position:absolute;top:2px;left:2px;width:17px;height:17px;border-radius:50%;background:var(--ink-3)}
.formactions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.btn{font:inherit;font-family:var(--f-num);font-size:14px;letter-spacing:.07em;
  text-transform:var(--btn-case,uppercase);font-weight:700;padding:11px 24px;
  border-radius:var(--radius-sm);border:1px solid transparent;cursor:pointer;transition:.15s}
.btn-primary{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
.btn-primary:hover:not(:disabled){filter:brightness(1.1)}
/* There was no :disabled rule, so a disabled button looked identical to a
   live one - the export button in particular sat there fully green while
   refusing to be pressed. Matches .step:disabled, already the page's idiom. */
.btn:disabled{opacity:.45;cursor:not-allowed}
.btn-ghost{background:transparent;color:var(--ink-2);border-color:var(--line-strong)}
.btn-ghost:hover{border-color:var(--accent);color:var(--accent)}

/* The frame follows the table. A capped table is narrower than the document,
   and a full-width wrapper would leave its surface and border stranded out to
   the right of the last column. fit-content shrinks to the table and still
   stops at the document edge, where overflow-x takes over and it scrolls. */
.tblwrap{overflow-x:auto;-webkit-overflow-scrolling:touch;border-radius:var(--radius);
  width:fit-content;max-width:100%}
.tbl{width:100%;border-collapse:collapse;font-family:var(--f-display);font-size:15px;min-width:850px}
.tbl th,.tbl td{text-align:left;padding:var(--cell-pad);white-space:nowrap}
.tbl .num{text-align:right;font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1}
.tbl thead th{background:var(--head-bg);color:var(--head-ink);font-weight:700;font-size:12.5px;
  letter-spacing:.09em;text-transform:uppercase;border-bottom:2px solid var(--line-strong);
  position:sticky;top:0;z-index:2}
.tbl thead th.sub{font-size:12px;letter-spacing:.11em;opacity:.78;border-bottom-width:1px;font-weight:600}
.rowhead{text-align:left!important;position:sticky;left:0;z-index:3;background:var(--head-bg)}
/* The pinned column's HEADER sits above the scrolling headers, which it did
   not: `.tbl thead th` (0,1,2) outranks `.rowhead` (0,1,0), so the corner cell
   was taking the scrolling headers' own z-index of 2 and losing to them on
   document order as the table scrolled right. Specificity, not the value, was
   the bug - and the background is already opaque. */
.tbl thead th.rowhead{z-index:5}
/* The row-header column sizes to its longest label - category names and
   indented reporting names - and the numeric columns share the rest. In an
   auto-layout table a small percentage width resolves to the content's
   minimum, and cells are already nowrap. The implementation table is excluded:
   its first two columns are pinned at their specified widths (spec 9.3). */
/* The risk table sizes its own columns through <col> (sizeRiskColumns), so
   it must not also carry the shrink-to-content width the allocation table
   uses - the two disagree and fixed layout picks the cell. */
/* The strategic allocation table reads a shade smaller and tighter than the
   others: it is the longest table on the page and the one most often read as
   a whole. Scoped to .alloc so the risk dashboard and the implementation
   table keep the shared 15px and the theme's own cell padding. */
.tbl.alloc{font-size:14px}
.tbl.alloc th,.tbl.alloc td{padding-top:2px;padding-bottom:2px}
.tbl.alloc .rowhead,.tbl.alloc tbody th{width:1%}
/* Every portfolio column exactly the same width, whatever the column count
   and however long the derived names are - a comparison table whose columns
   differ in width reads as though the numbers differ in kind. Auto layout
   cannot promise that: it honours each column's own content minimum, so the
   columns come out within a few pixels of each other but never equal. Fixed
   layout divides the remaining space equally by definition, so the table
   takes it, with the row header pinned to the measured content width the
   renderer publishes as --alloc-c1 and a min-width that keeps the equal
   columns wide enough for the longest header (see sizeAllocColumns). */
.tbl.alloc{table-layout:fixed}
/* Adding or removing a column changes three measured pixel values at once -
   the table's own width and the two column widths the renderer publishes.
   Registering the custom properties as lengths is what lets them interpolate;
   unregistered they are just strings and jump. Browsers without @property
   simply keep today's instant change, so this is additive. */
@property --fixed-c1{syntax:'<length>';inherits:true;initial-value:0px}
@property --fixed-col{syntax:'<length>';inherits:true;initial-value:0px}
.tbl.alloc{transition:width var(--col-motion),
  --fixed-c1 var(--col-motion),--fixed-col var(--col-motion)}
/* The risk table lays out automatically and takes its geometry from these two
   measured values (sizeRiskColumns). Column one is pinned exactly - min and
   max together - so the crisis names cannot be clipped and cannot push into
   the first portfolio's Nominal column. The data cells only state a floor, so
   they share whatever is left; when the floor wins, the table outgrows the
   wrapper and it scrolls. */
.tbl.risk th:first-child,.tbl.risk td:first-child{
  width:var(--risk-c1,auto);min-width:var(--risk-c1,auto);max-width:var(--risk-c1,auto)}
.tbl.risk tbody tr.band th,.tbl.risk tbody tr.band td{
  width:auto;min-width:0;max-width:none}
.tbl.risk thead th.num,.tbl.risk tbody td.num,.tbl.risk thead th.sub{
  min-width:var(--risk-col,auto)}
/* Twice the standard header height (37px measured), stated rather than padded
   so it holds whatever the tallest cell contains - the base column carries a
   tooltip and the comparisons a remove control, so their natural heights
   differ. Scoped to the allocation table; the risk dashboard's header is two
   rows already. */
.tbl.alloc thead th{height:74px;vertical-align:middle}
/* Same for the risk dashboard's first header row - the one carrying the
   portfolio names. Its second row is the Nominal/Real pairing and keeps its
   own height, so the rule is pinned to the first row rather than to thead. */
.tbl.risk thead tr:first-child th{height:54px;vertical-align:middle}
/* The export card is marked by a rule down its leading edge; the allocation
   table and the two chart cards take the same device in the accent blue, so
   the three read as one family. 3px against the card's 4px because the table
   carries it across its full width, not down a short edge. An explicit class
   rather than :has(.tbl.alloc) - this ships to a managed browser estate and
   the selector is not worth the bet. */
.tblwrap.accent-top{border-top:1px solid var(--accent)}
/* Left-aligned, growing rightward as columns are added. Centring was tried
   and abandoned: at one column the table sat hundreds of pixels from the
   heading above it, and the section read as two alignments stacked. */
.tbl.alloc thead th.rowhead{width:var(--fixed-c1,25%)}
.tbl.alloc thead th.num:not(.addcol){width:var(--fixed-col,auto)}
/* At the column cap a long derived name wraps rather than forcing the column
   wider - the cap is the point. Data cells stay nowrap. */
.tbl.alloc thead th.num,.tbl.risk thead th.num{white-space:normal}
/* The risk table declares its columns: its header cells span Nominal/Real
   pairs, and <col> widths are the only way to split a pair exactly evenly
   under fixed layout. */
/* widths are written onto these by sizeRiskColumns, in pixels */
/* Section bands wrap instead of forcing the first column wide enough to hold
   "Conditional Value at Risk with 99% Confidence". */
tr.band th{white-space:normal}
/* the Nominal/Real strip sits in the body, where the split begins */
/* Nominal/Real. The .78 opacity is gone rather than the colour changed: it
   was fading the text and its underline together, so lifting it darkens both
   at once and the two stay in step. */
tr.subhead th{background:var(--head-bg);color:var(--head-ink);font-weight:600;
  font-size:12px;letter-spacing:.11em;text-transform:uppercase;
  border-bottom:1px solid var(--line-mid,var(--line-strong))}
tr.subhead td{background:var(--surface);position:sticky;left:0;z-index:1}
.tbl tbody th{position:sticky;left:0;background:var(--surface);z-index:1;font-weight:400;
  color:var(--ink-2);text-align:left}
.base-tag{display:inline-block;margin-left:7px;font-size:11.5px;letter-spacing:.11em;padding:2px 5px;
  border-radius:var(--radius-sm);background:var(--accent);color:var(--accent-ink);vertical-align:middle}
tr.cat th,tr.cat td{font-weight:700;color:var(--ink);background:var(--cat-bg);
  border-top:1px solid var(--line-strong)}
/* Cell content wrapper - the thing that can actually be collapsed when a row
   comes or goes. inline-block so it shrink-wraps: sizeFixedColumns measures
   the columns in auto layout, and a block child would claim the whole column
   and wreck the measurement. */
.cw{display:inline-block;vertical-align:top;overflow:hidden;max-width:100%}
/* a figure that has just changed (F1): ruled in the accent, and let go */
.cw.chg{animation:cwchg 1.8s ease-out}
@keyframes cwchg{0%,35%{box-shadow:inset 0 -2px 0 var(--accent)}100%{box-shadow:inset 0 -2px 0 rgba(31,95,191,0)}}
tr.asset th{padding-left:16px}
tr.asset td,tr.asset th{color:var(--ink-row,var(--ink-2))}
tr.total th,tr.total td{font-weight:800;color:var(--ink);background:var(--cat-bg);
  border-top:2px solid var(--line-strong);border-bottom:2px solid var(--line-strong)}
tr.metric th,tr.metric td{font-weight:700;color:var(--ink);background:var(--metric-bg)}
/* The allocation table as chosen from the style sheet (D151, style 7b of
   proposals/allocation-table-styles.html). Each category row is on the grey
   of the estimates at the foot, carries its key colour in a swatch, and is
   set off from the assets above it by a band of white rather than a rule;
   the assets are indented past the swatch so their names line up with the
   category's. Each head carries its portfolio's category mix in the same
   colours (mixBar). The total drops its fill for a single dark rule, so the
   grey below it reads as the estimates' alone. Scoped to .alloc: the
   implementation table's category rows keep the shared rules. */
.col-mix{display:flex;width:100%;max-width:150px;height:8px;margin:7px 0 0 auto;border-radius:4px;overflow:hidden}
.col-mix span{display:block;min-width:1px}
/* ends under the name, not under a comparison's remove control */
.has-rm .col-mix{margin-right:21px}
.cat-sw{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:9px;vertical-align:0}
.tbl.alloc tr.cat th,.tbl.alloc tr.cat td{background:var(--metric-bg);border-top:0;border-bottom:0;
  padding-top:5px;padding-bottom:5px}
.tbl.alloc tr.asset + tr.cat th,.tbl.alloc tr.asset + tr.cat td{border-top:6px solid var(--surface)}
.tbl.alloc tr.cat + tr.asset th,.tbl.alloc tr.cat + tr.asset td{padding-top:4px}
.tbl.alloc tr.asset th{padding-left:34px}
.tbl.alloc tr.asset th,.tbl.alloc tr.asset td{color:var(--ink-2)}
.tbl.alloc tr.total th,.tbl.alloc tr.total td{background:var(--surface);font-weight:700;
  border-top:1px solid var(--ink);border-bottom:0;padding-top:5px;padding-bottom:3px}
.tbl.alloc tr.metric th,.tbl.alloc tr.metric td{font-weight:600}
tr.band th{background:var(--band-bg);color:var(--band-ink);font-size:11.5px;letter-spacing:.18em;
  text-transform:uppercase;font-weight:800;padding:12px 14px;position:sticky;left:0}
.tbl tbody tr:not(.band):hover td,.tbl tbody tr:not(.band):hover th{background:var(--row-hover)}
.neg{color:var(--neg)}
.span2{border-left:1px solid var(--line)}
/* dashboard convention: #alertArea carries API errors */
#alertArea:empty{display:none}
.alert{padding:11px 15px;border-radius:var(--radius-sm);margin:0 0 16px;font-size:14px;border:1px solid}
.alert-error{background:#FDE8E8;border-color:#F1B8B2;color:#9B1C1C}
.alert-warning{background:#FEF3C7;border-color:#F3D48A;color:#B45309}
.alert-success{background:#E7F4EC;border-color:#B7E0C5;color:#176A33}

@media (max-width:900px){.tbl{font-size:14px;min-width:740px}}
@media (max-width:560px){
  .shell{padding-bottom:60px}
  .fieldgrid{grid-template-columns:1fr}
  .btn{width:100%;text-align:center}
}
"""

from themes import THEMES, DEFAULTS
from pickers import SHARED_CSS, CORE_JS, OPT_JS, PICKERS
from implementation import IMPL_CSS, IMPL_JS
from repository import REPO_CSS, REPO_JS

# ── state chrome: loading, empty, error and responsive additions ─────────────
# The surfaces the HTTP flip introduced (spec 10): skeleton cells, the failed
# column, the choose-a-base panel, the basis rebuild confirmation, the schema
# failure card, the describe() footer, and the popover's bottom-sheet form.
STATE_CSS = r"""
main{display:block}
.skip-link{position:absolute;left:-9999px;top:0;z-index:200;background:var(--accent);
  color:#fff;padding:9px 16px;border-radius:0 0 6px 0;font-family:var(--f-num);font-size:13px}
.skip-link:focus{left:0}

/* skeleton cells (spec 10.1): a 60%-width shimmer bar */
.skel{display:inline-block;width:60%;min-width:42px;height:12px;border-radius:3px;
  background:linear-gradient(90deg,var(--line) 25%,var(--surface-2) 42%,var(--line) 60%);
  background-size:200% 100%;animation:skel-sweep 1.1s linear infinite}
@keyframes skel-sweep{from{background-position:200% 0}to{background-position:-200% 0}}
.col-ellipsis{display:inline-block;margin-left:5px;animation:skel-blink 1.2s steps(4,end) infinite}
@keyframes skel-blink{0%{opacity:.2}50%{opacity:1}100%{opacity:.2}}

/* ── the service being down (D64) ──
   Two surfaces. The banner is for a workspace that survived on its cache -
   the proposal is intact, only the writes are gone - so it is a quiet strip
   in the warning colour, not a takeover. The page below it is for a cold
   landing with nothing cached: warm by choice, and still carrying the two
   things that make an error page usable - that the work is safe, and that
   the page is trying again by itself. */
.degraded{display:flex;align-items:center;gap:12px;flex-wrap:wrap;
  background:#FEF3C7;border-bottom:1px solid #F3D48A;color:#7A4A0A;
  padding:9px 20px;font-size:13px;position:sticky;top:0;z-index:60}
.degraded .st{display:inline-flex;align-items:center;gap:7px;background:rgba(255,255,255,.72);
  border-radius:10px;padding:2px 9px;font-family:var(--f-num);font-size:11px;font-weight:700;
  letter-spacing:.12em;text-transform:uppercase;white-space:nowrap}
.degraded .st .dot{width:7px;height:7px;border-radius:50%;background:currentColor}
.degraded-txt b{font-weight:700}
.degraded-sp{flex:1}
.degraded-retry{font-family:var(--f-num);font-size:12px;color:#92600A;white-space:nowrap;
  font-variant-numeric:tabular-nums}
.degraded-now{appearance:none;border:1px solid #E0B25C;background:rgba(255,255,255,.7);color:#7A4A0A;
  border-radius:4px;padding:4px 10px;font-family:var(--f-num);font-size:11px;font-weight:700;
  letter-spacing:.06em;text-transform:uppercase;cursor:pointer;white-space:nowrap}
.degraded-now:hover{background:#fff}
.degraded-now:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* the cold-landing page */
.down{max-width:520px;margin:0 auto;padding:56px 20px 64px;text-align:center;
  display:flex;flex-direction:column;align-items:center;gap:14px}
.down-art{line-height:0}
.down h2{margin:0;font-size:25px;font-weight:700;letter-spacing:-.01em;color:var(--ink);text-wrap:balance}
.down-sub{margin:0;font-size:15px;color:var(--ink-2);max-width:44ch;line-height:1.55}
.down-safe{margin:0;font-size:13.5px;color:var(--ok);background:var(--ok-soft,#E7F4EC);
  border-radius:5px;padding:8px 14px;max-width:44ch}
.down-retry{margin:0;font-family:var(--f-num);font-size:13px;color:var(--ink-3);
  font-variant-numeric:tabular-nums}
.down-actions{display:flex;gap:9px;margin-top:2px}
.down-detail{margin:8px 0 0;font-size:12px}
.down-toggle{appearance:none;background:none;border:0;padding:0;font-family:var(--f-num);font-size:12px;
  letter-spacing:.05em;color:var(--ink-3);cursor:pointer;text-decoration:underline}
.down-toggle:hover{color:var(--ink-2)}
.down-reason{display:block;margin-top:7px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
  font-size:11.5px;color:var(--ink-3);word-break:break-word}
/* the failed column (spec 10.3): Failed chip in the header, Retry beneath it */
.tbl thead th .bdg{margin-left:7px;vertical-align:middle}
.col-retry{display:block;margin:4px 0 0 auto;font:inherit;font-family:var(--f-num);
  font-size:11.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;
  color:var(--accent);background:none;border:1px solid var(--line-strong);border-radius:3px;
  padding:2px 8px;cursor:pointer}
.col-retry:hover{border-color:var(--accent)}

/* choose-a-base / cannot-render panels (spec 10.2, 10.3) */
.doc-empty{background:var(--surface);border:1px dashed var(--line-strong);
  border-radius:var(--radius);padding:44px 30px;text-align:center;
  margin:0 0 clamp(26px,4vw,50px)}
.doc-empty h3{margin:0 0 8px;font-family:var(--f-display);font-size:19px;color:#16243A}
.doc-empty p{margin:0 auto;max-width:46ch;color:var(--ink-2);font-size:14.5px}
.doc-empty .btn{margin-top:16px}
.doc-empty-detail{margin-top:8px;color:var(--ink-3);font-size:13px}

/* The document arriving for the first time: one fade, everything together.
   No translate - a rising document would move the sections relative to each
   other again, which is the thing being fixed. */
.doc-reveal{animation:docreveal var(--reveal-motion) ease-out both}
@keyframes docreveal{from{opacity:0}to{opacity:1}}

/* ── guiding the first build (D91) ──
   One control is next until the base exists. In the rail it takes the focus
   blue - the colour the tier ring used to carry, moved from the whole tier to
   the one field. In the document the choose-a-base panel is a card that names
   the step, and when the rail sits beside the document a dashed line runs
   from the card to the field. Narrow, the rail stacks above, the line is not
   drawn and focus moving on does the guiding. */
.rail .field.is-next>label{color:var(--rail-ink)}
.rail .field.is-next select,.rail .sl-row.is-next select{border-color:var(--rail-focus,#8FB4FF);
  box-shadow:0 0 0 3px rgba(143,180,255,.28);animation:guidebeckon 1.8s ease-in-out infinite}
@keyframes guidebeckon{0%,100%{box-shadow:0 0 0 3px rgba(143,180,255,.28)}
  50%{box-shadow:0 0 0 5px rgba(143,180,255,.12)}}
.doc-empty.guide{text-align:left;max-width:380px;padding:18px 20px 16px;border:1px solid var(--accent);
  box-shadow:0 2px 12px rgba(31,95,191,.10);transition:margin-top .45s cubic-bezier(.4,0,.2,1)}
.doc-empty.guide h3{font-size:18px;margin:2px 0 6px}
.doc-empty.guide p{margin:0;max-width:none}
.doc-empty.guide .guide-step{font-family:var(--f-num);font-size:11.5px;font-weight:700;letter-spacing:.14em;
  text-transform:uppercase;color:var(--accent)}
.doc-empty.guide .guide-where{margin-top:10px;font-size:13px;color:var(--ink-3)}
.guide-narrow{display:none}
@media (max-width:1039px){
  .guide-wide{display:none}
  .guide-narrow{display:inline}
  .doc-empty.guide{max-width:none;margin-top:0!important}
  .guide-wire{display:none}
}
.guide-wire{position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:55;overflow:visible}
.guide-wire path{fill:none;stroke:var(--rail-accent,#2A6AD0);stroke-width:1.6;stroke-dasharray:5 4;
  animation:guidemarch 1s linear infinite}
.guide-wire circle{fill:var(--rail-accent,#2A6AD0)}
@keyframes guidemarch{to{stroke-dashoffset:-9}}


/* basis rebuild confirmation (spec 11.4) */
.basis-confirm{margin-top:10px;background:var(--rail-input-bg,#1D2F4B);
  border:1px solid var(--rail-input-border,#52739C);border-radius:5px;padding:10px 12px}
.basis-confirm p{margin:0 0 9px;font-size:13.5px;color:var(--rail-ink,#fff)}
.basis-confirm div{display:flex;gap:8px}
.basis-confirm .btn{padding:7px 12px;font-size:12.5px;flex:1}
/* the type to move to, where the one in force is not offered there (D259) */
.basis-confirm .basis-type{flex-direction:column;gap:6px;margin:0 0 10px}

/* built-list status notes */
.built-status{font-size:11.5px;color:var(--rail-ink-3);margin-left:6px}
.built-status.err{color:#F3A9A2}

/* describe() footer */
.doc-foot{margin:26px 0 0;font-family:var(--f-num);font-size:12px;letter-spacing:.04em;
  color:var(--ink-3)}

/* popover checkboxes sit on a light ground; the .chk defaults are rail-scoped */
.pop .chk{margin:0 0 9px}
.pop .chk label{color:var(--ink-2)}
.pop .chk input{background:var(--surface);border:1px solid var(--line-strong)}
.pop .chk input:checked{background:var(--accent);border-color:var(--accent)}
.pop .chk input:focus-visible{outline-color:var(--accent)}
.pop .chk-note{color:var(--ink-3);margin-left:25px}
.pop-added{color:#176A33}

/* below 1040px the popover becomes a bottom sheet, and the small controls
   grow to touch size (spec 12) */
@media (max-width:1039px){
  .pop.sheet{left:0!important;right:0;bottom:0;top:auto!important;width:auto;
    border-radius:12px 12px 0 0;box-shadow:0 -8px 30px rgba(16,24,40,.25)}
  .plus{width:44px;height:44px}
  .pop-close{width:44px;height:44px;display:flex;align-items:center;justify-content:center}
}

/* keyboard users can scroll the wide tables (spec 13.2) */
.tblwrap:focus-visible{outline:2px solid var(--accent);outline-offset:2px}

/* sleeve tier: the per-select retry. The auto-attached row it used to carry
   is gone - a category whose sleeve is fixed by rule and put there by a
   toggle needs no control in the rail, only the note that says it is in the
   model (D53). */
.sl-retry{font:inherit;font-size:12px;color:var(--rail-focus,#8FB4FF);background:none;
  border:1px solid var(--rail-input-border,#52739C);border-radius:4px;padding:4px 8px;
  cursor:pointer;justify-self:start}

/* Signed figures. These need the extra class to outrank `tr.asset td`, which
   sets the muted row colour and is more specific than a bare .neg - which is
   why spec 9.2's "negative figures take --red" had never actually rendered.
   Only the stress rows carry these classes: a Value at Risk block is losses
   by definition, so painting all of it red says nothing. */
.tbl td.neg{color:var(--neg,#B42318)}
.tbl td.pos{color:#1A7F37}

/* The measure blocks - stress periods, VaR, CVaR, probability of loss - are
   long runs of single figures and read better tight. The factor analytics
   rows above them keep the standard height. */
.tbl.risk tbody tr.asset th,.tbl.risk tbody tr.asset td{padding-top:1px;padding-bottom:1px}
.tbl.risk tbody tr.subhead th{padding-top:2px;padding-bottom:2px}
/* Half the 12px the shared band rule sets: these three section bands are the
   risk dashboard's own structure, and at full height they cost more vertical
   room than the rows they introduce. */
.tbl.risk tbody tr.band th{padding-top:6px;padding-bottom:6px}

/* Remove a comparison from its own column header. The base has none: it
   cannot be removed, only changed (spec 2.7). */
.tbl thead th.num{position:relative}
/* Inline, immediately after the column's name rather than pinned to the
   corner of the cell. 24px square for the WCAG 2.2 target-size minimum
   (spec 13), but with no fill until hover, so what reads is the glyph beside
   the label and not a button. Faint until wanted: a remove control on every
   comparison column should not be the loudest thing in the header. */
/* The label and the control are laid out together rather than the control
   being hung off the baseline: vertical-align could only ever approximate
   this, because the button is a 24px box and the label is 12.5px uppercase
   with its own line box. A flex row centres the two on each other exactly. */
.col-head{display:inline-flex;align-items:center;justify-content:flex-end;gap:1px;
  max-width:100%;text-align:right}
/* A column's mark and name (A2, D1). The mark is the portfolio's disc on the
   risk and return chart, in the chart's two colours, so the two are read
   against each other; the proposed column says what it is over its name. */
.col-mark{flex:0 0 auto;width:17px;height:17px;border-radius:50%;margin-right:6px;
  display:inline-flex;align-items:center;justify-content:center;
  background:#1F5FBF;color:#fff;font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:0;line-height:1}
.col-mark.is-prop{background:#16243A}
.col-nm{display:inline-block;text-align:right;min-width:0}
.col-role{display:block;font-size:9.5px;font-weight:700;letter-spacing:.16em;color:var(--accent);line-height:1.2;margin-bottom:1px}
.col-rm{display:inline-flex;align-items:center;justify-content:center;flex:0 0 auto;
  width:24px;height:24px;padding:0;margin:0 -4px 0 1px;
  border:0;border-radius:3px;background:none;color:var(--neg,#B42318);
  font-family:var(--f-num);font-size:15px;line-height:1;cursor:pointer;
  transition:background .12s ease}
.col-rm:hover{background:var(--surface-2)}
.col-rm:focus-visible{outline:2px solid var(--accent);outline-offset:1px}

/* ── the docked column heads (B1) ── */
.col-dock{position:fixed;z-index:50;overflow:hidden;pointer-events:none;
  background:var(--head-bg);border-bottom:2px solid var(--line-strong);box-shadow:0 6px 14px -8px rgba(16,24,40,.28)}
.col-dock[hidden]{display:none}
.dock-cell{position:absolute;top:0;bottom:0;display:flex;align-items:center;justify-content:flex-end;
  padding:var(--cell-pad);padding-top:0;padding-bottom:0;box-sizing:border-box;white-space:normal;line-height:1.2;overflow:hidden;
  font-family:var(--f-display);font-size:12.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--head-ink)}
.dock-cell.is-txt{justify-content:flex-start}
.dock-cell.is-fixed{background:var(--head-bg);z-index:1}
/* ── a table that carries on to the right (H3) ── */
.sec{position:relative}
.tbl-more{position:absolute;width:14px;pointer-events:none;z-index:4;opacity:0;transition:opacity 150ms linear;
  background:radial-gradient(farthest-side at 100% 50%,rgba(12,24,44,.24),rgba(12,24,44,0))}
.tbl-more.on{opacity:1}
/* ── the way on (B4) ── */
.aa-next{display:flex;align-items:center;gap:12px 20px;flex-wrap:wrap;margin-top:34px;padding:14px 18px;
  background:var(--surface);border:1px solid var(--line-strong);border-top:2px solid var(--accent);border-radius:var(--radius)}
.aa-next[hidden]{display:none}
.aa-next-txt{margin:0;flex:1 1 260px;font-size:14.5px;color:var(--ink-2)}
.aa-next-txt b{color:var(--ink);font-weight:600}
/* ── the rail as one line, narrow (H2) ── */
.rail-sum{display:none}
@media (max-width:1039px){
  body.rail-summary .rail{position:sticky;top:0;z-index:58}
  /* clear of the dashboard's user chip, fixed at the window's top right */
  body.rail-summary .rail-sum{display:flex;align-items:center;gap:12px;padding:10px 104px 10px 16px}
  .rail-sum-txt{flex:1;min-width:0;font-size:13.5px;color:var(--rail-ink-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .rail-sum-txt b{color:var(--rail-ink);font-weight:600}
  body.rail-summary:not(.rail-editing) .rail-brand,
  body.rail-summary:not(.rail-editing) .rail-tiers,
  body.rail-summary:not(.rail-editing) .rail-admin-bar{display:none}
  /* open for editing it is a long form again, and must scroll with the page */
  body.rail-summary.rail-editing .rail{position:static}
}
/* ── narrow tables: the label column wraps inside its cap (H3) ── */
@media (max-width:700px){
  .tbl tbody th,.tbl tbody th .cw{white-space:normal}
  .tbl tbody th{line-height:1.25}
}
/* Collapsing the rail. It folds to a strip that still carries the control, so
   the way back is always in view, and the document reclaims the width. */
.rail-brand{position:relative;padding-right:44px}
/* --rail-input-border is the value spec 6.2 substituted for the house one
   precisely because it clears 3:1 against the navy; the rail's own divider
   colour would leave this control invisible. */
.rail-toggle{position:absolute;top:14px;right:8px;width:28px;height:28px;padding:0;
  display:flex;align-items:center;justify-content:center;
  border:1px solid var(--rail-input-border,#52739C);
  border-radius:4px;background:none;color:var(--rail-ink-2);font-size:14px;line-height:1;
  cursor:pointer}
.rail-toggle:hover{color:var(--rail-ink);background:var(--rail-input-bg,#1D2F4B)}
.rail-toggle:focus-visible{outline:2px solid var(--rail-focus,#8FB4FF);outline-offset:2px}
/* The way home (D256): the brand, all of it but the fold control, which keeps
   its own corner; folded, a house under that control; narrow, a line. */
.rail-home{position:absolute;left:0;top:0;bottom:0;right:44px;z-index:1;display:block;
  color:var(--rail-ink-2);border-radius:4px}
.rail-home:focus-visible{outline:2px solid var(--rail-focus,#8FB4FF);outline-offset:-4px}
.rail-home:hover ~ b,.rail-home:focus-visible ~ b{text-decoration:underline;text-underline-offset:4px;
  text-decoration-thickness:1px}
.rail-home svg,.rail-home-txt{display:none}
body.rail-collapsed .rail-home{left:auto;right:10px;top:50px;bottom:auto;width:28px;height:28px;
  border:1px solid var(--rail-input-border,#52739C);align-items:center;justify-content:center;display:flex}
body.rail-collapsed .rail-home svg{display:block}
body.rail-collapsed .rail-home:hover{color:var(--rail-ink);background:var(--rail-input-bg,#1D2F4B)}

/* The fold is animated, and the technique matters: everything inside the rail
   is held at the EXPANDED width so that narrowing the rail clips it, rather
   than reflowing 352px of form controls through every width down to 48px. The
   rail's own overflow-x does the clipping. Without this the collapse reads as
   the fields crushing themselves, which is both ugly and expensive - a full
   relayout of the tier content on every frame. */
.rail{overflow-x:hidden;transition:width var(--rail-motion)}
.rail-tiers{width:var(--rail-w);transition:opacity 190ms linear 70ms}
.rail-brand{transition:padding var(--rail-motion)}
/* nowrap rather than a fixed width: the brand lines already fit on one line at
   the expanded width, so this holds them there and lets the rail clip them. */
/* Child combinator throughout: the toggle button lives inside .rail-brand and
   carries its own <span> for the chevron, which a descendant selector reaches
   too - fading the brand lines would fade the control's glyph with them. */
.rail-brand>b,.rail-brand>span{white-space:nowrap;transition:opacity 150ms linear}
body.has-rail .shell{transition:margin-left var(--rail-motion)}
/* The control sits against the rail's right edge in both states, so it is
   carried inward by the same animation instead of jumping between two
   positions. At 48px wide, right:10px leaves it centred in the strip. */
.rail-toggle{right:10px}

body.rail-collapsed .rail{width:var(--rail-w-collapsed,48px)}
/* visibility, not display: display cannot transition, and dropping the tiers
   instantly would empty the rail before it had begun to move. The 0s delay
   holds them in the accessibility tree and the tab order until the fold has
   finished, and removes them the instant it does. */
body.rail-collapsed .rail-tiers{opacity:0;visibility:hidden;
  transition:opacity 150ms linear,visibility 0s 150ms}
body.rail-collapsed .rail-brand{padding:14px 10px 12px;border-bottom:none}
body.rail-collapsed .rail-brand>b,body.rail-collapsed .rail-brand>span{opacity:0;
  transition:opacity 110ms linear}
body.has-rail.rail-collapsed .shell{margin-left:var(--rail-w-collapsed,48px);max-width:none}

@media (max-width:1039px){
  /* Stacked: the rail is static and full width, so there is no fold to slide.
     Collapsing hides the tiers and nothing animates sideways. */
  .rail,body.has-rail .shell{transition:none}
  body.rail-collapsed .rail{width:auto}
  body.rail-collapsed .rail-tiers{width:auto}
  body.has-rail.rail-collapsed .shell{margin-left:0}
}

.alert-info{background:#E3EBFA;border-color:#B9CDF0;color:#1E4FA3}
"""


# ---------------------------------------------------------------- assembly --
def vars_css(v):
    rows = ["  --{}:{};".format(k, val) for k, val in DEFAULTS.items()]
    rows += ["  --{}:{};".format(k, val) for k, val in v.items()]
    rows.append("  --caret:{};".format(caret(v.get("ink-3", v.get("ink", "#555")))))
    if v.get("rail-caret-color"):
        rows.append("  --rail-caret:{};".format(caret(v["rail-caret-color"])))
    return ":root{\n" + "\n".join(rows) + "\n}"

RAIL_CSS = """

/* ── scrollbars ──────────────────────────────────────────────────────────────
   Left to the platform, these are not the same page on two machines: macOS
   draws thin overlay bars that fade when idle, Windows draws classic ones that
   are wider, opaque and always present. The rail's track and the
   implementation table's horizontal bar carried real width on Windows and the
   whole document read heavier for it (D88).

   So the bar is stated rather than inherited. Both syntaxes are needed: the
   standard properties serve Firefox and current Chromium, the -webkit-
   pseudo-elements everything else. The thumb is drawn inside a transparent
   border with background-clip, which is what makes a 10px gutter carry a 4px
   bar - narrower than any scrollbar-width keyword allows on its own.

   The rail is the exception and needs its own: it is navy, and a thumb in the
   document's line colour would be nearly invisible on it. */
*{scrollbar-width:thin;scrollbar-color:var(--line-strong) transparent}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-corner{background:transparent}
::-webkit-scrollbar-thumb{background:var(--line-strong);border:3px solid transparent;
  background-clip:content-box;border-radius:8px}
::-webkit-scrollbar-thumb:hover{background:var(--ink-3);background-clip:content-box}

.rail{scrollbar-color:rgba(255,255,255,.28) transparent}
.rail::-webkit-scrollbar-thumb{background:rgba(255,255,255,.28);background-clip:content-box}
.rail::-webkit-scrollbar-thumb:hover{background:rgba(255,255,255,.45);background-clip:content-box}

.rail{position:fixed;top:0;left:0;bottom:0;width:var(--rail-w);background:var(--rail-bg);
  border-right:1px solid var(--rail-line-strong);overflow-y:auto;z-index:50;
  display:flex;flex-direction:column}
.rail-brand{padding:18px 20px 14px;border-bottom:1px solid var(--rail-line);position:sticky;top:0;
  background:var(--rail-bg);z-index:2}
.rail-brand>b{display:block;font-family:var(--f-num);font-size:22px;color:var(--rail-ink);
  font-weight:var(--brand-weight,700);letter-spacing:-.01em}
/* The product line under the group name was styled to match the
   placeholder-rates flag exactly, on request: the same semibold gold at the
   same line height, sentence case and unspaced, inheriting the body face. The
   values were repeated rather than shared so that restyling the warning could
   not silently restyle the brand - which is why this survives the flag's own
   removal (D104) unchanged. */
.rail-brand>span{display:block;margin:2px 0 0;font-size:15px;font-weight:600;
  color:var(--rail-eyebrow,#F3C46B);line-height:1.4}
.rail-body{padding:16px 20px 30px;flex:1}
.rail-grp{font-family:var(--f-num);font-size:11px;letter-spacing:.16em;text-transform:uppercase;
  color:var(--rail-ink-3);font-weight:700;margin:0 0 4px}
.rail-note{font-size:13px;color:var(--rail-ink-2);margin:0 0 16px;line-height:1.45}
.rail .field label{color:var(--rail-ink-2)}
.rail .grp-hint,.rail .field-note,.rail .ta-hint{color:var(--rail-ink-3)}
.rail .grp-idx{color:var(--rail-accent,var(--accent))}
.rail .grp+.grp{border-top-color:var(--rail-line)}
.rail input[type=text],.rail select{background-color:var(--rail-input-bg,var(--input-bg));
  border-color:var(--rail-input-border,var(--line-strong));color:var(--rail-ink)}
.rail select{background-image:var(--rail-caret,var(--caret));background-repeat:no-repeat;
  background-position:right 11px center}
.rail input[type=text]:hover,.rail select:hover{border-color:var(--rail-accent,var(--accent))}
.rail input:focus-visible,.rail select:focus-visible,.rail .btn:focus-visible{
  outline-color:var(--rail-focus,var(--accent))}
.rail .toggle{background-color:var(--rail-input-bg,var(--surface-2));
  border-color:var(--rail-input-border,var(--line-strong))}
.rail .knob{background:var(--rail-ink-3)}
.rail .btn-primary{background:var(--rail-accent,var(--accent));
  border-color:var(--rail-btn-border,var(--rail-accent,var(--accent)));
  color:var(--rail-accent-ink,var(--accent-ink))}
.rail .btn-ghost{color:var(--rail-ink-2);border-color:var(--rail-input-border,var(--line-strong))}
.rail .btn-ghost:hover{color:var(--rail-ink);border-color:var(--rail-accent,var(--accent))}
.rail .fieldgrid{grid-template-columns:1fr;gap:12px}
.rail .scenario{gap:18px}
.rail legend{margin-bottom:10px}
.rail .formactions{margin-top:2px}
.rail .formactions .btn{width:100%;text-align:center}
.rail-foot{padding:14px 20px;border-top:1px solid var(--rail-line);font-family:var(--f-num);
  font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:var(--rail-ink-3)}
body.has-rail .shell{margin-left:var(--rail-w);max-width:1320px}
@media (max-width:1039px){
  .rail{position:static;width:auto;border-right:none;border-bottom:1px solid var(--rail-line-strong)}
  .rail-brand{position:static}
  .rail-home,body.rail-collapsed .rail-home{position:static;display:inline-flex;align-items:center;gap:6px;
    width:auto;height:auto;border:none;margin:0 0 8px;font-size:13px;color:var(--rail-ink-2)}
  .rail-home svg,body.rail-collapsed .rail-home svg{display:block}
  .rail-home-txt{display:inline;text-decoration:underline;text-underline-offset:3px}
  .rail .fieldgrid{grid-template-columns:repeat(auto-fit,minmax(205px,1fr))}
  .rail .formactions .btn{width:auto}
  body.has-rail .shell{margin-left:0}
}
"""

PAGE_SHELL = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<meta name="description" content="{blurb}">
<link rel="stylesheet" href="static/css/{slug}.css">
</head>
<body class="has-rail">
<!-- Dashboard convention: accessGate.js first so the sign-in overlay can render,
     then globals.js which sets API_BASE. Absolute paths, served by the dashboard's
     Flask process; opened from file:// they 404 harmlessly and the page's own
     typeof guard keeps API_BASE working. -->
<script src="/static/js/accessGate.js"></script>
<script src="/static/js/globals.js"></script>
<a class="skip-link" href="#main">Skip to content</a>
<!-- Live regions: present from first paint, or they are never announced. -->
<div id="live-polite" class="sr-only" aria-live="polite"></div>
<div id="live-assertive" class="sr-only" aria-live="assertive"></div>
<!-- Admin glyphs (D62). One copy each, referenced with <use> so the navy
     rail and the white landing page share them and take their colour from
     currentColor. Two glyphs do not justify an icon font or a sprite fetch. -->
<svg width="0" height="0" aria-hidden="true" focusable="false" style="position:absolute">
  <defs>
    <g id="i-sleeves" fill="none" stroke="currentColor" stroke-width="1.6"
       stroke-linecap="round" stroke-linejoin="round">
      <path d="M10 2.2 17.5 6 10 9.8 2.5 6z"/><path d="M2.5 10 10 13.8 17.5 10"/>
      <path d="M2.5 14 10 17.8 17.5 14"/>
    </g>
    <g id="i-catalogue" fill="none" stroke="currentColor" stroke-width="1.6"
       stroke-linecap="round" stroke-linejoin="round">
      <rect x="2.5" y="3" width="15" height="14" rx="2"/>
      <path d="M2.5 7.6h15M8 7.6V17M2.5 12.3h15"/>
    </g>
  </defs>
</svg>

<aside class="rail" aria-label="Scenario">
  <div class="rail-brand">
    <!-- The brand is the way back to the start page (D256): the whole of it but
         the fold control, a house beside that control when the rail is folded,
         and a line of its own on a narrow screen. -->
    <a class="rail-home" id="railhome" href="proposalTool.html" title="Back to the start page"
       aria-label="Back to the start page"><svg viewBox="0 0 20 20" width="16" height="16"
       aria-hidden="true" focusable="false"><path d="M3 9.6 10 3.6l7 6M5.2 8v8.4h3.6v-4.8h2.4v4.8h3.6V8"
       fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"
       stroke-linejoin="round"/></svg><span class="rail-home-txt">Start page</span></a>
    <b>Portfolio Management Group</b>
    <span>Proposal Tool</span>
    <button type="button" class="rail-toggle" id="railtoggle" aria-expanded="true"
            aria-controls="rail-tiers" aria-label="Collapse the scenario panel"
            title="Collapse the scenario panel"><span aria-hidden="true">&#171;</span></button>
  </div>
  <!-- Narrow, on step 1, once the proposed portfolio exists: the rail as one
       line (H2). Not shown wide. -->
  <div class="rail-sum" id="railsum"></div>
  <div class="rail-tiers" id="rail-tiers">
    <div class="tier" id="tier-mandate"></div>
    <div class="tier" id="tier-basis"></div>
    <div class="tier" id="tier-base"></div>

    <div class="tier" id="tier-sleeves" hidden></div>
  </div>

  <!-- Administration (D62): outside the masthead, which fades on collapse, and
       sticky to the foot so a long rail cannot scroll it away. Collapsed, the
       caption goes and the two glyphs stack - which is what a 48px rail is for. -->
  <div class="rail-admin-bar" id="railadmin" hidden>
    <span class="rail-admin-cap">Admin</span>
    <a href="#repository" class="rail-admin-btn" id="repolink"
       aria-label="Sleeve repository" title="Sleeve repository">
      <svg viewBox="0 0 20 20" aria-hidden="true"><use href="#i-sleeves"/></svg></a>
    <a href="#catalogue" class="rail-admin-btn" id="catlink"
       aria-label="Product catalogue" title="Product catalogue">
      <svg viewBox="0 0 20 20" aria-hidden="true"><use href="#i-catalogue"/></svg></a>
  </div>
</aside>

<main class="shell" id="main">
  <!-- Degraded (D64, option F): the service is not answering but the last
       good render is cached, so the proposal stays on screen, read only.
       Announced politely rather than assertively - nothing has gone wrong
       with what is displayed, only with what can be done to it. -->
  <div class="degraded" id="degraded" role="status" hidden>
    <span class="st"><span class="dot" aria-hidden="true"></span>Read only</span>
    <span class="degraded-txt"><b>Saving and export are unavailable</b> — the scenario
      service is not responding. What you can see is the last version loaded and is safe to show.</span>
    <span class="degraded-sp"></span>
    <span class="degraded-retry" id="degraded-retry"></span>
    <button type="button" class="degraded-now" id="degraded-now">Try now</button>
  </div>

  <!-- Host convention: every page surfaces API errors here. -->
  <div id="alertArea"></div>

  <!-- Schema failure: the page cannot render without field options, so this
       replaces everything until Retry succeeds (spec 10.3). -->
  <!-- The service is not answering and there is nothing cached to show, so
       there is no proposal to fall back to (D64, option G). Warm by choice:
       the two facts a PWA needs - that their work is safe, and that the page
       is trying again by itself - are kept inside the friendlier frame
       rather than dropped, because an error page that cannot be acted on is
       just a picture. -->
  <section id="view-schema-error" hidden>
    <div class="down">
      <div class="down-art" aria-hidden="true">
        <svg viewBox="0 0 96 72" width="96" height="72" role="img">
          <ellipse cx="48" cy="64" rx="30" ry="4" fill="#E3E7EC"/>
          <path d="M26 26h36a6 6 0 0 1 6 6v20a6 6 0 0 1-6 6H26a6 6 0 0 1-6-6V32a6 6 0 0 1 6-6z"
                fill="#fff" stroke="#C7D0DB" stroke-width="2.5"/>
          <path d="M68 36h4a7 7 0 0 1 0 14h-4" fill="none" stroke="#C7D0DB" stroke-width="2.5"/>
          <path d="M32 20c0-4 3-6 5-4M42 17c0-5 4-7 6-4M52 20c0-4 3-6 5-4"
                fill="none" stroke="#B9CDF0" stroke-width="2.5" stroke-linecap="round"/>
          <circle cx="38" cy="42" r="2.6" fill="#5B6B7C"/><circle cx="54" cy="42" r="2.6" fill="#5B6B7C"/>
          <path d="M39 52c3-3 12-3 15 0" fill="none" stroke="#5B6B7C" stroke-width="2.5" stroke-linecap="round"/>
        </svg>
      </div>
      <h2>We can’t reach the Proposal Tool right now</h2>
      <p class="down-sub">Sorry — this one is on us, not on you. The service that
        builds portfolios isn’t answering, so nothing can be resolved, priced
        or exported until it’s back.</p>
      <p class="down-safe" id="down-safe" hidden></p>
      <p class="down-retry" id="down-retry">Trying again automatically…</p>
      <div class="down-actions">
        <button type="button" class="btn btn-primary" id="schema-retry">Try now</button>
      </div>
      <p class="down-detail"><button type="button" class="down-toggle" id="down-more">Technical detail</button>
        <span class="down-reason" id="schema-error-reason" hidden></span></p>
    </div>
  </section>

  <!-- Landing. The page is its own front door. The hero is not decoration: it is a
       real output of the tool - three allocations compared, drawn with the same
       category colours the allocation table uses. -->
  <section id="view-landing">
    <div class="lp-inner">
      <div class="lp-rule"></div>
      <div class="lp-copy">
        <p class="lp-eyebrow">An ISG <b>Cyrus</b> Application</p>
        <h1 class="lp-title"><span>Portfolio Management Group</span><span class="lp-accent">Proposal Tool</span></h1>
        <div class="lp-spec" aria-hidden="true">
          <span style="background:var(--cat-1)"></span>
          <span style="background:var(--cat-2)"></span>
          <span style="background:var(--cat-3)"></span>
          <span style="background:var(--cat-4)"></span>
          <span style="background:var(--cat-5)"></span>
          <span style="background:var(--cat-6)"></span>
          <span style="background:var(--cat-7)"></span>
        </div>
      </div>
      <div class="lp-grid">
        <div>
          <ul class="lp-points">
            <li>Compare Different Portfolio Allocation and Implementation Options</li>
            <li>Finesse Pricing Levels via a Range of Pre-Set Plans or Set Your Own Bespoke Pricing</li>
          </ul>
          <!-- Two doors, not one nested inside the other. Start Here begins a
               proposal; Open an Account acts on one already delivered, which is
               a different job with the opposite precondition - it needs a
               Proposal UID, so a proposal must already exist (D107). -->
          <div class="lp-doors">
            <button type="button" class="btn btn-primary lp-cta" id="startbtn">Start Here</button>
            <button type="button" class="btn lp-second" id="lpaccount">Open an Account</button>
          </div>
          <!-- The scenario this browser last left, while it is still kept (D256). -->
          <p class="lp-resume" id="lpresume" hidden></p>
        </div>
      </div>
    </div>
    <!-- The library, for an admin who came to maintain it rather than to
         write a proposal (D106). Written by renderEntryLinks and hidden
         outright for everyone else: an empty strip would be worse than no
         strip, which is the rule D62 set for the rail's own bar.
         It sits in the landing grid's own foot row, outside .lp-inner, so it
         reads as the page's footer rather than as one more line in the stack
         above it (D108). -->
    <div class="lp-admin" id="lpadmin" hidden></div>
  </section>

  <div class="steps" id="steps" role="tablist" aria-label="Scenario steps">
    <button type="button" class="step" id="tab-aa" data-step="aa" role="tab" aria-selected="true"
            aria-controls="view-aa">
      <span class="step-index" aria-hidden="true">1</span>
      <span class="step-label"><strong>Asset allocation</strong><small>Build &amp; compare</small></span>
    </button>
    <span class="step-connector" aria-hidden="true"></span>
    <button type="button" class="step" id="tab-impl" data-step="impl" role="tab" aria-selected="false"
            aria-controls="view-impl-wrap" tabindex="-1">
      <span class="step-index" aria-hidden="true">2</span>
      <span class="step-label"><strong>Implementation</strong><small>Sleeves &amp; export</small></span>
    </button>
  </div>

<div id="view-aa" role="tabpanel" aria-labelledby="tab-aa">
{chrome}

  <!-- Mandate set, no base chosen yet: the guide writes this card, names the
       next control, and draws the line to it (spec 10.2, D91). -->
  <div class="doc-empty guide" id="doc-empty" hidden></div>

  <section class="sec">
    <div class="sec-head stage-head">
      <div>
        <h2 class="stage-title">Strategic Asset Allocation <span class="stage-sub">Comparing risk and return</span></h2>
      </div>
      <span class="resolving" id="resolving" aria-hidden="true" hidden></span>
    </div>
    <div class="tblwrap accent-top" tabindex="0" aria-label="Allocation table, scrolls horizontally">
      <table class="tbl alloc" id="alloc"></table></div>
    <span class="tbl-more" id="alloc-more" aria-hidden="true"></span>
  </section>

  <section class="sec viz">
    <div class="viz-grid">
      <div class="viz-card">
        <h3>Allocation by category</h3>
        <p class="sub">Share of each portfolio, 0 to 100%.</p>
        <div class="viz-legend" id="viz-key"></div>
        <div id="viz-comp"></div>
      </div>
      <div class="viz-card">
        <h3>Return against volatility</h3>
        <p class="sub">Where each portfolio sits on the risk and return plane.</p>
        <div class="viz-legend" id="viz-key2"></div>
        <div id="viz-rr"></div>
      </div>
    </div>
  </section>

  <section class="sec">
    <div class="sec-head stage-head">
      <div>
        <h2 class="stage-title">Risk Dashboard</h2>
      </div>
    </div>
    <div class="tblwrap" tabindex="0" aria-label="Risk dashboard, scrolls horizontally">
      <table class="tbl risk" id="risk"></table></div>
    <span class="tbl-more" id="risk-more" aria-hidden="true"></span>
  </section>

  <!-- The way on (B4): what is being proposed, and the door to step 2, where
       the reader finishes rather than only where they began. -->
  <div class="aa-next" id="aa-next" hidden></div>
{postamble}
</div>

<!-- The column heads, docked while a table passes beneath them (B1). Drawn
     from the live heads; hidden from assistive tech, which has the real ones. -->
<div class="col-dock" id="coldock" aria-hidden="true" hidden></div>

<div id="view-impl-wrap" role="tabpanel" aria-labelledby="tab-impl" hidden>
  <section class="sec" id="view-impl"></section>
</div>

  <!-- describe(): data version, source, as-of - for support and
       reproducibility (spec 4, the adapter's describe method). -->
  <p class="doc-foot" id="doc-foot" hidden></p>
</main>
<!-- Page JS last so every node it touches already exists. No module system on the
     dashboard, so load order is load-bearing: this file defines App, then the picker and
     implementation layers attach to it. -->
<!-- Mandate dialog, rendered on demand. -->
<div id="mandateDialog" hidden></div>
<!-- Account opening request (D76), rendered on demand. -->
<div id="accountDialog" hidden></div>
<div id="feeDialog" hidden></div>
<div id="priceDialog" hidden></div>
<div id="customDialog" hidden></div>
<div id="chargesDialog" hidden></div>
<div id="cslDialog" hidden></div>
<div id="cpDialog" hidden></div>
<div id="greetDialog" hidden></div>
<div id="repoDialog" hidden></div>
<!-- The custodian, under a type that asks for one (D195), rendered on
     demand. -->
<div id="custodyDialog" hidden></div>
<!-- The notices (D199), last so a card stands over a builder that asked
     for it. -->
<div id="noticeDialog" hidden></div>
<!-- The question a product's construction condition asks (D264): over a builder too, as a notice is. -->
<div id="questionDialog" hidden></div>

<script src="static/js/{slug}.js"></script>
</body>
</html>
"""

HOST_PRELUDE = """\
'use strict';
// ---------------------------------------------------------------------------
// Host integration seam.
//
// The Flask frontend reverse-proxies /api/* to the FastAPI backend, rewriting
// /api/<x> to /api/v1/<x>. On the dashboard globals.js has already set API_BASE;
// this resolves it however globals.js chose to declare it, and falls back so the
// page still works opened standalone.
//
// THE BARE NAME AND THE WINDOW PROPERTY ARE NOT THE SAME THING (D87). This
// used to read `if (typeof API_BASE === 'undefined') window.API_BASE = ...`,
// which every call site then read back as `window.API_BASE`. That holds only
// while globals.js assigns `window.API_BASE = ...`. A globals.js that writes
// `const API_BASE = ...` instead creates a
// SCRIPT-SCOPED binding and no window property: the bare name exists, so the
// guard skipped, `window.API_BASE` stayed undefined, and every call built
// "undefined/scenario/..." relative to the page's own path - answered by the
// static file server with a 404, so the tool reported the service as down
// while the service was fine.
// ---------------------------------------------------------------------------
function resolveApiBase(fromWindow, fromScope, origin) {
    if (typeof fromWindow === 'string' && fromWindow) return fromWindow;
    if (typeof fromScope === 'string' && fromScope) return fromScope;
    return origin + '/api';
}
window.API_BASE = resolveApiBase(
    window.API_BASE,
    /* a script-scoped const/let from globals.js */
    (typeof API_BASE === 'string' ? API_BASE : null),
    window.location.origin);

/** Render an API error into the page's #alertArea. Host convention. */
function showAlert(kind, message) {
    var area = document.getElementById('alertArea');
    if (!area) return;
    var div = document.createElement('div');
    div.className = 'alert alert-' + kind;
    div.textContent = message;
    area.replaceChildren(div);
}

function clearAlert() {
    var area = document.getElementById('alertArea');
    if (area) area.replaceChildren();
}

/**
 * Single entry point for every backend call.
 *
 * Follows the dashboard's error contract: a non-2xx body carries `error`, and a 401
 * carries `loginUrl` which we follow so GSSSO can re-authenticate the browser.
 * Nothing in the prototype calls this yet - the data is generated client-side -
 * but this is the seam the adapter plugs into.
 */
async function apiFetch(path, opts) {
    // read off window rather than the bare global: identical in a browser,
    // and it does not depend on window === globalThis
    var resp;
    try {
        resp = await fetch(window.API_BASE + path,
                           Object.assign({credentials: 'same-origin'}, opts || {}));
    } catch (transport) {
        // the frontend itself is unreachable - no response at all (D64)
        if (window.App && App.noteService) App.noteService(false, 0);
        var dead = new Error('The Proposal Tool could not reach its service.');
        dead.status = 0;
        throw dead;
    }
    // One place learns whether the service is answering: the proxy turns an
    // unreachable backend into 502 and a slow one into 504 (D64).
    if (window.App && App.noteService) App.noteService(resp.status !== 502 && resp.status !== 504, resp.status);
    if (!resp.ok) {
        var msg = 'Request failed (' + resp.status + ')';
        var body = null;
        try {
            body = await resp.json();
            if (body && body.loginUrl) { window.location = body.loginUrl; return; }
            // Two error shapes reach here. This block's own failures put the
            // message in `error` and add `field` (spec 3.5). The dashboard wraps its
            // own in PmgAppException, which puts the HTTP status PHRASE in
            // `error` and the message in `detail` - so reading `error` alone
            // would show a caller 'Forbidden' instead of the reason. Prefer the
            // specific one; ignore FastAPI's list-shaped `detail`.
            var detail = (body && typeof body.detail === 'string') ? body.detail : null;
            if (detail || (body && body.error)) msg = detail || body.error;
        } catch (e) { /* non-JSON error body */ }
        var err = new Error(msg);
        err.status = resp.status;   // callers map 422 field errors and 404s
        err.body = body;
        throw err;
    }
    return resp.json();
}
"""

BOOT_JS = """
// Bootstrap. The script tag sits at the end of <body>, so the DOM is parsed by
// the time this runs; the readyState guard covers a deferred load anyway.
// App.boot() paints the landing at once, fetches the schema, and rehydrates
// from a ?scenario= id when one is present (spec 11.1, 11.8).
(function () {
    function boot() { App.boot(); }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
"""

SLUG = "proposalTool"              # folder, html, css and js all share this name


def build_assets(th):
    """Return (html, css, js) for the page, as three separate payloads.

    The host has no bundler and no module system, so the JS is one concatenated
    file whose internal order is load-bearing: the core defines App, then the
    picker and implementation layers attach to it.
    """
    picker = PICKERS.get(th.get("picker", "table"), {})
    css = "\n".join([
        vars_css(th["v"]), BASE_CSS, RAIL_CSS, SHARED_CSS, STATE_CSS,
        picker.get("css", ""),
        IMPL_CSS if th.get("implementation") else "",
        REPO_CSS if th.get("implementation") else "",
        th["extra"],
    ])
    js = "\n".join([
        HOST_PRELUDE, CORE_JS, OPT_JS,
        picker.get("js", ""),
        IMPL_JS if th.get("implementation") else "",
        REPO_JS if th.get("implementation") else "",
        BOOT_JS,
    ])
    html = PAGE_SHELL.format(
        title=th["name"], blurb=th["blurb"], slug=SLUG,
        chrome=th.get("chrome", ""), postamble=th.get("postamble", ""),
        pickerhtml=picker.get("html", ""),
        actions=picker.get("actions", ""),
    )
    return html, css, js


def _write_page(root, html, css, js):
    """Write one complete page folder (html, css, js, fonts) under *root*."""
    for sub in ("static/css", "static/js", "static/fonts"):
        os.makedirs(os.path.join(root, sub), exist_ok=True)

    with open(os.path.join(root, SLUG + ".html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    with open(os.path.join(root, "static", "css", SLUG + ".css"), "w", encoding="utf-8") as fh:
        fh.write(css)
    with open(os.path.join(root, "static", "js", SLUG + ".js"), "w", encoding="utf-8") as fh:
        fh.write(js)

    # fonts travel with the page: the CSS references them as ../fonts/*
    src = os.path.join(ROOT, "fonts")
    if os.path.isdir(src):
        for name in sorted(os.listdir(src)):
            if name.endswith(".woff2"):
                shutil.copyfile(os.path.join(src, name),
                                os.path.join(root, "static", "fonts", name))


def main():
    th = THEMES[0]
    html, css, js = build_assets(th)

    # the generator sits in generator/; the page folder is its sibling, so that
    # PORTING.md's "copy the folder" is literal
    root = os.path.join(os.path.dirname(ROOT), SLUG)
    _write_page(root, html, css, js)

    # the service mirror serves the same folder from its dashboard directory,
    # exactly where the host will; writing it too makes every build a rehearsal
    # of PORTING.md's "copy the folder" step
    mirror = os.path.join(os.path.dirname(ROOT), "service", "cyrus_pmg",
                          "dashboard", SLUG)
    if os.path.isdir(os.path.dirname(mirror)):
        _write_page(mirror, html, css, js)

    print("Wrote {}/ (+ service mirror) - html {:,}  css {:,}  js {:,} bytes".format(
        SLUG, len(html), len(css), len(js)))


if __name__ == "__main__":
    main()
