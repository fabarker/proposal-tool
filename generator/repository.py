"""The sleeve repository console (D57): its stylesheet and its script.

Loaded after the implementation layer in build_styles.build_assets - the
console attaches to App like the picker and implementation layers do and
reuses their dialog, button and error idioms. Nothing here is reached by a
user who is not an admin: the entry links stay hidden and the endpoints
refuse, so the console is dead weight in a non-admin's page, deliberately
shipped anyway so the page is one artefact.
"""

import os

REPO_CSS = r"""
/* ── the sleeve repository console (D57) ──
   An overlay on the dialog base, sized to the viewport rather than to its
   content so each view's own boxes scroll and the footer stays put. */
.dialog.repo{width:min(1280px,calc(100vw - 32px));height:min(940px,calc(100vh - 32px));
  padding:0;display:flex;flex-direction:column;overflow:hidden}
/* A column of fixed bands around one band that takes the rest. Flex rather
   than a grid template because two of the bands - the unsaved-changes notice,
   the orphans notice - are only sometimes there, and a row template that
   counts children hands the wrong track to the wrong band when one is missing. */
.dialog.repo>.repo-h,.dialog.repo>.repo-f,.dialog.repo>.repo-notice{flex:0 0 auto}
/* the grip in the bottom-right corner the dialog is resized from */
.dialog.repo>.repo-grip{position:absolute;right:0;bottom:0;width:18px;height:18px;z-index:5;
  cursor:nwse-resize;touch-action:none;
  background:linear-gradient(135deg,transparent 0 50%,var(--line-strong,#B8C2CE) 50% 56%,transparent 56% 66%,
    var(--line-strong,#B8C2CE) 66% 72%,transparent 72% 82%,var(--line-strong,#B8C2CE) 82% 88%,transparent 88%)}
.dialog.repo.sizing{user-select:none}
.dialog.repo.sizing *:not(.repo-grip){pointer-events:none}
/* The views sit inside the panel the tabs name (G1), so the band that takes
   the remaining height is that panel - and it passes the height on, because
   the panes inside it are what actually scroll. */
.dialog.repo>#repoPanel{flex:1 1 auto;min-height:0;display:flex;flex-direction:column}
#repoPanel>.cat-tools,#repoPanel>.repo-notice{flex:0 0 auto}
#repoPanel>.repo-b,#repoPanel>.cat-b{flex:1 1 auto;min-height:0}
.repo-h{display:flex;align-items:center;gap:12px 16px;flex-wrap:wrap;
  padding:12px 16px 12px 20px;border-bottom:1px solid var(--line-strong)}
/* The header carries a title, two segmented controls, the source line and the
   close button. Below full width there is not room for all of it: the source
   line goes first (the footer says the same thing), and wrapping is the
   backstop so a narrow window pushes a row down rather than clipping the last
   implementation type off the end. */
.dialog.repo .repo-h h2{margin:0;font-family:var(--f-num);font-size:13px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--ink)}
.repo-seg{display:flex;border:1px solid var(--line-strong);border-radius:4px;overflow:hidden}
.repo-seg button{appearance:none;border:0;border-left:1px solid var(--line-strong);
  background:var(--surface);color:var(--ink-2);font:inherit;font-size:13px;padding:6px 12px;
  cursor:pointer;white-space:nowrap}
.repo-seg button:first-child{border-left:0}
.repo-seg button:hover{background:var(--surface-2);color:var(--ink)}
.repo-seg button[aria-selected="true"]{background:#16243A;color:#fff;font-weight:600}
.repo-seg button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
/* The header's tabs scroll sideways rather than clip: at a narrow width the
   last of seven was cut off with no way to reach it (D155) */
.repo-h>.repo-seg{max-width:100%;min-width:0;overflow-x:auto;scrollbar-width:thin}
.repo-h>.repo-seg button{flex:0 0 auto}
.repo-src{font-family:var(--f-num);font-size:12.5px;color:var(--ink-3);white-space:nowrap}
/* The header's navigation (D212): Models and four menus that open on hover,
   or - for the keyboard and a touch - on Enter, Space, Down or a tap. A menu's button names the page
   it is on; the page's own item is ticked. The menu hangs from its button
   with no gap, so the pointer crossing to it never shuts it. */
.repo-nav{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}
.rn-grp{position:relative}
.rn-btn{appearance:none;display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line-strong);
  border-radius:4px;background:var(--surface);color:var(--ink-2);font:inherit;font-size:13px;padding:6px 11px;
  cursor:pointer;white-space:nowrap}
.rn-btn:hover,.rn-grp:hover>.rn-btn,.rn-grp.open>.rn-btn{background:var(--surface-2);color:var(--ink)}
.rn-grp.on>.rn-btn{background:#16243A;border-color:#16243A;color:#FFF;font-weight:600}
.rn-cur{font-weight:600}
.rn-car{font-size:9px;opacity:.7;margin-left:2px}
.rn-menu{display:none;position:absolute;left:0;top:100%;padding-top:4px;z-index:60}
.rn-grp:hover>.rn-menu,.rn-grp.open>.rn-menu{display:block}
.rn-grp.shut>.rn-menu{display:none}
/* the last menu opens from its right edge, so it never runs off the console */
.rn-grp:last-child>.rn-menu{left:auto;right:0}
.rn-list{display:grid;min-width:240px;padding:4px;background:var(--surface);border:1px solid var(--line-strong);
  border-radius:6px;box-shadow:0 10px 28px rgba(16,24,40,.16)}
.rn-item{appearance:none;display:flex;align-items:center;width:100%;border:0;background:none;color:var(--ink-2);
  font:inherit;font-size:13px;padding:7px 10px;border-radius:4px;cursor:pointer;text-align:left;white-space:nowrap}
.rn-item:hover,.rn-item:focus{background:var(--surface-2);color:var(--ink)}
.rn-item[aria-current="page"]{color:var(--ink);font-weight:600}
.rn-item[aria-current="page"]::after{content:"\2713";margin-left:auto;padding-left:14px;color:var(--accent)}
.rn-btn:focus-visible,.rn-item:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.repo-nav .n{margin-left:6px;font-family:var(--f-num);font-size:11px;font-weight:700;background:var(--surface-2);
  color:var(--ink-2);border-radius:8px;padding:0 6px;line-height:16px;display:inline-block;vertical-align:middle}
.rn-grp.on>.rn-btn .n{background:rgba(255,255,255,.22);color:#FFF}
.repo-h .repo-src{margin-left:auto}
/* the Lock exported content switch (D272), just left of the catalogue's date */
.repo-h .repo-lock{margin-left:auto;display:inline-flex}
.repo-h .repo-lock + .repo-src{margin-left:0}
.repo-lock .sv-cswitch{font-size:12.5px;white-space:nowrap;--sv-frame:var(--line-strong)}
.dialog.repo .dlg-close{position:static;margin-left:4px}
.repo-b{display:grid;grid-template-columns:232px 300px minmax(0,1fr);min-height:0}
/* The Sleeves view at the catalogue's width, so switching between the two
   does not jump (D115). */
.dialog.repo.sleeves{width:min(1560px,calc(100vw - 32px))}
.repo-pane{border-right:1px solid var(--line);min-height:0;overflow:auto;display:flex;flex-direction:column}
.repo-pane:last-child{border-right:0}
.repo-pane-h{font-family:var(--f-num);font-size:11.5px;font-weight:700;letter-spacing:.14em;
  text-transform:uppercase;color:var(--ink-3);padding:14px 16px 8px;display:flex;align-items:center;
  gap:8px;flex:0 0 auto;min-height:44px}
.repo-pane-h .btn{margin-left:auto;padding:5px 10px;font-size:11px}
.repo-fixed{display:inline-block;font-family:var(--f-num);font-size:10.5px;font-weight:700;
  letter-spacing:.08em;text-transform:uppercase;color:var(--ink-2);background:var(--surface-2);
  border-radius:8px;padding:0 6px;line-height:16px;vertical-align:middle}
.repo-none{margin:10px 16px;font-size:13px;color:var(--ink-3)}
/* ── the sleeve search box (C1), in the Sleeves view's bar since D156 ── */
.repo-find{display:flex;align-items:center;gap:6px;margin:8px 12px 6px;padding:0 8px;
  border:1px solid var(--line-strong);border-radius:4px;background:var(--surface);color:var(--ink-3)}
.repo-find input{border:0;background:none;font:inherit;font-size:13px;color:var(--ink);
  padding:6px 0;width:100%;outline:none;min-width:0}
.repo-find input::-webkit-search-cancel-button{-webkit-appearance:none}
.repo-find kbd{font-family:var(--f-num);font-size:10.5px;border:1px solid var(--line-strong);
  border-radius:3px;padding:0 5px;color:var(--ink-3);background:var(--surface-2)}
.repo-find:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px rgba(31,95,191,.18)}
/* ── the editor's own actions (A2) ──
   Archiving and adding an edition act on the sleeve being edited, so they sit
   where it is named rather than in the footer beside Save. */
.repo-ed-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 14px;
  padding-bottom:10px;border-bottom:1px solid var(--line)}
.repo-ed-where{flex:1 1 auto;min-width:0;font-family:var(--f-num);font-size:11.5px;
  letter-spacing:.06em;color:var(--ink-3);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.repo-ed-act{appearance:none;border:1px solid var(--line-strong);background:var(--surface);
  border-radius:4px;padding:4px 9px;font-family:var(--f-num);font-size:11.5px;color:var(--ink-2);cursor:pointer}
.repo-ed-act:hover:not(:disabled){border-color:var(--ink-3);color:var(--ink)}
.repo-ed-act.danger{color:#9B1C1C;border-color:#F1B8B2}
.repo-ed-act.danger:hover:not(:disabled){background:#FDE8E8;border-color:#9B1C1C;color:#9B1C1C}
.repo-ed-act:disabled{opacity:.5;cursor:default}
.repo-ed-act:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.repo-ed-top.is-confirm{background:#FDE8E8;border:1px solid #F1B8B2;border-radius:5px;
  padding:10px 12px;margin-bottom:14px}
.repo-ed-warn{flex:1 1 220px;font-size:13px;color:#7A1D1D}
.repo-ed-top.is-confirm .btn{padding:5px 11px;font-size:12px}
/* a draft that outlived a reload (F1) */
.repo-kept{background:#E3EBFA;border-color:#B9CDF0!important;color:#1E4FA3}
.repo-kept .btn{padding:4px 10px;font-size:12px}
/* what the draft's state is, in the footer (F2) */
.repo-state{font-family:var(--f-num);font-size:12px;white-space:nowrap;color:var(--ink-3)}
.repo-state.is-dirty{color:#B45309;font-weight:700}
.repo-state.is-saved{color:#176A33}
/* the register: when and who are one cell (D3) */
.reg-tbl td.reg-when{white-space:nowrap;line-height:1.3}
.reg-tbl td.reg-when small{display:block;font-family:var(--f-num);font-size:11px;color:var(--ink-3)}
.reg-tbl td.reg-pwa{max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.repo-ed{padding:14px 20px 12px;gap:12px}
.repo-frow{display:grid;grid-template-columns:minmax(0,1fr) 220px;gap:14px}
.repo-fld{display:grid;gap:5px}
.repo-fld label{font-family:var(--f-num);font-size:12px;font-weight:700;letter-spacing:.08em;
  text-transform:uppercase;color:var(--ink-2)}
.repo-fld input[type=text]{border:1px solid var(--line-strong);border-radius:4px;padding:7px 10px;
  font:inherit;font-size:13.5px;background:var(--surface);color:var(--ink);min-height:34px;width:100%}
.repo-fld input[aria-invalid="true"]{border-color:#B42318}
.repo-fld .ro{border:1px solid var(--line-strong);border-radius:4px;padding:7px 10px;font-size:13.5px;
  color:var(--ink-3);background:var(--surface-2);min-height:34px;display:flex;align-items:center;gap:6px}
.repo-prods{border:1px solid var(--line-strong);border-radius:6px}
.repo-prods .ph,.repo-prods .pr{display:grid;grid-template-columns:62px minmax(0,1fr) 96px 32px;
  align-items:center;gap:10px;padding:8px 12px}
.repo-prods .ph{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.1em;
  text-transform:uppercase;color:var(--ink-3);border-bottom:1px solid var(--line);background:var(--surface-2)}
.repo-prods .pr{border-bottom:1px solid var(--line);position:relative}
/* a row moved within its sleeve: a grip to drag, and up and down (D201) */
.repo-mv{display:inline-flex;align-items:center;gap:3px;white-space:nowrap}
.repo-grip{cursor:grab;color:var(--ink-3);padding:2px 3px;letter-spacing:-2px;user-select:none;-webkit-user-select:none}
.repo-mb{appearance:none;border:1px solid var(--line-strong);background:var(--surface);border-radius:3px;width:21px;height:22px;
  font-size:12px;line-height:1;padding:0;cursor:pointer;color:var(--ink-2)}
.repo-mb:hover:not(:disabled){border-color:var(--accent);color:var(--ink)}
.repo-mb:disabled{opacity:.3;cursor:default}
.repo-mb:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
[data-reporow].dragging{opacity:.45}
.repo-prods .pr.drop-before,tr.drop-before>td{box-shadow:inset 0 2px 0 #1F5FBF}
.repo-prods .pr.drop-after,tr.drop-after>td{box-shadow:inset 0 -2px 0 #1F5FBF}
.nc-pt td.nc-mvc,.sv-pt td.nc-mvc{width:1%;white-space:nowrap;padding-right:2px}
.sv-orderbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;margin:0 0 10px;padding:9px 12px;
  border:1px solid #E3B341;background:#FFF8EB;border-radius:6px;font-size:13px}
.sv-orderbar span{margin-right:auto}
/* the product held below a row's minimum (D192), under the row */
.repo-alt{grid-column:1 / -1;display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;
  font-size:12.5px;color:var(--ink-3);padding:0 0 8px}
.repo-alt select{max-width:100%;min-width:0;font:inherit;font-size:12.5px;color:var(--ink);
  padding:3px 6px;border:1px solid var(--line-strong);border-radius:5px;background:var(--surface)}
.nc-alt td{padding-top:0 !important;border-top:0 !important}
.repo-pick{appearance:none;background:none;border:1px solid transparent;border-radius:4px;
  text-align:left;font:inherit;padding:4px 6px;display:grid;gap:1px;min-width:0;cursor:pointer;
  color:var(--ink);line-height:1.3}
.repo-pick:hover{border-color:var(--line-strong)}
.repo-pick b{font-weight:500;font-size:13.5px}
.repo-pick small{font-family:var(--f-num);font-size:12px;color:var(--ink-2)}
.repo-pick.empty b{color:var(--ink-3);font-weight:400}
.repo-pick .warn{color:#B45309;font-weight:600}
.repo-w{font-family:var(--f-num);font-size:13.5px;text-align:right;border:1px solid var(--line-strong);
  border-radius:4px;padding:5px 8px;width:96px;background:var(--surface);color:var(--ink)}
.repo-rm{appearance:none;background:none;border:0;color:var(--ink-3);font-size:18px;line-height:1;
  cursor:pointer;padding:4px}
.repo-rm:hover{color:#9B1C1C}
.repo-search{width:100%;border:1px solid var(--accent);border-radius:4px;padding:6px 10px;
  font:inherit;font-size:13.5px;box-shadow:0 0 0 3px rgba(31,95,191,.18);background:var(--surface);color:var(--ink)}
.repo-menu{position:absolute;left:12px;right:12px;top:calc(100% - 2px);background:var(--surface);
  border:1px solid var(--line-strong);border-radius:6px;box-shadow:0 10px 30px rgba(12,24,44,.18);
  z-index:5;max-height:280px;overflow:auto;margin:0;padding:0;list-style:none}
.repo-menu li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;padding:8px 12px;
  border-bottom:1px solid var(--line);cursor:pointer;font-size:13px;line-height:1.3}
.repo-menu li:hover{background:var(--surface-2)}
.repo-menu li[aria-selected="true"]{background:#E3EBFA}
.repo-menu li b{font-weight:500}
.repo-menu li small{display:block;color:var(--ink-2);font-family:var(--f-num);font-size:12px}
.repo-menu .grp{font-family:var(--f-num);font-size:11.5px;color:#1E4FA3;background:#E3EBFA;
  border-radius:9px;padding:1px 8px;align-self:center;white-space:nowrap}
.repo-menu .hint{display:block;padding:6px 12px;font-family:var(--f-num);font-size:11.5px;
  color:var(--ink-3);background:var(--surface-2);cursor:default;border-bottom:0}
.repo-tot{display:grid;grid-template-columns:minmax(0,1fr) 96px 32px;gap:10px;padding:9px 12px;
  font-family:var(--f-num);font-size:13px;font-weight:700;background:var(--surface-2)}
.repo-tot .ok{color:#176A33;text-align:right}
.repo-tot .bad{color:#9B1C1C;text-align:right}
.repo-add{align-self:start;margin-top:8px}
.repo-problems{margin:0;font-size:12.5px;color:#7A4A0A}
.repo-prov{font-family:var(--f-num);font-size:12px;color:var(--ink-3);margin:auto 0 0;line-height:1.5}
.repo-empty,.repo-loading{margin:20px;color:var(--ink-3);font-size:14px}
.repo-notice{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:9px 20px;
  background:#FEF3C7;color:#7A4A0A;font-size:13px;border-bottom:1px solid #F3D48A}
.repo-notice .btn{padding:5px 10px;font-size:11px}
.repo-ed .repo-notice{border:1px solid #F3D48A;border-radius:4px;padding:9px 12px}
.repo-f{display:flex;align-items:center;gap:10px;padding:10px 20px;border-top:1px solid var(--line-strong);
  background:var(--surface-2)}
.repo-f .spacer{flex:1}
.repo-f .md-err{margin:0;padding:6px 10px}
.btn.btn-danger{color:#9B1C1C;border-color:#F1B8B2;background:var(--surface)}
.btn.btn-danger:hover{background:#FDE8E8}
/* the two answers only a new sleeve gives */
.repo-fld select{border:1px solid var(--line-strong);border-radius:4px;padding:7px 10px;
  font:inherit;font-size:13.5px;background:var(--surface);color:var(--ink);min-height:34px;width:100%}
.repo-vars{display:flex;flex-wrap:wrap;gap:6px 14px}
.repo-var{display:inline-flex;align-items:center;gap:6px;font-size:13px;color:var(--ink);cursor:pointer}
.repo-var.off{color:var(--ink-3);cursor:not-allowed}
/* ── editions (D89) ──
   A name's editions sit together under it in the list, indented, each
   saying which portfolios it is for. In the editor the edition is one
   field: the label, then the rules as rows of chips - one row per rule,
   rules being alternatives - and under them the count the server gives
   back, green when it is clean and red when it collides. */
.repo-edn .repo-sub{font-size:12px;color:var(--ink-3);line-height:1.45}
.repo-rules{display:grid;gap:8px}
.repo-rule{border:1px solid var(--line-strong);border-radius:6px;padding:8px 10px 6px;display:grid;gap:6px;
  background:var(--surface)}
.repo-rule-h{display:flex;align-items:center;justify-content:space-between;font-family:var(--f-num);
  font-size:11px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-2)}
.repo-rule-h small{font-weight:400;letter-spacing:.04em;color:var(--ink-3);margin-left:6px;text-transform:none}
.repo-rule-h .repo-rm{position:static;width:22px;height:22px}
.repo-rule-f{display:grid;grid-template-columns:78px minmax(0,1fr);gap:8px;align-items:start}
.repo-rule-f .lbl{font-size:12px;color:var(--ink-2);padding-top:3px}
.repo-rule-f .chips{display:flex;flex-wrap:wrap;gap:4px}
.repo-chip{display:inline-flex;align-items:center;gap:4px;font-size:12px;color:var(--ink);cursor:pointer;
  border:1px solid var(--line-strong);border-radius:999px;padding:2px 9px 2px 6px;background:var(--surface);
  line-height:18px;user-select:none}
.repo-chip:hover{border-color:var(--accent)}
.repo-chip.on{background:#E3EBFA;border-color:#1E4FA3;color:#1E4FA3;font-weight:600}
.repo-chip input{margin:0;width:12px;height:12px;accent-color:#1E4FA3}
.repo-applies{margin:2px 0 0;font-size:12.5px;color:var(--ink-2);line-height:1.45}
.repo-applies.ok{color:#176A33}
.repo-applies.bad{color:#9B1C1C}
.rev-rules{margin:-4px 0 6px;font-family:var(--f-num);font-size:11.5px;color:var(--ink-3);letter-spacing:.02em}
/* the context menu on a sleeve: inside the dialog, clamped off its edges */
.repo-ctx{position:absolute;z-index:8;min-width:238px;background:var(--surface);
  border:1px solid var(--line-strong);border-radius:6px;box-shadow:0 12px 34px rgba(12,24,44,.24);
  padding:6px 0;display:grid}
.repo-ctx .h{margin:0;padding:7px 12px 6px;font-size:13.5px;font-weight:600;color:var(--ink);
  border-bottom:1px solid var(--line)}
.repo-ctx .h small{display:block;font-family:var(--f-num);font-size:11.5px;font-weight:400;color:var(--ink-3)}
.repo-ctx .lbl{margin:0;padding:8px 12px 4px;font-family:var(--f-num);font-size:10.5px;font-weight:700;
  letter-spacing:.12em;text-transform:uppercase;color:var(--ink-3)}
.repo-ctx .none{margin:0;padding:2px 12px 8px;font-size:12.5px;color:var(--ink-3)}
.repo-ctx .sep{margin:5px 0;border-top:1px solid var(--line)}
.repo-mi{appearance:none;background:none;border:0;text-align:left;font:inherit;font-size:13px;
  color:var(--ink);padding:7px 12px;cursor:pointer;width:100%}
.repo-mi:hover:not(:disabled){background:#E3EBFA;color:#1E4FA3}
.repo-mi:disabled{color:var(--ink-3);cursor:not-allowed}
.repo-mi.danger{color:#9B1C1C}
.repo-mi.danger:hover:not(:disabled){background:#FDE8E8;color:#9B1C1C}
.repo-mi:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
/* ── the record: history and removed sleeves (D65) ──
   The history sits under the editor as a closed drawer, because most visits
   are to change a sleeve rather than to read what it was. Open, it is a
   ladder of revisions newest first: the change summary always visible, the
   whole composition one click further. The version in force is marked, and
   only the others offer to be put back - restoring what is already there is
   not an action, it is a no-op with a button. */
.repo-hist{margin:10px 0 0;border-top:1px solid var(--line)}
.repo-histh{display:flex;align-items:center;gap:8px;width:100%;appearance:none;background:none;
  border:0;font:inherit;font-family:var(--f-num);font-size:12px;font-weight:700;
  letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3);
  padding:10px 0 9px;cursor:pointer;text-align:left}
.repo-histh:hover{color:var(--accent)}
.repo-histh .n{margin-left:auto;letter-spacing:0;text-transform:none;font-weight:400;
  font-size:12px;color:var(--ink-3)}
.repo-histh .rev-caret{transition:transform .15s ease}
.repo-hist.open .repo-histh .rev-caret{transform:rotate(90deg)}
.repo-hist.open .repo-histh{color:var(--ink-2)}
.repo-hist-b{max-height:260px;overflow-y:auto;margin:0 -20px;padding:0 20px 8px;
  border-top:1px solid var(--line)}
.rev{border-bottom:1px solid var(--line)}
.rev:last-child{border-bottom:0}
.rev-h{display:flex;align-items:center;gap:10px;width:100%;appearance:none;background:none;
  border:0;font:inherit;color:var(--ink);padding:9px 0;cursor:pointer;text-align:left}
.rev-h:hover{color:var(--accent)}
.rev-n{font-family:var(--f-num);font-size:11.5px;font-weight:700;color:var(--ink-3);
  background:var(--surface-2);border-radius:9px;padding:1px 7px;line-height:16px;flex:none}
.rev.now .rev-n{background:#E3EBFA;color:#1E4FA3}
.rev-what{display:grid;gap:1px;min-width:0}
.rev-what b{font-size:13px;font-weight:600}
.rev-what small{font-family:var(--f-num);font-size:11.5px;color:var(--ink-3)}
.rev-now{margin-left:auto;font-family:var(--f-num);font-size:10.5px;font-weight:700;
  letter-spacing:.08em;text-transform:uppercase;color:#176A33;background:#E7F4EC;
  border-radius:8px;padding:0 6px;line-height:16px;flex:none}
.rev-caret{margin-left:auto;color:var(--ink-3);font-size:15px;line-height:1;flex:none}
.rev-now + .rev-caret{margin-left:8px}
.rev.open .rev-caret{transform:rotate(90deg)}
.rev-changes{margin:0 0 8px;padding:0 0 0 32px;list-style:none;display:grid;gap:2px}
.rev-changes li{font-size:12px;color:var(--ink-2);line-height:1.4;position:relative}
.rev-changes li::before{content:"";position:absolute;left:-11px;top:7px;width:4px;height:4px;
  border-radius:50%;background:var(--line-strong)}
.rev-b{padding:0 0 10px 32px}
.rev-name{margin:0 0 6px;font-size:13px;font-weight:600}
.rev-name small{font-weight:400;color:var(--ink-3);font-size:12px}
.rev-products{margin:0;padding:0;list-style:none;display:grid;gap:3px}
.rev-products li{display:grid;grid-template-columns:56px minmax(0,1fr);gap:8px;
  font-size:12.5px;line-height:1.4}
.rev-products .w{font-family:var(--f-num);font-weight:700;text-align:right;color:var(--ink-2)}
.rev-products .warn{color:#B45309;font-weight:600}
.rev-products.big li{font-size:13.5px;padding:3px 0;border-bottom:1px solid var(--line)}
.rev-products.big li:last-child{border-bottom:0}
.rev-put{margin-top:10px;padding:5px 11px;font-size:11.5px}
/* ── the archive and the activity feed (D66) ──
   Two more views on the same dialog, both wearing the catalogue's chrome so
   that one set of habits serves all three tables. The archive is a filing
   cabinet: a searchable table of what left the library, a batch tick, and a
   drawer for one sleeve with its history and the way back. The feed is a
   story: the record newest first, a day at a time, a sentence per change. */
.repo-seg [role="tab"] .n{margin-left:6px;font-family:var(--f-num);font-size:11px;font-weight:700;
  background:var(--surface-2);color:var(--ink-2);border-radius:8px;padding:0 6px;line-height:16px;
  display:inline-block;vertical-align:middle}
.repo-seg [role="tab"][aria-selected="true"] .n{background:rgba(255,255,255,.22);color:#FFF}

.arc-tools .cat-search,.act-tools .cat-search{flex:0 1 300px;min-width:200px}
.arc-sel{display:inline-flex;align-items:center;gap:6px;font-family:var(--f-num);font-size:12px;
  color:var(--ink-2);background:var(--surface);border:1px solid var(--line-strong);border-radius:14px;
  padding:0 4px 0 10px;height:28px}
.arc-sel>span{white-space:nowrap}
.arc-sel.on{border-color:var(--accent);background:#E3EBFA;color:#1E4FA3}
.arc-sel select{appearance:none;-webkit-appearance:none;border:0;background:transparent;font:inherit;
  font-size:12px;font-weight:700;color:inherit;padding:0 18px 0 2px;height:26px;cursor:pointer;
  max-width:190px;text-overflow:ellipsis;
  background-image:linear-gradient(45deg,transparent 50%,currentColor 50%),linear-gradient(135deg,currentColor 50%,transparent 50%);
  background-position:calc(100% - 10px) 11px,calc(100% - 6px) 11px;background-size:4px 4px,4px 4px;background-repeat:no-repeat}
.arc-sel select:focus-visible{outline:2px solid var(--accent);outline-offset:-2px;border-radius:12px}
.arc-export{margin-left:4px;padding:5px 10px;font-size:11px;text-decoration:none}
.arc-b{display:flex;flex-direction:column;min-height:0;flex:1}
.arc-tblwrap{flex:1;min-height:180px}
.arc-tbl td b{font-weight:600}
.arc-tbl td .mut,.arc-tbl td.mut{color:var(--ink-3)}
.arc-tbl .pinc input{width:14px;height:14px;margin:0;vertical-align:middle;cursor:pointer;accent-color:var(--accent)}
.arc-tbl tr.pin td{background:#F0F4FB}
.arc-tbl tr.on td{background:#E3EBFA}
.arc-tbl tr[data-arcrow]{cursor:pointer}
.arc-status{white-space:nowrap}
.arc-badge{font-family:var(--f-num);font-size:10px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;
  border-radius:8px;padding:1px 7px;line-height:16px;display:inline-block}
.arc-badge.gone{background:#FDE8E8;color:#9B1C1C}
.arc-badge.live{background:#E7F4EC;color:#176A33}
.arc-detail{border-top:1px solid var(--line-strong);background:var(--surface);padding:14px 20px 12px;
  max-height:44%;overflow-y:auto;flex:none}
.arc-dh{display:flex;align-items:flex-start;gap:16px;flex-wrap:wrap}
.arc-dh h3{margin:0;font-size:17px;font-weight:700}
.arc-dh p{margin:2px 0 0;font-size:13px;color:var(--ink-2)}
.arc-dh .repo-prov{margin:5px 0 0}
.arc-dact{margin-left:auto;display:flex;align-items:center;gap:10px;flex-wrap:wrap;justify-content:flex-end}
.arc-dact .repo-problems{max-width:34ch;text-align:right}
.arc-dclose{position:static;margin-left:4px}
.arc-db{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:0 28px;margin-top:12px}
.arc-db .repo-hist{margin-top:0;border-top:0}
.arc-db .repo-hist-b{margin:0;padding:0 0 4px;max-height:220px}
.arc-lbl{padding:0 0 6px;border-bottom:0}
.arc-f .repo-src + .spacer{flex:1}
/* the feed */
.act-chips{display:inline-flex;gap:4px;flex-wrap:wrap}
.act-chip{appearance:none;background:var(--surface);border:1px solid var(--line-strong);border-radius:14px;
  font:inherit;font-family:var(--f-num);font-size:12px;font-weight:700;color:var(--ink-2);padding:0 9px;
  height:28px;cursor:pointer;display:inline-flex;align-items:center;gap:6px}
.act-chip .n{font-weight:400;color:var(--ink-3)}
.act-chip.on{background:#E3EBFA;border-color:var(--accent);color:#1E4FA3}
.act-chip.on .n{color:#1E4FA3}
.act-chip.off{opacity:.5}
.act-chip:hover:not(.off){border-color:var(--accent)}
.act-chip:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.act-b{flex:1;overflow-y:auto;min-height:200px;background:var(--surface)}
.act-day{position:sticky;top:0;z-index:1;margin:0;padding:11px 20px 6px;font-family:var(--f-num);font-size:11px;
  font-weight:700;letter-spacing:.11em;text-transform:uppercase;color:var(--ink-3);background:var(--surface-2);
  border-bottom:1px solid var(--line)}
.act-ev{display:grid;grid-template-columns:52px minmax(0,1fr) auto;gap:14px;padding:10px 20px;
  border-bottom:1px solid var(--line);align-items:start}
.act-ev .t{font-family:var(--f-num);font-size:12px;color:var(--ink-3);padding-top:2px}
.act-ev .w p{margin:0;font-size:13.5px}
.act-ev .w p b{font-weight:600}
.act-ev .w .mut{color:var(--ink-2)}
.act-ev .w small{display:block;font-family:var(--f-num);font-size:11.5px;color:var(--ink-3);margin-top:1px}
.act-changes{margin:5px 0 0;padding-left:14px}
.act-changes li::before{left:-10px}
.act-ev .a{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}
.act-btn{padding:4px 9px;font-size:11px}
.act-badge{font-family:var(--f-num);font-size:10px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;
  border-radius:8px;padding:1px 7px;line-height:16px;display:inline-block;vertical-align:middle;margin:0 2px}
.act-badge.created,.act-badge.imported,.act-badge.seeded,.act-badge.baseline{background:var(--surface-2);color:var(--ink-2)}
.act-badge.updated{background:#E3EBFA;color:#1E4FA3}
.act-badge.reverted,.act-badge.restored{background:#FEF3C7;color:#7A4A0A}
.act-badge.deleted{background:#FDE8E8;color:#9B1C1C}
.act-badge.disabled{background:#EEF0F3;color:#4A5568}
.act-badge.enabled{background:#E3F2E8;color:#155F2E}
.act-none{padding:24px 20px;margin:0}
.act-more{padding:14px 20px 18px;text-align:center}
/* ── the proposal register (D69) ──
   A fifth table on the same dialog, in the catalogue's chrome. The list is
   dense and named-column; the open proposal sits below it with its two
   pictures behind a segmented toggle and the workbook one click away. The
   pictures are indented tables in their own right, so a category reads as
   a group head and its assets or products as the rows under it. */
/* One width for every view that holds a table, so moving between the tabs
   never resizes the card (D115, D117). */
.dialog.repo.register{width:min(1560px,calc(100vw - 32px))}
.reg-tools .cat-search{flex:0 1 280px;min-width:180px}
.reg-tbl td b{font-weight:600}
.reg-tbl td .mut,.reg-tbl .mut{color:var(--ink-3)}
.reg-tbl tr[data-regrow]{cursor:pointer}
.reg-tbl th.num,.reg-tbl td.num{padding-right:22px}
.arc-badge.acc{background:#E3EBFA;color:#1E4FA3}
.arc-badge.mute{background:var(--surface-2);color:var(--ink-2)}
.arc-badge.warn{background:#FEF3C7;color:#7A4A0A}
.arc-badge.ok{background:#EAF5EE;color:#176A33}
/* custom sleeves (D170): a proposal built with one, the weight a custom sleeve
   replaced, and what it held */
.arc-badge.cus{background:#F1EBF9;color:#5B3591}
.reg-pic small.reg-was{display:block;font-weight:400;font-size:10.5px;color:var(--ink-3);text-decoration:line-through}
.reg-pic tr.reg-custom td{font-size:12px;color:var(--ink-2);padding-top:2px}
.reg-pic tr.reg-custom span{margin-right:10px}
.reg-pic tr.reg-custom .btn{font-size:12px;padding:2px 9px}

/* ── the register, laid out as a list and a pane (D116) ── */
/* The saved views come before the filters: one press for the question people
   actually arrive with, and the count is worth reading before it is pressed. */
.reg-views{display:flex;gap:6px;flex-wrap:wrap;padding:8px 16px 7px;border-bottom:1px solid var(--line);
  background:var(--surface)}
.reg-view{font-family:var(--f-body);font-size:12.5px;padding:6px 11px;border-radius:14px;cursor:pointer;
  border:1px solid var(--line-strong);background:var(--surface);color:var(--ink-2);white-space:nowrap;transition:.14s}
.reg-view:hover{border-color:var(--accent);color:var(--accent)}
.reg-view b{font-family:var(--f-num);font-weight:700;margin-left:6px;color:var(--ink-3)}
.reg-view.on{background:#16243A;border-color:#16243A;color:#fff;font-weight:600}
.reg-view.on b{color:#AFC3DE}
.reg-view:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.reg-filters{border-bottom:1px solid var(--line);background:var(--surface)}
/* what the rows in force come to, before a row is read */
.reg-stat{display:flex;gap:10px 26px;flex-wrap:wrap;margin:0;padding:9px 16px;
  border-bottom:1px solid var(--line);background:var(--surface)}
.reg-stat div{min-width:0}
.reg-stat dt{font-family:var(--f-num);font-size:9.5px;letter-spacing:.1em;text-transform:uppercase;
  color:var(--ink-3);margin:0}
.reg-stat dd{margin:1px 0 0;font-family:var(--f-num);font-size:15px;font-weight:600;color:var(--ink)}
/* the list and the record, side by side: reading one costs no rows */
.reg-b{display:grid;grid-template-columns:minmax(0,1fr);min-height:0}
.reg-b.open{grid-template-columns:minmax(0,1.1fr) minmax(0,1fr)}
.reg-b>.reg-list{min-height:0}
.reg-pane{min-width:0;min-height:0;overflow-y:auto;border-left:1px solid var(--line-strong);background:var(--bg)}
.reg-pane .reg-detail{max-height:none;border-top:0;background:transparent}
.reg-pane .arc-dh{flex-direction:column;gap:8px}
.reg-pane .arc-dact{margin-left:0;justify-content:flex-start}
.reg-pane .reg-pic-wrap{overflow-x:auto}
/* the id everything quotes, as a control rather than text to select */
.reg-uid{font-family:var(--f-num);font-size:12.5px;letter-spacing:.02em;color:var(--ink-2);
  background:none;border:0;border-bottom:1px dashed var(--line-mid);padding:1px 0;cursor:pointer}
.reg-uid:hover{color:var(--accent);border-bottom-color:var(--accent)}
.reg-uid:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.reg-uid.copied{color:#176A33;border-bottom-color:#176A33}
.reg-uid.copied::after{content:" copied";font-size:10px;letter-spacing:.08em;text-transform:uppercase}
/* The register has no tick column to borrow a gutter from, so its first
   cell sat 10px off the card's edge. 16px puts the first column on the same
   line as the search box, the view chips and the summary above it (D118). */
.reg-tbl th:first-child,.reg-tbl td:first-child{padding-left:16px}
.reg-tbl th:last-child,.reg-tbl td:last-child{padding-right:16px}
.reg-tbl td.reg-size{line-height:1.3}
.reg-tbl td.reg-size small{display:block;font-family:var(--f-num);font-size:10.5px;color:var(--ink-3);font-weight:400}
.reg-tbl td.reg-pwa small{display:block;font-family:var(--f-num);font-size:10.5px;color:var(--ink-3)}
@media (max-width:1100px){
  /* too narrow for two columns: the record goes back under the table, where
     it is the only thing that fits */
  .reg-b.open{grid-template-columns:minmax(0,1fr)}
  .reg-pane{border-left:0;border-top:1px solid var(--line-strong);max-height:52%}
}
.reg-detail{max-height:52%}
.reg-detail .arc-dact .repo-seg{margin-left:6px}
.reg-detail .arc-dact .btn-primary{text-decoration:none}
.reg-detail .repo-prov b.warn{color:#7A4A0A;font-weight:700}
.reg-pic-wrap{margin-top:12px;overflow-x:auto}
.reg-pic{width:100%}
.reg-pic th{position:static}
.reg-pic tr.grp td{background:var(--surface-2);font-weight:600}
.reg-pic td.sub{padding-left:26px;color:var(--ink-2)}
.reg-pic td.num{font-family:var(--f-num);text-align:right;white-space:nowrap}
.reg-pic th.num{text-align:right}
/* one portfolio, two columns: stretched to the drawer the weight sits a screen away
   from its label. Outranks .cat-tbl's own width rule by specificity. */
.reg-pic-wrap table.reg-pic-one{width:auto;min-width:480px;max-width:720px}
.reg-f .repo-src + .spacer{flex:1}
/* ── the admin entry points (D62) ──
   Two glyphs, three places, one job each: the rail's utility bar is where the
   tools LIVE, the icon on the sleeve tier is the shortcut from the thing that
   needs fixing, and the landing tiles are for an admin who came to maintain
   the library rather than write a proposal. All three hidden unless the
   schema says canAdmin. */
.rail-admin-bar{position:sticky;bottom:0;margin-top:auto;z-index:2;
  display:flex;align-items:center;gap:8px;padding:9px 12px;
  background:#0E1C33;border-top:1px solid var(--rail-line)}
.rail-admin-cap{margin-right:auto;font-family:var(--f-num);font-size:10.5px;font-weight:700;
  letter-spacing:.14em;text-transform:uppercase;color:var(--rail-ink-3);white-space:nowrap}
.rail-admin-btn{width:32px;height:32px;flex:0 0 auto;display:grid;place-items:center;
  border:1px solid var(--rail-input-border,#52739C);border-radius:6px;
  color:var(--rail-ink-2);text-decoration:none;background:transparent;
  transition:background 120ms linear,color 120ms linear,border-color 120ms linear}
.rail-admin-btn svg{width:17px;height:17px;display:block}
.rail-admin-btn:hover{background:var(--rail-input-bg,#1D2F4B);color:#fff;border-color:#5590E4}
.rail-admin-btn:focus-visible{outline:2px solid var(--rail-focus,#8FB4FF);outline-offset:2px}
/* Collapsed, the bar is the only thing in the rail with anything to say: the
   caption goes and the glyphs stack down the 48px strip. */
body.rail-collapsed .rail-admin-cap{display:none}
body.rail-collapsed .rail-admin-bar{flex-direction:column;gap:6px;padding:9px 0}
body.rail-collapsed .rail-admin-btn{width:30px;height:30px}
/* the shortcut on the sleeve tier's own heading */
.tier-admin{width:24px;height:24px;flex:0 0 auto;display:grid;place-items:center;padding:0;
  border:1px solid transparent;border-radius:5px;background:none;color:var(--rail-ink-3);cursor:pointer}
.tier-admin svg{width:15px;height:15px;display:block}
.tier-admin:hover{color:#fff;border-color:var(--rail-input-border,#52739C)}
.tier-admin:focus-visible{outline:2px solid var(--rail-focus,#8FB4FF);outline-offset:1px}
.tier-h-r{display:flex;align-items:center;gap:9px}
/* ── the landing page's way into the library (D106) ──
   Aligned to the hero's own measure rather than bled to the edges: it is a
   footnote to the page, not a second surface laid over it. The role comes
   first and the destinations follow, so the strip explains its own presence
   before it offers anything.

   Everything here is inside #lpadmin, which is hidden outright for a
   non-admin, so none of it can leave a gap behind. */
/* In the landing grid's foot row, so it lines up with the copy above but
   sits at the bottom of the page rather than 38px under the last line of it.
   The margin is a floor for a short viewport, not the spacing itself (D108). */
.lp-admin{display:flex;align-items:center;gap:10px 22px;flex-wrap:wrap;
  width:100%;max-width:1120px;margin:56px auto 0;padding:14px 0 0;
  border-top:1px solid var(--line-strong)}
.lp-admin[hidden]{display:none}
.lp-admin-who{display:flex;align-items:center;gap:9px;font-size:13.5px;color:var(--ink-2)}
.lp-admin-who b{color:var(--ink);font-weight:600}
.lp-admin-role{font-family:var(--f-num);font-size:9.5px;font-weight:700;letter-spacing:.13em;
  text-transform:uppercase;background:#16243A;color:#fff;border-radius:3px;padding:2px 7px;white-space:nowrap}
/* The destinations sit at the far end, so the eye reads role first and the
   two groups cannot be mistaken for one list. */
.lp-admin-links{display:flex;align-items:center;gap:7px 14px;flex-wrap:wrap;margin-left:auto}
.lp-admin-dot{color:var(--line-mid)}
.lp-admin-links a{font-size:13.5px;color:var(--ink-2);text-decoration:none;
  border-bottom:1px solid transparent;padding-bottom:1px;transition:color 120ms linear}
.lp-admin-links a:hover{color:var(--accent);border-bottom-color:rgba(31,95,191,.4)}
.lp-admin-links a:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:2px}
/* Narrow, the two groups stack and the destinations lead: on a tablet the
   role is reassurance and the links are the reason the strip is there. */
@media (max-width:640px){
  .lp-admin{gap:9px;margin:36px auto 0}
  .lp-admin-links{margin-left:0;order:-1;width:100%;gap:6px 16px}
  .lp-admin-links a{font-size:14.5px}
  /* The separators go once the row can wrap: a dot is bound to its
     neighbours by nothing, so a wrap leaves one stranded at the end of a
     line. The gap separates them well enough on its own. */
  .lp-admin-dot{display:none}
}
/* ── the catalogue view (D58), laid out as the terminal (D63) ──
   A facet rail, a dense table with the figures on the right, a tray of pins
   that opens into a comparison, a side panel on demand. Density is the
   point; colour is only ever a constraint (liquidity, a minimum above the
   mandate, a product no sleeve holds) or a selection. */
.dialog.repo.catalogue{width:min(1560px,calc(100vw - 32px))}
.cat-tools{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:7px 16px;
  border-bottom:1px solid var(--line);background:var(--surface-2)}
.cat-search{display:flex;align-items:center;gap:6px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);padding:0 8px;width:270px;color:var(--ink-3)}
.cat-search input{border:0;background:none;font:inherit;font-size:13px;color:var(--ink);padding:6px 0;width:100%;outline:none}
.cat-search input::-webkit-search-cancel-button{-webkit-appearance:none}
.cat-search kbd{font-family:var(--f-num);font-size:10.5px;border:1px solid var(--line-strong);border-radius:3px;
  padding:0 5px;color:var(--ink-3);background:var(--surface-2)}
.cat-search:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px rgba(31,95,191,.18)}
.cat-density button{font-family:var(--f-num);font-size:11px;letter-spacing:.06em;text-transform:uppercase;padding:5px 10px}
.cat-chipwrap{position:relative}
.cat-chip{appearance:none;display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line-strong);
  border-radius:14px;background:var(--surface);padding:3px 10px;font-family:var(--f-num);font-size:12px;
  color:var(--ink-2);cursor:pointer;white-space:nowrap;line-height:1.4}
.cat-chip:hover{border-color:var(--ink-3)}
.cat-chip.on{background:#E3EBFA;border-color:#B9CDF0;color:#1E4FA3;font-weight:700}
.cat-chip b{color:var(--ink);font-weight:700}
.cat-chip .car{font-size:9px;color:var(--ink-3)}
.cat-menu{position:absolute;left:0;top:calc(100% + 4px);min-width:210px;background:var(--surface);
  border:1px solid var(--line-strong);border-radius:6px;box-shadow:0 10px 30px rgba(12,24,44,.18);
  z-index:6;padding:6px 0;display:grid}
.cat-opt{display:grid;grid-template-columns:auto 1fr;gap:8px;align-items:center;padding:4px 12px;
  font-size:13px;cursor:pointer;color:var(--ink)}
.cat-opt.fixed{color:var(--ink-3)}
.cat-opt:hover{background:var(--surface-2)}
.cat-clear{appearance:none;background:none;border:0;padding:0;font:inherit;font-family:var(--f-num);font-size:12px;
  color:#1E4FA3;cursor:pointer;text-decoration:underline}
.cat-menu .cat-clear{margin:6px 12px 2px;justify-self:start}
.cat-count{margin-left:auto;font-family:var(--f-num);font-size:12px;color:var(--ink-3);white-space:nowrap}
.cat-orphans{gap:6px 14px}
.cat-orphans>.cat-clear{color:inherit}
.cat-orphan-list{flex:1 0 100%;max-height:200px;overflow:auto;display:grid;gap:4px;padding-top:4px;
  border-top:1px solid #F3D48A}
.cat-orphan{display:grid;grid-template-columns:minmax(180px,max-content) minmax(0,1fr);gap:12px;font-size:12.5px}
.cat-orphan>span{min-width:0}
/* the body: rail, table (or comparison), and the panel over the right edge */
.cat-b{display:grid;grid-template-columns:208px minmax(0,1fr);min-height:0;position:relative}
.cat-facets{border-right:1px solid var(--line);overflow:auto;min-height:0;padding:6px 0 12px;background:var(--surface)}
.cat-fh{margin:0;padding:10px 14px 4px;font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:.14em;
  text-transform:uppercase;color:var(--ink-3)}
.cat-fo{display:flex;align-items:center;gap:8px;padding:3px 14px;font-size:12.5px;color:var(--ink);cursor:pointer;line-height:1.35}
.cat-fo:hover{background:var(--surface-2)}
.cat-fo input{margin:0;width:12px;height:12px;flex:0 0 auto;accent-color:var(--accent)}
.cat-fo .v{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cat-fo .n{margin-left:auto;font-family:var(--f-num);font-size:11.5px;color:var(--ink-3)}
.cat-fo.on{color:#1E4FA3;font-weight:600}
.cat-fo.on .n{color:#1E4FA3}
.cat-fo.off{color:var(--ink-3);cursor:not-allowed}
.cat-facets-clear{margin:12px 14px 0}
.cat-tblwrap{overflow:auto;min-height:0}
.cat-tblwrap:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
/* the catalogue's own table (the archive and the register borrow the class):
   the header, and banded the band under it, stand over the rows, and a row
   the keyboard scrolls to has to come to rest clear of them */
.cat-tblwrap.cat-main{scroll-padding-top:30px}
.cat-tblwrap.cat-main.grouped{scroll-padding-top:62px}
/* a whole number of pixels, where the type alone comes to 29.6: the bands
   hold under it at a fixed offset, and rows that start between pixels blur
   their rules */
.cat-main .cat-tbl thead th{height:30px}
.cat-tbl{border-collapse:separate;border-spacing:0;width:100%;font-size:12.5px}
.cat-tbl.comfortable{font-size:13px}
.cat-tbl th{position:sticky;top:0;background:var(--surface-2);border-bottom:1px solid var(--line-strong);
  padding:0;white-space:nowrap;z-index:2;text-align:left}
.cat-tbl th.num,.cat-tbl td.num{text-align:right}
.cat-tbl th.num .cat-sort{justify-content:flex-end}
/* exactly 40px, the left the product name sticks at beside it */
.cat-tbl th.pinc,.cat-tbl td.pinc{width:40px;min-width:40px;max-width:40px;box-sizing:border-box;padding:0 0 0 10px;
  position:sticky;left:0;z-index:3;background:var(--surface-2)}
.cat-tbl td.pinc{background:var(--surface);z-index:1}
.cat-sort{appearance:none;background:none;border:0;width:100%;display:flex;align-items:baseline;gap:4px;font-family:var(--f-num);
  font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3);font-weight:700;padding:8px 10px;
  cursor:pointer;text-align:inherit;line-height:1.2}
/* the grip on a head's right edge that sizes its column (D238) */
.cat-grip{position:absolute;top:0;right:-4px;width:9px;height:100%;cursor:col-resize;z-index:2;touch-action:none}
.cat-grip::after{content:"";position:absolute;top:22%;bottom:22%;left:4px;width:1px;background:var(--line-strong);opacity:0;
  transition:opacity 120ms linear}
.cat-tbl thead th:hover .cat-grip::after,.cat-tbl.sizing .cat-grip::after{opacity:1}
.cat-grip:hover::after,.cat-tbl.sizing .cat-grip:active::after{background:var(--accent);width:2px;opacity:1}
.cat-tbl.sizing,.cat-tbl.sizing *{cursor:col-resize!important;user-select:none}
.cat-sort small{font-size:9px;letter-spacing:.06em;color:var(--ink-3);font-weight:400}
.cat-sort:hover{color:var(--ink)}
.cat-sort.on{color:#1E4FA3}
.cat-sort.drv{font-style:italic;color:var(--ink-2)}
/* a header says it sorts before it has (D99): the arrows hang off the label,
   out of the flow, so a column is no wider for being pointed at */
.cat-sort .lb{position:relative;display:inline-flex;align-items:baseline;gap:4px}
.cat-sort:not(.on) .lb::after{content:"↕";position:absolute;left:calc(100% + 2px);top:0;opacity:0;font-size:10px;
  letter-spacing:0;font-weight:400;font-style:normal;transition:opacity 120ms linear}
.cat-tbl th:hover .cat-sort:not(.on) .lb::after,.cat-sort:not(.on):focus-visible .lb::after{opacity:.75}
.cat-sort:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.cat-tbl td{padding:0 10px;border-bottom:1px solid var(--line);white-space:nowrap;vertical-align:middle;color:var(--ink);
  height:34px}
.cat-tbl.comfortable td{height:40px}
.cat-tbl td.num{font-family:var(--f-num);font-variant-numeric:tabular-nums;font-size:12.5px}
.cat-tbl.comfortable td.num{font-size:13px}
.cat-tbl td.tk{font-family:var(--f-num);font-weight:700;letter-spacing:.02em}
.cat-tbl td.nm{white-space:nowrap;min-width:200px;position:sticky;left:40px;background:var(--surface);z-index:1;
  font-weight:500;box-shadow:inset -1px 0 0 var(--line)}
.cat-tbl td.nm b{font-weight:500}
.cat-tbl td.mute{color:var(--ink-3)}
/* ── the table says what it can do (D99) ──
   Rows open a panel, boxes pin, headers sort and the keyboard does all of
   it; this is where that shows. One order of precedence, held throughout:
   the sorted column's tint is the weakest mark, then the cursor, then a pin,
   then the open row - and the pointer, while it is there, over all of them. */
/* the chevron at the row's end: this opens. Pinned to the right edge, as
   the pin box and the name are to the left. */
.cat-tbl th.go,.cat-tbl td.go{position:sticky;right:0;width:30px;min-width:30px;padding:0 9px 0 0;text-align:right}
.cat-tbl td.go{background:var(--surface);z-index:1}
.cat-tbl td.go span{opacity:0;color:var(--accent);font-size:17px;font-weight:700;line-height:1;transition:opacity 120ms linear}
.cat-tbl tr[data-catrow]:hover td.go span,.cat-tbl tr.cur td.go span,.cat-tbl tr.on td.go span{opacity:1}
/* the header over the bands, and its two pinned corners over the header */
.cat-tbl thead th{z-index:3}
.cat-tbl thead th.pinc,.cat-tbl thead th.go{z-index:4}
/* the strategy's head is pinned beside the tick column, as its cells are (D301) */
.cat-tbl thead th.nm{left:40px;z-index:4;box-shadow:inset -1px 0 0 var(--line)}
/* the sorted column, its whole height: found from anywhere in the table,
   not only from its header. Opaque, because the name column is pinned and
   rows pass beneath it. */
.cat-tbl td.srt{background-color:#F3F7FD}
.cat-tbl th.srt{box-shadow:inset 0 -2px 0 var(--accent)}
.cat-tbl tr[data-catrow]{cursor:pointer}
.cat-tbl tr[data-catrow]:hover td{background-color:#EAF1FB}
.cat-tbl tr[data-catrow]:not(.pin):not(.cur):hover td.pinc{box-shadow:inset 3px 0 0 var(--line-mid)}
.cat-tbl tr[data-catrow]:hover .pinbox{border-color:var(--accent)}
/* The cursor's two lines are strips of background, not inset shadows: the
   columns' widths are fractions of a pixel, and an inset shadow on a cell
   that starts between pixels leaks a hairline of its colour down the cell's
   side - a rule between every column of the one row the eye is on. The
   states below set a colour and nothing else, so the strips survive them. */
.cat-tbl tr.cur td{background-color:#F5F8FD;box-shadow:none;
  background-image:linear-gradient(var(--accent),var(--accent)),linear-gradient(var(--accent),var(--accent));
  background-size:100% 1px;background-position:0 0,0 100%;background-repeat:no-repeat}
.cat-tbl tr.cur td.pinc{box-shadow:inset 3px 0 0 var(--accent)}
.cat-tbl tr.pin td{background-color:#F0F4FB}
.cat-tbl tr.pin td.pinc{box-shadow:inset 3px 0 0 var(--accent)}
.cat-tbl tr.on td{background-color:#E3EBFA}
/* the open row stays the open row under the pointer: deeper, never paler */
.cat-tbl tr.on[data-catrow]:hover td{background-color:#DCE6F8}
/* the keyboard's row is the cursor's row, and the cursor's marks are its focus ring */
.cat-tbl tr[data-catrow]:focus{outline:none}
.cat-tbl tr.dim td:not(.pinc){color:var(--ink-3)}
.cat-tbl tr.dim td.nm b{color:var(--ink-2)}
.cat-tbl td.pos{color:#176A33}
.cat-tbl td.neg{color:#9B1C1C}
.cat-tbl .veh{display:inline-block;font-family:var(--f-num);font-size:10.5px;font-weight:700;color:var(--ink-2);
  background:var(--surface-2);border-radius:3px;padding:0 5px;line-height:16px;letter-spacing:.04em}
.liq{display:inline-block;font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.04em;color:var(--ink-2);
  background:var(--surface-2);border-radius:8px;padding:0 7px;line-height:16px}
.liq.slow{color:#92600A;background:#FEF3C7}
.liq.lock{color:#9B1C1C;background:#FDE8E8}
.flag{display:inline-block;font-family:var(--f-num);font-size:10px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;
  color:#92600A;background:#FEF3C7;border-radius:8px;padding:0 6px;line-height:15px;margin-left:6px;vertical-align:1px}
.cat-tbl td.used.zero{color:#B45309;font-weight:700}
.cat-tbl td.cat-empty{white-space:normal;padding:22px 16px;color:var(--ink-2);font-size:13.5px;position:static}
.pinbox{appearance:none;width:14px;height:14px;border:1px solid var(--line-strong);border-radius:3px;background:var(--surface);
  cursor:pointer;padding:0;display:block;position:relative}
.pinbox.on{background:var(--accent);border-color:var(--accent)}
.pinbox.on::after{content:"";position:absolute;left:4px;top:1px;width:4px;height:8px;border:solid #fff;border-width:0 2px 2px 0;transform:rotate(45deg)}
.pinbox:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* the head's tick-all box, some ticked (D234) */
.pinbox.some{border-color:var(--accent)}
.pinbox.some::after{content:"";position:absolute;left:2px;top:5px;width:8px;height:2px;background:var(--accent)}
.pinbox:disabled{opacity:.4;cursor:default}
.cat-tray .more{font-family:var(--f-num);font-size:11.5px;color:var(--ink-2);align-self:center}
/* the ticked products withdrawn together (D234): asked over the catalogue */
.cat-bulk-scrim{position:absolute;inset:0;background:rgba(15,36,62,.32);z-index:30}
.cat-bulk{position:absolute;left:50%;top:48px;transform:translateX(-50%);width:min(560px,94%);max-height:calc(100% - 72px);overflow:auto;z-index:31;
  background:var(--surface);border:1px solid var(--line-strong);border-radius:10px;box-shadow:0 20px 50px rgba(16,24,40,.32);padding:16px 18px;display:grid;gap:8px}
.cat-bulk h3{margin:0;font-size:17px;color:var(--ink)}
.cat-bulk p{margin:0;font-size:13px;line-height:1.45;color:var(--ink)}
.cat-bulk .cat-bulk-held{border:1px solid #F3D48A;background:#FFFBEB;border-radius:6px;padding:8px 10px}
.cat-bulk .acts{display:flex;gap:8px;justify-content:flex-end;margin-top:4px}
/* the shadow that says the table carries on to the right (D99): over the
   rows rather than behind them, so a pinned or pointed-at row does not break
   it, and placed by the page against the chevron column and any scrollbar */
.cat-more{position:absolute;top:0;bottom:0;right:30px;width:14px;pointer-events:none;z-index:3;opacity:0;
  background:radial-gradient(farthest-side at 100% 50%,rgba(12,24,44,.24),rgba(12,24,44,0));transition:opacity 150ms linear}
.cat-more.on{opacity:1}
/* ── rows banded by sleeve category (D100) ──
   A band holds under the header until the next arrives. It laps the header
   by a pixel, and sits beneath it, so no display scaling can open a gap for
   the rows to show through. */
.cat-tbl tr.cat-band{cursor:pointer}
.cat-tbl tr.cat-band th{top:29px;z-index:2;height:32px;padding:0;background:#E9EEF5;text-align:left;
  border-bottom:1px solid var(--line-strong);box-shadow:inset 0 1px 0 var(--line-strong)}
.cat-tbl tr.cat-band:hover th{background:#DFE6F0}
.cat-fold{appearance:none;border:0;background:none;font:inherit;color:var(--ink);cursor:pointer;
  position:sticky;left:0;display:inline-flex;align-items:baseline;gap:12px;padding:0 12px;height:31px;line-height:31px}
.cat-fold:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.cat-fold b{font-weight:600;font-size:13px}
.cat-fold .n,.cat-fold .rng{font-family:var(--f-num);font-size:12px;color:var(--ink-2)}
.cat-fold .cst{font-family:var(--f-num);font-size:11px;font-weight:700;color:#92600A;background:#FEF3C7;border-radius:8px;
  padding:0 7px;line-height:16px}
.cat-fold .car{display:inline-block;width:10px;font-size:11px;color:var(--ink-2);transition:transform 150ms linear}
.cat-band.shut .car{transform:rotate(-90deg)}
/* the keys, above the tray (D99) */
.cat-keys{flex:0 0 auto;display:flex;align-items:center;gap:3px 16px;flex-wrap:wrap;padding:5px 16px;
  border-top:1px solid var(--line-strong);background:var(--surface-2);font-size:12px;color:var(--ink-2)}
.cat-keys .ttl{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--ink)}
.cat-keys .k{white-space:nowrap}
.cat-keys kbd{font-family:var(--f-num);font-size:10.5px;border:1px solid var(--line-strong);border-radius:3px;padding:0 5px;
  color:var(--ink);background:var(--surface);margin-right:4px}
/* the tray, in the footer */
.repo-f.cat-f{padding:8px 16px;gap:12px}
.cat-keys + .repo-f.cat-f{border-top-color:var(--line)}
.cat-tray{display:flex;align-items:center;gap:10px;flex:1;min-width:0}
.cat-tray .ttl{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--ink)}
.cat-tray .pins{display:flex;gap:6px;flex-wrap:wrap}
.cat-tray .pn{appearance:none;border:1px solid #B9CDF0;background:#E3EBFA;color:#1E4FA3;border-radius:4px;padding:2px 8px;
  font-family:var(--f-num);font-size:11.5px;font-weight:700;cursor:pointer}
.cat-tray .pn:hover{background:#D3DFF7}
.cat-tray .none{font-size:12.5px;color:var(--ink-3)}
.cat-tray .none kbd{font-family:var(--f-num);font-size:10.5px;border:1px solid var(--line-strong);border-radius:3px;padding:0 4px}
.cat-tray .cnt{font-family:var(--f-num);font-size:12px;color:var(--ink-3);white-space:nowrap}
.cat-tray .spacer{flex:1}
.cat-src{white-space:nowrap}
/* the comparison, in the table's place */
.cat-cmpwrap{overflow:auto;min-height:0;padding:14px 18px}
.cat-cmp{border-collapse:collapse;font-size:12.5px;min-width:520px}
.cat-cmp th{font-family:var(--f-num);font-size:11px;letter-spacing:.04em;color:var(--ink);padding:8px 12px;text-align:right;
  border-bottom:1px solid var(--line-strong);vertical-align:bottom;position:relative;min-width:120px}
.cat-cmp th:first-child{text-align:left;min-width:150px}
.cat-cmp th .t{display:block;font-size:12.5px;font-weight:700}
.cat-cmp th small{display:block;font-weight:400;color:var(--ink-3);font-size:10.5px;white-space:normal;max-width:160px;margin-left:auto}
.cat-unpin{position:absolute;top:2px;right:2px;appearance:none;border:0;background:none;color:var(--ink-3);font-size:14px;cursor:pointer;line-height:1}
.cat-unpin:hover{color:#9B1C1C}
.cat-cmp td{padding:6px 12px;border-bottom:1px solid var(--line);text-align:right;font-family:var(--f-num);
  font-variant-numeric:tabular-nums;color:var(--ink)}
.cat-cmp td:first-child{text-align:left;font-family:var(--f-body);color:var(--ink-2);font-size:12px}
.cat-cmp td.best{font-weight:700;color:#1E4FA3;background:#F0F4FB}
.cat-cmp tr.sec td{background:var(--surface-2);font-family:var(--f-num);font-size:10px;letter-spacing:.12em;text-transform:uppercase;
  color:var(--ink-3);padding-top:9px;text-align:left}
.cat-cmp-key{margin:12px 0 0;font-size:12px;color:var(--ink-3);max-width:70ch}
.cat-cmp-empty{padding:30px 20px;color:var(--ink-3);font-size:13.5px}
/* the panel: over the right edge, not in the layout */
.cat-detail{position:absolute;top:0;right:0;bottom:0;width:340px;background:var(--surface);border-left:1px solid var(--line-strong);
  box-shadow:-12px 0 30px rgba(12,24,44,.14);padding:16px 18px;display:flex;flex-direction:column;gap:12px;font-size:12.5px;
  overflow:auto;z-index:4}
.cat-detail .dlg-close,.dialog.repo .cat-detail .dlg-close{position:absolute;top:8px;right:10px;margin:0}
.cat-detail .eyeb{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--ink-3)}
.cat-detail h4{margin:0;font-size:16px;font-weight:600;line-height:1.25;color:var(--ink);padding-right:28px}
.cat-detail .tk{font-family:var(--f-num);font-size:12px;color:var(--ink-2);word-break:break-all}
.cat-mg{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px}
.cat-mg .m{border:1px solid var(--line);border-radius:5px;padding:7px 9px}
.cat-mg .m small{display:block;font-family:var(--f-num);font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.cat-mg .m b{font-family:var(--f-num);font-size:16px;font-weight:700;font-variant-numeric:tabular-nums;color:var(--ink)}
.cat-dl{display:grid;grid-template-columns:auto 1fr;gap:5px 12px;font-size:12.5px;margin:0}
.cat-dl dt{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);padding-top:1px}
.cat-dl dd{margin:0;color:var(--ink)}
.cat-usedin{border:1px solid var(--line);border-radius:6px;overflow:hidden}
.cat-usedin .h{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;
  color:var(--ink-3);padding:7px 10px;background:var(--surface-2);border-bottom:1px solid var(--line)}
.cat-usedin .r{display:grid;gap:2px;padding:8px 10px;border-bottom:1px solid var(--line);font-size:12.5px}
.cat-usedin .r:last-child{border-bottom:0}
.cat-usedin .r b{font-weight:500;color:var(--ink)}
.cat-usedin .r small{font-family:var(--f-num);font-size:11.5px;color:var(--ink-2)}
.cat-usedin .r.none{color:var(--ink-3)}
.cat-link{appearance:none;background:none;border:0;padding:0;font-family:var(--f-num);font-size:11px;letter-spacing:.06em;
  text-transform:uppercase;color:#1E4FA3;cursor:pointer;text-align:left;justify-self:start}
.cat-link:hover{text-decoration:underline}
.cat-detail .acts{display:flex;gap:8px;margin-top:auto;padding-top:6px;flex-wrap:wrap}
/* ── the Uncalled Capital Allocation view (D148, named by D149) ──
   One editor and its history, side by side; the note and Save in the footer
   as on the Sleeves view. */
.dialog.repo.uncalled{width:min(1180px,calc(100vw - 32px))}
.ucap-b{display:grid;grid-template-columns:minmax(0,1fr) 320px;min-height:0;flex:1 1 auto}
.ucap-main{padding:18px 22px;overflow:auto;min-height:0}
.ucap-main h3{margin:0 0 6px;font-size:17px;color:var(--ink)}
.ucap-lede{margin:0 0 14px;font-size:13.5px;color:var(--ink-2);max-width:78ch;line-height:1.5}
.ucap-scope{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 14px}
.ucap-scope label{font-family:var(--f-num);font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.ucap-scope select{font:inherit;font-size:14px;padding:6px 8px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);color:var(--ink);min-width:280px}
.ucap-said{font-size:13px;color:var(--ink-2)}
.fund-ed{border-collapse:collapse;width:100%;max-width:760px;font-size:14px}
.fund-ed th{font-family:var(--f-num);font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);
  text-align:left;padding:6px 8px;border-bottom:1px solid var(--line-strong);font-weight:600}
.fund-ed td{padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:middle}
.fund-ed .num{text-align:right}
.fund-ed tfoot th,.fund-ed tfoot td{border-bottom:0;border-top:1px solid var(--line-strong);font-weight:700;color:var(--ink);
  font-size:13px;text-transform:none;letter-spacing:0}
.fund-ed tfoot td.num{font-family:var(--f-num)}
.fund-ed select{font:inherit;font-size:14px;padding:5px 7px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);color:var(--ink);min-width:260px}
.fund-held{font-family:var(--f-num);font-size:12.5px;color:var(--ink-3);white-space:nowrap}
.fund-w{display:inline-flex;align-items:center;gap:4px}
.fund-w input{width:104px;text-align:right;font-family:var(--f-num);font-size:14px;padding:5px 7px;
  border:1px solid var(--line-strong);border-radius:4px;background:var(--surface);color:var(--ink)}
.fund-w span{font-family:var(--f-num);color:var(--ink-3)}
.fund-rm{padding:4px 9px;font-size:11px}
.fund-acts{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 0}
.fund-acts .btn{padding:6px 11px;font-size:11.5px}
.fund-bar{display:flex;height:22px;max-width:760px;border-radius:4px;overflow:hidden;margin:14px 0 0;background:var(--surface-2)}
.fund-bar span{display:flex;align-items:center;justify-content:center;color:#fff;font-family:var(--f-num);font-size:11px;
  white-space:nowrap;overflow:hidden}
.fund-msgs{list-style:none;padding:0;margin:10px 0 0;max-width:760px}
.fund-msgs li{background:#FDE8E8;color:#9B1C1C;border-radius:4px;padding:6px 10px;margin:0 0 4px;font-size:13px}
.fund-eg{margin:10px 0 0;font-size:13.5px;color:var(--ink);max-width:760px}
.fund-rule{margin:14px 0 0;font-size:12.5px;color:var(--ink-3);max-width:78ch;line-height:1.5}
.ucap-side{border-left:1px solid var(--line);padding:18px 18px;overflow:auto;min-height:0;background:var(--surface-2)}
.ucap-side h4{margin:0 0 10px;font-family:var(--f-num);font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.fund-hist{list-style:none;padding:0;margin:0}
/* the asset class order (D240): the categories down the left, the chosen
   one's asset classes as one list on the right (design 2) */
.aco-b{overflow:auto;flex:1 1 auto;min-height:0;padding:14px 18px 20px}
.aco-split{display:grid;grid-template-columns:260px minmax(0,1fr);flex:1 1 auto;min-height:0}
.aco-rail{border-right:1px solid var(--line-strong);background:var(--surface-2);padding:8px 0;overflow:auto}
.aco-it{appearance:none;display:flex;align-items:center;gap:6px;width:100%;text-align:left;font:inherit;font-size:13px;
  color:var(--ink);background:none;border:0;border-left:3px solid transparent;padding:8px 12px;cursor:pointer;line-height:1.3}
.aco-it:hover{background:var(--row-hover)}
.aco-it.on{background:var(--surface);border-left-color:var(--accent);font-weight:700}
.aco-it:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.aco-itn{min-width:0}
.aco-it small{margin-left:auto;font-family:var(--f-num);color:var(--ink-3);font-weight:400}
.aco-pane{overflow:auto;min-height:0;padding:14px 18px 20px}
.aco-pane h3{margin:0 0 2px;font-size:16px}
.aco-hint{margin:0 0 10px;color:var(--ink-3);font-size:12.5px;max-width:860px;line-height:1.45}
.aco-list{list-style:none;margin:0;padding:0;border-top:1px solid var(--line);max-width:880px}
.aco-row{display:flex;align-items:center;gap:10px;padding:5px 8px 5px 6px;font-size:13px;cursor:grab;border-bottom:1px solid var(--line);
  background:var(--surface);box-shadow:inset 0 0 0 0 transparent}
.aco-row:hover{background:var(--row-hover)}
.aco-row:active{cursor:grabbing}
.aco-row.dragging{opacity:.4}
.aco-row.over-top{box-shadow:inset 0 2px 0 var(--accent)}
.aco-row.over-bottom{box-shadow:inset 0 -2px 0 var(--accent)}
.aco-row.landed{animation:acoLanded 1.2s ease-out}
@keyframes acoLanded{from{background:#E3EBFA}to{background:var(--surface)}}
@media (prefers-reduced-motion:reduce){.aco-row.landed{animation:none}}
.aco-row b{font-weight:500;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.aco-grip{color:var(--ink-3);font-size:11px;letter-spacing:-2px;padding:0 2px}
.aco-n{font-family:var(--f-num);color:var(--ink-3);font-size:11.5px;min-width:18px;text-align:right}
.aco-ct{font-family:var(--f-num);color:var(--ink-3);font-size:11.5px;white-space:nowrap}
.aco-tag{font-family:var(--f-num);font-size:10px;letter-spacing:.06em;text-transform:uppercase;color:#92400E;background:#FEF3C7;
  border-radius:8px;padding:1px 6px;white-space:nowrap}
.aco-tag.ed{color:#1E4FA3;background:#E3EBFA}
.aco-tag.dim{color:var(--ink-3);background:var(--surface-2)}
@media (max-width:760px){.aco-split{grid-template-columns:1fr}.aco-rail{border-right:0;border-bottom:1px solid var(--line-strong)}}
.aco-mv{appearance:none;border:1px solid var(--line-strong);background:var(--surface);border-radius:3px;width:24px;height:22px;
  font-size:12px;line-height:1;cursor:pointer;color:var(--ink-2);padding:0}
.aco-mv.first{margin-left:auto}
/* the implementation types (D241) */
.typ-wrap{margin-top:12px;overflow:auto;border:1px solid var(--line-strong);border-radius:var(--radius);background:var(--surface)}
.typ-t{border-collapse:collapse;width:100%;font-size:13px}
.typ-t th,.typ-t td{padding:6px 10px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
.typ-t thead th{font-family:var(--f-num);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);
  background:var(--surface-2);font-weight:700}
.typ-t .c{text-align:center}
.typ-t .num{text-align:right;font-family:var(--f-num)}
.typ-t tbody th b{font-weight:600}
.typ-t tr.new{background:#FFFBEB}
.typ-t td.typ-mv{width:62px}
.typ-t td.typ-mv .aco-mv+.aco-mv{margin-left:4px}
.typ-t input[type=checkbox]{width:16px;height:16px;accent-color:var(--accent);cursor:pointer}
.typ-t .btn{padding:4px 10px;font-size:11px;min-height:0}
/* the base currencies a type is offered in (D259); the long headings wrap, so the row fits */
.typ-t thead th.c{white-space:normal;line-height:1.3;min-width:58px;max-width:110px}
.typ-t td.typ-ccy{white-space:nowrap}
.typ-ccy-l{display:inline-flex;align-items:center;gap:4px;margin-right:10px;font-family:var(--f-num);font-size:12px;
  color:var(--ink-2);cursor:pointer}
.typ-ccy-l:last-child{margin-right:0}
.typ-ccy-all{display:block;font-size:10.5px;color:var(--ink-3)}
.typ-ccy-only{display:block;font-size:10.5px;color:#B45309}
.fxh-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px;margin-top:14px;max-width:1120px}
.fxh-card{background:var(--surface);border:1px solid var(--line-strong);border-top:3px solid #16243A;border-radius:var(--radius);padding:12px 14px 10px}
.fxh-card h4{margin:0 0 8px;font-size:15px;font-weight:700;color:var(--ink)}
.fxh-card dl{margin:0}
.fxh-card dl div{display:flex;align-items:baseline;justify-content:space-between;gap:10px;padding:7px 0;border-top:1px solid var(--line-strong)}
.fxh-card dt{color:var(--ink)}
.fxh-card dd{margin:0;font-family:var(--f-num);font-size:15px;font-weight:700;font-variant-numeric:tabular-nums;color:var(--ink)}
.fxh-slide{margin:0;padding-top:8px;border-top:1px solid var(--line-strong);font-size:12px;color:var(--ink-3)}
.typ-warn{display:block;font-size:10.5px;color:#B45309}
.typ-add{display:flex;align-items:center;gap:8px;margin-top:12px}
.typ-ren-b{font:inherit;font-size:11.5px;color:var(--ink-3);background:none;border:0;padding:0 2px;margin-left:6px;cursor:pointer;text-decoration:underline;text-underline-offset:2px}
.typ-ren-b:hover:not([disabled]){color:var(--ink)}
.typ-ren-b[disabled]{cursor:not-allowed;opacity:.5}
.typ-ren{display:flex;flex-wrap:wrap;align-items:center;gap:6px;min-width:280px;font-weight:400;white-space:normal}
.typ-ren input{font:inherit;font-size:14px;padding:4px 6px;border:1px solid var(--line-strong);border-radius:3px;width:220px}
.typ-ren small{flex-basis:100%;color:var(--ink-3);font-size:11.5px;line-height:1.35;max-width:340px}
.typ-add label{font-family:var(--f-num);font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.typ-add input{font:inherit;font-size:14px;padding:6px 8px;border:1px solid var(--line-strong);border-radius:3px;width:260px}
.typ-problems{margin:10px 0 0;padding-left:18px;color:#B42318;font-size:13px}
.typ-gone{margin-top:16px}
.typ-gone h4{margin:0 0 6px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3)}
.typ-gone ul{list-style:none;margin:0;padding:0}
.typ-gone li{display:flex;align-items:center;gap:10px;padding:4px 0;font-size:13px}
.aco-mv:disabled{opacity:.35;cursor:default}
.aco-mv:hover:not(:disabled){border-color:var(--accent);color:var(--accent)}
.fund-hist li{padding:9px 0;border-top:1px solid var(--line)}
.fund-hist li:first-child{border-top:0;padding-top:0}
.fund-hist-h{display:flex;align-items:baseline;gap:8px}
.fund-hist-h b{font-family:var(--f-num);color:#1E4FA3}
.fund-hist-h .act{font-size:12px;color:var(--ink-2)}
.fund-hist-h .now{font-family:var(--f-num);font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:#176A33}
.fund-hist-h .cat-link{margin-left:auto}
.fund-hist-w{font-size:13px;color:var(--ink);margin-top:2px}
.fund-hist-n{font-size:12.5px;color:var(--ink-2);margin-top:2px}
.fund-hist-by{font-family:var(--f-num);font-size:11.5px;color:var(--ink-3);margin-top:2px}
.fund-none{font-size:13px;color:var(--ink-3);margin:0}
.fund-note{font-family:var(--f-num);font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.fund-note-in{flex:0 1 460px;min-width:200px;font:inherit;font-size:14px;padding:6px 8px;border:1px solid var(--line-strong);
  border-radius:4px;background:var(--surface);color:var(--ink)}
/* ── the Overlay Funding view (D155) ──
   The Uncalled Capital Allocation view's frame - a main column and a side
   panel - with the side widened for the step-by-step trace, cards in place of
   the table, and a drawer over the right of the dialog for one rule. */
.ovl-b{grid-template-columns:minmax(0,1fr) 430px;position:relative}
.ovl-list{list-style:none;margin:0;padding:0;max-width:780px}
.ovl-card{display:flex;align-items:center;gap:10px;border:1px solid var(--line-strong);border-left:5px solid var(--cc);
  border-radius:7px;background:var(--surface);padding:9px 10px 9px 8px;margin:0 0 6px;position:relative}
.ovl-card + .ovl-card{margin-top:18px}
.ovl-card + .ovl-card::before{content:"then \2193";position:absolute;top:-17px;left:34px;font-family:var(--f-num);
  font-size:10.5px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.ovl-card.bad{border-color:#D9534F;border-left-color:#B42318;background:#FFF8F7}
.ovl-card.dragging{opacity:.45}
.ovl-card.drop-above{box-shadow:0 -3px 0 var(--accent)}
.ovl-card.drop-below{box-shadow:0 3px 0 var(--accent)}
.ovl-empty{font-size:13.5px;color:var(--ink-3);padding:10px 0}
.ovl-grip{cursor:grab;color:var(--ink-3);font-size:18px;line-height:1;padding:2px;user-select:none}
.ovl-ord{flex:0 0 auto;display:inline-flex;align-items:center;justify-content:center;min-width:34px;height:22px;
  border-radius:11px;background:#16243A;color:#fff;font-family:var(--f-num);font-size:11.5px;font-weight:700;letter-spacing:.04em}
.ovl-ord.sm{min-width:28px;height:17px;font-size:10px;margin-right:6px;vertical-align:1px}
.ovl-cb{flex:1;min-width:0}
.ovl-cb b{display:block;font-size:14.5px;color:var(--ink)}
.ovl-into{font-weight:400;color:var(--ink-3);font-size:13px}
.ovl-w{display:block;font-family:var(--f-num);font-size:13px;color:var(--ink-2)}
.ovl-tags{display:flex;flex-wrap:wrap;gap:4px;margin:3px 0 1px}
.ovl-tag{font-family:var(--f-num);font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;border:1px solid var(--line-strong);
  border-radius:9px;padding:0 7px;color:var(--ink-2);background:var(--surface-2)}
.ovl-tag.always{color:#1E4FA3;border-color:#B9CDF0;background:#EEF3FC}
.ovl-fx{display:block;font-size:12.5px;color:var(--ink-3)}
.ovl-fx b{display:inline;font-size:12.5px;color:var(--ink)}
.ovl-fx em{color:#B42318;font-style:normal;font-weight:600}
.ovl-mv{display:inline-flex;flex-direction:column;gap:2px}
.ovl-mb{width:26px;height:20px;border:1px solid var(--line-strong);background:var(--surface);border-radius:4px;cursor:pointer;
  font-size:12px;line-height:1;color:var(--ink-2);padding:0}
.ovl-mb:disabled{opacity:.35;cursor:default}
.ovl-mb:focus-visible,.ovl-x:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.ovl-edit{padding:5px 10px;font-size:11.5px}
.ovl-x{border:0;background:none;color:#B42318;font-size:17px;cursor:pointer;padding:2px 6px;border-radius:3px}
.ovl-warn{list-style:none;padding:0;margin:12px 0 0;max-width:780px}
.ovl-warn li{background:#FEF3C7;color:#8A4B0B;border-radius:4px;padding:6px 10px;margin:0 0 4px;font-size:13px}
.ovl-side h4{margin:0 0 8px}
.ovl-side .ovl-hh{margin-top:18px}
.ovl-sample{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 4px}
.ovl-sample label{font-family:var(--f-num);font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.ovl-sample select{font:inherit;font-size:13px;padding:4px 6px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);color:var(--ink);max-width:100%}
.ovl-note{margin:0 0 8px;font-size:12px;color:var(--ink-3)}
.ovl-trace{list-style:none;margin:0 0 12px;padding:0}
.ovl-trace li{border-left:3px solid var(--cc,var(--line-strong));padding:6px 10px 8px;margin:0 0 8px;background:var(--surface);
  border-radius:0 6px 6px 0;font-size:13px}
.ovl-trace li.t0{border-left-color:var(--ink-3);color:var(--ink-2);font-size:12px}
.ovl-trace li.tskip{color:var(--ink-3)}
.ovl-trace li.tbad{border-left-color:#B42318;background:#FFF8F7}
.ovl-trace .tw{color:var(--ink-2);font-size:12px}
.ovl-trace .tf{font-size:12px;color:var(--ink-3);margin:3px 0 0}
.ovl-tt{border-collapse:collapse;margin-top:4px;font-family:var(--f-num);font-size:12.5px}
.ovl-tt td{padding:1px 8px 1px 0;white-space:nowrap}
.ovl-tt td:first-child{min-width:150px;white-space:normal}
.ovl-tt td.d{font-weight:700}
.ovl-tt tr.ovr td{color:#16407F;font-weight:600}
.ovl-tt tr.neg td,.ovl-fin td.neg{color:#B42318;font-weight:700}
.ovl-sw{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px;vertical-align:0}
.ovl-fin{border-collapse:collapse;width:100%;font-size:12.5px;background:var(--surface);border:1px solid var(--line-strong)}
.ovl-fin caption{text-align:left;font-family:var(--f-num);font-size:11px;letter-spacing:.08em;text-transform:uppercase;
  color:var(--ink-3);padding:0 0 4px}
.ovl-fin th,.ovl-fin td{padding:3px 7px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
.ovl-fin th:first-child,.ovl-fin td:first-child{text-align:left;white-space:normal}
.ovl-fin th{font-family:var(--f-num);font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3);font-weight:600}
.ovl-fin td{font-family:var(--f-num)}
.ovl-fin td:first-child{font-family:var(--f-display)}
.ovl-fin tr.moved td:last-child{font-weight:700}
.ovl-fin tr.ov td{background:#EEF3FC;color:#16407F;font-weight:600}
.ovl-fin tfoot td{font-weight:700;border-bottom:0;border-top:1px solid var(--ink)}
.ovl-hist-o{font-size:12px;color:var(--ink-2);margin-top:2px}
.ovl-pend{font-size:12.5px;color:#B45309;max-width:56ch;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;
  -webkit-box-orient:vertical;overflow:hidden}
.ovl-pend.bad{color:#B42318;font-weight:600}
.ovl-f{flex-wrap:wrap;row-gap:8px}
.ovl-f .fund-note-in{flex:0 1 340px}
.ovl-f .spacer{display:none}
.ovl-f .ovl-pend{flex:1 1 220px;text-align:right}
.ovl-scrim{position:absolute;inset:0;background:rgba(15,36,62,.18);z-index:4}
.ovl-drawer{position:absolute;top:0;right:0;bottom:0;width:min(520px,100%);background:var(--surface);z-index:5;
  border-left:1px solid var(--line-strong);box-shadow:-10px 0 24px -12px rgba(16,24,40,.35);padding:18px 20px;overflow:auto}
.ovl-drawer h4{margin:0 0 4px;font-size:16px;color:var(--ink)}
.ovl-lede{margin:0 0 12px;font-size:13px;color:var(--ink-2)}
.ovl-row{display:flex;align-items:center;gap:8px;margin:0 0 9px;flex-wrap:wrap}
.ovl-row label{width:76px;font-family:var(--f-num);font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.ovl-row input[type=text],.ovl-row select{flex:1;min-width:0;font:inherit;font-size:14px;padding:5px 7px;
  border:1px solid var(--line-strong);border-radius:4px;background:var(--surface);color:var(--ink)}
.ovl-row .fund-w input{width:90px}
.ovl-src{margin-top:6px;table-layout:fixed;width:100%}
.ovl-src col.w{width:118px}
.ovl-src col.x{width:40px}
.ovl-src td,.ovl-src th{padding-left:4px;padding-right:4px}
.ovl-src select{width:100%;min-width:0}
.ovl-src .fund-w input{width:76px}
.ovl-drawer input[aria-invalid="true"]{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.ovl-switches{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;margin:2px 0 8px;font-size:12.5px;color:var(--ink-2)}
.ovl-switches .ovl-note{margin:0}
.ovl-trace .tf.neg{color:#B42318;font-weight:600}
.ovl-show{margin-left:4px;font-size:12px}
.ovl-undo{display:inline-flex;align-items:center;gap:6px;font-size:13px;color:var(--ink-2);background:var(--surface-2);
  border-radius:5px;padding:4px 10px}
.ovl-addsrc{margin:8px 0 0;padding:5px 10px;font-size:11.5px}
.ovl-ccy{border:0;padding:0;margin:12px 0 0;display:flex;gap:6px 12px;flex-wrap:wrap;align-items:center;font-size:13.5px}
.ovl-ccy legend{font-family:var(--f-num);font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);
  padding:0;margin:0 0 4px;float:left;width:76px}
.ovl-hint{font-size:12px;color:var(--ink-3)}
.ovl-ok{margin:10px 0 0;font-size:13px;color:#176A33;background:#E7F4EC;border-radius:5px;padding:7px 10px}
.ovl-dfoot{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:16px 0 0;padding-top:12px;border-top:1px solid var(--line)}
@media (max-width:900px){
  /* narrow, the two panes stack and the panel scrolls as one, rather than
     two scroll boxes a few lines tall each (D155) */
  .ucap-b{display:block;overflow:auto}
  .ucap-main,.ucap-side{overflow:visible}
  .ucap-side{border-left:0;border-top:1px solid var(--line)}
  .ovl-drawer{position:fixed;width:min(520px,100vw)}
  .ovl-scrim{position:fixed}
}
/* ── the Sleeves view: cards and a table (D156) ──
   Proposal 11 of proposals/sleeves-screen-redesign.html. Regions are framed
   with a border that reads (--sv-frame, over 3:1 against white where the
   three panes used #EEF1F4 at 1.13:1), rows are ruled with a line that can
   be seen, titled sections sit on a tinted band, and small text is the body
   face at 13.5px or more in a tone that passes AA. */
#repoPanel>.sv{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;position:relative;
  --sv-frame:#7F8D9D;--sv-rule:#A9B4C0;--sv-ink2:#4F5E6E;--sv-zone:#EAEFF5;--sv-zone2:#F5F7FA;--sv-ground:#F2F4F8;
  --sv-edit:#FFF6DD;--sv-edit-line:#C9A23E;--sv-diff:#FFF3D1}
.sv,.sv .sv-chip,.sv .sv-hint,.sv .sv-count{font-family:var(--f-body)}
.sv-top{flex:0 0 auto}
/* the bar keeps one shape whatever is open, so the View switch never moves */
.sv-bar{display:grid;grid-template-columns:auto minmax(0,1fr) minmax(220px,320px) auto;align-items:center;gap:12px 14px;
  height:64px;padding:0 20px;border-bottom:1px solid var(--sv-frame);background:var(--surface)}
.sv-mode{display:inline-flex;border:1px solid var(--sv-frame);border-radius:7px;overflow:hidden;background:var(--surface)}
.sv-mode button{appearance:none;border:0;border-left:1px solid var(--sv-frame);background:var(--surface);color:var(--sv-ink2);
  font:inherit;font-size:14px;padding:7px 13px;cursor:pointer;display:inline-flex;align-items:center;gap:7px}
.sv-mode button:first-child{border-left:0}
.sv-mode button svg{width:15px;height:15px;fill:currentColor}
.sv-mode button:hover{background:var(--surface-2);color:var(--ink)}
.sv-mode button[aria-pressed="true"]{background:#16243A;color:#fff;font-weight:600}
.sv button:focus-visible,.sv select:focus-visible,.sv input:focus-visible,.sv [tabindex="-1"]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* a heading that takes focus on arrival is a landmark, not a control: no ring */
.sv h3[tabindex="-1"]:focus-visible{outline:none}
.sv-ctx{font-size:13.5px;color:var(--sv-ink2);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sv-find{margin:0;padding:0 9px;border-color:var(--sv-frame)}
.sv-find input{padding:8px 0;font-size:14px}
.sv-find.is-off{opacity:.55}
.sv-newwrap{display:flex;align-items:center;gap:10px;justify-content:flex-end}
.sv-newwhy{font-size:13px;color:var(--sv-ink2);max-width:170px;line-height:1.25;text-align:right}
.sv-new{white-space:nowrap}
.sv-kept{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:10px 20px;background:#E3EBFA;color:#173E80;
  border-bottom:1px solid #8FAEE0;font-size:14px}
.sv-kept span{flex:1 1 280px}
.sv-kept .btn{padding:5px 12px;font-size:12px}
.sv-body{flex:1 1 auto;min-height:0;overflow:auto;background:var(--sv-ground);padding:18px 22px 26px}
.sv-none{margin:14px 0;font-size:14px;color:var(--sv-ink2)}
.sv-hint{font-size:13.5px;color:var(--sv-ink2)}
.sv-h3{margin:0;font-size:20px;color:#16243A;font-weight:600;display:flex;align-items:center;gap:9px}
.sv-h3:focus,.sv h3:focus{outline:none}
.sv-sw{display:inline-block;width:11px;height:11px;border-radius:3px;flex:0 0 auto;vertical-align:-1px}
.sv-dot{color:var(--sv-ink2);margin:0 2px}
.sv-cell,.sv-nw{white-space:nowrap}
.sv-cell{display:inline-flex;align-items:center;gap:7px}
.sv-chip{display:inline-flex;align-items:center;gap:4px;font-size:12.5px;font-weight:600;
  border-radius:11px;padding:1px 9px;white-space:nowrap;border:1px solid transparent;line-height:19px}
.sv-chip.ok{background:#E3F2E8;color:#155F2E;border-color:#86C29B}
.sv-chip.bad{background:#FDECEA;color:#A11F15;border-color:#E39A92}
.sv-chip.warn{background:#FFF1D6;color:#7A4A00;border-color:#D9AD55}
.sv-chip.info{background:#EAF1FC;color:#174C99;border-color:#91B1E3}
.sv-chip.mute{background:var(--surface-2);color:var(--sv-ink2);border-color:var(--sv-rule)}
.sv-chip.cus{background:#F1EBF9;color:#5B3591;border-color:#C7B3E3}
/* the switch that opens the custom workflows to PWAs (D172) */
.sv-cswitch{appearance:none;display:inline-flex;align-items:center;gap:8px;font:inherit;font-size:13px;
  color:var(--ink);background:var(--surface);border:1px solid var(--sv-frame);border-radius:999px;
  padding:3px 4px 3px 12px;cursor:pointer}
.sv-cswitch i{width:32px;height:18px;border-radius:999px;background:var(--sv-frame);position:relative;display:inline-block}
.sv-cswitch i::after{content:"";position:absolute;left:3px;top:3px;width:12px;height:12px;border-radius:50%;
  background:var(--surface);transition:left .15s}
.sv-cswitch.on i{background:#176A33}
.sv-cswitch.on i::after{left:17px}
.sv-cswitch:hover{border-color:var(--accent)}
.sv-cswitch:disabled{opacity:.55;cursor:default}
.sv-csettings{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin:0 0 14px;padding:9px 12px;
  border:1px solid var(--sv-rule);border-radius:8px;background:var(--surface);font-size:13px;color:var(--sv-ink2)}
.sv-csettings b{color:var(--ink)}
.sv-csettings small{flex-basis:100%;font-size:12px}
.reg-await{margin:0 0 12px;padding:10px 12px;border:1px solid #E8C77A;border-radius:6px;background:#FFFBEB}
.reg-await-h{margin:0 0 6px;font-size:13px;color:var(--ink-2)}
.reg-await-h b{color:var(--ink)}
.reg-await-row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;padding:7px 0;
  border-top:1px solid #F1DFAF;font-size:13px}
.reg-await-row small{display:block;color:var(--ink-2);font-size:12px}
.reg-await-row .btn{font-size:12px;padding:5px 10px}
@media (prefers-reduced-motion:reduce){.sv-cswitch i::after{transition:none}}
.sv-crumbs{display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:14.5px;margin:0 0 14px;color:#16243A}
.sv-crumbs button{appearance:none;border:0;background:none;color:var(--accent);font:inherit;font-weight:600;cursor:pointer;padding:2px 3px;border-radius:3px}
.sv-crumbs button:hover{text-decoration:underline}
.sv-crumbs .sv-sep{color:var(--sv-ink2)}
.sv-crumbs .sv-hint{margin-left:4px}
.sv-row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:0 0 16px}
.sv-types{display:inline-flex;flex-wrap:wrap;border:1px solid var(--sv-frame);border-radius:7px;overflow:hidden;background:var(--surface)}
.sv-types button{appearance:none;border:0;border-right:1px solid var(--sv-frame);background:var(--surface);color:var(--sv-ink2);
  font:inherit;font-size:14px;padding:7px 13px;cursor:pointer;white-space:nowrap}
.sv-types button:last-child{border-right:0}
.sv-types button:hover{background:var(--surface-2);color:var(--ink)}
.sv-types button[aria-pressed="true"]{background:#16243A;color:#fff;font-weight:600}
.sv-tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}
.sv-tile{position:relative;appearance:none;text-align:left;font:inherit;color:var(--ink);background:var(--surface);
  border:1px solid var(--sv-frame);border-radius:10px;padding:15px 16px 14px 21px;cursor:pointer;min-height:132px;
  display:flex;flex-direction:column;gap:6px}
.sv-tile::before{content:"";position:absolute;left:0;top:0;bottom:0;width:6px;border-radius:10px 0 0 10px;background:var(--cc)}
.sv-tile:hover,.sv-card:hover{border-color:var(--accent);box-shadow:0 2px 10px rgba(31,95,191,.14)}
.sv-tile-h{font-size:16px;font-weight:600;color:#16243A;line-height:1.25}
.sv-tile-n{font-size:14px;color:var(--sv-ink2)}
.sv-tile-n b{font-size:26px;font-weight:600;color:var(--ink);margin-right:4px;vertical-align:-2px}
.sv-tile-names{font-size:13.5px;color:var(--sv-ink2);line-height:1.4}
.sv-tile-c{display:flex;gap:6px;flex-wrap:wrap;margin-top:auto}
.sv-cathead{display:flex;align-items:center;gap:10px 14px;flex-wrap:wrap;margin:0 0 14px}
.sv-cathead .spacer{flex:1}
.sv-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:14px;margin-top:12px}
.sv-card{appearance:none;text-align:left;font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--sv-frame);
  border-radius:10px;padding:14px 16px;cursor:pointer;display:flex;flex-direction:column;gap:9px}
.sv-card-h,.sv-card-w,.sv-card-f,.sv-card-p{width:100%}
.sv-card-h{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.sv-card-h b{font-size:16px;font-weight:600;color:#16243A}
.sv-card-w{display:block;font-size:13.5px;color:var(--sv-ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sv-card-w .sv-sw{margin-right:2px}
.sv-card-why{font-size:13.5px;color:var(--sv-ink2);margin-top:-4px}
.sv-card-p{display:grid}
.sv-card-r{display:flex;justify-content:space-between;gap:12px;font-size:14px;padding:4px 0;border-bottom:1px solid var(--sv-rule)}
.sv-card-r:last-child{border-bottom:0}
.sv-card-r b{font-family:var(--f-num);font-weight:600;font-variant-numeric:tabular-nums}
.sv-card-f{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:auto}
.sv-card-f small{font-size:13.5px;color:var(--sv-ink2)}
/* a sleeve disabled for PWAs (D169): still here, plainly set aside */
.sv-chip.off{background:#EEF0F3;color:#4A5568;border-color:#B8C0CC;border-style:dashed}
.sv-cardw{position:relative;display:flex;min-width:0}
.sv-cardw>.sv-card{flex:1;min-width:0}
.sv-cardw .sv-card-f{padding-right:86px}
.sv-offbtn{position:absolute;right:12px;bottom:12px;appearance:none;font:inherit;font-size:13px;font-weight:600;
  padding:4px 13px;border-radius:999px;border:1px solid var(--sv-frame);background:var(--surface);color:var(--sv-ink2);cursor:pointer}
.sv-offbtn:hover{border-color:#A11F15;color:#A11F15}
.sv-offbtn.is-off{background:#16243A;color:#fff;border-color:#16243A}
.sv-offbtn.is-off:hover{background:var(--accent);border-color:var(--accent);color:#fff}
.sv-offbtn:disabled{opacity:.5;cursor:default}
.sv-cardw.off .sv-card{background:var(--surface-2);border-style:dashed}
.sv-cardw.off .sv-card-h b,.sv-cardw.off .sv-card-p{opacity:.55}
.sv-offrow .btn{margin-left:6px}
/* the sleeve page */
.sv-head{display:flex;align-items:flex-start;gap:14px;flex-wrap:wrap;margin:0 0 16px}
.sv-head-t{flex:1 1 320px;min-width:0}
.sv-head h3{margin:0 0 4px;font-size:25px;line-height:1.2;color:#16243A;font-weight:600}
.sv-where{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:0;font-size:14.5px;color:var(--sv-ink2)}
.sv-chips{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 0}
.sv-edit-btn{font-size:14px;padding:8px 18px}
.sv-notice{margin:0 0 14px;border:1px solid #D9AD55;border-radius:6px}
.sv-sect{background:var(--surface);border:1px solid var(--sv-frame);border-radius:10px;margin:0 0 14px;overflow:hidden}
.sv-sect-h{margin:0;padding:10px 14px;background:var(--sv-zone);border-bottom:1px solid var(--sv-frame);font-size:15px;font-weight:600;color:#16243A}
.sv-sect-h small{font-weight:400;font-size:13.5px;color:var(--sv-ink2);margin-left:4px}
.sv-sect-b{padding:12px 14px}
.sv-p{margin:0 0 10px;font-size:14px;line-height:1.5;color:var(--ink)}
.sv-ptwrap{overflow-x:auto;margin:-12px -14px}
.sv-pt{width:100%;border-collapse:collapse;font-size:14px}
.sv-pt th{font-size:12.5px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--sv-ink2);
  text-align:left;padding:8px 12px;background:var(--sv-zone2);border-bottom:1px solid var(--sv-rule);white-space:nowrap}
.sv-pt td{padding:9px 12px;border-bottom:1px solid var(--sv-rule);vertical-align:middle}
.sv-pt .num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sv-pt td b{display:block;font-weight:600}
.sv-pt td small{display:block;font-size:13px;color:var(--sv-ink2)}
.sv-pt td small.warn{color:#8A4B00;font-weight:600}
.sv-pt td small.sv-alt{font-style:italic}
/* ---- the Marketing tab's lists (D196) ---- */
/* one column, scrolling: .repo-b is the sleeves view's three-pane grid */
.ent-b{display:grid;grid-template-columns:minmax(0,1fr);grid-auto-rows:max-content;gap:12px;
  align-content:start;overflow-y:auto;padding:16px 22px 22px}
.ent-lead{margin:0;max-width:78ch;color:var(--sv-ink2);font-size:14px;line-height:1.5}
.ent-t td{vertical-align:middle}
.ent-t input[type=text]{font:inherit;font-size:13.5px;padding:5px 8px;border:1px solid var(--line-strong);
  border-radius:5px;background:var(--surface);color:var(--ink);min-width:0;width:100%;box-sizing:border-box}
.ent-t .ent-name{max-width:220px}
.ent-t tr.ent-retired td{opacity:.6}
.ent-ret{display:inline-flex;gap:6px;align-items:center;font-size:13.5px;white-space:nowrap}
.ent-save{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;border-top:1px solid var(--line);padding-top:12px}
.ent-save label{font-weight:600;font-size:13.5px}
.ent-save input{flex:1 1 280px;max-width:520px;font:inherit;font-size:13.5px;padding:6px 9px;
  border:1px solid var(--line-strong);border-radius:5px;background:var(--surface);color:var(--ink)}
.ent-hist{margin:0;padding-left:20px;display:grid;gap:6px;font-size:13.5px}
.ent-hist small{display:block;color:var(--sv-ink2);font-size:12.5px}
/* the Marketing tab (D196) */
/* the Notices tab (D199): tiles, and a notice's editor beside its card */
.ntc-bar{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center}
.ntc-search{flex:0 1 280px;font:inherit;font-size:13.5px;padding:6px 9px;border:1px solid var(--line-strong);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink)}
.ntc-tiles{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px}
.ntc-tile{border:1px solid var(--line-strong);border-radius:var(--radius);padding:12px 14px;display:flex;flex-direction:column;gap:6px;background:var(--surface)}
.ntc-tile.is-off{background:var(--sv-zone,#F5F7FA)}
.ntc-tile.is-off h4,.ntc-tile.is-off .ntc-when,.ntc-tile.is-off .ntc-title{opacity:.7}
.ntc-tile h4{margin:0;font-size:15px;line-height:1.3}
.ntc-when{margin:0;font-size:13px;color:var(--ink)}
.ntc-title{margin:0;font-size:12.5px;color:var(--sv-ink2,var(--ink-3));display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.ntc-pills{display:flex;gap:5px;flex-wrap:wrap}
.ntc-pill{font-size:11px;font-weight:600;border-radius:999px;padding:1px 8px;border:1px solid var(--line-strong);white-space:nowrap}
.ntc-pill.live{border-color:#9FC1A9;background:#E6F3EC;color:#176A33}
.ntc-pill.off{border-color:#E0C9C9;background:#FBF3F3;color:#8A3A3A}
.ntc-pill.act{border-color:#C5D6F2;background:#EEF3FC;color:#1B4F9E}
.ntc-foot{display:flex;gap:8px;justify-content:space-between;border-top:1px solid var(--line);padding-top:8px;margin-top:auto}
/* the questions (D264): a tile's map of answers to what each holds, the
   editor's rows of an answer and its mandate, and the card as a PWA sees it */
.qst-map{list-style:none;margin:0;padding:0;display:grid;gap:3px;font-size:13px}
.qst-map li{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}
.qst-map b{font-weight:600}
.qst-code{font-family:var(--f-num);font-weight:700;color:#5B2E91;background:#F1EAFA;border-radius:4px;padding:0 5px}
.qst-left{margin:0;font-size:12.5px;color:#8A4B08;background:#FFF8EB;border-left:3px solid #B45309;padding:5px 8px;border-radius:0 4px 4px 0}
.qst-tile .ntc-when{font-weight:600}
.qst-form select,.qst-rows select{width:100%;box-sizing:border-box;font:inherit;font-size:13.5px;padding:6px 9px;
  border:1px solid var(--line-strong);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink)}
.qst-rows{display:grid;gap:6px}
.qst-row{display:grid;grid-template-columns:20px minmax(0,1.1fr) minmax(0,1fr) auto 22px;gap:8px;align-items:center}
.qst-row.qst-hd{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--sv-ink2,var(--ink-3))}
.qst-row.qst-hd small{font-weight:600;letter-spacing:0;text-transform:none;color:#5B2E91}
.qst-n{font-family:var(--f-num);font-size:12px;color:var(--sv-ink2,var(--ink-3));text-align:right}
.qst-rows select{border-color:#C9B3E6;background:#FAF6FE}
.qst-rows select:disabled{background:var(--surface-2);border-color:var(--line)}
@media (max-width:640px){.qst-row{grid-template-columns:20px minmax(0,1fr) auto 22px}.qst-row select{grid-column:2 / -1}.qst-row.qst-hd span:nth-child(3){display:none}}
.qst-prev h5{margin:0 0 6px;font-size:17px;line-height:1.3}
.qst-prev .qst-context{margin:0 0 8px;font-size:13px;line-height:1.5;color:var(--sv-ink2,var(--ink-2));background:var(--surface-2);border-left:3px solid var(--accent);border-radius:0 6px 6px 0;padding:6px 9px}
.qst-ctx{margin:0 0 4px;font-size:12.5px;color:var(--sv-ink2,var(--ink-3))}
.qst-prev-p{margin:0 0 10px;font-size:13px;color:var(--sv-ink2,var(--ink-2));line-height:1.5}
.qst-opts{display:grid;gap:6px;margin:0 0 12px}
.qst-opt{display:flex;align-items:center;gap:9px;border:1px solid var(--line-strong);border-radius:var(--radius-sm);padding:7px 10px;font-size:13.5px}
.qst-opt i{flex:none;width:13px;height:13px;border-radius:50%;border:2px solid var(--line-strong)}
.qst-card .qst-words{margin:6px 0;font-size:14px;font-weight:600}
.qst-card .qst-go{margin:8px 0 0}
.qst-card .qst-left{margin-top:6px}
.qst-offer .cat-link{margin-left:4px}
.ntc-foot .btn{padding:6px 12px;font-size:11.5px}
.ntc-add{border-style:dashed;align-items:center;justify-content:center;min-height:150px}
.ntc-ed-g{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:18px;align-items:start}
@media (max-width:900px){.ntc-ed-g{grid-template-columns:minmax(0,1fr)}}
.ntc-form{display:grid;gap:12px}
.ntc-form input[type=text],.ntc-form textarea,.ntc-adder select{width:100%;box-sizing:border-box;font:inherit;font-size:13.5px;padding:6px 9px;
  border:1px solid var(--line-strong);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink)}
.ntc-form textarea{line-height:1.5;resize:vertical;max-width:none}
.ntc-check{display:flex;gap:8px;align-items:center;font-size:13.5px}
.ntc-chips{display:flex;flex-wrap:wrap;gap:6px}
.ntc-chip{display:inline-flex;align-items:center;gap:6px;font-size:13px;border:1px solid #C5D6F2;background:#EEF3FC;color:#1B4F9E;border-radius:999px;padding:2px 4px 2px 10px}
.ntc-chip small{font-size:10.5px;text-transform:uppercase;letter-spacing:.06em;color:#4A6A9E}
.ntc-x{font:inherit;font-size:15px;line-height:1;border:0;background:none;color:#4A6A9E;cursor:pointer;padding:0 6px}
.ntc-adder{display:grid;grid-template-columns:minmax(150px,.8fr) minmax(0,1.6fr) auto;gap:8px}
.ntc-side{display:grid;gap:6px;position:sticky;top:8px}
.ntc-prev{border:1px solid var(--line-strong);border-radius:10px;padding:16px 18px;background:var(--surface);box-shadow:0 14px 34px -18px rgba(16,24,40,.4)}
.ntc-prev h5{margin:0 0 10px;font-size:17px;line-height:1.3}
.ntc-prev .hf-text{margin:0 0 12px;padding:10px 12px;border-left:3px solid #B45309;background:#FFF8EB;border-radius:0 6px 6px 0}
.ntc-prev .hf-text p,.ntc-prev .hf-text li{font-size:13px;line-height:1.5;margin:0 0 6px}
.ntc-prev .hf-text ol{margin:0 0 6px;padding-left:20px}
.ntc-prev-acts{display:flex;justify-content:space-between}
.pmm-b{display:grid;gap:12px}
.pmm-lede{margin:0;max-width:96ch;font-size:13.5px;color:var(--ink)}
.pmm-mut{font-size:12.5px;color:var(--sv-ink2,var(--ink-3))}
.pmm-bad{color:#9B1C1C}
.pmm-bar{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center}
.pmm-gaps{border:1px solid #E0B4B4;background:#FBF3F3;color:#7A1F1F;border-radius:var(--radius-sm);padding:10px 12px;font-size:13px}
.pmm-gaps ul{margin:6px 0 0;padding-left:18px}
.pmm-gaps li{margin:0 0 3px}
.pmm-prods{display:flex;flex-wrap:wrap;gap:0;align-items:stretch}
.pmm-prods button{font:inherit;font-size:12.5px;padding:6px 12px;border:1px solid var(--line-strong);margin-left:-1px;background:var(--surface);color:var(--ink);cursor:pointer}
.pmm-prods button:first-child{margin-left:0;border-radius:var(--radius-sm) 0 0 var(--radius-sm)}
.pmm-prods button:last-child{border-radius:0 var(--radius-sm) var(--radius-sm) 0}
.pmm-prods button[aria-selected="true"]{background:#0B2545;border-color:#0B2545;color:#fff}
.pmm-ph{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center}
.pmm-ph > div{margin-right:auto}
.pmm-ph h3{margin:0;font-size:15px}
.pmm-ph code{font-size:12px;color:var(--sv-ink2,var(--ink-3))}
.pmm-ph .pmm-mut{display:block;margin-top:2px}
.pmm-blocks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 18px}
@media (max-width:900px){.pmm-blocks{grid-template-columns:minmax(0,1fr)}}
.pmm-blk h4{margin:0 0 6px;font-size:13px}
.pmm-g{border-collapse:collapse;font-size:12.5px;width:100%}
.pmm-g th,.pmm-g td{border:1px solid var(--line);padding:0}
.pmm-g thead th{background:var(--sv-zone,#F5F7FA);font-size:11px;font-weight:650;color:var(--sv-ink2,var(--ink-3));padding:5px 8px;text-align:right}
.pmm-g thead th:first-child{text-align:left}
.pmm-g tbody th{background:var(--sv-zone,#F5F7FA);font-weight:600;text-align:left;padding:5px 8px;white-space:nowrap;font-size:12px}
.pmm-g input{width:100%;min-width:52px;box-sizing:border-box;border:0;background:transparent;font:inherit;font-size:12.5px;padding:5px 8px;text-align:right;font-variant-numeric:tabular-nums;color:var(--ink)}
.pmm-g input:focus{outline:2px solid var(--accent,#1F5FBF);outline-offset:-2px;background:var(--surface)}
.pmm-g td.chg{box-shadow:inset 0 0 0 2px #E3B341}
.pmm-g td.gap{background:#FBF3F3;box-shadow:inset 0 0 0 1px #E0B4B4}
.pmm-g td.bad{background:#FBEDED;box-shadow:inset 0 0 0 2px #C0392B}
.pmm-save{position:sticky;bottom:0;z-index:2;border:1px solid #E3B341;background:#FFF8EB;border-radius:var(--radius);padding:10px 12px;box-shadow:0 -6px 18px -12px rgba(16,24,40,.35)}
.pmm-save p{margin:0 0 8px;font-size:13px}
.pmm-save.is-confirm{border-color:#1F5FBF;background:#EEF3FC}
.pmm-list{max-height:180px;overflow:auto;margin:0 0 8px;font-size:12.5px}
.pmm-g input:disabled{color:var(--ink);opacity:.7}
.pmm-imp{border:1px solid var(--line-strong);border-radius:var(--radius);padding:12px 14px;display:grid;gap:8px}
.pmm-imp .sv-h3,.pmm-imp p{margin:0}
.pmm-hist .rev-changes{margin:4px 0}
/* the Account Opening tab's restrictions (D203): a list in the form's order,
   each row moved, edited, retired or put back in place */
.aor-b{display:grid;gap:12px}
.aor-b .sv-h3{margin:0}
.aor-list{border:1px solid var(--line);border-radius:var(--radius);background:var(--surface);overflow:hidden}
.aor-row{display:grid;grid-template-columns:62px minmax(0,1fr) auto auto;gap:12px;align-items:center;
  padding:8px 12px;border-bottom:1px solid var(--line)}
.aor-row:last-child{border-bottom:0}
.aor-row.is-chg{background:#FFF8EB}
.aor-row.is-off .aor-txt b,.aor-row.is-off .aor-txt span{color:var(--ink-3)}
.aor-row.is-edit{grid-template-columns:minmax(0,1fr);background:#EEF3FC}
.aor-txt{display:grid;gap:1px;min-width:0}
.aor-txt b{font-size:13.5px;font-weight:600;color:var(--ink);overflow-wrap:anywhere}
.aor-txt span{font-size:12.5px;color:var(--ink-2);overflow-wrap:anywhere}
.aor-acts{display:flex;gap:12px;justify-content:flex-end;white-space:nowrap}
.aor-form{display:grid;gap:6px;max-width:620px}
.aor-form label{font-size:12.5px;font-weight:600;color:var(--ink-2)}
.aor-form label small{font-weight:400;color:var(--ink-3)}
.aor-form input,.aor-form textarea{font:inherit;font-size:13.5px;padding:7px 10px;border:1px solid var(--line-strong);
  border-radius:var(--radius-sm);background:var(--surface);color:var(--ink)}
.aor-form textarea{resize:vertical;min-height:52px}
.aor-form .md-err{margin:0}
[data-aorrow].dragging{opacity:.45}
.aor-row.drop-before{box-shadow:inset 0 2px 0 #1F5FBF}
.aor-row.drop-after{box-shadow:inset 0 -2px 0 #1F5FBF}
/* the mandate codes (D205, D215): groups in order, each a name, a code and
   five chips choosing what it holds; below, each portfolio's code, a type
   and a hedging policy at a time, read only */
.aoc-list{border:1px solid var(--line);border-radius:var(--radius);background:var(--surface)}
.aoc-grp{display:grid;grid-template-columns:62px minmax(0,1fr);gap:10px;align-items:start;padding:10px 12px;
  border-bottom:1px solid var(--line)}
.aoc-grp:last-child{border-bottom:0}
.aoc-grp>.repo-mv{padding-top:20px}
.aoc-grp.is-chg{background:#FFF8EB}
.aoc-grp.is-idle{background:#FBF3F3;box-shadow:inset 3px 0 0 #B42318}
.aoc-grp.dragging{opacity:.45}
.aoc-grp.drop-before{box-shadow:inset 0 2px 0 #1F5FBF}
.aoc-grp.drop-after{box-shadow:inset 0 -2px 0 #1F5FBF}
.aoc-gm{display:grid;gap:8px;min-width:0}
.aoc-gt{display:flex;flex-wrap:wrap;align-items:flex-end;gap:6px 12px}
.aoc-f{display:grid;gap:2px;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3)}
.aoc-f input{font:inherit;font-family:var(--f-body);font-size:13.5px;letter-spacing:0;text-transform:none;color:var(--ink);
  padding:5px 8px;border:1px solid var(--line-strong);border-radius:4px;background:var(--surface);width:220px;max-width:100%}
.aoc-fc input{font-family:var(--f-num);width:180px;font-weight:700}
.aoc-f input[aria-invalid="true"]{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.aoc-gives{display:grid;gap:1px;font-size:12.5px;color:var(--ink-2);padding-bottom:4px}
.aoc-gives b{font-family:var(--f-num)}
.aoc-gives small{font-size:11.5px;color:var(--ink-3)}
.aoc-gives.none{color:#9B1C1C;font-weight:600}
.aoc-gives.wait{color:var(--ink-3);font-style:italic}
.aoc-gives small{font-style:normal}
.aoc-gt .x{margin-left:auto;align-self:center;font-size:18px;line-height:1;color:var(--ink-3);text-decoration:none;padding:0 2px}
.aoc-gt .x:hover{color:#9B1C1C}
.aoc-dims{display:flex;flex-wrap:wrap;gap:6px 14px}
.aoc-dim{display:inline-grid;gap:2px}
.aoc-dl{font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3)}
.aoc-dim .cat-chip{max-width:260px;overflow:hidden;text-overflow:ellipsis}
.aoc-dim .cat-chip>span:first-child{overflow:hidden;text-overflow:ellipsis}
.aoc-menu{max-height:320px;overflow:auto;min-width:230px}
.aoc-menu .aoc-all{border-bottom:1px solid var(--line);padding-bottom:6px;margin-bottom:4px;font-weight:600}
.aoc-gerr{margin:0}
.aoc-gerr:empty{display:none}
/* a group's lines (D320): it holds what one of them holds */
.aoc-lines{display:grid;gap:6px;border-left:3px solid #C9D6EA;padding:4px 0 4px 10px}
.aoc-lh{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3)}
.aoc-line{display:flex;flex-wrap:wrap;align-items:flex-end;gap:6px 14px;padding:6px 8px;border:1px solid var(--line);
  border-radius:4px;background:var(--surface-2)}
.aoc-line.is-bad{border-color:#B42318}
.aoc-ln{align-self:center;font-size:12px;font-weight:700;color:var(--ink-2);min-width:48px}
.aoc-line .x{margin-left:auto;align-self:center;font-size:16px;line-height:1;color:var(--ink-3);text-decoration:none;padding:0 2px}
.aoc-line .x:hover{color:#9B1C1C}
.aoc-or{font-size:11px;font-weight:700;letter-spacing:.06em;color:var(--ink-3);padding-left:4px}
.aoc-addline{justify-self:start;font-size:12.5px}
.aoc-dim .cat-chip.by-line{font-style:italic;color:var(--ink-3)}
.aoc-pick{display:flex;flex-wrap:wrap;align-items:flex-end;gap:10px 16px}
.aoc-seg{display:grid;gap:3px}
.aoc-seg .pmm-mut{font-size:11px;letter-spacing:.06em;text-transform:uppercase}
.aoc-blocks{grid-template-columns:repeat(auto-fill,minmax(520px,1fr))}
.aoc-g thead th{text-align:left}
.aoc-g td.aoc-v{font-family:var(--f-num);font-size:12px;font-weight:700;padding:5px 8px;color:var(--ink)}
.aoc-g td.aoc-v.chg{background:#FFF1CC}
.aoc-g td.gap{background:#FBF3F3;color:#9B1C1C;padding:5px 8px}
.aoc-b .sv-h3 .cat-link{font-size:12px;font-weight:400;margin-left:8px}
/* the MAP benchmarks (D211): one editable table, a row a benchmark */
.pbm-tools{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin:10px 0 8px}
.pbm-tools input[type=search]{flex:1 1 260px;max-width:420px;padding:6px 10px;border:1px solid var(--line-strong);border-radius:4px;font:inherit;font-size:13px}
.pbm-wrap{max-height:62vh;overflow:auto;border:1px solid var(--line)}
.pbm-t{min-width:760px}
.pbm-t thead th{position:sticky;top:0;z-index:1}
.pbm-t th.pbm-benchmark{width:38%}
.pbm-t th.pbm-currency{width:8%}
.pbm-t th.pbm-risk{width:15%}
.pbm-t th.pbm-hedging{width:13%}
.pbm-t th.pbm-mnemonic{width:11%}
.pbm-t th.pbm-bonds,.pbm-t th.pbm-equity{width:7.5%}
.pbm-t .pbm-x{width:34px;text-align:center}
.pbm-t input{font-family:inherit;font-size:12.5px;min-width:0}
.pbm-t select{width:100%;border:0;background:transparent;font:inherit;font-size:12.5px;padding:5px 6px;color:var(--ink)}
.pbm-t select:focus{outline:2px solid var(--accent,#1F5FBF);outline-offset:-2px}
.pbm-t tr.pbm-chg td:first-child{box-shadow:inset 3px 0 0 #E3B341}
.pbm-t tr.pbm-dup td{background:#FBF3F3}
.pbm-t tr.pbm-new td{background:var(--sv-zone,#F5F7FA)}
.pbm-t tr.pbm-new input::placeholder{color:var(--ink-3)}
.aoc-g td.no{background:var(--sv-zone,#F5F7FA);color:var(--ink-3);font-size:11px;padding:5px 8px}
.aoc-gaps p{margin:0}
.aoc-gaplist{margin:6px 0 0;padding-left:18px;max-height:180px;overflow:auto;font-size:12.5px}
.aoc-gaplist li{margin:0 0 2px}
@media (max-width:700px){.aor-row{grid-template-columns:62px minmax(0,1fr)}.aor-row>.ntc-pill,.aor-row>.aor-acts{grid-column:2;justify-self:start}
  .aoc-grp{grid-template-columns:minmax(0,1fr)}.aoc-grp>.repo-mv{padding-top:0}.aoc-blocks{grid-template-columns:minmax(0,1fr)}}
.mkt-cards{list-style:none;margin:0;padding:0;display:grid;gap:12px}
.mkt-card{border:1px solid var(--line-strong);border-radius:var(--radius);padding:12px 14px;display:grid;gap:12px;
  background:var(--surface)}
.mkt-card-h{display:flex;justify-content:space-between;align-items:center;gap:12px}
.mkt-f{display:grid;gap:6px}
.mkt-k{font-weight:600;font-size:13.5px}
.mkt-f .sv-hint{margin:0}
.mkt-cats{display:grid;gap:6px}
.mkt-cat{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center}
.mkt-cat.is-whole .mkt-chip:not(.strong){opacity:.55}
.mkt-bans{display:flex;flex-wrap:wrap;gap:4px 6px}
.mkt-chip{display:inline-flex;gap:5px;align-items:center;padding:3px 9px;border:1px solid var(--line-strong);
  border-radius:999px;font-size:12.5px;cursor:pointer;background:var(--surface)}
.mkt-chip.strong{font-weight:600}
/* the hedge fund notice's editor (D198) */
.mkt-notice textarea,.mkt-notice input[type=text]{width:100%;box-sizing:border-box;font:inherit;font-size:13.5px;
  padding:7px 9px;border:1px solid var(--line-strong);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink)}
.mkt-notice .mkt-f textarea{line-height:1.5;resize:vertical;width:100%;max-width:none}
.mkt-notice p{margin:0}
.mkt-chip:has(input:checked){border-color:#B45309;background:#FFF8EB}
.mkt-chip input{margin:0}
.mkt-f textarea{font:inherit;font-size:13.5px;line-height:1.5;padding:7px 9px;border:1px solid var(--line-strong);
  border-radius:var(--radius-sm);resize:vertical;max-width:760px}
.reg-mkt{margin-top:2px}
.sv-pt tfoot td{font-weight:700;background:var(--sv-zone2);border-top:2px solid var(--sv-frame);border-bottom:0}
.sv-pt tfoot .sv-hint{font-weight:400}
.sv-pt .ok{color:#155F2E}
.sv-pt .bad{color:#A11F15}
.sv-wbar{display:inline-block;width:80px;height:7px;border-radius:4px;background:#DCE2EA;margin-right:9px;overflow:hidden;vertical-align:middle}
.sv-wbar i{display:block;height:100%;background:var(--accent)}
.sv-kv{display:grid;grid-template-columns:150px minmax(0,1fr);gap:9px 16px;margin:0;font-size:14px}
.sv-kv dt{color:var(--sv-ink2)}
.sv-kv dd{margin:0;min-width:0}
.sv-offers{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.sv-offers:focus{outline:none}
.sv-offer{padding:3px 10px;font-size:12px}
.sv-shared-note{flex:1 1 100%;margin:4px 0 0}
.sv-split{flex:1 1 100%;display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px}
.sv-split label{display:inline;margin:0 2px 0 0;color:var(--sv-ink2);font-size:13px;font-weight:400;text-transform:none;letter-spacing:0}
.sv .sv-split select{display:inline-block;width:auto;min-width:0;max-width:100%;flex:0 1 auto;font:inherit;padding:3px 6px;margin:0}
.sv-split .btn{padding:3px 10px;font-size:12px}
.sv-archive{margin-top:14px;padding-top:12px;border-top:1px solid var(--sv-rule);display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.sv-archive .repo-ed-top{flex:1 1 100%;margin:0}
.sv .repo-hist{border:1px solid var(--sv-frame);border-radius:10px;overflow:hidden;background:var(--surface);margin:0 0 14px}
.sv .repo-histh{padding:10px 14px;background:var(--sv-zone);font-family:var(--f-body);font-size:15px;font-weight:600;
  letter-spacing:0;text-transform:none;color:#16243A}
.sv .repo-hist.open .repo-histh{color:#16243A;border-bottom:1px solid var(--sv-frame)}
.sv .repo-histh .n{margin-left:8px;font-size:13.5px;color:var(--sv-ink2)}
.sv .repo-histh .rev-caret{margin-left:auto}
.sv .repo-hist-b{margin:0;padding:0 14px 8px;max-height:none;border-top:0}
.sv .rev{border-bottom-color:var(--sv-rule)}
.sv .rev-what small,.sv .rev-changes li{font-family:var(--f-body);font-size:13px;color:var(--sv-ink2)}
.sv .sv-edit .repo-hist{margin:0}
/* editing: the console's editor, under a bar that says so and holds Save.
   The message takes the room and wraps; the actions stay right. */
.sv-editbar{position:sticky;top:-18px;z-index:3;display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;margin:0 0 14px;
  background:var(--sv-edit);border:1px solid var(--sv-edit-line);border-radius:8px;padding:10px 14px;box-shadow:0 4px 12px rgba(16,24,40,.10)}
.sv-editbar-t{color:#6B4500;font-size:14.5px;flex:none}
.sv-state{flex:1 1 220px;min-width:0}
.sv-state .repo-state{font-family:var(--f-body);font-size:13.5px;white-space:normal;line-height:1.35}
.sv-actions{display:flex;gap:8px;margin-left:auto;flex:none;align-items:center}
.repo-state.is-bad{color:#A11F15;font-weight:600}
.repo-state.is-warn{color:#7A4A00;font-weight:600}
.sv-rename{margin:2px 0 0;font-size:13px;color:#7A4A00;line-height:1.4}
.sv-rename:empty{display:none}
.sv-renameall{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:0 0 14px;padding:10px 12px;border:1px solid var(--line, #D5DCE4);border-radius:8px;background:var(--surface-2, #F6F8FA)}
.sv-renameall label{flex:1 0 100%;font-size:13px;font-weight:600}
.sv-renameall input{flex:1 1 220px;min-width:0}
.sv-renameall .md-err,.sv-renameall .sv-hint{flex:1 0 100%;margin:0}
.repo-w[aria-invalid="true"]{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.sv .sv-edit.repo-ed{display:grid;gap:14px;background:var(--surface);border:1px solid var(--sv-edit-line);border-radius:10px;padding:16px 18px}
.sv-drawer .sv-edit.repo-ed{border:0;padding:0;border-radius:0}
/* the table */
.sv-tarea{flex:1 1 auto;min-height:0;position:relative;display:flex;flex-direction:column}
.sv-tmain{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;position:relative}
.sv-tools{flex:0 0 auto;display:flex;align-items:center;gap:10px 12px;flex-wrap:wrap;padding:10px 20px;border-bottom:1px solid var(--sv-frame);background:var(--sv-zone2)}
.sv-tools .spacer{flex:1}
.sv-sel select{font:inherit;font-size:14px;color:var(--ink);border:1px solid var(--sv-frame);border-radius:6px;padding:6px 28px 6px 9px;
  min-width:200px;max-width:260px;-webkit-appearance:none;appearance:none;cursor:pointer;
  background:var(--surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%234F5E6E' stroke-width='1.5'/%3E%3C/svg%3E") no-repeat right 10px center}
.sv-count{font-size:13.5px;color:var(--sv-ink2)}
.sv-tools .btn{padding:5px 11px;font-size:12px}
/* a shadow at either edge while the table has more to scroll to */
.sv-tblwrap,.sv-cmp-b{overflow:auto;
  background:linear-gradient(to right,var(--surface) 30%,rgba(255,255,255,0)) left/40px 100% no-repeat local,
    linear-gradient(to left,var(--surface) 30%,rgba(255,255,255,0)) right/40px 100% no-repeat local,
    radial-gradient(farthest-side at 0 50%,rgba(16,24,40,.25),rgba(16,24,40,0)) left/14px 100% no-repeat scroll,
    radial-gradient(farthest-side at 100% 50%,rgba(16,24,40,.25),rgba(16,24,40,0)) right/14px 100% no-repeat scroll;
  background-color:var(--surface)}
.sv-tblwrap{flex:1 1 auto;min-height:0}
.sv-tbl{width:100%;border-collapse:collapse;font-size:14px}
.sv-tbl th{position:sticky;top:0;z-index:2;background:var(--sv-zone);border-bottom:1px solid var(--sv-frame);text-align:left;padding:0;white-space:nowrap}
.sv-tbl th button{appearance:none;border:0;background:none;font:inherit;font-weight:600;color:#16243A;cursor:pointer;padding:9px 12px;width:100%;text-align:inherit;display:flex;gap:5px;align-items:center}
.sv-tbl th.num button{justify-content:flex-end}
.sv-tbl th.tick{width:40px;padding:9px 12px}
.sv-arrow{font-size:10px;color:var(--accent)}
.sv-tbl td{padding:9px 12px;border-bottom:1px solid var(--sv-rule);vertical-align:middle}
.sv-tbl td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sv-tbl td.tick input{width:16px;height:16px;margin:0;accent-color:#1F5FBF}
.sv-tbl td.nm{min-width:220px}
.sv-tbl td.nm .sv-chip{margin-left:6px}
.sv-tbl td.sv-when{white-space:nowrap;color:var(--sv-ink2);font-size:13.5px}
.sv-tbl tbody tr{cursor:pointer}
.sv-tbl tbody tr:hover td{background:rgba(31,95,191,.05)}
.sv-tbl tbody tr.on td{background:#E3EBFA}
.sv-rowbtn{appearance:none;border:0;background:none;font:inherit;font-weight:600;color:#16243A;cursor:pointer;padding:0;text-align:left}
.sv-rowbtn:hover{text-decoration:underline}
.sv-libord{text-transform:none}
/* the comparison: a panel above the table that closes */
.sv-cmp{flex:0 1 auto;max-height:48%;min-height:0;display:flex;flex-direction:column;border-bottom:2px solid var(--sv-frame);background:var(--surface)}
.sv-cmp-h{flex:none;display:flex;align-items:center;gap:10px 14px;flex-wrap:wrap;padding:10px 20px;background:var(--sv-zone);border-bottom:1px solid var(--sv-frame)}
.sv-cmp-h h3{margin:0;font-size:16px;color:#16243A}
.sv-cmp-h .spacer{flex:1}
.sv-cmp-h .btn{padding:5px 11px;font-size:12px}
.sv-cmp-b{flex:1 1 auto;min-height:0}
.sv-cmpt{border-collapse:collapse;font-size:14px;min-width:100%}
.sv-cmpt th,.sv-cmpt td{padding:8px 12px;border-bottom:1px solid var(--sv-rule);text-align:left;vertical-align:top}
.sv-cmpt thead th{background:var(--sv-zone2);min-width:220px;position:sticky;top:0;z-index:1}
.sv-cmpt thead th:first-child{min-width:200px}
.sv-cmpt tbody th,.sv-cmpt tfoot th{font-weight:600;color:var(--ink);white-space:nowrap}
.sv-cmpt td.num{text-align:left;font-variant-numeric:tabular-nums;white-space:nowrap}
.sv-cmpt tr.diff th,.sv-cmpt tr.diff td{background:var(--sv-diff)}
.sv-cmpt tr.diff th{box-shadow:inset 3px 0 0 #C9A23E}
.sv-cmpt tfoot th,.sv-cmpt tfoot td{background:var(--sv-zone2)}
.sv-cmp-n{display:block;font-weight:600;color:#16243A;font-size:15px}
.sv-cmp-w{display:flex;align-items:center;gap:4px;flex-wrap:wrap;margin:3px 0 6px;font-weight:400;font-size:13px;color:var(--sv-ink2)}
.sv-cmp-open{padding:3px 10px;font-size:11.5px}
.sv-scrim{position:absolute;inset:0;background:rgba(15,36,62,.22);z-index:5}
.sv-drawer{position:absolute;top:0;right:0;bottom:0;width:min(660px,100%);z-index:6;background:var(--surface);
  border-left:1px solid var(--sv-frame);box-shadow:-12px 0 28px -12px rgba(16,24,40,.35);display:flex;flex-direction:column}
.sv-drawer-h{flex:0 0 auto;display:flex;align-items:center;gap:10px;padding:12px 18px;background:var(--sv-zone);border-bottom:1px solid var(--sv-frame)}
.sv-drawer-h h3{margin:0;font-size:18px;color:#16243A;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sv-drawer-b{flex:1 1 auto;min-height:0;overflow:auto;padding:16px 18px}
.sv-drawer-f{flex:0 0 auto;display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;padding:11px 18px;
  background:var(--sv-edit);border-top:1px solid var(--sv-edit-line)}
.repo-ctx{max-width:340px}
.repo-mconf{padding:8px 12px 10px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;border-top:1px solid var(--line)}
.repo-mconf p{margin:0 0 4px;flex:1 1 100%;font-size:13px;color:#7A1D1D;line-height:1.4}
.repo-mconf .btn{padding:4px 10px;font-size:11.5px}
.dialog.repo.sleeves .repo-f .repo-src{font-family:var(--f-body);font-size:13.5px;color:var(--sv-ink2,#4F5E6E)}
@media (max-width:900px){
  /* narrow: the console's header on one line, the bar on two compact ones -
     the switch and New sleeve, then the search - and less padding around */
  .dialog.repo .repo-h{flex-wrap:nowrap;padding:8px 10px 8px 14px;gap:10px}
  .dialog.repo .repo-h h2{flex:none}
  .dialog.repo .repo-h{flex-wrap:wrap}
  .dialog.repo .repo-h .dlg-close{flex:none;margin-left:auto}
  .dialog.repo .repo-nav{order:3;width:100%}
  .sv-bar{grid-template-columns:auto minmax(0,1fr) auto;grid-template-rows:44px 40px;height:auto;padding:8px 14px;gap:6px 10px}
  .sv-ctx{grid-column:2;grid-row:1}
  .sv-find{grid-column:1 / -1;grid-row:2}
  .sv-newwrap{grid-column:3;grid-row:1}
  .sv-newwhy{display:none}
  .sv-bar.is-creating{grid-template-rows:44px}
  .sv-bar.is-creating .sv-find{display:none}
  .sv-body{padding:12px 14px}
  .sv-tools{padding:8px 14px}
  .sv-sel select{min-width:0;max-width:200px}
  .sv-kv{grid-template-columns:1fr}
  .sv-kv dt{margin-top:4px}
  .sv-drawer{width:100%}
  .sv-cmp{max-height:56%}
}
@media (max-width:640px){
  .sv-tiles{grid-template-columns:1fr 1fr;gap:10px}
  .sv-tile{min-height:0;padding:12px 12px 12px 17px}
  .sv-cards{grid-template-columns:1fr}
  .sv-ctx{display:none}
  .sv-mode button{padding:7px 10px}
  .sv-tools .sv-hint{display:none}
}
/* ── the New sleeve form (D157) ──
   Option 11 of proposals/new-sleeve-card.html: the form and a summary pinned
   beside it; Start from Blank or An existing sleeve; products from an Add a
   product dialog. The same frame, rules and type as the D156 view. */
.nc{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:16px;align-items:start}
.nc-form{min-width:0}
/* the summary is a column: its facts scroll, Create and Cancel stay below
   them, always whole; its height is the box it scrolls in (svAfterRender) */
.nc-side{position:sticky;top:0;background:var(--surface);border:1px solid var(--sv-frame);border-radius:10px;
  display:flex;flex-direction:column;overflow:hidden;min-width:0;overflow-wrap:anywhere}
.nc-side-s{flex:1 1 auto;min-height:0;overflow:auto;padding:14px 16px 12px;display:flex;flex-direction:column;gap:8px}
.nc-side-s>*{flex:none}
.nc-side h4{margin:6px 0 0;font-size:15px;color:#16243A}
.nc-side h4:first-child{margin-top:0}
.sv-drawer.is-create{width:min(1080px,100%)}
.nc-head{margin-bottom:12px}
.nc-start{display:flex;align-items:center;gap:10px 14px;flex-wrap:wrap;padding:12px 14px;margin:0 0 14px;background:var(--surface);
  border:1px solid var(--sv-frame);border-radius:10px}
.nc-start-l{font-size:15px;font-weight:600;color:#16243A}
.nc-start-h{flex:1 1 240px;font-size:13.5px;color:var(--sv-ink2)}
.nc-seg{display:inline-flex;flex-wrap:wrap;border:1px solid var(--sv-frame);border-radius:7px;overflow:hidden;background:var(--surface)}
.nc-seg button{appearance:none;border:0;border-right:1px solid var(--sv-frame);background:var(--surface);color:var(--sv-ink2);
  font:inherit;font-size:14px;padding:7px 14px;cursor:pointer;white-space:nowrap}
.nc-seg button:last-child{border-right:0}
.nc-seg button:hover{background:var(--surface-2);color:var(--ink)}
.nc-seg button[aria-pressed="true"]{background:#16243A;color:#fff;font-weight:600}
.nc-lab{margin:0 0 8px;font-size:14px;font-weight:600;color:#16243A}
.nc-lab+.nc-cats{margin-bottom:6px}
.nc-cats{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px;margin:0 0 14px}
.nc-cats:focus,.nc-types:focus,#ncRows:focus{outline:none}
.nc-cat{position:relative;appearance:none;text-align:left;font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--sv-frame);
  border-radius:8px;padding:9px 11px 9px 16px;cursor:pointer;display:flex;flex-direction:column;gap:2px}
.nc-cat::before{content:"";position:absolute;left:0;top:0;bottom:0;width:5px;border-radius:8px 0 0 8px;background:var(--cc)}
.nc-cat b{font-size:14px;font-weight:600;color:#16243A}
.nc-cat small{font-size:13px;color:var(--sv-ink2);line-height:1.35}
.nc-cat:hover:not([disabled]){border-color:var(--accent)}
.nc-cat[aria-pressed="true"]{border-color:#1F5FBF;box-shadow:0 0 0 2px #1F5FBF;background:#EEF4FD}
.nc-cat[disabled]{cursor:not-allowed;background:var(--surface-2)}
.nc-cat[disabled] b{color:var(--sv-ink2)}
.nc-types{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px}
.nc-type{display:flex;gap:9px;align-items:flex-start;border:1px solid var(--sv-frame);border-radius:8px;padding:9px 11px;cursor:pointer;background:var(--surface)}
.nc-type input{width:17px;height:17px;margin:2px 0 0;accent-color:#1F5FBF;flex:none}
.nc-type b{display:block;font-size:14px;font-weight:600;color:#16243A}
.nc-type small{display:block;font-size:13px;color:var(--sv-ink2);line-height:1.35}
.nc-type.on{border-color:#1F5FBF;background:#EEF4FD}
.nc-type.off{cursor:not-allowed;background:var(--surface-2)}
.nc-type.off b{color:var(--sv-ink2)}
.nc-type.clash{border-color:#B42318;background:#FDECEA}
.nc-type.clash small{color:#A11F15}
.nc-err{margin:8px 0 0;font-size:13.5px;color:#A11F15;font-weight:600;line-height:1.4}
.nc-info{margin:8px 0 0;font-size:13.5px;color:#173E80;background:#EAF1FC;border:1px solid #91B1E3;border-radius:6px;padding:7px 10px;line-height:1.4}
.nc-info:empty{display:none}
.nc-holds-notes .nc-info{margin:0 0 10px}
.nc-holds-notes:empty{display:none}
.nc-lost{margin:0 0 10px;font-size:13.5px;color:#7A4A00;background:#FFF1D6;border:1px solid #D9AD55;border-radius:6px;padding:7px 10px;line-height:1.4}
.nc-pick .sv-sect-b{padding:12px 14px}
.nc-pick-t{display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;margin:0 0 10px}
.nc-find{flex:1 1 240px;margin:0}
/* one ring, on the box, not a second one inside it */
.sv .nc-find input:focus-visible,.nc-dlg .nc-find input:focus-visible,.sv .sv-find input:focus-visible{outline:none}
.sv-find.is-gone{visibility:hidden}
.nc-count{display:block;font-size:12.5px;color:var(--sv-ink2);text-align:right;margin-top:2px}
.nc-count:empty{display:none}
.nc-head h3,.sv-head h3,.sv-crumbs b,.sv-drawer-h h3{overflow-wrap:anywhere}
.nc-done{margin:0 0 14px;font-size:14px;color:#155F2E;background:#E3F2E8;border:1px solid #86C29B;border-radius:8px;padding:10px 12px;line-height:1.45}
.nc-done .sv-hint{color:#2F5E3F}
.nc-dlg-n.nudge{color:#7A4A00}
.nc-namenote .nc-link{padding-left:4px}
.nc-chk{display:inline-flex;align-items:center;gap:6px;font-size:13.5px;color:var(--sv-ink2);cursor:pointer}
.nc-chk input{width:16px;height:16px;accent-color:#1F5FBF}
.nc-srcs{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:8px;max-height:300px;overflow:auto;padding:2px}
.nc-src{appearance:none;text-align:left;font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--sv-frame);border-radius:8px;
  padding:9px 11px;cursor:pointer;display:flex;flex-direction:column;gap:3px}
.nc-src:hover{border-color:var(--accent)}
.nc-src[aria-pressed="true"]{border-color:#1F5FBF;box-shadow:0 0 0 2px #1F5FBF;background:#EEF4FD}
.nc-src b{font-size:14.5px;font-weight:600;color:#16243A;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.nc-src small{font-size:13px;color:var(--sv-ink2)}
.nc-src-p{font-size:13px;color:var(--ink);line-height:1.4}
.nc-none{margin:4px 0;font-size:14px;color:var(--sv-ink2)}
.nc-ask{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;margin:0 0 10px;background:var(--sv-edit);border:1px solid var(--sv-edit-line);
  border-radius:8px;padding:10px 12px;font-size:14px}
.nc-ask b{color:#6B4500}
.nc-ask .spacer{flex:1}
/* the form's labels and buttons in the body face, sentence case: the long
   Create label in condensed capitals did not read (D157) */
.nc .repo-fld label{font-family:var(--f-body);font-size:14px;font-weight:600;letter-spacing:0;text-transform:none;color:#16243A}
.nc .repo-fld label small{font-weight:400;font-size:13px;color:var(--sv-ink2);margin-left:6px}
.nc .repo-fld input{font-size:14.5px;padding:8px 10px;border-color:var(--sv-frame)}
.nc .btn,.nc-dlg .btn,.nc-mbar .btn{font-family:var(--f-body);text-transform:none;letter-spacing:0;font-size:13.5px}
.nc-ptwrap{margin:0 -14px}
.nc-holds-notes:empty+.nc-ptwrap{margin-top:-12px}
.nc-pt td{vertical-align:middle}
.nc-mark{display:inline}
.nc-diff{display:inline-block;margin-left:8px;font-size:12.5px;font-weight:600;color:#6B4500;background:var(--sv-diff);border:1px solid var(--sv-edit-line);
  border-radius:4px;padding:0 6px;vertical-align:1px}
.nc-diff.add{color:#155F2E;background:#E3F2E8;border-color:#86C29B}
.nc .nc-pt input.nc-w{width:88px;min-width:0;height:auto;box-sizing:border-box;text-align:right;font-family:var(--f-body);font-size:14.5px;
  padding:6px 8px;border:1px solid var(--sv-frame);border-radius:6px;font-variant-numeric:tabular-nums;background:var(--surface)}
.nc .nc-pt input.nc-w[aria-invalid="true"]{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.nc-rowerr{display:block;font-size:12.5px;color:#A11F15;font-weight:600;margin-top:3px;white-space:nowrap}
.nc-rowerr:empty{display:none}
.nc-rm{padding:3px 10px;font-size:12px}
.nc-link{appearance:none;border:0;background:none;color:var(--accent);font:inherit;font-size:13.5px;font-weight:600;cursor:pointer;padding:0 0 0 6px}
.nc-link:hover{text-decoration:underline}
.nc-removed{margin:10px 0 0;font-size:13.5px;color:var(--sv-ink2)}
.nc-removed:empty{display:none}
.nc-addrow{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:12px 0 0}
.nc-empty{padding:18px 14px;text-align:center;font-size:14.5px;color:var(--sv-ink2);border:1px dashed var(--sv-frame);border-radius:8px;background:var(--sv-zone2)}
.nc-empty .btn{margin-left:6px}
.nc-later{margin:0 0 14px;font-size:13.5px;color:var(--sv-ink2);line-height:1.45}
.nc-made,.nc-todo{list-style:none;margin:0;padding:0;font-size:14px}
.nc-made li,.nc-todo li{display:grid;grid-template-columns:18px minmax(0,1fr);gap:8px;padding:6px 0;border-top:1px solid var(--sv-rule)}
.nc-made li:first-child,.nc-todo li:first-child{border-top:0}
.nc-made small{display:block;font-size:13px;color:var(--sv-ink2);line-height:1.35}
.nc-made .ic,.nc-todo .ic{font-weight:700;text-align:center}
.nc-made li.yes .ic,.nc-todo li.done .ic{color:#155F2E}
.nc-made li.no{color:var(--sv-ink2)}
.nc-made li.bad b,.nc-made li.bad small,.nc-made li.bad .ic,.nc-todo li.bad{color:#A11F15}
.nc-todo li.bad{font-weight:600}
.nc-todo li.open{color:var(--sv-ink2)}
.nc-based{margin:4px 0 0;font-size:13.5px;color:#173E80;background:#EAF1FC;border:1px solid #91B1E3;border-radius:6px;padding:8px 10px;line-height:1.45}
.nc-started{margin:0 0 14px}
.nc-bar{display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--surface-2);border:1px solid var(--sv-rule)}
.nc-bar i{display:block;height:100%;border-right:2px solid #fff}
.nc-bar i:last-child{border-right:0}
.nc-mix{margin:6px 0 0;font-size:14px;line-height:1.5}
.nc-mix .ok{color:#155F2E}
.nc-mix .bad{color:#A11F15}
.nc-go{flex:none;display:grid;gap:8px;padding:12px 16px 14px;background:var(--sv-zone2);border-top:1px solid var(--sv-frame)}
.nc-go .btn{width:100%;white-space:normal;text-align:center;padding:9px 12px}
.nc-create{font-size:14px}
.nc-create[aria-disabled="true"]{background:#9DB5DD;border-color:#9DB5DD}
/* a sleeve's product, its card over the sleeve (D233) */
.sv-plink{font:inherit;font-weight:700;color:var(--ink);background:none;border:0;padding:0;margin:0;cursor:pointer;text-align:left;
  text-decoration:underline;text-decoration-color:var(--line-strong);text-underline-offset:3px}
.sv-plink:hover,.sv-plink:focus-visible{color:#1E4FA3;text-decoration-color:currentColor}
.sv-plink.sm{font-weight:600}
.sv-pt td small .sv-plink{font-size:inherit}
.nc-dlg.sv-pdlg{height:auto;max-height:94%;width:min(980px,96%)}
.sv-pdlg .nc-dlg-h .dlg-close{position:static;margin:0}
.sv-pdb{padding:0 18px 16px;display:grid;gap:12px}
.sv-pmeta{margin:0;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.sv-pmeta .tk{font-family:var(--f-num);font-size:12px;color:var(--ink-2)}
.sv-pheld{border-color:#B7E0C5;background:#F4FBF6}
.sv-pht th,.sv-pht td{vertical-align:baseline}
.sv-pht th[scope=row]{font-family:var(--f-num);font-weight:700;color:var(--ink);text-align:left;white-space:nowrap}
.sv-pht td b{font-weight:600}
.sv-pht td small{display:block;color:#8A5A00;font-size:11px}
.sv-pht td.cd{font-family:var(--f-num)}
.sv-pnote{margin:0;font-size:13px;color:var(--ink-2)}
.sv-pfoot{margin:0;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
/* the Add a product dialog: over the whole view, a full sheet when narrow */
.nc-dlg-scrim{position:absolute;inset:0;background:rgba(15,36,62,.32);z-index:20}
.nc-dlg{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:min(1040px,96%);height:min(640px,94%);z-index:21;
  display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--sv-frame);border-radius:12px;box-shadow:0 20px 50px rgba(16,24,40,.32)}
.nc-dlg-h{display:flex;align-items:center;gap:10px;padding:14px 18px 10px}
.nc-dlg-h h3{margin:0;font-size:19px;color:#16243A}
.nc-dlg-h .spacer,.nc-dlg-r .spacer,.nc-dlg-ft .spacer{flex:1}
.nc-dlg-f{padding:0 18px 12px;display:grid;gap:10px;border-bottom:1px solid var(--sv-frame)}
.nc-dlg-r{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap}
.nc-f{display:inline-flex;align-items:center;gap:6px;font-size:13.5px;color:var(--sv-ink2)}
.nc-f select{font:inherit;font-size:14px;color:var(--ink);border:1px solid var(--sv-frame);border-radius:6px;padding:5px 28px 5px 8px;
  -webkit-appearance:none;appearance:none;cursor:pointer;
  background:var(--surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%234F5E6E' stroke-width='1.5'/%3E%3C/svg%3E") no-repeat right 10px center}
.nc-dlg-b{flex:1 1 auto;min-height:0;overflow:auto}
.nc-at{width:100%;border-collapse:collapse;font-size:14px}
.nc-at th{position:sticky;top:0;z-index:1;background:var(--sv-zone);border-bottom:1px solid var(--sv-frame);text-align:left;padding:8px 10px;
  white-space:nowrap;font-size:13.5px;font-weight:600;color:#16243A}
.nc-at th button{appearance:none;border:0;background:none;font:inherit;font-weight:600;color:#16243A;cursor:pointer;padding:0;width:100%;text-align:inherit;display:flex;gap:5px;align-items:center}
.nc-at th.num button{justify-content:flex-end}
.nc-at td{padding:7px 10px;border-bottom:1px solid var(--sv-rule);vertical-align:middle}
.nc-at td small{display:block;font-size:12.5px;color:var(--sv-ink2)}
.nc-at .num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.nc-at .tick{width:46px}
.nc-at input[type=checkbox]{width:17px;height:17px;margin:0;accent-color:#1F5FBF}
.nc-at tbody tr[data-ncdrow]{cursor:pointer}
.nc-at tbody tr[data-ncdrow]:hover td{background:rgba(31,95,191,.05)}
.nc-at tbody tr.on td{background:#E3EBFA}
.nc-at tbody tr.had td{color:var(--sv-ink2);background:var(--surface-2)}
.nc-had{font-size:12.5px;font-weight:600;color:#155F2E}
.nc-dlg-empty{padding:30px 20px;text-align:center;font-size:15px;color:var(--sv-ink2)}
.nc-dlg-empty p{margin:0 0 10px}
.nc-dlg-empty .btn{margin:0 4px}
.nc-dlg-ft{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:12px 18px;border-top:1px solid var(--sv-frame);background:var(--sv-zone2);border-radius:0 0 12px 12px}
.nc-dlg-n{font-size:14.5px;color:var(--sv-ink2)}
.nc-dlg-n b{color:var(--ink)}
/* narrow, the summary follows the form and this bar keeps Create in reach */
.nc-mbar{display:none}
@media (max-width:1100px){
  .nc{grid-template-columns:minmax(0,1fr) 280px}
}
@media (max-width:1000px){
  .nc{grid-template-columns:1fr}
  .nc-side{position:static;max-height:none!important;overflow:visible}
  .nc-side-s{overflow:visible}
  .nc-mbar{position:sticky;bottom:0;z-index:4;display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:14px -22px -26px;
    padding:10px 22px;background:var(--surface);border-top:1px solid var(--sv-frame);box-shadow:0 -4px 12px rgba(16,24,40,.10)}
  .sv-drawer .nc-mbar{margin:14px -18px -16px;padding:10px 18px}
  .nc-mbar-s{flex:1 1 160px;font-size:14px;font-weight:600}
  .nc-side .nc-go{display:none}
  .nc-mbar-s.open{color:#7A4A00}
  .nc-mbar-s.ok{color:#155F2E}
}
@media (max-width:640px){
  .nc-dlg{position:fixed;inset:0;left:0;top:0;transform:none;width:auto;height:auto;border-radius:0;border:0}
  .nc-dlg-scrim{position:fixed}
  .nc-dlg-ft{border-radius:0}
  .nc-at .nc-hn{display:none}
  .nc-cats{grid-template-columns:1fr 1fr}
  .nc-mbar{margin:14px -14px -12px;padding:10px 14px}
  .nc-types,.nc-srcs{grid-template-columns:1fr}
  .nc-cat{padding:8px 9px 8px 14px}
}
/* The source line shows only at the console's full width, beside the
   menus (D200, D203, D212); the close button keeps its place at the end */
.repo-h .repo-src{display:none}
@media (min-width:1321px){
  .repo-h{flex-wrap:nowrap}
  .repo-h .repo-src{display:inline}
  .dialog.repo .repo-h .dlg-close{flex-shrink:0}
}
@media (max-width:900px){
  .repo-b{grid-template-columns:180px 220px minmax(0,1fr)}
  .cat-b{grid-template-columns:180px minmax(0,1fr)}
}
/* below 900px the body's gutter is 14px, so the sticky Create bar reaches
   its edges by that much, not by the wide gutter's 22px (D158) */
@media (max-width:900px){
  .sv-body .nc-mbar{margin:14px -14px -12px;padding:10px 14px}
  .sv-body .sv-drawer .nc-mbar,.sv-drawer .nc-mbar{margin:14px -18px -16px;padding:10px 18px}
}
/* ---- the New edition form (D158): the D157 form and summary, with who gets
   it chosen as rules read back in words or painted on a currency x risk grid */
.ne-intro{margin:0 0 14px;font-size:14px;color:#173E80;background:#EAF1FC;border:1px solid #91B1E3;border-radius:8px;padding:10px 12px;line-height:1.45}
.ne-mode{margin:0 0 12px;padding:0;border:0;background:none}
.ne-rules{display:grid;gap:0}
.ne-rule{background:var(--surface);border-color:var(--sv-frame)}
.ne-rule .repo-rule-h{font-size:12.5px}
.ne-rule .repo-rule-f{grid-template-columns:92px minmax(0,1fr)}
.ne-rule .repo-rule-f .lbl{font-size:13.5px;color:#16243A;font-weight:600}
.ne-rule .repo-chip{font-size:13px;padding:3px 8px}
.ne-rw{margin:2px 0 0;font-size:13.5px;color:#173E80;line-height:1.4}
.ne-or{margin:6px 0;font-size:12.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--sv-ink2);text-align:center}
.ne-rules .repo-add{margin-top:10px;justify-self:start;font-family:var(--f-body);text-transform:none;letter-spacing:0;font-size:13.5px}
.ne-count{margin:12px 0 0;font-size:14.5px;line-height:1.5}
.ne-count .sv-hint{font-size:13.5px}
.ne-which{list-style:none;margin:8px 0 0;padding:10px 12px;border:1px solid var(--sv-rule);border-radius:8px;background:var(--sv-zone2);
  font-size:13.5px;line-height:1.5;max-height:220px;overflow:auto}
.ne-which li+li{margin-top:6px}
.ne-clash{margin:10px 0 0;font-size:13.5px;color:#7A1A12;background:#FDECEA;border:1px solid #E5A29B;border-radius:6px;padding:8px 10px;line-height:1.45;
  max-height:160px;overflow:auto}
.ne-allocs{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;margin:0 0 10px}
.ne-allocs .nc-lab{margin:0}
.ne-achips{display:inline-flex;flex-wrap:wrap;gap:6px}
.ne-achip{appearance:none;font:inherit;font-size:13.5px;border:1px solid var(--sv-frame);border-radius:16px;background:var(--surface);color:var(--sv-ink2);
  padding:4px 11px;cursor:pointer}
.ne-achip.on{background:#16243A;border-color:#16243A;color:#fff;font-weight:600}
.ne-gridwrap{overflow-x:auto;border:1px solid var(--sv-frame);border-radius:8px}
.ne-grid{border-collapse:separate;border-spacing:0;width:100%;min-width:480px;background:var(--surface);table-layout:fixed}
.ne-grid th,.ne-grid td{padding:0;border-bottom:1px solid var(--sv-rule);border-right:1px solid var(--sv-rule)}
.ne-grid tr:last-child th,.ne-grid tr:last-child td{border-bottom:0}
.ne-grid th:last-child,.ne-grid td:last-child{border-right:0}
.ne-grid thead th{background:var(--sv-zone);border-bottom:1px solid var(--sv-frame)}
.ne-grid tbody th{background:var(--sv-zone);text-align:left;width:1%;white-space:nowrap}
.ne-corner{width:170px}
.ne-hd{appearance:none;width:100%;border:0;background:none;font:inherit;font-size:13.5px;font-weight:600;color:#16243A;padding:8px 10px;cursor:pointer;text-align:inherit}
.ne-hd:hover{box-shadow:inset 0 0 0 2px #1F5FBF}
.ne-hd[aria-pressed="true"]{background:#D6E2F5}
.ne-hd[aria-pressed="mixed"]{box-shadow:inset 3px 0 0 #1F5FBF}
thead .ne-hd[aria-pressed="mixed"]{box-shadow:inset 0 -3px 0 #1F5FBF}
.ne-hd[aria-pressed="mixed"]:hover{box-shadow:inset 3px 0 0 #1F5FBF,inset 0 0 0 2px #1F5FBF}
.ne-cell{appearance:none;width:100%;min-height:46px;border:0;background:var(--surface);font:inherit;color:var(--ink);padding:5px 8px;cursor:pointer;
  display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;text-align:center}
.ne-cell b{font-size:14.5px;font-weight:600}
.ne-cell small{font-size:11.5px;line-height:1.2;color:var(--sv-ink2);overflow-wrap:anywhere}
.ne-cell.empty{cursor:default;color:var(--sv-ink2);background:var(--sv-zone2)}
.ne-cell.claimed{background:repeating-linear-gradient(135deg,#E7ECF3 0 6px,#F7F9FB 6px 12px)}
/* painted wins over empty: a painted cell with no portfolio under the
   allocations chosen still reads as painted (D158 review) */
.ne-cell.on{background:#1F5FBF;color:#fff;cursor:pointer}
.ne-cell.on small{color:#E6EEFB}
.ne-cell.clash{background:#B42318;color:#fff}
.ne-cell.clash small{color:#FFE3E0}
/* hover adds a ring and never replaces what the cell says (D158 review) */
.ne-cell:hover:not([aria-disabled="true"]){box-shadow:inset 0 0 0 2px #1F5FBF}
.ne-cell.on:hover,.ne-cell.clash:hover{box-shadow:inset 0 0 0 2px #fff,inset 0 0 0 4px #16243A}
.ne-cell:focus-visible,.ne-hd:focus-visible,.ne-achip:focus-visible{outline:2px solid #1F5FBF;outline-offset:-3px}
.ne-cell.on:focus-visible,.ne-cell.clash:focus-visible{outline-color:#fff}
.ne-legend{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;margin:8px 0 0;font-size:13px;color:var(--sv-ink2)}
.ne-legend .k{display:inline-block;width:14px;height:14px;border:1px solid var(--sv-frame);border-radius:3px;margin-right:5px;vertical-align:-2px;background:var(--surface)}
.ne-legend .k.on{background:#1F5FBF;border-color:#1F5FBF}
.ne-legend .k.claimed{background:repeating-linear-gradient(135deg,#C9D3E0 0 3px,#F7F9FB 3px 6px)}
.ne-legend .k.clash{background:#B42318;border-color:#B42318}
.ne-rwall{margin:10px 0 0;font-size:13.5px;color:#173E80;line-height:1.45}
.ne-nogrid{font-size:14px;color:#6B4500;background:var(--sv-edit);border:1px solid var(--sv-edit-line);border-radius:8px;padding:10px 12px;line-height:1.45}
.ne-nogrid p{margin:0 0 8px}
.ne-nogrid p:last-child{margin:0}
.ne-nogrid .btn{font-family:var(--f-body);text-transform:none;letter-spacing:0;font-size:13.5px}
.ne-undo{margin:0 0 10px;font-size:13.5px;color:#173E80;background:#EAF1FC;border:1px solid #91B1E3;border-radius:6px;padding:7px 10px}
.ne-where{margin:0 0 10px}
#neWhoErr:focus{outline:none}
#neWhoErr:focus-visible .nc-err{outline:2px solid #1F5FBF;outline-offset:2px}
.sv-tile-e{font-size:13px;color:var(--sv-ink2);font-weight:400}
.sv-kept.is-gone{background:#FFF1D6;border-color:#D9AD55}
.ne-cbar{display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--sv-zone);border:1px solid var(--sv-rule)}
.ne-cbar i{display:block;height:100%}
.ne-cbar i.mine,.ne-key i.mine{background:#1F5FBF}
.ne-cbar i.clash,.ne-key i.clash{background:#B42318}
.ne-cbar i.others,.ne-key i.others{background:repeating-linear-gradient(135deg,#9AA8B8 0 3px,#D5DCE5 3px 6px)}
.ne-cbar i.fb,.ne-key i.fb{background:#C9D3E0}
.ne-key{display:flex;flex-wrap:wrap;gap:4px 12px;margin:0;font-size:12.5px;color:var(--sv-ink2)}
.ne-key i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
@media (max-width:640px){
  .ne-corner{min-width:110px}
  .ne-cell{min-height:40px;padding:4px}
  .ne-cell small{display:none}
  .ne-rule .repo-rule-f{grid-template-columns:1fr}
}
/* ── the catalogue kept here (D165) ──
   The card says when its values last moved and who moved them; it edits in
   place, wider while it does, two fields a row. The toolbar's second line is
   what the catalogue is and how it changes. */
.cat-own{gap:8px;padding-top:0}
.cat-own .btn{padding:6px 11px;font-size:11.5px}
.cat-own .btn.on{background:#16243A;border-color:#16243A;color:#fff}
.cat-own .cat-src{font-family:var(--f-num);font-size:11.5px;color:var(--ink-3);margin-left:auto}
.cat-own .prd-flash{flex-basis:100%}
.cat-stamp{display:inline-block;align-self:flex-start;font-family:var(--f-num);font-size:11.5px;font-weight:600;color:#176A33;
  background:#E6F3EC;border-radius:10px;padding:2px 9px}
.cat-stamp.gone{color:#7A4A0A;background:#FEF3C7}
.cat-tbl td.ed{white-space:nowrap;font-family:var(--f-num);font-size:12px}
.prd-flash{margin:0;font-size:12.5px;color:#176A33;background:#E6F3EC;border:1px solid #B7DCC6;border-radius:5px;padding:6px 9px}
.prd-warn{margin:0;font-size:12.5px;color:#7A4A0A;background:#FEF3C7;border:1px solid #F3D48A;border-radius:5px;padding:6px 9px}
.prd-wd{margin-left:auto;color:#9B1C1C;border-color:#E5A29B}
.prd-wd:hover{color:#9B1C1C;border-color:#9B1C1C}
.prd-ask{border:1px solid #F3D48A;background:#FFFBEB;border-radius:6px;padding:10px 11px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.prd-ask p{margin:0;flex-basis:100%;font-size:12.5px;color:var(--ink);line-height:1.45}
.prd-ask .prd-note{flex-basis:100%}
.prd-hist{border:1px solid var(--line);border-radius:6px;padding:8px 10px}
.prd-hh{display:flex;align-items:center;justify-content:space-between}
.prd-hh .h{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3)}
.prd-hist-l{margin-top:8px}
.prd-hist-c{margin:3px 0 2px;padding-left:12px}
/* the card's parts keep their height and the panel scrolls, rather than the
   parts being squeezed to fit it */
.cat-detail>*{flex-shrink:0}
/* the form's Save stays in reach at the foot of the panel, however long the form */
.prd-edit .prd-acts{position:sticky;bottom:-16px;margin:0 -18px -16px;padding:10px 18px 14px;background:var(--surface);
  border-top:1px solid var(--line);z-index:1}
.prd-start{display:grid;gap:6px}
.prd-start select{font:inherit;font-size:13px;padding:5px 7px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);color:var(--ink)}
.prd-grid{display:grid;grid-template-columns:1fr 1fr;gap:4px 12px}
.prd-f{display:grid;gap:3px;min-width:0}
.prd-f.wide{grid-column:1 / -1}
.prd-f label{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--ink-3)}
.prd-f label small{font-weight:500;text-transform:none;letter-spacing:0;color:var(--ink-3)}
.prd-f input,.prd-f select{font:inherit;font-size:13.5px;padding:5px 7px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);color:var(--ink);min-width:0;width:100%;box-sizing:border-box}
.prd-f input[aria-invalid="true"],.prd-f select[aria-invalid="true"]{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.prd-locked{font-family:var(--f-num);font-size:13px;padding:5px 7px;border:1px dashed var(--line-strong);border-radius:4px;
  color:var(--ink-2);background:var(--surface-2);word-break:break-all}
.prd-hint{font-size:11.5px;color:var(--ink-3);min-height:0}
.prd-err{margin:0;min-height:15px;font-size:11.5px;line-height:1.3;color:#B42318}
.prd-err:empty{min-height:4px}
.prd-ccy-h{display:grid;gap:2px;margin-bottom:2px}
.prd-ccy-h b{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--ink-3)}
.prd-ccy-h small{font-size:11.5px;color:var(--ink-3)}
/* a benchmark (D204): the catalogue's column cut to its width */
.cat-tbl td.bm{max-width:220px;overflow:hidden;text-overflow:ellipsis;color:var(--ink-2)}
.prd-none{color:var(--ink-3)}
/* ── listings (D207) ──
   The catalogue's line is the first listing, the one a proposal holds
   (D214): a count says how many the product has, a dot marks a cell its
   listings differ in, and the arrow opens a row a listing beneath the line. */
.cat-tbl .cat-cnt{display:inline-block;margin-left:5px;font-family:var(--f-num);font-size:10px;font-weight:700;color:var(--ink-2);
  background:var(--surface-2);border-radius:8px;padding:0 6px;line-height:15px;vertical-align:1px}
.cat-tag{display:inline-block;margin-left:5px;font-family:var(--f-num);font-size:9.5px;font-weight:700;letter-spacing:.08em;
  text-transform:uppercase;border-radius:8px;padding:0 6px;line-height:15px;vertical-align:1px}
.cat-tag.mt{color:#6B3FA0;background:#F1EAFA}
/* listed by listing (D300): a row a listing, a mark on the one held; its
   class's name in a column of its own, cut to it; and, under the rows
   drawn so far, how many there are and the way to the rest */
.cat-tag.hd{color:#176A33;background:#EEF6F0}
/* a column's own filter (D301): a funnel at its header's right, faint
   until the header is pointed at, solid blue while it filters; the menu
   it opens floats under the header, over the rows */
.cat-tbl thead th .cat-sort{padding-right:26px}
.cat-filt{position:absolute;right:6px;top:50%;transform:translateY(-50%);appearance:none;border:0;background:none;
  width:18px;height:18px;padding:0;display:grid;place-items:center;border-radius:3px;color:var(--ink-3);
  opacity:.3;cursor:pointer;z-index:3;transition:opacity 120ms linear}
.cat-tbl thead th:hover .cat-filt,.cat-filt:focus-visible,.cat-filt[aria-expanded="true"]{opacity:1}
.cat-filt:hover,.cat-filt[aria-expanded="true"]{background:var(--line);color:var(--ink)}
.cat-filt.on{opacity:1;color:#fff;background:#1E4FA3}
.cat-filt:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.cat-fpop{position:absolute;z-index:7;width:270px;box-sizing:border-box;background:var(--surface);
  border:1px solid var(--line-strong);border-radius:6px;box-shadow:0 10px 30px rgba(12,24,44,.18);
  padding:10px 0 10px;display:flex;flex-direction:column;min-height:0}
.cat-fpop .hd{display:flex;align-items:baseline;justify-content:space-between;gap:10px;padding:0 14px 8px;
  font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--ink)}
.cat-fpop .hd .cat-clear{text-transform:none;letter-spacing:0;font-weight:400}
.cat-fpop .ls{overflow:auto;min-height:0;flex:1 1 auto}
.cat-fpop .cat-fo.all{font-weight:600;border-bottom:1px solid var(--line);padding-bottom:6px;margin-bottom:3px}
.cat-fpop .cat-ff{display:block;width:100%;box-sizing:border-box;margin:0;padding:0 8px;height:30px;line-height:28px;font:inherit;font-size:13px;
  border:1px solid var(--line-strong);border-radius:4px;background:var(--surface);color:var(--ink)}
.cat-fpop .cat-ff:focus{outline:2px solid var(--accent);outline-offset:-1px;border-color:var(--accent)}
.cat-fpop .cat-ff.bad{border-color:#B42318;outline-color:#B42318}
.cat-fpop #catFFind{width:calc(100% - 28px);margin:0 14px 6px}
.cat-fpop .cat-fl{display:grid;gap:4px;padding:0 14px;font-family:var(--f-num);font-size:11px;color:var(--ink-3)}
.cat-fpop .rg{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.cat-fpop .rg .cat-fl{padding:0}
.cat-fpop .rg{padding:0 14px}
.cat-fpop .nt{margin:8px 14px 0;font-size:11.5px;line-height:1.4;color:var(--ink-3)}
.cat-tbl td.cn{max-width:300px;overflow:hidden;text-overflow:ellipsis}
.cat-tbl tr.cat-more-r td{padding:14px 16px 18px 56px;color:var(--ink-3);font-size:12px;text-align:left;background:var(--surface)}
.cat-tbl td.vm::after{content:"\2022";color:var(--accent);font-weight:700;margin-left:3px}
.cat-lst{appearance:none;background:none;border:0;padding:0 4px 0 0;margin:0;font:inherit;font-size:11px;color:var(--ink-3);
  cursor:pointer;width:16px;text-align:left}
.cat-lst:hover{color:var(--accent)}
.cat-lst:focus-visible{outline:2px solid var(--accent);outline-offset:1px;border-radius:2px}
.cat-lst-no{display:inline-block;width:16px}
.cat-tbl tr.cat-sub td{background-color:var(--surface-2);height:28px;font-size:12px}
.cat-tbl tr.cat-sub td.nm{padding-left:30px;color:var(--ink-3);font-weight:400;font-size:11.5px;max-width:360px;overflow:hidden;text-overflow:ellipsis}
.cat-tbl tr.cat-sub td.nm.r1{color:#176A33;font-weight:700}
.cat-tbl tr.cat-sub.held td{background-color:#EEF6F0}
.cat-cmp-view{font-family:var(--f-num);font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);font-weight:700}
/* the card and the form of a product's classes and listings: wider, for
   their tables (D218) */
.cat-detail.lst:not(.prd-edit){width:min(860px,calc(100% - 24px))}
.cat-detail.prd-edit{width:min(780px,calc(100% - 24px))}
/* the card's width, dragged by the grip on its left edge (D299); the grip
   sits beside the panel, at its edge, so it stays put while the card scrolls */
.cat-detail.lst.sized{width:min(var(--cat-w),calc(100% - 24px))}
.cat-detail.lst.sized.full{width:calc(100% - 24px)}
.prd-sizer{position:absolute;top:0;bottom:0;right:min(860px,calc(100% - 24px));width:12px;transform:translateX(50%);
  cursor:ew-resize;z-index:5;touch-action:none}
.prd-sizer.form{right:min(780px,calc(100% - 24px))}
.prd-sizer.sized{right:min(var(--cat-w),calc(100% - 24px))}
.prd-sizer.full{right:calc(100% - 24px)}
.prd-sizer::before{content:'';position:absolute;top:50%;left:4px;width:4px;height:48px;margin-top:-24px;border-radius:2px;
  background:var(--line-strong);transition:background-color .12s}
.prd-sizer:hover::before,.prd-sizer:focus-visible::before,body.prd-sizing .prd-sizer::before{background:var(--accent)}
.prd-sizer:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
body.prd-sizing{cursor:ew-resize;user-select:none}
/* the factsheet card (D218): the product's facts in a strip over its tables */
.prd-kf{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border:1px solid var(--line);border-radius:6px;overflow:hidden}
.prd-kf>div{padding:6px 9px;border-right:1px solid var(--line);border-bottom:1px solid var(--line);min-width:0;margin-bottom:-1px}
.prd-kf>div:nth-child(4n){border-right:0}
.prd-kf small{display:block;font-family:var(--f-num);font-size:10px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.prd-kf b{display:block;font-size:12.5px;font-weight:600;color:var(--ink);overflow-wrap:anywhere}
.prd-kf b .prd-none,.prd-kf b small{font-weight:400}
.prd-kf b small{display:inline;font-family:var(--f-body);font-size:11px;letter-spacing:0;text-transform:none}
.prd-lst-t td.prd-cn{font-family:var(--f-num);color:var(--ink-2)}
.prd-lst-t tr.cls1 td{border-top-color:var(--line-strong)}
/* the form's listings (D218): a row each under the columns' heads */
.prd-pl{display:grid;gap:1px}
.prd-pl-r{display:grid;grid-template-columns:58px minmax(0,1.8fr) minmax(0,1fr) minmax(0,1fr) minmax(0,1fr) minmax(0,1.1fr) minmax(0,1fr) minmax(0,.7fr) minmax(0,.9fr) 18px;
  gap:0 8px;align-items:start;padding:3px 4px 0;border-radius:5px}
.prd-pl-hd{font-family:var(--f-num);font-size:10px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3);padding-bottom:2px}
.prd-pl-r.held{background:#EEF6F0}
.prd-pl-r.cls1{border-top:1px solid var(--line-strong);border-radius:0;margin-top:3px}
.prd-pl-r.dragging{opacity:.5}
.prd-pl-r.drop-before{box-shadow:0 -2px 0 var(--accent)}
.prd-pl-r.drop-after{box-shadow:0 2px 0 var(--accent)}
.prd-pl-r>.repo-mv{padding-top:5px}
.prd-pl-r>.x{font-size:16px;line-height:1;color:var(--ink-3);padding:6px 0 0;text-decoration:none}
.prd-pl-r>.x:hover{color:#9B1C1C}
.prd-pl-r .prd-f input,.prd-pl-r .prd-f select{font-size:13px;padding:4px 6px}
@media (max-width:640px){
  .prd-kf{grid-template-columns:repeat(2,minmax(0,1fr))}
  .prd-kf>div:nth-child(4n){border-right:1px solid var(--line)}
  .prd-kf>div:nth-child(2n){border-right:0}
  .prd-pl-hd{display:none}
  .prd-pl-r{grid-template-columns:repeat(2,minmax(0,1fr))}
  .prd-pl-r>.repo-mv,.prd-pl-r>.x{grid-column:auto}
}
.prd-kind{display:inline-block;margin-left:6px;font-size:9.5px;letter-spacing:.08em;border-radius:8px;padding:1px 7px;vertical-align:1px}
.prd-kind.f{color:#1E4FA3;background:#E6EEFA}
.prd-kind.s{color:#6B3FA0;background:#F1EAFA}
.prd-inview{margin:-4px 0 0;font-size:11.5px;color:var(--ink-3)}
.prd-cd{font-family:var(--f-num);font-weight:700;letter-spacing:.02em}
.prd-main{display:inline-block;margin-left:6px;font-family:var(--f-num);font-size:9px;font-weight:700;letter-spacing:.08em;
  text-transform:uppercase;color:#1E4FA3;background:#E6EEFA;border-radius:8px;padding:0 6px;line-height:14px;vertical-align:1px}
.prd-lst-v{border:1px solid var(--line);border-radius:6px;padding:8px 10px;display:grid;gap:6px}
.prd-lst-v .h{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3)}
.prd-lst-v .h small{font-family:var(--f-body);font-weight:400;letter-spacing:0;text-transform:none}
.prd-lst-tw{overflow-x:auto}
.prd-lst-t{width:100%;border-collapse:collapse;font-size:12px}
.prd-lst-t th{font-family:var(--f-num);font-size:10px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3);
  text-align:left;padding:0 6px 4px 0;white-space:nowrap}
.prd-lst-t td{padding:4px 6px 4px 0;border-top:1px solid var(--line);white-space:nowrap;vertical-align:top}
.prd-lst-t .num{text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums}
/* a mandate's fee group, set off from the figures before it (D263) */
.prd-lst-t .fg{padding-left:16px}
.prd-lst-t .mv{width:1%;padding-right:8px}
.prd-lst-t td.mv{padding-top:2px;padding-bottom:2px;vertical-align:middle}
.prd-lst-t td.mv .repo-mb{width:19px;height:20px}
.prd-ord{display:inline-block;min-width:18px;font-family:var(--f-num);font-size:11px;color:var(--ink-3)}
.prd-lst-t tr.held td{background:#EEF6F0}
.prd-lst-t tr.held .prd-main{color:#176A33;background:#DDEFE3}
.prd-lst-t tr.dragging td{opacity:.45}
.prd-lst-t tr.inview td:first-child{box-shadow:inset 3px 0 0 var(--accent);padding-left:6px}
.prd-bm{display:inline-block;max-width:180px;overflow:hidden;text-overflow:ellipsis;vertical-align:bottom}
/* a mandate's own name (D222): wraps rather than widening the card */
.prd-mn{display:inline-block;min-width:120px;max-width:220px;white-space:normal}
.prd-held{margin:0;font-size:11.5px;color:var(--ink-2);line-height:1.5}
.prd-held b{font-family:var(--f-num);font-weight:700;color:var(--ink)}
.prd-lst{margin:6px 0 4px;border-top:1px solid var(--line);padding-top:8px;display:grid;gap:8px}
.prd-lst .btn{justify-self:start}
.prd-lst-row{border:1px solid var(--line);border-radius:6px;padding:6px 10px 4px;display:grid;gap:4px;background:var(--surface)}
.prd-lst-row.dragging{opacity:.5}
.prd-lst-row.drop-before{box-shadow:0 -2px 0 var(--accent)}
.prd-lst-row.drop-after{box-shadow:0 2px 0 var(--accent)}
.prd-lst-h{display:flex;align-items:center;gap:6px;min-height:24px}
.prd-lst-h b{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--ink-2)}
.prd-lst-n{font-family:var(--f-num);font-size:12px;color:var(--ink-3);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.prd-lst-h .x{margin-left:auto;font-size:16px;line-height:1;color:var(--ink-3);padding:0;text-decoration:none}
.prd-lst-h .x:hover{color:#9B1C1C}
.prd-lst-g{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:2px 10px}
.prd-lst-g .prd-f.w2{grid-column:span 2}
.prd-lst-g .prd-f.wide{grid-column:1 / -1}
.prd-held-f{margin:0}
.imp-note{margin:0 0 8px;font-size:12.5px;color:var(--ink-2);background:var(--surface-2);border-radius:5px;padding:6px 9px}
@media (max-width:640px){.prd-lst-g{grid-template-columns:repeat(2,minmax(0,1fr))}}
.prd-note{font:inherit;font-size:13px;padding:5px 7px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);color:var(--ink);width:100%;box-sizing:border-box}
.prd-note-l{font-family:var(--f-num);font-size:11px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--ink-3)}
.prd-note-l small{font-weight:500;text-transform:none;letter-spacing:0}
.prd-reach{display:grid;gap:6px}
.prd-reach p{margin:0;font-size:12.5px;color:var(--ink-2);line-height:1.45}
.prd-reach p.warn{color:#7A4A0A;background:#FEF3C7;border-radius:5px;padding:6px 9px}
.prd-acts{align-items:center}
.prd-status{font-family:var(--f-num);font-size:11.5px;color:var(--ink-3)}
/* the import dialog, for a product file or a fee card file */
.imp-scrim{position:absolute;inset:0;background:rgba(15,36,62,.22);z-index:8}
.imp-dlg{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:min(640px,calc(100% - 40px));
  max-height:calc(100% - 60px);overflow:auto;background:var(--surface);border:1px solid var(--line-strong);border-radius:10px;
  box-shadow:0 22px 60px rgba(12,24,44,.28);padding:20px 22px;z-index:9;display:grid;gap:10px;font-size:13.5px}
.imp-dlg h3{margin:0;font-size:17px;color:var(--ink);padding-right:30px}
.imp-dlg .dlg-close{top:12px;right:14px}
.imp-lede{margin:0;color:var(--ink-2);line-height:1.5}
.imp-sum{margin:0;color:var(--ink)}
.imp-sec{border:1px solid var(--line);border-radius:6px;padding:6px 10px}
.imp-sec summary{cursor:pointer;font-size:13px;color:var(--ink)}
.imp-sec ul{list-style:none;margin:6px 0 2px;padding:0;display:grid;gap:5px;max-height:220px;overflow:auto}
.imp-sec li small{font-family:var(--f-num);color:var(--ink-3)}
.imp-sec .rev-changes{padding-left:14px;margin:2px 0 0}
.imp-wd{display:inline-flex;gap:6px;align-items:center;cursor:pointer}
.imp-wd.off{cursor:default;color:var(--ink-3)}
.imp-lines{max-height:260px;overflow:auto;padding-left:14px}
.imp-same{margin:0;color:#7A4A0A}
.imp-acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:4px}
/* ── the Fees tab (D166) ──
   The Uncalled Capital Allocation view's frame: the card read or edited in
   the main column, its files and its history at the side. */
.dialog.repo.fees{width:min(1480px,calc(100vw - 32px))}
.fee-b{grid-template-columns:minmax(0,1fr) 340px;position:relative}
.fee-h{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin:0 0 6px}
.fee-h h3{margin:0}
.fee-stamp{font-family:var(--f-num);font-size:12px;font-weight:600;color:#176A33;background:#E6F3EC;border-radius:10px;padding:2px 9px}
.fee-ph{font-family:var(--f-num);font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:#7A4A0A;background:#FEF3C7;
  border-radius:9px;padding:1px 8px}
.fee-tools{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:12px 0 10px}
.fee-tools .spacer{flex:1}
.fee-hint{font-size:12.5px;color:var(--ink-3);line-height:1.4;max-width:540px}
.fee-eyebrow{font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3);margin-right:4px}
.fee-in{width:72px;text-align:right;font-family:var(--f-num);font-size:13.5px;padding:4px 6px;border:1.5px solid var(--line-strong);
  border-radius:4px;background:var(--surface);color:var(--ink)}
.fee-c s{display:block;font-size:10.5px;color:var(--ink-3);text-align:right}
.fee-c.chg{background:#FFF7E0}
.fee-c.chg .fee-in{border-color:#D9A21B;font-weight:700}
.fee-c.new{background:#EEF4FC}
.fee-c.bad{background:#FDE8E8}
.fee-c.bad .fee-in{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.fee-gbox.bad .fee-gn{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
/* Group cards: the tiers along the top, then a card a row of the card */
.fee-tstrip{display:flex;align-items:center;gap:7px;flex-wrap:wrap;padding:9px 12px;margin:0 0 12px;
  border:1.5px solid var(--line-strong);border-radius:8px;background:var(--surface-2)}
.fee-tstrip .spacer{flex:1}
.fee-tstrip .btn{padding:5px 10px;font-size:11px}
.fee-tchip{font-family:var(--f-num);font-size:13px;font-weight:600;color:var(--ink);white-space:nowrap;
  padding:3px 9px;border-radius:5px;background:var(--surface);border:1px solid var(--line-strong)}
.fee-tchip.bad{border-color:#B42318;color:#9B1C1C;background:#FDE8E8}
.fee-arr{color:var(--ink-3)}
.fee-tpanel{border:1.5px solid var(--line-strong);border-radius:8px;padding:12px 14px;margin:-4px 0 12px;background:var(--surface)}
.fee-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(350px,1fr));gap:14px}
.fee-card{display:flex;flex-direction:column;min-width:0;overflow:hidden;background:var(--surface);
  border:1.5px solid var(--line-strong);border-radius:9px}
.fee-card.chg{border-color:#D9A21B;box-shadow:0 0 0 3px rgba(217,162,27,.14)}
.fee-card.bad{border-color:#B42318;box-shadow:0 0 0 3px rgba(180,35,24,.10)}
.fee-card-h{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:9px 12px;border-bottom:1px solid var(--line);background:var(--surface-2)}
.fee-sch{font-family:var(--f-num);font-size:10px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3)}
.fee-rn{font-size:15px;color:var(--ink)}
.fee-gnote{font-size:12px;color:var(--ink-3)}
.fee-ct{width:100%;border-collapse:collapse;table-layout:fixed;font-family:var(--f-num);font-size:13px;font-variant-numeric:tabular-nums}
.fee-ct .fee-ct-l{width:23%}
.fee-ct th{font-size:9.5px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--ink-3);padding:6px 5px 4px;text-align:right}
.fee-ct thead tr:first-child th{text-align:center;color:var(--ink-2);padding-bottom:0}
.fee-ct th.l{text-align:left;padding-left:12px}
.fee-ct tbody th{font-size:12.5px;font-weight:600;letter-spacing:0;text-transform:none;color:var(--ink-2);white-space:nowrap;
  border-top:1px solid var(--line);padding:5px 4px 5px 12px}
.fee-ct td{padding:5px;text-align:right;border-top:1px solid var(--line)}
.fee-ct .gap{border-right:1px solid var(--line-strong)}
.fee-ct td.tg{font-weight:700}
.fee-ct.editing td{padding:3px;vertical-align:top}
.fee-ct .fee-in{width:100%;min-width:0;padding:3px 4px;font-size:12.5px}
.fee-ct td.tg .fee-in{font-weight:700}
.fee-card-f{display:flex;align-items:center;gap:12px;margin-top:auto;padding:7px 12px;border-top:1px solid var(--line);font-size:12px;color:var(--ink-3)}
.fee-card-f .spacer{flex:1}
.fee-card.chg .fee-cstat{color:#7A4A0A}
.fee-card.bad .fee-cstat{color:#9B1C1C}
.fee-pmsg{margin:0;padding:7px 12px;font-size:12.5px;line-height:1.45;background:#EEF4FC;color:#1E4FA3;border-top:1px solid var(--line)}
.fee-pmsg.ok{background:#E6F3EC;color:#176A33}
.fee-pmsg.bad{background:#FDE8E8;color:#9B1C1C}
.fee-pmsg .cat-link{margin-left:6px}
.fee-list + .fee-pmsg,.fee-tools ~ .fee-pmsg{border:0;border-radius:6px;margin:0 0 10px}
.fee-newg{border-style:dashed;padding:12px 14px;justify-content:center}
.fee-newg h4,.fee-listadd h4{margin:0 0 4px;font-size:14px;color:var(--ink)}
/* Price list: one source, the groups down and the tiers across */
.fee-listwrap{overflow-x:auto}
.fee-list{width:100%;min-width:820px;border-collapse:separate;border-spacing:0;table-layout:fixed;background:var(--surface);
  border:1.5px solid var(--line-strong);border-radius:8px}
.fee-list .fee-lg{width:20%}
.fee-list thead th{padding:9px 8px;text-align:center;vertical-align:bottom;font-size:13.5px;font-weight:600;color:var(--ink);
  background:var(--surface-2);border-bottom:1.5px solid var(--line-strong);border-left:1px solid var(--line)}
.fee-list thead th.l{text-align:left;border-left:0;font-family:var(--f-num);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)}
.fee-list thead th.bad{background:#FDE8E8}
.fee-lt{display:block}
.fee-list .fee-te{display:flex;justify-content:center;margin-top:5px;font-weight:400}
.fee-tacts{display:flex;justify-content:center;gap:10px;margin-top:4px}
.fee-list tbody th{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);font-weight:600;vertical-align:middle}
.fee-list tbody th .fee-sch{display:block;font-weight:400}
.fee-gline{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;font-weight:400}
.fee-list tbody tr.chg th{box-shadow:inset 3px 0 0 #D9A21B}
.fee-list tbody tr.bad th{box-shadow:inset 3px 0 0 #B42318}
.fee-list td{text-align:center;padding:8px 6px;border-bottom:1px solid var(--line);border-left:1px solid var(--line)}
.fee-list tbody tr:last-child td,.fee-list tbody tr:last-child th{border-bottom:0}
.fee-big{display:block;font-family:var(--f-num);font-size:22px;font-weight:600;line-height:1.1;color:var(--ink);font-variant-numeric:tabular-nums}
.fee-rng{display:block;margin-top:3px;font-family:var(--f-num);font-size:12px;color:var(--ink-3);font-variant-numeric:tabular-nums}
.fee-lc.chg{background:#FFF7E0}
.fee-lc.bad{background:#FDE8E8}
.fee-lc.open{box-shadow:inset 0 0 0 2px #D9A21B;padding:6px}
.fee-lb{appearance:none;background:none;border:0;width:100%;padding:2px 0;border-radius:5px;cursor:pointer;color:inherit}
.fee-lb:hover{background:var(--surface-2)}
.fee-lb:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.fee-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;text-align:left}
.fee-trio label{display:block;margin:0 0 2px;font-family:var(--f-num);font-size:9.5px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--ink-3)}
.fee-trio .fee-c{border-radius:4px;padding:2px}
.fee-trio .fee-in{width:100%;min-width:0;padding:3px 4px;font-size:13px}
.fee-listadd{margin-top:14px;padding:12px 14px;border:1.5px dashed var(--line-strong);border-radius:8px}
.fee-help{margin:0 0 10px;font-size:12.5px;color:var(--ink-3);line-height:1.45}
.fee-tiers{list-style:none;margin:0;padding:0;display:grid;gap:6px}
.fee-tiers li{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.fee-tiers li.bad .fee-edge,.fee-list th.bad .fee-edge{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.fee-gn{font:inherit;font-size:13.5px;padding:4px 7px;border:1.5px solid var(--line-strong);border-radius:4px;background:var(--surface);
  color:var(--ink);width:170px}
.fee-x,.fee-tiers .btn{padding:3px 8px;font-size:11px}
.fee-add{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:10px;font-size:12.5px;color:var(--ink-3)}
.fee-add input,.fee-add select{font:inherit;font-size:13px;padding:4px 7px;border:1px solid var(--line-strong);border-radius:4px;
  background:var(--surface);color:var(--ink)}
.fee-add input{width:170px}
.fee-tl{font-weight:600;color:var(--ink);min-width:130px;font-size:13px}
.fee-te{font-family:var(--f-num);font-size:12.5px;color:var(--ink-2);display:inline-flex;align-items:center;gap:2px}
.fee-edge{width:62px;text-align:right;font-family:var(--f-num);font-size:13px;padding:3px 6px;border:1.5px solid var(--line-strong);
  border-radius:4px;background:var(--surface);color:var(--ink)}
.fee-files{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 16px}
.fee-files .btn{padding:6px 11px;font-size:11.5px}
.fee-hl{margin:4px 0 2px;padding-left:12px}
.fee-review .imp-lines li{font-size:12.5px}
.act-note{margin:4px 0 0;font-size:12.5px;color:var(--ink-2)}
.act-badge.withdrawn,.act-badge.removed{background:#FDE8E8;color:#9B1C1C}
/* the dialog's own boxes are full width at 15.5px (pickers.py); these are
   form fields set in a row, so they say their own size, at the dialog's
   specificity */
.dialog .prd-f input[type=text],.dialog .prd-f select{font-family:var(--f-body);font-size:13.5px;padding:5px 8px}
.dialog .prd-tick input[type=checkbox]{width:18px;height:18px;margin:6px 0 0;accent-color:var(--accent,#2b5f8a)}
.dialog .prd-f select{padding-right:26px}
.dialog .prd-start select{font-size:13px;padding:5px 26px 5px 8px}
.dialog input[type=text].prd-note{font-family:var(--f-body);font-size:13px;padding:5px 8px}
.dialog input[type=text].fee-gn{width:200px;flex:0 0 200px;font-family:var(--f-body);font-size:13.5px;padding:4px 7px}
.dialog .fee-card-h input[type=text].fee-gn{width:190px;flex:0 1 190px;font-size:14px;font-weight:600;padding:3px 7px}
.dialog .fee-list input[type=text].fee-gn{width:100%;flex:none;font-weight:600;padding:3px 6px;margin:2px 0}
.dialog .fee-list input[type=text].fee-edge{width:56px;flex:0 0 56px;padding:2px 5px}
.dialog input[type=text].fee-edge{width:72px;flex:0 0 72px;font-size:13px;padding:3px 6px;text-align:right}
.dialog .fee-add input[type=text]{width:180px;font-family:var(--f-body);font-size:13px;padding:4px 7px}
.dialog .fee-add select{width:auto;font-size:13px;padding:4px 26px 4px 7px}
.fee-tiers li{flex-wrap:nowrap}
.fee-tiers .btn{white-space:nowrap}
.fee-tiers .fee-te{white-space:nowrap}
@media (max-width:900px){
  .fee-b{grid-template-columns:minmax(0,1fr)}
  .cat-detail.prd-edit{width:100%}
  /* no dragging on a narrow screen: the usual widths (D299) */
  .prd-sizer{display:none}
  .cat-detail.lst.sized,.cat-detail.lst.sized.full{width:min(860px,calc(100% - 24px))}
  .cat-detail.prd-edit.sized,.cat-detail.prd-edit.sized.full{width:100%}
}
"""


def _asset(name):
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, 'js', name), encoding='utf-8') as fh:
        return fh.read()


REPO_JS = _asset('repository.js')
