# Porting the Proposal Tool into `cyrus_pmg` — the playbook

**Written against commit `9f4dc50` (2026-09-03); brought up to date on 2026-09-27 with everything
since the last port (`718d750`, 2026-09-10, D89) up to D159** — the PowerPoint deck, custom fees,
the register's saved views, a private-markets book's initial allocation and the page work in between. **If Poros already carries the
10 September port, start at §0A: it is the update.** This document is the single porting guide.
`service/TRANSPLANT.md` is now a pointer to it; do not maintain two lists. The evidence behind
every statement here is in `PORTING_GUIDE_AUDIT.md`.

**Since D126 (2026-09-27) the tool lives in its own repository, `proposal-tool`, carved out of
epsilon-phi with its history.** The analytics library is not in it, and cannot be reached from it:
the bake is produced in epsilon-phi and delivered here as data (§11.5, Appendix C.6). Wherever this
guide says "epsilon-phi" below, it means the producer of the bake, nothing more.

Paths are relative to this repository's root unless they start with `isg-cyrus-pmg/`.
"The host" means `isg-cyrus-pmg/src/cyrus_pmg` as described in `HOST_AUDIT.md`. Every claim
about the host carries one of three tags:

- **Verified** — checked against this repository's code, tests or a running instance.
- **Audit** — stated by `HOST_AUDIT.md` (2026-08-30) and not independently re-checked.
- **Unverifiable** — needs the live Poros codebase; listed again in §18.

Sources, newest first: the real host files at `poros-files/` (2026-09-05, §4.0), then
`HOST_AUDIT.md` (2026-08-30). Where they differ the files win.

---

## 0. Read this first — what you get on day one

Following this guide end to end gets you a Proposal Tool that **appears in the Poros nav,
authenticates, resolves portfolios in milliseconds, attaches sleeves and drives the whole flow.**
It does not get you something a PWA can put in front of a client, and the gap is data rather than
code. This section is the honest summary; §17 carries the detail.

### One step that must not be skipped

**§9.2 — write `requireAdmin`/`isAdmin` before Step 4.** Neither exists in the host. The endpoint
block is appended *inside* the host's own `dashboardRouter.py`, so a missing name is not a broken
Proposal Tool — it is

```
ImportError: cannot import name 'requireAdmin'
```

and the module fails to load, taking **all 50+ existing dashboard endpoints** with it. This is the
only step in the guide that can break something that already works.

### What works once the mechanical steps are done

Steps 1–7: dependencies, the auth names, the package copy, the endpoint block, the data delivery,
the page folder and route, the nav link. After those, everything on the page works — the mandate,
the basis, the base portfolio and up to three comparisons, the risk dashboard, implementation
types, sleeves, the tilt and volatility overlays, fees (custom rates included, D96), the register,
the account opening request (D76, D107, D111), the admin console, and a download that delivers the
workbook and the PowerPoint deck together (D123) — with one exception below.

### What does not work, and what unlocks each

| Not working | Why | Unlocked by |
|---|---|---|
| **Downloading a proposal** | The stand-in catalogue carries a flat $5,000,000 minimum on every SMA and private-market product. Because a product receives only a fraction of its category's weight, the hard block (D70) refuses **every** export below roughly a $1bn mandate | Real `MinimumInvestment` values in the delivered catalogue. No code change |
| Fees being real | The rate card is a placeholder and says so on the rail, in the workbook and in the bake manifest | The delivered card, through `feeTools --accept` |
| Sleeve holdings being real | The sleeve *names* are PMG's; what each holds is illustrative (spec open item 18 — must not reach a client) | PMG's own holdings, maintained in the console or imported |
| Strategic weights being real | Real tickers, invented allocations | The supplying database's extract, then a re-bake |
| The advisor typeahead | A 24-row stub with no environment override | A code change in `advisors.py` (§6) |
| GBP / CHF / EUR analytics | Baked in a USD context; honest and stamped, but not native | Currency configs in the library, then a re-bake |
| Looking like Poros | Self-contained stylesheet, not OneGS | The retheme (§10.5) — a measured piece of work, not a token swap |
| The workbook in the house faces on every desk | An `.xlsx` cannot carry a font, so Excel substitutes wherever GS Sans is not installed (D125). The deck embeds its faces and is unaffected | GS Sans on the desktop image, or the five files in `scenario/fonts/` installed per machine. No code change |
| The account opening request going anywhere | Submit records the request in the register file and says *recorded*; the option lists (account types, booking centres, funding sources) are placeholders flagged on the schema (D76) | Operations' lists in `accountRequests.py`; a destination for Submit — a code change once one is named |

Measured against the packaged catalogue, so you can see the shape of the export block:

| Mandate | Line items | Below minimum | Export |
|---|---:|---:|---|
| $5m | 18 | 9 | refused (422) |
| $50m | 18 | 8 | refused (422) |
| $250m | 18 | 3 | refused (422) |
| $1bn | 18 | 0 | allowed |

### Two tiers, and no PERMIT enrolment for PWAs

The proposal flow — create, compare, implement, export, request an account opening — needs only
what the allowlist grants in PROD (`view`); the repository console needs `ISGAdmin` (D77). So a PWA
on `PMG_ALLOWED_KERBEROS` uses the whole tool with no PERMIT role and never sees the repository, the
catalogue or the register. In DEV and UAT every caller is auto-granted `ISGAdmin`, **so everyone
sees the console in testing and only admins do on release** (§4.0) — test the admin experience
there, and the PWA experience with a kerberos that is on the allowlist and in no PERMIT group.

### Two stages, then

**Demo-ready** — `requireAdmin` written; the seven mandatory variables of §11.4; `openpyxl`,
`pandas` and `python-pptx`; the three extracts and the 688-payload bake delivered; durable storage outside `src/`.
Everything works except export, which needs an unrealistic mandate until minimums land.

**Client-ready** — additionally: real minimums, the real fee card, real sleeve holdings, the real
SAA extract, the advisor directory, and the retheme.

Nothing in the first list is a decision; everything in the second belongs to PMG or to a
delivering team. §17 names the owners, and §18's remaining checks are formalities against the live
checkout.

---

## 0A. Already ported? Bringing Poros up to date

Poros was ported and verified on 10 September 2026 at `718d750` (D89). Everything since — D90 to
D159 in `service/DEVIATIONS.md` — lives in the same three places a first port copies: the package,
the router block and the page folder. So the update is mostly re-copying. The table says what is
**not** a plain copy; the steps follow it.

### 0A.1 What changed since `718d750`, in porting terms

| Change | Where it lands | Action on the host |
|---|---|---|
| **`python-pptx`**, the PowerPoint deck's library (it brings `lxml`, `Pillow`, `XlsxWriter`, `typing_extensions`) — D121–D125 | the host's virtualenv | **Install it first.** Without it every *Download proposal* fails, the workbook included: the workbook and the deck are one delivery (D123) |
| Four new modules — `sheetDoc.py`, `pptWriter.py`, `houseFonts.py`, `fontMetrics.py` — and a `fonts/` folder of five TrueType files; changes to `workbook.py`, `proposalRegister.py`, `fees.py`, `rules.py`, `scenarioStore.py`, `scenarioPort.py`, `sleeveRepo.py` and the three adapters | `pmgService/scenario/` | Re-copy the package, keeping any file the host owns (next row) |
| `fees.json` gains a `custom` block (D96) | the package | **Keep the host's `fees.json`** if `feeTools --accept` has been run there — accept records the delivered card's provenance in that file. The block is optional: without it `fees.py` uses the same values (`Custom`, bounded by `Management`). Likewise keep a host-replaced `advisors.xlsx` |
| Four names in the router's import lines — `io`, `json`, `zipfile`, `validateCustomFees` — and, from D148, `fundingSplit` in the `scenario` import, and from D155 `overlayRules` | the host's `dashboardRouter.py`, **above** the block markers | Add them by hand: they sit outside the markers, so pasting the block does not bring them. §9.1 has the full import set |
| A new module, `fundingSplit.py` (D148): the private-markets funding split, kept in the repository's own SQLite file, which moves to schema revision 4 (two new tables, `policies` and `policyHistory`) | `pmgService/scenario/`, and the host's `SCENARIO_SLEEVES_DB` | Nothing to run: the tables are added and the house split is seeded to D136's thirds on first open. **Back the file up first**, as for any schema move. The register (`SCENARIO_REGISTER_DB`) likewise gains a `fundingSplit` column (its schema 4) |
| A new module, `overlayRules.py` (D155): the overlay rules - the tilt, the premium and any the desk adds - as an ordered list in the same `policies` tables under kind `overlay`; the repository's file moves to schema revision 6 (no new table) | `pmgService/scenario/`, and the host's `SCENARIO_SLEEVES_DB` | Nothing to run: the house list is seeded with today's two overlays, figure for figure, on the first open. **Back the file up first.** The register gains an `overlays` column (its schema 5) |
| The endpoint block: 42 routes (was 30) — `GET /scenario/repository/proposals/views` (D116) and `GET /scenario/repository/proposals/{proposalId}/deck` (D123) are new, the funding split's five (D148) and the overlay rules' five (D155); the export returns a zip of both files (D123); `PUT /scenario/{id}` accepts `customFees` (D96) | the host's `dashboardRouter.py`, between the markers | Replace everything between `TRANSPLANT BLOCK BEGIN` and `TRANSPLANT BLOCK END` as a unit — `/proposals/views` must stay declared above `/proposals/{proposalId}` |
| The page folder — D90–D118, the single **Download proposal** button (D123) and the *Show initial allocation* button with its columns (D136) | `dashboard/proposalTool/` | Re-copy the folder (§10.1). `core.js` carries D136's fix to `onBaseReady`, without which a reload drops a scenario's private-markets sleeve — the folder must go over whole |
| The proposal register goes from schema 1 to 5: `customFees` (D96); `deck`, `deckName`, `deckSha`, `deckBytes` (D123); `fundingSplit` (D148); `overlays` (D155) | `SCENARIO_REGISTER_DB` | Nothing to run — the columns are added on first open. **Back the file up first.** Rows delivered earlier keep NULLs and have no deck |
| Configuration | — | **None to add.** D126 removed `SCENARIO_BAKED_FALLBACK`; a host that still exports it is harmless, since nothing reads it. The password that locks the workbook and the deck is a constant in source (`workbook.SHEET_PASSWORD`, §13.5) |
| Auth, the Flask route, the nav link | — | **None.** The new routes use the existing `requireAdmin`; `capabilities.user` is the `caller.kerberos` the block already reads (D106) |
| The proxy | — | **None.** It forwards the zip body and every response header bar the hop-by-hop ones, so `Content-Disposition`, `X-Proposal-Id` and `X-Deck-SHA256` arrive intact (Verified: `poros-files/dashboardFrontend.py:409–415`) |
| The bake, the extracts, the sleeve seed | — | **None** — no payload, extract or seed column changed. The initial allocation (D136) is computed from the resolved book and its sleeves; the schema serves the rule as `rules.privateFunding` |

### 0A.2 The update, step by step

On the Poros machine. `<ep>` is this repository's checkout (`proposal-tool`); the host
is `H:\cyrus-repo\isg-cyrus-pmg`.

1. **Gate on this side.** §5's checks at the commit you are shipping — 556 passed, none skipped, at D159.
2. **Install the dependency** in the host's virtualenv and prove it imports:

   ```bat
   pip install python-pptx
   python -c "import pptx, lxml, PIL, xlsxwriter; print('python-pptx', pptx.__version__)"
   ```

   1.0.2 is proven here, with lxml 4.9.3, Pillow 10.4.0 and XlsxWriter 3.2.9. If the firm's package
   index does not carry it, stop: the remaining steps would leave the host unable to export.
3. **Back up** the register (`SCENARIO_REGISTER_DB`), and set aside the host's `fees.json` and
   `advisors.xlsx` if either has been changed there.
4. **Re-copy the package**, then put back anything set aside in step 3:

   ```bat
   robocopy <ep>\service\cyrus_pmg\pmgService\scenario H:\cyrus-repo\isg-cyrus-pmg\src\cyrus_pmg\pmgService\scenario /E /XD __pycache__ /XF *.pyc .DS_Store
   python -c "import cyrus_pmg.pmgService.scenario.pptWriter, cyrus_pmg.pmgService.scenario.houseFonts as h; print(sorted(h.FACES))"
   ```

   The check prints `['GS Sans', 'GS Sans Condensed', 'GS Sans Light']`. `robocopy` without `/MIR`
   deletes nothing on the host.
5. **Update the router.** Add `import io`, `import json` and `import zipfile` beside the host's other
   imports and `validateCustomFees` to the `rules` import (§9.1); then replace the block between its
   markers. Check: §8 Step 4's count prints **32**.
6. **Re-copy the page folder** (§10.1):

   ```bat
   robocopy <ep>\proposalTool H:\cyrus-repo\isg-cyrus-pmg\src\cyrus_pmg\dashboard\proposalTool /E /XF .DS_Store
   ```
7. **Restart** the FastAPI service and the Flask frontend. The first request that opens the register
   migrates it.
8. **Walk §15**, in particular 10a, 12, 12a, 15 and 17 — the criteria D90–D125 changed.

**Rollback:** re-copy the previous package, block and page folder. The register needs no restore:
the 10 September code names its columns on every insert and never lowers the stamped schema
version, so it writes around the new columns, and a later re-upgrade finds them already there.

---

## 1. Purpose, scope and non-goals

**Purpose.** Move the Proposal Tool — one page folder, one Python package, one block of router
endpoints — into the Poros PMG dashboard so that it runs behind the host's Flask gate and
FastAPI service, with no analytics library and no database on the request path.

**Scope.**

- Copy the page folder `proposalTool/` into `isg-cyrus-pmg/src/cyrus_pmg/dashboard/`.
- Copy the package `service/cyrus_pmg/pmgService/scenario/` into
  `isg-cyrus-pmg/src/cyrus_pmg/pmgService/`.
- Insert the endpoint block of `service/cyrus_pmg/pmgService/dashboardRouter.py` into the host's
  `pmgService/dashboardRouter.py`.
- Add two names, `isAdmin` and `requireAdmin`, to the host's `pmgService/core/pmgEntitlement.py` (§9.2).
- Add one Flask route and one nav link.
- Configure seventeen environment variables, deliver four data extracts and one baked store, and
  install three Python dependencies — `openpyxl`, `pandas`, `python-pptx` — if the host lacks them.

**Non-goals.**

- The analytics library (`epsilonPhi`). It is not in this repository at all (D126): the analytics
  are computed by an offline bake in epsilon-phi and delivered here as data (§11.5, Appendix C.6).
- Replacing placeholder data. The fee card, the product catalogue's figures, the sleeve contents
  and the advisor directory are stand-ins; the port carries them as they are and §17 says what
  must land before a client sees the tool.
- Retheming to OneGS. Deliberately a separate change (§10.5, §17).
- Tests in the host's dashboard package (it has none — Audit §10). The suite stays in this
  repository as the pre-port gate (§14).
- Deployment pipeline changes. The host zips `src/cyrus_pmg/**` (Audit §6); this guide tells
  you what must live outside that tree and nothing about how it is distributed.

---

## 2. What the tool is today

A single page for Private Wealth Advisors. Step 1 builds a strategic asset allocation: enter the
mandate, choose currency and hedging, resolve a base portfolio from the supplying database's
universe and compare it against up to three more. Step 2 implements it: choose an implementation
type (one of four books), attach one sleeve of products to each category, price the fees, and
download the proposal — an Excel workbook and a PowerPoint deck, together in one zip under one
Proposal UID (D123). Every delivered proposal is recorded permanently, both files with it.

Behind it, in the order a request travels:

1. **The page** — one generated HTML/CSS/JS folder, no framework, no build step at serve time.
2. **The Flask gate and proxy** — the host's own; `/api/<x>` becomes `/api/v1/<x>`.
3. **The router block** — 32 endpoints on the host's FastAPI `dashboardRouter`: 13 for the
   proposal flow and the account opening request (router-level `requireAuth`, D77), 19 admin routes
   for the repository console and the proposal register (`requireAdmin`).
4. **The scenario package** — 31 modules and a `fonts/` folder. A `ScenarioPort` protocol with three
   implementations (`fixtures`, `live`, `baked`), the rules, the wire payloads, four stores, the
   report built once as data (`sheetDoc`) and its two renderers — Excel (`workbook`) and
   PowerPoint (`pptWriter`).
5. **The data** — four delivered extracts (strategic portfolios, products, fee card, advisors), a
   baked analytics store produced offline, and four stores the tool owns (scenarios, sleeves, the
   proposal register, and the bake).

In production the service runs **`SCENARIO_ADAPTER=baked`**: every
portfolio a user can select is precomputed, a resolve is a dictionary lookup (measured 6–9 ms), an
export — workbook and deck — is written by the tool in ~1.2 s (the workbook ~160 ms, the deck ~1 s),
and the analytics library is not imported — since D126 it is not in this repository (Verified —
§14.3, `tests/test_carve_out.py`).

---

## 3. Architecture and component boundaries

```text
browser ──► Flask :8001 (host: dashboardFrontend.py)
              ├─ /proposalTool/<file>     send_from_directory(dashboard/proposalTool)   ◄─ INSERT one route
              ├─ /static/js/accessGate.js, /static/js/globals.js   the host's own shared JS
              └─ /api/<x>  ─proxy─►  FastAPI :8002 (host: isgPMGService.py, PMG_SVC_PORT)
                                        └─ /api/v1/…  dashboardRouter  ◄─ INSERT the endpoint block
                                              │  Depends(requireAuth | requireAdmin)
                                              ▼
                                        cyrus_pmg.pmgService.scenario   ◄─ COPY verbatim
                                              ├─ registry.getScenarioPort()  → bakedAdapter (prod)
                                              ├─ rules · payloads · types · saaKeys · universe
                                              ├─ scenarioStore (JSON files)   sleeveRepo (SQLite)
                                              ├─ proposalRegister (SQLite)    products · fees · advisors
                                              ├─ sheetDoc ─► workbook (openpyxl) · pptWriter (python-pptx)
                                              ├─ houseFonts + fonts/ (embedded in the deck)   assetEstimates
                                              └─ var/baked: the delivered bake (produced in epsilon-phi; D126)
```

### 3.1 The page folder — `proposalTool/` (COPY)

| File | Size | Notes |
|---|---:|---|
| `proposalTool.html` | 13,078 B | Loads `/static/js/accessGate.js` then `/static/js/globals.js` (absolute, the host's files), then the page's seven scripts under `static/js/` at the end of `<body>`, in order (D292). Stylesheet by relative `href`. |
| `static/css/proposalTool.css` | 167,896 B | 83 tokens on `:root`; `@font-face` `src:url("../fonts/…")` (Verified). |
| `static/js/*.js` | 7 files | One per part of the page, each the file in `generator/js/` as it stands, loaded in load-bearing order: `api.js` (the helper every call goes through), `core.js` (defines `App`), `picker.js`, `implementation.js`, `customPortfolio.js`, `repository.js` (each one block attaching to `App`), `boot.js`. Until D292 these were joined into one `proposalTool.js`. |
| `static/fonts/*.woff2` | 5 files, ~235 KB | goldman-sans-regular, gs-sans-variable, gs-sans-condensed-variable, roboto-regular, roboto-medium. |

The folder is **generated**: `python3 generator/build_styles.py`, run from `proposal-tool/`, writes it
and the identical mirror at `service/cyrus_pmg/dashboard/proposalTool/` (Verified byte-identical).
Never hand-edit either copy.

What the page assumes of its host (all Verified in the mirror):

- `window.API_BASE` is set by `globals.js`. The page resolves it with `resolveApiBase()`, which takes
  a window property if there is one, else a script-scoped `const`/`let` of the same name, else the
  page's own origin + `/api` (D87). **Both declarations work**; testing only the bare name did not.
- Every call is `fetch(window.API_BASE + path, {credentials: 'same-origin'})` through one
  `apiFetch`; a non-2xx JSON body's `error` is shown, a `loginUrl` is followed.
- Errors render into `#alertArea`; a 502/504 from the proxy marks the service down and the page
  degrades read-only from a `localStorage` snapshot (D64).
- Browser state: `localStorage` keys `pt.snapshot.<scenarioId>` (D64),
  `pmg.proposalTool.sleevesGuided.<scenarioId>` (the sleeve guide, D95) and `pmg.repository.draft`
  (an unsaved console edit, kept across a reload); `sessionStorage` key
  `pmg.proposalTool.implGreeted` (step 2's greeting, once a session, D97).
  `pmg.proposalTool.railCollapsed` is no longer written and is removed on load (D92);
  URL deep link `?scenario=<id>` via `history.replaceState`; console views on the hash
  (`#repository`, `#catalogue`, `#archive`, `#activity`, `#proposals`).
- No `onegsTheme.css`, no `dashboard.css`, no `isgCodeSelector.js`, no Chart.js, no host header
  block — all deliberate (§10.4).

### 3.2 The scenario package — `service/cyrus_pmg/pmgService/scenario/` (COPY)

29 Python modules (11,119 lines at D126; `engine.py` and `liveAdapter.py` left with D126), four data
files and a `fonts/` folder of five TrueType files (~283 KB). Only intra-package relative imports; no
`cyrus_pmg.*` and no `..core` import anywhere inside it (Verified). Its one outward seam is the
host's `accessControl`, which only the router imports; the analytics library is reached from nowhere
(`tests/test_carve_out.py` reads every source file to hold that).

| Module | Role | Runtime on the baked path? |
|---|---|---|
| `scenarioPort.py` | The nine-method `ScenarioPort` protocol (`build_export_deck`, D122) | contract |
| `types.py` | `BasisInput`, `MandateInput`, `PortfolioKey`, `ValidationError`, `ScenarioNotFound`, `AnalyticsError` | yes |
| `registry.py` | `getScenarioPort()` — reads `SCENARIO_ADAPTER`: `fixtures` or `baked`, and refuses anything else (D126) | yes |
| `bakedAdapter.py` | `BakedScenarioPort` — dictionary lookup over slice files, no delegate: a miss is `AnalyticsError`, never a computation (D126); export via `workbook` and `pptWriter` | **the production adapter** |
| `fixturesAdapter.py` | `FixturesScenarioPort` — synthetic analytics, failure knobs | demo/debug only |
| `rules.py` | Floors, caps, tilt, volatility premium, variants, sleeve groups, availability, validators, `schemaPayload` | yes |
| `saaKeys.py` | Portfolio name ⇄ key parser and the closed vocabularies | yes |
| `universe.py` | The strategic universe read from `SCENARIO_SAA_SOURCE` — keys, facets, weights, category rows | **yes — read at request time** for availability and category rows |
| `payloads.py` | `PortfolioResult` shaping, finiteness guard, largest-remainder rounding | yes |
| `portfolio_weights.py` | Asset metadata (`ASSET_METADATA`, 19 assets) and the weight universe's loaders; the engine bridge, the hedge-ratio table and the context window left with D126. Imports **pandas** and builds two frames at import | imported at start (§12) |
| `scenarioStore.py` | One JSON file per scenario under `SCENARIO_STORE_DIR`, atomic writes, `SCENARIO_RETENTION_HOURS` | yes |
| `sleeves.py` | Facade: `VARIANTS`, `listSleeves`, `sleeveExists`, `variantExists` | yes |
| `sleeveRules.py` | The editions' applicability rules: which strategic portfolios each edition of a sleeve is for (D89) | yes |
| `sleeveRepo.py` | The sleeve library: SQLite at `SCENARIO_SLEEVES_DB`, schema v3 (editions, D89), seeded once from `SCENARIO_SLEEVES_SEED`, append-only history, soft delete, migration | yes |
| `sleeveTools.py` | CLI: census, export, import, history, archived, activity; the catalogue's export, import and history (D165) | operations |
| `seedFiles.py` | The seed files (D295): writes the repository as the files a new install is filled from, and loads `repositorySettings.json` into a new repository first | yes - every new repository, and the console's Write seed files |
| `products.py` | The product catalogue in the repository (schema 7, D165): loaded once from `SCENARIO_PRODUCTS_SOURCE`, then edited in the console or imported; every write a revision; served in memory against the file's stamp | yes |
| `fees.py` | The fee framework from `fees.json`: tiers, groups, levels, `managementFee`, the custom level and its bounds (D96) - priced from the card in force | yes |
| `feeCard.py` | The fee card in the repository (D166): loaded once from `SCENARIO_FEES_SOURCE`, edited on the Fees tab or imported; every version kept; checks, history, restore, export | yes |
| `repositoryFeed.py` | The Activity tab's feed across sleeves, products, the fee card, the overlay rules and the split (D167) | yes |
| `feeTools.py` | CLI: census, diff, accept (now with `--note`, saving a version), export | operations |
| `advisors.py` | Primary PWA directory from the packaged `advisors.xlsx` (no override) | yes |
| `assetEstimates.py` | Per-asset long-term estimates for the assumptions sheet: store copy, else packaged, `SCENARIO_ASSET_ESTIMATES` overrides | yes |
| `sheetDoc.py` | The report as data (D119): the four sheets built as `SheetDoc`s — values, number formats, neutral styles — plus `renderNumber` and `paginate` (D120), and the house faces (`houseFaces`, D125). Imports no file format | yes |
| `workbook.py` | The Excel renderer (D119): `_renderDoc` transcribes the Docs onto openpyxl sheets `portfolios`, `risk_dashboard`, `assumptions`, `Implementation`, plus the Excel-only extras — the doughnuts on a hidden `chartData`, sheet protection under `SHEET_PASSWORD` (D98, D104), print setup, `dc:identifier`; `buildImplementationRows` | yes |
| `pptWriter.py` | The PowerPoint deck (D121–D125): `planDeck` decides every slide and fits every table to its box, `writeDeck` draws it, embeds the house faces and locks the file (a password to modify and Mark as Final). Imports python-pptx; loaded on the first export | **yes — every export** |
| `houseFonts.py` | Which house-face files exist, and the Embedded OpenType wrapper that puts them in a deck, with nothing but `struct` (D125) | yes — every export |
| `fontMetrics.py` | Generated: the embedded faces' advance widths and line heights, so the deck's fit needs no fonts on the server (D124, D125). Rebuilt by `service/tools/buildFontMetrics.py` | yes |
| `proposalRegister.py` | Every delivered proposal, SQLite at `SCENARIO_REGISTER_DB`, schema v3 (migrated in place on open), append-only; the workbook **and the deck**, each with its bytes, size and SHA-256 (D123); custom rates (D96); saved views (D116) | yes |
| `accountRequests.py` | Account opening requests (D76): one per proposal, an `accountRequests` table in the register's own file, append-only; placeholder option lists | yes |
| `bake.py` | The store layout every reader uses (`manifest.json`, `<CCY>_<Hedging>.json`, `assetEstimates.json`; `storeDir()` reads `SCENARIO_BAKED_DIR`), `--census`, and a bake from the fixtures port for tests. A real bake is produced in epsilon-phi and delivered (D126) | store layout at runtime; the CLI offline |
| `__init__.py` | Package docstring (its module list is stale — ignore it) | — |

Data files inside the package: `advisors.xlsx` (24 rows), `fees.json` (which also names the custom
level, D96), `feeRates.csv` (180 cells, placeholder), `assetEstimates.json` (the packaged fallback for
the assumptions sheet). And `fonts/`: `GSSans-Regular`, `-Bold`, `-Light` and
`GSSansCondensed-Regular`, `-Bold`, all `.ttf`, generated from the page's own woff2 files by
`service/tools/buildOfficeFonts.py` (D125). They are read at every export, to embed in the deck, and
they are the files to install on a desktop so Excel shows the workbook in its faces.

### 3.3 The endpoint block — `service/cyrus_pmg/pmgService/dashboardRouter.py` (INSERT)

942 lines; the block is lines 49–941. Anatomy (line numbers as at D125):

- lines 22–45: imports — `io`, `json`, `zipfile` (the export's zip, D123), `fastapi` (`APIRouter, Body, Depends, Request, Response`, `JSONResponse`),
  `cyrus_pmg.pmgService.core.accessControl` (`isAdmin, requireAdmin, requireAuth`
  — one line, retargeted at `pmgEntitlement` on the host, §9.2), and
  `cyrus_pmg.pmgService.scenario.*`;
- line 47: `router = APIRouter(dependencies=[Depends(requireAuth)])` — **the host already has this
  line; do not insert it**;
- inside the block: the `_XLSX`, `_PPTX` and `_ZIP` media types; the `getScenarioPort()` warm-up at
  import, exceptions swallowed and reported per request;
- helpers `_validationError`, `_notFound`, `_analyticsError`, `_includeFees`, `_scenarioPayload`,
  `_feedFilters`, `_csv`, `_registerFilters`, `_baseKeyFrom`, `_UID_HINT`, and `_assembleExport` —
  the validation and the implemented model both export formats share (D122);
- 32 handlers (§11.1). All sync `def` on purpose: FastAPI runs them in the threadpool.

The router reads no environment and opens no file itself (Verified); everything goes through the
package.

### 3.4 The stand-ins — mirror the host, NOT shipped

| Mirror file | The host already has |
|---|---|
| `service/cyrus_pmg/dashboard/dashboardFrontend.py` | Its own gate, routes and proxy. Only the §10.2 route is new. The mirror's `/_dev_login` is a GSSSO stand-in and must not be ported. |
| `service/cyrus_pmg/dashboard/dashboardConfig.py`, `index.html` | Its own (plus the §10.3 nav link). |
| `service/cyrus_pmg/dashboard/static/js/accessGate.js`, `globals.js` | Its own shared modules (Audit §3). |
| `service/cyrus_pmg/pmgService/isgPMGService.py`, `config.py` | Its own app and settings. The mirror's exception handlers document the error contract the host must already meet (§13.3). |
| `service/cyrus_pmg/pmgService/core/accessControl.py` | Its own auth module. Three names must be added to it (§9.2). |
| `service/start_dashboard.sh`, `stop_dashboard.sh`, `dashboard.env.defaults` | Its own launcher trio; the env defaults are the reference for §11.4. |
| `service/tests/`, `service/var/`, `service/weo_2026_1.csv` | Not shipped (§14, §11.3; the CSV is an empty artefact of the IMF WEO download, git-ignored). |

### 3.5 Development-side material — NOT shipped

`generator/` (the page's source), `service/tools/` (`buildOfficeFonts.py` and `buildFontMetrics.py`,
which rebuild `scenario/fonts/` and `fontMetrics.py` and need fontTools and brotli — rerun only when
the page's fonts change, D125), `proposals/` (design studies, and the PowerPoint export plan the
deck was built to), `backend/` (the original hand-off `scenario_port.py` and
`portfolio_weights.py`), `saaSource/`, `productSource/`, `sleeveSource/` (stand-in extracts — the
**contents** are delivered as data, §11.5), `spec.html`, `DECISIONS.md`, `archive/BRIEF.md`, the design
studies (`archive/*.html`), `service/DEVIATIONS.md`, `service/PERFORMANCE.md`.

### 3.6 Where the package's defaults resolve — and why that matters

Every data path in the package is `os.getenv(...) or <default relative to the module>`. Resolved
against the package directory (Verified at runtime):

| Setting | Default resolves to | In the host that would be |
|---|---|---|
| `SCENARIO_SAA_SOURCE` | `../../../../saaSource/saaPortfolios.csv` | `isg-cyrus-pmg/saaSource/…` — **does not exist** |
| `SCENARIO_PRODUCTS_SOURCE` | `../../../../productSource/products.csv` | `isg-cyrus-pmg/productSource/…` — **does not exist** |
| `SCENARIO_SLEEVES_SEED` | `../../../../sleeveSource/sleeves.csv` | `isg-cyrus-pmg/sleeveSource/…` — **does not exist** |
| `SCENARIO_SLEEVES_DB` | `../../../var/sleeves.db` | `isg-cyrus-pmg/src/var/sleeves.db` — inside the source tree |
| `SCENARIO_REGISTER_DB` | `../../../var/proposals.db` | `isg-cyrus-pmg/src/var/proposals.db` — inside the source tree |
| `SCENARIO_BAKED_DIR` | `../../../var/baked` | `isg-cyrus-pmg/src/var/baked` — inside the source tree |
| `SCENARIO_STORE_DIR` | `$TMPDIR/pmg_proposal_scenarios` | the system temp directory — lossy |
| `SCENARIO_FEES_SOURCE` | `feeRates.csv` beside `fees.py` | travels with the package (placeholder) |
| `SCENARIO_ASSET_ESTIMATES` | `<bake store>/assetEstimates.json`, else the packaged copy | travels with the package |
| advisors | `advisors.xlsx` beside `advisors.py` — no override | travels with the package (stub) |

So in the host the first three variables are **mandatory** (the package fails at first read
without them — `universe.py` raises on a missing extract, `products.py` raises `BadCatalogue`,
`sleeveRepo` cannot seed) and the next four must be set to durable, writable locations outside
`src/`. This is the single largest correction to the previous guide.

---

## 4. The Poros integration point

### 4.0 What the real host files settle

Six actual Poros files are in the repository at `poros-files/`, supplied 2026-09-05:
`pmgEntitlement.py`, `dashboardRouter.py`, `dashboardFrontend.py`, `exceptionHandlers.py`,
`config.py`, `dashboard.env.defaults`. They are transcriptions with marked gaps, but they are
source rather than description, and they **replace `HOST_AUDIT.md` wherever the two differ**.
Everything in this section is Verified against them unless it says otherwise.

**Confirmed compatible — the port's structural assumptions all hold:**

| Assumption | Evidence |
|---|---|
| `dashboardRouter.py` exposes a module-level `router` | `router = APIRouter(dependencies=[Depends(requireAuth)])` — byte-identical to this mirror's line 41 |
| The proxy rewrites `/api/<x>` → `/api/v1/<x>` | `dashboardFrontend.proxy_api`: `f'{_get_backend_url()}/api/v1/{path}'`, `timeout=300`, `allow_redirects=False`, 502/504 |
| The proxy forwards the identity | it copies every header except `host`/`connection`/`transfer-encoding`, so the GSSSO cookie travels |
| The proxy passes a binary download and its headers | `Response(resp.content, …)`, and every response header bar `connection`/`transfer-encoding`/`content-encoding`/`content-length` — so the export's zip, `Content-Disposition`, `X-Proposal-Id` and the register's `X-Deck-SHA256` arrive intact (D123) |
| One hand-written route per page folder | eleven of them, all `send_from_directory(os.path.join(DASHBOARD_DIR, '<page>'), filename)` |
| `_PUBLIC_PATHS` | `/health`, `/favicon.ico`, `/_access_denied`, `/api/whoami`, `/static/css/`, `/static/js/accessGate.js` — the mirror's list exactly |
| `/api/whoami` exists and is public | on a separate `publicRouter`; returns `{success, kerberos, allowed, role, canView, canModify, canPost, env, …}` and adds `loginUrl` when there is no identity |
| `getKerberosFromFastApiRequest`, `isAllowed`, `getAllowlist`, `buildLoginUrl` | all called by the host's own `whoami` |
| `requireAuth` **and** `requireEditor` both exist | `pmgEntitlement` back-compat shims: `requireAuth = requirePmgApiView`, `requireEditor = requirePmgApiModify` |
| `PMG_SVC_` settings prefix | `config.py` `env_prefix`; no collision with `SCENARIO_*` or `PMG_ALLOWED_KERBEROS` |
| Ports 8001 / 8002 / 8003 | `dashboard.env.defaults` — the 8088 in an earlier screenshot was wrong |

**The auth module is split across two files, not one.** The block's single import line must become
two:

| Name | Lives in | Status |
|---|---|---|
| `getKerberosFromFastApiRequest`, `isAllowed`, `getAllowlist`, `buildLoginUrl`, `requireAllowlistedUser` | `pmgService/core/accessControl.py` | exists |
| `requireAuth`, `requireEditor`, `requirePoster`, `can`, `hasRole`, `PmgEntitlement` | `pmgService/core/pmgEntitlement.py` | exists |
| `requireAdmin`, `isAdmin` | **neither** | must be written — §9.2 |

**Poros has a three-role entitlement model**, not the one role the mirror stubs. Roles `ISGAdmin`,
`PMGEditor`, `PMGViewer`; resources `pmgui`, `pmgapi`, `optimizationapi`; actions `view`, `modify`,
`post`. `requireAuth` is `pmgapi:view` (all three roles), `requireEditor` is `pmgapi:modify`
(ISGAdmin and PMGEditor). Two consequences:

- **`post` is PMGEditor-only — ISGAdmin does not have it**, per the policy table. So there is no
  `resource:action` that isolates an administrator, and `requireAdmin` has to test role membership
  (`hasRole(userData, 'ISGAdmin')`) rather than a permission.
- **In PROD the allowlist alone grants only `view`** — and that is all the proposal flow asks (D77).
  Every `/scenario` route outside the repository inherits the router-level `requireAuth`; nothing
  a PWA does needs `modify`. Enrolling PWAs in `PMGEditor` would have been wrong anyway: that role
  carries `modify` and `post` on every Poros resource, not just this tool. The repository is
  `ISGAdmin` membership, resolved by `pmgEntitlement` (§9.2).

**Two incompatibilities were found and fixed on this side** (§9.2, §13.3): the host's auth
dependencies return a `UserData` object where this block bound a string, and the host's
`PmgAppException` puts the HTTP status phrase in `error` with the message in `detail`, the
opposite way round from this block's own errors.

**The mount is `/api/v1`, and the docstring that says otherwise is stale.** It reads: "The router
is mounted under `/api/v1/dashboard` by the optimizationService application, so every route path
below maps 1-to-1 with the old Flask `/api/<path>` pattern" — dated 2026-04-29, at the migration.
Both halves are wrong now, and the sentence contradicts itself: a `/dashboard` prefix is precisely
what breaks the 1-to-1 mapping it claims to produce, putting every path one segment out. It also
credits optimizationService, which runs on 8003 and which the proxy never contacts.

Everything executable says `/api/v1`:

| Source | Says |
|---|---|
| `dashboardFrontend.py:384` | `backend_url = f'{_get_backend_url()}/api/v1/{path}'` |
| `dashboardFrontend.py:153-156` | `_get_backend_url()` reads **pmgService**'s config → 8002, not optimizationService's 8003 |
| `dashboardFrontend.py:444` | the startup banner prints `Backend API : http://127.0.0.1:{port}/api/v1/` |
| `HOST_AUDIT.md` §8.6 | traces a real endpoint end to end: `/api/preferred-product-lists` → **`/api/v1/preferred-product-lists` (dashboardRouter.py)** |
| `HOST_AUDIT.md` §4 | the router is `include_router`-ed by **`isgPMGService.py`**, lines 30-34 |
| `HOST_AUDIT.md` §13 | "the proxy converts `/api/<x>` to `/api/v1/<x>` … which is what `dashboardRouter` does" |

And the arithmetic is decisive: the proxy builds exactly one URL, and a `/api/v1/dashboard` mount
404s it — for the host's *own* endpoints, not only ours. That dashboard is in production use, so
the mount cannot be `/api/v1/dashboard`.

**So §11.1's thirty-seven paths are correct as written** and nothing shifts. §18 keeps a one-line
confirmation, because this is inference from the proxy plus the audit rather than from reading
`isgPMGService.py`, which is the one host file still missing.

### 4.1 What the audit establishes (unchanged by the above)

Audit, unless marked otherwise:

- The dashboard is static page folders under `isg-cyrus-pmg/src/cyrus_pmg/dashboard/`, one Flask
  `@app.route('/<page>/<path:filename>')` per folder served with `send_from_directory` (Audit §7.1), a
  hard-coded nav `<a>` in `index.html` (Audit §7.2), and a `before_request` kerberos allowlist gate (Audit §7.3)
  whose public paths are `/health`, `/favicon.ico`, `/_access_denied`, `/api/whoami`, `/static/css/*`
  and `/static/js/accessGate.js`.
- The proxy is one wildcard route: `/api/<path>` → `http://…:PMG_SVC_PORT/api/v1/<path>`,
  `timeout=300`, `allow_redirects=False`, 502 on `ConnectionError`, 504 on `Timeout` (§4, §13).
- The backend is FastAPI: `pmgService/isgPMGService.py` mounts `pmgService/dashboardRouter.py`
  under `/api/v1` (§4); handlers are `mixedCase`; the router carries `Depends(requireAuth)` and
  the repository takes `Depends(requireAdmin)` and the proposal flow inherits `requireAuth` (D77) (§9, §12 step 7).
- Shared JS: `accessGate.js` probes `/api/whoami` and paints a badge or overlay; `globals.js` sets
  `window.API_BASE` (§3, §9). No module system; script order matters (§11).
- Auth module: `pmgService/core/accessControl.py` with `getKerberosFromFlaskRequest`, `isAllowed`,
  `buildLoginUrl`, `requireAuth`, `requireEditor` (§9, §11) and the allowlist in
  `PMG_ALLOWED_KERBEROS` (Audit §5.5).
- Ports: `FRONTEND_PORT` 8001, `PMG_SVC_PORT` **8002**, `OPT_SVC_PORT` 8003 (Verified:
  `poros-files/dashboard.env.defaults`). `PMG_SVC_WORKERS` defaults to **2** in that file, though
  `config.py`'s own fallback is 4 — so at least two workers, four if the env file is not sourced.
- Dependencies named: Flask 2.2.5, requests, FastAPI, uvicorn, pydantic-settings, sqlalchemy, the
  Sybase driver (Audit §5.1). **openpyxl and pandas are not named** (this guide, §12).
- Deployment: GitLab CI zips `src/cyrus_pmg/**`, `scripts/**`, `resources/**`; distributed by the
  internal `gns` system; no containers; env vars are the only configuration (§6).
- The dashboard package has no tests (§10).

The Proposal Tool was built to this shape and runs in a mirror of it (`service/`), so the
integration point is: **one page folder, one route, one nav link, one router insert, one package,
three auth names, configuration.**

---

## 5. Prerequisites and pre-port checks

Run these in this repository, at the commit you are porting, before copying anything.

```bash
cd proposal-tool

# 1. The page is freshly generated and both copies agree
python3 generator/build_styles.py
diff -rq proposalTool service/cyrus_pmg/dashboard/proposalTool && echo IDENTICAL

# 2. The suite is green (391 passed, 4 skipped at D125; the 4 need a live database)
cd service && PYTHONPATH=. python3 -m pytest tests -q

# 3. The extracts parse and the stores are consistent
PYTHONPATH=. python3 -m cyrus_pmg.pmgService.scenario.bake --census        # 0 unparsed, no unknown tickers
PYTHONPATH=. python3 -m cyrus_pmg.pmgService.scenario.sleeveTools --census # no broken sleeves, no orphans
PYTHONPATH=. python3 -m cyrus_pmg.pmgService.scenario.feeTools --census    # note: 0.0-placeholder

# 4. The bake you will deliver is complete
python3 -c "import json; m=json.load(open('var/baked/manifest.json')); print(m['portfoliosBaked'], m['currencies'], m['currencySubstitutions'])"
# expected at 9f4dc50: 688 ['CHF','EUR','GBP','USD'] {'GBP':'USD','CHF':'USD','EUR':'USD'}

# 5. Only if generator/fonts/ changed: rebuild the Office fonts and the deck's metrics, and commit
#    both (needs fontTools and brotli; both tools write the same bytes when nothing changed)
python3 tools/buildOfficeFonts.py && python3 tools/buildFontMetrics.py
```

Also confirm before starting (Unverifiable here — §18): the host's Python version and whether
`openpyxl`, `pandas` and `python-pptx` are installed, or installable from the firm's package index; that `pmgEntitlement.py` still exports `requireAuth`,
`hasRole`, `ROLE_ADMIN` and `UserData` (§9.2 builds on them); that the
host backend answers `/api/v1/whoami`; where extracts and stores may live on the deployed box.

---

## 6. Inventory — copy, adapt, reimplement, exclude

### COPY (verbatim, no edits)

| What | To |
|---|---|
| `proposalTool/` (html, css, js, fonts) | `isg-cyrus-pmg/src/cyrus_pmg/dashboard/proposalTool/` |
| `service/cyrus_pmg/pmgService/scenario/` (31 modules incl. `__init__.py` + `advisors.xlsx`, `fees.json`, `feeRates.csv`, `assetEstimates.json` + `fonts/`, five `.ttf`) — on an update, keep the host's own `fees.json` and `advisors.xlsx` if they were changed there (§0A) | `isg-cyrus-pmg/src/cyrus_pmg/pmgService/scenario/` |
| The bake store: `service/var/baked/` (16 slices, `manifest.json`, `assetEstimates.json`, ~3.0 MB) | a durable directory named by `SCENARIO_BAKED_DIR` |
| The extracts: `saaSource/saaPortfolios.csv`, `productSource/products.csv`, `sleeveSource/sleeves.csv` | durable locations named by `SCENARIO_SAA_SOURCE`, `SCENARIO_PRODUCTS_SOURCE`, `SCENARIO_SLEEVES_SEED` (until the real deliveries replace them) |

### INSERT (a block added to an existing host file, in its final form)

| Block | Into |
|---|---|
| The endpoint block of `service/cyrus_pmg/pmgService/dashboardRouter.py`, **and the import lines above its markers** (§9.1) | the host's `pmgService/dashboardRouter.py` |
| `serve_proposal_tool` route (§10.2) | the host's `dashboard/dashboardFrontend.py` |
| The nav link (§10.3) | the host's `dashboard/index.html` |
| `isAdmin`, `requireAdmin` (§9.2) | the host's `pmgService/core/pmgEntitlement.py` |
| The twenty settings of §11.4 | the host's `dashboard/dashboard.env.defaults` (or wherever it keeps them) |

### ADAPT (the host's own facility, exercised through an existing seam — no package edit)

| What | How |
|---|---|
| Identity | The host's GSSSO session replaces the mirror's `kerberos` cookie / `X-Kerberos` header, inside the host's own `accessControl` — the package never reads identity. |
| Admin list | On the host `isAdmin` is membership of `ISGAdmin`, resolved by `pmgEntitlement` (§9.2); only the mirror reads `PMG_ADMIN_KERBEROS`. |
| Log destination | The host's launcher redirects each process to its own log (Audit §9); the package logs nothing of its own (§13.4). |

### REIMPLEMENT later, behind an unchanged function (a code change — not part of the port)

| What | Where | Why it is code, not config |
|---|---|---|
| The advisor directory | `advisors.py`: `searchAdvisors(query, limit=20)`, `advisorExists(display)` | Reads the packaged `advisors.xlsx`; there is no environment override (finding F7 in `archive/dataSources.html`). |
| Hedge ratios, the context window, the policy constants | `portfolio_weights.py` (`HEDGE_RATIOS_BY_OPTION`, `CONTEXT_START_DATE`, `CONTEXT_END_DATE`), `rules.py` (`MANDATE_FLOOR`, `TACTICAL_TILT_PCT`, `VOL_PREMIUM_SHARE`, …; the implementation types and the allocations each offers are an admin's since D241, Models > Implementation Types) | Business decisions expressed as constants; they need sign-off, then a code change and — for the first group — a re-bake. |
| The import-time pandas frames in `portfolio_weights.py` | lines 1257–1258 | Optional: removing the import-time build would drop pandas from the request path (§12). Not required for the port. |

### EXCLUDE

Everything in §3.4 and §3.5; `service/var/log`, `service/var/run`, `service/var/*.bak*`;
**`service/var/sleeves.db` and `service/var/proposals.db`** — the developer's own sleeve library and
proposal register, which the host must never inherit (it seeds its own library from the extract, and
a register starts empty); `.DS_Store` files; `service/weo_2026_1.csv`; the mirror's `/_dev_login`.

---

## 7. Source → target mapping

| Source (this repo) | Target (host) | Action |
|---|---|---|
| `proposalTool/proposalTool.html` | `src/cyrus_pmg/dashboard/proposalTool/proposalTool.html` | COPY |
| `proposalTool/static/css/proposalTool.css` | `…/proposalTool/static/css/proposalTool.css` | COPY |
| `proposalTool/static/js/*.js` (7) | `…/proposalTool/static/js/` | COPY |
| `proposalTool/static/fonts/*.woff2` (5) | `…/proposalTool/static/fonts/` | COPY |
| `service/cyrus_pmg/pmgService/scenario/*.py` (31) | `src/cyrus_pmg/pmgService/scenario/` | COPY |
| `service/cyrus_pmg/pmgService/scenario/fonts/*.ttf` (5) | `src/cyrus_pmg/pmgService/scenario/fonts/` | COPY |
| `service/cyrus_pmg/pmgService/scenario/{advisors.xlsx,fees.json,feeRates.csv,assetEstimates.json}` | same | COPY |
| `service/cyrus_pmg/pmgService/dashboardRouter.py` lines 22–45 (imports, merged with the host's), 49–941 (the block, marker to marker) | appended to `src/cyrus_pmg/pmgService/dashboardRouter.py` | INSERT |
| `isAdmin` / `requireAdmin` as written in §9.2 | `src/cyrus_pmg/pmgService/core/pmgEntitlement.py` | INSERT — the rest of the mirror's `accessControl.py` is a stand-in and is not copied |
| `service/cyrus_pmg/dashboard/dashboardFrontend.py` lines 165–168 | `src/cyrus_pmg/dashboard/dashboardFrontend.py` | INSERT |
| `service/cyrus_pmg/dashboard/index.html` lines 14–19 | `src/cyrus_pmg/dashboard/index.html` header block | INSERT |
| `service/dashboard.env.defaults` (the `SCENARIO_*` lines) | the host's `dashboard.env.defaults` | CONFIG |
| `service/var/baked/` | `$SCENARIO_BAKED_DIR` | DATA delivery |
| `saaSource/saaPortfolios.csv` | `$SCENARIO_SAA_SOURCE` | DATA delivery (stand-in until the real extract) |
| `productSource/products.csv` | `$SCENARIO_PRODUCTS_SOURCE` | DATA delivery (stand-in) |
| `sleeveSource/sleeves.csv` | `$SCENARIO_SLEEVES_SEED` | DATA delivery (seed, read once) |
| `service/cyrus_pmg/dashboard/{dashboardFrontend,dashboardConfig}.py`, `index.html`, `static/js/*` | — | STAND-IN, not copied |
| `service/cyrus_pmg/pmgService/{isgPMGService,config}.py`, `core/accessControl.py` | — | STAND-IN, not copied |
| `service/tests/`, `service/tools/`, `generator/`, `backend/`, `proposals/`, docs | — | dev side only |

---

## 8. Migration procedure

Do the steps in order; each has a check.

**Step 0 — Freeze the commit.** Note this repository's commit (`git rev-parse --short HEAD`), run §5,
and take the bake manifest's `updatedAt` and `source.modified` — they are what §15 checks the
running host against.

**Step 1 — Dependencies.** Confirm or add `openpyxl`, `pandas` and `python-pptx` to the host's
requirements (§12). Confirm the host's Python is ≥ 3.8 (the only version this code is proven on is 3.8.20).

**Step 2 — The auth module (do this before anything else touches the host).** Establish what
add `isAdmin` and `requireAdmin` to `pmgService/core/pmgEntitlement.py` (§9.2 gives the code)
and retarget the block's one auth import at that module. Check, in the host's virtualenv:

```bash
python -c "from cyrus_pmg.pmgService.core.pmgEntitlement import (
    isAdmin, requireAdmin, requireAuth); print('all three resolve')"
```

**Step 3 — Copy the package.**

```bash
cp -r proposal-tool/service/cyrus_pmg/pmgService/scenario  isg-cyrus-pmg/src/cyrus_pmg/pmgService/
```

Check: `python -c "import cyrus_pmg.pmgService.scenario.registry"` succeeds with `PYTHONPATH`
including `isg-cyrus-pmg/src`, and so does `python -c "import cyrus_pmg.pmgService.scenario.pptWriter"`
— the one module that needs python-pptx, which the service otherwise loads only at the first export. (Nothing is read yet: the extracts are read on first use.)

**Step 4 — Insert the endpoint block** (§9.1). Check: `python -c "from cyrus_pmg.pmgService.dashboardRouter
import router; print(len([r for r in router.routes if r.path.startswith('/scenario')]))"` prints
`37`. This check passes **before** any data is delivered: the package reads nothing at import
(D86). It did once, which made this step fail with a `FileNotFoundError` for the SAA extract until
Step 5 had been done first.

**Step 5 — Deliver the data.** Place the three extracts and the bake store on durable storage
outside `src/`; create the directories for the sleeve database, the register and the scenario
store. Set the §11.4 variables. Check (with the variables exported):

```bash
python -m cyrus_pmg.pmgService.scenario.bake --census            # 172 portfolios, 0 unparsed
python -m cyrus_pmg.pmgService.scenario.sleeveTools --census     # seeds the sleeve db on first run
python -m cyrus_pmg.pmgService.scenario.feeTools --census
```

**Step 6 — Copy the page folder and register it** (§10). Check: the four `curl`s in §10.6.

**Step 7 — Start, then walk the flow** (§15). Run the acceptance list as an allowlisted user and
as an admin.

**Step 8 — Operations.** Schedule the register backup (§16.3), the weekly sleeve export and
census, and decide which PERMIT role maintains the sleeve library (§9.2, §17).

---

## 9. Backend integration

### 9.1 The endpoint block

Append to the host's `pmgService/dashboardRouter.py`:

1. The import lines of the mirror file (lines 22–45), **merging** with the host's existing
   `fastapi` imports and **omitting** any name the host's router already imports. Retarget the
   auth line at `pmgEntitlement` (§9.2); the rest are new:

   ```python
   import io
   import json
   import zipfile

   from cyrus_pmg.pmgService.core.pmgEntitlement import (
       isAdmin, requireAdmin, requireAuth)
   from cyrus_pmg.pmgService.scenario import (accountRequests, fees, fundingSplit, overlayRules,
                                              products, proposalRegister, scenarioStore,
                                              sleeveRepo, sleeveRules)
   from cyrus_pmg.pmgService.scenario.registry import getScenarioPort
   from cyrus_pmg.pmgService.scenario.rules import (
       exportFilename, validateBasis, validateCustomFees, validateFeeLevel, validateFeeSchedule,
       validateKey, validateVariant)
   from cyrus_pmg.pmgService.scenario.sleeves import sleeveExists
   from cyrus_pmg.pmgService.scenario.types import (
       AnalyticsError, BasisInput, MandateInput, PortfolioKey, ScenarioNotFound, ValidationError)
   ```

2. **Not** line 41 (`router = APIRouter(...)`) — the host's router object already exists and is
   already `include_router`-ed under `/api/v1` (Audit §4, spec §3.4). The block's decorators bind
   to the host's `router` by name (Unverifiable: that the host's variable is called `router`; Audit
   §12 step 7 shows `@router.get`).

3. Everything between the two marker comments in the mirror file —
   `# ===== TRANSPLANT BLOCK BEGIN` and `# ===== TRANSPLANT BLOCK END` — unchanged: `_XLSX`,
   `_PPTX`, `_ZIP`, the warm-up `try: getScenarioPort() except Exception: pass`, the helpers and the
   32 handlers. The markers exist so the block is copied by its boundaries rather than by line
   numbers — and as a unit, because order matters inside it: `GET /scenario/repository/proposals/views`
   is declared above `/proposals/{proposalId}` or the path parameter would swallow `views` (D116).
   **The imports are outside the markers**, so an update that re-pastes only the block misses any
   import added since; the four added after `718d750` are `io`, `json`, `zipfile` and
   `validateCustomFees`, and a missing one is a `NameError` on the first export or custom-fee save.
   Names the block adds at module level (`_XLSX`, `_PPTX`, `_ZIP`, `_validationError`, `_notFound`,
   `_analyticsError`, `_includeFees`, `_scenarioPayload`, `_feedFilters`, `_csv`, `_registerFilters`,
   `_baseKeyFrom`, `_UID_HINT`, `_assembleExport`)
   collide with nothing in the host file you supplied (it owns `logger`, `router`, `publicRouter`,
   `service`, `_errorResponse`, `_applyNoCacheHeaders`) — re-check against the full file, since
   the copy in `poros-files/` is an excerpt.

Route-level gates are already correct: the whole proposal flow inherits the router's `requireAuth`
— an allowlisted PWA runs it end to end with no PERMIT role (D77) — and the fifteen
`/scenario/repository…` routes carry `Depends(requireAdmin)`
(§11.1; `tests/test_sleeve_repository.py::test_every_repository_route_requires_the_admin_role`
asserts the admin set).

`getScenarioSchema` takes `caller=Depends(requireAuth)` and stamps
`capabilities.canAdmin = isAdmin(caller)` onto the schema — reading the roles the dependency
already resolved, rather than pulling the kerberos back out of the request and asking PERMIT
again.

### 9.2 The auth module — one import, and two functions to write

The block's dependencies now hand handlers a **`UserData`**, the shape
`pmgEntitlement.requireCan` builds, in the mirror as well as on the host. So the whole auth
import is one line from one module:

```python
from cyrus_pmg.pmgService.core.pmgEntitlement import (
    isAdmin, requireAdmin, requireAuth)
```

`requireAuth` (= `requirePmgApiView`) already exists as a back-compat shim; the block no longer
imports `requireEditor` (D77). **Do not insert the mirror's `accessControl.py`** — the host's is richer and
authoritative, and the block no longer imports anything from it.

**`requireAdmin` and `isAdmin` must be written.** Because `post` is a PMGEditor-only privilege in
the policy and ISGAdmin deliberately lacks it, no `resource:action` isolates an administrator; the
test has to be role membership. Add to `pmgEntitlement.py`, after the back-compat shims — it needs
no new imports, since `HTTPStatus`, `Depends`, `logger`, `ROLE_ADMIN`, `hasRole`, `requireAuth`,
`UserData` and `PmgAppException` are all already in that module:

```python
def isAdmin(userData: UserData) -> bool:
    """Whether this caller may maintain the sleeve library."""
    return hasRole(userData, ROLE_ADMIN)


def requireAdmin(userData: UserData = Depends(requireAuth)) -> UserData:
    """Repository console gate. Refuses in requireCan's own shape."""
    if not isAdmin(userData):
        kerberos = getattr(userData, "kerberos", "unknown")
        roles = getattr(userData, "roles", []) or [getattr(userData, "role", "")]
        logger.error("PMG auth: forbidden repository access by '%s' roles=%s", kerberos, roles)
        raise PmgAppException(
            statusCode=HTTPStatus.FORBIDDEN.value,
            reason=(f"Forbidden: user '{kerberos}' with roles {roles} is not "
                    f"a sleeve repository admin."),
        )
    return userData
```

**Which role maintains the library is a PMG decision.** `ROLE_ADMIN` is the natural reading, but
the policy gives `PMGEditor` strictly more — it alone holds `post`. If editors should maintain
sleeves too, it is `hasRole(userData, ROLE_ADMIN, ROLE_EDITOR)`: one argument (§17).

**Verify before Step 4 — this is the one step that can break something already working.** The
block is appended *inside* the host's own `dashboardRouter.py`, so a missing name is not a broken
Proposal Tool but an `ImportError` that takes all 50+ existing dashboard endpoints with it:

```bash
python -c "from cyrus_pmg.pmgService.core.pmgEntitlement import (
    isAdmin, requireAdmin, requireAuth); print('all three resolve')"
```

#### Why the block speaks `UserData`

The handlers bind what the dependency returns, and the two sides once disagreed: the host's
returns an object, the mirror's returned a bare kerberos. Nothing in Poros had noticed, because
its own routers use these purely as gates — `dependencies=[Depends(requireEditor)]` — and never
bind the value. Measured against the host's shape before the mirror was aligned: a `UserData`
reaching the scenario store raised `TypeError: Object of type UserData is not JSON serializable`
on **every scenario created**, and reaching either SQLite store raised `InterfaceError: Error
binding parameter` on **every export and every sleeve save** — while all 254 tests passed.

The mirror's `accessControl.py` now reproduces the host's model: the three roles, three resources
and three actions, the policy table verbatim, `hasRole`/`can`, and a `UserData` carrying the five
attributes `pmgEntitlement` ever reads — `kerberos`, `role`, `roles`, `permissions`,
`actionsAllowed`, each accessed there through `getattr` with a default. The two environment lists
stand in for PERMIT membership: the admin list is `ISGAdmin`, the access list alone is
`PMGViewer` — PROD's own allowlist grant — so the suite proves the proposal flow on the strictest
footing the host ever provides (D77).

**The object stops at the router.** `scenario/` imports nothing outward and has no notion of a
`UserData`; the eight places that record who acted read `caller.kerberos`, because
`sleeveHistory.actor`, `proposals.exportedBy` and `scenario.createdBy` are a kerberos string and
that is what belongs in them permanently.
`tests/test_sleeve_repository.py::test_the_mirror_hands_out_the_shape_the_host_hands_out` asserts
the five attributes, both role helpers, the `post` asymmetry, and that a string is what reaches
the store.

### 9.3 Nothing else changes on the backend

`isgPMGService.py` is untouched (the router is already mounted). `config.py` is untouched:
`SCENARIO_ADAPTER` and the other settings are read with `os.getenv` inside the package, not through
the host's settings object. The mirror's `config.py` docstring says otherwise; it is wrong.

---

## 10. Frontend integration

### 10.1 The folder

```bash
cp -r proposal-tool/proposalTool  isg-cyrus-pmg/src/cyrus_pmg/dashboard/
```

Folder, HTML, CSS and JS all share the name `proposalTool`, the host's page-folder convention
(Audit §11). No edits: the stylesheet and script `href`/`src` are relative; the two shared
includes are absolute at the host's own paths.

### 10.2 The Flask route

In the host's `dashboardFrontend.py`, beside the other per-page routes (Audit §7.1):

```python
@app.route('/proposalTool/<path:filename>')
def serve_proposal_tool(filename):
    """Serve Proposal Tool static files."""
    return send_from_directory(os.path.join(DASHBOARD_DIR, 'proposalTool'), filename)
```

Restart the Flask process — no hot reload for Python (Audit §13).

### 10.3 The nav link

In `index.html`, inside the header flex block, copying the surrounding inline styles verbatim
(Audit §7.2, §8.2):

```html
<a href="/proposalTool/proposalTool.html"
   style="color:white; text-decoration:none; font-size:14px; padding:8px 16px;
          border:1px solid rgba(255,255,255,0.4); border-radius:8px;
          transition:background 0.2s;"
   onmouseover="this.style.background='rgba(255, 255, 255, 0.15)'"
   onmouseout="this.style.background='transparent'">📐 Proposal Tool</a>
```

### 10.4 Conventions followed, and deliberate deviations

Followed (Verified in the built page): `lowerCamelCase` naming throughout; `accessGate.js` first,
then `globals.js`, page script at the end of `<body>`; `'use strict'`; the `API_BASE` guard;
bootstrap on `DOMContentLoaded` with a `readyState` guard; `#alertArea` + `showAlert(kind,
message)`; `body.loginUrl` followed on 401; `credentials: 'same-origin'`; no module system; direct
DOM writes.

Deliberate deviations (agreed in the build; recorded in `service/DEVIATIONS.md`):

| Deviation | Why |
|---|---|
| No `← Back to Dashboard`, no host header block; a fixed left rail | The page is independent of the others. |
| No `onegsTheme.css` / `dashboard.css`; one self-contained stylesheet | Retheming is a separate change (§10.5). |
| No `isgCodeSelector.js` | The page is not schema-scoped. |
| Inline SVG charts, no Chart.js CDN | Self-contained; nothing breaks on a network that blocks `cdn.jsdelivr.net`. |
| Local woff2 fonts via `../fonts/*` | The house faces; resolves identically under the Flask route. |
| Relative `href`/`src` for its own assets | Same URL under the route; the page also opens from disk for review. |

### 10.5 Theme — what a OneGS retheme actually costs

The previous guide said retheming is "a token change, not a hunt through component CSS". Measured
on the built stylesheet: **83 tokens on `:root` and 755 `var(--…)` references, but also 304 literal
hex colours (77 distinct) and 26 `rgb()/rgba()` values outside `:root`** (Verified). A retheme is
therefore a token swap in `generator/themes.py` (`_TOKENS`) **plus** a sweep of the literals in
`generator/{themes,implementation,repository,pickers,build_styles}.py`, then `python3
generator/build_styles.py`, then a contrast re-audit (spec §6.2, §13). Budget it as a change, not a
substitution. It is not part of this port.

### 10.6 Verify

```bash
curl -s  http://localhost:8001/proposalTool/proposalTool.html | head -3
curl -s  http://localhost:8001/proposalTool/static/js/api.js | head -1             # 'use strict';
curl -sI http://localhost:8001/proposalTool/static/fonts/gs-sans-variable.woff2 | head -1
curl -s  http://localhost:8002/health        # the host's PMG_SVC_PORT
```

Unauthenticated, the first two return the host's 302 to login (the mirror: `302 /_dev_login?next=…`).

---

## 11. API, models, persistence and configuration

### 11.1 The HTTP surface (37 routes under `/api/v1`; the page calls `/api/…`)

| Method | Path | Handler | Gate |
|---|---|---|---|
| GET | `/scenario/schema?currency&hedging&mandateSize&variant&topAccountSize` | `getScenarioSchema` | requireAuth |
| GET | `/scenario/fees?tier&topAccountSize&whole&mandateSize&schedule` | `getFeeCard` | requireAuth |
| GET | `/scenario/advisors?q&limit` | `searchAdvisors` | requireAuth |
| GET | `/scenario/sleeves?category&variant&currency&hedging` | `listSleeves` | requireAuth |
| GET | `/scenario/{scenarioId}` | `getScenario` | requireAuth |
| POST | `/scenario` | `createScenario` | requireAuth (router-level; D77) |
| PUT | `/scenario/{scenarioId}` | `updateScenario` — takes `customFees` too (D96) | requireAuth (router-level; D77) |
| POST | `/scenario/{scenarioId}/portfolio` | `resolvePortfolio` | requireAuth (router-level; D77) |
| DELETE | `/scenario/{scenarioId}/portfolio/{portfolioKey:path}` | `removePortfolio` | requireAuth (router-level; D77) |
| POST | `/scenario/{scenarioId}/export` | `exportScenario` — the workbook and the deck, one zip (D123) | requireAuth (router-level; D77) |
| GET | `/scenario/repository` | `getRepository` | requireAdmin |
| POST | `/scenario/repository/sleeves` | `createRepositorySleeve` | requireAdmin |
| PUT | `/scenario/repository/sleeves/{sleeveId}` | `updateRepositorySleeve` | requireAdmin |
| DELETE | `/scenario/repository/sleeves/{sleeveId}` | `deleteRepositorySleeve` | requireAdmin |
| GET | `/scenario/repository/sleeves/{sleeveId}/history` | `getRepositorySleeveHistory` | requireAdmin |
| POST | `/scenario/repository/sleeves/{sleeveId}/restore` | `restoreRepositorySleeve` | requireAdmin |
| POST | `/scenario/repository/sleeves/{sleeveId}/revert` | `revertRepositorySleeve` | requireAdmin |
| POST | `/scenario/repository/sleeves/restore` | `restoreRepositorySleeves` | requireAdmin |
| POST | `/scenario/repository/sleeves/{sleeveId}/editions` | `addRepositoryEdition` | requireAdmin |
| POST | `/scenario/repository/applicability` | `previewApplicability` | requireAdmin |
| GET | `/scenario/repository/activity` | `getRepositoryActivity` | requireAdmin |
| GET | `/scenario/repository/archive.csv` | `exportRepositoryArchive` | requireAdmin |
| GET | `/scenario/repository/activity.csv` | `exportRepositoryActivity` | requireAdmin |
| GET | `/scenario/repository/proposals` | `listRegisterProposals` — also `moved`, `noAccount` (D116) | requireAdmin |
| GET | `/scenario/repository/proposals.csv` | `exportRegisterProposals` — the same filters and views | requireAdmin |
| GET | `/scenario/repository/proposals/views` | `registerViewCounts` — declared above `{proposalId}` (D116) | requireAdmin |
| GET | `/scenario/repository/proposals/{proposalId}` | `getRegisterProposal` | requireAdmin |
| GET | `/scenario/repository/proposals/{proposalId}/workbook` | `downloadRegisterWorkbook` | requireAdmin |
| GET | `/scenario/repository/proposals/{proposalId}/deck` | `downloadRegisterDeck` (D123) | requireAdmin |
| GET | `/scenario/repository/funding` | `getFundingSplit` — the house split, overrides and eligible categories (D148) | requireAdmin |
| PUT | `/scenario/repository/funding` | `saveFundingSplit` — `{scope, destinations, note}` (D148) | requireAdmin |
| POST | `/scenario/repository/funding/remove` | `removeFundingOverride` — `{scope, note}` (D148) | requireAdmin |
| GET | `/scenario/repository/funding/history?scope` | `getFundingHistory` (D148) | requireAdmin |
| POST | `/scenario/repository/funding/revert` | `revertFundingSplit` — `{scope, revision, note}` (D148) | requireAdmin |
| GET | `/scenario/proposals/{proposalId}` | `lookupProposal` | router-level requireAuth (D76) |
| POST | `/scenario/account-requests` | `createAccountRequest` | requireAuth (router-level; D76, D77) |
| GET | `/scenario/account-requests/{requestId}` | `getAccountRequest` | router-level requireAuth (D76) |

Error contract (Verified over HTTP): 422 `{error, field}`; 404 `{error}` ("Scenario … is no
longer available - scenarios are kept for 24 hours"); 502 `{error}` on analytics failure; 401
`{loginUrl}`; 403 `{error}`; a malformed body is 422 `{error: 'Malformed request.'}`. The export
refuses with 422 `field: sleeves` while a category lacks a sleeve, `field: feeSchedule` while fees
are included with no schedule, `field: customFees` while the custom level leaves a fee group in the
model without a rate (D96), and `field: minimumInvestment` while any position is below its product's
minimum (D70). A `PUT` whose custom rate falls outside its row's bounds is 422 `field: customFees`
naming the row. The workbook and the deck pass or fail together: neither format is a way around the
other's gate (D122, D123).

### 11.2 Contracts the page depends on

- **Portfolio key**: `currency|riskLevel|allocationType|excludeRealAssets` (`USD|Moderate|Full|0`;
  an all-equity book `USD|All Equity|NA|NA`); hedging is not in the key. URL-encoded in the DELETE
  path. `types.PortfolioKey`.
- **Mandate validation** (`rules.validateMandate`, `rules.py:519–535`, applied by every adapter's
  `validate_mandate`): top account size > 0; mandate size ≥ `MANDATE_FLOOR` ($5m) and ≤ the top
  account size; **`primaryPwa` must be a display string the advisor directory returns**
  (`advisors.advisorExists`) — a `POST /scenario` with any other name is 422 `field: primaryPwa`.
- **Rehydrate** (`GET /scenario/{id}`): `id, mandate, basis, base, comparisons, variant,
  tacticalTilt, volPremium, sleeves, includeFees, feeSchedule, feeLevel, customFees` (13 keys,
  Verified). `feeLevel` may be `"Custom"` beside the six card levels; `customFees` is
  `{CASP: rate}` / `{RDR: {feeGroup: rate}}` in percent, each rate bounded by its row's Management
  floor and ceiling; the store records who entered them and when (D96).
- **`PortfolioResult`**: `key, keyStr, name, header, categories[{name, weightPct, assets[{reportingName,
  weightPct}]}], metrics{estimatedReturnPct, volatilityPct, sharpe}, stress[{period, nominalPct,
  realPct}], premia[{group, horizon, label, nominalPct, realPct, kind}]`; non-USD payloads also
  carry `analyticsCurrency`.
- **A served sleeve product**: `productId, name, ticker, assetClass, style, vehicle, shareClass,
  source, liquidity, exposureCurrency, productCost, feeGroup, distributionYield,
  minimumInvestment, weight`.
- **Schema**: `options, availability, categories, rules, fees, capabilities{canExport, canEdit,
  canAdmin, user}, dataInfo{adapter, source, dataversion, asOf}`. `fees` also carries `customLevel`
  and `customBounds` (D96); `capabilities.user` is the caller's kerberos, for the landing page's
  admin strip (D106).
- **Export (D123)**: one zip — `Content-Disposition: attachment;
  filename="PMG_Scenario_<CCY>_<Hedging>_<date>_<uid>.zip"`, stored rather than deflated — holding
  exactly two members, `…_<uid>.xlsx` and `…_<uid>.pptx`, and `X-Proposal-Id: <uid>`. `<uid>` is the
  Proposal UID (`pr_` + 12 hex) minted for this delivery and written into both files (the workbook's
  Implementation `A1:B1`, every sheet's print header and `dc:identifier`; the deck's every footer and
  `dc:identifier`), into both names and into the register row — one id in all of them, and the
  register refuses the row if any differ (D75). Both files come from the one implemented model and
  both are recorded before either is returned; neither can be had without the other.
  - *The workbook*: sheets `portfolios, risk_dashboard, assumptions, Implementation` plus a hidden
    `chartData` sheet that feeds five native doughnut charts (D73); every sheet protected under
    `workbook.SHEET_PASSWORD` — values locked, formatting, widths, sorting and filtering open (D98,
    D104); set in GS Sans (D125; the risk dashboard and the Implementation sheet left the condensed
    face in D128 and D132, each column sized to its entries, D130, D132).
  - *The deck*: a cover; the strategic allocation and the risk dashboard — one slide for one or two
    portfolios, a full-width slide each for three or four (D124); the implemented model; the five
    doughnuts; the long-term assumptions. Every table fitted to its slide (D124); the faces embedded
    (D125); locked with a password to modify (the workbook's) and Mark as Final (D123).

  The page reads only `Content-Disposition`; the host's proxy passes every header through (§4.0).
- **The register (D116, D123)**: `GET /scenario/repository/proposals` takes the five filters plus
  `moved=1` and `noAccount=1` (two of the saved views) and returns `{entries, next, total, summary,
  …}` - `summary.mandate` is the one total of the mandates, all in dollars (D183) -, each entry adding `moved`, `accountRequested`, `deckName`, `deckBytes` and `deckSha`;
  `…/proposals/views` returns `{views: {recent, week, mine, moved, noAccount, all}}` as counts;
  `…/{proposalId}/deck` returns the deck byte for byte with `X-Deck-SHA256`, and 404 for a proposal
  delivered before D123.
- **Account opening request (D76)**: `GET /scenario/proposals/{uid}` → `{proposal: {proposalId, scenarioId,
  sequence, exportedAt, exportedBy, createdBy, primaryPwa, topAccountSize, mandateSize, currency, hedging,
  variant, riskLevel, allocationType, excludeRealAssets, tacticalTilt, volPremium, includeFees, feeSchedule,
  feeLevel, workbookName, sleeves[{category, sleeve, revision}]}, requests[...]}`; 422 `field: proposalId` for a
  non-UID, 404 `{error, field: proposalId}` for an unknown one. `POST /scenario/account-requests` with
  `{proposalId, clientName, accountType, bookingCentre, taxResidency, fundingAmount, fundingSource,
  fundingDate (ISO), kycReference?, notes?}` → `{request: {requestId ar_…, proposalId, submittedAt,
  submittedBy, …fields}}`; 422 names the field, including `proposalId` when a request already exists. The
  option lists ride the schema as `options.accountRequest{accountTypes, bookingCentres, fundingSources,
  required, placeholder}`.

### 11.3 Persistence — the four stores the tool owns

| Store | Module | Format | Location | Concurrency | Backup / rollback |
|---|---|---|---|---:|---|
| Scenario state | `scenarioStore.py` | one JSON file per scenario, atomic rename | `SCENARIO_STORE_DIR` | worker-safe (files) | none needed — expires after `SCENARIO_RETENTION_HOURS` (24) |
| Sleeve library | `sleeveRepo.py` | SQLite, schema v3: `sleeves`, `sleeveProducts`, `sleeveRules` (editions, D89), `sleeveHistory`, `meta`; partial unique index on live names; `_migrate` brings an older file to v3 on open (v1→v2 back-fills a `baseline` revision) | `SCENARIO_SLEEVES_DB` | SQLite, `PRAGMA foreign_keys=ON` | dated `sleeveTools --export`; every revision kept; soft delete + restore (D65/D66) |
| Proposal register | `proposalRegister.py` (+ `accountRequests.py`, an `accountRequests` table in the same file, D76) | SQLite, schema v3: `proposals` (the workbook and the deck, each with its blob, size and SHA-256, D123; `customFees`, D96), `proposalSleeves`, `meta`; seven indexes; **append-only by construction** | `SCENARIO_REGISTER_DB` | SQLite | **daily file backup off the host — the only store whose loss is unrecoverable** |
| Baked analytics | `bake.py` / `bakedAdapter.py` | `manifest.json` + one `<CCY>_<Hedging>.json` per slice + `assetEstimates.json` | `SCENARIO_BAKED_DIR` (read-only at runtime) | read-only | keep the previous store directory; swap by rename |

Seeding: the sleeve database is created and seeded from `SCENARIO_SLEEVES_SEED` **once**, the first
time it opens; after that the seed is never read (Verified: `sleeveRepo._seed`, `meta.seededAt`).
Both SQLite stores create their schema on first open; no migration tooling is needed for a fresh
host. **An existing register is brought to v3 in place on first open** (`ALTER TABLE … ADD COLUMN`):
rows delivered earlier keep NULLs — no deck, no custom rates — which is the truth about them. Back the
file up before new code first starts; rolling the code back does not need it restored (§0A.2).

### 11.3.1 Four workers on one set of files

The host launches `isgPMGService` with **four** uvicorn workers (§4.0). All four stores are file-
or SQLite-backed precisely so that is safe; the adapters' in-memory caches are per worker and
recomputable (the baked adapter holds at most the 16 slices it has been asked for, ~3 MB).

Measured on this code with four processes released together (see
`tests/test_sleeve_repository.py::test_four_workers_cold_starting_together_seed_the_library_once`):

| | Result |
|---|---|
| 100 concurrent register writes across 4 processes | 100/100, no `database is locked` |
| 4 processes against an existing sleeve database | all fine |
| 4 processes cold-starting the register | all fine |
| 4 processes cold-starting an **empty** sleeve database | **was broken; fixed at `7fe6463`+** |

That last case was two check-then-act races in `sleeveRepo`, both closed: the `sleeves` table was
created without `IF NOT EXISTS` behind an existence check (three workers in four failed with
`table sleeves already exists`), and the seed itself re-asked "is the library empty?" outside a
write transaction, so two workers could both fill it — the live-name index refused the duplicate
sleeves, but `sleeveHistory` has no such index and ended up with one `seeded` revision per worker.
`_seedOnce` now re-reads under `BEGIN IMMEDIATE`, taking the write lock only when the library looks
empty, which is once in the life of a store.

**Still do this on the host**: create and seed the sleeve database as a deploy step, *before* the
service starts —

```bash
python -m cyrus_pmg.pmgService.scenario.sleeveTools --census
```

It is in §8 Step 5 already; treat it as load-bearing rather than a check. The fix makes a
concurrent cold start correct, but seeding first means the race is never run at all.

### 11.3.2 The filesystem under the SQLite files

Nothing in either store is platform-specific — `sqlite3` is stdlib, paths go through
`os.path.join`, and the scenario store's atomic write is `os.replace`, which is POSIX-native. Two
properties of the *storage* matter more than the operating system:

- **Network filesystems.** SQLite's locking is only as reliable as the filesystem's, and on NFS
  POSIX advisory locking is not reliable — spurious `database is locked`, and corruption in the bad
  case. Four workers sharing one file makes this live. If the durable path is an NFS mount, put the
  proposal register on local disk and ship backups off it, rather than running it from the share.
  If workers could ever be spread across hosts sharing that path, the same applies with more force.
- **The directory must be writable, not just the file** — SQLite creates `-journal` files beside
  the database. Journal mode is the default `delete`, not WAL; at this write volume (one insert per
  export, occasional admin saves) that is comfortable, and WAL would not help on NFS anyway.

**SQLite version floor: 3.8.0**, for the partial unique index (`… WHERE deletedAt = ''`). The
v1→v2 migration also uses `PRAGMA legacy_alter_table`, which needs 3.25.0 — but a fresh host never
runs that path. RHEL 7's system SQLite is 3.7.17 and would fail outright, so check it:

```bash
python -c "import sqlite3; print(sqlite3.sqlite_version)"   # >= 3.8.0
```

### 11.4 Configuration — every variable the package reads

Seventeen variables (D126 removed the live path's three; Verified by grep of `os.getenv` across `service/` and `generator/`). "Required"
means the host must set it; "own" means the host already has its own value.

| Variable | Read in | Default | Host |
|---|---|---|---|
| `SCENARIO_ADAPTER` | `registry.py` | `fixtures` when unset (`dashboard.env.defaults` sets `baked`) | **Required: `baked`** |
| `SCENARIO_BAKED_DIR` | `bake.py` (`storeDir`, used by the adapter and `assetEstimates`) | `<pkg>/../../../var/baked` | **Required** — the delivered store |
| `SCENARIO_SAA_SOURCE` | `universe.py` | `<pkg>/../../../../saaSource/saaPortfolios.csv` | **Required** — read at request time |
| `SCENARIO_PRODUCTS_SOURCE` | `products.py` | `<pkg>/../../../../productSource/products.csv` | **Required** |
| `SCENARIO_SLEEVES_SEED` | `sleeveRepo.py` | `<pkg>/../../../../sleeveSource/sleeves.csv` | **Required** for the first start (read once) |
| `SCENARIO_SLEEVES_RULES` | `sleeveRepo.py` | `sleeveRules.csv` beside the seed | Optional: the editions' rules, read with the seed (D89) |
| `SCENARIO_SLEEVES_DB` | `sleeveRepo.py` | `<pkg>/../../../var/sleeves.db` | **Required** — durable, writable |
| `SCENARIO_REGISTER_DB` | `proposalRegister.py` | `<pkg>/../../../var/proposals.db` | **Required** — durable, writable, backed up |
| `SCENARIO_STORE_DIR` | `scenarioStore.py` | `$TMPDIR/pmg_proposal_scenarios` | **Required** — durable, shared by both workers |
| `SCENARIO_RETENTION_HOURS` | `scenarioStore.py` | `24` | optional (spec open item 8) |
| `SCENARIO_FEES_SOURCE` | `fees.py` | `<pkg>/feeRates.csv` (placeholder) | set when the real card is delivered; change it through `feeTools --accept` |
| `SCENARIO_ASSET_ESTIMATES` | `assetEstimates.py` | the bake store's copy, else `<pkg>/assetEstimates.json` | optional |
| `PMG_ALLOWED_KERBEROS` | `accessControl.py` | `fbarker` in the mirror | own (Audit §5.5) |
| `PMG_ADMIN_KERBEROS` | `accessControl.py` (mirror only) | `fbarker` | not needed — on the host `isAdmin` is membership of `ISGAdmin` (§9.2); nothing in the package reads it |
| `PMG_SVC_PORT`, `PMG_SVC_HOST` | `config.py` (mirror) | 8002 / 127.0.0.1 | own — the host's are **8002 / 0.0.0.0**, under its `PMG_SVC_` pydantic-settings prefix (Verified: `poros-files/config.py`, `dashboard.env.defaults`) |
| `FRONTEND_PORT`, `DASHBOARD_HOST` | `dashboardConfig.py` (mirror) | 8001 / 127.0.0.1 | own |
| `PMG_SVC_WORKERS` | `start_dashboard.sh` (mirror) | 1 | own (the host runs 2) |
| `SCENARIO_FIXTURES_LATENCY_MS`, `SCENARIO_FIXTURES_FAIL`, `SCENARIO_FIXTURES_FAIL_SCHEMA`, `SCENARIO_FIXTURES_FAIL_SLEEVES`, `SCENARIO_FIXTURES_FAIL_EXPORT` | `fixturesAdapter.py` | unset | never in production |

Reference block for the host's `dashboard.env.defaults`, in that file's own idiom — a
`: "${VAR:=default}"` line per setting, then one `export` (Verified: `poros-files/dashboard.env.defaults`).
Adjust the paths:

```bash
# ---- Proposal Tool (PORTING.md §11.4) -----------------------------------------
: "${SCENARIO_ADAPTER:=baked}"
: "${SCENARIO_BAKED_DIR:=/data/pmg/proposalTool/baked}"
: "${SCENARIO_SAA_SOURCE:=/data/pmg/proposalTool/extracts/saaPortfolios.csv}"
: "${SCENARIO_PRODUCTS_SOURCE:=/data/pmg/proposalTool/extracts/products.csv}"
: "${SCENARIO_SLEEVES_SEED:=/data/pmg/proposalTool/extracts/sleeves.csv}"
: "${SCENARIO_SLEEVES_DB:=/data/pmg/proposalTool/sleeves.db}"
: "${SCENARIO_REGISTER_DB:=/data/pmg/proposalTool/proposals.db}"
: "${SCENARIO_STORE_DIR:=/data/pmg/proposalTool/scenarios}"
: "${SCENARIO_RETENTION_HOURS:=24}"
export SCENARIO_ADAPTER SCENARIO_BAKED_DIR SCENARIO_SAA_SOURCE
export SCENARIO_PRODUCTS_SOURCE SCENARIO_SLEEVES_SEED SCENARIO_SLEEVES_DB SCENARIO_REGISTER_DB
export SCENARIO_STORE_DIR SCENARIO_RETENTION_HOURS
```

(`/data/pmg/proposalTool` is illustrative — where writable, durable storage lives on the deployed
host is Unverifiable, §18.)

D90–D125 added no variable, and D126 removed three with the live path — `SCENARIO_BAKED_FALLBACK`,
`SAA_ENGINE_PACKAGE`, `SAA_ENGINE_LIVE`. The password that protects the workbook's sheets and the deck
(`workbook.SHEET_PASSWORD`, D104, D123) is a constant in source on purpose — a convention against
accidental edits, not a secret (§13.5). The deck's fonts and metrics are package files, not
configuration.

### 11.5 The bake is a delivery, not a cache

The store is built where the analytics library and its database exist — **epsilon-phi**, which keeps
the producer: its own copy of `bake.py` with the live adapter and `engine.py` — and shipped here, and
on to the host, as data. This repository holds no way to compute a figure (D126): the committed
`service/var/baked/` **is** the delivery, versioned with the code that reads it. At `9f4dc50`: 16 slices × 43 portfolios = **688
payloads**, four currencies, ~3.0 MB including `assetEstimates.json` and `manifest.json`. GBP, CHF
and EUR were analysed in a USD context (`--analytics-currency USD`) because the development
database carries currency configs for USD and GBP only; the manifest records
`currencySubstitutions` and every non-USD payload is stamped `analyticsCurrency: "USD"` (Verified).

```bash
# in epsilon-phi, on a machine with the analytics library and its database
cd epsilon-phi-core/proposal-tool/service
PYTHONPATH=".:../../src/python" python3 -m cyrus_pmg.pmgService.scenario.bake --census
PYTHONPATH=".:../../src/python" python3 -m cyrus_pmg.pmgService.scenario.bake \
    --all --workers 4 --out var/baked.new --analytics-currency USD
# verify manifest.json: portfoliosBaked, currencies, source.path/modified, unparsedNames == []
# then deliver var/baked.new: into this repository as service/var/baked (commit it with the
# extract it was built from), and to the host as the new SCENARIO_BAKED_DIR
```

Ask epsilon-phi for a new bake when: the SAA extract changes (`bake --census` here first), the
library's `dataversion` moves, the hedge ratios or the context window change, or the payload shape
changes. Neither this repository nor the host bakes. What travels in the package is the consumer's
half of `bake.py` — the layout, the census and a fixtures bake for tests — and nothing on the
request path can compute (Verified by the §14.3 probe and `tests/test_carve_out.py`).

Coverage is exact: an unbaked key is a 422 from the availability check when
the universe does not offer it, and an `AnalyticsError` → 502 with Retry if it is offered but
missing from the store (`test_miss_without_delegate_raises_analytics_error`). Because availability
is derived from the extract at request time (§3.6), **ship the extract and the bake that was built
from it together**; the manifest's `source.modified` is the tie.

---

## 12. Dependencies

Measured in this repository (Python 3.8.20). The host's versions are Unverifiable.

| Package | Here | Needed by | Host status (Audit §5.1) |
|---|---|---|---|
| Python | 3.8.20 | everything (`from __future__ import annotations` throughout) | not stated |
| `fastapi` / `starlette` / `pydantic` | 0.122.0 / 0.44.0 / 2.5.3 | the router: `APIRouter, Body, Depends, Request, Response, JSONResponse` only | present, versions not stated |
| `openpyxl` | 3.0.10, and **3.1.5 verified** | `workbook.py` — `Workbook`, styles, `get_column_letter`, `chart.DoughnutChart`, `chart.Reference`, `chart.series.DataPoint`, `formatting.rule.CellIsRule`; `advisors.py`; the tests | the whole suite, the golden cell-for-cell comparison included, passes unchanged on 3.1.5, so either line is safe; **not named — verify/install** |
| `pandas` | 2.0.3 | `portfolio_weights.py` imports it at module level and builds two frames at import (lines 1257–1258); `universe.py`, `rules.py` and `workbook.py` import that module for `ASSET_METADATA`. Measured: pandas import 0.73 s, then the package 0.37 s | **not named — verify/install** |
| `python-pptx` | 1.0.2 | `pptWriter.py` — the deck. The adapters import it on the first export (D122), so a service that never exports never loads it; but every export needs it, and without it every export fails, the workbook included (D123) | **new since `718d750` — install** |
| `lxml` / `Pillow` / `XlsxWriter` / `typing_extensions` | 4.9.3 / 10.4.0 / 3.2.9 / — | python-pptx's own requirements; `pptWriter` also uses `lxml.etree` directly, and XlsxWriter writes each deck chart's embedded data | arrive with python-pptx; lxml and Pillow are binary wheels — check the host's platform has them |
| `fontTools`, `brotli` | 4.57.0 / — | `service/tools/` only — rebuilding the Office fonts and the deck's metrics (D125) | **not** needed on the host |
| `requests`, `flask` | 2.32.3 / 2.2.5 | the host's own proxy and gate, not the package | present |
| `sqlite3` | stdlib, **library ≥ 3.8.0** | the sleeve repository and the proposal register; the partial unique index needs 3.8.0 (§11.3.2) | verify — a stripped Python build without `_sqlite3`, or RHEL 7's 3.7.17, would fail |
| `csv`, `json`, `secrets`, `hashlib`, `tempfile`, `threading` | stdlib | the stores and readers | — |
| `epsilonPhi` (the analytics library), `sklearn`, the database driver | — | **not in this repository** (D126): the bake is produced with them in epsilon-phi and delivered | not needed anywhere the tool runs |

What a baked service actually imports across a complete cycle (schema, create,
resolve, sleeves, export, register, console): `fastapi, starlette, pydantic, openpyxl, anyio, httpx`
plus `pandas, numpy, pyarrow` via `portfolio_weights.py`, plus `pptx, lxml, PIL, xlsxwriter` once an
export runs — and **never `epsilonPhi`** (Verified, §14.3). `requirements.txt` at the root of this
repository pins the floors (`requirements-dev.txt` adds the tests' and the tools'); `openpyxl`,
`pandas` and `python-pptx` are what to add to the host's `requirements.in`.

`node` is needed only to run the JavaScript-mirror tests in this repository (§14).

---

## 13. Authentication, authorisation, error handling, logging

### 13.1 Two tiers, two lists

| Tier | Gate | Source | What it unlocks |
|---|---|---|---|
| PWA | router-level `requireAuth` — `view`, which the allowlist grants in every environment | the access list (`PMG_ALLOWED_KERBEROS` or the host's) | the whole page: schema, fees, advisors, the sleeve *picker*, create/update scenarios, resolve, compare, attach sleeves to a scenario, export, the account opening request |
| Admin | `Depends(requireAdmin)` — `ISGAdmin` on the host | the admin list, a subset of the access list | the repository console: the sleeve library and its editing, the product catalogue, archive, activity, the proposal register |

A PWA never edits the library — attaching a sleeve records a *choice* on their own scenario — and
never sees the catalogue as a list; the products of the sleeves they attach appear in their
proposal's implementation table, which is the proposal. There is no third tier (D77).

`capabilities.canAdmin` on the schema tells the page whether to draw the admin entry points; the
server re-enforces on every admin route (Verified: a non-admin gets 403 and `canAdmin: false`).
The proxy forwards the browser's cookies to FastAPI in the mirror (`cookies=request.cookies`);
the host's proxy must carry whatever its `requireAuth` reads (Unverifiable — Audit's snippet
elides the arguments).

### 13.2 Identity

The package never reads identity. The router gets it from `accessControl` (`Depends`, and
the `caller` its dependency yields) and passes `caller.kerberos` to
`scenarioStore.createScenario(createdBy=…)` and `proposalRegister.record(…)`. Whatever kerberos the
host's entitlement resolves is what the register stores; the `UserData` itself never leaves the
router (§9.2).

### 13.3 The error contract — two shapes, both handled

Settled by `poros-files/exceptionHandlers.py`. The host wraps its own failures as
`PmgAppException`, whose handler emits:

```python
{"error": HTTPStatus(exc.statusCode).phrase,   # "Forbidden" - the STATUS PHRASE
 "detail": exc.reason,                          # the actual message
 "path":   str(request.url)}                    # plus anything in exc.extra
```

That is the opposite way round from this block's own errors, which put the message in `error` and
add `field` (spec 3.5). Reading `error` alone would have shown a caller **"Forbidden"** instead of
the reason. `apiFetch` now prefers a string `detail` and falls back to `error`, which resolves
every shape it can meet — this block's 422s and 404s, `PmgAppException`, the Flask gate's 401/403,
the host's `_errorResponse`, and FastAPI's list-shaped `detail`, which correctly falls through
rather than rendering as `[object Object]`.

Two things that already work and need no change: `PmgAppException.extra` can carry `loginUrl`, and
the Flask gate's 401 body carries it directly — which is what drives the page's GSSSO redirect. And
`redirectUrl` on the exception produces a 302 that the proxy passes through untouched, because
`allow_redirects=False`.

One difference left deliberately alone: the host's `_errorResponse` returns **HTTP 200** with
`{success: false, error}`. This block returns real status codes with its own `JSONResponse`, per
spec 3.5, and does not route through that helper. The page needs the status codes, so this stays as
it is.

### 13.4 Logging and observability

The package writes no log lines and has no metrics hooks (Verified — no `logging` import anywhere
in `scenario/`). Provenance is surfaced instead: `dataInfo` on the schema (adapter, source,
dataversion, bake date), `sleeveRepo.describe()`, `proposalRegister.describe()`,
`products.describeSource()`, `universe.describeSource()`, `fees.deliveryInfo()` on the console
payload, and the CLIs' `--census`. Stdout/stderr go wherever the host's launcher sends each
process (Audit §9). If the host wants request logging for these routes, add it at the app or
router level — not in the package.

### 13.5 Security notes

- `send_from_directory` blocks traversal for the page folder (Audit §13).
- Every write re-validates server-side; the export re-resolves every column and rebuilds the
  implemented model rather than trusting the page (Verified in `exportScenario`).
- The register stores the delivered workbook and deck bytes and a SHA-256 of each; it has no update
  or delete path (`test_the_register_is_append_only_by_construction`).
- The workbook's sheet protection and the deck's password to modify share one password,
  `workbook.SHEET_PASSWORD`, kept in source as a plain constant because it is not a secret: only
  hashes reach the files (Excel's 16-bit sheet hash; an ISO SHA-512 verifier in the deck, 100,000
  rounds), and nothing is encrypted. It makes an edit deliberate rather than accidental; the
  register's stored copies are the record of what was delivered (D98, D104, D123).
- The fee card and the product catalogue are read-only in the service; they change only through
  `feeTools --accept` / a file delivery.
- The `/_dev_login` route, the `kerberos` cookie and the `X-Kerberos` header exist only in the
  mirror's stand-ins and must not reach the host.

---

## 14. Tests and validation

### 14.1 The suite (this repository)

```bash
cd proposal-tool/service && PYTHONPATH=. python3 -m pytest tests -q
# 556 passed, none skipped, in ~4 min (at D159)
```

| File | Tests (collected) | Covers |
|---|---:|---|
| `tests/test_scenario_backend.py` | 188 | rules, availability, rounding, the workbook against the golden files, the JS mirrors (needs `node`), the implementation model, fees, the export path, the library-leak guard |
| `tests/test_sleeve_repository.py` | 76 | the sleeve store, migration, history, archive/activity, the console routes, the admin gate on every `/scenario/repository…` route, `accessControl` semantics, and the four-worker cold start (§11.3.1) |
| `tests/test_proposal_register.py` | 32 | the register end to end, byte-identity of the stored workbook and deck, append-only, the panel's endpoints, the one-UID invariant (D75), the refusal of half a delivery and the schema 2→3 migration (D123), saved views and moved counts (D116) |
| `tests/test_account_requests.py` | 28 | the UID lookup, the request store and its validation, one request per proposal, the gates, the option lists on the schema (D76) |
| `tests/test_baked_adapter.py` | 9 | slice coverage, manifest provenance, no analytics on the read path, a miss refused, export from the payloads, resumable bake |
| `tests/test_sleeve_editions.py` | 24 | editions of a sleeve and their applicability rules (D89) |
| `tests/test_sheet_doc.py` | 12 | the report as data: no file format imported, deterministic builders, `renderNumber`, `paginate` (D119, D120) |
| `tests/test_deck.py` | 15 | the deck cell for cell against its plan, the slide configurations, the fit, the lock, and one export delivering both files over HTTP (D121–D124) |
| `tests/test_house_fonts.py` | 6 | the font files, house faces in production and the library's on the golden path, the embedded faces parsed back byte for byte (D125) |
| `tests/test_carve_out.py` | 4 | D126: no source names the library or a live path, the registry refuses `live`, the adapter has no delegate, and a production cycle against the delivered bake in a fresh interpreter ends with the library absent from `sys.modules` |

`tests/conftest.py` gives every session a throwaway sleeve database and register. The suite is
written against the mirror's stand-ins (the `X-Kerberos` header, `_dev_login`, the packaged
extracts at their default paths), so it is the **pre-port gate**, run at the commit being copied.
It is not shipped to the host and is not expected to run there unmodified.

### 14.2 The golden workbook

`tests/golden/engine_USD_Hedged_2col.{xlsx,results.json,impl.json}` is the reference captured from
the analytics library's own reporting object on 3 September 2026. `test_scenario_backend.py`
rebuilds the three engine-laid sheets from the payloads and compares every cell's value, number
format, font, fill, border, alignment, merge, row height and column width, plus the conditional
rule. **Do not regenerate these files**; they cannot be reproduced once the library is gone. The
comparison runs with `engineParity=True`, which also keeps the library's faces (Calibri, Aptos
Narrow, Grotesque); a delivered workbook is re-set in the house faces (D125, D128, D132), tested
separately in `test_house_fonts.py`.

### 14.3 The portability probe (repeat on the host after Step 5)

Run in a fresh process with the production configuration and throwaway stores. At `9f4dc50` this
completed a full cycle in 2.8 s — schema, create, resolve (6 ms), a cross-currency refusal (422), an
unavailable key (422), rehydrate, sleeves, export at a $5bn mandate (194 ms, 21,624 bytes, five
sheets), a register row whose stored workbook is byte-identical, the $50m export refused on
`minimumInvestment`, the console payload, a non-admin refused — and `epsilonPhi` never entered
`sys.modules`.

```bash
TMP=$(mktemp -d)
SCENARIO_ADAPTER=baked \
SCENARIO_STORE_DIR=$TMP/store SCENARIO_SLEEVES_DB=$TMP/sleeves.db SCENARIO_REGISTER_DB=$TMP/proposals.db \
python3 - <<'EOF'
import sys
from fastapi.testclient import TestClient
from cyrus_pmg.pmgService.isgPMGService import app     # the host's app once ported
c = TestClient(app)
# ... authenticate the way the host's accessControl expects, then:
#   GET /api/v1/scenario/schema, POST /api/v1/scenario, PUT variant, POST portfolio,
#   GET sleeves, PUT sleeves, POST export, GET repository/proposals
assert not any(m.split('.')[0] == 'epsilonPhi' for m in sys.modules)
EOF
```

Since D123 the export in that cycle returns a zip: check it holds exactly one `.xlsx` and one
`.pptx`, both stamped with the `X-Proposal-Id` (`workbook.stampedProposalId` reads either), and that
the register row holds both. Expect ~1.2 s rather than 194 ms — the deck is ~1 s of it — and
~230 KB rather than 22 KB. `pptx` joins `sys.modules`; `epsilonPhi` still must not.

The tests that lock this property here — `tests/test_carve_out.py` (D126), and two older ones:
`test_an_export_imports_no_part_of_the_analytics_library` (a subprocess, asserts `LEAKED []`) and
`test_schema_and_library_need_no_analytics`.

### 14.4 Validating the page

There is no JavaScript test harness. The JS mirrors (`rows()`, `volPremiumCategories`,
`roundWeights`, `roundSharesOneDp`, `resolveFee`, `sleeveCategory`) are proved against their Python
originals by extracting them from `generator/js/*.js` and running them through `node` inside
pytest. Behavioural checks are manual — §15.

---

## 15. Acceptance criteria

All must hold on the host, with the production configuration, before the page is linked from the
nav for users.

**Serving and gate**

1. `GET /proposalTool/proposalTool.html`, each of `…/static/js/*.js`, `…/static/css/proposalTool.css`
   and one font return 200 to an allowlisted user; unauthenticated returns the host's login redirect.
2. `GET /api/whoami` returns the identity; the page shows no sign-in overlay for an allowlisted user.
3. A user not on the access list gets the host's access-denied card; `/api/…` gets 403 `{error}`.

**Data and provenance**

4. The schema's `dataInfo` reads `adapter: "baked"`, `688 portfolios
   baked` (or the delivered count), the four currencies and the bake date you delivered.
5. `availability` is 43 per currency at the current extract; `bake --census` on the host shows the
   delivered extract with 0 unparsed names.
6. `sleeveTools --census` shows the seeded library (102 sleeves at the packaged seed), no broken
   sleeves, no orphans, no fixed category holding two sleeves under one type (D191).
7. The fee card's `delivery.version` is what you accepted (the packaged card reads
   `0.0-placeholder` and the rail says so).

**The flow**

8. Create a scenario, resolve a base and up to three comparisons: each column appears in well
   under a second; a fourth is refused (cap of four).
9. Change variant: sleeve choices clear, on screen and in the store.
10. Attach a sleeve to every category (Private Equity and Other Private Assets take one choice);
    the export card enables; with **Include fees** ticked and no schedule it says so.
10a. Choose **Custom** as the fee level: the fee card opens pinned to this mandate with one input per
    schedule row (CASP) or fee group (RDR); a rate outside its row's Management floor–ceiling is
    refused; a fee group left without a rate leaves its products unpriced and the export refuses
    naming it; once every row is priced, the workbook's header lists each custom rate and *Custom
    Rates Entered By* (D96).
10b. With a base holding private markets (any *Full* or *ex-HFs* book), the Implementation screen
    shows **Show initial allocation** above the table and a note naming the commitment; pressing it
    opens *Initial (%)*, *Initial notional* and *Initial fee* beside their long-term twins under a
    *Long-term / Initial* row, the private band reading *$0, called over time*, both totals 100.00%;
    pressing again closes them; a green rule closes each pair on its right, and scrolled across,
    the Long-term / Initial labels slide under the frozen columns (D146). An *ex-Alts* base shows no button. Reload the page: the private-markets
    sleeve is still chosen (D136).
10c. As an admin, the Repository's **Uncalled Capital Allocation** tab (D149) shows the private-markets funding split: the house
    split at *Investment Grade Fixed Income 33.3333%* and *Public Equity 66.6667%*, revision 1,
    *baseline*. Hedge Funds is offered but disabled (*held by 56 of 112*). Give *PMG ESG* its own
    split — Other Fixed Income 50, Public Equity 50, with a note — and an ESG private-markets book's
    **Show initial allocation** parks the commitment half in each, while a Multi-Asset book still
    parks a third and two thirds; put ESG back on the house split and it follows again (D148).
11. Export refuses with 422 `field: minimumInvestment` when any position is below its product's
    minimum — at the packaged catalogue this happens at every mandate the tool offers (§17); raise
    the mandate in the test to prove the success path.
12. **Download proposal** downloads one `PMG_Scenario_<CCY>_<Hedging>_<date>_<uid>.zip` holding
    `…_<uid>.xlsx` and `…_<uid>.pptx` and nothing else (D123), and the same `<uid>` is both files' last
    token and the new row's id in the console's Proposals tab (D75).
    *The workbook*: sheets `portfolios, risk_dashboard, assumptions, Implementation` (+ hidden
    `chartData`), each protected — values locked, formatting, widths, sorting and filtering allowed,
    `PA55WORD` unprotects (D98, D104); the Implementation sheet's first row reads `Proposal UID` /
    `<uid>`, its table carries twelve columns (ten unpriced) with no Ticker, no Minimum Investment
    (D78) and no Exposure ccy (D134), the Notional straight after the Products (D134) and a Share
    Class beside the Vehicle (D81), every column left-aligned (D143); the Implementation total is exactly
    100.00%; for a book holding private markets an **Initial Allocation** sheet follows it — the
    names, then *Allocation (%)*, *Notional* and *Weighted fee (bp)* each over a teal-headed Initial
    and a Long-term column (no fee pair unpriced), silver rules between the measures (D142), both totals 100.00% and the mandate, the
    preamble naming the *Private Markets Commitment* and what is *Held Until Called*; a book without
    private markets has no such sheet (D136, D141); the doughnut charts render in Excel; the text is GS Sans where it is installed (D125,
    D128, D132).
    *The deck*: PowerPoint asks for the password or offers Read Only, then shows the Marked as Final
    banner (D123); every footer and File › Properties carry the `<uid>`; with one or two portfolios
    the allocation and risk tables share one slide, with three or four each has its own (D124); it
    is set in GS Sans on a machine that has never installed it (embedded, D125); a private-markets
    book's implementation slide is followed by **Implemented Portfolio: Initial Allocation**, the
    Initial Allocation sheet's table, its subheading naming the commitment (D136, D141). No table is set above 9pt; nothing in the
    implementation or assumptions table takes a second line and each has one row height; the
    implementation table spans the slide's width, fees or not; the doughnuts have a half-width
    hole and no labels on their slices (D137, D138), and each legend stacks one entry to a line,
    centred under its ring, each entry with its share, *SMA (39.0%)* (D144, D145).
12a. The landing page has two doors: **Start Here**, and **Open an Account** at the right (D107,
    D109, D110). Open an Account opens a card holding only the Proposal UID box (D111); a UID from a
    delivered proposal grows it into the request — the proposal's terms as a read-only digest, then
    the required fields — and Submit, once they are filled, shows a receipt with an `ar_…` reference
    while the row appears in the register file's `accountRequests` table. A second Submit for the
    same UID is refused (D76).
13. Refresh the page: the scenario rehydrates from `?scenario=<id>` with mandate, basis, columns,
    variant, sleeves and fee settings intact. Both uvicorn workers answer for the same id.
14. Stop the FastAPI process: the page shows the degraded banner within seconds, disables editing
    and export, and recovers on its own when the process returns (D64).

**Admin**

15. As an admin, the rail shows the console links; the console opens with Sleeves, Catalogue,
    Archive, Activity and Proposals; a save appends a revision; a delete archives and restore
    returns it; the Proposals tab opens on its saved views with their counts (D116) and lists the
    export from step 12, whose workbook and deck both download byte-identical (`X-Deck-SHA256`
    matches); the landing page shows an admin the Admin strip (D106).
16. As a non-admin, no console links render and every `/api/scenario/repository…` call is 403.

**Parity**

17. For one scenario, the on-screen implementation table and the workbook's Implementation sheet
    agree line for line (weights, notional, fee bp); the five on-screen doughnuts and the five
    charts agree slice for slice; and every table cell on the deck's slides reads exactly as the
    workbook's cell displays (`renderNumber`, D120, D121).
18. `sys.modules` contains no `epsilonPhi` after the §14.3 cycle on the host.

---

## 16. Rollout and rollback

### 16.1 Rollout

Ship in this order, verifying each: dependencies → auth names → package → router block → data and
configuration → page folder and route → nav link last. Updating an existing port: §0A.2. Until the nav link is added the page is
reachable only by URL, which is a useful soak.

### 16.2 Rollback

| Layer | Rollback |
|---|---|
| The page | Remove the nav link; then the route; then the folder. No state is involved. |
| The router block | Remove the block; `isgPMGService` is untouched. |
| The package | Delete `pmgService/scenario/`; nothing else imports it. |
| The bake | Rename the previous store directory back into place (`SCENARIO_BAKED_DIR`); restart. Seconds. |
| Extracts | Restore the previous file; products reload on mtime, the SAA extract and the fee card are read at import — restart. |
| The sleeve library | Nothing is destroyed: restore from the console's Archive/History, or `sleeveTools --import <dated export> --replace`. |
| The register | **No rollback** — restore the SQLite file from backup. Nothing else can recreate it. Code rolled back to the 10 September port runs against a v3 register unchanged (§0A.2). |
| Scenario state | None needed; 24-hour retention; users re-enter. |

### 16.3 Operating rhythm (from `archive/dataOperations.html`, adapted)

- Daily: back up `$SCENARIO_REGISTER_DB` off the host (`sqlite3 … ".backup …"` or a copy while quiet).
- Weekly: `sleeveTools --census`; a dated `sleeveTools --export`; glance at the console's Activity tab.
- On delivery: fee card → the Fees tab's *Import a file* (or `feeTools --diff`, then `--accept
  --note`), no restart; products → the Catalogue's *Import a file* (or `sleeveTools
  --products-import`), previewed first, no restart; SAA extract → `bake --census`, bake to a new
  directory, verify the manifest, swap, restart. The dependency order is fee card → products →
  sleeves; and extract → bake → store.
- On a library `dataversion` change: re-bake.

---

## 17. Known risks, blockers and unresolved decisions

**Blockers to client use (not to the port):**

- **Placeholder minimums block every export.** The packaged catalogue carries a flat $5,000,000
  `MinimumInvestment` on every SMA and private-market product; a product receives a fraction of its
  category's weight, so at a $50m mandate 8 of 23 positions breach and no proposal exports; even at
  $250m, 10 do (D70, measured). Real minimums in the delivered catalogue clear it with no code
  change. Until then the tool cannot deliver a proposal.
- **Placeholder fee card** (`0.0-placeholder`, flagged on the rail, in the workbook header and in
  the manifest); **placeholder sleeve contents** in all four books (the names are PMG's, D59; the
  products and weights are not); **stand-in SAA weights** (the tickers are real, the allocations
  invented); **stub advisor directory** (24 rows); **placeholder `DistributionYield` and
  `MinimumInvestment`**. Spec open items 17 and 18 stand.
- **Non-USD analytics are USD-context.** GBP, CHF and EUR were baked with `--analytics-currency
  USD`; honest and stamped, but not GBP-context numbers (finding F4).

**Risks in the port:**

| Risk | Severity | Handling |
|---|---|---|
| The package's default paths resolve outside itself (§3.6) | high — the service fails on first read | Set the seven required variables; the §8 checks catch it before start. |
| `pandas`/`openpyxl`/`python-pptx` absent or at incompatible versions on the host | high — without python-pptx **no proposal downloads at all**, since the workbook and deck are one delivery (D123) | Verify before Step 3 (§8 Step 1, §0A.2 step 2); pin the versions proven here as a floor. |
| An update re-pastes the block but not the imports above its markers | medium — a `NameError` on the first export or custom-fee save | §0A.2 step 5; §9.1 lists the full import set. |
| Re-copying the package overwrites a host-accepted `fees.json` or a replaced `advisors.xlsx` | medium — the rail and workbook would claim the placeholder card again | Keep the host's copies (§0A.2 steps 3–4); the new `custom` block is optional. |
| GS Sans not installed on the desks that open workbooks | cosmetic | Excel substitutes; the deck carries its faces. Install from `scenario/fonts/` or the desktop image (D125). |
| ~~The host's `accessControl` names or signatures differ~~ | **closed** | Settled by `poros-files/`: `requireAuth`/`requireEditor` are `pmgEntitlement` shims returning a `UserData`, which the block now expects (§9.2). Only `requireAdmin`/`isAdmin` remain to be written, and Step 2's import check proves it. |
| The host's error contract passes `{"detail": …}` through | medium — the page shows "Request failed (401)" instead of redirecting | §13.3 check; a test request without identity must return `{loginUrl}`. |
| The stores land inside `src/` and get zipped or wiped by deployment | medium | Durable paths outside the tree; the reference block in §11.4. |
| The extract and the bake drift apart (no staleness check at request time, finding F3) | medium | Deliver them together; compare `manifest.source.modified` to the extract on disk at each rollout. |
| Four workers, one set of file stores | low | Designed and now tested for it (§11.3.1); confirm the store paths are shared, not per-worker. |
| The durable path is an NFS mount; SQLite locking is unreliable there | high if it happens | Establish local disk vs network mount (§11.3.2, §18). Register on local disk, backups shipped off. |
| Host SQLite older than 3.8.0 | high | One-line check (§11.3.2); the partial unique index will not compile below it. |
| ~~The host's auth module is `pmgEntitlement`~~ | **closed** | Both modules confirmed; the import splits in two and `requireAdmin` is written (§9.2). |
| ~~`PmgAppException` wraps errors in its own envelope~~ | **closed** | It does; `apiFetch` now reads both shapes (§13.3). |
| ~~In PROD, an allowlisted PWA with no PERMIT role can only read~~ | **closed** | The proposal flow needs only `view` (D77): an allowlisted PWA creates, exports and requests with no PERMIT role, and the repository stays `ISGAdmin`. Proven over HTTP with the mirror on PROD's grant (`tests/test_account_requests.py`). |
| Which role maintains the sleeve library is undecided | medium | `ISGAdmin` is the natural reading, but the policy gives `PMGEditor` strictly more (it alone has `post`). Confirm with PMG (§9.2). |
| ~~The router's docstring claims a `/api/v1/dashboard` mount~~ | **closed** | Stale, dated 2026-04-29 and self-contradictory; every executable source says `/api/v1` and the host's own pages would 404 otherwise (§4.0). |
| Python version older than 3.8 on the host | low | `from __future__ import annotations` needs 3.7+; f-strings and `secrets` need 3.6+; proven only on 3.8.20. |
| Theme mismatch with OneGS | cosmetic | A separate change with a measured cost (§10.5). |
| Retention default of 24 h lands scenarios in `$TMPDIR` | low | `SCENARIO_STORE_DIR` is required. |
| The register grows unbounded (~230 KB per export since the deck is stored beside the workbook, D123) | low | It is the record; back it up daily; budget storage. |

**Unresolved decisions (owner needed):**

- Which currencies to offer, and whether to load GBP/CHF/EUR configs into the library so the bake
  can drop `--analytics-currency` (spec open item 17).
- Scenario retention (open item 8); `dataversion` policy and the re-bake cadence (open item 9).
- Who holds the admin list, and where the host reads it from.
- Whether the advisor directory is swapped for a table before go-live (a code change, §6).
- The OneGS retheme (open items 1 and 2).
- Whether GS Sans and GS Sans Condensed are on the desktop image of everyone who opens a delivered
  workbook (D125); the deck needs nothing.
- Where extracts, stores and the bake live on the deployed host, and who delivers the bake.
- The account opening request (D76): Operations' option lists (account types, booking centres,
  funding sources — placeholders today); what Submit does downstream (nothing yet: the row is
  recorded, the receipt says so); whether one request per proposal is the rule to keep; and whether
  editors alone may submit (today's gate) or viewers too.

---

## 18. Verify against the live Poros codebase

Everything below is asserted by `HOST_AUDIT.md` or assumed here, and cannot be proved from this
repository. Tick each before Step 1.

**Files, names, mounts**

- [ ] `isg-cyrus-pmg/src/cyrus_pmg/pmgService/dashboardRouter.py` exists, defines a module-level
      `router = APIRouter(dependencies=[Depends(requireAuth)])`, and is `include_router`-ed with
      `prefix='/api/v1'` in `pmgService/isgPMGService.py`.
- [x] ~~`accessControl.py` exports `requireAuth`/`requireEditor` returning `str`~~ — **answered**,
      and it was wrong: they live in `pmgEntitlement.py` as shims over `requireCan` and return a
      `UserData`. The mirror now returns the same shape (§9.2), so nothing here needs confirming
      beyond Step 2's import check once `requireAdmin` is written.
- [ ] `dashboard/dashboardFrontend.py` has the per-page route pattern, `DASHBOARD_DIR`, the
      `/api/<path:path>` proxy to `/api/v1/`, and `_PUBLIC_PATHS` including `/api/whoami`,
      `/static/css/` and `/static/js/accessGate.js`.
- [ ] The proxy forwards the session cookie/headers that `requireAuth` reads (the Audit elides
      the `requests.request` arguments).
- [ ] `dashboard/static/js/globals.js` sets `window.API_BASE` to `<origin>/api`;
      `dashboard/static/js/accessGate.js` probes `/api/whoami` and tolerates a page with no
      `.header` block.
- [x] ~~The backend answers `/api/v1/whoami`~~ — **confirmed**, on a public router, with `loginUrl` when there is no identity.
- [ ] `isgPMGService.py` maps auth `HTTPException`s onto top-level `{error}` / `{loginUrl}` and
      malformed bodies onto a JSON `{error}` — never `{"detail": …}`.

**Runtime and dependencies**

- [ ] Python version of the host's virtualenv (≥ 3.8 required; 3.8.20 proven).
- [ ] `openpyxl` installed (3.0.10 proven; needs `openpyxl.chart.DoughnutChart` and
      `openpyxl.formatting.rule.CellIsRule`).
- [ ] `pandas` installed (2.0.3 proven).
- [ ] `python-pptx` installable from the firm's package index for the host's Python and platform
      (1.0.2 proven, with lxml 4.9.3, Pillow 10.4.0, XlsxWriter 3.2.9).
- [ ] FastAPI/Starlette/pydantic versions accept sync `def` handlers with `Body(...)`, `Depends`,
      path parameters typed `int`, and `{portfolioKey:path}` (0.122 / 0.44 / 2.5.3 proven).
- [ ] The launcher's worker count for `isgPMGService` (env default 2, code fallback 4); the four store
      paths are shared by every worker and writable by the service user.
- [ ] `python -c "import sqlite3; print(sqlite3.sqlite_version)"` is ≥ 3.8.0 (§11.3.2).
- [ ] **Whether the durable storage path is local disk or a network mount** (§11.3.2). If NFS,
      decide where the proposal register lives before go-live.
- [x] ~~`pmgService/core/` — the real auth module~~ — **answered** by `poros-files/pmgEntitlement.py`:
      two modules, `requireAuth` present (`requireEditor` no longer needed, D77), `requireAdmin`/`isAdmin` to be written (§9.2).
- [x] ~~`exceptionHandlers.py` / `PmgAppException` body shape~~ — **answered**; handled in `apiFetch` (§13.3).
- [x] ~~`dashboardRouter.py` exposes a module-level `router`~~ — **confirmed**, byte-identical to this mirror's.
- [ ] *(formality — the answer is `/api/v1`, §4.0)* Confirm the mount while you are in the
      checkout. Two lines: `grep -n "include_router" src/cyrus_pmg/pmgService/isgPMGService.py`
      should show `prefix='/api/v1'`, and `grep -rn "dashboardRouter" src/cyrus_pmg/optimizationService/`
      should return nothing.
- [ ] `dashboard/DASHBOARD_AUDIT.md` — read it; it is probably the current version of the document
      §4 is built on, and the dashboard's page folders have already moved on.
- [ ] Durable, writable, backed-up storage exists outside `src/cyrus_pmg/**` for the register,
      the sleeve database, the scenario store, the bake and the extracts; the `gns` deployment does
      not wipe it.
- [ ] Who in epsilon-phi produces and delivers the bake, and on what cadence — it is always
      delivered from there (D126); the host never bakes and neither does this repository.
- [x] ~~If `SCENARIO_BAKED_FALLBACK=1` is ever wanted…~~ — **moot** since D126: there is no fallback
      and no library here to fall back to.

**Conventions**

- [ ] The header flex block in `index.html` still carries the inline-style link pattern of §10.3.
- [ ] Page folders are still served with one hand-written route each (no auto-discovery has been
      added since the audit).
- [ ] `PMG_ALLOWED_KERBEROS` is still the allowlist source for local development, and where the
      admin list should be read from in production.

---

## 19. Completion checklist

- [ ] §5 pre-port checks green at the frozen commit; commit hash and bake `updatedAt` recorded.
- [ ] `openpyxl`, `pandas` and `python-pptx` present in the host environment.
- [ ] `isAdmin` and `requireAdmin` added to `pmgEntitlement.py`; the Step 2 import check passes.
- [ ] `pmgService/scenario/` copied verbatim (31 modules, 4 data files, `fonts/`); importable, `pptWriter` included.
- [ ] Endpoint block appended between its markers, with its imports merged; 32 `/scenario` routes registered; no duplicate `router` definition.
- [ ] Extracts and bake delivered to durable paths (Appendix C); the seven required variables set;
      the three censuses pass on the host.
- [ ] Page folder copied; route and nav link added; §10.6 curls pass.
- [ ] §14.3 probe on the host: full cycle, no `epsilonPhi` in `sys.modules`.
- [ ] §15 acceptance criteria 1–18 (with 10a and 12a) pass as a user and as an admin; one export
      downloads a zip of a locked workbook and a locked deck under one UID, and the register row
      holds both.
- [ ] Register backup scheduled; sleeve export and census scheduled; owners named for the
      §17 decisions.
- [ ] Nothing from §3.4/§3.5 was copied; `/_dev_login` does not exist on the host.

---

## Appendix A — deviations that shape the port (`service/DEVIATIONS.md`, D1–D125)

One line each; the register carries the reasoning.

- **D2** `PUT /scenario/{id}` added so mandate, basis, variant and sleeves survive a refresh.
- **D8** File-backed scenario store; ids `sc_` + 12 hex; `?scenario=` deep link.
- **D16** Tier 0 optimisation inside the analytics library's `assetReturnEstimator.py` — a change to
  that library, relevant to the bake machine only.
- **D17/D47** The bake, and `engine.py` as the single seam.
- **D29/D49** Implementation types (four books) chosen with the base portfolio; `variant` in state.
- **D35/D36** Risk-level labels ride the schema; keys keep the database's spelling.
- **D50** Tactical tilt is an implementation toggle (8% from Investment Grade Fixed Income), not a
  strategic key dimension.
- **D51/D52/D55** Fees resolved from a delivered rate card (CASP/RDR × tier × level × group);
  optional per proposal; `feeTools` is the only way the card changes.
- **D53** Strategic volatility premium overlay (Hybrid Fixed Income; USD and GBP only).
- **D54** The strategic universe is the supplying database's extract; keys are parsed from names;
  every selector option is derived.
- **D56/D58/D63** Delivered product catalogue (`ProductId` the key; two optional columns); a
  view-only catalogue for admins.
- **D57/D59/D60** The sleeve repository (SQLite, in-app admin console, `sleeveTools`); PMG's sleeve
  names; Private Equity + Other Private Assets share one sleeve (`rules.SLEEVE_GROUPS`).
- **D64** Service-down handling: 502/504 mark the service down; read-only from a snapshot; retry
  polls the schema.
- **D65/D66** Immutable sleeve history, soft delete, restore/revert; Archive and Activity views and
  routes; a one-way v1→v2 migration.
- **D67** The workbook is written by the tool; `Reporting` left `engine._SYMBOLS`; the assumptions
  sheet is kept; the golden workbook locks it.
- **D68** No all-zero rows on any sheet.
- **D69** The proposal register: every export recorded permanently with its workbook; five admin
  routes; `createdBy` on scenarios.
- **D70** Fee-group column removed from the table and sheet; "Product Cost"; Minimum Investment with
  a hard export block enforced server-side.
- **D71** Private Equity & Other Private Assets as one implementation line.
- **D72** Surface corrections (total-row hover, sticky header stacking, no notices strip, rail copy).
- **D73** The five composition doughnuts in the workbook as native charts on a hidden `chartData`
  sheet; shares rounded as the page rounds them.
- **D74** Three abbreviated on-screen headers that the sheet spells out.
- **D75** One Proposal UID per finished proposal, minted before the workbook is written and put in
  the file (Implementation `A1:B1`, print headers, `dc:identifier`), the filename (last token) and
  the register row; `record(proposalId, …)` refuses a mismatch. `X-Proposal-Id` on the export.
- **D76** Account opening request: the landing card's third button, a form filled read-only from a
  Proposal UID, one request per proposal recorded in the register file's `accountRequests` table;
  placeholder option lists on the schema.
- **D77** Two tiers: the proposal flow is gated on the allowlist alone (`view`), the repository on
  `ISGAdmin`; `requireEditor` is no longer imported; the mirror hands allowlisted callers PROD's grant.
- **D78** Workbook formatting: the risk dashboard loses its trailing band and levels every row to 16,
  closing on a solid black rule; the Implementation table is filled white, its Total ruled in solid
  black, and Ticker and Minimum Investment leave the sheet (both stay on the screen and in the register).
- **D79** The strategic sheet dressed for delivery: bold names over a thick rule, categories as headings
  in `#092C61` instead of blue bands, TOTAL the same and thickly ruled, an empty row under it, and a
  hairline spacer above all three metric bands. `engineParity` keeps the library's dress for the golden test.
- **D80** A thin rule above every category on `portfolios`, and the same heading ink and weight on the
  category and metric labels of `risk_dashboard`, in column A alone.
- **D81** A `ShareClass` column on the catalogue — `Dis` or `Acc` — carried onto every line item and
  shown on the screen, on the Implementation sheet and in the admin catalogue. Optional in the reader.
- **D82** An empty `tierMax` is how the top fee tier says "and up"; a non-finite edge is refused on load.
- **D83** CASP is priced **marginally**: the mandate size fills the tiers in turn and the blended rate is
  what every row, the total, the rail and the sheet show. RDR still reads one tier from the top account
  size. The server serves the blend, so the page's resolver stays a lookup.
- **D84** A *How this is calculated* card in the rail, under a marginal schedule only: the bands, the money
  in each, the rate it pays, the annual fee, and the same mandate blended at all six levels. Rendered from
  the schema block, no fetch.
- **D85** The screen table's band and total spans are counted off its column list, not written as literals;
  a stale one had left band rows a cell short and the Notional column unshaded.
- **D86** The universe-derived option lists resolve on first use, not at import, so a missing extract
  cannot turn into an ImportError inside the host's own `dashboardRouter.py`.
- **D87** `API_BASE` is resolved whether the host's `globals.js` assigns a window property or declares a
  script-scoped `const`; the old guard tested the bare name and left every request relative.
- **D89** A sleeve name may hold several editions, each for the strategic portfolios its rules name
  (currency, risk level, allocation type); one row per name is served for the base portfolio and the
  PWA is never told which. Schema v3, two routes, a second delivery file `sleeveRules.csv`.
- **D88** Scrollbars are styled thin rather than left to the platform, so the page reads the same on
  Windows as on macOS; the navy rail carries its own light thumb.

Since the 10 September port (§0A):

- **D90–D95, D97, D99–D101, D103, D105, D108–D110, D112, D113, D115, D117, D118** Page only: motion,
  the guided first build and sleeve guide, step 1 and step 2 rebalanced, the catalogue and console
  reworked, the landing page spaced and its two doors styled, the console's sizes. They travel in
  the page folder. D92 retires the `pmg.proposalTool.railCollapsed` key (§3.1).
- **D96** Custom fees: a third fee level, one rate per schedule row or fee group, bounded by the
  Management floor and ceiling; `customFees` on `PUT` and in the store; `validateCustomFees`; the
  export refuses an unpriced row; the register gains a `customFees` column (schema 2); `fees.json`
  names the level.
- **D98, D104** Every sheet of the workbook is protected — values locked, presentation open — under
  one password in source, `workbook.SHEET_PASSWORD`.
- **D102** A base-currency change re-keys every column instead of dropping them; the page never asks
  the store to remove the proposed portfolio.
- **D106** The schema carries `capabilities.user`; the landing page offers an admin the console.
- **D107, D111** Account opening has its own door on the landing page, and its card opens on the
  Proposal UID alone. Same endpoint, same rules.
- **D114** The catalogue opens by category and shows product fees only.
- **D116** The register as a list and a pane with saved views; `GET …/proposals/views`; `moved` and
  `noAccount` filters; moved counts, account flags and a summary on the list.
- **D119, D120** The report as data: `sheetDoc` builds all four sheets once; `workbook` renders them;
  `renderNumber` and `paginate`.
- **D121, D122** The PowerPoint renderer, `pptWriter`; `build_export_deck` on the port; the shared
  `_assembleExport`; the save barrier before an export.
- **D123** One delivery: one export mints one UID and returns the workbook and the deck in one zip,
  both recorded (register schema 3, `GET …/{id}/deck`); the deck locked with the workbook's password
  and Mark as Final. Supersedes D122's two buttons and draft decks.
- **D124** The deck's tables fit their slides; one slide for allocation and risk with one or two
  portfolios, one each with three or four.
- **D125** The exports are set in GS Sans and GS Sans Condensed: five `.ttf` files in
  `scenario/fonts/`, embedded in every deck; an `.xlsx` cannot embed a font, so the workbook needs
  them installed.
- **D126** The tool lives in its own repository, `proposal-tool`, carved out of epsilon-phi with its
  history. The analytics library is not in it: `engine.py`, `liveAdapter.py`, the engine bridge in
  `portfolio_weights.py`, the live bake, `SCENARIO_BAKED_FALLBACK`, `SAA_ENGINE_PACKAGE` and
  `SAA_ENGINE_LIVE` are gone; the registry offers `fixtures` and `baked` only; a miss is an error,
  never a computation. The bake is produced in epsilon-phi and delivered (§11.5, C.6).
  `poros-files/` moved in beside this guide.
- **D127** The allocation table to the house table spec: classes bold navy on the blue band,
  thin rules between, TOTAL under a thick rule, the metrics one navy block with the risk-free line;
  GS Sans 11. The deck's rules are drawn: each is stated on both cells that share it.
- **D128** The risk dashboard in GS Sans; column A 48; the deck fits its label column; on the
  combined slide *Factor Based Risk Analytics* sits in the header row beside the names.
- **D129** The Nominal and Real heads are underlined.
- **D130** Column A sized to the longest label beside a figure; silver rules between the risk
  table's portfolios, below the header and off the navy band.
- **D131** *Reverted by D133.* The deck's tables at their content's width and centred, the doughnuts
  below a short implementation table.
- **D132** The Implementation sheet in GS Sans, each column wide enough for its widest entry.
- **D133** D131 reverted on request: the deck lays out as at D130; D132's font stays.
- **D134** The deck's indents a quarter smaller; the implementation table's Notional straight
  after the Products and Exposure ccy dropped from the table, in both files (its doughnut stays).
- **D135** The allocation's and implementation's deck indents a third less again; the risk
  table's stay at D134's.
- **D136** A private-markets book's initial allocation — the commitment held ⅓ in IGFI and ⅔ in
  Public Equity until called — shown on the Implementation screen by a button, its columns beside
  their long-term twins, and always in both files; a reload no longer drops the private sleeve.
- **D137** The deck's tables capped at 9pt; the implementation and assumptions tables on one line
  with one row height, the implementation's columns only as wide as their entries; lighter
  allocation rules on the slide, dotted risk dividers in both files, labelled doughnuts.
- **D138** Compact rows on the allocation, risk and assumptions slides; the implementation table
  across the full width, its name columns at their longest names; no shares on the doughnuts.
- **D139** The allocation's and risk table's rows opened a little where their slide has room, and
  both tables centred down their slide.
- **D140** The combined slide's two tables keep a little padding on every row, setting smaller
  (8.75pt for a two-Full pair) to have it.
- **D141** A private-markets book's initial allocation leaves the implementation table for a slide
  and a sheet of its own, *Implemented Portfolio: Initial Allocation* / *Initial Allocation*.
- **D142** Initial before long-term in each pair, silver rules between the measures, larger
  measure names; doughnut legends 10pt; the assumptions' heads row 1.4 cm, the mean return's head
  on two lines.
- **D143** Every column of the implementation table left-aligned, in both files.
- **D144** The doughnut legends drawn as stacks, one entry to a line, centred under their rings.
- **D145** Each legend entry names its share, *SMA (39.0%)*.
- **D146** On the Implementation screen the green rule closes each pair on the right, and the
  Long-term / Initial row pins over the frozen columns when the table scrolls.
- **D147** The initial allocation's green lighter, its silver rules up through the header.
- **D148** The private-markets funding split in the repository: percentage weights, a house split
  and per-type overrides, noted and restorable, on a new tab; the register records the split.
- **D149** That tab is named *Uncalled Capital Allocation*.
- **D150** The page never says *book*: portfolio, allocation or implementation type, by context.
- **D151** The allocation table restyled (style 7b of `proposals/allocation-table-styles.html`):
  category rows on the estimates' grey with their key colour in a swatch, each head carrying its
  portfolio's category mix. Page only - `generator/js/core.js` and `build_styles.py`, re-copied.
- **D152** Unpriced: no cost columns in the deck; the workbook keeps Product Cost and adds Wtd cost
  (bp). Silver rules after Allocation and Liquidity; the initial allocation slide loses its green
  for Change columns.
- **D153** Sleeves schema 5 (`firstCreatedAt`, `supersededBy`): a changed save archives the old
  version. The migration runs on first open; back up `sleeves.db` first.
- **D154** Initial Allocation: long-term before initial; D152's silver separators removed.
- **D155** The overlays are an ordered list of rules in the repository, edited on a new *Overlay
  Funding* tab: a new module `overlayRules.py`, five routes (42), sleeves schema 6 (the house list
  seeded to today's tilt and premium on first open) and register schema 5 (an `overlays` column).
  **Back up `sleeves.db` and `proposals.db` first.** `fundingSplit` and `overlayRules` both go in the
  router's `scenario` import.
  The overlay writes take SQLite's write lock (`BEGIN IMMEDIATE`) and may answer **409** to a stale
  write; the proxy passes the status through. The read cache keys on SQLite's own file change counter
  as well as the file's stat, so it holds on the Windows/SMB share Poros runs from.
- **D156** The Sleeves view as cards and a table behind a switch (`generator/js/repository.js`,
  `generator/repository.py`, re-copied with the page folder), and one server change: the sleeve save
  and revert routes take an optional `base` and answer **409** to a stale one (`sleeveRepo.StaleError`,
  mapped in `_validationError`). No new route, no schema change.
- **D157** The New sleeve form: a live summary beside it, Start from Blank or An existing sleeve, and
  an Add a product dialog (`generator/js/repository.js`, `generator/repository.py`, re-copied with the
  page folder). One small server change after review: `sleeveRepo` collapses inner spaces in names and
  refuses a name that differs from one in the same type and category only in capitals or spacing. No route
  or schema change.
- **D158** The New edition form: the D157 form and summary, with who gets the edition chosen as Rules
  or on a Grid of currency × risk level (`generator/js/repository.js`, `generator/repository.py`,
  re-copied). One read-only server addition: `GET /scenario/repository` also returns
  `strategicPortfolios` and `ruleLabels` (`sleeveRules.portfolioKeys`, `valueLabels`). After review,
  `sleeveRepo` normalises edition labels like names, compares them case-insensitively and reserves
  "fallback". No route or schema change.
- **D159** A seed workbook (`sleeveSource/sleeve-seed-template.xlsx`, built by
  `generator/build_sleeve_template.py`); the seed loader reads its Sleeves and Rules sheets by name.
  Copy `sleeveRepo.py`, `sleeveTools.py` and the workbook.
- **D164** The share class is spelled out: `Distributing` or `Accumulating`; `Dis` and `Acc` are
  still read and shown in full.
- **D165** The product catalogue moves into the repository (sleeves schema 7: `products`,
  `productHistory`), loaded once on the first open from `SCENARIO_PRODUCTS_SOURCE`, then edited in
  the Catalogue (edit, new, withdraw, restore, history, import, export). Nine admin routes.
- **D166** The fee card moves into the repository (`policies` kind `feeCard`), loaded once from
  `SCENARIO_FEES_SOURCE`; a Fees tab edits rates, groups and tiers. Seven admin routes (58 in all);
  new modules `feeCard.py` and `repositoryFeed.py`, both in the router's `scenario` import. **The
  update's upgrade step must see the service's `SCENARIO_PRODUCTS_SOURCE` and `SCENARIO_FEES_SOURCE`**
  - `update.py` reads them from the PyCharm run configurations - or the first load reads the packaged
  stand-ins. Back up `sleeves.db` and `proposals.db` first, as ever.
- **D167** The Activity tab reads every area; the register (schema 6) records the catalogue and fee
  card versions a proposal was priced with.
- **D168** The Fees tab lays the card out as group cards that take a block pasted from Excel, with
  a price list (design 2) a switch away. The page only: no route, schema or module changes.
- **D169** A sleeve can be disabled: kept in the library, left out of the PWAs' picker. Sleeves
  schema 8 (two columns on `sleeves`, the `sleeveSwitches` table), route
  `POST /scenario/repository/sleeves/{id}/offered` (59 routes under /scenario), the feed's
  "Sleeves offered" area.
- **D170** Custom sleeves: a sleeve built for one proposal on the implementation page, from the
  products its category's library sleeves hold, weighted as % of the sleeve or % of the portfolio.
  New module `scenario/customSleeves.py`; scenario field `customSleeves`; routes `GET
  /scenario/products` (any signed-in user) and `POST /scenario/repository/custom-sleeves` (admin) -
  61 routes under /scenario; register schema 7 (`proposals.departs`, `proposalSleeves.custom`);
  a policy kind `customSleeves` (no sleeves schema change); the feed's "Custom sleeves" area. A
  book whose custom sleeves move a category's weight is delivered without the strategic sheets.
- **D171** Custom portfolios: "Custom" in the rail's Allocation selector makes the proposal one
  built product by product on the implementation page, from a blank slate, held to its risk
  profile's limits and, outside the usual ranges, to an admin's approval. New module
  `scenario/customPortfolio.py`; scenario field `customPortfolio`; routes `GET
  /scenario/custom-portfolio`, `POST /scenario/{id}/custom-portfolio/approval` (any signed-in user),
  `POST /scenario/repository/custom-portfolios` and `GET
  /scenario/repository/custom-portfolios/awaiting` (admin) - 65 routes under /scenario; register
  schema 8 (`proposals.customPortfolio`); a policy kind `customPortfolios` (no sleeves schema
  change); the feed's "Custom portfolios" area; the page's `js/customPortfolio.js`, bundled with
  the implementation layer. Its files carry a Custom Allocation sheet and slide in place of the
  strategic ones, and their names read `PMG_Scenario_Custom_...`.
- **D172** One switch decides whether PWAs may use custom sleeves and custom portfolios; admins
  always may; off to begin with. New module `scenario/customAccess.py` (policy kind
  `customAccess`, no schema change); route `POST /scenario/repository/custom-access` (admin) - 66
  routes under /scenario; the per-category (D170) and per-type (D171) switches are gone; the feed's
  "Custom workflows for PWAs" area.
- **D173** The custom workflows have no settings but that switch: a custom sleeve holds any number
  of its category's products, and a custom portfolio's limits are fixed (`customPortfolio.LIMITS`)
  under the type's own products. Routes `POST /scenario/repository/custom-sleeves` and
  `.../custom-portfolios` are removed - 64 routes under /scenario; the feed's "Custom sleeves" and
  "Custom portfolios" areas are gone.
- **D174** The deck is built in the template `SCENARIO_DECK_TEMPLATE` names, from its layout
  `SCENARIO_DECK_LAYOUT` (default *Content*); unset, the deck is drawn as before. New module
  `scenario/houseTemplate.py` (no schema change, no new route), with a read-only check run as
  `python -m cyrus_pmg.pmgService.scenario.houseTemplate [template.pptx]`. Poros keeps its own house
  template: the update carries no template, and the setting is set on Poros only once the check
  reads clean. The repo's `deckTemplate/` is a placeholder for building and testing here.
- **D175** In a template, the strategic slides are Comparing Allocations and Risk and Return
  Analysis, a slide each (`sheetDoc.buildComparingDoc`, `buildReturnRiskDoc`), their groups the
  scenario table's categories; their colours are the template's theme colours. Without a template,
  the deck's strategic slides are as before.
- **D176** In a template, Portfolio Fee Structure (`sheetDoc.buildFeeStructureDoc`) replaces the
  initial allocation slide, the Implemented Model has no fee columns, and the fee card's tier table
  (`sheetDoc.buildFeeLadderDoc`) is drawn into a `tool: fee-ladder` area for CASP pricing; the
  condition `tool: when casp`.
- **D177** The other charges: new module `scenario/otherCharges.py`; the scenario's `otherCharges`;
  `PUT /scenario/{id}` accepts them (no new route - 64 under /scenario); the fee options carry
  `fees.otherCharges` for the form; the register's schema 9 adds `proposals.otherCharges`, which a
  register gains when it is next opened; the page's pricing row and its Other charges dialog.

## Appendix B — where the rest is written down

| File | What it carries |
|---|---|
| `PORTING_GUIDE_AUDIT.md` | The evidence behind this guide: what the previous guide got wrong, what changed, what was verified and how. |
| `service/README.md` | Running the mirror, the wire contract, the adapters, baking. Partly stale (it still describes `sleeves.py` as holding tables). |
| `service/DEVIATIONS.md` | D1–D159, the adapter-side decisions, the spec gaps G1–G8. |
| `proposals/` | Design studies behind D90–D141, among them the PowerPoint export plan (`powerpoint-export-plan.html`, with its comparison in §10) and the deck's table styles (`deck-table-styles.html`). |
| `service/tools/` | `buildOfficeFonts.py` and `buildFontMetrics.py` (D125), dev side only. |
| `../proposalToolv2/README.md` | A separate, standalone front end for the same API, with its own folder and route. |
| `service/PERFORMANCE.md` | The analytics profile and the Tier 0 / bake measurements — from before the library left (D126); the bake it argues for is what is delivered. |
| `poros-files/` | The six real Poros host files (2026-09-05) this guide is verified against. |
| `archive/dataSources.html`, `archive/dataOperations.html` | The data estate and its operating model (classes A–D, runbooks, rollback). Their test counts predate D69. |
| `archive/exportPortingPlan.html`, `archive/exportTrace.html` | Why and how the export was cut loose from the library (D67). |
| `spec.html` | Revision 6 of the build specification; §16 lists the open items. |
| `HOST_AUDIT.md` | The host as audited on 2026-08-30. |

---

## Appendix C — the data contract: every file the host supplies, column by column

The package treats each of these as data and validates rather than guesses: a file that does not
match is refused at load with a message naming the file and the column, never coerced. Everything
below is read from the validating readers named in each heading (Verified at the commit of this
guide); the stand-in files under `proposal-tool/` are conforming examples of each shape.

**Hand `dataTemplates/ProposalTool_DataTemplates.xlsx` to whoever supplies the data.** It is this
appendix as a workbook: one sheet per file below, each a table to fill in with the header row the
reader demands, dropdowns on every closed-vocabulary column, the rule on each header cell as a
note, and two example rows to delete. It is generated from the readers themselves
(`dataTemplates/build_templates.py`), so rebuild it rather than editing it when a column changes. Where a
value must come from a closed vocabulary, the vocabulary is given — it is code, and a new value
upstream is a code change here, not a data change.

### C.1 The strategic universe — `saaPortfolios.csv` (`SCENARIO_SAA_SOURCE`; `universe.py`, `saaKeys.py`)

CSV or XLSX (first sheet), header row, **one row per holding**:

| Column | Type | Rule |
|---|---|---|
| `PortfolioName` | text | The portfolio's name in the supplying database. Parsed into the key — see the grammar below. Every distinct name becomes a portfolio the UI can offer; there is no separate list of portfolios. |
| `AssetTicker` | text | One of the **19 asset tickers** below. Anything else is an *unknown ticker* in `bake --census` and the bake refuses. |
| `Weight` | number | The holding's weight as a **fraction** (`0.62`, not `62`). The rows of one portfolio should sum to 1. |

**Name grammar** — `<Currency> <RiskLevel> <AllocationType>[ ex-RAs]`, or `<Currency> All Equity`:

- Currency: `USD`, `GBP`, `CHF`, `EUR`
- Risk level (ordered, least to most risky — the order drives the selector): `LowVol`, `Conservative`,
  `ConsMod`, `Moderate`, `ModAgg`, `Agg`, `Higher Risk`, `All Equity`
- Allocation type: `Full`, `Core`, `ex-Alts`, `ex-HFs`; the optional suffix ` ex-RAs` is the
  real-assets exclusion. An `All Equity` book has no allocation type and no suffix.
- Examples: `USD Moderate Full` → `USD|Moderate|Full|0`; `USD Moderate ex-HFs ex-RAs` →
  `USD|Moderate|ex-HFs|1`; `GBP All Equity` → `GBP|All Equity|NA|NA`.

Tokens are matched longest-first against these vocabularies; a name that does not parse is
**rejected and listed** in the manifest's `unparsedNames`, never guessed. Hedging is not in the name:
the four hedging bases (`Hedged`, `Unhedged`, `ISG Hedged`, `Equity Not Hedged`) are applied by the
bake, so one extract yields four slices per currency.

**The 19 asset tickers** (`portfolio_weights.ASSET_METADATA`: ticker → reporting name, category):

| Ticker | Reporting name | Category |
|---|---|---|
| `LHTRYIN` | US Dollar Debt | Investment Grade Fixed Income |
| `LHUT1T3` | Tactical Tilt Fund | Asset Allocation Strategies |
| `LHYIELD` | US High Yield | Other Fixed Income |
| `FRUS1GR` | US Large Cap Growth Equity | Public Equity |
| `FRUS1VA` | US Large Cap Value Equity | Public Equity |
| `FRUSS2L` | US Small Cap Equity | Public Equity |
| `MSEMKF$` | Emerging Market Equity | Public Equity |
| `MSEXUKL` | Europe ex-UK Equity | Public Equity |
| `MSJPANL` | Japanese Equity | Public Equity |
| `MSPXJPL` | Asia-Pacific Equity | Public Equity |
| `MSUTDKL` | UK Equity | Public Equity |
| `CSFBMTT` | Tactical Trading | Hedge Funds |
| `CSTEVDH` | Event Driven | Hedge Funds |
| `CSTLNSH` | Equity Long/Short | Hedge Funds |
| `PE_BUYOUT` | Buyout | Private Equity |
| `PE_GROWTH` | Growth | Private Equity |
| `PE_VENTURE` | Venture | Private Equity |
| `PA_REAL_ESTATE` | Core Real Estate | Other Private Assets |
| `PRIVATE_CREDIT` | Private Credit | Other Private Assets |

A new asset is a code change in `portfolio_weights.py` (metadata and hedge ratio) — not a data
change. **Ship this extract and the bake built from it together** (§11.5).

### C.2 The product catalogue — `products.csv` (`SCENARIO_PRODUCTS_SOURCE`; `products.py`)

CSV or XLSX, header row, one row per product. **Since D165 the catalogue lives in the repository**:
this file is what it is loaded from once, on the first open after the upgrade, and the shape of a
file an admin imports from the Catalogue's *Import a file* (or `sleeveTools --products-import`) and
exports with *Download the product file*. Changing it on disk changes nothing. Eleven required
columns, three optional:

| Column | Type | Rule |
|---|---|---|
| `ProductId` | text | The key. Unique, non-empty; referenced by `sleeves.csv` and by every sleeve the console saves. Stable across deliveries, or sleeves lose their products. |
| `Name` | text | Non-empty. |
| `Ticker` | text | May be blank (shown as `—`). |
| `AssetClass` | text | Free text; shown in the table. May differ by base currency (D194). |
| `Category` | text, optional | The sleeve category the catalogue groups the product under (D178): one of the library's categories (`Investment Grade Fixed Income`, `Public Equity`, `Hedge Funds`, …), spelled as the library spells it - an import refuses any other. The column may also be headed `Catagory` or `Group`. Blank, or the column absent, means none: the catalogue then bands the product by the sleeves that hold it, or under *No category*. |
| `Style` | text | Free text; one of the five composition doughnuts (D31, D73) groups by its distinct values. |
| `Vehicle` | text | Free text; a doughnut axis (e.g. `SMA`, `Mutual Fund`, `ETF`). |
| `ShareClass` | text, optional | `Distributing` or `Accumulating`, and nothing else — any other value is refused on load. The short forms `Dis` and `Acc` an older delivery used are read as the words (D164). Blank, or the column absent, means the product has no share class and the cell prints as a dash (D81). |
| `Source` | text | Free text; a doughnut axis (e.g. `Internal`, `External`). |
| `Liquidity` | text | Free text; a doughnut axis (e.g. `Daily`, `Quarterly`). |
| `ExposureCurrency` | text | Free text; a doughnut axis (`USD`, `EUR`, …). |
| `IssueCurrency` | text, optional | The currency the product is issued in (D184); the header may also be `Issue Currency`, `IssueCcy` or `IssuerCurrency`. Blank or absent → none given. Stored and shown in the console's catalogue; not printed on a proposal. |
| `ProductCost` | number ≥ 0 | **Percent** (`0.25` = 0.25%). Not a fraction. May differ by base currency (D194): a class hedged to GBP may cost more on its GBP row. |
| `FeeGroup` | text | One of the rate card's fee groups: `Passive`, `Core Active`, `Specialist Active`, `Alternatives`, `Asset Allocation` — the set the delivered card defines (C.4). |
| `DistributionYield` | number ≥ 0, optional | Percent. Blank or absent → none. May differ by base currency (D190): an accumulating class's row takes `0`. |
| `MinimumInvestment` | number ≥ 0, optional | **US dollars**, whatever the row's base currency (`5000000`, D183). Blank or absent → *no minimum*. A position whose notional falls below it **blocks the export** (D70): get these right, or nothing exports. |
| `BaseCurrency` | `USD`, `GBP`, `CHF`, `EUR` or `All`, optional | The base currency the row is for (D182). A product may have one row per base currency under the same `ProductId`; `All` or blank is the main row. The rows may differ only in `Ticker`, `MinimumInvestment`, `ExposureCurrency`, `IssueCurrency` (D184), `ShareClass` (D189), `DistributionYield` (D190), `AssetClass` and `ProductCost` (D194), and each is the product whole in its currency (a blank minimum or yield is none there; a blank share class is the main row's; every row needs its asset class and cost). With no `All` row, the product is offered only in the currencies it has rows for; a scenario elsewhere flags it and the export refuses. A name may end in its row's currency, `(GBP)`. |

Refused, whole and naming the row (`BadCatalogue`): a missing required column, a duplicate
`ProductId` (without `BaseCurrency`; with it, two rows for one currency, or rows that differ in
anything but the ticker, the minimum, the exposure currency, the issue currency, the share class, the distribution yield, the asset class and the product cost), an empty `Name`, a non-numeric or negative `ProductCost`/`DistributionYield`/
`MinimumInvestment`, a `FeeGroup` outside the set. An import - not the first load - also needs the
six words (`AssetClass` to `ExposureCurrency`), refuses a `Category` the library does not know, and
refuses a cost of 10 or more or a yield of 50 or more as a figure in the wrong unit. A product a live sleeve holds cannot be withdrawn by an import.

### C.3 The sleeve seed — `sleeves.csv` (`SCENARIO_SLEEVES_SEED`; `sleeveRepo.py`)

CSV, header row **exactly** `Variant,Category,Sleeve,Edition,ProductId,Weight`, one row per product
in an edition of a sleeve. The header without `Edition` — `Variant,Category,Sleeve,ProductId,Weight`,
the shape delivered before D89 — is still accepted, and every row is then the fallback edition of its
name. **Read once**, on the first start against an empty `SCENARIO_SLEEVES_DB`; after that the
console is the source of truth and the file is not re-read (`sleeveTools --import` for a later bulk
load). Read together with `sleeveRules.csv` (C.3b) when that file exists.

| Column | Type | Rule |
|---|---|---|
| `Variant` | text | The implementation types the edition is offered under: one of `PMG Standard` (formerly `PMG Multi-Asset Portfolio`, still read as it, D235), `PMG ESG`, `US Onshore`, `Irish Onshore` or any type an admin has added (Models > Implementation Types, D241), several separated by `\|`, or `All` for every type (D179). Several types make **one sleeve shared by them**: an edit under any of them is what each serves. An export writes them the same way, and re-importing an edition replaces the live one offered under exactly the same types. |
| `Category` | text | One of the seven sleeve categories: `Investment Grade Fixed Income`, `Hybrid Fixed Income`, `Other Fixed Income`, `Public Equity`, `Hedge Funds`, `Private Equity & Other Private Assets`, `Asset Allocation Strategies`. `Private Equity` and `Other Private Assets` share the one combined sleeve (D60). `Hybrid Fixed Income` and `Asset Allocation Strategies` are attached automatically and need exactly one sleeve each per variant. |
| `Sleeve` | text ≤ 80 chars | The sleeve's name; unique within (variant, category). |
| `Edition` | text ≤ 80, optional | **Blank for the fallback** edition, which applies wherever no other edition of the name does; or the desk's short label for an edition that is only for particular strategic portfolios (`GBP`, `GBP ex-Alts`). A labelled edition must have rules in `sleeveRules.csv`; a fallback must not. At most one fallback per name; labels unique within a name. Weights sum to 1 **per edition** (D89). |
| `ProductId` | text | Must exist in `products.csv`. |
| `Weight` | number | Fraction; a sleeve's rows sum to 1 within `1e-6`. |

### C.3b The edition rules — `sleeveRules.csv` (`SCENARIO_SLEEVES_RULES`, else beside the seed; `sleeveRepo.py`, `sleeveRules.py`)

CSV, header row **exactly** `Variant,Category,Sleeve,Edition,Currency,RiskLevel,AllocationType`,
**one row per rule**. Optional: a library with no labelled editions needs no rules. Read with the seed,
once. An edition with several rows applies to a strategic portfolio when **any** of them matches; a
row matches when every filled cell contains the portfolio's value, a blank cell meaning any.

| Column | Type | Rule |
|---|---|---|
| `Variant`, `Category`, `Sleeve`, `Edition` | text | Exactly as on `sleeves.csv`; together they name the edition the rule belongs to. `Edition` is never blank here — the fallback has no rules. A rule naming an edition with no product rows is refused. |
| `Currency` | text, optional | One or more of `USD`, `GBP`, `CHF`, `EUR`; several separated by `\|` (`GBP\|EUR`). Blank: any. |
| `RiskLevel` | text, optional | One or more risk levels as spelt in the extract (`LowVol`, `Conservative`, `ConsMod`, `Moderate`, `ModAgg`, `Agg`, `Higher Risk`, `All Equity`); several separated by `\|`. Blank: any. |
| `AllocationType` | text, optional | One or more of `Full`, `Core`, `ex-Alts`, `ex-HFs`, and `NA` for the all-equity book; several separated by `\|` (`Full\|Core\|ex-HFs\|NA`). Blank: any. |

At least one of the three cells must be filled: a rule that constrains nothing is refused. A value
the strategic universe does not contain is refused **by name**, like an unknown ticker. Hedging and the
real-assets exclusion are **not** rule fields: a rule matches both exclusion variants of a book alike.

Refused as delivered (`ValidationError`, the whole load): two labelled editions of one name whose rules
claim the same portfolio — the message lists the portfolios; a labelled edition with no rules, or a
fallback with rules; a second fallback for a name; a rule for an edition that has no products. The
console's *applicability* preview runs the same checks before a save, so the words match.

### C.4 The fee card — `feeRates.csv` (`SCENARIO_FEES_SOURCE`; `fees.py`) with `fees.json` (packaged)

The **framework** is `fees.json` inside the package (schedules `CASP` — one rate for all, `RDR` — a
rate per fee group; sources `Management`, `PMG`; points `Floor`, `Target`, `Ceiling`; the default
level `PMG Target`; and, since D96, an optional `custom` block naming the custom level and the
source whose floor and ceiling bound it — `{"level": "Custom", "boundsSource": "Management"}`, which
are also the defaults) and the **rates** are the CSV, one row per cell. Custom rates are not
delivered: a PWA enters them per proposal.

| Column | Type | Rule |
|---|---|---|
| `schedule` | text | `CASP` or `RDR`. **CASP is priced marginally** (D83): the mandate fills the tiers in turn and pays each band's own rate, so every tier's rate matters to every mandate, not just the one the account size lands in. RDR reads a single tier. |
| `feeGroup` | text | Blank for `CASP`; one of the fee groups for `RDR`. The distinct values here *define* the set `products.csv` must use. |
| `tier` | text | Tier id (`T1`…). Every row of a tier must carry the same edges. |
| `tierMin`, `tierMax` | number | Top-account-size edges in **currency units**. **Leave `tierMax` empty on the top tier** — an empty cell is how a tier says *and up*, and it reads back as "$100m and up". `Infinity`, `inf` and a very large number are all refused on load (D82). |
| `source` | text | `Management` or `PMG`. |
| `point` | text | `Floor`, `Target` or `Ceiling`. The fee *level* a proposal prices at is `<source> <point>`, e.g. `PMG Floor`. |
| `rate` | number ≥ 0, or `-` | **Percent** (`0.45` = 0.45%). A `-` (or a blank) is a cell the row does not price (D185): a fee group - or CASP's row - may leave out **every** `PMG` rate, and that row then offers no PMG level. A row never leaves out a `Management` rate, nor some of a source and not the rest, except that a fee group may have a `-` in **every** cell while its rates are not known (D187): products may be put in it, nothing prices it, and a priced proposal holding one is not delivered. |

Refused (`BadRateCard`): a missing column, a non-number, a negative rate, tier edges that disagree,
a duplicate cell, part of a source left out, any Management rate left out. **Since D166 the card lives in the repository**: this file is what it is loaded
from once, on the first open after the upgrade, as version 1, and the shape a card file takes on
the Fees tab's *Import a file* and *Download the card*. A new card goes in there - previewed rate
by rate, with a note - or through `feeTools --diff <csv>` then `--accept <csv> --note "…"`, which
saves the same version. A card an admin saves or imports is no longer the placeholder.

### C.5 The advisor directory — `advisors.xlsx` (packaged beside `advisors.py`; no environment override)

One sheet, header row, columns `name` and `office`. The display string is `"{name} — {office}"`
(em dash) and a mandate's Primary PWA must equal one exactly (`POST /scenario` is 422 otherwise).
Replace the file in the package, or reimplement `searchAdvisors`/`advisorExists` over a table (§6).

### C.6 The bake store — `SCENARIO_BAKED_DIR` (`bake.py`, `bakedAdapter.py`, `assetEstimates.py`)

**This is where the risk and return figures live.** The service never computes analytics: under
`SCENARIO_ADAPTER=baked` it reads these files and nothing else, and since D126 it has no other
source. They are produced in epsilon-phi, whose copy of `bake.py` runs the analytics library, or by
any system that writes the files directly in this shape — **this is the contract between the two
repositories**:

- `manifest.json` — `slices` (the 16 slice files), `updatedAt`, `portfoliosBaked`, `currencies`,
  `source{path, modified, portfolios, holdings, unparsed, unknownTickers}` (the extract it was built
  from — the tie of §11.5), `vocabulary`, `facets`, `unparsedNames` (must be `[]`), `feeCard`,
  `currencySubstitutions` (`{}` when every currency is analysed natively).
- **16 slice files** `<CCY>_<HedgingSlug>.json` (`USD_Hedged`, `USD_Unhedged`, `USD_ISGHedged`,
  `USD_EquityNotHedged`, and the same for `GBP`, `CHF`, `EUR`): an object keyed by portfolio key
  string (`USD|Moderate|Full|0`) whose value is one `PortfolioResult` exactly as §11.2 gives it —
  `key{currency, riskLevel, allocationType, excludeRealAssets}`, `keyStr`, `name`, `header`,
  `categories[{name, weightPct, assets[{reportingName, weightPct}]}]`, `metrics{estimatedReturnPct,
  volatilityPct, sharpe}`, `stress[{period, nominalPct, realPct}]`, `premia[{group, horizon, label,
  nominalPct, realPct, kind}]`, plus `analyticsCurrency` on a payload analysed in another currency.
  **Percent units throughout** (`5.957` = 5.957%); losses negative. Every portfolio the extract
  offers must be present in every slice, or that key is a 502 with Retry when chosen.
- `assetEstimates.json` — `{"_note": …, "slices": {"<CCY>|<Hedging>": {"analyticsCurrency": "USD",
  "assets": [{reportingName, category, lower, mean, upper, volatility, sharpe, totalReturn,
  hedgingRatio, from, to}]}}}` with the hedging written as `USD|ISG Hedged` (a space, unlike the
  filename slug). **Fractions here, not percent** (`0.0111` = 1.11%); `from`/`to` are ISO dates of
  the estimation window. This is the assumptions sheet of every export; `SCENARIO_ASSET_ESTIMATES`
  overrides the store's copy, and the packaged copy is the floor.

### C.7 What the tool writes (not delivered; created on first use; back up)

| Store | Path | Contents |
|---|---|---|
| Sleeve library | `SCENARIO_SLEEVES_DB` | SQLite: sleeves, products-in-sleeves, edition rules, history, meta (schema v3). Seeded once from C.3 and C.3b. |
| Proposal register | `SCENARIO_REGISTER_DB` | SQLite: `proposals` (the workbook and the deck, each with its blob and SHA-256, D123), `proposalSleeves`, `meta`, and `accountRequests` (D76). Append-only; **the record — back it up daily.** |
| Scenario state | `SCENARIO_STORE_DIR` | One JSON file per live scenario; expires after `SCENARIO_RETENTION_HOURS`. |
