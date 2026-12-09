# Deck template

`ProposalDeck_Template.pptx` is a PLACEHOLDER for the house slide template,
for building and testing the deck here. Poros has the house template itself,
already formatted, and keeps it: this file is never ported. The Poros update
carries the service package, the page and the router block, and this folder is
outside all three.

The deck adds every slide from a template's layout, so the frame and the text
styles come from the template, not from code (D174). It reads whichever template
`SCENARIO_DECK_TEMPLATE` names: this one here, the house template on Poros.
Without the setting, the deck is drawn as it was before templates. The
Proposal UID is not printed on a template deck: it goes in the workbook only
(and the file's hidden properties, which the register reads). The plan is
`proposals/deck-reference-restyle.html` ("The template").

It is 4:3 and carries:

| Where | What |
|---|---|
| Slide master | the thin rule across the top; the text styles by level |
| Layout `Content` | the placeholders below, each in its place and dressed |
| Theme `Proposal Deck` | GS Sans for titles and text alike, and a colour for each role |
| Embedded fonts | GS Sans, regular and bold, whole |
| Slide 1 | every style as a named sample (`Style · ...`), and the placeholders filled in; its speaker notes read `tool: template only`, so no deck delivers it |
| Marker slides | one for each slide the tool builds, in the deck's order: `cover`, `comparing-allocations`, `risk-return`, `implemented-model`, `composition`, `fee-structure`, `assumptions` |
| Its own slides | The five the tool fills in (D244), worded as the house's: Defining the Mandate (every proposal; the risk profile, base currency, FX hedging and benchmark as fields) after the cover; Fees Summary (`tool: when fees`, every priced proposal, CASP or product pricing (D247); the weighted cost and the other charges as fields) before `fee-structure`; and after it the CASP set, each `tool: when casp` - Fee Summary (the navy box's figures as fields), Advisory Fee Schedule (the tier table's area, `tool: fee-ladder`) and Portfolio Fee Structure: Notes. Each has its own slide-number field |

`ProposalDeck_Slides.pptx` holds those five slides alone, on the same layout:
the file to open beside the house template on Poros and copy the slides
across from (select them in the thumbnail pane, copy, paste into the house
template with *Use Destination Theme*). A pasted slide keeps its fields, its
speaker notes and its area, so the deck fills it wherever it is put. Change
the wording, the look or the places of things freely afterwards: the tool
reads only the marks.

## What a deck asks for

The deck adds its slides from the layout `SCENARIO_DECK_LAYOUT` names, *Content*
unless told otherwise, and finds each placeholder on it by what it is:

| Role | How it is found | Here |
|---|---|---|
| Title | the title placeholder | idx 0, Title |
| Subtitle | a subtitle placeholder, or a text one named "subtitle", or one above the content box | idx 10, Subtitle |
| Content box | the largest text placeholder left | idx 11, Content |
| Footnotes | a text one named "footnote" or "source", or one below the content box | idx 12, Footnotes |
| Page number | the slide-number placeholder | idx 14, Page number |

A role the layout does not have is left out. What goes in a placeholder
carries no formatting of its own, so the template's faces, sizes and colours
are what a deck shows; tables and charts are fitted into the content box and
name the theme's body face. The deck leaves the template's theme and fonts as
they are.

The text levels in the content box are styles: 1 section heading, 2 body
text, 3 bullet, 4 note, 5 sub-bullet. The theme's colours are roles: accent1
the rules, accent2 the navy box, accent3 headings and names, accent6 the
proposed column's tint (accent4 and accent5 are not used). A figure prints as
the text around it does: white in the navy box, the body colour elsewhere.

The samples on the style slide are named `Style · Section rule`,
`Style · Navy box`, `Style · Divider` and `Style · Table`.

## Checking a template

The check reads a template without changing it and lists what the deck would
use: the layout, the placeholder each role maps to, the canvas, the content
box, the theme's faces and colours, every slide's marks, the slides with no
marker yet, and anything the deck would refuse.

```bash
cd proposal-tool/service
PYTHONPATH=. python3 -m cyrus_pmg.pmgService.scenario.houseTemplate ../deckTemplate/ProposalDeck_Template.pptx
```

Without a path it checks the template `SCENARIO_DECK_TEMPLATE` names; a second
argument names the layout. On Poros, run it against the house template before
the setting is set.

## Changing it

Open it in PowerPoint and change what you like: move or restyle the
placeholders in Slide Master view, change the theme's colours or fonts, restyle
a sample, add slides of your own. Keep the layout's name and the marks, and
every deck follows.

Once the file has been edited by hand, the file is the source. The builder
starts it over from scratch:

```bash
cd proposal-tool/service
PYTHONPATH=. python3 ../deckTemplate/build_deck_template.py
```

## Marks: where the tool's slides go

A template may hold slides of its own, which a deck leaves exactly as they are.
Marks tell the tool where its slides and figures go among them (the plan, "Your
template's own slides, and where the tool's go").

A mark goes on a slide, or on a shape or some text on a slide, never on the
deck: the deck is the template file itself, named once by
`SCENARIO_DECK_TEMPLATE`. A mark is plain text typed in PowerPoint, starting
`tool:` or wrapped in `{{ }}`. There are four kinds.

### A marker slide: the tool's whole slide goes here

1. Insert a slide where the tool's slide belongs, as slide 10, say. Any layout
   will do, and it can stay blank.
2. Open its speaker notes: View › Normal, then the Notes pane under the slide
   (View › Notes, or Notes on the status bar).
3. Type one line: `tool: comparing-allocations`.

The tool replaces that slide with its own, made from the `Content` layout. A
table that runs long adds its next slide straight after. To move it, drag its
thumbnail: the numbers follow from where it sits. The tool's cover is made only
at a `tool: cover` marker: a template without one is taken to have its own.

### A field: a figure inside your own slide

1. On your own slide, select the sample figure: the *0.00%* on Fee Summary,
   say.
2. Type `{{advisoryFee}}` in its place.
3. Format the field the way the figure should look: colour, size, bold.

The slide stays yours. The tool writes the figure over `{{advisoryFee}}` in the
field's formatting, so it looks as you typed it: white in a navy box, the body
colour elsewhere. Format the whole field alike, from the first brace to the
last: if it is mixed, the figure takes the formatting of its first character.

### An area: the tool's table on your own slide

1. On your own slide (Advisory Fee Schedule, say), draw a rectangle where the
   table goes, at the size it should be.
2. Open the Selection Pane: Home › Arrange › Selection Pane on a Mac, Home ›
   Select › Selection Pane on Windows (Alt+F10).
3. Double-click the rectangle's name and type `tool: fee-ladder`.

The tool takes the rectangle out and draws the table in its place and size; the
rest of the slide stays as you made it. The rectangle never reaches a client,
so a dashed outline is fine.

### A condition: a slide only some proposals get

Add a line to the speaker notes of your own slide:

| Line | The slide is kept |
|---|---|
| `tool: when fees` | for a priced proposal, CASP or product by product: Fees Summary |
| `tool: when casp` | when the proposal is priced by CASP: Fee Summary, Advisory Fee Schedule and the notes |
| `tool: when product pricing` | when the proposal is priced product by product, not by CASP |
| `tool: when strategic` | when the proposal keeps the strategic allocation (not a custom portfolio, nor custom sleeves that move a weight) |
| `tool: when private markets` | when the proposed portfolio has weight in Private Equity & Other Private Assets. Where the allocation leaves them out (ex-Alts) or their weight is 0 - a custom sleeve or a custom portfolio's included - the slide is taken out. Mark each slide of a set: every slide carrying the line goes or stays together |
| `tool: when base currency USD` | when the proposal's base currency is USD (or GBP, EUR, and so on: any base currency the tool offers). A line may name several - `tool: when base currency USD, GBP` - and the slide is kept for any of them. One slide per currency, each marked with its own, leaves the proposal the one in its base currency (D294) |
| `tool: unless type ESG` | for every proposal except those under the implementation type ESG (any type, by the name it goes by in Implementation Types, in any case; a name it had before a rename is read as the new). A line may name several - `tool: unless type ESG, Standard` - and the slide is left out under any of them (D311) |
| `tool: when type ESG` | only for a proposal under the implementation type ESG; several may be named, as above (D311) |
| `tool: template only` | never: for notes to yourself, as on this placeholder's style slide |

A slide may carry several `tool:` lines, one to a line, and fields or an area
besides. Notes that do not start with `tool:` are the slide's own.

### The names the tool answers to

| Mark | Kind | The tool's slide or figure |
|---|---|---|
| `cover` | marker | The cover: Investment Proposal, the basis, the mandate, the PWA and the date |
| `comparing-allocations` | marker or area | Strategic Asset Allocation · Comparing Allocations, or just its table, whatever the number of portfolios (D251). As an area, allow about 4.9 inches of height: about 30 rows set at 8pt, and an area's table cannot continue onto a second slide |
| `risk-return` | marker or area | Risk and Return Analysis, or just its table, on a slide of its own whatever the number of portfolios (D251) |
| `implemented-model` | marker or area | Implemented Model, or just its table on your own slide. As an area, a table longer than the rectangle runs on over copies of your slide - its wording, footnotes, fields and pictures each time - the table carried on in the same place, its header repeated (D252). That slide then holds no other area, nor a chart of its own |
| `composition` | marker or area | Composition of the Implemented Model, or just its five doughnuts and their legends, laid out in your rectangle (D252) |
| `fee-structure` | marker or area | Portfolio Fee Structure, or just its table on your own slide, running on over copies of the slide as the implementation's does (D253). Its *Weighted Average Cost¹* heading needs your slide's footnote ¹. Unpriced, a private-markets proposal shows its weights alone; `tool: when fees` in the slide's notes keeps the slide for priced proposals only |
| `fee-ladder` | area | The fee by asset tier, as on Advisory Fee Schedule (CASP pricing only) |
| `assumptions` | marker or area | Long-Term Capital Market Assumptions, or just its table: as an area, on your own slide, its title, wording and disclaimers stay yours |
| `{{weightedCost}}` | field | The proposal's weighted cost (long-term, with private markets) |
| `{{advisoryFee}}` `{{productCost}}` `{{totalCost}}` | fields | The weighted advisory fee, the products' weighted cost, and the two together |
| `{{initialCost}}` | field | The initial weighted cost, for private markets |
| `{{mandateSize}}` `{{date}}` `{{primaryPwa}}` | fields | The mandate, the export's date (*30 November 2026*), the PWA, as the register has them |
| `{{monthYear}}` | field | The month and year of the export, as a cover dates it: *November 2026* |
| `{{minimumFee}}` `{{custodyFee}}` `{{equityTradeBps}}` | fields | The minimum advisory fee, the annual custody fee, the equity and ETF transaction charge |
| `{{fxHighEdge}}` `{{fxLowEdge}}` `{{fxHighBps}}` `{{fxMidBps}}` `{{fxLowBps}}` | fields | The foreign exchange bands: the two trade-size edges and the rate in each band |
| `{{baseCurrency}}` `{{riskProfile}}` `{{benchmark}}` | fields | Defining the Mandate: the base currency; the risk profile in words (*Moderate-Aggressive Full*, *Moderate ex-Alts*; a custom portfolio's profile and *Bespoke Allocation*); the portfolio's benchmark from the MAP Benchmarks table (a custom portfolio's own) |
| `{{benchmarkBonds}}` `{{benchmarkEquity}}` | fields | The benchmark's split between bonds and equity, as *60%* and *40%*, from the Bonds % and Equity % columns of the MAP Benchmarks table (a custom portfolio's chosen benchmark's) |
| `benchmark-mix` | area or chart | An empty shape - a rectangle - named `tool: benchmark-mix` in the Selection Pane: the tool draws the benchmark's doughnut in its place and size, Bonds in the brand's navy and Equity in its blue, each share in the legend beneath (*Bonds 60%*). Or a two-slice chart of your own - a doughnut, say - so named: each proposal fills its two slices with the benchmark's bonds and equity shares and leaves its colours, hole, legend and labels as you made them. A slice named *Bonds* (or *Fixed income*) takes the bonds' share and one named *Equity* the equity's; otherwise the first slice is bonds. A benchmark with no split in the table stops the export and says so, as `{{benchmark}}` does |
| `{{fxFixedIncome}}` `{{fxEquities}}` `{{fxHedgeFunds}}` `{{fxPrivateAssets}}` | fields | The share of each asset group's currency exposure hedged under the proposal's hedging policy, from the repository's Proposals › FX Hedging table. Put each on a line of its own, or in a row of a table of your own: the line - or the whole table row, its label with it - of a group the proposal holds nothing of is taken out, so an ex-Alts proposal shows fixed income and equities alone |

The commissions are entered per proposal by the PWA, on the scenario (the
plan, decision 4). The FX trade sizes are fixed at $5M and $1M, and the custody
fee is $5,000 unless the PWA changes it ($0 for GSBZ Custody). Where the
minimum advisory fee comes from is still open.

### What the tool does with them

- A slide without a mark comes out as it went in: wording, pictures, charts,
  notes and transitions.
- A marker whose slide does not apply is taken out: the fee slides of a
  proposal without fees, the risk slide of a custom portfolio. So is a slide
  whose area has nothing to draw, and a marker whose own condition fails
  takes the tool's slides out with it.
- A tool slide with no marker goes at the end, and the check names it, so
  nothing is lost while the marks are being placed.
- A name the tool does not know, or a figure it cannot work out, stops the
  export with the slide and the field named. A delivered deck never shows
  `{{…}}`.
- The tool takes its own `tool:` lines out of the notes of every delivered
  deck; the slide's other notes stay.
- Page numbers follow when they are PowerPoint's own (Insert › Slide Number). A
  contents slide whose numbers are typed as text is left alone.

The read-only check lists every mark it finds and on which slide, any name it
does not know, and any tool slide with no marker yet. Run it on Poros once the
house template is marked.

A proposal with no benchmark in the MAP Benchmarks table cannot fill
`{{benchmark}}`, so its export stops and says so, as for any other figure it
cannot work out.

macOS Quick Look cannot preview a file whose notes were written by python-pptx;
PowerPoint opens it as usual.
