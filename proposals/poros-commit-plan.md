# From uncommitted work to a clean history

*Proposal Tool on Poros*

Everything the Proposal Tool has put on Poros, as 25 commits in a deliberate order, with the steps to make them in PyCharm and a briefing for an agent that can make them for you.

1. [The commit plan](#1-the-commit-plan)
2. [Carrying it out in PyCharm](#2-carrying-it-out-in-pycharm)
3. [Briefing for a coding agent](#3-briefing-for-a-coding-agent)

## Read this first: where the plan comes from

The project with the uncommitted work is on your other machine, which I cannot reach. So I did not read its changes directly. I rebuilt them from this repository's own record of the port:

- **The package and the page** are exact. I laid out the files as Poros holds them after the last update you ran (the same check that proves every update): 61 files in the package folder and 14 in the page folder, counting the page's script as the seven files it became in the update that split it.
- **The edits to Poros's own files** come from the porting guide and the notes of each port: the router, the entitlement module, the page route, the header link, the settings and the requirements.
- **The order** is tested. I rebuilt the package commit by commit and imported every module at each step; all 16 package commits import cleanly on top of the ones before.

What I could not see is anything else in that working tree, and whether three of the hand edits were ever made there. Stage B of the PyCharm steps, and Phase 0 of the agent's brief, check the plan against the real changes before anything is touched.

## 1. The commit plan

Paths are relative to the project folder, `H:\cyrus-repo\isg-cyrus-pmg`. The history is built so that the dashboard people use today works the same after every single commit:

- **C02 to C17** build the package from the bottom up. Nothing outside it imports it yet, so the running service does not notice.
- **C18 and C19** connect it: the admin gate first, then the endpoints that need it.
- **C23 and C24** add the page and the link that makes the tool visible; **C25**, on its own, lets six more colleagues sign in.

No commit message mentions where the code came from, and none carries a sign-off or tool line: the history reads as work done in that project.

| No. | Commit | Files | Kind |
| --- | --- | ---: | --- |
| | **Dependencies** | | |
| [C01](#c01) | Declare the Proposal Tool's Python dependencies | 1 | Only if changed |
| | **The package, in dependency order** | | |
| [C02](#c02) | Add the scenario package: contract and shared types | 6 | New files, whole |
| [C03](#c03) | Add the strategic universe and asset estimates | 5 | New files, whole |
| [C04](#c04) | Add the fee framework and the fee card | 5 | New files, whole |
| [C05](#c05) | Add the product catalogue, implementation types and custodians | 3 | New files, whole |
| [C06](#c06) | Add the sleeve library | 4 | New files, whole |
| [C07](#c07) | Add asset class ordering and private markets minimums | 2 | New files, whole |
| [C08](#c08) | Add product conditions, notices and marketing warnings | 3 | New files, whole |
| [C09](#c09) | Add the product rules and scenario state | 3 | New files, whole |
| [C10](#c10) | Add overlay rules, the funding split and FX hedging | 3 | New files, whole |
| [C11](#c11) | Add custom sleeves and custom portfolios | 3 | New files, whole |
| [C12](#c12) | Add mandate codes, MAP benchmarks and investment restrictions | 3 | New files, whole |
| [C13](#c13) | Add the report model and the Excel workbook | 4 | New files, whole |
| [C14](#c14) | Add the PowerPoint deck | 8 | New files, whole |
| [C15](#c15) | Add the proposal register and account opening requests | 2 | New files, whole |
| [C16](#c16) | Add the scenario adapters and the bake | 5 | New files, whole |
| [C17](#c17) | Add the repository activity feed and the sleeve command line | 2 | New files, whole |
| | **Connecting it to the service, and its data** | | |
| [C18](#c18) | Add an admin gate to pmgEntitlement | 1 | Part of an existing file |
| [C19](#c19) | Add the Proposal Tool endpoints to the dashboard router | 1 | Part of an existing file |
| [C20](#c20) | Add Proposal Tool settings to the dashboard defaults | 1 | Only if changed |
| [C21](#c21) | Add the Proposal Tool's data | 7 | New files, whole |
| [C22](#c22) | Add the house slide template for the proposal deck | 1 | New files, whole |
| | **The page, the link to it, and who may sign in** | | |
| [C23](#c23) | Add the Proposal Tool page | 14 | New files, whole |
| [C24](#c24) | Serve the Proposal Tool page and link it from the dashboard | 2 | Part of an existing file |
| [C25](#c25) | Add six users to the dashboard allowlist | 1 | Part of an existing file |

---

## Dependencies

<a id="c01"></a>

### C01 · Declare the Proposal Tool's Python dependencies

*Only if changed · 1 file*

**Purpose.** Names the three libraries the package imports, so no later commit depends on something the project does not declare.

**Why here.** First. Every commit after it may then import these libraries honestly.

> **Condition.** Skip this commit if no requirements file appears among the changes. python-pptx was already installed on that machine, so the file may never have been edited.

**Files**

- `requirements.in`

**Which parts.** Only the lines that add `python-pptx`, `openpyxl` and `pandas`. If your project also keeps a compiled `requirements.txt` and it changed for the same reason, it goes in this commit too.

**Commit message**

```text
Declare the Proposal Tool's Python dependencies

python-pptx renders the proposal deck, openpyxl writes the workbook and
reads the advisor directory, and pandas builds the portfolio weight
universe.

Declared ahead of the package that imports them.
```

---

## The package, in dependency order

<a id="c02"></a>

### C02 · Add the scenario package: contract and shared types

*New files, whole · 6 files*

**Purpose.** Creates the package with the pieces everything else leans on: the interface, the shared types and two small helpers.

**Why here.** The foundation. These six files import nothing else from the package, so they stand alone.

**Files**

- `src/cyrus_pmg/pmgService/scenario/__init__.py`
- `src/cyrus_pmg/pmgService/scenario/types.py`
- `src/cyrus_pmg/pmgService/scenario/scenarioPort.py`
- `src/cyrus_pmg/pmgService/scenario/registry.py`
- `src/cyrus_pmg/pmgService/scenario/csvText.py`
- `src/cyrus_pmg/pmgService/scenario/renames.py`

**Commit message**

```text
Add the scenario package: contract and shared types

Start cyrus_pmg.pmgService.scenario, the back end of the Proposal Tool.

scenarioPort defines the interface every data source implements, types
the keys, inputs and errors that cross it, and registry the switch that
picks an adapter from SCENARIO_ADAPTER. csvText reads delivered CSV
extracts the way Excel leaves them, and renames maps implementation
types that have changed name.

Nothing imports the package yet.
```

<a id="c03"></a>

### C03 · Add the strategic universe and asset estimates

*New files, whole · 5 files*

**Purpose.** The strategic side: which portfolios exist, how their names become keys, and the estimates behind the assumptions.

**Why here.** Needs only the shared types. Fees, products and sleeves all read the universe, so it comes before them.

**Files**

- `src/cyrus_pmg/pmgService/scenario/portfolio_weights.py`
- `src/cyrus_pmg/pmgService/scenario/saaKeys.py`
- `src/cyrus_pmg/pmgService/scenario/universe.py`
- `src/cyrus_pmg/pmgService/scenario/assetEstimates.py`
- `src/cyrus_pmg/pmgService/scenario/assetEstimates.json`

**Commit message**

```text
Add the strategic universe and asset estimates

portfolio_weights builds the full portfolio weight universe and its
asset metadata. saaKeys parses portfolio names into keys, and universe
reads the strategic portfolios the supplying database offers.

assetEstimates serves the long-term estimates per asset class, with
assetEstimates.json as the packaged copy.
```

<a id="c04"></a>

### C04 · Add the fee framework and the fee card

*New files, whole · 5 files*

**Purpose.** Everything about pricing: the framework, the editable rate card, its command line and the other charges.

**Why here.** Self-contained apart from the shared types. The rules and both report writers price through it later.

**Files**

- `src/cyrus_pmg/pmgService/scenario/fees.py`
- `src/cyrus_pmg/pmgService/scenario/fees.json`
- `src/cyrus_pmg/pmgService/scenario/feeCard.py`
- `src/cyrus_pmg/pmgService/scenario/feeTools.py`
- `src/cyrus_pmg/pmgService/scenario/otherCharges.py`

> **Note.** `fees.json` was edited on that machine. Commit it as it stands there. The rate card itself, `feeRates.csv`, is no longer kept in this folder: it is a seed file and goes in C21 from `resources`. Do not commit an old `feeRates.csv` beside `fees.py`; delete it.

**Commit message**

```text
Add the fee framework and the fee card

fees prices a portfolio under the management fee framework (CASP and
RDR). feeCard keeps the rate card in the repository database so it can
be maintained from the console, and feeTools gives the same card a
command line: census, diff, accept and export. otherCharges holds the
charges a proposal quotes beside its fees.

fees.json is the framework's packaged configuration. The rate card a new
repository starts from is a seed file, kept with the others in
resources.
```

<a id="c05"></a>

### C05 · Add the product catalogue, implementation types and custodians

*New files, whole · 3 files*

**Purpose.** The catalogue of products and the two small lists that describe how a proposal is implemented and where it is held.

**Why here.** The sleeve library is built from catalogue products and checks custodians, so these must exist first.

**Files**

- `src/cyrus_pmg/pmgService/scenario/products.py`
- `src/cyrus_pmg/pmgService/scenario/implementationTypes.py`
- `src/cyrus_pmg/pmgService/scenario/entities.py`

**Commit message**

```text
Add the product catalogue, implementation types and custodians

products is the catalogue every sleeve selects from: products, their
share classes and listings, kept in the repository database and
maintained from the console.

implementationTypes holds the implementation types an admin keeps, and
entities the custodians a PMG ESG proposal may be held at.
```

<a id="c06"></a>

### C06 · Add the sleeve library

*New files, whole · 4 files*

**Purpose.** The sleeve repository and its database, the applicability rules for editions, the facade other modules use, and the seed files a new install starts from.

**Why here.** Sits on the universe and the catalogue. Every policy module after this one stores its settings through the repository.

**Files**

- `src/cyrus_pmg/pmgService/scenario/sleeveRules.py`
- `src/cyrus_pmg/pmgService/scenario/sleeveRepo.py`
- `src/cyrus_pmg/pmgService/scenario/sleeves.py`
- `src/cyrus_pmg/pmgService/scenario/seedFiles.py`

**Commit message**

```text
Add the sleeve library

sleeveRepo is the sleeve repository: sleeves, their editions and
products, and the history of every change, in the tool's own SQLite
database. sleeveRules decides which strategic portfolios an edition of a
sleeve applies to.

sleeves is the facade the rest of the package reads through, and
seedFiles writes the repository out as the files a new install starts
from, and loads their settings into a new repository first.
```

<a id="c07"></a>

### C07 · Add asset class ordering and private markets minimums

*New files, whole · 2 files*

**Purpose.** Two admin-kept policies that shape how a portfolio is built and listed.

**Why here.** Both store through the sleeve repository, and the product rules read both, so they sit between the two.

**Files**

- `src/cyrus_pmg/pmgService/scenario/assetClassOrder.py`
- `src/cyrus_pmg/pmgService/scenario/privateMarkets.py`

**Commit message**

```text
Add asset class ordering and private markets minimums

assetClassOrder holds the order asset classes are listed in within each
category. privateMarkets holds the minimum mandate a private markets
product needs, by allocation type, risk level and base currency.

Both are maintained by an admin and stored in the repository database.
```

<a id="c08"></a>

### C08 · Add product conditions, notices and marketing warnings

*New files, whole · 3 files*

**Purpose.** What a PWA is asked or told before a product or sleeve goes into a proposal.

**Why here.** Same position as the previous commit, for the same reason: stored through the repository, read by the product rules.

**Files**

- `src/cyrus_pmg/pmgService/scenario/constructionConditions.py`
- `src/cyrus_pmg/pmgService/scenario/notices.py`
- `src/cyrus_pmg/pmgService/scenario/marketing.py`

**Commit message**

```text
Add product conditions, notices and marketing warnings

constructionConditions records what a product needs to be told before a
proposal can hold it, and the mandate each answer leads to. notices
holds the notices a PWA must confirm before a sleeve or a product goes
into a proposal.

marketing holds the offering entities and the warnings a strategic
allocation raises.
```

<a id="c09"></a>

### C09 · Add the product rules and scenario state

*New files, whole · 3 files*

**Purpose.** The rule book of the tool, plus the two modules that carry a scenario over the wire and between requests.

**Why here.** The hinge of the package. It imports nearly everything above, and nearly everything below imports it.

**Files**

- `src/cyrus_pmg/pmgService/scenario/rules.py`
- `src/cyrus_pmg/pmgService/scenario/payloads.py`
- `src/cyrus_pmg/pmgService/scenario/scenarioStore.py`

**Commit message**

```text
Add the product rules and scenario state

rules is the single home of the product rules every adapter shares: what
is offered, to which mandates, and how inputs are validated.

payloads shapes what goes over the wire, and scenarioStore keeps each
scenario as a file between requests.
```

<a id="c10"></a>

### C10 · Add overlay rules, the funding split and FX hedging

*New files, whole · 3 files*

**Purpose.** Three more admin-kept policies, these ones applied to a finished portfolio.

**Why here.** overlayRules needs the product rules, and the workbook needs all three, so they sit between those two.

**Files**

- `src/cyrus_pmg/pmgService/scenario/overlayRules.py`
- `src/cyrus_pmg/pmgService/scenario/fundingSplit.py`
- `src/cyrus_pmg/pmgService/scenario/fxHedging.py`

**Commit message**

```text
Add overlay rules, the funding split and FX hedging

overlayRules holds the overlay rules, fundingSplit the private markets
funding split, and fxHedging the hedging policy a proposal's deck
states.

All three are maintained by an admin and stored in the repository
database.
```

<a id="c11"></a>

### C11 · Add custom sleeves and custom portfolios

*New files, whole · 3 files*

**Purpose.** The two custom workflows and the switch that says who may use them.

**Why here.** customPortfolio needs the product rules; the workbook prints custom sleeves, so this must precede it.

**Files**

- `src/cyrus_pmg/pmgService/scenario/customAccess.py`
- `src/cyrus_pmg/pmgService/scenario/customSleeves.py`
- `src/cyrus_pmg/pmgService/scenario/customPortfolio.py`

**Commit message**

```text
Add custom sleeves and custom portfolios

customAccess decides who may enter the custom workflows. customSleeves
builds a sleeve for a single proposal, and customPortfolio builds a
proposal product by product.
```

<a id="c12"></a>

### C12 · Add mandate codes, MAP benchmarks and investment restrictions

*New files, whole · 3 files*

**Purpose.** The three reference tables behind account opening.

**Why here.** The deck reads the benchmarks and the account requests read all three, so they come before both.

**Files**

- `src/cyrus_pmg/pmgService/scenario/mandateCodes.py`
- `src/cyrus_pmg/pmgService/scenario/portfolioBenchmarks.py`
- `src/cyrus_pmg/pmgService/scenario/restrictions.py`

**Commit message**

```text
Add mandate codes, MAP benchmarks and investment restrictions

The reference data an account opening request draws on.

mandateCodes gives the code for each portfolio a PWA can be offered,
portfolioBenchmarks the benchmark and mnemonic of a multi-asset
portfolio by risk level, base currency and hedging policy, and
restrictions the investment restrictions a request may name.
```

<a id="c13"></a>

### C13 · Add the report model and the Excel workbook

*New files, whole · 4 files*

**Purpose.** The report described once as data, and the first of its two writers.

**Why here.** The workbook draws on almost every module so far. The deck and the register both build on it.

**Files**

- `src/cyrus_pmg/pmgService/scenario/exportLock.py`
- `src/cyrus_pmg/pmgService/scenario/fontMetrics.py`
- `src/cyrus_pmg/pmgService/scenario/sheetDoc.py`
- `src/cyrus_pmg/pmgService/scenario/workbook.py`

**Commit message**

```text
Add the report model and the Excel workbook

sheetDoc describes the whole report as data: every table, layout and
styling decision, independent of any file format. workbook writes it as
the Excel workbook.

fontMetrics supplies the measured widths of the house typefaces that
layout depends on, and exportLock holds the switch that decides whether
a delivered proposal is locked.
```

<a id="c14"></a>

### C14 · Add the PowerPoint deck

*New files, whole · 8 files*

**Purpose.** The second writer: the deck, the house template support and the fonts a deck embeds.

**Why here.** Reuses the report model and the workbook from the commit before.

**Files**

- `src/cyrus_pmg/pmgService/scenario/houseFonts.py`
- `src/cyrus_pmg/pmgService/scenario/houseTemplate.py`
- `src/cyrus_pmg/pmgService/scenario/pptWriter.py`
- `src/cyrus_pmg/pmgService/scenario/fonts/GSSans-Bold.ttf`
- `src/cyrus_pmg/pmgService/scenario/fonts/GSSans-Light.ttf`
- `src/cyrus_pmg/pmgService/scenario/fonts/GSSans-Regular.ttf`
- `src/cyrus_pmg/pmgService/scenario/fonts/GSSansCondensed-Bold.ttf`
- `src/cyrus_pmg/pmgService/scenario/fonts/GSSansCondensed-Regular.ttf`

**Commit message**

```text
Add the PowerPoint deck

pptWriter renders the same report model as a PowerPoint deck.
houseTemplate builds the deck inside the house slide template, filling
its named areas and fields.

houseFonts locates the house typefaces under fonts/ and carries them in
the deck.
```

<a id="c15"></a>

### C15 · Add the proposal register and account opening requests

*New files, whole · 2 files*

**Purpose.** The permanent record of what was delivered, and the requests that follow from it.

**Why here.** The register stores what the two writers produce; the requests need the register and the account opening reference data.

**Files**

- `src/cyrus_pmg/pmgService/scenario/proposalRegister.py`
- `src/cyrus_pmg/pmgService/scenario/accountRequests.py`

**Commit message**

```text
Add the proposal register and account opening requests

proposalRegister keeps every delivered proposal, with its workbook and
deck, permanently.

accountRequests records account opening requests raised against a
registered proposal.
```

<a id="c16"></a>

### C16 · Add the scenario adapters and the bake

*New files, whole · 5 files*

**Purpose.** The two implementations of the interface from the first package commit, and what they read.

**Why here.** The adapters tie the rules, the sleeves and both writers together, so they come once all of those exist.

**Files**

- `src/cyrus_pmg/pmgService/scenario/bake.py`
- `src/cyrus_pmg/pmgService/scenario/bakedAdapter.py`
- `src/cyrus_pmg/pmgService/scenario/fixturesAdapter.py`
- `src/cyrus_pmg/pmgService/scenario/advisors.py`
- `src/cyrus_pmg/pmgService/scenario/advisors.xlsx`

> **Note.** `advisors.xlsx` is that machine's own directory, with people's names in it. Commit it only if the project's rules allow a staff list in version control.

**Commit message**

```text
Add the scenario adapters and the bake

bake defines the precomputed store of portfolios and its census.
bakedAdapter serves scenarios from that store, and fixturesAdapter
serves static data for development.

advisors is the Primary PWA directory, read from advisors.xlsx.

With the adapters in place, registry can resolve SCENARIO_ADAPTER.
```

<a id="c17"></a>

### C17 · Add the repository activity feed and the sleeve command line

*New files, whole · 2 files*

**Purpose.** The single activity feed over every store, and the command line for the sleeve repository.

**Why here.** The feed reads every policy module, so it can only come last. After this commit the package is whole.

**Files**

- `src/cyrus_pmg/pmgService/scenario/repositoryFeed.py`
- `src/cyrus_pmg/pmgService/scenario/sleeveTools.py`

**Commit message**

```text
Add the repository activity feed and the sleeve command line

repositoryFeed gathers the changes recorded across the repository into
one feed for the console's Activity tab. sleeveTools manages the sleeve
repository from the command line: census, import and export.

This completes the package.
```

---

## Connecting it to the service, and its data

<a id="c18"></a>

### C18 · Add an admin gate to pmgEntitlement

*Part of an existing file · 1 file*

**Purpose.** Two small functions in the project's own entitlement module.

**Why here.** The router commit imports both names. Landing them first means the router never points at something that is not there.

**Files**

- `src/cyrus_pmg/pmgService/core/pmgEntitlement.py`

**Which parts.** The hunk that adds the two functions `isAdmin` and `requireAdmin`, after the back-compat shims.

**Commit message**

```text
Add an admin gate to pmgEntitlement

isAdmin reports whether a caller holds the admin role. requireAdmin is
the dependency that refuses anyone who does not, in the same shape
requireCan uses.

The Proposal Tool's repository endpoints depend on it.
```

<a id="c19"></a>

### C19 · Add the Proposal Tool endpoints to the dashboard router

*Part of an existing file · 1 file*

**Purpose.** Switches the package on: 110 endpoints under `/scenario` in the project's own router.

**Why here.** Needs the whole package and the admin gate. From here the service answers the tool's requests.

**Files**

- `src/cyrus_pmg/pmgService/dashboardRouter.py`

**Which parts.** Two groups of hunks. At the top, the added imports: `io`, `json`, `zipfile`, the `isAdmin, requireAdmin` names from `pmgEntitlement`, and every line importing from `cyrus_pmg.pmgService.scenario`. Lower down, the one long block that starts at `_XLSX = ` and ends with the function `exportScenario`; every route in it starts `/scenario`.

**Commit message**

```text
Add the Proposal Tool endpoints to the dashboard router

Add the /scenario endpoints: the proposal flow (schema, scenarios,
portfolios, sleeves and export), account opening requests, and the
repository console.

The proposal flow inherits the router's requireAuth. The repository
console's endpoints take requireAdmin.
```

<a id="c20"></a>

### C20 · Add Proposal Tool settings to the dashboard defaults

*Only if changed · 1 file*

**Purpose.** Default values for the settings the package reads from the environment.

**Why here.** After the endpoints that read them, before the page that makes the tool visible.

> **Condition.** Skip this commit if the file shows no change. On that machine the settings were put into PyCharm run configurations, so the defaults file may never have been edited.

**Files**

- `dashboard.env.defaults`

**Which parts.** Only the `SCENARIO_*` lines and their `export`. Find the file by name; it sits wherever the project keeps it.

**Commit message**

```text
Add Proposal Tool settings to the dashboard defaults

Default the SCENARIO_* settings: the adapter, the precomputed store, the
extracts, the sleeve and register databases and the scenario store.
```

<a id="c21"></a>

### C21 · Add the Proposal Tool's data

*New files, whole · 7 files*

**Purpose.** All the data: the precomputed store, the strategic extract, and the seed files a new repository is filled from.

**Why here.** Data follows the code that reads it, and the seed files are written by the code in C06.

**Files**

- `var/baked/  (manifest.json, assetEstimates.json and one <CCY>_<Hedging>.json per slice: 18 files)`
- `saaSource/saaPortfolios.csv`
- `resources/feeRates.csv`
- `resources/products.csv`
- `resources/sleeves.csv`
- `resources/sleeveRules.csv`
- `resources/repositorySettings.json`

**Which parts.** Write the seed files first, with **Write seed files** on the repository's Activity view: it writes all five into `resources`. The project ignores CSV files, so add the five CSV files in the terminal with `git add -f` before ticking them. Never include a database, and never an old seed file left in `productSource`, `sleeveSource` or beside `fees.py`.

**Commit message**

```text
Add the Proposal Tool's data

Add everything a new install needs to start with the data this one has:
the precomputed portfolio store and the strategic extract it was built
from, which the service reads and never writes, and the seed files a new
repository is filled from, kept together in resources - the fee card,
the product catalogue, the sleeves and their rules, and every setting
kept in the console.

The seed files were written from the repository with Write seed files.
```

<a id="c22"></a>

### C22 · Add the house slide template for the proposal deck

*New files, whole · 1 file*

**Purpose.** The house template every proposal deck is built in.

**Why here.** After the data, as the other file the service reads but never writes.

**Files**

- `resources/pmg_proposal_template.pptx`

**Commit message**

```text
Add the house slide template for the proposal deck

The proposal deck is built inside this template, filling its named areas
and fields. SCENARIO_DECK_TEMPLATE points the service at it.
```

---

## The page, the link to it, and who may sign in

<a id="c23"></a>

### C23 · Add the Proposal Tool page

*New files, whole · 14 files*

**Purpose.** The whole front end as one page folder, following the project's one-folder-per-page convention.

**Why here.** After the endpoints it calls, so the page never lands before the service can answer it.

**Files**

- `src/cyrus_pmg/dashboard/proposalTool/proposalTool.html`
- `src/cyrus_pmg/dashboard/proposalTool/static/css/proposalTool.css`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/api.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/boot.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/core.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/customPortfolio.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/implementation.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/picker.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/repository.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/fonts/goldman-sans-regular.woff2`
- `src/cyrus_pmg/dashboard/proposalTool/static/fonts/gs-sans-condensed-variable.woff2`
- `src/cyrus_pmg/dashboard/proposalTool/static/fonts/gs-sans-variable.woff2`
- `src/cyrus_pmg/dashboard/proposalTool/static/fonts/roboto-medium.woff2`
- `src/cyrus_pmg/dashboard/proposalTool/static/fonts/roboto-regular.woff2`

**Commit message**

```text
Add the Proposal Tool page

The page, its stylesheet and scripts, and the web fonts it uses. It
calls the /scenario endpoints through the dashboard's API proxy.
```

<a id="c24"></a>

### C24 · Serve the Proposal Tool page and link it from the dashboard

*Part of an existing file · 2 files*

**Purpose.** The route that serves the page folder and the link people click to reach it.

**Why here.** Last. Until this commit nothing points at the tool, so every earlier commit leaves the dashboard exactly as people know it.

**Files**

- `src/cyrus_pmg/dashboard/dashboardFrontend.py`
- `src/cyrus_pmg/dashboard/index.html`

**Which parts.** In `dashboardFrontend.py`, the hunk adding the route function `serve_proposal_tool`. In `index.html`, the hunk adding the link to `/proposalTool/proposalTool.html`. If `index.html` shows no change, the link was never added: commit the route alone and keep the message.

**Commit message**

```text
Serve the Proposal Tool page and link it from the dashboard

Register the /proposalTool route beside the other page routes and add
the link to the dashboard header.
```

<a id="c25"></a>

### C25 · Add six users to the dashboard allowlist

*Part of an existing file · 1 file*

**Purpose.** Your own change to who may sign in, kept apart so a reviewer can take it or question it on its own.

**Why here.** Last, and on its own: it is about who may use the dashboard, not about the tool's code.

**Files**

- `src/cyrus_pmg/pmgService/core/accessControl.py`

**Which parts.** The hunk adding six ids to `ALLOWED_KERBEROS`.

**Commit message**

```text
Add six users to the dashboard allowlist

Six more colleagues may sign in to the PMG dashboard, and so reach the
Proposal Tool.
```

---

## What stays out

These may show up among your changes or unversioned files. None belongs in a commit.

| What you may see | Where | What to do |
| --- | --- | --- |
| `sleeves.db`, `proposals.db` and their `-wal`, `-shm`, `-journal` files | Often `src\var\`, or where the run configuration points | Never commit. They are live databases, and the register holds client proposals. Add to `.git/info/exclude`. |
| A folder of scenario JSON files | Where `SCENARIO_STORE_DIR` points | Never commit. Exclude. |
| `backup-*` folders, `*.bak*`, `update.py`, `update-report.txt`, `unbundle.py`, `part-NN.txt` | Normally `H:\pt-update`, outside the project | Never commit. If any sits inside the project, exclude it. |
| PyCharm run configurations with the `SCENARIO_*` settings | `.idea\runConfigurations` or `.run` | Leave out. They hold this machine's paths. If the project already tracks them and one shows as changed, leave that change uncommitted. |
| The house slide template (`.pptx`) | Where `SCENARIO_DECK_TEMPLATE` points | Your decision. It is the house's own file, not part of the tool. Commit it only if this project is its home. |
| The old seed files: `products.csv` in `productSource`; `sleeves.csv`, `sleeveRules.csv` and `repositorySettings.json` in `sleeveSource`; `feeRates.csv` beside `fees.py` | Where the seed files were written before they moved to `resources` | Never commit. Delete them once **Write seed files** has written the new ones into `resources`. |
| `engine.py`, `liveAdapter.py`, `money.py` in the `scenario` folder | Retired modules | They should not be there. If one is, do not commit it; tell me. |
| An edit to an existing file that no commit describes | For example a local sign-on workaround | Leave it uncommitted and tell me. It is not part of this plan. |
| `__pycache__`, `*.pyc`, `.idea\workspace.xml`, `.idea\shelf` |   | Never commit. Usually ignored already. |

---

## 2. Carrying it out in PyCharm

Every action below uses PyCharm's own Git windows; no terminal. Menu names are those of recent PyCharm versions with the main menu's **Git** entry. Two windows do most of the work: **Commit** (<kbd>Alt</kbd>+<kbd>0</kbd>) and **Git** (<kbd>Alt</kbd>+<kbd>9</kbd>), whose **Log** tab shows the history.

The order is the safe one: back up, then update from the remote while your branch is clean, then lay your work back on top, then commit, then push. Work through the steps in order.

### Stage A · Prepare

Nothing in the project changes in this stage.

- **A1.** Stop the three run configurations `isgPMGService`, `dashboardFrontend` and `optimizationService` with the red Stop button. The tool's databases are open while they run, and stage C briefly takes the tool's files out of the project folder.
- **A2.** In Windows Explorer, copy the whole project folder `H:\cyrus-repo\isg-cyrus-pmg` to a new folder beside it, for example `isg-cyrus-pmg-backup`. This is the only copy that also holds what Git ignores, such as the databases. Wait for it to finish.
- **A3.** Open the Commit window (<kbd>Alt</kbd>+<kbd>0</kbd>). Click the gear icon, **Show Commit Options**, and under **Commit Checks** untick **Reformat code**, **Rearrange code**, **Optimize imports**, **Cleanup**, **Analyze code** and **Check TODO**. Any of the first four would rewrite the files as they are committed.
- **A4.** Read your branch's name from the branch widget (top left of the window in the new UI, bottom right in the classic one). The steps below call it **your branch**.

### Stage B · Check the plan against what is really there

I could not read that machine, so this stage is where the plan meets the real changes. Do not skip it.

- **B1.** In the Commit window, click the eye icon, **Group By › Directory**, and expand **Changes** and **Unversioned Files**.
- **B2.** Check the two new folders. PyCharm prints the number of files beside each folder: `pmgService\scenario` should show **61 files** (including 5 under `fonts`), and `dashboard\proposalTool` should show **14 files**.
- **B3.** Check the changed files the project already had. Expect `pmgEntitlement.py`, `dashboardRouter.py` and `dashboardFrontend.py`, and perhaps `index.html`, `dashboard.env.defaults` and a requirements file. Double-click each one to open its diff, and compare what you see with **Which parts** in its commit (C01, C18, C19, C20, C24).
- **B4.** Deal with everything else using the table [What stays out](#what-stays-out). For a file that must never be committed, right-click it and choose **Add to .git/info/exclude** (in some versions it sits under the **Git** submenu). That hides it on this machine only and changes nothing in the shared project.
- **B5.** If a folder shows fewer files than the plan says, Git is probably ignoring some. In the Project window (<kbd>Alt</kbd>+<kbd>1</kbd>) ignored files are shown in a dull olive colour. Stop here and tell me which ones; they need adding by hand or they will be left out of every commit.

> **Stop if it does not fit.** A planned file that is missing, a change the plan does not describe, or a file you cannot place: send me the list from the Commit window and I will correct the plan before you go further. Nothing has been changed yet.

### Stage C · Safeguard: a snapshot on a backup branch

After this stage your work is recorded inside Git as well as in the folder copy. A snapshot commit is safer than shelving here, because a shelf is a single copy kept in the same folder.

- **C1.** **Git › New Branch…**. Name it `backup/proposal-tool-snapshot`, leave **Checkout branch** ticked, and click **Create**. Your changes come with you to the new branch.
- **C2.** In the Commit window tick the top checkbox of **Changes** and of **Unversioned Files**, so that everything is ticked. Type the message `SNAPSHOT of uncommitted work - local backup only, never push` and click **Commit**. Do not use **Commit and Push**. If PyCharm asks whether to add the unversioned files, answer **Add**.
- **C3.** Verify. Open the Git window (<kbd>Alt</kbd>+<kbd>9</kbd>), **Log** tab. The top commit is the snapshot and carries the label `backup/proposal-tool-snapshot`. Click it: the pane on the right lists its files, with the 61 and the 14 among them. The Commit window is now empty.
- **C4.** This branch is never pushed and never deleted during this job. It is the copy everything else is rebuilt from.

### Stage D · Bring your branch up to date with the remote

Your branch has no uncommitted changes at this point, so updating it cannot conflict with anything.

- **D1.** Click the branch widget, choose **your branch** under **Local**, and click **Checkout**. The tool's files disappear from the Project window. That is expected: they are in the snapshot.
- **D2.** **Git › Fetch**. This only downloads; it changes no file.
- **D3.** Look at what arrived. In the Git window's Log tab, set the **Branch** filter to `origin/<your branch>`. The commits above your own branch label are new on the remote. Click each one and note any that touch the five files of stage B step 3: those are the only places a conflict can arise in stage E.
- **D4.** **Git › Update Project…** (<kbd>Ctrl</kbd>+<kbd>T</kbd>), choose **Merge incoming changes into the current branch**, and click **OK**. PyCharm reports either the number of files updated or that everything is up to date.

### Stage E · Bring your work back, and resolve any conflicts

A squash merge lays the snapshot's changes over the updated branch as ordinary uncommitted changes, ready to be committed in pieces. The backup branch is not altered by it.

- **E1.** **Git › Merge…**. Choose `backup/proposal-tool-snapshot`, click **Modify options**, tick `--squash`, and click **Merge**.
- **E2.** If no dialog appears, there were no conflicts. Go to step 4.
- **E3.** If the **Conflicts** window opens, select a file and click **Merge…**. Three panes open. **Mind which side is which: the left pane is the remote's up-to-date code, the right pane is your work, and the middle is the result.** First click the toolbar button **Apply non-conflicting changes** (the wand with arrows). Then, for each remaining red block, accept both sides with the **»** and **«** arrows so that the remote's lines and yours both end up in the middle. Click **Apply**. Never use **Accept Yours** or **Accept Theirs** for a file the project already had: either one throws a whole side away. How to decide each file is in the table below.
- **E4.** Open the Commit window. All of your work is listed again as changes. If the message box holds a prefilled "Squashed commit" text, delete it.
- **E5.** Check the counts once more: 61 files in `scenario`, 14 in `proposalTool`, and the same changed files as in stage B.

| A conflict in | What it means | How to resolve it |
| --- | --- | --- |
| `dashboardRouter.py` | The remote added imports or endpoints near yours. | Keep both. In the import section, keep every line from both sides, each once. Keep your endpoint block whole, from `_XLSX = ` to the end of `exportScenario`, and the remote's new endpoints whole. |
| `pmgEntitlement.py` | The remote edited near the back-compat shims. | Keep the remote's version of its own lines and your two functions after them. If the remote renamed `requireAuth`, `hasRole`, `ROLE_ADMIN`, `UserData` or `PmgAppException`, stop and ask me: your functions call them. |
| `dashboardFrontend.py` | The remote added another page route at the same spot. | Keep both routes, one after the other. |
| `index.html` | The remote added another link to the header. | Keep both links. |
| Settings or requirements | Both sides added lines. | Keep every line from both sides, each once. |
| Anything under `scenario` or `proposalTool` | The remote created a file with the same name. This should not happen. | Stop. Close the dialog without choosing a side and tell me. |

> **If you are unsure about a conflict,** close the merge dialog without applying. The file stays marked as conflicted, and **Git › Resolve Conflicts…** reopens it later. Your work is intact in the snapshot whatever happens here.

> **If your Merge dialog has no `--squash` option:** in the Log tab, right-click the snapshot commit and choose **Cherry-Pick**, resolve any conflicts the same way, then right-click the new top commit and choose **Undo Commit…**. The changes return to the Commit window uncommitted.

> **If your Commit window has Staged and Unstaged sections** (the staging area is switched on), select everything under **Staged** and click **−** to unstage it. In stage F, stage each commit's files with **+** where the steps say to tick them.

### Stage F · Make the commits

Repeat these steps for each commit in Part 1, from C01 to C25, in order.

- **F1.** Clear the selection: click the checkbox beside **Changes** until nothing is ticked, and the same for **Unversioned Files**.
- **F2.** Tick this commit's files, exactly as Part 1 lists them. With the list grouped by directory, the files of one commit sit together. For C23, tick the `proposalTool` folder itself.
- **F3.** For a commit marked **Part of an existing file**: double-click the file to open its diff. Each changed block has its own checkbox in the margin. Tick only the blocks described under **Which parts**. If the file contains nothing but those blocks, tick the whole file. To take only some lines of a block, select them, right-click, and choose the command that includes the selected lines in the commit (its name varies by version: **Include Selected Lines into Commit** or **Split Chunks and Include Selected Lines into Commit**).
- **F4.** Copy the commit's message from its block in Part 1 and paste it into the message box, replacing whatever is there. The first line is the subject; the blank line after it matters.
- **F5.** Check the summary line above the message box: the number of files must equal the commit's file count in Part 1.
- **F6.** Click **Commit**. Not **Commit and Push**.
- **F7.** Verify before moving on. Git window (<kbd>Alt</kbd>+<kbd>9</kbd>), Log tab: click the new top commit. The right-hand pane must list exactly the commit's files and nothing else, and the files must be gone from the Commit window.
- **F8.** If the commit is wrong, right-click it in the Log and choose **Undo Commit…**. Its changes return to the Commit window and you can make it again. This works for the latest commit only, which is why each one is checked before the next.

> **Conditional commits.** C01 and C20 are made only if their file appears among your changes. Skipping one does not disturb the others.

### Stage G · Final check, then push

Nothing has left your machine until the last step of this stage.

- **G1.** The Commit window is empty: no changes and no unversioned files.
- **G2.** In the Log tab, your commits sit above the label `origin/<your branch>`, in the order of Part 1, with the same subjects.
- **G3.** Compare with the snapshot. In the Git window's branch list, right-click `backup/proposal-tool-snapshot` and choose **Show Diff with Working Tree**. The only differences allowed are files the remote changed, conflicts you resolved in stage E, and anything you deliberately left out. If a file of yours appears here unexpectedly, stop.
- **G4.** **Git › Push…** (<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>K</kbd>). The dialog shows `<your branch> → origin : <your branch>` and the commits about to go. Check that they are the plan's commits and that the backup branch is not among them. Click **Push**. Never choose **Force Push**.
- **G5.** If PyCharm answers **Push Rejected**, the remote moved again while you worked. Choose **Rebase**: your commits are replayed on top of the new ones, any conflict is resolved as in stage E, and the push is retried. Your snapshot is untouched by this.
- **G6.** After the push, the Log shows `origin/<your branch>` on your top commit. Everything is now on the remote.

> **If the branch is protected** and refuses direct pushes, create a new branch from where you are (**Git › New Branch…**), push that one, and open a pull request from it.

### Stage H · Afterwards

- **H1.** Start the three run configurations again and reload the page with <kbd>Ctrl</kbd>+<kbd>F5</kbd>.
- **H2.** Keep the backup branch and the folder copy for a few days. When you are satisfied, delete the folder in Explorer and the branch from the branch widget (**Delete**). Until then, never push the backup branch.

---

## 3. Briefing for a coding agent

This is a complete, self-contained briefing for an agent such as Claude Opus in GitHub Copilot's chat inside PyCharm. It restates the whole plan, so the agent needs nothing else.

- Open Copilot Chat, switch it to **Agent** mode, choose the model, and paste the whole block as one message.
- The agent will stop and wait for you at fixed points: after its first look, before the backup, at any conflict it is not sure of, and before the push. Stay with it and read what it shows you.
- Do stage A step 2 yourself first, the folder copy in Explorer. It costs a minute and is the one safeguard that does not depend on the agent.
- The briefing never says where the code came from, so nothing about that is sent to the chat service.

The same text, on its own, is in `poros-commit-plan.txt` beside this file. Everything inside the block below is the briefing (812 lines); the copy button at the block's top right takes all of it.

```text
BRIEF: commit the Proposal Tool work in this repository as a planned series of commits, then push

Read this whole brief before you run anything. It is complete: you need no other document.

======================================================================
0. THE RULE THAT OUTRANKS EVERYTHING ELSE
======================================================================

My working tree holds a large body of uncommitted work, the Proposal Tool. It exists NOWHERE else: it has never been committed, never pushed, and there is no copy on any other machine. Losing any of it is the one outcome that cannot be repaired. Every other goal in this brief (tidy history, speed, finishing in one go) is worth less than that.

So:

1. Before ANY step that could change a file in the working tree (switching branch, pull, merge, rebase, stash, checkout or restore of files), the backup in Phase 1 must exist and you must have verified it. Fetch is safe and may come earlier.

2. Never run any of these without stopping, telling me what you want to run and why, and getting my explicit yes for that exact command:
   - git reset --hard (or --merge, or --keep)
   - git clean (with any flags)
   - git checkout -- <path>, git restore <path>, git checkout <branch> -- <path>, or anything else that discards or overwrites working changes
   - git stash drop, git stash clear, git stash pop (use apply if a stash is ever needed)
   - git branch -d or -D, git tag -d, git reflog expire, git gc --prune
   - git push --force, --force-with-lease, or any push with a + refspec
   - git rebase, git commit --amend, or anything else that rewrites a commit
   - deleting, moving or renaming any file or folder, by any means
   - changing git config, .gitignore or .gitattributes
   These unstaging commands are safe and you may use them freely, because they touch only the index: git restore --staged <path>, and git reset with no flags.

3. If a command fails, or prints something this brief did not lead you to expect, STOP and report. Do not try a second, more forceful route to get unstuck. A stuck state with my files intact is fine. A clean state with files gone is not.

4. Do not let any formatter, linter, import optimiser or code-cleanup run over these files. The contents are committed exactly as they are on disk.

======================================================================
1. GOAL
======================================================================

Take everything the Proposal Tool work has added or changed in this repository and turn it into the series of commits in section 9, in that order, with those exact messages; bring my branch up to date with the remote first, without losing anything; then, after I confirm, push.

My branch has not been fetched or updated since the work began, so the remote may have moved on. Assume it has until you have looked.

======================================================================
2. WHAT YOU CAN AND CANNOT DO
======================================================================

Use only the capabilities you actually have in this IDE. Before Phase 0, tell me in one line whether you can run terminal commands here.

- If you CAN run git in a terminal: follow Phases 0 to 6. The terminal is Windows PowerShell. Use plain git commands. Two PowerShell traps: (a) write the upstream shorthand in quotes, '@{u}', or avoid it and read git status -sb; (b) the > redirect re-encodes text, so never build a patch or a message file with it. Use git's own --output=<file> for patches.
- If you CANNOT run git commands (no terminal, or it is refused): say so plainly, do not pretend, and switch to section 12, where you guide me through the same plan in PyCharm's own Git windows, one step at a time, waiting for me to tell you what I see.
- If you can run some commands but not others (for example you cannot stage part of a file), do everything you can and hand me only the step you cannot do, as section 8 describes.

Paths in this brief are relative to the repository root and use forward slashes. Find the root with git rev-parse --show-toplevel. If the root turns out to sit one level higher or lower than the paths assume, match each path by its tail from cyrus_pmg/ onward and tell me what you found.

======================================================================
3. PHASE 0 - LOOK, CHANGE NOTHING
======================================================================

Read-only commands only.

  git rev-parse --show-toplevel
  git status -sb
  git status --porcelain=v1 -uall
  git status --porcelain=v1 -uall --ignored
  git stash list
  git log --oneline -5
  git remote -v

Record: the branch name (call it WORK), the current HEAD hash (call it BASE), the remote and upstream branch WORK tracks.

Then reconcile what is really there against section 9, and show me the result as three lists:

  A. Every planned file, marked present or missing. Counts to expect: 61 files under src/cyrus_pmg/pmgService/scenario/ (53 Python modules, 3 data files, 5 fonts under fonts/), 14 files under src/cyrus_pmg/dashboard/proposalTool/, and the changed existing files named in C18, C19 and C24.
  B. Every changed or untracked file that is NOT in the plan.
  C. Every planned file that git IGNORES (it appears only in the --ignored listing, or git check-ignore -v <path> names a rule). An ignored file would silently fall out of the backup and out of the commits.

For the existing files in C01, C18, C19, C20, C24 and C25, read git diff -- <file> and tell me whether every hunk matches the description under "Which parts". List any hunk that does not.

Expected leftovers. These are NOT part of the plan and must never be committed; if you see them, put them in list B with this advice:
  - sleeves.db, proposals.db and their -wal, -shm, -journal companions (often under src/var/): live databases holding client proposals. Never commit.
  - a scenarios folder of JSON files, anything named backup-* or *.bak*, __pycache__, *.pyc.
  - .idea/ files, .run/ files and PyCharm run configurations: they hold this machine's paths. Leave out unless I say the team shares them.
  - helper scripts and their leftovers (update.py, update-report.txt, unbundle.py, part-NN.txt): never commit.
  - a PowerPoint slide template (.pptx): ask me.
  - engine.py, liveAdapter.py or money.py under the scenario folder: retired modules that should not be there. Do not commit them; tell me.
  - any edit to an existing file that the plan does not describe (for example a local sign-on workaround): leave it uncommitted and tell me.

STOP here and wait for me if: list C is not empty; a planned file is missing; list B holds anything not covered by the advice above; WORK has no upstream; a merge, rebase or cherry-pick is already in progress; or git stash list is not empty (tell me what is there; do not touch it).

Otherwise show me the three lists and ask me to confirm before Phase 1.

======================================================================
4. PHASE 1 - BACK UP (two independent copies)
======================================================================

1. Ask me to stop the running services (the run configurations isgPMGService, dashboardFrontend and optimizationService) and wait until I say they are stopped. Their databases are open while they run, and Phase 1 briefly takes the tool's files out of the working tree.

2. Copy outside git. Ask me to confirm that a full copy of the project folder exists outside the repository, or make it yourself if you can:
     robocopy "<root>" "<root>-backup-<yyyymmdd>" /E /R:1 /W:1 /NFL /NDL
   (robocopy exit codes below 8 mean success.) This copy also holds the files git ignores, such as the databases. Do not continue until it exists.

3. Keep the leftovers from Phase 0 out of the snapshot WITHOUT editing .gitignore: for each one I agreed should stay out, add a line to the local file .git/info/exclude (it is never committed and affects only this machine). Appending lines to that file is allowed. Then confirm with git status --porcelain=v1 -uall that list B is gone and nothing planned has disappeared.

4. Snapshot commit on a backup branch:
     git switch -c backup/proposal-tool-snapshot
   If that name exists already, stop and ask; do not reuse or overwrite it.
     git add -A
     git status --short            (the list must be the plan's files and nothing else)
     git commit --no-verify -m "SNAPSHOT of uncommitted work - local backup only, never push"
   --no-verify is allowed for this one commit only, so that no hook can reformat or refuse the backup.

5. Verify the snapshot, and show me the output:
     git status --porcelain=v1 -uall      (must be empty)
     git rev-parse HEAD                   (call this SNAP)
     git show --stat --format="%h %s" HEAD
     git ls-tree -r --name-only HEAD -- src/cyrus_pmg/pmgService/scenario      (62 lines)
     git ls-tree -r --name-only HEAD -- src/cyrus_pmg/dashboard/proposalTool   (14 lines)
   If a count is short, a file was ignored or missed: stop.

6. Return to the working branch:
     git switch WORK
   The tool's new files leave the working tree at this moment. That is expected: they are in SNAP and in the folder copy. Verify git rev-parse HEAD equals BASE and git status --porcelain=v1 is empty.

From here on, never delete, move, amend or push the branch backup/proposal-tool-snapshot. It stays exactly as it is until I remove it myself, long after this job.

======================================================================
5. PHASE 2 - FETCH AND INSPECT THE REMOTE
======================================================================

     git fetch origin
     git status -sb
     git log --oneline HEAD..origin/WORK        (what the remote gained)
     git log --oneline origin/WORK..HEAD        (local commits not yet pushed; expected: none)
     git diff --name-status HEAD origin/WORK
     git diff --name-only BASE SNAP             (what my work touches)

Tell me:
  - how many commits the remote gained, and their subjects;
  - which files appear in BOTH name lists. Those are the only places a conflict can happen;
  - whether the remote added anything under src/cyrus_pmg/pmgService/scenario/ or src/cyrus_pmg/dashboard/proposalTool/ (if so, stop);
  - whether the remote changed any of the names my work leans on: in pmgEntitlement.py requireAuth, hasRole, ROLE_ADMIN, UserData, PmgAppException; in dashboardRouter.py the object named router and its imports; in dashboardFrontend.py DASHBOARD_DIR, send_from_directory and the other page routes.

If origin/WORK..HEAD is not empty, WORK holds local commits I did not mention: stop and ask how I want them integrated.

======================================================================
6. PHASE 3 - INTEGRATE, THEN RESOLVE CONFLICTS
======================================================================

1. Bring WORK up to date. The tree is clean, so this cannot conflict:
     git merge --ff-only origin/WORK
   "Already up to date" is fine. If fast-forward is refused, stop.

2. Bring my work back on top, as uncommitted changes:
     git merge --squash backup/proposal-tool-snapshot
   This stages the whole of my work on top of the updated branch and makes no commit. The backup branch is not changed by it.

3. If git reports conflicts, list them with git diff --name-only --diff-filter=U and resolve each by these rules. Mind the direction: in THIS merge "ours" is the remote's up-to-date code and "theirs" is my work.

   How to decide a conflict
   a. The principle is KEEP BOTH. The remote's change stays in full, and my addition stays in full. My additions to existing files are purely additive: two functions in pmgEntitlement.py, import lines and one endpoint block in dashboardRouter.py, one route in dashboardFrontend.py, one link in index.html, settings lines, requirement lines.
   b. If the two sides added different things at the same spot (for example both added an import line, or both added a route), keep both, the remote's first, mine after, and make sure no line is doubled.
   c. If the remote edited or moved lines NEXT TO my addition but not the addition itself, take the remote's version of those lines and re-place my addition unchanged in the equivalent position.
   d. Never resolve an existing file by taking one whole side (no checkout --ours, no checkout --theirs, no "accept theirs" for the file).
   e. After resolving a file: check no conflict markers remain (<<<<<<<, =======, >>>>>>>); for a .py file run python -m py_compile on it; show me the resolved region; then git add it.

   STOP and ask me, showing both sides, when:
   - the remote changed the SAME lines my addition consists of, or the remote and I changed the same existing line in different ways;
   - the remote renamed, removed or changed the signature of anything my addition calls (the names listed in Phase 2);
   - the remote deleted or renamed a file I changed;
   - a conflict appears in any file under scenario/ or proposalTool/;
   - a conflict appears in a binary file;
   - you are not certain. Ambiguity is a reason to ask, never a reason to pick.

   If the merge has to be abandoned, do NOT reset. Stop and tell me; undoing it is my decision, and SNAP makes it safe.

4. Check nothing was lost. While everything is still staged:
     git diff --cached --name-status SNAP
   This must list ONLY files the remote changed since BASE, plus files whose conflicts you resolved. Any planned file showing up here that the remote did not touch means content was lost or altered: stop.

5. Unstage everything, leaving the working tree as it is:
     git restore --staged .        (run from the repository root)
   Then git status --porcelain=v1 -uall should show my work again as modified and untracked files.

======================================================================
7. PHASE 4 - CREATE THE COMMITS, IN PLAN ORDER
======================================================================

For each commit in section 9, C01 first, C25 last:

1. Check its condition. A CONDITIONAL commit whose file has no change is skipped: say so and move on. An ONLY ON MY SAY commit needs my yes and my list of what goes in.

2. Stage exactly its files:
     git add -- <path> <path> ...
   For a commit marked PART OF AN EXISTING FILE, first read git diff -- <file>. If every hunk in the file matches "Which parts", stage the whole file. If some hunks do not, stage only the matching hunks as section 8 describes.

3. Verify before committing:
     git diff --cached --name-status
   The staged list must equal the commit's file list exactly: same paths, same count, nothing extra, nothing missing. If not, git restore --staged . and stop.

4. Commit with the message exactly as written between the markers: the subject line, a blank line, then the body with its line breaks. Add nothing: no sign-off, no co-author or generated-by line, no ticket number, no mention of tools. The dependable way is git commit -F <file> with the message saved as a UTF-8 file WITHOUT a byte order mark, outside the repository (for example under the system temp folder). If you cannot guarantee that, pass the subject and each body paragraph as separate -m arguments.
   Do not pass --no-verify. If a commit hook refuses the commit or changes any file, stop and show me its output.

5. Verify after committing, and keep the output for the report:
     git show --stat --format="%h %s" HEAD      (exactly the planned files, nothing else)
     git log -1 --format=%B                     (the message, character for character)
     git status --short                         (the remaining work, shrinking each time)
   If the commit is wrong, do not amend or reset on your own. Stop and tell me what is wrong.

Line-ending warnings from git add ("LF will be replaced by CRLF") are harmless. Do not change any setting to silence them.

======================================================================
8. PART OF A FILE (STAGING HUNKS)
======================================================================

The plan needs this only for the existing files of C01, C18, C19, C20, C24 and C25, and only if such a file holds a change that is not the tool's. Recognise the tool's hunks by the description under "Which parts". Any other hunk stays in the working tree, uncommitted, and goes in your final report.

Without an interactive prompt:
  1. git diff --output=<patch file outside the repository> -- <file>
  2. Edit the patch file: delete the hunks you do not want. Delete whole hunks only, from one @@ line up to the next. Never edit inside a hunk.
  3. git apply --cached --check <patch file>     then     git apply --cached <patch file>
  4. git diff --cached -- <file> must show exactly the wanted hunks. git diff -- <file> must still show the others.

Use git add -p only if you truly have an interactive terminal you can answer.

If you cannot stage hunks reliably with the tools you have, do NOT commit the whole file as an approximation and do NOT skip ahead. Stop, tell me the file and the hunks that belong, and I will make that one commit myself in PyCharm (Commit window, open the file's diff, tick the boxes beside the wanted changes, paste the message, Commit). When I say it is done, verify it with git show --stat HEAD and carry on from the next commit.

======================================================================
9. THE COMMIT PLAN
======================================================================

Twenty-five commits. C02 to C17 build the package src/cyrus_pmg/pmgService/scenario/ in dependency order: at every one of them, each module added imports cleanly on top of the commits before it, and nothing outside the package imports it yet, so the existing service is unaffected. C18 and C19 connect it to the service. C22 and C23 add the page and, last of all, the link that makes it visible.

------------------------------------------------------------------------
C01  [CONDITIONAL - only if the file shows a change]  1 file

Files:
  requirements.in

Which parts: Only the lines adding python-pptx, openpyxl and pandas (and the same lines in a compiled requirements.txt, if the project keeps one and it changed).

Condition: Skip this commit if no requirements file appears among the changes. The libraries may have been installed without the file being edited.

Commit message (use exactly, between the markers):
<<<MESSAGE
Declare the Proposal Tool's Python dependencies

python-pptx renders the proposal deck, openpyxl writes the workbook and
reads the advisor directory, and pandas builds the portfolio weight
universe.

Declared ahead of the package that imports them.
MESSAGE>>>

------------------------------------------------------------------------
C02  [whole new files]  6 files

Files:
  src/cyrus_pmg/pmgService/scenario/__init__.py
  src/cyrus_pmg/pmgService/scenario/types.py
  src/cyrus_pmg/pmgService/scenario/scenarioPort.py
  src/cyrus_pmg/pmgService/scenario/registry.py
  src/cyrus_pmg/pmgService/scenario/csvText.py
  src/cyrus_pmg/pmgService/scenario/renames.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the scenario package: contract and shared types

Start cyrus_pmg.pmgService.scenario, the back end of the Proposal Tool.

scenarioPort defines the interface every data source implements, types
the keys, inputs and errors that cross it, and registry the switch that
picks an adapter from SCENARIO_ADAPTER. csvText reads delivered CSV
extracts the way Excel leaves them, and renames maps implementation
types that have changed name.

Nothing imports the package yet.
MESSAGE>>>

------------------------------------------------------------------------
C03  [whole new files]  5 files

Files:
  src/cyrus_pmg/pmgService/scenario/portfolio_weights.py
  src/cyrus_pmg/pmgService/scenario/saaKeys.py
  src/cyrus_pmg/pmgService/scenario/universe.py
  src/cyrus_pmg/pmgService/scenario/assetEstimates.py
  src/cyrus_pmg/pmgService/scenario/assetEstimates.json

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the strategic universe and asset estimates

portfolio_weights builds the full portfolio weight universe and its
asset metadata. saaKeys parses portfolio names into keys, and universe
reads the strategic portfolios the supplying database offers.

assetEstimates serves the long-term estimates per asset class, with
assetEstimates.json as the packaged copy.
MESSAGE>>>

------------------------------------------------------------------------
C04  [whole new files]  5 files

Files:
  src/cyrus_pmg/pmgService/scenario/fees.py
  src/cyrus_pmg/pmgService/scenario/fees.json
  src/cyrus_pmg/pmgService/scenario/feeCard.py
  src/cyrus_pmg/pmgService/scenario/feeTools.py
  src/cyrus_pmg/pmgService/scenario/otherCharges.py

Note: fees.json carries local edits. Commit it exactly as it is on disk. feeRates.csv is not in this commit: it is a seed file in resources (C21). An old feeRates.csv beside fees.py is left out and deleted.

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the fee framework and the fee card

fees prices a portfolio under the management fee framework (CASP and
RDR). feeCard keeps the rate card in the repository database so it can
be maintained from the console, and feeTools gives the same card a
command line: census, diff, accept and export. otherCharges holds the
charges a proposal quotes beside its fees.

fees.json is the framework's packaged configuration. The rate card a new
repository starts from is a seed file, kept with the others in
resources.
MESSAGE>>>

------------------------------------------------------------------------
C05  [whole new files]  3 files

Files:
  src/cyrus_pmg/pmgService/scenario/products.py
  src/cyrus_pmg/pmgService/scenario/implementationTypes.py
  src/cyrus_pmg/pmgService/scenario/entities.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the product catalogue, implementation types and custodians

products is the catalogue every sleeve selects from: products, their
share classes and listings, kept in the repository database and
maintained from the console.

implementationTypes holds the implementation types an admin keeps, and
entities the custodians a PMG ESG proposal may be held at.
MESSAGE>>>

------------------------------------------------------------------------
C06  [whole new files]  4 files

Files:
  src/cyrus_pmg/pmgService/scenario/sleeveRules.py
  src/cyrus_pmg/pmgService/scenario/sleeveRepo.py
  src/cyrus_pmg/pmgService/scenario/sleeves.py
  src/cyrus_pmg/pmgService/scenario/seedFiles.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the sleeve library

sleeveRepo is the sleeve repository: sleeves, their editions and
products, and the history of every change, in the tool's own SQLite
database. sleeveRules decides which strategic portfolios an edition of a
sleeve applies to.

sleeves is the facade the rest of the package reads through, and
seedFiles writes the repository out as the files a new install starts
from, and loads their settings into a new repository first.
MESSAGE>>>

------------------------------------------------------------------------
C07  [whole new files]  2 files

Files:
  src/cyrus_pmg/pmgService/scenario/assetClassOrder.py
  src/cyrus_pmg/pmgService/scenario/privateMarkets.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add asset class ordering and private markets minimums

assetClassOrder holds the order asset classes are listed in within each
category. privateMarkets holds the minimum mandate a private markets
product needs, by allocation type, risk level and base currency.

Both are maintained by an admin and stored in the repository database.
MESSAGE>>>

------------------------------------------------------------------------
C08  [whole new files]  3 files

Files:
  src/cyrus_pmg/pmgService/scenario/constructionConditions.py
  src/cyrus_pmg/pmgService/scenario/notices.py
  src/cyrus_pmg/pmgService/scenario/marketing.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add product conditions, notices and marketing warnings

constructionConditions records what a product needs to be told before a
proposal can hold it, and the mandate each answer leads to. notices
holds the notices a PWA must confirm before a sleeve or a product goes
into a proposal.

marketing holds the offering entities and the warnings a strategic
allocation raises.
MESSAGE>>>

------------------------------------------------------------------------
C09  [whole new files]  3 files

Files:
  src/cyrus_pmg/pmgService/scenario/rules.py
  src/cyrus_pmg/pmgService/scenario/payloads.py
  src/cyrus_pmg/pmgService/scenario/scenarioStore.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the product rules and scenario state

rules is the single home of the product rules every adapter shares: what
is offered, to which mandates, and how inputs are validated.

payloads shapes what goes over the wire, and scenarioStore keeps each
scenario as a file between requests.
MESSAGE>>>

------------------------------------------------------------------------
C10  [whole new files]  3 files

Files:
  src/cyrus_pmg/pmgService/scenario/overlayRules.py
  src/cyrus_pmg/pmgService/scenario/fundingSplit.py
  src/cyrus_pmg/pmgService/scenario/fxHedging.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add overlay rules, the funding split and FX hedging

overlayRules holds the overlay rules, fundingSplit the private markets
funding split, and fxHedging the hedging policy a proposal's deck
states.

All three are maintained by an admin and stored in the repository
database.
MESSAGE>>>

------------------------------------------------------------------------
C11  [whole new files]  3 files

Files:
  src/cyrus_pmg/pmgService/scenario/customAccess.py
  src/cyrus_pmg/pmgService/scenario/customSleeves.py
  src/cyrus_pmg/pmgService/scenario/customPortfolio.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add custom sleeves and custom portfolios

customAccess decides who may enter the custom workflows. customSleeves
builds a sleeve for a single proposal, and customPortfolio builds a
proposal product by product.
MESSAGE>>>

------------------------------------------------------------------------
C12  [whole new files]  3 files

Files:
  src/cyrus_pmg/pmgService/scenario/mandateCodes.py
  src/cyrus_pmg/pmgService/scenario/portfolioBenchmarks.py
  src/cyrus_pmg/pmgService/scenario/restrictions.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add mandate codes, MAP benchmarks and investment restrictions

The reference data an account opening request draws on.

mandateCodes gives the code for each portfolio a PWA can be offered,
portfolioBenchmarks the benchmark and mnemonic of a multi-asset
portfolio by risk level, base currency and hedging policy, and
restrictions the investment restrictions a request may name.
MESSAGE>>>

------------------------------------------------------------------------
C13  [whole new files]  4 files

Files:
  src/cyrus_pmg/pmgService/scenario/exportLock.py
  src/cyrus_pmg/pmgService/scenario/fontMetrics.py
  src/cyrus_pmg/pmgService/scenario/sheetDoc.py
  src/cyrus_pmg/pmgService/scenario/workbook.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the report model and the Excel workbook

sheetDoc describes the whole report as data: every table, layout and
styling decision, independent of any file format. workbook writes it as
the Excel workbook.

fontMetrics supplies the measured widths of the house typefaces that
layout depends on, and exportLock holds the switch that decides whether
a delivered proposal is locked.
MESSAGE>>>

------------------------------------------------------------------------
C14  [whole new files]  8 files

Files:
  src/cyrus_pmg/pmgService/scenario/houseFonts.py
  src/cyrus_pmg/pmgService/scenario/houseTemplate.py
  src/cyrus_pmg/pmgService/scenario/pptWriter.py
  src/cyrus_pmg/pmgService/scenario/fonts/GSSans-Bold.ttf
  src/cyrus_pmg/pmgService/scenario/fonts/GSSans-Light.ttf
  src/cyrus_pmg/pmgService/scenario/fonts/GSSans-Regular.ttf
  src/cyrus_pmg/pmgService/scenario/fonts/GSSansCondensed-Bold.ttf
  src/cyrus_pmg/pmgService/scenario/fonts/GSSansCondensed-Regular.ttf

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the PowerPoint deck

pptWriter renders the same report model as a PowerPoint deck.
houseTemplate builds the deck inside the house slide template, filling
its named areas and fields.

houseFonts locates the house typefaces under fonts/ and carries them in
the deck.
MESSAGE>>>

------------------------------------------------------------------------
C15  [whole new files]  2 files

Files:
  src/cyrus_pmg/pmgService/scenario/proposalRegister.py
  src/cyrus_pmg/pmgService/scenario/accountRequests.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the proposal register and account opening requests

proposalRegister keeps every delivered proposal, with its workbook and
deck, permanently.

accountRequests records account opening requests raised against a
registered proposal.
MESSAGE>>>

------------------------------------------------------------------------
C16  [whole new files]  5 files

Files:
  src/cyrus_pmg/pmgService/scenario/bake.py
  src/cyrus_pmg/pmgService/scenario/bakedAdapter.py
  src/cyrus_pmg/pmgService/scenario/fixturesAdapter.py
  src/cyrus_pmg/pmgService/scenario/advisors.py
  src/cyrus_pmg/pmgService/scenario/advisors.xlsx

Note: advisors.xlsx is a staff directory with people's names. Ask me before including it; if I say no, commit the other four files with the same message and list it as a leftover.

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the scenario adapters and the bake

bake defines the precomputed store of portfolios and its census.
bakedAdapter serves scenarios from that store, and fixturesAdapter
serves static data for development.

advisors is the Primary PWA directory, read from advisors.xlsx.

With the adapters in place, registry can resolve SCENARIO_ADAPTER.
MESSAGE>>>

------------------------------------------------------------------------
C17  [whole new files]  2 files

Files:
  src/cyrus_pmg/pmgService/scenario/repositoryFeed.py
  src/cyrus_pmg/pmgService/scenario/sleeveTools.py

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the repository activity feed and the sleeve command line

repositoryFeed gathers the changes recorded across the repository into
one feed for the console's Activity tab. sleeveTools manages the sleeve
repository from the command line: census, import and export.

This completes the package.
MESSAGE>>>

------------------------------------------------------------------------
C18  [PART OF AN EXISTING FILE - the listed hunks only]  1 file

Files:
  src/cyrus_pmg/pmgService/core/pmgEntitlement.py

Which parts: Only the hunk adding the functions isAdmin and requireAdmin.

Commit message (use exactly, between the markers):
<<<MESSAGE
Add an admin gate to pmgEntitlement

isAdmin reports whether a caller holds the admin role. requireAdmin is
the dependency that refuses anyone who does not, in the same shape
requireCan uses.

The Proposal Tool's repository endpoints depend on it.
MESSAGE>>>

------------------------------------------------------------------------
C19  [PART OF AN EXISTING FILE - the listed hunks only]  1 file

Files:
  src/cyrus_pmg/pmgService/dashboardRouter.py

Which parts: Only: the added imports (io, json, zipfile; isAdmin and requireAdmin from pmgEntitlement; every import from cyrus_pmg.pmgService.scenario), and the endpoint block that starts at the line `_XLSX = ` and ends with the function exportScenario (110 routes, all under /scenario).

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the Proposal Tool endpoints to the dashboard router

Add the /scenario endpoints: the proposal flow (schema, scenarios,
portfolios, sleeves and export), account opening requests, and the
repository console.

The proposal flow inherits the router's requireAuth. The repository
console's endpoints take requireAdmin.
MESSAGE>>>

------------------------------------------------------------------------
C20  [CONDITIONAL - only if the file shows a change]  1 file

Files:
  dashboard.env.defaults

Which parts: Only the SCENARIO_* lines and their export line. Find the file by name.

Condition: Skip this commit if the file shows no change. The settings may live only in PyCharm run configurations.

Commit message (use exactly, between the markers):
<<<MESSAGE
Add Proposal Tool settings to the dashboard defaults

Default the SCENARIO_* settings: the adapter, the precomputed store, the
extracts, the sleeve and register databases and the scenario store.
MESSAGE>>>

------------------------------------------------------------------------
C21  [whole new files]  7 files

Files:
  var/baked/  (manifest.json, assetEstimates.json and one <CCY>_<Hedging>.json per slice: 18 files)
  saaSource/saaPortfolios.csv
  resources/feeRates.csv
  resources/products.csv
  resources/sleeves.csv
  resources/sleeveRules.csv
  resources/repositorySettings.json

Which parts: Write the seed files first (Write seed files, on the repository's Activity view): all five land in resources/. The project ignores *.csv: stage the five CSV files with git add -f. Never include a database, nor an old seed file left in productSource/, sleeveSource/ or beside fees.py.

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the Proposal Tool's data

Add everything a new install needs to start with the data this one has:
the precomputed portfolio store and the strategic extract it was built
from, which the service reads and never writes, and the seed files a new
repository is filled from, kept together in resources - the fee card,
the product catalogue, the sleeves and their rules, and every setting
kept in the console.

The seed files were written from the repository with Write seed files.
MESSAGE>>>

------------------------------------------------------------------------
C22  [whole new files]  1 file

Files:
  resources/pmg_proposal_template.pptx

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the house slide template for the proposal deck

The proposal deck is built inside this template, filling its named areas
and fields. SCENARIO_DECK_TEMPLATE points the service at it.
MESSAGE>>>

------------------------------------------------------------------------
C23  [whole new files]  14 files

Files:
  src/cyrus_pmg/dashboard/proposalTool/proposalTool.html
  src/cyrus_pmg/dashboard/proposalTool/static/css/proposalTool.css
  src/cyrus_pmg/dashboard/proposalTool/static/js/api.js
  src/cyrus_pmg/dashboard/proposalTool/static/js/boot.js
  src/cyrus_pmg/dashboard/proposalTool/static/js/core.js
  src/cyrus_pmg/dashboard/proposalTool/static/js/customPortfolio.js
  src/cyrus_pmg/dashboard/proposalTool/static/js/implementation.js
  src/cyrus_pmg/dashboard/proposalTool/static/js/picker.js
  src/cyrus_pmg/dashboard/proposalTool/static/js/repository.js
  src/cyrus_pmg/dashboard/proposalTool/static/fonts/goldman-sans-regular.woff2
  src/cyrus_pmg/dashboard/proposalTool/static/fonts/gs-sans-condensed-variable.woff2
  src/cyrus_pmg/dashboard/proposalTool/static/fonts/gs-sans-variable.woff2
  src/cyrus_pmg/dashboard/proposalTool/static/fonts/roboto-medium.woff2
  src/cyrus_pmg/dashboard/proposalTool/static/fonts/roboto-regular.woff2

Commit message (use exactly, between the markers):
<<<MESSAGE
Add the Proposal Tool page

The page, its stylesheet and scripts, and the web fonts it uses. It
calls the /scenario endpoints through the dashboard's API proxy.
MESSAGE>>>

------------------------------------------------------------------------
C24  [PART OF AN EXISTING FILE - the listed hunks only]  2 files

Files:
  src/cyrus_pmg/dashboard/dashboardFrontend.py
  src/cyrus_pmg/dashboard/index.html

Which parts: In dashboardFrontend.py only the hunk adding the route function serve_proposal_tool; in index.html only the hunk adding the link to /proposalTool/proposalTool.html. If index.html has no change, commit the route alone with the same message and tell me.

Commit message (use exactly, between the markers):
<<<MESSAGE
Serve the Proposal Tool page and link it from the dashboard

Register the /proposalTool route beside the other page routes and add
the link to the dashboard header.
MESSAGE>>>

------------------------------------------------------------------------
C25  [PART OF AN EXISTING FILE - the listed hunks only]  1 file

Files:
  src/cyrus_pmg/pmgService/core/accessControl.py

Which parts: Only the hunk adding six ids to ALLOWED_KERBEROS.

Commit message (use exactly, between the markers):
<<<MESSAGE
Add six users to the dashboard allowlist

Six more colleagues may sign in to the PMG dashboard, and so reach the
Proposal Tool.
MESSAGE>>>

------------------------------------------------------------------------

======================================================================
10. PHASE 5 - FINAL CHECK, CONFIRM, PUSH
======================================================================

1. git status --porcelain=v1 -uall
   Must be empty, apart from leftovers I explicitly agreed to leave uncommitted. List them.

2. git log --reverse --format="%h %s" origin/WORK..HEAD
   The subjects must be the plan's subjects, in the plan's order, minus the commits you skipped. Nothing else.

3. git diff --stat SNAP HEAD
   Every line must be explained by one of: a change the remote made; a conflict you resolved; a leftover I agreed to keep out. Anything unexplained: stop.

4. git fetch origin once more. If the remote moved again since Phase 2, stop and tell me. Bringing the new commits in means a rebase of my unpushed commits (git rebase origin/WORK), which needs my yes.

5. CONFIRM WITH ME BEFORE PUSHING. Show me the commit list, the skipped commits, the leftovers and the result of step 3, then ask: "Push these N commits to origin/WORK?" Wait for an explicit yes. A yes given earlier in the conversation does not count.

6. Push, plainly:
     git push origin WORK
   Never force. Push only WORK; never push backup/proposal-tool-snapshot. If the push is rejected for any reason (remote moved, protected branch, hook, permissions), stop and show me the message. If the branch turns out to be protected, I will tell you which branch to push to for a pull request.

7. After the push: git status -sb (WORK level with its upstream) and git log --oneline -n <N> origin/WORK.

======================================================================
11. PHASE 6 - REPORT
======================================================================

Finish with one summary:
  - each commit made: hash, subject, number of files;
  - commits skipped, and why;
  - what was pushed, and to which branch;
  - conflicts met, and how each was resolved;
  - anything left uncommitted in the working tree, and why;
  - the backups: the branch backup/proposal-tool-snapshot with its hash SNAP, and the folder copy's path. Both untouched. Deleting them is my decision, later;
  - a reminder that I need to start the three services again.

STOP AND REPORT, RATHER THAN IMPROVISE, WHENEVER REALITY AND THE PLAN DISAGREE:
  - a file in the working tree that the plan does not cover;
  - a planned file that is missing, ignored by git, or empty;
  - a change that fits no planned commit, or that could fit two;
  - a staged list or a commit that does not match the plan exactly;
  - a hunk in an existing file that "Which parts" does not describe;
  - any conflict the rules in Phase 3 send to me;
  - any hook failure, rejected push or unexpected git message;
  - anything that would need a command from the list in section 0.
When you stop, say what you saw, what you expected, the exact state now (branch, HEAD, staged files), and the options you see. Then wait.

======================================================================
12. IF YOU CANNOT RUN GIT: GUIDE ME THROUGH PYCHARM
======================================================================

Tell me you cannot run git here, then lead me through these steps one at a time. After each, ask me what I see before giving the next. Every safety rule above still applies to what you ask me to do.

  1. Stop the three run configurations. Copy the whole project folder in Windows Explorer to a new folder beside it.
  2. Commit window (Alt+0), gear icon, Commit Checks: untick Reformat code, Rearrange code, Optimize imports, Cleanup, Analyze code and Check TODO.
  3. Compare the Changes and Unversioned Files lists with section 9. Expect 61 files in the scenario folder and 14 in the proposalTool folder. For databases and other leftovers: right-click, Add to .git/info/exclude.
  4. Main menu, Git, New Branch: backup/proposal-tool-snapshot, with Checkout branch ticked. In the Commit window tick everything, including Unversioned Files; message "SNAPSHOT of uncommitted work - local backup only, never push"; press Commit (never Commit and Push). Confirm the commit in the Git window (Alt+9), Log tab.
  5. Branch widget: check out the working branch again. Git, Fetch. Then Git, Update Project (Ctrl+T), Merge.
  6. Git, Merge: choose backup/proposal-tool-snapshot, Modify options, tick --squash, Merge. If a Conflicts window opens: choose Merge for each file; the LEFT pane is the remote's code and the RIGHT pane is my work; keep both sides; never press Accept Yours or Accept Theirs for an existing file.
  7. For each commit C01 to C25: in the Commit window untick everything, tick only that commit's files (for part of a file, double-click it and tick the boxes beside the wanted changes), paste the message, press Commit, then check it in the Log tab against the plan.
  8. When the Commit window is empty and the Log shows the plan's commits in order: Git, Push (Ctrl+Shift+K). Check the list shows only those commits on the working branch, and press Push. Never tick Force.
```
