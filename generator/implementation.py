# -*- coding: utf-8 -*-
"""Implementation step: attach PMG-authored sleeves of products to each category.

A sleeve is a fixed block whose product weights sum to 1. The category's weight in
the asset allocation is distributed proportionally across those products. Only the
BASE portfolio is implemented.

    all-in per product  = product cost + GS management fee   (additive)
    weighted fee (bp)   = all-in % x weight %
    portfolio total fee = sum of weighted fees
"""

IMPL_CSS = r"""
/* ── step nav ──
   The numbered-circle treatment from proposalToolv2: a numeral in a ring, the
   stage name over a one-line description, the two joined by a connector and
   centred over the document. Ported to this page's own tokens rather than
   v2's, so the theme swap of spec 6.5 stays a token change (D32).

   The SEMANTICS are unchanged and deliberately not v2's. v2 marks these
   aria-current="step", which describes a linear wizard; spec 13.2 fixes this
   nav as role="tablist" with aria-selected and arrow-key movement, which is
   what it is - two panels of one workspace, reachable in either order. Only
   the appearance is borrowed.

   .steps keeps display:flex, so the [hidden] !important rule above is still
   what hides it on the landing (spec 15.1). */
.steps{display:flex;align-items:center;justify-content:center;
  margin:0 0 clamp(25px,3.75vw,35px);padding:15px 0 20px;
  border-bottom:1px solid var(--line-strong)}
.step{appearance:none;background:none;border:0;font:inherit;color:var(--ink-2);
  display:flex;align-items:center;gap:12.5px;text-align:left;
  padding:11px 16px;border-radius:var(--radius-sm);cursor:pointer}
.step:hover{background:var(--surface-2);color:var(--ink)}
.step:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.step:disabled{opacity:.4;cursor:not-allowed}
.step:disabled:hover{background:none}
/* Once step 2 is reachable it breathes until it has been opened, so the PWA
   is told the next stage has unlocked rather than having to notice. The pulse
   is on the numeral, not the whole tab: a moving block of text is harder to
   read than a moving disc beside it - that much is unchanged, and it is why
   none of what follows touches the label.

   It is loud on purpose. The first version was a single faint ring on a slow
   cycle, which read as a rendering artefact rather than an invitation; this
   one carries a tinted disc, two rings leaving at different rates, and a small
   swell of the disc itself, on a cycle short enough to catch the eye without
   nagging. */
.step-beckon .step-index{animation:stepbeckon 1.6s ease-in-out infinite;
  border-color:var(--accent);color:var(--accent);background:#EAF1FC}
@keyframes stepbeckon{
  0%,100%{box-shadow:0 0 0 0 rgba(31,95,191,.55),0 0 0 0 rgba(31,95,191,.3);
    transform:scale(1)}
  50%{box-shadow:0 0 0 10px rgba(31,95,191,0),0 0 0 17px rgba(31,95,191,0);
    transform:scale(1.09)}
}
.step:disabled:hover{background:none}
.step-index{width:37.5px;height:37.5px;flex:0 0 auto;display:grid;place-items:center;
  border:1px solid var(--line-strong);border-radius:50%;background:var(--surface);
  font-family:var(--f-num);font-size:15px;font-weight:700;color:var(--ink-3);
  transition:background .15s ease,color .15s ease,border-color .15s ease}
.step-label{display:grid}
.step-label strong{font-family:var(--f-num);font-size:17px;font-weight:600;line-height:1.25}
.step-label small{font-size:13.5px;color:var(--ink-3);margin-top:1px;line-height:1.25}
.step[aria-selected="true"]{color:#16243A}
.step[aria-selected="true"] .step-index{background:#16243A;color:#fff;border-color:#16243A}
.step[aria-selected="true"] .step-label strong{font-weight:700}
.step-connector{width:100px;height:1px;flex:0 0 auto;background:var(--line-strong);margin:0 12.5px}
/* Narrow: the descriptions go before the stage names do, and the connector
   shrinks rather than pushing the second stage off the edge. */
@media (max-width:719px){
  .step-connector{width:30px;margin:0 5px}
  .step-label small{display:none}
}

/* The note under a segmented control or a level grid. It outlived the
   read-only variant summary this file used to open with: the variant is
   chosen with the base portfolio and step 2 no longer restates it. */
.vr-note{margin:1px 0 0;font-size:12.5px;color:var(--rail-ink-3);line-height:1.45}
/* the tactical tilt and volatility premium toggles: implementation choices,
   so they sit with the sleeves rather than in the strategic tier (D50). They
   follow the pickers, divided off the way the pricing group is. */
.overlay-group{display:grid;gap:14px;margin:16px 0 0;padding:15px 0 0;
  border-top:1px solid var(--rail-line)}
.tilt-field{display:grid;gap:4px}
.tilt-field .chk{margin:0}
.tilt-field.done label{color:var(--rail-ink)}
.tilt-field .chk-note{margin:0}
/* ── pricing: fee schedule and fee level (D51) ──
   The schedule is a two-way segmented control with nothing pressed until a
   PWA presses it; the level is a two-by-three grid, one row per source, so
   the six levels read as the band they are rather than as a list. Both sit
   with the sleeves because they price the sheet the sleeves build.

   They close the tier, below the pickers, and the group carries its own label
   because the tier heading says Sleeves and a fee schedule is not one. The
   rule is on TOP of the group here - between the sleeve list and pricing -
   and the last field drops its own, so the group's last line is not a rule
   sitting a few pixels above the tier's. */
.fee-group{margin:16px 0 0;padding:15px 0 0;border-top:1px solid var(--rail-line)}
/* PRICING is a section heading like the tier headings above it, and reads the
   same - it is only a separate rule because it sits inside a tier. */
.fee-group-h{margin:0 0 11px;font-family:var(--f-num);font-size:11px;font-weight:700;
  letter-spacing:.16em;text-transform:uppercase;color:var(--rail-ink-3);line-height:1}
/* ── the include-fees toggle (D52) ──
   Off, it is the only thing under the Pricing label and the table has no fee
   column; on, the schedule and the level unravel beneath it. The tick box
   matches the tactical tilt's, which is the rail's other section switch. */
.fee-toggle{display:grid;gap:4px}
.fee-toggle .chk{margin:0}
.fee-toggle.done label{color:var(--rail-ink)}
.fee-toggle .chk-note{margin:0}
.fee-body{display:block;margin:13px 0 0}
/* Reveal and hide. The reveal plays on nodes that were just rendered, where a
   transition would have nothing to move from, so both directions are keyframe
   animations; the leave fills forwards because it has to hold the collapsed
   state until the render that removes the block. max-height is the animatable
   stand-in for auto height - 420px clears the block at every rate grid the
   framework can serve, and the overflow only applies while it plays. */
@keyframes feeunravel{from{opacity:0;max-height:0;transform:translateY(-6px)}
  to{opacity:1;max-height:420px;transform:none}}
@keyframes feeravel{from{opacity:1;max-height:420px}
  to{opacity:0;max-height:0;transform:translateY(-6px)}}
.fee-body.unravel{animation:feeunravel 360ms cubic-bezier(.4,0,.2,1);overflow:hidden}
.fee-body.ravel{animation:feeravel 360ms cubic-bezier(.4,0,.2,1) both;overflow:hidden}
.fee-field{display:grid;gap:6px;margin:0 0 14px;padding:0 0 14px;
  border-bottom:1px solid var(--rail-line)}
.fee-group .fee-field:last-child{margin-bottom:0;padding-bottom:0;border-bottom:none}
.fee-field .fee-label{font-size:13px;font-weight:600;color:var(--rail-ink-2);line-height:1.3}
.fee-field.done .fee-label{color:var(--rail-ink)}
/* Two columns by default; the level's two controls set their own from the
   schema's lists, so a framework with four points would still lay out. */
.fee-seg{display:grid;grid-template-columns:1fr 1fr;
  border:1px solid var(--rail-input-border,#52739C);border-radius:4px;overflow:hidden}
.fee-seg button+button{border-left:1px solid var(--rail-input-border,#52739C)}
.fee-seg button{font:inherit;font-size:13px;font-weight:600;padding:7px 6px;cursor:pointer;
  background:var(--rail-input-bg,#1D2F4B);color:var(--rail-ink-2);border:0;line-height:1.2}
.fee-seg button+button{border-left:1px solid var(--rail-input-border,#52739C)}
.fee-seg button:hover{color:var(--rail-ink)}
.fee-seg button[aria-pressed="true"]{background:var(--rail-accent,var(--accent));
  color:var(--rail-accent-ink,#fff)}
.fee-seg button:disabled{cursor:default;opacity:.6}
.fee-seg button:focus-visible{outline:2px solid var(--rail-focus,#8FB4FF);outline-offset:-2px}
/* the card's own line: delivery version, adjustments, and the way in (D55) */
.fee-card{margin:6px 0 0;font-size:12px;color:var(--rail-ink-3);line-height:1.5}
/* What the level costs, under the control that sets it (F2). The money leads,
   because that is the figure the proposal is written around. */
.fee-outcome{display:flex;align-items:baseline;flex-wrap:wrap;gap:3px 10px;margin:9px 0 0;
  padding:8px 10px;border-radius:5px;background:var(--rail-input-bg,#1D2F4B);
  border:1px solid var(--rail-input-border,#52739C)}
.fee-outcome b{font-family:var(--f-num);font-size:17px;font-weight:700;color:var(--rail-ink,#fff);
  font-variant-numeric:tabular-nums;line-height:1.1}
.fee-outcome span{font-family:var(--f-num);font-size:13px;color:var(--rail-ink-2)}
.fee-outcome small{flex:1 0 100%;font-size:11.5px;color:var(--rail-ink-3)}
.fee-outcome.none{display:block;font-size:12.5px;color:var(--rail-ink-3);background:none;border-style:dashed}
/* the way into the card, under the toggle that turns fees on */
.fee-view{width:100%;margin:9px 0 0;font-size:12.5px;padding:6px 10px;
  background:var(--rail-input-bg,#1D2F4B);border:1px solid var(--rail-input-border,#52739C);
  color:var(--rail-ink);border-radius:4px;cursor:pointer}
.fee-view:hover{border-color:var(--rail-accent,var(--accent))}
.fee-view:focus-visible{outline:2px solid var(--rail-focus,#8FB4FF);outline-offset:2px}
/* ── the rate card panel (D55) ──
   The mandate dialog's chrome, widened for a six-column grid. A cell shows
   the rate in force; amber means an adjustment is saved on top of the
   delivered rate, blue means changed here and not yet saved. */
.dialog.wide{width:min(940px,calc(100vw - 32px))}
/* The card can be opened from inside the repository console (D58), so it
   stacks above that dialog and its scrim rather than under them. */
#feeDialog .scrim{z-index:94}
#feeDialog .dialog{z-index:95}
/* ── the fee card (D55), laid out to be read at a glance ──
   A short head (what delivery this is), one row of controls (which way the
   card is turned, and which slice), then the grid. Three things carry the
   emphasis and nothing else does: the two source groups are visibly two
   groups; the column of the level this proposal prices at is heavier and
   tinted; and, pivoted by fee group, the one cell that is THIS mandate's rate
   - its tier crossed with that level - wears a ring. Everything else is
   quiet, so those three read first. */
.dialog.rc{padding:22px 26px 20px}
.rc-head{display:flex;align-items:baseline;flex-wrap:wrap;gap:6px 14px;margin:0 0 16px;padding-right:36px}
.dialog.rc .rc-head h2{margin:0}
.rc-meta{display:flex;flex-wrap:wrap;gap:2px 14px;margin:0;font-family:var(--f-num);font-size:12.5px;
  color:var(--ink-3)}
.rc-meta b{color:var(--ink-2);font-weight:600}
.rc-controls{display:flex;align-items:center;flex-wrap:wrap;gap:10px 12px;margin:0 0 12px}
.rc-seg{display:flex;border:1px solid var(--line-strong);border-radius:4px;overflow:hidden}
.rc-seg button{appearance:none;border:0;border-left:1px solid var(--line-strong);background:var(--surface);
  color:var(--ink-2);font:inherit;font-size:13px;padding:6px 12px;cursor:pointer;white-space:nowrap}
.rc-seg button:first-child{border-left:0}
.rc-seg button:hover{background:var(--surface-2);color:var(--ink)}
.rc-seg button[aria-selected="true"]{background:#16243A;color:#fff;font-weight:600}
.rc-seg button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.rc-axis{width:auto;min-width:240px;font-size:13px}
.rc-loading{color:var(--ink-3);font-size:13px;margin:12px 0}
.rc-wrap{overflow-x:auto;border:1px solid var(--line-strong);border-radius:var(--radius)}
.rate-grid{border-collapse:collapse;width:100%;font-size:13px}
.rate-grid th,.rate-grid td{padding:0 12px;border-bottom:1px solid var(--line);white-space:nowrap;
  height:38px;vertical-align:middle}
.rate-grid thead th{font-family:var(--f-num);font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;
  color:var(--ink-3);background:var(--surface-2);font-weight:700;text-align:right;height:30px}
/* the two source groups: a spanning head with its own rule, and a stronger
   line plus a little air where one group becomes the next */
.rate-grid th.src{text-align:center;border-bottom:1px solid var(--line-strong);height:32px;
  font-size:11.5px;letter-spacing:.14em;color:var(--ink-2)}
.rate-grid th.src span{display:inline-block;padding:0 6px 3px;border-bottom:2px solid var(--ink-3)}
/* its own name, not .grp: the page has a .grp + .grp rule for stacked
   groups that would otherwise pad the second source head down */
.rate-grid .rc-grp{border-left:2px solid var(--line-strong);padding-left:20px}
.rate-grid thead th.rowhead{text-align:left;vertical-align:bottom;padding-bottom:8px}
/* the row head: an id set as a small pill, the band beside it, a tag when it
   is this mandate's own row */
.rate-grid tbody th.rowhead{text-align:left;font-weight:500;color:var(--ink);min-width:220px;
  display:flex;align-items:center;gap:9px;height:38px}
.rc-id{font-family:var(--f-num);font-size:11.5px;font-weight:700;letter-spacing:.04em;color:var(--ink-2);
  background:var(--surface-2);border:1px solid var(--line-strong);border-radius:4px;padding:1px 7px;line-height:17px;
  min-width:34px;text-align:center}
.rc-lbl{font-size:13px;color:var(--ink)}
.rc-tag{margin-left:auto;font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:.08em;
  text-transform:uppercase;color:#1E4FA3;background:#E3EBFA;border-radius:8px;padding:0 7px;line-height:16px}
/* the level this proposal prices at: heavier, tinted, named in its head */
.rate-grid th.lvl{color:#1E4FA3;background:#E9F0FB}
.rate-grid th.lvl small{display:block;font-size:9px;letter-spacing:.08em;font-weight:700;color:#1E4FA3;
  opacity:.85;margin-top:1px}
.rate-grid td.lvl{background:#F3F7FD;font-weight:700;color:#16243A}
/* this mandate's own row */
.rate-grid tr.mark td,.rate-grid tr.mark th.rowhead{background:#F0F4FB}
.rate-grid tr.mark td.lvl{background:#E3EBFA}
.rate-grid tr.mark th.rowhead{box-shadow:inset 3px 0 0 var(--accent)}
.rate-grid tr.mark .rc-id{background:#fff;border-color:#B9CDF0;color:#1E4FA3}
/* the one cell that is this mandate's rate */
.rate-grid td.ring{box-shadow:inset 0 0 0 2px var(--accent);border-radius:3px;color:#1E4FA3}
.rate-grid td.rate{font-family:var(--f-num);font-variant-numeric:tabular-nums;text-align:right;
  color:var(--ink-2);min-width:74px;font-size:13.5px}
.rate-grid tbody tr:last-child td,.rate-grid tbody tr:last-child th{border-bottom:none}
.rate-grid tbody tr:hover td:not(.lvl),.rate-grid tbody tr:hover th.rowhead{background:var(--row-hover,var(--surface-2))}
.rate-grid tbody tr.mark:hover td:not(.lvl),.rate-grid tbody tr.mark:hover th.rowhead{background:#E9EFF9}
/* the key: one swatch per emphasis, in the order they appear */
.rc-legend{display:flex;flex-wrap:wrap;gap:6px 18px;margin:10px 0 0;font-size:12px;color:var(--ink-2)}
.rc-legend i{display:inline-block;width:12px;height:12px;border-radius:3px;vertical-align:-2px;margin-right:6px;
  border:1px solid var(--line-strong);background:var(--surface)}
.rc-legend i.k-unit{border-style:dashed}
.rc-legend i.k-lvl{background:#E9F0FB;border-color:#B9CDF0}
.rc-legend i.k-mark{background:#F0F4FB;border-color:#B9CDF0;box-shadow:inset 3px 0 0 var(--accent)}
.rc-legend i.k-ring{box-shadow:inset 0 0 0 2px var(--accent);background:#E3EBFA;border-color:transparent}
.rc-actions{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:16px;flex-wrap:wrap}

/* ── the step-2 greeting (D97) ──
   The document dims and the rail does not: the panel the card is about is the
   one thing left legible, and it wears the guide's own focus blue. The card
   sits against the rail's edge with a pointer into it; below the rail's
   stacking breakpoint there is no edge to sit against, so it centres and the
   scrim covers everything. The rail is lit but INERT - nothing behind the
   card is clickable until OK, which is the only way out. */
#greetDialog .scrim{z-index:92}
#greetDialog .dialog{z-index:96}
.greet-scrim{left:var(--rail-w)}
body.rail-collapsed .greet-scrim{left:var(--rail-w-collapsed,48px)}
body.greeting .rail{z-index:93;box-shadow:0 0 0 2px var(--rail-focus,#8FB4FF),10px 0 34px rgba(143,180,255,.3)}
.dialog.greet{width:min(390px,calc(100vw - 32px));top:132px;left:calc(var(--rail-w) + 26px);
  transform:none;padding:20px 22px 18px}
body.rail-collapsed .dialog.greet{left:calc(var(--rail-w-collapsed,48px) + 26px)}
.dialog.greet::before{content:"";position:absolute;left:-9px;top:38px;width:16px;height:16px;
  background:var(--surface);border-left:1px solid var(--line-strong);border-bottom:1px solid var(--line-strong);
  transform:rotate(45deg)}
.greet-eyebrow{margin:0 0 6px;font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:.16em;
  text-transform:uppercase;color:var(--accent)}
.dialog.greet h2{margin:0 0 10px;font-size:19px;line-height:1.25}
.greet-lede{margin:0 0 12px;font-size:13.5px;color:var(--ink-2);line-height:1.55}
.greet-cats{list-style:none;margin:0;padding:0;display:grid;gap:4px}
.greet-cats li{display:flex;justify-content:space-between;gap:10px;padding:6px 10px;background:var(--surface-2);
  border-radius:var(--radius-sm);font-size:13px;color:var(--ink-2)}
.greet-cats li b{color:var(--ink);font-weight:600}
.greet-cats li i{font-style:normal;font-family:var(--f-num);font-variant-numeric:tabular-nums;
  font-size:12px;color:var(--ink-3)}
.greet-left{margin:11px 0 0;font-size:13px;color:var(--ink-2)}
.greet-acts{display:flex;justify-content:flex-end;margin:16px 0 0}
/* stacked: the rail is above the document, so there is no edge to point at */
@media (max-width:1039px){
  .greet-scrim{left:0}
  .dialog.greet{top:50%;left:50%;transform:translate(-50%,-50%)}
  .dialog.greet::before{display:none}
  body.greeting .rail{box-shadow:0 0 0 2px var(--rail-focus,#8FB4FF)}
}

/* ── custom fees (D96, D291) ──
   A list of the rows the proposal holds under its schedule, and beside it a
   panel in the rail's own colours with the total and the solver. The rail
   block under the level lists the same rows. */
#customDialog .scrim{z-index:94}
#customDialog .dialog{z-index:95}
/* ── other charges (D177) ──
   A short form: the FX commissions by trade size, the equity and ETF charge
   and the custody fee, each with its unit beside it. */
#chargesDialog .scrim{z-index:94}
#chargesDialog .dialog{z-index:95}
.dialog.oc{width:min(560px,calc(100vw - 32px))}
.oc-group{border:0;margin:14px 0 0;padding:0;min-width:0}
.oc-group legend{font-weight:600;font-size:13px;color:var(--ink);padding:0;margin-bottom:4px}
.oc-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:6px 0;
  border-bottom:1px solid var(--line,#E3E7EE)}
.oc-row label{font-size:13px;color:var(--ink-2)}
.oc-in{display:inline-flex;align-items:center;gap:5px;flex:none}
.oc-in input{width:132px;text-align:right;font-family:var(--f-num);font-size:13px;padding:5px 8px;
  border:1px solid var(--line-strong,#CDD5E0);border-radius:6px;background:#fff}
.oc-unit{min-width:24px;font-size:12px;color:var(--ink-3)}
.oc-unit.pre{min-width:0;text-align:right}
.oc-row.bad input{border-color:#B42318;background:#FFF5F5}
.oc-row.fixed input:disabled{background:var(--bg-2,#F1F3F6);color:var(--ink-3);border-color:var(--line,#E3E7EE);
  cursor:not-allowed}
.oc-fixed{font-size:11px;color:var(--ink-3);margin-left:6px;text-transform:uppercase;letter-spacing:.04em}
.oc-zero{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 10px;
  margin-top:6px;border-radius:6px;background:#FFF8E6;border:1px solid #F2D58A;font-size:13px;color:var(--ink)}
.oc-zero .btn{flex:none}
.oc-must{margin:10px 0 12px;padding:8px 10px;border-radius:6px;background:#EEF4FF;border:1px solid #B9CDF2;
  font-size:13px;font-weight:600;color:var(--ink)}
.dialog.cf{width:min(1120px,calc(100vw - 32px));max-height:calc(100vh - 32px);overflow:auto}
.cf-lead{margin:-8px 0 14px;font-size:13.5px;color:var(--ink-2);line-height:1.45}
.cf-lead b{color:var(--ink)}
.cf-body{display:grid;grid-template-columns:minmax(0,1fr) 304px;gap:20px;align-items:start}
@media (max-width:920px){.cf-body{grid-template-columns:minmax(0,1fr)}}
.cf-list{border-collapse:collapse;width:100%;font-size:13px}
.cf-list th,.cf-list td{padding:7px 12px;border-bottom:1px solid var(--line);text-align:right;vertical-align:middle;
  white-space:nowrap;font-family:var(--f-num);font-variant-numeric:tabular-nums}
.cf-list thead th{font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3);
  background:var(--surface-2);font-weight:700;vertical-align:bottom;white-space:normal;line-height:1.35}
.cf-list tbody tr:last-child th,.cf-list tbody tr:last-child td{border-bottom:none}
.cf-list th.cf-nameh,.cf-list th.cf-name{text-align:left}
.cf-list th.cf-name{font-family:var(--f-body);font-weight:500;color:var(--ink);white-space:normal;min-width:180px;line-height:1.3}
.cf-cnt{display:block;font-family:var(--f-num);font-size:10.5px;color:var(--ink-3);letter-spacing:.02em;line-height:1.3;font-weight:400}
.cf-list th.cust,.cf-list td.cust{border-left:2px solid var(--accent);background:#F7FAFF}
.cf-list thead th.cust{color:#1E4FA3}
.cf-list th.cf-holdh,.cf-list td.cf-hold{text-align:center;width:58px;padding-left:8px;padding-right:8px}
.cf-hold input{width:16px;height:16px;margin:0;accent-color:#16243A;cursor:pointer;vertical-align:middle}
.cf-hold input:disabled{cursor:not-allowed;opacity:.4}
.cf-fixed{font-size:11.5px;color:var(--ink-3);font-style:italic;font-family:var(--f-body)}
.cf-copy{appearance:none;background:none;border:1px dashed transparent;border-radius:3px;padding:2px 5px;
  font:inherit;color:inherit;cursor:pointer;font-variant-numeric:tabular-nums}
.cf-copy:hover,.cf-copy:focus-visible{border-color:var(--accent);color:#1E4FA3;outline:none}
.cf-list td.cust .cf-in{width:84px;text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums;
  font-size:13.5px;padding:4px 7px;height:auto}
.cf-list td.cust.bad .cf-in{border-color:var(--neg);background:#FDE8E8}
/* a held row: the brand's table highlight, so it reads as pinned and not as wrong */
.cf-list tr.held th.cf-name{box-shadow:inset 3px 0 0 #C9A72B}
.cf-list tr.held td.cust .cf-in{background:#FDF3AD;border-color:#C9A72B;font-weight:700}
.cf-tools{margin:12px 0 0}
.cf-tools .cf-lbl{font-size:13px;color:var(--ink-2)}
.cf-tools .btn{padding:8px 13px;font-size:12px}
.cf-hint{margin-left:auto;font-size:12px;color:var(--ink-3);font-style:italic}
.cf-release{margin-left:auto;font-size:12.5px;font-weight:600;text-decoration:underline;text-underline-offset:2px}
.cf-rail{background:var(--rail-bg,#12233f);color:var(--rail-ink,#fff);border-radius:var(--radius);padding:18px}
.cf-k{margin:16px 0 4px;font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:.12em;
  text-transform:uppercase;color:var(--rail-ink-2,#B6C2D2)}
.cf-k:first-child{margin-top:0}
.cf-k label{font:inherit;color:inherit;letter-spacing:inherit}
.cf-big{margin:0;font-family:var(--f-num);font-size:34px;font-weight:600;line-height:1.05;
  font-variant-numeric:tabular-nums;color:var(--rail-ink,#fff)}
.cf-sub{margin:4px 0 0;font-size:12px;line-height:1.4;color:var(--rail-ink-2,#B6C2D2)}
.cf-parts{list-style:none;margin:6px 0 0;padding:0;display:grid;gap:7px}
.cf-parts li{display:grid;grid-template-columns:1fr 56px 52px;gap:8px;align-items:center;font-size:11.5px;line-height:1.25}
.cf-parts small{margin-left:5px;font-size:9.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#FDF3AD}
.cf-parts i{display:block;height:6px;border-radius:3px;background:rgba(255,255,255,.14)}
.cf-parts u{display:block;height:6px;border-radius:3px;background:#7297C5}
.cf-parts b{text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums;font-weight:600}
/* the slider: the track and thumb are drawn here so the two engines agree */
.cf-track{position:relative;height:26px;margin-top:8px}
.cf-track input[type=range]{position:absolute;left:0;top:0;width:100%;height:26px;margin:0;padding:0;border:0;
  background:none;-webkit-appearance:none;appearance:none;cursor:pointer}
.cf-track input[type=range]:disabled{cursor:not-allowed;opacity:.45}
.cf-track input[type=range]::-webkit-slider-runnable-track{height:6px;border-radius:3px;background:rgba(255,255,255,.28)}
.cf-track input[type=range]::-moz-range-track{height:6px;border-radius:3px;background:rgba(255,255,255,.28)}
.cf-track input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:22px;height:22px;border-radius:50%;
  background:#fff;border:2px solid var(--rail-bg,#12233f);box-shadow:0 0 0 1px #fff;margin-top:-8px;cursor:grab}
.cf-track input[type=range]::-moz-range-thumb{width:18px;height:18px;border-radius:50%;background:#fff;
  border:2px solid var(--rail-bg,#12233f);box-shadow:0 0 0 1px #fff;cursor:grab}
.cf-track input[type=range]:focus-visible{outline:2px solid var(--rail-focus,#8FB4FF);outline-offset:2px;border-radius:4px}
/* where the default level's total sits on the track */
.cf-mark{position:absolute;top:-4px;width:8px;height:8px;background:#FDF3AD;transform:translateX(-50%) rotate(45deg);
  pointer-events:none;z-index:1}
.cf-ends{display:flex;justify-content:space-between;margin:2px 0 6px;font-family:var(--f-num);font-size:10.5px;
  color:var(--rail-ink-2,#B6C2D2)}
.cf-type{display:flex;align-items:center;gap:8px;margin:4px 0 0}
.cf-type input[type=text]{width:104px;text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums;
  font-size:13.5px;padding:5px 8px;height:auto;background:#fff;color:#1C2733;border:1px solid #fff}
.cf-type label{font-size:12px;color:var(--rail-ink-2,#B6C2D2)}
.dialog .cf-rail select{width:100%;font-size:12.5px;padding:6px 28px 6px 8px;height:auto;color:#1C2733;
  border:1px solid #fff;background:#fff var(--caret) no-repeat right 9px center/11px 7px}
.cf-blend{margin:12px 0 0;padding:10px 14px;border:1px solid rgba(255,255,255,.25);border-radius:var(--radius)}
.cf-blend ul{list-style:none;margin:0;padding:0;font-size:12.5px}
.cf-blend li{display:flex;justify-content:space-between;gap:10px;padding:3px 0}
.cf-blend li b{font-family:var(--f-num);font-variant-numeric:tabular-nums;font-weight:600}
.cf-blend li.sum{margin-top:3px;padding-top:5px;border-top:1px solid rgba(255,255,255,.25);font-weight:700}
.cf-actions{display:flex;gap:8px}
/* the custom sleeve builder (D170) */
.dialog.csl{width:min(980px,calc(100vw - 32px));padding:22px 26px 20px;max-height:calc(100vh - 32px);overflow:auto}
.csl-head{margin:0 0 14px;padding-right:36px}
.csl-head h2{margin:0 0 4px}
.csl-fields{display:grid;grid-template-columns:110px minmax(0,1fr);gap:8px 14px;align-items:center;
  margin:0 0 14px;font-size:13px}
.csl-fields > label,.csl-fields > .lbl{font-weight:600;color:var(--ink-2)}
.csl-fields input,.csl-fields select{font:inherit;font-size:13.5px;padding:6px 9px;border:1px solid var(--line-strong);
  border-radius:4px;background:var(--surface);color:var(--ink);width:100%;max-width:520px}
.csl .rc-seg{display:inline-flex}
.csl .rc-seg button[aria-pressed="true"]{background:#16243A;color:#fff;font-weight:600}
.csl-hint{margin:5px 0 0;font-size:12.5px;color:var(--ink-3);max-width:70ch}
.csl-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:6px}
.csl-tbl{border-collapse:collapse;width:100%;font-size:13px}
.csl-tbl th,.csl-tbl td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}
.csl-tbl thead th{font-family:var(--f-num);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;
  color:var(--ink-3);font-weight:700;background:var(--surface-2);white-space:nowrap}
.csl-tbl tbody th b{display:block;font-weight:600}
.csl-tbl tbody th small,.csl-tbl td small{display:block;font-size:11.5px;color:var(--ink-3);font-weight:400}
.csl-tbl .num{text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums;white-space:nowrap}
.csl-tbl td.below{color:#9B1C1C;font-weight:600}
.csl-tbl td.below small{color:#9B1C1C}
.csl-tbl tr.gone th b{color:#9B1C1C}
.csl-tbl input{width:78px;text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums;
  padding:4px 6px;border:1px solid var(--line-strong);border-radius:4px;background:var(--surface);color:var(--ink)}
.csl-tbl input[aria-invalid="true"]{border-color:var(--neg);background:#FDE8E8}
.csl-rm{appearance:none;background:none;border:0;font-size:17px;line-height:1;color:var(--ink-3);cursor:pointer;padding:2px 5px}
.csl-rm:hover{color:#9B1C1C}
.csl-tools{margin:8px 0 0}
.csl-empty{margin:8px 0;font-size:13px;color:var(--ink-3)}
.csl-add{margin:16px 0 0;border-top:1px solid var(--line);padding-top:12px}
.csl-add-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin:0 0 8px}
.csl-add-h h3{margin:0;font-size:14px}
.csl-add-h .mut{font-size:12px;color:var(--ink-3)}
.csl-add-h input{margin-left:auto;font:inherit;font-size:13px;padding:5px 8px;border:1px solid var(--line-strong);
  border-radius:4px;min-width:220px}
.csl-list{list-style:none;margin:0;padding:0;display:grid;gap:4px;max-height:240px;overflow:auto}
.csl-list li{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:5px 8px;
  border:1px solid var(--line);border-radius:4px}
.csl-pn b{display:block;font-size:13px;font-weight:600}
.csl-pn small{font-size:11.5px;color:var(--ink-3)}
.csl-actions{align-items:center}
.csl-foot{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;font-family:var(--f-num);font-size:12.5px;color:var(--ink-2)}
.csl-tot b.ok{color:#176A33}
.csl-tot b.no{color:#8A5A00}
.csl-tot .mut{color:var(--ink-3)}
.csl-chips{display:flex;flex-wrap:wrap;gap:5px}
.csl-chip{font-size:11px;font-weight:700;padding:1px 8px;border-radius:9px;letter-spacing:.02em}
.csl-chip.ok{background:#E6F3EC;color:#176A33}
.csl-chip.warn{background:#FBF1DC;color:#8A5A00}
.csl-chip.bad{background:#FDE8E8;color:#9B1C1C}
.csl-discard{color:#9B1C1C}
@media (max-width:640px){.csl-fields{grid-template-columns:1fr}}
.cf-rows{list-style:none;margin:6px 0 2px;padding:0;display:grid;gap:3px;font-size:12.5px;color:var(--rail-ink-2)}
.cf-rows li{display:flex;justify-content:space-between;gap:8px}
.cf-rows b{color:var(--rail-ink);font-family:var(--f-num);font-variant-numeric:tabular-nums;font-weight:600}
.cf-rows li.miss b{color:var(--rail-eyebrow,#F3C46B)}

/* ── how this mandate is priced (D84) ──
   The build-up behind a marginal blend. It borrows the fee card's head, wrap
   and actions; what is its own is the four-column sum and the level strip. */
.dialog.pb{width:min(700px,calc(100vw - 32px));padding:22px 26px 20px}
.pb-sub{margin:-8px 0 14px;font-size:13px;color:var(--ink-3);line-height:1.45}
.pb-grid{width:100%;border-collapse:collapse;font-size:13.5px;background:var(--surface)}
.pb-grid th,.pb-grid td{padding:9px 14px;border-bottom:1px solid var(--line);text-align:right}
.pb-grid thead th{font-family:var(--f-num);font-size:11px;letter-spacing:.07em;text-transform:uppercase;
  color:var(--ink-3);background:var(--surface-2);font-weight:700}
.pb-grid th:first-child,.pb-grid thead th:first-child{text-align:left}
.pb-grid td{font-family:var(--f-num);font-variant-numeric:tabular-nums;color:var(--ink)}
.pb-grid tbody th{font-weight:400}
.pb-id{font-family:var(--f-num);font-size:11.5px;font-weight:700;letter-spacing:.05em;color:var(--ink-2);
  background:var(--surface-2);border:1px solid var(--line-strong);border-radius:3px;
  padding:1px 6px;margin-right:9px}
.pb-band{color:var(--ink-2);font-size:13px}
.pb-grid tfoot th,.pb-grid tfoot td{border-top:2px solid #16243A;border-bottom:0;font-weight:700;
  padding-top:11px;color:var(--ink)}
.pb-eff{color:var(--accent);font-size:15px}
.pb-how{margin:14px 0 0;font-size:13px;color:var(--ink-2);line-height:1.55}
.pb-h{margin:18px 0 8px;font-family:var(--f-num);font-size:11px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--ink-3)}
.pb-levels{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:8px}
.pb-lv{border:1px solid var(--line-strong);border-radius:var(--radius-sm);padding:8px 10px;
  background:var(--surface)}
.pb-lv.on{border-color:var(--accent);background:#E9F0FB}
.pb-lv b{display:block;font-family:var(--f-num);font-size:10.5px;letter-spacing:.06em;
  text-transform:uppercase;color:var(--ink-3);font-weight:700;margin-bottom:2px}
.pb-lv.on b{color:#1E4FA3}
.pb-lv span{font-family:var(--f-num);font-size:15px;font-variant-numeric:tabular-nums;color:var(--ink)}
.pb-lv.on span{color:var(--accent)}
.rc-note{font-family:var(--f-num);font-size:12px;color:var(--ink-3)}
.dialog .md-err{margin-top:12px}

/* ── sleeve pickers in the rail ── */
.sl-list{display:grid;gap:9px}
.sl-row{display:grid;gap:5px}
.sl-row .cat{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
.sl-row .cat b{font-size:13px;font-weight:600;color:var(--rail-ink-2);line-height:1.3}
.sl-row .cat span{font-family:var(--f-num);font-size:12px;color:var(--rail-ink-3);
  font-variant-numeric:tabular-nums;flex-shrink:0}
.sl-row.done .cat b{color:var(--rail-ink)}
/* the guided picker (D95) takes the same mark as a guided field (D91) */
.sl-row.is-next .cat b{color:var(--rail-ink)}
/* Only the bar: the count is already beside the Sleeves heading, and the
   sentence repeated both of them (D2). */
.sl-progress{margin:12px 0 0}
.sl-bar{display:block;height:4px;border-radius:2px;background:#22334E;overflow:hidden;margin:0}
.sl-bar i{display:block;height:100%;background:var(--rail-accent);transition:width .2s}
/* What the chosen sleeve holds and costs, at this category's weight (C2).
   The figures are the same ones the table builds its weighted fee from. */
.sl-shape{display:flex;flex-wrap:wrap;gap:3px 12px;font-family:var(--f-num);font-size:11.5px;
  color:var(--rail-ink-3);letter-spacing:.02em;margin-top:1px}
.sl-shape .bad{color:#F3A9A2;font-weight:700}
/* custom sleeves in the rail (D170): the sleeve marked, its Edit, the
   strategic weight a custom one replaced, and whether the book adds to 100% */
.sl-shape.sl-custom{align-items:center}
.sl-cchip{font-family:var(--f-num);font-size:10.5px;font-weight:700;letter-spacing:.04em;
  padding:0 7px;border-radius:9px;background:#3A2C55;color:#D9C6F5;border:1px solid #6B559A;line-height:16px}
.sl-edit{appearance:none;background:none;border:0;padding:0;font:inherit;font-size:12px;font-weight:600;
  color:var(--rail-accent);cursor:pointer;text-decoration:underline;text-underline-offset:2px}
.sl-edit:focus-visible{outline:2px solid var(--rail-accent);outline-offset:2px}
.sl-shape .mut{color:var(--rail-ink-3);font-style:italic}
.sl-was{color:var(--rail-ink-3);margin-left:4px;font-size:11px}
.sl-bal{margin:0 0 4px;padding:8px 10px;border-radius:4px;font-size:12.5px;line-height:1.45;
  color:var(--rail-ink-2);border:1px solid var(--rail-line)}
.sl-bal.bad{border-color:#B9645A;background:rgba(185,100,90,.16);color:#F7D2CD}
.sl-bal.ok{border-color:#3F7A5A;background:rgba(63,122,90,.16)}
.sl-bal b{color:var(--rail-ink);font-family:var(--f-num)}

/* ── implementation table ── */
/* 30px below, matching .sec-head.stage-head - both steps open on the same
   block and must stand off their tables identically. */
.impl-head{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;
  flex-wrap:wrap;margin:0 0 30px}
.impl-gate{margin:0;font-size:14px;color:var(--ink-2)}

/* ── completion progress, from proposalToolv2's .completion-summary ──
   Replaces the pill that only ever said one of two things. Sits opposite the
   stage block, which .impl-head's space-between already positions. */
.completion-summary{min-width:230px}
.completion-line{display:flex;justify-content:space-between;gap:15px;
  font-family:var(--f-num);color:var(--ink-2);font-size:12px;margin-bottom:5px}
.completion-line strong{color:var(--ink);font-variant-numeric:tabular-nums}
/* The state that actually gates the download, beside the count (D2). */
.cs-state{font-weight:700;text-align:right;white-space:nowrap}
.cs-state.ready{color:#176A33}
.cs-state.blocked{color:#B45309}
.cs-state.error{color:#9B1C1C}
/* ── the same state, where the work happens (B4) ──
   The card at the foot is several screens below the table a change was just
   made to, so the consequence is also said directly under it. */
.impl-state{display:flex;gap:10px;flex-wrap:wrap;align-items:baseline;margin:12px 0 0;
  padding:10px 14px;border-radius:var(--radius-sm);font-size:13.5px;line-height:1.5;
  background:var(--surface-2);color:var(--ink-2);border-left:3px solid var(--line-strong)}
.impl-state b{font-family:var(--f-num);font-size:11.5px;letter-spacing:.11em;text-transform:uppercase;
  white-space:nowrap;color:var(--ink)}
.impl-state.ready{background:#E7F4EC;border-left-color:#176A33}
.impl-state.ready b{color:#176A33}
.impl-state.blocked{background:#FEF3C7;border-left-color:#B45309}
.impl-state.blocked b{color:#B45309}
.impl-state.error{background:#FDE8E8;border-left-color:#9B1C1C}
.impl-state.error b{color:#9B1C1C}
/* a named product is the way to its row (B3) */
.gate-go{appearance:none;background:none;border:0;padding:0;font:inherit;color:inherit;
  font-weight:700;text-decoration:underline;text-underline-offset:2px;cursor:pointer}
.gate-go:hover{color:#9B1C1C}
.gate-go:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:2px}
/* the row it lands on, lit long enough to be found */
.tbl.impl tr.lit th,.tbl.impl tr.lit td,.tbl.impl tr.lit .prodcol{animation:impllit 2.4s ease-out}
@keyframes impllit{0%,55%{background:#FDF0C4}100%{background:transparent}}
.sl-row.lit{animation:sleevelit 2.4s ease-out}
@keyframes sleevelit{0%,55%{background:rgba(143,180,255,.22)}100%{background:transparent}}
.progress-track{height:6px;background:var(--surface-2);border-radius:999px;overflow:hidden}
.progress-track i{display:block;height:100%;width:var(--progress);background:#176A33;
  transition:width .2s ease}
.progress-track.is-done i{background:#176A33}

/* ── export card, from proposalToolv2 ──
   Its structure verbatim; its greens, ambers and reds swapped for the ones
   this page's badges already use, so the card reads as part of the document
   rather than as a borrowed one. */
.impl-viz{padding-bottom:44px;border-bottom:1px solid var(--line-strong)}
.export-card{margin:44px 0 0;padding:24px 26px;display:grid;
  grid-template-columns:60px 1fr auto;gap:20px;align-items:center;
  background:var(--surface);border:1px solid var(--line-strong);
  border-left:4px solid #176A33;border-radius:7px;box-shadow:var(--shadow)}
.export-icon{width:50px;height:58px;display:grid;place-items:center;position:relative;
  background:#E7F4EC;border:1px solid #B7E0C5;border-radius:4px;color:#176A33;
  font-family:var(--f-num);font-size:20px;font-weight:750}
.export-icon:after{content:"";position:absolute;right:0;top:0;border-style:solid;
  border-width:0 0 12px 12px;border-color:transparent transparent #B7E0C5 transparent}
.export-copy h3{margin:0;font-family:var(--f-num);font-size:23px;font-weight:520;
  color:#16243A}
.export-copy>p:not(.eyebrow){margin:4px 0;color:var(--ink-2);font-size:13px}
/* Scoped through .export-copy rather than carrying v2's !important: the
   generic paragraph rule above is (0,2,1) because of its :not(), so a bare
   .export-gate.blocked at (0,2,0) loses the colour it is there to set. */
.export-copy>p.export-gate{font-weight:650}
.export-copy>p.export-gate.ready{color:#176A33}
.export-copy>p.export-gate.blocked{color:#B45309}
.export-copy>p.export-gate.error{color:#9B1C1C}
.btn-export{background:#176A33;color:#fff;border-color:#176A33;min-width:180px}
.btn-export:hover:not(:disabled){background:#12572a;border-color:#12572a}
@media (max-width:719px){
  .export-card{grid-template-columns:1fr;gap:14px}
  .export-icon{display:none}
  .btn-export{width:100%}
}
/* Narrower by the three fee columns when the proposal excludes them (D52).
   The width is transitioned so the table closes up as the columns collapse
   rather than snapping when the render lands. */
/* Smaller type than the step 1 tables carry: this one is 23 columns wide and
   read across, where those are read down. .tbl sets 15px for both. */
.tbl.impl{min-width:1690px;transition:min-width var(--col-motion);font-size:13px}
/* The document's cap is for reading down step 1; this table is read across,
   so while it is showing the document takes the whole screen beside the rail,
   as it already does with the rail folded. A wide enough screen then shows
   every column with no horizontal scroll. */
body.has-rail.step-impl .shell{max-width:none}
.tbl.impl.no-fees,.tbl.impl.fees-out{min-width:1340px}
.tbl.impl td.txt{white-space:nowrap}
/* both identity columns stay pinned while the attribute and money columns scroll */
/* Column 1 sizes to its longest label rather than a fixed 248px. Column 2 is
   pinned immediately after it, so its sticky offset has to follow: the
   implementation renderer measures column 1 after each paint and publishes
   the width as --impl-c1. The 248px fallback is the spec 9.3 value, used
   until the first measurement lands. */
.tbl.impl .rowhead{width:1%}
.tbl.impl .prodcol{position:sticky;left:var(--impl-c1,248px);z-index:1;width:1%;
  border-right:1px solid var(--line-strong)}
.tbl.impl thead .prodcol{z-index:4;background:var(--head-bg)}
.tbl.impl tr.asset .prodcol{background:var(--surface);color:var(--ink)}
/* The products column bands with the row it is in, not against it - the green
   was the only place on the page using that tint. */
.tbl.impl tr.asset.alt .prodcol{background:var(--surface)}
.tbl.impl tr.cat .prodcol{background:#E9EDF2}
.tbl.impl tr.grand .prodcol{background:#16243A}
/* The total row keeps its navy on hover: the row-hover tint washed the
   white text off it. Every other row still lights up. */
.tbl.impl tbody tr:not(.grand):hover .prodcol{background:var(--row-hover)}
/* ── narrow: one pinned column, not two (H1) ──
   At an 840px document the two pinned columns measured 449px - 53% of
   everything visible - leaving a 391px window onto thirteen more. Two frozen
   columns and a peephole is not a table. Below the rail's own breakpoint the
   product column scrolls with the rest, and the category column is capped and
   allowed to wrap rather than holding a whole line of text open. */
@media (max-width:1039px){
  .tbl.impl .prodcol{position:static;z-index:auto}
  .tbl.impl thead .prodcol{z-index:2}
  .tbl.impl thead tr.grp th.gpin.g2{position:static}
  .tbl.impl .rowhead{max-width:34vw}
  .tbl.impl tbody th,.tbl.impl thead th.rowhead{white-space:normal;line-height:1.25}
}
.tbl.impl td.txt,.tbl.impl th.txt{text-align:left}
.tbl.impl .tick{font-family:var(--f-num);color:var(--ink-2);letter-spacing:.02em}
.tbl.impl tr.cat td.num{font-weight:700}
.tbl.impl tr.grand th,.tbl.impl tr.grand td{background:#16243A;color:#fff;font-weight:700;
  border-top:2px solid #16243A}
.tbl.impl tr.grand th{background:#16243A}
.tbl.impl tbody tr.grand:hover th,.tbl.impl tbody tr.grand:hover td{background:#16243A;color:#fff}
/* A position below its product's minimum: a hard block, so it reads as one
   and the export says why. */
.tbl.impl tr.below-min th,.tbl.impl tr.below-min td{background:#FDE8E8;color:#7A1D1D}
/* The pinned products cell carries .asset here for the same reason the header
   z-index fix carries its weight (D72): tr.asset.alt above is (0,5,1) and would
   otherwise repaint every banded breaching row white while the rest of the row
   went pink. Matched at equal weight and declared later, rather than escalated. */
.tbl.impl tr.asset.below-min .prodcol{background:#FDE8E8}
.tbl.impl tbody tr.below-min:hover th,.tbl.impl tbody tr.below-min:hover td,
.tbl.impl tbody tr.below-min:hover .prodcol{background:#FBD9D9}
.tbl.impl tr.below-min .bdg.b-breach{margin-left:8px;vertical-align:middle}
/* The breach beside the name, in the column that is always on screen (B2).
   The row's pink fill was the only carrier of it at rest - the badge that
   explained it sat 753px to the right - which is colour alone, and a
   background pale enough to vanish on a meeting-room projector. */
.bdg.b-breach.sm{font-size:9.5px;letter-spacing:.07em;padding:0 5px;line-height:15px;
  margin-left:6px;vertical-align:1px}
/* a product held in place of one whose minimum the line falls short of
   (D192): said beside the name, as the breach is, in the slack colours */
/* the answer a line's mandate was chosen by (D264) */
.bdg.b-bind.sm{font-size:9.5px;letter-spacing:.04em;padding:0 5px;line-height:15px;margin-left:8px;vertical-align:middle;
  max-width:16em;overflow:hidden;text-overflow:ellipsis}
.bdg.b-slack.sm{font-size:9.5px;letter-spacing:.07em;padding:0 5px;line-height:15px;
  margin-left:6px;vertical-align:1px}
.stands-in{display:block;font-size:11px;color:var(--ink-3);line-height:1.3;margin-top:1px}
/* and the minimum it breaches, under its own notional */
.vs-min{display:block;font-family:var(--f-num);font-size:10.5px;font-weight:400;
  letter-spacing:.02em;color:#9B1C1C;line-height:1.2;margin-top:-1px}
/* what the implemented total is a total OF, while it is not all of it (D1) */
.of-all{display:block;font-family:var(--f-num);font-size:10.5px;font-weight:400;
  letter-spacing:.03em;color:rgba(255,255,255,.72);line-height:1.2;margin-top:-1px}
/* the sleeve pill: its name is the way back to the picker that set it (C3) */
.pill-go{appearance:none;background:none;border:0;padding:0;margin:0;font:inherit;color:inherit;
  cursor:pointer;border-radius:3px}
.pill-go:hover{text-decoration:underline;text-underline-offset:2px}
.pill-go:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.pill .pc{font-size:9.5px;font-weight:700;opacity:.72;margin-left:5px;letter-spacing:.02em}
/* attached by rule: a labelled glyph, not an emoji (G2) */
.pill-lock{width:9px;height:9px;margin-left:5px;vertical-align:-1px;opacity:.7}
.pill.p-sleeve.is-auto{cursor:default}
/* a custom sleeve (D170): the same pill in violet, and the strategic weight it
   replaced under the band's own */
.pill.p-sleeve.is-custom{background:#F1EBF9;color:#5B3591;border:1px solid #C7B3E3}
td small.was{display:block;font-family:var(--f-num);font-size:10.5px;font-weight:400;color:var(--ink-3);
  text-decoration:line-through;line-height:1.2}
.pill{display:inline-block;font-family:var(--f-num);font-size:11px;font-weight:700;
  letter-spacing:.04em;padding:1px 7px;border-radius:9px;white-space:nowrap}
.p-act{background:#E3EBFA;color:#1E4FA3;border:1px solid #B9CDF0}
.p-pas{background:#EEF1F4;color:#5B6B7C;border:1px solid #D8DEE6}
.p-sma{background:#E7F4EC;color:#176A33;border:1px solid #B7E0C5}
.p-etf{background:#FEF3C7;color:#B45309;border:1px solid #F3D48A}
.p-mf{background:#F3EDF9;color:#5B4380;border:1px solid #D9CCEA}
.p-int{background:#E8EEF5;color:#1E4FA3;border:1px solid #C4D5E8}
.p-ext{background:#F5F1E8;color:#7A5C2E;border:1px solid #E0D3BC}
.p-ucits{background:#E4F1F4;color:#1C5A69;border:1px solid #BCDCE4}
.p-icav{background:#EDEBF6;color:#453A7A;border:1px solid #CFC9E6}
.p-sleeve{background:#EEF1F4;color:#5B6B7C;border:1px solid #D8DEE6}
/* the fee group (D51): struck through, not removed, under a schedule that
   does not read it - the column still says what the product is */
.p-grp{background:#EEF1F4;color:#3E4E60;border:1px solid #D8DEE6}
/* ── the fee columns arriving and leaving (D52) ──
   A column has no width of its own: it takes it from the widest cell. So the
   animation runs on two things at once - the cell's side padding, and a span
   around the content whose max-width is what the column measures. Together
   they open the column from nothing and close it back to nothing, with the
   contents fading over the top. The leave fills forwards, because it has to
   hold the collapsed state until the render that removes the cells. */
.tbl.impl .fcw{display:inline-block;max-width:220px;overflow:hidden;
  white-space:nowrap;vertical-align:middle}
@keyframes feecolin{from{opacity:0;padding-left:0;padding-right:0}}
@keyframes feecolout{to{opacity:0;padding-left:0;padding-right:0}}
@keyframes feespanin{from{max-width:0;opacity:0}}
@keyframes feespanout{to{max-width:0;opacity:0}}
.tbl.impl.fees-in th.fee-col,.tbl.impl.fees-in td.fee-col{
  animation:feecolin 360ms ease-out}
.tbl.impl.fees-in .fcw{animation:feespanin 360ms cubic-bezier(.4,0,.2,1)}
.tbl.impl.fees-out th.fee-col,.tbl.impl.fees-out td.fee-col{
  animation:feecolout 360ms ease-in both}
.tbl.impl.fees-out .fcw{animation:feespanout 360ms cubic-bezier(.4,0,.2,1) both}
/* ── the initial allocation's twins (D136) ──
   For a book that holds private markets the three twins - Initial (%),
   Initial notional, Initial fee, each beside its long-term column - are always
   in the table, collapsed to nothing. A column measures its widest cell, so the
   side padding and a span's max-width are transitioned together, as the fee
   columns' are (D52), but on a class rather than a render: the motion plays
   both ways. Teal marks the initial world against the navy long-term one. */
.ini-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin:0 0 12px}
.ini-btn{display:inline-flex;align-items:center;gap:8px;font:inherit;font-size:13px;font-weight:600;
  color:#0F243E;background:#fff;border:1.5px solid #0F243E;border-radius:6px;padding:7px 13px;cursor:pointer;
  transition:background-color 360ms ease,color 360ms ease,border-color 360ms ease}
.ini-btn:hover{background:#EEF2F7}
.ini-btn:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.ini-btn svg{width:16px;height:16px;flex:none}
.ini-btn[aria-pressed="true"]{background:#0B5345;border-color:#0B5345;color:#fff}
.ini-note{font-size:12.5px;color:var(--ink-2,#4A5A6B)}
.ini-note i{display:inline-block;width:9px;height:9px;border-radius:2px;background:#0B5345;
  margin-right:6px;vertical-align:-1px}
.ini-note b{color:#0B5345}
.ini-fee{display:inline-block;max-width:0;opacity:0;overflow:hidden;white-space:nowrap;vertical-align:bottom;
  transition:max-width 360ms ease,opacity 360ms ease}
.ini-bar.ini-on .ini-fee{max-width:460px;opacity:1}
.tbl.impl .ini{transition:padding 360ms cubic-bezier(.4,0,.2,1),background-color 360ms ease,
  box-shadow 360ms ease}
.tbl.impl.has-ini:not(.ini-on) .ini{padding-left:0;padding-right:0}
.tbl.impl .iw{display:inline-block;max-width:0;opacity:0;overflow:hidden;white-space:nowrap;
  vertical-align:middle;transition:max-width 360ms cubic-bezier(.4,0,.2,1),opacity 360ms ease}
.tbl.impl.ini-on .iw{max-width:220px;opacity:1}
/* the green rule closes each Long-term / Initial pair on its right (D146;
   it opened the initial column on its left) */
.tbl.impl.ini-on .ini{box-shadow:inset -2px 0 0 #7FB8A6}
.tbl.impl.ini-on thead tr:not(.grp) th.ini{background:#DDEFE8;color:#0B5345}
.tbl.impl.ini-on tbody td.ini{background:#EAF5F1}
.tbl.impl.ini-on tbody tr.cat td.ini{background:#D5ECE4;color:#0B5345}
.tbl.impl.ini-on tbody tr.grand td.ini{background:#0B4A3F;color:#fff}
.tbl.impl td.ini .mv{font-weight:700;color:#0B5345}
.tbl.impl td.ini .zero{color:#8B98A6}
.tbl.impl td.ini small.called,.tbl.impl td.ini small.up{display:block;font-family:var(--f-num);
  font-size:10.5px;font-weight:500;line-height:1.2}
.tbl.impl td.ini small.called{color:#6A4290}
.tbl.impl td.ini small.up{color:#0B5345}
/* the row above the header that names each figure's world; it does not stick,
   so the sticky header never lands on top of it */
.tbl.impl thead tr.grp th{position:static;background:var(--surface,#fff);border:0;
  padding-top:0;padding-bottom:0;transition:padding 360ms ease}
.tbl.impl tr.grp .gh{width:0;min-width:100%;max-height:0;opacity:0;overflow:hidden;white-space:nowrap;
  text-overflow:ellipsis;text-align:right;font-size:10.5px;font-weight:700;letter-spacing:.08em;
  text-transform:uppercase;transition:max-height 360ms ease,opacity 360ms ease}
.tbl.impl.ini-on thead tr.grp th{padding-top:7px;padding-bottom:4px}
.tbl.impl.ini-on tr.grp .gh{max-height:40px;opacity:1}
/* its cells over the two pinned columns pin with them, opaque, so the world
   labels slide under them when the table scrolls across (D146) - as the
   header row's own corner does */
.tbl.impl thead tr.grp th.gpin{position:sticky;z-index:6;background:var(--surface,#fff)}
.tbl.impl thead tr.grp th.gpin.g1{left:0}
.tbl.impl thead tr.grp th.gpin.g2{left:var(--impl-c1,248px)}
.tbl.impl tr.grp th.lt .gh{color:#0F243E;border-bottom:2px solid #0F243E;padding-bottom:3px}
.tbl.impl tr.grp th.ini .gh{color:#0B5345;border-bottom:2px solid #0B5345;padding-bottom:3px}
@media (prefers-reduced-motion:reduce){
  .tbl.impl .ini,.tbl.impl .iw,.tbl.impl thead tr.grp th,.tbl.impl tr.grp .gh,.ini-fee,.ini-btn{transition:none}
}
/* Remove control inside the sleeve pill. Sized to stay inside an 11px pill
   without stretching it, and given a real hit area by the negative margin
   rather than by growing the pill. */
.pill-x{appearance:none;border:0;background:none;cursor:pointer;padding:0 0 0 5px;
  margin:0 -2px 0 1px;font:inherit;font-size:13px;line-height:1;color:inherit;
  opacity:.65;vertical-align:-1px}
.pill-x:hover{opacity:1;color:var(--neg,#B42318)}
.pill-x:focus-visible{outline:2px solid var(--accent);outline-offset:1px;border-radius:2px;
  opacity:1}
/* ── composition doughnuts, between the table and the download ── */
.impl-viz{margin:46px 0 0}
.impl-viz-head{margin:0 0 14px}
.impl-viz-head h3{margin:0 0 3px;font-family:var(--f-display);font-size:17px;color:#16243A;
  font-weight:600}
.impl-viz-head .sec-note{margin:0}
/* auto-fit rather than five fixed tracks: the row holds five across on a wide
   document and folds to three, then two, without a breakpoint per step - and
   it keeps working if a sixth attribute is ever added. */
.dn-row{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(196px,1fr))}
.dn-card{background:var(--surface);border:1px solid var(--line-strong);
  border-left:3px solid var(--accent);
  border-radius:var(--radius);padding:14px 15px 12px;min-width:0;
  display:flex;flex-direction:column;align-items:center}
.dn-card h4{margin:0 0 10px;font-family:var(--f-num);font-size:11.5px;letter-spacing:.09em;
  text-transform:uppercase;color:var(--ink-2);font-weight:700;align-self:flex-start}
.dn{width:118px;height:118px;display:block;transform:rotate(-90deg)}
.dn-arc{transition:stroke-dasharray .25s ease,stroke-dashoffset .25s ease}
.dn-key{list-style:none;margin:11px 0 0;padding:0;width:100%;display:grid;gap:3px}
.dn-key li{display:flex;align-items:center;gap:7px;font-size:12.5px;color:var(--ink-2);
  line-height:1.35}
.dn-sw{width:9px;height:9px;border-radius:2px;flex:0 0 auto}
.dn-nm{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dn-pc{font-family:var(--f-num);font-variant-numeric:tabular-nums;color:var(--ink);
  flex:0 0 auto}
.impl-empty{background:var(--surface);border:1px dashed var(--line-strong);border-radius:var(--radius);
  padding:clamp(28px,5vw,52px);text-align:center}
.impl-empty h3{margin:0 0 7px;font-size:18.5px;color:#16243A;font-family:var(--f-display)}
.impl-empty p{margin:0 auto;max-width:44ch;font-size:15px;color:var(--ink-2)}
/* ── custom portfolios (D171) ────────────────────────────────────────────── */
/* the rail: the switch between the two kinds, the custom tier */
.cp-confirm{margin:10px 0 0;padding:10px 12px;border:1px solid var(--rail-line);border-radius:4px;
  font-size:12.5px;line-height:1.45;color:var(--rail-ink-2)}
.cp-confirm b{display:block;color:var(--rail-ink);font-size:13px;margin:0 0 3px}
.cp-confirm p{margin:0}
.cp-confirm-btns{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 0}
.cp-confirm-btns .btn{font-size:12px;padding:6px 10px;flex:1 1 auto}
.cp-railstat{margin:0 0 10px;padding:8px 10px;border-radius:4px;font-size:12.5px;line-height:1.45;
  color:var(--rail-ink-2);border:1px solid var(--rail-line)}
.cp-railstat b{color:var(--rail-ink);font-family:var(--f-num);font-variant-numeric:tabular-nums}
.cp-railstat.bad{border-color:#B9645A;background:rgba(185,100,90,.16);color:#F7D2CD}
.cp-railstat.warn{border-color:#C9963F;background:rgba(201,150,63,.15);color:#F6E3BE}
.cp-railstat.ok{border-color:#3F7A5A;background:rgba(63,122,90,.16)}
.cp-line.is-out .cat span{color:#F3A9A2;font-weight:700}
.cp-line.is-wide .cat span{color:#F6D58E;font-weight:700}
.sl-shape .warn{color:#F6D58E;font-weight:700}
.cp-rail-btns{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 0}
.cp-rail-btns .btn{font-size:12px;padding:6px 10px}
.cp-rail-note{margin:12px 0 0}
/* the benchmark chosen for it (D211) */
.cp-bench{margin:0 0 12px}
.cp-bench .field-note{margin:4px 0 0}
/* step 1: what a custom proposal shows there */
body.cp-on #view-aa .sec.viz{display:none}
/* the grouped lines' names are long: they wrap rather than clip */
body.cp-on .tbl.alloc tbody tr.cat th .cw{white-space:normal}
.col-nm .cp-unbuilt{display:block;font-size:10px;font-weight:600;letter-spacing:.04em;color:#B45309;text-transform:none}
.col-role.cp-role{color:var(--ink-3)}
tr.asset.cp-ac th .cw{padding-left:14px;color:var(--ink-2)}
.cp-dash{color:var(--ink-3)}
.cp-est{font-family:var(--f-num);font-size:10px;letter-spacing:.06em;text-transform:uppercase;color:#B45309;margin-left:4px}
/* step 2: the blank slate */
.cp-blank{border:1px solid var(--line-strong);border-radius:var(--radius);background:var(--surface);
  padding:22px 22px 18px;margin:0 0 22px}
.cp-blank h3{margin:0 0 4px;font-family:var(--f-display);font-size:20px;font-weight:600;color:var(--ink)}
.cp-blank > p{margin:0 0 16px;font-size:14px;color:var(--ink-2);max-width:86ch;line-height:1.5}
.cp-ways{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0 0 18px}
@media (max-width:900px){.cp-ways{grid-template-columns:1fr}}
.cp-way{appearance:none;text-align:left;font:inherit;cursor:pointer;border:1px solid var(--line-strong);
  border-radius:var(--radius);background:var(--bg);padding:14px 16px;display:grid;gap:4px;color:var(--ink)}
.cp-way:hover{border-color:var(--accent);background:var(--surface)}
.cp-way:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.cp-way b{font-size:15px;color:var(--accent)}
.cp-way span{font-size:13px;color:var(--ink-2);line-height:1.45}
.cp-lim-h{margin:0 0 6px;font-family:var(--f-num);font-size:10.5px;letter-spacing:.09em;text-transform:uppercase;
  color:var(--ink-2);font-weight:600}
.cp-lim{width:100%;max-width:620px;border-collapse:collapse;font-size:13px}
.cp-lim th,.cp-lim td{padding:5px 6px;border-bottom:1px solid var(--line);text-align:left}
.cp-lim thead th{font-family:var(--f-num);font-size:10.5px;letter-spacing:.09em;text-transform:uppercase;
  color:var(--ink-2);font-weight:600}
.cp-lim .n{text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums;color:var(--ink-2)}
.cp-lim-more{margin:8px 0 0;font-size:12.5px;color:var(--ink-2);max-width:86ch;line-height:1.5}
/* step 2: the build, editable */
.cp-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 12px}
.cp-tools .btn{font-size:12.5px;padding:7px 12px}
.cp-refused{margin:0 0 10px}
/* as tall as a line of text, so a product row is no taller for it (D237) */
.tbl.impl input.cp-w{width:78px;text-align:right;font-family:var(--f-num);font-size:13px;font-variant-numeric:tabular-nums;
  border:1px solid var(--line-strong);border-radius:3px;padding:0 6px;height:20px;line-height:18px;box-sizing:border-box;
  background:#fff;color:var(--ink);vertical-align:middle}
.tbl.impl input.cp-w:focus{outline:2px solid var(--accent);outline-offset:0;border-color:var(--accent)}
.tbl.impl input.cp-w[aria-invalid="true"]{border-color:#B42318;background:#FDE8E8}
.tbl.impl input.cp-w.zero{border-style:dashed;background:#FFFBEB}
.tbl.impl input.cp-w.new{box-shadow:0 0 0 2px #FDE68A}
.tbl.impl input.cp-w:disabled{background:transparent;border-color:transparent;color:var(--ink)}
.cp-x{appearance:none;border:0;background:none;color:var(--ink-3);font-size:15px;line-height:1;padding:0 4px;
  cursor:pointer;margin-left:4px;vertical-align:1px}
.cp-x:hover{color:#B42318}
.cp-x:focus-visible{outline:2px solid var(--accent);border-radius:2px}
.cp-cat{font:inherit;font-size:11.5px;margin-left:8px;border:1px dashed #C9963F;border-radius:3px;padding:1px 3px;
  background:#FFFBEB;color:#7A4A00;max-width:210px}
.cp-sug{font-family:var(--f-num);font-size:10px;letter-spacing:.06em;text-transform:uppercase;color:#B45309;margin-left:6px}
.pill.p-sleeve.is-built{background:#EAF1FC;color:#174C99;border:1px solid #91B1E3}
.cp-scale{display:inline-flex;align-items:center;gap:5px;margin-left:10px;font-family:var(--f-num);font-size:11.5px;
  color:var(--ink-2);font-weight:400}
.cp-scale input{width:62px;text-align:right;font:inherit;font-size:12px;border:1px solid var(--line-strong);
  border-radius:3px;padding:1px 5px;background:#fff}
.cp-band{font-family:var(--f-num);font-size:11px;color:var(--ink-2);margin-left:10px;font-weight:400;white-space:nowrap}
.cp-band.wide{color:#B45309;font-weight:600}
.cp-band.out{color:#B42318;font-weight:600}
td small.cp-left{display:block;font-family:var(--f-num);font-size:10.5px;font-weight:400;color:#9B1C1C;line-height:1.2}
tr.grand td small.cp-left{color:#FDE8E8}
.cp-appr{display:flex;flex-direction:column;gap:8px;align-items:stretch}
.cp-appr .btn{white-space:nowrap}
/* the dialogs */
.dialog.cp-dlg{max-height:calc(100vh - 32px);overflow:auto}
.dialog.cp-dlg.cp-wide{width:min(1060px,calc(100vw - 32px))}
.cp-sub{margin:0 0 14px;font-size:14px;color:var(--ink-2);max-width:80ch;line-height:1.45}
.cp-pick-h{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 10px}
.cp-pick-h input[type=search]{font:inherit;font-size:13.5px;padding:6px 9px;border:1px solid var(--line-strong);
  border-radius:4px;min-width:240px;flex:1}
.cp-pick-h select{font:inherit;font-size:12.5px;padding:5px 6px;border:1px solid var(--line-strong);border-radius:4px;
  background:#fff;max-width:170px}
.cp-pick-wrap{max-height:min(52vh,460px);overflow:auto;border:1px solid var(--line);border-radius:4px}
.cp-pick{width:100%;border-collapse:collapse;font-size:13px}
.cp-pick th,.cp-pick td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}
.cp-pick thead th{position:sticky;top:0;background:var(--surface-2);font-family:var(--f-num);font-size:10.5px;
  letter-spacing:.08em;text-transform:uppercase;color:var(--ink-2);z-index:1;white-space:nowrap}
.cp-pick thead th button{appearance:none;border:0;background:none;font:inherit;color:inherit;letter-spacing:inherit;
  text-transform:inherit;cursor:pointer;padding:0}
.cp-pick td.n,.cp-pick th.n{text-align:right;font-family:var(--f-num);font-variant-numeric:tabular-nums;white-space:nowrap}
.cp-pick tr.held td{color:var(--ink-3)}
.cp-pick tr:hover td{background:var(--row-hover)}
.cp-pick b{font-weight:600;color:var(--ink)}
.cp-pick small{display:block;color:var(--ink-2);font-size:11.5px}
.cp-pick .cp-none{padding:18px;text-align:center;color:var(--ink-2)}
.cp-held{font-family:var(--f-num);font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3)}
.cp-paste{width:100%;min-height:150px;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;
  border:1px solid var(--line-strong);border-radius:4px;padding:8px}
.cp-paste.cp-note{min-height:80px;font-family:inherit}
.cp-note-l{display:block;font-weight:600;font-size:13px;margin:0 0 4px}
.cp-prev{width:100%;border-collapse:collapse;font-size:13px;margin:10px 0 0}
.cp-prev th,.cp-prev td{padding:4px 8px;border-bottom:1px solid var(--line);text-align:left}
.cp-prev td.n,.cp-prev th.n{text-align:right;font-family:var(--f-num)}
.cp-prev tr.bad td{background:#FDE8E8;color:#9B1C1C}
.cp-prev small{display:block;color:var(--ink-2);font-size:11.5px}
.cp-paste-note{margin:6px 0 0}
.cp-sl-grid{display:grid;grid-template-columns:minmax(0,.9fr) minmax(0,1.4fr);gap:16px;margin:0 0 6px}
@media (max-width:820px){.cp-sl-grid{grid-template-columns:1fr}}
.cp-sl-list{max-height:min(54vh,470px);overflow:auto;border:1px solid var(--line);border-radius:4px;padding:4px 0}
.cp-sl-cat{margin:8px 12px 2px;font-family:var(--f-num);font-size:10.5px;letter-spacing:.09em;text-transform:uppercase;
  color:var(--ink-2);font-weight:600}
.cp-sl{display:grid;grid-template-columns:18px minmax(0,1fr);gap:8px;align-items:start;padding:6px 12px;cursor:pointer;font-size:13.5px}
.cp-sl:hover{background:var(--row-hover)}
.cp-sl small{display:block;color:var(--ink-2);font-size:11.5px}
.cp-sl input:checked + span b{color:var(--accent)}
.cp-sl-prev h3{margin:0 0 2px;font-size:16px}
.cp-sl-prev .rc-note{margin:0 0 10px}
.cp-sl-w{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:0 0 4px;font-size:13.5px;font-weight:600}
.cp-sl-w input{width:90px;text-align:right;font:inherit;font-family:var(--f-num);font-size:14px;
  border:1px solid var(--line-strong);border-radius:4px;padding:4px 7px;background:#fff}
.cp-sl-w input[aria-invalid="true"]{border-color:#B42318;background:#FDE8E8}
"""

# ── sleeve library ─────────────────────────────────────────────────────────────
# name, [(product, ticker, style, type, cost%, mgmt fee%, weight in sleeve)]
import os

def _asset(name):
    """Read a JS payload from generator/js/ (see pickers._asset)."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, 'js', name), encoding='utf-8') as fh:
        return fh.read()

# the custom portfolio (D171) attaches to the implementation layer, after it
IMPL_JS = _asset('implementation.js') + '\n' + _asset('customPortfolio.js')
