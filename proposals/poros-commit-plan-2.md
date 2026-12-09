# Committing the latest updates on Poros

*Proposal Tool on Poros · second commit plan*

Two updates have reached `H:\cyrus-repo\isg-cyrus-pmg` since the last plan. This plan commits them on `feature/0.1-proposal` as **6 commits**, then pushes. Every file goes into exactly one commit, and the service works after each commit.

- **The first update** (the data layer and four changes with it, already run) changes **40 files**: commits P1 to P5.
- **The second update** (renaming a sleeve and all its editions together) changes **4 files**: commit P6.

**Commit P1 to P5 before you run the second update.** The second update changes two files that are in P3 and P5. Committed first, they stay clean, and P6 is exactly the second update's four files.

1. [Before you start](#before-you-start)
2. [The commit plan](#the-commit-plan)
3. [Carrying it out in PyCharm](#carrying-it-out-in-pycharm)
4. [Briefing for a coding agent](#briefing-for-a-coding-agent)

## Before you start

- **The first update has run** and the service is up on it, so its 40 files are waiting in the Commit window.
- **The second update** runs like any other: copy `porting/update.py` from GitHub to `H:\pt-update\update.py`, stop isgPMGService, run `python update.py go` from the service's virtualenv, start the service and press Ctrl+F5. It changes no database. Run it after P5 is committed.
- If you already ran the second update before committing, see [If the second update ran first](#if-the-second-update-ran-first).
- Paths below are relative to `H:\cyrus-repo\isg-cyrus-pmg`.

## The commit plan

The first update also completes changes inside files that do more than one job. A file can only go in one commit, so each such file sits in the first commit that needs it. The notes under each commit say what came along with it.

| No. | Commit | Files | Kind |
| --- | --- | ---: | --- |
| [P1](#p1) | Let a template slide be left out for an implementation type | 2 | Changed files |
| [P2](#p2) | Drop GSCO from the custodians | 5 | Changed files |
| [P3](#p3) | Keep the Proposal Tool's data through SQLAlchemy table classes | 29 | 5 new, 24 changed |
| [P4](#p4) | Add the script that makes the Proposal Tool's tables | 1 | New file |
| [P5](#p5) | Let a sleeve edition's rules name the Exclude Real Assets switch | 3 | Changed files |
| | **After the second update** | | |
| [P6](#p6) | Rename a sleeve and all its editions together | 4 | Changed files |

---

<a id="p1"></a>

### P1 · Let a template slide be left out for an implementation type

*2 changed files*

**Purpose.** A slide in the house template whose speaker notes say `tool: unless type ESG` goes into every deck except ESG proposals. `tool: when type ESG` keeps a slide only for ESG proposals.

**Why first.** It touches nothing else in the update.

**Files**

- `src/cyrus_pmg/pmgService/scenario/houseTemplate.py`
- `src/cyrus_pmg/pmgService/scenario/pptWriter.py`

**Message**

```
Let a template slide be left out for an implementation type

A slide whose speaker notes say "tool: unless type ESG" goes into every
deck but one under that type, and "tool: when type ESG" only into one
under it. Several types may be named, in any case; a former name is read
as the new, and a name the tool does not have is refused by the template
check.
```

<a id="p2"></a>

### P2 · Drop GSCO from the custodians

*5 changed files*

**Purpose.** Under PMG ESG the custodians are GSI, GSBZ and GSLU. The rail, the workbook and the overlay list can now show that a tactical tilt is withheld because of the custodian.

**Why here.** These files are independent of the data layer. The rule that withholds the tilt at GSBZ and GSLU lives in `overlayRules.py`, which comes in P3. Until then nothing asks for it, and the page and workbook behave as before.

**Files**

- `src/cyrus_pmg/pmgService/scenario/entities.py`
- `src/cyrus_pmg/pmgService/scenario/rules.py`
- `src/cyrus_pmg/pmgService/scenario/workbook.py`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/core.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/implementation.js`

**Message**

```
Drop GSCO from the custodians

Under PMG ESG a proposal is held at GSI, GSBZ or GSLU. A proposal
recorded at GSCO keeps its name. The rail, the workbook and the overlay
list can say that a tactical tilt is withheld because of the custodian.
```

<a id="p3"></a>

### P3 · Keep the Proposal Tool's data through SQLAlchemy table classes

*29 files: 5 new, 24 changed*

**Purpose.** Every table the tool keeps is now a SQLAlchemy class in Poros's model folder (`ptModels.py`, on `ptModelBase.py`), named `PMGPT…` and declared the way Poros's own models are. One module, `dbSession.py`, hands out sessions for both stores. Every module that read or wrote SQLite directly now goes through those sessions. `dbUpgrades.py` brings an older file up to date on its first open. Three settings can hand both stores to another database: `SCENARIO_DB_SESSION`, `SCENARIO_DB_QUOTE` and `SCENARIO_DB_SCHEMA`.

**Why here.** The data-layer files must all go together: each module expects the others in their new form.

**Also in it**, because these files carry two changes at once:

- `overlayRules.py` and `proposalRegister.py` complete P2. At GSBZ and GSLU the tactical tilt is greyed out in the rail and recorded off, and the register says it was "not offered at GSLU".
- `ptModels.py`, `dbUpgrades.py`, `sleeveRepo.py` and `seedFiles.py` carry the storage for P5: the new rule column and the library's version 20. Until P5 the console does not offer the switch, and every rule leaves the column blank.

**Files: new** (in PyCharm, under Unversioned Files)

- `src/cyrus_pmg/dataModel/sqlAlchemyModel/ptModelBase.py`
- `src/cyrus_pmg/dataModel/sqlAlchemyModel/ptModels.py`
- `src/cyrus_pmg/pmgService/scenario/dbSession.py`
- `src/cyrus_pmg/pmgService/scenario/dbUpgrades.py`
- `src/cyrus_pmg/pmgService/scenario/policyStore.py`

**Files: changed**

- `src/cyrus_pmg/pmgService/scenario/accountRequests.py`
- `src/cyrus_pmg/pmgService/scenario/assetClassOrder.py`
- `src/cyrus_pmg/pmgService/scenario/constructionConditions.py`
- `src/cyrus_pmg/pmgService/scenario/customAccess.py`
- `src/cyrus_pmg/pmgService/scenario/customPortfolio.py`
- `src/cyrus_pmg/pmgService/scenario/customSleeves.py`
- `src/cyrus_pmg/pmgService/scenario/exportLock.py`
- `src/cyrus_pmg/pmgService/scenario/feeCard.py`
- `src/cyrus_pmg/pmgService/scenario/fundingSplit.py`
- `src/cyrus_pmg/pmgService/scenario/fxHedging.py`
- `src/cyrus_pmg/pmgService/scenario/implementationTypes.py`
- `src/cyrus_pmg/pmgService/scenario/mandateCodes.py`
- `src/cyrus_pmg/pmgService/scenario/marketing.py`
- `src/cyrus_pmg/pmgService/scenario/notices.py`
- `src/cyrus_pmg/pmgService/scenario/overlayRules.py`
- `src/cyrus_pmg/pmgService/scenario/portfolioBenchmarks.py`
- `src/cyrus_pmg/pmgService/scenario/privateMarkets.py`
- `src/cyrus_pmg/pmgService/scenario/products.py`
- `src/cyrus_pmg/pmgService/scenario/proposalRegister.py`
- `src/cyrus_pmg/pmgService/scenario/renames.py`
- `src/cyrus_pmg/pmgService/scenario/repositoryFeed.py`
- `src/cyrus_pmg/pmgService/scenario/restrictions.py`
- `src/cyrus_pmg/pmgService/scenario/seedFiles.py`
- `src/cyrus_pmg/pmgService/scenario/sleeveRepo.py`

**Message**

```
Keep the Proposal Tool's data through SQLAlchemy table classes

Each table the tool keeps is declared once, as a class in
dataModel/sqlAlchemyModel (ptModelBase, ptModels), named PMGPT... and
written as the project's own models are. dbSession hands out the
sessions for the sleeve library and the proposal register, and every
module that read or wrote SQLite directly now goes through them; an
older file is brought up to date in place on its first open
(dbUpgrades). Three settings, SCENARIO_DB_SESSION, SCENARIO_DB_QUOTE and
SCENARIO_DB_SCHEMA, hand both stores to another database, where the tool
makes and fills nothing and says what it needs.

With it, the tactical tilt is withheld at GSBZ and GSLU and recorded so,
and a sleeve rule has a column for the Exclude Real Assets switch
(library version 20).
```

<a id="p4"></a>

### P4 · Add the script that makes the Proposal Tool's tables

*1 new file*

**Purpose.** A database's owner runs it once to make every table, index and key the tool needs, from the classes in P3. It takes an Engine, a Connection or a Session, or from a shell a database URL or nothing (then the session factory `SCENARIO_DB_SESSION` names). It records the versions the tool checks on start, and can be run again safely.

**Why here.** It imports the classes from P3.

**Files: new**

- `src/cyrus_pmg/dataModel/db/createProposalToolTables.py`

**Message**

```
Add the script that makes the Proposal Tool's tables

createProposalToolTables makes every table, index and key of the tool's
classes in the database it is given - an Engine, a Connection or a
Session, or from a shell a URL or the factory SCENARIO_DB_SESSION names -
and records the versions the tool checks. It loads no data and can be
run again. The live-edition rule is a partial index where the database
has them and a trigger on SAP ASE.
```

<a id="p5"></a>

### P5 · Let a sleeve edition's rules name the Exclude Real Assets switch

*3 changed files*

**Purpose.** In the console, the rules for who gets a sleeve edition gain an **Exclude Real Assets** row (Ticked / Not ticked) beside currency, risk level and allocation. The grid shows it as one choice for every cell. The rules file takes an optional `ExcludeRealAssets` column.

**Why last.** It uses the storage that came in P3.

**Files**

- `src/cyrus_pmg/pmgService/scenario/sleeveRules.py`
- `src/cyrus_pmg/pmgService/scenario/sleeveTools.py`
- `src/cyrus_pmg/dashboard/proposalTool/static/js/repository.js`

**Message**

```
Let a sleeve edition's rules name the Exclude Real Assets switch

A rule gains a fourth portfolio field beside currency, risk level and
allocation: whether the allocation's Exclude Real Assets switch is
ticked. The console's rules and grid offer it, and the rules file takes
an optional ExcludeRealAssets column; an all-equity portfolio reads as
not ticked.
```

<a id="p6"></a>

### P6 · Rename a sleeve and all its editions together

*4 changed files · from the second update*

**Purpose.** Editing a sleeve that has editions, **Rename all N editions** beside its greyed name opens a box under the name row. The new name goes to every edition at once, each keeping its products, rules and label, and its history saying so. A name another sleeve in the category already has is refused. One new route: `POST /scenario/repository/sleeves/{sleeveId}/rename`.

**Why here.** It comes in the second update, after P1 to P5 are committed.

**Files**

- `src/cyrus_pmg/pmgService/scenario/sleeveRepo.py`
- `src/cyrus_pmg/pmgService/dashboardRouter.py` (only the Proposal Tool's endpoint block changes)
- `src/cyrus_pmg/dashboard/proposalTool/static/js/repository.js`
- `src/cyrus_pmg/dashboard/proposalTool/static/css/proposalTool.css`

**Message**

```
Rename a sleeve and all its editions together

Editing a sleeve that has editions, "Rename all N editions" beside its
greyed name opens a box under the name row. The new name goes to every
edition of the name in its category in one write, each keeping its
products, rules, label and note, with the version it replaces archived
and its history saying so. A name another sleeve there has, in any
capitals or spacing, is refused.
```

<a id="if-the-second-update-ran-first"></a>

### If the second update ran first

Then `sleeveRepo.py` and `repository.js` already hold the rename when you commit P3 and P5. Nothing breaks, but those two commits carry part of it. Commit P1 to P5 as listed. P6 is then only:

- `src/cyrus_pmg/pmgService/dashboardRouter.py`
- `src/cyrus_pmg/dashboard/proposalTool/static/css/proposalTool.css`

with the same message.

---

## Carrying it out in PyCharm

### Stage A · Prepare

1. In PyCharm's Git branch widget, confirm the branch is `feature/0.1-proposal` in `isg-cyrus-pmg`. As before, keep every action to `isg-cyrus-pmg`, never `isg-cyrus-core`.
2. The first update is in place and the tool works (done).

### Stage B · Check the plan against what is really there

Open the **Commit** tool window (Alt+0).

- Under **Changes** you should see the 34 changed files in this plan, and nothing else of the tool's.
- Under **Unversioned Files** you should see the 6 new files: `ptModelBase.py`, `ptModels.py`, `dbSession.py`, `dbUpgrades.py`, `policyStore.py` and `createProposalToolTables.py`.
- Anything else listed there (your own work, `src\var\`, backups) stays unticked throughout.

If a file in the plan is missing, or the tool has a file not in the plan, stop and send me a photo of the list.

### Stage C · Make the commits P1 to P5

For each commit P1 to P5, in order:

1. Untick everything, then tick only that commit's files. For new files, right-click them under Unversioned Files and choose **Add to VCS** first.
2. Paste the message from the plan.
3. Click **Commit** (not Commit and Push).

### Stage D · Run the second update, then make P6

1. Run the second update as in [Before you start](#before-you-start), start the service, and check that a sleeve with editions shows **Rename all N editions** when edited.
2. The Commit window now shows exactly P6's four files. Tick them, paste P6's message and click **Commit**.

### Stage E · Check, then push

1. **Git › Log**: the six commits sit on top of `feature/0.1-proposal` in order, P1 lowest.
2. The Commit window shows none of the plan's files left.
3. **Git › Push** (Ctrl+Shift+K) to `origin/feature/0.1-proposal`.
4. Tell me the second update ran, so I can record it.

## Briefing for a coding agent

Give this section to an agent that can run git in `H:\cyrus-repo\isg-cyrus-pmg`.

> You are committing an update already applied to the working tree of `H:\cyrus-repo\isg-cyrus-pmg`, on branch `feature/0.1-proposal`. Do not change any file's content.
>
> 1. Run `git status --porcelain` and `git branch --show-current`. Confirm the branch is `feature/0.1-proposal`. Confirm the tool's changed and new files are exactly the 40 paths in the plan above: 34 modified and 6 new (two in `src/cyrus_pmg/dataModel/sqlAlchemyModel/`, three in `src/cyrus_pmg/pmgService/scenario/`, and `src/cyrus_pmg/dataModel/db/createProposalToolTables.py`). If anything differs, stop and report. Never stage `src/var/`, backups, or files outside the plan.
> 2. For P1 to P5 in order, run `git add -- <that commit's files>`, then `git commit -F <a file holding that commit's message>`. Use the messages exactly as written in the plan. Add no trailers or sign-offs.
> 3. Stop and report `git log --oneline -6` and `git status --porcelain`. The person then runs the second update.
> 4. When the person says the second update has run, confirm `git status --porcelain` shows exactly P6's four modified files, then commit them with P6's message.
> 5. Run `git log --oneline -7` and `git status --porcelain`. Report both.
> 6. Do not push. The person pushes after reading your report.
