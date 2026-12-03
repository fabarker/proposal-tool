# -*- coding: utf-8 -*-
"""Six comparison-picker variants over one shared core.

Currency and Hedging are scenario-level. A portfolio varies on Risk Level and
Allocation, where Allocation is the compound of AA Type + Include RE:

    Full + RE | Full | Ex HFs + RE | Ex HFs | Core | Ex Alts

Collapsing those two fields into one 6-option axis removes the cascade entirely,
whichever picker sits on top. Every variant here assumes it.
"""

SHARED_CSS = r"""
.rail-tiers{flex:1}
.tier{padding:14px 20px;border-bottom:1px solid var(--rail-line)}
.tier:last-of-type{border-bottom:none}
.tier-h{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin:0 0 9px}
.tier-h h3{margin:0;font-family:var(--f-num);font-size:11px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--rail-ink-3);font-weight:700}
.tier-count{font-family:var(--f-num);font-size:11.5px;letter-spacing:.08em;color:var(--rail-ink-2);
  font-weight:700}
/* ── rolling a tier up ──
   The base portfolio's settings are answered by the time step 2 opens, so the
   tier rolls up there and the chevron reopens it. max-height is the animatable
   stand-in for auto height; 520px clears the tier at its tallest (variant,
   allocation, risk, the exclusion and its note). visibility follows on a delay
   so the controls leave the tab order once they are out of sight, and arrives
   immediately on the way back in. */
.tier-roll{appearance:none;background:none;border:0;padding:0;margin:0 0 0 auto;
  width:22px;height:22px;display:grid;place-items:center;cursor:pointer;align-self:center;
  color:var(--rail-ink-3);font-size:15px;line-height:1;border-radius:4px;
  transform:rotate(90deg);transition:transform 320ms cubic-bezier(.4,0,.2,1),
  color 150ms linear}
.tier-roll:hover{color:var(--rail-ink)}
.tier-roll:focus-visible{outline:2px solid var(--rail-focus);outline-offset:2px}
.tier.is-rolled .tier-roll{transform:rotate(0deg)}
.tier-body{overflow:hidden;max-height:520px;opacity:1;visibility:visible;
  transition:max-height 420ms cubic-bezier(.4,0,.2,1),opacity 240ms linear 60ms,
  visibility 0s linear 0s}
.tier.is-rolled .tier-body{max-height:0;opacity:0;visibility:hidden;
  transition:max-height 420ms cubic-bezier(.4,0,.2,1),opacity 200ms linear,
  visibility 0s linear 420ms}
/* the frame in which the renderer paints the outgoing state, before it flips */
.tier-body.no-roll{transition:none}
.tier-edit{background:none;border:0;padding:0;font:inherit;font-size:12px;letter-spacing:.06em;
  text-transform:uppercase;color:var(--rail-accent);cursor:pointer;font-weight:700}
.tier-edit:hover{text-decoration:underline}
.tier-edit:focus-visible{outline:2px solid var(--rail-focus);outline-offset:2px}
.summary{font-size:14.5px;color:var(--rail-ink);line-height:1.5;margin:0}
.summary span{display:block;color:var(--rail-ink-2);font-size:13px}
/* The mandate as three labelled rows - label muted, value in the rail's ink -
   so a PWA reads "Top Account: $30,000,000" rather than a figure they have to
   name themselves. One grid, so the values line up whatever the label length. */
dl.md-kv{display:grid;grid-template-columns:auto 1fr;gap:3px 10px;align-items:baseline;
  font-size:13.5px;line-height:1.45}
dl.md-kv dt{color:var(--rail-ink-2);white-space:nowrap}
dl.md-kv dd{margin:0;color:var(--rail-ink);font-weight:500;overflow-wrap:anywhere}
.basis{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.basis .field label{font-size:12px}

.preview{margin:12px 0 0;font-size:14px;color:var(--rail-ink-2)}
.preview p{margin:0}
.preview ol{margin:6px 0 0;padding:0;list-style:none}
.preview li{display:flex;gap:8px;align-items:center;padding:4px 0;color:var(--rail-ink)}
.preview li b{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;
  border-radius:3px;background:var(--rail-accent);color:#fff;font-size:11px;flex-shrink:0}
.preview .none{color:var(--rail-ink-3);font-size:13px;line-height:1.45}
.pk-actions{margin:14px 0 0;display:grid;gap:8px}
.built{margin:12px 0 0;display:grid;gap:5px}
.built-row{display:flex;align-items:center;gap:8px;padding:5px 8px;border-radius:4px;
  background:var(--rail-input-bg);border:1px solid var(--rail-input-border);font-size:13px;
  color:var(--rail-ink)}
.built-row .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.built-row .tag{font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--rail-ink-3);
  font-weight:700}
.rm{background:none;border:0;color:var(--rail-ink-3);cursor:pointer;font:inherit;font-size:17px;
  line-height:1;padding:0 2px}
.rm:hover{color:#FF8A80}
.rm:focus-visible{outline:2px solid var(--rail-focus);outline-offset:2px}
.colcount{font-family:var(--f-num);font-size:12.5px;color:var(--ink-2)}

/* ── charts ───────────────────────────────────────────────────────────────
   Categorical slots are the brand's Data Visualization and Sequencing
   colours, its first seven in its order (D270), assigned in fixed order; the
   workbook and the deck draw from the same seven (DONUT_PALETTE). The house
   green/amber/red are NOT used here: they are reserved as status colours,
   and a status hue must never impersonate a series. */
:root{--cat-1:#092c61;--cat-2:#7297c5;--cat-3:#a6428c;--cat-4:#159788;--cat-5:#e0731a;
  --cat-6:#7537ad;--cat-7:#b03030}
.viz{--viz-grid:#E4EAF0;--viz-axis:#C3CDD8;--viz-ink:var(--ink);--viz-mut:var(--ink-2)}
.viz-grid{display:grid;grid-template-columns:1fr;gap:18px}
@media (min-width:1180px){.viz-grid{grid-template-columns:1fr 1fr}}
.viz-card{background:var(--surface);border:1px solid var(--line-strong);
  border-left:3px solid var(--accent);
  border-radius:var(--radius);padding:16px 18px 14px;min-width:0}
.viz-card h3{margin:0 0 2px;font-size:15px;font-weight:700;color:#16243A;
  font-family:var(--f-display)}
.viz-card .sub{margin:0 0 12px;font-size:13px;color:var(--ink-3)}
.viz-legend{display:flex;flex-wrap:wrap;gap:10px 14px;margin:0 0 12px;font-size:12.5px;
  color:var(--ink-2)}
.viz-legend i{font-style:normal;display:inline-flex;align-items:center;gap:6px}
.viz-legend .sw{width:11px;height:11px;border-radius:2px;display:inline-block}
.viz svg{width:100%;height:auto;display:block;overflow:visible}
.viz text{font-family:var(--f-num);fill:var(--viz-mut)}
.viz .ax{stroke:var(--viz-axis);stroke-width:1}
.viz .gl{stroke:var(--viz-grid);stroke-width:1}
.viz .seg{stroke:var(--surface);stroke-width:2}
.viz .seg:hover{filter:brightness(1.08)}
.viz .dot{stroke:var(--surface);stroke-width:2}
/* the columns' marks on the risk and return plane (D1) */
.viz text.rr-mark{fill:#fff;font-size:10.5px;font-weight:700;pointer-events:none}
.viz .rr-link{stroke:var(--viz-axis);stroke-width:1;stroke-dasharray:3 3}
.viz .rr-lead{stroke:var(--viz-mut);stroke-width:1}
.viz-legend .viz-note{color:var(--ink-3);margin-left:auto}
.viz .lbl{font-size:12px;fill:#fff;font-weight:700}
/* the one light slot (114:151:197) takes the brand navy, white on it reading too faintly (D270) */
.viz .lbl.on-light{fill:#092c61}
.viz .plbl{font-size:12.5px;fill:var(--ink);font-weight:600}
.viz .tick{font-size:11.5px;fill:var(--ink-3)}
.viz-tip{position:fixed;z-index:90;pointer-events:none;background:#16243A;color:#fff;
  border-radius:4px;padding:6px 9px;font-family:var(--f-num);font-size:13px;
  box-shadow:0 6px 18px -4px rgba(16,24,40,.4);display:none;white-space:nowrap}
.viz-tip.on{display:block}
.viz-tip b{color:#8FB4FF;font-weight:700}
.viz-empty{padding:26px 0;font-size:14px;color:var(--ink-3);text-align:center}
.tbl thead th.just-added{animation:landed 1.4s ease-out}
@keyframes landed{0%{background:#E3EBFA}60%{background:#E3EBFA}100%{background:var(--head-bg)}}
.pk-note{font-size:12.5px;color:var(--rail-ink-3);line-height:1.45;margin:10px 0 0}
/* ── landing ─────────────────────────────────────────────────────────────────
   The Swiss direction, chosen 30 Aug 2026. There is no hero artefact: the type
   is the design, and the only colour is the seven-category rule, drawn from the
   same validated palette the allocation table uses. The ground is a near-white
   the same ground as the workspace: both read --bg, so the two surfaces
   cannot drift apart on a retheme. */
body.phase-landing{background:var(--bg)}
body.phase-landing .rail{display:none}
body.phase-landing .shell{margin-left:0;max-width:none;padding:0}
body.phase-landing #alertArea{padding:0 clamp(20px,6vw,80px)}
/* Two rows: the copy takes what it needs and centres in the space left over,
   the admin strip sits in the foot row. align-content:center would collapse
   the 1fr, so the centring moves onto the copy itself (D108). */
#view-landing{min-height:100vh;display:grid;grid-template-columns:minmax(0,1fr);
  grid-template-rows:1fr auto;
  padding:clamp(32px,5vh,72px) clamp(20px,6vw,80px);background:var(--bg)}
.lp-inner{width:100%;max-width:1120px;margin:0 auto;align-self:center}
.lp-rule{height:2px;background:#16243A;margin:0 0 18px;transform-origin:left;
  animation:lp-grow .7s both}

/* the copy column arrives top to bottom, then holds still */
.lp-copy>*{animation:lp-rise .7s cubic-bezier(.2,.8,.2,1) both}
.lp-copy>:nth-child(1){animation-delay:.05s}
.lp-copy>:nth-child(2){animation-delay:.14s}
.lp-copy>:nth-child(3){animation-delay:.24s}

.lp-eyebrow{font-family:var(--f-num);font-size:11.5px;letter-spacing:.24em;
  text-transform:uppercase;color:#7C8B9C;margin:0 0 26px;font-weight:600}
/* The platform gets its name in the accent rather than the eyebrow's grey. It is
   a credit, and a credit nobody reads is not one - this is the only word on
   the line that has to carry. */
.lp-eyebrow b{color:var(--lp-navy);font-weight:700}
.lp-title{font-family:'Goldman Sans','GS Sans','Roboto',system-ui,sans-serif;font-weight:400;
  font-size:clamp(53px,6vw,99px);line-height:.96;letter-spacing:-.045em;color:#152135;
  max-width:15ch;margin:0}
.lp-title span{display:block}
/* The landing page in the brand's colours (D282): its signature blue
   (114:151:197) on the title's second line and the bullets, its navy
   (9:44:97) on Start Here and the platform's name. The rest of the tool keeps
   its own blue. */
#view-landing{--lp-blue:#7297C5;--lp-navy:#092C61}
.lp-title .lp-accent{color:var(--lp-blue)}

.lp-spec{display:flex;gap:2px;height:16px;border-radius:2px;overflow:hidden;
  position:relative;margin:26px 0 0}
.lp-spec span{flex:1;transform-origin:left;animation:lp-grow .55s cubic-bezier(.2,.8,.2,1) both}
.lp-spec span:nth-child(2){animation-delay:.06s}
.lp-spec span:nth-child(3){animation-delay:.12s}
.lp-spec span:nth-child(4){animation-delay:.18s}
.lp-spec span:nth-child(5){animation-delay:.24s}
.lp-spec span:nth-child(6){animation-delay:.30s}
.lp-spec span:nth-child(7){animation-delay:.36s}
.lp-spec::after{content:"";position:absolute;inset:0;pointer-events:none;
  background:linear-gradient(100deg,transparent 40%,rgba(255,255,255,.5) 50%,transparent 60%);
  transform:translateX(-100%);animation:lp-sheen 7s 2.6s infinite}

.lp-grid{display:grid;gap:36px;grid-template-columns:1fr;margin-top:26px;padding-top:22px;
  border-top:1px solid var(--line-strong)}
.lp-lede{font-size:16.5px;line-height:1.62;color:var(--ink-2);max-width:46ch;margin:0 0 34px}
/* What the tool is for, in two lines. The marker is a square in the accent,
   which is the same rectilinear language as the colour bars above it - a
   round bullet would be the only curve on the page. */
.lp-points{list-style:none;margin:0 0 40px;padding:0;display:grid;gap:15px;max-width:88ch}
.lp-points li{position:relative;padding-left:24px;font-size:16.5px;line-height:1.5;
  color:var(--ink-2)}
.lp-points li::before{content:"";position:absolute;left:0;top:.55em;width:9px;height:9px;
  background:var(--lp-blue)}

/* No arrow. With Open an Account at the far end of the same row (D109), a
   right-pointing arrow read as "go to the button over there" rather than
   "begin" - it pointed at the other door (D112). The pulse and halo carry the
   invitation on their own. */
.lp-cta{font-size:16px;padding:12px 34px;border-radius:0;letter-spacing:.02em;
  position:relative;display:inline-flex;align-items:center;justify-content:center;
  --btn-case:none;                       /* the landing CTA is sentence case, unlike app buttons */
  background:var(--lp-navy);border-color:var(--lp-navy);color:#FFFFFF;
  animation:lp-pulse 2.8s .9s ease-in-out infinite}
.lp-cta:hover{background:#0F3A7A;border-color:#0F3A7A}
.lp-cta::before{content:"";position:absolute;inset:-1px;border:2px solid currentColor;
  pointer-events:none;opacity:0;animation:lp-halo 2.8s .9s ease-out infinite}
.lp-cta:focus-visible{outline:2px solid var(--lp-navy);outline-offset:3px}

/* The second door. Quieter than the CTA - it is the rarer job, and the pulse
   belongs to one button only - but a real button rather than a link, because
   it opens the same kind of thing Start Here opens (D107). stretch keeps the
   pair the same height whatever either one holds. */
.lp-doors{display:flex;align-items:stretch;gap:20px;flex-wrap:wrap}
/* The scenario last left, with its way back (D256). */
.lp-resume{margin:18px 0 0;font-size:14.5px;color:var(--ink-2);display:flex;align-items:center;gap:10px}
.lp-resume[hidden]{display:none}
.lp-resume a{font-weight:600;color:var(--accent);text-underline-offset:3px}
/* Its way out (D257): the line goes, the scenario stays on the service. */
.lp-resume-x{flex:none;width:24px;height:24px;padding:0;border:1px solid var(--line-strong);border-radius:50%;
  background:var(--surface);color:var(--ink-2);font-size:15px;line-height:1;cursor:pointer;
  display:inline-grid;place-items:center}
.lp-resume-x:hover{color:var(--ink);border-color:var(--ink-3)}
.lp-resume-x:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* Hard right, on the far side of the column. It is a different job from the
   one on the left, and the admin strip below already runs its links out to
   this edge - so the lower half reads on one axis rather than as a cluster
   against the left margin (D109). */
.lp-second{font-size:15px;font-weight:700;letter-spacing:.02em;padding:12px 30px;
  border-radius:0;--btn-case:none;display:inline-flex;align-items:center;
  margin-left:auto;
  /* Navy outline, not the standard hairline: navy is already the rule above
     the eyebrow and the title itself, so the door gains weight without the
     palette gaining a colour. 1.5px, because at 1px on a near-white ground it
     read as a disabled control rather than a way in (D110). */
  background:var(--surface);color:#16243A;border:1.5px solid #16243A}
/* Filled on hover: the accent means *go* and belongs to Start Here, so this
   one darkens into itself rather than borrowing the blue. */
.lp-second:hover{background:#16243A;color:var(--accent-ink);border-color:#16243A}
.lp-second:focus-visible{outline:2px solid var(--accent);outline-offset:3px}

@media (max-width:560px){
  .lp-title{font-size:clamp(40px,11vw,55px);line-height:.98;max-width:100%}
  /* Side by side they would each be too narrow to read; stacked, each keeps
     its full label and the right edge has no meaning. */
  .lp-doors{flex-direction:column;align-items:stretch;gap:12px}
  .lp-doors .btn{width:100%;justify-content:center}
  .lp-second{margin-left:0}
}
@keyframes lp-grow{from{transform:scaleX(0)}}
@keyframes lp-rise{from{opacity:0;transform:translateY(14px)}}
@keyframes lp-sheen{0%{transform:translateX(-100%)}22%,100%{transform:translateX(100%)}}
/* A step brighter than it was (D113): the glow peaks deeper, the ring is
   wider and twice as strong, and the halo starts more opaque and travels
   further - same rhythm, easier to see. */
@keyframes lp-pulse{
  0%,100%{box-shadow:0 12px 30px -10px rgba(9,44,97,.55),0 0 0 0 rgba(114,151,197,0)}
  50%{box-shadow:0 20px 44px -8px rgba(9,44,97,.75),0 0 0 13px rgba(114,151,197,.28)}}
@keyframes lp-halo{0%{transform:scale(1);opacity:.5}72%,100%{transform:scale(1.17,1.42);opacity:0}}
.landing{max-width:660px;margin:0 auto;padding:clamp(48px,11vh,120px) 0 80px}
.landing .eyebrow{font-family:var(--f-num);font-size:12px;letter-spacing:.18em;
  text-transform:uppercase;color:var(--ink-3);margin:0 0 16px;font-weight:700}
.landing h1{font-family:var(--f-display);font-size:clamp(30px,4.6vw,46px);line-height:1.1;
  letter-spacing:-.02em;color:#16243A;margin:0 0 18px;font-weight:400;text-wrap:balance}
.landing .lede{font-size:17px;line-height:1.6;color:var(--ink-2);max-width:56ch;margin:0 0 32px}
.landing .btn{font-size:16px;padding:15px 34px}
.landing-need{margin:52px 0 0;padding:22px 0 0;border-top:1px solid var(--line-strong)}
.landing-need h2{font-family:var(--f-num);font-size:11px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--ink-3);margin:0 0 12px;font-weight:700}
.landing-need ul{margin:0;padding:0;list-style:none;display:grid;gap:8px}
.landing-need li{font-size:14.5px;color:var(--ink-2);padding-left:20px;position:relative}
.landing-need li::before{content:"";position:absolute;left:0;top:8px;width:7px;height:7px;
  border-radius:50%;background:var(--accent)}

/* ── mandate dialog ── */
#mandateDialog[hidden],#accountDialog[hidden]{display:none}
.scrim{position:fixed;inset:0;background:rgba(16,24,40,.42);z-index:90}
.dialog{position:fixed;z-index:91;top:50%;left:50%;transform:translate(-50%,-50%);
  width:min(460px,calc(100vw - 32px));max-height:calc(100vh - 32px);overflow-y:auto;
  background:var(--surface);border:1px solid var(--line-strong);border-radius:var(--radius);
  box-shadow:0 24px 60px -12px rgba(16,24,40,.4);padding:24px 26px 22px}
/* 20px below, the gap the dropped standfirst used to carry. */
.dialog h2{margin:0 0 20px;font-size:19px;color:#16243A;font-family:var(--f-display)}
/* Capitals through text-transform rather than in the markup, so the
   accessible name stays "Start a proposal" - some screen readers spell out an
   all-capitals string as an acronym. */
.dialog h2.dlg-shout{text-transform:uppercase;letter-spacing:.07em;font-size:17px;
  font-family:var(--f-num);font-weight:700}
.dialog .field{margin:0 0 16px}
.dialog .field label{font-size:13px;color:var(--ink-2);font-weight:600}
.dialog input[type=text]{background:var(--surface);border-color:var(--line-strong);
  color:var(--ink);font-size:15.5px;padding:10px 12px}
.dialog input[aria-invalid="true"]{border-color:#B42318}
.field-hint{display:block;margin-top:5px;font-size:12px;color:var(--ink-3);line-height:1.4}
.dlg-close{position:absolute;top:14px;right:16px;background:none;border:0;font-size:22px;
  line-height:1;color:var(--ink-3);cursor:pointer;padding:2px 6px;border-radius:4px}
.dlg-close:hover{color:var(--ink)}
.dlg-close:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.dlg-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:22px}
.dialog .md-err{margin:0;padding:9px 12px;border-radius:4px;background:#FDE8E8;
  border:1px solid #F1B8B2;color:#9B1C1C;font-size:13px;line-height:1.45;font-weight:600}

/* ── the custodian (D195) ──
   Its own card, over the rail, as a type that asks for one is chosen; and a
   line under the type in the rail saying which is chosen. */
#custodyDialog[hidden]{display:none}
#custodyDialog .scrim{z-index:97}
#custodyDialog .dialog{z-index:98}
.cust-eyebrow,.mkt-eyebrow{margin:0 0 6px;font-family:var(--f-num);font-size:10.5px;font-weight:700;
  letter-spacing:.16em;text-transform:uppercase;color:var(--accent)}
.dialog.cust h2,.dialog.mkt h2{margin:0 0 10px;font-size:19px;line-height:1.25}
.cust-lede{margin:0 0 14px;font-size:13.5px;color:var(--ink-2);line-height:1.55}
.cust-list{border:0;margin:0 0 6px;padding:0;display:grid;gap:6px}
.cust-list legend{font-size:13px;color:var(--ink-2);font-weight:600;padding:0;margin:0 0 6px}
.cust-opt{display:flex;align-items:center;gap:10px;padding:9px 12px;border:1px solid var(--line-strong);
  border-radius:var(--radius-sm);cursor:pointer;font-size:14.5px;color:var(--ink)}
.cust-opt:hover{border-color:var(--accent)}
.cust-opt:has(input:checked){border-color:var(--accent);background:var(--surface-2);font-weight:600}
.cust-opt input{margin:0;accent-color:var(--accent)}
/* the custodian's line in the Mandate tier (D195): its name, then Change */
dl.md-kv dd.cust-row{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.cust-row .cust-none{color:var(--rail-eyebrow,#9B1C1C);font-weight:600}
.cust-row .btn-inline{color:var(--rail-focus,var(--accent));font-weight:500}

/* ── the notice card's words and the rail's line (D196, D199) ──
   A card the PWA acknowledges, with the desk's own words, and a note in the
   rail while the allocation holds what it warns of. */
.mkt-w{margin:0 0 12px;padding:12px 14px;border-left:3px solid #B45309;background:#FFF8EB;
  border-radius:0 var(--radius-sm) var(--radius-sm) 0}
.mkt-held{margin:0 0 6px;font-family:var(--f-num);font-size:11.5px;font-weight:700;letter-spacing:.04em;
  color:#8A4B08}
.mkt-text p{margin:0 0 8px;font-size:14px;line-height:1.55;color:var(--ink)}
.mkt-text p:last-child{margin-bottom:0}
.mkt-note{display:flex;align-items:baseline;gap:6px 8px;flex-wrap:wrap;margin:12px 0 0;padding:8px 10px;
  border-left:3px solid #B45309;background:#FFF8EB;border-radius:0 var(--radius-sm) var(--radius-sm) 0;
  font-size:12.5px;color:#5C3A06}
.mkt-note b{font-weight:700}

/* ── the hedge fund notice (D198) ──
   Over everything, a builder included: it is the last card in the page. Its
   body is the admin's words, paragraphs and a numbered list, scrolling
   inside the card on a short screen; Confirm and Cancel stay in view. */
#noticeDialog[hidden]{display:none}
#noticeDialog .scrim{z-index:99}
#noticeDialog .dialog{z-index:100}
.dialog.hfn{width:min(620px,calc(100vw - 32px));max-height:calc(100vh - 48px);display:flex;flex-direction:column}
.dialog.hfn .hf-text{overflow:auto;min-height:0;margin:0 0 14px;padding:12px 14px;border-left:3px solid #B45309;
  background:#FFF8EB;border-radius:0 var(--radius-sm) var(--radius-sm) 0}
.hf-text ol{margin:0 0 8px;padding-left:22px}
.hf-text li{margin:0 0 6px;font-size:14px;line-height:1.55;color:var(--ink)}
.hf-text ol:last-child{margin-bottom:0}
.dialog.hfn .dlg-actions{flex:none}
/* the tick box above the buttons: a large target, the words clickable */
.hf-tick{display:flex;gap:10px;align-items:flex-start;margin:0 0 14px;cursor:pointer;font-size:14px;line-height:1.45;
  color:var(--ink);flex:none}
.hf-tick input{flex:none;width:20px;height:20px;margin:1px 0 0;accent-color:var(--accent);cursor:pointer}
.hf-acts{align-items:center;gap:10px;flex-wrap:wrap}
.hf-why{flex:1 1 140px;margin:0;font-size:12px;color:var(--ink-3)}
/* ── the conditions: the question a product asks (D264) ──
   A card of its own, over everything as a notice is: the words, the
   answers as a list to pick one from, Continue and Cancel. In the rail, a
   line for each product that asks: its answer and Change, or Answer. */
#questionDialog[hidden]{display:none}
#questionDialog .scrim{z-index:99}
#questionDialog .dialog{z-index:100}
.dialog.qst{width:min(520px,calc(100vw - 32px))}
.dialog.qst .qst-hint{display:block;margin:10px 0 0}
/* a condition's context, above its question (D265) */
.dialog.qst .qst-context{margin:0 0 10px;font-size:13.5px;line-height:1.55;color:var(--ink-2);background:var(--surface-2);border-left:3px solid var(--accent);border-radius:0 6px 6px 0;padding:7px 10px}
div.hf-note.is-done.qst-note{display:flex;align-items:baseline;gap:4px 8px;flex-wrap:wrap;font-size:12px;
  color:var(--rail-ink-2);line-height:1.45}
div.hf-note.is-done.qst-note b{color:var(--rail-ink);font-weight:600}
div.hf-note.is-done.qst-note .btn-inline{color:inherit;font-weight:600;text-decoration:underline;text-underline-offset:2px}
.hf-note{margin:0 0 12px}
p.hf-note.is-done{font-size:12px;color:var(--rail-ink-2);line-height:1.45}
.hf-note .btn-inline{color:#8A4B08;font-weight:600}

/* ── the account opening request (D76, D107) ── */
/* The landing card once seated three buttons on one line and needed 600px to
   hold them. With the third moved below the rule, both cards are the standard
   460px again (D107). */
.dlg-aside{margin:18px 0 0;padding-top:15px;border-top:1px solid var(--line);
  font-size:13.5px;line-height:1.5;color:var(--ink-3)}
/* A button that reads as prose: this is a sentence with one word you can
   press, not a fourth control competing with the pair above it. */
.btn-inline{background:none;border:0;padding:0;font:inherit;color:var(--accent);
  font-weight:600;cursor:pointer;text-decoration:underline;text-underline-offset:2px}
.btn-inline:hover:not(:disabled){text-decoration-thickness:2px}
.btn-inline:disabled{opacity:.45;cursor:not-allowed}
.btn-inline:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:2px}
.dlg-actions.split{justify-content:space-between;align-items:center;flex-wrap:wrap}
.dlg-grp{display:flex;gap:10px;align-items:center;min-width:0}
/* Two sizes (D111): the card opens at the mandate card's 460px holding only
   the UID, and grows - two columns of fields - once the UID names a proposal
   that can still take a request. The script animates between them. Grown it
   is 760px, room for what the request states beside what it asks (D202). */
.dialog.account{width:min(460px,calc(100vw - 32px))}
.dialog.account.open{width:min(760px,calc(100vw - 32px))}
.dlg-sub{margin:-14px 0 18px;font-size:13px;color:var(--ink-3);line-height:1.4}
/* the UID box's own error sits under it, as its hint would */
.dialog .field .md-err.dlg-uiderr{margin-top:6px}
.dlg-sect{display:flex;align-items:center;gap:10px;margin:6px 0 10px;font-family:var(--f-num);
  font-size:11.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3)}
.dlg-sect::after{content:"";flex:1;height:1px;background:var(--line)}
.dlg-sect .dlg-tag{color:#176A33;font-size:10.5px;letter-spacing:.08em}
.dlg-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px 14px;margin:0 0 16px}
.dlg-grid .field{margin:0}
.dlg-grid .field.wide{grid-column:1 / -1}
.dialog .req{color:#B42318;margin-left:3px;font-weight:700}
/* The UID box carries its own spinner, so looking up never changes the
   card's height. */
.ac-uidbox{position:relative}
.ac-uidbox input{width:100%}
.ac-spin{position:absolute;right:12px;top:50%;width:14px;height:14px;margin-top:-7px;
  border:2px solid var(--line-strong);border-top-color:var(--accent);border-radius:50%;
  animation:ac-spin .7s linear infinite}
@keyframes ac-spin{to{transform:rotate(360deg)}}
/* Already requested: answered in the small card, amber rather than red -
   nothing is wrong, the work is simply done. */
.dlg-held{margin:8px 0 0;padding:10px 12px;border-radius:4px;background:#FEF3C7;border:1px solid #F3D38B;
  color:#6B3A08;font-size:13px;line-height:1.5}
.dlg-held b{color:#4A2A06}
.dlg-held code{font-family:var(--f-num);font-size:13.5px;font-weight:600;background:var(--surface);
  color:#16243A;padding:1px 5px;border-radius:3px}
/* The resolved UID, locked into one line with its way back. */
.ac-lock{display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap;margin:0 0 16px;padding:9px 12px;
  border:1px solid #BEDFC8;background:#EAF5EE;border-radius:var(--radius-sm)}
.ac-tick{color:#176A33;font-weight:700}
.ac-uid{font-family:var(--f-num);font-size:15.5px;font-weight:600;color:#16243A;letter-spacing:.02em}
.ac-when{font-size:12.5px;color:var(--ink-2);flex:1 1 170px;min-width:0}
/* The delivered proposal again, from the bar it is named in (D255). */
.ac-lock .ac-dl{margin-left:auto;padding:5px 12px;font-size:13px;white-space:nowrap}
/* A field the proposal fills in and fixes (D255): its value as text. */
.ac-fixlab{display:block;font-size:13px;font-weight:600;color:var(--ink);margin:0 0 6px}
.ac-fixval{margin:0;padding:8px 10px;border:1px dashed var(--line);border-radius:var(--radius-sm);
  background:var(--surface-2);font-family:var(--f-num);font-size:14.5px;color:var(--ink-2)}
/* The proposal's terms as text: information to check, not controls turned off. */
.ac-digest{display:grid;grid-template-columns:1fr 1fr;gap:10px 18px;margin:0 0 12px;padding:13px 14px;
  border:1px solid var(--line);border-radius:var(--radius-sm);background:var(--bg)}
.ac-digest div{min-width:0}
.ac-digest dt{font-family:var(--f-num);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;
  color:var(--ink-3);margin:0 0 2px}
.ac-digest dd{margin:0;font-family:var(--f-num);font-size:14.5px;color:var(--ink);overflow-wrap:anywhere}
.ac-digest .wide{grid-column:1 / -1}
/* What the proposal implements (D202): worked out, not asked - greyed and set
   apart from the terms above, with nothing in it to press. */
.ac-digest.ac-fixed{background:var(--surface-2);border-style:dashed;margin-bottom:18px}
.ac-digest.ac-fixed dd{color:var(--ink-2)}
.dlg-sect .dlg-tag.ac-fixed-tag{color:var(--ink-3)}
/* A field's note, behind an i beside its label (D202): up on hover or focus,
   and held up once pressed, for a tap. */
.ac-lab{display:flex;align-items:center;gap:7px;position:relative;min-width:0}
.ac-info{flex:none;width:18px;height:18px;padding:0;border-radius:50%;border:1px solid var(--accent);
  background:var(--surface);color:var(--accent);font:700 11px/1 var(--f-num);cursor:help;
  display:inline-grid;place-items:center}
.ac-info:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.ac-note{display:none;position:absolute;left:0;right:0;top:calc(100% + 8px);z-index:6;
  margin:0;padding:10px 12px;border-radius:var(--radius-sm);background:#16243A;color:#fff;
  font-size:12.5px;font-weight:400;line-height:1.5;letter-spacing:0;box-shadow:0 10px 24px -10px rgba(16,24,40,.5)}
.ac-info:hover + .ac-note,.ac-info:focus-visible + .ac-note,.ac-lab.is-open .ac-note{display:block}
.ac-lab.is-shut .ac-note{display:none}
/* Investment restrictions (D203): what is picked as chips beneath the list,
   each with its way out; the list scrolls inside the card once it is long. */
.ac-restr{margin:0 0 16px}
.ac-chips{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:8px 0 0;min-height:26px}
.ac-chosen{font-size:12.5px;color:var(--ink-3);margin-right:2px}
.ac-chip{display:inline-flex;align-items:center;gap:4px;padding:3px 4px 3px 10px;border-radius:999px;
  border:1px solid #C5D6F2;background:#E6EEFA;color:#1F4E9A;font-size:12.5px;font-weight:600}
.ac-chipx{border:0;background:none;color:inherit;font:inherit;font-size:14px;line-height:1;padding:0 5px;
  border-radius:50%;cursor:pointer}
.ac-chipx:hover:not(:disabled){background:#C5D6F2}
.ac-chipx:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.ac-rsearch{width:100%;margin:0 0 8px;font:inherit;font-size:14px;padding:8px 11px;border:1px solid var(--line-strong);
  border-radius:var(--radius-sm);background:var(--surface);color:var(--ink)}
.ac-rlist{max-height:236px;overflow:auto;border:1px solid var(--line);border-radius:var(--radius-sm)}
.ac-ropt{display:flex;align-items:flex-start;gap:10px;padding:8px 12px;border-bottom:1px solid var(--line);
  cursor:pointer;font-size:13.5px;color:var(--ink)}
.ac-ropt:last-child{border-bottom:0}
.ac-ropt:hover{background:var(--surface-2)}
.ac-ropt input{margin:2px 0 0;flex:none;width:15px;height:15px;accent-color:var(--accent)}
.ac-ropt b{font-weight:600}
.ac-ropt small{display:block;color:var(--ink-3);font-size:12px;margin-top:1px}
.ac-rnone{font-size:13px;color:var(--ink-3);margin:0 0 16px;padding:0 2px}
/* the list folded away until asked for (D262): the heading is the switch,
   and folded, one line says what is applied */
.ac-rtoggle{display:inline-flex;align-items:center;gap:7px;margin:0;padding:2px 4px 2px 0;border:0;border-radius:4px;
  background:none;font:inherit;letter-spacing:inherit;text-transform:inherit;color:var(--accent);cursor:pointer}
.ac-rtoggle:hover:not(:disabled){text-decoration:underline;text-underline-offset:3px}
.ac-rtoggle:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.ac-rtoggle:disabled{cursor:default;opacity:.6}
.ac-rcaret{flex:none;width:0;height:0;border-style:solid;border-width:4.5px 0 4.5px 6px;
  border-color:transparent transparent transparent currentColor;transition:transform .15s ease}
.ac-rtoggle[aria-expanded="true"] .ac-rcaret{transform:rotate(90deg)}
.ac-rsum{font-size:13px;color:var(--ink-3);margin:0 0 16px;padding:0 2px}
.ac-rsum b{color:var(--ink);font-weight:600}
@media (prefers-reduced-motion:reduce){.ac-rcaret{transition:none}}
.ac-rlist .ac-rnone{margin:0;padding:10px 12px}
/* SMA Details (D206): the mandate, then each SMA; a row that stops the
   request in red, saying why */
.ac-sma-wrap{overflow-x:auto;margin:0 0 16px}
.ac-sma{width:100%;min-width:600px;border-collapse:collapse;font-size:13px}
.ac-sma th{font-family:var(--f-num);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);
  text-align:left;font-weight:600;padding:0 8px 6px;border-bottom:1px solid var(--line-strong);white-space:nowrap}
.ac-sma td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top;color:var(--ink)}
.ac-sma .n{text-align:right;white-space:nowrap}
.ac-sma small{display:block;color:var(--ink-3);font-size:11.5px;margin-top:1px}
.ac-sma code{font-family:var(--f-num);font-size:11.5px;color:var(--ink-2)}
.ac-sma-nm{font-weight:600}
.ac-sma-nm.unnamed{color:var(--ink-3);font-style:italic}
.ac-sma tr.mand td{background:var(--surface-2)}
.ac-sma tr.blocked td{background:#FBEDED}
.ac-sma-gap{display:block;color:#9B1C1C;font-size:12px;font-weight:600;margin-top:3px;white-space:normal}
.ac-sma-none{color:var(--ink-3)}
.ac-bp{display:inline-flex;align-items:center;gap:4px}
.ac-bp input{width:72px;font:inherit;font-family:var(--f-num);font-size:13.5px;text-align:right;padding:5px 7px;
  border:1px solid var(--line-strong);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink)}
.ac-bp input[aria-invalid="true"]{border-color:#B42318;box-shadow:0 0 0 1px #B42318}
.ac-bp span{font-size:12px;color:var(--ink-3)}
.dlg-status.off{color:#9B1C1C}
/* the grown card's footer sits under a rule, apart from the last field */
.dlg-actions.ac-foot{padding-top:16px;border-top:1px solid var(--line)}
.dialog select,.dialog input[type=date],.dialog textarea{font:inherit;font-family:var(--f-num);font-size:15.5px;
  color:var(--ink);background:var(--surface);border:1px solid var(--line-strong);border-radius:var(--radius-sm);
  padding:10px 12px;width:100%}
.dialog select{padding-right:30px}
.dialog textarea{min-height:64px;resize:vertical;font-family:var(--f-body);font-size:14px;line-height:1.4}
.dialog select[aria-invalid="true"],.dialog input[type=date][aria-invalid="true"]{border-color:#B42318}
.dlg-status{font-size:12.5px;color:var(--ink-3);line-height:1.4;min-width:0;flex:1 1 200px}
.dlg-status.ok{color:#176A33}
.field-hint.ok{color:#176A33;font-weight:600}
.field-hint.busy{color:var(--ink-2)}
.dlg-tick{width:44px;height:44px;border-radius:50%;background:#EAF5EE;color:#176A33;display:grid;
  place-items:center;font-size:22px;margin:0 0 14px}
.dlg-receipt{font-size:14px;color:var(--ink-2);line-height:1.6;margin:0}
.dlg-receipt code{font-family:var(--f-num);font-size:15px;color:var(--ink);background:var(--surface-2);
  padding:2px 7px;border-radius:3px}
.btn-link{background:none;border-color:transparent;color:var(--accent);padding:11px 4px}
.btn-link:hover:not(:disabled){text-decoration:underline}
@media (max-width:600px){.dlg-grid,.ac-digest{grid-template-columns:1fr}}

/* ── combobox ── */
.combo{position:relative}
.combo-count{position:absolute;right:12px;top:36px;font-family:var(--f-num);font-size:11.5px;
  color:var(--ink-3);pointer-events:none}
.combo-list{position:absolute;left:0;right:0;top:100%;margin:4px 0 0;padding:4px;list-style:none;
  background:var(--surface);border:1px solid var(--line-strong);border-radius:var(--radius-sm);
  box-shadow:0 12px 28px -10px rgba(16,24,40,.28);max-height:196px;overflow-y:auto;z-index:2}
.combo-list[hidden]{display:none}
.combo-opt{padding:8px 10px;border-radius:4px;font-size:14px;color:var(--ink);cursor:pointer}
.combo-opt:hover,.combo-opt.on{background:var(--accent-soft,#E3EBFA);color:#1E4FA3}
.combo-opt.none{color:var(--ink-3);cursor:default;font-size:13px}
.combo-opt.none:hover{background:none;color:var(--ink-3)}

.md-form{display:grid;gap:10px}
.md-actions{display:grid;gap:8px;margin-top:2px}
.md-actions .btn{width:100%}
.md-err{margin:0;padding:7px 9px;border-radius:4px;background:#FDE8E8;border:1px solid #F1B8B2;
  color:#9B1C1C;font-size:13px;line-height:1.4;font-weight:600}
.chk{display:flex;align-items:flex-start;gap:9px;padding:1px 0}
/* The exclusions stand off the selects above them: the selects are the choice
   and the tick boxes narrow what it produced, so they read as a second group
   rather than as a fourth field. On top of the .basis grid gap. */
.basis>.chk{margin-top:8px}
.chk input{appearance:none;-webkit-appearance:none;width:16px;height:16px;border-radius:3px;
  border:1px solid var(--rail-input-border);background:var(--rail-input-bg);flex-shrink:0;
  margin:1px 0 0;cursor:pointer;position:relative}
.chk input:checked{background:var(--rail-accent);border-color:var(--rail-accent)}
.chk input:checked::after{content:"";position:absolute;left:4.5px;top:1px;width:4px;height:9px;
  border:solid #fff;border-width:0 2px 2px 0;transform:rotate(45deg)}
.chk input:focus-visible{outline:2px solid var(--rail-focus);outline-offset:2px}
.chk input:disabled{cursor:not-allowed;opacity:.5}
.chk label{font-size:14px;color:var(--rail-ink-2);cursor:pointer;line-height:1.35}
.chk input:disabled + label{opacity:.55;cursor:not-allowed}
/* Flush with the tick box's own left edge, not indented under its label:
   every line in the rail starts on the same rule, and a note that steps
   in reads as a second column. The popover keeps its indent (below). */
.chk-note{font-size:12.5px;color:var(--rail-ink-3);margin:1px 0 4px;line-height:1.4}
.rail input[aria-invalid="true"]{border-color:#E0796D}
"""

import os

def _asset(name):
    """Read a JS payload from generator/js/. The JS moved out of Python
    strings when the page went data-driven - editing JavaScript as JavaScript
    beats editing it inside a string literal. build_styles.py concatenates the
    payloads in the load-bearing order (core -> picker -> implementation)."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, 'js', name), encoding='utf-8') as fh:
        return fh.read()

CORE_JS = _asset('core.js')

# Option helpers now live inside core.js (they read the server schema);
# OPT_JS remains for build_styles' concatenation order.
OPT_JS = ""


PICKERS = {}

# ── the table picker: a "+" column in the allocation table opens a popover ───
PICKERS["table"] = dict(
name="Table",
blurb="A plus column in the allocation table opens a popover, and adding happens there \u2014 the column lands immediately. The rail carries no picker at all.",
html=r"""      <p class="pk-note">Add a comparison from the <strong>+</strong> column at the right of
        the allocation table.</p>""",
css=r"""
.addcol{width:46px;min-width:46px}
.plus{width:28px;height:28px;border-radius:4px;border:1px dashed var(--line-strong);
  background:var(--surface);color:var(--accent);font:inherit;font-size:19.5px;line-height:1;
  cursor:pointer;font-weight:700}
.plus:hover{border-style:solid;border-color:var(--accent);background:#EEF3FB}
.plus:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.pop{position:fixed;z-index:80;width:280px;background:var(--surface);
  border:1px solid var(--line-strong);border-radius:var(--radius);
  box-shadow:0 14px 38px -8px rgba(16,24,40,.32);padding:15px 16px 16px;display:none}
.pop.on{display:block}
.pop h4{margin:0 0 3px;font-family:var(--f-num);font-size:11px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--ink-2);font-weight:700}
.pop .slots{margin:0 0 12px;font-size:13px;color:var(--ink-3)}
.pop .field{margin:0 0 11px}
.pop .field label{color:var(--ink-2)}
.pop-actions{display:grid;gap:8px}
.pop-actions .btn{width:100%;padding:9px 12px}
.pop-close{position:absolute;top:9px;right:10px;background:none;border:0;color:var(--ink-3);
  font-size:19.5px;line-height:1;cursor:pointer;padding:0}
.pop-close:hover{color:var(--ink)}
.pop-close:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.pop-done{margin:0;font-size:13px;color:#176A33;display:none}
.pop.added .pop-done{display:block}
.pop-full{margin:0 0 11px;font-size:14px;color:var(--ink-2);line-height:1.45}
""",
js=_asset('picker.js'),
actions="")
