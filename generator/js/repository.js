/* ---- the sleeve repository console (D57) and the product catalogue (D58) --
   Where an admin builds and maintains the sleeve library, and reads the
   catalogue it is built from: one overlay on the same footing as the fee card
   viewer - the page behind it goes inert, Escape closes it, focus returns to
   whatever opened it - with two views behind a switch in its header.

   SLEEVES: the library two ways behind a switch (D156) - Cards (the
   implementation type, the categories as tiles, one category's sleeves as
   cards, one sleeve's page) and Table (every sleeve, filtered and sorted,
   opening in a drawer). A sleeve reads first and edits on request. Products
   are picked from the delivered catalogue (D56), never typed.

   CATALOGUE: the whole delivered table, view only - searched, filtered by
   vocabularies derived from the data, sorted by any column, with a drawer for
   one product that says where it is used and links to the sleeve that uses
   it. Nothing on this view writes.

   Everything both views show comes from one fetch of /scenario/repository;
   every save goes through the repository's own validation and the messages
   shown by a field are the server's. The client judges a draft as it is
   edited too - the total, an empty row - so Save is disabled before the
   server would refuse, but the server is the authority.

   Rendering: the whole dialog is one innerHTML, re-rendered on structural
   changes (a sleeve chosen, a row added, a view switched). Typing does not
   re-render - the draft or the query is updated in place and only the total,
   the Save state, the picker's results or the catalogue's rows are redrawn -
   so the caret never moves. */
(function () {
'use strict';

var repo = {
  open: false, view: 'sleeves', busy: false, saving: false, error: null, data: null,
  variant: null, category: null, sleeveId: null,
  draft: null, dirty: false, fieldError: null,
  draftStart: '',              /* what the draft said when it was loaded: dirty means changed (D156) */
  stale: null,                 /* someone else saved the open sleeve since it was loaded (409, D156) */
  savedAt: null,               /* when the open draft was last written, for the footer (F2) */
  kept: null,                  /* an unsaved draft that outlived a reload (F1) */
  query: '',                   /* searching the sleeve list, across every book (C1) */
  edMenu: false,               /* the editor's own action menu is open */
  picker: null,                /* { row, query, index } while a row's picker is open */
  confirmDelete: false,
  leaving: null,               /* { to, variant, category, fresh } | { close } while unsaved changes block a move */
  menu: null,                  /* { id, x, y } while a sleeve's context menu is open */
  trigger: null,
  bootChecked: false,
  /* the record (D65): the open sleeve's revisions, fetched on demand because
     most visits never ask for them */
  history: null,               /* { sleeveId, entries } */
  historyOpen: false,
  historyBusy: false,
  openRevision: null,          /* the revision whose composition is expanded */
  /* the applicability of the draft's rules (D89): how many strategic
     portfolios they name and which sibling edition they collide with,
     asked of the server as the desk ticks, a beat behind the last tick */
  preview: null,               /* { busy } | { applies, universe, overlaps } | { error } */
  previewStamp: 0,
  /* a new name for every edition of the open sleeve at once (D313) */
  renameAll: null              /* { to, saving, error } while the box is open */
};

/* The Uncalled Capital Allocation view (D148, named by D149): how a private-
   markets commitment is held until capital is called. Its own state,
   kept across a switch to another view, so a half-typed split survives a
   look at the catalogue. The draft is the rows as typed - a weight is the
   text in its box, so '33.3333' stays exactly what the desk wrote. */
var fund = {
  loaded: false, busy: false, saving: false, error: null,
  data: null,                  /* describe(): house, overrides, eligible, variants */
  scope: '*',                  /* '*' for the default split, or a type */
  draft: null,                 /* [{ category, weight }] while the desk is editing */
  note: '',
  history: null,               /* { scope, entries } */
  historyBusy: false
};

/* the fields an edition's rules may constrain (D89), in the order the
   builder shows them, and the words it shows them under: the allocation's
   Exclude Real Assets switch among them (D312) */
var RULE_FIELDS = ['currency', 'riskLevel', 'allocationType', 'excludeRealAssets', 'entity'];
var RULE_LABELS = { currency: 'Currency', riskLevel: 'Risk level', allocationType: 'Allocation',
                    excludeRealAssets: 'Exclude Real Assets', entity: 'Custodian' };

/* The catalogue view's own state (D63). It survives a switch to the other
   view, and every part of it encodes into the URL, so a view is a link. */
var cat = {
  query: '', filters: {},            /* facet field -> [values] */
  where: {},                         /* a column's own text or range, by column (D301) */
  filtFind: '',                      /* the words narrowing a column's list of values */
  bulk: null,                        /* withdrawing the ticked products: { saving, error } (D234) */
  sort: { key: 'productCost', dir: 'asc' }, /* null = the delivery's own order */
  /* column keys taken away by the picker: the fields a fund's class and
     listing added (D218) start away */
  hidden: ['provider', 'className', 'shareClass', 'domicile', 'ucits', 'ukReporting', 'exchange', 'exchangeCountry',
           'ric', 'cusip', 'sedol', 'code'],
  density: 'dense',                  /* 'dense' | 'comfortable' */
  group: true,                       /* banded by sleeve category (D100); the default since D114 */
  listings: false,                   /* flat, a row per listing rather than per product (D300) */
  folded: [],                        /* the categories whose bands are shut */
  pins: [],                          /* productIds in the tray */
  cursor: null,                      /* the row the keyboard is on */
  cursorBand: null,                  /* and, banded, which band's copy of it */
  cursorListing: null,               /* and, listed by listing, which listing's row of it (D300) */
  limit: 0, limitFor: '',            /* how many rows are drawn, and of which rows in which order (D300) */
  reveal: false,                     /* the next draw reaches the cursor's row, however far down */
  detail: null,                      /* the product open in the side panel */
  compare: false,                    /* the pinned products, lined up */
  openChip: null,                    /* 'cols' while the column picker is open */
  withdrawn: false,                  /* the withdrawn products shown instead (D165) */
  importSaid: '',                    /* what the last import did */
  orphansOpen: false,                /* the missing products listed, not just counted */
  open: []                           /* the products whose listings are opened under them */
};

/* The archive (D66, option A): the sleeves taken out of the library, as a
   searchable table. Its own state, URL-encoded like the catalogue's. */
var arc = {
  query: '', filters: {},                   /* variant | category | archivedBy -> value */
  sort: { key: 'archivedAt', dir: 'desc' },
  selected: [],                             /* sleeve ids ticked for a batch restore */
  detail: null                              /* the archived sleeve open below the table */
};
var ARC_COLUMNS = [
  { key: 'name', label: 'Sleeve' },
  { key: 'category', label: 'Category' },
  { key: 'variant', label: 'Implementation type' },
  { key: 'held', label: 'Held', num: true },
  { key: 'createdAt', label: 'Created' },
  { key: 'archivedAt', label: 'Archived' },
  { key: 'revisions', label: 'Versions', num: true }
];

/* The activity feed (D66, option C): the record as a story. The page holds
   only what the server handed back; every filter change is a fresh read. */
var act = {
  query: '', actions: [], actor: '', variant: '', range: '30d',
  area: '',                         /* '' for every area, or one (D167) */
  entries: [], next: null, total: 0, facets: null, earliest: '',
  busy: false, loaded: false, error: null,
  seed: null                        /* what the last Write seed files wrote (D295) */
};
var ACT_ACTIONS = ['created', 'updated', 'reverted', 'deleted', 'withdrawn', 'restored', 'imported', 'disabled', 'enabled',
                   'shared', 'unshared', 'split'];

/* The proposal register (D69): every delivered proposal, for ever. The page
   holds what the server handed back; a filter change is a fresh read. The
   open record is fetched on its own, and the workbook only on click. */
var reg = {
  query: '', exportedBy: '', primaryPwa: '', currency: '', variant: '', range: '90d',
  view: 'recent',              /* the saved view in force (D116) */
  openFilters: false,          /* the five selects, behind Filter */
  entries: [], next: null, total: 0, facets: null, summary: null, views: null, viewsBusy: false,
  busy: false, loaded: false, error: null,
  detail: null,                /* the proposal open in the right-hand pane */
  record: null,                /* that proposal, fetched */
  recordBusy: false,
  picture: 'implemented'       /* 'allocation' | 'implemented' */
};
/* The saved views, in the order they are shown. Each answers a question people
   arrive with, and carries its own count - 3 with sleeves moved is worth
   reading before it is pressed. Pressing one replaces the filters rather than
   adding to them, which is what keeps the counts honest (D116). */
var REG_VIEWS = [
  ['recent', 'Last 90 days'], ['week', 'This week'], ['mine', 'Mine'],
  ['moved', 'Sleeves moved'], ['noAccount', 'No account yet'], ['custom', 'Custom sleeves'],
  ['portfolios', 'Custom portfolios'], ['all', 'All time']
];
function regApplyView(key) {
  reg.view = key;
  reg.exportedBy = ''; reg.primaryPwa = ''; reg.currency = ''; reg.variant = '';
  reg.range = (key === 'week') ? '7d' : (key === 'recent') ? '90d' : 'all';
  if (key === 'mine') reg.exportedBy = App.opt('capabilities.user', '');
}
var REG_RANGES = [['7d', 'Last 7 days'], ['30d', 'Last 30 days'], ['90d', 'Last 90 days'],
                  ['365d', 'Last year'], ['all', 'All time']];
var regTimer = null;
var ACT_RANGES = [['7d', 'Last 7 days'], ['30d', 'Last 30 days'], ['90d', 'Last 90 days'], ['all', 'All time']];
var actTimer = null;

/* The facet rail, in order. A facet is a field of the product, or one of the
   two joins the repository already gives: which books offer it, and - for a
   product with no category of its own (D178) - which categories' sleeves
   hold it. Both joins are many-valued. */
var CAT_FACETS = [
  { key: 'category', label: 'Category' },
  { key: 'vehicle', label: 'Vehicle', order: ['ETF', 'Mutual Fund', 'Index Fund', 'LP', 'Ltd', 'SMA'] },
  /* any of a product's classes or listings (D207, D218), each with the
     products that do not say one */
  { key: 'income', label: 'Income', order: ['Distributing', 'Accumulating', 'Not stated'] },
  { key: 'shareClass', label: 'Share class', order: ['Not stated'], last: true },
  { key: 'provider', label: 'Provider', order: ['Not stated'], last: true },
  { key: 'domicile', label: 'Domicile', order: ['Not stated'], last: true },
  { key: 'ucits', label: 'UCITS compliant', order: ['Yes', 'No', 'Not stated'] },
  { key: 'ukReporting', label: 'UK reporting', order: ['Yes', 'No', 'Not stated'] },
  { key: 'liquidity', label: 'Liquidity', order: ['Daily', 'Weekly', 'Monthly', 'Quarterly', 'Drawdown'] },
  { key: 'classes', label: 'Share classes', order: ['One class', 'Several classes'] },
  { key: 'style', label: 'Style' },
  { key: 'exposureCurrency', label: 'Exposure' },
  { key: 'issueCurrency', label: 'Issue currency' },
  /* the proportion hedged (D224), the most hedged first */
  { key: 'hedging', label: 'Hedging', byLevel: true },
  { key: 'book', label: 'Implementation type' },
  /* whether it names a benchmark (D204): the products still to be given one */
  { key: 'benchmarked', label: 'Benchmark', order: ['Has a benchmark', 'No benchmark'] },
  /* when its values last changed (D165), in bands that do not overlap */
  { key: 'edited', label: 'Last edited', order: ['Last 7 days', '8 to 30 days ago', '31 to 90 days ago', 'Over 90 days ago'] }
];
/* Every column, in order. The product column cannot be taken away; the
   rest can, and the picker remembers. num: right-aligned condensed figures.
   derived: net yield, set apart in its head because it is computed here.
   Product fees only (D114): a management fee depends on a proposal's
   schedule, tier and level, and the catalogue describes products, not a
   proposal - so no management, all-in or fee-group figure appears here. */
var CAT_COLUMNS = [
  /* a product is named by its strategy (D220) */
  { key: 'name', label: 'Strategy', fixed: true },
  /* the held class's ISIN, or a dash (D236) */
  { key: 'ident', label: 'ISIN' },
  /* the class's name, or an SMA mandate's (D225) */
  { key: 'className', label: 'Name' },
  { key: 'provider', label: 'Provider' },
  { key: 'assetClass', label: 'Class' },
  { key: 'vehicle', label: 'Veh' },
  /* the class's and the listing's in view (D207, D218) */
  { key: 'income', label: 'Income' },
  { key: 'shareClass', label: 'Share class' },
  { key: 'style', label: 'Style' },
  { key: 'source', label: 'Src' },
  { key: 'exposureCurrency', label: 'Ccy' },
  { key: 'issueCurrency', label: 'Issue' },
  { key: 'hedging', label: 'Hedging' },
  { key: 'domicile', label: 'Dom.' },
  { key: 'ucits', label: 'UCITS' },
  { key: 'ukReporting', label: 'UK rep.' },
  { key: 'exchange', label: 'Exchange' },
  /* the exchange's country and the listing's RIC, and its mandate code -
     a fund's listing may have one too (D225) */
  { key: 'exchangeCountry', label: 'Exch. ctry' },
  { key: 'ric', label: 'RIC' },
  { key: 'cusip', label: 'CUSIP' },
  { key: 'sedol', label: 'SEDOL' },
  { key: 'code', label: 'Mandate code' },
  { key: 'benchmark', label: 'Benchmark' },
  { key: 'liquidity', label: 'Liq' },
  /* the total expense ratio (D225) */
  { key: 'productCost', label: 'TER', num: true },
  { key: 'distributionYield', label: 'Yield', num: true },
  { key: 'net', label: 'Net', num: true, derived: true },
  { key: 'minimumInvestment', label: 'Min', num: true },
  { key: 'used', label: 'Used', num: true },
  { key: 'lastEditedAt', label: 'Edited' }
];
var CAT_NUMERIC = { productCost: 1, distributionYield: 1, net: 1, minimumInvestment: 1, used: 1 };
/* the columns a catalogue opened without a link of its own leaves away */
var CAT_HIDDEN = cat.hidden.slice();
var UNPLACED = 'Not yet placed';

function canAdmin() { return !!App.opt('capabilities.canAdmin', false); }

/* ---- data helpers ------------------------------------------------------- */
/* the type to open a sleeve under: the one in view, when it is offered
   there (svTypes and svUnder are with the view's pure helpers, D179) */
function svHome(s) { return svUnder(s, repo.variant) ? repo.variant : (svTypes(s)[0] || repo.variant); }
function sleevesIn(variant, category) {
  return (repo.data && repo.data.sleeves || []).filter(function (s) {
    return svUnder(s, variant) && s.category === category;
  });
}
function archivedSleeves() { return (repo.data && repo.data.archived) || []; }
function archivedById(id) {
  return archivedSleeves().filter(function (s) { return s.id === id; })[0] || null;
}
function anySleeveById(id) { return sleeveById(id) || archivedById(id); }
function sleeveById(id) {
  return (repo.data && repo.data.sleeves || []).filter(function (s) { return s.id === id; })[0] || null;
}
function isFixed(category) {
  return !!repo.data && repo.data.fixedCategories.indexOf(category) !== -1;
}
var productIndex = null;
function productById(id) {
  if (!productIndex) {
    productIndex = {};
    (repo.data.products || []).forEach(function (p) { productIndex[p.productId] = p; });
  }
  return productIndex[id] || null;
}
/* the first class's ISIN, else its SEDOL or CUSIP, as a proposal holds it
   (D218, D220) */
function productMeta(p) {
  return [p.isin || p.sedol || p.cusip, p.assetClass, p.vehicle, p.source].filter(Boolean).join(' · ');
}
function money2(n) { return (Math.round(n * 100) / 100).toFixed(2); }
function shortDate(iso) {
  if (!iso) return '';
  var d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}
/* A version's created stamp (D152): the date and the time, since two
   versions of one sleeve are often saved the same day. */
function shortDateTime(iso) {
  if (!iso) return '';
  var d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return shortDate(iso) + ', ' + d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
}
function esc(s) { return App.esc(s == null ? '' : String(s)); }

/* catalogue-helpers-begin
   Pure functions over the fetched data, DOM-free so the suite can run them
   through node against fixture data the way it runs the rounding and tilt
   mirrors. A "row" here is a product enriched with its joins and its
   figures, read at the listing it shows - the first, the one a proposal
   holds, or another a search matched (D207, D214): { p, v, listing,
   matched, count, varies, used, categories, books, net, tooBig } - *v* the
   product's values at that listing, the ones its cells show. */
/* the band of a product with no category of its own and no sleeve (D178) */
var NO_CATEGORY = 'No category';
/* what a listing carries (D207, D218): its share class's values, then its own */
var CAT_CLASS_FIELDS = ['className', 'isin', 'shareClass', 'income', 'hedging', 'isg', 'classCurrency', 'exposureCurrency', 'domicile',
                        'ucits', 'replication', 'ukReporting', 'productCost', 'distributionYield',
                        'minimumInvestment', 'benchmark'];
var CAT_LISTING_FIELDS = CAT_CLASS_FIELDS.concat(['exchange', 'exchangeCountry', 'ric', 'cusip', 'sedol', 'issueCurrency',
                                                  'code', 'assetClass', 'feeGroup']);
/* the words a facet gives a class or a listing that says none - and a
   column's own list of values (D301) */
var CAT_NOT_STATED = { hedging: 1, income: 1, shareClass: 1, domicile: 1, ucits: 1, ukReporting: 1,
                       assetClass: 1, source: 1, exchange: 1, exchangeCountry: 1, benchmark: 1 };
function catJoin(sleeves) {
  /* productId -> { used, categories, books } from the sleeves that hold it */
  var map = {};
  (sleeves || []).forEach(function (s) {
    (s.products || []).forEach(function (r) {
      var j = map[r.productId] = map[r.productId] || { used: 0, categories: [], books: [] };
      j.used += 1;
      if (j.categories.indexOf(s.category) === -1) j.categories.push(s.category);
      (s.variants || [s.variant]).forEach(function (v) { if (j.books.indexOf(v) === -1) j.books.push(v); });
    });
  });
  return map;
}
/* a product's listings (D207), or the one its top level carries, in their
   order: the first is the one a proposal holds (D214) */
function catListings(p) { return p.listings && p.listings.length ? p.listings : [p]; }
/* a listing's hedging as it reads (D224): the proportion hedged, 100%,
   50% \u00b7 ISG - or '' for not said */
function catHedging(l) {
  var h = l && l.hedging, bits = [];
  if (typeof h === 'number' && isFinite(h)) bits.push(String(Math.round(h * 1e6) / 1e6) + '%');
  if (l && l.isg === 'Yes') bits.push('ISG');
  return bits.join(' \u00b7 ');
}
function catIsSma(p) { return ['sma', 'separate account'].indexOf(String(p.vehicle || '').toLowerCase()) !== -1; }
/* the ISIN column's value: the class's ISIN, or a dash - never a SEDOL,
   CUSIP, RIC or mandate code standing in (D236); those have their own
   columns */
function catIdent(l) {
  return l.isin || '—';
}
/* a product's listings by share class (D218), in the order the classes
   first come: [{ first, listings }]. A class is an ISIN, or for one with
   none, every value it has, as the server says; an SMA's codes are a
   class each. */
function catClasses(p) {
  var out = [], index = {}, sma = catIsSma(p);
  catListings(p).forEach(function (l, i) {
    var key = sma ? 'row' + i : l.isin ? 'isin:' + String(l.isin).toUpperCase()
      : CAT_CLASS_FIELDS.map(function (f) { return catText(l[f]).toLowerCase(); }).join('|');
    if (!index[key]) { index[key] = { first: l, listings: [] }; out.push(index[key]); }
    index[key].listings.push(l);
  });
  return out;
}
/* the product's values at *listing*: what it is, with the listing's own */
function catAt(p, listing) {
  var v = {};
  for (var k in p) if (Object.prototype.hasOwnProperty.call(p, k)) v[k] = p[k];
  CAT_LISTING_FIELDS.forEach(function (f) { if (listing[f] !== undefined) v[f] = listing[f]; });
  v.ident = catIdent(listing);
  return v;
}
/* a listing's value as a cell compares it */
function catText(v) { return v === null || v === undefined || v === '' ? '—' : String(v); }
/* *row* read at *listing*: its values, net yield, the values its other
   listings differ in, and whether the listing the open proposal holds
   (catHeld, D239) is above the open mandate */
function catRowAt(row, listing, mandateSize) {
  var p = row.p, all = catListings(p), held = catHeld(p);
  var v = catAt(p, listing);
  row.listing = listing; row.v = v;
  var y = v.distributionYield, cost = v.productCost;
  /* the yield less the listing's own cost - never a management fee (D114) */
  row.net = (typeof y === 'number' && typeof cost === 'number') ? y - cost : null;
  row.tooBig = typeof mandateSize === 'number' && mandateSize > 0
    && typeof held.minimumInvestment === 'number' && held.minimumInvestment > mandateSize;
  row.varies = {};
  if (all.length > 1) {
    CAT_LISTING_FIELDS.concat(['ident']).forEach(function (f) {
      var seen = [];
      all.forEach(function (l) {
        var t = f === 'ident' ? catIdent(l) : f === 'hedging' ? catText(catHedging(l)) : catText(l[f]);
        if (seen.indexOf(t) === -1) seen.push(t);
      });
      if (seen.length > 1) row.varies[f] = seen;
    });
  }
  return row;
}
/* the listing the open proposal holds of *p*, on a line of its own
   category (D239); its first where the page has no proposal's rules */
function catHeld(p) {
  var all = catListings(p);
  if (typeof App === 'undefined' || !App.heldListingOf || !App.basis) return all[0];
  var basis = App.basis() || {};
  return App.heldListingOf(p, basis.currency, basis.hedging, p.category) || all[0];
}
/* each product's line, at the listing the open proposal holds (D239) */
function catEnrich(products, sleeves, mandateSize) {
  var join = catJoin(sleeves);
  return (products || []).map(function (p) {
    var j = join[p.productId] || { used: 0, categories: [], books: [] };
    var all = catListings(p);
    var row = { p: p, count: all.length, classes: catClasses(p).length, matched: false,
                used: j.used, categories: j.categories, books: j.books };
    return catRowAt(row, catHeld(p), mandateSize);
  });
}
/* What makes a listing the one it is within its product, as the server
   tells two apart: an SMA's code, issue currency and hedging; a fund's
   class - its ISIN, or every value of a class with none - its exchange and
   its issue currency (D300). */
function catListingName(l, sma) {
  var t = function (v) { return catText(v).toLowerCase(); };
  if (sma) return ['sma', t(l.code), t(l.issueCurrency), t(catHedging(l))].join('|');
  return [l.isin ? 'isin:' + String(l.isin).toLowerCase() : CAT_CLASS_FIELDS.map(function (f) { return t(l[f]); }).join('|'),
          t(l.exchange), t(l.issueCurrency)].join('|');
}
/* a text's short name: the same for the same text, and safe in a link */
function catShort(text) {
  var h = 2166136261;
  for (var i = 0; i < text.length; i += 1) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0).toString(36);
}
/* each listing's key within *p*, in the listings' order: the short name of
   what makes it the one it is, so it is the same wherever the listing
   stands in the order; two alike in all of that are told apart by place */
function catListingKeys(p) {
  var sma = catIsSma(p), seen = {};
  return catListings(p).map(function (l) {
    var k = catShort(catListingName(l, sma));
    seen[k] = (seen[k] || 0) + 1;
    return seen[k] > 1 ? k + '.' + seen[k] : k;
  });
}
/* a listing's row is named by its product's ID and its listing's key, a tab
   between: a product ID cannot hold one, so the name is read one way only */
var CAT_LID_SEP = '\t';
/* The catalogue listed by listing (D300): every listing of every product a
   row of its own, in the product's class order, as its opened line shows
   them - a row the search, the facets and the sort read at that listing
   alone. Each keeps its product's joins and adds: *one*, that it is a
   listing's row; *lid*, its name - the product's ID and the listing's key;
   its class's place; whether it is the listing the open proposal holds
   (catHeld, D239); and whether its own minimum is above the open mandate.
   No cell is marked as varying: the row is one listing. */
function catListingRows(rows, mandateSize) {
  var out = [];
  (rows || []).forEach(function (base) {
    var p = base.p, all = catListings(p), held = catHeld(p), sma = catIsSma(p), keys = catListingKeys(p);
    catClasses(p).forEach(function (g, ci) {
      g.listings.forEach(function (l) {
        var row = {};
        for (var k in base) if (Object.prototype.hasOwnProperty.call(base, k)) row[k] = base[k];
        catRowAt(row, l, mandateSize);
        row.one = true; row.lid = p.productId + CAT_LID_SEP + keys[all.indexOf(l)];
        row.classAt = ci; row.sma = sma; row.isHeld = l === held;
        row.matched = false; row.varies = {};
        row.tooBig = typeof mandateSize === 'number' && mandateSize > 0
          && typeof l.minimumInvestment === 'number' && l.minimumInvestment > mandateSize;
        out.push(row);
      });
    });
  });
  return out;
}
/* what tells a listing's row from its product's others: its class's name -
   an SMA mandate's - or its class's place, 'class 2', 'code 2' (D231, D300) */
function catListingTag(row) {
  var named = String(row.listing.className || '').trim();
  return named || (row.sma ? 'code ' : 'class ') + (row.classAt + 1);
}
/* ---- the columns' own filters (D301) ----
   Every column filters from its header: by its values, ticked from a list -
   the rail's own ticks where the rail has the field, so the two always
   agree - or, for a name or a code, by the text it contains, or, for a
   figure, from a lowest to a highest. Ticks live with the rail's, in
   *filters*; the rest in *where*, by column: { text } or { min, max }, as
   typed. A figure's bound reads 0.25, 1,000, $5m or 250k. */
var CAT_COLUMN_FILTERS = {
  name: { kind: 'text' }, ident: { kind: 'text' }, className: { kind: 'text' },
  provider: { kind: 'values' }, assetClass: { kind: 'values' }, vehicle: { kind: 'values' },
  income: { kind: 'values' }, shareClass: { kind: 'values' }, style: { kind: 'values' },
  source: { kind: 'values' }, exposureCurrency: { kind: 'values' }, issueCurrency: { kind: 'values' },
  hedging: { kind: 'values' }, domicile: { kind: 'values' }, ucits: { kind: 'values' },
  ukReporting: { kind: 'values' }, exchange: { kind: 'values' }, exchangeCountry: { kind: 'values' },
  ric: { kind: 'text' }, cusip: { kind: 'text' }, sedol: { kind: 'text' }, code: { kind: 'text' },
  benchmark: { kind: 'values' }, liquidity: { kind: 'values' },
  productCost: { kind: 'range', unit: '% p.a.' }, distributionYield: { kind: 'range', unit: '% p.a.' },
  net: { kind: 'range', unit: '% p.a.' }, minimumInvestment: { kind: 'range', unit: 'dollars: 250k, 5m' },
  used: { kind: 'range', unit: 'sleeves' },
  lastEditedAt: { kind: 'values', facet: 'edited' }
};
function catColumnKind(key) { return (CAT_COLUMN_FILTERS[key] || {}).kind || null; }
/* the rail's key a column ticks values under */
function catColumnFacet(key) {
  var f = CAT_COLUMN_FILTERS[key];
  return f && f.kind === 'values' ? (f.facet || key) : null;
}
/* a column a listing carries is filtered at the listing; the rest at the product */
function catColumnAtListing(key) {
  return key === 'ident' || key === 'net' || CAT_LISTING_FIELDS.indexOf(key) !== -1;
}
/* a column's value as its filter reads it: at listing *l*, or the product's own */
function catColumnValue(row, l, key) {
  var p = row.p;
  if (key === 'used') return row.used;
  if (key === 'name') return p.name;
  if (!l) return p[key];
  if (key === 'ident') return l.isin || '';
  var v = catAt(p, l);
  if (key === 'net') {
    return (typeof v.distributionYield === 'number' && typeof v.productCost === 'number') ? v.distributionYield - v.productCost : null;
  }
  return v[key];
}
/* a bound as typed: null for none, NaN for one that cannot be read */
function catAmount(text) {
  var t = String(text == null ? '' : text).trim().toLowerCase().replace(/[$,\s%]/g, '');
  if (!t) return null;
  var m = /^(-?(?:\d+\.?\d*|\.\d+))(k|m|bn|b)?$/.exec(t);
  if (!m) return NaN;
  var n = parseFloat(m[1]);
  return m[2] === 'k' ? n * 1e3 : m[2] === 'm' ? n * 1e6 : m[2] ? n * 1e9 : n;
}
/* whether a column's text or range says anything: a bound that cannot be
   read says nothing, and the box says why */
function catWhereOn(w) {
  if (!w) return false;
  if (Object.prototype.hasOwnProperty.call(w, 'text')) return String(w.text || '').trim() !== '';
  var lo = catAmount(w.min), hi = catAmount(w.max);
  return (lo !== null && !isNaN(lo)) || (hi !== null && !isNaN(hi));
}
/* whether *value* passes: holds the text, or lies between the bounds,
   both included; a blank never lies between them */
function catWhereHolds(value, w) {
  if (Object.prototype.hasOwnProperty.call(w, 'text')) {
    var t = String(w.text || '').trim().toLowerCase();
    return !t || String(value == null ? '' : value).toLowerCase().indexOf(t) !== -1;
  }
  if (typeof value !== 'number' || !isFinite(value)) return false;
  var lo = catAmount(w.min), hi = catAmount(w.max);
  return (lo === null || isNaN(lo) || value >= lo - 1e-9) && (hi === null || isNaN(hi) || value <= hi + 1e-9);
}
/* the columns whose text or range is in force, the product's and the listings' */
function catWhereSplit(where) {
  var out = { product: [], listing: [] };
  for (var k in where || {}) if (catColumnKind(k) && catWhereOn(where[k])) out[catColumnAtListing(k) ? 'listing' : 'product'].push(k);
  return out;
}
function catWhereListing(row, l, where, keys) {
  return keys.every(function (k) { return catWhereHolds(catColumnValue(row, l, k), where[k]); });
}
/* whether *row* passes the columns' text and range: its product's columns,
   and its listing's - for a product's line, one of its listings passing
   every one of them at once; for a listing's row, its own (D300) */
function catWherePasses(row, where) {
  var split = catWhereSplit(where);
  for (var i = 0; i < split.product.length; i += 1) {
    if (!catWhereHolds(catColumnValue(row, null, split.product[i]), where[split.product[i]])) return false;
  }
  if (!split.listing.length) return true;
  return (row.one ? [row.listing] : catListings(row.p)).some(function (l) { return catWhereListing(row, l, where, split.listing); });
}
/* *row* at the listing the search or a column's filter names, where the
   listing in view is not one they name: marked as matched, as a search
   alone has done (D207). A product's line passed by its name, with no
   listing named, stays where it is. */
function catShownAt(row, state, mandateSize) {
  var q = (state.query || '').trim().toLowerCase(), keys = catWhereSplit(state.where).listing;
  if (row.one || row.count < 2 || (!q && !keys.length)) return row;
  var ok = function (l) { return catWhereListing(row, l, state.where, keys); };
  var named = function (l) { return !q || catListingHas(l, q); };
  if (ok(row.listing) && named(row.listing)) return row;
  var all = catListings(row.p);
  var hit = all.filter(function (l) { return ok(l) && named(l); })[0];
  if (!hit && !ok(row.listing)) hit = all.filter(ok)[0];
  if (!hit || hit === row.listing) return row;
  var out = {};
  for (var k in row) if (Object.prototype.hasOwnProperty.call(row, k)) out[k] = row[k];
  out.matched = true;
  return catRowAt(out, hit, mandateSize);
}
/* the columns' text and range in a link, w.<column>: the text, or the two
   bounds about a tilde - and back */
function catWhereParams(where) {
  var out = [];
  Object.keys(where || {}).sort().forEach(function (k) {
    var w = where[k], kind = catColumnKind(k);
    if (!catWhereOn(w)) return;
    if (kind === 'text') out.push(['w.' + k, String(w.text).trim()]);
    if (kind === 'range') out.push(['w.' + k, String(w.min == null ? '' : w.min).trim() + '~' + String(w.max == null ? '' : w.max).trim()]);
  });
  return out;
}
function catWhereFrom(pairs) {
  var out = {};
  (pairs || []).forEach(function (kv) {
    if (kv[0].indexOf('w.') !== 0) return;
    var k = kv[0].slice(2), kind = catColumnKind(k), w = null;
    if (kind === 'text') w = { text: kv[1] };
    if (kind === 'range') { var at = kv[1].indexOf('~'); if (at !== -1) w = { min: kv[1].slice(0, at), max: kv[1].slice(at + 1) }; }
    if (w && catWhereOn(w)) out[k] = w;
  });
  return out;
}
/* a column's ticks with every one of *values* added - or, *on* false,
   taken off - the ticks there already kept in their order (D301) */
function catTickAll(chosen, values, on) {
  var out = (chosen || []).filter(function (v) { return on || values.indexOf(v) === -1; });
  if (on) values.forEach(function (v) { if (out.indexOf(v) === -1) out.push(v); });
  return out;
}
/* how many of *values* are ticked: 'all', 'some' or 'none' */
function catTickedOf(chosen, values) {
  var n = values.filter(function (v) { return (chosen || []).indexOf(v) !== -1; }).length;
  return n && n === values.length ? 'all' : n ? 'some' : 'none';
}
/* the filters a column out of sight would leave in force: its text or
   range, and ticks the rail does not show (*railKeys* its fields) - let go
   when the column is taken away, so no filter works where it cannot be seen */
function catDropHidden(filters, where, hidden, railKeys) {
  var f = {}, w = {};
  Object.keys(filters || {}).forEach(function (k) {
    var col = Object.keys(CAT_COLUMN_FILTERS).filter(function (c) { return catColumnFacet(c) === k; })[0];
    if (col && hidden.indexOf(col) !== -1 && railKeys.indexOf(k) === -1) return;
    f[k] = filters[k];
  });
  Object.keys(where || {}).forEach(function (k) { if (hidden.indexOf(k) === -1) w[k] = where[k]; });
  return { filters: f, where: w };
}
/* ---- the ticks (D234, D300) ----
   A pin names a product, by its ID - read at the listing a proposal holds -
   or one listing of it, by that row's name. A product's line is ticked by
   any pin of the product; a listing's row by its own pin, or, the held
   one, by its product's. */
function catPinProduct(pin) {
  var at = String(pin).indexOf(CAT_LID_SEP);
  return at === -1 ? String(pin) : String(pin).slice(0, at);
}
/* a row's own name among the pins */
function catPinOf(row) { return row.one ? row.lid : row.p.productId; }
function catRowPinned(pins, row) {
  var id = row.p.productId;
  if (row.one) return pins.indexOf(row.lid) !== -1 || (row.isHeld && pins.indexOf(id) !== -1);
  return pins.some(function (pin) { return catPinProduct(pin) === id; });
}
/* the pins with *row*'s tick turned over: a product's line takes every pin
   of the product with it */
function catPinsToggled(pins, row) {
  var id = row.p.productId;
  if (!catRowPinned(pins, row)) return pins.concat([catPinOf(row)]);
  return pins.filter(function (pin) {
    return row.one ? pin !== row.lid && !(row.isHeld && pin === id) : catPinProduct(pin) !== id;
  });
}
/* the pins with every one of *rows* ticked - or, all of them ticked
   already, none of them */
function catPinsAll(pins, rows) {
  var all = rows.length > 0 && rows.every(function (r) { return catRowPinned(pins, r); });
  var out = pins;
  rows.forEach(function (r) { if (catRowPinned(out, r) === all) out = catPinsToggled(out, r); });
  return out;
}
/* the rows the pins name, in the pins' order: a product's line from *rows*,
   a listing's own row from *lines*; a pin whose product or listing has gone
   names none */
function catPinnedRows(pins, rows, lines) {
  return (pins || []).map(function (pin) {
    var listed = String(pin).indexOf(CAT_LID_SEP) !== -1;
    return (listed ? lines : rows).filter(function (r) { return listed ? r.lid === pin : r.p.productId === pin; })[0] || null;
  }).filter(Boolean);
}
/* the products the pins are of, once each */
function catPinProducts(pins) {
  var out = [];
  (pins || []).forEach(function (pin) { var id = catPinProduct(pin); if (out.indexOf(id) === -1) out.push(id); });
  return out;
}
/* ---- the view's rules, said once (D300) ---- */
/* whether a click on a row shuts the open card: the open product's row
   again - listed by listing, that very listing's; another listing of the
   open product moves the card's mark instead */
function catClickShuts(state, productId, lid) {
  if (state.detail !== productId) return false;
  return !state.listings || (state.cursor === productId && state.cursorListing === (lid || null));
}
/* the rows after the ones in view: by category, flat, by listing, and round */
function catNextRows(state) { return state.group ? 'flat' : state.listings ? 'category' : 'listings'; }
/* The columns away to start with. A catalogue of products leaves the
   classes' and listings' own away (*start*, D218); listed by listing, the
   ones that tell two listings of a product apart are shown. A change of
   rows brings the new rows' own, where the old rows' stood untouched; a
   choice made is kept. */
var CAT_LISTED_SHOWN = ['className', 'exchange', 'sedol'];
function catSameColumns(a, b) { return a.slice().sort().join() === b.slice().sort().join(); }
function catHiddenAtStart(listed, start) {
  return listed ? start.filter(function (k) { return CAT_LISTED_SHOWN.indexOf(k) === -1; }) : start.slice();
}
function catHiddenAfter(hidden, wasListed, isListed, start) {
  if (!!wasListed === !!isListed) return hidden;
  return catSameColumns(hidden, catHiddenAtStart(wasListed, start)) ? catHiddenAtStart(isListed, start) : hidden;
}
/* the count line's opening: the rows shown of the rows there are, and
   listed by listing the products they are of */
function catCountWords(n, all, products, listed, withdrawn) {
  if (listed) {
    return (n === all ? all : 'Showing ' + n + ' of ' + all) + (withdrawn ? ' withdrawn' : '') + ' listing' + (all === 1 ? '' : 's')
      + ' · ' + products + ' product' + (products === 1 ? '' : 's');
  }
  var what = withdrawn ? ' withdrawn product' + (all === 1 ? '' : 's') : ' products';
  return n === all ? all + what : 'Showing ' + n + ' of ' + all + (withdrawn ? ' withdrawn' : '');
}
/* How many rows a draw puts on the page (D300): a catalogue of thousands
   of listings is drawn a part at a time. */
var CAT_CHUNK = 300;
/* the rows a draw must reach for entry *at* to be on the page, in whole
   parts: a shut band's rows are not drawn, so are not counted */
function catDrawNeed(entries, at) {
  var need = 0;
  for (var i = 0; i <= at && i < entries.length; i += 1) if (!entries[i].shut) need += 1;
  return Math.ceil(need / CAT_CHUNK) * CAT_CHUNK;
}
function catValuesOf(row, field) {
  /* the product's own category (D178); without one, the categories of the
     sleeves that hold it, as before the products had their own */
  if (field === 'category') return row.p.category ? [row.p.category] : row.categories.length ? row.categories : [NO_CATEGORY];
  if (field === 'book') return row.books.length ? row.books : ['Not yet placed'];
  /* a listing's row reads its own listing alone (D300) */
  var own = row.one ? [row.listing] : catListings(row.p);
  /* the products still to be given one: a listing with none (D204, D207) */
  if (field === 'benchmarked') {
    return [own.every(function (l) { return !!l.benchmark; }) ? 'Has a benchmark' : 'No benchmark'];
  }
  if (field === 'edited') return [catEditedBucket(row.p.lastEditedAt, Date.now())];
  if (field === 'classes') return [row.classes > 1 ? 'Several classes' : 'One class'];
  if (field === 'provider') return [row.p.provider || 'Not stated'];
  /* a class's or a listing's word: any of the product's (D207, D218) */
  if (CAT_LISTING_FIELDS.indexOf(field) !== -1) {
    var out = [];
    own.forEach(function (l) {
      /* a listing that does not carry the field has its product's, as its cell shows */
      var w = (field === 'hedging' ? catHedging(l) : l[field] !== undefined ? l[field] : row.p[field])
        || (CAT_NOT_STATED[field] ? 'Not stated' : field === 'issueCurrency' ? 'Not given' : '');
      if (out.indexOf(w) === -1) out.push(w);
    });
    return out;
  }
  return [row.p[field] || (CAT_NOT_STATED[field] ? 'Not stated' : '')];
}
/* whether a listing's ISIN, SEDOL, CUSIP or code holds *q* (D218, D220) */
function catListingHas(l, q) {
  return [l.isin, l.sedol, l.cusip, l.ric, l.code, l.className].join(' ').toLowerCase().indexOf(q) !== -1;
}
function catMatches(p, q, listings) {
  if (!q) return true;
  /* any class's ISIN, any listing's SEDOL, CUSIP, mandate code or
     exchange, and their benchmarks (D204, D207, D218, D220) - or, for a
     listing's row, that listing's alone (D300) */
  var words = [p.name, p.category, p.vehicle, p.source, p.provider || '', p.assetClass || ''];
  (listings || catListings(p)).forEach(function (l) { words.push(l.isin || '', l.sedol || '', l.cusip || '', l.ric || '', l.code || '', l.className || '', l.exchange || '', l.benchmark || ''); });
  return words.join(' ').toLowerCase().indexOf(q) !== -1;
}
/* *row* at the listing a search names, where it names one of the product's
   other listings rather than the one in view: marked as matched (D207) */
function catMatched(row, q, mandateSize) {
  if (!q || row.count < 2 || catListingHas(row.listing, q)) return row;
  var hit = catListings(row.p).filter(function (l) { return catListingHas(l, q); })[0];
  if (!hit) return row;
  var out = {};
  for (var k in row) if (Object.prototype.hasOwnProperty.call(row, k)) out[k] = row[k];
  out.matched = true;
  return catRowAt(out, hit, mandateSize);
}
function catPasses(row, state, except) {
  var q = (state.query || '').trim().toLowerCase();
  if (!catMatches(row.p, q, row.one ? [row.listing] : null)) return false;
  /* the columns' own text and range filters (D301) */
  if (state.where && !catWherePasses(row, state.where)) return false;
  for (var f in state.filters) {
    if (f === except) continue;
    var chosen = state.filters[f];
    if (!chosen || !chosen.length) continue;
    var values = catValuesOf(row, f), hit = false;
    for (var i = 0; i < values.length; i += 1) if (chosen.indexOf(values[i]) !== -1) { hit = true; break; }
    if (!hit) return false;
  }
  return true;
}
function catFilter(rows, state) {
  return (rows || []).filter(function (row) { return catPasses(row, state, null); });
}
function catFacets(rows, facets, state, orders) {
  /* counts for every value of every facet, each taken over the rows that
     pass every OTHER filter - so a value's count is what choosing it would
     leave, and a zero is a value that cannot be chosen from here */
  var out = {};
  facets.forEach(function (f) {
    var counts = {};
    (rows || []).forEach(function (row) {
      if (!catPasses(row, state, f.key)) return;
      catValuesOf(row, f.key).forEach(function (v) { counts[v] = (counts[v] || 0) + 1; });
    });
    /* every value that exists at all, so an excluded one still shows, at 0 */
    (rows || []).forEach(function (row) {
      catValuesOf(row, f.key).forEach(function (v) { if (!(v in counts)) counts[v] = 0; });
    });
    var order = (orders && orders[f.key]) || f.order || null;
    var values = Object.keys(counts).sort(function (a, b) {
      /* a percentage, the highest first, Not stated last (D224) */
      if (f.byLevel) {
        var la = parseFloat(a), lb = parseFloat(b);
        if (isNaN(la) || isNaN(lb)) return isNaN(la) - isNaN(lb);
        if (la !== lb) return lb - la;
        return a < b ? -1 : a > b ? 1 : 0;
      }
      if (order) {
        /* the values named first - or, for a facet whose named value is
           Not stated, last */
        var ia = order.indexOf(a), ib = order.indexOf(b), none = f.last ? -1 : 1e9;
        if (ia !== -1 || ib !== -1) return (ia === -1 ? none : ia) - (ib === -1 ? none : ib);
      }
      return a < b ? -1 : a > b ? 1 : 0;
    });
    out[f.key] = values.map(function (v) { return { value: v, count: counts[v] }; });
  });
  return out;
}
/* a cell's value as a sort reads it: the listing in view's (D207) */
function catSortValue(row, key) {
  if (key === 'used' || key === 'net') return row[key];
  var v = row.v || row.p;
  if (key === 'productCost' || key === 'distributionYield' || key === 'minimumInvestment') return v[key];
  if (key === 'hedging') return typeof v.hedging === 'number' ? v.hedging : null;
  return String(v[key] || '').toLowerCase();
}
function catSort(rows, sort) {
  if (!sort) return rows.slice();                      /* the delivery's own order */
  var key = sort.key, dir = sort.dir === 'desc' ? -1 : 1;
  return rows.slice().sort(function (a, b) {
    var x = catSortValue(a, key), y = catSortValue(b, key);
    var xn = (x === null || x === undefined), yn = (y === null || y === undefined);
    if (xn && yn) return 0;
    if (xn) return 1;                                    /* a blank sorts last either way */
    if (yn) return -1;
    if (x < y) return -dir;
    if (x > y) return dir;
    return a.p.name < b.p.name ? -1 : a.p.name > b.p.name ? 1 : 0;
  });
}
function catBest(pinned) {
  /* per figure, which pinned product - or pinned listing, by its row's name
     (D300) - is best: lowest cost, highest yield */
  var rules = { productCost: -1, distributionYield: 1, net: 1 };
  var best = {};
  Object.keys(rules).forEach(function (key) {
    var winner = null, value = null;
    pinned.forEach(function (row) {
      var v = catSortValue(row, key);
      if (v === null || v === undefined) return;
      if (value === null || (rules[key] > 0 ? v > value : v < value)) { value = v; winner = catPinOf(row); }
    });
    if (winner !== null) best[key] = winner;
  });
  return best;
}
function catGroups(rows, order, chosen) {
  /* the rows banded by category (D100), the bands in the order given
     and each saying what it holds: how many, the product-cost range, how many are
     not dealt daily. The rows keep the order they came in, so a sort applies
     within a band. A product with a category of its own stands in that band
     (D178); one without is banded by the sleeves that hold it, a join, so it
     stands in each of their categories. With a category filter in force only
     the chosen categories make bands - a band the filter did not ask for
     would be noise. The cost is the listing in view's (D207). */
  var at = function (key) { var i = (order || []).indexOf(key); return i === -1 ? 1e9 : i; };
  var index = {}, out = [];
  (rows || []).forEach(function (row) {
    var keys = catValuesOf(row, 'category');
    if (chosen && chosen.length) keys = keys.filter(function (k) { return chosen.indexOf(k) !== -1; });
    keys.forEach(function (key) {
      var g = index[key];
      if (!g) { g = index[key] = { key: key, rows: [], lo: null, hi: null, notDaily: 0 }; out.push(g); }
      g.rows.push(row);
      var cost = (row.v || row.p).productCost;
      if (typeof cost === 'number' && isFinite(cost)) {
        if (g.lo === null || cost < g.lo) g.lo = cost;
        if (g.hi === null || cost > g.hi) g.hi = cost;
      }
      var liquidity = String(row.p.liquidity || '').toLowerCase();
      if (liquidity && liquidity !== 'daily') g.notDaily += 1;
    });
  });
  return out.sort(function (a, b) {
    return (at(a.key) - at(b.key)) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0);
  });
}
/* catalogue-helpers-end */

/* product-editor-helpers-begin
   The product form's draft and checks (D165, D207), DOM-free so the suite
   runs them through node. They say what the server's own check
   (products.clean) would, so Save is offered only for a product that can be
   saved; the server is still the authority, and a refusal it gives lands on
   the same box. The draft is what the product is - its fields - its share
   classes and its listings (D218), each a list of rows of text in their
   order, a listing pointing at its class: the first listing of the first
   class is the one a proposal holds (D214). A class's boxes are keyed
   class0isin, class1income..., a listing's listing0sedol... */
var PRD_FIELDS = [
  { key: 'productId', label: 'Product ID', kind: 'id', wide: true },
  /* the product's name is its strategy's (D220) */
  { key: 'name', label: 'Strategy', kind: 'text', wide: true },
  /* who runs it (D218) */
  { key: 'provider', label: 'Provider', kind: 'word', optional: true },
  { key: 'category', label: 'Category', kind: 'category', optional: true },
  /* the product's, whatever class is held (D218) */
  { key: 'assetClass', label: 'Asset class', kind: 'word' },
  { key: 'style', label: 'Style', kind: 'word' },
  { key: 'vehicle', label: 'Vehicle', kind: 'vehicle' },
  { key: 'source', label: 'Source', kind: 'word' },
  { key: 'liquidity', label: 'Liquidity', kind: 'word' },
  { key: 'feeGroup', label: 'Fee group', kind: 'group' }
];
/* a share class's boxes (D218): what it is, costs and takes, the same on
   every listing of it. *fund* boxes are a fund's only - a separate account
   has none of them - and *mf* one with letters only (D232). */
var PRD_CLASS_FIELDS = [
  /* the class's name as the fund names it, or an SMA mandate's: blank for
     the strategy's (D222, D225) */
  { key: 'className', label: 'Name', short: 'Name', kind: 'text', optional: true },
  /* an SMA mandate's own asset class, blank for the strategy's (D230); a
     fund's classes have the product's */
  { key: 'assetClass', label: 'Asset class', short: 'Asset class', kind: 'text', optional: true, smaOnly: true },
  /* the fee group an SMA mandate is priced by: each names its own, one of
     the fee card's (D263); a fund's classes have the product's */
  { key: 'feeGroup', label: 'Fee group', short: 'Fee group', kind: 'group', smaOnly: true },
  { key: 'isin', label: 'ISIN', short: 'ISIN', kind: 'isin', optional: true, fund: true },
  { key: 'shareClass', label: 'Share class', short: 'Class', kind: 'letter', optional: true, fund: true, mf: true },
  { key: 'income', label: 'Income', short: 'Income', kind: 'income', optional: true },
  /* the proportion hedged, a percentage from 0 to 100 (D224), and whether
     ISG hedges it: ticked, Yes, or not - a fund's class or an SMA's
     mandate (D226) */
  { key: 'hedging', label: 'Hedging', short: 'Hedging', kind: 'hedge', unit: '%', optional: true },
  { key: 'isg', label: 'ISG', short: 'ISG', kind: 'tick', optional: true },
  { key: 'classCurrency', label: 'Class currency', short: 'Ccy', kind: 'code3', optional: true, fund: true },
  { key: 'exposureCurrency', label: 'Exposure currency', short: 'Exp.', kind: 'word' },
  /* the country's name, Luxembourg; the server reads a code or another name
     for it as the name (D227) */
  { key: 'domicile', label: 'Domicile', short: 'Dom.', kind: 'text', optional: true, fund: true },
  /* whether the class is a UCITS (D220): Yes, No or blank */
  { key: 'ucits', label: 'UCITS compliant', short: 'UCITS', kind: 'uk', optional: true, fund: true },
  { key: 'replication', label: 'Replication', short: 'Replication', kind: 'replication', optional: true, fund: true },
  { key: 'ukReporting', label: 'UK reporting', short: 'UK rep.', kind: 'uk', optional: true, fund: true },
  /* headed as the desk heads them (D225) */
  { key: 'productCost', label: 'Total expense ratio', short: 'TER', kind: 'pct', unit: '%' },
  { key: 'distributionYield', label: 'Yield', short: 'Yield', kind: 'pct', unit: '%', optional: true },
  { key: 'minimumInvestment', label: 'Minimum investment', short: 'Min', kind: 'amount', optional: true },
  { key: 'benchmark', label: 'Benchmark', short: 'Benchmark', kind: 'bench', optional: true }
];
/* a listing's own boxes (D218, D220, D225): where its class is bought and
   the exchange's country, what identifies it there - its RIC, the desk's
   CUSIP, its SEDOL - in what currency, and its mandate code */
var PRD_PLACE_FIELDS = [
  { key: 'exchange', label: 'Exchange', short: 'Exchange', kind: 'text', optional: true, fund: true },
  /* the country's name, as a domicile's is (D228) */
  { key: 'exchangeCountry', label: 'Exchange country', short: 'Country', kind: 'text', optional: true, fund: true },
  { key: 'ric', label: 'RIC', short: 'RIC', kind: 'text', optional: true, fund: true },
  { key: 'cusip', label: 'CUSIP', short: 'CUSIP', kind: 'cusip', optional: true, fund: true },
  { key: 'sedol', label: 'SEDOL', short: 'SEDOL', kind: 'sedol', optional: true, fund: true },
  { key: 'issueCurrency', label: 'Issue currency', short: 'Issue', kind: 'ccy', optional: true },
  { key: 'code', label: 'Mandate code', short: 'Code', kind: 'text', optional: true }
];
/* every field a listing carries, in the order the server names them */
var PRD_LISTING_FIELDS = PRD_CLASS_FIELDS.concat(PRD_PLACE_FIELDS);
var PRD_FIGURES = { productCost: 1, distributionYield: 1, minimumInvestment: 1 };
var PRD_CURRENCIES = ['USD', 'GBP', 'CHF', 'EUR'];
var PRD_WORDS = ['assetClass', 'style', 'vehicle', 'source', 'liquidity', 'exposureCurrency'];
/* the vehicles (D218, D232): an Index Fund tracks an index without trading
   on an exchange, an LP is a limited partnership, a Ltd a limited company */
var PRD_VEHICLES = ['ETF', 'Mutual Fund', 'Index Fund', 'LP', 'Ltd', 'SMA'];
var PRD_VEHICLES_SAID = 'ETF, Mutual Fund, Index Fund, LP, Ltd or SMA';
/* whose classes may have a letter, and whose a replication (D232) */
var PRD_LETTER_VEHICLES = ['Mutual Fund', 'Index Fund', 'LP', 'Ltd'];
var PRD_TRACKER_VEHICLES = ['ETF', 'Index Fund'];
var PRD_INCOMES = ['Distributing', 'Accumulating'];
var PRD_INCOME_SHORT = { Distributing: 'Dist', Accumulating: 'Acc' };
var PRD_REPLICATIONS = ['Physical', 'Sampled', 'Synthetic'];
var PRD_UK = ['Yes', 'No'];
var PRD_MAX = { productId: 80, name: 120, word: 60, note: 240, shareClass: 20, exchange: 40,
                productCost: 10, distributionYield: 50, code: 40, className: 120, benchmark: 200,
                ric: 40, cusip: 64, domicile: 60 };
/* a separate account (D197): its vehicle says so. A class's or a
   mandate's hedging is the proportion hedged, 0 to 100% (D224), and
   either may be ticked ISG (D226). */
var PRD_SMA_VEHICLES = ['separate account', 'sma'];
var PRD_EQUITY = 'Public Equity';
var PRD_FULLY_HEDGED = 100;
/* a box's key: class0isin, listing2sedol - the form's, and as the server
   names a listing's, listing2sedol */
var PRD_BOX_KEY = /^(class|listing)(\d+)([a-zA-Z]*)$/;
var PRD_ISIN = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/;
/* a CUSIP's and a SEDOL's shapes (D220), as the server checks them: the
   CUSIP the desk's own, letters and digits of any length (D225) */
var PRD_CUSIP = /^[0-9A-Z]+$/;
var PRD_SEDOL = /^[0-9BCDFGHJKLMNPQRSTVWXYZ]{6}[0-9]$/;
function prdIsSma(d) { return PRD_SMA_VEHICLES.indexOf(prdText(d && d.vehicle).toLowerCase()) !== -1; }
function prdIsEquity(d) { return prdText(d && d.category) === PRD_EQUITY; }
/* the vehicle a typed word is (D218, D232): one of PRD_VEHICLES, however
   spelt, Separate Account read as SMA - or '' for none of them; UCITS or
   ICAV the server reads as a fund */
var PRD_VEHICLE_WORDS = { etf: 'ETF', 'mutual fund': 'Mutual Fund', mutualfund: 'Mutual Fund',
  'index fund': 'Index Fund', indexfund: 'Index Fund', lp: 'LP', 'l.p.': 'LP', 'limited partnership': 'LP',
  ltd: 'Ltd', 'ltd.': 'Ltd', limited: 'Ltd', 'limited company': 'Ltd', sma: 'SMA', 'separate account': 'SMA' };
function prdVehicle(word) {
  var w = prdText(word).toLowerCase();
  return Object.prototype.hasOwnProperty.call(PRD_VEHICLE_WORDS, w) ? PRD_VEHICLE_WORDS[w] : '';
}
/* whether a product's classes may have a letter (D232): a Mutual Fund's,
   an Index Fund's, an LP's or a Ltd's */
function prdHasLetters(d) { return PRD_LETTER_VEHICLES.indexOf(prdVehicle(d && d.vehicle)) !== -1; }
function prdIsTracker(d) { return PRD_TRACKER_VEHICLES.indexOf(prdVehicle(d && d.vehicle)) !== -1; }
/* a hedging as typed or served (D224): its percentage, null for none, NaN
   for one that is not a number - the words it was before read as the
   server reads them: Hedged 100, Unhedged 0, ISG Hedged 50 */
var PRD_HEDGE_WORDS = { 'hedged': 100, 'fully hedged': 100, 'unhedged': 0, 'not hedged': 0, 'isg hedged': 50 };
function prdHedgeLevel(v) {
  if (typeof v === 'number') return v;
  var w = prdText(v).toLowerCase();
  return Object.prototype.hasOwnProperty.call(PRD_HEDGE_WORDS, w) ? PRD_HEDGE_WORDS[w] : prdNumber(v, true);
}
/* a listing's hedging in words, as the server's hedgingText says it:
   100%, 50% \u00b7 ISG; *said*, in a line: 50% hedged */
function prdHedgingText(l, said) {
  var h = prdHedgeLevel(l && l.hedging), bits = [];
  if (h !== null && !isNaN(h)) bits.push(String(Math.round(h * 1e6) / 1e6) + '%' + (said ? ' hedged' : ''));
  if (l && prdText(l.isg) === 'Yes') bits.push('ISG');
  return bits.join(' \u00b7 ');
}
/* a listing's field in a line of words: the hedging as it is said */
function prdSaid(l, f) { return f === 'hedging' ? prdHedgingText(l, true) : prdText(l[f]); }
/* the listings of a product as served, or the one its top level carries */
function prdListingsOf(p) {
  if (!p) return [];
  return p.listings && p.listings.length ? p.listings : [p];
}
/* what makes a share class the one it is (D218): its ISIN, or for a class
   with none, every value it has. Mirrors the server's class rule. */
function prdClassKey(l) {
  var isin = prdText(l && l.isin).toUpperCase();
  if (isin) return 'isin:' + isin;
  /* the asset class and the fee group, a mandate's own, are no class
     values (D230, D263) */
  return 'v:' + PRD_CLASS_FIELDS.filter(function (f) { return !f.smaOnly; }).map(function (f) {
    var v = l ? l[f.key] : '';
    if (PRD_FIGURES[f.key]) {
      var n = typeof v === 'number' ? v : prdNumber(v, f.kind === 'pct');
      return n === null || isNaN(n) ? '' : String(Math.round(n * 1e9) / 1e9);
    }
    return prdText(v).toLowerCase();
  }).join('|');
}
/* a product's listings as its share classes (D218), in the order they first
   come: [{ key, first, at: [the listings' places] }]. An SMA's mandate
   codes are a class each. */
function prdClassesOf(listings, sma) {
  var out = [], index = {};
  (listings || []).forEach(function (l, i) {
    var key = sma ? 'row' + i : prdClassKey(l);
    var c = index[key];
    if (!c) { c = index[key] = { key: key, first: l, at: [] }; out.push(c); }
    c.at.push(i);
  });
  return out;
}
/* a row of boxes as the form holds it: every box the text in it */
function prdRowOf(fields, l) {
  var row = {};
  fields.forEach(function (f) {
    var v = l ? l[f.key] : '';
    row[f.key] = (v === null || v === undefined) ? '' : String(v);
  });
  return row;
}
var prdUids = 0;
/* a share class in the form, with a name of its own its listings point at */
function prdClassRow(l) { var row = prdRowOf(PRD_CLASS_FIELDS, l); row.uid = 'c' + (prdUids += 1); return row; }
/* a listing in the form, pointing at its class */
function prdPlaceRow(l, uid) { var row = prdRowOf(PRD_PLACE_FIELDS, l); row.cls = uid; return row; }
function prdClassIndex(d, uid) {
  for (var i = 0; i < d.classes.length; i += 1) if (d.classes[i].uid === uid) return i;
  return -1;
}
/* the listings in their classes' order, each class's in its own (D218):
   the order the server stores them in, so a listing's place in the form is
   its place in the product */
function prdNormalise(d) {
  var at = d.listings.map(function (l, i) { return { l: l, i: i, c: prdClassIndex(d, l.cls) }; })
    .filter(function (x) { return x.c !== -1; });
  at.sort(function (a, b) { return (a.c - b.c) || (a.i - b.i); });
  d.listings = at.map(function (x) { return x.l; });
  return d;
}
/* an SMA's mandate codes are a class each: a class with several listings
   is split into as many, so a row's boxes are its own - and each names its
   fee group (D263), one that names none taking the product's as the form
   has it */
function prdSplitClasses(d) {
  var classes = [];
  d.classes.forEach(function (c) {
    var mine = d.listings.filter(function (l) { return l.cls === c.uid; });
    if (!mine.length) { classes.push(c); return; }
    mine.forEach(function (l, k) {
      if (k === 0) { classes.push(c); return; }
      var copy = {}; for (var key in c) if (Object.prototype.hasOwnProperty.call(c, key)) copy[key] = c[key];
      copy.uid = 'c' + (prdUids += 1);
      l.cls = copy.uid;
      classes.push(copy);
    });
  });
  classes.forEach(function (c) { if (!prdText(c.feeGroup)) c.feeGroup = prdText(d.feeGroup); });
  d.classes = classes;
  return prdNormalise(d);
}
/* a product that is no longer an SMA has one fee group (D263): its first
   mandate's, where that named one, and its classes none of their own */
function prdJoinFeeGroups(d) {
  var first = prdText(((d.classes || [])[0] || {}).feeGroup);
  if (first) d.feeGroup = first;
  (d.classes || []).forEach(function (c) { c.feeGroup = ''; });
  return d;
}
/* the fee groups a product is priced by, in its listings' order (D263): a
   fund's one, an SMA's mandates' - each once */
function prdFeeGroups(p) {
  var out = [];
  prdListingsOf(p).forEach(function (l) {
    var g = prdText(l.feeGroup) || prdText(p && p.feeGroup);
    if (g && out.indexOf(g) === -1) out.push(g);
  });
  return out;
}
/* the boxes of the draft, as the form's fields: for the problems, the
   error boxes and the first problem's focus */
function prdBoxFields(d) {
  var out = PRD_FIELDS.slice();
  ((d && d.classes) || []).forEach(function (c, i) {
    out.push({ key: 'class' + i, label: 'Class ' + (i + 1) });
    PRD_CLASS_FIELDS.forEach(function (f) {
      out.push({ key: 'class' + i + f.key, label: f.label + ' of class ' + (i + 1), kind: f.kind, at: i, base: f.key });
    });
  });
  ((d && d.listings) || []).forEach(function (l, i) {
    out.push({ key: 'listing' + i + 'cls', label: 'Share class of listing ' + (i + 1) });
    PRD_PLACE_FIELDS.forEach(function (f) {
      out.push({ key: 'listing' + i + f.key, label: f.label + ' of listing ' + (i + 1), kind: f.kind, at: i, base: f.key });
    });
  });
  return out;
}
/* one box's text, in the draft: a product's field, a class's or a listing's */
function prdSetDraft(key, value) {
  var at = PRD_BOX_KEY.exec(key);
  var rows = at ? prd.draft[at[1] === 'class' ? 'classes' : 'listings'] : null;
  if (at && rows && rows[+at[2]]) rows[+at[2]][at[3]] = value;
  else if (!at) prd.draft[key] = value;
}
function prdGetDraft(d, key) {
  var at = PRD_BOX_KEY.exec(key);
  if (!at) return d[key];
  var row = (d[at[1] === 'class' ? 'classes' : 'listings'] || [])[+at[2]];
  return row ? (row[at[3]] === undefined ? '' : row[at[3]]) : undefined;
}
/* the box a refusal of the server's lands on: a listing's class field is
   its class's box (D218) */
function prdBoxOf(d, field) {
  var at = PRD_BOX_KEY.exec(field || '');
  /* an SMA has no fee group box of its own: its first mandate's (D263) */
  if (field === 'feeGroup' && prdIsSma(d) && (d.classes || []).length) return 'class0feeGroup';
  if (!at || at[1] !== 'listing') return field;
  var l = d.listings[+at[2]];
  if (!l) return field;
  var isClass = PRD_CLASS_FIELDS.some(function (f) { return f.key === at[3]; });
  return isClass ? 'class' + prdClassIndex(d, l.cls) + at[3] : field;
}

function prdText(v) { return String(v == null ? '' : v).replace(/\s+/g, ' ').trim(); }
/* a figure as typed: '0.25%' and '5,000,000' are numbers, a blank is null,
   anything else NaN */
function prdNumber(text, pct) {
  var t = String(text == null ? '' : text).trim().replace(/,/g, '');
  if (pct && /%$/.test(t)) t = t.slice(0, -1).trim();
  if (t === '') return null;
  if (!/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(t)) return NaN;
  return parseFloat(t);
}
/* an ID suggested from a name: lower case, words joined by hyphens */
function prdSlug(name) {
  return String(name || '').toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '').slice(0, 60).replace(/-+$/g, '');
}
/* a product as the form holds it (D218): its fields, its share classes in
   their order, and its listings, each pointing at its class */
function prdDraftFrom(p) {
  var d = {};
  PRD_FIELDS.forEach(function (f) {
    var v = p ? p[f.key] : '';
    d[f.key] = (v === null || v === undefined) ? '' : String(v);
  });
  d.classes = []; d.listings = [];
  if (!p) {
    var c = prdClassRow(null);
    d.classes.push(c); d.listings.push(prdPlaceRow(null, c.uid));
    return d;
  }
  var all = prdListingsOf(p), sma = prdIsSma(p);
  prdClassesOf(all, sma).forEach(function (g) {
    var row = prdClassRow(g.first);
    /* a mandate's asset class is shown only where it is its own: the
       strategy's box gives the rest (D230) */
    if (!sma || prdText(row.assetClass) === prdText(p.assetClass)) row.assetClass = '';
    /* a mandate names its fee group, one stored before the product's; a
       fund's classes have none of their own (D263) */
    row.feeGroup = sma ? (prdText(row.feeGroup) || prdText(p.feeGroup)) : '';
    d.classes.push(row);
    g.at.forEach(function (i) { d.listings.push(prdPlaceRow(all[i], row.uid)); });
  });
  return d;
}
function prdExample(key) {
  return key === 'productCost' ? 'a percentage, such as 0.25 for 0.25%'
    : key === 'distributionYield' ? 'a percentage, such as 3.2' : 'an amount, such as 5000000';
}
/* a figure's problem: *text* as typed, *base* the figure it is */
function prdFigureText(text, base, label, required) {
  var v = prdNumber(text, base !== 'minimumInvestment');
  if (v === null) return required ? label + ' is needed: ' + prdExample(base) + '.' : '';
  if (isNaN(v)) return label + ' ' + JSON.stringify(String(text).trim()) + ' is not a number: give ' + prdExample(base) + '.';
  if (v < 0) return label + ' cannot be negative.';
  if (PRD_MAX[base] && v >= PRD_MAX[base]) {
    return label + ' of ' + v + '% looks wrong: it is a percentage, so 0.25 means 0.25%.';
  }
  return '';
}
function prdFigureProblem(d, key, label, required) { return prdFigureText(d[key], key, label, required); }
/* what makes a listing the one it is, among its product's (D207, D218): an
   SMA's its code, currency and hedging; a fund's its share class and the
   exchange and currency it is bought on. A fund's listing may carry a
   mandate code too (D225), so *sma* is the vehicle's say. Mirrors
   _listingKey. */
function prdListingKey(l, sma) {
  if (sma) {
    return ['sma', prdText(l.code).toLowerCase(), prdText(l.issueCurrency).toUpperCase(), prdHedgingText(l)].join('|');
  }
  return [prdClassKey(l), prdText(l.exchange).toLowerCase(), prdText(l.issueCurrency).toUpperCase()].join('|');
}
/* a label in a sentence: an initialism keeps its capitals - ISIN, SEDOL,
   UCITS compliant */
function prdLower(label) { return /^[A-Z]{2}/.test(label) ? label : label.toLowerCase(); }
/* the list in words: 'A, B or C' */
function prdOr(words) { return words.length < 2 ? words.join('') : words.slice(0, -1).join(', ') + ' or ' + words[words.length - 1]; }
/* {field: message} for a draft. ctx: { isNew, feeGroups: [], categories: [],
   takenIds: {id: name}, withdrawnIds: {id: name},
   held: {'sedol:x': name, 'cusip:x': name, 'code:x': name, 'isin:x': name} } */
function prdProblems(d, ctx) {
  var out = {};
  var id = String(d.productId || '').trim();
  if (ctx.isNew) {
    if (!id) out.productId = 'Give the product an ID. Sleeves refer to products by it, and it cannot be changed later.';
    else if (id.length > PRD_MAX.productId) out.productId = 'Keep the product ID to ' + PRD_MAX.productId + ' characters.';
    else if (/[\x00-\x1f]/.test(id)) out.productId = 'A product ID cannot hold tabs or line breaks.';
    else if ((ctx.takenIds || {})[id]) out.productId = 'The ID ' + id + ' is already ' + ctx.takenIds[id] + '. Choose another.';
    else if ((ctx.withdrawnIds || {})[id]) {
      out.productId = 'The ID ' + id + ' belongs to ' + ctx.withdrawnIds[id] + ', which was withdrawn. An ID is never '
        + 'reused: restore that product, or choose another ID.';
    }
  }
  var name = prdText(d.name);
  if (!name) out.name = 'Give the product its strategy’s name.';
  else if (name.length > PRD_MAX.name) out.name = 'Keep the strategy to ' + PRD_MAX.name + ' characters.';
  PRD_FIELDS.forEach(function (f) {
    if (f.kind !== 'word') return;
    var w = prdText(d[f.key]);
    if (!w && !f.optional) out[f.key] = f.label + ' is needed.';
    else if (w.length > PRD_MAX.word) out[f.key] = 'Keep the ' + f.label.toLowerCase() + ' to ' + PRD_MAX.word + ' characters.';
  });
  var vehicle = prdText(d.vehicle);
  if (!vehicle) out.vehicle = 'Vehicle is needed: ' + PRD_VEHICLES_SAID + '.';
  else if (!prdVehicle(vehicle) && ['UCITS', 'ICAV'].indexOf(vehicle.toUpperCase()) === -1) {
    out.vehicle = 'The vehicle ' + vehicle + ' is not one of ' + PRD_VEHICLES_SAID + '.';
  }
  if (d.category && ctx.categories && ctx.categories.indexOf(d.category) === -1) {
    out.category = 'The category ' + d.category + ' is not one the sleeves are built for.';
  }
  /* an SMA's mandates each name theirs (D263), checked with the classes */
  if (!prdIsSma(d)) {
    if (!d.feeGroup) out.feeGroup = 'Choose a fee group: it is how the fee card prices the product.';
    else if ((ctx.feeGroups || []).indexOf(d.feeGroup) === -1) {
      out.feeGroup = 'The fee group ' + d.feeGroup + ' is not on the fee card.';
    }
  }
  prdClassProblems(d, ctx, out);
  prdListingProblems(d, ctx, out);
  return out;
}
/* the share classes' problems (D218), into *out*: the server's checks in
   miniature - an ISIN's shape, one class an ISIN and one product's, a
   letter only on a fund's but an ETF's (D232), the hedging a percentage (D224), a fully
   hedged class's exposure its class currency, the codes and the lists, and none
   of a fund's boxes on an SMA */
function prdClassProblems(d, ctx, out) {
  var classes = d.classes || [], sma = prdIsSma(d), mf = prdHasLetters(d);
  var held = (ctx && ctx.held) || {}, isins = {}, kinds = {};
  var many = classes.length > 1;
  if (!classes.length) { out.listings = 'A product has at least one share class: its cost and the rest.'; return; }
  classes.forEach(function (c, i) {
    var box = 'class' + i, n = i + 1, of = many ? (sma ? ' of mandate code ' : ' of class ') + n : '';
    var isin = prdText(c.isin).toUpperCase();
    if (isin && !sma) {
      if (!PRD_ISIN.test(isin)) out[box + 'isin'] = 'The ISIN' + of + ' is not one: two letters, nine letters or digits, then a check digit, such as IE00B4L5Y983.';
      else if (isins[isin] !== undefined) out[box + 'isin'] = 'Classes ' + (isins[isin] + 1) + ' and ' + n + ' have the same ISIN: one ISIN is one share class.';
      else if (held['isin:' + isin.toLowerCase()]) out[box + 'isin'] = 'The ISIN ' + isin + ' belongs to ' + held['isin:' + isin.toLowerCase()] + '. An ISIN is one product’s.';
      if (isins[isin] === undefined) isins[isin] = i;
    }
    if (prdText(c.className).length > PRD_MAX.className) out[box + 'className'] = 'Keep the name' + of + ' to ' + PRD_MAX.className + ' characters.';
    if (prdText(c.assetClass).length > PRD_MAX.word) out[box + 'assetClass'] = 'Keep the asset class' + of + ' to ' + PRD_MAX.word + ' characters.';
    if (sma) {
      /* each mandate names the fee group it is priced by (D263) */
      var group = prdText(c.feeGroup);
      if (!group) out[box + 'feeGroup'] = 'Choose the fee group' + of + ': each mandate names the one the fee card prices it by.';
      else if (((ctx && ctx.feeGroups) || []).indexOf(group) === -1) out[box + 'feeGroup'] = 'The fee group ' + group + of + ' is not on the fee card.';
    }
    var letter = prdText(c.shareClass);
    if (letter.length > PRD_MAX.shareClass) out[box + 'shareClass'] = 'Keep the share class' + of + ' to ' + PRD_MAX.shareClass + ' characters: the letter or letters the fund names it by, such as A or I.';
    else if (letter && !mf && !sma) out[box + 'shareClass'] = 'An ETF’s classes have no share class letter: take it off, or make the vehicle Mutual Fund, Index Fund, LP or Ltd.';
    if (prdText(c.income) && PRD_INCOMES.indexOf(prdText(c.income)) === -1) out[box + 'income'] = 'The income is ' + prdOr(PRD_INCOMES) + ', or blank.';
    /* the proportion hedged, 0 to 100% (D224) */
    var hedging = prdHedgeLevel(c.hedging);
    if (!sma && prdText(c.hedging).toLowerCase() === 'isg hedged') {
      out[box + 'hedging'] = 'ISG Hedged is a separate account\u2019s word for 50% hedged by ISG: give the hedging' + of + ' as a percentage and tick ISG.';
    } else if (hedging !== null && (isNaN(hedging) || hedging < 0 || hedging > PRD_FULLY_HEDGED)) {
      out[box + 'hedging'] = 'The hedging' + of + ' is the proportion hedged, a percentage from 0 to 100: 100 for fully hedged, 0 for unhedged, 50 for half, or blank.';
    }
    var ccy = prdText(c.classCurrency).toUpperCase();
    if (ccy && !/^[A-Z]{3}$/.test(ccy)) out[box + 'classCurrency'] = 'The class currency' + of + ' is a currency code of three letters, such as USD.';
    var exposure = prdText(c.exposureCurrency), hedgedTo = !sma && hedging === PRD_FULLY_HEDGED && /^[A-Z]{3}$/.test(ccy) ? ccy : '';
    if (!exposure && !hedgedTo) out[box + 'exposureCurrency'] = 'Exposure currency' + of + ' is needed.';
    else if (exposure.length > PRD_MAX.word) out[box + 'exposureCurrency'] = 'Keep the exposure currency' + of + ' to ' + PRD_MAX.word + ' characters.';
    else if (hedgedTo && exposure && exposure.toUpperCase() !== hedgedTo) {
      out[box + 'exposureCurrency'] = 'A class 100% hedged to ' + hedgedTo + ' gives ' + hedgedTo + ' exposure, not ' + exposure
        + ': leave it blank to fill it in, or give the class a lower hedging.';
    }
    var dom = prdText(c.domicile);
    if (dom.length > PRD_MAX.domicile) out[box + 'domicile'] = 'The domicile' + of + ' is a country: give its name, such as Ireland or Luxembourg.';
    if (prdText(c.ucits) && PRD_UK.indexOf(prdText(c.ucits)) === -1) out[box + 'ucits'] = 'UCITS compliant is Yes or No, or blank.';
    if (prdText(c.replication) && PRD_REPLICATIONS.indexOf(prdText(c.replication)) === -1) out[box + 'replication'] = 'The replication is ' + prdOr(PRD_REPLICATIONS) + ', or blank.';
    if (prdText(c.ukReporting) && PRD_UK.indexOf(prdText(c.ukReporting)) === -1) out[box + 'ukReporting'] = 'UK reporting is Yes or No, or blank.';
    [['productCost', 'Total expense ratio', true], ['distributionYield', 'Yield', false],
     ['minimumInvestment', 'Minimum investment', false]].forEach(function (f) {
      var p = prdFigureText(c[f[0]], f[0], f[1] + of, f[2]);
      if (p) out[box + f[0]] = p;
    });
    if (prdText(c.benchmark).length > PRD_MAX.benchmark) out[box + 'benchmark'] = 'Keep the benchmark' + of + ' to ' + PRD_MAX.benchmark + ' characters.';
    if (sma) {
      PRD_CLASS_FIELDS.forEach(function (f) {
        if (f.fund && prdText(c[f.key]) && !out[box + f.key]) out[box + f.key] = 'A separate account has no ' + prdLower(f.label) + ': take it off.';
      });
    }
    if (!(d.listings || []).some(function (l) { return l.cls === c.uid; })) {
      out[box] = 'Class ' + n + ' has no listing: add one, or take the class off.';
    } else if (!sma && !isin) {
      /* two classes without an ISIN that say the same are one (D218) */
      var key = prdClassKey(c);
      if (kinds[key] !== undefined) out[box] = 'Classes ' + (kinds[key] + 1) + ' and ' + n + ' are the same share class: give one an ISIN, or a value of its own.';
      else kinds[key] = i;
    }
  });
}
/* the listings' problems (D207, D218, D220, D225), into *out*: the lengths
   and shapes, none of a fund's boxes on an SMA, no two the same, and a
   CUSIP, a SEDOL, a RIC or a code another product holds */
function prdListingProblems(d, ctx, out) {
  var rows = d.listings || [], sma = prdIsSma(d), seen = {};
  var held = (ctx && ctx.held) || {}, flat = prdPayload(d).listings;
  if (!rows.length) { if (!out.listings) out.listings = 'A product has at least one listing: where and in what it is bought.'; return; }
  rows.forEach(function (l, i) {
    var box = 'listing' + i, n = i + 1, of = rows.length > 1 ? ' of listing ' + n : '';
    var code = prdText(l.code);
    [['cusip', 'CUSIP', PRD_CUSIP, 'letters and digits only, such as 037833100 or GS4471A'],
     ['sedol', 'SEDOL', PRD_SEDOL, 'six letters or digits and a check digit, such as B0YBKJ7'],
     ['ric', 'RIC', /^\S+$/, 'a code with no spaces, such as CSPX.L']].forEach(function (k) {
      var v = k[0] === 'ric' ? prdText(l.ric) : prdText(l[k[0]]).toUpperCase();
      if (!v || sma) return;
      if (PRD_MAX[k[0]] && v.length > PRD_MAX[k[0]]) out[box + k[0]] = 'Keep the ' + k[1] + of + ' to ' + PRD_MAX[k[0]] + ' characters.';
      else if (!k[2].test(v)) out[box + k[0]] = 'The ' + k[1] + of + ' is not one: ' + k[3] + '.';
      else if (held[k[0] + ':' + v.toLowerCase()]) out[box + k[0]] = 'The ' + k[1] + ' ' + v + ' belongs to ' + held[k[0] + ':' + v.toLowerCase()] + '. A ' + k[1] + ' is one product’s.';
    });
    var country = prdText(l.exchangeCountry);
    if (country.length > PRD_MAX.domicile && !sma) out[box + 'exchangeCountry'] = 'The exchange country' + of + ' is a country: give its name, such as United Kingdom or Germany.';
    if (code.length > PRD_MAX.code) out[box + 'code'] = 'Keep the mandate code' + of + ' to ' + PRD_MAX.code + ' characters.';
    else if (code && held['code:' + code.toLowerCase()]) {
      out[box + 'code'] = 'The mandate code ' + code + ' belongs to ' + held['code:' + code.toLowerCase()] + '. A code is one product’s.';
    }
    if (prdText(l.exchange).length > PRD_MAX.exchange) out[box + 'exchange'] = 'Keep the exchange' + of + ' to ' + PRD_MAX.exchange + ' characters, as you name it: LSE, Xetra.';
    if (prdText(l.issueCurrency).length > PRD_MAX.word) out[box + 'issueCurrency'] = 'Keep the issue currency' + of + ' to ' + PRD_MAX.word + ' characters.';
    if (sma) {
      PRD_PLACE_FIELDS.forEach(function (f) {
        if (f.fund && prdText(l[f.key]) && !out[box + f.key]) out[box + f.key] = 'A separate account has no ' + prdLower(f.label) + ': take it off.';
      });
    }
    if (!flat[i]) return;
    var key = prdListingKey(flat[i], sma), at = sma ? 'code' : 'issueCurrency';
    if (seen[key] !== undefined && !out[box + at]) {
      out[box + at] = 'Listings ' + (seen[key] + 1) + ' and ' + n + ' are the same listing. ' + (sma
        ? 'Give one its own issue currency, hedging or ISG tick.'
        : 'A share class is listed once on an exchange in a currency, so give one its own exchange or issue currency.');
    }
    if (seen[key] === undefined) seen[key] = i;
  });
}
/* the draft as the server reads it: words as words, figures as numbers,
   and its listings in their order (D218) - each class's in its class's
   place, with its class's values */
function prdPayload(d) {
  var out = {}, sma = prdIsSma(d);
  PRD_FIELDS.forEach(function (f) {
    out[f.key] = f.key === 'productId' ? String(d[f.key] || '').trim() : prdText(d[f.key]);
  });
  out.listings = [];
  (d.classes || []).forEach(function (c) {
    (d.listings || []).forEach(function (l) {
      if (l.cls !== c.uid) return;
      var row = {};
      PRD_CLASS_FIELDS.forEach(function (f) {
        row[f.key] = PRD_FIGURES[f.key] ? prdNumber(c[f.key], f.kind === 'pct') : prdText(c[f.key]);
      });
      PRD_PLACE_FIELDS.forEach(function (f) { row[f.key] = prdText(l[f.key]); });
      /* a mandate's own asset class, else the strategy's; a fund's
         listings the product's, as the server reads them (D230) */
      if (!row.assetClass || !sma) row.assetClass = out.assetClass;
      /* a mandate's own fee group; a fund's listings the product's (D263) */
      if (!sma) row.feeGroup = out.feeGroup;
      out.listings.push(row);
    });
  });
  /* an SMA carries its first mandate's fee group, as the server reads it (D263) */
  if (sma && out.listings.length) out.feeGroup = out.listings[0].feeGroup;
  return out;
}
/* one field's value as a history line shows it */
function prdShow(key, v) {
  if (v === null || v === undefined || v === '' || v === '—') return '—';
  if (key === 'minimumInvestment') return Number(v).toLocaleString('en-US', { maximumFractionDigits: 0 });
  if (key === 'productCost' || key === 'distributionYield') return String(parseFloat(Number(v).toPrecision(12)));
  if (key === 'hedging') return prdHedgingText({ hedging: v }) || '—';
  return String(v);
}
/* what a listing is called by (D220, D225): its ISIN, else its SEDOL,
   else its CUSIP, else its RIC, else its mandate code - an SMA mandate's
   only name. Mirrors _ident. */
function prdIdent(l) {
  return prdText(l.isin).toUpperCase() || prdText(l.sedol).toUpperCase() || prdText(l.cusip).toUpperCase()
    || prdText(l.ric) || prdText(l.code) || '—';
}
/* a listing as a person names it (D207): its code, ISIN, SEDOL or CUSIP,
   and where the product has another of that name what tells them apart -
   its issue currency, then its hedging, its income, its class, its
   exchange, its SEDOL, its CUSIP. Mirrors listingLabel. */
function prdListingLabel(l, all) {
  var ident = prdIdent(l);
  var peers = (all || [l]).filter(function (x) { return prdIdent(x) === ident; });
  if (peers.length <= 1) return ident;
  var bits = [ident];
  ['issueCurrency', 'hedging', 'income', 'shareClass', 'exchange', 'sedol', 'cusip', 'ric', 'code'].some(function (f) {
    var values = {};
    peers.forEach(function (p) { values[prdSaid(p, f)] = true; });
    if (Object.keys(values).length > 1 && prdSaid(l, f)) {
      bits.push(prdSaid(l, f));
      peers = peers.filter(function (p) { return prdSaid(p, f) === prdSaid(l, f); });
      return peers.length === 1;
    }
    return false;
  });
  return bits.join(' · ');
}
/* one listing as a history line shows it. Mirrors showListing. */
function prdShowListing(l, feeGroup) {
  var bits = (prdText(l.className) ? [prdText(l.className)] : [])
    .concat(['exchange', 'issueCurrency', 'hedging', 'income'].map(function (f) { return prdSaid(l, f); }).filter(Boolean));
  [['sedol', 'SEDOL'], ['cusip', 'CUSIP'], ['ric', 'RIC'], ['code', 'code']].forEach(function (f) {
    if (prdText(l[f[0]])) bits.push(f[1] + ' ' + prdText(l[f[0]]));
  });
  if (prdText(l.exchangeCountry)) bits.push('exchange in ' + prdText(l.exchangeCountry));
  if (prdText(l.shareClass)) bits.push('class ' + prdText(l.shareClass));
  [['exposureCurrency', 'exposure'], ['domicile', 'domicile'], ['replication', 'replication']]
    .forEach(function (f) { if (prdText(l[f[0]])) bits.push(f[1] + ' ' + prdText(l[f[0]])); });
  if (prdText(l.ucits)) bits.push('UCITS ' + prdText(l.ucits));
  if (prdText(l.ukReporting)) bits.push('UK reporting ' + prdText(l.ukReporting));
  [['productCost', 'cost'], ['distributionYield', 'yield'], ['minimumInvestment', 'min']].forEach(function (f) {
    var v = l[f[0]];
    if (typeof v === 'number' && !isNaN(v)) bits.push(f[1] + ' ' + prdShow(f[0], v));
  });
  if (prdText(l.benchmark)) bits.push('benchmark ' + prdText(l.benchmark));
  /* the fee group an SMA's mandate names (D263) */
  if (feeGroup && prdText(l.feeGroup)) bits.push('fee group ' + prdText(l.feeGroup));
  return bits.join(' · ') || '—';
}
/* listings in their order, in words: 'GEF-GBPH, then GEF-USD · GBP' */
function prdOrderWords(all) {
  return all.map(function (l) { return prdListingLabel(l, all); }).join(', then ') || '—';
}
/* whether the listings two versions share stand in another order, or
   another is now the first, the one a proposal holds (D214). Mirrors
   products._orderMoved. */
function prdOrderMoved(was, is, pairs) {
  var placed = pairs.slice().sort(function (x, y) { return was.indexOf(x[0]) - was.indexOf(y[0]); })
    .map(function (pair) { return is.indexOf(pair[1]); });
  var sorted = placed.slice().sort(function (x, y) { return x - y; });
  var held = pairs.filter(function (pair) { return pair[0] === was[0]; })[0];
  return placed.join() !== sorted.join() || (is.length > 0 && (!held || held[1] !== is[0]));
}
function prdSameValue(field, a, b) {
  if (PRD_FIGURES[field]) {
    var x = (a === null || a === undefined || a === '' || (typeof a === 'number' && isNaN(a))) ? null : Number(a);
    var y = (b === null || b === undefined || b === '' || (typeof b === 'number' && isNaN(b))) ? null : Number(b);
    if (x === null || y === null) return x === y;
    return Math.abs(x - y) <= 1e-12;
  }
  var p = prdText(a), q = prdText(b);
  if (field === 'isin' || field === 'cusip' || field === 'sedol') { p = p.toUpperCase(); q = q.toUpperCase(); }
  return p === q;
}
/* what saving the draft would move: [{key, label, before, after}] - the
   product's fields, then its listings matched by what makes each the one it
   is, then their order where it moved (D214). Mirrors products.changes. */
function prdChanges(before, d) {
  var now = prdPayload(d), out = [], smaNow = prdIsSma(d);
  PRD_FIELDS.forEach(function (f) {
    if (f.key === 'productId') return;
    /* an SMA's fee groups are its mandates', said with them below (D263) */
    if (f.key === 'feeGroup' && smaNow) return;
    var was = before ? before[f.key] : null;
    if (prdText(was) === now[f.key]) return;
    out.push({ key: f.key, label: f.label, before: prdShow(f.key, was), after: prdShow(f.key, now[f.key]) });
  });
  var was = prdListingsOf(before), is = now.listings;
  var one = was.length === 1 && is.length === 1, pairs = [], gone = [], left = is.map(function (_, j) { return j; });
  if (one) pairs = [[was[0], is[0]]];
  else {
    was.forEach(function (a) {
      var sma = prdIsSma(d);
      var hit = left.filter(function (j) { return prdListingKey(is[j], sma) === prdListingKey(a, sma); })[0];
      if (hit === undefined) { gone.push(a); return; }
      left.splice(left.indexOf(hit), 1);
      pairs.push([a, is[hit]]);
    });
  }
  var came = left.map(function (j) { return is[j]; });
  if (one) came = [];
  while (gone.length && came.length) pairs.push([gone.shift(), came.shift()]);
  pairs.forEach(function (pair) {
    var label = prdListingLabel(pair[1], is);
    PRD_LISTING_FIELDS.forEach(function (f) {
      var a = pair[0][f.key], b = pair[1][f.key];
      /* a fund's asset class is the product's, said once above; a mandate
         stored without one has the strategy's (D230) */
      if (f.key === 'assetClass') {
        if (!prdIsSma(d)) return;
        a = a || (before && before.assetClass); b = b || now.assetClass;
      }
      /* a fund's fee group is the product's, said once above; a mandate
         stored before it named one has the product's (D263) */
      if (f.key === 'feeGroup') {
        if (!smaNow) return;
        a = a || (before && before.feeGroup);
      }
      if (prdSameValue(f.key, a, b)) return;
      out.push({ key: one ? f.key : 'listing:' + label + ':' + f.key, label: one ? f.label : f.label + ' of ' + label,
                 before: prdShow(f.key, a), after: prdShow(f.key, b) });
    });
  });
  came.forEach(function (l) {
    var label = prdListingLabel(l, is);
    out.push({ key: 'listing+:' + label, label: 'Listing ' + label, before: '—', after: prdShowListing(l, smaNow) });
  });
  gone.forEach(function (l) {
    var label = prdListingLabel(l, was);
    out.push({ key: 'listing-:' + label, label: 'Listing ' + label, before: prdShowListing(l, smaNow), after: 'taken off' });
  });
  if (!one && prdOrderMoved(was, is, pairs)) {
    out.push({ key: 'order', label: 'Listing order', before: prdOrderWords(was), after: prdOrderWords(is) });
  }
  return out;
}
/* the short name of share class *c*, the *i*th (D218): its letter, its
   income and how much it is hedged, then its ISIN - or its place, for a
   class with none: 'I Acc · LU0000000011', 'Dist hedged · class 2' */
function prdClassName(c, i) {
  /* a class named by the fund goes by its name (D225) */
  if (prdText(c.className)) return prdText(c.className);
  var h = prdHedgeLevel(c.hedging);
  var words = [prdText(c.shareClass), PRD_INCOME_SHORT[prdText(c.income)] || '',
               h === PRD_FULLY_HEDGED ? 'hedged' : h > 0 ? h + '% hedged' : ''].filter(Boolean).join(' ');
  var isin = prdText(c.isin).toUpperCase();
  return (words ? words + ' · ' : '') + (isin || 'class ' + (i + 1));
}
/* the order of a product's listings that moves class *from* to *to*, its
   listings with it, or - *within* a class - moves its listing at *from* to
   *to* among that class's: the places now, in the order wanted; null for
   no move (D218) */
function prdClassOrder(listings, sma, from, to, within) {
  var groups = prdClassesOf(listings, sma);
  if (within === undefined || within === null) {
    if (from === to || from < 0 || to < 0 || from >= groups.length || to >= groups.length) return null;
    groups.splice(to, 0, groups.splice(from, 1)[0]);
  } else {
    var g = groups[within];
    if (!g || from === to || from < 0 || to < 0 || from >= g.at.length || to >= g.at.length) return null;
    g.at.splice(to, 0, g.at.splice(from, 1)[0]);
  }
  var order = [];
  groups.forEach(function (g2) { order = order.concat(g2.at); });
  return order;
}
/* the word in use a typed one is most likely a slip for: the same but for
   its capitals, or one or two letters off - or null */
function prdDistance(a, b) {
  if (Math.abs(a.length - b.length) > 2) return 3;
  var row = [], i, j;
  for (j = 0; j <= b.length; j += 1) row.push(j);
  for (i = 1; i <= a.length; i += 1) {
    var prev = row[0]; row[0] = i;
    for (j = 1; j <= b.length; j += 1) {
      var here = row[j];
      row[j] = Math.min(row[j] + 1, row[j - 1] + 1, prev + (a.charAt(i - 1) === b.charAt(j - 1) ? 0 : 1));
      prev = here;
    }
  }
  return row[b.length];
}
function prdNear(v, words) {
  var low = String(v || '').toLowerCase(), best = null, bestAt = 3;
  if (low.length < 3) return null;
  (words || []).forEach(function (w) {
    var d = prdDistance(low, w.toLowerCase());
    if (d < bestAt) { bestAt = d; best = w; }
  });
  return best;
}
/* which band of the Last edited facet a stamp falls in - disjoint, so a
   product stands in one */
var CAT_EDITED = ['Last 7 days', '8 to 30 days ago', '31 to 90 days ago', 'Over 90 days ago'];
function catEditedBucket(iso, now) {
  var t = Date.parse(iso || '');
  if (isNaN(t)) return CAT_EDITED[3];
  var days = (now - t) / 86400000;
  return days <= 7 ? CAT_EDITED[0] : days <= 30 ? CAT_EDITED[1] : days <= 90 ? CAT_EDITED[2] : CAT_EDITED[3];
}
/* product-editor-helpers-end */

/* fee-editor-helpers-begin
   The Fees tab's draft and its checks (D166), DOM-free for the suite. The
   draft is the card as the editor holds it: every rate the text in its box,
   and every tier and fee group with a key of its own that survives an edit -
   a renamed group is still the group it was, and a split tier's half is a
   tier of its own. These say what the server's check (feeCard.normalise)
   would, and what a save would change, in the words the history uses. */
function feeG(v) { return String(parseFloat(Number(v).toPrecision(6))); }
function feeName(v) { return String(v == null ? '' : v).replace(/\s+/g, ' ').trim(); }
/* a rate as the card reads: two places at least, as the step 2 viewer
   prints it, and a third or fourth when the card has one */
function feeShow(text) {
  var v = feeNum(text);
  if (v === null || isNaN(v)) return String(text == null ? '' : text);
  var places = (String(feeG(v)).split('.')[1] || '').length;
  return v.toFixed(Math.max(2, places));
}
function feeTierLabel(min, max) {
  var m = function (v) { return '$' + feeG(v / 1e6) + 'm'; };
  if (!(min > 0)) return max == null ? 'Every account size' : 'Under ' + m(max);
  if (max == null) return m(min) + ' and up';
  return m(min) + ' – ' + m(max);
}
/* a box left without a rate: a - (D185), where the row does not price the
   source */
function feeNone(text) { return /^[-\u2013\u2014]$/.test(String(text == null ? '' : text).trim()); }
/* a rate as it was, for the struck-out figure beside a changed box */
function feeOldText(old) { return old === null ? '-' : feeShow(old); }
/* whether a box moved from the rate it had on the card in force: *old* a
   rate, null for a box that had none, undefined for a box that is new */
function feeCellMoved(old, text) {
  if (old === undefined) return false;
  if (feeNone(text)) return old !== null;
  var v = feeNum(text);
  if (v === null || isNaN(v)) return false;
  return old === null || Math.abs(v - old) > 1e-9;
}
/* a rate as typed, null when blank, NaN when it is not a number */
function feeNum(text) {
  var t = String(text == null ? '' : text).trim();
  if (/%$/.test(t)) t = t.slice(0, -1).trim();
  if (t === '') return null;
  if (!/^[-+]?(\d+\.?\d*|\.\d+)$/.test(t)) return NaN;
  return parseFloat(t);
}
function feeClone(x) { return JSON.parse(JSON.stringify(x)); }
/* the stored card as the editor holds it; a level a row leaves out is a -
   in its box (D185) */
function feeDraftFrom(card, levels) {
  var d = { tiers: [], feeGroups: [], rates: {}, seq: 0 };
  card.tiers.forEach(function (t) { d.tiers.push({ key: t.id, min: t.min, max: t.max }); });
  card.feeGroups.forEach(function (g) { d.feeGroups.push({ key: 'g:' + g, name: g, from: g }); });
  Object.keys(card.rates).forEach(function (schedule) {
    d.rates[schedule] = {};
    Object.keys(card.rates[schedule]).forEach(function (row) {
      var key = row === '' ? '' : 'g:' + row, byTier = {};
      Object.keys(card.rates[schedule][row]).forEach(function (tier) {
        var held = card.rates[schedule][row][tier], out = {};
        (levels || Object.keys(held)).forEach(function (l) {
          out[l] = typeof held[l] === 'number' ? feeG(held[l]) : '-';
        });
        byTier[tier] = out;
      });
      d.rates[schedule][key] = byTier;
    });
  });
  return d;
}
/* the rows of the card, in order: a uniform schedule's one, then a grouped
   schedule's one per group */
function feeRowsOf(d, schedules) {
  var out = [];
  schedules.forEach(function (s) {
    if (!s.byGroup) { out.push({ schedule: s.id, key: '', name: '', label: s.id }); return; }
    d.feeGroups.forEach(function (g) {
      out.push({ schedule: s.id, key: g.key, name: feeName(g.name), label: s.id + ' · ' + (feeName(g.name) || 'new group') });
    });
  });
  return out;
}
function feeCellKey(schedule, rowKey, tierKey, level) { return [schedule, rowKey, tierKey, level].join('|'); }
function feeRateText(d, schedule, rowKey, tierKey, level) {
  var r = ((d.rates[schedule] || {})[rowKey] || {})[tierKey] || {};
  return r[level];
}
/* every problem with a draft: [{field, key?, message}], the key naming a
   cell ('schedule|row|tier|level'), a tier ('tier|key') or a group
   ('group|key'). ctx: { schedules, sources, points, levels, rateMax,
   groupMax, requiredSource }. A row may leave out every rate of a source
   but the required one - a - in each box - and none of one it gives (D185);
   a fee group may have no rates yet, a - in every box (D187). */
function feeProblems(d, ctx) {
  var out = [];
  if (!d.tiers.length) out.push({ field: 'tiers', message: 'The card needs at least one account-size tier.' });
  d.tiers.forEach(function (t, i) {
    var where = 'The tier from ' + (t.min > 0 ? '$' + feeG(t.min / 1e6) + 'm' : '$0');
    if (i === 0 && t.min !== 0) out.push({ field: 'tiers', key: 'tier|' + t.key, message: 'The lowest tier must start at $0, so every account size has a tier.' });
    if (t.max !== null && t.max !== undefined) {
      if (typeof t.max !== 'number' || !isFinite(t.max)) out.push({ field: 'tiers', key: 'tier|' + t.key, message: where + ' has an upper edge that is not an amount.' });
      else if (!(t.max > t.min)) out.push({ field: 'tiers', key: 'tier|' + t.key, message: where + ' has no room: its upper edge must be above its lower one.' });
    }
    if (i === d.tiers.length - 1 && t.max !== null && t.max !== undefined) {
      out.push({ field: 'tiers', key: 'tier|' + t.key, message: 'The highest tier must have no upper edge: it is the one every larger account falls in.' });
    }
  });
  if (!d.feeGroups.length) out.push({ field: 'feeGroups', message: 'The card needs at least one fee group.' });
  var seen = {};
  d.feeGroups.forEach(function (g) {
    var n = feeName(g.name);
    if (!n) out.push({ field: 'feeGroups', key: 'group|' + g.key, message: 'Every fee group needs a name.' });
    else if (n.length > ctx.groupMax) out.push({ field: 'feeGroups', key: 'group|' + g.key, message: 'Keep a fee group name to ' + ctx.groupMax + ' characters.' });
    else if (seen[n.toLowerCase()]) out.push({ field: 'feeGroups', key: 'group|' + g.key, message: 'There are two fee groups called ' + n + '.' });
    seen[n.toLowerCase()] = true;
  });
  feeRowsOf(d, ctx.schedules).forEach(function (row) {
    var left = {}, dashed = {};
    ctx.sources.forEach(function (source) {
      dashed[source] = d.tiers.every(function (t) {
        return ctx.points.every(function (p) { return feeNone(feeRateText(d, row.schedule, row.key, t.key, source + ' ' + p)); });
      });
    });
    var unrated = !!row.key && ctx.sources.every(function (source) { return dashed[source]; });
    ctx.sources.forEach(function (source) {
      left[source] = dashed[source] && (unrated || source !== ctx.requiredSource);
    });
    d.tiers.forEach(function (t) {
      var where = row.label + ' · ' + feeTierLabel(t.min, t.max), values = {};
      ctx.levels.forEach(function (level) {
        var key = feeCellKey(row.schedule, row.key, t.key, level);
        var source = level.slice(0, level.length - (level.split(' ').pop().length + 1));
        if (left[source]) return;
        var text = feeRateText(d, row.schedule, row.key, t.key, level), v = feeNum(text);
        if (feeNone(text)) {
          out.push({ field: 'rates', key: key, message: where + ' · ' + level + ' has no rate. '
            + (source === ctx.requiredSource
               ? (row.key ? 'Give its ' + source + ' rates, or none of its rates yet: a - in every box.'
                  : 'Every product is priced by this row: it has its ' + source + ' rates.')
               : 'Give every ' + source + ' rate on the row, or none: a - in each ' + source + ' box.') });
          return;
        }
        if (v === null || isNaN(v)) { out.push({ field: 'rates', key: key, message: where + ' · ' + level + ' has no rate.' }); return; }
        if (v < 0 || v >= ctx.rateMax) {
          out.push({ field: 'rates', key: key, message: where + ' · ' + level + ': ' + feeShow(v) + ' is not a rate. A rate is a percentage from 0 up to '
            + feeG(ctx.rateMax) + ': 0.45 means 0.45%.' });
          return;
        }
        values[level] = v;
      });
      ctx.sources.forEach(function (source) {
        for (var i = 0; i + 1 < ctx.points.length; i += 1) {
          var a = source + ' ' + ctx.points[i], b = source + ' ' + ctx.points[i + 1];
          if (values[a] !== undefined && values[b] !== undefined && values[a] > values[b]) {
            out.push({ field: 'rates', key: feeCellKey(row.schedule, row.key, t.key, a),
                       also: feeCellKey(row.schedule, row.key, t.key, b),
                       message: where + ' · ' + source + ': ' + ctx.points[i] + ' ' + feeShow(values[a]) + ' is above '
                         + ctx.points[i + 1] + ' ' + feeShow(values[b]) + '.' });
          }
        }
      });
    });
  });
  return out;
}
/* what saving the draft would change, as the history will say it: the
   tiers, the groups renamed, added and removed, then every rate that moved
   - compared by the tier's range, so a renumbered tier meets itself */
function feeChanges(card, d, ctx) {
  var lines = [], moved = [];
  var was = card.tiers.map(function (t) { return feeTierLabel(t.min, t.max); });
  var now = d.tiers.map(function (t) { return feeTierLabel(t.min, t.max); });
  if (was.join('|') !== now.join('|')) lines.push('Tiers: ' + was.join(' · ') + ' → ' + now.join(' · '));
  d.feeGroups.forEach(function (g) {
    if (g.from && feeName(g.name) !== g.from) lines.push('Renamed fee group ' + g.from + ' to ' + feeName(g.name));
  });
  d.feeGroups.forEach(function (g) { if (!g.from) lines.push('Added fee group ' + (feeName(g.name) || 'with no name yet')); });
  card.feeGroups.forEach(function (name) {
    if (!d.feeGroups.some(function (g) { return g.from === name; })) lines.push('Removed fee group ' + name);
  });
  var oldTier = {};
  card.tiers.forEach(function (t) { oldTier[feeTierLabel(t.min, t.max)] = t.id; });
  ctx.schedules.forEach(function (s) {
    var rows = s.byGroup
      ? d.feeGroups.filter(function (g) { return g.from; }).map(function (g) { return { old: g.from, key: g.key, name: feeName(g.name) }; })
      : [{ old: '', key: '', name: '' }];
    rows.forEach(function (row) {
      d.tiers.forEach(function (t) {
        var label = feeTierLabel(t.min, t.max), oldId = oldTier[label];
        if (!oldId) return;
        ctx.levels.forEach(function (level) {
          var held = ((card.rates[s.id] || {})[row.old] || {})[oldId];
          if (!held) return;
          /* a rate given or taken away reads from or to a - (D185) */
          var a = typeof held[level] === 'number' ? held[level] : null;
          var text = feeRateText(d, s.id, row.key, t.key, level);
          if (!feeCellMoved(a, text)) return;
          moved.push([s.id].concat(row.name ? [row.name] : []).concat([label, level]).join(' · ')
            + ' ' + feeOldText(a) + ' → ' + (feeNone(text) ? '-' : feeShow(text)));
        });
      });
    });
  });
  return { lines: lines.concat(moved), rates: moved.length, structure: lines.length };
}
/* the rate a cell had on the card in force, matched by the tier's range and
   the group it was, or undefined for a cell that is new */
function feeOldRate(card, d, schedule, rowKey, tierKey, level) {
  var t = d.tiers.filter(function (x) { return x.key === tierKey; })[0];
  if (!t) return undefined;
  var label = feeTierLabel(t.min, t.max), oldId = null;
  card.tiers.forEach(function (x) { if (feeTierLabel(x.min, x.max) === label) oldId = x.id; });
  if (!oldId) return undefined;
  var row = '';
  if (rowKey) {
    var g = d.feeGroups.filter(function (x) { return x.key === rowKey; })[0];
    if (!g || !g.from) return undefined;
    row = g.from;
  }
  var held = ((card.rates[schedule] || {})[row] || {})[oldId];
  /* null for a box the row had no rate in (D185) */
  return held ? (typeof held[level] === 'number' ? held[level] : null) : undefined;
}
/* split a tier at a round amount inside it; the new half copies its rates */
function feeSplitTier(d, i) {
  var t = d.tiers[i]; if (!t) return false;
  var cut = t.max == null ? (t.min > 0 ? t.min * 2 : 10000000) : (t.min + t.max) / 2;
  cut = Math.round(cut / 500000) * 500000;
  if (!(cut > t.min) || (t.max != null && !(cut < t.max))) return false;
  d.seq = (d.seq || 0) + 1;
  var key = 'n' + d.seq;
  d.tiers.splice(i + 1, 0, { key: key, min: cut, max: t.max });
  t.max = cut;
  Object.keys(d.rates).forEach(function (s) {
    Object.keys(d.rates[s]).forEach(function (row) { d.rates[s][row][key] = feeClone(d.rates[s][row][t.key] || {}); });
  });
  return true;
}
/* a tier takes the next one's range; the next one's rates go */
function feeMergeTier(d, i) {
  if (i < 0 || i + 1 >= d.tiers.length) return false;
  var gone = d.tiers[i + 1];
  d.tiers[i].max = gone.max;
  d.tiers.splice(i + 1, 1);
  Object.keys(d.rates).forEach(function (s) {
    Object.keys(d.rates[s]).forEach(function (row) { delete d.rates[s][row][gone.key]; });
  });
  return true;
}
/* the edge between tier i and the next, in dollars (NaN for a slip) */
function feeSetEdge(d, i, value) {
  if (i < 0 || i + 1 >= d.tiers.length) return false;
  d.tiers[i].max = value; d.tiers[i + 1].min = value;
  return true;
}
function feeAddGroup(d, name, likeKey, schedules, levels) {
  d.seq = (d.seq || 0) + 1;
  var key = 'n' + d.seq;
  d.feeGroups.push({ key: key, name: name, from: null });
  schedules.forEach(function (s) {
    if (!s.byGroup) return;
    d.rates[s.id] = d.rates[s.id] || {};
    var like = likeKey ? d.rates[s.id][likeKey] : null, byTier = {};
    d.tiers.forEach(function (t) {
      var out = {};
      /* without a group to copy, it starts with no rates yet: a - in every box (D187) */
      levels.forEach(function (l) { out[l] = like && like[t.key] ? like[t.key][l] : '-'; });
      byTier[t.key] = out;
    });
    d.rates[s.id][key] = byTier;
  });
  return key;
}
function feeRemoveGroup(d, key) {
  d.feeGroups = d.feeGroups.filter(function (g) { return g.key !== key; });
  Object.keys(d.rates).forEach(function (s) { delete d.rates[s][key]; });
}
/* the draft as the server reads it: {card: {tiers, feeGroups, rates}, renames} */
function feePayload(d, schedules, levels) {
  var card = { tiers: d.tiers.map(function (t) { return { id: t.key, min: t.min, max: t.max }; }),
               feeGroups: d.feeGroups.map(function (g) { return feeName(g.name); }), rates: {} };
  schedules.forEach(function (s) {
    card.rates[s.id] = {};
    var rows = s.byGroup ? d.feeGroups.map(function (g) { return { key: g.key, name: feeName(g.name) }; })
                         : [{ key: '', name: '' }];
    rows.forEach(function (row) {
      var byTier = {};
      d.tiers.forEach(function (t) {
        var out = {};
        levels.forEach(function (l) {
          var text = feeRateText(d, s.id, row.key, t.key, l);
          out[l] = feeNone(text) ? null : feeNum(text);
        });
        byTier[t.key] = out;
      });
      card.rates[s.id][row.name] = byTier;
    });
  });
  var renames = d.feeGroups.filter(function (g) { return g.from && feeName(g.name) !== g.from; })
    .map(function (g) { return [g.from, feeName(g.name)]; });
  return { card: card, renames: renames };
}
/* a block copied from a spreadsheet, as the clipboard carries it: a line a
   row, a tab between cells. The labels copied with it - header rows, a first
   column of tier names - are taken off; what is left must be all rates.
   {cells: [[text]]} or {error} */
function feeReadBlock(text) {
  var lines = String(text == null ? '' : text).replace(/\r\n?/g, '\n').split('\n');
  while (lines.length && lines[lines.length - 1].trim() === '') lines.pop();
  var rows = lines.map(function (l) { return l.split('\t').map(function (c) { return c.trim(); }); });
  /* a - is a box the row leaves without a rate (D185), and pastes as one */
  var isRate = function (c) { var v = feeNum(c); return feeNone(c) || (v !== null && !isNaN(v)); };
  while (rows.length && !rows[0].some(isRate)) rows.shift();
  var width = 0;
  rows.forEach(function (r) { width = Math.max(width, r.length); });
  rows = rows.map(function (r) { while (r.length < width) r.push(''); return r; });
  while (width && rows.every(function (r) { return !isRate(r[0]); })) {
    rows.forEach(function (r) { r.shift(); }); width -= 1;
  }
  while (width && rows.every(function (r) { return r[width - 1] === ''; })) {
    rows.forEach(function (r) { r.pop(); }); width -= 1;
  }
  if (!rows.length || !width) return { error: 'The clipboard holds no rates. Copy the block of rates in Excel, then paste.' };
  for (var i = 0; i < rows.length; i += 1) {
    for (var j = 0; j < width; j += 1) {
      if (feeNone(rows[i][j])) { rows[i][j] = '-'; continue; }
      var v = feeNum(rows[i][j]);
      var where = 'Row ' + (i + 1) + ', column ' + (j + 1) + ' of the block';
      if (v === null) return { error: where + ' is empty. Nothing was pasted.' };
      if (isNaN(v)) return { error: where + ' is ' + JSON.stringify(rows[i][j]) + ', not a rate. Nothing was pasted.' };
      rows[i][j] = feeG(v);
    }
  }
  return { cells: rows };
}
/* the block into one row of the card - one schedule's, or one group's - its
   rows the tiers and its columns the levels. A block the card's own shape
   fills the whole row wherever it was pasted; a smaller one starts at the
   box it was pasted into. {count, changed} or {error}, nothing written */
function feePasteBlock(d, schedule, rowKey, levels, cells, at) {
  var nt = d.tiers.length, nl = levels.length, h = cells.length, w = cells[0].length;
  var whole = h === nt && w === nl;
  var t0 = whole ? 0 : at.tier, l0 = whole ? 0 : at.level;
  if (t0 + h > nt || l0 + w > nl) {
    var shape = h + ' row' + (h === 1 ? '' : 's') + ' by ' + w + ' column' + (w === 1 ? '' : 's');
    if (h === nl && w === nt) {
      return { error: 'The block is ' + shape + ': its tiers run across. The card has the tiers down and the ' + nl
        + ' levels across - turn the block round in Excel (Paste Special, Transpose) and paste again.' };
    }
    return { error: 'The block is ' + shape + '; ' + (t0 || l0 ? 'from that box ' : '') + 'the card has room for '
      + (nt - t0) + ' by ' + (nl - l0) + '. Nothing was pasted.' };
  }
  d.rates[schedule] = d.rates[schedule] || {};
  var byTier = d.rates[schedule][rowKey] = d.rates[schedule][rowKey] || {}, changed = 0;
  cells.forEach(function (r, i) {
    var t = d.tiers[t0 + i], out = byTier[t.key] = byTier[t.key] || {};
    r.forEach(function (text, j) {
      var level = levels[l0 + j], was = feeNum(out[level]);
      var same = feeNone(text) ? feeNone(out[level])
        : (was !== null && !isNaN(was) && Math.abs(was - feeNum(text)) <= 1e-9);
      if (!same) changed += 1;
      out[level] = text;
    });
  });
  return { count: h * w, changed: changed, whole: whole };
}
/* fee-editor-helpers-end */

var catRowCache = null;
/* the open mandate, which a minimum above flags a line */
function catMandate() {
  var mandate = (typeof App.mandateSize === 'function') ? App.mandateSize() : null;
  return typeof mandate === 'number' ? mandate : null;
}
function catRows() {
  if (!catRowCache) {
    catRowCache = catEnrich(cat.withdrawn ? (repo.data.withdrawnProducts || []) : repo.data.products,
                            repo.data.sleeves, catMandate());
  }
  return catRowCache;
}
/* every listing's row (D300), made again whenever the products' are: the
   rows of the catalogue listed by listing, and where a pinned listing is
   found whatever the rows in view */
var catListingCache = null;          /* { from: the product rows, rows } */
function catListingLines() {
  var rows = catRows();
  if (!catListingCache || catListingCache.from !== rows) {
    catListingCache = { from: rows, rows: catListingRows(rows, catMandate()) };
  }
  return catListingCache.rows;
}
/* the rows the table lists: a product's line each, or a listing's each */
function catLines() { return cat.listings ? catListingLines() : catRows(); }
/* the row a pin names, or null where its product or listing has gone */
function catPinRow(pin) { return catPinnedRows([pin], catRows(), catListingLines())[0] || null; }
function catRow(productId) {
  return catRows().filter(function (r) { return r.p.productId === productId; })[0] || null;
}
function usedIn(productId) {
  /* the sleeves holding a product, for the side panel */
  var out = [];
  (repo.data.sleeves || []).forEach(function (s) {
    (s.products || []).forEach(function (r) {
      if (r.productId === productId) out.push({ id: s.id, variant: s.variant, variants: svTypes(s), category: s.category, name: s.name, weight: r.weight });
    });
  });
  return out;
}
function forgetJoins() { productIndex = null; catRowCache = null; }

/* ---- the draft ---------------------------------------------------------- */
function copyRules(rules) {
  return (rules || []).map(function (r) {
    var out = {};
    RULE_FIELDS.forEach(function (f) { out[f] = (r[f] || []).slice(); });
    return out;
  });
}
function draftFrom(entry) {
  return {
    id: entry.id, name: entry.name, note: entry.note || '',
    label: entry.label || '', rules: copyRules(entry.rules),
    products: entry.products.map(function (row) {
      return { productId: row.productId, weightPct: Math.round(row.weight * 10000) / 100,
               alternative: row.alternative || '' };
    })
  };
}
function newDraft(create, edition) {
  /* A creation draft carries the two things an existing sleeve already knows:
     which category it implements, and which books offer it. Both are fixed
     once it exists - a sleeve moved between them is a different sleeve - so
     they are only editable here (D61).

     An EDITION draft (D89) is the third kind: another edition of a name the
     library already has, in the same book and category. It starts as a copy
     of the name's fallback - the version the other portfolios keep - with the
     name locked, the label, note and rules its own to fill in (D158). */
  var draft = { id: null, name: '', note: '', label: '', rules: [], products: [] };
  if (edition) {
    var from = sleeveById(edition.ofId);
    /* under the types the name's edition is offered under (D179) */
    draft.edition = { ofId: edition.ofId, variant: from ? svHome(from) : repo.variant,
                      variants: from ? svTypes(from) : [repo.variant],
                      category: from ? from.category : repo.category };
    draft.name = from ? from.name : edition.name;
    /* the note is the edition's own, shown on its form - never copied unseen */
    draft.note = '';
    /* a copy of the fallback - the version every other portfolio keeps - and
       marked against it, whichever edition it was started from (D158) */
    var fb = from ? siblingsOf(draft).concat([from]).filter(function (s) { return s.fallback; })[0] : null;
    var src = fb || from;
    draft.sourceId = src ? src.id : null;
    /* what the fallback held when this started, so a kept draft can tell if it changed */
    draft.edition.fbSig = edProductsSig(src);
    draft.products = src ? src.products.map(function (row) {
      return { productId: row.productId, weightPct: Math.round(row.weight * 10000) / 100 };
    }) : [];
    /* the rules builder shows one rule to tick in */
    draft.rules = [neBlankRule()];
    return draft;
  }
  if (create) {
    /* the category in hand, or none: with none in hand the desk chooses it,
       on the form, rather than finding the first with room chosen for them;
       and only a type whose fixed category is not already full (D157) */
    draft.create = true;
    draft.category = create.category || null;
    var v = create.variant || null;
    draft.variants = v && (!draft.category || svRoomIn(v, draft.category)) ? [v] : [];
    if (!draft.variants.length && draft.category) {
      var room = repo.data.variants.filter(function (x) { return svRoomIn(x, draft.category); });
      if (room.length === 1) draft.variants = room;
    }
    /* blank, or a copy of a sleeve already in the library (D157) */
    draft.startFrom = ncStartDefault();
    draft.sourceId = null;
  }
  return draft;
}
/* Where a draft lives - its own type and category, read from the draft,
   never from whatever the view happens to be showing (D156): the editor's
   checks for a fixed category, sibling editions and the applicability count
   all depend on it. */
function draftVariant(d) {
  if (!d) return repo.variant;
  if (d.edition) return d.edition.variant;
  if (d.create) return (d.variants || [])[0] || repo.variant;
  var e = d.id ? sleeveById(d.id) : null;
  return e ? svHome(e) : repo.variant;
}
/* every type it is offered under (D179): a shared sleeve meets the sleeves
   of each of them */
function draftVariants(d) {
  if (!d) return [repo.variant];
  if (d.edition) return d.edition.variants || [d.edition.variant];
  if (d.create) return (d.variants || []).length ? d.variants : [repo.variant];
  var e = d.id ? sleeveById(d.id) : null;
  return e ? svTypes(e) : [repo.variant];
}
/* what an edition's rules may name: the custodians only for a sleeve
   offered under a type that asks for one, PMG ESG (D195) - under any other
   a scenario has none, so a rule naming one would never be served */
function ruleVocabFor(d) {
  var vocab = (repo.data && repo.data.ruleVocabulary) || {};
  var asks = (repo.data && repo.data.custodyTypes) || [];
  if (draftVariants(d).some(function (t) { return asks.indexOf(t) !== -1; })) return vocab;
  return Object.assign({}, vocab, { entity: [] });
}
function draftCategory(d) {
  if (!d) return repo.category;
  if (d.edition) return d.edition.category || repo.category;
  if (d.create) return d.category;
  var e = d.id ? sleeveById(d.id) : null;
  return e ? e.category : repo.category;
}
/* dirty means the draft says something it did not when it was loaded */
function markDirty() {
  repo.dirty = !!repo.draft && svDraftSig(repo.draft) !== repo.draftStart
    /* a new sleeve is worth asking about once it has a name, a note or a
       product - choosing where it goes is not yet work to lose (D157) */
    && (!repo.draft.create || !!(repo.draft.name.trim() || repo.draft.note.trim() || repo.draft.products.length));
}
/* Renaming a sleeve renames it under its own types only - every type a
   shared one is offered under (D179); the sleeves of the old name under the
   others keep it, and are no longer the same sleeve (D156 QA 15). Said
   before the save, not discovered after. */
function renameWarning() {
  var d = repo.draft; if (!d || !d.id) return '';
  var e = sleeveById(d.id); if (!e || d.name.trim() === e.name) return '';
  var others = (e.offeredUnder || []).filter(function (v) { return !svUnder(e, v); });
  if (!others.length) return '';
  return 'Renaming changes the name under ' + svJoinAnd(svTypes(e)) + ' only. The sleeves called ' + e.name + ' under '
    + others.join(', ') + ' keep their name and stop being offered as the same sleeve.';
}
/* The name holds a sleeve's editions together (D89), so one edition is never
   renamed alone: this renames every edition of it at once (D313), each saved
   as a rename with its products, rules and label kept. */
function svRenameAllHtml(n) {
  var ra = repo.renameAll; if (!ra) return '';
  var dis = ra.saving ? ' disabled' : '';
  return '<div class="repo-fld sv-renameall" role="group" aria-labelledby="svRenameAllL">'
    + '<label id="svRenameAllL" for="svRenameAllTo">New name for all ' + n + ' editions</label>'
    + '<input type="text" id="svRenameAllTo" maxlength="80" value="' + esc(ra.to) + '"' + dis
    + (ra.error ? ' aria-invalid="true" aria-describedby="svRenameAllErr"' : '') + '>'
    + '<button type="button" class="btn btn-primary" data-svrenamego' + dis + '>' + (ra.saving ? 'Renaming…' : 'Rename') + '</button>'
    + '<button type="button" class="btn" data-svrenamecancel' + dis + '>Cancel</button>'
    + (ra.error ? '<p class="md-err" id="svRenameAllErr" role="alert">' + esc(ra.error) + '</p>' : '')
    + '<p class="sv-hint">Each edition keeps its products, rules and label, and its history records the rename. '
    + 'A scenario that chose the sleeve by its old name chooses it again; delivered proposals keep the old name.</p></div>';
}
async function svRenameAll() {
  var d = repo.draft, ra = repo.renameAll; if (!d || !d.id || !ra || ra.saving) return;
  var to = svNormName(ra.to);
  if (!to) { ra.error = 'Give the sleeve a name.'; sv.focus = '#svRenameAllTo'; render(); return; }
  if (to === d.name) { ra.error = 'That is the name it has.'; sv.focus = '#svRenameAllTo'; render(); return; }
  ra.saving = true; ra.error = null; render();
  var r = null;
  try {
    r = await api('POST', '/scenario/repository/sleeves/' + d.id + '/rename',
                  typeof d.base === 'number' ? { name: to, base: d.base } : { name: to });
  } catch (err) { ra.saving = false; ra.error = err.message; sv.focus = '#svRenameAllTo'; render(); return; }
  if (!r) { ra.saving = false; render(); return; }
  if (!r.ok) {
    ra.saving = false;
    ra.error = r.body.error || ('Could not rename it (' + r.status + ')');
    sv.focus = '#svRenameAllTo'; render(); return;
  }
  /* every edition was saved, and each archived the version it replaced:
     the library is read again, and the sleeve opened under its new name */
  var id = d.id, n = (r.body.sleeves || []).length;
  repo.renameAll = null;
  forgetLibrary(repo.category);
  if (act.loaded) act.loaded = false;
  repo.pending = { variant: repo.variant, category: repo.category };
  await loadRepository();
  if (sleeveById(id)) { loadDraft(id); sv.focus = sv.mode === 'table' ? '#svDrawerTitle' : '#svTitle'; render(); }
  App.announce('polite', 'Renamed ' + to + ': ' + n + ' editions.');
}

/* the rules as the server takes them: only the fields with something ticked */
function cleanRules(rules) {
  return (rules || []).map(function (r) {
    var out = {};
    RULE_FIELDS.forEach(function (f) { if ((r[f] || []).length) out[f] = r[f].slice(); });
    return out;
  });
}
function ruleIsEmpty(r) {
  return !RULE_FIELDS.some(function (f) { return (r[f] || []).length; });
}
function describeRules(rules) {
  return (rules || []).map(function (r) {
    return RULE_FIELDS.filter(function (f) { return (r[f] || []).length; })
      .map(function (f) {
        var names = f === 'entity' ? r[f].map(function (v) { return edValueLabel('entity', v, repo.data && repo.data.ruleLabels); }) : r[f];
        return RULE_LABELS[f].toLowerCase() + ' ' + names.join(' | ');
      }).join('; ');
  }).join('  OR  ');
}
/* the live editions of one name in one book and category, the draft's own
   siblings: what its label and rules must not collide with */
function siblingsOf(d) {
  var variants = draftVariants(d);
  var category = draftCategory(d);
  return (repo.data && repo.data.sleeves || []).filter(function (s) {
    return s.category === category && variants.some(function (v) { return svUnder(s, v); })
      && s.name.trim().toLowerCase() === (d.name || '').trim().toLowerCase() && s.id !== d.id;
  });
}
function total() {
  return repo.draft.products.reduce(function (sum, r) {
    return sum + (isFinite(r.weightPct) ? r.weightPct : 0);
  }, 0);
}
/* The client's reading of the server's rules, so Save waits until the draft
   could be accepted. The server still decides. */
function draftProblems() {
  var d = repo.draft, out = [];
  /* a new sleeve is judged by its own form, field by field (D157) */
  if (d.create) return ncProblems(d).map(function (p) { return p.m; });
  if (d.edition) return neProblems(d).map(function (p) { return p.m; });
  if (!d.name.trim()) out.push('Give the sleeve a name.');
  if (d.create && !(d.variants || []).length) out.push('Choose at least one implementation type.');
  if (d.create && !d.category) out.push('Choose a category.');
  /* the edition (D89): a label goes with rules and rules with a label; a
     rule ticks something; one fallback per name; one label per name */
  var rules = d.rules || [];
  if (rules.length && !d.label.trim()) out.push('Give the edition a label, such as "GBP" or "GBP ex-Alts".');
  if (d.label.trim() && !rules.length) out.push('Add at least one rule, or clear the label to make this the fallback.');
  if (rules.some(ruleIsEmpty)) out.push('Every rule needs at least one value ticked.');
  var sibs = siblingsOf(d);
  if (!rules.length && sibs.some(function (s) { return s.fallback; })) {
    out.push((d.edition ? 'This name' : d.name.trim()) + ' already has a fallback edition; give this one rules and a label.');
  }
  if (d.label.trim() && sibs.some(function (s) { return (s.label || '').toLowerCase() === d.label.trim().toLowerCase(); })) {
    out.push('An edition labelled ' + d.label.trim() + ' already exists for this name.');
  }
  if (!d.products.length) out.push('Add at least one product.');
  if (d.products.some(function (r) { return !r.productId; })) out.push('Every row needs a product.');
  var badWeight = d.products.filter(function (r) { return r.weightText != null && String(r.weightText).trim() !== '' && !isFinite(r.weightPct); })[0];
  if (badWeight) out.push('“' + String(badWeight.weightText).trim() + '” is not a plain number: write a weight like 12.5.');
  if (d.products.some(function (r) { return !(r.weightPct > 0); })) out.push('Every product needs a weight above zero.');
  if (d.products.length && !svWeightsOk(total())) {
    out.push('Weights sum to ' + svTotalText(total()) + '%; a sleeve must sum to exactly 100%.');
  }
  /* the server counts the rules' overlap with the name's other editions;
     a draft it says collides cannot be saved, so Save says why (D156 QA 11) */
  var pv = repo.preview;
  if (pv && pv.overlaps && pv.overlaps.length && (d.rules || []).some(function (r) { return !ruleIsEmpty(r); })) {
    out.push('Its rules overlap the ' + pv.overlaps.map(function (o) { return o.label; }).join(' and ')
      + ' edition' + (pv.overlaps.length === 1 ? '' : 's') + '; narrow them so each portfolio gets exactly one edition.');
  }
  return out;
}

/* ---- opening, loading, closing ----------------------------------------- */
function catHash() {
  var q = new URLSearchParams();
  if (cat.query.trim()) q.set('q', cat.query.trim());
  Object.keys(cat.filters).forEach(function (f) {
    if (cat.filters[f] && cat.filters[f].length) q.set('f.' + f, cat.filters[f].join('|'));
  });
  catWhereParams(cat.where).forEach(function (kv) { q.set(kv[0], kv[1]); });   /* the columns' own (D301) */
  if (!cat.sort) q.set('sort', 'none');
  else if (!(cat.sort.key === 'productCost' && cat.sort.dir === 'asc')) q.set('sort', cat.sort.key + ':' + cat.sort.dir);
  /* the columns away, where they are not the ones away to start with: '-' for none */
  if (!catSameColumns(cat.hidden, catHiddenAtStart(cat.listings, CAT_HIDDEN))) q.set('hide', cat.hidden.join(',') || '-');
  if (cat.density !== 'dense') q.set('d', cat.density);
  if (cat.listings) q.set('group', 'listings');            /* listed by listing (D300) */
  else if (!cat.group) q.set('group', 'flat');
  else if (cat.folded.length) q.set('fold', cat.folded.join('|'));
  if (cat.pins.length) q.set('pins', cat.pins.join(','));
  if (cat.compare) q.set('cmp', '1');
  var str = q.toString();
  return '#catalogue' + (str ? '?' + str : '');
}
function catFromHash(hash) {
  /* the reverse: a shared or bookmarked link restores the view it named */
  var at = hash.indexOf('?'); if (at === -1) return;
  var q = new URLSearchParams(hash.slice(at + 1));
  cat.query = q.get('q') || '';
  cat.filters = {};
  q.forEach(function (v, k) { if (k.indexOf('f.') === 0 && v) cat.filters[k.slice(2)] = v.split('|'); });
  var pairs = []; q.forEach(function (v, k) { pairs.push([k, v]); });
  cat.where = catWhereFrom(pairs);
  var sort = q.get('sort');
  var known = function (key) { return CAT_COLUMNS.some(function (c) { return c.key === key; }); };
  cat.sort = { key: 'productCost', dir: 'asc' };
  if (sort === 'none') cat.sort = null;
  /* a link saved before D114 may sort by a column that is gone (all-in,
     management): it falls back to the default rather than to nothing */
  else if (sort && sort.indexOf(':') !== -1 && known(sort.split(':')[0])) {
    cat.sort = { key: sort.split(':')[0], dir: sort.split(':')[1] === 'desc' ? 'desc' : 'asc' };
  }
  /* the columns the link names, else the ones its rows start with (D300) */
  cat.hidden = q.has('hide') ? (q.get('hide') || '').split(',').filter(known)
    : catHiddenAtStart(q.get('group') === 'listings', CAT_HIDDEN);
  cat.density = q.get('d') === 'comfortable' ? 'comfortable' : 'dense';
  cat.group = q.get('group') !== 'flat';          /* banded unless the link says flat (D114) */
  cat.listings = q.get('group') === 'listings';   /* or listed by listing, flat (D300) */
  if (cat.listings) cat.group = false;
  cat.folded = cat.group ? (q.get('fold') || '').split('|').filter(Boolean) : [];
  cat.pins = (q.get('pins') || '').split(',').filter(Boolean);
  cat.compare = q.get('cmp') === '1';
  catLetGoHidden();
}
function arcHash() {
  var q = new URLSearchParams();
  if (arc.query.trim()) q.set('q', arc.query.trim());
  Object.keys(arc.filters).forEach(function (f) { if (arc.filters[f]) q.set('f.' + f, arc.filters[f]); });
  if (!(arc.sort.key === 'archivedAt' && arc.sort.dir === 'desc')) q.set('sort', arc.sort.key + ':' + arc.sort.dir);
  if (arc.detail != null) q.set('open', String(arc.detail));
  var str = q.toString();
  return '#archive' + (str ? '?' + str : '');
}
function arcFromHash(hash) {
  var at = hash.indexOf('?'); if (at === -1) return;
  var q = new URLSearchParams(hash.slice(at + 1));
  arc.query = q.get('q') || '';
  arc.filters = {};
  q.forEach(function (v, k) { if (k.indexOf('f.') === 0 && v) arc.filters[k.slice(2)] = v; });
  var sort = q.get('sort');
  if (sort && sort.indexOf(':') !== -1) arc.sort = { key: sort.split(':')[0], dir: sort.split(':')[1] === 'desc' ? 'desc' : 'asc' };
  var open = parseInt(q.get('open') || '', 10);
  arc.detail = isFinite(open) ? open : null;
}
function actHash() {
  var q = new URLSearchParams();
  if (act.query.trim()) q.set('q', act.query.trim());
  if (act.actions.length) q.set('a', act.actions.join(','));
  if (act.actor) q.set('who', act.actor);
  if (act.variant) q.set('book', act.variant);
  if (act.range !== '30d') q.set('range', act.range);
  var str = q.toString();
  return '#activity' + (str ? '?' + str : '');
}
function actFromHash(hash) {
  var at = hash.indexOf('?'); if (at === -1) return;
  var q = new URLSearchParams(hash.slice(at + 1));
  act.query = q.get('q') || '';
  act.actions = (q.get('a') || '').split(',').filter(function (a) { return ACT_ACTIONS.indexOf(a) !== -1; });
  act.actor = q.get('who') || '';
  act.variant = q.get('book') || '';
  var range = q.get('range');
  act.range = ACT_RANGES.some(function (r) { return r[0] === range; }) ? range : '30d';
}
function regHash() {
  var q = new URLSearchParams();
  if (reg.query.trim()) q.set('q', reg.query.trim());
  if (reg.exportedBy) q.set('who', reg.exportedBy);
  if (reg.primaryPwa) q.set('pwa', reg.primaryPwa);
  if (reg.currency) q.set('ccy', reg.currency);
  if (reg.variant) q.set('book', reg.variant);
  if (reg.view !== 'recent') q.set('view', reg.view);
  if (reg.range !== '90d') q.set('range', reg.range);
  if (reg.detail) { q.set('open', reg.detail); if (reg.picture !== 'implemented') q.set('pic', reg.picture); }
  var str = q.toString();
  return '#proposals' + (str ? '?' + str : '');
}
function regFromHash(hash) {
  var at = hash.indexOf('?'); if (at === -1) return;
  var q = new URLSearchParams(hash.slice(at + 1));
  reg.query = q.get('q') || '';
  reg.exportedBy = q.get('who') || '';
  reg.primaryPwa = q.get('pwa') || '';
  reg.currency = q.get('ccy') || '';
  reg.variant = q.get('book') || '';
  var view = q.get('view');
  reg.view = REG_VIEWS.some(function (v) { return v[0] === view; }) ? view : 'recent';
  var range = q.get('range');
  reg.range = REG_RANGES.some(function (r) { return r[0] === range; }) ? range : '90d';
  reg.detail = q.get('open') || null;
  reg.picture = q.get('pic') === 'allocation' ? 'allocation' : 'implemented';
}
function hashFor(view) {
  if (view === 'catalogue') return catHash();
  if (view === 'archive') return arcHash();
  if (view === 'activity') return actHash();
  if (view === 'proposals') return regHash();
  if (view === 'uncalled') return '#uncalled';
  if (view === 'overlays') return '#overlays';
  if (view === 'fees') return '#fees';
  /* the notices (D199) */
  if (view === 'notices') return '#notices';
  /* the conditions (D264) */
  if (view === 'conditions') return '#conditions';
  /* the private markets minimums (D200) */
  if (view === 'minimums') return '#minimums';
  if (view === 'classOrder') return '#classOrder';
  if (view === 'types') return '#types';
  if (view === 'fxHedging') return '#fxHedging';
  /* the account opening lists (D203) */
  if (view === 'accountOpening') return ao.view === 'benchmarks' ? '#map-benchmarks' : '#account-opening';
  return '#repository';
}
/* The console's places (D212): Models and the four menus, in the order
   the work runs - build, propose, open the account, keep the record. An
   item is a view, or one of the Account Opening tab's lists. */
function repoNavGroups(d) {
  return [
    { label: 'Models', items: [{ view: 'sleeves', label: 'Sleeves' }, { view: 'types', label: 'Implementation Types' }] },
    { label: 'Products', items: [{ view: 'catalogue', label: 'Product Catalogue' }, { view: 'classOrder', label: 'Asset Class Order' },
                                 { view: 'fees', label: 'Fees' }, { view: 'conditions', label: 'Conditions' }] },
    { label: 'Proposals', items: [{ view: 'minimums', label: 'Private Market Minimums' },
                                  { view: 'uncalled', label: 'Uncalled Capital Allocation' },
                                  { view: 'overlays', label: 'Overlay Funding' }, { view: 'notices', label: 'Notices' },
                                 { view: 'fxHedging', label: 'FX Hedging' }] },
    { label: 'Account Opening', items: [{ view: 'accountOpening', sub: 'restrictions', label: 'Investment Restrictions' },
                                        { view: 'accountOpening', sub: 'codes', label: 'Mandate Codes' },
                                        { view: 'accountOpening', sub: 'benchmarks', label: 'MAP Benchmarks' }] },
    { label: 'Records', items: [{ view: 'proposals', label: 'Proposal Register', count: d && d.register ? d.register.proposals : 0 },
                                { view: 'archive', label: 'Archive', count: d ? archivedSleeves().length : 0 },
                                { view: 'activity', label: 'Activity' }] }
  ];
}
function repoNavOn(item) {
  var view = ['catalogue', 'classOrder', 'types', 'fxHedging', 'fees', 'notices', 'conditions', 'minimums', 'accountOpening', 'archive', 'activity', 'proposals', 'uncalled', 'overlays']
    .indexOf(repo.view) !== -1 ? repo.view : 'sleeves';
  return item.view === view && (!item.sub || ao.view === item.sub);
}
function repoNavAttrs(item) {
  return item.sub ? ' data-repogo="' + item.view + '|' + item.sub + '"' : ' data-repoview="' + item.view + '"';
}
function repoNavHtml(d) {
  return repoNavGroups(d).map(function (g) {
    var on = g.items.filter(repoNavOn)[0];
    var id = on ? ' id="repotab-' + on.view + '"' : '';
    if (g.items.length === 1) {
      var it = g.items[0];
      return '<div class="rn-grp' + (on ? ' on' : '') + '"><button type="button" class="rn-btn"' + id + repoNavAttrs(it)
        + (on ? ' aria-current="page"' : '') + '>' + esc(it.label) + '</button></div>';
    }
    return '<div class="rn-grp' + (on ? ' on' : '') + (repo.navShut === g.label ? ' shut' : '') + '" data-rngrp="' + esc(g.label) + '">'
      + '<button type="button" class="rn-btn" aria-haspopup="true"' + id + ' data-rnopen>' + esc(g.label)
      + (on ? '<span class="rn-cur"> · ' + esc(on.label) + (on.count ? ' <span class="n">' + on.count + '</span>' : '') + '</span>' : '')
      + '<span class="rn-car" aria-hidden="true">▾</span></button>'
      + '<div class="rn-menu"><div class="rn-list" role="menu" aria-label="' + esc(g.label) + '">'
      + g.items.map(function (it) {
          var here = repoNavOn(it);
          return '<button type="button" role="menuitem" class="rn-item"' + repoNavAttrs(it) + (here ? ' aria-current="page"' : '') + '>'
            + esc(it.label) + (it.count ? '<span class="n">' + it.count + '</span>' : '') + '</button>';
        }).join('') + '</div></div></div>';
  }).join('');
}
/* to one of the Account Opening tab's lists, from the menu (D212) */
function repoGo(view, sub) {
  if (view === 'accountOpening' && sub) ao.view = sub;
  if (repo.view !== view) { switchView(view); syncHash(); return; }
  if (ao.view === 'codes' && !aoc.loaded) loadMandateCodes();
  if (ao.view === 'benchmarks' && !pbm.loaded) loadBenchmarks();
  render(); syncHash();
}
/* a menu chosen from stays shut until the pointer leaves it, so the page
   it opened is not covered by the menu still under the pointer */
document.addEventListener('mouseover', function (e) {
  if (!repo.navShut) return;
  var g = e.target.closest && e.target.closest('.rn-grp.shut');
  if (g) return;
  repo.navShut = null;
  document.querySelectorAll('.rn-grp.shut').forEach(function (x) { x.classList.remove('shut'); });
});
/* the keyboard: Enter, Space or down opens a menu at its first item, up
   and down move in it, Escape shuts it and goes back to its button; focus
   leaving a menu shuts it. Focus alone never opens one - the console puts
   it on the page's button as it opens. */
document.addEventListener('click', function (e) {
  /* a tap or click anywhere else shuts an opened menu */
  if (e.target.closest && e.target.closest('.rn-grp')) return;
  document.querySelectorAll('.rn-grp.open').forEach(function (x) { x.classList.remove('open'); });
}, true);
document.addEventListener('focusout', function (e) {
  var grp = e.target.closest && e.target.closest('.rn-grp.open');
  if (grp && !(e.relatedTarget && grp.contains(e.relatedTarget))) grp.classList.remove('open');
});
document.addEventListener('keydown', function (e) {
  var grp = e.target.closest && e.target.closest('.rn-grp');
  if (!grp || !repo.open) return;
  var items = Array.prototype.slice.call(grp.querySelectorAll('.rn-item'));
  if (!items.length) return;
  var at = items.indexOf(e.target);
  if (e.key === 'Escape') {
    e.preventDefault(); e.stopPropagation();
    grp.classList.remove('open'); grp.classList.add('shut'); repo.navShut = grp.dataset.rngrp;
    grp.querySelector('.rn-btn').focus();
  } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    grp.classList.remove('shut'); repo.navShut = null; grp.classList.add('open');
    var next = at === -1 ? (e.key === 'ArrowDown' ? 0 : items.length - 1)
      : (at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length;
    items[next].focus();
  }
}, true);

function syncHash() {
  if (!repo.open) return;
  try { window.history.replaceState(null, '', hashFor(repo.view)); } catch (e) { /* file: */ }
}

function openRepository(trigger, view, at) {
  if (!canAdmin()) return;
  repo.open = true; repo.error = null; repo.trigger = trigger || document.activeElement;
  repo.view = view === 'marketing' ? 'notices' : view;
  repo.view = ['catalogue', 'classOrder', 'types', 'fxHedging', 'fees', 'notices', 'conditions', 'minimums', 'accountOpening', 'archive', 'activity', 'proposals', 'uncalled', 'overlays'].indexOf(repo.view) !== -1 ? repo.view : 'sleeves';
  /* where to land, when the caller knows: the sleeve tier's shortcut opens on
     the implementation type the proposal is already using (D62) */
  repo.pending = at || null;
  sv.level = 0; sv.drawer = false; sv.compare = false; sv.sel = []; sv.editing = false; sv.focus = null; sv.lastPlace = null;
  sv.fv = at && at.variant ? at.variant : ''; sv.fc = '';
  render();
  loadRepository();
  /* opened straight onto a tab that keeps a history */
  if (repo.view === 'notices' && !ntc.history) loadNoticesHistory();
  if (repo.view === 'conditions') loadQuestions();
  if (repo.view === 'minimums') loadMinimums();
  if (repo.view === 'accountOpening') loadRestrictions();
  if (repo.view === 'accountOpening' && ao.view === 'codes') loadMandateCodes();
  if (repo.view === 'accountOpening' && ao.view === 'benchmarks') loadBenchmarks();
}

function switchView(view) {
  if (view === repo.view) return;
  if (repo.dirty && repo.view === 'sleeves') { repo.leaving = { view: view }; render(); return; }
  /* an open product form, or a card being edited, keeps its changes (D165, D166) */
  if (repo.view === 'catalogue' && prdDirty()) { prd.leaving = true; render(); prdFocus('#prdSave'); return; }
  if (repo.view === 'fees' && feeDirty()) { fct.flash = 'Save or discard the changes to the card first.'; render(); return; }
  if (repo.view === 'notices' && ntcDirty()) { ntc.error = 'Save or cancel the changes to the notice first.'; render(); return; }
  if (repo.view === 'conditions' && qstDirty()) { qst.error = 'Save or cancel the changes to the condition first.'; render(); return; }
  if (repo.view === 'conditions') qstClose();
  /* changes to the minimums not confirmed are discarded on leaving the tab (D200) */
  if (repo.view === 'minimums' && view !== 'minimums') pmmForget();
  /* and so are changes to the restrictions (D203) */
  if (repo.view === 'accountOpening' && view !== 'accountOpening') { aorForget(); aocForget(); pbmForget(); }
  if (repo.view === 'catalogue') { prdStop(); imp = null; }
  repo.view = view; cat.openChip = null; cat.detail = null; sv.product = null;
  repo.historyOpen = false; repo.history = null; repo.openRevision = null;
  render();
  if (view === 'activity' && !act.loaded) loadActivity(true);
  if (view === 'proposals') {
    if (!reg.loaded) loadRegister(true);
    if (reg.detail && !(reg.record && reg.record.proposalId === reg.detail)) loadProposal(reg.detail);
  }
  if (view === 'uncalled' && !fund.loaded) loadFunding();
  if (view === 'classOrder' && !aco.loaded) loadClassOrder();
  if (view === 'types' && !typ.loaded) loadTypes();
  if (view === 'fxHedging' && !fxh.loaded) loadFxHedging();
  if (view === 'overlays' && !ovl.loaded) loadOverlays();
  if (view === 'fees' && !fct.loaded) loadFeeCard();
  if (view === 'notices' && !ntc.history) loadNoticesHistory();
  if (view === 'conditions') loadQuestions();
  if (view === 'minimums' && !pmm.loaded) loadMinimums();
  if (view === 'accountOpening' && !aor.loaded) loadRestrictions();
  if (view === 'accountOpening' && ao.view === 'codes' && !aoc.loaded) loadMandateCodes();
  if (view === 'accountOpening' && ao.view === 'benchmarks' && !pbm.loaded) loadBenchmarks();
}

async function api(method, path, body) {
  var opts = { method: method, credentials: 'same-origin', headers: {} };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  var resp = await fetch(window.API_BASE + path, opts);
  var data = null;
  try { data = await resp.json(); } catch (e) { /* no body */ }
  if (resp.status === 401 && data && data.loginUrl) { window.location = data.loginUrl; return null; }
  return { ok: resp.ok, status: resp.status, body: data || {} };
}

async function loadRepository() {
  repo.busy = true; render();
  try {
    var r = await api('GET', '/scenario/repository');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the repository (' + r.status + ')'));
    repo.data = r.body; forgetJoins();
    chooseDefaults();
    sv.keptOffer = svReadKeptOffer();
    repo.error = null;
    if (repo.view === 'activity' && !act.loaded) loadActivity(true);
    if (repo.view === 'proposals') {
      if (!reg.loaded) loadRegister(true);
      if (reg.detail) loadProposal(reg.detail);
    }
    if (repo.view === 'uncalled') loadFunding();
    if (repo.view === 'classOrder') loadClassOrder();
    if (repo.view === 'types' && !typ.loaded) loadTypes();
    if (repo.view === 'fxHedging' && !fxh.loaded) loadFxHedging();
    if (repo.view === 'overlays') loadOverlays();
    if (repo.view === 'fees') loadFeeCard();
  } catch (err) { repo.error = err.message; }
  repo.busy = false;
  render();
  var first = document.querySelector('#repoDialog .repo-nav .rn-grp.on .rn-btn')
           || document.getElementById('repoclose');
  if (first) first.focus();
}

function chooseDefaults() {
  var d = repo.data;
  var want = repo.pending || {};
  repo.pending = null;
  var current = want.variant || (App.variant && App.variant());
  if (want.variant && d.variants.indexOf(want.variant) !== -1) {
    repo.variant = want.variant;
  } else if (d.variants.indexOf(repo.variant) === -1) {
    repo.variant = d.variants.indexOf(current) !== -1 ? current : d.variants[0];
  }
  if (want.category && d.categories.indexOf(want.category) !== -1) repo.category = want.category;
  if (d.categories.indexOf(repo.category) === -1) repo.category = d.categories[0];
  var offered = sleevesIn(repo.variant, repo.category);
  var keep = repo.sleeveId && offered.some(function (s) { return s.id === repo.sleeveId; });
  loadDraft(keep ? repo.sleeveId : (offered[0] ? offered[0].id : null));
}

function loadDraft(sleeveId, create, edition) {
  if (!sv.order || sv.order.id !== sleeveId) sv.order = null;
  var entry = sleeveId ? sleeveById(sleeveId) : null;
  repo.sleeveId = entry ? entry.id : null;
  repo.draft = entry ? draftFrom(entry) : newDraft(create, edition);
  /* the version this edit starts from, sent with the save (D156) */
  if (entry) repo.draft.base = entry.revisions;
  repo.draftStart = svDraftSig(repo.draft); repo.stale = null;
  repo.dirty = false; repo.fieldError = null; repo.picker = null;
  repo.savedAt = null; repo.edMenu = false; repo.renameAll = null;
  repo.kept = keptDraftFor(repo.draft);        /* a copy that outlived a reload (F1) */
  repo.confirmDelete = false; repo.leaving = null; repo.menu = null;
  sv.editing = false;                          /* a sleeve opens to be read (D156) */
  ncReset();                                   /* the New sleeve form's own state goes with any draft (D157) */
  if (sv.createdFrom && sv.createdFrom.ids.indexOf(repo.sleeveId) === -1) sv.createdFrom = null;
  if (sv.createdEdition && sv.createdEdition.id !== repo.sleeveId) sv.createdEdition = null;
  /* an existing edition already knows how many portfolios it names */
  repo.preview = entry && entry.rules && entry.rules.length ? { applies: entry.applies } : null;
  repo.previewStamp += 1;
}

function closeRepository(force) {
  if (repo.dirty && !force) { repo.leaving = { close: true }; repo.view = 'sleeves'; render(); return; }
  /* an unsaved overlay list asks first too (D155) */
  if (!force && ovlDirty()) {
    ovl.leaving = { close: true }; repo.view = 'overlays'; render(); ovlFocus('[data-ovl="leavekeep"]'); return;
  }
  /* and an open product form or a card being edited (D165, D166) */
  if (!force && prdDirty()) { prd.leaving = true; repo.view = 'catalogue'; render(); prdFocus('#prdSave'); return; }
  if (!force && feeDirty()) { fct.flash = 'Save or discard the changes to the card first.'; repo.view = 'fees'; render(); return; }
  prdStop(); imp = null; fct.draft = null; fct.review = null; cat.importSaid = '';
  ncReset();
  pmmForget();
  aorForget();
  aocForget();
  pbmForget();
  repo.open = false; repo.data = null; repo.draft = null; repo.dirty = false;
  repo.picker = null; repo.leaving = null; repo.confirmDelete = false; forgetJoins();
  cat.openChip = null; cat.detail = null; cat.compare = false;
  if (/^#(repository|catalogue|fees|notices|conditions|marketing|minimums|account-opening|archive|activity|proposals|uncalled|overlays)/.test(window.location.hash)) {
    try { window.history.replaceState(null, '', window.location.pathname + window.location.search); } catch (e) { /* file: */ }
  }
  render();
  if (repo.trigger && repo.trigger.focus) repo.trigger.focus();
  repo.trigger = null;
  if (App.afterRepository) App.afterRepository();
}

/* ---- moving between sleeves with unsaved changes ------------------------ */
/* A target's type: one the console knows, or - where it was read from a
   shared sleeve, whose variant is the words for its types (D179) - the
   sleeve's own home among them. */
function svTargetType(t) {
  if (!repo.data || repo.data.variants.indexOf(t.variant) !== -1) return t.variant;
  var s = t.to != null ? sleeveById(t.to) : (t.edition ? sleeveById(t.edition.ofId) : null);
  return s ? svHome(s) : repo.variant;
}
function goTo(target) {
  /* target: { to, variant, category, fresh } - the destination, applied at
     once when there is nothing unsaved, otherwise held until the admin says */
  if (repo.dirty) { repo.leaving = target; repo.view = 'sleeves'; render(); return; }
  applyTarget(target);
}
function applyTarget(t) {
  sv.product = null; sv.returnProd = null;
  if (t.view) {
    /* a move to another view, held back by an unsaved draft and now released:
       the changes were discarded, so the draft goes back to what is stored
       rather than travelling on with them (D156) */
    var gone = repo.draft;
    repo.dirty = false;
    if (gone) {
      if (gone.id && sleeveById(gone.id)) loadDraft(gone.id);
      else { repo.draft = null; if (sv.level === 2) sv.level = 1; sv.drawer = false; }
    }
    sv.editing = false;
    if (t.detail != null) arc.detail = t.detail;
    switchView(t.view);
    if (t.then) t.then();
    return;
  }
  /* the Sleeves view's own place (D156): what the move asked for, or - for
     a move that lands on a sleeve from elsewhere (a save, a revert, a
     restore, the feed, the catalogue) - that sleeve, open, with the table's
     filters following it and a search that would hide it cleared */
  var arriving = !t.sv && (t.to != null || t.fresh);
  if (t.sv) Object.keys(t.sv).forEach(function (k) { sv[k] = t.sv[k]; });
  else if (arriving) { if (sv.mode === 'table') sv.drawer = true; else sv.level = 2; }
  if (sv.drawer) sv.compare = false;
  if (t.to != null) {
    var landing = sleeveById(t.to);
    if (landing && arriving) {
      if (!svMatches(landing, repo.query)) repo.query = '';
      if (sv.mode === 'table') { var fol = svFollow({ fv: sv.fv, fc: sv.fc }, landing); sv.fv = fol.fv; sv.fc = fol.fc; sv.returnTo = landing.id; }
      else repo.query = '';
    }
  }
  if (!sv.focus) {
    if (t.fresh) sv.focus = '#repoName||#repoLabel||#repoNote';
    else if (t.to != null) sv.focus = sv.mode === 'table' ? '#svDrawerTitle' : '#svTitle';
  }
  if (t.variant) repo.variant = svTargetType(t);
  if (t.category) repo.category = t.category;
  repo.view = 'sleeves';
  /* the history belongs to the sleeve that was open, not to the next one */
  if (t.to == null || (repo.history && repo.history.sleeveId !== t.to)) {
    repo.historyOpen = false; repo.history = null; repo.openRevision = null;
  }
  try { window.history.replaceState(null, '', hashFor('sleeves')); } catch (e) { /* file: */ }
  if (t.fresh) { loadDraft(null, t.create ? { variant: t.noVariant ? null : (t.variant || repo.variant), category: t.category || null } : null, t.edition); }
  else if (t.to != null) { loadDraft(t.to); }
  else { repo.sleeveId = null; repo.dirty = false; chooseDefaults(); }
  if (t.fresh && t.edition) sv.focus = '#repoLabel';
  render();
  if (t.then) t.then();
}

/* From the feed to the thing it names: a live sleeve opens in the editor with
   that revision unfolded; an archived one opens in the Archive the same way.
   Either way the history drawer is open on arrival, because arriving from a
   revision and then hunting for it would be absurd. */
function openRevisionFrom(sleeveId, revisionNumber, archived) {
  var land = function () {
    repo.historyOpen = true; repo.openRevision = revisionNumber;
    if (!(repo.history && repo.history.sleeveId === sleeveId)) loadHistory(sleeveId);
    else render();
  };
  if (archived) {
    if (repo.dirty) { repo.leaving = { view: 'archive', detail: sleeveId, then: land }; render(); return; }
    arc.detail = sleeveId; switchView('archive'); land(); return;
  }
  var entry = sleeveById(sleeveId); if (!entry) return;
  goTo({ variant: svHome(entry), category: entry.category, to: sleeveId, then: land });
}

function resolveLeaving(discard) {
  var leaving = repo.leaving; repo.leaving = null;
  /* where the held move meant to put focus goes with it; keeping the edit
     puts focus back on the editing controls (D156) */
  sv.focus = discard ? sv.pending
    : (sv.editFocus ? sv.editFocus + '||' : '') + '[data-reposave]||[data-necreate]||[data-nccreate]||#repoName||#repoLabel||#repoNote';
  sv.pending = null;
  if (!discard || !leaving) { render(); return; }
  /* discarding means discarding: the copy kept against a reload goes with the
     changes, or reopening the sleeve would offer back what was just refused (F1) */
  repo.kept = null; forgetKeptDraft();
  if (leaving.close) { closeRepository(true); return; }
  repo.dirty = false;
  applyTarget(leaving);
}

/* ---- saving and deleting ----------------------------------------------- */
async function saveDraft() {
  if (draftProblems().length || repo.saving) return;
  var d = repo.draft;
  var payload = {
    name: svNormName(d.name), note: d.note.trim(),
    /* an edition sends its label as one name, and only the rules that name
       something - an empty rule is the builder's, not the edition's (D158) */
    label: d.edition ? svNormName(d.label) : d.label.trim(),
    rules: d.edition ? cleanRules(d.rules).filter(function (r) { return !ruleIsEmpty(r); }) : cleanRules(d.rules),
    products: d.products.map(function (r) {
      return { productId: r.productId, weight: Math.round(r.weightPct * 10000) / 1000000,
               alternative: r.alternative || '' };
    })
  };
  repo.saving = true; repo.fieldError = null; repo.error = null; render();
  try {
    var r;
    if (d.id) {
      if (typeof d.base === 'number') payload.base = d.base;
      r = await api('PUT', '/scenario/repository/sleeves/' + d.id, payload);
    } else if (d.edition) {
      r = await api('POST', '/scenario/repository/sleeves/' + d.edition.ofId + '/editions', payload);
    } else {
      payload.category = d.create ? d.category : repo.category;
      payload.variants = d.create ? d.variants : [repo.variant];
      r = await api('POST', '/scenario/repository/sleeves', payload);
    }
    if (!r) return;
    if (!r.ok) {
      /* someone else saved it since it was opened: say so, keep the edits on
         screen, and offer the reload rather than overwrite theirs (D156) */
      if (r.status === 409) repo.stale = r.body.error || 'Someone else saved this sleeve since you opened it.';
      else if (r.body.field) repo.fieldError = { field: r.body.field, message: r.body.error };
      else repo.error = r.body.error || ('Could not save (' + r.status + ')');
      var fieldAt = { name: '#repoName', label: '#repoLabel', note: '#repoNote', category: '#ncCats', variants: '#ncTypes', products: '#ncRows', weights: '#ncRows',
                      /* the New edition form's rules: the grid, or the first chip (D158 review) */
                      rules: d.edition ? (neMode() === 'grid' ? '.ne-cell.clash||[data-negcell][tabindex="0"]||#neWhoErr' : '[data-reporule]||#neWhoErr') : '#repoLabel' };
      sv.focus = (repo.fieldError && fieldAt[repo.fieldError.field] ? fieldAt[repo.fieldError.field] + '||' : '')
        + (repo.stale ? '[data-svreload]||' : '') + '[data-svstate]||[data-svcancel]||[data-nccreate]||[data-necreate]';
    } else {
      var madeAll = r.body.sleeves || [r.body.sleeve];
      var list = repo.data.sleeves;
      madeAll.forEach(function (saved) {
        var at = list.findIndex(function (s) { return s.id === saved.id; });
        if (at === -1) list.push(saved); else list[at] = saved;
      });
      var last = madeAll[madeAll.length - 1];
      list.forEach(function (s) {           /* offeredUnder is shared by name; refresh it */
        if (s.category === last.category && s.name === last.name) s.offeredUnder = last.offeredUnder;
      });
      catRowCache = null;                   /* the catalogue's joins read the same list */
      /* a save that changed a sleeve archived the version it replaced (D152) */
      madeAll.forEach(function (saved) {
        if (!saved.archivedVersion) return;
        repo.data.archived = [saved.archivedVersion].concat(archivedSleeves());
        if (repo.data.store) repo.data.store.archived = (repo.data.store.archived || 0) + 1;
        delete saved.archivedVersion;
      });
      if (repo.data.store) {
        /* every sleeve written appended one revision (D65) */
        repo.data.store.revisions = (repo.data.store.revisions || 0) + madeAll.length;
        if (!d.id) repo.data.store.sleeves = (repo.data.store.sleeves || 0) + madeAll.length;
      }
      /* land on the one in the book being looked at, if it is among them */
      var here = madeAll.filter(function (m) { return svUnder(m, repo.variant); })[0] || madeAll[0];
      /* a new sleeve copied from another says so on its page, for this visit:
         it is a separate sleeve from now on (D157) */
      var from = d.create ? ncSource(d) : null;
      repo.category = here.category; repo.variant = svHome(here);
      var trailOpen = repo.historyOpen && repo.history && repo.history.sleeveId === here.id;
      loadDraft(here.id);
      /* a new edition says so on its page, for this visit (D158) */
      if (d.edition) {
        var covAt = neHasKeys() ? neCov(d) : null;
        sv.createdEdition = { id: last.id, label: last.label, name: last.name, applies: last.applies,
                              keeps: covAt ? edKeepsWords(covAt.fallback, covAt.keeps.filter(function (k) { return k.n; }), !!neFallbackOf(last)) : '' };
      }
      if (d.create) sv.createdFrom = { ids: madeAll.map(function (m) { return m.id; }), made: last.name,
                                       under: svTypes(last), shared: !!last.shared,
                                       name: from ? from.name : (d.sourceName || null), variant: from ? from.variant : null };
      forgetLibrary(last.category);
      /* a trail left open across a save would be one revision behind, which is
         the one revision the person looking at it just made */
      if (trailOpen) { repo.historyOpen = true; repo.openRevision = null; loadHistory(here.id); }
      if (act.loaded) act.loaded = false;
      repo.savedAt = new Date().toISOString();
      repo.kept = null; forgetKeptDraft();     /* it is in the store now (F1) */
      if (sv.mode === 'table') {
        sv.drawer = true; sv.compare = false;
        /* the table's filters follow what was saved, and closing the drawer
           goes back to its row (D157) */
        var fol = svFollow({ fv: sv.fv, fc: sv.fc }, here); sv.fv = fol.fv; sv.fc = fol.fc; sv.returnTo = here.id;
        if (repo.query.trim() && !svMatches(here, repo.query)) repo.query = '';
      } else sv.level = 2;
      sv.focus = sv.mode === 'table' ? '#svDrawerTitle' : '#svTitle';   /* back on the page, read (D156) */
      /* the outcome, not just the redraw (G2): the revision it became is the
         part an admin checks, and it is the part a screen reader could not see */
      App.announce('polite', d.edition
        ? 'Created the ' + last.label + ' edition of ' + last.name + ' for ' + svPlural(last.applies || 0, 'portfolio') + '. You are on its page.'
        : d.create
        ? 'Created ' + last.name + ' under ' + svJoinAnd(svTypes(last))
          + (last.shared ? ', one sleeve shared by them' : '')
          + (from ? ', from a copy of ' + from.name : '') + '. You are on its page.'
        : madeAll.length > 1
        ? 'Saved ' + last.name + ' under ' + madeAll.length + ' implementation types, revision '
          + (last.revisions || 1) + '.'
        : 'Saved ' + last.name + (last.label ? ' (' + last.label + ' edition)' : '')
          + ' · revision ' + (last.revisions || 1) + '.');
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}

async function deleteCurrent() {
  var d = repo.draft; if (!d || !d.id) return;
  if (!repo.confirmDelete) { repo.confirmDelete = true; render(); return; }
  repo.saving = true; render();
  try {
    var r = await api('DELETE', '/scenario/repository/sleeves/' + d.id);
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not delete (' + r.status + ')');
    } else {
      var gone = r.body.deleted;
      var kept = repo.data.sleeves.filter(function (s) { return s.id === gone.id; })[0];
      repo.data.sleeves = repo.data.sleeves.filter(function (s) { return s.id !== gone.id; });
      if (kept) {
        /* out of the library, into the archive - the console shows what the
           store did rather than pretending the sleeve stopped existing */
        kept.archived = true;
        kept.archivedAt = gone.archivedAt; kept.archivedBy = gone.archivedBy;
        kept.revisions = (kept.revisions || 0) + 1;
        repo.data.archived = [kept].concat(archivedSleeves());
      }
      if (repo.data.store) {
        repo.data.store.sleeves = Math.max(0, (repo.data.store.sleeves || 1) - 1);
        repo.data.store.archived = (repo.data.store.archived || 0) + 1;
        repo.data.store.revisions = (repo.data.store.revisions || 0) + 1;
      }
      catRowCache = null;
      repo.historyOpen = false; repo.history = null;
      if (act.loaded) act.loaded = false;        /* the feed is a page behind now */
      var left = sleevesIn(repo.variant, repo.category);
      loadDraft(left[0] ? left[0].id : null);
      /* its page and its drawer go with it (D156) */
      if (sv.level === 2) sv.level = 1;
      sv.drawer = false; sv.sel = sv.sel.filter(function (x) { return x !== gone.id; });
      if (sv.sel.length < 2) sv.compare = false;
      sv.returnTo = null;
      sv.focus = sv.mode === 'table' ? svRowFocus() : '#svCatTitle||.sv-tile';
      forgetLibrary(gone.category);
      App.announce('polite', gone.name + ' archived. It keeps its history and can be restored from the Archive.');
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; repo.confirmDelete = false; render();
}

/* Where a sleeve is offered (D179): 'share' offers it under one more type -
   the same sleeve, so an edit under either changes both; 'split' gives one
   of its types a copy of its own, separate from then on; 'unshare' stops
   offering it under one of its types. The server moves the name's other
   editions under the same types with it, and none of it is a new version,
   so an open draft and its base are undisturbed. */
async function svTypeAction(sleeveId, action, variant) {
  var entry = sleeveById(sleeveId); if (!entry || repo.saving || !variant) return;
  repo.menu = null; repo.saving = true; repo.error = null; render();
  try {
    var r = await api('POST', '/scenario/repository/sleeves/' + sleeveId + '/types', { action: action, variant: variant });
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not change where ' + entry.name + ' is offered (' + r.status + ')');
    } else {
      var touched = r.body.sleeves || [], list = repo.data.sleeves, added = 0;
      touched.forEach(function (t) {
        var at = list.findIndex(function (x) { return x.id === t.id; });
        if (at === -1) { list.push(t); added += 1; } else list[at] = t;
      });
      var last = touched[touched.length - 1];
      if (last) list.forEach(function (x) {   /* offeredUnder is shared by name; refresh it */
        if (x.category === last.category && x.name === last.name) x.offeredUnder = last.offeredUnder;
      });
      if (repo.data.store && added) repo.data.store.sleeves = (repo.data.store.sleeves || 0) + added;
      catRowCache = null;
      forgetLibrary(entry.category);
      if (act.loaded) act.loaded = false;
      /* the type in view stays where it is, unless the sleeve has left it */
      var now = sleeveById(sleeveId);
      if (now && !svUnder(now, repo.variant)) repo.variant = svHome(now);
      sv.focus = '#svOffers';
      App.announce('polite', action === 'share'
        ? entry.name + ' is now offered under ' + variant + ' too: one sleeve, shared.'
        : action === 'split'
        ? variant + ' now has its own copy of ' + entry.name + '; the rest still share this one.'
        : entry.name + ' is no longer offered under ' + variant + '.'
          + (isFixed(entry.category) ? ' ' + svOverlayLoss(entry, [variant]) : ''));
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}

/* Disable a sleeve or enable it again (D169). Not a new version: what it
   holds is unchanged, so an open draft and its base stay as they are; the
   entry is replaced and the implementation page's cached list for the
   category is dropped so the picker reads the change. */
async function setOffered(sleeveId, offered) {
  var entry = sleeveById(sleeveId); if (!entry || repo.saving) return;
  repo.menu = null; repo.saving = true; repo.error = null; render();
  try {
    var r = await api('POST', '/scenario/repository/sleeves/' + sleeveId + '/offered', { offered: offered });
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not ' + (offered ? 'enable' : 'disable') + ' it (' + r.status + ')');
    } else {
      var made = r.body.sleeve;
      repo.data.sleeves = repo.data.sleeves.map(function (x) { return x.id === made.id ? made : x; });
      catRowCache = null;
      forgetLibrary(made.category);
      sv.focus = '[data-svoffer="' + made.id + '"]';
      App.announce('polite', offered ? made.name + ' is offered to PWAs again.'
        : made.name + ' is disabled. PWAs can no longer choose it; it stays in the library.');
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}

/* Remove a sleeve from the category it implements, in this book only. The
   other books that offer the same name keep it - which is why the menu says
   the category and the book rather than just "delete". */
async function removeFromCategory(sleeveId) {
  repo.menu = null;
  var entry = sleeveById(sleeveId); if (!entry) return;
  if (entry.fixed) {
    repo.error = entry.category + ' always holds one sleeve - it cannot be removed.';
    render(); return;
  }
  if (repo.dirty && repo.draft && repo.draft.id === sleeveId) {
    repo.error = 'Save or discard your changes to ' + entry.name + ' before archiving it.';
    sv.focus = '[data-svcancel]||[data-reposave]'; render(); return;
  }
  repo.saving = true; repo.error = null; render();
  try {
    var r = await api('DELETE', '/scenario/repository/sleeves/' + sleeveId);
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not remove it (' + r.status + ')');
    } else {
      var gone = r.body.deleted;
      repo.data.sleeves = repo.data.sleeves.filter(function (x) { return x.id !== gone.id; });
      catRowCache = null;
      if (repo.sleeveId === gone.id) {
        var left = sleevesIn(repo.variant, repo.category);
        loadDraft(left[0] ? left[0].id : null);
        if (sv.level === 2) sv.level = 1;
        sv.drawer = false;
      }
      sv.sel = sv.sel.filter(function (x) { return x !== gone.id; });
      if (sv.sel.length < 2) sv.compare = false;
      sv.focus = sv.mode === 'table' ? svRowFocus() : '#svCatTitle||.sv-card||.sv-tile';
      forgetLibrary(gone.category);
      App.announce('polite', gone.name + ' archived from ' + gone.category
        + '. It keeps its history and can be restored from the Archive.');
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}

/* A save reaches open scenarios through the page's own cache: forgetting the
   category makes the rail fetch it again on its next render, so a PWA with
   the tool open sees the change without a reload. */
function forgetLibrary(category) {
  var lib = App.sleeveLib && App.sleeveLib();
  if (lib && lib[category]) delete lib[category];
  App.refresh();
}

/* ---- the applicability preview (D89) --------------------------------------
   The server counts what a rule set names and what it collides with, the
   same way a save will. Asked a beat after the last tick, and an answer
   that arrives after a later question is thrown away. */
var previewTimer = null;
function schedulePreview() {
  if (previewTimer) clearTimeout(previewTimer);
  previewTimer = setTimeout(runPreview, 250);
}
async function runPreview() {
  previewTimer = null;
  var d = repo.draft; if (!d || !repo.open) return;
  var rules = cleanRules(d.rules).filter(function (r) { return !ruleIsEmpty(r); });
  if (!rules.length) { repo.preview = null; updateApplies(); return; }
  var stamp = (repo.previewStamp += 1);
  repo.preview = { busy: true }; updateApplies();
  try {
    var r = await api('POST', '/scenario/repository/applicability', {
      variant: draftVariant(d), variants: draftVariants(d),
      category: draftCategory(d),
      name: d.name.trim(), label: d.label.trim(), rules: rules, sleeveId: d.id || null
    });
    if (stamp !== repo.previewStamp || !r) return;
    repo.preview = r.ok
      ? { applies: r.body.applies, universe: r.body.universe, overlaps: r.body.overlaps || [] }
      : { error: r.body.error || ('Could not check the rules (' + r.status + ')') };
  } catch (err) { repo.preview = { error: err.message }; }
  updateApplies();
}
function appliesHtml() {
  var d = repo.draft; if (!d) return '';
  var rules = (d.rules || []).filter(function (r) { return !ruleIsEmpty(r); });
  if (!rules.length) {
    return '<p class="repo-applies">' + (d.label.trim()
      ? 'No rules yet: tick the portfolios the ' + esc(d.label.trim()) + ' edition is for.'
      : 'The fallback: applies wherever no other edition of this name does.') + '</p>';
  }
  var p = repo.preview;
  if (!p) return '<p class="repo-applies"></p>';
  if (p.busy) return '<p class="repo-applies">Counting…</p>';
  if (p.error) return '<p class="repo-applies bad">' + esc(p.error) + '</p>';
  var line = 'Applies to ' + p.applies + (p.universe ? ' of ' + p.universe : '') + ' strategic portfolio'
    + (p.applies === 1 ? '' : 's') + '.';
  /* a long clash reads by currency, every name a click away (D158 review) */
  var clash = (p.overlaps || []).map(function (o) {
    var groups = edGroups(o.keys);
    return 'Overlaps the ' + esc(o.label) + ' edition on ' + o.count + ' portfolio' + (o.count === 1 ? '' : 's')
      + ': ' + esc(groups.map(function (g) { return g.currency + ' ' + g.keys.length; }).join(', ')) + '. '
      + (repo.appliesAll ? esc(o.keys.map(function (k) { return edPortfolioName(k, neLabels()); }).join(', ')) + '. ' : '')
      + '<button type="button" class="nc-link" data-repoappliesall aria-expanded="' + !!repo.appliesAll + '">'
      + (repo.appliesAll ? 'Hide which' : 'Show which') + '</button>';
  });
  return '<p class="repo-applies' + (clash.length ? ' bad' : ' ok') + '">' + esc(line)
    + (clash.length ? ' ' + clash.join(' ') + ' Narrow one of them; exactly one edition may apply to a portfolio.' : '')
    + '</p>';
}
function updateApplies() {
  var el = document.getElementById('repoApplies');
  /* the New edition form has no such line: its own redraw takes the server's
     answer, and a full render would drop focus from the cell just ticked (D158) */
  if (el) el.innerHTML = appliesHtml(); else if (!neOpen()) render();
  updateTotals();
}
function rulesHtml() {
  var d = repo.draft;
  var vocab = ruleVocabFor(d);
  var rows = (d.rules || []).map(function (rule, i) {
    var fields = RULE_FIELDS.filter(function (f) { return (vocab[f] || []).length; }).map(function (f) {
      var chips = (vocab[f] || []).map(function (v) {
        var on = (rule[f] || []).indexOf(v) !== -1;
        return '<label class="repo-chip' + (on ? ' on' : '') + '"><input type="checkbox" data-reporule="' + i
          + '" data-repofld="' + esc(f) + '" data-repoval="' + esc(v) + '"' + (on ? ' checked' : '') + '> '
          + esc(edValueLabel(f, v, neLabels())) + '</label>';
      }).join('');
      return '<div class="repo-rule-f"><span class="lbl">' + esc(RULE_LABELS[f]) + '</span><span class="chips">' + chips + '</span></div>';
    }).join('');
    return '<div class="repo-rule"><div class="repo-rule-h"><span>Rule ' + (i + 1)
      + (i ? ' <small>or</small>' : '') + '</span>'
      + '<button type="button" class="repo-rm" data-reporulerm="' + i + '" aria-label="Remove rule ' + (i + 1) + '">×</button></div>'
      + fields + '</div>';
  }).join('');
  return '<div class="repo-rules">' + rows
    + '<button type="button" class="btn repo-add" data-reporuleadd>+ ' + ((d.rules || []).length ? 'Add another rule' : 'Add a rule') + '</button>'
    + '</div>';
}

/* ---- the product picker ------------------------------------------------- */
function openPicker(row) {
  repo.picker = { row: row, query: '', index: 0 }; repo.confirmDelete = false;
  render();
  var box = document.getElementById('repoSearch'); if (box) box.focus();
}
function closePicker(rerender) {
  repo.picker = null;
  if (rerender !== false) render();
}
function pickerMatches() {
  var q = repo.picker.query.trim().toLowerCase();
  var taken = {};
  repo.draft.products.forEach(function (r, i) { if (r.productId && i !== repo.picker.row) taken[r.productId] = true; });
  return (repo.data.products || []).filter(function (p) {
    if (taken[p.productId]) return false;
    return catMatches(p, q);
  });
}
function choose(productId) {
  var row = repo.picker.row;
  repo.draft.products[row].productId = productId;
  /* a product is never its own alternative below its minimum (D192) */
  if (repo.draft.products[row].alternative === productId) repo.draft.products[row].alternative = '';
  markDirty(); repo.fieldError = null;
  closePicker(false); render();
  var w = document.querySelector('[data-repoweight="' + row + '"]'); if (w) { w.focus(); w.select(); }
}
function addRow() {
  repo.draft.products.push({ productId: null, weightPct: NaN });
  markDirty();
  openPicker(repo.draft.products.length - 1);
}
function removeRow(i) {
  var gone = repo.draft.products.splice(i, 1)[0];
  var p = gone && productById(gone.productId);
  markDirty(); repo.picker = null;
  /* focus stays where the row was: the next weight, else the one before,
     else the way to add another (D157 review) */
  sv.focus = '[data-repoweight="' + i + '"]||[data-repoweight="' + (i - 1) + '"]||[data-ncadd]||[data-repoadd]';
  render();
  App.announce('polite', 'Removed ' + (p ? p.name : (gone && gone.productId) || 'the product') + '.');
}
/* A product row moved within its sleeve (D201): the implementation table,
   the workbook and the deck list a category's rows in the sleeve's order,
   so this is how that order is set. Its weight and the product it holds
   below its minimum move with it. */
function moveRow(from, to) {
  var list = repo.draft.products;
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return false;
  var row = list.splice(from, 1)[0];
  list.splice(to, 0, row);
  markDirty(); repo.picker = null;
  var p = row && productById(row.productId);
  App.announce('polite', (p ? p.name : row.productId || 'The product') + ' is now row ' + (to + 1) + ' of ' + list.length + '.');
  return true;
}
function moveRowHtml(i, count, name) {
  var label = esc(name || 'product');
  return '<span class="repo-mv"><span class="repo-grip" draggable="true" data-repogrip="' + i + '" title="Drag to move" aria-hidden="true">⋮⋮</span>'
    + '<button type="button" class="repo-mb" data-repomove="' + i + '|-1"' + (i ? '' : ' disabled') + ' aria-label="Move ' + label + ' up">↑</button>'
    + '<button type="button" class="repo-mb" data-repomove="' + i + '|1"' + (i < count - 1 ? '' : ' disabled') + ' aria-label="Move ' + label + ' down">↓</button></span>';
}

/* ---- rendering: the sleeve view ---------------------------------------- */
function pickerListHtml() {
  var hits = pickerMatches();
  var idx = Math.min(repo.picker.index, Math.max(0, hits.length - 1));
  repo.picker.index = idx;
  var items = hits.slice(0, 40).map(function (p, i) {
    return '<li role="option" id="repoOpt' + i + '" data-repochoose="' + esc(p.productId) + '"'
      + ' aria-selected="' + (i === idx ? 'true' : 'false') + '">'
      + '<div><b>' + esc(p.name) + '</b><small>' + esc(productMeta(p))
      + (p.liquidity ? ' · ' + esc(p.liquidity) : '') + ' · ' + money2(p.productCost) + '%</small></div>'
      + '<span class="grp">' + esc(prdFeeGroups(p).join(' / ')) + '</span></li>';
  }).join('');
  var hint = hits.length
    ? hits.length + ' of ' + repo.data.products.length + ' match · ↑↓ to move, Enter to choose'
      + (hits.length > 40 ? ' · showing 40, keep typing' : '')
    : 'Nothing in the catalogue matches.';
  return items + '<li class="hint" aria-hidden="true">' + esc(hint) + '</li>';
}

function productsHtml() {
  var d = repo.draft;
  var rows = d.products.map(function (r, i) {
    var p = r.productId ? productById(r.productId) : null;
    var picking = repo.picker && repo.picker.row === i;
    var cell;
    if (picking) {
      cell = '<input type="text" class="repo-search" id="repoSearch" role="combobox" autocomplete="off"'
        + ' aria-expanded="true" aria-controls="repoPickerList" aria-autocomplete="list"'
        + ' aria-activedescendant="repoOpt' + repo.picker.index + '"'
        + ' placeholder="Search the catalogue…" value="' + esc(repo.picker.query) + '">'
        + '<ul class="repo-menu" id="repoPickerList" role="listbox">' + pickerListHtml() + '</ul>';
    } else if (p) {
      cell = '<button type="button" class="repo-pick" data-repopick="' + i + '" title="Change product">'
        + '<b>' + esc(p.name) + '</b><small>' + esc(productMeta(p)) + ' · ' + esc(prdFeeGroups(p).join(' / ')) + '</small></button>';
    } else if (r.productId) {
      cell = '<button type="button" class="repo-pick" data-repopick="' + i + '">'
        + '<b>' + esc(r.productId) + '</b><small class="warn">Not in the catalogue - choose another</small></button>';
    } else {
      cell = '<button type="button" class="repo-pick empty" data-repopick="' + i + '"><b>Choose a product…</b></button>';
    }
    return '<div class="pr" data-reporow="' + i + '">' + moveRowHtml(i, d.products.length, p ? p.name : r.productId) + cell
      + '<input type="text" inputmode="decimal" class="repo-w" data-repoweight="' + i + '" aria-label="Weight, percent"'
      + (r.weightText != null && String(r.weightText).trim() !== '' && !isFinite(r.weightPct) ? ' aria-invalid="true"' : '')
      + ' value="' + (r.weightText != null ? esc(r.weightText) : isFinite(r.weightPct) ? esc(money2(r.weightPct)) : '') + '">'
      + '<button type="button" class="repo-rm" data-reporm="' + i + '" aria-label="Remove product">×</button>'
      + altChoiceHtml(r, i, p)
      + '</div>';
  }).join('');
  return '<div class="repo-prods">'
    + '<div class="ph"><span><span class="sr-only">Order</span></span><span>Product · from the catalogue</span><span style="text-align:right">Weight %</span><span></span></div>'
    + rows
    + '<div class="repo-tot" id="repoTotal">' + totalHtml() + '</div>'
    + '</div>';
}

/* The product held instead where the amount reaching a row's product is
   below its minimum (D192). Offered on a row whose product has a minimum
   in some currency, or already names one; the choice is any other product
   in the catalogue. */
function altHasMinimum(p) {
  if (!p) return false;
  if (p.minimumInvestment > 0) return true;
  /* any of its listings (D207) */
  return (p.listings || []).some(function (l) { return l.minimumInvestment > 0; });
}
function altOffered(p, r) { return altHasMinimum(p) || !!(r && r.alternative); }
function altChoiceHtml(r, i, p) {
  if (!p || !altOffered(p, r)) return '';
  var options = (repo.data.products || []).filter(function (x) { return x.productId !== r.productId; })
    .slice().sort(function (a, b) { return a.name.localeCompare(b.name); });
  var known = !r.alternative || options.some(function (x) { return x.productId === r.alternative; });
  return '<label class="repo-alt"><span>If below its minimum, hold</span>'
    + '<select data-repoalt="' + i + '" aria-label="Product held instead when ' + esc(p.name) + ' is below its minimum">'
    + '<option value=""' + (r.alternative ? '' : ' selected') + '>No alternative: flag it</option>'
    + (known ? '' : '<option value="' + esc(r.alternative) + '" selected>' + esc(r.alternative) + ' (not in the catalogue)</option>')
    + options.map(function (x) {
        return '<option value="' + esc(x.productId) + '"' + (x.productId === r.alternative ? ' selected' : '') + '>'
          + esc(x.name + (x.vehicle ? ' · ' + x.vehicle : '') + (x.minimumInvestment > 0 ? ' · min ' + catMoney(x.minimumInvestment) : '')) + '</option>';
      }).join('') + '</select></label>';
}

function totalHtml() {
  var n = repo.draft.products.length;
  var t = total();
  var ok = n > 0 && svWeightsOk(t);
  return '<span>Total' + (n ? '' : ' · no products yet') + '</span>'
    + '<span class="' + (ok ? 'ok' : 'bad') + '">' + (n ? svTotalText(t) + (ok ? ' ✓' : ' ✗') : '—') + '</span><span></span>';
}

function fieldErr(field) {
  var fe = repo.fieldError;
  return fe && fe.field === field ? '<p class="md-err" role="alert">' + esc(fe.message) + '</p>' : '';
}

/* The actions that act on THIS sleeve, in the editor where it is named (A2).
   They used to sit in the footer, where Archive shared an edge with Save -
   the one control pressed constantly beside the one that cannot be undone
   from the keyboard. The confirmation stays where the trigger is, rather
   than appearing at the other end of the dialog. */
/* A draft that outlived a reload, offered back rather than restored behind
   the admin's back: what is on screen is what the store holds, and taking it
   away without asking would be its own kind of loss (F1). */
function keptNoticeHtml() {
  if (!repo.kept || repo.dirty) return '';
  return '<div class="repo-notice repo-kept" role="status">'
    + '<span>Unsaved changes to this sleeve were kept from ' + esc(clockTime(repo.kept.at)) + '.</span>'
    + '<button type="button" class="btn" data-repokeptrestore>Restore them</button>'
    + '<button type="button" class="btn btn-ghost" data-repokeptdrop>Discard</button></div>';
}

function editorTopHtml(entry, fixed) {
  if (!entry) return '';
  var where = '<span class="repo-ed-where">' + esc(entry.category) + ' \u00b7 ' + esc(entry.variant) + '</span>';
  if (repo.confirmDelete) {
    return '<div class="repo-ed-top is-confirm">'
      + '<span class="repo-ed-warn">Archive <b>' + esc(entry.name) + '</b>? It keeps its history and can be '
      + 'restored from the Archive.' + (fixed ? ' ' + esc(svOverlayLoss(entry, svTypes(entry))) : '') + '</span>'
      + '<button type="button" class="btn" data-repocanceldelete>Keep</button>'
      + '<button type="button" class="btn btn-danger" data-repodelete' + (repo.saving ? ' disabled' : '') + '>'
      + 'Confirm archive</button></div>';
  }
  return '<div class="repo-ed-top">' + where
    + '<button type="button" class="repo-ed-act" data-repoedition="' + entry.id + '"'
    + (repo.saving ? ' disabled' : '')
    + ' title="Another edition of ' + esc(entry.name) + ', for particular portfolios">+ Add edition</button>'
    + '<button type="button" class="repo-ed-act danger" data-repodelete' + (repo.saving ? ' disabled' : '')
    + '>Archive this sleeve\u2026</button>'
    + '</div>';
}

function editorHtml() {
  var d = repo.draft;
  if (!d) return '<p class="repo-empty">Choose a sleeve, or start a new one.</p>';
  var entry = d.id ? sleeveById(d.id) : null;
  var fixed = isFixed(draftCategory(d));
  var problems = draftProblems();
  var prov = '';
  if (entry) {
    /* this version's stamp; saving a change archives it and starts another (D152) */
    prov = 'This version created ' + esc(shortDateTime(entry.createdAt)) + (entry.createdBy ? ' by ' + esc(entry.createdBy) : '')
      + (entry.firstCreatedAt && entry.firstCreatedAt !== entry.createdAt
          ? ' · sleeve first created ' + esc(shortDate(entry.firstCreatedAt)) : '')
      + ' · saving a change puts this version in the Archive';
    if (entry.shared) prov += ' · one sleeve shared by ' + esc(svJoinAnd(svTypes(entry))) + ': a change here changes it under each';
    var elsewhere = (entry.offeredUnder || []).filter(function (v) { return !svUnder(entry, v); });
    if (elsewhere.length) prov += ' · the same name is offered under ' + esc(elsewhere.join(', ')) + ' as a separate sleeve';
  } else {
    prov = 'New sleeve · ' + esc(draftCategory(d)) + ' under ' + esc(svJoinAnd(draftVariants(d)));
  }
  if (d.edition) {
    var of = sleeveById(d.edition.ofId);
    prov = 'New edition of ' + esc(d.name) + ' · ' + esc(draftCategory(d)) + ' under ' + esc(svJoinAnd(draftVariants(d)))
      + (of ? ' · starts as a copy of the ' + (of.label ? esc(of.label) + ' edition' : 'fallback') : '');
  }
  var serverProblems = entry && entry.problems && entry.problems.length
    ? '<div class="repo-notice" role="status">' + entry.problems.map(esc).join(' ') + ' The sleeve is withheld from the pickers until this is fixed.</div>'
    : '';
  /* which category it implements and which types offer it are a sleeve's
     identity, chosen once on the New sleeve form (D157) and read only here */
  var categoryField = '<div class="repo-fld"><label>Category</label><div class="ro">' + esc(draftCategory(d))
    + (fixed ? ' <span class="repo-fixed">fixed</span>' : '') + '</div></div>';
  /* the name is the sleeve's identity across its editions (D89): an
     edition draft shows it read only, and an existing edition that has
     siblings cannot be renamed on its own */
  var sibs = entry ? siblingsOf(d) : [];
  var nameField;
  if (d.edition || sibs.length) {
    nameField = '<div class="repo-fld"><label>Sleeve name</label><div class="ro">' + esc(d.name)
      + (sibs.length ? ' <span class="repo-fixed" title="Shared by ' + (sibs.length + 1) + ' editions">' + (sibs.length + 1) + ' editions</span>' : '')
      + (sibs.length && !d.edition && !repo.renameAll
          ? ' <button type="button" class="cat-link" data-svrenameall' + (repo.dirty || repo.saving ? ' disabled title="Save or discard your changes first"' : '') + '>'
            + 'Rename all ' + (sibs.length + 1) + ' editions</button>' : '')
      + '</div></div>';
  } else {
    nameField = '<div class="repo-fld"><label for="repoName">Sleeve name</label>'
      + '<input type="text" id="repoName" maxlength="80" value="' + esc(d.name) + '"'
      + (repo.fieldError && repo.fieldError.field === 'name' ? ' aria-invalid="true"' : '') + '>' + fieldErr('name')
      + '<p class="sv-rename" id="repoRenameNote" role="status">' + esc(renameWarning()) + '</p></div>';
  }
  var editionField = '<div class="repo-fld repo-edn"><label for="repoLabel">Edition</label>'
    + '<input type="text" id="repoLabel" maxlength="80" placeholder="Leave blank for the fallback, or label it: GBP, GBP ex-Alts, EUR Moderate…"'
    + ' value="' + esc(d.label) + '"'
    + (repo.fieldError && repo.fieldError.field === 'label' ? ' aria-invalid="true"' : '') + '>' + fieldErr('label')
    + '<span class="repo-sub">Which strategic portfolios this edition is for. Tick values within a rule to narrow it; add a rule for an alternative. PWAs never see the label - they pick the name, and get the edition for their portfolio.</span>'
    + rulesHtml()
    + '<div id="repoApplies">' + appliesHtml() + '</div>'
    + fieldErr('rules') + '</div>';
  return ''
    + editorTopHtml(entry, fixed)
    + keptNoticeHtml()
    + serverProblems
    + '<div class="repo-frow">'
    + nameField
    + categoryField
    + '</div>'
    /* the rename-all box, under the row it renames, at its full width (D313) */
    + (sibs.length && !d.edition ? svRenameAllHtml(sibs.length + 1) : '')
    + '<div class="repo-fld"><label for="repoNote">Note</label>'
    + '<input type="text" id="repoNote" maxlength="240" placeholder="Optional. Shown to PWAs in the picker hint." value="' + esc(d.note) + '"></div>'
    + editionField
    + '<div class="repo-fld"><label>Products</label>' + productsHtml()
    + fieldErr('products') + fieldErr('weights')
    + '<button type="button" class="btn repo-add" data-repoadd' + (repo.picker ? ' disabled' : '') + '>+ Add product</button></div>'
    + (problems.length && repo.dirty
        ? '<p class="repo-problems">' + problems.map(esc).join(' ') + '</p>' : '')
    + '<p class="repo-prov">' + prov + '</p>'
    + (entry ? historyPanelHtml(entry.id, entry.revisions) : '');
}

/* ---- the record: history and the removed sleeves (D65) ------------------
   A sleeve's earlier versions are kept for ever, and a delete takes a sleeve
   out of the library without taking it off the record. Both are read here.
   The history is fetched only when someone asks for it: most visits to a
   sleeve are to edit it, and a trail that grows for the life of the library
   has no business riding along in the console's first payload. */

var ACTION_WORDS = {
  baseline: 'history begins', created: 'created', updated: 'edited',
  reverted: 'put an earlier version back', deleted: 'archived',
  restored: 'restored to the library', imported: 'loaded from a file',
  seeded: 'loaded with the library', withdrawn: 'withdrawn from the catalogue',
  removed: 'put back on the default',
  disabled: 'no longer offered to PWAs', enabled: 'offered to PWAs again',
  renamed: 'renamed',
  /* where a sleeve is offered (D179) */
  shared: 'shared with another type', unshared: 'taken from a type', split: 'a type given its own copy'
};
var ACTION_LABELS = {
  created: 'Created', updated: 'Edited', reverted: 'Reverted', deleted: 'Archived',
  restored: 'Restored', imported: 'Imported', seeded: 'Loaded', baseline: 'Baseline',
  withdrawn: 'Withdrawn', removed: 'Removed', disabled: 'Disabled', enabled: 'Enabled',
  shared: 'Shared', unshared: 'Unshared', split: 'Own copy', renamed: 'Renamed'
};

function revisionHtml(entry) {
  var open = repo.openRevision === entry.revision;
  var products = entry.products.map(function (row) {
    var label = row.product ? esc(row.product.name)
      : esc(row.productId) + ' <span class="warn">not in the catalogue</span>';
    return '<li><span class="w">' + money2(row.weight * 100) + '%</span><span>' + label + '</span></li>';
  }).join('');
  var changes = entry.changes.length
    ? '<ul class="rev-changes">' + entry.changes.map(function (c) {
        return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>'
    : '';
  return '<div class="rev' + (entry.current ? ' now' : '') + (open ? ' open' : '') + '">'
    + '<button type="button" class="rev-h" data-reporev="' + entry.revision + '"'
    + ' aria-expanded="' + (open ? 'true' : 'false') + '">'
    + '<span class="rev-n">r' + entry.revision + '</span>'
    + '<span class="rev-what"><b>' + esc(ACTION_WORDS[entry.action] || entry.action) + '</b>'
    + '<small>' + esc(shortDate(entry.at)) + (entry.actor ? ' · ' + esc(entry.actor) : '') + '</small></span>'
    + (entry.current ? '<span class="rev-now">in force</span>' : '')
    + '<span class="rev-caret" aria-hidden="true">›</span>'
    + '</button>'
    + changes
    + (open ? '<div class="rev-b"><p class="rev-name">' + esc(entry.name)
        + (entry.label ? ' <span class="repo-fixed">' + esc(entry.label) + '</span>' : '')
        + (entry.note ? ' <small>' + esc(entry.note) + '</small>' : '') + '</p>'
        + (entry.rules && entry.rules.length ? '<p class="rev-rules">' + esc(describeRules(entry.rules)) + '</p>' : '')
        + '<ul class="rev-products">' + products + '</ul>'
        + (entry.current ? ''
            : '<button type="button" class="btn rev-put" data-reporevert="' + entry.revision + '"'
              + (repo.saving ? ' disabled' : '') + '>Put this version back</button>')
        + '</div>' : '')
    + '</div>';
}

function historyPanelHtml(sleeveId, count) {
  var head = '<button type="button" class="repo-histh" data-repohistory="' + sleeveId + '"'
    + ' aria-expanded="' + (repo.historyOpen ? 'true' : 'false') + '">'
    + '<span>History</span><span class="n">' + (count || 0) + ' version'
    + (count === 1 ? '' : 's') + '</span>'
    + '<span class="rev-caret" aria-hidden="true">›</span></button>';
  if (!repo.historyOpen) return '<div class="repo-hist">' + head + '</div>';
  var body;
  if (repo.historyBusy) {
    body = '<p class="repo-none">Reading the record…</p>';
  } else if (!repo.history || repo.history.sleeveId !== sleeveId) {
    body = '<p class="repo-none">No record for this sleeve.</p>';
  } else if (!repo.history.entries.length) {
    body = '<p class="repo-none">Nothing recorded yet.</p>';
  } else {
    body = repo.history.entries.map(revisionHtml).join('');
  }
  return '<div class="repo-hist open">' + head + '<div class="repo-hist-b">' + body + '</div></div>';
}

async function loadHistory(sleeveId) {
  repo.historyBusy = true; render();
  try {
    var r = await api('GET', '/scenario/repository/sleeves/' + sleeveId + '/history');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not read the history (' + r.status + ')'));
    repo.history = { sleeveId: sleeveId, entries: r.body.history || [] };
    repo.error = null;
  } catch (err) { repo.error = err.message; }
  repo.historyBusy = false; render();
  if (repo.historyOpen) showHistory();          /* the rows have landed (B1) */
}

function toggleHistory(sleeveId) {
  repo.historyOpen = !repo.historyOpen;
  repo.openRevision = null;
  if (!repo.historyOpen) { render(); return; }
  if (repo.history && repo.history.sleeveId === sleeveId) { render(); showHistory(); return; }
  loadHistory(sleeveId);
}

/* The record sits at the foot of the editor, which scrolls on its own: on a
   saved sleeve the panel opened 740px down a 654px pane, so the button
   flipped, the fetch ran, the rows rendered, and nothing moved (B1). A
   control that looks broken is worse than one that is missing, because it
   gets pressed again. */
function showHistory() {
  var pane = document.querySelector('#repoDialog .sv-scroll') || document.querySelector('.repo-ed');
  var panel = document.querySelector('#repoDialog .repo-hist');
  if (!pane || !panel) return;
  var top = panel.getBoundingClientRect().top - pane.getBoundingClientRect().top + pane.scrollTop;
  /* Set directly rather than smoothly: a smooth scroll is driven by animation
     frames, which do not run in a background tab, so the panel would open and
     the pane would silently stay where it was - the exact failure this is
     here to fix. The panel is a disclosure; arriving at it is the point. */
  pane.scrollTop = Math.max(0, top - 8);
  var head = panel.querySelector('.repo-hist-h, h4, button');
  if (head && head.focus) head.focus({ preventScroll: true });
}

/* Both of these change the library, so both re-read it rather than patching
   the copy in hand: a restore can change what a fixed category holds and a
   revert can change what the pickers offer, and guessing at either from the
   response is how the console and the store drift apart. */
async function restoreArchived(ids) {
  ids = (ids || []).filter(function (id) { return archivedById(id); });
  if (!ids.length || repo.saving) return;
  repo.saving = true; repo.error = null; render();
  try {
    var r = await api('POST', '/scenario/repository/sleeves/restore', { ids: ids });
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not restore (' + r.status + ')');
    } else {
      var back = r.body.sleeves || [];
      App.announce('polite', back.length === 1
        ? back[0].name + ' is back in the library.'
        : back.length + ' sleeves are back in the library.');
      repo.saving = false;
      repo.historyOpen = false; repo.history = null;
      arc.selected = arc.selected.filter(function (id) { return ids.indexOf(id) === -1; });
      if (arc.detail != null && ids.indexOf(arc.detail) !== -1) arc.detail = null;
      back.forEach(function (b) { forgetLibrary(b.category); });
      await loadRepository();
      if (act.loaded) loadActivity(true);
      if (back.length === 1 && repo.view !== 'activity') {
        applyTarget({ variant: back[0].variant, category: back[0].category, to: back[0].id });
      }
      return;
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}

async function revertTo(revisionNumber) {
  var id = repo.history && repo.history.sleeveId; if (!id) return;
  repo.saving = true; repo.error = null; render();
  try {
    var live = sleeveById(id);
    var r = await api('POST', '/scenario/repository/sleeves/' + id + '/revert',
                      live ? { revision: revisionNumber, base: live.revisions } : { revision: revisionNumber });
    if (!r) return;
    if (!r.ok) {
      repo.error = r.status === 409
        ? (r.body.error || 'Someone else saved this sleeve since you opened it.') + ' Reload it before putting a version back.'
        : (r.body.error || ('Could not put that version back (' + r.status + ')'));
      if (r.status === 409) repo.stale = repo.error;
      sv.focus = '[data-svreload]||[data-reporevert]';
    } else {
      var sleeve = r.body.sleeve;
      App.announce('polite', 'r' + revisionNumber + ' is in force again for ' + sleeve.name + '.');
      repo.saving = false;
      forgetLibrary(sleeve.category);
      await loadRepository();
      await loadHistory(id);
      if (act.loaded) loadActivity(true);
      applyTarget({ variant: sleeve.variant, category: sleeve.category, to: sleeve.id });
      return;
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}

/* The context menu on a sleeve: the two things worth doing to one from the
   list rather than the editor - offer it in another book, or take it out of
   this one. Both act on one click; there is no submenu and nothing to
   confirm beyond the menu itself, because both are reversible by the other. */
function sleeveMenuHtml() {
  if (!repo.menu) return '';
  var entry = sleeveById(repo.menu.id);
  if (!entry) return '';
  var elsewhere = repo.data.variants.filter(function (v) {
    return (entry.offeredUnder || []).indexOf(v) === -1;
  });
  var full = entry.fixed;
  var adds = elsewhere.map(function (v) {
    var blocked = full && sleevesIn(v, entry.category).some(function (x) { return x.name !== entry.name; });
    return '<button type="button" class="repo-mi" data-repocopy="' + esc(v) + '"'
      + (blocked ? ' disabled title="' + esc(entry.category + ' already holds its one sleeve under ' + v) + '"' : '')
      + '>' + esc(v) + '</button>';
  }).join('');
  return '<div class="repo-ctx" style="left:' + repo.menu.x + 'px;top:' + repo.menu.y + 'px"'
    + ' role="menu" aria-label="' + esc(entry.name) + '">'
    + '<p class="h">' + esc(entry.name) + '<small>' + esc(entry.category) + ' · ' + esc(entry.variant) + '</small></p>'
    + '<p class="lbl">Share with implementation type</p>'
    + (adds || '<p class="none">Offered under every implementation type.</p>')
    + '<p class="sep"></p>'
    + '<button type="button" class="repo-mi" data-repoedition="' + entry.id + '">Add an edition for particular portfolios…</button>'
    + (entry.fixed ? '' : '<button type="button" class="repo-mi" data-svoffer="' + entry.id + '" data-to="' + (entry.disabled ? '1' : '0') + '">'
        + (entry.disabled ? 'Enable: offer it to PWAs again' : 'Disable: stop offering it to PWAs') + '</button>')
    + '<p class="sep"></p>'
    + (repo.menu.confirm
        ? '<div class="repo-mconf" role="group" aria-label="Confirm archive"><p>Archive <b>' + esc(entry.name) + '</b> from '
          + esc(entry.category) + '? It keeps its history and can be restored from the Archive.</p>'
          + '<button type="button" class="btn" data-repomenukeep>Keep</button>'
          + '<button type="button" class="btn btn-danger" data-reporemoveyes="' + entry.id + '">Archive it</button></div>'
        : '<button type="button" class="repo-mi danger" data-reporemove="' + entry.id + '"'
          + (entry.fixed ? ' disabled title="A fixed category always holds one sleeve"' : '')
          + '>Archive from ' + esc(entry.category) + '\u2026</button>')
    + '</div>';
}

/* ---- searching the library (C1) -----------------------------------------
   101 sleeves live behind 7 categories x 4 books, and the only way to reach
   one whose book you had forgotten was to click until it appeared. The
   catalogue next door answers the same shape of question with a search box,
   so this is that: name, edition label and PRODUCT name, across everything.

   Product matters as much as name - "which sleeves hold GSAM Short Duration"
   is the question asked when a product is being retired, and the console
   could not answer it at all. */
function sleeveHits() {
  var q = repo.query.trim().toLowerCase();
  if (!q) return [];
  var out = [];
  (repo.data.sleeves || []).forEach(function (s) {
    var why = null;
    if ((s.name || '').toLowerCase().indexOf(q) !== -1) why = '';
    else if ((s.label || '').toLowerCase().indexOf(q) !== -1) why = 'edition ' + s.label;
    else {
      var hit = (s.products || []).filter(function (r) {
        return r.product && (r.product.name || '').toLowerCase().indexOf(q) !== -1;
      })[0];
      if (hit) why = 'holds ' + hit.product.name;
    }
    if (why !== null) out.push({ s: s, why: why });
  });
  /* the book in hand first, then by category, so a hit where you already are
     does not sit below twenty that are not */
  var order = repo.data.categories;
  return out.sort(function (a, b) {
    var av = svUnder(a.s, repo.variant) ? 0 : 1, bv = svUnder(b.s, repo.variant) ? 0 : 1;
    if (av !== bv) return av - bv;
    var ac = order.indexOf(a.s.category), bc = order.indexOf(b.s.category);
    if (ac !== bc) return ac - bc;
    return a.s.name < b.s.name ? -1 : a.s.name > b.s.name ? 1 : 0;
  });
}

/* ---- the Sleeves view: cards and a table (D156) --------------------------
   Proposal 11 of proposals/sleeves-screen-redesign.html. One view, two ways
   of looking at the library behind a switch:

   CARDS is the guided path - the implementation type, then the categories
   as tiles, then the sleeves of one category as cards that show what each
   holds, then one sleeve's page - with a breadcrumb back up.
   TABLE is the whole library as one sortable, filterable list; a row opens
   the same sleeve page in a drawer, and up to three ticked rows line up
   in a comparison above the table.

   The sleeve page reads first and edits on request: Edit sleeve turns it
   into the editor the console always had (editorHtml), under a bar that
   says so and holds Save. Nothing about saving, editions, history or the
   archive changed - only where they live.

   The state below is the VIEW's. What is open, the draft and whether it is
   dirty stay in repo, and every move that would leave a dirty draft still
   goes through goTo, so the Keep editing / Discard notice guards both
   views the way it guarded the three panes. Switching views is not a move:
   your place and an unsaved edit carry across. */
var SV_VIEW_KEY = 'pmg.repository.sleevesView';
var sv = {
  /* a sleeve's rows moved on its page and not saved yet (D201) */
  order: null,
  mode: 'cards',            /* 'cards' | 'table', remembered per browser */
  level: 0,                 /* cards: 0 the categories, 1 one category's sleeves, 2 a sleeve */
  editing: false,           /* the sleeve page is in edit mode */
  fv: '', fc: '',           /* table: implementation type and category, '' for every one */
  sort: null,               /* table: { key, dir }, or null for the library's own order */
  sel: [],                  /* table: sleeve ids ticked to compare, at most SV_COMPARE_MAX */
  compare: false,
  drawer: false,            /* table: the open sleeve is in the drawer */
  returnTo: null,           /* the row a closed drawer gives focus back to */
  focus: null,              /* selectors, '||'-separated, to focus once the next render lands */
  pending: null,            /* and the ones a move held by unsaved changes would have used */
  leavingSeen: null,
  editFocus: null,          /* the editor field last focused, for Keep editing */
  lastPlace: null,          /* where the last redraw left the view, for its scroll */
  lastTable: null,          /* the table as it was when you went to the cards (D156 QA 8) */
  keptOffer: null,          /* an unsaved draft kept from an earlier visit, offered back */
  product: null             /* the product of the open sleeve whose card is up (D233) */
};
var SV_COMPARE_MAX = 3;
try { if (window.localStorage.getItem(SV_VIEW_KEY) === 'table') sv.mode = 'table'; } catch (e) { /* private window */ }

/* sleeve-view-helpers-begin
   Pure functions over the fetched sleeves, DOM-free so the suite runs them
   in node against fixture data (D156). A sleeve is the repository's own
   record: { id, variant, category, name, label, products: [{ weight,
   product: { name, vehicle, productCost } }], problems, createdAt }. */
/* The types a sleeve is offered under (D179). A shared sleeve names several:
   its variant is then the words for them, and variants the list. */
function svTypes(s) { return s ? (s.variants || (s.variant ? [s.variant] : [])) : []; }
function svUnder(s, variant) { return svTypes(s).indexOf(variant) !== -1; }
function svShares(a, b) { return svTypes(a).some(function (v) { return svUnder(b, v); }); }
function svPlural(n, word, many) { return n + ' ' + (n === 1 ? word : (many || word + 's')); }
function svCost(s) {
  /* the weighted product cost, in percent, of the products the catalogue
     prices; svUnpriced says how many it could not - a sleeve none of whose
     products is priced has no figure at all */
  var t = 0, any = false;
  (s.products || []).forEach(function (r) {
    var c = r.product && r.product.productCost;
    if (typeof c === 'number' && isFinite(c)) { t += (Number(r.weight) || 0) * c; any = true; }
  });
  return any ? t : null;
}
function svUnpriced(s) {
  return (s.products || []).filter(function (r) {
    var c = r.product && r.product.productCost;
    return !(typeof c === 'number' && isFinite(c));
  }).length;
}
function svCostText(s) {
  var c = svCost(s), n = svUnpriced(s);
  var figure = c === null ? '—' : (Math.round(c * 100) / 100).toFixed(2) + '%';
  return n ? figure + ' \u00b7 ' + svPlural(n, 'product') + ' unpriced' : figure;
}
function svVehicles(s) {
  var out = [];
  (s.products || []).forEach(function (r) {
    var v = r.product && r.product.vehicle;
    if (v && out.indexOf(v) === -1) out.push(v);
  });
  return out;
}
function svStatus(s) {
  /* a sleeve the server finds a problem with is withheld from the pickers;
     a disabled one is left out of them on purpose (D169) */
  var n = (s.problems || []).length;
  if (s.disabled) return { ok: false, off: true, label: 'Disabled' + (n ? ' \u00b7 ' + svPlural(n, 'problem') : '') };
  return { ok: !n, label: n ? 'Withheld \u00b7 ' + svPlural(n, 'problem') : 'Ready' };
}
function svMatches(s, query) {
  var q = (query || '').trim().toLowerCase();
  if (!q) return true;
  if ((s.name || '').toLowerCase().indexOf(q) !== -1) return true;
  if ((s.label || '').toLowerCase().indexOf(q) !== -1) return true;
  return (s.products || []).some(function (r) {
    return r.product && (r.product.name || '').toLowerCase().indexOf(q) !== -1;
  });
}
function svFilter(sleeves, f) {
  /* f: { variant, category, query } - an empty variant or category is every one */
  return (sleeves || []).filter(function (s) {
    if (f.variant && !svUnder(s, f.variant)) return false;
    if (f.category && s.category !== f.category) return false;
    return svMatches(s, f.query);
  });
}
function svSortValue(s, key) {
  if (key === 'name') return ((s.name || '') + ' ' + (s.label || '')).toLowerCase();
  if (key === 'category') return (s.category || '').toLowerCase() || null;
  if (key === 'variant') return (s.variant || '').toLowerCase() || null;
  if (key === 'products') return (s.products || []).length;
  if (key === 'vehicles') return svVehicles(s).join(', ').toLowerCase() || null;
  if (key === 'cost') return svCost(s);
  if (key === 'status') return (s.problems || []).length * 2 + (s.disabled ? 1 : 0);
  if (key === 'created') return s.createdAt || null;
  return null;
}
function svSort(rows, sort, order) {
  /* by the key asked for, A-Z or Z-A, a blank always last; no key is the
     library's own order - the cards' order: category, type, then name */
  order = order || {};
  var at = function (list, v) { var i = (list || []).indexOf(v); return i === -1 ? 1e9 : i; };
  var key = sort && sort.key, dir = sort && sort.dir === 'desc' ? -1 : 1;
  var library = function (a, b) {
    var an = svSortValue(a, 'name'), bn = svSortValue(b, 'name');
    return (at(order.categories, a.category) - at(order.categories, b.category))
      || (at(order.variants, svTypes(a)[0]) - at(order.variants, svTypes(b)[0]))
      || (an < bn ? -1 : an > bn ? 1 : 0)
      /* a name's fallback first, then its editions by label (D158 review) */
      || ((a.label ? 1 : 0) - (b.label ? 1 : 0))
      || (String(a.label || '').toLowerCase() < String(b.label || '').toLowerCase() ? -1 : String(a.label || '').toLowerCase() > String(b.label || '').toLowerCase() ? 1 : 0)
      || ((a.id || 0) - (b.id || 0));
  };
  return (rows || []).slice().sort(function (a, b) {
    if (!key) return library(a, b);
    var x = svSortValue(a, key), y = svSortValue(b, key);
    var xn = x === null || x === undefined, yn = y === null || y === undefined;
    if (xn && !yn) return 1;
    if (yn && !xn) return -1;
    if (!xn && !yn) {
      if (x < y) return -dir;
      if (x > y) return dir;
    }
    return library(a, b);
  });
}
/* a category's sleeves as the desk thinks of them: by name in the library's
   order, each name's fallback first and its editions beside it (D158 review) */
function svByName(list) {
  var names = [], by = {};
  (list || []).forEach(function (s) {
    var k = String(s.name || '').trim().toLowerCase();
    if (!by[k]) { by[k] = []; names.push(k); }
    by[k].push(s);
  });
  return names.map(function (k) {
    return by[k].slice().sort(function (a, b) {
      return ((a.label ? 1 : 0) - (b.label ? 1 : 0)) || (String(a.label || '') < String(b.label || '') ? -1 : String(a.label || '') > String(b.label || '') ? 1 : 0);
    });
  });
}
function svTick(sel, id, on, max) {
  /* the compare selection: ticking a fourth does nothing, unticking always works */
  var out = (sel || []).filter(function (x) { return x !== id; });
  if (on && out.length < (max || 3)) out.push(id);
  return out;
}
function svEditing(draft, editing, dirty) {
  /* the page edits when asked to, and always for a draft that is new or
     unsaved - a read view of changes nobody can see would hide them */
  return !!draft && (!!editing || draft.id == null || !!dirty);
}
function svToTable(c) {
  /* the cards' place as the table's: the type and category become its
     filters, and a sleeve open on its page opens in the drawer. A search
     spans every type and category, so it keeps every one. */
  if ((c.query || '').trim()) return { fv: '', fc: '', drawer: c.level === 2 };
  return { fv: c.variant || '', fc: c.level >= 1 ? (c.category || '') : '', drawer: c.level === 2 };
}
function svToCards(t, open) {
  /* the table's place as the cards': the sleeve in the drawer opens on its
     page; otherwise the filters choose the type and the category */
  if (t.drawer && open) return { variant: open.variants ? svHome(open) : open.variant, category: open.category, level: 2 };
  var out = { level: t.fc ? 1 : 0 };
  if (t.fv) out.variant = t.fv;
  if (t.fc) out.category = t.fc;
  return out;
}
function svFollow(f, s) {
  /* the table's filters, moved to include a sleeve arriving from elsewhere,
     so its row is there and the line above it names the right place */
  return { fv: f.fv && !svUnder(s, f.fv) ? (svTypes(s)[0] || f.fv) : f.fv,
           fc: f.fc && f.fc !== s.category ? s.category : f.fc };
}
var SV_NUMBER = /^\s*(\d+(\.\d*)?|\.\d+)\s*%?\s*$/;
function svWeight(text) {
  /* a weight as typed: a plain number, or NaN - '1,5' and '5abc' are not
     read as 15 and 5 (D156) */
  var t = String(text == null ? '' : text);
  return SV_NUMBER.test(t) ? parseFloat(t) : NaN;
}
function svDraftSig(d) {
  /* what a draft says, as one string, so dirty means changed: retyping 60
     over 60.00 is not a change (D156) */
  if (!d) return '';
  var rules = (d.rules || []).map(function (r) {
    var out = {};
    RULE_FIELDS.forEach(function (f) { if ((r[f] || []).length) out[f] = r[f].slice(); });
    return out;
  });
  return JSON.stringify({
    name: (d.name || '').trim(), note: (d.note || '').trim(), label: (d.label || '').trim(), rules: rules,
    products: (d.products || []).map(function (r) {
      return [r.productId || null, isFinite(r.weightPct) ? Math.round(r.weightPct * 10000) / 10000 : String(r.weightText || ''),
              r.alternative || ''];
    }),
    category: d.category || null, variants: d.variants || null
  });
}

/* The New sleeve form (D157). A "lib" is the repository's sleeve list; a
   row is the form's own { productId, weightPct, weightText }. */
function svNormName(s) {
  /* a name as stored: trimmed, inner runs of spaces collapsed (D157) */
  return String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
}
function svSameName(a, b) { return svNormName(a).toLowerCase() === svNormName(b).toLowerCase(); }
var SV_WEIGHT_TOLERANCE = 1e-4;     /* percent: the server's 1e-6 as a fraction (sleeveRepo.WEIGHT_TOLERANCE) */
function svWeightsOk(total) { return Math.abs(total - 100) <= SV_WEIGHT_TOLERANCE; }
function svTotalText(t) {
  /* a total in as many places as it takes to see why it is refused:
     99.999, not 100.00; an accepted total reads 100.00 */
  if (!isFinite(t)) return '—';
  if (svWeightsOk(t)) return '100.00';
  for (var places = 2; places <= 4; places += 1) {
    var text = t.toFixed(places);
    if (Math.abs(parseFloat(text) - t) < 1e-9 || ['100.00', '100.000', '100.0000'].indexOf(text) === -1) return text;
  }
  return String(Math.round(t * 1e6) / 1e6);
}
function svPossessive(name) { var n = String(name || ''); return /s$/i.test(n) ? n + '\u2019' : n + '\u2019s'; }
function svJoinAnd(list) {
  var l = (list || []).slice();
  if (l.length < 2) return l.join('');
  return l.slice(0, -1).join(', ') + ' and ' + l[l.length - 1];
}
function svWeightNote(text) {
  /* what is wrong with a weight as typed, or '' when it is a weight */
  var t = String(text == null ? '' : text);
  if (!t.trim()) return '';
  if (/^\s*-\s*(\d+(\.\d*)?|\.\d+)\s*%?\s*$/.test(t)) return 'Must be above zero';
  return isFinite(svWeight(t)) ? (svWeight(t) > 0 ? '' : 'Must be above zero') : 'Not a plain number';
}
function svRowsMatch(rows, s) {
  /* the form's products are exactly a sleeve's, weights included */
  var a = (rows || []), b = (s && s.products) || [];
  if (a.length !== b.length) return false;
  return b.every(function (r) {
    var x = a.filter(function (y) { return y.productId === r.productId; })[0];
    return !!x && isFinite(x.weightPct) && Math.abs(x.weightPct - svPctOf(r.weight)) < 1e-9;
  });
}
function svNameElsewhere(lib, variants, chosen, category, name) {
  /* the sleeves of this name under the types not ticked: 'same' spelling
     (one sleeve offered more widely) or 'case' (differs in capitals only,
     which the library keeps as separate sleeves) */
  if (!category || !svNormName(name)) return [];
  var out = [];
  (variants || []).forEach(function (v) {
    if ((chosen || []).indexOf(v) !== -1) return;
    var hit = (lib || []).filter(function (s) { return svUnder(s, v) && s.category === category && svSameName(s.name, name); })[0];
    if (hit) out.push({ variant: v, name: hit.name, kind: hit.name === svNormName(name) ? 'same' : 'case' });
  });
  return out;
}
function svAvail(lib, fixed, variant, category, name) {
  /* whether a new sleeve can be made under one type: a fixed category
     already holding its sleeve cannot take another, and a name the type
     already has there is that sleeve - never quietly a new edition of it */
  if (!category) return { ok: true };
  var here = (lib || []).filter(function (s) { return svUnder(s, variant) && s.category === category; });
  if ((fixed || []).indexOf(category) !== -1 && here.length) {
    return { ok: false, kind: 'full', reason: category + ' holds one sleeve per implementation type, and '
      + variant + ' already has ' + here[0].name + '.', short: 'Full: already holds ' + here[0].name };
  }
  var nm = String(name || '').trim();
  var clash = nm ? here.filter(function (s) { return svSameName(s.name, nm); })[0] : null;
  if (clash) {
    return { ok: false, kind: 'taken', reason: variant + ' already has a sleeve called ' + clash.name + ' in ' + category
      + '. To give some portfolios a different mix, open ' + clash.name + ' and add an edition.',
      short: 'Already has a sleeve called ' + clash.name + ' here' };
  }
  return { ok: true };
}
function svCategoryFull(lib, fixed, variants, category) {
  return (variants || []).every(function (v) { return !svAvail(lib, fixed, v, category, '').ok; });
}
function svOutcomes(lib, fixed, variants, chosen, category, name) {
  /* per implementation type: what Create will make there, or why not */
  return (variants || []).map(function (v) {
    var a = svAvail(lib, fixed, v, category, name), on = (chosen || []).indexOf(v) !== -1;
    return { variant: v, chosen: on, ok: a.ok, kind: a.kind || null, reason: a.reason || '', short: a.short || '' };
  });
}
function svSourceKey(s) {
  /* what a sleeve holds, in a form that ignores the order its rows were saved in */
  return [s.name, s.label || ''].concat((s.products || []).map(function (r) { return r.productId + ':' + r.weight; }).sort()).join('|');
}
function svSources(lib, f) {
  /* the sleeves a new one can start from: this category, under the types
     chosen (or every type), an identical copy under several types listed
     once with every type it is under */
  var q = String(f.query || '').trim().toLowerCase(), at = {}, out = [];
  var order = f.order || [];
  var pos = function (v) { var i = order.indexOf(v); return i === -1 ? 1e9 : i; };
  (lib || []).filter(function (s) {
    return s.category === f.category && (f.allV || !(f.variants || []).length
      || svTypes(s).some(function (v) { return f.variants.indexOf(v) !== -1; }));
  }).sort(function (a, b) {
    return (pos(svTypes(a)[0]) - pos(svTypes(b)[0])) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0) || ((a.id || 0) - (b.id || 0));
  }).forEach(function (s) {
    var k = svSourceKey(s);
    if (at[k]) {
      svTypes(s).forEach(function (v) { if (at[k].types.indexOf(v) === -1) at[k].types.push(v); });
      at[k].ids.push(s.id); return;
    }
    at[k] = { s: s, types: svTypes(s).slice(), ids: [s.id] }; out.push(at[k]);
  });
  return out.filter(function (e) {
    if (!q) return true;
    if (e.s.name.toLowerCase().indexOf(q) !== -1 || String(e.s.label || '').toLowerCase().indexOf(q) !== -1) return true;
    return (e.s.products || []).some(function (r) { return r.product && String(r.product.name || '').toLowerCase().indexOf(q) !== -1; });
  });
}
function svPctOf(weight) { return Math.round(Number(weight) * 10000) / 100; }
function svSourceMark(src, row) {
  /* a row against the sleeve it was copied from: '' unchanged, 'added', or
     'was 40.00%' for a weight that moved */
  if (!src) return '';
  var o = (src.products || []).filter(function (r) { return r.productId === row.productId; })[0];
  if (!o) return 'added';
  var was = svPctOf(o.weight);
  return isFinite(row.weightPct) && Math.abs(was - row.weightPct) < 1e-9 ? '' : 'was ' + was.toFixed(2) + '%';
}
function svSourceRemoved(src, rows) {
  if (!src) return [];
  return (src.products || []).filter(function (r) { return !(rows || []).some(function (x) { return x.productId === r.productId; }); });
}
function svSourceChanges(src, rows) {
  if (!src) return 0;
  /* the order of what both hold counts too (D201) */
  var both = (rows || []).map(function (r) { return r.productId; }).filter(function (id) {
    return (src.products || []).some(function (o) { return o.productId === id; }); });
  var was = (src.products || []).map(function (o) { return o.productId; }).filter(function (id) { return both.indexOf(id) !== -1; });
  return (rows || []).filter(function (r) { return svSourceMark(src, r); }).length + svSourceRemoved(src, rows).length
    + (both.join('\n') !== was.join('\n') ? 1 : 0);
}
function svPickAction(rowCount, unchanged, pickedId, currentId) {
  /* picking a sleeve to start from: the same one is nothing; with no
     products yet, or only the source's own, it copies; over products the
     desk has entered it asks first */
  if (pickedId === currentId && currentId != null) return 'same';
  return !rowCount || unchanged ? 'copy' : 'ask';
}
function svRowsCost(rows, products) {
  /* the weighted product cost of the form's rows, in percent, and how many
     products the catalogue does not price; no figure until a priced
     product has a weight */
  var c = 0, any = false, unpriced = 0;
  (rows || []).forEach(function (r) {
    var p = products[r.productId], k = p && p.productCost;
    if (typeof k === 'number' && isFinite(k)) { if (isFinite(r.weightPct) && r.weightPct > 0) { any = true; c += r.weightPct / 100 * k; } }
    else unpriced += 1;
  });
  /* and none while a weight is missing or the weights do not make 100: a
     figure from half the weights reads as the sleeve's (D158 review) */
  var complete = (rows || []).length && (rows || []).every(function (r) { return isFinite(r.weightPct) && r.weightPct > 0; })
    && svWeightsOk((rows || []).reduce(function (t, r) { return t + r.weightPct; }, 0));
  return { cost: any && complete ? c : null, unpriced: unpriced };
}
function svRowsCostText(rows, products) {
  var w = svRowsCost(rows, products);
  var figure = w.cost === null ? '—' : (Math.round(w.cost * 100) / 100).toFixed(2) + '%';
  return w.unpriced ? figure + ' · ' + svPlural(w.unpriced, 'product') + ' unpriced' : figure;
}
function svSpread(n) {
  /* n weights at 2dp that make exactly 100, the remainder on the last */
  if (!(n > 0)) return [];
  var base = Math.floor(10000 / n) / 100, out = [];
  for (var i = 0; i < n; i += 1) out.push(i === n - 1 ? Math.round((100 - base * (n - 1)) * 100) / 100 : base);
  return out;
}
function svCategoryProducts(lib, category) {
  /* the products this category's sleeves hold, under any type */
  var seen = {}, out = [];
  (lib || []).forEach(function (s) {
    if (s.category !== category) return;
    (s.products || []).forEach(function (r) { if (!seen[r.productId]) { seen[r.productId] = 1; out.push(r.productId); } });
  });
  return out;
}
function svAddHits(products, f) {
  /* the Add a product dialog's rows: the pool (null for the whole
     catalogue), then the search and the vehicle, style and source filters,
     sorted by name, asset class, cost or minimum with a blank last */
  var q = String(f.query || '').trim().toLowerCase();
  var pool = f.pool ? f.pool.reduce(function (m, id) { m[id] = 1; return m; }, {}) : null;
  var hits = (products || []).filter(function (p) {
    if (pool && !pool[p.productId]) return false;
    if (f.vehicle && p.vehicle !== f.vehicle) return false;
    if (f.style && p.style !== f.style) return false;
    if (f.source && p.source !== f.source) return false;
    if (!q) return true;
    /* and any of its listings' ISINs, SEDOLs, CUSIPs and codes (D207, D218, D220) */
    return [p.name, p.assetClass, p.vehicle, p.productId, p.isin, p.sedol, p.cusip]
      .concat((p.listings || []).map(function (l) { return [l.isin, l.sedol, l.cusip, l.ric, l.code, l.className].join(' '); }))
      .join(' ').toLowerCase().indexOf(q) !== -1;
  });
  var key = f.sort || 'cost', dir = f.dir === 'desc' ? -1 : 1;
  var val = function (p) {
    if (key === 'name') return String(p.name || '').toLowerCase();
    if (key === 'class') return String(p.assetClass || '').toLowerCase() || null;
    if (key === 'min') return typeof p.minimumInvestment === 'number' ? p.minimumInvestment : null;
    return typeof p.productCost === 'number' ? p.productCost : null;
  };
  return hits.sort(function (a, b) {
    var x = val(a), y = val(b), xn = x === null, yn = y === null;
    if (xn && !yn) return 1;
    if (yn && !xn) return -1;
    if (!xn && !yn && x !== y) return x < y ? -dir : dir;
    return String(a.name) < String(b.name) ? -1 : String(a.name) > String(b.name) ? 1 : 0;
  });
}
function svAddRows(rows, ids) {
  /* the products ticked in the dialog, appended without a weight; one the
     sleeve already holds is never added twice */
  var have = {}; (rows || []).forEach(function (r) { have[r.productId] = 1; });
  var out = (rows || []).slice();
  (ids || []).forEach(function (id) { if (!have[id]) { have[id] = 1; out.push({ productId: id, weightPct: NaN, weightText: '' }); } });
  return out;
}

/* ---- the New edition form's pure helpers (D158) ---------------------------
   An edition's rules say which strategic portfolios get it: a list of rules,
   any of which may match (or); within a rule every field it names must match
   (and); within a field any of the values ticked (or). These read the rules
   the way the server does (sleeveRules.matches) against the universe's
   portfolio keys, "USD|Moderate|Full|0" or "USD|All Equity|NA|NA", so the
   form can count, list and map portfolios as the desk ticks. The server
   still decides at save. */
var ED_FIELDS = ['currency', 'riskLevel', 'allocationType', 'excludeRealAssets'];
/* every field a rule may name: the portfolio's three and the custodian /
   entity, which is the scenario's (D193). A portfolio is counted when a rule
   names it at some entity; two editions clash only where they also share an
   entity. */
var ED_ALL = ED_FIELDS.concat(['entity']);
function edFields(key) {
  var p = String(key).split('|');
  /* the switch reads Yes where it is ticked, No where not - and No for an
     all-equity book, which has none (D312) */
  return { key: String(key), currency: p[0], riskLevel: p[1], allocationType: !p[2] || p[2] === 'NA' ? 'NA' : p[2], exRA: p[3] === '1',
           excludeRealAssets: p[3] === '1' ? 'Yes' : 'No' };
}
/* a rule that names nothing matches nothing here: the server refuses it, and
   counting it as "every portfolio" would only mislead while it is half made */
function edRuleLive(r) { return ED_ALL.some(function (f) { return ((r && r[f]) || []).length; }); }
function edMatch(rules, f) {
  return (rules || []).some(function (r) {
    if (!edRuleLive(r)) return false;
    return ED_FIELDS.every(function (k) { var v = r[k] || []; return !v.length || v.indexOf(f[k]) !== -1; });
  });
}
/* the entities the rules claim a portfolio at: null for any, else a list
   (empty where none matches) */
function edEntitiesAt(rules, f) {
  var out = [];
  for (var i = 0; i < (rules || []).length; i++) {
    var r = rules[i];
    if (!edRuleLive(r)) continue;
    if (!ED_FIELDS.every(function (k) { var v = r[k] || []; return !v.length || v.indexOf(f[k]) !== -1; })) continue;
    if (!(r.entity || []).length) return null;
    r.entity.forEach(function (e) { if (out.indexOf(e) === -1) out.push(e); });
  }
  return out;
}
/* whether two rule sets claim a portfolio at a common entity */
function edClashAt(a, b, f) {
  if (!edMatch(a, f) || !edMatch(b, f)) return false;
  var ea = edEntitiesAt(a, f), eb = edEntitiesAt(b, f);
  return ea === null || eb === null || ea.some(function (e) { return eb.indexOf(e) !== -1; });
}
function edApplies(rules, keys) {
  return (keys || []).filter(function (k) { return edMatch(rules, edFields(k)); });
}
/* the words for a value: risk levels by the firm's names, the all-equity
   "allocation" as what it is */
function edValueLabel(field, v, labels) {
  if (field === 'allocationType' && v === 'NA') return 'All equity';
  var m = labels && labels[field];
  return (m && m[v]) || v;
}
function edPortfolioName(key, labels) {
  var f = edFields(key);
  return f.currency + ' ' + edValueLabel('riskLevel', f.riskLevel, labels)
    + (f.allocationType === 'NA' ? '' : ' ' + f.allocationType) + (f.exRA ? ' ex-RAs' : '');
}
function edOrList(values) {
  if (values.length < 2) return values.join('');
  return values.slice(0, -1).join(', ') + ' or ' + values[values.length - 1];
}
/* one rule in words: "GBP portfolios at Moderate risk, Full allocations" */
function edRuleWords(r, labels) {
  var lab = function (f) { return (r[f] || []).map(function (v) { return edValueLabel(f, v, labels); }); };
  var cur = lab('currency'), risk = lab('riskLevel'), alloc = lab('allocationType'), ent = lab('entity');
  var ra = r.excludeRealAssets || [];
  return (cur.length ? edOrList(cur) + ' portfolios' : 'Portfolios in any currency')
    + (risk.length ? ' at ' + edOrList(risk) + ' risk' : ' at any risk level')
    + (alloc.length ? ', ' + edOrList(alloc) + (alloc.length === 1 && alloc[0] === 'All equity' ? '' : ' allocation' + (alloc.length === 1 ? '' : 's')) : ', any allocation')
    + (ra.length === 1 ? (ra[0] === 'Yes' ? ', Exclude Real Assets ticked' : ', Exclude Real Assets not ticked') : '')
    + (ent.length ? ', held at ' + edOrList(ent) : '');
}
function edRulesWords(rules, labels) {
  var live = (rules || []).filter(edRuleLive);
  if (!live.length) return '';
  return live.map(function (r) { return edRuleWords(r, labels); }).join('; or ');
}
/* a rule's values in the vocabulary's order; a field ticking every value is
   the same as one ticking none (any value), so both read as [] */
function edField(r, f, vocab) {
  var all = vocab[f] || [];
  var on = all.filter(function (v) { return ((r && r[f]) || []).indexOf(v) !== -1; });
  return on.length === all.length ? [] : on;
}
/* The grid: currency across, risk level down, one allocation choice for every
   cell. Rules can be drawn on it exactly when every rule names the same
   allocations (none and all of them being the same): then the rules are the
   union of their currency x risk cells, crossed with that one allocation
   choice. Anything else - a rule for Full and another for Core over different
   cells - cannot be drawn without changing what it means, and the grid says
   so instead. */
function edSameList(a, b) { a = a || []; b = b || []; return a.length === b.length && a.every(function (v, i) { return v === b[i]; }); }
function edCoverCells(rules, vocab) {
  /* the currency x risk cells live rules reach, whatever their allocations: a
     rule naming neither currency nor risk level reaches every cell */
  var cells = {};
  var live = (rules || []).filter(edRuleLive);
  (vocab.currency || []).forEach(function (c) {
    (vocab.riskLevel || []).forEach(function (r) {
      if (live.some(function (x) {
        return (!(x.currency || []).length || x.currency.indexOf(c) !== -1) && (!(x.riskLevel || []).length || x.riskLevel.indexOf(r) !== -1);
      })) cells[c + '|' + r] = 1;
    });
  });
  return cells;
}
function edGridOf(rules, vocab) {
  var live = (rules || []).filter(edRuleLive);
  if (!live.length) return { ok: true, alloc: null, exra: null, entity: null, cells: {} };
  var alloc = edField(live[0], 'allocationType', vocab);
  var exra = edField(live[0], 'excludeRealAssets', vocab);
  var entity = edField(live[0], 'entity', vocab);
  for (var i = 1; i < live.length; i++) {
    if (!edSameList(edField(live[i], 'allocationType', vocab), alloc)) {
      return { ok: false, why: 'Rule ' + (i + 1) + ' is for different allocations from rule 1, and the grid shows one allocation choice for all its cells.' };
    }
    if (!edSameList(edField(live[i], 'excludeRealAssets', vocab), exra)) {
      return { ok: false, why: 'Rule ' + (i + 1) + ' says something different about Exclude Real Assets from rule 1, and the grid shows one choice for all its cells.' };
    }
    if (!edSameList(edField(live[i], 'entity', vocab), entity)) {
      return { ok: false, why: 'Rule ' + (i + 1) + ' is for different custodians from rule 1, and the grid shows one choice of custodians for all its cells.' };
    }
  }
  return { ok: true, alloc: alloc.length ? alloc : null, exra: exra.length ? exra : null,
           entity: entity.length ? entity : null, cells: edCoverCells(live, vocab) };
}
/* rules the grid cannot draw, made drawable: the cells they reach, under
   every allocation; null when they reach nothing (nothing to start from) */
function edResetGrid(rules, vocab) {
  var cells = edCoverCells(rules, vocab);
  return Object.keys(cells).length ? { alloc: null, cells: cells } : null;
}
/* a few rules that say exactly what the grid shows: grouped by the currencies
   that share a set of risk levels, or by the risk levels that share a set of
   currencies, whichever gives fewer (not always the fewest possible); a field
   allowing every value is left out, as the server leaves it */
function edRulesOf(grid, vocab) {
  var curs = vocab.currency || [], risks = vocab.riskLevel || [], allocs = vocab.allocationType || [];
  var ents = vocab.entity || [], ras = vocab.excludeRealAssets || [];
  var on = function (c, r) { return !!grid.cells[c + '|' + r]; };
  var exra = grid.exra && grid.exra.length && grid.exra.length < ras.length
    ? ras.filter(function (v) { return grid.exra.indexOf(v) !== -1; }) : null;
  var alloc = grid.alloc && grid.alloc.length && grid.alloc.length < allocs.length
    ? allocs.filter(function (v) { return grid.alloc.indexOf(v) !== -1; }) : null;
  var entity = grid.entity && grid.entity.length && grid.entity.length < ents.length
    ? ents.filter(function (v) { return grid.entity.indexOf(v) !== -1; }) : null;
  var build = function (outer, inner, outerField, innerField, cell) {
    var groups = [];
    outer.forEach(function (o) {
      var set = inner.filter(function (i) { return cell(o, i); });
      if (!set.length) return;
      var sig = set.join('|');
      var g = groups.filter(function (x) { return x.sig === sig; })[0];
      if (g) g.outer.push(o); else groups.push({ sig: sig, outer: [o], inner: set });
    });
    return groups.map(function (g) {
      var r = {};
      if (g.outer.length < outer.length) r[outerField] = g.outer.slice();
      if (g.inner.length < inner.length) r[innerField] = g.inner.slice();
      return r;
    });
  };
  var byCur = build(curs, risks, 'currency', 'riskLevel', function (c, r) { return on(c, r); });
  var byRisk = build(risks, curs, 'riskLevel', 'currency', function (r, c) { return on(c, r); });
  var rules = byRisk.length < byCur.length ? byRisk : byCur;
  return rules.map(function (r) {
    var out = {};
    if (r.currency) out.currency = r.currency;
    if (r.riskLevel) out.riskLevel = r.riskLevel;
    /* every cell and every allocation names every portfolio: said with the
       allocations ticked, so the rule is not empty and the count says why it
       cannot stand */
    if (alloc) out.allocationType = alloc.slice();
    if (exra) out.excludeRealAssets = exra.slice();
    if (entity) out.entity = entity.slice();
    else if (!alloc && !exra && !out.currency && !out.riskLevel) out.allocationType = allocs.slice();
    return out;
  });
}
/* the first live rule that says what an earlier one says, or -1 */
function edDupRule(rules, vocab) {
  var seen = {};
  var list = rules || [];
  for (var i = 0; i < list.length; i++) {
    if (!edRuleLive(list[i])) continue;
    var sig = JSON.stringify(ED_ALL.map(function (f) { return edField(list[i], f, vocab); }));
    if (seen[sig] !== undefined) return i;
    seen[sig] = i;
  }
  return -1;
}
/* each cell of the grid under its allocation choice: how many portfolios it
   holds, how many this edition takes, and which other editions claim them */
function edCells(keys, rules, sibs, vocab, alloc, exra) {
  var out = {};
  (vocab.currency || []).forEach(function (c) {
    (vocab.riskLevel || []).forEach(function (r) { out[c + '|' + r] = { n: 0, mine: 0, claimed: [], clash: 0 }; });
  });
  (keys || []).forEach(function (k) {
    var f = edFields(k);
    if (alloc && alloc.length && alloc.indexOf(f.allocationType) === -1) return;
    if (exra && exra.length && exra.indexOf(f.excludeRealAssets) === -1) return;
    var cell = out[f.currency + '|' + f.riskLevel]; if (!cell) return;
    cell.n += 1;
    var mine = edMatch(rules, f);
    if (mine) cell.mine += 1;
    (sibs || []).forEach(function (s) {
      if (!edMatch(s.rules, f)) return;
      if (cell.claimed.indexOf(s.label) === -1) cell.claimed.push(s.label);
      if (mine && edClashAt(rules, s.rules, f)) cell.clash += 1;
    });
  });
  return out;
}
/* who ends up with what: the portfolios this edition takes, the ones it would
   take from another edition (a clash), what each other edition keeps and
   what is left to the fallback */
function edCoverage(keys, rules, sibs) {
  var mine = [], clash = {}, others = 0, fallback = 0, keeps = {};
  (sibs || []).forEach(function (s) { keeps[s.label] = 0; });
  (keys || []).forEach(function (k) {
    var f = edFields(k), m = edMatch(rules, f);
    var claimers = (sibs || []).filter(function (s) { return edMatch(s.rules, f); });
    if (m) mine.push(k);
    /* a clash is a shared portfolio at a shared entity (D193) */
    var clashing = m ? claimers.filter(function (s) { return edClashAt(rules, s.rules, f); }) : [];
    if (clashing.length) clashing.forEach(function (s) { (clash[s.label] = clash[s.label] || []).push(k); });
    else if (!m && claimers.length) { others += 1; keeps[claimers[0].label] += 1; }
    else if (!m) fallback += 1;
  });
  return { mine: mine, clash: Object.keys(clash).map(function (l) { return { label: l, keys: clash[l] }; }),
           others: others, fallback: fallback, universe: (keys || []).length,
           keeps: (sibs || []).map(function (s) { return { label: s.label, n: keeps[s.label] }; }) };
}
/* "the fallback (129) or the GBP edition (43)": who keeps what they get today */
function edKeepsWords(fallbackN, keeps, hasFallback) {
  var parts = (hasFallback ? ['the fallback (' + fallbackN + ')'] : []).concat((keeps || []).map(function (k) {
    return 'the ' + k.label + ' edition (' + k.n + ')';
  }));
  return edOrList(parts);
}
/* a long list of portfolios, by currency: "GBP 43 · EUR 6" */
function edGroups(keys) {
  var by = {}, order = [];
  (keys || []).forEach(function (k) {
    var c = edFields(k).currency;
    if (!by[c]) { by[c] = []; order.push(c); }
    by[c].push(k);
  });
  return order.map(function (c) { return { currency: c, keys: by[c] }; });
}
/* a label is the edition's name among the sleeve's editions: one per name,
   whatever its spacing or capitals; "fallback" is what the console calls the
   edition without rules */
var ED_RESERVED = ['fallback', 'the fallback'];
function edLabelTaken(label, sibs) {
  var l = svNormName(label).toLowerCase(); if (!l) return null;
  return (sibs || []).filter(function (s) { return svNormName(s.label || '').toLowerCase() === l; })[0] || null;
}
function edLabelReserved(label) { return ED_RESERVED.indexOf(svNormName(label).toLowerCase()) !== -1; }
function edCreateLabel(label, n) {
  var l = svNormName(label);
  return l ? 'Create the ' + l + ' edition for ' + svPlural(n, 'portfolio') : 'Create edition';
}
/* the fallback's products as one string, to know whether it changed under a
   kept draft */
function edProductsSig(s) {
  return s ? JSON.stringify((s.products || []).map(function (r) { return [r.productId, Math.round(Number(r.weight) * 1e6)]; })
    .sort(function (a, b) { return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0; })) : '';
}
/* sleeve-view-helpers-end */

/* the category's colour from the key the allocation chart uses; the two
   categories the key has no slot for take the colours the console already
   gives them elsewhere */
var SV_FALLBACK_COLOUR = { 'Hybrid Fixed Income': '#5E7690', 'Private Equity & Other Private Assets': 'var(--cat-6)' };
function svColour(category) {
  return (App.categoryColour && App.categoryColour(category)) || SV_FALLBACK_COLOUR[category] || '#9AA7B5';
}
function svSw(category) { return '<i class="sv-sw" aria-hidden="true" style="background:' + svColour(category) + '"></i>'; }
function svPct(n) { return (typeof n === 'number' && isFinite(n)) ? money2(n) + '%' : '—'; }
function svOrder() { return { categories: repo.data.categories, variants: repo.data.variants }; }
function svSiblings(s) {
  /* the other editions of its name under any type it is offered under (D179) */
  return (repo.data.sleeves || []).filter(function (x) {
    return x.id !== s.id && x.category === s.category && svShares(x, s)
      && x.name.trim().toLowerCase() === s.name.trim().toLowerCase();
  });
}
function svStatusChip(s) {
  var st = svStatus(s);
  if (st.off) return '<span class="sv-chip off" title="Not offered to PWAs: the implementation page leaves it out">\u2298 ' + esc(st.label) + '</span>';
  return '<span class="sv-chip ' + (st.ok ? 'ok' : 'bad') + '">' + (st.ok ? '\u2713 ' : '! ') + esc(st.label) + '</span>';
}
/* Disable or Enable (D169): a disabled sleeve stays in the library and here,
   and is left out of the implementation page's picker. A fixed category's
   one sleeve is attached by its overlay, so it has no switch. */
function svOfferBtnHtml(s, cls) {
  if (isFixed(s.category)) return '';
  var what = s.name + (s.label ? ' (' + s.label + ')' : '') + ', ' + s.variant;
  return '<button type="button" class="' + cls + (s.disabled ? ' is-off' : '') + '" data-svoffer="' + s.id + '" data-to="' + (s.disabled ? '1' : '0') + '"'
    + (repo.saving ? ' disabled' : '')
    + ' aria-label="' + esc((s.disabled ? 'Enable ' : 'Disable ') + what) + '"'
    + ' title="' + (s.disabled ? 'Offer it to PWAs again' : 'Stop offering it to PWAs. It stays in the library.') + '">'
    + (s.disabled ? 'Enable' : 'Disable') + '</button>';
}
function svEditionChip(s) {
  if (s.label) return '<span class="sv-chip info">Edition: ' + esc(s.label) + '</span>';
  return svSiblings(s).length ? '<span class="sv-chip mute">Fallback edition</span>' : '';
}
function svFixedChip(category) {
  return isFixed(category) ? '<span class="sv-chip mute" title="Attached by its overlay. A type with no sleeve here is not given the overlay.">Overlay \u00b7 one per type at most</span>' : '';
}
/* what taking an overlay category's sleeve away from *types* does (D191):
   a type left with none in the category is not given the overlay */
function svOverlayLoss(entry, types) {
  var left = types.filter(function (v) {
    return !sleevesIn(v, entry.category).some(function (x) { return x.name !== entry.name; });
  });
  return left.length ? 'Its overlay will no longer be applied under ' + left.join(', ')
    + ': ' + entry.category + ' will have no sleeve there.' : '';
}
/* one sleeve shared by several types (D179): an edit changes it under each */
function svSharedChip(s) {
  if (!s.shared) return '';
  var t = svTypes(s), all = t.length === repo.data.variants.length;
  return '<span class="sv-chip info" title="' + esc('One sleeve shared by ' + svJoinAnd(t) + ': a change made under any of them changes it under each') + '">'
    + 'Shared \u00b7 ' + (all ? 'all types' : svPlural(t.length, 'type')) + '</span>';
}
/* The custom workflows (D172): one switch decides whether PWAs may enter
   them at all - custom sleeves and custom portfolios alike. Admins always
   may. It starts off. */
function svAccessHtml() {
  var ca = repo.data.customAccess; if (!ca) return '';
  var on = !!ca.pwas;
  return '<div class="sv-csettings sv-access"><span><b>Custom/Bespoke Allocations and Implementations:</b> '
    + 'Enable/Disable Custom/Bespoke Workflows for PWAs</span>'
    + '<button type="button" class="sv-cswitch' + (on ? ' on' : '') + '" data-svaccess data-to="' + (on ? '0' : '1') + '"'
    + ' aria-pressed="' + on + '"' + (repo.saving ? ' disabled' : '')
    + ' title="' + (on ? 'PWAs can build custom sleeves and custom portfolios.'
                       : 'Only admins can build custom sleeves and custom portfolios; PWAs do not see either.') + '">'
    + 'For PWAs: <b>' + (on ? 'On' : 'Off') + '</b><i aria-hidden="true"></i></button>'
    + (ca.updatedBy ? '<small>Last changed by ' + esc(ca.updatedBy) + ', ' + esc(shortDateTime(ca.updatedAt)) + '</small>' : '')
    + '</div>';
}
/* Lock exported content (D272): on, a download's workbook is protected and
   its deck password-protected and marked final, as every download was; off,
   both are delivered open to editing. One admin switch, in the header, so it
   is in reach from every view; it decides the files downloaded from then on. */
function exportLockHtml(d) {
  var el = d.exportLock; if (!el) return '';
  var on = el.locked !== false;
  return '<span class="repo-lock">'
    + '<button type="button" class="sv-cswitch' + (on ? ' on' : '') + '" data-exportlock data-to="' + (on ? '0' : '1') + '"'
    + ' aria-pressed="' + on + '"' + (repo.saving ? ' disabled' : '')
    + ' title="' + esc((on ? 'On: the workbook and deck from Download proposal are protected; the deck needs a password to edit and is marked final.'
                          : 'Off: the workbook and deck from Download proposal open with no password and can be edited.')
        + ' The repository\'s own exports are never locked.'
        + (el.updatedBy ? ' Last changed by ' + el.updatedBy + ', ' + shortDateTime(el.updatedAt) + '.' : '')) + '">'
    + 'Lock exported content: <b>' + (on ? 'On' : 'Off') + '</b><i aria-hidden="true"></i></button></span>';
}
async function setExportLock(lock) {
  if (repo.saving) return;
  repo.saving = true; repo.error = null; render();
  try {
    var r = await api('POST', '/scenario/repository/export-lock', { locked: lock });
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not change the locking of exports (' + r.status + ')');
    } else {
      repo.data.exportLock = r.body.exportLock;
      if (App.setExportLocked) App.setExportLocked(lock);
      sv.focus = '[data-exportlock]';
      App.announce('polite', lock ? 'Downloads are locked: the workbook is protected and the deck needs a password to edit.'
        : 'Downloads are open: the workbook and the deck can be edited.');
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}
async function setCustomAccess(open) {
  if (repo.saving) return;
  repo.saving = true; repo.error = null; render();
  try {
    var r = await api('POST', '/scenario/repository/custom-access', { open: open });
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not change who may use the custom workflows (' + r.status + ')');
    } else {
      repo.data.customAccess = r.body.customAccess;
      sv.focus = '[data-svaccess]';
      App.announce('polite', open ? 'PWAs can now build custom sleeves and custom portfolios.'
        : 'Custom sleeves and custom portfolios are for admins only.');
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}
function svWhere(variant, category) {
  return '<span class="sv-cell">' + svSw(category) + esc(category) + '</span><span class="sv-dot" aria-hidden="true">\u00b7</span><span>' + esc(variant) + '</span>';
}
/* whether a category under a type can take another sleeve: a fixed one
   already holding its sleeve cannot */
function svRoomIn(variant, category) {
  return !(isFixed(category) && sleevesIn(variant, category).length >= 1);
}
/* where a new sleeve would go from here: the cards' type and category, or
   the table's filters; with no category in hand, none - the form asks (D157) */
function svNewContext() {
  /* from inside the New sleeve form, where the form was opened from (D157 review) */
  if (ncOpen() && (sv.mode === 'table' ? sv.drawer : sv.level === 2) && nc.back) {
    var b = nc.back;
    return { variant: b.variant || null, category: b.category || null };
  }
  /* the table with every type shown names no type: none is ticked for you */
  var variant = sv.mode === 'table' ? (sv.fv || null) : repo.variant;
  var category = sv.mode === 'table' ? sv.fc : (sv.level >= 1 ? repo.category : '');
  return { variant: variant, category: category || null };
}
function svOpenEntry() { return repo.draft && repo.draft.id ? sleeveById(repo.draft.id) : null; }
function svDraftName() {
  var d = repo.draft; if (!d) return '';
  if (d.create) return d.name.trim() || 'New sleeve';
  if (d.edition) return 'New edition of ' + d.name;
  var e = svOpenEntry();
  return e ? e.name + (e.label ? ' (' + e.label + ')' : '') : d.name;
}
/* the draft in words, for the notice that guards it: what is actually being
   edited, a new edition by the label it has been given */
function svDraftWords() {
  var d = repo.draft; if (!d) return 'this sleeve';
  if (d.edition) return d.label.trim() ? 'the new ' + d.label.trim() + ' edition of ' + d.name : 'a new edition of ' + d.name;
  if (d.create) return d.name.trim() ? 'the new sleeve ' + d.name.trim() : 'a new sleeve';
  return svDraftName();
}

/* ---- the bar: the switch, where you are, search and New sleeve --------- */
var SV_ICON_CARDS = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><rect x="1" y="1" width="6" height="6" rx="1.2"/><rect x="9" y="1" width="6" height="6" rx="1.2"/><rect x="1" y="9" width="6" height="6" rx="1.2"/><rect x="9" y="9" width="6" height="6" rx="1.2"/></svg>';
var SV_ICON_TABLE = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><rect x="1" y="2" width="14" height="2.4" rx="1"/><rect x="1" y="6.8" width="14" height="2.4" rx="1"/><rect x="1" y="11.6" width="14" height="2.4" rx="1"/></svg>';
/* The context line is the table's: the cards have their breadcrumb, and a
   second copy of the path above it was noise (D156 QA). */
function svContextHtml() {
  if (sv.mode !== 'table') return '';
  if (repo.query.trim()) return 'Searching every implementation type and category';
  return 'Showing ' + esc(sv.fv || 'every implementation type') + ' \u00b7 ' + esc(sv.fc || 'every category');
}
function svBarHtml() {
  var cards = sv.mode !== 'table';
  /* a full fixed category does not switch New sleeve off: the form opens on
     it, says it is full, and the desk picks another (D157 review) */
  var full = false;
  /* the page in Cards has no list behind it to search: the box stays, so the
     bar never changes shape, but waits */
  var waiting = cards && sv.level === 2;
  /* nothing to search while a new sleeve is being made: the box steps aside,
     keeping its place so the bar keeps its shape (D157 review) */
  var creating = ncFormOpen() && (cards ? sv.level === 2 : sv.drawer);
  return '<div class="sv-bar' + (creating ? ' is-creating' : '') + '">'
    + '<div class="sv-mode" role="group" aria-label="View">'
    + '<button type="button" data-svmode="cards" aria-pressed="' + cards + '">' + SV_ICON_CARDS + 'Cards</button>'
    + '<button type="button" data-svmode="table" aria-pressed="' + !cards + '">' + SV_ICON_TABLE + 'Table</button></div>'
    + '<span class="sv-ctx" id="svCtx">' + svContextHtml() + '</span>'
    + '<label class="repo-find sv-find' + (waiting ? ' is-off' : '') + (creating ? ' is-gone' : '') + '"' + (creating ? ' aria-hidden="true"' : '') + '><span aria-hidden="true">\u2315</span>'
    + '<input type="search" id="repoFind" placeholder="' + (waiting ? 'Go back to search' : 'Search names and products\u2026') + '" autocomplete="off"'
    + ' aria-label="Search sleeves by name, edition or product, across every category and implementation type"'
    + (waiting || creating ? ' disabled tabindex="-1"' : '') + ' value="' + esc(waiting || creating ? '' : repo.query) + '"><kbd aria-hidden="true">/</kbd></label>'
    + '<span class="sv-newwrap">'
    + (full ? '<span class="sv-newwhy" id="svNewWhy">' + esc(at.category) + ' holds one sleeve per type</span>' : '')
    + '<button type="button" class="btn btn-primary sv-new" data-reponew'
    + (full ? ' disabled aria-describedby="svNewWhy"' : '') + (repo.saving && !full ? ' disabled' : '') + '>+ New sleeve</button></span>'
    + '</div>';
}
/* an unsaved draft kept from an earlier visit (F1), offered where it can be
   seen rather than only on the page of the sleeve it belongs to (D156 QA 13) */
function svKeptWhat(k) {
  var label = svNormName(k.draft.label || '');
  return k.key.indexOf('sleeve:') === 0 ? (k.draft.name || 'a sleeve')
    : k.key.indexOf('edition:') === 0 ? (label ? 'the new ' + label + ' edition of ' : 'a new edition of ') + (k.draft.name || 'a sleeve')
    : (k.draft.name ? 'the new sleeve ' + k.draft.name : 'a new sleeve');
}
/* the sleeve a kept draft belongs to, if it is still in the library */
function svKeptTarget(k) {
  var m = /^(sleeve|edition):(\d+)$/.exec(k.key);
  return m ? sleeveById(parseInt(m[2], 10)) : true;
}
function svKeptGoneText(k) {
  var name = k.draft.name || 'The sleeve';
  return k.key.indexOf('edition:') === 0
    ? name + ' was archived after you started ' + svKeptWhat(k) + ', so the edition cannot be added to it. Restore ' + name + ' from the Archive to use these changes, or discard them.'
    : name + ' was archived after you made these changes, so they cannot be opened. Restore it from the Archive to use them, or discard them.';
}
function svKeptOfferHtml() {
  var k = sv.keptOffer;
  if (!k || (repo.draft && draftKeyFor(repo.draft) === k.key)) return '';
  if (!svKeptTarget(k)) {
    return '<div class="sv-kept is-gone" role="status"><span>' + esc(svKeptGoneText(k)) + '</span>'
      + '<button type="button" class="btn" data-repoview="archive">Open the Archive</button>'
      + '<button type="button" class="btn" data-svkeptdrop>Discard</button></div>';
  }
  var what = svKeptWhat(k);
  return '<div class="sv-kept" role="status"><span>You have unsaved changes to <b>' + esc(what) + '</b>, kept from '
    + esc(clockTime(k.at)) + '.</span><button type="button" class="btn btn-primary" data-svkeptopen>Open them</button>'
    + '<button type="button" class="btn" data-svkeptdrop>Discard</button></div>';
}

/* ---- cards ---------------------------------------------------------------- */
function svTypesHtml() {
  return '<div class="sv-types" role="group" aria-label="Implementation type">'
    + repo.data.variants.map(function (v) {
        return '<button type="button" data-repovariant="' + esc(v) + '" aria-pressed="' + (v === repo.variant) + '">' + esc(v) + '</button>';
      }).join('') + '</div>';
}
function svTilesHtml() {
  return '<div class="sv-tiles">' + repo.data.categories.map(function (c) {
    var list = sleevesIn(repo.variant, c), names = [];
    list.forEach(function (s) { if (names.indexOf(s.name) === -1) names.push(s.name); });
    var withheld = list.filter(function (s) { return !svStatus(s).ok && !s.disabled; }).length;
    var off = list.filter(function (s) { return s.disabled; }).length;
    var editions = list.length - names.length;
    return '<button type="button" class="sv-tile" data-svtile="' + esc(c) + '" style="--cc:' + svColour(c) + '">'
      + '<span class="sv-tile-h">' + esc(c) + '</span>'
      + '<span class="sv-tile-n"><b>' + names.length + '</b> ' + (names.length === 1 ? 'sleeve' : 'sleeves')
      + (editions ? ' <span class="sv-tile-e">+ ' + svPlural(editions, 'edition') + '</span>' : '') + '</span>'
      + '<span class="sv-tile-names">' + (names.length
          ? esc(names.slice(0, 4).join(' \u00b7 ')) + (names.length > 4 ? ' \u00b7 +' + (names.length - 4) + ' more' : '')
          : 'No sleeve yet') + '</span>'
      + ((isFixed(c) || withheld || off) ? '<span class="sv-tile-c">' + svFixedChip(c)
          + (withheld ? '<span class="sv-chip bad">' + withheld + ' withheld</span>' : '')
          + (off ? '<span class="sv-chip off">' + off + ' disabled</span>' : '') + '</span>' : '')
      + '</button>';
  }).join('') + '</div>';
}
function svCardHtml(s, why) {
  var rows = (s.products || []).map(function (r) {
    return '<span class="sv-card-r"><span>' + esc(r.product ? r.product.name : r.productId) + '</span><b>' + money2(r.weight * 100) + '%</b></span>';
  }).join('');
  return '<div class="sv-cardw' + (s.disabled ? ' off' : '') + '">'
    + '<button type="button" class="sv-card" data-svcard="' + s.id + '" data-svmenu="' + s.id + '">'
    + '<span class="sv-card-h"><b>' + esc(s.name) + '</b>' + svEditionChip(s) + svSharedChip(s) + '</span>'
    + (why !== undefined ? '<span class="sv-card-w">' + svWhere(s.variant, s.category) + '</span>'
        + (why ? '<span class="sv-card-why">' + esc(why.charAt(0).toUpperCase() + why.slice(1)) + '</span>' : '') : '')
    + '<span class="sv-card-p">' + rows + '</span>'
    + '<span class="sv-card-f">' + svStatusChip(s) + '<small>' + svPlural(s.products.length, 'product')
    + ' \u00b7 weighted cost ' + esc(svCostText(s)) + '</small></span></button>'
    + svOfferBtnHtml(s, 'sv-offbtn') + '</div>';
}
function svCrumbsHtml() {
  var h = '<nav class="sv-crumbs" aria-label="Where you are">';
  if (sv.level === 0) return h + '<b>Choose a category</b><span class="sv-hint">then a sleeve</span></nav>';
  h += '<button type="button" data-svcrumb="0">All categories \u00b7 ' + esc(repo.variant) + '</button>';
  var creating = repo.draft && repo.draft.create && sv.level === 2;
  var category = creating ? repo.draft.category : repo.category;
  /* a new sleeve whose category is not chosen yet has no category to go up to */
  if (category) {
    h += '<span class="sv-sep" aria-hidden="true">\u203a</span>';
    h += sv.level === 1 ? '<b aria-current="page">' + esc(category) + '</b>'
                        : '<button type="button" data-svcrumb="1">' + esc(category) + '</button>';
  }
  if (sv.level === 2) h += '<span class="sv-sep" aria-hidden="true">\u203a</span><b aria-current="page">' + esc(svDraftName()) + '</b>';
  return h + '</nav>';
}
function svHitsHtml() {
  var hits = sleeveHits();
  if (!hits.length) {
    return '<p class="sv-none">Nothing matches \u201c' + esc(repo.query.trim()) + '\u201d in any category or implementation type.</p>';
  }
  return '<h3 class="sv-h3">' + svPlural(hits.length, 'sleeve') + ' match \u201c' + esc(repo.query.trim()) + '\u201d</h3>'
    + '<p class="sv-hint">Across every implementation type and category. Clear the search to go back to the categories.</p>'
    + '<div class="sv-cards">' + hits.map(function (h) { return svCardHtml(h.s, h.why); }).join('') + '</div>';
}
function svCardsBodyHtml() {
  if (repo.query.trim() && sv.level < 2) return svHitsHtml();
  if (sv.level === 0) {
    return svCrumbsHtml() + '<div class="sv-row">' + svTypesHtml() + '</div>' + svAccessHtml()
      + svTilesHtml();
  }
  if (sv.level === 1) {
    var list = sleevesIn(repo.variant, repo.category);
    return svCrumbsHtml()
      + '<div class="sv-cathead"><h3 class="sv-h3" id="svCatTitle" tabindex="-1">' + svSw(repo.category) + esc(repo.category) + '</h3>'
      + '<span class="sv-hint">' + svPlural(svByName(list).length, 'sleeve') + (list.length > svByName(list).length ? ' and ' + svPlural(list.length - svByName(list).length, 'edition') : '')
      + ' under ' + esc(repo.variant) + '</span>'
      + svFixedChip(repo.category) + '<span class="spacer"></span>' + svTypesHtml() + '</div>'
      + (list.length ? '<div class="sv-cards">' + svByName(list).map(function (g) { return g.map(function (s) { return svCardHtml(s); }).join(''); }).join('') + '</div>'
                     : '<p class="sv-none">No sleeve in ' + esc(repo.category) + ' under ' + esc(repo.variant) + ' yet. Use + New sleeve to make one.'
                       + (isFixed(repo.category) ? ' Until there is one, its overlay is not applied under ' + esc(repo.variant) + '.' : '') + '</p>');
  }
  return svCrumbsHtml() + svPageHtml(false);
}

/* ---- the sleeve page: read first, edit on request ----------------------- */
function svSection(title, sub, body, cls) {
  return '<section class="sv-sect' + (cls ? ' ' + cls : '') + '"><h4 class="sv-sect-h">' + esc(title)
    + (sub ? ' <small>' + esc(sub) + '</small>' : '') + '</h4><div class="sv-sect-b">' + body + '</div></section>';
}
/* The order shown on a sleeve's page while a move there is not saved yet
   (D201): its rows can be moved where they are read, and Save order puts
   the new order in force as a version, as the editor's Save does. */
function svOrdered(entry) {
  if (!sv.order || sv.order.id !== entry.id) return entry.products;
  return sv.order.ids.map(function (id) {
    return entry.products.filter(function (r) { return r.productId === id; })[0];
  }).filter(Boolean);
}
function svMoveRead(entry, from, to) {
  var ids = svOrdered(entry).map(function (r) { return r.productId; });
  if (from === to || from < 0 || to < 0 || from >= ids.length || to >= ids.length) return false;
  var id = ids.splice(from, 1)[0];
  ids.splice(to, 0, id);
  var same = ids.join('\n') === entry.products.map(function (r) { return r.productId; }).join('\n');
  sv.order = same ? null : { id: entry.id, ids: ids };
  var p = entry.products.filter(function (r) { return r.productId === id; })[0];
  App.announce('polite', ((p && p.product) ? p.product.name : id) + ' is now row ' + (to + 1) + ' of ' + ids.length
    + (same ? ', the order saved.' : '. Save order to keep it.'));
  return true;
}
/* held while unsaved changes kept from before are waiting to be restored
   or discarded: a save here would put them out of reach */
function svMoveHeld() { return repo.saving || !!repo.kept; }
function svMoveHtml(i, count, name) {
  var label = esc(name || 'product'), held = svMoveHeld();
  return '<span class="repo-mv"><span class="repo-grip"' + (held ? '' : ' draggable="true"') + ' data-svgrip="' + i + '" title="'
    + (held ? 'Restore or discard the kept changes first' : 'Drag to move') + '" aria-hidden="true">⋮⋮</span>'
    + '<button type="button" class="repo-mb" data-svmove="' + i + '|-1"' + (i && !held ? '' : ' disabled') + ' aria-label="Move ' + label + ' up">↑</button>'
    + '<button type="button" class="repo-mb" data-svmove="' + i + '|1"' + (i < count - 1 && !held ? '' : ' disabled') + ' aria-label="Move ' + label + ' down">↓</button></span>';
}
function svOrderBarHtml(entry) {
  if (!sv.order || sv.order.id !== entry.id) return '';
  return '<div class="sv-orderbar" role="status"><span><b>New order, not saved.</b> The implementation table, the workbook and the deck follow it once it is saved.</span>'
    + '<button type="button" class="btn btn-primary" data-svorder="save"' + (repo.saving ? ' disabled' : '') + '>' + (repo.saving ? 'Saving\u2026' : 'Save order') + '</button>'
    + '<button type="button" class="btn" data-svorder="undo"' + (repo.saving ? ' disabled' : '') + '>Undo</button></div>';
}
async function svSaveOrder() {
  var entry = svOpenEntry(), d = repo.draft;
  if (!entry || !d || !sv.order || sv.order.id !== entry.id || svMoveHeld()) return;
  var ids = sv.order.ids;
  d.products.sort(function (a, b) { return ids.indexOf(a.productId) - ids.indexOf(b.productId); });
  sv.order = null;
  if (draftProblems().length) { markDirty(); sv.editing = true; render(); return; }
  await saveDraft();
  /* what the server refused is said in the editor, with the order kept */
  if (repo.stale || repo.error || repo.fieldError) { markDirty(); sv.editing = true; render(); }
}
function svProductsHtml(entry, movable) {
  var list = svOrdered(entry);
  var rows = list.map(function (r, i) {
    var p = r.product, row = p ? catRow(p.productId) : null;
    var facts = p ? [p.assetClass, p.vehicle, p.style, p.source, p.liquidity].filter(Boolean).join(' \u00b7 ') : 'Not in the catalogue';
    var w = r.weight * 100;
    /* the product held below its minimum (D192) */
    var alt = r.alternative ? (r.alternativeProduct ? r.alternativeProduct.name : r.alternative + ' (not in the catalogue)') : '';
    return '<tr' + (movable ? ' data-svrow="' + i + '"' : '') + '>'
      + (movable ? '<td class="nc-mvc">' + svMoveHtml(i, list.length, p ? p.name : r.productId) + '</td>' : '')
      + '<td>' + (p ? '<button type="button" class="sv-plink" data-svprod="' + esc(r.productId) + '" title="Open its card: what a proposal holds of it">' + esc(p.name) + '</button>' : '<b>' + esc(r.productId) + '</b>')
      + '<small' + (p ? '' : ' class="warn"') + '>' + esc(facts) + '</small>'
      + (alt ? '<small class="sv-alt' + (r.alternativeProduct ? '' : ' warn') + '">Below its minimum, holds '
          + (r.alternativeProduct ? '<button type="button" class="sv-plink sm" data-svprod="' + esc(r.alternative) + '">' + esc(alt) + '</button>' : esc(alt)) + '</small>' : '') + '</td>'
      + '<td class="num">' + (p ? svPct(p.productCost) : '—') + '</td>'
      + '<td class="num">' + (p ? esc(catMoney(p.minimumInvestment)) : '—')
      + (row && row.tooBig ? ' <span class="sv-chip warn" title="Above the mandate open in the tool">above mandate</span>' : '') + '</td>'
      + '<td class="num"><span class="sv-wbar" aria-hidden="true"><i style="width:' + Math.max(0, Math.min(100, w)) + '%"></i></span>' + money2(w) + '%</td></tr>';
  }).join('');
  var t = entry.products.reduce(function (a, r) { return a + r.weight * 100; }, 0);
  var ok = entry.products.length && Math.abs(t - 100) <= 0.005;
  return (movable ? svOrderBarHtml(entry) : '') + '<div class="sv-ptwrap"><table class="sv-pt' + (movable ? ' sv-movable' : '') + '"><thead><tr>'
    + (movable ? '<th scope="col"><span class="sr-only">Order</span></th>' : '') + '<th scope="col">Product</th><th scope="col" class="num">Cost</th>'
    + '<th scope="col" class="num">Minimum</th><th scope="col" class="num">Weight</th></tr></thead><tbody>' + rows + '</tbody>'
    + '<tfoot><tr>' + (movable ? '<td></td>' : '') + '<td>Total <span class="sv-hint">\u00b7 weighted product cost ' + esc(svCostText(entry)) + '</span></td><td></td><td></td>'
    + '<td class="num ' + (ok ? 'ok' : 'bad') + '">' + money2(t) + '% ' + (ok ? '\u2713' : '\u2717') + '</td></tr></tfoot></table></div>';
}
function svWhoHtml(entry) {
  var sibs = svSiblings(entry), text;
  /* who keeps what, counted against every strategic portfolio (D158 review) */
  var others = sibs.filter(function (x) { return x.label && (x.rules || []).length; })
    .map(function (x) { return { label: x.label, rules: x.rules }; });
  var hasFb = entry.fallback || sibs.some(function (x) { return x.fallback; });
  if (entry.label) {
    var cov = neHasKeys() ? edCoverage(neKeys(), entry.rules, others) : null;
    text = 'The <b>' + esc(entry.label) + '</b> edition applies to <b>' + (entry.applies == null ? 'some strategic portfolios'
        : svPlural(entry.applies, 'strategic portfolio')) + '</b>'
      + (entry.rules && entry.rules.length ? ': ' + esc(edRulesWords(entry.rules, neLabels())) : '')
      + '. Every other portfolio gets ' + (cov ? esc(edKeepsWords(cov.fallback, cov.keeps.filter(function (k) { return k.n; }), hasFb))
        : 'the fallback edition of ' + esc(entry.name)) + '.';
  } else if (sibs.length) {
    var left = neHasKeys() ? edCoverage(neKeys(), [], others).fallback : null;
    text = 'This is the <b>fallback</b>: it applies wherever no other edition of ' + esc(entry.name) + ' does'
      + (left === null ? '' : ', which is <b>' + svPlural(left, 'strategic portfolio') + '</b> today') + '. Other editions: '
      + sibs.map(function (x) {
          return '<b>' + esc(x.label || 'fallback') + '</b>' + (x.applies != null ? ' (' + svPlural(x.applies, 'portfolio') + ')' : '');
        }).join(', ') + '.';
  } else {
    text = 'One version for every portfolio under ' + esc(entry.variant) + '. An <b>edition</b> is a variant of this sleeve for '
      + 'particular portfolios, such as GBP portfolios; PWAs pick the sleeve by name and get the edition for their portfolio.';
  }
  return '<p class="sv-p">' + text + '</p>'
    + '<button type="button" class="btn" data-repoedition="' + entry.id + '"' + (repo.saving ? ' disabled' : '') + '>+ Add an edition for particular portfolios</button>';
}
/* Where it is offered (D179): the types it is shared by; a type with a
   sleeve of the name of its own, which is a separate sleeve; and the types
   it can be shared with. Sharing it is the same sleeve under one more type;
   a shared one can give a type a copy of its own, or stop being offered
   there. None of it is a new version. */
function svOfferedHtml(entry, fixed) {
  var mine = svTypes(entry);
  var separate = (entry.offeredUnder || []).filter(function (v) { return mine.indexOf(v) === -1; });
  var more = repo.data.variants.filter(function (v) { return mine.indexOf(v) === -1 && separate.indexOf(v) === -1; });
  var sameTypes = svSiblings(entry).filter(function (x) { return svTypes(x).join('|') === mine.join('|'); }).length;
  var out = mine.map(function (v) { return '<span class="sv-chip info">' + esc(v) + '</span>'; }).join(' ')
    + separate.map(function (v) {
        return ' <span class="sv-chip mute" title="' + esc(v + ' has a sleeve of this name of its own: a separate sleeve, which an edit here does not change') + '">'
          + esc(v) + ' \u00b7 its own</span>';
      }).join('')
    + more.map(function (v) {
        var blocked = fixed && sleevesIn(v, entry.category).some(function (x) { return x.name !== entry.name; });
        return ' <button type="button" class="btn sv-offer" data-svshare="' + esc(v) + '"'
          + (blocked || repo.saving ? ' disabled' : '')
          + ' title="' + esc(blocked ? entry.category + ' already holds its one sleeve under ' + v
                                     : 'The same sleeve, offered under ' + v + ' too: an edit made under either changes both') + '">'
          + '+ Share with ' + esc(v) + '</button>';
      }).join('');
  if (mine.length > 1) {
    out += '<p class="sv-hint sv-shared-note">One sleeve shared by ' + svPlural(mine.length, 'type')
      + ': a change made under any of them changes it under each'
      + (sameTypes ? ', and its ' + svPlural(sameTypes, 'other edition') + ' move with it' : '') + '.</p>'
      + '<div class="sv-split"><label for="svSplitType">Make one differ</label>'
      + '<select id="svSplitType" data-svsplittype>' + mine.map(function (v) {
          var pick = mine.indexOf(sv.splitType) !== -1 ? sv.splitType : repo.variant;
          return '<option value="' + esc(v) + '"' + (v === pick ? ' selected' : '') + '>' + esc(v) + '</option>';
        }).join('') + '</select>'
      + '<button type="button" class="btn" data-svsplit' + (repo.saving ? ' disabled' : '')
      + ' title="That type gets a copy of its own, separate from then on; the rest still share this one">Give it its own copy</button>'
      + '<button type="button" class="btn btn-ghost" data-svunshare' + (repo.saving ? ' disabled' : '')
      + ' title="Stop offering it under that type; the rest still share it'
      + (fixed ? '. That type is then not given its overlay' : '') + '">Stop offering it there</button>'
      + '</div>';
  }
  return out;
}
function svDetailsHtml(entry) {
  var fixed = isFixed(entry.category);
  var offer = svOfferedHtml(entry, fixed);
  var archive;
  if (repo.confirmDelete) {
    archive = editorTopHtml(entry, fixed);
  } else {
    archive = '<button type="button" class="btn btn-danger" data-repodelete' + (repo.saving ? ' disabled' : '') + '>Archive this sleeve\u2026</button>'
      + '<span class="sv-hint">It keeps its history and can be restored from the Archive.'
      + (fixed ? ' Under a type left with no sleeve in ' + esc(entry.category) + ', its overlay is not applied.' : '') + '</span>';
  }
  return '<dl class="sv-kv">'
    + '<dt>Note to PWAs</dt><dd>' + (entry.note ? esc(entry.note) : '<span class="sv-hint">None</span>') + '</dd>'
    + '<dt>Offered under</dt><dd class="sv-offers" id="svOffers" tabindex="-1">' + offer + '</dd>'
    + '<dt>Offered to PWAs</dt><dd class="sv-offrow">' + (fixed
        ? '<span class="sv-hint">Always, under the types it is offered under: its overlay attaches it to every proposal there.</span>'
        : (entry.disabled
            ? '<span class="sv-chip off">\u2298 Disabled</span> <span class="sv-hint">' + (entry.disabledBy ? 'by ' + esc(entry.disabledBy) + ' ' : '')
              + esc(shortDateTime(entry.disabledAt)) + ' \u00b7 left out of the implementation page\u2019s picker</span> '
            : '<span class="sv-chip ok">\u2713 Yes</span> <span class="sv-hint">in the implementation page\u2019s picker</span> ')
          + svOfferBtnHtml(entry, 'btn')) + '</dd>'
    + '<dt>This version</dt><dd>Created ' + esc(shortDateTime(entry.createdAt)) + (entry.createdBy ? ' by ' + esc(entry.createdBy) : '')
    + ' <span class="sv-hint">\u00b7 saving a change puts this version in the Archive</span></dd>'
    + (entry.firstCreatedAt && entry.firstCreatedAt !== entry.createdAt
        ? '<dt>First created</dt><dd>' + esc(shortDateTime(entry.firstCreatedAt)) + '</dd>' : '')
    + '<dt>Vehicles</dt><dd>' + esc(svVehicles(entry).join(', ') || '—') + '</dd>'
    + '</dl><div class="sv-archive">' + archive + '</div>';
}
function svReadHtml(entry, inDrawer) {
  var serverProblems = entry.problems && entry.problems.length
    ? '<div class="repo-notice sv-notice" role="status">' + entry.problems.map(esc).join(' ')
      + ' The sleeve is withheld from the pickers until this is fixed.</div>' : '';
  /* in the drawer its header names the sleeve, so the page does not again */
  return '<div class="sv-head"><div class="sv-head-t">'
    + (inDrawer ? '' : '<h3 id="svTitle" tabindex="-1">' + esc(entry.name) + '</h3>')
    + '<p class="sv-where">' + svWhere(entry.variant, entry.category) + '</p>'
    + '<p class="sv-chips">' + svStatusChip(entry) + svEditionChip(entry) + svSharedChip(entry) + svFixedChip(entry.category) + '</p></div>'
    + '<button type="button" class="btn btn-primary sv-edit-btn" data-svedit' + (repo.saving ? ' disabled' : '') + '>Edit sleeve</button></div>'
    + keptNoticeHtml() + serverProblems
    + (sv.createdEdition && sv.createdEdition.id === entry.id
        ? '<div class="nc-done" role="status"><b>\u2713 Created the ' + esc(sv.createdEdition.label) + ' edition of ' + esc(sv.createdEdition.name)
          + ' for ' + svPlural(sv.createdEdition.applies || 0, 'strategic portfolio') + '.</b> PWAs who pick ' + esc(sv.createdEdition.name)
          + ' for one of them now get these products' + (sv.createdEdition.keeps ? '; every other portfolio keeps what it had: ' + esc(sv.createdEdition.keeps) + '.' : '.')
          + ' <span class="sv-hint">This note shows until you leave this edition.</span></div>' : '')
    + (sv.createdFrom && sv.createdFrom.ids.indexOf(entry.id) !== -1
        ? '<div class="nc-done" role="status"><b>\u2713 Created ' + esc(sv.createdFrom.made) + ' under ' + esc(svJoinAnd(sv.createdFrom.under)) + '.</b>'
          + (sv.createdFrom.name ? ' Started from ' + esc(sv.createdFrom.name) + (sv.createdFrom.variant ? ' (' + esc(sv.createdFrom.variant) + ')' : '')
              + '; it is a separate sleeve, so changes to ' + esc(sv.createdFrom.name) + ' will not change it.' : '')
          + ' <span class="sv-hint">This note shows until you leave this sleeve.</span></div>' : '')
    + svSection('What it holds', svPlural(entry.products.length, 'product')
        + (entry.products.length > 1 ? (repo.kept ? ' \u00b7 restore or discard the kept changes to reorder' : ' \u00b7 drag or use the arrows to reorder') : ''), '<div id="svHolds">' + svProductsHtml(entry, entry.products.length > 1) + '</div>')
    + svSection('Who gets it', 'editions', svWhoHtml(entry))
    + svSection('Details', '', svDetailsHtml(entry))
    + historyPanelHtml(entry.id, entry.revisions);
}
function svSaveLabel() {
  var d = repo.draft;
  if (repo.saving) return 'Saving\u2026';
  return d && d.create ? 'Create sleeve' : (d && d.edition ? 'Create edition' : 'Save sleeve');
}
/* what the editing controls say, most urgent first: a save in flight, what
   the server refused, someone else's newer save, the first problem with the
   draft, then a warning that does not block, then the state */
function svStateHtml() {
  if (repo.saving) return '<span class="repo-state">Saving\u2026</span>';
  if (repo.stale) return '<span class="repo-state is-bad">' + esc(repo.stale) + '</span>';
  if (repo.fieldError) return '<span class="repo-state is-bad">' + esc(repo.fieldError.message) + '</span>';
  if (repo.error && repo.draft) return '<span class="repo-state is-bad">' + esc(repo.error) + '</span>';
  var p = repo.dirty ? draftProblems() : [];
  if (p.length) return '<span class="repo-state is-bad">' + esc(p[0]) + '</span>';
  var warn = repo.dirty ? renameWarning() : '';
  if (warn) return '<span class="repo-state is-warn">' + esc(warn) + '</span>';
  return saveStateHtml() || '<span class="repo-state">No changes yet</span>';
}
function svCancelLabel() {
  if (repo.dirty) return 'Discard changes';
  return repo.draft && repo.draft.id ? 'Done' : 'Cancel';
}
function svCanSave() {
  return !!repo.draft && repo.dirty && !draftProblems().length && !repo.saving && !repo.stale;
}
/* the editing controls: a bar over the page in Cards, the drawer's footer in
   Table. The message takes the room and wraps; the actions stay right. While
   the unsaved-changes notice is up its Discard is the only one on screen. */
function svEditControlsHtml() {
  return '<span class="sv-state" data-svstate>' + svStateHtml() + '</span>'
    + '<span class="sv-actions">'
    + (repo.stale ? '<button type="button" class="btn" data-svreload>Reload the sleeve</button>' : '')
    + (repo.leaving ? '' : '<button type="button" class="btn" data-svcancel>' + svCancelLabel() + '</button>')
    + '<button type="button" class="btn btn-primary" data-reposave' + (svCanSave() ? '' : ' disabled') + '>' + svSaveLabel() + '</button>'
    + '</span>';
}
function svPageHtml(inDrawer) {
  var d = repo.draft;
  if (!d) return '<p class="sv-none">Choose a sleeve.</p>';
  if (d.create) {
    /* the New sleeve form carries its own Create and Cancel, in its summary (D157) */
    return (inDrawer ? '' : '<div class="sv-head nc-head"><div class="sv-head-t"><h3 id="svTitle" tabindex="-1">New sleeve</h3>'
        + '<p class="sv-where">' + (d.category ? svWhere((d.variants || []).join(', ') || repo.variant, d.category) : 'Choose where it goes, then what it holds') + '</p></div></div>')
      + svCreateHtml();
  }
  /* the New edition form carries its own Create and Cancel too (D158) */
  if (d.edition) return neFormHtml(inDrawer);
  if (svEditing(d, sv.editing, repo.dirty)) {
    var title = d.edition ? 'New edition of ' + d.name : 'Editing this sleeve';
    return (inDrawer ? '' : '<div class="sv-editbar" role="region" aria-label="Editing"><b class="sv-editbar-t">' + esc(title) + '</b>'
        + svEditControlsHtml() + '</div>')
      + '<div class="sv-edit repo-ed">' + editorHtml() + '</div>';
  }
  var entry = svOpenEntry();
  return entry ? svReadHtml(entry, inDrawer) : '<p class="sv-none">Choose a sleeve.</p>';
}

/* ---- the New sleeve form (D157) -------------------------------------------
   Option 11 of proposals/new-sleeve-card.html: one form, a live summary
   pinned beside it, and a switch at the top - start blank, or from a copy of
   a sleeve already in the library. Where it goes (category and types) comes
   first and is chosen in plain sight, each type saying whether a sleeve can
   be made there and why not; products come from an Add a product dialog
   that searches or browses the catalogue; and the summary says exactly what
   Create will make, type by type, before it is pressed.

   The draft is repo.draft as for every sleeve (create: true, with its
   category, variants, startFrom and sourceId), so the unsaved-changes guard,
   the kept draft and the save path are the ones the console already has.
   What only the form needs while it is open - the source search, a question
   it is asking, the dialog - is here. */
var NC_START_KEY = 'pmg.repository.newSleeveStart';
var nc = {
  srcq: '', allV: false,         /* the source list's search, and every type rather than the chosen ones */
  ask: null,                     /* a sleeve id: "replace your products with its?" is on screen */
  lost: '', keptNote: '',        /* why a comparison with a source stopped */
  tried: false,                  /* Create was pressed: every problem shows */
  dlg: null,                     /* the Add a product dialog, open */
  back: null                     /* where Cancel returns to */
};
var NC_SEG = ['#16243A', '#1F5FBF', '#5E8FD6', '#2E7D6B', '#B3741C', '#7A4DA8', '#5E7690', '#A33A3A'];
function ncStartDefault() {
  try { return window.localStorage.getItem(NC_START_KEY) === 'existing' ? 'existing' : 'blank'; } catch (e) { return 'blank'; }
}
function ncReset() {
  nc.srcq = ''; nc.allV = false; nc.ask = null; nc.lost = ''; nc.keptNote = ''; nc.addedNote = false;
  nc.tried = false; nc.dlg = null; nc.touched = false;
  nc.which = false; nc.alloc = null; nc.exra = null; nc.entity = null; nc.gridAt = null; nc.undo = null; nc.clashAll = false;   /* the New edition form's (D158) */
}
function ncOpen() { return !!(repo.draft && repo.draft.create); }
function ncProducts() {
  var map = {}; (repo.data.products || []).forEach(function (p) { map[p.productId] = p; });
  return map;
}
function ncSource(d) {
  if (!d || d.sourceId == null) return null;
  var s = sleeveById(d.sourceId); if (s) return s;
  /* the copy picked was archived; an identical copy under another type is the same source */
  var others = (d.sourceIds || []).map(sleeveById).filter(Boolean);
  return others[0] || null;
}
/* the ids of every identical copy of a sleeve in its category, so archiving one keeps the comparison */
function ncCopyIds(s) {
  var key = svSourceKey(s);
  return repo.data.sleeves.filter(function (x) { return x.category === s.category && svSourceKey(x) === key; }).map(function (x) { return x.id; });
}
/* a kept draft read back: weights stored as '' are blank, not zero; a source
   no longer in the library stops being compared, and says so */
function ncRevive(d) {
  if (!d) return d;
  (d.products || []).forEach(function (r) {
    if (typeof r.weightPct !== 'number') r.weightPct = (r.weightPct === '' || r.weightPct == null) ? NaN : svWeight(r.weightPct);
  });
  if ((d.create || d.edition) && d.sourceId != null && !ncSource(d)) {
    nc.lost = d.edition ? 'The fallback this edition was copied from is no longer in the library, so your products are no longer compared with it.'
      : (d.sourceName || 'The sleeve this started from') + ' is no longer in the library, so your products are no longer compared with it.';
    d.sourceId = null; d.sourceIds = null;
  } else if (d.create && ncSource(d)) {
    d.sourceId = ncSource(d).id;
  }
  if (d.edition) {
    /* a draft kept before D158 had no rule to tick in */
    if (!(d.rules || []).length) d.rules = [neBlankRule()];
    var fbNow = ncSource(d);
    if (fbNow && d.edition.fbSig && edProductsSig(fbNow) !== d.edition.fbSig) {
      nc.lost = 'The fallback of ' + d.name + ' has changed since you started this edition, so the markers now compare your products with what it holds today.';
      d.edition.fbSig = edProductsSig(fbNow);
    }
  }
  return d;
}
function ncAvail(v, d) { return svAvail(repo.data.sleeves, repo.data.fixedCategories, v, d.category, d.name); }
function ncTotal(d) { return d.products.reduce(function (a, r) { return a + (isFinite(r.weightPct) ? r.weightPct : 0); }, 0); }
/* what stands between the form and Create, by field, in the order the form asks */
function ncProblems(d) {
  var out = [], lib = repo.data.sleeves, fixed = repo.data.fixedCategories;
  if (!d.category) out.push({ f: 'cat', m: 'Choose a category.' });
  else if (svCategoryFull(lib, fixed, repo.data.variants, d.category)) {
    out.push({ f: 'cat', loud: true, m: d.category + ' holds its one sleeve under every implementation type. Choose another category.' });
  }
  if (!(d.variants || []).length) out.push({ f: 'vars', m: 'Choose at least one implementation type.' });
  (d.variants || []).forEach(function (v) {
    var a = ncAvail(v, d);
    if (!a.ok) out.push({ f: 'vars', clash: true, m: a.reason + ' Untick ' + v + (a.kind === 'taken' ? ' or change the name.' : '.') });
  });
  if (!svNormName(d.name)) out.push({ f: 'name', m: 'Give the sleeve a name.' });
  return out.concat(ncRowsProblems(d));
}
/* what the products table must say before Create: shared by the New sleeve
   and New edition forms (D158) */
function ncRowsProblems(d) {
  var out = [];
  if (!d.products.length) out.push({ f: 'rows', m: 'Add at least one product from the catalogue.' });
  var products = ncProducts();
  var gone = d.products.filter(function (r) { return !products[r.productId]; })[0];
  if (gone) out.push({ f: 'rows', m: gone.productId + ' is no longer in the catalogue. Remove it, or choose another product.' });
  var bad = d.products.filter(function (r) { return svWeightNote(r.weightText); })[0];
  if (bad) {
    var why = svWeightNote(bad.weightText);
    out.push({ f: 'rows', m: why === 'Must be above zero'
      ? '“' + String(bad.weightText).trim() + '”: a weight must be above zero.'
      : '“' + String(bad.weightText).trim() + '” is not a plain number. Write a weight like 12.5.' });
  } else if (d.products.some(function (r) { return !(r.weightPct > 0); })) {
    /* a product with no weight yet is the next step, not a mistake: said
       quietly until Create is pressed or a weight box is left */
    var typedZero = d.products.some(function (r) { return isFinite(r.weightPct) && !(r.weightPct > 0); });
    out.push({ f: 'rows', soft: !typedZero, m: typedZero ? 'Every product needs a weight above zero.' : 'Give each product a weight.' });
  } else if (d.products.length && !svWeightsOk(ncTotal(d))) {
    out.push({ f: 'rows', m: 'Weights add up to ' + svTotalText(ncTotal(d)) + '%. They must make exactly 100%.' });
  }
  return out;
}
/* a field's problems, shown once it has something in it or Create was pressed */
function ncFormProblems(d) { return d && d.edition ? neProblems(d) : ncProblems(d); }
function ncShown(d, f) {
  return ncFormProblems(d).filter(function (p) {
    if (p.f !== f) return false;
    if (nc.tried) return true;
    if (p.loud) return true;
    if (f === 'vars') return !!p.clash;
    if (f === 'rows') return d.products.length > 0 && (!p.soft || nc.touched);
    return false;
  });
}
/* what the summary and the narrow bar say is left */
function ncLeft(d) {
  var n = ncProblems(d).length;
  return n ? svPlural(n, 'thing') + ' still to do' : 'Ready to create';
}
function ncErrs(d, f) {
  var fe = repo.fieldError && ({ cat: ['category'], vars: ['variants', 'variant'], name: ['name'], rows: ['products', 'weights'], label: ['label'], who: ['rules'] })[f];
  var server = fe && fe.indexOf(repo.fieldError.field) !== -1 ? '<p class="nc-err" role="alert">' + esc(repo.fieldError.message) + '</p>' : '';
  return ncShown(d, f).map(function (p) { return '<p class="nc-err" role="alert">' + esc(p.m) + '</p>'; }).join('') + server;
}
function ncCreateLabel(d) {
  var n = (d.variants || []).length;
  if (repo.saving) return 'Creating…';
  return n > 1 ? 'Create one sleeve, shared by ' + n + ' types' : n === 1 ? 'Create sleeve in ' + d.variants[0] : 'Create sleeve';
}

function ncStartHtml(d) {
  var existing = d.startFrom === 'existing';
  return '<div class="nc-start"><span class="nc-start-l" id="ncStartL">Start from</span>'
    + '<span class="nc-seg" role="group" aria-labelledby="ncStartL">'
    + '<button type="button" data-ncstart="blank" aria-pressed="' + !existing + '">Blank</button>'
    + '<button type="button" data-ncstart="existing" aria-pressed="' + existing + '">An existing sleeve</button></span>'
    + '<span class="nc-start-h">' + (existing ? 'Copy the products and weights of a sleeve already in the library, then change what you need. Editions are never copied.'
                                              : 'Choose every product yourself.') + '</span></div>';
}
function ncCatsHtml(d) {
  var lib = repo.data.sleeves, fixed = repo.data.fixedCategories, under = (d.variants || [])[0] || repo.variant;
  return '<div class="nc-cats" id="ncCats" tabindex="-1" role="group" aria-label="Category">' + repo.data.categories.map(function (c) {
    var full = svCategoryFull(lib, fixed, repo.data.variants, c);
    var line = full ? 'Full: holds its one sleeve under every implementation type'
      : isFixed(c) ? 'Overlay: one sleeve per implementation type at most'
      : svPlural(sleevesIn(under, c).length, 'sleeve') + ' under ' + under;
    return '<button type="button" class="nc-cat" data-nccat="' + esc(c) + '" style="--cc:' + svColour(c) + '" aria-pressed="' + (d.category === c) + '"'
      + (full ? ' disabled' : '') + '><b>' + esc(c) + '</b><small>' + esc(line) + '</small></button>';
  }).join('') + '</div>';
}
function ncTypesHtml(d) {
  return '<div class="nc-types" id="ncTypes" tabindex="-1" role="group" aria-label="Implementation types">' + repo.data.variants.map(function (v) {
    var a = ncAvail(v, d), on = (d.variants || []).indexOf(v) !== -1;
    var here = d.category ? sleevesIn(v, d.category).length : 0;
    /* the short reason on the box; the whole sentence, with what to do, goes
       under the boxes and in the summary when a ticked type is the one */
    var line = !a.ok ? a.short : !d.category ? 'Choose a category first' : svPlural(here, 'sleeve') + ' in ' + d.category + ' today';
    return '<label class="nc-type' + (!a.ok ? (on ? ' clash' : ' off') : '') + (on ? ' on' : '') + '">'
      + '<input type="checkbox" data-ncvar="' + esc(v) + '"' + (on ? ' checked' : '') + (!a.ok && !on ? ' disabled' : '') + '>'
      + '<span><b>' + esc(v) + '</b><small>' + esc(line) + '</small></span></label>';
  }).join('') + '</div>';
}
function ncSourcesHtml(d) {
  if (!d.category) return '<p class="nc-none">Choose a category first to see the sleeves it holds.</p>';
  var list = svSources(repo.data.sleeves, { category: d.category, variants: d.variants, allV: nc.allV, query: nc.srcq, order: repo.data.variants });
  if (!list.length) {
    return '<p class="nc-none">No sleeve in ' + esc(d.category) + (nc.srcq.trim() ? ' matches “' + esc(nc.srcq.trim()) + '”' : '')
      + (nc.allV ? '.' : ' under the types chosen. Tick “Every implementation type” to look wider.') + '</p>';
  }
  return list.map(function (e) {
    var s = e.s, on = d.sourceId != null && e.ids.indexOf(d.sourceId) !== -1;
    return '<button type="button" class="nc-src" data-ncsrc="' + s.id + '" aria-pressed="' + on + '">'
      + '<b>' + esc(s.name) + (s.label ? ' <span class="sv-chip info">Edition: ' + esc(s.label) + '</span>' : '') + '</b>'
      + '<small>' + esc(e.types.join(', ')) + '</small>'
      + '<span class="nc-src-p">' + esc((s.products || []).map(function (r) {
          return (r.product ? r.product.name : r.productId) + ' ' + money2(r.weight * 100) + '%';
        }).join(' · ')) + '</span></button>';
  }).join('');
}
function ncSourceCount(d) {
  if (!d.category) return '';
  var n = svSources(repo.data.sleeves, { category: d.category, variants: d.variants, allV: nc.allV, query: nc.srcq, order: repo.data.variants }).length;
  return svPlural(n, 'sleeve') + ' in ' + d.category + (nc.allV || !(d.variants || []).length ? '' : ' under ' + d.variants.join(', '));
}
function ncPickerHtml(d) {
  if (d.startFrom !== 'existing') return '';
  var ask = '';
  if (nc.ask != null) {
    var a = sleeveById(nc.ask);
    if (a) {
      ask = '<div class="nc-ask" role="alertdialog" aria-labelledby="ncAskT"><b id="ncAskT">Replace your ' + svPlural(d.products.length, 'product')
        + ' with ' + esc(svPossessive(a.name)) + ' ' + a.products.length + '?</b><span>Your weights are replaced too.</span>'
        + '<span class="spacer"></span><button type="button" class="btn" data-nckeepmine>Keep mine</button>'
        + '<button type="button" class="btn btn-primary" data-ncreplace>Replace</button></div>';
    }
  }
  return '<section class="sv-sect nc-pick"><h4 class="sv-sect-h">Start from which sleeve?</h4><div class="sv-sect-b">'
    + '<div class="nc-pick-t"><label class="repo-find sv-find nc-find"><span aria-hidden="true">⌕</span>'
    + '<input type="search" id="ncSrcQ" placeholder="Search names and products…" autocomplete="off" aria-label="Search the sleeves to start from" value="' + esc(nc.srcq) + '"></label>'
    + '<label class="nc-chk"><input type="checkbox" data-ncallv' + (nc.allV ? ' checked' : '') + '> Every implementation type</label>'
    + '<span class="sv-hint" id="ncSrcCount" role="status">' + esc(ncSourceCount(d)) + '</span></div>'
    + ask + '<div class="nc-srcs" id="ncSrcList">' + ncSourcesHtml(d) + '</div></div></section>';
}
function ncNameNote(d) {
  /* the same name under types not ticked. Spelled the same, it is one
     sleeve offered more widely; differing in capitals only, the library keeps
     them apart - so say so, and offer the spelling in use. Not shown while a
     ticked type already has the name: that is the clash, said above. */
  if (!d.category || !svNormName(d.name) || !(d.variants || []).length) return '';
  if ((d.variants || []).some(function (v) { return ncAvail(v, d).kind === 'taken'; })) return '';
  var hits = svNameElsewhere(repo.data.sleeves, repo.data.variants, d.variants, d.category, d.name);
  if (!hits.length) return '';
  var same = hits.filter(function (h) { return h.kind === 'same'; });
  var cased = hits.filter(function (h) { return h.kind === 'case'; });
  var out = '';
  if (same.length) {
    out += esc(svJoinAnd(same.map(function (h) { return h.variant; }))) + (same.length === 1 ? ' already has' : ' already have')
      + ' a sleeve called ' + esc(same[0].name) + ' in ' + esc(d.category)
      + ', a separate sleeve: this one will be separate from it, and a change to either leaves the other as it is.'
      + ' To offer that one under these types too, open it and use Share with.';
  }
  if (cased.length) {
    out += (out ? ' ' : '') + esc(svJoinAnd(cased.map(function (h) { return h.variant; }))) + (cased.length === 1 ? ' has' : ' have')
      + ' a sleeve called ' + esc(cased[0].name) + ' in ' + esc(d.category) + '. Spelled differently, this one will be a separate sleeve;'
      + ' to offer them as one, use the same spelling. <button type="button" class="nc-link" data-ncusename="' + esc(cased[0].name) + '">Use \u201c'
      + esc(cased[0].name) + '\u201d</button>';
  }
  return out;
}
function ncRowHtml(d, r, i, src, products) {
  var p = products[r.productId], row = p ? catRow(p.productId) : null;
  var facts = p ? [p.assetClass, p.vehicle, p.style, p.liquidity].filter(Boolean).join(' · ') : 'Not in the catalogue';
  var mark = svSourceMark(src, r);
  var why = svWeightNote(r.weightText), bad = !!why;
  var val = r.weightText != null ? r.weightText : (isFinite(r.weightPct) ? money2(r.weightPct) : '');
  return '<tr data-reporow="' + i + '"><td class="nc-mvc">' + moveRowHtml(i, d.products.length, p ? p.name : r.productId) + '</td>'
    + '<td><b>' + esc(p ? p.name : r.productId) + '</b><span class="nc-mark" id="ncMark' + i + '">' + ncMarkHtml(mark) + '</span>'
    + '<small' + (p ? '' : ' class="warn"') + '>' + esc(facts) + '</small></td>'
    + '<td class="num">' + (p ? svPct(p.productCost) : '—') + '</td>'
    + '<td class="num">' + (p ? esc(catMoney(p.minimumInvestment)) : '—')
    + (row && row.tooBig ? ' <span class="sv-chip warn" title="Above the mandate open in the tool">above mandate</span>' : '') + '</td>'
    + '<td class="num"><input type="text" inputmode="decimal" class="nc-w" data-repoweight="' + i + '" aria-label="Weight of ' + esc(p ? p.name : r.productId) + ', percent"'
    + (bad ? ' aria-invalid="true"' : '') + ' value="' + esc(val) + '"><span class="nc-rowerr" id="ncRowErr' + i + '">' + esc(why) + '</span></td>'
    + '<td class="num"><button type="button" class="btn nc-rm" data-reporm="' + i + '" aria-label="Remove ' + esc(p ? p.name : r.productId) + '">Remove</button></td></tr>'
    + (p && altOffered(p, r) ? '<tr class="nc-alt"><td></td><td colspan="5">' + altChoiceHtml(r, i, p) + '</td></tr>' : '');
}
function ncMarkHtml(mark) {
  if (!mark) return '';
  return '<span class="nc-diff' + (mark === 'added' ? ' add' : '') + '">' + esc(mark) + '</span>';
}
function ncFootHtml(d) {
  var products = ncProducts(), t = ncTotal(d), ok = d.products.length && svWeightsOk(t);
  return '<tr><td></td><td>Total <span class="sv-hint">· weighted product cost ' + esc(svRowsCostText(d.products, products)) + '</span>'
    + (d.products.length > 1 ? ' <button type="button" class="nc-link" data-ncspread>Spread evenly</button>' : '') + '</td><td></td><td></td>'
    + '<td class="num ' + (ok ? 'ok' : 'bad') + '">' + svTotalText(t) + '% ' + (ok ? '✓' : '✗') + '</td><td></td></tr>';
}
function ncRemovedHtml(d) {
  var src = ncSource(d), gone = svSourceRemoved(src, d.products);
  var from = d.edition && src ? (src.label ? 'the ' + src.label + ' edition' : 'the fallback') : (src ? src.name : '');
  return gone.length ? 'Removed from ' + esc(from) + ': ' + esc(gone.map(function (r) {
    return (r.product ? r.product.name : r.productId) + ' (' + money2(r.weight * 100) + '%)';
  }).join(', ')) : '';
}
function ncNotesHtml() {
  /* "give each a weight" has done its job once every product has one */
  var d = repo.draft;
  if (nc.addedNote && d && d.products.length && d.products.every(function (r) { return r.weightPct > 0; })) { nc.addedNote = false; nc.keptNote = ''; }
  return (nc.keptNote ? '<p class="nc-info" role="status">' + esc(nc.keptNote) + '</p>' : '')
    + (nc.lost ? '<p class="nc-lost" role="status">' + esc(nc.lost) + '</p>' : '');
}
function ncHoldsHtml(d) {
  var src = ncSource(d), products = ncProducts();
  var notes = '<div class="nc-holds-notes" id="ncNotes">' + ncNotesHtml() + '</div>';
  var add = '<button type="button" class="btn btn-primary nc-addbtn" data-ncadd>+ Add product</button>';
  if (!d.products.length) {
    return notes + '<div class="nc-empty" id="ncRows" tabindex="-1">No products yet. '
      + (d.startFrom === 'existing' ? 'Pick a sleeve above to copy its products, or ' : '') + add + '</div>'
      + '<p class="nc-removed" id="ncRemoved">' + ncRemovedHtml(d) + '</p>' + ncErrs(d, 'rows');
  }
  return notes + '<div class="sv-ptwrap nc-ptwrap" id="ncRows" tabindex="-1"><table class="sv-pt nc-pt"><thead><tr><th scope="col"><span class="sr-only">Order</span></th><th scope="col">Product</th>'
    + '<th scope="col" class="num">Cost</th><th scope="col" class="num">Minimum</th><th scope="col" class="num">Weight %</th><th scope="col"><span class="sr-only">Remove</span></th></tr></thead>'
    + '<tbody>' + d.products.map(function (r, i) { return ncRowHtml(d, r, i, src, products); }).join('') + '</tbody>'
    + '<tfoot id="ncFoot">' + ncFootHtml(d) + '</tfoot></table></div>'
    + '<p class="nc-removed" id="ncRemoved">' + ncRemovedHtml(d) + '</p>'
    + '<div class="nc-addrow"><button type="button" class="btn" data-ncadd>+ Add product</button>'
    + '<span class="sv-hint">Search or browse the catalogue of ' + (repo.data.products || []).length + ' products</span></div>'
    + '<div id="ncRowsErr">' + ncErrs(d, 'rows') + '</div>';
}
/* the summary pinned beside the form: what Create will make, and what is left */
function ncSideHtml(d) {
  var outcomes = svOutcomes(repo.data.sleeves, repo.data.fixedCategories, repo.data.variants, d.variants, d.category, d.name);
  var made = '<ul class="nc-made">' + outcomes.map(function (o) {
    if (!o.chosen) {
      return '<li class="no"><span class="ic" aria-hidden="true">–</span><span>' + esc(o.variant)
        + '<small>' + esc(o.ok ? 'Not chosen' : o.short) + '</small></span></li>';
    }
    if (!o.ok) {
      return '<li class="bad"><span class="ic" aria-hidden="true">✗</span><span><b>' + esc(o.variant) + '</b><small>' + esc(o.reason) + '</small></span></li>';
    }
    return '<li class="yes"><span class="ic" aria-hidden="true">✓</span><span><b>' + esc(o.variant) + '</b><small>'
      + esc(d.name.trim() || 'The new sleeve') + ' in ' + esc(d.category || 'the category you choose') + '</small></span></li>';
  }).join('') + '</ul>'
    + ((d.variants || []).length > 1 ? '<p class="sv-hint">One sleeve, shared by the ' + d.variants.length
        + ' types ticked: a change made under one changes it under each.</p>' : '');
  var src = ncSource(d), products = ncProducts();
  var changes = svSourceChanges(src, d.products);
  var based = src ? '<p class="nc-based">Based on <b>' + esc(src.name) + '</b> (' + esc(src.variant) + ') · '
    + (changes ? svPlural(changes, 'change') : 'no changes yet') + '. Once created it is a separate sleeve: later changes to '
    + esc(src.name) + ' will not change it.</p>' : '';
  var t = ncTotal(d), ok = d.products.length && svWeightsOk(t);
  var bar = d.products.length ? '<div class="nc-bar" aria-hidden="true">' + d.products.map(function (r, i) {
    return '<i style="width:' + Math.max(0, Math.min(100, isFinite(r.weightPct) ? r.weightPct : 0)) + '%;background:' + NC_SEG[i % NC_SEG.length] + '"></i>';
  }).join('') + '</div>' : '';
  var mix = d.products.length
    ? bar + '<p class="nc-mix">' + svPlural(d.products.length, 'product') + ' · total <b class="' + (ok ? 'ok' : 'bad') + '">' + svTotalText(t)
      + '%</b><br>Weighted product cost ' + esc(svRowsCostText(d.products, products)) + '</p>'
    : '<p class="nc-mix sv-hint">No products yet.</p>';
  var probs = ncProblems(d);
  var todo = [
    ['cat', 'Where: ' + (d.category || 'choose a category')],
    ['vars', 'For: ' + ((d.variants || []).length ? d.variants.join(', ') : 'choose implementation types')],
    ['name', 'Name: ' + (d.name.trim() || 'not given yet')],
    ['rows', 'Products: ' + (d.products.length ? svPlural(d.products.length, 'product') + ' · total ' + svTotalText(t) + '%' : 'none yet')]
  ].map(function (it) {
    var bad = probs.filter(function (p) { return p.f === it[0]; });
    var loud = bad.length && (nc.tried || bad[0].loud || (it[0] === 'vars' && bad[0].clash)
      || (it[0] === 'rows' && d.products.length && (!bad[0].soft || nc.touched)));
    /* an open item says what it needs in words: a product without a weight yet is "Give each product a weight" */
    var text = loud ? bad[0].m : (bad.length && bad[0].soft ? bad[0].m : it[1]);
    return '<li class="' + (bad.length ? (loud ? 'bad' : 'open') : 'done') + '"><span class="ic" aria-hidden="true">'
      + (bad.length ? (loud ? '!' : '○') : '✓') + '</span><span>' + esc(text) + '</span></li>';
  }).join('');
  var error = repo.error ? '<p class="nc-err" role="alert">' + esc(repo.error) + '</p>' : '';
  return '<div class="nc-side-s" id="ncSideS"><h4>What will be created</h4>' + made + based
    + '<h4>Mix</h4>' + mix
    + '<h4>Still to do</h4><ul class="nc-todo" id="ncTodo">' + todo + '</ul>' + error + '</div>'
    + '<div class="nc-go">' + ncGoHtml(d, probs) + '</div>';
}
function ncGoHtml(d, probs) {
  return '<button type="button" class="btn btn-primary nc-create" data-nccreate' + (probs.length ? ' aria-disabled="true" aria-describedby="ncTodo"' : '')
    + (repo.saving ? ' disabled' : '') + '>' + esc(ncCreateLabel(d)) + '</button>'
    + '<button type="button" class="btn" data-nccancel' + (repo.saving ? ' disabled' : '') + '>Cancel</button>';
}
/* narrow, the summary follows the form; this bar keeps Create in reach */
function ncBarHtml(d) {
  var probs = ncProblems(d);
  return '<span class="nc-mbar-s ' + (probs.length ? 'open' : 'ok') + '">' + esc(ncLeft(d)) + '</span>'
    + '<button type="button" class="btn" data-nccancel' + (repo.saving ? ' disabled' : '') + '>Cancel</button>'
    + '<button type="button" class="btn btn-primary nc-create" data-nccreate' + (probs.length ? ' aria-disabled="true"' : '') + (repo.saving ? ' disabled' : '') + '>'
    + esc(ncCreateLabel(d)) + '</button>';
}
function svCreateHtml() {
  var d = repo.draft;
  return keptNoticeHtml()
    + '<div class="nc"><div class="nc-form">'
    + ncStartHtml(d)
    + svSection('Where it goes', 'tick several types and it is one sleeve shared by them: a change made under one changes it under each',
        '<p class="nc-lab">Category</p>' + ncCatsHtml(d) + '<div id="ncCatsErr">' + ncErrs(d, 'cat') + '</div>'
        + '<p class="nc-lab">Implementation types</p><div id="ncTypesWrap">' + ncTypesHtml(d) + '</div><div id="ncTypesErr">' + ncErrs(d, 'vars') + '</div>')
    + ncPickerHtml(d)
    + svSection('Name and note', '', '<div class="repo-fld"><label for="repoName">Sleeve name <small>what PWAs pick in the implementation step</small></label>'
        + '<input type="text" id="repoName" maxlength="80" placeholder="For example: Passive Core" value="' + esc(d.name) + '"'
        + (repo.fieldError && repo.fieldError.field === 'name' ? ' aria-invalid="true"' : '') + '>'
        + '<span class="nc-count" id="ncNameCount" aria-live="polite">' + ncCountText(d) + '</span>'
        + '<div id="ncNameErr">' + ncErrs(d, 'name') + '</div><p class="nc-info nc-namenote" id="ncNameNote">' + ncNameNote(d) + '</p></div>'
        + '<div class="repo-fld"><label for="repoNote">Note to PWAs <small>optional · shown beside the sleeve in the picker</small></label>'
        + '<input type="text" id="repoNote" maxlength="240" placeholder="For example: SMA Only will be managed by GSAM" value="' + esc(d.note) + '"></div>')
    + svSection('What it holds', ncSource(d) ? 'marked against ' + ncSource(d).name + ' (' + ncSource(d).variant + ')' : '', '<div id="ncHolds">' + ncHoldsHtml(d) + '</div>')
    + '<p class="nc-later"><b>Editions come after.</b> Every portfolio gets this one version. To give some portfolios, such as GBP ones, a different mix, '
    + 'create the sleeve, then use “+ Add an edition” on its page.</p>'
    + '</div><aside class="nc-side" id="ncSide" aria-label="What will be created">' + ncSideHtml(d) + '</aside></div>'
    + '<div class="nc-mbar" id="ncBar">' + ncBarHtml(d) + '</div>';
}
function ncCountText(d) {
  var n = svNormName(d.name).length;
  return n >= 60 ? n + ' of 80 characters' : '';
}
/* typing redraws what depends on it, never the field being typed in */
function ncRefresh() {
  var d = repo.draft; if (!d || !d.create || !document.getElementById('ncSide')) return;
  /* only what changed is rewritten: an alert re-inserted on every keystroke
     is read out on every keystroke (D157 review) */
  var probe = document.createElement('div');
  var set = function (id, html) {
    var el = document.getElementById(id); if (!el) return;
    probe.innerHTML = html;
    if (probe.innerHTML !== el.innerHTML) el.innerHTML = html;
  };
  /* the summary's scroll and the focus inside it survive */
  var sideS = document.getElementById('ncSideS'), top = sideS ? sideS.scrollTop : 0;
  var probs = ncProblems(d);
  set('ncSideS', (function () { probe.innerHTML = ncSideHtml(d); var x = probe.querySelector('#ncSideS'); return x ? x.innerHTML : ''; })());
  var go = document.querySelector('#ncSide .nc-go'); if (go) {
    var b = go.querySelector('[data-nccreate]');
    if (b) { b.textContent = ncCreateLabel(d); if (probs.length) b.setAttribute('aria-disabled', 'true'); else b.removeAttribute('aria-disabled'); }
  }
  if (sideS) sideS.scrollTop = top;
  var bar = document.getElementById('ncBar');
  if (bar) {
    var st = bar.querySelector('.nc-mbar-s'); if (st) { st.textContent = ncLeft(d); st.className = 'nc-mbar-s ' + (probs.length ? 'open' : 'ok'); }
    var bb = bar.querySelector('[data-nccreate]'); if (bb) { bb.textContent = ncCreateLabel(d); if (probs.length) bb.setAttribute('aria-disabled', 'true'); else bb.removeAttribute('aria-disabled'); }
  }
  set('ncTypesWrap', ncTypesHtml(d));
  set('ncTypesErr', ncErrs(d, 'vars'));
  set('ncNameErr', ncErrs(d, 'name'));
  set('ncNameNote', ncNameNote(d));
  var count = document.getElementById('ncNameCount'); if (count && count.textContent !== ncCountText(d)) count.textContent = ncCountText(d);
  set('ncFoot', d.products.length ? ncFootHtml(d) : '');
  set('ncRowsErr', ncErrs(d, 'rows'));
  set('ncRemoved', ncRemovedHtml(d));
  if (nc.addedNote) set('ncNotes', ncNotesHtml());
  var src = ncSource(d);
  d.products.forEach(function (r, i) {
    set('ncMark' + i, ncMarkHtml(svSourceMark(src, r)));
    var e = document.getElementById('ncRowErr' + i), why = svWeightNote(r.weightText);
    if (e && e.textContent !== why) e.textContent = why;
  });
}
/* starting from a sleeve: its products and weights, never its name, note or editions */
function ncUseSource(id) {
  var d = repo.draft, s = sleeveById(id); if (!d || !s) return;
  d.sourceId = id; d.sourceIds = ncCopyIds(s); d.sourceName = s.name;
  d.products = s.products.map(function (r) {
    return { productId: r.productId, weightPct: svPctOf(r.weight), alternative: r.alternative || '' };
  });
  nc.ask = null; nc.lost = ''; nc.keptNote = ''; nc.touched = false; repo.fieldError = null;
  markDirty();
  /* to the name, unless it has one already */
  var named = !!svNormName(d.name);
  sv.focus = named ? '[data-ncsrc="' + id + '"]' : '#repoName';
  render();
  App.announce('polite', 'Copied ' + svPlural(d.products.length, 'product') + ' from ' + s.name + '.' + (named ? '' : ' Give the new sleeve a name.'));
}
function ncPick(id) {
  var d = repo.draft; if (!d) return;
  var src = ncSource(d);
  /* products and weights exactly the picked sleeve's are nothing to lose */
  var unchanged = svRowsMatch(d.products, sleeveById(id)) || (src ? svSourceChanges(src, d.products) === 0 : !d.products.length);
  var action = svPickAction(d.products.length, unchanged, id, d.sourceId);
  if (action === 'same') return;
  if (action === 'copy') { ncUseSource(id); return; }
  nc.ask = id; sv.focus = '[data-nckeepmine]'; render();
}
function ncSetStart(to) {
  var d = repo.draft; if (!d || d.startFrom === to) return;
  var src = ncSource(d);
  if (to === 'blank' && src) {
    /* the products stay - nothing is thrown away unless asked - and the
       comparison stops, saying so */
    nc.keptNote = d.products.length ? 'Kept your ' + svPlural(d.products.length, 'product') + '. They are no longer compared with ' + src.name + '.' : '';
    d.sourceId = null; d.sourceIds = null;
  }
  if (to === 'existing') nc.keptNote = '';
  nc.ask = null; nc.lost = '';
  d.startFrom = to;
  try { window.localStorage.setItem(NC_START_KEY, to); } catch (e) { /* private window */ }
  sv.focus = '[data-ncstart="' + to + '"]';
  render();
}
function ncSetCategory(c) {
  var d = repo.draft; if (!d || d.category === c) return;
  var src = ncSource(d);
  if (src && src.category !== c) {
    nc.lost = src.name + ' is a ' + src.category + ' sleeve, and this one is now in ' + c + '. Your '
      + svPlural(d.products.length, 'product') + ' stay in the form but are no longer compared with it.';
    nc.keptNote = ''; d.sourceId = null; d.sourceIds = null;
  }
  nc.ask = null;
  d.category = c;
  /* the breadcrumb's category is the form's (D157 review) */
  repo.category = c;
  var lib = repo.data.sleeves, fixed = repo.data.fixedCategories;
  /* the types stay as the desk set them, less any the category cannot take */
  d.variants = (d.variants || []).filter(function (v) { return svAvail(lib, fixed, v, c, '').ok; });
  markDirty(); repo.fieldError = null;
  sv.focus = '[data-nccat="' + svCssEscape(c) + '"]';
  render();
}
function ncToggleType(v, on) {
  var d = repo.draft; if (!d) return;
  var picked = (d.variants || []).filter(function (x) { return x !== v; });
  if (on && ncAvail(v, d).ok) picked.push(v);
  d.variants = repo.data.variants.filter(function (x) { return picked.indexOf(x) !== -1; });
  /* a source the ticked types no longer show stops being compared, the way
     moving category does; a copy under a type still ticked takes its place */
  var src = ncSource(d);
  var ticked = function (x) { return svTypes(x).some(function (t) { return d.variants.indexOf(t) !== -1; }); };
  if (src && !nc.allV && d.variants.length && !ticked(src)) {
    var still = (d.sourceIds || [src.id]).map(sleeveById).filter(function (x) { return x && ticked(x); })[0];
    if (still) d.sourceId = still.id;
    else {
      nc.lost = src.name + ' is offered under ' + src.variant + ', which is no longer ticked. Your ' + svPlural(d.products.length, 'product')
        + ' stay in the form but are no longer compared with it.';
      nc.keptNote = ''; d.sourceId = null; d.sourceIds = null;
    }
  }
  markDirty(); repo.fieldError = null;
  sv.focus = '[data-ncvar="' + svCssEscape(v) + '"]';
  render();
}
function ncCreate() {
  var d = repo.draft; if (!d || repo.saving) return;
  var probs = ncProblems(d);
  if (probs.length) {
    nc.tried = true; nc.touched = true;
    var at = { cat: '#ncCats', vars: '#ncTypes', name: '#repoName', rows: '#ncRows' }[probs[0].f];
    sv.focus = at + '||[data-nccreate]';
    render();
    App.announce('assertive', 'Not created yet. ' + probs[0].m);
    return;
  }
  saveDraft();
}
/* where Cancel returns: where New sleeve was pressed */
function ncBack() {
  var b = nc.back || {};
  var open = b.sleeveId != null ? sleeveById(b.sleeveId) : null;
  if (open) {
    return { to: open.id, variant: open.variant, category: open.category,
             sv: sv.mode === 'table' ? { drawer: true } : { level: 2 } };
  }
  if (sv.mode === 'table') return { sv: { drawer: false } };
  return { sv: { level: b.level === 1 ? 1 : 0 }, category: b.level === 1 ? b.category : null };
}
function ncCancel() {
  if (repo.saving) return;                   /* a Create in flight lands first */
  var back = ncBack();
  sv.focus = back.to != null ? (sv.mode === 'table' ? '#svDrawerTitle' : '#svTitle')
    : sv.mode === 'table' ? '[data-reponew]' : (back.sv.level === 1 ? '#svCatTitle' : '[data-reponew]');
  if (repo.dirty) { goTo(back); return; }
  applyTarget(back);
  App.announce('polite', 'Cancelled. Nothing was created.');
}

/* the Add a product dialog: search, or browse this category's products or
   the whole catalogue; tick one or several and add them in one go */
function ncOpenDialog(from) {
  var d = repo.draft; if (!d) return;
  var used = ncCat(d) ? ncCatalogued(svCategoryProducts(repo.data.sleeves, ncCat(d))) : [];
  nc.dlg = { q: '', scope: used.length ? 'cat' : 'all', vehicle: '', style: '', source: '', sort: 'cost', dir: 'asc', sel: [],
             ret: from || '[data-ncadd]', nudge: false };
  sv.focus = '#ncDlgQ';
  render();
}
function ncCloseDialog() {
  if (!nc.dlg) return;
  var ret = nc.dlg.ret; nc.dlg = null;
  sv.focus = ret + '||[data-ncadd]';
  render();
}
function ncCatalogued(ids) { var p = ncProducts(); return (ids || []).filter(function (id) { return !!p[id]; }); }
function ncDlgPool(d) { return nc.dlg.scope === 'cat' && ncCat(d) ? ncCatalogued(svCategoryProducts(repo.data.sleeves, ncCat(d))) : null; }
function ncDlgHits(d) {
  var g = nc.dlg;
  return svAddHits(repo.data.products, { query: g.q, pool: ncDlgPool(d), vehicle: g.vehicle, style: g.style, source: g.source, sort: g.sort, dir: g.dir });
}
function ncDlgCountText(d, n) {
  var pool = ncDlgPool(d);
  return pool ? n + ' of ' + svPlural(pool.length, 'product') + ' ' + ncCat(d) + ' uses'
              : n + ' of ' + svPlural((repo.data.products || []).length, 'product');
}
function ncDlgRowsHtml(d) {
  var hits = ncDlgHits(d), had = {}, g = nc.dlg;
  d.products.forEach(function (r) { had[r.productId] = 1; });
  var pool = ncDlgPool(d);
  if (pool && !pool.length) {
    return '<div class="nc-dlg-empty"><p>No sleeve in ' + esc(ncCat(d)) + ' holds a product yet, so there is nothing to show from it.</p><p>'
      + '<button type="button" class="btn" data-ncdscope="all">Look in the whole catalogue</button></p></div>';
  }
  if (!hits.length) {
    var filtered = g.q.trim() || g.vehicle || g.style || g.source;
    return '<div class="nc-dlg-empty"><p>No product matches' + (g.q.trim() ? ' “' + esc(g.q.trim()) + '”' : ' these filters')
      + (ncDlgPool(d) ? ' among the products ' + esc(ncCat(d)) + ' uses' : '') + '.</p><p>'
      + (filtered ? '<button type="button" class="btn" data-ncdclear>Clear the search and filters</button>' : '')
      + (ncDlgPool(d) ? '<button type="button" class="btn" data-ncdscope="all">Look in the whole catalogue</button>' : '') + '</p></div>';
  }
  var th = function (k, label, num) {
    var on = g.sort === k;
    return '<th scope="col"' + (num ? ' class="num"' : '') + ' aria-sort="' + (on ? (g.dir === 'desc' ? 'descending' : 'ascending') : 'none') + '">'
      + '<button type="button" data-ncdsort="' + k + '">' + label + '<span class="sv-arrow" aria-hidden="true">' + (on ? (g.dir === 'desc' ? '▼' : '▲') : '') + '</span></button></th>';
  };
  return '<table class="nc-at"><caption class="sr-only">Products in the catalogue</caption><thead><tr><th scope="col" class="tick"><span class="sr-only">Choose</span></th>'
    + th('name', 'Product') + th('class', 'Asset class') + '<th scope="col">Vehicle</th><th scope="col">Style</th>'
    + '<th scope="col" class="nc-hn">Source</th><th scope="col" class="nc-hn">Liquidity</th><th scope="col" class="nc-hn">Currency</th>'
    + th('cost', 'Cost', true) + th('min', 'Minimum', true) + '</tr></thead><tbody>'
    + hits.map(function (p) {
        var isHad = !!had[p.productId], on = g.sel.indexOf(p.productId) !== -1;
        return '<tr class="' + (isHad ? 'had' : on ? 'on' : '') + '"' + (isHad ? '' : ' data-ncdrow="' + esc(p.productId) + '"') + '>'
          + '<td class="tick">' + (isHad ? '<span class="nc-had">Added</span>'
              : '<input type="checkbox" data-ncdtick="' + esc(p.productId) + '"' + (on ? ' checked' : '') + ' aria-label="Choose ' + esc(p.name) + '">') + '</td>'
          + '<td><b>' + esc(p.name) + '</b>' + (catIdent(p) !== '—' && !catIsSma(p) ? '<small>' + esc(catIdent(p)) + '</small>' : '') + '</td>'
          + '<td>' + esc(p.assetClass || '') + '</td><td>' + esc(p.vehicle || '') + '</td><td>' + esc(p.style || '') + '</td>'
          + '<td class="nc-hn">' + esc(p.source || '') + '</td><td class="nc-hn">' + esc(p.liquidity || '') + '</td><td class="nc-hn">' + esc(p.exposureCurrency || '') + '</td>'
          + '<td class="num">' + svPct(p.productCost) + '</td><td class="num">' + esc(catMoney(p.minimumInvestment)) + '</td></tr>';
      }).join('') + '</tbody></table>';
}
function ncDlgFootHtml() {
  var n = nc.dlg.sel.length;
  /* a click outside with products ticked does not throw the ticks away: it says how to finish */
  var said = nc.dlg.nudge && n ? '<b>' + svPlural(n, 'product') + ' ticked.</b> Add ' + (n === 1 ? 'it' : 'them') + ', or press Cancel to close without adding.'
    : n ? '<b>' + svPlural(n, 'product') + ' chosen</b>' : 'Tick the products to add, or click a row.';
  return '<span class="nc-dlg-n' + (nc.dlg.nudge && n ? ' nudge' : '') + '" role="status">' + said + '</span>'
    + '<span class="spacer"></span><button type="button" class="btn" data-ncdlgclose>Cancel</button>'
    + '<button type="button" class="btn btn-primary" data-ncdadd' + (n ? '' : ' disabled') + '>' + (n ? 'Add ' + svPlural(n, 'product') : 'Add products') + '</button>';
}
function ncDialogHtml() {
  var d = repo.draft; if (!nc.dlg || !d || !(d.create || d.edition)) return '';
  var g = nc.dlg, products = repo.data.products || [];
  var values = function (field) {
    var out = []; products.forEach(function (p) { var v = p[field]; if (v && out.indexOf(v) === -1) out.push(v); });
    return out.sort();
  };
  var sel = function (key, field, label, cur) {
    return '<label class="nc-f">' + esc(label) + ' <select data-ncdf="' + key + '"><option value="">Any</option>'
      + values(field).map(function (v) { return '<option value="' + esc(v) + '"' + (v === cur ? ' selected' : '') + '>' + esc(v) + '</option>'; }).join('')
      + '</select></label>';
  };
  var scope = ncCat(d) ? '<span class="nc-seg" role="group" aria-label="Which products">'
    + '<button type="button" data-ncdscope="cat" aria-pressed="' + (g.scope === 'cat') + '">Only products ' + esc(ncCat(d)) + ' uses</button>'
    + '<button type="button" data-ncdscope="all" aria-pressed="' + (g.scope !== 'cat') + '">Whole catalogue</button></span>' : '';
  var hits = ncDlgHits(d).length;
  return '<div class="nc-dlg-scrim" data-ncdlgscrim></div>'
    + '<div class="nc-dlg" role="dialog" aria-modal="true" aria-labelledby="ncDlgT">'
    + '<div class="nc-dlg-h"><h3 id="ncDlgT">Add a product</h3><span class="sv-hint">to ' + esc(d.edition ? 'the ' + (svNormName(d.label) || 'new') + ' edition of ' + d.name : (d.name.trim() || 'the new sleeve')) + '</span>'
    + '<span class="spacer"></span><button type="button" class="btn" data-ncdlgclose>Close</button></div>'
    + '<div class="nc-dlg-f"><div class="nc-dlg-r"><label class="repo-find sv-find nc-find"><span aria-hidden="true">⌕</span>'
    + '<input type="search" id="ncDlgQ" autocomplete="off" placeholder="Search by name, asset class, vehicle or product id…" aria-label="Search the catalogue" value="' + esc(g.q) + '"></label>'
    + scope + '</div><div class="nc-dlg-r">' + sel('vehicle', 'vehicle', 'Vehicle', g.vehicle) + sel('style', 'style', 'Style', g.style) + sel('source', 'source', 'Source', g.source)
    + '<span class="spacer"></span><span class="sv-hint" id="ncDlgCount" role="status">' + esc(ncDlgCountText(d, hits)) + '</span></div></div>'
    + '<div class="nc-dlg-b" id="ncDlgBody">' + ncDlgRowsHtml(d) + '</div>'
    + '<div class="nc-dlg-ft" id="ncDlgFoot">' + ncDlgFootHtml() + '</div></div>';
}
function ncDlgRefresh() {
  var d = repo.draft; if (!nc.dlg || !d) return;
  var body = document.getElementById('ncDlgBody'); if (body) body.innerHTML = ncDlgRowsHtml(d);
  var count = document.getElementById('ncDlgCount'); if (count) count.textContent = ncDlgCountText(d, ncDlgHits(d).length);
  var foot = document.getElementById('ncDlgFoot'); if (foot) foot.innerHTML = ncDlgFootHtml();
}
function ncDlgTick(id, on) {
  var g = nc.dlg; if (!g) return;
  g.sel = g.sel.filter(function (x) { return x !== id; });
  if (on) g.sel.push(id);
  ncDlgRefresh();
  var box = document.querySelector('#repoDialog [data-ncdtick="' + svCssEscape(id) + '"]'); if (box) box.focus();
}
function ncDlgAdd() {
  var d = repo.draft, g = nc.dlg; if (!d || !g || !g.sel.length) return;
  var first = d.products.length, n = g.sel.length;
  d.products = svAddRows(d.products, g.sel);
  nc.dlg = null; repo.fieldError = null;
  markDirty();
  nc.keptNote = 'Added ' + svPlural(n, 'product') + '. Give ' + (n === 1 ? 'it' : 'each') + ' a weight.'; nc.addedNote = true;
  sv.focus = '[data-repoweight="' + first + '"]';
  render();
  App.announce('polite', nc.keptNote);
}

/* ---- the New edition form (D158) ------------------------------------------
   Options 4 and 1 of proposals/new-edition-screen.html, with a switch: one
   form with the live summary pinned beside it (the D157 pattern), where who
   gets the edition is chosen either as rules - read back in words - or by
   painting a grid of currency against risk level under one allocation
   choice. Both edit the same rules, the server's: a list of rules, any of
   which may match; within a rule every field it names must; within a field
   any value ticked. The grid draws rules exactly when every rule names the
   same allocations; otherwise it says so and leaves them alone.

   It is repo.draft as for every sleeve (edition: { ofId, variant, category,
   fbSig }, with the name locked and a copy of the fallback's products), so
   the unsaved-changes guard, the kept draft and the save are the console's
   own. What only the form needs - the grid's allocation choice while nothing
   is painted, "show which", the grid's keyboard stop, an undo - lives on nc
   beside the New sleeve form's, so one reset clears both. */
var NE_MODE_KEY = 'pmg.repository.editionMode';
function neMode() {
  try { return window.localStorage.getItem(NE_MODE_KEY) === 'grid' ? 'grid' : 'rules'; } catch (e) { return 'rules'; }
}
function neOpen() { return !!(repo.draft && repo.draft.edition); }
/* the forms that use the Add a product dialog, the products table and the
   pinned summary: a new sleeve, or a new edition */
function ncFormOpen() { return !!(repo.draft && (repo.draft.create || repo.draft.edition)); }
function ncCat(d) { return d && d.create ? d.category : draftCategory(d); }
function neKeys() { return (repo.data && repo.data.strategicPortfolios) || []; }
/* without the portfolio list (an older service) the form still works: the
   server's preview counts, and the grid steps aside (D158 review) */
function neHasKeys() { return neKeys().length > 0; }
function neLabels() { return (repo.data && repo.data.ruleLabels) || {}; }
function neVocab() { return ruleVocabFor(repo.draft); }
/* the other editions of the name: what this one must not claim */
function neSibs(d) {
  return siblingsOf(d).filter(function (s) { return !s.fallback && (s.rules || []).length; })
    .map(function (s) { return { id: s.id, label: s.label, rules: s.rules }; });
}
function neFallbackOf(s) {
  return (repo.data.sleeves || []).filter(function (x) {
    return svShares(x, s) && x.category === s.category && svSameName(x.name, s.name) && x.fallback && x.id !== s.id;
  })[0] || null;
}
function neFallback(d) { return siblingsOf(d).filter(function (s) { return s.fallback; })[0] || null; }
function neLive(d) { return (d.rules || []).filter(edRuleLive); }
function neCov(d) { return edCoverage(neKeys(), neLive(d), neSibs(d)); }
/* how many portfolios get it: counted here, or by the server without the list */
function neCount(d) {
  if (neHasKeys()) return neCov(d).mine.length;
  var pv = repo.preview;
  return pv && typeof pv.applies === 'number' && neLive(d).length ? pv.applies : 0;
}
function neGrid(d) {
  var g = edGridOf(d.rules, neVocab());
  if (g.ok && !neLive(d).length) { g.alloc = nc.alloc || null; g.exra = nc.exra || null; g.entity = nc.entity || null; }
  return g;
}
/* who keeps what today, in words: "the fallback (129) or the GBP edition (43)" */
function neKeepsWords(d, cov) {
  return edKeepsWords(cov.fallback, cov.keeps, !!neFallback(d));
}
/* what stands between the form and Create, by field */
function neProblems(d) {
  var out = [], sibs = neSibs(d), live = neLive(d), vocab = neVocab();
  var label = svNormName(d.label);
  if (!label) out.push({ f: 'label', m: 'Give the edition a label, such as GBP or GBP ex-Alts.' });
  else if (edLabelReserved(label)) out.push({ f: 'label', loud: true, m: '“' + label + '” is what the console calls the edition without rules. Choose another label.' });
  else {
    var taken = edLabelTaken(label, siblingsOf(d));
    if (taken) out.push({ f: 'label', loud: true, m: d.name + ' already has an edition labelled ' + taken.label + '. Choose another label.' });
  }
  /* an empty rule is the builder's, not the edition's: it is left out, so it
     never blocks Create; a rule saying what another says does */
  if (!live.length) out.push({ f: 'who', m: 'Choose who gets it: tick values in a rule, or cells on the grid.' });
  var dup = edDupRule(d.rules, vocab);
  if (dup !== -1) out.push({ f: 'who', loud: true, m: 'Rule ' + (dup + 1) + ' says exactly what an earlier rule says. Remove one of them.' });
  if (live.length && neHasKeys()) {
    var cov = neCov(d), fb = neFallback(d);
    if (!cov.mine.length) out.push({ f: 'who', loud: true, m: 'These choices match no strategic portfolio. Widen them.' });
    cov.clash.forEach(function (c) {
      out.push({ f: 'who', loud: true, clash: true, m: 'It would take ' + svPlural(c.keys.length, 'portfolio') + ' the ' + c.label
        + ' edition already has. Each portfolio gets exactly one edition: narrow this one, or the ' + c.label + ' edition.' });
    });
    /* the fallback must still be some portfolio's: an edition that, with the
       others, takes every portfolio would leave it serving no one */
    if (fb && cov.mine.length && !cov.clash.length && !cov.fallback) {
      var others = cov.keeps.filter(function (k) { return k.n; });
      out.push({ f: 'who', loud: true, m: others.length
        ? 'With ' + edOrList(others.map(function (k) { return 'the ' + k.label + ' edition (' + k.n + ')'; })) + ', this leaves no portfolio to the fallback. Leave out the portfolios that should keep it.'
        : 'It covers every strategic portfolio, so the fallback would never apply. Leave out the portfolios that should keep the fallback.' });
    }
  }
  /* the server's own count stands behind the page's - and is the only count
     when the portfolio list did not load */
  var pv = repo.preview;
  if (live.length && pv && pv.overlaps && pv.overlaps.length && !(neHasKeys() && neCov(d).clash.length)) {
    pv.overlaps.forEach(function (o) {
      out.push({ f: 'who', loud: true, clash: true, m: 'It would take ' + svPlural(o.count, 'portfolio') + ' the ' + o.label + ' edition already has. Narrow one of them.' });
    });
  }
  if (live.length && pv && pv.error) out.push({ f: 'who', loud: true, m: pv.error });
  return out.concat(ncRowsProblems(d));
}
function neCreateText(d) { return repo.saving ? 'Creating…' : edCreateLabel(d.label, neCount(d)); }
function neLabelHtml(d) {
  return '<div class="repo-fld"><label for="repoLabel">Edition label <small>what the desk calls it · PWAs never see it</small></label>'
    + '<input type="text" id="repoLabel" maxlength="80" placeholder="For example: GBP, GBP ex-Alts, EUR lower risk" value="' + esc(d.label) + '"'
    + (repo.fieldError && repo.fieldError.field === 'label' ? ' aria-invalid="true"' : '') + '>'
    + '<div id="neLabelErr">' + ncErrs(d, 'label') + '</div></div>'
    + '<div class="repo-fld"><label for="repoNote">Note to PWAs <small>optional · shown beside ' + esc(d.name)
    + ' in the picker for the portfolios that get this edition</small></label>'
    + '<input type="text" id="repoNote" maxlength="240" placeholder="For example: GBP share classes throughout" value="' + esc(d.note) + '"></div>';
}
function neModeHtml() {
  var grid = neMode() === 'grid';
  return '<div class="nc-start ne-mode"><span class="nc-start-l" id="neModeL">Choose with</span>'
    + '<span class="nc-seg" role="group" aria-labelledby="neModeL">'
    + '<button type="button" data-nemode="rules" aria-pressed="' + !grid + '">Rules</button>'
    + '<button type="button" data-nemode="grid" aria-pressed="' + grid + '">Grid</button></span>'
    + '<span class="nc-start-h">' + (grid
        ? 'Click cells, or a whole row or column, to give those portfolios this edition. The allocation choice applies to every cell. Arrow keys move around the grid.'
        : 'Any rule may match. Within a rule every field you tick must match; within a field, any value ticked.') + '</span></div>';
}
function neRuleText(d, i) {
  var r = (d.rules || [])[i], labels = neLabels();
  if (edRuleLive(r)) return edRuleWords(r, labels);
  return (d.rules || []).length > 1 ? 'Nothing ticked yet: this rule is left out until you tick something in it.'
    : 'Nothing ticked yet: an empty field means any value.';
}
function neRulesHtml(d) {
  var vocab = neVocab(), labels = neLabels();
  var rows = (d.rules || []).map(function (rule, i) {
    var fields = RULE_FIELDS.filter(function (f) { return (vocab[f] || []).length; }).map(function (f) {
      var chips = (vocab[f] || []).map(function (v) {
        var on = (rule[f] || []).indexOf(v) !== -1;
        return '<label class="repo-chip' + (on ? ' on' : '') + '"><input type="checkbox" data-reporule="' + i
          + '" data-repofld="' + esc(f) + '" data-repoval="' + esc(v) + '"' + (on ? ' checked' : '') + '> '
          + esc(edValueLabel(f, v, labels)) + '</label>';
      }).join('');
      return '<div class="repo-rule-f"><span class="lbl">' + esc(RULE_LABELS[f]) + '</span><span class="chips">' + chips + '</span></div>';
    }).join('');
    return (i ? '<p class="ne-or">or</p>' : '') + '<div class="repo-rule ne-rule"><div class="repo-rule-h"><span>Rule ' + (i + 1) + '</span>'
      + ((d.rules || []).length > 1 ? '<button type="button" class="repo-rm" data-reporulerm="' + i + '" aria-label="Remove rule ' + (i + 1) + '">×</button>' : '')
      + '</div>' + fields + '<p class="ne-rw" id="neRw' + i + '">' + esc(neRuleText(d, i)) + '</p></div>';
  }).join('');
  return '<div class="repo-rules ne-rules">' + rows
    + '<button type="button" class="btn repo-add" data-reporuleadd>+ Or another rule</button></div>';
}
/* the grid's one keyboard stop moves with the arrows (a roving tabindex):
   cells, and the row and column headers that paint a whole line */
function neTab(r, c) { return (nc.gridAt || '0|0') === r + '|' + c ? '0' : '-1'; }
function neGridHtml(d) {
  var vocab = neVocab(), labels = neLabels();
  if (!neHasKeys()) {
    return '<div class="ne-nogrid" role="status"><p><b>The grid needs the list of strategic portfolios, which did not load.</b> '
      + 'Choose with rules: the server still counts them.</p><p><button type="button" class="btn" data-nemode="rules">Choose with rules</button></p></div>';
  }
  var g = neGrid(d);
  if (!g.ok) {
    var canReset = !!edResetGrid(neLive(d), vocab);
    return '<div class="ne-nogrid" role="status"><p><b>These rules can’t be drawn on the grid.</b> ' + esc(g.why)
      + ' They are kept exactly as they are.</p><p class="ne-rwall">' + esc(edRulesWords(d.rules, labels)) + '</p><p>'
      + '<button type="button" class="btn" data-nemode="rules">Edit them as rules</button> '
      + (canReset ? '<button type="button" class="btn" data-negridreset>Start the grid from the cells they cover</button>'
        + ' <span class="sv-hint">This replaces their allocation choices with every allocation, so it can take in more portfolios; you can undo it.</span>' : '')
      + '</p></div>';
  }
  var undo = nc.undo ? '<p class="ne-undo" role="status">The grid now shows the cells the rules covered, under every allocation. '
    + '<button type="button" class="nc-link" data-negridundo>Undo</button></p>' : '';
  var allocs = vocab.allocationType || [], picked = g.alloc || allocs;
  var allocBtns = '<div class="ne-allocs"><span class="nc-lab" id="neAllocL">Allocations</span><span class="ne-achips" role="group" aria-labelledby="neAllocL">'
    + allocs.map(function (a) {
        var on = picked.indexOf(a) !== -1;
        return '<button type="button" class="ne-achip' + (on ? ' on' : '') + '" data-nealloc="' + esc(a) + '" aria-pressed="' + on + '">' + esc(edValueLabel('allocationType', a, labels)) + '</button>';
      }).join('') + '</span></div>';
  /* whether every cell is for allocations with Exclude Real Assets ticked,
     not ticked, or either (D312) */
  var ras = vocab.excludeRealAssets || [], pickedR = g.exra || ras;
  if (ras.length) {
    allocBtns += '<div class="ne-allocs"><span class="nc-lab" id="neRaL">Exclude Real Assets</span><span class="ne-achips" role="group" aria-labelledby="neRaL">'
      + ras.map(function (v) {
          var on = pickedR.indexOf(v) !== -1;
          return '<button type="button" class="ne-achip' + (on ? ' on' : '') + '" data-neexra="' + esc(v) + '" aria-pressed="' + on + '">' + esc(edValueLabel('excludeRealAssets', v, labels)) + '</button>';
        }).join('') + '</span></div>';
  }
  /* the custodians every cell is for (D193): all of them is any; offered only
     for a sleeve under PMG ESG (D195) */
  var ents = vocab.entity || [], pickedE = g.entity || ents;
  if (ents.length) {
    allocBtns += '<div class="ne-allocs"><span class="nc-lab" id="neEntL">Custodians</span><span class="ne-achips" role="group" aria-labelledby="neEntL">'
      + ents.map(function (e) {
          var on = pickedE.indexOf(e) !== -1;
          return '<button type="button" class="ne-achip' + (on ? ' on' : '') + '" data-neentity="' + esc(e) + '" aria-pressed="' + on + '">' + esc(edValueLabel('entity', e, labels)) + '</button>';
        }).join('') + '</span></div>';
  }
  var cells = edCells(neKeys(), neLive(d), neSibs(d), vocab, g.alloc, g.exra);
  var curs = vocab.currency || [], risks = vocab.riskLevel || [];
  var pressed = function (keys) {
    var n = keys.filter(function (k) { return g.cells[k]; }).length;
    return n === keys.length ? 'true' : n ? 'mixed' : 'false';
  };
  var head = '<tr><th scope="col" class="ne-corner"><span class="sr-only">Risk level</span></th>' + curs.map(function (c, ci) {
    var keys = risks.map(function (r) { return c + '|' + r; });
    return '<th scope="col"><button type="button" class="ne-hd" data-negcol="' + esc(c) + '" data-ner="-1" data-nec="' + ci + '" tabindex="' + neTab(-1, ci) + '"'
      + ' aria-pressed="' + pressed(keys) + '" aria-label="' + esc(c) + ': give every ' + esc(c) + ' risk level this edition">' + esc(c) + '</button></th>';
  }).join('') + '</tr>';
  var body = risks.map(function (r, ri) {
    var rl = edValueLabel('riskLevel', r, labels);
    var keys = curs.map(function (c) { return c + '|' + r; });
    return '<tr><th scope="row"><button type="button" class="ne-hd" data-negrow="' + esc(r) + '" data-ner="' + ri + '" data-nec="-1" tabindex="' + neTab(ri, -1) + '"'
      + ' aria-pressed="' + pressed(keys) + '" aria-label="' + esc(rl) + ': give every currency at ' + esc(rl) + ' risk this edition">'
      + esc(rl) + '</button></th>' + curs.map(function (c, ci) {
        var k = c + '|' + r, cell = cells[k], on = !!g.cells[k];
        var cls = 'ne-cell' + (cell.n ? '' : ' empty') + (on ? ' on' : '') + (cell.clash ? ' clash' : cell.claimed.length && !on ? ' claimed' : '');
        var what = cell.n ? svPlural(cell.n, 'portfolio') : 'no portfolios under these allocations';
        var tag = cell.clash ? 'clashes with ' + cell.claimed.join(', ')
          : cell.claimed.length ? cell.claimed.join(', ') + ' edition' : on ? 'this edition' : '';
        return '<td><button type="button" class="' + cls + '" data-negcell="' + esc(k) + '" data-ner="' + ri + '" data-nec="' + ci + '" tabindex="' + neTab(ri, ci) + '"'
          + ' aria-pressed="' + on + '"' + (cell.n || on ? '' : ' aria-disabled="true"')
          + ' aria-label="' + esc(c + ' ' + rl + ': ' + what + (tag ? ', ' + tag : '')) + '">'
          + '<b>' + (cell.n || '–') + '</b>' + (tag ? '<small>' + esc(tag) + '</small>' : '') + '</button></td>';
      }).join('') + '</tr>';
  }).join('');
  var words = edRulesWords(d.rules, labels);
  return undo + allocBtns + '<div class="ne-gridwrap"><table class="ne-grid"><caption class="sr-only">Strategic portfolios by currency and risk level</caption>'
    + '<thead>' + head + '</thead><tbody>' + body + '</tbody></table></div>'
    + '<p class="ne-legend"><span><i class="k on"></i>this edition</span>' + (neSibs(d).length ? '<span><i class="k claimed"></i>another edition</span>'
    + '<span><i class="k clash"></i>claimed twice</span>' : '') + '<span><i class="k"></i>the fallback</span>'
    + '<span class="sv-hint">The figure is how many strategic portfolios the cell holds under the allocations chosen.</span></p>'
    + '<p class="ne-rwall" id="neGridWords">' + (words ? '<b>As rules:</b> ' + esc(words) : 'Nothing painted yet.') + '</p>';
}
function neCountHtml(d) {
  var labels = neLabels();
  if (!neHasKeys()) {
    var pv = repo.preview;
    if (!neLive(d).length) return '<p class="ne-count">No portfolios chosen yet.</p>';
    if (!pv || pv.busy) return '<p class="ne-count">Counting…</p>';
    return pv.error ? '' : '<p class="ne-count"><b>' + svPlural(pv.applies || 0, 'portfolio') + '</b> of ' + (pv.universe || '?')
      + ' strategic portfolios would get this edition <span class="sv-hint">(counted by the server)</span></p>';
  }
  var cov = neCov(d);
  if (!neLive(d).length) {
    return '<p class="ne-count">No portfolios chosen yet. Every portfolio keeps what it gets today: ' + esc(neKeepsWords(d, cov)) + '.</p>';
  }
  var keeps = (neFallback(d) ? [svPlural(cov.fallback, 'portfolio') + ' keep the fallback'] : [])
    .concat(cov.keeps.filter(function (k) { return k.n; }).map(function (k) { return 'the ' + k.label + ' edition keeps ' + k.n; }));
  var line = '<p class="ne-count"><b>' + svPlural(cov.mine.length, 'portfolio') + '</b> of ' + cov.universe + ' strategic portfolios would get this edition'
    + (cov.mine.length ? ' · <button type="button" class="nc-link" data-newhich aria-expanded="' + !!nc.which + '" aria-controls="neWhich">'
      + (nc.which ? 'Hide which' : 'Show which') + '</button>' : '')
    + (keeps.length ? '<br><span class="sv-hint">' + esc(keeps.join(' · ')) + '</span>' : '') + '</p>';
  var clash = cov.clash.map(function (c) {
    var long = c.keys.length > 8;
    return '<div class="ne-clash"><b>Claimed twice: ' + svPlural(c.keys.length, 'portfolio') + ' already get the ' + esc(c.label) + ' edition.</b> '
      + (long ? esc(edGroups(c.keys).map(function (g) { return g.currency + ' ' + g.keys.length; }).join(', ')) + '. ' : '')
      + (!long || nc.clashAll ? esc(c.keys.map(function (k) { return edPortfolioName(k, labels); }).join(', ')) + '. ' : '')
      + (long ? '<button type="button" class="nc-link" data-neclashall aria-expanded="' + !!nc.clashAll + '">' + (nc.clashAll ? 'Hide which' : 'Show which') + '</button>' : '')
      + '</div>';
  }).join('');
  return line + clash;
}
function neWhichHtml(d) {
  if (!nc.which || !neLive(d).length || !neHasKeys()) return '';
  var labels = neLabels();
  return '<ul class="ne-which">' + edGroups(neCov(d).mine).map(function (g) {
    return '<li><b>' + esc(g.currency) + ' (' + g.keys.length + ')</b> ' + esc(g.keys.map(function (k) { return edPortfolioName(k, labels); }).join(', ')) + '</li>';
  }).join('') + '</ul>';
}
function neWhoHtml(d) {
  return (neMode() === 'grid' ? neGridHtml(d) : neRulesHtml(d))
    + '<div id="neCount" aria-live="off">' + neCountHtml(d) + '</div>'
    + '<div id="neWhich">' + neWhichHtml(d) + '</div>'
    + '<div id="neWhoErr" tabindex="-1">' + ncErrs(d, 'who') + '</div>';
}
/* the summary: who gets what, what is left, what it holds */
function neSideHtml(d) {
  var has = neHasKeys(), cov = has ? neCov(d) : null, fb = neFallback(d), sibs = neSibs(d), live = neLive(d).length;
  var n = neCount(d), label = svNormName(d.label) || 'new';
  var bar = '', key = '', rows = '';
  if (has) {
    var u = cov.universe || 1;
    var clashN = cov.clash.reduce(function (a, c) { return a + c.keys.length; }, 0);
    var seg = function (k, cls) { return k ? '<i class="' + cls + '" style="width:' + (100 * k / u) + '%"></i>' : ''; };
    bar = '<div class="ne-cbar" aria-hidden="true">' + seg(cov.mine.length - clashN, 'mine') + seg(clashN, 'clash')
      + seg(cov.others, 'others') + seg(cov.fallback, 'fb') + '</div>';
    key = '<p class="ne-key"><span><i class="mine"></i>this edition</span>' + (sibs.length ? '<span><i class="others"></i>other editions</span>' : '')
      + '<span><i class="fb"></i>' + (fb ? 'fallback' : 'no edition') + '</span>' + (clashN ? '<span><i class="clash"></i>claimed twice</span>' : '') + '</p>';
    rows = '<ul class="nc-made ne-made">'
      + '<li class="' + (cov.mine.length && !clashN ? 'yes' : clashN ? 'bad' : 'no') + '"><span class="ic" aria-hidden="true">' + (clashN ? '✗' : cov.mine.length ? '✓' : '–') + '</span><span><b>The '
        + esc(label) + ' edition</b><small>' + (live ? svPlural(cov.mine.length, 'portfolio') + (clashN ? ', ' + clashN + ' claimed twice' : '') : 'no portfolios chosen yet') + '</small></span></li>'
      + cov.keeps.map(function (k) {
          return '<li class="no"><span class="ic" aria-hidden="true">·</span><span>The ' + esc(k.label) + ' edition<small>keeps ' + svPlural(k.n, 'portfolio') + '</small></span></li>';
        }).join('')
      + '<li class="' + (fb && live && !cov.fallback ? 'bad' : 'no') + '"><span class="ic" aria-hidden="true">·</span><span>' + (fb ? 'The fallback' : 'No edition') + '<small>'
        + (fb ? 'keeps ' + svPlural(cov.fallback, 'portfolio') : svPlural(cov.fallback, 'portfolio') + ' get nothing from ' + esc(d.name)) + '</small></span></li></ul>';
  } else {
    rows = '<p class="nc-mix">' + (live ? svPlural(n, 'portfolio') + ' would get the ' + esc(label) + ' edition (counted by the server).' : 'No portfolios chosen yet.') + '</p>';
  }
  var src = ncSource(d), products = ncProducts(), changes = svSourceChanges(src, d.products);
  var based = src ? '<p class="nc-based">Starts as a copy of ' + (src.label ? 'the ' + esc(src.label) + ' edition' : 'the fallback') + ' · '
    + (changes ? svPlural(changes, 'change') : 'no changes yet') + '. Once created it is its own: later changes to the fallback will not change it.</p>' : '';
  var t = ncTotal(d), ok = d.products.length && svWeightsOk(t);
  var mixBar = d.products.length ? '<div class="nc-bar" aria-hidden="true">' + d.products.map(function (r, i) {
    return '<i style="width:' + Math.max(0, Math.min(100, isFinite(r.weightPct) ? r.weightPct : 0)) + '%;background:' + NC_SEG[i % NC_SEG.length] + '"></i>';
  }).join('') + '</div>' : '';
  var mix = d.products.length
    ? mixBar + '<p class="nc-mix">' + svPlural(d.products.length, 'product') + ' · total <b class="' + (ok ? 'ok' : 'bad') + '">' + svTotalText(t)
      + '%</b><br>Weighted product cost ' + esc(svRowsCostText(d.products, products)) + '</p>'
    : '<p class="nc-mix sv-hint">No products yet.</p>';
  var probs = neProblems(d);
  var todo = [
    ['label', 'Label: ' + (svNormName(d.label) || 'not given yet')],
    ['who', 'Who gets it: ' + (live ? svPlural(n, 'portfolio') : 'not chosen yet')],
    ['rows', 'Products: ' + (d.products.length ? svPlural(d.products.length, 'product') + ' · total ' + svTotalText(t) + '%' : 'none yet')]
  ].map(function (it) {
    var bad = probs.filter(function (p) { return p.f === it[0]; });
    var loud = bad.length && (nc.tried || bad[0].loud || (it[0] === 'rows' && d.products.length && (!bad[0].soft || nc.touched)));
    var text = loud ? bad[0].m : (bad.length && bad[0].soft ? bad[0].m : it[1]);
    return '<li class="' + (bad.length ? (loud ? 'bad' : 'open') : 'done') + '"><span class="ic" aria-hidden="true">'
      + (bad.length ? (loud ? '!' : '○') : '✓') + '</span><span>' + esc(text) + '</span></li>';
  }).join('');
  var error = repo.error ? '<p class="nc-err" role="alert">' + esc(repo.error) + '</p>' : '';
  /* what is left first, so it is above the fold; then who keeps what */
  return '<div class="nc-side-s" id="ncSideS"><h4>Who gets what</h4>' + bar + key
    + '<h4>Still to do</h4><ul class="nc-todo" id="ncTodo">' + todo + '</ul>' + error
    + rows + '<h4>Mix</h4>' + mix + based + '</div>'
    + '<div class="nc-go">' + neGoHtml(d, probs) + '</div>';
}
function neGoHtml(d, probs) {
  return '<button type="button" class="btn btn-primary nc-create" data-necreate' + (probs.length ? ' aria-disabled="true" aria-describedby="ncTodo"' : '')
    + (repo.saving ? ' disabled' : '') + '>' + esc(neCreateText(d)) + '</button>'
    + '<button type="button" class="btn" data-necancel' + (repo.saving ? ' disabled' : '') + '>Cancel</button>';
}
function neLeftText(n) { return n ? svPlural(n, 'thing') + ' still to do' : 'Ready to create'; }
function neBarHtml(d) {
  var n = neProblems(d).length;
  return '<span class="nc-mbar-s ' + (n ? 'open' : 'ok') + '">' + esc(neLeftText(n)) + '</span>'
    + '<button type="button" class="btn" data-necancel' + (repo.saving ? ' disabled' : '') + '>Cancel</button>'
    + '<button type="button" class="btn btn-primary nc-create" data-necreate' + (n ? ' aria-disabled="true"' : '') + (repo.saving ? ' disabled' : '') + '>'
    + esc(neCreateText(d)) + '</button>';
}
function neFormHtml(inDrawer) {
  var d = repo.draft, fb = neFallback(d);
  var where = svWhere(d.edition.variant, d.edition.category);
  var kept = (fb ? ['<b>the fallback</b>'] : []).concat(neSibs(d).map(function (x) { return 'the <b>' + esc(x.label) + '</b> edition'; }));
  return (inDrawer ? '<p class="sv-where ne-where">' + where + '</p>'
      : '<div class="sv-head nc-head"><div class="sv-head-t"><h3 id="svTitle" tabindex="-1">New edition of ' + esc(d.name) + '</h3>'
      + '<p class="sv-where">' + where + '</p></div></div>')
    + '<p class="ne-intro">You are adding an <b>edition</b>: a version of <b>' + esc(d.name) + '</b> with its own products, for the portfolios you choose below. '
    + 'PWAs still pick ' + esc(d.name) + '; the portfolios you choose get this edition, and every other portfolio keeps what it gets today'
    + (kept.length ? ': ' + kept.slice(0, -1).join(', ') + (kept.length > 1 ? ' or ' : '') + kept[kept.length - 1] : '')
    + '. What those portfolios get does not change.</p>'
    + keptNoticeHtml()
    + '<div class="nc"><div class="nc-form">'
    + svSection('Label and note', '', neLabelHtml(d))
    + svSection('Who gets it', '', neModeHtml() + '<div id="neWho">' + neWhoHtml(d) + '</div>')
    + svSection('What it holds', ncSource(d) ? 'a copy of ' + (ncSource(d).label ? 'the ' + ncSource(d).label + ' edition' : 'the fallback') + ', marked against it' : '',
        '<div id="ncHolds">' + ncHoldsHtml(d) + '</div>')
    + '</div><aside class="nc-side" id="ncSide" aria-label="Who gets what">' + neSideHtml(d) + '</aside></div>'
    + '<div class="nc-mbar" id="ncBar">' + neBarHtml(d) + '</div>';
}
/* typing and ticking redraw what depends on them, never the field in use */
function neRefresh() {
  var d = repo.draft; if (!d || !d.edition || !document.getElementById('ncSide')) return;
  var probe = document.createElement('div');
  var set = function (id, html) {
    var el = document.getElementById(id); if (!el) return;
    probe.innerHTML = html;
    if (probe.innerHTML !== el.innerHTML) el.innerHTML = html;
  };
  var sideS = document.getElementById('ncSideS'), top = sideS ? sideS.scrollTop : 0;
  set('ncSideS', (function () { probe.innerHTML = neSideHtml(d); var x = probe.querySelector('#ncSideS'); return x ? x.innerHTML : ''; })());
  if (sideS) sideS.scrollTop = top;
  var probs = neProblems(d);
  document.querySelectorAll('#repoDialog [data-necreate]').forEach(function (b) {
    b.textContent = neCreateText(d);
    if (probs.length) b.setAttribute('aria-disabled', 'true'); else b.removeAttribute('aria-disabled');
  });
  var st = document.querySelector('#ncBar .nc-mbar-s');
  if (st) { st.textContent = neLeftText(probs.length); st.className = 'nc-mbar-s ' + (probs.length ? 'open' : 'ok'); }
  set('neLabelErr', ncErrs(d, 'label'));
  set('neCount', neCountHtml(d));
  set('neWhich', neWhichHtml(d));
  set('neWhoErr', ncErrs(d, 'who'));
  (d.rules || []).forEach(function (r, i) {
    var el = document.getElementById('neRw' + i), text = neRuleText(d, i);
    if (el && el.textContent !== text) el.textContent = text;
  });
  set('ncFoot', d.products.length ? ncFootHtml(d) : '');
  set('ncRowsErr', ncErrs(d, 'rows'));
  set('ncRemoved', ncRemovedHtml(d));
  if (nc.addedNote) set('ncNotes', ncNotesHtml());
  var src = ncSource(d);
  d.products.forEach(function (r, i) {
    set('ncMark' + i, ncMarkHtml(svSourceMark(src, r)));
    var e = document.getElementById('ncRowErr' + i), why = svWeightNote(r.weightText);
    if (e && e.textContent !== why) e.textContent = why;
  });
}
function neBlankRule() { var r = {}; RULE_FIELDS.forEach(function (f) { r[f] = []; }); return r; }
function neSetMode(to) {
  to = to === 'grid' ? 'grid' : 'rules';
  try { window.localStorage.setItem(NE_MODE_KEY, to); } catch (e) { /* private window */ }
  var d = repo.draft;
  if (d) {
    /* an empty rule means nothing, and the grid cannot show one: it goes; the
       rules builder always shows a rule to tick in */
    if (to === 'grid') d.rules = (d.rules || []).filter(edRuleLive);
    else if (!(d.rules || []).length) d.rules = [neBlankRule()];
    markDirty();
  }
  nc.undo = null;
  sv.focus = '[data-nemode="' + to + '"]';
  render();
  App.announce('polite', to === 'grid' ? 'Choosing on the grid.' : 'Choosing with rules.');
}
/* the grid drew new cells or a new allocation choice: the rules follow */
function neSetGrid(g, focusSel) {
  var d = repo.draft; if (!d) return;
  var any = Object.keys(g.cells).length;
  nc.alloc = g.alloc || null;
  nc.exra = g.exra || null;
  nc.entity = g.entity || null;
  nc.undo = null;
  d.rules = any ? edRulesOf(g, neVocab()) : [];
  markDirty(); repo.fieldError = null;
  sv.focus = focusSel || null;
  render(); schedulePreview();
}
function neToggleCells(keys, on) {
  var d = repo.draft, g = neGrid(d); if (!g.ok) return null;
  var cells = {}; Object.keys(g.cells).forEach(function (k) { cells[k] = 1; });
  keys.forEach(function (k) { if (on) cells[k] = 1; else delete cells[k]; });
  return { alloc: g.alloc, exra: g.exra, entity: g.entity, cells: cells };
}
function neCellClick(key) {
  var d = repo.draft, g = neGrid(d); if (!g.ok) return;
  var at = '[data-negcell="' + svCssEscape(key) + '"]';
  if (!g.cells[key]) {
    var cell = edCells(neKeys(), neLive(d), neSibs(d), neVocab(), g.alloc, g.exra)[key];
    if (cell && !cell.n) { App.announce('polite', 'No strategic portfolio is in that cell under the allocations chosen.'); return; }
  }
  var next = neToggleCells([key], !g.cells[key]); if (next) neSetGrid(next, at);
}
function neLineClick(field, value) {
  var d = repo.draft, g = neGrid(d), vocab = neVocab(); if (!g.ok) return;
  var keys = field === 'currency'
    ? (vocab.riskLevel || []).map(function (r) { return value + '|' + r; })
    : (vocab.currency || []).map(function (c) { return c + '|' + value; });
  var allOn = keys.every(function (k) { return g.cells[k]; });
  var next = neToggleCells(keys, !allOn);
  if (next) neSetGrid(next, field === 'currency' ? '[data-negcol="' + svCssEscape(value) + '"]' : '[data-negrow="' + svCssEscape(value) + '"]');
}
function neAllocClick(a) {
  var d = repo.draft, g = neGrid(d), allocs = neVocab().allocationType || []; if (!g.ok) return;
  var picked = (g.alloc || allocs).slice();
  var at = picked.indexOf(a);
  if (at !== -1) {
    if (picked.length === 1) { App.announce('polite', 'Keep at least one allocation.'); return; }
    picked.splice(at, 1);
  } else picked.push(a);
  picked = allocs.filter(function (x) { return picked.indexOf(x) !== -1; });
  neSetGrid({ alloc: picked.length === allocs.length ? null : picked, exra: g.exra, entity: g.entity, cells: g.cells }, '[data-nealloc="' + svCssEscape(a) + '"]');
}
/* ticked, not ticked, or both - which is either (D312) */
function neExraClick(v) {
  var d = repo.draft, g = neGrid(d), ras = neVocab().excludeRealAssets || []; if (!g.ok) return;
  var picked = (g.exra || ras).slice();
  var at = picked.indexOf(v);
  if (at !== -1) {
    if (picked.length === 1) { App.announce('polite', 'Keep Ticked, Not ticked, or both.'); return; }
    picked.splice(at, 1);
  } else picked.push(v);
  picked = ras.filter(function (x) { return picked.indexOf(x) !== -1; });
  neSetGrid({ alloc: g.alloc, exra: picked.length === ras.length ? null : picked, entity: g.entity, cells: g.cells }, '[data-neexra="' + svCssEscape(v) + '"]');
}
function neEntityClick(e) {
  var d = repo.draft, g = neGrid(d), ents = neVocab().entity || []; if (!g.ok) return;
  var picked = (g.entity || ents).slice();
  var at = picked.indexOf(e);
  if (at !== -1) {
    if (picked.length === 1) { App.announce('polite', 'Keep at least one custodian.'); return; }
    picked.splice(at, 1);
  } else picked.push(e);
  picked = ents.filter(function (x) { return picked.indexOf(x) !== -1; });
  neSetGrid({ alloc: g.alloc, exra: g.exra, entity: picked.length === ents.length ? null : picked, cells: g.cells }, '[data-neentity="' + svCssEscape(e) + '"]');
}
/* rules the grid cannot draw become the cells they reach, under every
   allocation - only when the desk asks, and undoably */
function neGridReset() {
  var d = repo.draft; if (!d) return;
  var g = edResetGrid(neLive(d), neVocab()); if (!g) return;
  var before = copyRules(d.rules), was = neCount(d);
  nc.alloc = null; nc.exra = null; nc.entity = null;
  d.rules = edRulesOf(g, neVocab());
  nc.undo = before;                       /* set before the redraw, so Undo is there to take focus */
  markDirty(); repo.fieldError = null;
  sv.focus = '[data-negridundo]';
  render(); schedulePreview();
  App.announce('polite', 'The grid now shows the cells the rules covered, under every allocation: ' + svPlural(neCount(repo.draft), 'portfolio')
    + ' instead of ' + was + '. Undo puts the rules back.');
}
function neGridUndo() {
  var d = repo.draft; if (!d || !nc.undo) return;
  d.rules = nc.undo; nc.undo = null;
  markDirty(); repo.fieldError = null;
  sv.focus = '[data-negridreset]||[data-nemode="rules"]';
  render(); schedulePreview();
  App.announce('polite', 'The rules are back as they were.');
}
function neCreate() {
  var d = repo.draft; if (!d || repo.saving) return;
  var probs = neProblems(d);
  if (probs.length) {
    nc.tried = true; nc.touched = true;
    var p = probs[0];
    /* a clash goes to the cell that clashes, or to the message */
    var at = p.f === 'label' ? '#repoLabel'
      : p.f === 'who' ? (p.clash && neMode() === 'grid' ? '.ne-cell.clash||#neWhoErr' : '#neWhoErr')
      : '#ncRows';
    sv.focus = at + '||[data-necreate]';
    render();
    App.announce('assertive', 'Not created yet. ' + p.m);
    return;
  }
  saveDraft();
}
/* Cancel goes back to the sleeve the edition was started from */
function neCancel() {
  if (repo.saving) return;
  var d = repo.draft, of = d && d.edition ? sleeveById(d.edition.ofId) : null;
  var back = of ? { to: of.id, variant: of.variant, category: of.category, sv: sv.mode === 'table' ? { drawer: true } : { level: 2 } }
    : (sv.mode === 'table' ? { sv: { drawer: false } } : { sv: { level: 1 } });
  sv.focus = of ? (sv.mode === 'table' ? '#svDrawerTitle' : '#svTitle') : '[data-reponew]';
  if (repo.dirty) { goTo(back); return; }
  applyTarget(back);
  App.announce('polite', 'Cancelled. No edition was created.');
}

/* ---- the table ------------------------------------------------------------ */
var SV_COLUMNS = [
  ['name', 'Sleeve'], ['category', 'Category'], ['variant', 'Implementation type'],
  ['products', 'Products', 'num'], ['vehicles', 'Vehicles'], ['cost', 'Weighted cost', 'num'],
  ['status', 'Status'], ['created', 'This version created']
];
function svRows() {
  return svSort(svFilter(repo.data.sleeves, { variant: sv.fv, category: sv.fc, query: repo.query }), sv.sort, svOrder());
}
function svCountText(n) {
  var all = (repo.data.sleeves || []).length;
  return n === all ? svPlural(all, 'sleeve') : n + ' of ' + svPlural(all, 'sleeve');
}
function svTbodyHtml(rows) {
  if (!rows.length) {
    return '<tr><td colspan="' + (SV_COLUMNS.length + 1) + '" class="sv-none">No sleeve matches. Clear the search or a filter.</td></tr>';
  }
  var full = sv.sel.length >= SV_COMPARE_MAX;
  return rows.map(function (s) {
    var on = sv.sel.indexOf(s.id) !== -1;
    var open = sv.drawer && repo.draft && repo.draft.id === s.id;
    return '<tr data-svrow="' + s.id + '" data-svmenu="' + s.id + '"' + (open ? ' class="on" aria-current="true"' : '') + '>'
      + '<td class="tick"><input type="checkbox" data-svtick="' + s.id + '"' + (on ? ' checked' : '') + (full && !on ? ' disabled' : '')
      + ' aria-label="Compare ' + esc(s.name + (s.label ? ' (' + s.label + ')' : '') + ', ' + s.variant) + '"></td>'
      + '<td class="nm"><button type="button" class="sv-rowbtn" data-svrow="' + s.id + '">' + esc(s.name) + '</button>' + svEditionChip(s) + '</td>'
      + '<td><span class="sv-cell">' + svSw(s.category) + esc(s.category) + '</span>' + (isFixed(s.category) ? ' <span class="sv-chip mute">Fixed</span>' : '') + '</td>'
      + '<td class="sv-nw">' + esc(s.variant) + '</td>'
      + '<td class="num">' + s.products.length + '</td>'
      + '<td class="sv-nw">' + esc(svVehicles(s).join(', ')) + '</td>'
      + '<td class="num">' + esc(svCostText(s)) + '</td>'
      + '<td>' + svStatusChip(s) + '</td>'
      + '<td class="sv-when">' + esc(shortDateTime(s.createdAt)) + '</td></tr>';
  }).join('');
}
function svSelect(attr, label, all, values, chosen) {
  return '<label class="sv-sel"><span class="sr-only">' + esc(label) + '</span><select ' + attr + ' aria-label="' + esc(label) + '">'
    + '<option value="">' + esc(all) + '</option>'
    + values.map(function (v) { return '<option value="' + esc(v) + '"' + (v === chosen ? ' selected' : '') + '>' + esc(v) + '</option>'; }).join('')
    + '</select></label>';
}
/* The comparison lines the ticked sleeves up product by product - one row
   per product any of them holds, a column per sleeve, a row whose weights
   differ marked - in a panel above the table that closes, rather than a
   page over it (D156 QA). */
function svCompareHtml() {
  var list = sv.sel.map(sleeveById).filter(Boolean);
  if (list.length < 2) return '';
  var names = [], weights = {};
  list.forEach(function (s, i) {
    s.products.forEach(function (r) {
      var key = r.productId;
      if (!weights[key]) { weights[key] = { name: r.product ? r.product.name : r.productId, w: [] }; names.push(key); }
      weights[key].w[i] = r.weight * 100;
    });
  });
  var head = list.map(function (s) {
    return '<th scope="col"><span class="sv-cmp-n">' + esc(s.name) + '</span>' + svEditionChip(s)
      + '<span class="sv-cmp-w">' + svWhere(s.variant, s.category) + '</span>'
      + '<button type="button" class="btn sv-cmp-open" data-svopen="' + s.id + '">Open</button></th>';
  }).join('');
  var body = names.map(function (key) {
    var row = weights[key], vals = list.map(function (s, i) { return row.w[i]; });
    var differ = vals.some(function (v) { return v === undefined || Math.abs(v - vals[0]) > 1e-9; });
    return '<tr' + (differ ? ' class="diff"' : '') + '><th scope="row">' + esc(row.name) + '</th>'
      + vals.map(function (v) { return '<td class="num">' + (v === undefined ? '<span class="sv-hint">not held</span>' : money2(v) + '%') + '</td>'; }).join('') + '</tr>';
  }).join('');
  return '<section class="sv-cmp" aria-labelledby="svCmpTitle"><div class="sv-cmp-h">'
    + '<h3 id="svCmpTitle" tabindex="-1">Comparing ' + svPlural(list.length, 'sleeve') + '</h3>'
    + '<span class="sv-hint">Rows whose weights differ are marked.</span>'
    + '<span class="spacer"></span><button type="button" class="btn" data-svcmpclose>Close the comparison</button></div>'
    + '<div class="sv-cmp-b"><table class="sv-cmpt"><thead><tr><th scope="col">Product</th>' + head + '</tr></thead><tbody>' + body + '</tbody>'
    + '<tfoot><tr><th scope="row">Weighted product cost</th>' + list.map(function (s) { return '<td class="num">' + esc(svCostText(s)) + '</td>'; }).join('') + '</tr>'
    + '<tr><th scope="row">Vehicles</th>' + list.map(function (s) { return '<td>' + esc(svVehicles(s).join(', ')) + '</td>'; }).join('') + '</tr>'
    + '<tr><th scope="row">Status</th>' + list.map(function (s) { return '<td>' + svStatusChip(s) + '</td>'; }).join('') + '</tr>'
    + '</tfoot></table></div></section>';
}
function svDrawerHtml() {
  if (!sv.drawer || !repo.draft) return '';
  var d = repo.draft, editing = svEditing(d, sv.editing, repo.dirty);
  var title = d.create ? 'New sleeve' : d.edition ? 'New edition of ' + d.name : (editing ? 'Editing ' : '') + svDraftName();
  return '<div class="sv-scrim" data-svclose></div>'
    + '<aside class="sv-drawer' + (d.create || d.edition ? ' is-create' : '') + '" role="dialog" aria-labelledby="svDrawerTitle">'
    + '<div class="sv-drawer-h"><h3 id="svDrawerTitle" tabindex="-1">' + esc(title) + '</h3>'
    + '<button type="button" class="btn" data-svclose>Close</button></div>'
    + '<div class="sv-drawer-b sv-scroll" id="svDrawerBody">' + svPageHtml(true) + '</div>'
    + (editing && !d.create && !d.edition ? '<div class="sv-drawer-f">' + svEditControlsHtml() + '</div>' : '')
    + '</aside>';
}
function svTableViewHtml() {
  var rows = svRows();
  var head = SV_COLUMNS.map(function (c) {
    var on = sv.sort && sv.sort.key === c[0];
    var dirWords = c[2] ? (sv.sort && sv.sort.dir === 'desc' ? 'highest first' : 'lowest first')
                        : (sv.sort && sv.sort.dir === 'desc' ? 'Z to A' : 'A to Z');
    return '<th scope="col"' + (c[2] ? ' class="num"' : '') + ' aria-sort="' + (on ? (sv.sort.dir === 'desc' ? 'descending' : 'ascending') : 'none') + '">'
      + '<button type="button" data-svsort="' + c[0] + '"' + (on ? ' title="Sorted ' + dirWords + '"' : '') + '>' + esc(c[1])
      + '<span class="sv-arrow" aria-hidden="true">' + (on ? (sv.sort.dir === 'desc' ? '\u25bc' : '\u25b2') : '') + '</span></button></th>';
  }).join('');
  var tools = '<div class="sv-tools">'
    + svSelect('data-svfv', 'Implementation type', 'All implementation types', repo.data.variants, sv.fv)
    + svSelect('data-svfc', 'Category', 'All categories', repo.data.categories, sv.fc)
    + '<span class="sv-count" id="svCount" role="status">' + svCountText(rows.length) + '</span>'
    + (sv.sort ? '<button type="button" class="btn sv-libord" data-svsort="">Library order</button>' : '')
    + '<span class="spacer"></span>'
    + '<button type="button" class="btn" data-svexport title="The sleeves the table shows, a row per product">Export to Excel</button>'
    + (sv.sel.length
        ? '<span class="sv-hint">' + sv.sel.length + ' ticked</span><button type="button" class="btn" data-svclearticks>Clear ticks</button>'
          + '<button type="button" class="btn" data-svcompare' + (sv.sel.length < 2 ? ' disabled title="Tick two or three sleeves to compare"' : '') + '>Compare ' + sv.sel.length + '</button>'
        : '<span class="sv-hint">Tick up to three rows to compare them</span>')
    + '</div>';
  return '<div class="sv-tarea">'
    + '<div class="sv-tmain"' + (sv.drawer ? ' inert' : '') + '>' + tools
    + (sv.compare ? svCompareHtml() : '')
    + '<div class="sv-tblwrap" id="svTblWrap"><table class="sv-tbl"><caption class="sr-only">Sleeves in the library</caption>'
    + '<thead><tr><th scope="col" class="tick"><span class="sr-only">Compare</span></th>' + head + '</tr></thead>'
    + '<tbody id="svTbody">' + svTbodyHtml(rows) + '</tbody></table></div>'
    + '</div>' + svDrawerHtml() + '</div>';
}

/* Export to Excel: the sleeves the table shows under its filters and
   search, a row per product, fetched as the server's workbook. Read at the
   click, since typing in the search redraws the rows and not the bar. */
function svExport() {
  var rows = svRows(), all = (repo.data.sleeves || []).length;
  if (!rows.length) { App.announce('polite', 'No sleeve matches, so there is nothing to export.'); return; }
  var url = window.API_BASE + '/scenario/repository/sleeves.xlsx'
    + (rows.length === all ? '' : '?ids=' + rows.map(function (s) { return s.id; }).join(','));
  var a = document.createElement('a');
  a.href = url; a.download = '';
  document.body.appendChild(a); a.click(); a.remove();
  App.announce('polite', svPlural(rows.length, 'sleeve') + ' exported to Excel, a row per product.');
}

/* ---- a sleeve's product, its card (D233) -----------------------------------
   Clicking a product on a sleeve's page opens its card over the sleeve: in
   each base currency, the class or mandate a proposal holds of it - as the
   server and the implementation table choose, a fund its first listing, an
   SMA its first mandate in the base currency, else its first (D214, D230) -
   then its classes or mandates as the catalogue shows them, read only. */
function prdHeldIn(p, currency, hedging, category) {
  if (typeof App !== 'undefined' && App.heldListingOf) return App.heldListingOf(p, currency, hedging, category);
  return prdListingsOf(p)[0] || null;
}
/* the hedging policies a proposal may take, as the held choice reads them:
   Equity Not Hedged holds as Unhedged does */
var PRD_HELD_POLICIES = ['Hedged', 'ISG Hedged', 'Unhedged'];
/* what a proposal holds of *p* on a line of *category*, by base currency
   and, where it matters, hedging (D239): [{ ccy, policy, listing }] - one
   row, ccy 'Any', where every proposal holds the same */
function prdHeldRows(p, category) {
  var all = [];
  PRD_CURRENCIES.forEach(function (ccy) {
    PRD_HELD_POLICIES.forEach(function (policy) { all.push({ ccy: ccy, policy: policy, listing: prdHeldIn(p, ccy, policy, category) }); });
  });
  var same = function (a, b) { return a.listing === b.listing; };
  if (all.every(function (r) { return same(r, all[0]); })) return [{ ccy: 'Any', policy: '', listing: all[0].listing }];
  var byPolicy = PRD_CURRENCIES.some(function (ccy) {
    var mine = all.filter(function (r) { return r.ccy === ccy; });
    return mine.some(function (r) { return !same(r, mine[0]); });
  });
  if (byPolicy) return all;
  return all.filter(function (r) { return r.policy === PRD_HELD_POLICIES[0]; })
    .map(function (r) { return { ccy: r.ccy, policy: '', listing: r.listing }; });
}
function svProdDlgHtml() {
  var id = sv.product; if (!id) return '';
  var p = prdEntry(id);
  var close = '<button type="button" class="dlg-close" data-svprodclose aria-label="Close">×</button>';
  var shell = function (title, body) {
    return '<div class="nc-dlg-scrim" data-svprodclose></div>'
      + '<div class="nc-dlg sv-pdlg" role="dialog" aria-modal="true" aria-labelledby="svProdT">'
      + '<div class="nc-dlg-h"><h3 id="svProdT" tabindex="-1">' + title + '</h3><span class="spacer"></span>' + close + '</div>'
      + '<div class="nc-dlg-b sv-pdb">' + body + '</div></div>';
  };
  if (!p) return shell(esc(id), '<p class="sv-hint">' + esc(id) + ' is not in the catalogue, so a proposal cannot hold it.</p>');
  var row = catRow(id) || { p: p, books: [], matched: false, tooBig: false };
  var sma = prdIsSma(p), all = prdListingsOf(p), bench = prdSharedBenchmark(all);
  var entry = svOpenEntry(), mine = entry ? entry.products.filter(function (x) { return x.productId === id; })[0] : null;
  var kind = sma ? 'SMA' : (prdVehicle(p.vehicle) || 'Fund');
  /* the held line per base currency: a fund's is one whatever the currency */
  var heldRow = function (ccy, l, note) {
    var at = all.indexOf(l);
    return '<tr' + (at === 0 ? ' class="first"' : '') + '><th scope="row">' + esc(ccy) + '</th>'
      + '<td><b>' + esc(prdText(l.className) || (sma ? p.name : prdListingLabel(l, all))) + '</b>'
      + (note ? '<small>' + esc(note) + '</small>' : '') + '</td>'
      + '<td class="cd">' + esc(sma ? prdText(l.code) || '—' : prdText(l.isin) || '—') + '</td>'
      + (sma ? '' : '<td>' + esc([l.exchange, l.issueCurrency].filter(Boolean).join(' · ') || '—') + '</td>')
      + '<td>' + esc(sma ? prdText(l.issueCurrency) || '—' : prdText(l.classCurrency) || '—') + '</td>'
      + '<td>' + esc(catHedging(l) || '—') + '</td>'
      + (sma ? '<td>' + esc(prdText(l.assetClass) || p.assetClass || '—') + '</td>' : '')
      /* the fee group that prices it, the held mandate's (D263) */
      + (sma ? '<td>' + esc(prdText(l.feeGroup) || p.feeGroup || '—') + '</td>' : '')
      + '<td class="num">' + catFigure(l.productCost, 2) + '</td></tr>';
  };
  /* by the rules for the sleeve's category (D239) */
  var lineCategory = (entry && entry.category) || (repo.draft && repo.draft.category) || repo.category || p.category || '';
  var held = all.length > 1 ? prdHeldRows(p, lineCategory) : [{ ccy: 'Any', policy: '', listing: all[0] }];
  /* a product with a condition (D264): by its answer first -
     the rows the answer stands for - then the base currency among them */
  var asked = qstFor(p.productId);
  asked = asked && asked.active ? asked : null;
  if (asked) {
    held = [];
    asked.answers.forEach(function (a) {
      var mine = all.filter(function (l) { return prdText(sma ? l.code : l.isin).toLowerCase() === String(a.target).toLowerCase(); });
      var narrowed = Object.assign({}, p, { listings: mine.length ? mine : all });
      (narrowed.listings.length > 1 ? prdHeldRows(narrowed, lineCategory) : [{ ccy: 'Any', policy: '', listing: narrowed.listings[0] }])
        .forEach(function (r) { held.push({ answer: a.label, ccy: r.ccy, policy: r.policy, listing: r.listing }); });
    });
  }
  var byCcy = held.some(function (r) { return r.ccy !== 'Any'; });
  var rows = held.map(function (r) {
    return heldRow(asked ? r.answer + (r.ccy === 'Any' ? '' : ' · ' + r.ccy) + (r.policy ? ' · ' + r.policy : '')
                         : r.ccy + (r.policy ? ' · ' + r.policy : ''), r.listing, '');
  }).join('');
  var heldBy = asked ? 'by the answer to its condition' + (byCcy ? ', then the proposal’s base currency' : '')
    : held.length === 1 ? 'the same in every proposal'
    : held[0].policy ? 'by the proposal’s base currency and hedging' : 'by the proposal’s base currency';
  var head = '<tr><th scope="col">' + (asked ? 'Answer' + (byCcy ? ' · base currency' : '') : 'Base currency' + (held[0].policy ? ' · hedging' : ''))
    + '</th><th scope="col">' + (sma ? 'Mandate' : 'Class · listing') + '</th>'
    + '<th scope="col">' + (sma ? 'Code' : 'ISIN') + '</th>' + (sma ? '' : '<th scope="col">Listed</th>')
    + '<th scope="col">Ccy</th><th scope="col">Hedging</th>' + (sma ? '<th scope="col">Asset class</th><th scope="col">Fee group</th>' : '')
    + '<th scope="col" class="num">Cost %</th></tr>';
  var alt = mine && mine.alternative
    ? '<p class="sv-pnote">Below its minimum of ' + esc(catMoney(all[0].minimumInvestment)) + ', a proposal holds '
      + (mine.alternativeProduct ? '<button type="button" class="sv-plink sm" data-svprod="' + esc(mine.alternative) + '">' + esc(mine.alternativeProduct.name) + '</button>'
         : esc(mine.alternative) + ' (not in the catalogue)') + ' instead.</p>' : '';
  var fact = function (label, html) { return '<div><small>' + label + '</small><b>' + html + '</b></div>'; };
  /* the catalogue's tables, without their grips: the order is set on the card */
  var still = Object.assign({}, p, { cardOnly: true });
  return shell(esc(p.name),
    '<p class="sv-pmeta"><span class="prd-kind ' + (sma ? 's' : 'f') + '">' + esc(kind) + '</span> <span class="tk">' + esc(p.productId) + '</span>'
      + (p.withdrawn ? ' <span class="sv-chip warn">withdrawn</span>' : '')
      + (mine ? ' <span class="sv-hint">· ' + money2(mine.weight * 100) + '% of this sleeve</span>' : '') + '</p>'
    + '<div class="prd-lst-v sv-pheld"><div class="h">What a proposal holds <small>'
      + heldBy + ' · ' + esc(lineCategory || 'no category') + '</small></div>'
      + '<div class="prd-lst-tw"><table class="prd-lst-t sv-pht"><thead>' + head + '</thead><tbody>' + rows + '</tbody></table></div></div>'
    + alt
    + '<div class="prd-kf">'
    + fact('Category', esc(p.category || '—')) + fact('Asset class', esc(p.assetClass || '—'))
    + fact('Vehicle', esc(p.vehicle) + ' · ' + esc(p.style)) + prdFeeGroupFact(p, fact)
    + fact('Provider', esc(p.provider || '—')) + fact('Source', esc(p.source || '—'))
    + fact('Liquidity', esc(p.liquidity || '—')) + fact('Minimum', esc(catMoney(all[0].minimumInvestment)))
    + '</div>'
    + (sma ? prdMandatesHtml(still, row, bench === null) : prdClassesHtml(still, row, bench === null) + prdPlacesHtml(still, row))
    + '<p class="sv-pfoot"><span class="sv-hint">To change the order, and so what a proposal holds, open the card in the catalogue.</span> '
    + '<button type="button" class="cat-link" data-svprodcat="' + esc(id) + '">Open in the catalogue →</button></p>');
}

function sleevesViewHtml() {
  var body = sv.mode === 'table'
    ? svTableViewHtml()
    : '<div class="sv-body sv-scroll" id="svBody">' + svCardsBodyHtml() + '</div>';
  return '<div class="sv is-' + sv.mode + '">' + '<div class="sv-top">' + svBarHtml() + svKeptOfferHtml() + '</div>'
    + body + ncDialogHtml() + svProdDlgHtml() + '</div>' + sleeveMenuHtml();
}

/* ---- moving about --------------------------------------------------------- */
function svProdClose() {
  var from = sv.returnProd; sv.product = null; sv.returnProd = null;
  sv.focus = from && from.dataset ? '[data-svprod="' + from.dataset.svprod + '"]' : null;
  render();
}
function svCardsKey() { return [repo.variant, sv.level, repo.category, repo.draft && repo.draft.id].join('|'); }
function svSwitchMode(to) {
  if (to === sv.mode || (to !== 'cards' && to !== 'table')) return;
  /* not while unsaved changes are holding a move: the notice answers first */
  if (repo.leaving) { sv.focus = '[data-repokeep]'; render(); return; }
  if (to === 'table') {
    var category = repo.draft && repo.draft.create && sv.level === 2 ? repo.draft.category : repo.category;
    var t = svToTable({ variant: repo.variant, category: category, level: sv.level, query: repo.query });
    /* back from a look at the cards that changed nothing: the table as it was */
    var was = sv.lastTable;
    if (was && was.cardsKey === svCardsKey() && !repo.query.trim()) { t.fv = was.fv; t.fc = was.fc; sv.compare = was.compare; }
    sv.fv = t.fv; sv.fc = t.fc; sv.drawer = t.drawer && !!repo.draft;
    if (sv.drawer) sv.compare = false;
    sv.returnTo = repo.draft && repo.draft.id;
  } else {
    var open = sv.drawer ? (svOpenEntry() || (repo.draft ? { variant: repo.draft.edition ? repo.draft.edition.variant : repo.variant,
      category: repo.draft.create ? repo.draft.category : repo.category } : null)) : null;
    var c = svToCards({ fv: sv.fv, fc: sv.fc, drawer: sv.drawer }, open);
    var keep = { fv: sv.fv, fc: sv.fc, compare: sv.compare };
    if (c.variant && repo.data.variants.indexOf(c.variant) !== -1) repo.variant = c.variant;
    if (c.category && repo.data.categories.indexOf(c.category) !== -1) repo.category = c.category;
    sv.level = c.level; sv.drawer = false;
    keep.cardsKey = svCardsKey(); sv.lastTable = keep;
  }
  sv.mode = to;
  try { window.localStorage.setItem(SV_VIEW_KEY, to); } catch (e) { /* private window */ }
  sv.focus = '[data-svmode="' + to + '"]';
  render();
  App.announce('polite', (to === 'table' ? 'Table' : 'Cards') + ' view' + (repo.dirty ? '. Your unsaved changes are still open.' : '.'));
}
/* Opening a sleeve: through goTo, so an unsaved draft asks first. The
   type and category always come from the sleeve itself - the editor's
   checks (fixed, editions, the preview) read them. */
function svOpen(id) {
  var s = sleeveById(id); if (!s) return;
  var table = sv.mode === 'table';
  if (table) sv.returnTo = id;
  var place = table ? { drawer: true, compare: false } : { level: 2 };
  if (table) { var f = svFollow({ fv: sv.fv, fc: sv.fc }, s); place.fv = f.fv; place.fc = f.fc; }
  sv.focus = table ? '#svDrawerTitle' : '#svTitle';
  if (repo.draft && repo.draft.id === id && !repo.draft.create && !repo.draft.edition) {
    repo.variant = svHome(s); repo.category = s.category;
    Object.keys(place).forEach(function (k) { sv[k] = place[k]; });
    if (!table) repo.query = '';
    render(); return;
  }
  var go = { to: id, variant: svHome(s), category: s.category, sv: place };
  if (!table) go.then = function () { repo.query = ''; };
  goTo(go);
}
function svRowFocus() {
  return (sv.returnTo != null ? '.sv-rowbtn[data-svrow="' + sv.returnTo + '"]||' : '') + '.sv-rowbtn||[data-svfv]';
}
function svCloseDrawer() {
  sv.focus = svRowFocus();
  goTo({ sv: { drawer: false } });
}
/* up one level, the way Escape and Cancel read it: a sleeve's page to its
   category, a category to the tiles; a new sleeve or a new edition through
   its own Cancel, back where it came from */
function svUp() {
  var d = repo.draft;
  if (d && d.create && (sv.mode === 'table' ? sv.drawer : sv.level === 2)) { ncCancel(); return; }
  if (d && d.edition && (sv.mode === 'table' ? sv.drawer : sv.level === 2)) { neCancel(); return; }
  if (sv.mode === 'table') { if (sv.drawer) svCloseDrawer(); return; }
  if (sv.level === 2) { sv.focus = '#svCatTitle'; goTo({ sv: { level: 1 } }); return; }
  if (sv.level === 1) {
    sv.focus = '.sv-tile[data-svtile="' + svCssEscape(repo.category) + '"]||.sv-tile';
    goTo({ sv: { level: 0 } });
  }
}
function svCancel() {
  var d = repo.draft; if (!d) return;
  var was = repo.dirty;
  /* the kept copy (F1) goes only with changes to this draft that are given up */
  if (was && keptDraftFor(d)) { forgetKeptDraft(); repo.kept = null; }
  repo.dirty = false; repo.fieldError = null; repo.error = null; repo.picker = null; repo.stale = null;
  if (d.id) {
    var kept = repo.kept;
    loadDraft(d.id);
    if (!was) repo.kept = kept;
    sv.focus = '[data-svedit]';
    render();
  } else if (d.edition && sleeveById(d.edition.ofId)) {
    var of = sleeveById(d.edition.ofId);
    sv.focus = sv.mode === 'table' ? '#svDrawerTitle' : '#svTitle';
    applyTarget({ to: of.id, variant: of.variant, category: of.category,
                  sv: sv.mode === 'table' ? { drawer: true } : { level: 2 } });
  } else {
    /* a new sleeve that is given up goes back where it came from */
    sv.focus = sv.mode === 'table' ? svRowFocus() : '#svCatTitle||.sv-tile';
    applyTarget(sv.mode === 'table' ? { sv: { drawer: false } } : { sv: { level: sv.level === 2 ? 1 : sv.level } });
  }
  if (was) App.announce('polite', 'Changes discarded.');
}
function svEdit() {
  /* an order moved on the page and not saved goes into the editor with it (D201) */
  var entry = svOpenEntry();
  if (entry && sv.order && sv.order.id === entry.id && repo.draft) {
    var ids = sv.order.ids;
    repo.draft.products.sort(function (a, b) { return ids.indexOf(a.productId) - ids.indexOf(b.productId); });
    markDirty();
  }
  sv.order = null;
  sv.editing = true; repo.confirmDelete = false;
  sv.focus = '#repoName||#repoLabel||#repoNote';
  render();
}
function svCssEscape(v) {
  return (window.CSS && CSS.escape) ? CSS.escape(String(v)) : String(v).replace(/["\\]/g, '\\$&');
}
/* the first of '||'-separated selectors that finds something enabled and
   visible; failing all of them the view switch, so focus never drops to
   the page behind */
function svFocusNow(selectors) {
  var list = String(selectors || '').split('||').concat(['[data-svmode][aria-pressed="true"]']);
  for (var i = 0; i < list.length; i += 1) {
    var sel = list[i].trim(); if (!sel) continue;
    var el = null;
    try { el = document.querySelector('#repoDialog ' + sel); } catch (e) { el = null; }
    if (el && el.focus && !el.disabled && (el.offsetParent !== null || el.getClientRects().length)) {
      el.focus({ preventScroll: false });
      if (document.activeElement === el) return;
    }
  }
}
/* after every render of the view: focus where the move asked, keep the
   keyboard in the drawer while it is open, and put it on the notice when
   unsaved changes block a move */
function svAfterRender() {
  var dialog = document.querySelector('#repoDialog .dialog.repo'); if (!dialog) return;
  var dlg = repo.view === 'sleeves' && !!nc.dlg && ncFormOpen();
  var modal = repo.view === 'sleeves' && ((sv.mode === 'table' && sv.drawer) || dlg);
  ['.sv-top', '#svBody', '.sv-tarea'].forEach(function (sel) {
    var el = dialog.querySelector(sel);
    if (el) { if (dlg) el.setAttribute('inert', ''); else el.removeAttribute('inert'); }
  });
  /* the pinned summary fits the box it scrolls in, Create always in view */
  ncFitSide();
  ['.repo-h', '.repo-f'].forEach(function (sel) {
    var el = dialog.querySelector(':scope > ' + sel);
    if (el && repo.view === 'sleeves') { if (modal) el.setAttribute('inert', ''); else el.removeAttribute('inert'); }
  });
  if (repo.view !== 'sleeves') return;
  if (repo.leaving && sv.leavingSeen !== repo.leaving) {
    sv.leavingSeen = repo.leaving; sv.pending = sv.focus; sv.focus = null;
    var keep = dialog.querySelector('[data-repokeep]'); if (keep) keep.focus();
    return;
  }
  if (!repo.leaving) sv.leavingSeen = null;
  if (sv.focus) { var f = sv.focus; sv.focus = null; svFocusNow(f); }
}
/* A redraw replaces the boxes that scroll, and a new box starts at its top:
   ticking a rule chip or opening a revision far down a sleeve's page threw
   the reader back to its title. Where the redraw leaves you in the same place
   - the same view, level, sleeve and drawer - each box is put back where it
   was; a move somewhere else starts at the top, as it should. */
function svPlace() {
  return [repo.view, sv.mode, sv.level, sv.drawer, sv.compare, !!repo.query.trim(),
          repo.draft ? (repo.draft.id || (repo.draft.edition ? 'edition' : 'new')) : ''].join('|');
}
function svScrollKeep() {
  var same = sv.lastPlace === svPlace();
  var saved = ['svBody', 'svTblWrap', 'svDrawerBody'].map(function (id) {
    var el = document.getElementById(id);
    return el ? { id: id, top: el.scrollTop, left: el.scrollLeft } : null;
  });
  return function () {
    if (same) {
      saved.forEach(function (x) {
        var el = x && document.getElementById(x.id);
        if (el) { el.scrollTop = x.top; el.scrollLeft = x.left; }
      });
    }
    sv.lastPlace = repo.open ? svPlace() : null;
  };
}
/* typing in the search redraws the results, never the box (C1) */
function svRefreshResults() {
  if (sv.mode === 'table') {
    var rows = svRows();
    var body = document.getElementById('svTbody'); if (body) body.innerHTML = svTbodyHtml(rows);
    var count = document.getElementById('svCount'); if (count) count.textContent = svCountText(rows.length);
  } else {
    var pane = document.getElementById('svBody'); if (pane) pane.innerHTML = svCardsBodyHtml();
  }
  var ctx = document.getElementById('svCtx'); if (ctx) ctx.innerHTML = svContextHtml();
}
/* the editing controls follow typing without a redraw (F2) */
function svRefreshControls() {
  document.querySelectorAll('#repoDialog [data-svstate]').forEach(function (el) { el.innerHTML = svStateHtml(); });
  document.querySelectorAll('#repoDialog [data-svcancel]').forEach(function (el) { el.textContent = svCancelLabel(); });
  document.querySelectorAll('#repoDialog [data-reposave]').forEach(function (b) { b.disabled = !svCanSave(); });
  var note = document.getElementById('repoRenameNote'); if (note) note.textContent = renameWarning();
}
/* an unsaved draft kept from an earlier visit, read once the library is in */
function svReadKeptOffer() {
  try {
    var held = JSON.parse(window.localStorage.getItem(DRAFT_KEY) || 'null');
    if (!held || !held.key || !held.draft) return null;
    var m = /^(sleeve|edition):(\d+)$/.exec(held.key);
    /* what it belonged to may have been archived since: still offered, so the
       banner can say so and the changes are not lost unseen (D158 review) */
    return held;
  } catch (e) { return null; }
}
function svOpenKept() {
  var k = sv.keptOffer; if (!k) return;
  sv.keptOffer = null;
  var m = /^(sleeve|edition):(\d+)$/.exec(k.key);
  var place = sv.mode === 'table' ? { drawer: true, compare: false } : { level: 2 };
  var then = function () {
    repo.draft = ncRevive(k.draft); repo.kept = null; sv.editing = true; markDirty();
    sv.focus = '#repoName||#repoLabel||#repoNote';
    render();
  };
  /* the sleeve it belongs to may have been archived since: say so, keep the
     offer to discard, never throw (D158 review) */
  var target = m ? sleeveById(parseInt(m[2], 10)) : null;
  if (m && !target) {
    sv.keptOffer = k;
    sv.focus = '[data-svkeptdrop]';
    render();
    App.announce('assertive', svKeptGoneText(k));
    return;
  }
  if (m && m[1] === 'sleeve') {
    goTo({ to: target.id, variant: target.variant, category: target.category, sv: place, then: then });
  } else if (m) {
    goTo({ variant: target.variant, category: target.category, fresh: true, edition: { ofId: target.id, name: target.name }, sv: place, then: then });
  } else {
    goTo({ variant: k.variant, category: k.category, fresh: true, create: true, sv: place, then: then });
  }
}

/* ---- rendering: the archive (D66, option A) -----------------------------
   The sleeves taken out of the library, as one searchable table across every
   book. Built on the catalogue's chrome - the same search, chips, sortable
   head and dense rows - because an admin who has learned one should not have
   to learn the other. Ticking rows collects a batch; opening one shows what
   it held, its history, and the way back. */
function arcRows() {
  return archivedSleeves().map(function (s) {
    var live = (s.offeredUnder || []).filter(function (v) { return !svUnder(s, v); });
    return { s: s, held: s.products.length, liveElsewhere: live,
             hay: (s.name + ' ' + s.category + ' ' + s.variant + ' ' + (s.archivedBy || '') + ' '
               + s.products.map(function (r) { return r.product ? r.product.name : r.productId; }).join(' ')).toLowerCase() };
  });
}
function arcPasses(row, except) {
  var q = arc.query.trim().toLowerCase();
  if (q && row.hay.indexOf(q) === -1) return false;
  for (var f in arc.filters) {
    if (f === except || !arc.filters[f]) continue;
    if (String(row.s[f] || '') !== arc.filters[f]) return false;
  }
  return true;
}
function arcVisible() {
  var rows = arcRows().filter(function (r) { return arcPasses(r); });
  var key = arc.sort.key, dir = arc.sort.dir === 'desc' ? -1 : 1;
  rows.sort(function (a, b) {
    var x = key === 'held' ? a.held : (key === 'revisions' ? a.s.revisions : String(a.s[key] || '').toLowerCase());
    var y = key === 'held' ? b.held : (key === 'revisions' ? b.s.revisions : String(b.s[key] || '').toLowerCase());
    if (x < y) return -dir; if (x > y) return dir;
    return a.s.id - b.s.id;
  });
  return rows;
}
function arcFacet(field, order) {
  var counts = {};
  arcRows().forEach(function (r) { if (arcPasses(r, field)) { var v = r.s[field] || ''; counts[v] = (counts[v] || 0) + 1; } });
  var values = Object.keys(counts);
  if (order) values.sort(function (a, b) { return order.indexOf(a) - order.indexOf(b); });
  else values.sort();
  return values.map(function (v) { return { value: v, count: counts[v] }; });
}
function arcSelect(field, label, order) {
  var chosen = arc.filters[field] || '';
  var values = arcFacet(field, order);
  return '<label class="arc-sel' + (chosen ? ' on' : '') + '"><span>' + esc(label) + '</span>'
    + '<select data-arcfilter="' + field + '">'
    + '<option value="">' + (chosen ? 'Any' : 'Any') + '</option>'
    + values.map(function (v) {
        return '<option value="' + esc(v.value) + '"' + (v.value === chosen ? ' selected' : '') + '>'
          + esc(v.value) + ' (' + v.count + ')</option>';
      }).join('')
    + '</select></label>';
}
function arcFiltersInForce() {
  var n = arc.query.trim() ? 1 : 0;
  for (var f in arc.filters) if (arc.filters[f]) n += 1;
  return n;
}
function arcToolbarHtml() {
  return '<div class="cat-tools arc-tools">'
    + '<label class="cat-search"><span aria-hidden="true">⌕</span>'
    + '<input type="search" id="arcSearch" placeholder="Search sleeve, product, who…" value="' + esc(arc.query) + '"'
    + ' aria-label="Search the archive"><kbd aria-hidden="true">/</kbd></label>'
    + arcSelect('variant', 'Implementation type', repo.data.variants)
    + arcSelect('category', 'Category', repo.data.categories)
    + arcSelect('archivedBy', 'Archived by')
    + (arcFiltersInForce() ? '<button type="button" class="cat-clear" data-arcclear>Clear</button>' : '')
    + '<span class="cat-count" id="arcCount">' + arcCountText() + '</span>'
    + '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/archive.csv') + '" download>Export CSV</a>'
    + '</div>';
}
function arcCountText() {
  var all = archivedSleeves().length, shown = arcVisible().length;
  if (!all) return 'Nothing archived';
  return (shown === all ? all : shown + ' of ' + all) + ' archived sleeve' + (all === 1 ? '' : 's');
}
function arcHeadHtml() {
  var visible = arcVisible();
  var allOn = visible.length > 0 && visible.every(function (r) { return arc.selected.indexOf(r.s.id) !== -1; });
  return '<tr><th class="pinc">'
    + (visible.length
        ? '<input type="checkbox" data-arcselall aria-label="Select every shown sleeve"'
          + (allOn ? ' checked' : '') + '>' : '')
    + '</th>'
    + ARC_COLUMNS.map(function (c) {
        var sorted = arc.sort.key === c.key;
        return '<th' + (c.num ? ' class="num"' : '') + ' aria-sort="' + (sorted ? (arc.sort.dir === 'desc' ? 'descending' : 'ascending') : 'none') + '">'
          + '<button type="button" class="cat-sort' + (sorted ? ' on' : '') + '" data-arcsort="' + c.key + '">' + esc(c.label)
          + (sorted ? (arc.sort.dir === 'desc' ? ' ▼' : ' ▲') : '') + '</button></th>';
      }).join('') + '<th></th></tr>';
}
function arcBodyHtml() {
  var rows = arcVisible();
  if (!rows.length) {
    return '<tr><td colspan="' + (ARC_COLUMNS.length + 2) + '" class="cat-empty">'
      + (archivedSleeves().length
          ? 'No archived sleeve matches' + (arc.query.trim() ? ' <b>“' + esc(arc.query.trim()) + '”</b>' : '') + ' with the filters in force. '
            + '<button type="button" class="cat-clear" data-arcclear>Clear the filters</button>'
          : 'Nothing has been archived. A sleeve archived from the editor keeps its history and appears here.')
      + '</td></tr>';
  }
  return rows.map(function (r) {
    var s = r.s, on = arc.selected.indexOf(s.id) !== -1, open = arc.detail === s.id;
    return '<tr data-arcrow="' + s.id + '" class="' + (on ? 'pin' : '') + (open ? ' on' : '') + '" aria-selected="' + open + '">'
      + '<td class="pinc"><input type="checkbox" data-arcsel="' + s.id + '" aria-label="Select ' + esc(s.name) + '"' + (on ? ' checked' : '') + '></td>'
      + '<td><b>' + esc(s.name) + '</b>' + (s.problems.length ? ' <span class="warn">' + s.problems.length + ' problem' + (s.problems.length === 1 ? '' : 's') + '</span>' : '') + '</td>'
      + '<td>' + esc(s.category) + '</td>'
      + '<td>' + esc(s.variant) + '</td>'
      + '<td class="num">' + r.held + '</td>'
      + '<td>' + esc(shortDateTime(s.createdAt)) + '</td>'
      + '<td>' + esc(shortDate(s.archivedAt)) + (s.archivedBy ? ' <span class="mut">· ' + esc(s.archivedBy) + '</span>' : '') + '</td>'
      + '<td class="num">' + s.revisions + '</td>'
      + '<td class="arc-status">' + (s.supersededBy
          ? '<span class="arc-badge gone" title="Replaced when a newer version was saved">earlier version</span>'
          : r.liveElsewhere.length
          ? '<span class="arc-badge live" title="A sleeve of this name is in the library under ' + esc(r.liveElsewhere.join(', ')) + '">live under ' + esc(r.liveElsewhere.join(', ')) + '</span>'
          : '<span class="arc-badge gone">archived</span>') + '</td>'
      + '</tr>';
  }).join('');
}
function arcDetailHtml() {
  var entry = arc.detail != null ? archivedById(arc.detail) : null;
  if (!entry) return '';
  var under = function (x) { return x.category === entry.category && svShares(x, entry); };
  var blocked = (repo.data.sleeves || []).filter(under).some(function (x) {
    return x.name.trim().toLowerCase() === entry.name.trim().toLowerCase();
  });
  var full = entry.fixed && (repo.data.sleeves || []).filter(under).length >= 1;
  var why = blocked ? 'A sleeve of that name is in the library again — rename or archive it first.'
    : (full ? entry.category + ' already holds its one sleeve here.' : '');
  var products = entry.products.map(function (row) {
    var label = row.product ? esc(row.product.name) + ' <span class="mut">' + esc(productMeta(row.product)) + '</span>'
      : esc(row.productId) + ' <span class="warn">not in the catalogue</span>';
    return '<li><span class="w">' + money2(row.weight * 100) + '%</span><span>' + label + '</span></li>';
  }).join('');
  return '<div class="arc-detail" id="arcDetail">'
    + '<div class="arc-dh"><div><h3>' + esc(entry.name) + '</h3>'
    + '<p>' + esc(entry.category) + ' · ' + esc(entry.variant) + '</p>'
    + '<p class="repo-prov">' + (entry.supersededBy ? 'Replaced by a newer version ' : 'Archived ')
    + esc(shortDateTime(entry.archivedAt)) + (entry.archivedBy ? ' by ' + esc(entry.archivedBy) : '')
    + ' · this version created ' + esc(shortDateTime(entry.createdAt)) + (entry.createdBy ? ' by ' + esc(entry.createdBy) : '')
    + (entry.note ? ' · “' + esc(entry.note) + '”' : '') + '</p></div>'
    + '<div class="arc-dact">'
    + (why ? '<span class="repo-problems">' + esc(why) + '</span>' : '')
    + '<button type="button" class="btn btn-primary" data-arcrestore="' + entry.id + '"' + (why || repo.saving ? ' disabled' : '') + '>Restore to the library</button>'
    + '<button type="button" class="dlg-close arc-dclose" data-arcdetailclose aria-label="Close">×</button>'
    + '</div></div>'
    + '<div class="arc-db"><div><p class="m-lbl repo-pane-h arc-lbl">What it held when it was archived</p>'
    + '<ul class="rev-products big">' + products + '</ul></div>'
    + '<div>' + historyPanelHtml(entry.id, entry.revisions) + '</div></div>'
    + '</div>';
}
function archiveViewHtml() {
  return arcToolbarHtml()
    + '<div class="arc-b">'
    + '<div class="cat-tblwrap arc-tblwrap" tabindex="0" aria-label="Archived sleeves, scrolls">'
    + '<table class="cat-tbl dense arc-tbl"><thead id="arcHead">' + arcHeadHtml() + '</thead>'
    + '<tbody id="arcBody">' + arcBodyHtml() + '</tbody></table></div>'
    + arcDetailHtml()
    + '</div>';
}
function updateArchive() {
  var head = document.getElementById('arcHead'); if (head) head.innerHTML = arcHeadHtml();
  var body = document.getElementById('arcBody'); if (body) body.innerHTML = arcBodyHtml();
  var count = document.getElementById('arcCount'); if (count) count.innerHTML = arcCountText();
  var foot = document.getElementById('arcFoot'); if (foot) foot.outerHTML = arcFooterHtml();
  syncHash();
}
function arcFooterHtml() {
  var n = arc.selected.length;
  var d = repo.data;
  return '<div class="repo-f arc-f" id="arcFoot">'
    + '<span class="repo-src">Archive · ' + archivedSleeves().length + ' sleeve' + (archivedSleeves().length === 1 ? '' : 's')
    + ' · ' + (d.store.revisions || 0) + ' versions on record</span>'
    + '<span class="spacer"></span>'
    + (repo.error ? '<span class="md-err" role="alert">' + esc(repo.error) + '</span>' : '')
    + (n ? '<span class="repo-src">' + n + ' selected</span>'
         + '<button type="button" class="btn" data-arcclearsel>Clear</button>'
         + '<button type="button" class="btn btn-primary" data-arcrestoresel' + (repo.saving ? ' disabled' : '') + '>'
         + (repo.saving ? 'Restoring…' : 'Restore ' + n + ' sleeve' + (n === 1 ? '' : 's')) + '</button>'
       /* the hint only where there is something to tick (E3): under an empty
          table, beside a count of zero, it described a control that was not
          there */
       : (archivedSleeves().length
            ? '<span class="repo-src">Tick sleeves to restore several at once</span>' : ''))
    + '</div>';
}

/* ---- rendering: the activity feed (D66, option C) ------------------------
   The record read as a story: every revision across every sleeve, newest
   first, grouped by day. What happened is a sentence, what moved is the line
   under it, and the version it produced is one click away. The page is what
   the server handed back - a filter change is a fresh read, not a sift. */
function actParams(before) {
  var q = new URLSearchParams();
  if (act.actions.length) q.set('actions', act.actions.join(','));
  if (act.area) q.set('areas', act.area);
  if (act.actor) q.set('actor', act.actor);
  if (act.variant) q.set('variant', act.variant);
  if (act.query.trim()) q.set('q', act.query.trim());
  if (act.range !== 'all') {
    var days = parseInt(act.range, 10) || 30;
    var since = new Date(Date.now() - days * 86400000);
    q.set('since', since.toISOString().slice(0, 10));
  }
  q.set('limit', '60');
  if (before) q.set('before', before);
  return q.toString();
}
async function loadActivity(reset) {
  if (act.busy) return;
  act.busy = true; act.error = null;
  if (reset) { act.entries = []; act.next = null; }
  render();
  try {
    var r = await api('GET', '/scenario/repository/activity?' + actParams(reset ? null : act.next));
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not read the record (' + r.status + ')'));
    act.entries = reset ? r.body.entries : act.entries.concat(r.body.entries);
    act.next = r.body.next; act.total = r.body.total; act.facets = r.body.facets;
    act.earliest = r.body.earliest || '';
    act.loaded = true;
  } catch (err) { act.error = err.message; }
  act.busy = false; render();
}
function actRefresh() {
  /* the search box is live; the rest is one read per change */
  if (actTimer) clearTimeout(actTimer);
  actTimer = setTimeout(function () { actTimer = null; loadActivity(true); }, 220);
}
function actSelect(name, attr, label, values, chosen) {
  return '<label class="arc-sel' + (chosen ? ' on' : '') + '"><span>' + esc(label) + '</span>'
    + '<select data-' + attr + '>' + values.map(function (v) {
        return '<option value="' + esc(v[0]) + '"' + (v[0] === chosen ? ' selected' : '') + '>' + esc(v[1]) + '</option>';
      }).join('') + '</select></label>';
}
function actToolbarHtml() {
  var facets = act.facets || { action: {}, actor: {}, variant: {}, area: {} };
  var areaCounts = facets.area || {};
  var areas = [['', 'Every area']].concat(ACT_AREAS.map(function (a) {
    return [a[0], a[1] + ' (' + (areaCounts[a[0]] || 0) + ')'];
  }));
  var chips = ACT_ACTIONS.map(function (a) {
    var on = act.actions.indexOf(a) !== -1, n = facets.action[a] || 0;
    return '<button type="button" class="act-chip' + (on ? ' on' : '') + (!on && !n ? ' off' : '') + '" data-acttoggle="' + a + '" aria-pressed="' + on + '">'
      + esc(ACTION_LABELS[a]) + '<span class="n">' + n + '</span></button>';
  }).join('');
  var people = [['', 'Anyone']].concat(Object.keys(facets.actor).map(function (k) { return [k, k + ' (' + facets.actor[k] + ')']; }));
  if (act.actor && !facets.actor[act.actor]) people.push([act.actor, act.actor + ' (0)']);
  var books = [['', 'All implementation types']].concat((repo.data.variants || []).map(function (v) { return [v, v + ' (' + (facets.variant[v] || 0) + ')']; }));
  return '<div class="cat-tools act-tools">'
    + '<label class="cat-search"><span aria-hidden="true">⌕</span>'
    + '<input type="search" id="actSearch" placeholder="Search sleeve, product, who, what changed…" value="' + esc(act.query) + '"'
    + ' aria-label="Search the record"><kbd aria-hidden="true">/</kbd></label>'
    + '<span class="act-chips" role="group" aria-label="Actions">' + chips + '</span>'
    + actSelect('area', 'actarea', 'Area', areas, act.area)
    + actSelect('who', 'actwho', 'Who', people, act.actor)
    + actSelect('book', 'actbook', 'Implementation type', books, act.variant)
    + actSelect('range', 'actrange', 'When', ACT_RANGES, act.range)
    + ((act.query.trim() || act.actions.length || act.actor || act.variant || act.area || act.range !== '30d')
        ? '<button type="button" class="cat-clear" data-actclear>Clear</button>' : '')
    + '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/activity.csv?' + actParams(null).replace(/&?limit=\d+/, '')) + '" download>Export CSV</a>'
    + '<button type="button" class="btn" data-actseed' + (repo.saving ? ' disabled' : '')
    + ' title="Write the repository as it stands - the fee card, the catalogue, the sleeves and their rules, and every setting kept here - into the files a new install starts from, in the project folder.">Write seed files</button>'
    + '</div>';
}
/* The seed files (D295): the repository as it stands, written into the
   files a new install starts from. Beside the record's own export, because
   it is the repository's other way out; the footer says what went where. */
function seedFilesSummary(s) {
  var words = { 'fee card': 'rates', catalogue: 'products', sleeves: 'sleeve editions', rules: 'rules', settings: 'settings' };
  return s.files.map(function (f) { return f.path + ' (' + f.count + ' ' + (words[f.what] || '') + ')'; }).join(', ')
    + (s.switchedOff ? '; ' + s.switchedOff + ' sleeve' + (s.switchedOff === 1 ? '' : 's') + ' switched off' : '');
}
async function writeSeedFiles() {
  if (repo.saving) return;
  repo.saving = true; repo.error = null; act.seed = null; render();
  try {
    var r = await api('POST', '/scenario/repository/seed-files', {});
    if (!r) return;
    if (!r.ok) {
      repo.error = r.body.error || ('Could not write the seed files (' + r.status + ')');
    } else {
      act.seed = r.body.seedFiles;
      sv.focus = '[data-actseed]';
      App.announce('polite', 'Seed files written: ' + seedFilesSummary(act.seed));
    }
  } catch (err) { repo.error = err.message; }
  repo.saving = false; render();
}
function actSentence(e) {
  var what = ACTION_WORDS[e.action] || e.action;
  return '<b>' + esc(e.name) + '</b> <span class="act-badge ' + esc(e.action) + '">' + esc(ACTION_LABELS[e.action] || e.action) + '</span>'
    + ' <span class="mut">' + esc(what) + (e.actor ? ' by ' + esc(e.actor) : '') + '</span>';
}
function actFeedHtml() {
  if (!act.loaded && act.busy) return '<p class="repo-loading">Reading the record…</p>';
  if (act.error && !act.entries.length) return '<p class="repo-loading md-err">' + esc(act.error) + '</p>';
  if (!act.entries.length) {
    return '<p class="repo-none act-none">Nothing on record'
      + (act.range !== 'all' ? ' in the last ' + esc(act.range.replace('d', ' days')) : '')
      + ' with the filters in force.'
      + (act.range !== 'all' ? ' <button type="button" class="cat-clear" data-actrange="all">Show all time</button>' : '') + '</p>';
  }
  var out = [], day = null;
  act.entries.forEach(function (e) {
    var d = (e.at || '').slice(0, 10);
    if (d !== day) {
      day = d;
      out.push('<p class="act-day">' + esc(longDate(e.at)) + '</p>');
    }
    /* the catalogue, the fee card, the overlay rules and the split (D167) */
    if (e.area && e.area !== 'sleeves') { out.push(actOtherHtml(e)); return; }
    var sub = esc(e.category) + ' · ' + esc(e.variant) + ' · r' + e.revision
      + (e.action === 'baseline' ? ' · history begins here' : '')
      + (e.products.length ? ' · ' + e.products.length + ' product' + (e.products.length === 1 ? '' : 's') : '');
    var changes = e.changes.length ? '<ul class="rev-changes act-changes">' + e.changes.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>' : '';
    var action;
    if (e.sleeveArchived) {
      action = '<button type="button" class="btn act-btn" data-actview="' + e.sleeveId + '" data-actrev="' + e.revision + '" data-actarchived="1">Open in Archive</button>'
        + (e.action === 'deleted' && e.current ? '<button type="button" class="btn act-btn" data-actrestore="' + e.sleeveId + '"' + (repo.saving ? ' disabled' : '') + '>Restore</button>' : '');
    } else {
      action = '<button type="button" class="btn act-btn" data-actview="' + e.sleeveId + '" data-actrev="' + e.revision + '">'
        + (e.current ? 'Open sleeve' : 'View r' + e.revision) + '</button>';
    }
    out.push('<div class="act-ev' + (e.current ? ' now' : '') + '">'
      + '<span class="t">' + esc((e.at || '').slice(11, 16)) + '</span>'
      + '<div class="w"><p>' + actSentence(e) + '</p><small>' + sub + '</small>' + changes + '</div>'
      + '<span class="a">' + action + '</span></div>');
  });
  if (act.next) {
    out.push('<div class="act-more"><button type="button" class="btn" data-actmore' + (act.busy ? ' disabled' : '') + '>'
      + (act.busy ? 'Reading…' : 'Earlier changes') + '</button></div>');
  }
  return out.join('');
}
var ACT_AREAS = [['sleeves', 'Sleeves'], ['products', 'Products'], ['fees', 'Fee card'],
                 ['overlays', 'Overlay rules'], ['funding', 'Funding split'], ['availability', 'Sleeves offered'],
                 ['access', 'Custom workflows for PWAs'], ['minimums', 'Private markets minimums'],
                 ['restrictions', 'Investment restrictions'], ['types', 'Implementation types'],
                 ['classOrder', 'Asset class order'], ['fxHedging', 'FX hedging'], ['exportLock', 'Locking of exports']];
var ACT_AREA_WORDS = { products: 'Products', fees: 'Fee card', overlays: 'Overlay rules', funding: 'Funding split',
                       availability: 'Sleeves offered', access: 'Custom workflows for PWAs',
                       minimums: 'Private markets minimums', restrictions: 'Investment restrictions',
                       types: 'Implementation types', classOrder: 'Asset class order', fxHedging: 'FX hedging',
                       exportLock: 'Locking of exports' };
function actOtherHtml(e) {
  var label = ACTION_LABELS[e.action] || e.action;
  var who = e.actor === 'seed' || e.actor === 'system' ? '' : e.actor;
  var sub = [ACT_AREA_WORDS[e.area] || e.area];
  /* a sleeve disabled or enabled again (D169): where it is, not a version */
  if (e.area === 'availability') sub = [e.category, e.variant].concat(e.label ? ['edition ' + e.label] : []);
  if (e.area === 'products' && e.batch) sub.push(e.batch + ' product' + (e.batch === 1 ? '' : 's'));
  else if (e.revision) sub.push((e.area === 'products' || e.area === 'fees' ? 'version ' : 'r') + e.revision);
  var all = e.changes || [], lines = all.slice(0, 8);
  var changes = lines.length ? '<ul class="rev-changes act-changes">' + lines.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('')
    + (all.length > 8 ? '<li class="mut">and ' + (all.length - 8) + ' more</li>' : '') + '</ul>' : '';
  var held = e.batch && e.products && e.products.length
    ? '<ul class="rev-changes act-changes act-batch">' + e.products.map(function (p) {
        return '<li>' + esc(p.name) + (p.changes && p.changes.length ? ': ' + esc(p.changes.join('; ')) : '') + '</li>';
      }).join('') + (e.batch > e.products.length ? '<li class="mut">and ' + (e.batch - e.products.length) + ' more</li>' : '') + '</ul>'
    : '';
  var note = e.note ? '<p class="act-note">“' + esc(e.note) + '”</p>' : '';
  var button;
  if (e.area === 'products') {
    button = e.productId
      ? '<button type="button" class="btn act-btn" data-actopen="products" data-actid="' + esc(e.productId) + '">Open the product</button>'
      : '<button type="button" class="btn act-btn" data-actopen="products">Open the catalogue</button>';
  } else if (e.area === 'fees') {
    button = '<button type="button" class="btn act-btn" data-actopen="fees">Open Fees</button>';
  } else if (e.area === 'overlays') {
    button = '<button type="button" class="btn act-btn" data-actopen="overlays">Open Overlay Funding</button>';
  } else if (e.area === 'access') {
    button = '<button type="button" class="btn act-btn" data-actopen="sleeves">Open Models</button>';
  } else if (e.area === 'types') {
    button = '<button type="button" class="btn act-btn" data-actopen="types">Open Implementation Types</button>';
  } else if (e.area === 'fxHedging') {
    button = '<button type="button" class="btn act-btn" data-actopen="fxHedging">Open FX Hedging</button>';
  } else if (e.area === 'classOrder') {
    button = '<button type="button" class="btn act-btn" data-actopen="classOrder">Open Asset Class Order</button>';
  } else if (e.area === 'minimums') {
    /* the private markets minimums (D200) */
    button = '<button type="button" class="btn act-btn" data-actopen="minimums">Open Private Market Minimums</button>';
  } else if (e.area === 'restrictions' || e.area === 'mandateCodes') {
    /* the investment restrictions (D203) and the mandate codes (D205) */
    button = '<button type="button" class="btn act-btn" data-actopen="accountOpening">Open Account Opening</button>';
  } else if (e.area === 'benchmarks') {
    /* the MAP benchmarks (D211), under Account Opening */
    button = '<button type="button" class="btn act-btn" data-actopen="mapBenchmarks">Open MAP Benchmarks</button>';
  } else if (e.area === 'availability') {
    button = e.live && sleeveById(e.sleeveId)
      ? '<button type="button" class="btn act-btn" data-actsleeve="' + e.sleeveId + '">Open sleeve</button>' : '';
  } else {
    button = '<button type="button" class="btn act-btn" data-actopen="funding">Open Uncalled Capital</button>';
  }
  return '<div class="act-ev' + (e.current ? ' now' : '') + ' act-' + esc(e.area) + '">'
    + '<span class="t">' + esc((e.at || '').slice(11, 16)) + '</span>'
    + '<div class="w"><p><b>' + esc(e.name) + '</b> <span class="act-badge ' + esc(e.action) + '">' + esc(label) + '</span>'
    + (who ? ' <span class="mut">by ' + esc(who) + '</span>' : '') + '</p>'
    + '<small>' + esc(sub.join(' · ')) + '</small>' + changes + held + note + '</div>'
    + '<span class="a">' + button + '</span></div>';
}
function actOpen(area, id) {
  if (area === 'mapBenchmarks') { ao.view = 'benchmarks'; if (repo.view === 'accountOpening') { render(); if (!pbm.loaded) loadBenchmarks(); } }
  if (area === 'products') {
    var entry = id ? prdEntry(id) : null;
    switchView('catalogue');
    if (repo.view !== 'catalogue') return;
    cat.filters = {}; cat.where = {}; cat.query = ''; cat.compare = false;
    if (entry) { cat.withdrawn = !!entry.withdrawn; forgetJoins(); cat.detail = id; cat.cursor = id; }
    render(); return;
  }
  switchView(area === 'fees' ? 'fees' : area === 'overlays' ? 'overlays' : area === 'sleeves' ? 'sleeves'
             : area === 'types' ? 'types' : area === 'classOrder' ? 'classOrder' : area === 'fxHedging' ? 'fxHedging'
             : area === 'minimums' ? 'minimums' : area === 'accountOpening' || area === 'mapBenchmarks' ? 'accountOpening'
             : 'uncalled');
}
function longDate(iso) {
  if (!iso) return '';
  var d = new Date(iso); if (isNaN(d)) return iso.slice(0, 10);
  var today = new Date(); today.setHours(0, 0, 0, 0);
  var that = new Date(d); that.setHours(0, 0, 0, 0);
  var diff = Math.round((today - that) / 86400000);
  var label = d.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  if (diff === 0) return 'Today · ' + label;
  if (diff === 1) return 'Yesterday · ' + label;
  return label;
}
function activityViewHtml() {
  return actToolbarHtml() + '<div class="act-b" id="actBody">' + actFeedHtml() + '</div>';
}
function actFooterHtml() {
  var shown = act.entries.length;
  return '<div class="repo-f act-f">'
    + '<span class="repo-src">' + (act.loaded
        ? (shown === act.total ? shown : shown + ' of ' + act.total) + ' change' + (act.total === 1 ? '' : 's')
          + (act.earliest ? ' · on record since ' + esc(shortDate(act.earliest)) : '')
        : 'Reading the record…') + '</span>'
    + '<span class="spacer"></span>'
    + (act.seed ? '<span class="repo-src act-seed" role="status">Seed files written: ' + esc(seedFilesSummary(act.seed)) + '</span>' : '')
    + (repo.error ? '<span class="md-err" role="alert">' + esc(repo.error) + '</span>' : '')
    + '</div>';
}

/* ---- rendering: the proposal register (D69) -----------------------------
   Every delivered proposal, newest first, as a table the admin can filter
   and search; one open below it with its two pictures - the allocation as
   proposed, and the same allocation with its sleeves opened into products -
   and the delivered workbook one click away. The one thing the register
   computes rather than stores is the drift badge on a sleeve: the revision
   the proposal pinned, against where the library is now. */
function regParams(before) {
  var q = new URLSearchParams();
  if (reg.exportedBy) q.set('exportedBy', reg.exportedBy);
  if (reg.primaryPwa) q.set('primaryPwa', reg.primaryPwa);
  if (reg.currency) q.set('currency', reg.currency);
  if (reg.variant) q.set('variant', reg.variant);
  if (reg.query.trim()) q.set('q', reg.query.trim());
  if (reg.range !== 'all') {
    var days = parseInt(reg.range, 10) || 90;
    q.set('since', new Date(Date.now() - days * 86400000).toISOString().slice(0, 10));
  }
  if (reg.view === 'moved') q.set('moved', '1');
  if (reg.view === 'noAccount') q.set('noAccount', '1');
  if (reg.view === 'custom') q.set('custom', '1');
  if (reg.view === 'portfolios') q.set('portfolios', '1');
  q.set('limit', '60');
  if (before) q.set('before', before);
  return q.toString();
}
async function loadRegister(reset) {
  if (reg.busy) return;
  reg.busy = true; reg.error = null;
  if (reset) { reg.entries = []; reg.next = null; }
  render();
  try {
    var r = await api('GET', '/scenario/repository/proposals?' + regParams(reset ? null : reg.next));
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not read the register (' + r.status + ')'));
    reg.entries = reset ? r.body.entries : reg.entries.concat(r.body.entries);
    reg.next = r.body.next; reg.total = r.body.total; reg.facets = r.body.facets;
    reg.summary = r.body.summary || null;
    reg.loaded = true;
    loadRegisterViews();
    if (reset) loadAwaiting();
  } catch (err) { reg.error = err.message; }
  reg.busy = false; render();
}
/* The custom portfolios waiting for an admin's approval (D171): each opens
   its scenario, where the approval is given or the portfolio sent back. */
async function loadAwaiting() {
  try {
    var r = await api('GET', '/scenario/repository/custom-portfolios/awaiting');
    if (r && r.ok) { reg.awaiting = r.body.awaiting || []; reg.awaitingUser = r.body.user; render(); }
  } catch (err) { /* the list simply does not show */ }
}
function regAwaitingHtml() {
  var list = reg.awaiting || [];
  if (!list.length) return '';
  return '<div class="reg-await" role="region" aria-label="Custom portfolios awaiting approval">'
    + '<p class="reg-await-h"><b>Custom portfolios awaiting approval</b> \u00b7 ' + list.length
    + ' \u00b7 an admin who did not build or submit one approves it or sends it back from its scenario</p>'
    + list.map(function (a) {
        var mine = a.builtBy === reg.awaitingUser || a.submittedBy === reg.awaitingUser;
        return '<div class="reg-await-row"><span><b>' + esc(a.primaryPwa || a.scenarioId) + '</b> \u00b7 '
          + esc(App.riskLabel ? App.riskLabel(a.profile) : a.profile) + ' risk profile \u00b7 ' + a.products + ' products \u00b7 '
          + money(a.mandateSize) + '<small>Built by ' + esc(a.builtBy) + ' \u00b7 submitted by ' + esc(a.submittedBy)
          + ' ' + esc(shortDate(a.at)) + ' ' + esc((a.at || '').slice(11, 16))
          + (a.note ? ' \u00b7 \u201c' + esc(a.note) + '\u201d' : '') + (mine ? ' \u00b7 yours, so another admin approves it' : '') + '</small></span>'
          + '<a class="btn" href="?scenario=' + encodeURIComponent(a.scenarioId) + '" target="_blank" rel="noopener">Open the scenario</a></div>';
      }).join('') + '</div>';
}
/* The view counts are over the whole register, so they do not move with the
   filters and are read once per session rather than once per page. */
async function loadRegisterViews() {
  if (reg.views || reg.viewsBusy) return;
  reg.viewsBusy = true;
  try {
    var r = await api('GET', '/scenario/repository/proposals/views');
    if (r && r.ok) { reg.views = r.body.views; render(); }
  } catch (err) { /* the chips simply go countless */ }
  reg.viewsBusy = false;
}

async function loadProposal(proposalId) {
  reg.recordBusy = true; render();
  try {
    var r = await api('GET', '/scenario/repository/proposals/' + encodeURIComponent(proposalId));
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not read the proposal (' + r.status + ')'));
    reg.record = r.body.proposal;
  } catch (err) { reg.error = err.message; reg.record = null; }
  reg.recordBusy = false; render();
}
function regRefresh() {
  if (regTimer) clearTimeout(regTimer);
  regTimer = setTimeout(function () { regTimer = null; loadRegister(true); }, 220);
}
function regSelect(attr, label, values, chosen) {
  return '<label class="arc-sel' + (chosen ? ' on' : '') + '"><span>' + esc(label) + '</span>'
    + '<select data-' + attr + '>' + values.map(function (v) {
        return '<option value="' + esc(v[0]) + '"' + (v[0] === chosen ? ' selected' : '') + '>' + esc(v[1]) + '</option>';
      }).join('') + '</select></label>';
}
function regFacetOptions(facet, chosen, any) {
  var counts = (reg.facets && reg.facets[facet]) || {};
  var out = [['', any]].concat(Object.keys(counts).map(function (k) { return [k, k + ' (' + counts[k] + ')']; }));
  if (chosen && !counts[chosen]) out.push([chosen, chosen + ' (0)']);
  return out;
}
function regFiltersInForce() {
  return !!(reg.query.trim() || reg.exportedBy || reg.primaryPwa || reg.currency || reg.variant || reg.range !== '90d');
}
/* A figure in dollars, whatever the proposal's base currency: the mandate,
   the top account size and every minimum are entered in dollars (D183), so
   a GBP proposal's $200.0m is $200.0m. */
function money(n) {
  if (typeof n !== 'number') return '\u2014';
  /* There was nothing above m, so a 5e14 mandate - a real row - printed as
     $500000000.0m, wider than its column and read as nothing at all (D116). */
  if (n >= 1e12) return '$' + (Math.round(n / 1e11) / 10).toFixed(1) + 'tn';
  if (n >= 1e9) return '$' + (Math.round(n / 1e8) / 10).toFixed(1) + 'bn';
  if (n >= 1e6) return '$' + (Math.round(n / 1e5) / 10).toFixed(1) + 'm';
  if (n >= 1e3) return '$' + Math.round(n / 1e3) + 'k';
  return '$' + Math.round(n);
}
function regViewsHtml() {
  var counts = reg.views || {};
  return '<div class="reg-views" role="tablist" aria-label="Saved views">'
    + REG_VIEWS.map(function (v) {
        var on = reg.view === v[0];
        var n = counts[v[0]];
        return '<button type="button" role="tab" class="reg-view' + (on ? ' on' : '') + '"'
          + ' data-regview="' + v[0] + '" aria-selected="' + on + '">' + esc(v[1])
          + (typeof n === 'number' ? '<b>' + n + '</b>' : '') + '</button>';
      }).join('')
    + '</div>';
}

/* What the rows in force come to (D116). The register could answer a question
   about a row and none about a set; this is the set. Mandates are in dollars
   whatever the currency, so they make one total (D183). */
function regSummaryHtml() {
  var sm = reg.summary;
  if (!sm || !reg.loaded) return '';
  var span = sm.earliest
    ? shortDate(sm.earliest) + (sm.latest && sm.latest.slice(0, 10) !== sm.earliest.slice(0, 10)
        ? ' \u2013 ' + shortDate(sm.latest) : '')
    : '\u2014';
  var cells = [
    ['Proposals', String(sm.proposals)],
    ['Mandate', sm.proposals ? money(sm.mandate) : '\u2014'],
    [sm.pwas === 1 ? 'PWA' : 'PWAs', String(sm.pwas)],
    ['Span', span]
  ];
  return '<dl class="reg-stat">' + cells.map(function (c) {
    return '<div><dt>' + esc(c[0]) + '</dt><dd>' + esc(c[1]) + '</dd></div>';
  }).join('') + '</dl>';
}

function regToolbarHtml() {
  var filtered = !!(reg.exportedBy || reg.primaryPwa || reg.currency || reg.variant);
  return regViewsHtml()
    + '<div class="cat-tools reg-tools">'
    + '<label class="cat-search"><span aria-hidden="true">\u2315</span>'
    + '<input type="search" id="regSearch" placeholder="Search UID, PWA, person, sleeve\u2026" value="' + esc(reg.query) + '"'
    + ' aria-label="Search the register"><kbd aria-hidden="true">/</kbd></label>'
    /* the five selects are the long tail of asking, so they fold away behind
       one control and the saved views take the front (D116) */
    + '<button type="button" class="cat-chip' + (filtered || reg.openFilters ? ' on' : '') + '" data-regfilters'
    + ' aria-expanded="' + reg.openFilters + '">Filter'
    + (filtered ? ' <b>' + [reg.exportedBy, reg.primaryPwa, reg.currency, reg.variant].filter(Boolean).length + '</b>' : '')
    + ' <span class="car">\u25be</span></button>'
    + (regFiltersInForce() ? '<button type="button" class="cat-clear" data-regclear>Clear</button>' : '')
    + '<span class="spacer"></span>'
    + '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/proposals.csv?' + regParams(null).replace(/&?limit=\d+/, '')) + '" download>Export CSV</a>'
    + '</div>'
    + (reg.openFilters
        ? '<div class="cat-tools reg-filters" id="regFilters">'
          + regSelect('regwho', 'By', regFacetOptions('exportedBy', reg.exportedBy, 'Anyone'), reg.exportedBy)
          + regSelect('regpwa', 'PWA', regFacetOptions('primaryPwa', reg.primaryPwa, 'Any PWA'), reg.primaryPwa)
          + regSelect('regccy', 'Currency', regFacetOptions('currency', reg.currency, 'Any'), reg.currency)
          + regSelect('regbook', 'Implementation type', regFacetOptions('variant', reg.variant, 'All implementation types'), reg.variant)
          + regSelect('regrange', 'When', REG_RANGES, reg.range)
          + '</div>'
        : '')
    + regSummaryHtml();
}

/* Exported and By are one cell (D3): on a real register both repeat - one
   desk, a handful of PWAs - and giving two identity columns the same weight
   as the portfolio and the price spent the width on what varies least. */
function regHeadHtml() {
  return '<tr><th>Exported</th><th>Primary PWA</th><th class="num">Mandate</th>'
    + '<th>Proposal UID</th><th>Since</th></tr>';
}
function regBodyHtml() {
  if (!reg.loaded && reg.busy) return '<tr><td colspan="5" class="cat-empty">Reading the register\u2026</td></tr>';
  if (reg.error && !reg.entries.length) return '<tr><td colspan="5" class="cat-empty md-err">' + esc(reg.error) + '</td></tr>';
  if (!reg.entries.length) {
    var view = REG_VIEWS.filter(function (v) { return v[0] === reg.view; })[0];
    return '<tr><td colspan="5" class="cat-empty">No proposal on record'
      + (view ? ' under \u201c' + esc(view[1]) + '\u201d' : '')
      + (regFiltersInForce() ? ' with the filters in force.' : '.')
      + (regFiltersInForce() ? ' <button type="button" class="cat-clear" data-regclear>Clear the filters</button>' : '')
      + '</td></tr>';
  }
  return reg.entries.map(function (e) {
    var when = e.exportedAt ? shortDate(e.exportedAt) + ' ' + e.exportedAt.slice(11, 16) : '';
    /* what has happened to this proposal since it was delivered - the two
       things that were readable only inside the record (D116) */
    var since = [];
    if (e.moved) {
      since.push('<span class="arc-badge warn" title="The library has moved on since this proposal">'
        + e.moved + ' moved</span>');
    }
    if (e.accountRequested) since.push('<span class="arc-badge ok" title="An account opening request exists">account</span>');
    /* built with a custom sleeve, and whether that moved the weights (D170) */
    if ((e.sleeves || []).some(function (p) { return p.custom; })) {
      since.push('<span class="arc-badge cus" title="Delivered with a custom sleeve">custom</span>');
    }
    /* built product by product, and approved outside its usual range (D171) */
    if (e.customPortfolio) {
      since.push('<span class="arc-badge cus" title="Built product by product, '
        + esc(e.customPortfolio.profileLabel || e.customPortfolio.profile) + ' risk profile">custom portfolio</span>');
      if (e.customPortfolio.approvedBy) {
        since.push('<span class="arc-badge acc" title="Approved by ' + esc(e.customPortfolio.approvedBy) + '">approved</span>');
      }
    }
    if (e.departs) {
      since.push('<span class="arc-badge warn" title="Its custom sleeves moved the weights, so its files leave the strategic allocation out">off strategic</span>');
    }
    if (e.sequence > 1) since.push('<span class="arc-badge acc" title="The ' + e.sequence + 'th proposal of its scenario">#' + e.sequence + '</span>');
    if (e.tacticalTilt) since.push('<span class="arc-badge mute">tilt</span>');
    var name = String(e.primaryPwa || '');
    var dash = name.indexOf('\u2014');
    return '<tr data-regrow="' + esc(e.proposalId) + '" class="' + (reg.detail === e.proposalId ? 'on' : '') + '" aria-selected="' + (reg.detail === e.proposalId) + '">'
      + '<td class="reg-when">' + esc(when) + '<small>' + esc(e.exportedBy) + '</small></td>'
      + '<td class="reg-pwa"><b>' + esc(dash === -1 ? name : name.slice(0, dash).trim()) + '</b>'
      + (dash === -1 ? '' : '<small>' + esc(name.slice(dash + 1).trim()) + '</small>') + '</td>'
      + '<td class="num reg-size">' + money(e.mandateSize)
      + '<small>' + esc(e.currency + ' \u00b7 ' + e.hedging) + '</small></td>'
      /* the id everything else quotes, and one click to have it (D116) */
      + '<td><button type="button" class="reg-uid" data-reguid="' + esc(e.proposalId) + '"'
      + ' title="Copy the Proposal UID">' + esc(e.proposalId) + '</button></td>'
      + '<td class="arc-status">' + since.join(' ') + '</td>'
      + '</tr>';
  }).join('');
}
/* The UID is what the workbook's name, cell B1 and every account opening
   request quote, so the register hands it over rather than making it text to
   select by hand (D116). */
function copyProposalUid(button, uid) {
  function done() {
    button.classList.add('copied');
    App.announce('polite', 'Proposal UID ' + uid + ' copied.');
    window.setTimeout(function () {
      if (button.isConnected) button.classList.remove('copied');
    }, 1400);
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(uid).then(done, function () { /* nothing to do */ });
    return;
  }
  var area = document.createElement('textarea');
  area.value = uid; area.setAttribute('readonly', '');
  area.style.position = 'fixed'; area.style.opacity = '0';
  document.body.appendChild(area); area.select();
  try { document.execCommand('copy'); } catch (err) { /* nothing to do */ }
  area.remove();
  done();
}

function regPinBadge(pin) {
  if (pin.custom) return ' <span class="arc-badge cus" title="Built for this proposal">custom</span>';
  if (pin.sleeveId == null || pin.revision == null) return '';
  if (pin.archived) return ' <span class="arc-badge gone" title="This sleeve has since been archived">r' + pin.revision + ' · archived</span>';
  if (pin.moved) return ' <span class="arc-badge warn" title="The library has moved on since this proposal">r' + pin.revision + ' · r' + pin.nowRevision + ' now</span>';
  return ' <span class="arc-badge mute">r' + pin.revision + '</span>';
}
function regAllocationHtml(record) {
  /* the proposal portfolio alone - the base column, the one the implemented
     model is built on. The comparisons were analysis, and are not kept. */
  var a = record.allocation || {};
  if (!a.categories || !a.categories.length) return '<p class="repo-none">No allocation recorded.</p>';
  var rows = '';
  a.categories.forEach(function (cat) {
    rows += '<tr class="grp"><td>' + esc(cat.name) + '</td><td class="num">' + money2(cat.weightPct) + '%</td></tr>';
    (cat.assets || []).forEach(function (asset) {
      rows += '<tr><td class="sub">' + esc(asset.reportingName) + '</td><td class="num">' + money2(asset.weightPct) + '%</td></tr>';
    });
  });
  return '<table class="cat-tbl dense reg-pic reg-pic-one"><thead><tr><th>Category / asset</th>'
    + '<th class="num">' + esc(a.name || a.keyStr || 'Proposal portfolio') + '</th></tr></thead>'
    + '<tbody>' + rows + '</tbody></table>';
}
function regImplementedHtml(record) {
  var groups = record.implemented || [];
  if (!groups.length) return '<p class="repo-none">No implemented model recorded.</p>';
  var pins = {};
  (record.sleeves || []).forEach(function (p) { pins[p.category] = p; });
  var rows = '';
  groups.forEach(function (g) {
    var pin = pins[g.category] || {sleeveId: g.sleeveId, revision: g.revision, custom: g.custom};
    var strategic = g.strategicWeightPct;
    var moved = strategic != null && Math.abs(strategic - g.weightPct) >= 0.005;
    rows += '<tr class="grp"><td>' + esc(g.category) + '</td>'
      + '<td>' + (g.sleeve ? esc(g.sleeve) + regPinBadge(pin) : '<span class="mut">no sleeve</span>') + '</td>'
      + '<td></td><td class="num">' + money2(g.weightPct) + '%'
      + (moved ? '<small class="reg-was" title="The strategic weight">' + money2(strategic) + '%</small>' : '')
      + '</td><td class="num"></td></tr>';
    /* a custom sleeve: what it held as built, who built it, and the way to
       make it a library sleeve (D170) */
    if (g.custom) {
      var c = g.custom;
      rows += '<tr class="reg-custom"><td colspan="5">'
        + '<span>' + (c.mode === 'portfolio' ? 'Weighted as % of the portfolio' : 'Weighted as % of the sleeve')
        + (c.builtBy ? ' \u00b7 built by ' + esc(c.builtBy) : '') + (c.note ? ' \u00b7 \u201c' + esc(c.note) + '\u201d' : '') + '</span>'
        + '<button type="button" class="btn btn-ghost" data-regtolib="' + esc(g.category) + '">Make it a library sleeve\u2026</button>'
        + '</td></tr>';
    }
    g.items.forEach(function (it) {
      rows += '<tr><td class="sub">' + esc(it.name || it.productId) + '</td><td></td>'
        + '<td class="mut">' + esc(regHeldText(it) || '—') + '</td>'
        + '<td class="num">' + money2(it.printedPct) + '%</td>'
        + '<td class="num">' + money(it.notional) + '</td></tr>';
    });
  });
  return '<table class="cat-tbl dense reg-pic"><thead><tr><th>Category / product</th><th>Sleeve</th>'
    + '<th>Held · vehicle</th><th class="num">Weight</th><th class="num">Notional</th></tr></thead>'
    + '<tbody>' + rows + '</tbody></table>';
}
/* what a recorded line held (D218): its ISIN, else its SEDOL or CUSIP, the
   SEDOL beside an ISIN, its income and class, its vehicle - "IE00B4L5Y983 ·
   B0YBKJ7 · Acc · ETF". A line recorded before (D220) shows the ticker it
   kept. A mandate code is the account opening's, never shown here. */
function regHeldText(it) {
  var ticker = it.ticker && it.ticker !== '\u2014' ? it.ticker : '';
  var place = it.sedol || it.cusip || ticker;
  return [it.isin || place, it.isin ? place : '', PRD_INCOME_SHORT[it.income] || it.income || '',
          it.shareClass ? 'class ' + it.shareClass : '', it.vehicle].filter(Boolean).join(' \u00b7 ');
}
/* A custom sleeve, from the register, into the New sleeve form: its products,
   weighted as a share of the sleeve, its name and note. The admin chooses
   its types and creates it through the normal route, so it meets every
   library rule (D170). */
function regToLibrary(category) {
  var r = reg.record; if (!r) return;
  var g = (r.implemented || []).filter(function (x) { return x.category === category; })[0];
  if (!g || !g.custom) return;
  var c = g.custom, rows = c.products || [];
  var total = rows.reduce(function (t, p) { return t + (Number(p.weightPct) || 0); }, 0);
  if (!(total > 0)) return;
  var cents = rows.map(function (p) { return Math.floor(p.weightPct / total * 10000 + 1e-9); });
  var short = 10000 - cents.reduce(function (a, b) { return a + b; }, 0);
  rows.map(function (p, i) { return { i: i, rem: p.weightPct / total * 10000 - cents[i] }; })
    .sort(function (a, b) { return (b.rem - a.rem) || (a.i - b.i); })
    .slice(0, short).forEach(function (o) { cents[o.i] += 1; });
  var products = rows.map(function (p, i) { return { productId: p.productId, weightPct: cents[i] / 100 }; });
  sv.focus = '#repoName';
  goTo({ fresh: true, create: true, variant: r.variant, category: category,
         sv: sv.mode === 'table' ? { drawer: true, compare: false } : { level: 2 },
         then: function () {
           if (!repo.draft || !repo.draft.create) return;
           repo.draft.startFrom = 'blank';
           repo.draft.name = c.name || '';
           repo.draft.note = c.note || '';
           repo.draft.products = products;
           markDirty(); render();
           App.announce('polite', 'The New sleeve form holds the custom sleeve\u2019s ' + products.length
             + ' products. Name it, choose its types and create it.');
         } });
}

function regDetailHtml() {
  if (!reg.detail) return '';
  var r = reg.record;
  if (reg.recordBusy || !r || r.proposalId !== reg.detail) {
    return '<div class="arc-detail reg-detail"><p class="repo-none">Reading the proposal…</p></div>';
  }
  var pins = r.sleeves || [];
  var moved = pins.filter(function (p) { return p.moved || p.archived; }).length;
  return '<div class="arc-detail reg-detail" id="regDetail">'
    + '<div class="arc-dh"><div>'
    + '<h3>' + esc(r.primaryPwa) + '</h3>'
    + '<p><b>' + money(r.mandateSize) + '</b> · ' + esc(r.currency) + ' · ' + esc(r.hedging)
    + ' · ' + (r.customPortfolio
        ? 'Custom, ' + esc(r.customPortfolio.profileLabel || r.customPortfolio.profile) + ' risk profile'
        : esc((r.baseKey || '').split('|').slice(1, 3).join(' ')))
    + (r.tacticalTilt ? ' · tactical tilt' : '') + (r.volPremium ? ' · vol premium' : '') + '</p>'
    + '<p>' + esc(r.variant)
    + (r.includeFees ? ' · ' + esc((r.feeSchedule || '') + ' ' + (r.feeLevel || '')) : ' · no fees')
    /* the custodian / entity the account is held at (D193) */
    + (r.entityName ? ' · held at ' + esc(r.entityName) : '') + '</p>'
    /* the portfolio's benchmark the files named (D211) */
    + (r.benchmark ? '<p>Benchmark ' + esc(r.benchmark) + '</p>' : '')
    /* the marketing warnings its allocation raised, and who acknowledged each (D196) */
    + (r.marketing || []).map(function (w) {
        return '<p class="repo-prov reg-mkt"><b class="warn">Marketing restriction</b> '
          + esc((w.matched || []).map(function (m) { return m.name; }).join(', '))
          + ' · not by ' + esc((w.bannedNames || w.banned || []).join(', '))
          + ' · ' + (w.acknowledgedAt ? 'acknowledged by ' + esc(w.acknowledgedBy || 'someone') + ' '
              + esc(shortDate(w.acknowledgedAt)) + ' ' + esc((w.acknowledgedAt || '').slice(11, 16))
              : '<b class="warn">not acknowledged</b>') + '</p>';
      }).join('')
    /* the notices it raised, and who confirmed each (D199) */
    + (r.notices || []).map(function (n) {
        var c = n.confirmed || {};
        return '<p class="repo-prov reg-mkt"><b class="warn">Notice</b> ' + esc(n.name)
          + ((n.holds || []).length ? ' · raised by ' + esc(n.holds.join(', ')) : '') + ' · '
          + (c.at ? 'confirmed by ' + esc(c.by || 'someone') + ' ' + esc(shortDate(c.at)) + ' ' + esc((c.at || '').slice(11, 16))
              + (c.ticked ? ' · box ticked' : '') + ' · revision ' + esc(String(c.revision || 0))
              : '<b class="warn">not confirmed</b>') + '</p>';
      }).join('')
    /* the conditions its products came under, and the answers given (D264) */
    + (r.constructionConditions || []).map(function (q) {
        return '<p class="repo-prov reg-mkt"><b>Condition</b> ' + esc(q.name) + ' · ' + esc(q.words) + ' <b>' + esc(q.label || 'not answered') + '</b>'
          + (q.at ? ' · answered by ' + esc(q.by || 'someone') + ' ' + esc(shortDate(q.at)) + ' ' + esc((q.at || '').slice(11, 16)) : '') + '</p>';
      }).join('')
    /* the hedge fund notice, for a proposal delivered before the notices (D198) */
    + (r.hedgeFundNotice
        ? '<p class="repo-prov reg-mkt"><b class="warn">Hedge fund notice</b> '
          + esc((r.hedgeFundNotice.holds || []).join(', ')) + ' · '
          + (r.hedgeFundNotice.at ? 'confirmed by ' + esc(r.hedgeFundNotice.by || 'someone') + ' '
              + esc(shortDate(r.hedgeFundNotice.at)) + ' ' + esc((r.hedgeFundNotice.at || '').slice(11, 16))
              + ' · wording revision ' + esc(String(r.hedgeFundNotice.revision || 0))
              : '<b class="warn">not confirmed</b>') + '</p>'
        : '')
    + '<p class="repo-prov"><button type="button" class="reg-uid" data-reguid="' + esc(r.proposalId)
    + '" title="Copy the Proposal UID">' + esc(r.proposalId) + '</button>'
    + ' · exported ' + esc(shortDate(r.exportedAt)) + ' ' + esc((r.exportedAt || '').slice(11, 16))
    + ' by ' + esc(r.exportedBy) + (r.createdBy && r.createdBy !== r.exportedBy ? ' · started by ' + esc(r.createdBy) : '')
    + ' · workbook ' + Math.round(r.workbookBytes / 1024) + ' KB · sha ' + esc((r.workbookSha || '').slice(0, 8)) + '…'
    + (moved ? ' · <b class="warn">' + moved + ' sleeve' + (moved === 1 ? '' : 's') + ' moved since</b>' : '') + '</p>'
    /* built product by product: who built it and who approved it (D171) */
    + (r.customPortfolio ? '<p class="repo-prov">Built product by product'
        + (r.customPortfolio.builtBy ? ' by ' + esc(r.customPortfolio.builtBy) : '')
        + (r.customPortfolio.approvedBy ? ' · approved by ' + esc(r.customPortfolio.approvedBy) + ' '
            + esc(shortDate(r.customPortfolio.approvedAt || '')) + (r.customPortfolio.approvalNote
              ? ' · \u201c' + esc(r.customPortfolio.approvalNote) + '\u201d' : '') : '')
        + ' · compared with ' + ((r.customPortfolio.comparisons || []).length
            ? esc(r.customPortfolio.comparisons.map(function (k) { return k.split('|').slice(1, 3).join(' '); }).join(', ')) : 'nothing')
        + '</p>' : '')
    /* its custom sleeves moved the weights, so its files leave the strategic allocation out (D170) */
    + (r.departs ? '<p class="repo-prov"><b class="warn">Its custom sleeves changed the category weights, so its '
        + 'workbook and deck leave the strategic allocation out.</b></p>' : '')
    /* the catalogue and the fee card it was priced with (D165, D166) */
    + (r.catalogueRevision ? '<p class="repo-prov">Priced with catalogue version ' + r.catalogueRevision
        + (r.feeCardRevision ? ' · fee card version ' + r.feeCardRevision : ' · no fees') + '</p>' : '')
    /* what has changed since that bears on trading it (D317) */
    + App.changedSince(r.changedSince)
    + '</div><div class="arc-dact">'
    + '<a class="btn btn-primary" href="' + esc(window.API_BASE + '/scenario/repository/proposals/' + encodeURIComponent(r.proposalId) + '/workbook') + '" download>Download the workbook</a>'
    /* the deck delivered with it (D123); a proposal from before decks has none */
    + (r.deckBytes
        ? '<a class="btn" href="' + esc(window.API_BASE + '/scenario/repository/proposals/' + encodeURIComponent(r.proposalId) + '/deck') + '" download>Download the deck</a>'
        : '')
    + '<div class="repo-seg" role="tablist" aria-label="Picture">'
    + '<button type="button" role="tab" data-regpic="allocation" aria-selected="' + (reg.picture === 'allocation') + '">Allocation</button>'
    + '<button type="button" role="tab" data-regpic="implemented" aria-selected="' + (reg.picture === 'implemented') + '">Implemented</button>'
    + '</div>'
    + '<button type="button" class="dlg-close arc-dclose" data-regdetailclose aria-label="Close">×</button>'
    + '</div></div>'
    + '<div class="reg-pic-wrap">' + (reg.picture === 'allocation' ? regAllocationHtml(r) : regImplementedHtml(r)) + '</div>'
    + '</div>';
}
/* The record moved out of a drawer along the foot and into a pane beside the
   list (D116). The drawer took up to 52% of the card's height, so reading one
   proposal halved the list you were reading it from; the pane costs no rows,
   and arrowing down the list with it open turns the register into something
   that can be read through. Below 1100px the CSS drops it back under the
   table, where it is the only thing that fits. */
function registerViewHtml() {
  return regAwaitingHtml() + regToolbarHtml()
    + '<div class="arc-b reg-b' + (reg.detail ? ' open' : '') + '">'
    + '<div class="cat-tblwrap arc-tblwrap reg-list" tabindex="0" aria-label="Proposal register, scrolls">'
    + '<table class="cat-tbl dense arc-tbl reg-tbl"><thead>' + regHeadHtml() + '</thead>'
    + '<tbody id="regBody">' + regBodyHtml()
    + (reg.next ? '<tr><td colspan="5" class="act-more"><button type="button" class="btn" data-regmore' + (reg.busy ? ' disabled' : '') + '>' + (reg.busy ? 'Reading…' : 'Earlier proposals') + '</button></td></tr>' : '')
    + '</tbody></table></div>'
    + (reg.detail ? '<div class="reg-pane">' + regDetailHtml() + '</div>' : '')
    + '</div>';
}
function regFooterHtml() {
  var d = repo.data;
  var shown = reg.entries.length;
  var total = (d && d.register && d.register.proposals) || 0;
  var bytes = (d && d.register && d.register.workbookBytes) || 0;
  var size = bytes >= 1048576 ? (bytes / 1048576).toFixed(1) + ' MB' : Math.round(bytes / 1024) + ' KB';
  return '<div class="repo-f reg-f">'
    + '<span class="repo-src">Register · ' + total + ' proposal' + (total === 1 ? '' : 's') + ' · ' + size + ' of workbooks'
    + (d && d.register && d.register.earliest ? ' · since ' + esc(shortDate(d.register.earliest)) : '') + '</span>'
    + '<span class="spacer"></span>'
    + (repo.error ? '<span class="md-err" role="alert">' + esc(repo.error) + '</span>' : '')
    + '<span class="repo-src">' + (reg.loaded ? (shown === reg.total ? shown : shown + ' of ' + reg.total) + ' shown' : '') + ' · append-only</span>'
    + '</div>';
}

/* ---- rendering: the catalogue view (D58; laid out as the terminal, D63) ----
   A facet rail of every constraint with counts, a dense table of every field
   with the four figures on the right, a tray of pinned products that opens
   into a comparison, and a side panel for one product on demand. Built for
   someone who knows the products and is narrowing to a shortlist in a hurry:
   nothing explains itself, everything is one click or one key away, and the
   whole view is a link. */
/* the rows the table shows: filtered, each at the listing a search names
   where it names another than the one in view (D207), then sorted */
function catVisible() {
  var q = cat.query.trim().toLowerCase(), mandate = catMandate();
  var rows = catFilter(catLines(), cat);
  /* a product's line at the listing the search or a column's filter names;
     a listing's row is already at its listing (D300, D301) */
  if (!cat.listings) rows = rows.map(function (row) { return catShownAt(row, cat, mandate); });
  return catSort(rows, cat.sort);
}
/* the products the rows shown belong to, once each: listed by listing, a
   product has as many rows as listings shown (D300) */
function catShownIds() {
  var seen = {}, out = [];
  catVisible().forEach(function (r) {
    var id = r.p.productId;
    if (!seen[id]) { seen[id] = true; out.push(id); }
  });
  return out;
}
function catColumns() {
  return CAT_COLUMNS.filter(function (c) { return c.fixed || cat.hidden.indexOf(c.key) === -1; });
}
/* Banded (D100): the visible rows under their sleeve categories, in the
   repository's own order, the unplaced last. */
function catBandOrder() { return repo.data.categories.concat([NO_CATEGORY]); }
function catBands() { return catGroups(catVisible(), catBandOrder(), cat.filters.category); }
function catShut(key) { return cat.folded.indexOf(key) !== -1; }
/* every row the table holds, in the order it holds them, each with the band
   it stands in and whether that band is shut - what the keyboard walks */
function catEntries() {
  if (!cat.group) return catVisible().map(function (row) { return { row: row, band: null, shut: false }; });
  var out = [];
  catBands().forEach(function (g) {
    var shut = catShut(g.key);
    g.rows.forEach(function (row) { out.push({ row: row, band: g.key, shut: shut }); });
  });
  return out;
}
/* which entry the cursor is on: the product, and banded, its copy in the
   band the cursor was put in; listed by listing (D300), the row of the
   listing it was put on - or the first copy, when that is not known */
function catCursorAt(entries) {
  var first = -1;
  for (var i = 0; i < entries.length; i += 1) {
    if (entries[i].row.p.productId !== cat.cursor) continue;
    if (entries[i].row.one ? entries[i].row.lid === cat.cursorListing : entries[i].band === cat.cursorBand) return i;
    if (first === -1) first = i;
  }
  return first;
}
function catFiltersInForce() {
  var n = cat.query.trim() ? 1 : 0;
  for (var f in cat.filters) if (cat.filters[f] && cat.filters[f].length) n += 1;
  for (var w in cat.where) if (catWhereOn(cat.where[w])) n += 1;
  return n;
}
/* a minimum, in dollars whatever the currency (D183) */
function catMoney(n) {
  if (typeof n !== 'number') return '—';
  if (n >= 1e6) return '$' + (Math.round(n / 1e5) / 10).toString().replace(/\.0$/, '') + 'm';
  if (n >= 1e3) return '$' + (Math.round(n / 100) / 10).toString().replace(/\.0$/, '') + 'k';
  return '$' + Math.round(n);
}
function catFigure(v, dp) { return (typeof v === 'number' && isFinite(v)) ? v.toFixed(dp) : '—'; }
function liqClass(v) {
  if (!v) return '';
  var s = String(v).toLowerCase();
  if (s === 'daily' || s === 'weekly') return '';
  if (s === 'drawdown' || s === 'closed' || s === 'illiquid') return ' lock';
  return ' slow';
}

/* ---- the catalogue, as a file (H2) ---------------------------------------
   Three of the four tables export and the one that did not was the one with
   the search, the facets, the column picker and the grouping - the view most
   likely to be the answer to "send me the list", whose only alternative was
   a screenshot.

   Built here rather than on the server on purpose: every one of those filters
   is client state, so the server would have to reimplement the lot and the
   two would drift. What is written is exactly what is on screen, in the order
   it is on screen, with the columns that are on screen.

   Excel decides a field's type from the text, so a ticker like SEP1 must not
   arrive as a date: every text field is quoted. The figures are the products'
   own; nothing in the file depends on a proposal's fees (D114).

   The file leads with each product's Product ID, which the table does not
   show, so a row can be matched back to the catalogue and to the product
   file (D223). */
function catCsvCell(row, c) {
  var p = row.v || row.p;
  switch (c.key) {
    case 'net': return row.net === null ? '' : row.net.toFixed(2);
    case 'used': return String(row.used);
    case 'productCost': case 'distributionYield':
      return (typeof p[c.key] === 'number') ? p[c.key].toFixed(2) : '';
    case 'minimumInvestment':
      return (typeof p.minimumInvestment === 'number') ? String(p.minimumInvestment) : '';
    case 'hedging': return catHedging(p);
    default: return p[c.key] == null ? '' : String(p[c.key]);
  }
}

function catCsv() {
  var cols = catColumns();
  var quote = function (v) { return '"' + String(v).replace(/"/g, '""') + '"'; };
  var lines = [];
  var grouped = cat.group, listed = !!cat.listings;
  /* listed by listing, a row per listing, told apart by its class (D300) */
  var head = (grouped ? ['Category'] : []).concat(['Product ID'], listed ? ['Listing'] : [], cols.map(function (c) { return c.label; }));
  lines.push(head.map(quote).join(','));
  var put = function (row, band) {
    lines.push((grouped ? [quote(band)] : [])
      .concat([quote(row.p.productId == null ? '' : row.p.productId)])
      .concat(listed ? [quote(catListingTag(row))] : [])
      .concat(cols.map(function (c) {
        var v = catCsvCell(row, c);
        /* a figure goes bare so a spreadsheet adds it up; text is quoted so it
           is never read as a date */
        return CAT_NUMERIC[c.key] && v !== '' ? v : quote(v);
      })).join(','));
  };
  if (grouped) catBands().forEach(function (g) { g.rows.forEach(function (r) { put(r, g.key); }); });
  else catVisible().forEach(function (r) { put(r, ''); });
  return lines.join('\r\n') + '\r\n';
}

function catCsvName() {
  var bits = ['catalogue'].concat(cat.listings ? ['listings'] : []);
  if (cat.query.trim()) bits.push(cat.query.trim().replace(/[^A-Za-z0-9]+/g, '-'));
  Object.keys(cat.filters).forEach(function (f) {
    if (cat.filters[f] && cat.filters[f].length) {
      bits.push(cat.filters[f].join('-').replace(/[^A-Za-z0-9]+/g, '-'));
    }
  });
  catWhereParams(cat.where).forEach(function (kv) { bits.push((kv[0].slice(2) + '-' + kv[1]).replace(/[^A-Za-z0-9.]+/g, '-')); });
  bits.push(new Date().toISOString().slice(0, 10));
  return bits.join('_').slice(0, 120) + '.csv';
}

function downloadCatalogue() {
  var blob = new Blob(['\ufeff' + catCsv()], { type: 'text/csv;charset=utf-8' });
  var url = URL.createObjectURL(blob);
  var a = document.createElement('a');
  a.href = url; a.download = catCsvName();
  document.body.appendChild(a); a.click(); a.remove();
  window.setTimeout(function () { URL.revokeObjectURL(url); }, 0);
  App.announce('polite', catVisible().length + (cat.listings ? ' listings' : ' products') + ' written to ' + a.download + '.');
}

function catToolbarHtml() {
  return '<div class="cat-tools">'
    + '<label class="cat-search"><span aria-hidden="true">⌕</span>'
    + '<input type="search" id="catSearch" placeholder="Search strategy, ISIN, SEDOL, class…" value="' + esc(cat.query) + '"'
    + ' aria-label="Search the catalogue"><kbd aria-hidden="true">/</kbd></label>'
    + '<div class="repo-seg cat-density" role="tablist" aria-label="Density">'
    + '<button type="button" role="tab" data-catdensity="dense" aria-selected="' + (cat.density === 'dense') + '">Dense</button>'
    + '<button type="button" role="tab" data-catdensity="comfortable" aria-selected="' + (cat.density !== 'dense') + '">Comfortable</button>'
    + '</div>'
    /* one ranked list, or the same rows banded by sleeve category (D100),
       or one list of every listing (D300) */
    + '<div class="repo-seg cat-density" role="tablist" aria-label="Rows">'
    + '<button type="button" role="tab" id="catByCategory" data-catgroup="category" aria-selected="' + cat.group + '">By category</button>'
    + '<button type="button" role="tab" id="catFlat" data-catgroup="flat" aria-selected="' + (!cat.group && !cat.listings) + '">Flat</button>'
    + '<button type="button" role="tab" id="catListings" data-catgroup="listings" aria-selected="' + !!cat.listings + '"'
    + ' title="Every listing a row of its own: searched, filtered and sorted listing by listing">Listings</button>'
    + '</div>'
    + '<span id="catFoldAll">' + catFoldAllHtml() + '</span>'
    + '<span class="cat-chipwrap">'
    + '<button type="button" class="cat-chip' + (cat.hidden.length ? ' on' : '') + '" data-catcols aria-expanded="' + (cat.openChip === 'cols') + '">Columns'
    + (cat.hidden.length ? ' <b>' + (CAT_COLUMNS.length - cat.hidden.length) + ' of ' + CAT_COLUMNS.length + '</b>' : '') + ' <span class="car">▾</span></button>'
    + (cat.openChip === 'cols'
        ? '<div class="cat-menu" role="group" aria-label="Columns">'
          + CAT_COLUMNS.map(function (c) {
              return '<label class="cat-opt' + (c.fixed ? ' fixed' : '') + '"><input type="checkbox" data-catcol="' + c.key + '"'
                + (cat.hidden.indexOf(c.key) === -1 ? ' checked' : '') + (c.fixed ? ' disabled' : '') + '> <span>' + esc(c.label)
                + (c.derived ? ' (derived)' : '') + '</span></label>';
            }).join('')
          + (cat.hidden.length ? '<button type="button" class="cat-clear" data-catshowall>Show all</button>' : '')
          + '</div>' : '')
    + '</span>'
    + '<button type="button" class="btn arc-export" data-catcsv'
    + (catVisible().length ? '' : ' disabled') + '>Export CSV</button>'
    + '<span class="cat-count" id="catCount">' + catCountText() + '</span>'
    + '</div>'
    /* the catalogue is maintained here (D165) */
    + '<div class="cat-tools cat-own">'
    + '<button type="button" class="btn btn-primary" data-prd="new"' + (cat.withdrawn ? ' disabled' : '') + '>+ New product</button>'
    + '<button type="button" class="btn" data-prd="import">Import a file</button>'
    + '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/products.csv') + '" download>Download the product file</a>'
    + '<button type="button" class="btn' + (cat.withdrawn ? ' on' : '') + '" data-prd="withdrawn" aria-pressed="' + !!cat.withdrawn + '">'
    + (cat.withdrawn ? '← The catalogue' : 'Withdrawn · ' + ((repo.data.withdrawnProducts || []).length)) + '</button>'
    + '<span class="cat-src">' + esc(catSourceText()) + '</span>'
    + (cat.importSaid ? '<span class="prd-flash" role="status">' + esc(cat.importSaid) + '</span>' : '')
    + '</div>';
}
function catSourceText() {
  var c = repo.data.catalogue || {};
  return 'Catalogue version ' + (c.revision || 1) + ' · last edited ' + shortDateTime(c.lastEditedAt)
    + (c.lastEditedBy ? ' · ' + (c.lastEditedBy === 'seed' ? 'loaded from the product file' : c.lastEditedBy) : '');
}

/* every band at once: with eight of them, one at a time is a chore */
function catFoldAllHtml() {
  if (!cat.group || cat.compare) return '';
  var bands = catBands(); if (bands.length < 2) return '';
  var allShut = bands.every(function (g) { return catShut(g.key); });
  return '<button type="button" class="cat-clear" id="catFoldAllBtn" data-catfoldall="' + (allShut ? 'open' : 'shut') + '">'
    + (allShut ? 'Open all' : 'Fold all') + '</button>';
}

function catCountText() {
  var n = catVisible().length, all = catLines().length;
  /* listed by listing (D300): the listings, and the products they are of */
  var said = catCountWords(n, all, cat.listings ? catShownIds().length : n, cat.listings, cat.withdrawn);
  return said
    + (cat.sort ? ' · sorted by ' + esc(catColumnLabel(cat.sort.key)) + (cat.sort.dir === 'desc' ? ' ↓' : ' ↑')
        + (cat.group ? ' within category' : '') : '')
    + (catFiltersInForce() ? ' · <button type="button" class="cat-clear" data-catclearall>Clear</button>' : '');
}
function catColumnLabel(key) {
  var c = CAT_COLUMNS.filter(function (x) { return x.key === key; })[0];
  return c ? c.label : key;
}

function catFacetsHtml() {
  var orders = { category: repo.data.categories.concat([NO_CATEGORY]), book: repo.data.variants.concat([UNPLACED]) };
  /* listed by listing, the counts are listings (D300) */
  var facets = catFacets(catLines(), CAT_FACETS, cat, orders);
  return '<div class="cat-facets" id="catFacets">'
    + CAT_FACETS.map(function (f) {
        var chosen = cat.filters[f.key] || [];
        var values = facets[f.key] || [];
        if (!values.length) return '';
        return '<p class="cat-fh">' + esc(f.label) + '</p>'
          + values.map(function (v) {
              var on = chosen.indexOf(v.value) !== -1;
              var off = !on && v.count === 0;
              return '<label class="cat-fo' + (on ? ' on' : '') + (off ? ' off' : '') + '">'
                + '<input type="checkbox" data-catfacet="' + esc(f.key) + '" data-catval="' + esc(v.value) + '"'
                + (on ? ' checked' : '') + (off ? ' disabled' : '') + '>'
                + '<span class="v">' + esc(v.value || '(blank)') + '</span><span class="n">' + v.count + '</span></label>';
            }).join('');
      }).join('')
    + (catFiltersInForce() ? '<button type="button" class="cat-clear cat-facets-clear" data-catclearall>Clear all filters</button>' : '')
    + '</div>';
}

/* The table says what it can do (D99): the sorted column carries a class its
   whole height, a header shows it can sort before it has, and every row ends
   in a cell that says it opens. */
/* the head's box (D234): tick every product shown, or untick them */
function catPinAllHtml() {
  /* every row shown, drawn yet or not: a product's line each, or listed by
     listing a listing's each (D300) */
  var shown = catVisible();
  var on = shown.filter(function (row) { return catRowPinned(cat.pins, row); }).length;
  var all = shown.length && on === shown.length;
  return '<button type="button" class="pinbox' + (all ? ' on' : on ? ' some' : '') + '" data-catpinall'
    + ' title="' + (all ? 'Untick the ' : 'Tick all ') + shown.length + ' shown"'
    + ' aria-label="' + (all ? 'Untick all ' : 'Tick all ') + shown.length + (cat.listings ? ' listings' : ' products') + ' shown" aria-pressed="' + (all ? 'true' : on ? 'mixed' : 'false') + '"'
    + (shown.length ? '' : ' disabled') + '></button>';
}
function catPinAll() {
  cat.pins = catPinsAll(cat.pins, catVisible());
  if (!cat.pins.length) cat.compare = false;
}
function catHeadHtml() {
  return '<tr><th class="pinc">' + (cat.compare ? '' : catPinAllHtml()) + '</th>' + catColumns().map(function (c) {
    var sorted = cat.sort && cat.sort.key === c.key;
    /* the strategy's head stays put over its column, as its cells do (D301) */
    var cls = (c.num ? 'num' : '') + (c.key === 'name' ? ' nm' : '') + (sorted ? ' srt' : '');
    return '<th' + (cls ? ' class="' + cls.trim() + '"' : '') + ' aria-sort="' + (sorted ? (cat.sort.dir === 'desc' ? 'descending' : 'ascending') : 'none') + '">'
      + '<button type="button" class="cat-sort' + (sorted ? ' on' : '') + (c.derived ? ' drv' : '') + '" data-catsort="' + c.key + '"'
      + (c.derived ? ' title="Derived: distribution yield less product cost"' : '') + '><span class="lb">' + esc(c.label)
      + '</span>'
      + (sorted ? (cat.sort.dir === 'desc' ? ' ▼' : ' ▲') : '') + '</button>'
      /* the column's own filter (D301) */
      + catFiltButtonHtml(c)
      /* drag to size the column, double-click for its own width (D238) */
      + '<span class="cat-grip" data-catgrip="' + c.key + '" title="Drag to size ' + esc(c.label) + '; double-click to reset"'
      + ' aria-hidden="true"></span></th>';
  }).join('') + '<th class="go"></th></tr>';
}

/* ---- a column's own filter, from its header (D301) ---------------------
   A funnel in every header opens a small menu under it: the column's
   values to tick, with how many rows each leaves - the rail's ticks, where
   the rail has the field - or a box for the text it contains, or two for
   a lowest and a highest figure. It filters as it is typed in or ticked. */
var CAT_FUNNEL = '<svg viewBox="0 0 10 10" width="10" height="10" aria-hidden="true" focusable="false">'
  + '<path d="M.8 1.2h8.4L6 5v3.6L4 7.6V5z" fill="currentColor"/></svg>';
function catFiltOpenKey() {
  return cat.openChip && String(cat.openChip).indexOf('filt:') === 0 ? String(cat.openChip).slice(5) : null;
}
/* whether a column filters: its ticks, or its text or range */
function catColumnFiltered(key) {
  var facet = catColumnFacet(key);
  if (facet) return !!(cat.filters[facet] && cat.filters[facet].length);
  return catWhereOn(cat.where[key]);
}
function catFiltButtonHtml(c) {
  if (!catColumnKind(c.key)) return '';
  var on = catColumnFiltered(c.key), open = catFiltOpenKey() === c.key;
  return '<button type="button" class="cat-filt' + (on ? ' on' : '') + '" data-catfilt="' + c.key + '" aria-haspopup="dialog"'
    + ' aria-expanded="' + open + '" aria-label="Filter ' + esc(c.label) + (on ? ', filtered' : '') + '"'
    + ' title="' + (on ? 'Filtered · ' : 'Filter ') + esc(c.label) + '">' + CAT_FUNNEL + '</button>';
}
/* the rail's facet a column ticks, or one of its own */
function catColumnFacetDef(key) {
  var facet = catColumnFacet(key);
  return CAT_FACETS.filter(function (f) { return f.key === facet; })[0]
    || { key: facet, label: catColumnLabel(key), order: ['Not stated'], last: true };
}
/* a column's values as its menu lists them: every one, with what each
   leaves; those the find box names (*found*); and the ones it shows - the
   found, and any ticked, so a tick never goes out of sight */
function catFiltValues(key) {
  var def = catColumnFacetDef(key), chosen = cat.filters[def.key] || [];
  var orders = { category: repo.data.categories.concat([NO_CATEGORY]), book: repo.data.variants.concat([UNPLACED]) };
  var values = catFacets(catLines(), [def], cat, orders)[def.key] || [];
  var find = cat.filtFind.trim().toLowerCase();
  var found = values.filter(function (v) { return !find || String(v.value).toLowerCase().indexOf(find) !== -1; });
  var shown = values.filter(function (v) { return found.indexOf(v) !== -1 || chosen.indexOf(v.value) !== -1; });
  return { def: def, chosen: chosen, values: values, found: found, shown: shown, find: find };
}
function catFiltListHtml(key) {
  var fv = catFiltValues(key), def = fv.def, chosen = fv.chosen, shown = fv.shown;
  if (!shown.length) return '<p class="nt">' + (fv.values.length ? 'No value holds “' + esc(cat.filtFind.trim()) + '”.' : 'No values.') + '</p>';
  /* Select all: every value listed - or, narrowed by the find box, every
     one it found - ticked at once, or with all ticked, none. A dash where
     some are; the box is set to show it once drawn (catFiltSync). */
  var names = fv.found.map(function (v) { return v.value; }), state = catTickedOf(chosen, names);
  var all = names.length > 1 || (fv.find && names.length)
    ? '<label class="cat-fo all"><input type="checkbox" data-catfall="' + esc(key) + '"' + (state === 'all' ? ' checked' : '')
      + (state === 'some' ? ' data-mixed="1" aria-checked="mixed"' : '') + '>'
      + '<span class="v">' + (fv.find ? 'Select all found' : 'Select all') + '</span><span class="n">' + names.length + '</span></label>'
    : '';
  return all + shown.map(function (v) {
    var on = chosen.indexOf(v.value) !== -1, off = !on && v.count === 0;
    return '<label class="cat-fo' + (on ? ' on' : '') + (off ? ' off' : '') + '">'
      + '<input type="checkbox" data-catfacet="' + esc(def.key) + '" data-catval="' + esc(v.value) + '"'
      + (on ? ' checked' : '') + (off ? ' disabled' : '') + '>'
      + '<span class="v" title="' + esc(v.value) + '">' + esc(v.value || '(blank)') + '</span><span class="n">' + v.count + '</span></label>';
  }).join('');
}
function catAmountOk(text) { var n = catAmount(text); return n === null || !isNaN(n); }
function catFiltPopHtml() {
  var key = catFiltOpenKey(); if (!key || cat.compare) return '';
  var c = CAT_COLUMNS.filter(function (x) { return x.key === key; })[0]; if (!c) return '';
  var kind = catColumnKind(key), spec = CAT_COLUMN_FILTERS[key] || {}, w = cat.where[key] || {};
  var body = '';
  if (kind === 'values') {
    var def = catColumnFacetDef(key);
    var many = (catFacets(catLines(), [def], cat, null)[def.key] || []).length > 8;
    var inRail = CAT_FACETS.some(function (f) { return f.key === def.key; });
    body = (many ? '<input type="search" class="cat-ff" id="catFFind" placeholder="Find a value" autocomplete="off" value="' + esc(cat.filtFind) + '" aria-label="Find a value of ' + esc(c.label) + '">' : '')
      + '<div class="ls" id="catFList" role="group" aria-label="' + esc(c.label) + ' values">' + catFiltListHtml(key) + '</div>'
      + (inRail ? '<p class="nt">The same ticks as ' + esc(def.label) + ' on the left.</p>' : '');
  } else if (kind === 'text') {
    body = '<label class="cat-fl">Contains<input type="text" class="cat-ff" data-catwhere="' + key + '" data-part="text" autocomplete="off" spellcheck="false"'
      + ' value="' + esc(w.text || '') + '" placeholder="Any part of it"></label>';
  } else {
    var box = function (part, label) {
      var v = w[part] == null ? '' : String(w[part]);
      return '<label class="cat-fl">' + label + '<input type="text" inputmode="decimal" class="cat-ff' + (catAmountOk(v) ? '' : ' bad') + '"'
        + ' data-catwhere="' + key + '" data-part="' + part + '" autocomplete="off" value="' + esc(v) + '"'
        + (catAmountOk(v) ? '' : ' aria-invalid="true"') + '></label>';
    };
    body = '<div class="rg">' + box('min', 'From') + box('max', 'To') + '</div>'
      + '<p class="nt">' + esc(spec.unit ? 'In ' + spec.unit + (/\.$/.test(spec.unit) ? ' ' : '. ') : '') + 'Either may be left empty; a blank figure is left out.</p>';
  }
  return '<div class="cat-fpop" id="catFPop" data-for="' + key + '" role="dialog" aria-label="Filter ' + esc(c.label) + '">'
    + '<div class="hd" id="catFHead">' + catFiltHeadHtml(key, c) + '</div>'
    + body + '</div>';
}
function catFiltHeadHtml(key, c) {
  c = c || CAT_COLUMNS.filter(function (x) { return x.key === key; })[0];
  return '<b>' + esc(c ? c.label : key) + '</b>'
    + (catColumnFiltered(key) ? '<button type="button" class="cat-clear" data-catfclear="' + key + '">Clear</button>' : '');
}
/* the menu under its header, inside the table's box: moved with a scroll
   of the table, held within the box at its edges, and out of sight while
   its header is scrolled out of it */
/* a Select all box with some of its values ticked shows a dash: a state
   only the box's own property holds, so it is set once the list is drawn */
function catFiltSync() {
  [].slice.call(document.querySelectorAll('#catFPop [data-catfall]')).forEach(function (box) {
    box.indeterminate = box.getAttribute('data-mixed') === '1';
  });
}
function catPlacePop() {
  var pop = document.getElementById('catFPop'); if (!pop) return;
  catFiltSync();
  var btn = document.querySelector('#catTbl [data-catfilt="' + pop.getAttribute('data-for') + '"]');
  var wrap = document.getElementById('catTblWrap'), box = pop.parentNode;
  if (!btn || !wrap || !box) { pop.style.visibility = 'hidden'; return; }
  var th = btn.closest('th').getBoundingClientRect(), w = wrap.getBoundingClientRect(), o = box.getBoundingClientRect();
  var b = btn.getBoundingClientRect();
  if (b.right < w.left || b.left > w.right) { pop.style.visibility = 'hidden'; return; }
  var width = pop.offsetWidth, left = Math.max(w.left + 4, Math.min(th.left, w.right - width - 4));
  pop.style.left = Math.round(left - o.left) + 'px';
  pop.style.top = Math.round(th.bottom - o.top + 2) + 'px';
  pop.style.maxHeight = Math.max(160, Math.round(o.bottom - th.bottom - 14)) + 'px';
  pop.style.visibility = '';
}
/* a column's menu opened, shut, or cleared; its first box takes the keys */
function catFiltOpen(key) {
  cat.openChip = catFiltOpenKey() === key ? null : 'filt:' + key;
  cat.filtFind = '';
  render();
  if (cat.openChip) {
    /* its header in view first, so the menu stands under it */
    var head = document.querySelector('#catTbl [data-catfilt="' + key + '"]');
    if (head && head.scrollIntoView) { head.scrollIntoView({ block: 'nearest', inline: 'nearest' }); catPlacePop(); }
    var first = document.querySelector('#catFPop .cat-ff') || document.querySelector('#catFPop input:not([disabled])');
    if (first) first.focus();
  }
}
function catFiltClose(focusHead) {
  var key = catFiltOpenKey(); if (!key) return;
  cat.openChip = null; cat.filtFind = '';
  render();
  if (focusHead) { var b = document.querySelector('#catTbl [data-catfilt="' + key + '"]'); if (b) b.focus(); }
}
function catFiltClear(key) {
  var facet = catColumnFacet(key);
  if (facet) delete cat.filters[facet]; else delete cat.where[key];
  cat.filtFind = '';
  render();
  var first = document.querySelector('#catFPop .cat-ff') || document.querySelector('#catFPop input:not([disabled])');
  if (first) first.focus();
}
/* the rail's fields, whose ticks stay in sight there whatever the columns */
function catRailKeys() { return CAT_FACETS.map(function (f) { return f.key; }); }
/* a column taken away takes its own filter with it */
function catLetGoHidden() {
  var kept = catDropHidden(cat.filters, cat.where, cat.hidden, catRailKeys());
  cat.filters = kept.filters; cat.where = kept.where;
  var open = catFiltOpenKey();
  if (open && cat.hidden.indexOf(open) !== -1) cat.openChip = null;
}
/* A line's cells (D207): what the product is from the product, and the
   rest from the listing it shows - the first, the one a proposal holds
   (D214) - where a cell its other listings differ in carries a mark, and
   names their values in its title. */
function catCellHtml(row, c, sorted) {
  var p = row.p, v = row.v || row.p;
  var vm = row.varies && row.varies[c.key];
  var td = function (cls, html) {
    var all = (cls + (vm ? ' vm' : '') + (sorted ? ' srt' : '')).trim();
    return '<td' + (all ? ' class="' + all + '"' : '')
      + (vm ? ' title="' + esc(catColumnLabel(c.key) + ' across its listings: ' + vm.join(' · ')) + '"' : '') + '>' + html + '</td>';
  };
  var open = cat.open.indexOf(p.productId) !== -1;
  /* a listing's row (D300): no count, no arrow and no other listing - its
     strategy and, where the product has others, a mark on the listing a
     proposal holds. What tells it from the others is in columns of their
     own - its class's name, its ISIN, exchange, SEDOL, issue currency -
     so the strategy's column, which stays put, stays narrow */
  if (row.one && c.key === 'ident') return td('tk', esc(v.ident));
  if (row.one && c.key === 'name') {
    return td('nm', '<span class="cat-lst-no" aria-hidden="true"></span><b>' + esc(p.name)
      + (row.tooBig ? ' <span class="flag" title="This listing needs more than the open mandate">min '
        + esc(catMoney(row.listing.minimumInvestment)) + '</span>' : '') + '</b>'
      + (row.count > 1 && row.isHeld ? '<span class="cat-tag hd" title="The listing a proposal holds">held</span>' : ''));
  }
  /* a class's name can be long: cut to its column, whole in its title */
  if (c.key === 'className') {
    return '<td class="mute cn' + (vm ? ' vm' : '') + (sorted ? ' srt' : '') + '"'
      + ' title="' + esc(vm ? catColumnLabel(c.key) + ' across its listings: ' + vm.join(' · ') : v.className || '') + '">' + esc(v.className || '—') + '</td>';
  }
  switch (c.key) {
    case 'ident': return td('tk', esc(v.ident)
      + (row.count > 1 ? '<span class="cat-cnt" title="' + row.count + ' listings">+' + (row.count - 1) + '</span>' : '')
      + (row.matched ? '<span class="cat-tag mt" title="The listing the search or a column\u2019s filter names">matched</span>' : ''));
    case 'name': return td('nm', (row.count > 1
        ? '<button type="button" class="cat-lst" data-catlst="' + esc(p.productId) + '" aria-expanded="' + open + '"'
          + ' aria-label="' + (open ? 'Fold ' : 'Open ') + row.count + ' listings of ' + esc(p.name) + '">' + (open ? '▾' : '▸') + '</button>'
        : '<span class="cat-lst-no" aria-hidden="true"></span>')
      + '<b>' + esc(p.name) + (row.tooBig ? ' <span class="flag" title="The listing this proposal holds needs more than the open mandate">min '
        + esc(catMoney(catListings(p)[0].minimumInvestment)) + '</span>' : '') + '</b>');
    case 'vehicle': return td('', '<span class="veh">' + esc(p.vehicle) + '</span>');
    case 'liquidity': return td('', '<span class="liq' + liqClass(p.liquidity) + '">' + esc(p.liquidity) + '</span>');
    case 'productCost': return td('num', catFigure(v.productCost, 2));
    case 'distributionYield': return td('num', catFigure(v.distributionYield, 2));
    case 'net': return td('num' + (row.net === null ? ' mute' : (row.net < 0 ? ' neg' : ' pos')),
      row.net === null ? '—' : (row.net >= 0 ? '+' : '−') + Math.abs(row.net).toFixed(2));
    case 'minimumInvestment': return td('num' + (typeof v.minimumInvestment === 'number' ? '' : ' mute'), esc(catMoney(v.minimumInvestment)));
    case 'used': return td('num used' + (row.used ? '' : ' zero'), String(row.used));
    case 'lastEditedAt': return td('mute ed', esc(shortDate(p.lastEditedAt)));
    case 'cusip': case 'sedol': case 'ric': case 'code': return td('tk mute', esc(v[c.key] || '—'));
    case 'provider': return td('mute', esc(p.provider || '—'));
    case 'income': return td('mute', esc(PRD_INCOME_SHORT[v.income] || v.income || '—'));
    case 'hedging': return td('mute', esc(catHedging(v) || '—'));
    case 'benchmark': return v.benchmark ? '<td class="bm' + (vm ? ' vm' : '') + (sorted ? ' srt' : '') + '" title="' + esc(v.benchmark) + '">' + esc(v.benchmark) + '</td>'
      : td('mute', '—');
    default: return td('mute', esc(v[c.key] === null || v[c.key] === undefined || v[c.key] === '' ? '—' : v[c.key]));
  }
}
/* the listings of an opened line, a row each (D207), by share class in the
   classes' order (D218), each named by its class's name - an SMA
   mandate's - or, with none, 'class 1 · held', 'class 1', 'class 2' (D231);
   each with its own class's values; a click opens the card as the line's does */
function catSubRowsHtml(row, cols, band) {
  var p = row.p, sma = catIsSma(p), out = [], heldL = catHeld(p);
  catClasses(p).forEach(function (g, ci) {
    g.listings.forEach(function (l, k) { out.push({ l: l, ci: ci, first: k === 0 }); });
  });
  return out.map(function (x, at) {
    var l = x.l;
    var where = (sma ? 'code ' : 'class ') + (x.ci + 1) + (l === heldL ? ' · held' : !sma && x.first && catHedging(l) ? ' · ' + catHedging(l) + ' hedged' : '');
    var named = String(l.className || '').trim(), tag = named || where;
    var net = (typeof l.distributionYield === 'number' && typeof l.productCost === 'number') ? l.distributionYield - l.productCost : null;
    return '<tr class="cat-sub' + (l === row.listing ? ' held' : '') + (x.first && x.ci ? ' cls1' : '') + '" data-catrow="' + esc(p.productId) + '"'
      + (band === null ? '' : ' data-catband="' + esc(band) + '"') + '><td class="pinc"></td>'
      + cols.map(function (c) {
          var k = c.key, txt = function (y) { return '<td class="mute">' + esc(y || '—') + '</td>'; };
          if (k === 'name') return '<td class="nm sub' + (at === 0 ? ' r1' : '') + '"' + (named ? ' title="' + esc(named + ' \u00b7 ' + where) + '"' : '') + '>' + esc(tag) + '</td>';
          if (k === 'ident') return '<td class="tk">' + esc(catIdent(l)) + '</td>';
          if (k === 'cusip' || k === 'sedol' || k === 'ric' || k === 'code') return '<td class="tk">' + esc(l[k] || '—') + '</td>';
          if (k === 'income') return txt(PRD_INCOME_SHORT[l.income] || l.income);
          if (k === 'productCost' || k === 'distributionYield') return '<td class="num">' + catFigure(l[k], 2) + '</td>';
          if (k === 'minimumInvestment') return '<td class="num">' + esc(catMoney(l.minimumInvestment)) + '</td>';
          if (k === 'net') return '<td class="num mute">' + (net === null ? '—' : (net >= 0 ? '+' : '−') + Math.abs(net).toFixed(2)) + '</td>';
          if (CAT_LISTING_FIELDS.indexOf(k) !== -1) return txt(l[k]);
          return '<td></td>';
        }).join('')
      + '<td class="go"></td></tr>';
  }).join('');
}

/* a band (D100): the category, and what can be said of it before a row is
   read. The whole band is the button that folds it. */
function catBandHtml(g, span) {
  var shut = catShut(g.key), n = g.rows.length, at = catBandOrder().indexOf(g.key);
  return '<tr class="cat-band' + (shut ? ' shut' : '') + '" data-catfold="' + esc(g.key) + '"><th colspan="' + span + '" scope="rowgroup">'
    + '<button type="button" class="cat-fold"' + (at === -1 ? '' : ' id="catFold' + at + '"') + ' aria-expanded="' + !shut + '">'
    + '<span class="car" aria-hidden="true">▾</span><b>' + esc(g.key) + '</b>'
    + '<span class="n">' + n + ' product' + (n === 1 ? '' : 's') + '</span>'
    + (g.lo === null ? '' : '<span class="rng">cost ' + catFigure(g.lo, 2) + (g.hi > g.lo ? '–' + catFigure(g.hi, 2) : '') + '</span>')
    + (g.notDaily ? '<span class="cst">' + g.notDaily + ' not daily</span>' : '')
    + '</button></th></tr>';
}

function catRowHtml(row, cols, band, isCursor) {
  var id = row.p.productId, pinned = catRowPinned(cat.pins, row);
  var sortKey = cat.sort ? cat.sort.key : null;
  /* the open product's row; listed by listing, the listing the cursor is on
     when it is on that product, else every listing of it (D300) */
  var on = id === cat.detail && (!row.one || cat.cursor !== id || isCursor);
  return '<tr data-catrow="' + esc(id) + '"' + (band === null ? '' : ' data-catband="' + esc(band) + '"')
    + (row.one ? ' data-catlisting="' + esc(row.lid) + '"' : '')
    + ' class="' + (pinned ? 'pin' : '') + (isCursor ? ' cur' : '') + (row.one ? ' one' : '')
    + (on ? ' on' : '') + (row.tooBig ? ' dim' : '') + '" tabindex="-1" aria-selected="' + on + '">'
    /* the tick is the row's own: a product's, or listed by listing that listing's (D300) */
    + '<td class="pinc"><button type="button" class="pinbox' + (pinned ? ' on' : '') + '" data-catpin="' + esc(catPinOf(row)) + '"'
    + ' title="' + (pinned ? 'Unpin' : 'Pin to compare') + '"'
    + ' aria-label="' + (pinned ? 'Unpin' : 'Pin') + ' ' + esc(row.p.name) + '" aria-pressed="' + pinned + '"></button></td>'
    + cols.map(function (c) { return catCellHtml(row, c, c.key === sortKey); }).join('')
    + '<td class="go"><span aria-hidden="true">›</span></td></tr>'
    + (!row.one && row.count > 1 && cat.open.indexOf(id) !== -1 ? catSubRowsHtml(row, cols, band) : '');
}

/* the table's bodies: one for the flat list, or one per band, so a band's
   header is the header of a row group and says so */
function catBodyHtml() {
  var entries = catEntries();
  var cols = catColumns(), span = cols.length + 2;      /* the pin cell, the columns, the chevron */
  if (!entries.length) {
    return '<tbody><tr><td colspan="' + span + '" class="cat-empty">No product matches'
      + (cat.query.trim() ? ' <b>“' + esc(cat.query.trim()) + '”</b>' : '') + ' with the filters in force. '
      + '<button type="button" class="cat-clear" data-catclearall>Clear the filters</button> · '
      + repo.data.products.length + ' in the catalogue.</td></tr></tbody>';
  }
  var cursorAt = cat.cursor ? catCursorAt(entries) : -1;
  /* a part of the rows at a time (D300): this draw's share, reaching the
     cursor's row where it has just been moved */
  var limit = catDrawn();
  if (cat.reveal) {
    cat.reveal = false;
    if (cursorAt !== -1) limit = cat.limit = Math.max(limit, catDrawNeed(entries, cursorAt));
  }
  var open = catOpenRows(entries);
  var more = open > limit ? catMoreHtml(limit, open, span) : '';
  if (!cat.group) {
    return '<tbody>' + entries.slice(0, limit).map(function (e, i) { return catRowHtml(e.row, cols, e.band, i === cursorAt); }).join('')
      + '</tbody>' + more;
  }
  /* banded, the bands are drawn until the share is spent: the band it runs
     out in is cut short, and the bands after it wait with the rest */
  var i = 0, drawn = 0, cut = false;
  return catBands().map(function (g) {
    if (cut) { i += g.rows.length; return ''; }
    var shut = catShut(g.key);
    var rows = g.rows.map(function (row) {
      var html = '';
      if (!shut && drawn < limit) { html = catRowHtml(row, cols, g.key, i === cursorAt); drawn += 1; }
      i += 1;
      return html;
    }).join('');
    if (more && drawn >= limit) cut = true;
    return '<tbody>' + catBandHtml(g, span) + rows + '</tbody>';
  }).join('') + more;
}
/* ---- the rows, a part at a time (D300) ----------------------------------
   Every row drawn is a row the browser lays out, and a catalogue listed by
   listing can run to thousands: a keystroke in the search, a sort or a
   tick in the rail then waited on all of them. The table draws the first
   part, says how many there are, and draws the next as the reader nears
   the end of what is there - or on the button, which the keyboard reaches.
   The count line, the facets' counts, the tick-all box and the exported
   file read every row, drawn or not. */
/* how many rows a draw puts on the page: a part, and the parts asked for
   since, for as long as the rows and their order stand */
function catDrawn() {
  var key = JSON.stringify([cat.query.trim().toLowerCase(), cat.filters, cat.where, cat.sort, !!cat.group, !!cat.listings, !!cat.withdrawn]);
  if (cat.limitFor !== key) { cat.limitFor = key; cat.limit = CAT_CHUNK; }
  return cat.limit;
}
/* the rows there are to draw: a shut band's are not */
function catOpenRows(entries) {
  return entries.filter(function (e) { return !e.shut; }).length;
}
function catMoreHtml(drawn, total, span) {
  var next = Math.min(CAT_CHUNK, total - drawn);
  return '<tbody id="catMoreRows"><tr class="cat-more-r"><td colspan="' + span + '">'
    + 'The first ' + drawn + ' of ' + total + ' rows. More are added as you scroll. '
    + '<button type="button" class="cat-clear" data-catmore="part">Show ' + next + ' more</button> · '
    + '<button type="button" class="cat-clear" data-catmore="all">Show all ' + total + '</button></td></tr></tbody>';
}
/* the next part, or all the rest: flat, the new rows are added under the
   ones there; banded, the bands are drawn again with them */
function catDrawMore(all) {
  var entries = catEntries(), from = catDrawn(), open = catOpenRows(entries);
  if (open <= from) return;
  cat.limit = all ? Math.ceil(open / CAT_CHUNK) * CAT_CHUNK : from + CAT_CHUNK;
  var table = document.getElementById('catTbl'), foot = document.getElementById('catMoreRows');
  if (cat.group || !table || !table.tBodies.length || !foot) { updateCatalogue(); return; }
  var cols = catColumns(), cursorAt = cat.cursor ? catCursorAt(entries) : -1;
  table.tBodies[0].insertAdjacentHTML('beforeend', entries.slice(from, cat.limit).map(function (e, k) {
    return catRowHtml(e.row, cols, e.band, from + k === cursorAt);
  }).join(''));
  if (open > cat.limit) foot.outerHTML = catMoreHtml(cat.limit, open, cols.length + 2);
  else foot.parentNode.removeChild(foot);
  catEdge();
}
/* the reader nears the end of the rows there: the next part is drawn */
function catNearEnd(wrap) {
  if (!document.getElementById('catMoreRows')) return;
  if (wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 600) catDrawMore(false);
}

/* ---- column widths (D238) ---------------------------------------------
   A column dragged to a width keeps it - in this browser, by its key, so a
   column hidden and shown again comes back at it. A sized column's cells
   clip with an ellipsis, so it may be narrower than its widest value; one
   never sized is as wide as its values make it. */
var CAT_WIDTHS_KEY = 'pmg.repository.catalogueWidths';
var CAT_WIDTH_MIN = 40, CAT_WIDTH_MAX = 800;
var catWidths = (function () {
  try {
    var held = JSON.parse(window.localStorage.getItem(CAT_WIDTHS_KEY) || 'null');
    var out = {};
    if (held && typeof held === 'object') {
      Object.keys(held).forEach(function (k) { if (typeof held[k] === 'number' && held[k] > 0) out[k] = held[k]; });
    }
    return out;
  } catch (e) { return {}; }
})();
/* the strategy keeps enough to be read by */
function catWidthClamp(w, key) {
  return Math.round(Math.max(key === 'name' ? 120 : CAT_WIDTH_MIN, Math.min(CAT_WIDTH_MAX, w)));
}
/* the rules that hold each sized column: its head cell and its cells on
   every product and listing line - not a band's, which spans them all. A
   column's place is its index after the tick column. */
function catWidthCss() {
  /* once any column is sized the table is as wide as its columns, not the
     page: the room one gives up is not handed to the rest */
  var rules = catColumns().map(function (c, i) {
    var w = catWidths[c.key]; if (!w) return '';
    var n = i + 2;
    return '#catTbl>thead>tr>:nth-child(' + n + '),#catTbl tr[data-catrow]>:nth-child(' + n + ')'
      + '{width:' + w + 'px;min-width:' + w + 'px;max-width:' + w + 'px;overflow:hidden;text-overflow:ellipsis}';
  }).join('');
  return rules ? '#catTbl{width:auto}' + rules : '';
}
function catWidthsApply() {
  var el = document.getElementById('catWidths');
  if (el) el.textContent = catWidthCss();
}
function catWidthsKeep() {
  try {
    if (Object.keys(catWidths).length) window.localStorage.setItem(CAT_WIDTHS_KEY, JSON.stringify(catWidths));
    else window.localStorage.removeItem(CAT_WIDTHS_KEY);
  } catch (e) { /* the widths are kept for this page only */ }
}
document.addEventListener('pointerdown', function (e) {
  var grip = e.target.closest ? e.target.closest('[data-catgrip]') : null;
  if (!grip || e.button !== 0) return;
  var th = grip.closest('th'); if (!th) return;
  e.preventDefault(); e.stopPropagation();
  var key = grip.getAttribute('data-catgrip'), w0 = th.getBoundingClientRect().width, x0 = e.clientX;
  var table = th.closest('table');
  if (table) table.classList.add('sizing');
  try { grip.setPointerCapture(e.pointerId); } catch (err) { /* moves still arrive on the document */ }
  function move(ev) { catWidths[key] = catWidthClamp(w0 + ev.clientX - x0, key); catWidthsApply(); }
  function done() {
    if (table) table.classList.remove('sizing');
    document.removeEventListener('pointermove', move);
    document.removeEventListener('pointerup', done);
    document.removeEventListener('pointercancel', done);
    catWidthsKeep();
  }
  document.addEventListener('pointermove', move);
  document.addEventListener('pointerup', done);
  document.addEventListener('pointercancel', done);
});
document.addEventListener('dblclick', function (e) {
  var grip = e.target.closest ? e.target.closest('[data-catgrip]') : null;
  if (!grip) return;
  delete catWidths[grip.getAttribute('data-catgrip')]; catWidthsApply(); catWidthsKeep();
});
/* a press on a grip is not a click on the head it sits in */
document.addEventListener('click', function (e) {
  if (e.target.closest && e.target.closest('[data-catgrip]')) e.stopPropagation();
}, true);

function catTableHtml() {
  return '<style id="catWidths">' + catWidthCss() + '</style>'
    + '<div class="cat-tblwrap cat-main' + (cat.group ? ' grouped' : '') + '" id="catTblWrap" tabindex="0" aria-label="Product catalogue, scrolls">'
    + '<table class="cat-tbl ' + esc(cat.density) + (cat.group ? ' grouped' : '') + (cat.listings ? ' listed' : '') + '" id="catTbl"><thead>' + catHeadHtml() + '</thead>'
    + catBodyHtml() + '</table></div>'
    /* the shadow that says the table carries on to the right (D99) */
    + '<span class="cat-more" id="catMore" aria-hidden="true"></span>';
}

function catCompareHtml() {
  var q = cat.query.trim().toLowerCase(), mandate = catMandate();
  /* each pin's row (D300): a product at the listing a proposal holds - or
     the one a search names - and a pinned listing at that listing, so two
     listings of one product stand side by side */
  var pinned = catPinnedRows(cat.pins, catRows(), catListingLines())
    .map(function (row) { return row.one ? row : catShownAt(row, cat, mandate); });
  if (!pinned.length) return '<div class="cat-cmp-empty"><p>Pin two or more products to compare them.</p></div>';
  var best = catBest(pinned);
  var anyListing = pinned.some(function (row) { return row.one; });
  var cell = function (row, key, text, cls) {
    return '<td class="' + (cls || '') + (best[key] === catPinOf(row) ? ' best' : '') + '">' + text + '</td>';
  };
  var section = function (label) { return '<tr class="sec"><td colspan="' + (pinned.length + 1) + '">' + label + '</td></tr>'; };
  var line = function (label, fn, key) {
    return '<tr><td>' + label + '</td>' + pinned.map(function (row) { return cell(row, key, fn(row)); }).join('') + '</tr>';
  };
  return '<div class="cat-cmpwrap"><table class="cat-cmp"><thead><tr><th><small class="cat-cmp-view">'
    + (anyListing ? 'The listings ticked, and for a product the one held' : 'The classes and listings held') + '</small></th>'
    + pinned.map(function (row) {
        /* a pinned listing says which of its product's it is */
        var which = row.one && row.count > 1 ? ' · ' + catListingTag(row) : '';
        return '<th><span class="t">' + esc(row.v.ident !== '—' ? row.v.ident : row.p.name) + '</span><small>' + esc(row.p.name + which) + '</small>'
          + '<button type="button" class="cat-unpin" data-catunpin="' + esc(catPinOf(row)) + '" aria-label="Unpin ' + esc(row.p.name + which) + '">×</button></th>';
      }).join('')
    + '</tr></thead><tbody>'
    + section('Terms')
    + line('Provider', function (r) { return esc(r.p.provider || '—'); })
    + line('Asset class', function (r) { return esc(r.p.assetClass); })
    + line('Category', function (r) { return esc(r.p.category || '—'); })
    + line('Vehicle · style', function (r) { return esc(r.p.vehicle) + ' · ' + esc(r.p.style); })
    + line('Source', function (r) { return esc(r.p.source); })
    + line('Income', function (r) { return esc(r.v.income || '—'); })
    + line('Share class', function (r) { return esc(r.v.shareClass || '—'); })
    + line('Exposure', function (r) { return esc(r.v.exposureCurrency); })
    + line('Issue currency', function (r) { return esc(r.v.issueCurrency || '—'); })
    + line('Hedging', function (r) { return esc(catHedging(r.v) || '—'); })
    + line('Domicile', function (r) { return esc(r.v.domicile || '—'); })
    + line('UCITS compliant', function (r) { return esc(r.v.ucits || '—'); })
    + line('UK reporting', function (r) { return esc(r.v.ukReporting || '—'); })
    + line('Share classes · listings', function (r) { return r.classes + ' · ' + r.count; })
    + line('Liquidity', function (r) { return '<span class="liq' + liqClass(r.p.liquidity) + '">' + esc(r.p.liquidity) + '</span>'; })
    + line('Minimum investment', function (r) { return esc(catMoney(r.v.minimumInvestment)); })
    + section('Cost · % p.a.')
    + line('<b>Product cost</b>', function (r) { return '<b>' + catFigure(r.v.productCost, 2) + '</b>'; }, 'productCost')
    + section('Yield · % p.a.')
    + line('Distribution yield', function (r) { return catFigure(r.v.distributionYield, 2); }, 'distributionYield')
    + line('<em>Net of product cost</em>', function (r) { return r.net === null ? '—' : (r.net >= 0 ? '+' : '−') + Math.abs(r.net).toFixed(2); }, 'net')
    + section('Placement')
    + line('Offered in', function (r) { return r.books.length ? r.books.length + ' implementation type' + (r.books.length === 1 ? '' : 's') : '—'; })
    + line('Used in sleeves', function (r) { return String(r.used); })
    + '</tbody></table>'
    + '<p class="cat-cmp-key">Lowest cost and highest yield marked per row, for the class and listing each ' + (anyListing ? 'column' : 'product') + ' shows' + (anyListing ? '' : ' in the view') + '. Product fees only: management fees belong to a proposal, not to the catalogue.</p>'
    + '</div>';
}

function catDetailHtml() {
  /* the form, adding or editing (D165), or the card - with the grip that
     resizes it (D299) */
  if (prd.mode === 'new') return prdFormHtml() + prdSizerHtml(true);
  var row = cat.detail ? catRow(cat.detail) : null;
  if (!row) return '';
  if (prd.mode === 'edit' && prd.draft && prd.draft.productId === row.p.productId) return prdFormHtml() + prdSizerHtml(true);
  return prdViewHtml(catCardRow(row)) + prdSizerHtml(false);
}
/* the row the card is drawn from: listed by listing (D300), with the
   listing the cursor is on marked among the product's, as the card marks
   one a search names; the product's own figures and flags stand */
function catCardRow(row) {
  if (!cat.listings || row.count < 2 || cat.cursor !== row.p.productId || !cat.cursorListing) return row;
  var at = catListingLines().filter(function (r) { return r.lid === cat.cursorListing; })[0];
  if (!at) return row;
  var out = {};
  for (var k in row) if (Object.prototype.hasOwnProperty.call(row, k)) out[k] = row[k];
  out.matched = true; out.listing = at.listing;
  return out;
}

/* ---- the card's width, dragged (D299) -----------------------------------
   The product card and its form open over the catalogue's right edge. A
   grip on the panel's left edge widens it (drag left) or narrows it (drag
   right); a double-click on the grip, or Enter on it, moves between the
   usual width and the full width of the window, and the arrow keys move it
   a step. The card and the form share one width, which this browser keeps
   for the next card. The grip sits beside the panel rather than in it, so
   it stays put while the card scrolls. */
var CAT_WIDTH_KEY = 'pmg.proposalTool.productCardWidth';
var CAT_WIDTH_MIN = 420, CAT_WIDTH_STEP = 40;
/* a number of pixels, 'full', or null for the usual width */
var catWidth = (function () {
  var kept = null;
  try { kept = window.localStorage.getItem(CAT_WIDTH_KEY); } catch (e) { /* private mode: the usual width */ }
  if (kept === 'full') return 'full';
  var px = parseInt(kept, 10);
  return isFinite(px) && px >= CAT_WIDTH_MIN ? px : null;
})();
function catWidthKeep(width) {
  catWidth = width;
  try {
    if (width === null) window.localStorage.removeItem(CAT_WIDTH_KEY);
    else window.localStorage.setItem(CAT_WIDTH_KEY, String(width));
  } catch (e) { /* not kept: this page still has it */ }
}
/* the panel's and the grip's size classes and style, for *width* */
function catSizeClass(width) { return width === null ? '' : width === 'full' ? ' sized full' : ' sized'; }
function catSizeStyle(width) { return typeof width === 'number' ? ' style="--cat-w:' + width + 'px"' : ''; }
function prdSizerHtml(form) {
  return '<div class="prd-sizer' + (form ? ' form' : '') + catSizeClass(catWidth) + '"' + catSizeStyle(catWidth)
    + ' data-prdsizer role="separator" aria-orientation="vertical" tabindex="0"'
    + ' aria-label="Resize the product card: drag, or use the arrow keys; Enter for full width"'
    + ' title="Drag to resize · double-click for full width"></div>';
}
/* *width* on the panel and its grip as they stand, without a render */
function catSizeApply(width) {
  document.querySelectorAll('.cat-detail.lst, .prd-sizer').forEach(function (el) {
    el.classList.remove('sized'); el.classList.remove('full');
    catSizeClass(width).trim().split(' ').forEach(function (c) { if (c) el.classList.add(c); });
    if (typeof width === 'number') el.style.setProperty('--cat-w', width + 'px');
    else el.style.removeProperty('--cat-w');
  });
}
/* the widest the panel can be here, and its width now */
function catWidthBounds() {
  var panel = document.querySelector('.cat-detail.lst');
  var stage = panel && panel.parentElement;
  return { now: panel ? panel.getBoundingClientRect().width : 0,
           max: stage ? Math.max(CAT_WIDTH_MIN, stage.clientWidth - 24) : CAT_WIDTH_MIN };
}
function catWidthTo(px) {
  var b = catWidthBounds();
  var width = Math.round(Math.max(CAT_WIDTH_MIN, Math.min(b.max, px)));
  return width >= b.max ? 'full' : width;
}
function catWidthToggle() {
  catWidthKeep(catWidth === 'full' ? null : 'full');
  catSizeApply(catWidth);
  App.announce('polite', catWidth === 'full' ? 'The card fills the window.' : 'The card is back to its usual width.');
}
var catResize = null;   /* { x, from } while the grip is dragged */
document.addEventListener('pointerdown', function (e) {
  var grip = e.target.closest && e.target.closest('[data-prdsizer]');
  if (!grip || e.button !== 0) return;
  e.preventDefault();
  catResize = { x: e.clientX, from: catWidthBounds().now };
  try { grip.setPointerCapture(e.pointerId); } catch (err) { /* old engines */ }
  document.body.classList.add('prd-sizing');
});
document.addEventListener('pointermove', function (e) {
  if (!catResize) return;
  catSizeApply(catWidthTo(catResize.from + (catResize.x - e.clientX)));
});
function catResizeEnd(e) {
  if (!catResize) return;
  var moved = Math.abs(catResize.x - e.clientX) > 2;
  var width = catWidthTo(catResize.from + (catResize.x - e.clientX));
  catResize = null;
  document.body.classList.remove('prd-sizing');
  if (moved) { catWidthKeep(width); catSizeApply(width); }
}
document.addEventListener('pointerup', catResizeEnd);
document.addEventListener('pointercancel', catResizeEnd);
document.addEventListener('dblclick', function (e) {
  if (e.target.closest && e.target.closest('[data-prdsizer]')) { e.preventDefault(); catWidthToggle(); }
});
/* ahead of the catalogue's own keys, which move its cursor */
document.addEventListener('keydown', function (e) {
  var grip = e.target.closest && e.target.closest('[data-prdsizer]');
  if (!grip) return;
  var step = e.key === 'ArrowLeft' ? CAT_WIDTH_STEP : e.key === 'ArrowRight' ? -CAT_WIDTH_STEP : 0;
  /* the catalogue's keys listen here too, and Enter there opens or closes
     the card on the cursor's row: none of them may see these */
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault(); e.stopImmediatePropagation(); catWidthToggle(); return;
  }
  if (!step) return;
  e.preventDefault(); e.stopImmediatePropagation();
  var width = catWidthTo(catWidthBounds().now + step);
  catWidthKeep(width); catSizeApply(width);
}, true);


/* ---- the catalogue kept here (D165) --------------------------------------
   The catalogue is the repository's own now, so the product card edits as
   well as reads: Edit turns the card into the form, + New product opens the
   same form empty or copied from another product, Withdraw takes a product
   out (refused while a sleeve holds it) and Restore puts it back. Every save
   is a new version with who and when, read back in the card's History. A
   file goes in through Import, which shows what it would do first.

   The form's checks are the server's in miniature (product-editor-helpers);
   a refusal the server gives still lands on the field it names. A save
   refreshes the whole repository payload, so every view - the sleeves'
   hydrated products included - reads the catalogue as it now is. */
var prd = {
  mode: null,                  /* null | 'edit' | 'new' */
  draft: null,                 /* the form's text, field by field */
  original: null,              /* the product the edit started from (or the copy's source) */
  base: null,                  /* the version the edit was opened at */
  note: '',
  shown: {},                   /* the fields whose problems are on show: touched, or a save asked */
  serverError: null,           /* { field, message } from the last refused save */
  error: null, stale: false, saving: false,
  flash: '',                   /* what the last write said, on the card */
  start: 'blank', copyOf: '',  /* a new product starts blank or copied, as a new sleeve does (D157) */
  idTyped: false,              /* the ID was typed by hand, so it stops following the name */
  history: null,               /* { productId, entries } */
  historyOpen: false, historyBusy: false,
  confirm: null,               /* 'withdraw' | { revert: n } while asking */
  leaving: false               /* a move was asked for with unsaved changes */
};

/* the import dialog, for a product file or a fee card file (D165, D166) */
var imp = null;

function prdLive() { return (repo.data && repo.data.products) || []; }
function prdWithdrawn() { return (repo.data && repo.data.withdrawnProducts) || []; }
function prdEntry(id) {
  return prdLive().filter(function (p) { return p.productId === id; })[0]
    || prdWithdrawn().filter(function (p) { return p.productId === id; })[0] || null;
}
function prdCtx(isNew) {
  var taken = {}, gone = {}, held = {}, self = prd.draft ? String(prd.draft.productId || '').trim() : '';
  prdLive().forEach(function (p) { taken[p.productId] = p.name; });
  prdWithdrawn().forEach(function (p) { gone[p.productId] = p.name; });
  /* the ISINs, CUSIPs and SEDOLs of the other live products and the codes
     of every other product, which a listing here cannot take (D207, D218,
     D220) */
  prdLive().concat(prdWithdrawn()).forEach(function (p) {
    if (p.productId === self) return;
    prdListingsOf(p).forEach(function (l) {
      ['isin', 'cusip', 'sedol', 'ric'].forEach(function (k) {
        var v = prdText(l[k]).toLowerCase();
        if (v && !p.withdrawn) held[k + ':' + v] = held[k + ':' + v] || p.name;
      });
      if (prdText(l.code)) held['code:' + prdText(l.code).toLowerCase()] = held['code:' + prdText(l.code).toLowerCase()] || p.name;
    });
  });
  return { isNew: isNew, feeGroups: (repo.data && repo.data.feeGroups) || [],
           categories: (repo.data && repo.data.categories) || [], takenIds: taken, withdrawnIds: gone, held: held };
}
function prdProblemsNow() { return prd.draft ? prdProblems(prd.draft, prdCtx(prd.mode === 'new')) : {}; }
function prdDirty() {
  if (!prd.mode || !prd.draft) return false;
  if (prd.mode === 'new') {
    return PRD_FIELDS.some(function (f) { return prdText(prd.draft[f.key]) !== ''; })
      || prd.draft.classes.length > 1 || prd.draft.listings.length > 1
      || prd.draft.classes.concat(prd.draft.listings).some(function (row) {
        return Object.keys(row).some(function (k) { return k !== 'uid' && k !== 'cls' && prdText(row[k]) !== ''; });
      })
      || !!prd.note.trim();
  }
  return prdChanges(prd.original, prd.draft).length > 0 || !!prd.note.trim();
}
function prdStamp(p) {
  if (!p) return '';
  if (p.withdrawn) {
    return 'Withdrawn ' + shortDateTime(p.withdrawnAt) + (p.withdrawnBy ? ' · ' + p.withdrawnBy : '') + ' · version ' + p.revision;
  }
  return 'Last edited ' + shortDateTime(p.lastEditedAt) + (p.lastEditedBy ? ' · ' + prdWho(p.lastEditedBy) : '')
    + ' · version ' + p.revision;
}
function prdWho(name) { return name === 'seed' ? 'loaded from the product file' : name; }

/* the sleeves a product is in, and the implementation types they are under */
function prdReach(productId) {
  var uses = usedIn(productId), types = [];
  uses.forEach(function (u) { (u.variants || [u.variant]).forEach(function (v) { if (types.indexOf(v) === -1) types.push(v); }); });
  return { sleeves: uses.length, types: types.length };
}

function prdStartEdit(id) {
  var p = prdEntry(id); if (!p || p.withdrawn) return;
  prd.mode = 'edit'; prd.original = p; prd.draft = prdDraftFrom(p); prd.base = p.revision;
  prd.note = ''; prd.shown = {}; prd.serverError = null; prd.error = null; prd.stale = false;
  prd.flash = ''; prd.confirm = null; prd.leaving = false;
  cat.detail = id; cat.compare = false;
  render();
  prdFocus('#prdF-name');
}
function prdStartNew() {
  prd.mode = 'new'; prd.original = null; prd.draft = prdDraftFrom(null); prd.base = null;
  prd.note = ''; prd.shown = {}; prd.serverError = null; prd.error = null; prd.stale = false;
  prd.flash = ''; prd.start = 'blank'; prd.copyOf = ''; prd.idTyped = false; prd.confirm = null; prd.leaving = false;
  cat.detail = null; cat.compare = false;
  render();
  prdFocus('#prdF-name');
}
function prdUseCopy(id) {
  var p = prdEntry(id);
  prd.copyOf = id || '';
  var keep = { productId: prd.idTyped ? prd.draft.productId : '', name: prd.draft.name };
  prd.draft = prdDraftFrom(p || null);
  prd.draft.productId = keep.productId; prd.draft.name = keep.name;
  /* its ISINs, CUSIPs, SEDOLs and codes are the copied product's own (D207,
     D218, D220) */
  if (p) {
    prd.draft.listings.forEach(function (l) { l.cusip = ''; l.sedol = ''; l.ric = ''; l.code = ''; });
    prd.draft.classes.forEach(function (c) { c.isin = ''; c.className = ''; });
  }
  if (!prd.idTyped) prd.draft.productId = prdSlug(keep.name);
  prd.original = null;
}
function prdStop() {
  prd.mode = null; prd.draft = null; prd.original = null; prd.base = null; prd.note = '';
  prd.shown = {}; prd.serverError = null; prd.error = null; prd.stale = false; prd.confirm = null; prd.leaving = false;
}
function prdCancel() {
  var was = prd.mode, id = prd.draft && prd.draft.productId;
  prdStop();
  render();
  if (was === 'edit' && id) prdFocus('[data-prd="edit"]'); else prdFocus('[data-prd="new"]');
}
function prdFocus(selector) {
  window.setTimeout(function () {
    var el = document.querySelector('#repoDialog ' + selector);
    if (el && el.focus) el.focus();
  }, 0);
}

/* the payload of the repository again, after a write: the catalogue, the
   sleeves that hydrate its products, the vocabulary and the fee groups */
async function prdRefreshData() {
  try {
    var r = await api('GET', '/scenario/repository');
    if (r && r.ok) { repo.data = r.body; forgetJoins(); }
  } catch (err) { /* the write landed; the next read catches up */ }
}

async function prdPost(method, path, body, after) {
  prd.saving = true; prd.error = null; prd.stale = false; prd.serverError = null; render();
  try {
    var r = await api(method, path, body);
    if (!r) return false;
    if (!r.ok) {
      prd.stale = r.status === 409;
      var field = prd.draft && r.body.field ? prdBoxOf(prd.draft, r.body.field) : '';
      if (field && prdGetDraft(prd.draft, field) !== undefined) {
        prd.serverError = { field: field, message: r.body.error };
        prd.shown[field] = true;
      } else {
        prd.error = r.body.error || ('Could not save (' + r.status + ')');
      }
      return false;
    }
    await prdRefreshData();
    if (after) after(r.body);
    return true;
  } catch (err) { prd.error = err.message; return false; }
  finally {
    prd.saving = false; render();
  }
}

async function prdSave() {
  var probs = prdProblemsNow();
  prdBoxFields(prd.draft).forEach(function (f) { prd.shown[f.key] = true; });
  if (Object.keys(probs).length) { render(); prdFocusFirstProblem(probs); return; }
  var payload = prdPayload(prd.draft);
  if (prd.mode === 'new') {
    await prdPost('POST', '/scenario/repository/products', { product: payload, note: prd.note }, function (body) {
      var made = body.product;
      prdStop();
      cat.detail = made.productId; cat.cursor = made.productId;
      cat.filters = {}; cat.where = {}; cat.query = '';
      prd.flash = 'Added to the catalogue · version 1';
      prdHistoryForget();
    });
  } else {
    await prdPost('PUT', '/scenario/repository/products',
      { productId: prd.draft.productId, product: payload, note: prd.note, base: prd.base }, function (body) {
        prdStop();
        prd.flash = 'Saved · version ' + body.product.revision;
        prdHistoryForget();
      });
  }
}
function prdFocusFirstProblem(probs) {
  var first = prdBoxFields(prd.draft).filter(function (f) { return probs[f.key] && document.getElementById('prdF-' + f.key); })[0];
  if (first) prdFocus('#prdF-' + first.key);
  else {
    /* a class's own problem, or the listings': the class's first box */
    var cls = Object.keys(probs).map(function (k) { return /^class(\d+)$/.exec(k); }).filter(Boolean)[0];
    if (cls) prdFocus('[data-prdcls="' + cls[1] + '"] input, [data-prdcls="' + cls[1] + '"] select');
    else if (probs.listings) prdFocus('[data-prd="clsadd"]');
  }
}
async function prdWithdraw(id) {
  var p = prdEntry(id); if (!p) return;
  prd.confirm = null;
  await prdPost('POST', '/scenario/repository/products/withdraw', { productId: id, note: prd.note, base: p.revision },
    function () {
      cat.importSaid = p.name + ' withdrawn: it is under Withdrawn, and can be restored.';
      cat.detail = null; prd.note = ''; prdHistoryForget();
    });
}
async function prdRestore(id) {
  var p = prdEntry(id); if (!p) return;
  await prdPost('POST', '/scenario/repository/products/restore', { productId: id, note: prd.note }, function () {
    prd.flash = p.name + ' is back in the catalogue.';
    cat.withdrawn = false; forgetJoins(); cat.detail = id; prd.note = ''; prdHistoryForget();
  });
}
async function prdRevert(id, revision) {
  var p = prdEntry(id); if (!p) return;
  prd.confirm = null;
  await prdPost('POST', '/scenario/repository/products/revert',
    { productId: id, revision: revision, note: prd.note, base: p.revision }, function (body) {
      prd.flash = 'Version ' + revision + ' put back as version ' + body.product.revision;
      prd.note = ''; prdHistoryForget();
      loadProductHistory(id);
    });
}

function prdHistoryForget() { prd.history = null; }
async function loadProductHistory(id) {
  prd.historyBusy = true; render();
  try {
    var r = await api('GET', '/scenario/repository/products/history?productId=' + encodeURIComponent(id));
    if (r && r.ok) prd.history = { productId: id, entries: r.body.history || [] };
  } catch (err) { /* the card still reads without it */ }
  prd.historyBusy = false;
  if (repo.open && repo.view === 'catalogue') render();
}

/* ---- rendering: the card ---- */
function prdHistoryHtml(p) {
  var open = prd.historyOpen && prd.history && prd.history.productId === p.productId;
  var head = '<div class="prd-hh"><span class="h">History</span>'
    + '<button type="button" class="cat-link" data-prd="history" aria-expanded="' + !!open + '">'
    + (prd.historyOpen ? 'Hide' : 'Show every version') + '</button></div>';
  if (!prd.historyOpen) return '<div class="prd-hist">' + head + '</div>';
  if (!open) return '<div class="prd-hist">' + head + '<p class="repo-loading">' + (prd.historyBusy ? 'Reading…' : '') + '</p></div>';
  return '<div class="prd-hist">' + head + '<ol class="fund-hist prd-hist-l">' + prd.history.entries.map(function (h) {
    var canRestore = !h.current && !p.withdrawn && h.action !== 'withdrawn' && h.action !== 'restored';
    var asking = prd.confirm && prd.confirm.revert === h.revision;
    return '<li><div class="fund-hist-h"><b>v' + h.revision + '</b> <span class="act">' + esc(PRD_ACTION_WORDS[h.action] || h.action) + '</span>'
      + (h.current ? ' <span class="now">in force</span>' : '')
      + (canRestore ? '<button type="button" class="cat-link" data-prd="askrevert" data-rev="' + h.revision + '"'
          + (prd.saving || prd.mode ? ' disabled' : '') + '>Restore this version</button>' : '')
      + '</div>'
      + (h.changeWords && h.changeWords.length
          ? '<ul class="rev-changes prd-hist-c">' + h.changeWords.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>'
          : h.action === 'seeded' ? '<div class="fund-hist-w">Loaded from ' + esc(h.source || 'the product file') + '</div>' : '')
      + (h.source && h.action === 'imported' ? '<div class="fund-hist-w">From ' + esc(h.source) + '</div>' : '')
      + (h.note ? '<div class="fund-hist-n">“' + esc(h.note) + '”</div>' : '')
      + '<div class="fund-hist-by">' + esc(prdWho(h.actor) || 'unknown') + ' · ' + esc(shortDateTime(h.at)) + '</div>'
      + (asking ? '<div class="prd-ask" role="alertdialog" aria-label="Restore version ' + h.revision + '">'
          + '<p>Put version ' + h.revision + '’s values back? It becomes a new version; nothing is rewound.</p>'
          + '<button type="button" class="btn btn-primary" data-prd="revert" data-rev="' + h.revision + '">Restore version ' + h.revision + '</button>'
          + '<button type="button" class="btn" data-prd="unask">Cancel</button></div>' : '')
      + '</li>';
  }).join('') + '</ol></div>';
}
var PRD_ACTION_WORDS = {
  seeded: 'loaded', created: 'added', updated: 'edited', imported: 'imported', withdrawn: 'withdrawn',
  restored: 'restored', reverted: 'an earlier version put back'
};

/* The card (D218): laid out as a fund's factsheet - the product's facts in
   a strip, a table of its share classes and a table of their listings under
   it, two flat tables - or, for any vehicle that makes it a separate
   account, the same strip over a table of its mandate codes. A row of
   either table is dragged by its grip, or moved by its arrows, and the
   order is saved as it moves (D214): a proposal holds the first listing of
   the first class. A listing a search matched is marked. */
function prdViewHtml(row) {
  var p = row.p, uses = usedIn(p.productId), sma = prdIsSma(p);
  var all = prdListingsOf(p), bench = prdSharedBenchmark(all);
  var kind = sma ? 'SMA card' : (prdVehicle(p.vehicle) || 'Mutual Fund') + ' card';
  var list = uses.map(function (u) {
    return '<div class="r"><b>' + esc(u.name) + ' · ' + money2(u.weight * 100) + '%</b>'
      + '<small>' + esc(u.variant) + ' · ' + esc(u.category) + '</small>'
      + '<button type="button" class="cat-link" data-catopen="' + u.id + '">Open in repository →</button></div>';
  }).join('') || '<div class="r none">Not in any sleeve yet.' + (p.withdrawn ? '' : ' <button type="button" class="cat-link" data-prd="place">Add to a sleeve →</button>') + '</div>';
  var asking = prd.confirm === 'withdraw';
  var acts;
  if (p.withdrawn) {
    acts = '<button type="button" class="btn btn-primary" data-prd="restore"' + (prd.saving ? ' disabled' : '') + '>Restore to the catalogue</button>';
  } else {
    acts = '<button type="button" class="btn btn-primary" data-prd="edit"' + (prd.saving ? ' disabled' : '') + '>Edit</button>'
      + '<button type="button" class="btn" data-catpin="' + esc(p.productId) + '">' + (catPinProducts(cat.pins).indexOf(p.productId) !== -1 ? 'Unpin' : 'Pin to compare') + '</button>'
      + '<button type="button" class="btn btn-ghost prd-wd" data-prd="askwithdraw"' + (prd.saving ? ' disabled' : '') + '>Withdraw</button>';
  }
  var fact = function (label, html) { return '<div><small>' + label + '</small><b>' + html + '</b></div>'; };
  var none = '<span class="prd-none">None yet</span>';
  return '<div class="cat-detail lst' + catSizeClass(catWidth) + '"' + catSizeStyle(catWidth) + ' role="region" aria-label="' + esc(p.name) + '">'
    + '<button type="button" class="dlg-close" data-catdetailclose aria-label="Close">×</button>'
    + '<span class="eyeb">' + (p.withdrawn ? 'Withdrawn product' : 'Product')
    + ' <span class="prd-kind ' + (sma ? 's' : 'f') + '">' + kind + '</span></span>'
    + '<h4>' + esc(p.name) + '</h4>'
    + '<span class="tk">' + esc(p.productId) + '</span>'
    + '<span class="cat-stamp' + (p.withdrawn ? ' gone' : '') + '">' + esc(prdStamp(p)) + '</span>'
    + (prd.flash ? '<p class="prd-flash" role="status">' + esc(prd.flash) + '</p>' : '')
    + '<div class="prd-kf">'
    + fact('Provider', p.provider ? esc(p.provider) : none)
    + fact('Category', esc(p.category || '—'))
    + fact('Asset class', esc(p.assetClass || '—'))
    + fact('Vehicle', esc(p.vehicle) + ' · ' + esc(p.style))
    + prdFeeGroupFact(p, fact)
    + fact('Source', esc(p.source))
    + fact('Liquidity', '<span class="liq' + liqClass(p.liquidity) + '">' + esc(p.liquidity) + '</span>')
    + (bench === null ? '' : fact('Benchmark', bench ? esc(bench) : none))
    + '</div>'
    + (sma ? prdMandatesHtml(p, row, bench === null) : prdClassesHtml(p, row, bench === null) + prdPlacesHtml(p, row))
    + prdHeldHtml(p)
    + prdQuestionHtml(p)
    + '<dl class="cat-dl">'
    + '<dt>Offered in</dt><dd>' + (row.books.length ? esc(row.books.join(', ')) : '—') + '</dd>'
    + '<dt>Added</dt><dd>' + esc(shortDate(p.createdAt)) + (p.createdBy ? ' · ' + esc(prdWho(p.createdBy)) : '') + '</dd></dl>'
    + '<div class="cat-usedin"><div class="h">Used in · ' + uses.length + ' sleeve' + (uses.length === 1 ? '' : 's') + '</div>' + list + '</div>'
    + prdHistoryHtml(p)
    + (asking ? '<div class="prd-ask" role="alertdialog" aria-label="Withdraw ' + esc(p.name) + '">'
        + (uses.length
            ? '<p>' + esc(p.name) + ' is in ' + uses.length + ' sleeve' + (uses.length === 1 ? '' : 's')
              + '. A product a sleeve holds cannot be withdrawn: take it out of ' + (uses.length === 1 ? 'that sleeve' : 'them') + ' first.</p>'
              + '<button type="button" class="btn" data-prd="unask">Close</button>'
            : '<p>Take ' + esc(p.name) + ' out of the catalogue? It keeps its history, shows under Withdrawn, and can be restored.</p>'
              + '<label class="prd-note-l" for="prdNote">Note <small>optional</small></label>'
              + '<input id="prdNote" class="prd-note" type="text" maxlength="' + PRD_MAX.note + '" autocomplete="off" value="' + esc(prd.note) + '" placeholder="Why it is leaving">'
              + '<button type="button" class="btn btn-danger" data-prd="withdraw"' + (prd.saving ? ' disabled' : '') + '>' + (prd.saving ? 'Withdrawing…' : 'Withdraw') + '</button>'
              + '<button type="button" class="btn" data-prd="unask">Cancel</button>')
        + '</div>' : '')
    + (prd.error ? '<p class="md-err" role="alert">' + esc(prd.error) + '</p>' : '')
    + '<div class="acts">' + acts + '</div>'
    + '</div>';
}
/* the benchmark every listing names, '' for none, or null where they differ:
   then it is a column of the table, not a fact of the strip (D218) */
function prdSharedBenchmark(all) {
  var b = prdText(all[0] && all[0].benchmark);
  return all.every(function (l) { return prdText(l.benchmark) === b; }) ? b : null;
}
/* the grip and the arrows of a card's row, or its place where it cannot
   move: *grip* the grip's data, *act* and *data* the arrows', *name* what
   they say */
function prdCardMoveHtml(p, grip, act, data, at, count, name) {
  var busy = prd.saving ? ' disabled' : '';
  if (p.withdrawn || p.cardOnly || count < 2) return '<td class="mv"><span class="prd-ord">' + (at + 1) + '</span></td>';
  return '<td class="mv"><span class="repo-mv"><span class="repo-grip" draggable="' + (prd.saving ? 'false' : 'true') + '" ' + grip + ' title="Drag to move" aria-hidden="true">⋮⋮</span>'
    + '<button type="button" class="repo-mb" data-prd="' + act + '" ' + data + ' data-by="-1"' + (at ? busy : ' disabled') + ' aria-label="Move ' + esc(name) + ' up">↑</button>'
    + '<button type="button" class="repo-mb" data-prd="' + act + '" ' + data + ' data-by="1"' + (at < count - 1 ? busy : ' disabled') + ' aria-label="Move ' + esc(name) + ' down">↓</button></span></td>';
}
/* a table of the card: its heading, its columns and its rows */
function prdCardTableHtml(title, note, cols, rows) {
  return '<div class="prd-lst-v"><div class="h">' + title + ' <small>' + note + '</small></div>'
    + '<div class="prd-lst-tw"><table class="prd-lst-t"><thead><tr>'
    + '<th scope="col" class="mv"><span class="sr-only">Order</span></th>'
    + cols.map(function (c) { return '<th scope="col"' + (c[2] ? ' class="' + c[2] + '"' : '') + '>' + c[0] + '</th>'; }).join('')
    + '</tr></thead><tbody>' + rows + '</tbody></table></div></div>';
}
function prdBenchCell(l) {
  return l.benchmark ? '<span class="prd-bm" title="' + esc(l.benchmark) + '">' + esc(l.benchmark) + '</span>' : '<span class="prd-none">none</span>';
}
/* the card's share classes (D218): a row each in their order, the first
   held. The class letter is a Mutual Fund's, Index Fund's, LP's or Ltd's,
   Replication an ETF's or an Index Fund's (D232) - or
   either where a class says one - and Benchmark a column only where the
   classes name different ones. */
function prdClassesHtml(p, row, benchCol) {
  var all = prdListingsOf(p), classes = prdClassesOf(all, false);
  var some = function (k) { return classes.some(function (g) { return !!prdText(g.first[k]); }); };
  var etf = prdIsTracker(p), mf = prdHasLetters(p);
  var hit = row.matched ? row.listing : null;
  var cols = [
    some('className') ? ['Name', function (l) { return l.className ? '<span class="prd-mn">' + esc(l.className) + '</span>' : '<span class="prd-none">—</span>'; }] : null,
    (mf || some('shareClass')) ? ['Class', function (l) { return esc(l.shareClass || '—'); }, 'cd'] : null,
    ['ISIN', function (l) { return l.isin ? '<span class="prd-cd">' + esc(l.isin) + '</span>' : '<span class="prd-none">—</span>'; }],
    ['Income', function (l) { return esc(PRD_INCOME_SHORT[l.income] || l.income || '—'); }],
    ['Hedging', function (l) { return esc(catHedging(l) || '—'); }],
    ['Ccy', function (l) { return esc(l.classCurrency || '—'); }],
    ['Exp.', function (l) { return esc(l.exposureCurrency || '—'); }],
    ['Dom.', function (l) { return esc(l.domicile || '—'); }],
    ['UCITS', function (l) { return esc(l.ucits || '—'); }],
    (etf || some('replication')) ? ['Replication', function (l) { return esc(l.replication || '—'); }] : null,
    ['UK rep.', function (l) { return esc(l.ukReporting || '—'); }],
    ['TER', function (l) { return catFigure(l.productCost, 2); }, 'num'],
    ['Yield', function (l) { return catFigure(l.distributionYield, 2); }, 'num'],
    ['Min', function (l, ci) {
      return esc(catMoney(l.minimumInvestment)) + (ci === 0 && row.tooBig ? ' <span class="flag">above mandate</span>' : '');
    }, 'num'],
    benchCol ? ['Benchmark', prdBenchCell] : null
  ].filter(Boolean);
  var rows = classes.map(function (g, ci) {
    var name = prdClassName(g.first, ci), mine = g.at.map(function (i) { return all[i]; });
    return '<tr data-prdkrow="' + ci + '" class="' + (ci === 0 ? 'held' : '') + (hit && mine.indexOf(hit) !== -1 ? ' inview' : '') + '">'
      + prdCardMoveHtml(p, 'data-prdkgrip="' + ci + '"', 'clsmove', 'data-i="' + ci + '"', ci, classes.length, name)
      + cols.map(function (c, k) {
          return '<td' + (c[2] ? ' class="' + c[2] + '"' : '') + '>' + c[1](g.first, ci) + (k === 0 && ci === 0 ? '<span class="prd-main">first</span>' : '') + '</td>';
        }).join('')
      + '</tr>';
  }).join('');
  return prdCardTableHtml('Share classes · ' + classes.length, classes.length > 1 ? 'in order: of those that qualify, a proposal holds the first' : 'the one a proposal holds',
                          cols, rows);
}
/* the card's listings (D218): a row each, by class in the classes' order
   and in their own within it, the first of the first class held. Where no
   listing names an exchange, a CUSIP or a SEDOL, they are the currencies
   each class is dealt in with the fund: Dealing. A listing moves within
   its class. */
function prdPlacesHtml(p, row) {
  var all = prdListingsOf(p), classes = prdClassesOf(all, false);
  var listed = all.some(function (l) { return prdText(l.exchange) || prdText(l.cusip) || prdText(l.sedol) || prdText(l.ric); });
  var some = function (k) { return all.some(function (l) { return !!prdText(l[k]); }); };
  var cd = function (k) { return function (l) { return '<span class="prd-cd">' + esc(l[k] || '—') + '</span>'; }; };
  var hit = row.matched ? row.listing : null;
  /* the exchange's country, the RIC and the mandate code where a listing
     gives one (D225) */
  var cols = (listed
    ? [['Share class', null], ['Exchange', function (l) { return esc(l.exchange || '—'); }],
       some('exchangeCountry') ? ['Country', function (l) { return esc(l.exchangeCountry || '—'); }] : null,
       some('ric') ? ['RIC', cd('ric')] : null,
       ['CUSIP', cd('cusip')],
       ['SEDOL', cd('sedol')],
       ['Issue', function (l) { return esc(l.issueCurrency || '—'); }]]
    : [['Share class', null], ['Dealt in', function (l) { return esc(l.issueCurrency || '—'); }]])
    .concat([some('code') ? ['Code', cd('code')] : null]).filter(Boolean);
  var rows = '';
  classes.forEach(function (g, ci) {
    var name = prdClassName(g.first, ci);
    g.at.forEach(function (i, k) {
      var l = all[i], held = ci === 0 && k === 0, label = prdListingLabel(l, all);
      rows += '<tr data-prdcrow="' + ci + ':' + k + '" class="' + (held ? 'held' : '') + (l === hit ? ' inview' : '') + (k === 0 && ci ? ' cls1' : '') + '">'
        + prdCardMoveHtml(p, 'data-prdcgrip="' + ci + ':' + k + '"', 'cardmove', 'data-c="' + ci + '" data-i="' + k + '"',
                          k, g.at.length, label)
        + cols.map(function (c, n) {
            if (n === 0) return '<td class="prd-cn">' + esc(name) + '</td>';
            return '<td>' + c[1](l) + (n === 1 && held ? '<span class="prd-main">first</span>' : '') + '</td>';
          }).join('')
        + '</tr>';
    });
  });
  return prdCardTableHtml((listed ? 'Listings · ' : 'Dealing · ') + all.length,
    listed ? 'an exchange, a RIC, a CUSIP, a SEDOL and an issue currency each; the first of the first class is held'
           : 'each class is dealt with the fund in a currency; the first of the first class is held',
    cols, rows);
}
/* a product's fee group among a card's facts (D263): its one, or the
   several an SMA's mandates name, each mandate's in the table below */
function prdFeeGroupFact(p, fact) {
  var groups = prdFeeGroups(p);
  return fact(groups.length > 1 ? 'Fee groups' : 'Fee group', esc(groups.join(', ') || '—'));
}
/* an SMA's mandates (D197, D218, D222): one table, a row each in their
   order, the first held. Hedging, the proportion hedged and ISG's tick
   (D224), is a column where a mandate gives it, Benchmark only where
   the codes name different ones, and each mandate's fee group always (D263). */
function prdMandatesHtml(p, row, benchCol) {
  var all = prdListingsOf(p);
  var some = function (k) { return all.some(function (l) { return !!prdText(l[k]); }); };
  var hit = row.matched ? row.listing : null;
  var cols = [
    ['Code', function (l) { return l.code ? '<b class="prd-cd">' + esc(l.code) + '</b>' : '<span class="prd-none">none yet</span>'; }],
    /* each mandate's own name, or the strategy's where it has none (D222) */
    ['Name', function (l) {
      return l.className ? '<span class="prd-mn">' + esc(l.className) + '</span>'
        : '<span class="prd-none" title="No name of its own: it goes by the strategy\u2019s">' + esc(p.name) + '</span>';
    }],
    ['Issue', function (l) { return esc(l.issueCurrency || '—'); }],
    /* a mandate's own asset class, where the mandates differ (D230) */
    all.some(function (l) { return prdText(l.assetClass) !== prdText(all[0].assetClass); })
      ? ['Asset class', function (l) { return esc(l.assetClass || p.assetClass || '—'); }] : null,
    all.some(function (l) { return !!catHedging(l); }) ? ['Hedging', function (l) { return esc(catHedging(l) || '—'); }] : null,
    some('income') ? ['Income', function (l) { return esc(PRD_INCOME_SHORT[l.income] || l.income || '—'); }] : null,
    ['Exposure', function (l) { return esc(l.exposureCurrency || '—'); }],
    ['TER', function (l) { return catFigure(l.productCost, 2); }, 'num'],
    ['Yield', function (l) { return catFigure(l.distributionYield, 2); }, 'num'],
    ['Min', function (l, i) { return esc(catMoney(l.minimumInvestment)) + (i === 0 && row.tooBig ? ' <span class="flag">above mandate</span>' : ''); }, 'num'],
    /* the fee group each mandate is priced by (D263) */
    ['Fee group', function (l) { return esc(prdText(l.feeGroup) || p.feeGroup || '—'); }, 'fg'],
    benchCol ? ['Benchmark', prdBenchCell] : null
  ].filter(Boolean);
  var rows = all.map(function (l, i) {
    var name = prdListingLabel(l, all);
    /* on a sleeve's look at the card (D233) the held mandate is by base currency: no row is marked */
    var first = i === 0 && !p.cardOnly;
    return '<tr data-prdkrow="' + i + '" class="' + (first ? 'held' : '') + (l === hit ? ' inview' : '') + '">'
      + prdCardMoveHtml(p, 'data-prdkgrip="' + i + '"', 'clsmove', 'data-i="' + i + '"', i, all.length, name)
      + cols.map(function (c, k) {
          return '<td' + (c[2] ? ' class="' + c[2] + '"' : '') + '>' + c[1](l, i) + (k === 0 && first ? '<span class="prd-main">first</span>' : '') + '</td>';
        }).join('')
      + '</tr>';
  }).join('');
  return prdCardTableHtml('Mandates · ' + all.length, (all.length > 1 ? 'in order: of those that qualify, a proposal holds the first' : 'the one a proposal holds'),
    cols, rows);
}
/* what a proposal holds, under the tables (D214, D218) */
function prdHeldHtml(p) {
  var all = prdListingsOf(p), sma = prdIsSma(p);
  var several = all.length > 1, movable = several && !p.withdrawn;
  if (!several) return '<p class="prd-held">A proposal holds <b>' + esc(prdListingLabel(all[0], all)) + '</b>.</p>';
  /* the answer under its condition comes first, where it has one (D264) */
  var asked = qstFor(p.productId);
  return '<p class="prd-held">'
    + (asked && asked.active ? 'The answer to its condition says which ' + (sma ? 'mandate code' : 'share class')
        + ' a proposal holds. Among that one\u2019s rows: ' : '')
    + prdHeldRuleText(p)
    + (movable ? ' Drag a row by its grip, or move it with its arrows, to change the order: it is saved as it moves.' : '') + '</p>';
}
/* the card's listings put in a new order (D214), saved as a new version;
   *order* their places now, in the order wanted, *focusAt* the control to
   go back to */
async function prdReorder(id, order, focusAt) {
  var p = prdEntry(id); if (!p || prd.saving || !order) return;
  await prdPost('POST', '/scenario/repository/products/order', { productId: id, order: order, base: p.revision },
    function (body) {
      var now = prdListingsOf(body.product);
      prd.flash = 'Order saved · version ' + body.product.revision + '.';
      prdHistoryForget();
      if (prd.historyOpen) loadProductHistory(id);
    });
  if (focusAt) prdFocus(focusAt);
}

/* ---- rendering: the form ---- */
function prdFieldHtml(f, d, probs) {
  var id = 'prdF-' + f.key;
  var server = prd.serverError && prd.serverError.field === f.key ? prd.serverError.message : '';
  var err = server || (prd.shown[f.key] ? probs[f.key] || '' : '');
  var label = '<label for="' + id + '">' + esc(f.label) + (f.unit ? ' <small>' + f.unit + '</small>' : '')
    + (f.optional ? ' <small>optional</small>' : '') + '</label>';
  var invalid = err ? ' aria-invalid="true" aria-describedby="prdE-' + f.key + '"' : '';
  var input, hint = '';
  if (f.key === 'productId' && prd.mode === 'edit') {
    input = '<span class="prd-locked" id="' + id + '">' + esc(d.productId) + '</span>';
    hint = '<small class="prd-hint">Fixed: sleeves refer to the product by its ID.</small>';
  } else if (f.kind === 'category') {
    /* the library's categories (D178); one the library no longer has stays
       offered while the product holds it, so opening the form changes nothing */
    var cats = ((repo.data && repo.data.categories) || []).slice();
    if (d[f.key] && cats.indexOf(d[f.key]) === -1) cats.push(d[f.key]);
    input = '<select id="' + id + '" data-prdf="' + f.key + '"' + invalid + '>'
      + '<option value=""' + (d[f.key] ? '' : ' selected') + '>None</option>'
      + cats.map(function (c) { return '<option value="' + esc(c) + '"' + (d[f.key] === c ? ' selected' : '') + '>' + esc(c) + '</option>'; }).join('')
      + '</select>';
    hint = '<small class="prd-hint">The band the catalogue shows it under.</small>';
  } else if (f.kind === 'group') {
    var groups = (repo.data && repo.data.feeGroups) || [];
    input = '<select id="' + id + '" data-prdf="' + f.key + '"' + invalid + '>'
      + '<option value=""' + (d[f.key] ? '' : ' selected') + '>Choose…</option>'
      + groups.map(function (g) { return '<option value="' + esc(g) + '"' + (d[f.key] === g ? ' selected' : '') + '>' + esc(g) + '</option>'; }).join('')
      + '</select>';
  } else if (f.kind === 'vehicle') {
    /* one of PRD_VEHICLES (D218, D232): the vehicle picks the card */
    var vehicles = PRD_VEHICLES.slice();
    if (d[f.key] && vehicles.indexOf(d[f.key]) === -1) vehicles.push(d[f.key]);
    input = '<select id="' + id + '" data-prdf="' + f.key + '"' + invalid + '>'
      + '<option value=""' + (d[f.key] ? '' : ' selected') + '>Choose…</option>'
      + vehicles.map(function (v) { return '<option value="' + esc(v) + '"' + (d[f.key] === v ? ' selected' : '') + '>' + esc(v) + '</option>'; }).join('')
      + '</select>';
    hint = '<small class="prd-hint">An SMA is listed under its mandate codes; an ETF’s classes have no letters. An Index Fund tracks an index without trading on an exchange.</small>';
  } else {
    /* the words in use, offered as you type */
    var words = f.kind === 'word' ? ((repo.data.productVocabulary || {})[f.key] || []) : null;
    input = '<input id="' + id + '" type="text" data-prdf="' + f.key + '" autocomplete="off" spellcheck="false"'
      + ' value="' + esc(d[f.key]) + '"' + invalid
      + (words ? ' list="prdL-' + f.key + '"' : '')
      + (f.key === 'productId' ? ' placeholder="Suggested from the name"' : '') + '>'
      + (words ? '<datalist id="prdL-' + f.key + '">' + words.map(function (w) { return '<option value="' + esc(w) + '">'; }).join('') + '</datalist>' : '');
    if (f.kind === 'word') hint = '<small class="prd-hint" id="prdH-' + f.key + '">' + prdNewWordHint(f.key) + '</small>';
  }
  return '<div class="prd-f' + (f.wide ? ' wide' : '') + '">' + label + input + hint
    + '<p class="prd-err" id="prdE-' + f.key + '" role="status">' + esc(err) + '</p></div>';
}
/* the words the class and listing boxes offer as you type (D207, D218):
   one list each */
function prdBoxLists() {
  var vocab = (repo.data && repo.data.productVocabulary) || {};
  var issue = PRD_CURRENCIES.concat((vocab.issueCurrency || []).filter(function (c) { return PRD_CURRENCIES.indexOf(c) === -1; }));
  return [['exposureCurrency', vocab.exposureCurrency || []], ['benchmark', vocab.benchmark || []], ['issueCurrency', issue],
          ['classCurrency', PRD_CURRENCIES.concat((vocab.classCurrency || []).filter(function (c) { return PRD_CURRENCIES.indexOf(c) === -1; }))],
          ['domicile', vocab.domicile || []], ['exchange', vocab.exchange || []]].map(function (l) {
    return '<datalist id="prdL-' + l[0] + '">' + l[1].map(function (w) { return '<option value="' + esc(w) + '">'; }).join('') + '</datalist>';
  }).join('');
}
var PRD_PICKS = { income: PRD_INCOMES, replication: PRD_REPLICATIONS, uk: PRD_UK };
var PRD_LISTED = { exposureCurrency: 1, benchmark: 1, issueCurrency: 1, classCurrency: 1, domicile: 1, exchange: 1 };
/* one box of a class or a listing (D218): its label, the box, its problem.
   *bare* boxes sit in a row under the columns' heads, so name themselves. */
function prdBoxHtml(d, key, f, value, probs, cls, bare) {
  var server = prd.serverError && prd.serverError.field === key ? prd.serverError.message : '';
  var err = server || (prd.shown[key] ? probs[key] || '' : '');
  var invalid = err ? ' aria-invalid="true" aria-describedby="prdE-' + key + '"' : '';
  var named = bare ? ' aria-label="' + esc(bare) + '"' : '';
  var input;
  if (f.kind === 'tick') {
    /* a tick (D224): Yes when ticked */
    return '<div class="prd-f prd-tick' + (cls ? ' ' + cls : '') + '">'
      + (bare ? '' : '<label for="prdF-' + key + '">' + esc(f.label) + '</label>')
      + '<input id="prdF-' + key + '" type="checkbox" data-prdf="' + key + '"' + (prdText(value) === 'Yes' ? ' checked' : '')
      + invalid + (bare ? named : ' title="ISG\u2019s hedged version"') + '>'
      + '<p class="prd-err" id="prdE-' + key + '" role="status">' + esc(err) + '</p></div>';
  }
  if (f.kind === 'group') {
    /* the fee card's groups (D263); one the card no longer has stays
       offered while the mandate names it, so its problem can be read */
    var groups = ((repo.data && repo.data.feeGroups) || []).slice();
    if (value && groups.indexOf(value) === -1) groups.push(value);
    input = '<select id="prdF-' + key + '" data-prdf="' + key + '"' + invalid + named + '>'
      + '<option value=""' + (value ? '' : ' selected') + '>Choose…</option>'
      + groups.map(function (g) { return '<option value="' + esc(g) + '"' + (value === g ? ' selected' : '') + '>' + esc(g) + '</option>'; }).join('')
      + '</select>';
  } else if (PRD_PICKS[f.kind]) {
    var options = PRD_PICKS[f.kind].slice();
    if (value && options.indexOf(value) === -1) options.push(value);
    input = '<select id="prdF-' + key + '" data-prdf="' + key + '"' + invalid + named + '>'
      + '<option value=""' + (value ? '' : ' selected') + '>Not stated</option>'
      + options.map(function (o) { return '<option value="' + esc(o) + '"' + (value === o ? ' selected' : '') + '>' + esc(o) + '</option>'; }).join('')
      + '</select>';
  } else {
    input = '<input id="prdF-' + key + '" type="text" data-prdf="' + key + '" autocomplete="off" spellcheck="false"'
      + ' value="' + esc(value) + '"' + invalid + named + (PRD_LISTED[f.key] ? ' list="prdL-' + f.key + '"' : '')
      + (PRD_FIGURES[f.key] || f.kind === 'hedge' ? ' inputmode="decimal"' : '')
      + (f.optional ? ' placeholder="' + (f.key === 'classCurrency' ? 'USD' : f.key === 'domicile' ? 'Ireland' : f.key === 'assetClass' ? (prdText(d.assetClass) || 'The strategy\u2019s') : f.key === 'isin' ? 'IE00B4L5Y983' : 'None') + '"' : '') + '>';
  }
  return '<div class="prd-f' + (cls ? ' ' + cls : '') + '">'
    + (bare ? '' : '<label for="prdF-' + key + '">' + esc(f.label) + (f.unit ? ' <small>' + f.unit + '</small>' : '') + '</label>')
    + input + '<p class="prd-err" id="prdE-' + key + '" role="status">' + esc(err) + '</p></div>';
}
/* which listing a proposal holds, as the draft stands: the rules for its
   category, the first of those that qualify (D239) */
function prdHeldText(d) {
  var rows = (prdPayload(d).listings || []);
  if (rows.length < 2) return '';
  return prdHeldRuleText(Object.assign({}, d, { listings: rows }));
}
/* the rule a proposal holds *p*'s class or mandate by, on a line of its
   own category (D239), in words */
function prdHeldRuleText(p) {
  var words = typeof App !== 'undefined' && App.heldRuleWords ? App.heldRuleWords(p, p.category) : '';
  var sma = prdIsSma(p), what = sma ? 'mandate' : 'listing';
  return (words ? 'On a ' + (p.category ? p.category + ' line' : 'line') + ' a proposal holds ' + words + '; where none does, the first ' + what + '.'
      : 'A proposal holds the first ' + what + '.')
    + ' Of several that qualify, the first in this order. In another category\u2019s sleeve, that category\u2019s rule.';
}
/* a row's head in the form: its grip and arrows, its name, its × */
function prdRowHeadHtml(kind, i, count, title, name, held, removable) {
  return '<div class="prd-lst-h"><span class="repo-mv"><span class="repo-grip" draggable="' + (count > 1 ? 'true' : 'false') + '" data-prdgrip="' + kind + ':' + i + '" title="Drag to move" aria-hidden="true">⋮⋮</span>'
    + '<button type="button" class="repo-mb" data-prd="' + kind + 'move" data-i="' + i + '" data-by="-1"' + (i ? '' : ' disabled') + ' aria-label="Move ' + esc(title) + ' up">↑</button>'
    + '<button type="button" class="repo-mb" data-prd="' + kind + 'move" data-i="' + i + '" data-by="1"' + (i < count - 1 ? '' : ' disabled') + ' aria-label="Move ' + esc(title) + ' down">↓</button></span>'
    + '<b>' + esc(title) + '</b>' + (held ? '<span class="prd-main">first</span>' : '')
    + '<span class="prd-lst-n">' + esc(name) + '</span>'
    + (removable ? '<button type="button" class="cat-link x" data-prd="' + kind + 'remove" data-i="' + i + '" aria-label="Take off ' + esc(title) + '" title="Take it off">×</button>' : '')
    + '</div>';
}
/* The form's share classes (D218), a block each in their order, the first
   held: a class's boxes once, whatever it is listed on. A box only one kind
   has shows for that kind, or while it still holds something. */
function prdClassesFormHtml(d, probs) {
  var classes = d.classes, mf = prdHasLetters(d), etf = prdIsTracker(d), many = classes.length > 1;
  var by = {};
  PRD_CLASS_FIELDS.forEach(function (f) { by[f.key] = f; });
  return '<div class="prd-lst" id="prdClasses">'
    + '<div class="prd-ccy-h"><b>Share classes · ' + classes.length + '</b>'
    + '<small>A class is one ISIN: what it is, costs and takes, the same wherever it is listed. Of the classes the rules for its category allow, a proposal holds the first: drag another class up to hold it instead.</small></div>'
    + classes.map(function (c, i) {
        var box = function (k, cls) { return prdBoxHtml(d, 'class' + i + k, by[k], c[k], probs, cls); };
        var err = prd.shown['class' + i] ? probs['class' + i] || '' : '';
        return '<div class="prd-lst-row" data-prdcls="' + i + '" role="group" aria-label="Class ' + (i + 1) + '">'
          + prdRowHeadHtml('cls', i, classes.length, 'Class ' + (i + 1), prdClassName(c, i), i === 0 && many, many)
          + '<div class="prd-lst-g">'
          + box('className', 'wide')
          + box('isin', 'w2')
          + (mf || c.shareClass ? box('shareClass') : '')
          + box('income')
          + box('hedging')
          + box('isg')
          + box('classCurrency')
          + box('exposureCurrency')
          + box('domicile')
          + box('ucits')
          + (etf || c.replication ? box('replication') : '')
          + box('ukReporting')
          + box('productCost')
          + box('distributionYield')
          + box('minimumInvestment', 'w2')
          + box('benchmark', 'wide')
          + '</div>'
          + '<p class="prd-err" id="prdE-class' + i + '" role="status">' + esc(err) + '</p>'
          + '</div>';
      }).join('')
    + '<button type="button" class="btn" data-prd="clsadd">+ Add a class</button>'
    + '</div>';
}
/* The form's listings (D218): a row each under the columns' heads, by class
   in the classes' order, each naming its class; a listing moves within its
   class. A class's only listing cannot be taken off: take the class off. */
function prdPlacesFormHtml(d, probs) {
  var rows = d.listings, by = {};
  PRD_PLACE_FIELDS.forEach(function (f) { by[f.key] = f; });
  var count = {}; rows.forEach(function (l) { count[l.cls] = (count[l.cls] || 0) + 1; });
  return '<div class="prd-lst" id="prdListings">'
    + '<div class="prd-ccy-h"><b>Listings · ' + rows.length + '</b>'
    + '<small>Where and in what each class is bought: an exchange and its country, the RIC, CUSIP and SEDOL it trades under there, an issue currency and the mandate code an account holding it is opened under, or for a class dealt with the fund, a row per currency it is dealt in and no exchange.</small></div>'
    + '<div class="prd-pl" role="table" aria-label="Listings">'
    + '<div class="prd-pl-r prd-pl-hd" role="row"><span role="columnheader"><span class="sr-only">Order</span></span>'
    + '<span role="columnheader">Share class</span><span role="columnheader">Exchange</span><span role="columnheader">Country</span>'
    + '<span role="columnheader">RIC</span><span role="columnheader">CUSIP</span><span role="columnheader">SEDOL</span>'
    + '<span role="columnheader">Issue</span><span role="columnheader">Code</span><span></span></div>'
    + rows.map(function (l, i) {
        var ci = prdClassIndex(d, l.cls), first = i === 0 || rows[i - 1].cls !== l.cls, last = i === rows.length - 1 || rows[i + 1].cls !== l.cls;
        var key = 'listing' + i + 'cls', n = i + 1;
        return '<div class="prd-pl-r' + (i === 0 && rows.length > 1 ? ' held' : '') + (first && i ? ' cls1' : '') + '" data-prdlrow="' + i + '" role="row">'
          + '<span class="repo-mv"><span class="repo-grip" draggable="' + (count[l.cls] > 1 ? 'true' : 'false') + '" data-prdgrip="lst:' + i + '" title="Drag to move" aria-hidden="true">⋮⋮</span>'
          + '<button type="button" class="repo-mb" data-prd="lstmove" data-i="' + i + '" data-by="-1"' + (first ? ' disabled' : '') + ' aria-label="Move listing ' + n + ' up">↑</button>'
          + '<button type="button" class="repo-mb" data-prd="lstmove" data-i="' + i + '" data-by="1"' + (last ? ' disabled' : '') + ' aria-label="Move listing ' + n + ' down">↓</button></span>'
          + '<div class="prd-f"><select id="prdF-' + key + '" data-prdf="' + key + '" aria-label="Share class of listing ' + n + '">'
          /* a named class is picked by its ISIN, which a narrow box shows
             whole; its name is the option's title (D225) */
          + d.classes.map(function (c, k) {
              var named = prdText(c.className), isin = prdText(c.isin).toUpperCase();
              return '<option value="' + esc(c.uid) + '"' + (k === ci ? ' selected' : '') + (named ? ' title="' + esc(named) + '"' : '') + '>'
                + esc((k + 1) + ' · ' + (named && isin ? isin : prdClassName(c, k))) + '</option>';
            }).join('')
          + '</select></div>'
          + prdBoxHtml(d, 'listing' + i + 'exchange', by.exchange, l.exchange, probs, '', 'Exchange of listing ' + n)
          + prdBoxHtml(d, 'listing' + i + 'exchangeCountry', by.exchangeCountry, l.exchangeCountry, probs, '', 'Exchange country of listing ' + n)
          + prdBoxHtml(d, 'listing' + i + 'ric', by.ric, l.ric, probs, '', 'RIC of listing ' + n)
          + prdBoxHtml(d, 'listing' + i + 'cusip', by.cusip, l.cusip, probs, '', 'CUSIP of listing ' + n)
          + prdBoxHtml(d, 'listing' + i + 'sedol', by.sedol, l.sedol, probs, '', 'SEDOL of listing ' + n)
          + prdBoxHtml(d, 'listing' + i + 'issueCurrency', by.issueCurrency, l.issueCurrency, probs, '', 'Issue currency of listing ' + n)
          + prdBoxHtml(d, 'listing' + i + 'code', by.code, l.code, probs, '', 'Mandate code of listing ' + n)
          + (count[l.cls] > 1 ? '<button type="button" class="cat-link x" data-prd="lstremove" data-i="' + i + '" aria-label="Take off listing ' + n + '" title="Take it off">×</button>' : '<span></span>')
          + '</div>';
      }).join('')
    + '</div>'
    + '<p class="prd-hint prd-held-f" id="prdHeld">' + esc(prdHeldText(d)) + '</p>'
    + '<button type="button" class="btn" data-prd="lstadd">+ Add a listing</button>'
    + '</div>';
}
/* An SMA's mandate codes (D197, D218): a block each in their order, the
   first held - its code, its currency, the proportion hedged and ISG's
   tick (D224), and its figures. A box a fund has shows here only
   while it holds something, so the refusal can be read and the box cleared. */
function prdMandatesFormHtml(d, probs) {
  var rows = d.listings, many = rows.length > 1, named = prdPayload(d).listings;
  var cby = {}, lby = {};
  PRD_CLASS_FIELDS.forEach(function (f) { cby[f.key] = f; });
  PRD_PLACE_FIELDS.forEach(function (f) { lby[f.key] = f; });
  return '<div class="prd-lst" id="prdListings">'
    + '<div class="prd-ccy-h"><b>Mandates · ' + rows.length + '</b>'
    + '<small>Each mandate is a variant of the strategy: the code it is opened under, its name, the currency the account is run in, how much of it is hedged (100% fully, 0% not at all), whether it is ISG\u2019s'
    + ' and its figures. A mandate with no name of its own goes by the strategy\u2019s. One code may be run in several currencies: a row each. A mandate may have its own asset class: blank for the strategy\u2019s. Each mandate names the fee group the fee card prices it by, so a proposal is priced by the group of the mandate it holds. Of the mandates the rules for its category allow, a proposal holds the first: drag another up to hold it instead.</small></div>'
    + rows.map(function (l, i) {
        var ci = prdClassIndex(d, l.cls), c = d.classes[ci] || {};
        var cbox = function (k, cls) { return prdBoxHtml(d, 'class' + ci + k, cby[k], c[k], probs, cls); };
        var lbox = function (k, cls) { return prdBoxHtml(d, 'listing' + i + k, lby[k], l[k], probs, cls); };
        var label = named[i] ? prdListingLabel(named[i], named) : '';
        return '<div class="prd-lst-row" data-prdcls="' + ci + '" role="group" aria-label="Mandate ' + (i + 1) + '">'
          + prdRowHeadHtml('cls', ci, rows.length, 'Mandate ' + (i + 1), label === '—' ? '' : label, i === 0 && many, many)
          + '<div class="prd-lst-g">'
          + lbox('code', 'w2') + cbox('feeGroup', 'w2') + cbox('className', 'wide') + lbox('issueCurrency') + cbox('assetClass', 'w2')
          + cbox('hedging') + cbox('isg')
          + (c.income ? cbox('income') : '')
          + cbox('exposureCurrency')
          + cbox('productCost') + cbox('distributionYield') + cbox('minimumInvestment', 'w2')
          + PRD_CLASS_FIELDS.filter(function (f) { return f.fund && c[f.key]; }).map(function (f) { return cbox(f.key); }).join('')
          + PRD_PLACE_FIELDS.filter(function (f) { return f.fund && l[f.key]; }).map(function (f) { return lbox(f.key); }).join('')
          + cbox('benchmark', 'wide')
          + '</div></div>';
      }).join('')
    + '<p class="prd-hint prd-held-f" id="prdHeld">' + esc(prdHeldText(d)) + '</p>'
    + '<button type="button" class="btn" data-prd="clsadd">+ Add a mandate</button>'
    + '</div>';
}
/* a word nobody uses yet is said to be new, so a typo reads as one */
function prdNewWordHint(key) {
  var v = prdText(prd.draft && prdGetDraft(prd.draft, key));
  if (!v) return '';
  var at = PRD_BOX_KEY.exec(key);
  var words = ((repo.data && repo.data.productVocabulary) || {})[at ? at[3] : key] || [];
  if (words.indexOf(v) !== -1) return '';
  var same = words.filter(function (w) { return w.toLowerCase() === v.toLowerCase(); })[0];
  if (same) return 'The catalogue spells it ' + esc(same) + '.';
  var near = prdNear(v, words);
  return near ? 'Did you mean ' + esc(near) + '? No product uses ' + esc(v) + ' yet.' : 'A new value: no product uses it yet.';
}
function prdReachHtml() {
  if (prd.mode !== 'edit') return '';
  var reach = prdReach(prd.draft.productId);
  var was = prdListingsOf(prd.original), now = prdPayload(prd.draft).listings;
  /* a listing's minimum raised, or a new listing with one (D207) */
  var minUp = now.some(function (l, i) {
    var then = was[i] ? was[i].minimumInvestment : null;
    return l.minimumInvestment !== null && !isNaN(l.minimumInvestment) && (then === null || then === undefined || l.minimumInvestment > then);
  });
  return '<div class="prd-reach" id="prdReach">'
    + (reach.sleeves
        ? '<p>In ' + reach.sleeves + ' sleeve' + (reach.sleeves === 1 ? '' : 's') + ' across ' + reach.types + ' implementation type'
          + (reach.types === 1 ? '' : 's') + '. Proposals being built with ' + (reach.sleeves === 1 ? 'it' : 'them') + ' are re-priced at once.</p>'
        : '<p>Not in any sleeve, so no proposal uses it yet.</p>')
    + (minUp && reach.sleeves
        ? '<p class="warn">A position below the minimum of the listing a proposal holds stops the download, so a higher minimum can block proposals that hold this product.</p>' : '')
    + '</div>';
}
function prdFormHtml() {
  var d = prd.draft, probs = prdProblemsNow(), isNew = prd.mode === 'new';
  var count = Object.keys(probs).length, dirty = prdDirty();
  var moved = isNew ? [] : prdChanges(prd.original, d);
  var title = isNew ? (prdText(d.name) || 'New product') : prdText(d.name) || prd.original.name;
  var sma = prdIsSma(d);
  var kind = sma ? 'SMA form' : prdVehicle(d.vehicle) ? prdVehicle(d.vehicle) + ' form' : 'Fund form';
  var start = '';
  if (isNew) {
    var options = prdLive().slice().sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
    start = '<div class="prd-start"><div class="repo-seg" role="tablist" aria-label="Start from">'
      + '<button type="button" role="tab" data-prd="startblank" aria-selected="' + (prd.start === 'blank') + '">Start from blank</button>'
      + '<button type="button" role="tab" data-prd="startcopy" aria-selected="' + (prd.start === 'copy') + '">Copy an existing product</button>'
      + '</div>'
      + (prd.start === 'copy'
          ? '<select id="prdCopyOf" aria-label="The product to copy"><option value="">Choose a product to copy…</option>'
            + options.map(function (p) { return '<option value="' + esc(p.productId) + '"' + (prd.copyOf === p.productId ? ' selected' : '') + '>' + esc(p.name) + '</option>'; }).join('')
            + '</select><small class="prd-hint">Everything but the ID, the name and its ISINs, tickers and codes is filled in from it: those are the copied product’s own.</small>'
          : '')
      + '</div>';
  }
  return '<div class="cat-detail prd-edit lst' + catSizeClass(catWidth) + '"' + catSizeStyle(catWidth) + ' role="region" aria-label="' + esc(isNew ? 'New product' : 'Edit ' + title) + '">'
    + '<span class="eyeb">' + (isNew ? 'New product' : 'Editing · version ' + prd.base)
    + ' <span class="prd-kind ' + (sma ? 's' : 'f') + '" id="prdKind">' + kind + '</span></span>'
    + '<h4 id="prdTitle">' + esc(title) + '</h4>'
    + start
    /* an SMA's fee groups are its mandates', a box each below (D263) */
    + '<div class="prd-grid">' + PRD_FIELDS.filter(function (f) { return !(sma && f.key === 'feeGroup'); })
        .map(function (f) { return prdFieldHtml(f, d, probs); }).join('') + '</div>'
    + prdBoxLists()
    + (sma ? prdMandatesFormHtml(d, probs) : prdClassesFormHtml(d, probs) + prdPlacesFormHtml(d, probs))
    + '<p class="prd-err" id="prdE-listings" role="status">' + esc(probs.listings || '') + '</p>'
    + prdReachHtml()
    + '<div class="prd-f wide"><label for="prdNote">Note <small>optional</small></label>'
    + '<input id="prdNote" class="prd-note" type="text" maxlength="' + PRD_MAX.note + '" autocomplete="off" value="' + esc(prd.note) + '"'
    + ' placeholder="' + (isNew ? 'Why it is being added' : 'Why it is changing') + '"></div>'
    + (prd.leaving ? '<p class="prd-warn" role="alert">Save or cancel the changes to ' + esc(title) + ' first.</p>' : '')
    + (prd.error ? '<p class="md-err" role="alert">' + esc(prd.error) + '</p>' : '')
    + '<div class="acts prd-acts">'
    + (prd.stale ? '<button type="button" class="btn" data-prd="reload">Reload the product</button>' : '')
    + '<button type="button" class="btn btn-primary" id="prdSave" data-prd="save"' + ((isNew ? count : (count || !moved.length)) || prd.saving || prd.stale ? ' disabled' : '') + '>'
    + (prd.saving ? 'Saving…' : isNew ? 'Add to the catalogue' : 'Save changes') + '</button>'
    + '<button type="button" class="btn" data-prd="cancel"' + (prd.saving ? ' disabled' : '') + '>Cancel</button>'
    + '<span class="prd-status" id="prdStatus" role="status">' + esc(prdStatusText(probs, moved, dirty)) + '</span>'
    + '</div></div>';
}
function prdStatusText(probs, moved, dirty) {
  var n = Object.keys(probs).length;
  if (prd.mode === 'new') return n ? n + ' field' + (n === 1 ? '' : 's') + ' to fill or fix' : 'Ready to add';
  if (!moved.length) return dirty ? '' : 'No changes yet';
  return (n ? n + ' to fix · ' : '') + moved.length + ' change' + (moved.length === 1 ? '' : 's');
}
/* the parts typing changes, without the boxes, so the caret stays */
function prdUpdate() {
  if (!prd.draft) return;
  var probs = prdProblemsNow(), isNew = prd.mode === 'new';
  var moved = isNew ? [] : prdChanges(prd.original, prd.draft), dirty = prdDirty();
  prdBoxFields(prd.draft).forEach(function (f) {
    var server = prd.serverError && prd.serverError.field === f.key ? prd.serverError.message : '';
    var err = server || (prd.shown[f.key] ? probs[f.key] || '' : '');
    var box = document.getElementById('prdE-' + f.key); if (box) box.textContent = err;
    var input = document.getElementById('prdF-' + f.key);
    if (input && input.tagName !== 'SPAN') {
      if (err) { input.setAttribute('aria-invalid', 'true'); input.setAttribute('aria-describedby', 'prdE-' + f.key); }
      else { input.removeAttribute('aria-invalid'); input.removeAttribute('aria-describedby'); }
    }
    var hint = document.getElementById('prdH-' + f.key); if (hint) hint.innerHTML = prdNewWordHint(f.key);
  });
  var listBox = document.getElementById('prdE-listings');
  if (listBox) listBox.textContent = probs.listings || '';
  var heldNow = document.getElementById('prdHeld'); if (heldNow) heldNow.textContent = prdHeldText(prd.draft);
  /* each class's name in its head and in its listings' lists, as its boxes
     say it; an SMA's mandate code by its label */
  var sma = prdIsSma(prd.draft), named = prdPayload(prd.draft).listings;
  document.querySelectorAll('#repoDialog [data-prdcls] .prd-lst-n').forEach(function (el, n) {
    var i = +el.closest('[data-prdcls]').dataset.prdcls, c = prd.draft.classes[i];
    if (!c) return;
    if (sma) { var lb = named[n] ? prdListingLabel(named[n], named) : ''; el.textContent = lb === '—' ? '' : lb; }
    else el.textContent = prdClassName(c, i);
  });
  document.querySelectorAll('#repoDialog select[data-prdf$="cls"]').forEach(function (sel) {
    Array.prototype.forEach.call(sel.options, function (o, k) {
      var c = prd.draft.classes[k]; if (c) o.textContent = (k + 1) + ' · ' + prdClassName(c, k);
    });
  });
  var save = document.getElementById('prdSave');
  if (save) save.disabled = !!((isNew ? Object.keys(probs).length : (Object.keys(probs).length || !moved.length)) || prd.saving || prd.stale);
  var status = document.getElementById('prdStatus'); if (status) status.textContent = prdStatusText(probs, moved, dirty);
  var reach = document.getElementById('prdReach'); if (reach) reach.outerHTML = prdReachHtml();
  var title = document.getElementById('prdTitle');
  if (title) title.textContent = prdText(prd.draft.name) || (isNew ? 'New product' : prd.original.name);
}
/* a change to the draft's classes or listings, made by *change*: each
   box's shown mark goes with its class or its listing to wherever it now
   stands, or with it when it is taken off; the server's refusal goes */
function prdKeep(change) {
  var d = prd.draft, marks = [], shown = {};
  Object.keys(prd.shown).forEach(function (k) {
    var m = PRD_BOX_KEY.exec(k);
    if (!m) { shown[k] = prd.shown[k]; return; }
    var row = (m[1] === 'class' ? d.classes : d.listings)[+m[2]];
    if (row) marks.push({ row: row, kind: m[1], field: m[3] });
  });
  change();
  d = prd.draft;
  marks.forEach(function (m) {
    var i = (m.kind === 'class' ? d.classes : d.listings).indexOf(m.row);
    if (i !== -1) shown[m.kind + i + m.field] = true;
  });
  prd.shown = shown; prd.serverError = null; prd.leaving = false;
}
/* class *from* moved to *to*, its listings with it (D218) */
function prdMoveClass(from, to) {
  var rows = prd.draft.classes;
  if (from === to || from < 0 || to < 0 || from >= rows.length || to >= rows.length) return false;
  prdKeep(function () { rows.splice(to, 0, rows.splice(from, 1)[0]); prdNormalise(prd.draft); });
  return true;
}
/* listing *from* moved to *to*, within its class (D218) */
function prdMoveListing(from, to) {
  var rows = prd.draft.listings;
  if (from === to || from < 0 || to < 0 || from >= rows.length || to >= rows.length) return false;
  if (rows[from].cls !== rows[to].cls) return false;
  prdKeep(function () { rows.splice(to, 0, rows.splice(from, 1)[0]); });
  return true;
}

/* ---- the import dialog: a product file or a fee card file ---- */
function impOpen(kind) {
  imp = { kind: kind, step: 'choose', name: '', content: '', preview: null, withdraw: [], note: '',
          busy: false, error: null, stale: false };
  render();
  prdFocus('#impFile');
}
function impClose() { imp = null; render(); }
function impRead(file) {
  return new Promise(function (resolve, reject) {
    var reader = new FileReader();
    reader.onload = function () { resolve(String(reader.result || '')); };
    reader.onerror = function () { reject(new Error('The file could not be read.')); };
    reader.readAsDataURL(file);
  });
}
async function impChoose(file) {
  if (!imp || !file) return;
  imp.busy = true; imp.error = null; imp.stale = false; imp.preview = null; imp.withdraw = [];
  imp.name = file.name; render();
  try {
    imp.content = await impRead(file);
    var path = imp.kind === 'fees' ? '/scenario/repository/fees/import/preview' : '/scenario/repository/products/import/preview';
    var r = await api('POST', path, { name: imp.name, content: imp.content });
    if (!r) return;
    if (!r.ok) { imp.error = r.body.error || ('The file could not be read (' + r.status + ')'); imp.step = 'choose'; }
    else { imp.preview = r.body; imp.step = 'preview'; }
  } catch (err) { imp.error = err.message; imp.step = 'choose'; }
  finally { if (imp) { imp.busy = false; render(); } }
}
async function impApply() {
  if (!imp || !imp.preview) return;
  imp.busy = true; imp.error = null; imp.stale = false; render();
  try {
    var r;
    if (imp.kind === 'fees') {
      r = await api('POST', '/scenario/repository/fees/import',
        { name: imp.name, content: imp.content, note: imp.note, base: imp.preview.revision });
    } else {
      r = await api('POST', '/scenario/repository/products/import',
        { name: imp.name, content: imp.content, withdraw: imp.withdraw, note: imp.note, base: imp.preview.revision });
    }
    if (!r) return;
    if (!r.ok) { imp.error = r.body.error || ('Could not import (' + r.status + ')'); imp.stale = r.status === 409; return; }
    var said;
    if (imp.kind === 'fees') {
      fct.data = r.body.fees || fct.data; fct.draft = null;
      fct.flash = 'Imported ' + imp.name + ' · the card is version ' + r.body.saved.revision;
      loadFeeHistory(); feeRefetchSchema();
      await prdRefreshData();
    } else {
      var done = r.body['import'];
      said = [done.added + ' added', done.changed + ' changed'];
      if (done.restored) said.push(done.restored + ' back from withdrawn');
      if (done.withdrawn) said.push(done.withdrawn + ' withdrawn');
      prd.flash = '';
      cat.importSaid = 'Imported ' + done.file + ': ' + said.join(', ') + ' · the catalogue is version ' + done.revision;
      await prdRefreshData();
      prdHistoryForget();
    }
    imp = null;
  } catch (err) { if (imp) imp.error = err.message; }
  finally { if (imp) imp.busy = false; render(); }
}
function impListHtml(title, items, body) {
  if (!items.length) return '';
  return '<details class="imp-sec"' + (items.length <= 6 ? ' open' : '') + '><summary><b>' + items.length + '</b> ' + esc(title) + '</summary>'
    + '<ul>' + items.map(body).join('') + '</ul></details>';
}
function impProductsPreviewHtml(p) {
  var nothing = !p.added.length && !p.changed.length && !p.restored.length && !imp.withdraw.length;
  /* products, not rows: a product has a row per listing (D207) */
  return '<p class="imp-sum"><b>' + esc(p.file) + '</b> · ' + p.rows + ' product' + (p.rows === 1 ? '' : 's') + ': '
    + [p.added.length + ' new', p.changed.length + ' changed', p.restored.length + ' back from withdrawn',
       p.unchanged + ' unchanged', p.missing.length + ' not in the file'].join(' · ') + '</p>'
    + (p.legacy ? '<p class="imp-note">This file is in the layout before listings, a row per base currency: the All row is read as the first listing and each currency’s row as a listing after it.</p>' : '')
    + (p.ranksIgnored ? '<p class="imp-note">The file’s Rank columns are not read: the order is the file’s, and a proposal holds the first listing its category’s rules allow.</p>' : '')
    /* a file in the layout before the three levels (D218) */
    + (p.isinsFromTickers ? '<p class="imp-note">The file has no ISIN column: ' + p.isinsFromTickers + ' Ticker value' + (p.isinsFromTickers === 1 ? ' is' : 's are')
        + ' shaped like an ISIN, so read as the ISIN of the share class.</p>' : '')
    /* and before the CUSIP and the SEDOL (D220) */
    + (p.tickersDropped ? '<p class="imp-note">The file’s Ticker column is not read: ' + p.tickersDropped + ' ticker' + (p.tickersDropped === 1 ? ' is' : 's are')
        + ' not kept. A listing is its exchange, its CUSIP and SEDOL, and its issue currency.</p>' : '')
    + (p.regulationRead ? '<p class="imp-note">The file has a Regulation column and no UCITSCompliant: UCITS is read as Yes, AIF as No, and any other word as not stated.</p>' : '')
    + impListHtml('UCITS or ICAV vehicles read as a fund', p.vehiclesMoved || [], function (m) {
        return '<li><b>' + esc(m.name) + '</b> <small>' + esc(m.was) + ' → ' + esc(m.now) + (m.ucits ? ', UCITS compliant ' + esc(m.ucits) : '') + '</small></li>';
      })
    + impListHtml('keep their mandate codes - the file has no MandateCode column', p.kept || [], function (k) {
        return '<li><b>' + esc(k.name) + '</b> <small>' + k.listings + ' listing' + (k.listings === 1 ? '' : 's') + ' kept as they are</small></li>';
      })
    + impListHtml('new', p.added, function (a) { return '<li><b>' + esc(a.name) + '</b> <small>' + esc(a.productId) + '</small></li>'; })
    + impListHtml('changed', p.changed, function (c) {
        return '<li><b>' + esc(c.name) + '</b><ul class="rev-changes">' + c.changeWords.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') + '</ul></li>';
      })
    + impListHtml('back from withdrawn', p.restored, function (c) {
        return '<li><b>' + esc(c.name) + '</b>' + (c.changeWords.length ? '<ul class="rev-changes">' + c.changeWords.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') + '</ul>' : '') + '</li>';
      })
    + impListHtml('in the catalogue but not in the file - kept unless ticked', p.missing, function (m) {
        var on = imp.withdraw.indexOf(m.productId) !== -1;
        return '<li><label class="imp-wd' + (m.canWithdraw ? '' : ' off') + '"><input type="checkbox" data-impwd="' + esc(m.productId) + '"'
          + (on ? ' checked' : '') + (m.canWithdraw ? '' : ' disabled') + '> Withdraw <b>' + esc(m.name) + '</b></label>'
          + (m.canWithdraw ? '' : ' <small>in ' + m.sleeves.length + ' sleeve' + (m.sleeves.length === 1 ? '' : 's') + ', so it stays</small>') + '</li>';
      })
    + (nothing ? '<p class="imp-same">The file matches the catalogue: there is nothing to import.</p>' : '')
    + '<label class="prd-note-l" for="impNote">Note <small>optional</small></label>'
    + '<input id="impNote" class="prd-note" type="text" maxlength="' + PRD_MAX.note + '" autocomplete="off" value="' + esc(imp.note) + '" placeholder="Where the file came from">';
}
function impFeesPreviewHtml(p) {
  var blocked = p.blocked || [];
  return '<p class="imp-sum"><b>' + esc(p.file) + '</b> · ' + p.rows + ' rates · '
    + (p.same ? 'the same card as the one in force' : p.rates + ' rate' + (p.rates === 1 ? '' : 's') + ' would move') + '</p>'
    + (p.changes.length ? '<ul class="rev-changes imp-lines">' + p.changes.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>' : '')
    + (blocked.length ? '<ul class="fund-msgs">' + blocked.map(function (b) {
        return '<li>The file has no ' + esc(b.feeGroup) + ' group, which prices ' + b.products + ' product' + (b.products === 1 ? '' : 's')
          + '. Move them to another group first.</li>';
      }).join('') + '</ul>' : '')
    + '<label class="prd-note-l" for="impNote">Note <small>required</small></label>'
    + '<input id="impNote" class="prd-note" type="text" maxlength="240" autocomplete="off" value="' + esc(imp.note) + '" placeholder="Why the card is changing">';
}
function impCanApply() {
  if (!imp || !imp.preview || imp.busy) return false;
  var p = imp.preview;
  if (imp.kind === 'fees') return !p.same && !(p.blocked || []).length && !!imp.note.trim();
  return !!(p.added.length || p.changed.length || p.restored.length || imp.withdraw.length);
}
function impDialogHtml() {
  if (!imp) return '';
  var fees = imp.kind === 'fees';
  var body;
  if (imp.step === 'choose' || !imp.preview) {
    body = '<p class="imp-lede">' + (fees
        ? 'Choose a fee card file: a CSV with one row per rate - schedule, feeGroup, tier, tierMin, tierMax, source, point, rate. '
          + 'Nothing changes until you have seen what it would move and applied it.'
        : 'Choose a product file: a CSV, or an Excel workbook with the products on its first sheet or one called products. '
          + 'A product has a row for each listing, under the same ProductId, a share class’s rows together, in their order - of those '
          + 'its category\u2019s rules allow, a proposal holds the first: the columns the downloaded file has, the product’s, then the share class’s, then the '
          + 'listing’s. Rows of one ISIN give its class the same values. A file in an earlier layout is read too: a row per '
          + 'listing without the class columns, or a row per base currency. '
          + 'Nothing changes until you have seen what it would do and applied it.') + '</p>'
      + '<input type="file" id="impFile" accept="' + (fees ? '.csv' : '.csv,.xlsx') + '"' + (imp.busy ? ' disabled' : '') + '>'
      + (imp.busy ? '<p class="repo-loading">Reading ' + esc(imp.name) + '…</p>' : '');
  } else {
    body = fees ? impFeesPreviewHtml(imp.preview) : impProductsPreviewHtml(imp.preview);
  }
  return '<div class="imp-scrim" data-imp="close"></div>'
    + '<div class="imp-dlg" role="dialog" aria-modal="true" aria-labelledby="impTitle">'
    + '<button type="button" class="dlg-close" data-imp="close" aria-label="Close">×</button>'
    + '<h3 id="impTitle">' + (fees ? 'Import a fee card file' : 'Import a product file') + '</h3>'
    + body
    + (imp.error ? '<p class="md-err" role="alert">' + esc(imp.error) + '</p>' : '')
    + '<div class="imp-acts">'
    + (imp.step === 'preview' ? '<button type="button" class="btn btn-primary" data-imp="apply"' + (impCanApply() ? '' : ' disabled') + '>'
        + (imp.busy ? 'Importing…' : 'Apply the import') + '</button>' : '')
    + (imp.stale || imp.step === 'preview' ? '<button type="button" class="btn" data-imp="again"' + (imp.busy ? ' disabled' : '') + '>'
        + (imp.stale ? 'Preview it again' : 'Choose another file') + '</button>' : '')
    + '<button type="button" class="btn" data-imp="close"' + (imp.busy ? ' disabled' : '') + '>Cancel</button>'
    + '</div></div>';
}

function prdClick(el) {
  var act = el.dataset.prd; if (act === undefined) return false;
  var id = cat.detail;
  if (act === 'edit') { prdStartEdit(id); return true; }
  if (act === 'new') { if (prdDirty()) { prd.leaving = true; render(); return true; } prdStartNew(); return true; }
  if (act === 'cancel') { prdCancel(); return true; }
  if (act === 'save') { prdSave(); return true; }
  if (act === 'reload') {
    var keep = prd.mode === 'edit' ? prd.draft.productId : null;
    prdStop();
    prdRefreshData().then(function () { if (keep) prdStartEdit(keep); else render(); });
    return true;
  }
  if (act === 'startblank') { prd.start = 'blank'; prdUseCopy(''); render(); return true; }
  if (act === 'startcopy') { prd.start = 'copy'; render(); prdFocus('#prdCopyOf'); return true; }
  if (act === 'clsmove' && !prd.draft) {
    /* the card's classes, or an SMA's codes, one place up or down, saved
       as they move (D214, D218) */
    var pc = prdEntry(id), ci = parseInt(el.dataset.i, 10), cto = ci + parseInt(el.dataset.by, 10);
    if (pc) prdReorder(id, prdClassOrder(prdListingsOf(pc), prdIsSma(pc), ci, cto),
                       '[data-prdkrow="' + cto + '"] [data-prd="clsmove"]:not([disabled])');
    return true;
  }
  if (act === 'cardmove') {
    /* the card's listings, one place up or down within their class */
    var pl = prdEntry(id), within = parseInt(el.dataset.c, 10), li = parseInt(el.dataset.i, 10), lto = li + parseInt(el.dataset.by, 10);
    if (pl) prdReorder(id, prdClassOrder(prdListingsOf(pl), false, li, lto, within),
                       '[data-prdcrow="' + within + ':' + lto + '"] [data-prd="cardmove"]:not([disabled])');
    return true;
  }
  if (act === 'clsadd' && prd.draft) {
    /* a new class (D218) at the end, its values the last one's but what
       makes it another - its ISIN, or an SMA's hedging and ISG tick - with a
       listing of its own in the same currency, no exchange or ticker */
    var d = prd.draft, last = d.classes[d.classes.length - 1] || {}, sma = prdIsSma(d);
    var lastListing = d.listings.filter(function (l) { return l.cls === last.uid; })[0] || {};
    var cls = prdClassRow(last);
    /* a new mandate names its fee group itself (D263) */
    cls.isin = ''; if (sma) { cls.hedging = ''; cls.feeGroup = ''; }
    var place = prdPlaceRow(null, cls.uid);
    if (!sma) place.issueCurrency = lastListing.issueCurrency || '';
    prdKeep(function () { d.classes.push(cls); d.listings.push(place); prdNormalise(d); });
    render();
    prdFocus(sma ? '#prdF-listing' + (d.listings.length - 1) + 'code' : '#prdF-class' + (d.classes.length - 1) + 'isin');
    return true;
  }
  if (act === 'clsremove' && prd.draft) {
    var gone = prd.draft.classes[parseInt(el.dataset.i, 10)];
    if (gone && prd.draft.classes.length > 1) {
      prdKeep(function () {
        prd.draft.classes = prd.draft.classes.filter(function (c) { return c !== gone; });
        prd.draft.listings = prd.draft.listings.filter(function (l) { return l.cls !== gone.uid; });
      });
    }
    render(); prdFocus('[data-prd="clsadd"]');
    return true;
  }
  if (act === 'clsmove' && prd.draft) {
    var from = parseInt(el.dataset.i, 10), to = from + parseInt(el.dataset.by, 10);
    if (prdMoveClass(from, to)) {
      render();
      prdFocus('[data-prd="clsmove"][data-i="' + to + '"][data-by="' + el.dataset.by + '"]:not([disabled]),[data-prd="clsmove"][data-i="' + to + '"]');
    }
    return true;
  }
  if (act === 'lstadd' && prd.draft) {
    /* a new listing (D218), for the last class, in its currency: its class
       is chosen in its first box */
    var d2 = prd.draft, under = d2.classes[d2.classes.length - 1];
    var was = d2.listings.filter(function (l) { return l.cls === under.uid; }).pop() || {};
    var row = prdPlaceRow(null, under.uid);
    row.issueCurrency = was.issueCurrency || '';
    prdKeep(function () { d2.listings.push(row); prdNormalise(d2); });
    render(); prdFocus('#prdF-listing' + d2.listings.indexOf(row) + 'cls');
    return true;
  }
  if (act === 'lstremove' && prd.draft) {
    var at = parseInt(el.dataset.i, 10), off = prd.draft.listings[at];
    if (off) prdKeep(function () { prd.draft.listings.splice(at, 1); });
    render(); prdFocus('[data-prd="lstadd"]');
    return true;
  }
  if (act === 'lstmove' && prd.draft) {
    var lf = parseInt(el.dataset.i, 10), lt = lf + parseInt(el.dataset.by, 10);
    if (prdMoveListing(lf, lt)) {
      render();
      prdFocus('[data-prd="lstmove"][data-i="' + lt + '"][data-by="' + el.dataset.by + '"]:not([disabled]),[data-prd="lstmove"][data-i="' + lt + '"]');
    }
    return true;
  }
  if (act === 'askwithdraw') { prd.confirm = 'withdraw'; prd.note = ''; render(); prdFocus('#prdNote'); return true; }
  if (act === 'askrevert') { prd.confirm = { revert: parseInt(el.dataset.rev, 10) }; render(); return true; }
  if (act === 'unask') { prd.confirm = null; render(); return true; }
  if (act === 'withdraw') { prdWithdraw(id); return true; }
  if (act === 'restore') { prdRestore(id); return true; }
  if (act === 'revert') { prdRevert(id, parseInt(el.dataset.rev, 10)); return true; }
  if (act === 'history') {
    prd.historyOpen = !prd.historyOpen;
    if (prd.historyOpen && !(prd.history && prd.history.productId === id)) { loadProductHistory(id); return true; }
    render(); return true;
  }
  if (act === 'place') {
    /* to the Sleeves view, where a sleeve takes it */
    cat.detail = null; switchView('sleeves'); return true;
  }
  if (act === 'withdrawn') {
    if (prdDirty()) { prd.leaving = true; render(); return true; }
    prdStop(); cat.withdrawn = !cat.withdrawn; cat.detail = null; cat.cursor = null; cat.filters = {}; cat.where = {}; forgetJoins();
    render(); return true;
  }
  if (act === 'import') { impOpen('products'); return true; }
  return false;
}
function impClick(el) {
  var act = el.dataset.imp; if (act === undefined) return false;
  if (act === 'close') { if (!imp || !imp.busy) impClose(); return true; }
  if (act === 'apply') { impApply(); return true; }
  if (act === 'again') { if (imp) { imp.step = 'choose'; imp.preview = null; imp.error = null; imp.stale = false; render(); prdFocus('#impFile'); } return true; }
  return false;
}

function catOrphansHtml() {
  var orphans = repo.data.orphans || [];
  if (!orphans.length) return '';
  /* one line, the list folded: a new product file can leave most of the
     library pointing at products it no longer has */
  var sleeves = {};
  orphans.forEach(function (o) { o.sleeves.forEach(function (s) { sleeves[s.id] = true; }); });
  var nSleeves = Object.keys(sleeves).length;
  return '<div class="repo-notice cat-orphans" role="status">'
    + '<span>' + orphans.length + ' product' + (orphans.length === 1 ? '' : 's') + ' referenced by sleeves '
    + (orphans.length === 1 ? 'is' : 'are') + ' not in this catalogue, so ' + nSleeves + ' sleeve'
    + (nSleeves === 1 ? ' is' : 's are') + ' withheld from the pickers.</span>'
    + '<button type="button" class="cat-clear" data-catorphans aria-expanded="' + (cat.orphansOpen ? 'true' : 'false') + '">'
    + (cat.orphansOpen ? 'Hide the list' : 'Show the list') + '</button>'
    + (cat.orphansOpen ? '<div class="cat-orphan-list">' + orphans.map(function (o) {
        return '<div class="cat-orphan"><b>' + esc(o.productId) + '</b><span>'
          + o.sleeves.map(function (s) {
              return '<button type="button" class="cat-link" data-catopen="' + s.id + '">' + esc(s.name) + ' (' + esc(s.variant) + ')</button>';
            }).join(', ') + '</span></div>';
      }).join('') + '</div>' : '')
    + '</div>';
}

var CAT_TRAY_CHIPS = 8;
function catTrayHtml() {
  var n = cat.pins.length;
  return '<div class="cat-tray" id="catTray">'
    + '<span class="ttl">Pinned</span>'
    + (n ? '<span class="pins">' + cat.pins.slice(0, CAT_TRAY_CHIPS).map(function (id) {
        var row = catPinRow(id); if (!row) return '';
        /* a pinned listing (D300) says which of its product's it is */
        var which = row.one && row.count > 1 ? catListingTag(row) : '';
        var cut = function (text, max) { return text.length > max ? text.slice(0, max - 1) + '…' : text; };
        return '<button type="button" class="pn" data-catunpin="' + esc(id) + '" title="Unpin ' + esc(row.p.name + (which ? ' · ' + which : '')) + '">'
          /* products carry no ticker (D220): the name's start (D234) */
          + esc(row.p.ticker && row.p.ticker !== '—' ? row.p.ticker : cut(row.p.name, which ? 16 : 22))
          + (which ? ' · ' + esc(cut(which, 14)) : '') + ' ×</button>';
      }).join('') + (n > CAT_TRAY_CHIPS ? '<span class="more">+' + (n - CAT_TRAY_CHIPS) + ' more</span>' : '') + '</span>'
      : '<span class="none">Pin rows with the box, or <kbd>space</kbd> on a row; the box in the head ticks every row shown</span>')
    + '<span class="cnt">' + n + ' of ' + catVisible().length + '</span>'
    + '<span class="spacer"></span>'
    + (n ? '<button type="button" class="btn btn-ghost" data-catclearpins>Clear</button>' : '')
    /* the ticked products withdrawn together (D234) */
    /* the products the ticks are of: a ticked listing withdraws nothing less (D300) */
    + (n && !cat.withdrawn ? '<button type="button" class="btn btn-ghost prd-wd" data-catbulk>Withdraw ' + catPinProducts(cat.pins).length + '…</button>' : '')
    + '<button type="button" class="btn' + (cat.compare ? '' : ' btn-primary') + '" data-catcompare' + (n || cat.compare ? '' : ' disabled') + '>'
    + (cat.compare ? '← Back to list' : 'Compare') + '</button>'
    + '</div>';
}

/* The keys, where they can be seen (D99): the view was always driven from
   the keyboard, and said so nowhere. Only the keys that do something from
   where the reader is. */
function catKeysHtml() {
  var keys = cat.compare
    ? [['/', 'search'], ['c', 'back to the list'], ['esc', 'back']]
    : [['/', 'search'], ['↑ ↓', 'move'], ['space', 'pin'], ['enter', 'open'], ['c', 'compare'], ['g', 'category · flat · listings'], ['esc', 'back']];
  return '<div class="cat-keys" id="catKeys"><span class="ttl">Keys</span>'
    + keys.map(function (k) {
        return '<span class="k">' + k[0].split(' ').map(function (cap) { return '<kbd>' + esc(cap) + '</kbd>'; }).join('')
          + esc(k[1]) + '</span>';
      }).join('')
    + '</div>';
}

function catalogueViewHtml() {
  return catToolbarHtml() + catOrphansHtml()
    + '<div class="cat-b">' + catFacetsHtml()
    + (cat.compare ? catCompareHtml() : catTableHtml())
    + catFiltPopHtml()
    + catDetailHtml()
    + catBulkHtml()
    + '</div>';
}
/* ---- the ticked products withdrawn together (D234) ----------------------
   Asked first: how many go, and which stay because a sleeve holds them - a
   product a sleeve holds cannot be withdrawn, so those are named and left.
   The server checks again and answers what it did. */
function catBulkSplit() {
  var live = catPinProducts(cat.pins).map(prdEntry).filter(function (p) { return p && !p.withdrawn; });
  var held = live.filter(function (p) { return usedIn(p.productId).length; });
  return { go: live.filter(function (p) { return held.indexOf(p) === -1; }), held: held };
}
function catBulkHtml() {
  if (!cat.bulk) return '';
  var b = cat.bulk, split = catBulkSplit(), go = split.go.length, held = split.held;
  var names = function (list) {
    return list.slice(0, 6).map(function (p) { return esc(p.name); }).join(', ') + (list.length > 6 ? ' and ' + (list.length - 6) + ' more' : '');
  };
  return '<div class="cat-bulk-scrim" data-catbulkno></div>'
    + '<div class="cat-bulk" role="alertdialog" aria-modal="true" aria-labelledby="catBulkT">'
    + '<h3 id="catBulkT" tabindex="-1">Withdraw ' + go + ' product' + (go === 1 ? '' : 's') + '?</h3>'
    + (go ? '<p>' + names(split.go) + '.</p><p class="sv-hint">They move under Withdrawn, keep their IDs and history, and can each be restored.</p>' : '')
    + (held.length ? '<p class="cat-bulk-held"><b>' + held.length + ' stay' + (held.length === 1 ? 's' : '') + '</b>: a sleeve holds '
        + (held.length === 1 ? 'it' : 'them') + ', and a product a sleeve holds cannot be withdrawn - ' + names(held) + '.</p>' : '')
    + (go ? '<label class="prd-note-l" for="catBulkNote">Note <small>optional, on each one’s history</small></label>'
        + '<input id="catBulkNote" class="prd-note" type="text" maxlength="' + PRD_MAX.note + '" autocomplete="off" placeholder="Why they are leaving"' + (b.saving ? ' disabled' : '') + '>' : '')
    + (b.error ? '<p class="md-err" role="alert">' + esc(b.error) + '</p>' : '')
    + '<div class="acts">'
    + (go ? '<button type="button" class="btn btn-danger" data-catbulkgo' + (b.saving ? ' disabled' : '') + '>' + (b.saving ? 'Withdrawing…' : 'Withdraw ' + go) + '</button>' : '')
    + '<button type="button" class="btn" data-catbulkno' + (b.saving ? ' disabled' : '') + '>' + (go ? 'Cancel' : 'Close') + '</button></div>'
    + '</div>';
}
async function catBulkWithdraw() {
  var split = catBulkSplit(); if (!cat.bulk || cat.bulk.saving || !split.go.length) return;
  var box = document.getElementById('catBulkNote');
  cat.bulk.saving = true; cat.bulk.error = ''; render();
  try {
    var r = await api('POST', '/scenario/repository/products/withdraw-many',
                      { productIds: split.go.map(function (p) { return p.productId; }), note: box ? box.value : '' });
    if (!r) { cat.bulk.saving = false; render(); return; }
    if (!r.ok) { cat.bulk.saving = false; cat.bulk.error = r.body.error || ('Could not withdraw (' + r.status + ')'); render(); return; }
    var out = r.body;
    cat.pins = cat.pins.filter(function (id) { return out.withdrawn.indexOf(catPinProduct(id)) === -1; });
    if (!cat.pins.length) cat.compare = false;
    cat.bulk = null; cat.detail = null;
    cat.importSaid = out.withdrawn.length + ' product' + (out.withdrawn.length === 1 ? '' : 's') + ' withdrawn: under Withdrawn, and can be restored.'
      + (out.held.length ? ' ' + out.held.length + ' stayed, held by sleeves: ' + out.held.slice(0, 5).map(function (h) { return h.name; }).join(', ')
          + (out.held.length > 5 ? ' and ' + (out.held.length - 5) + ' more' : '') + '.' : '');
    await prdRefreshData();
    render();
  } catch (err) { if (cat.bulk) { cat.bulk.saving = false; cat.bulk.error = err.message; } render(); }
}

/* a tick turned over: *id* is a product's ID - every pin of the product
   with it - or a listing's row's name (D300) */
function catTogglePin(id) {
  var row = catPinRow(id);
  cat.pins = row ? catPinsToggled(cat.pins, row) : cat.pins.filter(function (pin) { return pin !== id; });
  if (!cat.pins.length) cat.compare = false;
}
/* the tick of the row the cursor is on: listed by listing, that listing's */
function catToggleCursorPin() {
  var entries = catEntries(), at = catCursorAt(entries);
  if (at === -1) { catTogglePin(cat.cursor); return; }
  cat.pins = catPinsToggled(cat.pins, entries[at].row);
  if (!cat.pins.length) cat.compare = false;
}
/* the cursor's row, as drawn: banded, a product two categories hold is on
   the page twice, and only one copy is the cursor's */
function catCursorRow() {
  return cat.cursor ? document.querySelector('#catTbl tr.cur[data-catrow]') : null;
}
function catFocusCursor() {
  var row = catCursorRow();
  if (row && row.focus) row.focus({ preventScroll: true });
}
function catMoveCursor(step) {
  /* over every row the table holds, shut bands included, so a cursor left
     inside a band that was then folded moves on from where it was */
  var entries = catEntries();
  var at = catCursorAt(entries), next = at;
  if (at === -1) next = step > 0 ? -1 : entries.length;
  do { next += step; } while (entries[next] && entries[next].shut);
  if (!entries[next]) {
    if (at !== -1 && !entries[at].shut) return;     /* already at the end */
    /* nothing open that way: the nearest open row the other way, if any */
    next = at === -1 ? (step > 0 ? entries.length : -1) : at;
    do { next -= step; } while (entries[next] && entries[next].shut);
    if (!entries[next]) return;
  }
  cat.cursor = entries[next].row.p.productId;
  cat.cursorBand = entries[next].band;
  cat.cursorListing = entries[next].row.one ? entries[next].row.lid : null;
  if (cat.detail) cat.detail = cat.cursor;      /* an open panel follows the cursor */
  cat.reveal = true;                            /* past the rows drawn, they are drawn to it (D300) */
  render(); catScrollCursorIntoView(); catFocusCursor();
}
/* the rows: 'category' banded, 'flat', or 'listings' - flat, a row per
   listing (D300) */
function catSetRows(mode) {
  var was = cat.listings;
  cat.group = mode === 'category';
  cat.listings = mode === 'listings';
  /* the columns the new rows start with, unless a choice was made */
  cat.hidden = catHiddenAfter(cat.hidden, was, cat.listings, CAT_HIDDEN);
  catLetGoHidden();
  cat.cursorBand = null; cat.cursorListing = null;
  cat.reveal = true;
  /* a new order: from the top, or - with a row under the cursor - wherever
     that row has gone */
  render(); catScrollTo(0); catScrollCursorIntoView('center');
}
/* fold or open one band, or all of them. A band folded from deep inside its
   rows would leave the reader looking at whatever slid up from below; the
   band is brought back under the header instead. */
function catFold(key, shut) {
  var want = shut === undefined ? !catShut(key) : shut;
  cat.folded = cat.folded.filter(function (k) { return k !== key; });
  if (want) cat.folded.push(key);
  render();
  if (!want) return;
  var band = [].slice.call(document.querySelectorAll('#catTbl tr.cat-band')).filter(function (tr) {
    return tr.dataset.catfold === key;
  })[0];
  if (band) catBandIntoView(band);
}
/* a band the scroll has left behind is still on show, held under the header:
   brought back to where it starts, so what follows it is what follows it */
function catBandIntoView(band) {
  var wrap = document.getElementById('catTblWrap'), head = document.querySelector('#catTbl thead');
  if (!wrap || !head || !band) return;
  var top = band.parentNode.offsetTop - head.offsetHeight;   /* the scroll that puts the band under the header */
  if (top < wrap.scrollTop) catScrollTo(top);
}
function catFoldAll(shut) {
  cat.folded = shut ? catBands().map(function (g) { return g.key; }) : [];
  render(); catScrollTo(0);
}

/* ---- rendering: the dialog --------------------------------------------- */
/* Whether there is anything to save, said in the footer rather than left to
   the Save button's enabled state (F2). An enabled button is a weak signal
   for state in an editor whose draft survives a lot of navigation - and it
   made the leaving notice abrupt, because the first mention of unsaved work
   was a warning about losing it. */
function saveStateHtml() {
  if (!repo.draft) return '';
  if (repo.saving) return '<span class="repo-state">Saving…</span>';
  if (repo.dirty) return '<span class="repo-state is-dirty">Unsaved changes</span>';
  if (repo.savedAt) {
    return '<span class="repo-state is-saved">Saved ' + esc(clockTime(repo.savedAt)) + '</span>';
  }
  return '';
}
function clockTime(iso) {
  var t = new Date(iso);
  if (isNaN(t.getTime())) return '';
  return ('0' + t.getHours()).slice(-2) + ':' + ('0' + t.getMinutes()).slice(-2);
}

/* ---- unsaved work, across a reload (F1) ----------------------------------
   Switching view, closing the dialog and moving to another sleeve were all
   guarded, named the sleeve and offered Discard. The fourth exit - a refresh,
   a closed tab, a crash - lost a twelve-product sleeve silently, while the
   proposal tool beside it snapshots its own state on every render. Two
   halves: the browser's own prompt, and a copy kept locally so the answer to
   "did I lose it" is no rather than a prompt.

   Keyed by what the draft IS, so a draft of one sleeve cannot be offered back
   over another. Wrapped, because storage throws in a private window. */
var DRAFT_KEY = 'pmg.repository.draft';

function draftKeyFor(d) {
  if (!d) return null;
  if (d.id) return 'sleeve:' + d.id;
  if (d.edition) return 'edition:' + d.edition.ofId;
  return 'new:' + (d.category || repo.category) + '|' + (repo.variant || '');
}

/* Written while there is something to lose, and cleared only by the three
   things that mean it is no longer wanted: a save, a discard, and the admin
   turning the offer down. Clearing it merely because the draft in hand is
   clean would erase it on the first render after the reload it exists for. */
function keepDraft() {
  if (!repo.draft || !repo.dirty) return;
  try {
    window.localStorage.setItem(DRAFT_KEY, JSON.stringify({
      key: draftKeyFor(repo.draft), at: new Date().toISOString(),
      category: repo.category, variant: repo.variant, draft: repo.draft
    }, function (k, v) { return typeof v === 'number' && !isFinite(v) ? '' : v; }));   /* NaN would come back as null, read as 0 */
  } catch (e) { /* private window, or full: the prompt still stands */ }
}

function forgetKeptDraft() {
  try { window.localStorage.removeItem(DRAFT_KEY); } catch (e) {}
}

/* Offered back only for the draft it was taken from, and only when what is
   on screen has not itself been edited. */
function keptDraftFor(d) {
  var want = draftKeyFor(d);
  if (!want) return null;
  try {
    var raw = window.localStorage.getItem(DRAFT_KEY);
    if (!raw) return null;
    var held = JSON.parse(raw);
    return (held && held.key === want && held.draft) ? held : null;
  } catch (e) { return null; }
}

window.addEventListener('beforeunload', function (e) {
  if (!repo.open || !repo.dirty) return;
  keepDraft();
  e.preventDefault();
  e.returnValue = '';           /* the wording is the browser's, not ours */
  return '';
});

/* ---- the dialog's size ----------------------------------------------------
   Dragged from the grip in its bottom-right corner, wider and taller or
   narrower and shorter; kept for every view and remembered in this browser.
   The dialog stays centred, so it grows by twice the drag and the corner
   stays under the pointer. Double-clicking the grip gives the usual size. */
var REPO_SIZE_KEY = 'proposalTool.repoSize';
var repoSize = (function () {
  try {
    var held = JSON.parse(window.localStorage.getItem(REPO_SIZE_KEY) || 'null');
    return held && typeof held.w === 'number' && typeof held.h === 'number' ? held : null;
  } catch (e) { return null; }
})();
function repoSizeClamped(w, h) {
  return { w: Math.round(Math.max(Math.min(720, window.innerWidth - 16), Math.min(w, window.innerWidth - 16))),
           h: Math.round(Math.max(Math.min(480, window.innerHeight - 16), Math.min(h, window.innerHeight - 16))) };
}
function applyRepoSize() {
  var dialog = document.querySelector('#repoDialog .dialog.repo'); if (!dialog) return;
  if (!repoSize) { dialog.style.width = ''; dialog.style.height = ''; return; }
  var size = repoSizeClamped(repoSize.w, repoSize.h);
  dialog.style.width = size.w + 'px'; dialog.style.height = size.h + 'px';
}
function keepRepoSize() {
  try {
    if (repoSize) window.localStorage.setItem(REPO_SIZE_KEY, JSON.stringify(repoSize));
    else window.localStorage.removeItem(REPO_SIZE_KEY);
  } catch (e) { /* the size is kept for this page only */ }
}
document.addEventListener('pointerdown', function (e) {
  var grip = e.target.closest ? e.target.closest('[data-repogrip]') : null;
  if (!grip || e.button !== 0) return;
  var dialog = grip.closest('.dialog.repo'); if (!dialog) return;
  e.preventDefault();
  var box = dialog.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY;
  dialog.classList.add('sizing');
  try { grip.setPointerCapture(e.pointerId); } catch (err) { /* moves still arrive on the document */ }
  function move(ev) {
    repoSize = repoSizeClamped(box.width + 2 * (ev.clientX - x0), box.height + 2 * (ev.clientY - y0));
    applyRepoSize();
  }
  function done() {
    dialog.classList.remove('sizing');
    document.removeEventListener('pointermove', move);
    document.removeEventListener('pointerup', done);
    document.removeEventListener('pointercancel', done);
    keepRepoSize();
  }
  document.addEventListener('pointermove', move);
  document.addEventListener('pointerup', done);
  document.addEventListener('pointercancel', done);
});
document.addEventListener('dblclick', function (e) {
  if (!(e.target.closest && e.target.closest('[data-repogrip]'))) return;
  repoSize = null; applyRepoSize(); keepRepoSize();
});
window.addEventListener('resize', applyRepoSize);

function render() {
  var host = document.getElementById('repoDialog'); if (!host) return;
  if (!repo.open) {
    host.innerHTML = ''; host.hidden = true; App.setBackgroundInert(false); return;
  }
  host.hidden = false;
  App.setBackgroundInert(true);
  var focused = document.activeElement && document.activeElement.id;
  var putBack = catScrollKeep();
  var svPutBack = svScrollKeep();
  var d = repo.data;
  var onCatalogue = repo.view === 'catalogue';
  var onArchive = repo.view === 'archive', onActivity = repo.view === 'activity';
  var onRegister = repo.view === 'proposals', onUncalled = repo.view === 'uncalled';
  var onOverlays = repo.view === 'overlays', onFees = repo.view === 'fees';
  var onNotices = repo.view === 'notices', onMinimums = repo.view === 'minimums', onQuestions = repo.view === 'conditions';
  var onAccount = repo.view === 'accountOpening', onClassOrder = repo.view === 'classOrder', onTypes = repo.view === 'types', onFxh = repo.view === 'fxHedging';
  var onSleeves = !onCatalogue && !onArchive && !onActivity && !onRegister && !onUncalled && !onOverlays && !onFees && !onNotices && !onQuestions && !onMinimums && !onAccount && !onClassOrder && !onTypes && !onFxh;

  /* The header's navigation (D212): five places, the plain ones a button
     and the rest a menu that opens on hover (or on focus, for the keyboard
     and a touch), whose button names the page it is on. It replaced one
     strip of eleven tabs (A1), which no longer fitted once grouped. */
  var header = '<div class="repo-h"><h2 id="repoTitle" class="dlg-shout">Repository</h2>'
    + '<nav class="repo-nav" aria-label="Repository">' + repoNavHtml(d) + '</nav>';
  if (d) {
    /* what the date is OF (A3): it is the product catalogue's, and on the
       sleeves view it sat directly over a sleeve carrying its own saved-on
       line, where an unlabelled date reads as that sleeve's */
    header += exportLockHtml(d)
      + '<span class="repo-src">Catalogue last edited ' + esc(shortDate(d.catalogue.lastEditedAt)) + '</span>';
  }
  header += '<button type="button" class="dlg-close" id="repoclose" data-repoclose aria-label="Close">×</button></div>';

  var body;
  if (!d) {
    body = '<div class="repo-b"><p class="repo-loading">' + (repo.error ? '' : 'Loading the repository…') + '</p></div>';
  } else if (onCatalogue) {
    body = catalogueViewHtml();
  } else if (onArchive) {
    body = archiveViewHtml();
  } else if (onActivity) {
    body = activityViewHtml();
  } else if (onRegister) {
    body = registerViewHtml();
  } else if (onUncalled) {
    body = uncalledViewHtml();
  } else if (onOverlays) {
    body = overlaysViewHtml();
  } else if (onFees) {
    body = feesViewHtml();
  } else if (onNotices) {
    body = noticesViewHtml();
  } else if (onQuestions) {
    body = questionsViewHtml();
  } else if (onMinimums) {
    body = minimumsViewHtml();
  } else if (onAccount) {
    body = accountOpeningViewHtml();
  } else if (onClassOrder) {
    body = classOrderViewHtml();
  } else if (onTypes) {
    body = typesViewHtml();
  } else if (onFxh) {
    body = fxHedgingViewHtml();
  } else {
    body = sleevesViewHtml();
  }
  /* the import dialog, over whichever view opened it (D165, D166) */
  if (imp) body += impDialogHtml();

  var leaving = '';
  if (repo.leaving) {
    leaving = '<div class="repo-notice" role="alertdialog" aria-live="assertive">'
      + '<span>You have unsaved changes to ' + esc(svDraftWords()) + '.</span>'
      + '<button type="button" class="btn" data-repokeep>Keep editing</button>'
      + '<button type="button" class="btn btn-danger" data-repodiscard>Discard changes</button></div>';
  }

  var footer;
  if (onArchive && d) {
    footer = arcFooterHtml();
  } else if (onActivity && d) {
    footer = actFooterHtml();
  } else if (onRegister && d) {
    footer = regFooterHtml();
  } else if (onUncalled) {
    footer = uncalledFooterHtml();
  } else if (onClassOrder) {
    footer = classOrderFooterHtml();
  } else if (onTypes) {
    footer = typesFooterHtml();
  } else if (onFxh) {
    footer = fxHedgingFooterHtml();
  } else if (onOverlays) {
    footer = overlaysFooterHtml();
  } else if (onFees) {
    footer = feesFooterHtml();
  } else if (onCatalogue && d) {
    footer = catKeysHtml()
      + '<div class="repo-f cat-f">' + catTrayHtml()
      + (repo.error ? '<span class="md-err" role="alert">' + esc(repo.error) + '</span>' : '')
      + '</div>';
  } else {
    /* Save lives with the sleeve it saves - the bar over the page in Cards,
       the drawer's footer in Table (D156) - so the footer only says what the
       library holds, in words rather than as a file name */
    var editingNow = !!repo.draft && svEditing(repo.draft, sv.editing, repo.dirty)
      && (sv.mode === 'table' ? sv.drawer : sv.level === 2);
    footer = '<div class="repo-f">'
      + (d ? '<span class="repo-src">' + d.store.sleeves + ' sleeves in the library \u00b7 '
          + (d.store.revisions || 0) + ' versions on record'
          + (d.store.archived ? ' \u00b7 ' + d.store.archived + ' in the Archive' : '') + '</span>' : '')
      + '<span class="spacer"></span>'
      + (repo.error && !editingNow ? '<span class="md-err" role="alert">' + esc(repo.error) + '</span>' : '')
      + '</div>';
  }

  /* the page, labelled by the header's button it is under (G1, D212) */
  body = '<div id="repoPanel" role="region" aria-labelledby="repotab-' + repo.view + '">'
    + body + '</div>';

  host.innerHTML = '<div class="scrim" data-reposcrim></div>'
    + '<div class="dialog repo' + (onCatalogue ? ' catalogue' : '') + (onArchive ? ' archive' : '') + (onActivity ? ' activity' : '') + (onRegister ? ' register' : '')
    + (onUncalled ? ' uncalled' : '') + (onClassOrder ? ' uncalled classorder' : '') + (onTypes ? ' uncalled types' : '') + (onFxh ? ' uncalled fxh' : '') + (onOverlays ? ' uncalled overlays' : '') + (onFees ? ' uncalled fees' : '') + (onSleeves ? ' sleeves' : '') + '" role="dialog" aria-modal="true" aria-labelledby="repoTitle">'
    + header + leaving + body + footer
    + '<div class="repo-grip" data-repogrip title="Drag to resize. Double-click for the usual size." aria-hidden="true"></div></div>';
  applyRepoSize();
  syncHash();
  if (onOverlays) ovlAfterRender();
  keepDraft();                  /* the local copy follows the draft (F1) */
  putBack(); catEdge(); catPlacePop(); svPutBack();

  if (focused) {
    var again = document.getElementById(focused);
    if (again && again.focus) {
      /* the catalogue has just put its own scroll back, and a band's button
         taking focus must not move it again */
      again.focus(onCatalogue ? { preventScroll: true } : undefined);
      if ((again.id === 'repoSearch' || again.id === 'catSearch' || again.id === 'arcSearch' || again.id === 'actSearch' || again.id === 'regSearch') && again.setSelectionRange && again.type !== 'search') {
        var end = again.value.length; again.setSelectionRange(end, end);
      }
    }
  }
  /* the Sleeves view's own focus, after the restore above (D156) */
  if (onSleeves) svAfterRender();
}

function updateTotals() {
  var tot = document.getElementById('repoTotal'); if (tot) tot.innerHTML = totalHtml();
  document.querySelectorAll('#repoDialog [data-reposave]').forEach(function (b) {
    b.disabled = !(repo.dirty && !draftProblems().length && !repo.saving);
  });
  /* typing is a partial redraw, so the editing controls have to be told (F2) */
  svRefreshControls();
  ncRefresh();
  neRefresh();
  keepDraft();
  var probs = document.querySelector('.repo-problems');
  if (probs) probs.remove();
}
function updatePickerList() {
  var list = document.getElementById('repoPickerList'); if (!list) return;
  list.innerHTML = pickerListHtml();
  var box = document.getElementById('repoSearch');
  if (box) box.setAttribute('aria-activedescendant', 'repoOpt' + repo.picker.index);
}
/* A keystroke in the search waits a moment for the next (D300): one redraw
   for a word typed, not one a letter. */
var CAT_TYPE_PAUSE = 120, catTypeTimer = null;
function catTyped() {
  window.clearTimeout(catTypeTimer);
  catTypeTimer = window.setTimeout(function () {
    catTypeTimer = null;
    if (repo.open && repo.view === 'catalogue') updateCatalogue();
  }, CAT_TYPE_PAUSE);
}
/* typing in the catalogue's search redraws the rows, the facet counts, the
   count line and the tray - never the search box, so the caret stays put */
function updateCatalogue() {
  var putBack = catScrollKeep();
  var table = document.getElementById('catTbl');
  if (table) {
    [].slice.call(table.tBodies).forEach(function (b) { table.removeChild(b); });
    table.insertAdjacentHTML('beforeend', catBodyHtml());
    /* the head's tick-all box counts the rows shown (D234) */
    var all = table.querySelector('thead th.pinc'); if (all) all.innerHTML = catPinAllHtml();
    /* each header's funnel says whether its column filters (D301) */
    [].slice.call(table.querySelectorAll('thead [data-catfilt]')).forEach(function (b) {
      var on = catColumnFiltered(b.getAttribute('data-catfilt'));
      b.classList.toggle('on', on);
    });
  }
  /* an open column's list counts again; its boxes are left as typed */
  var flist = document.getElementById('catFList'), fkey = catFiltOpenKey(), fhead = document.getElementById('catFHead');
  if (flist && fkey) flist.innerHTML = catFiltListHtml(fkey);
  if (fhead && fkey) fhead.innerHTML = catFiltHeadHtml(fkey);
  var facets = document.getElementById('catFacets'); if (facets) facets.outerHTML = catFacetsHtml();
  var count = document.getElementById('catCount'); if (count) count.innerHTML = catCountText();
  var foldAll = document.getElementById('catFoldAll'); if (foldAll) foldAll.innerHTML = catFoldAllHtml();
  var tray = document.getElementById('catTray'); if (tray) tray.outerHTML = catTrayHtml();
  syncHash();
  putBack(); catEdge(); catPlacePop();
}
/* A redraw replaces the boxes that scroll, and a new box starts at its top:
   a pin far down the list, or a facet ticked at the foot of the rail, threw
   the reader back to the start. What was scrolled is put back where it was. */
function catScrollKeep() {
  var saved = ['catTblWrap', 'catFacets'].map(function (id) {
    var el = document.getElementById(id);
    return el ? { id: id, top: el.scrollTop, left: el.scrollLeft } : null;
  });
  return function () {
    saved.forEach(function (s) {
      var el = s && document.getElementById(s.id);
      if (el) { el.scrollTop = s.top; el.scrollLeft = s.left; }
    });
  };
}
function catScrollTo(top) {
  var wrap = document.getElementById('catTblWrap'); if (wrap) wrap.scrollTop = Math.max(0, top);
}
/* the header, and banded the band under it, stand over the rows: the
   stylesheet's scroll-padding keeps the cursor's row clear of both */
function catScrollCursorIntoView(block) {
  var row = catCursorRow();
  if (row && row.scrollIntoView) row.scrollIntoView({ block: block || 'nearest', inline: 'nearest' });
}
/* The shadow at the table's right edge (D99), for as long as there are
   columns beyond it. Placed from the box as measured, so it sits inside a
   classic scrollbar and against the chevron column, whatever their widths. */
function catEdge() {
  var wrap = document.getElementById('catTblWrap'), edge = document.getElementById('catMore');
  if (!wrap || !edge) return;
  var go = wrap.querySelector('th.go');
  edge.style.right = (wrap.offsetWidth - wrap.clientWidth + (go ? go.offsetWidth : 0)) + 'px';
  edge.style.bottom = (wrap.offsetHeight - wrap.clientHeight) + 'px';
  edge.classList.toggle('on', wrap.scrollWidth - wrap.clientWidth - wrap.scrollLeft > 1);
}

/* ---- the entry points --------------------------------------------------- */
/* ---- the way in from the landing page (D106) ------------------------------
   The console has never needed a scenario - it opens cold at #repository and
   works - but the only visible entry was the rail's admin bar, and the rail
   is display:none on the landing page. So an admin arriving to maintain the
   library had to know a URL fragment, or start a proposal they did not want
   in order to reveal the way to the thing they did.

   The strip says whose session this is before it says what the session
   opens: a row that appears for some people and not others should explain
   why it is there, and on a shared machine it also answers "am I still
   signed in as them". It opens the Repository, and the header's menus take
   the admin on from there (D212, D213): naming every view here repeated the
   header beside it. */
function renderLandingAdmin(show) {
  var host = document.getElementById('lpadmin'); if (!host) return;
  /* Only on the landing page: in the workspace the rail carries the same two
     entry points, and a second copy under the document would be furniture. */
  var on = show && App.phase() !== 'workspace';
  host.hidden = !on;
  if (!on) { host.innerHTML = ''; return; }
  var who = App.opt('capabilities.user', '');
  var html = '<div class="lp-admin-who"><span class="lp-admin-role">Admin</span>'
    + (who ? '<span>Signed in as <b>' + esc(who) + '</b></span>'
           : '<span>You can maintain the library</span>')
    + '</div>'
    + '<nav class="lp-admin-links" aria-label="The library">'
    /* a real anchor at the hash the console answers to, so a middle click
       opens a second tab and a copied link still works */
    + '<a href="#repository" data-repoopen="repository">Repository</a>'
    + '</nav>';
  if (host.innerHTML !== html) host.innerHTML = html;
}

function renderEntryLinks() {
  var show = canAdmin();
  /* the whole bar, not the individual buttons: an empty bordered strip would
     be worse than no strip (D62) */
  var bar = document.getElementById('railadmin');
  if (bar) bar.hidden = !show;
  renderLandingAdmin(show);
  if (!repo.bootChecked && (typeof App.schemaReady !== 'function' || App.schemaReady())) {
    repo.bootChecked = true;
    if (show && window.location.hash.indexOf('#repository') === 0) openRepository(null, 'sleeves');
    if (show && window.location.hash.indexOf('#catalogue') === 0) {
      catFromHash(window.location.hash);
      openRepository(null, 'catalogue');
    }
    if (show && window.location.hash.indexOf('#archive') === 0) {
      arcFromHash(window.location.hash);
      openRepository(null, 'archive');
    }
    if (show && window.location.hash.indexOf('#activity') === 0) {
      actFromHash(window.location.hash);
      openRepository(null, 'activity');
    }
    if (show && window.location.hash.indexOf('#proposals') === 0) {
      regFromHash(window.location.hash);
      openRepository(null, 'proposals');
    }
    if (show && window.location.hash.indexOf('#uncalled') === 0) openRepository(null, 'uncalled');
    if (show && window.location.hash.indexOf('#overlays') === 0) openRepository(null, 'overlays');
    if (show && window.location.hash.indexOf('#fees') === 0) openRepository(null, 'fees');
    if (show && (window.location.hash.indexOf('#notices') === 0 || window.location.hash.indexOf('#marketing') === 0)) openRepository(null, 'notices');
    if (show && window.location.hash.indexOf('#conditions') === 0) openRepository(null, 'conditions');
    if (show && window.location.hash.indexOf('#minimums') === 0) openRepository(null, 'minimums');
    if (show && window.location.hash.indexOf('#classOrder') === 0) openRepository(null, 'classOrder');
    if (show && window.location.hash.indexOf('#types') === 0) openRepository(null, 'types');
    if (show && window.location.hash.indexOf('#fxHedging') === 0) openRepository(null, 'fxHedging');
    if (show && window.location.hash.indexOf('#account-opening') === 0) openRepository(null, 'accountOpening');
    /* straight onto the MAP benchmarks (D211) */
    if (show && window.location.hash.indexOf('#map-benchmarks') === 0) { ao.view = 'benchmarks'; openRepository(null, 'accountOpening'); }
  }
}

/* The fee card, if something opens it above this dialog.
   Closing it releases the page's inert state, which this dialog still needs;
   watching the card's host puts it back. */
(function watchFeeDialog() {
  var feeHost = document.getElementById('feeDialog');
  if (!feeHost || typeof MutationObserver === 'undefined') return;
  new MutationObserver(function () {
    if (feeHost.hidden && repo.open) {
      App.setBackgroundInert(true);
    }
  }).observe(feeHost, { attributes: true, attributeFilter: ['hidden'] });
})();

/* ---- the Uncalled Capital Allocation view (D148, D149) -------------------
   How a private-markets commitment is held until capital is called. The default
   split applies to every implementation type; a type may carry its own. The
   weights are percentages to four places adding up to exactly 100, and only a
   category every private-markets book holds may take a share - the server
   says which, with the count, and refuses the rest; the checks here only
   save a round trip. Every change carries a note and adds a revision. */
var FUND_PLACES = 4;

async function loadFunding() {
  fund.busy = true; fund.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/funding');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the funding split (' + r.status + ')'));
    fund.data = r.body; fund.loaded = true;
    if (fund.scope !== '*' && fund.data.variants.indexOf(fund.scope) === -1) fund.scope = '*';
  } catch (err) { fund.error = err.message; }
  fund.busy = false;
  render();
  loadFundingHistory();
}

async function loadFundingHistory() {
  var scope = fund.scope;
  fund.historyBusy = true;
  try {
    var r = await api('GET', '/scenario/repository/funding/history?scope=' + encodeURIComponent(scope));
    if (r && r.ok && scope === fund.scope) fund.history = { scope: scope, entries: r.body.history || [] };
  } catch (err) { /* the history is a side panel; the split itself still shows */ }
  fund.historyBusy = false;
  if (repo.open && repo.view === 'uncalled') render();
}

/* the split in force for the chosen scope, and whether it is the default
   split standing in for a type with none of its own */
function fundInForce() {
  var d = fund.data; if (!d) return null;
  if (fund.scope === '*') return { entry: d.house, inherited: false };
  var own = (d.overrides || {})[fund.scope];
  return own ? { entry: own, inherited: false } : { entry: d.house, inherited: true };
}
function fundRowsFrom(entry) {
  return (entry && entry.destinations || []).map(function (x) {
    return { category: x.category, weight: String(x.weightPct) };
  });
}
/* the rows on screen: the draft while there is one, else the split in force */
function fundRows() {
  if (fund.draft) return fund.draft;
  var now = fundInForce();
  return now ? fundRowsFrom(now.entry) : [];
}
function fundDirty() {
  if (!fund.draft) return false;
  var now = fundInForce();
  if (!now || now.inherited) return true;          /* a new override is a change */
  var was = fundRowsFrom(now.entry);
  if (was.length !== fund.draft.length) return true;
  return fund.draft.some(function (row, i) {
    return row.category !== was[i].category || parseFloat(row.weight) !== parseFloat(was[i].weight);
  });
}
function fundEligible() { return (fund.data && fund.data.eligible) || []; }
function fundUnits(text) {
  var v = parseFloat(String(text).replace(/[%,\s]/g, ''));
  return isFinite(v) ? v : NaN;
}
/* what the server would refuse, in its words, so Save stays off until none */
function fundProblems(rows) {
  var out = [], seen = {}, units = 0, scale = Math.pow(10, FUND_PLACES);
  var byName = {}; fundEligible().forEach(function (e) { byName[e.category] = e; });
  if (!rows.length) out.push('Name at least one category to hold the money.');
  var most = (fund.data && fund.data.maxDestinations) || 3;
  if (rows.length > most) out.push('At most ' + most + ' categories can hold the money.');
  rows.forEach(function (row) {
    var name = row.category;
    if (seen[name]) out.push(name + ' is named twice.');
    seen[name] = 1;
    var e = byName[name];
    if (e && !e.eligible) {
      out.push(name + ' is held by only ' + e.heldBy + ' of the ' + e.of + ' private-markets portfolios; the other '
        + (e.of - e.heldBy) + ' would have nowhere to put its share.');
    }
    var w = fundUnits(row.weight);
    if (!(w > 0)) { out.push('Give ' + name + ' a weight above zero.'); return; }
    if (w > 100) out.push(name + '’s weight is over 100%.');
    if (Math.abs(w * scale - Math.round(w * scale)) > 1e-6) out.push(name + '’s weight has more than ' + FUND_PLACES + ' decimal places.');
    units += Math.round(w * scale);
  });
  if (rows.length && units !== 100 * scale && !out.some(function (m) { return /above zero/.test(m); })) {
    out.push('The weights add up to ' + (units / scale).toFixed(FUND_PLACES) + '%; they must add up to exactly 100%.');
  }
  return out;
}
function fundTotalText(rows) {
  var scale = Math.pow(10, FUND_PLACES), units = 0;
  rows.forEach(function (row) { var w = fundUnits(row.weight); if (w > 0) units += Math.round(w * scale); });
  return (units / scale).toFixed(FUND_PLACES) + '%';
}
/* the rule in words: what a 10% commitment is held as until called */
function fundExample(rows) {
  if (fundProblems(rows).length) return '';
  return 'A 10.00% commitment is held '
    + rows.map(function (row) {
        return (fundUnits(row.weight) / 10).toFixed(2) + '% in ' + esc(row.category);
      }).join(' and ') + ' until capital is called.';
}
var FUND_COLOURS = ['#2A78D6', '#1BAF7A', '#EB6834'];
function fundBarHtml(rows) {
  var total = 0; rows.forEach(function (r) { var w = fundUnits(r.weight); if (w > 0) total += w; });
  if (!(total > 0)) return '';
  return rows.map(function (r, i) {
    var w = fundUnits(r.weight); if (!(w > 0)) return '';
    return '<span style="width:' + (w / total * 100) + '%;background:' + FUND_COLOURS[i % 3] + '">'
      + esc(String(+w.toFixed(FUND_PLACES))) + '%</span>';
  }).join('');
}

/* ---- the conditions (D264) -----------------------------------
   What a product needs to be told before a proposal holds it, as tiles: the
   product, the question it asks, and each answer with the mandate code or
   share class it stands for - the map a PWA never sees. A tile opens the
   condition's editor, with the card as the PWA will see it beside the form.
   Every save is a revision of the whole list, with an optional note; a
   condition removed stays in the history, and an earlier revision can be
   put back. */
var qst = { editing: null, draft: null, note: '', saving: false, error: null, flash: '', history: null, askRemove: false };

function qstData() { return (repo.data && repo.data.constructionConditions) || { revision: 0, conditions: [], products: [] }; }
function qstList() { return qstData().conditions || []; }
function qstProduct(id) { return (qstData().products || []).filter(function (p) { return p.id === id; })[0] || null; }
function qstProductName(id) { var p = qstProduct(id); return p ? p.name : id; }
function qstTargets(id) { var p = qstProduct(id); return p ? p.targets || [] : []; }
/* what an answer stands for, in a word: a mandate code, or a fund's share class */
function qstWhat(id) { var p = qstProduct(id); return p && !p.sma ? 'share class' : 'mandate code'; }
function qstBlank() {
  return { id: '', productId: '', active: true, context: '', words: '', help: '',
           answers: [{ id: '', label: '', target: '' }, { id: '', label: '', target: '' }] };
}
function qstStored(id) { return qstList().filter(function (q) { return q.id === id; })[0] || null; }
/* the condition of *productId*, in force or disabled, or null */
function qstFor(productId) { return qstList().filter(function (q) { return q.productId === productId; })[0] || null; }
/* a condition as the form holds it: what the admin may change, no more */
function qstDraftOf(q) {
  return { id: q.id || '', productId: q.productId || '', active: q.active !== false, context: q.context || '', words: q.words || '', help: q.help || '',
           answers: (q.answers || []).map(function (a) { return { id: a.id || '', label: a.label || '', target: a.target || '' }; }) };
}
function qstDirty() {
  if (!qst.editing || !qst.draft) return false;
  var was = qst.editing === 'new' ? qstBlank() : qstDraftOf(qstStored(qst.editing) || qstBlank());
  return JSON.stringify(qst.draft) !== JSON.stringify(was) || !!qst.note.trim();
}
function qstOpen(id, productId) {
  var found = id === 'new' ? qstBlank() : qstStored(id);
  if (!found) return;
  qst.editing = id; qst.draft = qstDraftOf(found); qst.note = ''; qst.error = null; qst.flash = ''; qst.askRemove = false;
  if (id === 'new' && productId) qst.draft.productId = productId;
  sv.focus = id === 'new' && !productId ? '#qstProduct' : '#qstWords'; render();
}
function qstClose() { qst.editing = null; qst.draft = null; qst.note = ''; qst.error = null; qst.askRemove = false; }
/* the mandates of a condition's product that no answer stands for */
function qstUnmapped(q) {
  var used = (q.answers || []).map(function (a) { return String(a.target || '').toLowerCase(); });
  return qstTargets(q.productId).filter(function (t) { return used.indexOf(t.value.toLowerCase()) === -1; });
}
function qstUnmappedWords(q) {
  var left = qstUnmapped(q);
  if (!left.length) return '';
  return left.map(function (t) { return t.value; }).join(', ') + (left.length === 1 ? ' is' : ' are')
    + ' the answer to nothing, so no proposal holds ' + (left.length === 1 ? 'it' : 'them') + ' while the condition is in force.';
}
/* the answers and what each stands for, as a list: the map */
function qstMapHtml(q) {
  return '<ul class="qst-map">' + (q.answers || []).map(function (a) {
    return '<li><b>' + esc(a.label) + '</b> <span aria-hidden="true">→</span><span class="sr-only"> holds </span> <span class="qst-code">' + esc(a.target) + '</span></li>';
  }).join('') + '</ul>';
}

/* ---- rendering: the tiles ---- */
function qstTileHtml(q) {
  var gone = !qstProduct(q.productId), left = gone ? '' : qstUnmappedWords(q);
  return '<li class="ntc-tile qst-tile' + (q.active ? '' : ' is-off') + '">'
    + '<div class="ntc-pills"><span class="ntc-pill ' + (q.active ? 'live' : 'off') + '">' + (q.active ? 'Active' : 'Disabled') + '</span>'
    + (gone ? '<span class="ntc-pill off">Product withdrawn</span>' : '<span class="ntc-pill act">' + esc(qstWhat(q.productId)) + '</span>') + '</div>'
    + '<h4>' + esc(qstProductName(q.productId)) + '</h4>'
    + '<p class="ntc-when">“' + esc(q.words) + '”</p>'
    + qstMapHtml(q)
    + (left ? '<p class="qst-left">' + esc(left) + '</p>' : '')
    + '<div class="ntc-foot"><button type="button" class="btn" data-qstedit="' + esc(q.id) + '"' + (gone ? ' disabled' : '') + '>Edit</button>'
    + '<button type="button" class="btn btn-ghost" data-qsttoggle="' + esc(q.id) + '"' + (qst.saving || gone ? ' disabled' : '') + '>'
    + (q.active ? 'Disable' : 'Make active') + '</button></div>'
    + '</li>';
}
function qstHistoryHtml() {
  if (qst.history === null) return '<p class="repo-loading">Loading the history…</p>';
  if (!qst.history.length) return '<p class="sv-hint">Nothing saved yet.</p>';
  return '<ol class="ent-hist">' + qst.history.map(function (h) {
    return '<li><b>Revision ' + h.revision + '</b> · ' + esc(shortDateTime(h.at)) + (h.actor ? ' · ' + esc(h.actor) : '')
      + (h.current ? ' <span class="sv-chip info">in force</span>'
         : ' <button type="button" class="cat-link" data-qstrestore="' + h.revision + '">Restore this revision</button>')
      + '<small>' + esc((h.changes && h.changes.length ? h.changes.join('; ') : h.action) + (h.note ? ' — ' + h.note : '')) + '</small></li>';
  }).join('') + '</ol>';
}
function questionsViewHtml() {
  if (qst.editing && qst.draft) return qstEditorHtml();
  var d = qstData(), all = qstList();
  return '<div class="repo-b ent-b ntc-b qst-b">'
    + '<p class="ent-lead">A condition belongs to one product. It asks the PWA a question when that product goes into a proposal - a sleeve holding it attached, '
    + 'or the product added to a custom sleeve or a custom portfolio - and the answer decides which of the product’s mandate codes, or for a fund which '
    + 'share class, the proposal holds. The PWA sees the question and its answers, never what each stands for. It is asked once a product, '
    + 'the download waits for the answer, and the register keeps it with who gave it.</p>'
    + (qst.flash ? '<p class="prd-flash" role="status">' + esc(qst.flash) + '</p>' : '')
    + (qst.error ? '<p class="md-err" role="alert">' + esc(qst.error) + '</p>' : '')
    + '<ul class="ntc-tiles" id="qstTiles">' + all.map(qstTileHtml).join('')
    + '<li class="ntc-tile ntc-add"><button type="button" class="btn btn-primary" data-qstnew>+ New condition</button></li></ul>'
    + '<p class="sv-hint">Revision ' + (d.revision || 0) + (d.updatedBy ? ', saved by ' + esc(d.updatedBy) + ' ' + esc(shortDateTime(d.updatedAt)) : '') + '</p>'
    + '<h3 class="sv-h3">History</h3>' + qstHistoryHtml()
    + '</div>';
}

/* ---- rendering: the editor ---- */
function qstPreviewHtml(q) {
  return '<div class="ntc-prev qst-prev" id="qstPreview"><p class="mkt-eyebrow">Additional info needed</p>'
    + (q.context ? '<p class="qst-context">' + esc(q.context) + '</p>' : '')
    + '<h5>' + esc(q.words || 'The question') + '</h5>'
    + '<p class="qst-prev-p"><b>' + esc(q.productId ? qstProductName(q.productId) : 'The product') + '</b>.' + (q.help ? ' ' + esc(q.help) : '') + '</p>'
    + '<div class="qst-opts">' + q.answers.map(function (a) {
        return '<span class="qst-opt"><i></i>' + esc(a.label || 'An answer') + '</span>';
      }).join('') + '</div>'
    + '<div class="ntc-prev-acts"><span class="btn btn-primary">Continue</span><span class="btn btn-ghost">Cancel</span></div></div>';
}
function qstEditorHtml() {
  var d = qstData(), q = qst.draft, isNew = qst.editing === 'new';
  var taken = {};
  qstList().forEach(function (x) { if (x.id !== q.id) taken[x.productId] = true; });
  var options = (d.products || []).filter(function (p) { return !taken[p.id]; })
    .slice().sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
  var product = qstProduct(q.productId), targets = qstTargets(q.productId), what = qstWhat(q.productId);
  var min = d.minAnswers || 2, max = d.maxAnswers || 12, left = q.productId ? qstUnmappedWords(q) : '';
  var productBox = isNew
    ? '<select id="qstProduct" data-qstf="productId"><option value="">Choose a product…</option>'
      + options.map(function (p) {
          return '<option value="' + esc(p.id) + '"' + (p.id === q.productId ? ' selected' : '') + '>' + esc(p.name) + ' · ' + esc(p.vehicle || '')
            + ' · ' + p.targets.length + ' ' + (p.sma ? 'mandate code' : 'share class') + (p.targets.length === 1 ? '' : (p.sma ? 's' : 'es')) + '</option>';
        }).join('') + '</select>'
    : '<span class="prd-locked">' + esc(qstProductName(q.productId)) + '</span><small class="prd-hint">Fixed: the answers stand for this product’s own '
      + esc(what) + 's.</small>';
  var noTargets = q.productId && !targets.length
    ? '<p class="md-err" role="status">' + esc(qstProductName(q.productId)) + ' has no ' + esc(what) + (product && !product.sma ? ' with an ISIN' : '')
      + ' yet, so an answer has nothing to stand for. Give its ' + (product && !product.sma ? 'share classes their ISINs' : 'mandates their codes') + ' in the catalogue first.</p>' : '';
  var rows = q.answers.map(function (a, i) {
    var held = a.target && !targets.some(function (t) { return t.value.toLowerCase() === String(a.target).toLowerCase(); });
    return '<div class="qst-row"><span class="qst-n">' + (i + 1) + '</span>'
      + '<input type="text" data-qsta="' + i + '|label" maxlength="' + (d.labelMax || 80) + '" value="' + esc(a.label) + '" aria-label="Answer ' + (i + 1) + '" placeholder="' + (i === 0 ? 'For example: A partner' : 'An answer') + '">'
      + '<select data-qsta="' + i + '|target" aria-label="What answer ' + (i + 1) + ' holds"' + (targets.length ? '' : ' disabled') + '>'
      + '<option value="">' + (targets.length ? 'Choose the ' + esc(what) + '…' : 'Choose a product first') + '</option>'
      + targets.map(function (t) {
          return '<option value="' + esc(t.value) + '"' + (String(a.target).toLowerCase() === t.value.toLowerCase() ? ' selected' : '') + '>' + esc(t.label) + '</option>';
        }).join('')
      + (held ? '<option value="' + esc(a.target) + '" selected>' + esc(a.target) + ' (no longer on the product)</option>' : '')
      + '</select>'
      + '<span class="repo-mv"><button type="button" class="repo-mb" data-qstmv="' + i + '|-1"' + (i ? '' : ' disabled') + ' aria-label="Move answer ' + (i + 1) + ' up">↑</button>'
      + '<button type="button" class="repo-mb" data-qstmv="' + i + '|1"' + (i < q.answers.length - 1 ? '' : ' disabled') + ' aria-label="Move answer ' + (i + 1) + ' down">↓</button></span>'
      + '<button type="button" class="cat-link x" data-qstrm="' + i + '"' + (q.answers.length > min ? '' : ' disabled') + ' aria-label="Take off answer ' + (i + 1) + '" title="Take it off">×</button>'
      + '</div>';
  }).join('');
  return '<div class="repo-b ent-b ntc-b ntc-ed qst-b">'
    + '<p><button type="button" class="cat-link" data-qstback>← All conditions</button></p>'
    + '<h3 class="sv-h3">' + (isNew ? 'New condition' : 'Condition for ' + esc(qstProductName(q.productId))) + '</h3>'
    + '<div class="ntc-ed-g"><div class="ntc-form qst-form">'
    + '<div class="mkt-f"><label class="mkt-k" for="qstProduct">Product</label>' + productBox + '</div>'
    + noTargets
    + '<label class="ntc-check"><input type="checkbox" data-qstf="active"' + (q.active ? ' checked' : '') + '> Active: it is asked when the product goes into a proposal</label>'
    + '<div class="mkt-f"><label class="mkt-k" for="qstContext">Context <small>optional</small></label>'
    + '<textarea id="qstContext" data-qstf="context" rows="2" maxlength="' + (d.contextMax || 400) + '" placeholder="Shown at the top of the card, above the question. For example: UK TACs offers preferential fees for Partners of Goldman Sachs.">' + esc(q.context) + '</textarea></div>'
    + '<div class="mkt-f"><label class="mkt-k" for="qstWords">The question, as the PWA reads it</label>'
    + '<input type="text" id="qstWords" data-qstf="words" maxlength="' + (d.wordsMax || 200) + '" value="' + esc(q.words) + '" placeholder="For example: Who is this proposal for?"></div>'
    + '<div class="mkt-f"><label class="mkt-k" for="qstHelp">A line of help <small>optional</small></label>'
    + '<input type="text" id="qstHelp" data-qstf="help" maxlength="' + (d.helpMax || 300) + '" value="' + esc(q.help) + '" placeholder="Shown under the question"></div>'
    + '<div class="mkt-f"><span class="mkt-k">Answers</span>'
    + '<p class="sv-hint">Each answer holds one of the product’s ' + esc(what) + (what === 'share class' ? 'es' : 's') + '. Several answers may hold the same one. The PWA sees the answers, in this order, and never what they hold.</p>'
    + '<div class="qst-rows" role="group" aria-label="Answers"><div class="qst-row qst-hd" aria-hidden="true"><span></span><span>Answer</span><span>Holds <small>hidden from the PWA</small></span><span></span><span></span></div>'
    + rows + '</div>'
    + '<p><button type="button" class="btn" data-qstadd' + (q.answers.length < max ? '' : ' disabled') + '>+ Add an answer</button></p>'
    + (left ? '<p class="qst-left" role="status">' + esc(left) + '</p>' : '')
    + '</div>'
    + '</div><div class="ntc-side"><span class="mkt-k">As the PWA sees it</span>' + qstPreviewHtml(q) + '</div></div>'
    + (qst.error ? '<p class="md-err" role="alert">' + esc(qst.error) + '</p>' : '')
    + (qst.askRemove ? '<div class="prd-ask" role="alertdialog" aria-label="Remove the condition"><p>Remove the condition for ' + esc(qstProductName(q.productId))
        + '? It stops being asked, and a proposal holds the product as it did before there was one. It stays in the history, where it can be restored. '
        + 'Proposals already delivered keep the answer they recorded.</p>'
        + '<button type="button" class="btn btn-danger" data-qstremoveyes>Remove</button><button type="button" class="btn" data-qstunask>Keep it</button></div>' : '')
    + '<div class="ent-save"><label for="qstNote">Note <small>optional</small></label>'
    + '<input type="text" id="qstNote" data-qstnote maxlength="' + (d.noteMax || 240) + '" value="' + esc(qst.note) + '" placeholder="Why it is changing">'
    + '<button type="button" class="btn btn-primary" data-qstsave' + (qst.saving ? ' disabled' : '') + '>' + (qst.saving ? 'Saving…' : isNew ? 'Add the condition' : 'Save') + '</button>'
    + '<button type="button" class="btn" data-qstback>Cancel</button>'
    + (isNew ? '' : '<button type="button" class="btn btn-ghost prd-wd" data-qstremove>Remove</button>')
    + '</div></div>';
}

/* ---- a product's card: its condition, and the map (D264) ---- */
function prdQuestionHtml(p) {
  if (!p || p.withdrawn) return '';
  var q = qstFor(p.productId);
  if (!q) {
    /* a product with mandates to choose between may be given one */
    return qstTargets(p.productId).length > 1
      ? '<p class="prd-held qst-offer">This product has no condition, so every proposal holds it by the rule above. '
        + '<button type="button" class="cat-link" data-qstgo="new|' + esc(p.productId) + '">Add a condition to choose its ' + esc(qstWhat(p.productId)) + ' →</button></p>' : '';
  }
  var left = qstUnmappedWords(q);
  return '<div class="prd-lst-v qst-card"><div class="h">Condition <small>'
    + (q.active ? 'asked when the product goes into a proposal; the answer says which ' + esc(qstWhat(p.productId)) + ' is held'
                : 'disabled: not asked, and the product is held by the rule above') + '</small></div>'
    + (q.context ? '<p class="qst-ctx">' + esc(q.context) + '</p>' : '')
    + '<p class="qst-words">“' + esc(q.words) + '”' + (q.active ? '' : ' <span class="ntc-pill off">Disabled</span>') + '</p>'
    + qstMapHtml(q)
    + (left ? '<p class="qst-left">' + esc(left) + '</p>' : '')
    + '<p class="qst-go"><button type="button" class="cat-link" data-qstgo="' + esc(q.id) + '">Change it on the Conditions screen →</button></p></div>';
}

/* ---- writing ---- */
async function loadQuestions() {
  /* the list as it stands: a product's save may have carried a renamed code into it */
  var r = await api('GET', '/scenario/repository/construction-conditions');
  if (r && r.ok && repo.data) repo.data.constructionConditions = r.body;
  var h = await api('GET', '/scenario/repository/construction-conditions/history');
  qst.history = h && h.ok ? (h.body.history || []) : [];
  render();
}
async function qstWrite(list, note, done, path, extra) {
  if (qst.saving) return false;
  qst.saving = true; qst.error = null; render();
  var ok = false;
  try {
    var r = await api(path === 'revert' ? 'POST' : 'PUT', '/scenario/repository/construction-conditions' + (path === 'revert' ? '/revert' : ''),
                      Object.assign({ note: note || '', base: qstData().revision }, path === 'revert' ? extra : { conditions: list }));
    if (r && !r.ok) qst.error = r.body.error || ('Could not save the conditions (' + r.status + ')');
    else if (r) {
      repo.data.constructionConditions = r.body.constructionConditions;
      qst.flash = done + ' Revision ' + r.body.constructionConditions.revision + '.';
      qst.history = null; loadQuestions();
      ok = true;
    }
  } catch (err) { qst.error = err.message; }
  qst.saving = false; render();
  return ok;
}
/* the draft's own problem, before the server is asked: the first one */
function qstProblem(q) {
  if (!q.productId) return 'Choose the product the condition is for.';
  if (!String(q.words || '').trim()) return 'Give the question, as the PWA reads it.';
  var labels = {};
  for (var i = 0; i < q.answers.length; i += 1) {
    var label = String(q.answers[i].label || '').replace(/\s+/g, ' ').trim();
    if (!label) return 'Answer ' + (i + 1) + ' needs its words.';
    if (labels[label.toLowerCase()]) return 'Two answers say ' + label + '.';
    labels[label.toLowerCase()] = true;
    if (!q.answers[i].target) return 'Say which ' + qstWhat(q.productId) + ' the answer ' + label + ' holds.';
  }
  return '';
}
async function qstSave() {
  var q = qst.draft, problem = qstProblem(q);
  if (problem) { qst.error = problem; render(); return; }
  var list = qstList().map(qstDraftOf);
  var at = list.map(function (x) { return x.id; }).indexOf(qst.editing);
  if (qst.editing === 'new') list.push(q); else if (at !== -1) list[at] = q;
  var name = qstProductName(q.productId);
  if (await qstWrite(list, qst.note.trim(), 'The condition for ' + name + (qst.editing === 'new' ? ' was added.' : ' was saved.'))) { qstClose(); render(); }
}
async function qstRemove() {
  var q = qst.draft, list = qstList().filter(function (x) { return x.id !== qst.editing; }).map(qstDraftOf);
  if (await qstWrite(list, qst.note.trim(), 'The condition for ' + qstProductName(q.productId) + ' was removed: it is in the history.')) { qstClose(); render(); }
}
async function qstToggle(id) {
  var list = qstList().map(function (x) { var d = qstDraftOf(x); if (x.id === id) d.active = !d.active; return d; });
  var q = list.filter(function (x) { return x.id === id; })[0];
  await qstWrite(list, '', 'The condition for ' + qstProductName(q.productId) + (q.active ? ' is active.' : ' is disabled.'));
  sv.focus = '[data-qsttoggle="' + id + '"]'; render();
}
function qstClick(ds) {
  if (ds.qstgo !== undefined) {
    /* from a product's card: to its condition, or to a new one for it */
    var go = ds.qstgo.split('|');
    if (repo.view === 'catalogue' && prdDirty()) { prd.leaving = true; render(); return true; }
    switchView('conditions');
    if (repo.view === 'conditions') { if (go[0] === 'new') qstOpen('new', go[1]); else qstOpen(go[0]); }
    return true;
  }
  if (ds.qstnew !== undefined) { qstOpen('new'); return true; }
  if (ds.qstedit !== undefined) { qstOpen(ds.qstedit); return true; }
  if (ds.qsttoggle !== undefined) { qstToggle(ds.qsttoggle); return true; }
  if (ds.qstback !== undefined) { qstClose(); qst.flash = ''; render(); return true; }
  if (ds.qstsave !== undefined) { qstSave(); return true; }
  if (ds.qstremove !== undefined) { qst.askRemove = true; render(); return true; }
  if (ds.qstunask !== undefined) { qst.askRemove = false; render(); return true; }
  if (ds.qstremoveyes !== undefined) { qstRemove(); return true; }
  if (ds.qstrestore !== undefined) { qstWrite(null, '', 'Restored.', 'revert', { revision: parseInt(ds.qstrestore, 10) }); return true; }
  if (!qst.draft) return false;
  if (ds.qstadd !== undefined) {
    qst.draft.answers.push({ id: '', label: '', target: '' });
    qst.error = null; sv.focus = '[data-qsta="' + (qst.draft.answers.length - 1) + '|label"]'; render(); return true;
  }
  if (ds.qstrm !== undefined) {
    qst.draft.answers.splice(parseInt(ds.qstrm, 10), 1);
    qst.error = null; sv.focus = '[data-qstadd]'; render(); return true;
  }
  if (ds.qstmv !== undefined) {
    var mv = ds.qstmv.split('|'), from = parseInt(mv[0], 10), to = from + parseInt(mv[1], 10);
    if (to >= 0 && to < qst.draft.answers.length) {
      qst.draft.answers.splice(to, 0, qst.draft.answers.splice(from, 1)[0]);
      sv.focus = '[data-qstmv="' + to + '|' + mv[1] + '"]:not([disabled]),[data-qsta="' + to + '|label"]'; render();
    }
    return true;
  }
  return false;
}
function qstChange(ds, el) {
  if (!qst.draft) return false;
  if (ds.qstf === 'productId') {
    /* another product has other mandates: what the answers hold is chosen again */
    qst.draft.productId = el.value;
    qst.draft.answers.forEach(function (a) { a.target = ''; });
    qst.error = null; sv.focus = '#qstProduct'; render(); return true;
  }
  if (ds.qstf === 'active') { qst.draft.active = el.checked; sv.focus = '[data-qstf="active"]'; render(); return true; }
  if (ds.qsta !== undefined && el.tagName === 'SELECT') {
    var at = ds.qsta.split('|'), a = qst.draft.answers[parseInt(at[0], 10)];
    if (a) { a.target = el.value; qst.error = null; sv.focus = '[data-qsta="' + ds.qsta + '"]'; render(); }
    return true;
  }
  return false;
}
function qstInput(eds, el) {
  if (eds.qstnote !== undefined) { qst.note = el.value; return true; }
  if (!qst.draft) return false;
  if (eds.qstf === 'words' || eds.qstf === 'help' || eds.qstf === 'context') { qst.draft[eds.qstf] = el.value; }
  else if (eds.qsta !== undefined && el.tagName === 'INPUT') {
    var at = eds.qsta.split('|'), a = qst.draft.answers[parseInt(at[0], 10)];
    if (a) a.label = el.value;
  } else return false;
  var prev = document.getElementById('qstPreview'); if (prev) prev.outerHTML = qstPreviewHtml(qst.draft);
  return true;
}

/* ---- the notices (D199) ---------------------------------------------------
   The notices a PWA confirms before a sleeve or a product goes into a
   proposal, as tiles: each says what it is about and when it shows, whether
   it asks for a tick box, and whether it is Active. A tile opens the
   notice's editor, with the card as the PWA will see it beside the form.
   Every save is a revision of the whole list, with an optional note; a
   notice removed stays in the history, and an earlier revision can be put
   back. */
var ntc = { editing: null, draft: null, note: '', saving: false, error: null, flash: '', history: null,
            filter: 'all', query: '', kind: 'sleeveCategories', askRemove: false };
var NTC_KINDS = [['sleeveCategories', 'Sleeve category'], ['productCategories', 'Product category'],
                 ['assetClasses', 'Asset class'], ['products', 'Product']];

function ntcData() {
  return (repo.data && repo.data.notices) || { revision: 0, notices: [], vocabulary: {} };
}
function ntcList() { return ntcData().notices || []; }
function ntcProductName(id) {
  var p = ((ntcData().vocabulary || {}).products || []).filter(function (x) { return x.id === id; })[0];
  return p ? p.name : id;
}
/* when a notice shows, in words: "a sleeve in Hedge Funds or a product of
   the asset class Global Macro" */
function ntcAboutWords(about) {
  about = about || {};
  var bits = [];
  if ((about.sleeveCategories || []).length) bits.push('a sleeve in ' + about.sleeveCategories.join(', '));
  if ((about.productCategories || []).length) bits.push('a product in the category ' + about.productCategories.join(', '));
  if ((about.assetClasses || []).length) bits.push('a product of the asset class ' + about.assetClasses.join(', '));
  if ((about.products || []).length) bits.push((about.products.length === 1 ? 'the product ' : 'the products ')
    + about.products.map(ntcProductName).join(', '));
  return bits.length ? bits.join(' or ') : 'nothing yet';
}
function ntcBlank() {
  return { id: '', name: '', active: true, title: '', body: '', tick: false, tickWords: '',
           about: { sleeveCategories: [], productCategories: [], assetClasses: [], products: [] } };
}
function ntcDirty() {
  if (!ntc.editing || !ntc.draft) return false;
  var was = ntc.editing === 'new' ? ntcBlank() : ntcList().filter(function (n) { return n.id === ntc.editing; })[0];
  return JSON.stringify(ntc.draft) !== JSON.stringify(was) || !!ntc.note.trim();
}
function ntcOpen(id) {
  var found = id === 'new' ? ntcBlank() : ntcList().filter(function (n) { return n.id === id; })[0];
  if (!found) return;
  ntc.editing = id; ntc.draft = JSON.parse(JSON.stringify(found)); ntc.note = ''; ntc.error = null;
  ntc.flash = ''; ntc.askRemove = false; ntc.kind = 'sleeveCategories';
  sv.focus = '#ntcName'; render();
}
function ntcClose() { ntc.editing = null; ntc.draft = null; ntc.note = ''; ntc.error = null; ntc.askRemove = false; }

/* ---- rendering: the tiles ---- */
function ntcTileHtml(n) {
  return '<li class="ntc-tile' + (n.active ? '' : ' is-off') + '">'
    + '<div class="ntc-pills"><span class="ntc-pill ' + (n.active ? 'live' : 'off') + '">' + (n.active ? 'Active' : 'Disabled') + '</span>'
    + '<span class="ntc-pill act">' + (n.tick ? 'Tick + confirm' : 'Confirm') + '</span></div>'
    + '<h4>' + esc(n.name) + '</h4>'
    + '<p class="ntc-when">When ' + esc(ntcAboutWords(n.about)) + ' is attached</p>'
    + '<p class="ntc-title">' + esc(n.title) + '</p>'
    + '<div class="ntc-foot"><button type="button" class="btn" data-ntcedit="' + esc(n.id) + '">Edit</button>'
    + '<button type="button" class="btn btn-ghost" data-ntctoggle="' + esc(n.id) + '"' + (ntc.saving ? ' disabled' : '') + '>'
    + (n.active ? 'Disable' : 'Make active') + '</button></div>'
    + '</li>';
}
function ntcHistoryHtml() {
  if (ntc.history === null) return '<p class="repo-loading">Loading the history…</p>';
  if (!ntc.history.length) return '<p class="sv-hint">Nothing saved yet: these are the notices the tool started with.</p>';
  return '<ol class="ent-hist">' + ntc.history.map(function (h) {
    return '<li><b>Revision ' + h.revision + '</b> · ' + esc(shortDateTime(h.at)) + (h.actor ? ' · ' + esc(h.actor) : '')
      + (h.current ? ' <span class="sv-chip info">in force</span>'
         : ' <button type="button" class="cat-link" data-ntcrestore="' + h.revision + '">Restore this revision</button>')
      + '<small>' + esc((h.changes && h.changes.length ? h.changes.join('; ') : h.action) + (h.note ? ' — ' + h.note : '')) + '</small></li>';
  }).join('') + '</ol>';
}
function noticesViewHtml() {
  if (ntc.editing && ntc.draft) return ntcEditorHtml();
  var d = ntcData(), all = ntcList(), q = ntc.query.trim().toLowerCase();
  var on = all.filter(function (n) { return n.active; }).length;
  var shown = all.filter(function (n) {
    if (ntc.filter === 'active' && !n.active) return false;
    if (ntc.filter === 'off' && n.active) return false;
    return !q || [n.name, n.title, ntcAboutWords(n.about)].join(' ').toLowerCase().indexOf(q) !== -1;
  });
  var seg = [['all', 'All', all.length], ['active', 'Active', on], ['off', 'Disabled', all.length - on]];
  return '<div class="repo-b ent-b ntc-b">'
    + '<p class="ent-lead">A notice is shown to the PWA when a sleeve or a product it is about is attached to a proposal, '
    + 'and must be confirmed before it goes in; Cancel leaves it out. A notice may ask for a tick box first. Each is confirmed once a proposal, '
    + 'and the register keeps who confirmed it and when.</p>'
    + (ntc.flash ? '<p class="prd-flash" role="status">' + esc(ntc.flash) + '</p>' : '')
    + (ntc.error ? '<p class="md-err" role="alert">' + esc(ntc.error) + '</p>' : '')
    + '<div class="ntc-bar"><input type="search" id="ntcSearch" class="ntc-search" placeholder="Search notices…" aria-label="Search notices" value="' + esc(ntc.query) + '">'
    + '<div class="repo-seg" role="tablist" aria-label="Show">' + seg.map(function (x) {
        return '<button type="button" role="tab" data-ntcfilter="' + x[0] + '" aria-selected="' + (ntc.filter === x[0]) + '">' + x[1] + ' <span class="n">' + x[2] + '</span></button>';
      }).join('') + '</div></div>'
    + '<ul class="ntc-tiles" id="ntcTiles">' + shown.map(ntcTileHtml).join('')
    + '<li class="ntc-tile ntc-add"><button type="button" class="btn btn-primary" data-ntcnew>+ New notice</button></li></ul>'
    + (!shown.length && all.length ? '<p class="sv-hint">No notice matches.</p>' : '')
    + '<p class="sv-hint">Revision ' + (d.revision || 0) + (d.updatedBy ? ', saved by ' + esc(d.updatedBy) + ' ' + esc(shortDateTime(d.updatedAt)) : '') + '</p>'
    + '<h3 class="sv-h3">History</h3>' + ntcHistoryHtml()
    + '</div>';
}

/* ---- rendering: the editor ---- */
function ntcValuesFor(kind) {
  var v = ntcData().vocabulary || {};
  if (kind === 'products') return (v.products || []).slice().sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; })
    .map(function (p) { return [p.id, p.name]; });
  return (v[kind] || []).map(function (x) { return [x, x]; });
}
function ntcPreviewHtml(n) {
  var body = App.noticeBodyHtml ? App.noticeBodyHtml(n.body) : esc(n.body);
  return '<div class="ntc-prev" id="ntcPreview"><p class="mkt-eyebrow">Notice</p>'
    + '<h5>' + esc(n.title || 'The title') + '</h5>'
    + '<div class="mkt-text hf-text">' + (body || '<p class="sv-hint">The words the PWA confirms.</p>') + '</div>'
    + (n.tick ? '<label class="hf-tick"><input type="checkbox" disabled><span>' + esc(n.tickWords || 'The tick box words') + '</span></label>' : '')
    + '<div class="ntc-prev-acts"><span class="btn btn-primary"' + (n.tick ? ' aria-disabled="true" style="opacity:.45"' : '') + '>Confirm</span><span class="btn btn-ghost">Cancel</span></div></div>';
}
function ntcEditorHtml() {
  var d = ntcData(), n = ntc.draft, isNew = ntc.editing === 'new';
  var chosen = [].concat.apply([], NTC_KINDS.map(function (k) {
    return (n.about[k[0]] || []).map(function (v) {
      return '<span class="ntc-chip"><small>' + esc(k[1]) + '</small> ' + esc(k[0] === 'products' ? ntcProductName(v) : v)
        + '<button type="button" class="ntc-x" data-ntcrm="' + esc(k[0] + '|' + v) + '" aria-label="Take off ' + esc(v) + '">×</button></span>';
    });
  }));
  var have = n.about[ntc.kind] || [];
  var values = ntcValuesFor(ntc.kind).filter(function (x) { return have.indexOf(x[0]) === -1; });
  return '<div class="repo-b ent-b ntc-b ntc-ed">'
    + '<p><button type="button" class="cat-link" data-ntcback>← All notices</button></p>'
    + '<h3 class="sv-h3">' + (isNew ? 'New notice' : esc(n.name || 'Notice')) + '</h3>'
    + '<div class="ntc-ed-g"><div class="ntc-form">'
    + '<div class="mkt-f"><label class="mkt-k" for="ntcName">Name</label><input type="text" id="ntcName" data-ntcf="name" maxlength="' + (d.nameMax || 80) + '" value="' + esc(n.name) + '" placeholder="For example: Hedge funds · DNE eligibility"></div>'
    + '<label class="ntc-check"><input type="checkbox" data-ntcf="active"' + (n.active ? ' checked' : '') + '> Active: PWAs are shown it</label>'
    + '<div class="mkt-f"><span class="mkt-k">What it is about</span>'
    + '<p class="sv-hint">Shown when ' + esc(ntcAboutWords(n.about)) + ' is attached to a proposal.</p>'
    + '<div class="ntc-chips">' + (chosen.join('') || '<span class="sv-hint">Nothing yet.</span>') + '</div>'
    + '<div class="ntc-adder"><select id="ntcKind" aria-label="Kind">' + NTC_KINDS.map(function (k) {
        return '<option value="' + k[0] + '"' + (ntc.kind === k[0] ? ' selected' : '') + '>' + esc(k[1]) + '</option>';
      }).join('') + '</select>'
    + '<select id="ntcValue" aria-label="Which">' + (values.length ? values.map(function (x) {
        return '<option value="' + esc(x[0]) + '">' + esc(x[1]) + '</option>';
      }).join('') : '<option value="">Nothing more to add</option>') + '</select>'
    + '<button type="button" class="btn" data-ntcadd' + (values.length ? '' : ' disabled') + '>Add</button></div></div>'
    + '<div class="mkt-f"><label class="mkt-k" for="ntcTitle">Title</label><input type="text" id="ntcTitle" data-ntcf="title" maxlength="' + (d.titleMax || 160) + '" value="' + esc(n.title) + '"></div>'
    + '<div class="mkt-f"><label class="mkt-k" for="ntcBody">Words the PWA confirms</label>'
    + '<p class="sv-hint">A blank line starts a new paragraph; lines beginning 1. 2. are a numbered list; words between double asterisks, **like this**, are bold.</p>'
    + '<textarea id="ntcBody" data-ntcf="body" rows="12" maxlength="' + (d.bodyMax || 3000) + '">' + esc(n.body) + '</textarea></div>'
    + '<label class="ntc-check"><input type="checkbox" data-ntcf="tick"' + (n.tick ? ' checked' : '') + '> Ask for a tick box before Confirm</label>'
    + (n.tick ? '<div class="mkt-f"><label class="mkt-k" for="ntcTick">Tick box words</label><input type="text" id="ntcTick" data-ntcf="tickWords" maxlength="' + (d.tickMax || 300) + '" value="' + esc(n.tickWords) + '" placeholder="For example: I understand that I am responsible for completing these checks."></div>' : '')
    + '</div><div class="ntc-side"><span class="mkt-k">As the PWA sees it</span>' + ntcPreviewHtml(n) + '</div></div>'
    + (ntc.error ? '<p class="md-err" role="alert">' + esc(ntc.error) + '</p>' : '')
    + (ntc.askRemove ? '<div class="prd-ask" role="alertdialog" aria-label="Remove ' + esc(n.name) + '"><p>Remove ' + esc(n.name)
        + '? PWAs stop seeing it, and it stays in the history, where it can be restored. Its confirmations stay on the proposals that have them.</p>'
        + '<button type="button" class="btn btn-danger" data-ntcremoveyes>Remove</button><button type="button" class="btn" data-ntcunask>Keep it</button></div>' : '')
    + '<div class="ent-save"><label for="ntcNote">Note <small>optional</small></label>'
    + '<input type="text" id="ntcNote" data-ntcnote maxlength="' + (d.noteMax || 240) + '" value="' + esc(ntc.note) + '" placeholder="Why it is changing">'
    + '<button type="button" class="btn btn-primary" data-ntcsave' + (ntc.saving ? ' disabled' : '') + '>' + (ntc.saving ? 'Saving…' : isNew ? 'Add the notice' : 'Save') + '</button>'
    + '<button type="button" class="btn" data-ntcback>Cancel</button>'
    + (isNew ? '' : '<button type="button" class="btn btn-ghost prd-wd" data-ntcremove>Remove</button>')
    + '</div></div>';
}

/* ---- writing ---- */
async function loadNoticesHistory() {
  var r = await api('GET', '/scenario/repository/notices/history');
  ntc.history = r && r.ok ? (r.body.history || []) : [];
  render();
}
async function ntcWrite(list, note, done, path, extra) {
  if (ntc.saving) return false;
  ntc.saving = true; ntc.error = null; render();
  var ok = false;
  try {
    var r = await api(path === 'revert' ? 'POST' : 'PUT', '/scenario/repository/notices' + (path === 'revert' ? '/revert' : ''),
                      Object.assign({ note: note || '', base: ntcData().revision }, path === 'revert' ? extra : { notices: list }));
    if (r && !r.ok) ntc.error = r.body.error || ('Could not save the notices (' + r.status + ')');
    else if (r) {
      repo.data.notices = r.body.notices;
      ntc.flash = done + ' Revision ' + r.body.notices.revision + '.';
      ntc.history = null; loadNoticesHistory();
      ok = true;
    }
  } catch (err) { ntc.error = err.message; }
  ntc.saving = false; render();
  return ok;
}
async function ntcSave() {
  var n = ntc.draft, list = ntcList().slice();
  var at = list.map(function (x) { return x.id; }).indexOf(ntc.editing);
  if (ntc.editing === 'new') list.push(n); else if (at !== -1) list[at] = n;
  var name = n.name || 'The notice';
  if (await ntcWrite(list, ntc.note.trim(), (ntc.editing === 'new' ? name + ' added.' : name + ' saved.'))) { ntcClose(); render(); }
}
async function ntcRemove() {
  var n = ntc.draft, list = ntcList().filter(function (x) { return x.id !== ntc.editing; });
  if (await ntcWrite(list, ntc.note.trim(), n.name + ' removed: it is in the history.')) { ntcClose(); render(); }
}
async function ntcToggle(id) {
  var list = ntcList().map(function (x) { return x.id === id ? Object.assign({}, x, { active: !x.active }) : x; });
  var n = list.filter(function (x) { return x.id === id; })[0];
  await ntcWrite(list, '', n.name + (n.active ? ' is active.' : ' is disabled.'));
  sv.focus = '[data-ntctoggle="' + id + '"]'; render();
}
function ntcClick(ds) {
  if (ds.ntcnew !== undefined) { ntcOpen('new'); return true; }
  if (ds.ntcedit !== undefined) { ntcOpen(ds.ntcedit); return true; }
  if (ds.ntctoggle !== undefined) { ntcToggle(ds.ntctoggle); return true; }
  if (ds.ntcfilter !== undefined) { ntc.filter = ds.ntcfilter; render(); return true; }
  if (ds.ntcback !== undefined) { ntcClose(); ntc.flash = ''; render(); return true; }
  if (ds.ntcsave !== undefined) { ntcSave(); return true; }
  if (ds.ntcremove !== undefined) { ntc.askRemove = true; render(); return true; }
  if (ds.ntcunask !== undefined) { ntc.askRemove = false; render(); return true; }
  if (ds.ntcremoveyes !== undefined) { ntcRemove(); return true; }
  if (ds.ntcrestore !== undefined) { ntcWrite(null, '', 'Restored.', 'revert', { revision: parseInt(ds.ntcrestore, 10) }); return true; }
  if (ds.ntcadd !== undefined) {
    var box = document.getElementById('ntcValue');
    if (box && box.value) {
      var list = ntc.draft.about[ntc.kind] = ntc.draft.about[ntc.kind] || [];
      if (list.indexOf(box.value) === -1) list.push(box.value);
      sv.focus = '#ntcValue'; render();
    }
    return true;
  }
  if (ds.ntcrm !== undefined) {
    var cut = ds.ntcrm.indexOf('|'), kind = ds.ntcrm.slice(0, cut), value = ds.ntcrm.slice(cut + 1);
    ntc.draft.about[kind] = (ntc.draft.about[kind] || []).filter(function (x) { return x !== value; });
    sv.focus = '#ntcValue'; render(); return true;
  }
  return false;
}
function ntcChange(ds, el) {
  if (el.id === 'ntcKind') { ntc.kind = el.value; sv.focus = '#ntcValue'; render(); return true; }
  if (ds.ntcf === 'active' || ds.ntcf === 'tick') {
    ntc.draft[ds.ntcf] = el.checked;
    if (ds.ntcf === 'tick' && el.checked && !ntc.draft.tickWords) {
      ntc.draft.tickWords = 'I understand that I am responsible for completing these checks before sharing any information with the client.';
    }
    sv.focus = '[data-ntcf="' + ds.ntcf + '"]'; render(); return true;
  }
  return false;
}
function ntcInput(eds, el) {
  if (el.id === 'ntcSearch') {
    ntc.query = el.value;
    var host = document.getElementById('ntcTiles');
    if (host) { sv.focus = '#ntcSearch'; render(); }
    return true;
  }
  if (eds.ntcnote !== undefined) { ntc.note = el.value; return true; }
  if (eds.ntcf !== undefined && ntc.draft && ['name', 'title', 'body', 'tickWords'].indexOf(eds.ntcf) !== -1) {
    ntc.draft[eds.ntcf] = el.value;
    var prev = document.getElementById('ntcPreview'); if (prev) prev.outerHTML = ntcPreviewHtml(ntc.draft);
    return true;
  }
  return false;
}

/* ---- the private markets minimums (D200) ----------------------------------
   The mandate a private markets product needs, by allocation type, risk
   level and base currency, in two sets, a tab each (D217): APS, for
   Alternatives Portfolio Services, and Other, for every other product in
   Private Equity & Other Private Assets. A set's four allocation types side
   by side as risk-by-currency grids, every value edited where it is and
   saved together as one revision with an optional note. A file loads the
   whole table, previewed first. A change takes effect only once it is
   confirmed, from a list of every value it moves; one not confirmed is
   discarded when the tab is left or the console closed. The history lists
   every value that moved, and an earlier revision can be put back, also
   once confirmed. */
var pmm = { data: null, loaded: false, busy: false, error: null, flash: '', set: 'aps', draft: null,
            bad: {}, note: '', saving: false, history: null, imp: null, openRev: null, confirming: false,
            askRestore: null };
/* what is not confirmed goes: a change on screen, a file not loaded, a
   question not answered */
function pmmForget() {
  pmm.draft = null; pmm.bad = {}; pmm.note = ''; pmm.confirming = false;
  pmm.imp = null; pmm.askRestore = null; pmm.error = null; pmm.flash = ''; pmm.pasted = '';
}

async function loadMinimums() {
  pmm.busy = true; pmm.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/pm-minimums');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the minimums (' + r.status + ')'));
    pmm.data = r.body; pmm.loaded = true;
  } catch (err) { pmm.error = err.message; }
  pmm.busy = false; render();
  loadMinimumsHistory();
}
async function loadMinimumsHistory() {
  var r = await api('GET', '/scenario/repository/pm-minimums/history');
  pmm.history = r && r.ok ? (r.body.history || []) : [];
  render();
}

function pmmCellKey(a, r, c) { return a + '|' + r + '|' + c; }
function pmmCells() {
  var d = pmm.data, out = [];
  d.allocations.forEach(function (a) {
    d.risks.forEach(function (r) { d.currencies.forEach(function (c) { out.push(pmmCellKey(a, r.id, c)); }); });
  });
  return out;
}
function pmmRiskLabel(id) {
  var r = (pmm.data.risks || []).filter(function (x) { return x.id === id; })[0];
  return r ? r.label : id;
}
function pmmWords(key) { var p = key.split('|'); return p[0] + ' · ' + pmmRiskLabel(p[1]) + ' · ' + p[2]; }
function pmmSets() { return (pmm.data && pmm.data.sets) || []; }
function pmmSaved() {
  var d = pmm.data || {}, out = {};
  pmmSets().forEach(function (s) { out[s.id] = d[s.id] || {}; });
  return out;
}
/* the table on screen: {aps: {cell: $m}, other: {cell: $m}} */
function pmmTable() { return pmm.draft || pmmSaved(); }
function pmmDirty() {
  return !!pmm.data && ((!!pmm.draft && JSON.stringify(pmm.draft) !== JSON.stringify(pmmSaved()))
    || Object.keys(pmm.bad).length > 0);
}
function pmmEnsureDraft() {
  if (!pmm.draft) pmm.draft = JSON.parse(JSON.stringify(pmmSaved()));
  return pmm.draft;
}
/* the set in view: {id, label, name, minimums} */
function pmmCurrent() {
  var sets = pmmSets(), s = sets.filter(function (x) { return x.id === pmm.set; })[0] || sets[0];
  if (!s) return null;
  pmm.set = s.id;
  return Object.assign({}, s, { minimums: pmmTable()[s.id] || {} });
}
function pmmLabel(id) {
  var s = pmmSets().filter(function (x) { return x.id === id; })[0];
  return s ? s.label : id;
}
/* a set's tab: Alternatives Portfolio Services (APS), and Other by its name,
   Private Equity Managers (PEM) */
function pmmTab(s) { return s.id === 'aps' ? s.name + ' (' + s.label + ')' : s.name; }
function pmmFmt(v) { return v === null || v === undefined ? '' : String(Math.round(v * 10000) / 10000); }
function pmmMoney(v) { return '$' + pmmFmt(v) + 'm'; }
/* a typed value: a number of $m, blank for none, or the words saying why not */
function pmmParse(raw) {
  var t = String(raw || '').replace(/[$,\s]/g, '').replace(/m$/i, '');
  if (!t) return { value: null };
  var v = Number(t);
  if (!isFinite(v) || v < 0 || v > (pmm.data.valueMax || 100000)) return { bad: true };
  return { value: Math.round(v * 10000) / 10000 };
}
/* each set's missing cells, once the table holds any value. Mirrors
   privateMarkets.gaps. */
function pmmGaps(table) {
  var cells = pmmCells(), sets = pmmSets();
  if (!sets.some(function (s) { return Object.keys(table[s.id] || {}).length; })) return [];
  return sets.map(function (s) {
    var m = table[s.id] || {};
    return { set: s.id, label: s.label, cells: cells.filter(function (c) { return m[c] === undefined || m[c] === null; }) };
  }).filter(function (g) { return g.cells.length; });
}
/* what the changes on screen move, in the history's words. Mirrors
   privateMarkets._changes. */
function pmmChangeList() {
  var out = [];
  if (!pmm.draft) return out;
  var saved = pmmSaved();
  function val(v) { return v === undefined || v === null ? '—' : pmmFmt(v); }
  pmmSets().forEach(function (s) {
    var was = saved[s.id] || {}, now = pmm.draft[s.id] || {};
    var nWas = Object.keys(was).length, nNow = Object.keys(now).length;
    if (!nWas && nNow) { out.push(s.label + ': ' + nNow + ' values set'); return; }
    if (nWas && !nNow) { out.push(s.label + ': its ' + nWas + ' values cleared'); return; }
    pmmCells().forEach(function (c) {
      var a = was[c] === undefined ? null : was[c], b = now[c] === undefined ? null : now[c];
      if (a !== b) out.push(s.label + ' · ' + pmmWords(c) + ': ' + val(a) + ' → ' + val(b));
    });
  });
  return out;
}
function pmmChanged() { return pmmChangeList().length; }
function pmmShade(v) {
  if (v === null || v === undefined) return '';
  var t = Math.max(0, Math.min(1, v / 150));
  return ' style="background:rgba(31,95,191,' + (0.05 + t * 0.4).toFixed(2) + ')"';
}

function pmmGapsHtml() {
  var gaps = pmmGaps(pmmTable());
  if (!gaps.length) return '<div id="pmmGaps"></div>';
  return '<div id="pmmGaps" class="pmm-gaps" role="status"><b>Missing values.</b> Both tabs need a minimum in all '
    + pmmCells().length + ' cells. A proposal that needs a missing one cannot be delivered, and an allocation neither has a value for is not offered.<ul>'
    + gaps.map(function (g) {
        var s = pmmSets().filter(function (x) { return x.id === g.set; })[0];
        return '<li><button type="button" class="cat-link" data-pmm="set" data-pmmarg="' + esc(g.set) + '">' + esc(s ? pmmTab(s) : g.label) + '</button>: '
          + g.cells.length + ' missing' + (g.cells.length <= 6 ? ' — ' + g.cells.map(pmmWords).join('; ') : ', starting ' + g.cells.slice(0, 3).map(pmmWords).join('; ')) + '</li>';
      }).join('') + '</ul></div>';
}

function pmmMatrixHtml(s, a) {
  var d = pmm.data, saved = pmmSaved()[s.id] || {};
  return '<div class="pmm-blk"><h4>' + esc(a) + '</h4><table class="pmm-g"><thead><tr><th scope="col"><span class="pmm-mut">$m</span></th>'
    + d.currencies.map(function (c) { return '<th scope="col">' + esc(c) + '</th>'; }).join('') + '</tr></thead><tbody>'
    + d.risks.map(function (r) {
        return '<tr><th scope="row">' + esc(r.label) + '</th>' + d.currencies.map(function (c) {
          var key = pmmCellKey(a, r.id, c), bk = s.id + '|' + key;
          var v = s.minimums[key] === undefined ? null : s.minimums[key];
          var was = saved[key] === undefined ? null : saved[key];
          var bad = Object.prototype.hasOwnProperty.call(pmm.bad, bk);
          var cls = bad ? 'bad' : v === null ? 'gap' : (was !== v ? 'chg' : '');
          return '<td class="' + cls + '"' + (bad ? '' : pmmShade(v)) + '><input data-pmmv="' + esc(key) + '" inputmode="decimal" autocomplete="off"'
            + ' value="' + esc(bad ? pmm.bad[bk] : pmmFmt(v)) + '"'
            + ' aria-label="' + esc(s.label + ', ' + a + ', ' + r.label + ', ' + c + ', millions of dollars') + '"'
            + (was !== v && !bad ? ' title="Was ' + esc(was === null ? 'blank' : pmmMoney(was)) + '"' : '')
            + (pmm.confirming ? ' disabled' : '') + '></td>';
        }).join('') + '</tr>';
      }).join('') + '</tbody></table></div>';
}

function pmmSaveHtml() {
  if (!pmmDirty()) return '<div id="pmmSave"></div>';
  var bad = Object.keys(pmm.bad).length, list = pmmChangeList(), n = list.length;
  if (pmm.confirming && !bad && n) {
    return '<div id="pmmSave" class="pmm-save is-confirm" role="region" aria-label="Confirm the changes">'
      + '<p><b>Confirm ' + n + ' change' + (n === 1 ? '' : 's') + ' to the private markets minimums.</b> '
      + 'They apply to every proposal from the moment they are confirmed.</p>'
      + '<ul class="rev-changes pmm-list">' + list.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>'
      + '<div class="ent-save"><label for="pmmNote">Note <small>optional</small></label>'
      + '<input type="text" id="pmmNote" data-pmmnote maxlength="' + (pmm.data.noteMax || 240) + '" value="' + esc(pmm.note) + '" placeholder="Why it is changing">'
      + '<button type="button" class="btn btn-primary" id="pmmConfirm" data-pmm="save"' + (pmm.saving ? ' disabled' : '') + '>'
      + (pmm.saving ? 'Confirming…' : 'Confirm the changes') + '</button>'
      + '<button type="button" class="btn" data-pmm="unreview"' + (pmm.saving ? ' disabled' : '') + '>Keep editing</button></div></div>';
  }
  return '<div id="pmmSave" class="pmm-save">'
    + '<p>' + (n ? n + ' change' + (n === 1 ? '' : 's') + ' not confirmed.' : 'Not confirmed.')
    + ' Nothing takes effect until you confirm; leave the tab and the changes are discarded.'
    + (pmm.pasted ? ' <span class="pmm-mut">' + esc(pmm.pasted) + '</span>' : '')
    + (bad ? ' <span class="pmm-bad">Fix the ' + bad + ' value' + (bad === 1 ? '' : 's') + ' marked red: a minimum is a number of millions of dollars.</span>' : '') + '</p>'
    + '<div class="ent-save">'
    + '<button type="button" class="btn btn-primary" data-pmm="review"' + (bad || !n ? ' disabled' : '') + '>Review and confirm</button>'
    + '<button type="button" class="btn" data-pmm="discard">Discard</button></div></div>';
}

function pmmImportHtml() {
  var i = pmm.imp, pv = i.preview, d = pmm.data;
  var html = '<div class="pmm-imp" role="region" aria-label="Import a minimums file"><h3 class="sv-h3">Import a minimums file</h3>'
    + '<p class="pmm-mut">The desk’s long-form workbook: allocation_type, risk_level, currency, value (millions of dollars), Type and productId - '
    + '<code>' + esc(d.apsProduct) + '</code> for APS, <code>' + esc(d.otherId || 'Other') + '</code> for Private Equity Managers (PEM). '
    + 'All in allocation_type or currency covers every one; a row that names more wins over one that says All. The file replaces the whole table.</p>'
    + '<input type="file" id="pmmFile" accept=".xlsx,.csv"' + (i.busy ? ' disabled' : '') + '>'
    + (i.busy ? '<p class="repo-loading">Reading ' + esc(i.name) + '…</p>' : '')
    + (i.error ? '<p class="md-err" role="alert">' + esc(i.error) + '</p>' : '');
  if (pv) {
    html += '<p><b>' + esc(pv.name) + '</b> · ' + pv.rows + ' rows read · '
      + pv.sets.map(function (s) { return esc(s.label) + ' ' + s.values + ' values'; }).join(', ')
      + ' · <b>' + pv.changed + ' change' + (pv.changed === 1 ? '' : 's') + '</b></p>'
      + (pv.problems.length ? '<div class="pmm-gaps"><b>Problems: fix them in the file and choose it again.</b><ul>'
          + pv.problems.slice(0, 12).map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('')
          + (pv.problems.length > 12 ? '<li>and ' + (pv.problems.length - 12) + ' more</li>' : '') + '</ul></div>' : '')
      + (pv.gaps.length ? '<p class="pmm-bad">Missing values: ' + pv.gaps.map(function (g) {
          return esc(g.label) + ' ' + g.cells.length; }).join(', ') + '. They are listed on the tab once loaded.</p>' : '')
      + (pv.unknown.length ? '<p class="pmm-mut">' + esc(d.apsProduct) + ' is not in the catalogue yet. APS’s minimums are kept, and apply once it is added.</p>' : '')
      + (pv.changes.length ? '<ul class="rev-changes">' + pv.changes.slice(0, 12).map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('')
          + (pv.changed > 12 ? '<li class="mut">and ' + (pv.changed - 12) + ' more</li>' : '') + '</ul>' : '')
      + (pmmDirty() ? '<p class="pmm-bad">Loading it discards the changes on screen.</p>' : '')
      + '<div class="ent-save"><label for="pmmImpNote">Note <small>optional</small></label>'
      + '<input type="text" id="pmmImpNote" data-pmmimpnote maxlength="' + (pmm.data.noteMax || 240) + '" value="' + esc(i.note) + '" placeholder="Loaded ' + esc(pv.name) + '">'
      + '<button type="button" class="btn btn-primary" data-pmm="apply"' + (pv.problems.length || !pv.changed || pmm.saving ? ' disabled' : '') + '>'
      + (pmm.saving ? 'Loading…' : 'Load the file') + '</button>'
      + '<button type="button" class="btn" data-pmm="impcancel">Cancel</button></div>';
  } else {
    html += '<div class="ent-save"><button type="button" class="btn" data-pmm="impcancel">Cancel</button></div>';
  }
  return html + '</div>';
}

function pmmHistoryHtml() {
  if (pmm.history === null) return '<p class="repo-loading">Loading the history…</p>';
  if (!pmm.history.length) return '<p class="sv-hint">Nothing saved yet: until a table is loaded, private markets need a $20m mandate.</p>';
  var words = { imported: 'file loaded', updated: 'edited', reverted: 'restored' };
  return '<ol class="ent-hist pmm-hist">' + pmm.history.map(function (h) {
    var open = pmm.openRev === h.revision, shown = open ? h.changes : h.changes.slice(0, 6);
    return '<li><b>Revision ' + h.revision + '</b> · ' + esc(words[h.action] || h.action) + ' · ' + esc(shortDateTime(h.at))
      + (h.actor ? ' · ' + esc(h.actor) : '')
      + (h.current ? ' <span class="ntc-pill live">in force</span>'
         : ' <button type="button" class="cat-link" data-pmm="restore" data-pmmarg="' + h.revision + '"' + (pmm.saving ? ' disabled' : '') + '>Restore this revision</button>')
      + (pmm.askRestore === h.revision ? '<div class="prd-ask" role="alertdialog" aria-label="Restore revision ' + h.revision + '"><p>Put revision '
          + h.revision + ' back in force? Its minimums replace the ones in force now, for every proposal'
          + (pmmDirty() ? ', and the changes on screen are discarded' : '') + '. It is kept as a new revision.</p>'
          + '<button type="button" class="btn btn-primary" data-pmm="restoreyes" data-pmmarg="' + h.revision + '"' + (pmm.saving ? ' disabled' : '') + '>Confirm the restore</button>'
          + '<button type="button" class="btn" data-pmm="restoreno">Cancel</button></div>' : '')
      + (h.note ? '<p class="act-note">“' + esc(h.note) + '”</p>' : '')
      + (shown.length ? '<ul class="rev-changes">' + shown.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>' : '')
      + (h.changes.length > 6 ? '<button type="button" class="cat-link" data-pmm="rev" data-pmmarg="' + h.revision + '">'
          + (open ? 'Show fewer' : 'Show all ' + h.changed + ' changes') + '</button>' : '')
      + '</li>';
  }).join('') + '</ol>';
}

function minimumsViewHtml() {
  if (!pmm.data) {
    return '<div class="repo-b ent-b pmm-b"><p class="repo-loading">' + (pmm.error ? esc(pmm.error) : 'Loading the minimums…') + '</p></div>';
  }
  var d = pmm.data, s = pmmCurrent();
  var status = d.inForce
    ? 'Revision ' + d.revision + (d.updatedBy ? ' · saved by ' + esc(d.updatedBy) : '') + (d.updatedAt ? ' ' + esc(shortDate(d.updatedAt)) : '')
    : 'No table yet: until one is loaded, private markets need a ' + pmmMoney((d.fallback || 20000000) / 1e6) + ' mandate, whatever the currency or risk level.';
  var html = '<div class="repo-b ent-b pmm-b">'
    + '<p class="pmm-lede">The mandate a private markets product needs, in millions of dollars whatever the currency, by allocation type, risk level and base currency. '
    + '<b>Alternatives Portfolio Services (APS)</b> holds APS’s own; <b>Private Equity Managers (PEM)</b> holds those of every other product in Private Equity & Other Private Assets. '
    + 'For a currency and risk level, an allocation holding private markets is offered from the lower of the two; above that, each product is held only from its own set’s, '
    + 'and one below it is marked in the implementation table and stops the download. Custom portfolios are checked product by product against the Full minimums at their risk profile.</p>'
    + '<p class="pmm-mut">Type into a grid, or paste a block copied in Excel into the cell where it starts. Copy its row of currencies or its column of risk levels with it and the values go in by name, whatever order they are in.</p>'
    + (pmm.flash ? '<p class="prd-flash" role="status">' + esc(pmm.flash) + '</p>' : '')
    + (pmm.error ? '<p class="md-err" role="alert">' + esc(pmm.error) + '</p>' : '')
    + '<div class="pmm-bar"><button type="button" class="btn btn-primary" data-pmm="import"' + (pmm.imp ? ' disabled' : '') + '>Import Excel</button>'
    + (d.inForce ? '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/pm-minimums.xlsx') + '" download>Download as Excel</a>' : '')
    + '<span class="pmm-mut">' + status + '</span></div>'
    + (pmm.imp ? pmmImportHtml() : '')
    + pmmGapsHtml()
    + '<div class="pmm-prods" role="tablist" aria-label="Minimums">'
    + pmmSets().map(function (x) {
        var on = s && x.id === s.id;
        return '<button type="button" role="tab" aria-selected="' + on + '" data-pmm="set" data-pmmarg="' + esc(x.id) + '">'
          + esc(pmmTab(x)) + '</button>';
      }).join('') + '</div>';
  if (s) {
    html += '<div class="pmm-ph"><div><h3>' + esc(s.id === 'aps' ? (d.apsName || s.name) : s.name) + '</h3>'
      + (s.id === 'aps'
          ? '<code>' + esc(d.apsProduct) + '</code>' + (d.apsName ? '' : ' <span class="pmm-mut">not in the catalogue yet: these apply once it is added</span>')
          : '<span class="pmm-mut">Minimum required mandate size for a Multi-Asset Portfolio (MAP) that includes Private Equity Managers (PEMs) or other private markets, excluding Alternatives Portfolio Services (APS)</span>')
      + '</div></div>'
      + '<div class="pmm-blocks">' + d.allocations.map(function (a) { return pmmMatrixHtml(s, a); }).join('') + '</div>';
  }
  return html + pmmSaveHtml() + '<h3 class="sv-h3">History</h3>' + pmmHistoryHtml() + '</div>';
}

/* a typed value changes the draft, its cell, the gaps and the save bar -
   never the grid under the caret */
function pmmRefreshParts() {
  ['pmmSave', 'pmmGaps'].forEach(function (id) {
    var host = document.getElementById(id);
    if (!host) return;
    var html = id === 'pmmSave' ? pmmSaveHtml() : pmmGapsHtml();
    var wasFocus = document.activeElement && host.contains(document.activeElement) ? document.activeElement.id : null;
    host.outerHTML = html;
    if (wasFocus) { var back = document.getElementById(wasFocus); if (back) { back.focus(); if (back.setSelectionRange && back.value) back.setSelectionRange(back.value.length, back.value.length); } }
  });
}
function pmmTypeValue(el) {
  var key = el.dataset.pmmv, s = pmmCurrent();
  if (!s) return;
  var mins = pmmEnsureDraft()[s.id];
  var bk = s.id + '|' + key, got = pmmParse(el.value);
  if (got.bad) pmm.bad[bk] = el.value;
  else {
    delete pmm.bad[bk];
    if (got.value === null) delete mins[key]; else mins[key] = got.value;
  }
  var saved = pmmSaved()[s.id] || {}, td = el.parentNode;
  var v = mins[key] === undefined ? null : mins[key];
  var was = saved[key] === undefined ? null : saved[key];
  td.className = got.bad ? 'bad' : v === null ? 'gap' : (was !== v ? 'chg' : '');
  td.style.background = '';
  if (!got.bad && v !== null) { var t = Math.max(0, Math.min(1, v / 150)); td.style.background = 'rgba(31,95,191,' + (0.05 + t * 0.4).toFixed(2) + ')'; }
  pmmRefreshParts();
}

/* A block copied in Excel and pasted into a grid (D200). A row of
   currencies over it, or a column of risk levels beside it, places the
   values by name - the desk's sheets order currencies alphabetically, the
   grid does not - and what has neither goes in by position from the cell
   pasted into. A blank cell clears its value; one that is not a number is
   marked red, as if typed. What falls outside the grid is left out, and
   said. One figure pastes into its cell as typed. */
function pmmPasteInto(at, text) {
  var d = pmm.data, s = pmmCurrent();
  if (!d || !s || pmm.confirming) return;
  var parts = at.split('|'), allocation = parts[0];
  var rows = String(text).replace(/\r\n?/g, '\n').replace(/\n+$/, '').split('\n').map(function (line) {
    return line.split('\t').map(function (c) { return c.replace(/^"|"$/g, '').trim(); });
  });
  function riskOf(word) {
    var said = String(word || '').toLowerCase().replace(/[^a-z0-9]/g, '');
    if (!said) return null;
    var hit = d.risks.filter(function (r) {
      return said === r.id.toLowerCase().replace(/[^a-z0-9]/g, '') || said === r.label.toLowerCase().replace(/[^a-z0-9]/g, '');
    })[0];
    return hit ? hit.id : null;
  }
  function currencyOf(word) {
    var said = String(word || '').toUpperCase().trim();
    return d.currencies.indexOf(said) !== -1 ? said : null;
  }
  /* a header row: its cells, the first aside, are currencies */
  var head = rows[0].map(currencyOf);
  var hasHead = head.filter(Boolean).length > 0
    && rows[0].every(function (c, i) { return !c || head[i] || (i === 0 && !pmmParse(c).value && pmmParse(c).value !== 0); });
  var body = hasHead ? rows.slice(1) : rows;
  /* a risk column: the first cell of every row a risk level */
  var hasRisk = body.length > 0 && body.every(function (r) { return riskOf(r[0]); });
  var startRisk = d.risks.map(function (r) { return r.id; }).indexOf(parts[1]);
  var startCcy = d.currencies.indexOf(parts[2]);
  var mins = pmmEnsureDraft()[s.id];
  var put = 0, out = 0, bad = 0;
  body.forEach(function (r, ri) {
    var risk = hasRisk ? riskOf(r[0]) : (d.risks[startRisk + ri] || {}).id;
    var cells = hasRisk ? r.slice(1) : r;
    cells.forEach(function (raw, ci) {
      var col = hasHead ? head[ci + (hasRisk ? 1 : 0)] : d.currencies[startCcy + ci];
      if (hasHead && !col) { if (raw) out += 1; return; }
      if (!risk || !col) { if (raw) out += 1; return; }
      var key = pmmCellKey(allocation, risk, col), bk = s.id + '|' + key, got = pmmParse(raw);
      if (got.bad) { pmm.bad[bk] = raw; bad += 1; }
      else {
        delete pmm.bad[bk];
        if (got.value === null) delete mins[key]; else mins[key] = got.value;
      }
      put += 1;
    });
  });
  pmm.pasted = 'Pasted ' + put + ' value' + (put === 1 ? '' : 's') + ' into ' + s.label + ' · ' + allocation
    + (hasHead || hasRisk ? ', placed by ' + (hasHead && hasRisk ? 'currency and risk level' : hasHead ? 'currency' : 'risk level') : '')
    + (out ? '; ' + out + ' outside the grid left out' : '') + (bad ? '; ' + bad + ' not a number, marked red' : '') + '.';
  sv.focus = '[data-pmmv="' + at + '"]';
  render();
}

async function pmmWrite(method, path, body, done) {
  if (pmm.saving) return false;
  pmm.saving = true; pmm.error = null; render();
  var ok = false;
  try {
    var r = await api(method, '/scenario/repository/pm-minimums' + path, Object.assign({ base: pmm.data.revision }, body));
    if (r && !r.ok) pmm.error = r.body.error || ('Could not save the minimums (' + r.status + ')');
    else if (r) {
      pmm.data = r.body.minimums; pmm.draft = null; pmm.bad = {}; pmm.note = ''; pmm.confirming = false; pmm.pasted = '';
      pmm.flash = done + ' Revision ' + pmm.data.revision + '.';
      pmm.history = null; loadMinimumsHistory();
      ok = true;
    }
  } catch (err) { pmm.error = err.message; }
  pmm.saving = false; render();
  return ok;
}
async function pmmPreview(file) {
  var i = pmm.imp;
  if (!i || !file) return;
  i.busy = true; i.error = null; i.preview = null; i.name = file.name; render();
  try {
    i.content = await impRead(file);
    var r = await api('POST', '/scenario/repository/pm-minimums/import/preview', { name: file.name, content: i.content });
    if (r && !r.ok) i.error = r.body.error || ('Could not read the file (' + r.status + ')');
    else if (r) i.preview = r.body;
  } catch (err) { i.error = err.message; }
  i.busy = false; render();
}

function pmmClick(ds) {
  if (ds.pmm === undefined) return false;
  var what = ds.pmm, arg = ds.pmmarg;
  pmm.flash = '';
  if (what === 'set') { pmm.set = arg; render(); sv.focus = null; return true; }
  /* nothing takes effect until it is confirmed (D200) */
  if (what === 'review') { pmm.confirming = true; sv.focus = '#pmmConfirm'; render(); return true; }
  if (what === 'unreview') { pmm.confirming = false; render(); return true; }
  if (what === 'save') {
    if (!pmm.confirming) return true;
    pmmWrite('PUT', '', { aps: pmm.draft.aps, other: pmm.draft.other, note: pmm.note.trim() }, 'Changes confirmed.');
    return true;
  }
  if (what === 'discard') { pmm.draft = null; pmm.bad = {}; pmm.note = ''; pmm.error = null; pmm.confirming = false; pmm.pasted = ''; render(); return true; }
  if (what === 'import') { pmm.imp = { name: '', content: '', preview: null, note: '', busy: false, error: null }; sv.focus = '#pmmFile'; render(); return true; }
  if (what === 'impcancel') { pmm.imp = null; render(); return true; }
  if (what === 'apply') {
    var i = pmm.imp;
    pmmWrite('POST', '/import', { name: i.preview.name, content: i.content, note: (i.note || '').trim() },
             i.preview.name + ' loaded.').then(function (ok) { if (ok) { pmm.imp = null; render(); } });
    return true;
  }
  if (what === 'restore') { pmm.askRestore = parseInt(arg, 10); render(); return true; }
  if (what === 'restoreno') { pmm.askRestore = null; render(); return true; }
  if (what === 'restoreyes') {
    pmm.askRestore = null;
    pmmWrite('POST', '/revert', { revision: parseInt(arg, 10) }, 'Revision ' + arg + ' restored.');
    return true;
  }
  if (what === 'rev') { var n = parseInt(arg, 10); pmm.openRev = pmm.openRev === n ? null : n; render(); return true; }
  return false;
}
function pmmChange(el) {
  if (repo.view !== 'minimums') return false;
  if (el.id === 'pmmFile' && el.files && el.files[0]) { pmmPreview(el.files[0]); return true; }
  return false;
}
function pmmInput(eds, el) {
  if (repo.view !== 'minimums') return false;
  if (eds.pmmv !== undefined) { pmmTypeValue(el); return true; }
  if (eds.pmmnote !== undefined) { pmm.note = el.value; return true; }
  if (eds.pmmimpnote !== undefined) { if (pmm.imp) pmm.imp.note = el.value; return true; }
  return false;
}

/* ---- the Account Opening tab: investment restrictions (D203) -------------
   The restrictions a PWA may pick on the account opening request, in the
   order the form shows them. Added, renamed, described, moved and retired
   here; nothing takes effect until it is confirmed, from a list of every
   change, with an optional note, and what is not confirmed is discarded
   when the tab is left or the console closed. Nothing is taken out: a
   retired restriction stays, greyed, and may be put back, because a request
   may name it. */
var aor = { data: null, loaded: false, busy: false, error: null, flash: '', draft: null, editing: null,
            form: null, note: '', saving: false, history: null, confirming: false, askRestore: null,
            openRev: null, made: 0, drag: null };
function aorForget() {
  aor.draft = null; aor.editing = null; aor.form = null; aor.note = ''; aor.confirming = false;
  aor.askRestore = null; aor.error = null; aor.flash = ''; aor.drag = null;
}

async function loadRestrictions() {
  aor.busy = true; aor.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/restrictions');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the restrictions (' + r.status + ')'));
    aor.data = r.body; aor.loaded = true;
  } catch (err) { aor.error = err.message; }
  aor.busy = false; render();
  loadRestrictionsHistory();
}
async function loadRestrictionsHistory() {
  var r = await api('GET', '/scenario/repository/restrictions/history');
  aor.history = r && r.ok ? (r.body.history || []) : [];
  render();
}

/* a row's key: its id, or the key it was given when added on screen */
function aorKey(r) { return r.id || r.key; }
function aorList() { return aor.draft || (aor.data ? aor.data.restrictions : []); }
function aorEnsureDraft() {
  if (!aor.draft) aor.draft = aor.data.restrictions.map(function (r) { return Object.assign({}, r); });
  return aor.draft;
}
function aorRow(key) { return aorList().filter(function (r) { return aorKey(r) === key; })[0]; }

/* what the draft changes, in the words the history uses - the server's own */
function aorChangeList() {
  if (!aor.draft || !aor.data) return [];
  var had = {}, out = [];
  aor.data.restrictions.forEach(function (r) { had[r.id] = r; });
  aor.draft.forEach(function (r) {
    var old = r.id && had[r.id];
    if (!old) { out.push('Added ' + r.name + (r.active ? '' : ', retired')); return; }
    if (old.name !== r.name) out.push(old.name + ' renamed ' + r.name);
    if (old.description !== r.description) {
      out.push(r.name + ': ' + (r.description && old.description ? 'description changed'
        : r.description ? 'description added' : 'description taken off'));
    }
    if (old.active !== r.active) out.push(r.name + ' ' + (r.active ? 'put back' : 'retired'));
  });
  var kept = aor.draft.filter(function (r) { return r.id && had[r.id]; }).map(function (r) { return r.id; });
  if (kept.length > 1 && kept.join('|') !== aor.data.restrictions.map(function (r) { return r.id; }).join('|')) {
    out.push('Order now: ' + aor.draft.map(function (r) { return r.name; }).join(', '));
  }
  return out;
}
function aorDirty() { return aorChangeList().length > 0; }

function aorRowHtml(r, i, count) {
  var key = aorKey(r), saved = r.id && aor.data.restrictions.filter(function (x) { return x.id === r.id; })[0];
  var changed = !saved || saved.name !== r.name || saved.description !== r.description || saved.active !== r.active;
  if (aor.editing === key) {
    var f = aor.form, d = aor.data;
    return '<div class="aor-row is-edit" data-aorrow="' + i + '">'
      + '<div class="aor-form" role="group" aria-label="' + esc(r.name ? 'Edit ' + r.name : 'A new restriction') + '">'
      + '<label for="aorName">Name</label><input id="aorName" data-aorname maxlength="' + (d.nameMax || 120) + '" autocomplete="off" value="' + esc(f.name) + '">'
      + '<label for="aorDesc">Description <small>optional</small></label>'
      + '<textarea id="aorDesc" data-aordesc rows="2" maxlength="' + (d.descriptionMax || 400) + '">' + esc(f.description) + '</textarea>'
      + (f.error ? '<p class="md-err" role="alert">' + esc(f.error) + '</p>' : '')
      + '<div class="ent-save"><button type="button" class="btn btn-primary" data-aor="done">Done</button>'
      + '<button type="button" class="btn" data-aor="cancel">Cancel</button></div></div></div>';
  }
  var pill = !r.active ? '<span class="ntc-pill off">Retired</span>'
    : !saved ? '<span class="ntc-pill act">New</span>'
    : changed ? '<span class="ntc-pill act">Edited</span>' : '<span class="ntc-pill live">On offer</span>';
  var held = aor.confirming || aor.saving || aor.editing !== null;
  var label = esc(r.name || 'restriction');
  return '<div class="aor-row' + (r.active ? '' : ' is-off') + (changed ? ' is-chg' : '') + '" data-aorrow="' + i + '">'
    + '<span class="repo-mv"><span class="repo-grip" draggable="' + (held ? 'false' : 'true') + '" data-aorgrip="' + i + '" title="Drag to move" aria-hidden="true">⋮⋮</span>'
    + '<button type="button" class="repo-mb" data-aormove="' + i + '|-1"' + (i && !held ? '' : ' disabled') + ' aria-label="Move ' + label + ' up">↑</button>'
    + '<button type="button" class="repo-mb" data-aormove="' + i + '|1"' + (i < count - 1 && !held ? '' : ' disabled') + ' aria-label="Move ' + label + ' down">↓</button></span>'
    + '<div class="aor-txt"><b>' + esc(r.name) + '</b>' + (r.description ? '<span>' + esc(r.description) + '</span>' : '') + '</div>'
    + pill
    + '<span class="aor-acts">'
    + '<button type="button" class="cat-link" data-aor="edit" data-aorarg="' + esc(key) + '"' + (held ? ' disabled' : '') + ' aria-label="Edit ' + label + '">Edit</button>'
    + (!saved ? '<button type="button" class="cat-link" data-aor="remove" data-aorarg="' + esc(key) + '"' + (held ? ' disabled' : '') + ' aria-label="Remove ' + label + '">Remove</button>'
       : r.active ? '<button type="button" class="cat-link" data-aor="retire" data-aorarg="' + esc(key) + '"' + (held ? ' disabled' : '') + ' aria-label="Retire ' + label + '">Retire</button>'
       : '<button type="button" class="cat-link" data-aor="putback" data-aorarg="' + esc(key) + '"' + (held ? ' disabled' : '') + ' aria-label="Put ' + label + ' back">Put back</button>')
    + '</span></div>';
}

function aorSaveHtml() {
  if (!aorDirty()) return '<div id="aorSave"></div>';
  var list = aorChangeList(), n = list.length;
  if (aor.confirming) {
    return '<div id="aorSave" class="pmm-save is-confirm" role="region" aria-label="Confirm the changes">'
      + '<p><b>Confirm ' + n + ' change' + (n === 1 ? '' : 's') + ' to the investment restrictions.</b> '
      + 'The account opening request offers the list as it stands from the moment they are confirmed.</p>'
      + '<ul class="rev-changes pmm-list">' + list.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>'
      + '<div class="ent-save"><label for="aorNote">Note <small>optional</small></label>'
      + '<input type="text" id="aorNote" data-aornote maxlength="' + (aor.data.noteMax || 240) + '" value="' + esc(aor.note) + '" placeholder="Why it is changing">'
      + '<button type="button" class="btn btn-primary" id="aorConfirm" data-aor="save"' + (aor.saving ? ' disabled' : '') + '>'
      + (aor.saving ? 'Confirming…' : 'Confirm the changes') + '</button>'
      + '<button type="button" class="btn" data-aor="unreview"' + (aor.saving ? ' disabled' : '') + '>Keep editing</button></div></div>';
  }
  var editing = aor.editing !== null;
  return '<div id="aorSave" class="pmm-save">'
    + '<p>' + n + ' change' + (n === 1 ? '' : 's') + ' not confirmed. Nothing takes effect until you confirm; leave the tab and the changes are discarded.'
    + (editing ? ' <span class="pmm-bad">Finish the restriction being edited first.</span>' : '') + '</p>'
    + '<div class="ent-save">'
    + '<button type="button" class="btn btn-primary" data-aor="review"' + (editing ? ' disabled' : '') + '>Review and confirm</button>'
    + '<button type="button" class="btn" data-aor="discard">Discard</button></div></div>';
}

function aorHistoryHtml() {
  if (aor.history === null) return '<p class="repo-loading">Loading the history…</p>';
  var words = { updated: 'edited', reverted: 'restored' };
  var top = aor.data ? aor.data.revision : 0;
  var ask = function (rev) {
    return aor.askRestore === rev ? '<div class="prd-ask" role="alertdialog" aria-label="Restore revision ' + rev + '"><p>Put revision '
      + rev + ' back in force? Its list is what the account opening request offers from then on'
      + (aorDirty() ? ', and the changes on screen are discarded' : '')
      + '. A restriction added since stays, retired. It is kept as a new revision.</p>'
      + '<button type="button" class="btn btn-primary" data-aor="restoreyes" data-aorarg="' + rev + '"' + (aor.saving ? ' disabled' : '') + '>Confirm the restore</button>'
      + '<button type="button" class="btn" data-aor="restoreno">Cancel</button></div>' : '';
  };
  var restore = function (rev) {
    return ' <button type="button" class="cat-link" data-aor="restore" data-aorarg="' + rev + '"' + (aor.saving ? ' disabled' : '') + '>Restore this revision</button>';
  };
  return '<ol class="ent-hist pmm-hist">' + aor.history.map(function (h) {
    var open = aor.openRev === h.revision, shown = open ? h.changes : h.changes.slice(0, 6);
    return '<li><b>Revision ' + h.revision + '</b> · ' + esc(words[h.action] || h.action) + ' · ' + esc(shortDateTime(h.at))
      + (h.actor ? ' · ' + esc(h.actor) : '')
      + (h.current ? ' <span class="ntc-pill live">in force</span>' : restore(h.revision))
      + ask(h.revision)
      + (h.note ? '<p class="act-note">“' + esc(h.note) + '”</p>' : '')
      + (shown.length ? '<ul class="rev-changes">' + shown.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>' : '')
      + (h.changes.length > 6 ? '<button type="button" class="cat-link" data-aor="rev" data-aorarg="' + h.revision + '">'
          + (open ? 'Show fewer' : 'Show all ' + h.changes.length + ' changes') + '</button>' : '')
      + '</li>';
  }).join('')
    + '<li><b>Revision 0</b> · the list as it started: ' + esc((aor.data && aor.data.seed || []).join(', '))
    + (top === 0 ? ' <span class="ntc-pill live">in force</span>' : restore(0)) + ask(0) + '</li></ol>';
}

/* The Account Opening tab holds the lists the account opening request
   reads: the investment restrictions (D203), the mandate codes (D205) and
   the MAP benchmarks (D211), each a view of its own, chosen from the
   header's Account Opening menu (D212). */
var ao = { view: 'restrictions' };
function accountOpeningViewHtml() {
  /* the lists are chosen from the header's Account Opening menu (D212) */
  var subs = '';
  return ao.view === 'codes' ? mandateCodesViewHtml(subs) : ao.view === 'benchmarks' ? benchmarksViewHtml(subs)
    : restrictionsViewHtml(subs);
}
function restrictionsViewHtml(subs) {
  if (!aor.data) {
    return '<div class="repo-b ent-b aor-b">' + subs + '<p class="repo-loading">' + (aor.error ? esc(aor.error) : 'Loading the restrictions…') + '</p></div>';
  }
  var d = aor.data, list = aorList();
  var on = list.filter(function (r) { return r.active; }).length, off = list.length - on;
  var status = 'Revision ' + d.revision + (d.updatedBy ? ' · saved by ' + esc(d.updatedBy) : '')
    + (d.updatedAt ? ' ' + esc(shortDate(d.updatedAt)) : '') + ' · ' + on + ' on offer' + (off ? ' · ' + off + ' retired' : '');
  var held = aor.confirming || aor.saving || aor.editing !== null;
  var html = '<div class="repo-b ent-b aor-b">' + subs
    + '<h3 class="sv-h3">Investment restrictions</h3>'
    + '<p class="pmm-lede">What a PWA can choose under <i>Investment Restrictions</i> on the account opening request, in this order: any number of them, or none. '
    + 'A request keeps each restriction it chose as it read then, so a rename does not change what was asked. '
    + 'Retire a restriction to take it off the form; it stays here, greyed, and can be put back.</p>'
    + (aor.flash ? '<p class="prd-flash" role="status">' + esc(aor.flash) + '</p>' : '')
    + (aor.error ? '<p class="md-err" role="alert">' + esc(aor.error) + '</p>' : '')
    + '<div class="pmm-bar"><button type="button" class="btn btn-primary" data-aor="add"'
    + (held || list.length >= (d.maxRestrictions || 100) ? ' disabled' : '') + '>+ Add a restriction</button>'
    + '<span class="pmm-mut">' + status + '</span></div>'
    + '<div class="aor-list" role="list" aria-label="Investment restrictions">'
    + (list.length ? list.map(function (r, i) { return aorRowHtml(r, i, list.length); }).join('')
       : '<p class="sv-hint">No restrictions yet. Add one, and it is offered on the account opening request once confirmed.</p>')
    + '</div>';
  return html + aorSaveHtml() + '<h3 class="sv-h3">History</h3>' + aorHistoryHtml() + '</div>';
}

function aorMove(from, to) {
  var list = aorEnsureDraft();
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return false;
  var row = list.splice(from, 1)[0];
  list.splice(to, 0, row);
  App.announce('polite', row.name + ' is now ' + (to + 1) + ' of ' + list.length + '.');
  return true;
}

async function aorWrite(method, path, body, done) {
  if (aor.saving) return false;
  aor.saving = true; aor.error = null; render();
  var ok = false;
  try {
    var r = await api(method, '/scenario/repository/restrictions' + path, Object.assign({ base: aor.data.revision }, body));
    if (r && !r.ok) aor.error = r.body.error || ('Could not save the restrictions (' + r.status + ')');
    else if (r) {
      aor.data = r.body.restrictions; aor.draft = null; aor.note = ''; aor.confirming = false; aor.editing = null; aor.form = null;
      aor.flash = done + ' Revision ' + aor.data.revision + '.';
      aor.history = null; loadRestrictionsHistory();
      ok = true;
    }
  } catch (err) { aor.error = err.message; }
  aor.saving = false; render();
  return ok;
}

function aorClick(ds) {
  if (ds.aormove !== undefined) {
    var mv = ds.aormove.split('|'), from = parseInt(mv[0], 10), to = from + parseInt(mv[1], 10);
    if (aorMove(from, to)) {
      sv.focus = '[data-aormove="' + to + '|' + mv[1] + '"]:not([disabled])||[data-aormove="' + to + '|' + (-mv[1]) + '"]';
      render();
    }
    return true;
  }
  if (ds.aor === undefined) return false;
  var what = ds.aor, arg = ds.aorarg;
  aor.flash = '';
  if (what === 'add') {
    var key = 'new' + (++aor.made);
    aorEnsureDraft().push({ id: '', key: key, name: '', description: '', active: true });
    aor.editing = key; aor.form = { name: '', description: '', error: '', fresh: true };
    sv.focus = '#aorName'; render(); return true;
  }
  if (what === 'edit') {
    var r = aorRow(arg);
    if (!r) return true;
    aor.editing = arg; aor.form = { name: r.name, description: r.description || '', error: '', fresh: false };
    sv.focus = '#aorName'; render(); return true;
  }
  if (what === 'cancel') {
    var was = aor.editing;
    if (aor.form && aor.form.fresh) aor.draft = aorEnsureDraft().filter(function (x) { return aorKey(x) !== was; });
    aor.editing = null; aor.form = null;
    sv.focus = '[data-aor="add"]'; render(); return true;
  }
  if (what === 'done') {
    var f = aor.form, name = ' '.concat(f.name).split(/\s+/).join(' ').trim(), desc = (f.description || '').split(/\s+/).join(' ').trim();
    var clash = aorList().some(function (x) { return aorKey(x) !== aor.editing && x.name.toLowerCase() === name.toLowerCase(); });
    if (!name) { f.error = 'Give the restriction a name.'; sv.focus = '#aorName'; render(); return true; }
    if (clash) { f.error = 'There is already a restriction called ' + name + '.'; sv.focus = '#aorName'; render(); return true; }
    var row = aorEnsureDraft().filter(function (x) { return aorKey(x) === aor.editing; })[0];
    row.name = name; row.description = desc;
    var done = aor.editing;
    aor.editing = null; aor.form = null;
    sv.focus = '[data-aor="edit"][data-aorarg="' + done + '"]'; render(); return true;
  }
  if (what === 'remove') {
    aor.draft = aorEnsureDraft().filter(function (x) { return aorKey(x) !== arg; });
    sv.focus = '[data-aor="add"]'; render(); return true;
  }
  if (what === 'retire' || what === 'putback') {
    var t = aorEnsureDraft().filter(function (x) { return aorKey(x) === arg; })[0];
    if (t) t.active = what === 'putback';
    sv.focus = '[data-aor="' + (what === 'retire' ? 'putback' : 'retire') + '"][data-aorarg="' + arg + '"]';
    render(); return true;
  }
  /* nothing takes effect until it is confirmed (D203) */
  if (what === 'review') { aor.confirming = true; sv.focus = '#aorConfirm'; render(); return true; }
  if (what === 'unreview') { aor.confirming = false; render(); return true; }
  if (what === 'save') {
    if (!aor.confirming) return true;
    aorWrite('PUT', '', {
      restrictions: aor.draft.map(function (x) { return { id: x.id, name: x.name, description: x.description, active: x.active }; }),
      note: aor.note.trim()
    }, 'Changes confirmed.');
    return true;
  }
  if (what === 'discard') { aorForget(); render(); return true; }
  if (what === 'restore') { aor.askRestore = parseInt(arg, 10); render(); return true; }
  if (what === 'restoreno') { aor.askRestore = null; render(); return true; }
  if (what === 'restoreyes') {
    aor.askRestore = null;
    aorWrite('POST', '/revert', { revision: parseInt(arg, 10) }, 'Revision ' + arg + ' restored.');
    return true;
  }
  if (what === 'rev') { var n = parseInt(arg, 10); aor.openRev = aor.openRev === n ? null : n; render(); return true; }
  return false;
}
function aorInput(eds, el) {
  if (repo.view !== 'accountOpening') return false;
  if (eds.aornote !== undefined) { aor.note = el.value; return true; }
  if (eds.aorname !== undefined && aor.form) { aor.form.name = el.value; return true; }
  if (eds.aordesc !== undefined && aor.form) { aor.form.description = el.value; return true; }
  return false;
}

/* a restriction dragged by its grip (D203) */
document.addEventListener('dragstart', function (e) {
  var grip = e.target.closest && e.target.closest('[data-aorgrip]');
  if (!grip || !repo.open || repo.view !== 'accountOpening' || grip.getAttribute('draggable') !== 'true') return;
  aor.drag = parseInt(grip.dataset.aorgrip, 10);
  var row = grip.closest('[data-aorrow]');
  if (row) row.classList.add('dragging');
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move';
    try { e.dataTransfer.setData('text/plain', String(aor.drag)); if (row) e.dataTransfer.setDragImage(row, 20, 16); } catch (err) { /* old engines */ }
  }
});
function aorDropMark(row, after) {
  document.querySelectorAll('[data-aorrow].drop-before, [data-aorrow].drop-after').forEach(function (r) {
    r.classList.remove('drop-before'); r.classList.remove('drop-after'); });
  if (row) row.classList.add(after ? 'drop-after' : 'drop-before');
}
document.addEventListener('dragover', function (e) {
  if (aor.drag == null || !repo.open) return;
  var row = e.target.closest && e.target.closest('[data-aorrow]');
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect();
  aorDropMark(row, e.clientY > box.top + box.height / 2);
});
document.addEventListener('drop', function (e) {
  if (aor.drag == null || !repo.open) return;
  var row = e.target.closest && e.target.closest('[data-aorrow]');
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect(), over = parseInt(row.dataset.aorrow, 10);
  var from = aor.drag, to = over + (e.clientY > box.top + box.height / 2 ? 1 : 0);
  if (from < to) to -= 1;
  aor.drag = null; aorDropMark(null);
  if (aorMove(from, to)) { sv.focus = '[data-aormove="' + to + '|-1"]:not([disabled])||[data-aormove="' + to + '|1"]'; render(); }
});
document.addEventListener('dragend', function () {
  if (aor.drag == null) return;
  aor.drag = null; aorDropMark(null);
  document.querySelectorAll('[data-aorrow].dragging').forEach(function (r) { r.classList.remove('dragging'); });
});

/* a product's class or listing dragged by its grip, in the form
   (D207, D218): a class goes with its listings, a listing stays in its
   class; the first listing of the first class is the one a proposal holds */
var PRD_DRAG_ROWS = { cls: '[data-prdcls]', lst: '[data-prdlrow]' };
function prdDragRow(e) {
  if (!prd.drag) return null;
  var row = e.target.closest && e.target.closest(PRD_DRAG_ROWS[prd.drag.kind]);
  if (!row) return null;
  if (prd.drag.kind === 'lst') {
    var l = prd.draft.listings[+row.dataset.prdlrow], from = prd.draft.listings[prd.drag.from];
    if (!l || !from || l.cls !== from.cls) return null;
  }
  return row;
}
document.addEventListener('dragstart', function (e) {
  var grip = e.target.closest && e.target.closest('[data-prdgrip]');
  if (!grip || !repo.open || !prd.draft || grip.getAttribute('draggable') !== 'true') return;
  var bits = grip.dataset.prdgrip.split(':');
  prd.drag = { kind: bits[0], from: parseInt(bits[1], 10) };
  var row = grip.closest(PRD_DRAG_ROWS[prd.drag.kind]);
  if (row) row.classList.add('dragging');
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move';
    try { e.dataTransfer.setData('text/plain', grip.dataset.prdgrip); if (row) e.dataTransfer.setDragImage(row, 20, 16); } catch (err) { /* old engines */ }
  }
});
function prdDropMark(row, after) {
  document.querySelectorAll('[data-prdcls].drop-before, [data-prdcls].drop-after, [data-prdlrow].drop-before, [data-prdlrow].drop-after')
    .forEach(function (r) { r.classList.remove('drop-before'); r.classList.remove('drop-after'); });
  if (row) row.classList.add(after ? 'drop-after' : 'drop-before');
}
document.addEventListener('dragover', function (e) {
  if (!prd.drag || !repo.open) return;
  var row = prdDragRow(e);
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect();
  prdDropMark(row, e.clientY > box.top + box.height / 2);
});
document.addEventListener('drop', function (e) {
  if (!prd.drag || !repo.open) return;
  var row = prdDragRow(e);
  if (!row) return;
  e.preventDefault();
  var kind = prd.drag.kind, box = row.getBoundingClientRect();
  var over = parseInt(kind === 'cls' ? row.dataset.prdcls : row.dataset.prdlrow, 10);
  var from = prd.drag.from, to = over + (e.clientY > box.top + box.height / 2 ? 1 : 0);
  if (from < to) to -= 1;
  prd.drag = null; prdDropMark(null);
  if (kind === 'cls' ? prdMoveClass(from, to) : prdMoveListing(from, to)) {
    render(); prdFocus('[data-prd="' + kind + 'move"][data-i="' + to + '"]');
  }
});
document.addEventListener('dragend', function () {
  if (!prd.drag) return;
  prd.drag = null; prdDropMark(null);
  document.querySelectorAll('[data-prdcls].dragging, [data-prdlrow].dragging').forEach(function (r) { r.classList.remove('dragging'); });
});

/* a class or a listing dragged by its grip on the product's card
   (D214, D218): dropped, the new order is saved - a class with its
   listings, a listing within its class - its first the one a proposal
   holds */
var prdCardDrag = null;
function prdCardDragRow(e) {
  if (!prdCardDrag) return null;
  var row = e.target.closest && e.target.closest(prdCardDrag.kind === 'cls' ? '[data-prdkrow]' : '[data-prdcrow]');
  if (!row) return null;
  if (prdCardDrag.kind === 'lst' && +row.dataset.prdcrow.split(':')[0] !== prdCardDrag.c) return null;
  return row;
}
function prdCardDropMark(row, after) {
  document.querySelectorAll('[data-prdcrow].drop-before, [data-prdcrow].drop-after, [data-prdkrow].drop-before, [data-prdkrow].drop-after')
    .forEach(function (r) { r.classList.remove('drop-before'); r.classList.remove('drop-after'); });
  if (row) row.classList.add(after ? 'drop-after' : 'drop-before');
}
document.addEventListener('dragstart', function (e) {
  var grip = e.target.closest && e.target.closest('[data-prdcgrip], [data-prdkgrip]');
  if (!grip || !repo.open || !cat.detail || prd.saving || grip.getAttribute('draggable') !== 'true') return;
  if (grip.dataset.prdkgrip !== undefined) {
    prdCardDrag = { id: cat.detail, kind: 'cls', from: parseInt(grip.dataset.prdkgrip, 10) };
  } else {
    var at = grip.dataset.prdcgrip.split(':');
    prdCardDrag = { id: cat.detail, kind: 'lst', c: parseInt(at[0], 10), from: parseInt(at[1], 10) };
  }
  var row = grip.closest('[data-prdcrow], [data-prdkrow]');
  if (row) row.classList.add('dragging');
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move';
    try { e.dataTransfer.setData('text/plain', String(prdCardDrag.from)); if (row) e.dataTransfer.setDragImage(row, 20, 12); } catch (err) { /* old engines */ }
  }
});
document.addEventListener('dragover', function (e) {
  if (!prdCardDrag || !repo.open) return;
  var row = prdCardDragRow(e);
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect();
  prdCardDropMark(row, e.clientY > box.top + box.height / 2);
});
document.addEventListener('drop', function (e) {
  if (!prdCardDrag || !repo.open) return;
  var row = prdCardDragRow(e);
  if (!row) return;
  e.preventDefault();
  var drag = prdCardDrag, box = row.getBoundingClientRect();
  var over = drag.kind === 'cls' ? parseInt(row.dataset.prdkrow, 10) : parseInt(row.dataset.prdcrow.split(':')[1], 10);
  var to = over + (e.clientY > box.top + box.height / 2 ? 1 : 0);
  if (drag.from < to) to -= 1;
  prdCardDrag = null; prdCardDropMark(null);
  var p = prdEntry(drag.id);
  if (p) prdReorder(drag.id, prdClassOrder(prdListingsOf(p), drag.kind === 'cls' && prdIsSma(p), drag.from, to,
                                         drag.kind === 'cls' ? null : drag.c), null);
});
document.addEventListener('dragend', function () {
  if (!prdCardDrag) return;
  prdCardDrag = null; prdCardDropMark(null);
  document.querySelectorAll('[data-prdcrow].dragging, [data-prdkrow].dragging').forEach(function (r) { r.classList.remove('dragging'); });
});

/* ---- the Account Opening tab: mandate codes (D205, D215) -----------------
   The code the account opening request names for the mandate's own row,
   given by GROUP: a name, a code, and the portfolios it holds - the
   implementation types, allocations, risk levels, currencies and hedging
   policies chosen in it, All where none is. A portfolio takes the code of
   the first group in the list that holds it, so the groups are dragged (or
   moved by their arrows) into order: a narrow group above a wide one, a last
   group of All for everything else. Each says how many portfolios it gives
   their code; one that gives none is flagged and stops the save. Below,
   each portfolio's code, a type and a hedging policy at a time, read only.
   Loaded whole from a file too, previewed first. Nothing takes effect until
   it is confirmed, from a list of every change, and what is not confirmed
   is discarded when the tab is left or the console closed. */
var aoc = { data: null, loaded: false, busy: false, error: null, flash: '', type: null, hedging: null,
            draft: null, note: '', saving: false, history: null, confirming: false,
            askRestore: null, openRev: null, imp: null, showGaps: false, pick: null, drag: null, look: false };
var AOC_DIMS = ['types', 'forms', 'risks', 'currencies', 'hedgings'];
/* the five a portfolio is, the Public Equity sleeve a group may also name
   (D318), and the account's offering entity and custodian (D319): the chips
   a group carries */
var AOC_ACCOUNT = ['entities', 'custodians'];
var AOC_EXTRA = ['sleeves'].concat(AOC_ACCOUNT);
var AOC_CHIPS = AOC_DIMS.concat(AOC_EXTRA);
var AOC_DIM_LABEL = { types: 'Implementation type', forms: 'Allocation', risks: 'Risk level', currencies: 'Currency', hedgings: 'Hedging',
                      sleeves: 'Public Equity sleeve', entities: 'Offering entity', custodians: 'Custodian' };
var AOC_WORDS = { types: 'implementation types', forms: 'allocations', risks: 'risk levels', currencies: 'currencies', hedgings: 'hedging policies',
                  sleeves: 'Public Equity sleeves', entities: 'offering entities', custodians: 'custodians' };
function aocForget() {
  aoc.draft = null; aoc.note = ''; aoc.confirming = false; aoc.askRestore = null; aoc.imp = null;
  aoc.error = null; aoc.flash = ''; aoc.pick = null; aoc.drag = null;
}

async function loadMandateCodes() {
  aoc.busy = true; aoc.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/mandate-codes');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the mandate codes (' + r.status + ')'));
    aoc.data = r.body; aoc.loaded = true; aoc._memo = null;
    if (!aoc.type) aoc.type = r.body.layout[0].type;
    if (!aoc.hedging) aoc.hedging = r.body.hedgings[0];
  } catch (err) { aoc.error = err.message; }
  aoc.busy = false; render();
  loadMandateCodesHistory();
}
async function loadMandateCodesHistory() {
  var r = await api('GET', '/scenario/repository/mandate-codes/history');
  aoc.history = r && r.ok ? (r.body.history || []) : [];
  render();
}

function aocKey(type, form, risk, ccy, hedging) { return [type, form, risk, ccy, hedging].join('|'); }
function aocFormLabel(form) { return String(form).replace(' ex-RA', ' · ex Real Assets'); }
function aocRiskLabels() {
  var out = {};
  aoc.data.options.risks.forEach(function (o) { out[o.value] = o.label; });
  return out;
}
function aocCellWords(key, labels) {
  var p = key.split('|');
  return [p[0], aocFormLabel(p[1]), (labels || aocRiskLabels())[p[2]] || p[2], p[3], p[4]].join(' · ');
}
/* every portfolio on offer, in the console's order (mandateCodes.cells) */
function aocAllCells() {
  if (aoc.data._cells) return aoc.data._cells;
  var out = [];
  aoc.data.layout.forEach(function (t) {
    aoc.data.hedgings.forEach(function (h) {
      t.forms.forEach(function (f) {
        f.risks.forEach(function (r) { r.currencies.forEach(function (c) { out.push(aocKey(t.type, f.form, r.risk, c, h)); }); });
      });
    });
  });
  aoc.data._cells = out;
  return out;
}
function aocTidy(v) { return String(v == null ? '' : v).replace(/\s+/g, ' ').trim(); }
function aocCopy(groups) {
  return groups.map(function (g) {
    var c = { name: g.name, code: g.code };
    AOC_CHIPS.forEach(function (d) { c[d] = (g[d] || []).slice(); });
    return c;
  });
}
function aocGroups() { return aoc.draft || (aoc.data ? aoc.data.groups : []); }
function aocEnsureDraft() {
  if (!aoc.draft) aoc.draft = aocCopy(aoc.data.groups);
  return aoc.draft;
}
/* whether *g* holds the portfolio at *key*: each of its five All, or
   naming the portfolio's. Mirrors mandateCodes.holds. */
function aocHolds(g, key) {
  var parts = key.split('|');
  for (var at = 0; at < AOC_DIMS.length; at += 1) {
    var chosen = g[AOC_DIMS[at]] || [];
    if (chosen.length && chosen.indexOf(parts[at]) === -1) return false;
  }
  return true;
}
/* {key: index of the group that gives it its code}, and how many each
   gives and holds - for the groups as they stand, worked out once a change */
/* the names of the Public Equity sleeves a group names, as they go by now */
function aocNamed(g) {
  var names = aoc.data._sleeveNames;
  if (!names) {
    names = aoc.data._sleeveNames = {};
    (aoc.data.options.sleeves || []).forEach(function (o) { names[o.value] = o.removed ? null : o.label; });
  }
  return (g.sleeves || []).map(function (id) { return names[id]; }).filter(Boolean);
}
/* whether *g* holds an account at entity *e* and custodian *c*: each All,
   or naming it. Mirrors mandateCodes.admits (D319) */
function aocAdmits(g, e, c) {
  return (!(g.entities || []).length || g.entities.indexOf(e) !== -1)
    && (!(g.custodians || []).length || g.custodians.indexOf(c) !== -1);
}
function aocByAccount(g) { return AOC_EXTRA.some(function (d) { return (g[d] || []).length; }); }
/* an account as the table keys it, 'sleeve|entity|custodian', each part
   null where the code does not turn on it. Mirrors mandateCodes.unitParts */
function aocUnitParts(label) {
  var p = label.split('|'), c = p.pop(), e = p.pop();
  return [p.join('|') || null, e || null, c || null];
}
function aocUnitWords(label) {
  var p = aocUnitParts(label);
  return [p[0] && 'Public Equity sleeve ' + p[0], p[1] && 'offering entity ' + p[1], p[2] && 'custodian ' + p[2]]
    .filter(Boolean).join(' · ');
}
/* {key: index of the group that gives it its code} for a portfolio that
   takes its code by the portfolio alone, {key: {account: index, or -1}} for
   one some group naming sleeves, entities or custodians holds (D318, D319),
   and how many each gives and holds - worked out once a change. Mirrors
   mandateCodes.resolve, resolveAccounts and _given. */
function aocResolved() {
  var groups = aocGroups(), sig = JSON.stringify(groups);
  if (aoc._memo && aoc._memo.sig === sig) return aoc._memo;
  var given = {}, byAccount = {}, counts = groups.map(function () { return { gives: 0, holds: 0 }; });
  var named = groups.map(aocNamed), under = aoc.data.sleevesByType || {};
  var values = function (dim) { return (aoc.data.options[dim] || []).map(function (o) { return o.value; }); };
  var ents = values('entities'), custs = values('custodians');
  aocAllCells().forEach(function (key) {
    var holding = groups.map(function (g) { return aocHolds(g, key); });
    var varies = groups.some(function (g, n) { return holding[n] && aocByAccount(g); });
    if (!varies) {
      var first = -1;
      groups.forEach(function (g, n) {
        if (!holding[n]) return;
        counts[n].holds += 1;
        if (first === -1) { first = n; counts[n].gives += 1; }
      });
      if (first !== -1) given[key] = first;
      return;
    }
    var names = function (dim) { return groups.some(function (g, n) { return holding[n] && (g[dim] || []).length; }); };
    var across = [names('entities') ? ents : [null], names('custodians') ? custs : [null]];
    var per = byAccount[key] = {};
    across[0].forEach(function (e) {
      across[1].forEach(function (c) {
        var bySleeve = groups.some(function (g, n) { return holding[n] && (g.sleeves || []).length && aocAdmits(g, e, c); });
        (bySleeve ? (under[key.split('|')[0]] || []) : [null]).forEach(function (name) {
          var found = -1, seen = false, done = false;
          groups.forEach(function (g, n) {
            if (!holding[n] || !aocAdmits(g, e, c)) return;
            var byName = (g.sleeves || []).length, hit = name !== null && named[n].indexOf(name) !== -1;
            if (!byName || hit) counts[n].holds += 1;
            if (done) return;
            if (byName) {
              seen = true;
              if (hit) { found = n; done = true; }
              return;
            }
            if (!seen) found = n;
            done = true;
          });
          per[[name || '', e || '', c || ''].join('|')] = found;
          if (found !== -1) counts[found].gives += 1;
        });
      });
    });
  });
  aoc._memo = { sig: sig, given: given, byAccount: byAccount, counts: counts };
  return aoc._memo;
}
function aocCodeAt(key) {
  var n = aocResolved().given[key];
  return n === undefined ? '' : aocTidy(aocGroups()[n].code);
}
/* a portfolio that takes its code by its account: {account: code, '' for none} */
function aocAccountCodesAt(key) {
  var per = aocResolved().byAccount[key], groups = aocGroups(), out = {};
  if (!per) return null;
  Object.keys(per).forEach(function (label) { out[label] = per[label] === -1 ? '' : aocTidy(groups[per[label]].code); });
  return out;
}
/* every account two tables tell apart at one portfolio, and the code each
   gives it. Mirrors mandateCodes._unitsAcross and _codeAt */
function aocUnitsAcross(a, b) {
  var parts = [{}, {}, {}];
  [a, b].forEach(function (units) {
    Object.keys(units || {}).forEach(function (label) {
      aocUnitParts(label).forEach(function (p, at) { if (p !== null) parts[at][p] = true; });
    });
  });
  var lists = parts.map(function (m) { var k = Object.keys(m).sort(); return k.length ? k : [null]; }), out = [];
  lists[0].forEach(function (n) { lists[1].forEach(function (e) { lists[2].forEach(function (c) { out.push([n, e, c]); }); }); });
  return out;
}
function aocCodeAtUnit(units, plain, unit) {
  if (!units) return plain;
  var hit = Object.keys(units).filter(function (label) {
    return aocUnitParts(label).every(function (p, at) { return p === null || p === unit[at]; });
  })[0];
  return hit === undefined ? '' : (units[hit] || '');
}
function aocGaps() {
  var r = aocResolved(), given = r.given, noCode = 0, noAccount = 0, accounts = {}, groups = {}, order = [];
  aocAllCells().forEach(function (k) {
    var p = k.split('|'), g = p[0] + '|' + p[4] + '|' + p[1], per = r.byAccount[k], missing = 0;
    if (per) {
      Object.keys(per).forEach(function (label) { if (per[label] === -1) { missing += 1; accounts[aocUnitWords(label) || 'no Public Equity sleeve'] = true; } });
      if (!missing) return;
      noAccount += missing;
    } else {
      if (given[k] !== undefined) return;
      noCode += 1;
    }
    if (!groups[g]) { groups[g] = { type: p[0], hedging: p[4], form: p[1], noCode: 0, noAccount: 0 }; order.push(g); }
    if (per) groups[g].noAccount += missing; else groups[g].noCode += 1;
  });
  return { noCode: noCode, noAccount: noAccount, accounts: Object.keys(accounts), groups: order.map(function (g) { return groups[g]; }) };
}
/* each group's problems, keyed by its place: {name, code, idle}. Mirrors
   mandateCodes.normalise */
function aocProblems() {
  var groups = aocGroups(), d = aoc.data, out = {}, names = {}, counts = aocResolved().counts;
  groups.forEach(function (g, n) {
    var p = {}, name = aocTidy(g.name), code = aocTidy(g.code);
    if (!name) p.name = 'Give the group a name.';
    else if (name.length > (d.nameMax || 60)) p.name = 'Keep the name to ' + (d.nameMax || 60) + ' characters.';
    else if (names[name.toLowerCase()] !== undefined) p.name = 'Group ' + (names[name.toLowerCase()] + 1) + ' is called ' + name + ' too: give each a name of its own.';
    if (name && names[name.toLowerCase()] === undefined) names[name.toLowerCase()] = n;
    if (!code) p.code = 'Give the group its mandate code.';
    else if (code.length > (d.codeMax || 40)) p.code = 'Keep the code to ' + (d.codeMax || 40) + ' characters.';
    if (!counts[n].gives) {
      if (!counts[n].holds) p.idle = 'It holds no portfolio on offer: choose again, or take it off.';
      else {
        var above = groups.slice(0, n).filter(function (h) {
          return aocAllCells().some(function (k) { return aocHolds(h, k) && aocHolds(g, k); });
        })[0];
        p.idle = 'Every portfolio it holds is taken by a group above it' + (above ? ', ' + (aocTidy(above.name) || 'unnamed') : '') + ': move it up, or take it off.';
      }
    }
    if (Object.keys(p).length) out[n] = p;
  });
  return out;
}
function aocDimWords(dim, values) {
  if (!values || !values.length) return 'All ' + AOC_WORDS[dim];
  var labels = {};
  aoc.data.options[dim].forEach(function (o) { labels[o.value] = o.label; });
  return values.map(function (v) { return labels[v] || v; }).join(', ');
}
function aocGroupWords(g) {
  return AOC_DIMS.map(function (d) { return aocDimWords(d, g[d]); }).join(' · ')
    + ((g.sleeves || []).length ? ' · Public Equity sleeve ' + aocDimWords('sleeves', g.sleeves) : '')
    + ((g.entities || []).length ? ' · offering entity ' + aocDimWords('entities', g.entities) : '')
    + ((g.custodians || []).length ? ' · custodian ' + aocDimWords('custodians', g.custodians) : '');
}
/* what confirming would move, in the words the history uses. Mirrors
   mandateCodes._changes */
function aocChangeList() {
  if (!aoc.draft || !aoc.data) return [];
  var was = aoc.data.groups, now = aoc.draft.map(function (g) {
    var c = { name: aocTidy(g.name), code: aocTidy(g.code) };
    AOC_CHIPS.forEach(function (d) { c[d] = g[d] || []; });
    return c;
  });
  var by = function (list) { var m = {}; list.forEach(function (g) { m[g.name.toLowerCase()] = g; }); return m; };
  var wasBy = by(was), nowBy = by(now), out = [];
  now.forEach(function (g) {
    var old = wasBy[g.name.toLowerCase()];
    if (!old) { out.push('Group ' + (g.name || 'unnamed') + ' added: ' + (g.code || '—') + ' · ' + aocGroupWords(g)); return; }
    if (old.name !== g.name) out.push('Group ' + old.name + ' renamed ' + g.name);
    if (old.code !== g.code) out.push(g.name + ': code ' + (old.code || '—') + ' → ' + (g.code || '—'));
    AOC_CHIPS.forEach(function (d) {
      if ((old[d] || []).join('|') !== (g[d] || []).join('|')) {
        out.push(g.name + ': ' + AOC_WORDS[d] + ' ' + aocDimWords(d, old[d]) + ' → ' + aocDimWords(d, g[d]));
      }
    });
  });
  was.forEach(function (g) { if (!nowBy[g.name.toLowerCase()]) out.push('Group ' + g.name + ' taken off (' + g.code + ' · ' + aocGroupWords(g) + ')'); });
  var shared = was.filter(function (g) { return nowBy[g.name.toLowerCase()]; }).map(function (g) { return g.name.toLowerCase(); });
  var order = now.filter(function (g) { return wasBy[g.name.toLowerCase()]; }).map(function (g) { return g.name.toLowerCase(); });
  if (shared.join('|') !== order.join('|')) {
    out.push('Group order: ' + was.map(function (g) { return g.name; }).join(', then ') + ' → ' + now.map(function (g) { return g.name; }).join(', then '));
  }
  var moved = 0, saved = aoc.data.byAccount || {};
  aocAllCells().forEach(function (k) {
    var now = aocAccountCodesAt(k), was = saved[k];
    if (!now && !was) { if ((aoc.data.codes[k] || '') !== aocCodeAt(k)) moved += 1; return; }
    aocUnitsAcross(was, now).forEach(function (u) {
      if (aocCodeAtUnit(was, aoc.data.codes[k] || '', u) !== aocCodeAtUnit(now, aocCodeAt(k), u)) moved += 1;
    });
  });
  if (moved) out.push(moved + ' portfolio' + (moved === 1 ? ' takes' : 's take') + ' another code');
  return out;
}
function aocDirty() { return !!aoc.draft && JSON.stringify(aocCopy(aoc.draft)) !== JSON.stringify(aocCopy(aoc.data.groups)) && aocChangeList().length > 0; }

/* one of a group's five: a chip naming what it holds, opening a list to
   choose from - All, or any of them */
function aocDimHtml(g, i, dim) {
  var at = i + '|' + dim, open = aoc.pick === at, chosen = g[dim] || [], held = aoc.confirming || aoc.saving;
  var words = aocDimWords(dim, chosen), opts = aoc.data.options[dim] || [];
  /* a group's sleeves are the ones offered under its types (D318) */
  if (dim === 'sleeves') {
    opts = opts.filter(function (o) {
      return chosen.indexOf(o.value) !== -1 || (!o.removed && (!(g.types || []).length
        || (o.types || []).some(function (t) { return g.types.indexOf(t) !== -1; })));
    });
  }
  var shown = !chosen.length ? 'All' : chosen.length > 2 ? chosen.length + ' of ' + opts.length : words;
  return '<span class="cat-chipwrap aoc-dim"><span class="aoc-dl" id="aocDl-' + i + dim + '">' + AOC_DIM_LABEL[dim] + '</span>'
    + '<button type="button" class="cat-chip' + (chosen.length ? ' on' : '') + '" data-aoc="pick" data-aocarg="' + at + '"'
    + ' aria-expanded="' + open + '" aria-labelledby="aocDl-' + i + dim + ' aocDv-' + i + dim + '" title="' + esc(words) + '"' + (held ? ' disabled' : '') + '>'
    + '<span id="aocDv-' + i + dim + '">' + esc(shown) + '</span> <span class="car">▾</span></button>'
    + (open ? '<div class="cat-menu aoc-menu" role="group" aria-label="' + esc(AOC_DIM_LABEL[dim] + ' of ' + (aocTidy(g.name) || 'the group')) + '">'
        + '<label class="cat-opt aoc-all"><input type="checkbox" data-aocall="' + at + '"' + (chosen.length ? '' : ' checked') + '> <span>All ' + AOC_WORDS[dim] + '</span></label>'
        + opts.map(function (o) {
            return '<label class="cat-opt"><input type="checkbox" data-aocopt="' + esc(at + '|' + o.value) + '"'
              + (chosen.indexOf(o.value) !== -1 ? ' checked' : '') + '> <span>' + esc(o.label) + '</span></label>';
          }).join('')
        + '<button type="button" class="cat-clear" data-aoc="pickdone">Done</button></div>' : '')
    + '</span>';
}
function aocGroupHtml(g, i, count, probs) {
  var counts = aocResolved().counts[i] || { gives: 0, holds: 0 }, p = probs[i] || {}, held = aoc.confirming || aoc.saving;
  var saved = aoc.data.groups.filter(function (x) { return x.name.toLowerCase() === aocTidy(g.name).toLowerCase(); })[0];
  var changed = !saved || JSON.stringify(aocCopy([saved])) !== JSON.stringify(aocCopy([{ name: aocTidy(g.name), code: aocTidy(g.code), types: g.types, forms: g.forms, risks: g.risks, currencies: g.currencies, hedgings: g.hedgings, sleeves: g.sleeves, entities: g.entities, custodians: g.custodians }]));
  var label = esc(aocTidy(g.name) || 'group ' + (i + 1));
  var taken = counts.holds - counts.gives;
  return '<div class="aoc-grp' + (aoc.draft && changed ? ' is-chg' : '') + (p.idle ? ' is-idle' : '') + '" data-aocrow="' + i + '" role="listitem">'
    + '<span class="repo-mv"><span class="repo-grip" draggable="' + (held ? 'false' : 'true') + '" data-aocgrip="' + i + '" title="Drag to move" aria-hidden="true">⋮⋮</span>'
    + '<button type="button" class="repo-mb" data-aoc="move" data-aocarg="' + i + '|-1"' + (i && !held ? '' : ' disabled') + ' aria-label="Move ' + label + ' up">↑</button>'
    + '<button type="button" class="repo-mb" data-aoc="move" data-aocarg="' + i + '|1"' + (i < count - 1 && !held ? '' : ' disabled') + ' aria-label="Move ' + label + ' down">↓</button></span>'
    + '<div class="aoc-gm">'
    + '<div class="aoc-gt">'
    + '<label class="aoc-f"><span>Group ' + (i + 1) + '</span><input type="text" id="aocName-' + i + '" data-aocname="' + i + '" autocomplete="off" maxlength="' + (aoc.data.nameMax || 60) + '"'
    + ' value="' + esc(g.name) + '"' + (p.name ? ' aria-invalid="true"' : '') + (held ? ' disabled' : '') + '></label>'
    + '<label class="aoc-f aoc-fc"><span>Mandate code</span><input type="text" id="aocCode-' + i + '" data-aoccode="' + i + '" autocomplete="off" spellcheck="false" maxlength="' + (aoc.data.codeMax || 40) + '"'
    + ' value="' + esc(g.code) + '"' + (p.code ? ' aria-invalid="true"' : '') + (held ? ' disabled' : '') + '></label>'
    + '<span class="aoc-gives' + (p.idle ? ' none' : '') + '">' + (counts.gives
        ? '<span>Gives <b>' + counts.gives + '</b> portfolio' + (counts.gives === 1 ? ' its' : 's their') + ' code</span>'
          + (taken ? '<small>' + taken + ' more it holds take' + (taken === 1 ? 's' : '') + ' a code from a group above</small>' : '')
        : '<span>Gives no portfolio its code</span>') + '</span>'
    + '<button type="button" class="cat-link x" data-aoc="remove" data-aocarg="' + i + '"' + (held ? ' disabled' : '') + ' aria-label="Take off ' + label + '" title="Take it off">×</button>'
    + '</div>'
    + '<div class="aoc-dims">' + AOC_CHIPS.map(function (d) { return aocDimHtml(g, i, d); }).join('') + '</div>'
    + '<p class="prd-err aoc-gerr" id="aocGErr-' + i + '" role="status">' + esc([p.name, p.code, p.idle].filter(Boolean).join(' ')) + '</p>'
    + '</div></div>';
}

function aocGapsHtml() {
  var g = aocGaps();
  if (!g.noCode && !g.noAccount) return '<div id="aocGaps"><p class="pmm-mut">Every portfolio on offer has a code.</p></div>';
  return '<div id="aocGaps" class="pmm-gaps aoc-gaps"><p>'
    + (g.noCode ? '<b>' + g.noCode + ' portfolio' + (g.noCode === 1 ? '' : 's') + ' on offer '
      + (g.noCode === 1 ? 'is' : 'are') + ' in no group, so ' + (g.noCode === 1 ? 'has' : 'have') + ' no code.</b> '
      + 'A last group of All gives everything else a code. ' : '')
    /* by Public Equity sleeve, offering entity or custodian (D318, D319): no
       fall-through past a group naming sleeves to a group of All */
    + (g.noAccount ? '<b>' + g.noAccount + ' portfolio' + (g.noAccount === 1 ? '' : 's') + ' that take their code by Public Equity sleeve, offering entity or custodian '
      + (g.noAccount === 1 ? 'has' : 'have') + ' no code, with: ' + esc(g.accounts.slice(0, 8).join('; ')) + (g.accounts.length > 8 ? ' and ' + (g.accounts.length - 8) + ' more' : '') + '.</b> '
      + 'Give each a group; a request for one cannot be submitted until then. ' : '')
    + 'An account opening request without a code cannot be submitted. '
    + '<button type="button" class="cat-link" data-aoc="gaps">' + (aoc.showGaps ? 'Hide them' : 'Show them') + '</button></p>'
    + (aoc.showGaps ? '<ul class="aoc-gaplist">' + g.groups.map(function (x) {
        return '<li><button type="button" class="cat-link" data-aoc="goto" data-aocarg="' + esc(x.type + '|' + x.hedging) + '">'
          + esc(x.type + ' · ' + x.hedging + ' · ' + aocFormLabel(x.form)) + '</button> '
          + [x.noCode ? x.noCode + ' without a code' : '', x.noAccount ? x.noAccount + ' with a sleeve, entity or custodian without a code' : '']
              .filter(Boolean).join(', ') + '</li>';
      }).join('') + '</ul>' : '') + '</div>';
}
function aocSaveHtml() {
  if (!aocDirty()) return '<div id="aocSave"></div>';
  var probs = aocProblems(), bad = Object.keys(probs).length, list = aocChangeList(), n = list.length;
  if (aoc.confirming && !bad) {
    return '<div id="aocSave" class="pmm-save is-confirm" role="region" aria-label="Confirm the changes">'
      + '<p><b>Confirm ' + n + ' change' + (n === 1 ? '' : 's') + ' to the mandate codes.</b> '
      + 'An account opening request names the codes as they stand from the moment they are confirmed.</p>'
      + '<ul class="rev-changes">' + list.slice(0, 40).map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('')
      + (n > 40 ? '<li>and ' + (n - 40) + ' more</li>' : '') + '</ul>'
      + '<div class="ent-save"><label for="aocNote">Note <small>optional</small></label>'
      + '<input type="text" id="aocNote" data-aocnote maxlength="' + (aoc.data.noteMax || 240) + '" value="' + esc(aoc.note) + '" placeholder="Why it is changing">'
      + '<button type="button" class="btn btn-primary" id="aocConfirm" data-aoc="save"' + (aoc.saving ? ' disabled' : '') + '>'
      + (aoc.saving ? 'Confirming…' : 'Confirm the changes') + '</button>'
      + '<button type="button" class="btn" data-aoc="unreview"' + (aoc.saving ? ' disabled' : '') + '>Keep editing</button></div></div>';
  }
  return '<div id="aocSave" class="pmm-save">'
    + '<p><b>' + n + ' unconfirmed change' + (n === 1 ? '' : 's') + '.</b> Nothing takes effect until it is confirmed.'
    + (bad ? ' <span class="pmm-bad">Put right the group' + (bad === 1 ? '' : 's') + ' marked red first.</span>' : '') + '</p>'
    + '<div class="ent-save">'
    + '<button type="button" class="btn btn-primary" data-aoc="review"' + (bad ? ' disabled' : '') + '>Review and confirm</button>'
    + '<button type="button" class="btn" data-aoc="discard">Discard</button></div></div>';
}

function aocImportHtml() {
  var i = aoc.imp, pv = i.preview;
  var html = '<div class="pmm-imp" role="region" aria-label="Import a mandate codes file"><h3 class="sv-h3">Import a mandate codes file</h3>'
    + '<p class="pmm-mut">A row a group, in order: Group, MandateCode, ImplementationType, AllocationType, RiskLevel, Currency, Hedging, PublicEquitySleeve, OfferingEntity and Custodian, '
    + 'each of the last eight All, blank, or the ones the group holds separated by commas - as Download as Excel gives them; the sleeves by name. The file replaces every group. '
    + 'A file in the layout before groups, a row a portfolio with All for every one, is read too: each row a group, the rows naming more first.</p>'
    + '<input type="file" id="aocFile" accept=".xlsx,.csv"' + (i.busy ? ' disabled' : '') + '>'
    + (i.busy ? '<p class="repo-loading">Reading ' + esc(i.name) + '…</p>' : '')
    + (i.error ? '<p class="md-err" role="alert">' + esc(i.error) + '</p>' : '');
  if (pv) {
    html += '<p><b>' + esc(pv.name) + '</b> · ' + pv.rows + ' rows read · ' + pv.groups + ' group' + (pv.groups === 1 ? '' : 's')
      + ' · ' + pv.cells + ' portfolios given a code'
      + (pv.before ? ' · in the layout before groups' : '') + (pv.benchmarkColumn ? ' · its Benchmark column is not read' : '')
      + ' · <b>' + pv.changed + ' change' + (pv.changed === 1 ? '' : 's') + '</b></p>'
      + (pv.problems.length ? '<div class="pmm-gaps"><b>Problems: fix them in the file and choose it again.</b><ul>'
          + pv.problems.slice(0, 12).map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('')
          + (pv.problems.length > 12 ? '<li>and ' + (pv.problems.length - 12) + ' more</li>' : '') + '</ul></div>' : '')
      + (pv.noCode ? '<p class="pmm-bad">Once loaded, ' + pv.noCode + (pv.noCode === 1 ? ' portfolio is' : ' portfolios are') + ' in no group.</p>' : '')
      + (pv.changes.length ? '<ul class="rev-changes">' + pv.changes.slice(0, 12).map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('')
          + (pv.changed > 12 ? '<li class="mut">and ' + (pv.changed - 12) + ' more</li>' : '') + '</ul>' : '')
      + (aocDirty() ? '<p class="pmm-bad">Loading it discards the changes on screen.</p>' : '')
      + '<div class="ent-save"><label for="aocImpNote">Note <small>optional</small></label>'
      + '<input type="text" id="aocImpNote" data-aocimpnote maxlength="' + (aoc.data.noteMax || 240) + '" value="' + esc(i.note) + '" placeholder="Loaded ' + esc(pv.name) + '">'
      + '<button type="button" class="btn btn-primary" data-aoc="apply"' + (pv.problems.length || !pv.changed || aoc.saving ? ' disabled' : '') + '>'
      + (aoc.saving ? 'Loading…' : 'Load the file') + '</button>'
      + '<button type="button" class="btn" data-aoc="impcancel">Cancel</button></div>';
  } else {
    html += '<div class="ent-save"><button type="button" class="btn" data-aoc="impcancel">Cancel</button></div>';
  }
  return html + '</div>';
}

function aocHistoryHtml() {
  if (aoc.history === null) return '<p class="repo-loading">Loading the history…</p>';
  if (!aoc.history.length) return '<p class="sv-hint">Nothing saved yet: the starting groups are in force.</p>';
  var words = { imported: 'file loaded', updated: 'edited', reverted: 'restored', seeded: 'the starting groups' };
  /* revision 0: the desk's groups before any save, which can be put back */
  var seed = { revision: 0, action: 'seeded', at: '', actor: '', groups: (aoc.data.seed || []).length, current: false, note: '',
               changes: (aoc.data.seed || []).map(function (g) { return g.name + ': ' + g.code + ' · ' + aocGroupWords(g); }), changed: 0 };
  return '<ol class="ent-hist pmm-hist">' + aoc.history.concat([seed]).map(function (h) {
    var open = aoc.openRev === h.revision, shown = open ? h.changes : h.changes.slice(0, 6);
    return '<li><b>Revision ' + h.revision + '</b> · ' + esc(words[h.action] || h.action) + (h.at ? ' · ' + esc(shortDateTime(h.at)) : '')
      + (h.actor ? ' · ' + esc(h.actor) : '') + ' · ' + h.groups + ' group' + (h.groups === 1 ? '' : 's')
      + (h.current ? ' <span class="ntc-pill live">in force</span>'
         : ' <button type="button" class="cat-link" data-aoc="restore" data-aocarg="' + h.revision + '"' + (aoc.saving ? ' disabled' : '') + '>Restore this revision</button>')
      + (aoc.askRestore === h.revision ? '<div class="prd-ask" role="alertdialog" aria-label="Restore revision ' + h.revision + '"><p>Put revision '
          + h.revision + ' back in force? Its groups replace the ones in force now' + (aocDirty() ? ', and the changes on screen are discarded' : '')
          + '. It is kept as a new revision.</p>'
          + '<button type="button" class="btn btn-primary" data-aoc="restoreyes" data-aocarg="' + h.revision + '"' + (aoc.saving ? ' disabled' : '') + '>Confirm the restore</button>'
          + '<button type="button" class="btn" data-aoc="restoreno">Cancel</button></div>' : '')
      + (h.note ? '<p class="act-note">“' + esc(h.note) + '”</p>' : '')
      + (shown.length ? '<ul class="rev-changes">' + shown.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>' : '')
      + (h.changes.length > 6 ? '<button type="button" class="cat-link" data-aoc="rev" data-aocarg="' + h.revision + '">'
          + (open ? 'Show fewer' : 'Show all ' + h.changes.length + (h.changed > h.changes.length ? ' of ' + h.changed : '') + ' changes') + '</button>' : '')
      + '</li>';
  }).join('') + '</ol>';
}

function aocSegHtml(label, what, values, current, words) {
  return '<div class="aoc-seg"><span class="pmm-mut">' + esc(label) + '</span><div class="pmm-prods" role="tablist" aria-label="' + esc(label) + '">'
    + values.map(function (v, i) {
        return '<button type="button" role="tab" aria-selected="' + (v === current) + '" data-aoc="' + what + '" data-aocarg="' + esc(v) + '">'
          + esc(words ? words[i] : v) + '</button>';
      }).join('') + '</div></div>';
}
/* each portfolio's code as the groups stand, a type and a hedging policy
   at a time: read only, its group named on hover */
function aocBlockHtml(type, f) {
  var ccys = aoc.data.currencies, groups = aocGroups(), given = aocResolved().given;
  return '<div class="pmm-blk aoc-blk"><h4>' + esc(f.label)
    + (f.form === 'Custom' ? ' <small class="pmm-mut">custom portfolios, by risk profile</small>' : '') + '</h4>'
    + '<table class="pmm-g aoc-g"><thead><tr><th scope="col">Risk</th>'
    + ccys.map(function (c) { return '<th scope="col">' + esc(c) + '</th>'; }).join('') + '</tr></thead><tbody>'
    + f.risks.map(function (r) {
        return '<tr><th scope="row">' + esc(r.label) + '</th>' + ccys.map(function (c) {
          if (r.currencies.indexOf(c) === -1) return '<td class="no">not offered</td>';
          var key = aocKey(type, f.form, r.risk, c, aoc.hedging), n = given[key];
          /* by its Public Equity sleeve, offering entity or custodian (D318,
             D319): each code it can take */
          var per = aocAccountCodesAt(key);
          if (per) {
            var names = Object.keys(per), codes = [], missing = names.filter(function (x) { return !per[x]; }).length;
            names.forEach(function (x) { if (per[x] && codes.indexOf(per[x]) === -1) codes.push(per[x]); });
            return '<td class="aoc-v' + (missing ? ' gap' : '') + '" title="' + esc(names.map(function (x) {
              return (aocUnitWords(x) || 'no Public Equity sleeve') + ': ' + (per[x] || 'no code'); }).join('; ')) + '">' + esc(codes.join(' / ') || '—') + (missing ? ' <small>+' + missing + ' none</small>' : '') + '</td>';
          }
          if (n === undefined) return '<td class="gap" title="In no group">—</td>';
          var g = groups[n], changed = (aoc.data.codes[key] || '') !== aocTidy(g.code);
          return '<td class="aoc-v' + (changed ? ' chg' : '') + '" title="' + esc('From ' + (aocTidy(g.name) || 'group ' + (n + 1))) + '">'
            + esc(aocTidy(g.code) || '—') + '</td>';
        }).join('') + '</tr>';
      }).join('') + '</tbody></table></div>';
}

function mandateCodesViewHtml(subs) {
  if (!aoc.data) {
    return '<div class="repo-b ent-b pmm-b aoc-b">' + subs + '<p class="repo-loading">' + (aoc.error ? esc(aoc.error) : 'Loading the mandate codes…') + '</p></div>';
  }
  var d = aoc.data, groups = aocGroups(), probs = aocProblems(), held = aoc.confirming || aoc.saving;
  var t = d.layout.filter(function (x) { return x.type === aoc.type; })[0] || d.layout[0];
  var status = (d.revision
    ? 'Revision ' + d.revision + (d.updatedBy ? ' · saved by ' + esc(d.updatedBy) : '') + (d.updatedAt ? ' ' + esc(shortDate(d.updatedAt)) : '')
    : 'The starting groups, not yet saved')
    + ' · ' + d.groups.length + ' group' + (d.groups.length === 1 ? '' : 's') + ' · ' + d.cells + ' portfolios on offer';
  return '<div class="repo-b ent-b pmm-b aoc-b">' + subs
    + '<h3 class="sv-h3">Mandate codes</h3>'
    + '<p class="pmm-lede">The code the account opening request names for the mandate’s own row of its SMA Details. '
    + 'Mandates share codes by group: a group holds the portfolios its five choices name - implementation type, allocation, risk level, currency and hedging, All where none is chosen. '
    + 'A portfolio takes the code of the <b>first</b> group that holds it, so put a narrow group above a wide one, and a last group of All for everything else. '
    + 'A group may also name the <b>Public Equity sleeves</b> it holds: a portfolio such a group holds then takes its code by its sleeve, and a sleeve no group names has no code - it never falls through to a group of All. '
    + 'And it may name the <b>offering entities and custodians</b> it holds: an account opening request at another is passed over it. The request fills the code once its choices settle it, and until then the code waits. '
    + 'The mandate’s benchmark is in MAP Benchmarks, and a separate account’s own code and benchmark come from the Catalogue.</p>'
    + (aoc.flash ? '<p class="prd-flash" role="status">' + esc(aoc.flash) + '</p>' : '')
    + (aoc.error ? '<p class="md-err" role="alert">' + esc(aoc.error) + '</p>' : '')
    + '<div class="pmm-bar"><button type="button" class="btn btn-primary" data-aoc="add"' + (held || groups.length >= (d.groupsMax || 2000) ? ' disabled' : '') + '>+ Add a group</button>'
    + '<button type="button" class="btn" data-aoc="import"' + (aoc.imp || held ? ' disabled' : '') + '>Import Excel</button>'
    + '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/mandate-codes.xlsx') + '" download>Download as Excel</a>'
    + '<span class="pmm-mut">' + status + '</span></div>'
    + (aoc.imp ? aocImportHtml() : '')
    + aocGapsHtml()
    + '<div class="aoc-list" role="list" aria-label="Mandate code groups, first first">'
    + (groups.length ? groups.map(function (g, i) { return aocGroupHtml(g, i, groups.length, probs); }).join('')
       : '<p class="sv-hint">No groups: every portfolio is without a code. Add one.</p>')
    + '</div>'
    + aocSaveHtml()
    + '<h3 class="sv-h3">Each portfolio’s code ' + '<button type="button" class="cat-link" data-aoc="look" aria-expanded="' + aoc.look + '">' + (aoc.look ? 'Hide' : 'Show') + '</button></h3>'
    + (aoc.look
        ? '<p class="pmm-mut">As the groups above stand' + (aoc.draft ? ', with the changes not yet confirmed' : '') + '. Hover a code for the group it comes from.</p>'
          + '<div class="aoc-pick">'
          + aocSegHtml('Implementation type', 'type', d.layout.map(function (x) { return x.type; }), t.type)
          + aocSegHtml('Hedging', 'hedging', d.hedgings, aoc.hedging)
          + '</div>'
          + '<div class="pmm-blocks aoc-blocks">' + t.forms.map(function (f) { return aocBlockHtml(t.type, f); }).join('') + '</div>'
        : '')
    + '<h3 class="sv-h3">History</h3>' + aocHistoryHtml() + '</div>';
}

/* a typed name or code changes the draft, its group's message and the save
   bar - never the list under the caret */
function aocRefreshParts(i) {
  var probs = aocProblems(), p = probs[i] || {};
  var err = document.getElementById('aocGErr-' + i);
  if (err) err.textContent = [p.name, p.code, p.idle].filter(Boolean).join(' ');
  ['aocName-' + i, 'aocCode-' + i].forEach(function (id, k) {
    var el = document.getElementById(id);
    if (!el) return;
    if (k === 0 ? p.name : p.code) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid');
  });
  var host = document.getElementById('aocSave');
  if (host) host.outerHTML = aocSaveHtml();
}
function aocMove(from, to) {
  var list = aocEnsureDraft();
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return false;
  var g = list.splice(from, 1)[0];
  list.splice(to, 0, g);
  aoc.pick = null;
  App.announce('polite', (aocTidy(g.name) || 'The group') + ' is now ' + (to + 1) + ' of ' + list.length + '.');
  return true;
}
/* a new group goes above a last group of All, where it takes what it
   holds from that one, else at the end; its implementation types open */
function aocAdd() {
  var list = aocEnsureDraft(), names = {}, n = 1;
  list.forEach(function (g) { names[aocTidy(g.name).toLowerCase()] = true; });
  while (names[('New group ' + n).toLowerCase()]) n += 1;
  var g = { name: 'New group ' + n, code: '' };
  AOC_CHIPS.forEach(function (d) { g[d] = []; });
  var last = list[list.length - 1];
  var at = last && AOC_DIMS.every(function (d) { return !(last[d] || []).length; }) ? list.length - 1 : list.length;
  list.splice(at, 0, g);
  aoc.pick = at + '|types';
  return at;
}

async function aocWrite(method, path, body, done) {
  if (aoc.saving) return false;
  aoc.saving = true; aoc.error = null; render();
  var ok = false;
  try {
    var r = await api(method, '/scenario/repository/mandate-codes' + path, Object.assign({ base: aoc.data.revision }, body));
    if (r && !r.ok) aoc.error = r.body.error || ('Could not save the mandate codes (' + r.status + ')');
    else if (r) {
      aoc.data = r.body.mandateCodes; aoc._memo = null; aoc.draft = null; aoc.note = ''; aoc.confirming = false; aoc.pick = null;
      aoc.flash = done + ' Revision ' + aoc.data.revision + '.';
      aoc.history = null; loadMandateCodesHistory();
      ok = true;
    }
  } catch (err) { aoc.error = err.message; }
  aoc.saving = false; render();
  return ok;
}
async function aocPreview(file) {
  var i = aoc.imp;
  if (!i || !file) return;
  i.busy = true; i.error = null; i.preview = null; i.name = file.name; render();
  try {
    i.content = await impRead(file);
    var r = await api('POST', '/scenario/repository/mandate-codes/import/preview', { name: file.name, content: i.content });
    if (r && !r.ok) i.error = r.body.error || ('Could not read the file (' + r.status + ')');
    else if (r) i.preview = r.body;
  } catch (err) { i.error = err.message; }
  i.busy = false; render();
}

function aocClick(ds) {
  if (ds.aosub !== undefined) {
    ao.view = ds.aosub;
    if (ao.view === 'codes' && !aoc.loaded) loadMandateCodes();
    if (ao.view === 'benchmarks' && !pbm.loaded) loadBenchmarks();
    render(); return true;
  }
  if (ds.aoc === undefined) return false;
  var what = ds.aoc, arg = ds.aocarg;
  aoc.flash = '';
  if (what === 'type') { aoc.type = arg; render(); return true; }
  if (what === 'hedging') { aoc.hedging = arg; render(); return true; }
  if (what === 'look') { aoc.look = !aoc.look; render(); return true; }
  if (what === 'gaps') { aoc.showGaps = !aoc.showGaps; render(); return true; }
  if (what === 'goto') { var g = arg.split('|'); aoc.type = g[0]; aoc.hedging = g[1]; aoc.look = true; render(); return true; }
  if (what === 'pick') {
    aoc.pick = aoc.pick === arg ? null : arg;
    render();
    var first = aoc.pick && document.querySelector('[data-aocall="' + arg + '"]'); if (first) first.focus();
    return true;
  }
  if (what === 'pickdone') {
    var was = aoc.pick; aoc.pick = null; render();
    if (was) { var back = document.querySelector('[data-aoc="pick"][data-aocarg="' + was + '"]'); if (back) back.focus(); }
    return true;
  }
  if (what === 'add') {
    var at = aocAdd(); render();
    var box = document.getElementById('aocName-' + at); if (box) { box.focus(); box.select(); }
    return true;
  }
  if (what === 'remove') {
    var list = aocEnsureDraft(), n = parseInt(arg, 10), gone = list.splice(n, 1)[0];
    aoc.pick = null;
    App.announce('polite', (aocTidy(gone && gone.name) || 'The group') + ' taken off. Confirm to keep it so.');
    render(); return true;
  }
  if (what === 'move') {
    var m = arg.split('|'), from = parseInt(m[0], 10), to = from + parseInt(m[1], 10);
    if (aocMove(from, to)) {
      render();
      var mb = document.querySelector('[data-aoc="move"][data-aocarg="' + to + '|' + m[1] + '"]:not([disabled])')
        || document.querySelector('[data-aocrow="' + to + '"] [data-aoc="move"]:not([disabled])');
      if (mb) mb.focus();
    }
    return true;
  }
  /* nothing takes effect until it is confirmed (D205) */
  if (what === 'review') { aoc.confirming = true; aoc.pick = null; sv.focus = '#aocConfirm'; render(); return true; }
  if (what === 'unreview') { aoc.confirming = false; render(); return true; }
  if (what === 'save') {
    if (!aoc.confirming) return true;
    var groups = aoc.draft.map(function (x) {
      var c = { name: aocTidy(x.name), code: aocTidy(x.code) };
      AOC_CHIPS.forEach(function (d2) { c[d2] = (x[d2] || []).slice(); });
      return c;
    });
    aocWrite('PUT', '', { groups: groups, note: aoc.note.trim() }, 'Changes confirmed.');
    return true;
  }
  if (what === 'discard') { aoc.draft = null; aoc.note = ''; aoc.error = null; aoc.confirming = false; aoc.pick = null; render(); return true; }
  if (what === 'import') { aoc.imp = { name: '', content: '', preview: null, note: '', busy: false, error: null }; sv.focus = '#aocFile'; render(); return true; }
  if (what === 'impcancel') { aoc.imp = null; render(); return true; }
  if (what === 'apply') {
    var i = aoc.imp;
    aocWrite('POST', '/import', { name: i.preview.name, content: i.content, note: (i.note || '').trim() },
             i.preview.name + ' loaded.').then(function (ok) { if (ok) { aoc.imp = null; render(); } });
    return true;
  }
  if (what === 'restore') { aoc.askRestore = parseInt(arg, 10); render(); return true; }
  if (what === 'restoreno') { aoc.askRestore = null; render(); return true; }
  if (what === 'restoreyes') {
    aoc.askRestore = null;
    aocWrite('POST', '/revert', { revision: parseInt(arg, 10) }, 'Revision ' + arg + ' restored.');
    return true;
  }
  if (what === 'rev') { var n2 = parseInt(arg, 10); aoc.openRev = aoc.openRev === n2 ? null : n2; render(); return true; }
  return false;
}
/* a choice ticked in a group's list: All clears the rest; every one ticked
   is All again */
function aocChange(el) {
  if (repo.view !== 'accountOpening') return false;
  if (el.id === 'aocFile' && el.files && el.files[0]) { aocPreview(el.files[0]); return true; }
  var ds = el.dataset || {};
  if (ds.aocall === undefined && ds.aocopt === undefined) return false;
  var parts = (ds.aocall !== undefined ? ds.aocall : ds.aocopt).split('|');
  var g = aocEnsureDraft()[parseInt(parts[0], 10)], dim = parts[1];
  if (!g) return true;
  if (ds.aocall !== undefined) g[dim] = [];
  else {
    var value = parts.slice(2).join('|');
    if (dim === 'sleeves') value = parseInt(value, 10);           /* a sleeve by its id (D318) */
    var chosen = (g[dim] || []).slice(), at = chosen.indexOf(value);
    if (el.checked && at === -1) chosen.push(value);
    if (!el.checked && at !== -1) chosen.splice(at, 1);
    var order = aoc.data.options[dim].map(function (o) { return o.value; });
    chosen = order.filter(function (v) { return chosen.indexOf(v) !== -1; });
    g[dim] = chosen.length === order.length ? [] : chosen;
  }
  var focusSel = ds.aocall !== undefined ? '[data-aocall="' + ds.aocall + '"]' : '[data-aocopt="' + ds.aocopt.replace(/"/g, '\\"') + '"]';
  render();
  var back = document.querySelector(focusSel); if (back) back.focus();
  return true;
}
function aocInput(eds, el) {
  if (repo.view !== 'accountOpening') return false;
  if (eds.aocname !== undefined || eds.aoccode !== undefined) {
    var i = parseInt(eds.aocname !== undefined ? eds.aocname : eds.aoccode, 10), g = aocEnsureDraft()[i];
    if (!g) return true;
    if (eds.aocname !== undefined) g.name = el.value; else g.code = el.value;
    aocRefreshParts(i);
    return true;
  }
  if (eds.aocnote !== undefined) { aoc.note = el.value; return true; }
  if (eds.aocimpnote !== undefined) { if (aoc.imp) aoc.imp.note = el.value; return true; }
  return false;
}

/* a group dragged by its grip (D215): dropped above or below another */
function aocDropMark(row, after) {
  document.querySelectorAll('[data-aocrow].drop-before, [data-aocrow].drop-after').forEach(function (r) {
    r.classList.remove('drop-before'); r.classList.remove('drop-after'); });
  if (row) row.classList.add(after ? 'drop-after' : 'drop-before');
}
document.addEventListener('dragstart', function (e) {
  var grip = e.target.closest && e.target.closest('[data-aocgrip]');
  if (!grip || !repo.open || repo.view !== 'accountOpening' || grip.getAttribute('draggable') !== 'true') return;
  aoc.drag = parseInt(grip.dataset.aocgrip, 10);
  var row = grip.closest('[data-aocrow]');
  if (row) row.classList.add('dragging');
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move';
    try { e.dataTransfer.setData('text/plain', String(aoc.drag)); if (row) e.dataTransfer.setDragImage(row, 20, 16); } catch (err) { /* old engines */ }
  }
});
document.addEventListener('dragover', function (e) {
  if (aoc.drag == null || !repo.open) return;
  var row = e.target.closest && e.target.closest('[data-aocrow]');
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect();
  aocDropMark(row, e.clientY > box.top + box.height / 2);
});
document.addEventListener('drop', function (e) {
  if (aoc.drag == null || !repo.open) return;
  var row = e.target.closest && e.target.closest('[data-aocrow]');
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect(), over = parseInt(row.dataset.aocrow, 10);
  var from = aoc.drag, to = over + (e.clientY > box.top + box.height / 2 ? 1 : 0);
  if (from < to) to -= 1;
  aoc.drag = null; aocDropMark(null);
  if (aocMove(from, to)) render();
});
document.addEventListener('dragend', function () {
  if (aoc.drag == null) return;
  aoc.drag = null; aocDropMark(null);
  document.querySelectorAll('[data-aocrow].dragging').forEach(function (r) { r.classList.remove('dragging'); });
});
/* a group's open list shuts on Escape, or a click outside it */
document.addEventListener('keydown', function (e) {
  if (e.key !== 'Escape' || !aoc.pick || !repo.open || repo.view !== 'accountOpening') return;
  var was = aoc.pick; aoc.pick = null; render();
  var back = document.querySelector('[data-aoc="pick"][data-aocarg="' + was + '"]'); if (back) back.focus();
  e.stopPropagation();
}, true);
document.addEventListener('click', function (e) {
  if (!aoc.pick || !repo.open || repo.view !== 'accountOpening') return;
  if (e.target.closest && e.target.closest('.aoc-dim')) return;
  aoc.pick = null;
  /* a button's own handler draws the page again; a box keeps its focus */
  if (e.target.closest && e.target.closest('button, a')) return;
  var box = e.target.closest && e.target.closest('input[id], textarea[id]');
  render();
  if (box) { var again = document.getElementById(box.id); if (again) again.focus(); }
}, true);

/* ---- the Account Opening tab: MAP benchmarks (D211) ----------------------
   One table: a row a benchmark, with its currency, risk level, hedging
   policy and mnemonic. A proposal's portfolio - its risk level, currency
   and hedging policy - finds its row, Equity Not Hedged the Unhedged one
   (D216), so the table holds no rows for it; the workbook and deck name the
   benchmark, the account opening request names it and its mnemonic, and a
   custom portfolio chooses its own from the benchmarks held. Rows are typed,
   added in the blank row at the foot, deleted, pasted from Excel or loaded
   whole from a file. Nothing takes effect until it is confirmed, and what
   is not confirmed is discarded when the tab is left or the console
   closed. */
var pbm = { data: null, loaded: false, busy: false, error: null, flash: '', draft: null, note: '',
            saving: false, history: null, confirming: false, askRestore: null, openRev: null,
            imp: null, showGaps: false, pasted: '', filter: '' };
var PBM_FIELDS = ['benchmark', 'currency', 'risk', 'hedging', 'mnemonic', 'bonds', 'equity'];
var PBM_HEADS = { benchmark: 'Benchmark', currency: 'Currency', risk: 'Risk', hedging: 'Hedging', mnemonic: 'Mnemonic',
                  bonds: 'Bonds %', equity: 'Equity %' };
/* the benchmark's split between bonds and equity, as the server reads it
   (D278): both blank, or two shares of 0 to 100 adding to 100 - one given,
   the other is the rest. {bonds, equity} as text, or {bad} */
function pbmShown(v) { return (Math.round(v * 10) / 10).toString(); }
function pbmSplit(r) {
  function num(v) { var t = aocTidy(v).replace(/%/g, '').trim(); return t === '' ? null : (isNaN(+t) ? NaN : +t); }
  var b = num(r.bonds), e = num(r.equity);
  if (b === null && e === null) return { bonds: '', equity: '' };
  if (Number.isNaN(b) || Number.isNaN(e)) return { bad: 'Bonds % and Equity % are numbers' };
  if (b === null) b = 100 - e;
  if (e === null) e = 100 - b;
  if (b < 0 || b > 100 || e < 0 || e > 100) return { bad: 'Each between 0 and 100' };
  if (Math.abs(b + e - 100) > 0.05) return { bad: 'They add to ' + pbmShown(b + e) + ', not 100' };
  return { bonds: pbmShown(b), equity: pbmShown(e) };
}
function pbmSplitWords(r) { return r && r.bonds ? r.bonds + '/' + r.equity : '—'; }
/* A benchmark's split read from its name (D279): "40% JPM GBI UK 1-10 year /
   60% MSCI All Country World Index (50% GBP hedged)" is bonds 40, equity 60.
   What is in brackets is left out (a hedge ratio is not a share); each
   "NN% <index>" part is bonds or equity by the index it names; a name with no
   shares that names only equity indices is all equity, only bond indices all
   bonds. {bonds, equity} as text, or null where the name cannot be read: a
   part neither, or shares not adding to 100. */
var PBM_EQUITY_WORDS = /\b(msci|acwi|equit(y|ies)|stocks?|s&p|stoxx|russell|nikkei|topix|ftse (100|250|all[- ]share|all[- ]world|world)|world index|all country|dow jones|nasdaq|smallcap|small cap|large cap|mid cap|spi|smi|dax|cac|hang seng|asx)\b/i;
var PBM_BOND_WORDS = /\b(bonds?|bloomberg|barclays|aggregate|agg|treasur(y|ies)|gilts?|gbi|wgbi|govt|government|sovereign|credit|fixed income|corporate|high yield|ice bofa|bofa|jpm|j\.?p\.? ?morgan|emb|embi|cembi|tips|inflation[- ]linked|t-bills?|cash|libor|sonia|sofr|saron|estr|deposit|sbi|iboxx|markit|euromts|bunds?|jgbs?|aaa-bbb)\b/i;
function pbmKind(words) {
  var eq = PBM_EQUITY_WORDS.test(words), bd = PBM_BOND_WORDS.test(words);
  return eq && !bd ? 'equity' : bd && !eq ? 'bonds' : null;
}
function pbmSplitFromName(name) {
  var text = String(name || '').replace(/\([^()]*\)/g, ' ');
  var parts = [], re = /(\d+(?:\.\d+)?)\s*%\s*([^%\/+,;]*)/g, m;
  while ((m = re.exec(text))) parts.push({ share: parseFloat(m[1]), words: m[2] });
  if (!parts.length) {
    var whole = pbmKind(text);
    return whole === 'equity' ? { bonds: '0', equity: '100' } : whole === 'bonds' ? { bonds: '100', equity: '0' } : null;
  }
  var bonds = 0, equity = 0;
  for (var i = 0; i < parts.length; i += 1) {
    var kind = pbmKind(parts[i].words);
    if (!kind) return null;
    if (kind === 'bonds') bonds += parts[i].share; else equity += parts[i].share;
  }
  if (Math.abs(bonds + equity - 100) > 0.05) return null;
  return { bonds: pbmShown(bonds), equity: pbmShown(equity) };
}
/* every row with no split yet given the one its name states; the rest left
   as they are, the ones whose name could not be read counted */
function pbmFillFromNames() {
  var draft = pbmEnsureDraft(), filled = 0, unread = [];
  draft.forEach(function (r) {
    if (pbmBlank(r) || aocTidy(r.bonds) || aocTidy(r.equity)) return;
    var got = pbmSplitFromName(r.benchmark);
    if (got) { r.bonds = got.bonds; r.equity = got.equity; filled += 1; }
    else if (unread.indexOf(aocTidy(r.benchmark) || '(no name)') === -1) unread.push(aocTidy(r.benchmark) || '(no name)');
  });
  return { filled: filled, unread: unread };
}
function pbmForget() {
  pbm.draft = null; pbm.note = ''; pbm.confirming = false; pbm.askRestore = null; pbm.imp = null;
  pbm.error = null; pbm.flash = ''; pbm.pasted = '';
}

async function loadBenchmarks() {
  pbm.busy = true; pbm.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/portfolio-benchmarks');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the MAP benchmarks (' + r.status + ')'));
    pbm.data = r.body; pbm.loaded = true;
  } catch (err) { pbm.error = err.message; }
  pbm.busy = false; render();
  loadBenchmarksHistory();
}
async function loadBenchmarksHistory() {
  var r = await api('GET', '/scenario/repository/portfolio-benchmarks/history');
  pbm.history = r && r.ok ? (r.body.history || []) : [];
  render();
}

function pbmSquash(w) { return String(w == null ? '' : w).toLowerCase().replace(/[^a-z0-9]/g, ''); }
/* the option a typed or pasted word names, as the server reads it: its
   name, its label, or the start of only one; null where none */
function pbmMatch(field, word) {
  var d = pbm.data, said = pbmSquash(word);
  if (!said) return null;
  var opts = field === 'currency' ? d.currencies.map(function (c) { return [c, c]; })
    : field === 'risk' ? d.risks.map(function (r) { return [r.risk, r.label]; })
    : d.hedgings.map(function (h) { return [h, h]; });
  var hit = opts.filter(function (o) { return pbmSquash(o[0]) === said || pbmSquash(o[1]) === said; })[0];
  if (hit) return hit[0];
  var starts = opts.filter(function (o) { return pbmSquash(o[0]).indexOf(said) === 0; });
  return starts.length === 1 ? starts[0][0] : null;
}
/* the policy a word names when it is one whose portfolios take another's
   row - Equity Not Hedged takes Unhedged - else null */
function pbmTakesAnother(word) {
  var d = pbm.data, takes = d.readsAs || {}, said = pbmSquash(word);
  if (!said) return null;
  var all = d.hedgings.concat(Object.keys(takes));
  var hit = all.filter(function (h) { return pbmSquash(h) === said; })[0];
  if (!hit) {
    var starts = all.filter(function (h) { return pbmSquash(h).indexOf(said) === 0; });
    hit = starts.length === 1 ? starts[0] : null;
  }
  return hit && takes[hit] ? hit : null;
}
function pbmRiskLabel(risk) {
  var hit = pbm.data.risks.filter(function (r) { return r.risk === risk; })[0];
  return hit ? hit.label : risk;
}
function pbmRows() { return pbm.draft || (pbm.data ? pbm.data.rows : []); }
function pbmEnsureDraft() {
  if (!pbm.draft) pbm.draft = pbm.data.rows.map(function (r) { return Object.assign({}, r); });
  return pbm.draft;
}
function pbmBlank(r) { return PBM_FIELDS.every(function (f) { return !aocTidy(r[f]); }); }
function pbmCellKey(r) { return r.risk + '|' + r.currency + '|' + r.hedging; }
function pbmCellWords(key) { var p = key.split('|'); return pbmRiskLabel(p[0]) + ' · ' + p[1] + ' · ' + p[2]; }
/* each row checked as the server checks it: {row: canonical, bad: {field: words}} */
function pbmChecked() {
  var seen = {}, out = pbmRows().map(function (r) {
    if (pbmBlank(r)) return { blank: true, bad: {} };
    var row = { benchmark: aocTidy(r.benchmark), mnemonic: aocTidy(r.mnemonic),
                currency: pbmMatch('currency', r.currency), risk: pbmMatch('risk', r.risk), hedging: pbmMatch('hedging', r.hedging) };
    var bad = {};
    ['currency', 'risk', 'hedging'].forEach(function (f) {
      if (!row[f]) bad[f] = aocTidy(r[f]) ? '“' + aocTidy(r[f]) + '” is not one on offer' : 'Choose one';
    });
    var other = pbmTakesAnother(r.hedging);
    if (other) bad.hedging = other + ' takes the ' + pbm.data.readsAs[other] + ' benchmark: delete the row';
    if (!row.benchmark) bad.benchmark = 'Name the benchmark';
    else if (row.benchmark.length > (pbm.data.benchmarkMax || 200)) bad.benchmark = 'At most ' + (pbm.data.benchmarkMax || 200) + ' characters';
    if (row.mnemonic.length > (pbm.data.mnemonicMax || 40)) bad.mnemonic = 'At most ' + (pbm.data.mnemonicMax || 40) + ' characters';
    var split = pbmSplit(r);
    if (split.bad) { bad.bonds = split.bad; bad.equity = split.bad; }
    else { row.bonds = split.bonds; row.equity = split.equity; }
    return { row: row, bad: bad };
  });
  out.forEach(function (c, i) {
    if (c.blank || c.bad.currency || c.bad.risk || c.bad.hedging) return;
    var k = pbmCellKey(c.row);
    if (seen[k] !== undefined) {
      var why = 'Another row is for ' + pbmCellWords(k);
      c.bad.dup = why; out[seen[k]].bad.dup = why;
    } else seen[k] = i;
  });
  return out;
}
function pbmBadCount(checked) {
  return checked.filter(function (c) { return Object.keys(c.bad).length; }).length;
}
function pbmByCell(rows) {
  var out = {};
  rows.forEach(function (r) { out[pbmCellKey(r)] = r; });
  return out;
}
function pbmDraftRows(checked) {
  return checked.filter(function (c) { return !c.blank && !Object.keys(c.bad).length; }).map(function (c) { return c.row; });
}
/* what the draft moves, in the history's words - the server's own */
function pbmChangeList(checked) {
  if (!pbm.draft || !pbm.data) return [];
  checked = checked || pbmChecked();
  var was = pbmByCell(pbm.data.rows), now = pbmByCell(pbmDraftRows(checked)), out = [];
  function words(r) { return r.benchmark + (r.mnemonic ? ' (' + r.mnemonic + ')' : ''); }
  pbm.data.portfolios.forEach(function (k) {
    var a = was[k], b = now[k];
    if (!a && !b) return;
    if (!a) out.push(pbmCellWords(k) + ': added ' + words(b));
    else if (!b) out.push(pbmCellWords(k) + ': removed ' + words(a));
    else {
      if (a.benchmark !== b.benchmark) out.push(pbmCellWords(k) + ': ' + a.benchmark + ' → ' + b.benchmark);
      if ((a.mnemonic || '') !== (b.mnemonic || '')) out.push(pbmCellWords(k) + ': mnemonic ' + (a.mnemonic || '—') + ' → ' + (b.mnemonic || '—'));
      if (pbmSplitWords(a) !== pbmSplitWords(b)) out.push(pbmCellWords(k) + ': bonds/equity ' + pbmSplitWords(a) + ' → ' + pbmSplitWords(b));
    }
  });
  return out;
}
function pbmDirty() {
  if (!pbm.draft) return false;
  var c = pbmChecked();
  return pbmBadCount(c) > 0 || pbmChangeList(c).length > 0;
}
function pbmGaps(checked) {
  var held = pbmByCell(pbm.draft ? pbmDraftRows(checked || pbmChecked()) : pbm.data.rows);
  return pbm.data.portfolios.filter(function (k) { return !held[k]; });
}

function pbmSelect(i, field, value, label) {
  var d = pbm.data, canon = pbmMatch(field, value), raw = aocTidy(value);
  var opts = field === 'currency' ? d.currencies.map(function (c) { return [c, c]; })
    : field === 'risk' ? d.risks.map(function (r) { return [r.risk, r.label]; })
    : d.hedgings.map(function (h) { return [h, h]; });
  return '<select data-pbmrow="' + i + '" data-pbmf="' + field + '" aria-label="' + esc(label) + '"' + (pbm.confirming ? ' disabled' : '') + '>'
    + '<option value=""' + (!raw ? ' selected' : '') + '>—</option>'
    + (raw && !canon ? '<option value="' + esc(raw) + '" selected>' + esc(raw) + ' ?</option>' : '')
    + opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (canon === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('')
    + '</select>';
}
function pbmTableHtml() {
  var rows = pbmRows(), checked = pbmChecked(), q = pbmSquash(pbm.filter);
  var saved = pbmByCell(pbm.data.rows);
  var shown = rows.map(function (r, i) { return i; }).filter(function (i) {
    if (!q) return true;
    var r = rows[i];
    return PBM_FIELDS.some(function (f) { return pbmSquash(f === 'risk' ? pbmRiskLabel(pbmMatch('risk', r.risk) || r.risk) : r[f]).indexOf(q) !== -1; });
  });
  function rowHtml(i, r, c) {
    var label = 'Row ' + (i + 1);
    var was = c && c.row && !Object.keys(c.bad).length ? saved[pbmCellKey(c.row)] : null;
    var changed = !!(pbm.draft && c && c.row && !Object.keys(c.bad).length
      && (!was || was.benchmark !== c.row.benchmark || (was.mnemonic || '') !== c.row.mnemonic
          || pbmSplitWords(was) !== pbmSplitWords(c.row)));
    function cls(f) { return c && c.bad[f] ? ' class="bad" title="' + esc(c.bad[f]) + '"' : ''; }
    return '<tr class="' + (c && c.bad.dup ? 'pbm-dup' : '') + (changed ? ' pbm-chg' : '') + '"' + (c && c.bad.dup ? ' title="' + esc(c.bad.dup) + '"' : '') + '>'
      + '<td' + cls('benchmark') + '><input data-pbmrow="' + i + '" data-pbmf="benchmark" autocomplete="off" spellcheck="false" value="' + esc(r.benchmark || '') + '"'
      + ' aria-label="' + esc(label + ', benchmark') + '"' + (r.benchmark ? ' title="' + esc(r.benchmark) + '"' : '') + (pbm.confirming ? ' disabled' : '') + '></td>'
      + '<td' + cls('currency') + '>' + pbmSelect(i, 'currency', r.currency, label + ', currency') + '</td>'
      + '<td' + cls('risk') + '>' + pbmSelect(i, 'risk', r.risk, label + ', risk') + '</td>'
      + '<td' + cls('hedging') + '>' + pbmSelect(i, 'hedging', r.hedging, label + ', hedging') + '</td>'
      + '<td' + cls('mnemonic') + '><input data-pbmrow="' + i + '" data-pbmf="mnemonic" autocomplete="off" spellcheck="false" value="' + esc(r.mnemonic || '') + '"'
      + ' aria-label="' + esc(label + ', mnemonic') + '"' + (pbm.confirming ? ' disabled' : '') + '></td>'
      + ['bonds', 'equity'].map(function (f) {
          return '<td' + cls(f) + '><input data-pbmrow="' + i + '" data-pbmf="' + f + '" inputmode="decimal" autocomplete="off" value="'
            + esc(r[f] || '') + '" aria-label="' + esc(label + ', ' + PBM_HEADS[f]) + '"' + (pbm.confirming ? ' disabled' : '') + '></td>';
        }).join('')
      + '<td class="pbm-x">' + (i < rows.length ? '<button type="button" class="cp-x" data-pbm="del" data-pbmarg="' + i + '" aria-label="Delete ' + esc(label) + '"'
          + (pbm.confirming ? ' disabled' : '') + '>×</button>' : '') + '</td></tr>';
  }
  return '<div class="pbm-wrap"><table class="pmm-g aoc-g pbm-t"><thead><tr>'
    + PBM_FIELDS.map(function (f) { return '<th scope="col" class="pbm-' + f + '">' + PBM_HEADS[f] + '</th>'; }).join('')
    + '<th scope="col" class="pbm-x"><span class="sr-only">Delete</span></th></tr></thead><tbody>'
    + shown.map(function (i) { return rowHtml(i, rows[i], checked[i]); }).join('')
    /* the blank row at the foot: typing or pasting into it adds rows */
    + (q ? '' : rowHtml(rows.length, {}, null).replace('<tr class="', '<tr class="pbm-new '))
    + '</tbody></table></div>';
}

function pbmGapsHtml() {
  var g = pbmGaps();
  if (!g.length) return '<div id="pbmGaps"><p class="pmm-mut">Every portfolio on offer has a benchmark.</p></div>';
  var byH = {};
  g.forEach(function (k) { var h = k.split('|')[2]; byH[h] = (byH[h] || 0) + 1; });
  return '<div id="pbmGaps" class="pmm-gaps aoc-gaps"><p><b>' + g.length + ' portfolio' + (g.length === 1 ? '' : 's')
    + ' on offer ' + (g.length === 1 ? 'has' : 'have') + ' no benchmark.</b> '
    + 'Their proposals are delivered without one, and an account opening request for them cannot be submitted. '
    + '<button type="button" class="cat-link" data-pbm="gaps">' + (pbm.showGaps ? 'Hide them' : 'Show them') + '</button></p>'
    + (pbm.showGaps ? '<ul class="aoc-gaplist">' + g.slice(0, 200).map(function (k) { return '<li>' + esc(pbmCellWords(k)) + '</li>'; }).join('')
        + (g.length > 200 ? '<li>and ' + (g.length - 200) + ' more</li>' : '') + '</ul>' : '') + '</div>';
}

function pbmSaveHtml() {
  if (!pbmDirty()) return '<div id="pbmSave"></div>';
  var checked = pbmChecked(), bad = pbmBadCount(checked), list = pbmChangeList(checked), n = list.length;
  if (pbm.confirming && !bad) {
    var shown = list.slice(0, 60);
    return '<div id="pbmSave" class="pmm-save is-confirm" role="region" aria-label="Confirm the changes">'
      + '<p><b>Confirm ' + n + ' change' + (n === 1 ? '' : 's') + ' to the MAP benchmarks.</b> '
      + 'Proposals delivered from the moment they are confirmed name them.</p>'
      + '<ul class="rev-changes pmm-list">' + shown.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('')
      + (n > shown.length ? '<li class="mut">and ' + (n - shown.length) + ' more</li>' : '') + '</ul>'
      + '<div class="ent-save"><label for="pbmNote">Note <small>optional</small></label>'
      + '<input type="text" id="pbmNote" data-pbmnote maxlength="' + (pbm.data.noteMax || 240) + '" value="' + esc(pbm.note) + '" placeholder="Why it is changing">'
      + '<button type="button" class="btn btn-primary" id="pbmConfirm" data-pbm="save"' + (pbm.saving ? ' disabled' : '') + '>'
      + (pbm.saving ? 'Confirming…' : 'Confirm the changes') + '</button>'
      + '<button type="button" class="btn" data-pbm="unreview"' + (pbm.saving ? ' disabled' : '') + '>Keep editing</button></div></div>';
  }
  return '<div id="pbmSave" class="pmm-save">'
    + '<p>' + n + ' change' + (n === 1 ? '' : 's') + ' not confirmed. Nothing takes effect until you confirm; leave the tab and the changes are discarded.'
    + (pbm.pasted ? ' <span class="pmm-mut">' + esc(pbm.pasted) + '</span>' : '')
    + (bad ? ' <span class="pmm-bad">Correct the ' + bad + ' row' + (bad === 1 ? '' : 's') + ' marked red - hover a cell to see why.</span>' : '') + '</p>'
    + '<div class="ent-save">'
    + '<button type="button" class="btn btn-primary" data-pbm="review"' + (bad || !n ? ' disabled' : '') + '>Review and confirm</button>'
    + '<button type="button" class="btn" data-pbm="discard">Discard</button></div></div>';
}

function pbmImportHtml() {
  var i = pbm.imp, pv = i.preview;
  var html = '<div class="pmm-imp" role="region" aria-label="Import a MAP benchmarks file"><h3 class="sv-h3">Import a MAP benchmarks file</h3>'
    + '<p class="pmm-mut">One row a benchmark: Benchmark, Currency, Risk, Hedging and Mnemonic, matched by their headings. The file replaces the whole table.</p>'
    + '<input type="file" id="pbmFile" accept=".xlsx,.csv"' + (i.busy ? ' disabled' : '') + '>'
    + (i.busy ? '<p class="repo-loading">Reading ' + esc(i.name) + '…</p>' : '')
    + (i.error ? '<p class="md-err" role="alert">' + esc(i.error) + '</p>' : '');
  if (pv) {
    html += '<p><b>' + esc(pv.name) + '</b> · ' + pv.rows + ' rows read · <b>' + pv.changed + ' change' + (pv.changed === 1 ? '' : 's') + '</b></p>'
      + (pv.leftOut ? '<p class="pmm-mut">' + pv.leftOut + ' row' + (pv.leftOut === 1 ? '' : 's') + ' for Equity Not Hedged left out: '
          + 'a portfolio under it takes the Unhedged benchmark.</p>' : '')
      + (pv.problems.length ? '<div class="pmm-gaps"><b>Problems: fix them in the file and choose it again.</b><ul>'
          + pv.problems.slice(0, 12).map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('')
          + (pv.problems.length > 12 ? '<li>and ' + (pv.problems.length - 12) + ' more</li>' : '') + '</ul></div>' : '')
      + (pv.gaps && !pv.problems.length ? '<p class="pmm-bad">Once loaded, ' + pv.gaps + (pv.gaps === 1 ? ' portfolio has' : ' portfolios have') + ' no benchmark.</p>' : '')
      + (pv.changes.length ? '<ul class="rev-changes">' + pv.changes.slice(0, 12).map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('')
          + (pv.changed > 12 ? '<li class="mut">and ' + (pv.changed - 12) + ' more</li>' : '') + '</ul>' : '')
      + (pbmDirty() ? '<p class="pmm-bad">Loading it discards the changes on screen.</p>' : '')
      + '<div class="ent-save"><label for="pbmImpNote">Note <small>optional</small></label>'
      + '<input type="text" id="pbmImpNote" data-pbmimpnote maxlength="' + (pbm.data.noteMax || 240) + '" value="' + esc(i.note) + '" placeholder="Loaded ' + esc(pv.name) + '">'
      + '<button type="button" class="btn btn-primary" data-pbm="apply"' + (pv.problems.length || !pv.changed || pbm.saving ? ' disabled' : '') + '>'
      + (pbm.saving ? 'Loading…' : 'Load the file') + '</button>'
      + '<button type="button" class="btn" data-pbm="impcancel">Cancel</button></div>';
  } else {
    html += '<div class="ent-save"><button type="button" class="btn" data-pbm="impcancel">Cancel</button></div>';
  }
  return html + '</div>';
}

function pbmHistoryHtml() {
  if (pbm.history === null) return '<p class="repo-loading">Loading the history…</p>';
  if (!pbm.history.length) return '<p class="sv-hint">Nothing saved yet: every portfolio is without a benchmark.</p>';
  var words = { imported: 'file loaded', updated: 'edited', reverted: 'restored' };
  return '<ol class="ent-hist pmm-hist">' + pbm.history.map(function (h) {
    var open = pbm.openRev === h.revision, shown = open ? h.changes : h.changes.slice(0, 6);
    return '<li><b>Revision ' + h.revision + '</b> · ' + esc(words[h.action] || h.action) + ' · ' + esc(shortDateTime(h.at))
      + (h.actor ? ' · ' + esc(h.actor) : '') + ' · ' + h.cells + ' row' + (h.cells === 1 ? '' : 's')
      + (h.current ? ' <span class="ntc-pill live">in force</span>'
         : ' <button type="button" class="cat-link" data-pbm="restore" data-pbmarg="' + h.revision + '"' + (pbm.saving ? ' disabled' : '') + '>Restore this revision</button>')
      + (pbm.askRestore === h.revision ? '<div class="prd-ask" role="alertdialog" aria-label="Restore revision ' + h.revision + '"><p>Put revision '
          + h.revision + ' back in force? Its rows replace the ones in force now' + (pbmDirty() ? ', and the changes on screen are discarded' : '')
          + '. It is kept as a new revision.</p>'
          + '<button type="button" class="btn btn-primary" data-pbm="restoreyes" data-pbmarg="' + h.revision + '"' + (pbm.saving ? ' disabled' : '') + '>Confirm the restore</button>'
          + '<button type="button" class="btn" data-pbm="restoreno">Cancel</button></div>' : '')
      + (h.note ? '<p class="act-note">“' + esc(h.note) + '”</p>' : '')
      + (shown.length ? '<ul class="rev-changes">' + shown.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>' : '')
      + (h.changes.length > 6 ? '<button type="button" class="cat-link" data-pbm="rev" data-pbmarg="' + h.revision + '">'
          + (open ? 'Show fewer' : 'Show all ' + h.changes.length + (h.changed > h.changes.length ? ' of ' + h.changed : '') + ' changes') + '</button>' : '')
      + '</li>';
  }).join('') + '</ol>';
}

function benchmarksViewHtml(subs) {
  if (!pbm.data) {
    return '<div class="repo-b ent-b pmm-b aoc-b pbm-b">' + subs + '<p class="repo-loading">' + (pbm.error ? esc(pbm.error) : 'Loading the MAP benchmarks…') + '</p></div>';
  }
  var d = pbm.data, n = d.rows.length;
  var status = d.revision
    ? 'Revision ' + d.revision + (d.updatedBy ? ' · saved by ' + esc(d.updatedBy) : '') + (d.updatedAt ? ' ' + esc(shortDate(d.updatedAt)) : '')
      + ' · ' + n + ' row' + (n === 1 ? '' : 's') + ' · ' + (d.cells - d.gaps.length) + ' of ' + d.cells + ' portfolios with a benchmark'
    : 'No benchmarks yet: ' + d.cells + ' portfolios on offer.';
  return '<div class="repo-b ent-b pmm-b aoc-b pbm-b">' + subs
    + '<h3 class="sv-h3">MAP Benchmarks</h3>'
    + '<p class="pmm-lede">The benchmark of a multi-asset portfolio, its mnemonic and its split between bonds and equity, one row for each currency, risk level and hedging policy: '
    + 'the allocation and the implementation type play no part. A portfolio under Equity Not Hedged takes the Unhedged row, so there are no rows for it. A strategic proposal’s workbook and deck name its portfolio’s benchmark, and the account '
    + 'opening request names it with its mnemonic for the mandate. A custom portfolio’s benchmark is chosen on the proposal from the ones held here. '
    + 'Bonds % and Equity % add to 100 (give one and the other is the rest); the deck’s Defining the Mandate slide draws them as its benchmark doughnut.</p>'
    + '<p class="pmm-mut">Edit a cell, type into the blank row at the foot to add one, or paste a block copied in Excel into the cell where it starts - '
    + 'with its heading row, the columns go in by name. To seed the whole table, import a file.</p>'
    + (pbm.flash ? '<p class="prd-flash" role="status">' + esc(pbm.flash) + '</p>' : '')
    + (pbm.error ? '<p class="md-err" role="alert">' + esc(pbm.error) + '</p>' : '')
    + '<div class="pmm-bar"><button type="button" class="btn btn-primary" data-pbm="import"' + (pbm.imp || pbm.confirming ? ' disabled' : '') + '>Import Excel</button>'
    + (d.revision ? '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/portfolio-benchmarks.xlsx') + '" download>Download as Excel</a>' : '')
    + (pbmRows().length ? '<button type="button" class="btn" data-pbm="fillnames"' + (pbm.imp || pbm.confirming ? ' disabled' : '')
        + ' title="Each row with no Bonds % and Equity % yet takes the split its benchmark’s name states. Nothing is saved until you confirm.">Fill Bonds % / Equity % from the names</button>' : '')
    + '<span class="pmm-mut">' + status + '</span></div>'
    + (pbm.imp ? pbmImportHtml() : '')
    + pbmGapsHtml()
    + '<div class="pbm-tools"><label for="pbmFilter" class="pmm-mut">Filter</label>'
    + '<input type="search" id="pbmFilter" data-pbmfilter value="' + esc(pbm.filter) + '" placeholder="A benchmark, currency, risk level, hedging or mnemonic">'
    + '<button type="button" class="btn" data-pbm="add"' + (pbm.confirming ? ' disabled' : '') + '>Add a row</button></div>'
    + '<div id="pbmTable">' + pbmTableHtml() + '</div>'
    + pbmSaveHtml() + '<h3 class="sv-h3">History</h3>' + pbmHistoryHtml() + '</div>';
}

/* a change redraws the table, keeping the caret where it was */
function pbmRedraw(keep) {
  var host = document.getElementById('pbmTable');
  if (!host) { render(); return; }
  var active = document.activeElement, sel = null, pos = null;
  if (keep && active && active.dataset && active.dataset.pbmrow !== undefined) {
    sel = '[data-pbmrow="' + active.dataset.pbmrow + '"][data-pbmf="' + active.dataset.pbmf + '"]';
    try { pos = active.selectionStart; } catch (e) { pos = null; }
  }
  host.innerHTML = pbmTableHtml();
  ['pbmSave', 'pbmGaps'].forEach(function (id) {
    var h = document.getElementById(id);
    if (h) h.outerHTML = id === 'pbmSave' ? pbmSaveHtml() : pbmGapsHtml();
  });
  if (sel) {
    var back = document.querySelector(sel);
    if (back) { back.focus(); try { if (pos != null) back.setSelectionRange(pos, pos); } catch (e) { /* a select */ } }
  }
}
function pbmPut(i, field, value) {
  var draft = pbmEnsureDraft();
  while (draft.length <= i) draft.push({ benchmark: '', currency: '', risk: '', hedging: '', mnemonic: '', bonds: '', equity: '' });
  draft[i][field] = String(value == null ? '' : value);
}

/* A block copied in Excel and pasted into the table: from the row pasted
   into, down - rows beyond the foot are added. A heading row naming the
   columns places them by name; without, they go in in the table's order
   from the column pasted into. */
function pbmPasteInto(el, text) {
  if (!pbm.data || pbm.confirming) return;
  var lines = String(text).replace(/\r\n?/g, '\n').replace(/\n+$/, '').split('\n').map(function (line) {
    return line.split('\t').map(function (c) { return c.replace(/^"|"$/g, '').trim(); });
  });
  var names = { benchmark: 'benchmark', benchmarkname: 'benchmark', name: 'benchmark', currency: 'currency', ccy: 'currency',
                basecurrency: 'currency', risk: 'risk', risklevel: 'risk', riskprofile: 'risk', hedging: 'hedging',
                hedgingpolicy: 'hedging', mnemonic: 'mnemonic', ticker: 'mnemonic', code: 'mnemonic',
                bonds: 'bonds', bond: 'bonds', fixedincome: 'bonds', equity: 'equity', equities: 'equity' };
  var head = lines[0].map(function (h) { return names[pbmSquash(h)] || null; });
  var byName = head.filter(Boolean).length >= 2;
  var body = byName ? lines.slice(1) : lines;
  var at = parseInt(el.dataset.pbmrow, 10), from = PBM_FIELDS.indexOf(el.dataset.pbmf), put = 0, left = 0;
  body.forEach(function (cells, ri) {
    if (cells.every(function (c) { return !c; })) return;
    var given = {};
    cells.forEach(function (raw, ci) {
      var field = byName ? head[ci] : PBM_FIELDS[from + ci];
      if (field) given[field] = raw;
    });
    /* a row for Equity Not Hedged is left out: it takes the Unhedged one */
    if (pbmTakesAnother(given.hedging)) { left += 1; return; }
    Object.keys(given).forEach(function (f) { pbmPut(at + ri - left, f, given[f]); });
    put += 1;
  });
  pbm.pasted = 'Pasted ' + put + ' row' + (put === 1 ? '' : 's') + (byName ? ', columns placed by their headings' : '') + '.'
    + (left ? ' ' + left + ' row' + (left === 1 ? '' : 's') + ' for Equity Not Hedged left out: it takes the Unhedged benchmark.' : '');
  /* nothing else pasted: say so where it shows without a change */
  if (left && !put) pbm.flash = pbm.pasted.replace(/^Pasted 0 rows[^.]*\. /, '');
  pbm.filter = '';
  render();
}

async function pbmWrite(method, path, body, done) {
  if (pbm.saving) return false;
  pbm.saving = true; pbm.error = null; render();
  var ok = false;
  try {
    var r = await api(method, '/scenario/repository/portfolio-benchmarks' + path, Object.assign({ base: pbm.data.revision }, body));
    if (r && !r.ok) pbm.error = r.body.error || ('Could not save the MAP benchmarks (' + r.status + ')');
    else if (r) {
      pbm.data = r.body.portfolioBenchmarks; pbm.draft = null; pbm.note = ''; pbm.confirming = false; pbm.pasted = '';
      pbm.flash = done + ' Revision ' + pbm.data.revision + '.';
      pbm.history = null; loadBenchmarksHistory();
      ok = true;
    }
  } catch (err) { pbm.error = err.message; }
  pbm.saving = false; render();
  return ok;
}
async function pbmPreview(file) {
  var i = pbm.imp;
  if (!i || !file) return;
  i.busy = true; i.error = null; i.preview = null; i.name = file.name; render();
  try {
    i.content = await impRead(file);
    var r = await api('POST', '/scenario/repository/portfolio-benchmarks/import/preview', { name: file.name, content: i.content });
    if (r && !r.ok) i.error = r.body.error || ('Could not read the file (' + r.status + ')');
    else if (r) i.preview = r.body;
  } catch (err) { i.error = err.message; }
  i.busy = false; render();
}

function pbmClick(ds) {
  if (ds.pbm === undefined) return false;
  var what = ds.pbm, arg = ds.pbmarg;
  pbm.flash = '';
  if (what === 'gaps') { pbm.showGaps = !pbm.showGaps; render(); return true; }
  if (what === 'fillnames') {
    var got = pbmFillFromNames(), n = got.unread.length;   /* each unread name once */
    pbm.filter = '';
    pbm.flash = (got.filled ? 'Filled Bonds % and Equity % on ' + got.filled + ' row' + (got.filled === 1 ? '' : 's') + ' from their names: review and confirm them below.'
                            : 'No row without a split had a name the tool could read.')
      + (n ? ' Left blank, ' + n + ' name' + (n === 1 ? '' : 's') + ' not read: ' + got.unread.slice(0, 5).join('; ') + (n > 5 ? '; and ' + (n - 5) + ' more' : '') + '.' : '');
    if (!got.filled && !pbmChangeList().length) pbm.draft = null;
    render(); return true;
  }
  if (what === 'add') {
    var draft = pbmEnsureDraft();
    draft.push({ benchmark: '', currency: '', risk: '', hedging: '', mnemonic: '', bonds: '', equity: '' });
    pbm.filter = ''; sv.focus = '[data-pbmrow="' + (draft.length - 1) + '"][data-pbmf="benchmark"]';
    render(); return true;
  }
  if (what === 'del') {
    pbmEnsureDraft().splice(parseInt(arg, 10), 1);
    render(); return true;
  }
  /* nothing takes effect until it is confirmed (D211) */
  if (what === 'review') { pbm.confirming = true; sv.focus = '#pbmConfirm'; render(); return true; }
  if (what === 'unreview') { pbm.confirming = false; render(); return true; }
  if (what === 'save') {
    if (!pbm.confirming) return true;
    pbmWrite('PUT', '', { rows: pbmDraftRows(pbmChecked()), note: pbm.note.trim() }, 'Changes confirmed.');
    return true;
  }
  if (what === 'discard') { pbm.draft = null; pbm.note = ''; pbm.error = null; pbm.confirming = false; pbm.pasted = ''; render(); return true; }
  if (what === 'import') { pbm.imp = { name: '', content: '', preview: null, note: '', busy: false, error: null }; sv.focus = '#pbmFile'; render(); return true; }
  if (what === 'impcancel') { pbm.imp = null; render(); return true; }
  if (what === 'apply') {
    var i = pbm.imp;
    pbmWrite('POST', '/import', { name: i.preview.name, content: i.content, note: (i.note || '').trim() },
             i.preview.name + ' loaded.').then(function (ok) { if (ok) { pbm.imp = null; render(); } });
    return true;
  }
  if (what === 'restore') { pbm.askRestore = parseInt(arg, 10); render(); return true; }
  if (what === 'restoreno') { pbm.askRestore = null; render(); return true; }
  if (what === 'restoreyes') {
    pbm.askRestore = null;
    pbmWrite('POST', '/revert', { revision: parseInt(arg, 10) }, 'Revision ' + arg + ' restored.');
    return true;
  }
  if (what === 'rev') { var n2 = parseInt(arg, 10); pbm.openRev = pbm.openRev === n2 ? null : n2; render(); return true; }
  return false;
}
function pbmOn() { return repo.view === 'accountOpening' && ao.view === 'benchmarks'; }
function pbmChange(el) {
  if (!pbmOn()) return false;
  if (el.id === 'pbmFile' && el.files && el.files[0]) { pbmPreview(el.files[0]); return true; }
  if (el.dataset && el.dataset.pbmrow !== undefined && el.tagName === 'SELECT') {
    pbmPut(parseInt(el.dataset.pbmrow, 10), el.dataset.pbmf, el.value);
    pbmRedraw(true); return true;
  }
  /* a typed cell left: its row's marks are redrawn once the caret has
     settled in the next cell, and the caret kept there */
  if (el.dataset && el.dataset.pbmrow !== undefined) { setTimeout(function () { if (pbmOn()) pbmRedraw(true); }, 0); return true; }
  return false;
}
function pbmInput(eds, el) {
  if (!pbmOn()) return false;
  if (eds.pbmrow !== undefined && el.tagName === 'INPUT') {
    var i = parseInt(eds.pbmrow, 10), grew = i >= pbmRows().length;
    pbmPut(i, eds.pbmf, el.value);
    /* the blank row became a row: a new blank row beneath it */
    if (grew) pbmRedraw(true);
    else {
      ['pbmSave', 'pbmGaps'].forEach(function (id) {
        var h = document.getElementById(id);
        if (h) h.outerHTML = id === 'pbmSave' ? pbmSaveHtml() : pbmGapsHtml();
      });
    }
    return true;
  }
  if (eds.pbmfilter !== undefined) {
    pbm.filter = el.value;
    var host = document.getElementById('pbmTable');
    if (host) host.innerHTML = pbmTableHtml();
    return true;
  }
  if (eds.pbmnote !== undefined) { pbm.note = el.value; return true; }
  if (eds.pbmimpnote !== undefined) { if (pbm.imp) pbm.imp.note = el.value; return true; }
  return false;
}

/* a block copied in Excel, pasted into the MAP benchmarks (D211) */
document.addEventListener('paste', function (e) {
  if (!repo.open || !pbmOn()) return;
  var el = e.target;
  if (!el || !el.dataset || el.dataset.pbmrow === undefined) return;
  var text = e.clipboardData ? e.clipboardData.getData('text/plain') : '';
  if (!/[\t\n]/.test(String(text).replace(/\r/g, '\n').trim())) return;
  e.preventDefault();
  pbmPasteInto(el, text);
});

function uncalledViewHtml() {
  if (!fund.data) {
    return '<div class="ucap-b"><p class="repo-loading">'
      + (fund.error ? esc(fund.error) : 'Loading the funding split…') + '</p></div>';
  }
  var d = fund.data, now = fundInForce(), rows = fundRows(), editing = !!fund.draft;
  var readOnly = now.inherited && !editing;
  var scopes = '<option value="*"' + (fund.scope === '*' ? ' selected' : '') + '>Default split · every implementation type</option>'
    + d.variants.map(function (v) {
        var own = (d.overrides || {})[v];
        return '<option value="' + esc(v) + '"' + (fund.scope === v ? ' selected' : '') + '>'
          + esc(v) + (own ? ' · its own split' : ' · uses the default split') + '</option>';
      }).join('');
  var said = fund.scope === '*'
    ? 'Applies to every implementation type that has no split of its own.'
    : now.inherited ? esc(fund.scope) + ' has no split of its own: it uses the default split.'
    : 'Applies to ' + esc(fund.scope) + ' only. Remove it to put the type back on the default split.';
  var elig = fundEligible();
  var body = rows.map(function (row, i) {
    var e = elig.filter(function (x) { return x.category === row.category; })[0];
    var choose = readOnly ? esc(row.category)
      : '<select id="fundCat' + i + '" data-fundcat="' + i + '" aria-label="Category ' + (i + 1) + '">'
        + elig.map(function (x) {
            return '<option value="' + esc(x.category) + '"' + (x.category === row.category ? ' selected' : '')
              + (x.eligible ? '' : ' disabled') + '>' + esc(x.category)
              + (x.eligible ? '' : ' (held by ' + x.heldBy + ' of ' + x.of + ')') + '</option>';
          }).join('') + '</select>';
    var weight = readOnly ? esc(row.weight) + '%'
      : '<span class="fund-w"><input id="fundW' + i + '" data-fundw="' + i + '" inputmode="decimal" autocomplete="off"'
        + ' value="' + esc(row.weight) + '" aria-label="Weight for ' + esc(row.category) + ', percent"><span>%</span></span>';
    return '<tr><td>' + choose + '</td><td class="fund-held">'
      + (e ? e.heldBy + ' of ' + e.of + ' portfolios' : '') + '</td><td class="num">' + weight + '</td><td>'
      + (readOnly || rows.length < 2 ? '' : '<button type="button" class="btn btn-danger fund-rm" data-fundrm="' + i + '" aria-label="Remove ' + esc(row.category) + '">Remove</button>')
      + '</td></tr>';
  }).join('');
  var most = d.maxDestinations || 3;
  var canAdd = !readOnly && rows.length < most && elig.some(function (x) {
    return x.eligible && !rows.some(function (r) { return r.category === x.category; });
  });
  var problems = readOnly ? [] : fundProblems(rows);
  var hist = fund.history && fund.history.scope === fund.scope ? fund.history.entries : null;
  var histHtml = hist == null ? '<p class="repo-loading">' + (fund.historyBusy ? 'Loading…' : '') + '</p>'
    : !hist.length ? '<p class="fund-none">No revisions yet: ' + esc(fund.scope) + ' has always used the default split.</p>'
    : '<ol class="fund-hist">' + hist.map(function (h, i) {
        var what = h.destinations ? h.destinations.map(function (x) { return esc(x.category) + ' ' + esc(String(x.weightPct)) + '%'; }).join(' · ')
          : 'Back on the default split';
        var restorable = i > 0 && h.destinations;
        return '<li><div class="fund-hist-h"><b>r' + h.revision + '</b> <span class="act">' + esc(h.action) + '</span>'
          + (i === 0 && !now.inherited ? ' <span class="now">in force</span>' : '')
          + (restorable ? '<button type="button" class="cat-link" data-fundrestore="' + h.revision + '">Restore</button>' : '')
          + '</div><div class="fund-hist-w">' + what + '</div>'
          + (h.note ? '<div class="fund-hist-n">' + esc(h.note) + '</div>' : '')
          + '<div class="fund-hist-by">' + esc(h.actor || '') + ' · ' + esc(shortDate(h.at)) + '</div></li>';
      }).join('') + '</ol>';
  return '<div class="ucap-b">'
    + '<section class="ucap-main" aria-labelledby="fundTitle">'
    + '<h3 id="fundTitle">Uncalled capital allocation</h3>'
    + '<p class="ucap-lede">Until capital is called, a private-markets commitment is held in these categories, in these weights. '
    + 'The initial allocation on the Implementation screen, the workbook’s Initial Allocation sheet and the deck’s slide all follow it. '
    + 'A change applies to scenarios in progress at once; a delivered proposal keeps the split it was built with, and the register records which.</p>'
    + '<div class="ucap-scope"><label for="fundScope">Applies to</label><select id="fundScope">' + scopes + '</select>'
    + '<span class="ucap-said">' + said + '</span></div>'
    + '<table class="fund-ed"><thead><tr><th scope="col">Held in</th><th scope="col">Held by</th><th scope="col" class="num">Weight</th><th></th></tr></thead>'
    + '<tbody>' + body + '</tbody>'
    + '<tfoot><tr><th scope="row">Total</th><td></td><td class="num" id="fundTotal">' + fundTotalText(rows) + '</td><td></td></tr></tfoot></table>'
    + '<div class="fund-acts">'
    + (canAdd ? '<button type="button" class="btn" data-fundadd>+ Add a category</button>' : '')
    + (fund.scope !== '*' && now.inherited && !editing ? '<button type="button" class="btn" data-fundown>Give ' + esc(fund.scope) + ' its own split</button>' : '')
    + (fund.scope !== '*' && !now.inherited && !editing ? '<button type="button" class="btn btn-danger" data-funddrop>Put ' + esc(fund.scope) + ' back on the default split</button>' : '')
    + '</div>'
    + '<div class="fund-bar" id="fundBar" aria-hidden="true">' + fundBarHtml(rows) + '</div>'
    + '<ul class="fund-msgs" id="fundMsgs">' + problems.map(function (m) { return '<li>' + esc(m) + '</li>'; }).join('') + '</ul>'
    + '<p class="fund-eg" id="fundEg">' + fundExample(rows) + '</p>'
    + '<p class="fund-rule">Only a category every private-markets portfolio holds can take a share: otherwise a portfolio without it would have nowhere to put it. '
    + 'Weights are percentages with up to ' + FUND_PLACES + ' decimal places, so a third is 33.3333.</p>'
    + '</section>'
    + '<aside class="ucap-side" aria-label="History"><h4>History · ' + (fund.scope === '*' ? 'default split' : esc(fund.scope)) + '</h4>' + histHtml + '</aside>'
    + '</div>';
}

function uncalledFooterHtml() {
  var rows = fundRows(), dirty = fundDirty();
  var ok = dirty && !fundProblems(rows).length && fund.note.trim() && !fund.saving;
  return '<div class="repo-f">'
    + '<label class="fund-note" for="fundNote">Note</label>'
    + '<input id="fundNote" class="fund-note-in" type="text" autocomplete="off" value="' + esc(fund.note) + '"'
    + ' placeholder="Why the split is changing (required)">'
    + '<span class="spacer"></span>'
    + (fund.error ? '<span class="md-err" role="alert">' + esc(fund.error) + '</span>' : '')
    + (fund.draft ? '<button type="button" class="btn" data-funddiscard>Discard</button>' : '')
    + '<button type="button" class="btn btn-primary" id="fundSave" data-fundsave' + (ok ? '' : ' disabled') + '>'
    + (fund.saving ? 'Saving…' : 'Save split') + '</button></div>';
}

/* the parts of the view that follow typing, redrawn without the boxes so the
   caret stays where it was */
function fundUpdate() {
  var rows = fundRows();
  var total = document.getElementById('fundTotal'); if (total) total.textContent = fundTotalText(rows);
  var bar = document.getElementById('fundBar'); if (bar) bar.innerHTML = fundBarHtml(rows);
  var msgs = document.getElementById('fundMsgs');
  if (msgs) msgs.innerHTML = fundProblems(rows).map(function (m) { return '<li>' + esc(m) + '</li>'; }).join('');
  var eg = document.getElementById('fundEg'); if (eg) eg.innerHTML = fundExample(rows);
  var save = document.getElementById('fundSave');
  if (save) save.disabled = !(fundDirty() && !fundProblems(rows).length && fund.note.trim() && !fund.saving);
}

function fundStartDraft() {
  if (!fund.draft) fund.draft = fundRows().map(function (r) { return { category: r.category, weight: r.weight }; });
}

async function fundPost(method, path, body) {
  fund.saving = true; fund.error = null; render();
  try {
    var r = await api(method, path, body);
    if (!r) return false;
    if (!r.ok) { fund.error = r.body.error || ('Could not save (' + r.status + ')'); return false; }
    fund.data = r.body.funding || fund.data;
    fund.draft = null; fund.note = '';
    return true;
  } catch (err) { fund.error = err.message; return false; }
  finally {
    fund.saving = false; render(); loadFundingHistory();
  }
}

/* ---- Asset Class Order (D240) ---------------------------------------------
   Each category's asset classes in the order a proposal's tables list its
   lines - one order for every implementation type; within an asset class,
   the sleeve's own row order (D201). Seeded until first saved; an asset
   class that turns up later goes at the end until it is placed. Moved by
   drag or by the arrows; saved whole, with a note, as a new revision. */
var aco = { data: null, loaded: false, busy: false, error: null, draft: null, note: '', saving: false,
            flash: '', drag: null, cat: null };

async function loadClassOrder() {
  aco.busy = true; aco.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/asset-class-order');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the asset class order (' + r.status + ')'));
    aco.data = r.body; aco.loaded = true;
  } catch (err) { aco.error = err.message; }
  aco.busy = false;
  render();
}
/* the order as it stands on the page: the draft, else the one in force */
function acoLists() {
  if (aco.draft) return aco.draft;
  var out = {};
  ((aco.data && aco.data.categories) || []).forEach(function (c) {
    out[c.category] = c.assetClasses.map(function (a) { return a.name; });
  });
  return out;
}
function acoDirty() { return !!aco.draft; }
function acoStartDraft() { if (!aco.draft) aco.draft = acoLists(); }
function acoFacts(category, name) {
  var c = ((aco.data && aco.data.categories) || []).filter(function (x) { return x.category === category; })[0];
  return c ? c.assetClasses.filter(function (a) { return a.name === name; })[0] || null : null;
}
function acoMove(category, from, to) {
  acoStartDraft();
  var list = aco.draft[category];
  if (!list || to < 0 || to >= list.length || from === to) return false;
  list.splice(to, 0, list.splice(from, 1)[0]);
  aco.flash = '';
  return true;
}
/* the category on the page: the one chosen, else the first */
function acoCategory() {
  var cats = (aco.data && aco.data.categories) || [];
  if (!cats.some(function (c) { return c.category === aco.cat; })) aco.cat = cats.length ? cats[0].category : null;
  return aco.cat;
}
/* whether *category*'s list on the page differs from the one in force */
function acoMoved(category) {
  if (!aco.draft) return false;
  var was = ((aco.data.categories || []).filter(function (c) { return c.category === category; })[0] || { assetClasses: [] })
    .assetClasses.map(function (a) { return a.name; });
  return (aco.draft[category] || []).join('\u0001') !== was.join('\u0001');
}
/* the categories down the left, the chosen one's asset classes as one
   list on the right, each row dragged into place or moved with its arrows */
function classOrderViewHtml() {
  if (!aco.data) {
    return '<div class="aco-b"><p class="repo-loading">' + (aco.error ? esc(aco.error) : 'Loading the asset class order…') + '</p></div>';
  }
  var lists = acoLists(), on = acoCategory();
  if (!on) return '<div class="aco-b"><p class="repo-loading">No product carries an asset class yet.</p></div>';
  var rail = aco.data.categories.map(function (c, ci) {
    var n = (lists[c.category] || []).length, moved = acoMoved(c.category);
    var fresh = !aco.data.seeded && c.assetClasses.some(function (a) { return !a.placed; });
    return '<button type="button" class="aco-it' + (c.category === on ? ' on' : '') + '" data-acocat="' + esc(c.category) + '"'
      + ' id="acoCat' + ci + '"' + (c.category === on ? ' aria-current="true"' : '') + '>'
      + '<span class="aco-itn">' + esc(c.category) + '</span>'
      + (moved ? '<span class="aco-tag ed" title="Moved here, not saved yet">moved</span>' : '')
      + (fresh && !moved ? '<span class="aco-tag" title="An asset class new since the order was saved">new</span>' : '')
      + '<small>' + n + '</small></button>';
  }).join('');
  var list = lists[on] || [];
  var rows = list.map(function (name, i) {
    var f = acoFacts(on, name) || { placed: true, carried: true, products: 0 };
    var n = f.products || 0;
    return '<li class="aco-row" draggable="true" data-acorow="' + esc(on) + '|' + i + '">'
      + '<span class="aco-grip" aria-hidden="true" title="Drag to move">⋮⋮</span>'
      + '<span class="aco-n">' + (i + 1) + '</span>'
      + '<b>' + esc(name) + '</b>'
      + '<span class="aco-ct">' + (f.carried ? n + ' product' + (n === 1 ? '' : 's') : 'no product now') + '</span>'
      + (!aco.draft && !aco.data.seeded && !f.placed ? '<span class="aco-tag" title="New since the order was saved: at the end until you place it">not placed yet</span>' : '')
      + '<button type="button" class="aco-mv first" data-acomove="' + esc(on) + '|' + i + '|-1"' + (i === 0 ? ' disabled' : '')
      + ' aria-label="Move ' + esc(name) + ' up">↑</button>'
      + '<button type="button" class="aco-mv" data-acomove="' + esc(on) + '|' + i + '|1"' + (i === list.length - 1 ? ' disabled' : '')
      + ' aria-label="Move ' + esc(name) + ' down">↓</button></li>';
  }).join('');
  var who = aco.data.seeded ? 'Seeded: nobody has saved an order yet.'
    : 'Last saved by ' + esc(aco.data.updatedBy || '—') + ' on ' + esc(shortDate(aco.data.updatedAt)) + ' · version ' + aco.data.revision + '.';
  return '<div class="aco-split"><nav class="aco-rail" aria-label="Categories">' + rail + '</nav>'
    + '<div class="aco-pane"><h3 id="acoTitle">' + esc(on) + '</h3>'
    + '<p class="aco-hint">Drag a row, or use its arrows. A proposal’s tables list this category’s lines in this order, and those of one '
    + 'asset class in the sleeve’s own order. One order for every implementation type. ' + who
    + (aco.flash ? ' <b>' + esc(aco.flash) + '</b>' : '') + '</p>'
    + '<ol class="aco-list" data-acolist="' + esc(on) + '" aria-labelledby="acoTitle">' + rows + '</ol></div></div>';
}
function classOrderFooterHtml() {
  var ok = acoDirty() && !aco.saving;
  return '<div class="repo-f">'
    + '<label class="fund-note" for="acoNote">Note</label>'
    + '<input id="acoNote" class="fund-note-in" type="text" autocomplete="off" value="' + esc(aco.note) + '"'
    + ' placeholder="Why the order is changing (optional)">'
    + '<span class="spacer"></span>'
    + (aco.error && aco.data ? '<span class="md-err" role="alert">' + esc(aco.error) + '</span>' : '')
    + (aco.draft ? '<button type="button" class="btn" data-acodiscard>Discard</button>' : '')
    + '<button type="button" class="btn btn-primary" id="acoSave" data-acosave' + (ok ? '' : ' disabled') + '>'
    + (aco.saving ? 'Saving…' : 'Save order') + '</button></div>';
}
async function acoSave() {
  if (!aco.draft) return;
  aco.saving = true; aco.error = null; render();
  try {
    var r = await api('PUT', '/scenario/repository/asset-class-order',
                      { categories: aco.draft, base: aco.data.revision, note: aco.note });
    if (!r) return;
    if (!r.ok) { aco.error = r.body.error || ('Could not save (' + r.status + ')'); return; }
    aco.data = r.body.order; aco.draft = null; aco.note = '';
    aco.flash = 'Saved · version ' + aco.data.revision + '.';
    if (App.setAssetClassOrders) App.setAssetClassOrders(r.body.orders);
  } catch (err) { aco.error = err.message; }
  finally { aco.saving = false; render(); }
}
function acoClick(ds) {
  if (ds.acomove !== undefined) {
    var m = ds.acomove.split('|'), at = parseInt(m[m.length - 2], 10), by = parseInt(m[m.length - 1], 10);
    var category = m.slice(0, m.length - 2).join('|');
    if (acoMove(category, at, at + by)) {
      var again = at + by;
      render();
      var btn = document.querySelector('[data-acomove="' + (category + '|' + again + '|' + by).replace(/"/g, '\\"') + '"]:not([disabled])')
        || document.querySelector('[data-acomove="' + (category + '|' + again + '|' + (-by)).replace(/"/g, '\\"') + '"]');
      if (btn) btn.focus();
    }
    return true;
  }
  if (ds.acocat !== undefined) { aco.cat = ds.acocat; aco.flash = ''; render(); var t = document.getElementById('acoTitle'); if (t) t.setAttribute('tabindex', '-1'); return true; }
  if (ds.acodiscard !== undefined) { aco.draft = null; aco.note = ''; aco.error = null; render(); return true; }
  if (ds.acosave !== undefined) { acoSave(); return true; }
  return false;
}
document.addEventListener('input', function (e) {
  if (!repo.open || repo.view !== 'classOrder') return;
  if (e.target.id === 'acoNote') {
    aco.note = e.target.value;
  }
});
/* a row dragged within its category: dropped above or below the row under
   the pointer, a line showing where */
function acoRowOf(el) { return el && el.closest ? el.closest('[data-acorow]') : null; }
function acoSplit(v) { var m = v.split('|'); return { category: m.slice(0, -1).join('|'), at: parseInt(m[m.length - 1], 10) }; }
function acoClearMarks() {
  document.querySelectorAll('.aco-row.over-top, .aco-row.over-bottom').forEach(function (r) { r.classList.remove('over-top', 'over-bottom'); });
}
function acoBelow(row, e) { var box = row.getBoundingClientRect(); return e.clientY > box.top + box.height / 2; }
document.addEventListener('dragstart', function (e) {
  var row = acoRowOf(e.target); if (!row || repo.view !== 'classOrder') return;
  aco.drag = acoSplit(row.getAttribute('data-acorow'));
  row.classList.add('dragging');
  try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', row.getAttribute('data-acorow')); } catch (err) { /* old browsers */ }
});
document.addEventListener('dragover', function (e) {
  if (!aco.drag || repo.view !== 'classOrder') return;
  var row = acoRowOf(e.target);
  if (!row || acoSplit(row.getAttribute('data-acorow')).category !== aco.drag.category) return;
  e.preventDefault();
  try { e.dataTransfer.dropEffect = 'move'; } catch (err) { /* old browsers */ }
  var below = acoBelow(row, e);
  acoClearMarks();
  row.classList.add(below ? 'over-bottom' : 'over-top');
});
document.addEventListener('drop', function (e) {
  if (!aco.drag || repo.view !== 'classOrder') return;
  var row = acoRowOf(e.target);
  if (!row) return;
  var over = acoSplit(row.getAttribute('data-acorow'));
  if (over.category !== aco.drag.category) return;
  e.preventDefault();
  var from = aco.drag.at, to = over.at + (acoBelow(row, e) ? 1 : 0);
  if (to > from) to -= 1;
  var category = aco.drag.category;
  aco.drag = null; acoClearMarks();
  if (acoMove(category, from, to)) {
    render();
    var moved = document.querySelector('[data-acorow="' + (category + '|' + to).replace(/"/g, '\\"') + '"]');
    if (moved) { moved.classList.add('landed'); }
  }
});
document.addEventListener('dragend', function () {
  if (!aco.drag && !document.querySelector('.aco-row.dragging')) return;
  aco.drag = null; acoClearMarks();
  document.querySelectorAll('.aco-row.dragging').forEach(function (r) { r.classList.remove('dragging'); });
});

/* ---- Implementation Types (D241) ------------------------------------------
   Every type in the selector's order, with the allocations it offers,
   whether it leaves real assets out, whether it asks for a custodian, the
   base currencies it is offered in (D259) and whether PWAs are offered it. A new type starts with no sleeves and is not
   offered until its sleeves are built; a removed one is kept to put back.
   Saved whole, as a new revision. A type is renamed on its own, at once,
   everywhere its name is stored (D287). */
var typ = { data: null, loaded: false, busy: false, error: null, draft: null, note: '', saving: false,
            flash: '', newName: '', renaming: null, renameTo: '' };

async function loadTypes() {
  typ.busy = true; typ.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/implementation-types');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the implementation types (' + r.status + ')'));
    typ.data = r.body; typ.loaded = true;
  } catch (err) { typ.error = err.message; }
  typ.busy = false;
  render();
}
function typRows() { return typ.draft || (typ.data ? typ.data.types : []); }
function typStart() {
  if (!typ.draft) typ.draft = typ.data.types.map(function (t) {
    return Object.assign({}, t, { allocations: t.allocations.slice(), ccys: typCcys(t).slice() });
  });
  typ.flash = '';
}
/* the base currencies ticked for a type: in a draft, as ticked; saved, the
   ones it is limited to, or every one where it is not (D259) */
function typCcys(t) {
  if (t.ccys) return t.ccys;
  return (t.currencies && t.currencies.length) ? t.currencies : (typ.data.currencies || []);
}
function typSaved(name) { return ((typ.data && typ.data.types) || []).some(function (t) { return t.name === name; }); }
/* what stops a save, in words */
function typProblems(rows) {
  var out = [], seen = {};
  rows.forEach(function (t) {
    var key = t.name.trim().toLowerCase();
    if (seen[key]) out.push('Two types are called ' + t.name + '.');
    seen[key] = true;
    if (!t.removed && !t.allocations.length) out.push(t.name + ' offers no allocation: tick at least one.');
    if (!t.removed && !typCcys(t).length) out.push(t.name + ' is offered in no base currency: tick at least one.');
  });
  if (!rows.some(function (t) { return t.offered && !t.removed && typSaved(t.name); })) out.push('At least one type must be offered to PWAs.');
  return out;
}
function typesViewHtml() {
  if (!typ.data) {
    return '<div class="aco-b"><p class="repo-loading">' + (typ.error ? esc(typ.error) : 'Loading the implementation types…') + '</p></div>';
  }
  var rows = typRows(), allocs = typ.data.allocations, ccys = typ.data.currencies || [];
  var live = rows.map(function (t, i) { return { t: t, i: i }; }).filter(function (x) { return !x.t.removed; });
  var gone = rows.map(function (t, i) { return { t: t, i: i }; }).filter(function (x) { return x.t.removed; });
  var box = function (attr, on, label, disabled, title) {
    return '<input type="checkbox" ' + attr + (on ? ' checked' : '') + (disabled ? ' disabled' : '')
      + ' aria-label="' + esc(label) + '"' + (title ? ' title="' + esc(title) + '"' : '') + '>';
  };
  var body = live.map(function (x, k) {
    var t = x.t, i = x.i, isNew = !typSaved(t.name);
    var sleeves = isNew ? 0 : (t.sleeves || 0);
    return '<tr' + (isNew ? ' class="new"' : '') + '>'
      + '<td class="typ-mv"><button type="button" class="aco-mv" data-typmove="' + i + '|-1"' + (k === 0 ? ' disabled' : '')
      + ' aria-label="Move ' + esc(t.name) + ' up">↑</button><button type="button" class="aco-mv" data-typmove="' + i + '|1"'
      + (k === live.length - 1 ? ' disabled' : '') + ' aria-label="Move ' + esc(t.name) + ' down">↓</button></td>'
      + '<th scope="row">' + typNameHtml(t, isNew) + '</th>'
      + '<td class="c">' + box('data-typoffer="' + i + '"', t.offered && !isNew, 'Offer ' + t.name + ' to PWAs', isNew,
          isNew ? 'A new type is offered once it is saved and its sleeves are built' : '')
      + (t.offered && !isNew && !sleeves ? '<small class="typ-warn">no sleeves</small>' : '') + '</td>'
      + allocs.map(function (a) {
          return '<td class="c">' + box('data-typalloc="' + i + '|' + esc(a) + '"', t.allocations.indexOf(a) !== -1, t.name + ' offers ' + a) + '</td>';
        }).join('')
      + '<td class="c">' + box('data-typra="' + i + '"', t.excludesRealAssets, t.name + ' leaves real assets out') + '</td>'
      + '<td class="c">' + box('data-typcust="' + i + '"', t.custodian, t.name + ' asks for a custodian') + '</td>'
      + '<td class="typ-ccy">' + ccys.map(function (c) {
          return '<label class="typ-ccy-l">' + box('data-typccy="' + i + '|' + esc(c) + '"', typCcys(t).indexOf(c) !== -1,
            t.name + ' offered in ' + c) + esc(c) + '</label>';
        }).join('')
      + (typCcys(t).length && typCcys(t).length < ccys.length
          ? '<small class="typ-ccy-only">' + esc(typCcys(t).join(', ')) + ' scenarios only</small>'
          : '<small class="typ-ccy-all">every base currency</small>') + '</td>'
      + '<td class="num">' + (isNew ? '—' : sleeves) + '</td>'
      + '<td><button type="button" class="btn btn-danger sm" data-typrm="' + i + '">' + (isNew ? 'Drop' : 'Remove') + '</button></td></tr>';
  }).join('');
  var head = '<tr><th></th><th scope="col">Type</th><th scope="col" class="c">Offered to PWAs</th>'
    + allocs.map(function (a) { return '<th scope="col" class="c">' + esc(a) + '</th>'; }).join('')
    + '<th scope="col" class="c">Leaves real assets out</th><th scope="col" class="c">Asks for a custodian</th>'
    + '<th scope="col">Base currencies</th><th scope="col" class="num">Sleeves</th><th></th></tr>';
  var removed = gone.length ? '<div class="typ-gone"><h4>Removed · ' + gone.length + '</h4><ul>'
    + gone.map(function (x) {
        return '<li><b>' + esc(x.t.name) + '</b> <span class="sv-hint">' + (x.t.sleeves || 0) + ' sleeve' + ((x.t.sleeves || 0) === 1 ? '' : 's')
          + ' kept</span> <button type="button" class="btn sm" data-typback="' + x.i + '">Put back</button></li>';
      }).join('') + '</ul></div>' : '';
  var problems = typ.draft ? typProblems(rows) : [];
  var who = typ.data.seeded ? 'The four types the tool came with: nobody has changed them here yet.'
    : 'Last saved by ' + esc(typ.data.updatedBy || '—') + ' on ' + esc(shortDate(typ.data.updatedAt)) + ' · version ' + typ.data.revision + '.';
  return '<div class="aco-b"><div class="aco-head"><h3>Implementation types</h3>'
    + '<p>The types a PWA chooses from, in this order. A new type starts with no sleeves and is not offered to PWAs: '
    + 'build or share its sleeves under Models · Sleeves, then tick Offered. A removed type leaves the selector and the '
    + 'repository; its sleeves are kept and come back with it. A proposal already delivered keeps its type. '
    + 'A type is offered in every base currency until you untick some: PWAs then see it only in scenarios in the '
    + 'ones left ticked. '
    + 'Rename beside a type changes its name at once, everywhere it is stored; it is not part of Save types. '
    + 'PWAs see a change when they next open or reload a proposal.</p>'
    + '<p class="aco-who">' + who + (typ.flash ? ' <b>' + esc(typ.flash) + '</b>' : '') + '</p></div>'
    + '<div class="typ-wrap"><table class="typ-t"><thead>' + head + '</thead><tbody>' + body + '</tbody></table></div>'
    + '<div class="typ-add"><label for="typNew">New type</label><input id="typNew" type="text" autocomplete="off" maxlength="60" value="'
    + esc(typ.newName) + '" placeholder="Its name"><button type="button" class="btn" data-typadd>Add type</button></div>'
    + (problems.length ? '<ul class="typ-problems">' + problems.map(function (m) { return '<li>' + esc(m) + '</li>'; }).join('') + '</ul>' : '')
    + removed + '</div>';
}
/* a type's name, or the box that renames it (D287) */
function typNameHtml(t, isNew) {
  if (isNew) return '<b>' + esc(t.name) + '</b> <span class="aco-tag">new · not saved</span>';
  if (typ.renaming === t.name) {
    return '<div class="typ-ren"><input id="typRenameIn" type="text" autocomplete="off" maxlength="60" value="' + esc(typ.renameTo) + '"'
      + ' aria-label="New name for ' + esc(t.name) + '">'
      + '<button type="button" class="btn btn-primary sm" data-typrengo' + (typ.saving ? ' disabled' : '') + '>' + (typ.saving ? 'Renaming…' : 'Rename') + '</button>'
      + '<button type="button" class="btn sm" data-typrencancel>Cancel</button>'
      + '<small>Renames it everywhere at once: its sleeves, its overlay rules and funding split, the mandate code groups '
      + 'and the proposal register. Files and saved proposals that still say ' + esc(t.name) + ' are read as the new name.</small></div>';
  }
  var blocked = !!typ.draft || typ.renaming !== null;
  return '<b>' + esc(t.name) + '</b> <button type="button" class="typ-ren-b" data-typren="' + esc(t.name) + '"'
    + (blocked ? ' disabled title="Save or discard the changes to the types first"' : '')
    + ' aria-label="Rename ' + esc(t.name) + '">Rename</button>';
}
async function typRename() {
  var from = typ.renaming, to = typ.renameTo.trim().replace(/\s+/g, ' ');
  if (from === null) return;
  if (!to) { typ.error = 'Give ' + from + ' its new name.'; render(); return; }
  if (to === from) { typ.renaming = null; typ.renameTo = ''; typ.error = null; render(); return; }
  if (/\|/.test(to) || to.toLowerCase() === 'all') { typ.error = 'A type cannot be called ' + to + '.'; render(); return; }
  var other = typRows().filter(function (t) { return t.name !== from && t.name.toLowerCase() === to.toLowerCase(); })[0];
  if (other) { typ.error = 'There is a type called ' + other.name + ' already' + (other.removed ? ', removed' : '') + '.'; render(); return; }
  typ.saving = true; typ.error = null; render();
  try {
    var r = await api('POST', '/scenario/repository/implementation-types/rename',
                      { from: from, to: to, base: typ.data.revision, note: typ.note });
    if (!r) return;
    if (!r.ok) { typ.error = r.body.error || ('Could not rename (' + r.status + ')'); return; }
    typ.data = r.body.types; typ.renaming = null; typ.renameTo = ''; typ.note = '';
    typ.flash = from + ' is now ' + to + ' · version ' + typ.data.revision + '.';
    /* this page's own choices follow the type */
    if (App.renameType) App.renameType(from, to);
    if (repo.variant === from) repo.variant = to;
    loadRepository();           /* the types every other page lists */
  } catch (err) { typ.error = err.message; }
  finally { typ.saving = false; render(); }
}
function typesFooterHtml() {
  var ok = !!typ.draft && !typ.saving && !typProblems(typRows()).length;
  return '<div class="repo-f">'
    + '<label class="fund-note" for="typNote">Note</label>'
    + '<input id="typNote" class="fund-note-in" type="text" autocomplete="off" value="' + esc(typ.note) + '"'
    + ' placeholder="Why the types are changing (optional)">'
    + '<span class="spacer"></span>'
    + (typ.error && typ.data ? '<span class="md-err" role="alert">' + esc(typ.error) + '</span>' : '')
    + (typ.draft ? '<button type="button" class="btn" data-typdiscard>Discard</button>' : '')
    + '<button type="button" class="btn btn-primary" id="typSave" data-typsave' + (ok ? '' : ' disabled') + '>'
    + (typ.saving ? 'Saving…' : 'Save types') + '</button></div>';
}
async function typSave() {
  if (!typ.draft) return;
  typ.saving = true; typ.error = null; render();
  try {
    var r = await api('PUT', '/scenario/repository/implementation-types', {
      types: typ.draft.map(function (t) {
        /* every currency ticked is none named: the type is then offered in
           any the strategic universe adds later too (D259) */
        var ccys = typCcys(t), every = typ.data.currencies || [];
        return { name: t.name, allocations: t.allocations, excludesRealAssets: !!t.excludesRealAssets,
                 custodian: !!t.custodian, offered: !!t.offered, removed: !!t.removed,
                 currencies: ccys.length === every.length ? [] : every.filter(function (c) { return ccys.indexOf(c) !== -1; }) };
      }), base: typ.data.revision, note: typ.note });
    if (!r) return;
    if (!r.ok) { typ.error = r.body.error || ('Could not save (' + r.status + ')'); return; }
    typ.data = r.body.types; typ.draft = null; typ.note = '';
    typ.flash = 'Saved · version ' + typ.data.revision + '.';
    loadRepository();           /* the types every other page lists */
  } catch (err) { typ.error = err.message; }
  finally { typ.saving = false; render(); }
}
function typAdd() {
  var name = typ.newName.trim().replace(/\s+/g, ' ');
  if (!name) { typ.error = 'Give the new type a name.'; render(); return; }
  if (/\|/.test(name) || name.toLowerCase() === 'all') { typ.error = 'A type cannot be called ' + name + '.'; render(); return; }
  if (typRows().some(function (t) { return t.name.toLowerCase() === name.toLowerCase(); })) {
    typ.error = 'There is a type called ' + name + ' already' + (typRows().some(function (t) { return t.removed && t.name.toLowerCase() === name.toLowerCase(); }) ? ': put it back instead.' : '.');
    render(); return;
  }
  typStart();
  typ.draft.push({ name: name, allocations: typ.data.allocations.slice(), excludesRealAssets: false, custodian: false,
                   currencies: [], ccys: (typ.data.currencies || []).slice(), offered: false, removed: false, sleeves: 0 });
  typ.newName = ''; typ.error = null; render();
}
function typClick(ds) {
  if (ds.typmove !== undefined) {
    typStart();
    var m = ds.typmove.split('|'), at = parseInt(m[0], 10), by = parseInt(m[1], 10);
    var live = typ.draft.map(function (t, i) { return t.removed ? -1 : i; }).filter(function (i) { return i !== -1; });
    var k = live.indexOf(at), other = live[k + by];
    if (other === undefined) return true;
    var tmp = typ.draft[at]; typ.draft[at] = typ.draft[other]; typ.draft[other] = tmp;
    render();
    var btn = document.querySelector('[data-typmove="' + other + '|' + by + '"]:not([disabled])') || document.querySelector('[data-typmove="' + other + '|' + (-by) + '"]');
    if (btn) btn.focus();
    return true;
  }
  if (ds.typrm !== undefined) {
    typStart();
    var i = parseInt(ds.typrm, 10);
    if (!typSaved(typ.draft[i].name)) typ.draft.splice(i, 1);
    else { typ.draft[i].removed = true; typ.draft[i].offered = false; }
    render(); return true;
  }
  if (ds.typback !== undefined) { typStart(); typ.draft[parseInt(ds.typback, 10)].removed = false; render(); return true; }
  if (ds.typadd !== undefined) { typAdd(); return true; }
  if (ds.typren !== undefined) {
    if (typ.draft) return true;
    typ.renaming = ds.typren; typ.renameTo = ds.typren; typ.error = null; typ.flash = ''; render();
    var box = document.getElementById('typRenameIn'); if (box) { box.focus(); box.select(); }
    return true;
  }
  if (ds.typrengo !== undefined) { typRename(); return true; }
  if (ds.typrencancel !== undefined) { typ.renaming = null; typ.renameTo = ''; typ.error = null; render(); return true; }
  if (ds.typdiscard !== undefined) { typ.draft = null; typ.note = ''; typ.error = null; render(); return true; }
  if (ds.typsave !== undefined) { typSave(); return true; }
  return false;
}
document.addEventListener('change', function (e) {
  if (!repo.open || repo.view !== 'types') return;
  var d = e.target.dataset || {};
  var at = function (v) { return parseInt(String(v).split('|')[0], 10); };
  if (d.typoffer !== undefined) { typStart(); typ.draft[at(d.typoffer)].offered = e.target.checked; render(); return; }
  if (d.typra !== undefined) { typStart(); typ.draft[at(d.typra)].excludesRealAssets = e.target.checked; render(); return; }
  if (d.typcust !== undefined) { typStart(); typ.draft[at(d.typcust)].custodian = e.target.checked; render(); return; }
  if (d.typccy !== undefined) {
    typStart();
    var held = typ.draft[at(d.typccy)], code = d.typccy.split('|').slice(1).join('|');
    var ticked = held.ccys.filter(function (c) { return c !== code; });
    if (e.target.checked) ticked.push(code);
    held.ccys = (typ.data.currencies || []).filter(function (c) { return ticked.indexOf(c) !== -1; });
    render();
    var again = document.querySelector('[data-typccy="' + d.typccy.replace(/"/g, '\\"') + '"]'); if (again) again.focus();
    return;
  }
  if (d.typalloc !== undefined) {
    typStart();
    var t = typ.draft[at(d.typalloc)], a = d.typalloc.split('|').slice(1).join('|');
    var on = t.allocations.indexOf(a) !== -1;
    if (e.target.checked && !on) t.allocations = typ.data.allocations.filter(function (x) { return x === a || t.allocations.indexOf(x) !== -1; });
    if (!e.target.checked && on) t.allocations = t.allocations.filter(function (x) { return x !== a; });
    render();
  }
});
document.addEventListener('input', function (e) {
  if (!repo.open || repo.view !== 'types') return;
  if (e.target.id === 'typNote') typ.note = e.target.value;
  if (e.target.id === 'typNew') { typ.newName = e.target.value; typ.error = null; }
  if (e.target.id === 'typRenameIn') { typ.renameTo = e.target.value; typ.error = null; }
});
document.addEventListener('keydown', function (e) {
  if (repo.open && repo.view === 'types' && e.key === 'Enter' && e.target.id === 'typNew') { e.preventDefault(); typAdd(); }
  if (repo.open && repo.view === 'types' && e.target.id === 'typRenameIn') {
    if (e.key === 'Enter') { e.preventDefault(); typRename(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); typ.renaming = null; typ.renameTo = ''; typ.error = null; render(); }
  }
});

/* ---- FX Hedging (D244, D261) ---------------------------------------------
   What the deck's Defining the Mandate slide says is hedged of each asset
   group, a card for each hedging policy. The desk's figures: shown here,
   not edited. */
var fxh = { data: null, loaded: false, error: null };

async function loadFxHedging() {
  fxh.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/fx-hedging');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the FX hedging table (' + r.status + ')'));
    fxh.data = r.body; fxh.loaded = true;
  } catch (err) { fxh.error = err.message; }
  render();
}
/* a figure as the slide prints it: 100%, 50%, 12.5% */
function fxhPct(value) { return String(+(+value).toFixed(2)) + '%'; }
function fxHedgingViewHtml() {
  if (!fxh.data) {
    return '<div class="aco-b"><p class="repo-loading">' + (fxh.error ? esc(fxh.error) : 'Loading the FX hedging table…') + '</p></div>';
  }
  var d = fxh.data;
  /* a table saved while this page could edit it is still the one in force */
  var who = d.seeded ? 'The desk’s figures. They are shown here, not edited.'
    : 'As saved by ' + esc(d.updatedBy || '—') + ' on ' + esc(shortDate(d.updatedAt)) + '. They are shown here, not edited.';
  return '<div class="aco-b"><div class="aco-head"><h3>FX hedging</h3>'
    + '<p>What a proposal’s deck says is hedged of each asset group’s currency exposure, on its Defining the Mandate slide, '
    + 'by the proposal’s hedging policy. A group the proposal holds nothing of is left off its slide.</p>'
    + '<p class="aco-who">' + who + '</p></div>'
    + '<div class="fxh-cards">' + d.policies.map(function (p) {
        var row = d.ratios[p] || {};
        return '<section class="fxh-card" aria-label="' + esc(p + ', percent hedged') + '"><h4>' + esc(p) + '</h4><dl>'
          + d.groups.map(function (g) {
              return '<div><dt>' + esc(g.label) + '</dt><dd>' + fxhPct(row[g.key]) + '</dd></div>';
            }).join('') + '</dl>'
          + '<p class="fxh-slide">Slide: ' + d.groups.map(function (g) { return fxhPct(row[g.key]); }).join(' · ') + '</p></section>';
      }).join('') + '</div></div>';
}
function fxHedgingFooterHtml() {
  return '<div class="repo-f">'
    + (fxh.data ? '<span class="repo-src">' + fxh.data.policies.length + ' hedging policies</span>' : '')
    + '<span class="spacer"></span></div>';
}

function fundClick(ds) {
  if (ds.fundadd !== undefined) {
    fundStartDraft();
    var free = fundEligible().filter(function (x) {
      return x.eligible && !fund.draft.some(function (r) { return r.category === x.category; });
    })[0];
    if (free) fund.draft.push({ category: free.category, weight: '' });
    render(); return true;
  }
  if (ds.fundrm !== undefined) {
    fundStartDraft(); fund.draft.splice(parseInt(ds.fundrm, 10), 1); render(); return true;
  }
  if (ds.fundown !== undefined) { fundStartDraft(); render(); return true; }
  if (ds.funddiscard !== undefined) { fund.draft = null; fund.note = ''; fund.error = null; render(); return true; }
  if (ds.fundsave !== undefined) {
    fundPost('PUT', '/scenario/repository/funding', {
      scope: fund.scope, note: fund.note,
      destinations: fund.draft.map(function (r) { return { category: r.category, weightPct: fundUnits(r.weight) }; })
    });
    return true;
  }
  if (ds.funddrop !== undefined) {
    if (!fund.note.trim()) { fund.error = 'Write a note first: removing a type’s split is a change like any other.'; render(); return true; }
    fundPost('POST', '/scenario/repository/funding/remove', { scope: fund.scope, note: fund.note });
    return true;
  }
  if (ds.fundrestore !== undefined) {
    if (!fund.note.trim()) { fund.error = 'Write a note first: a restore is a new revision, and it says why.'; render(); return true; }
    fundPost('POST', '/scenario/repository/funding/revert', {
      scope: fund.scope, revision: parseInt(ds.fundrestore, 10), note: fund.note
    });
    return true;
  }
  return false;
}

document.addEventListener('change', function (e) {
  if (!repo.open || repo.view !== 'uncalled') return;
  var el = e.target;
  if (el.id === 'fundScope') {
    fund.scope = el.value; fund.draft = null; fund.note = ''; fund.error = null; fund.history = null;
    render(); loadFundingHistory(); return;
  }
  if (el.dataset && el.dataset.fundcat !== undefined) {
    fundStartDraft(); fund.draft[parseInt(el.dataset.fundcat, 10)].category = el.value; render();
  }
});

document.addEventListener('input', function (e) {
  if (!repo.open || repo.view !== 'uncalled') return;
  var el = e.target;
  if (el.id === 'fundNote') { fund.note = el.value; fund.error = null; fundUpdate(); return; }
  if (el.dataset && el.dataset.fundw !== undefined) {
    fundStartDraft(); fund.draft[parseInt(el.dataset.fundw, 10)].weight = el.value.trim(); fundUpdate();
  }
});

/* ---- the Overlay Funding view (D155) -------------------------------------
   The overlays - the tilt, the premium and any the desk adds - as an ORDERED
   list of rules, resolved top to bottom: each rule reads the allocation as
   the rules above it left it. A card per rule says where it sits, what it
   takes and where it goes; drag a card by its handle, or use its arrows, to
   change the order. Edit opens a drawer on the rule, modal to the keyboard.
   The panel on the right resolves the list, step by step, on a real
   portfolio of the type under the switches chosen there, with the same engine
   the Implementation screen uses (App.resolveOverlays, the mirror of
   rules.resolveOverlays). A rule some portfolio of the type holds the sources
   of but could not fund - under any setting of the proposal's switches - is
   drawn red, says which portfolio, and blocks Save; the server makes the same
   check and its word is final. Every change carries a note and adds a
   revision; a save names the list it was made against, and one made against
   a list someone has since changed is refused (409) and offers a reload. */
var OVL_PLACES = 4;
var OVL_COLOURS = ['#5E7690', '#B8962E', '#7A5C99', '#2E8C8C', '#9C6B4E', '#6B7F3A'];
var OVL_SWITCH_NAMES = { tacticalTilt: 'Tactical Tilts', volPremium: 'Strategic Volatility Premium' };
var OVL_TOGGLE_WORDS = { tacticalTilt: 'the proposal’s Tactical Tilts switch',
                         volPremium: 'the proposal’s Strategic Volatility Premium switch' };
/* a number as the desk types it: digits, one point, an optional % */
var OVL_NUMBER = /^\s*(\d+(\.\d*)?|\.\d+)\s*%?\s*$/;

var ovl = {
  loaded: false, busy: false, saving: false, error: null,
  stale: false,                /* the last save was refused as stale (409) */
  data: null,                  /* describe(): lists, categories, portfolios, samples */
  scope: '*',                  /* '*' for the default list, or a type */
  draft: null,                 /* [rule] while the desk is editing; sizes and weights as typed */
  base: null,                  /* { scope, revision } of the list the draft was made against */
  note: '',
  history: null,               /* { scope, entries } */
  historyBusy: false,
  edit: null,                  /* the index of the rule open in the drawer */
  editSnap: null,              /* the draft as it was when the drawer opened, for Cancel */
  editFresh: false,            /* the open rule was just added: Cancel removes it */
  drag: null,                  /* the index of the card being dragged */
  sample: null,                /* the keyStr of the portfolio the trace resolves */
  traceSel: null,              /* the switches the trace resolves under; null = every switch on */
  leaving: null,               /* { scope } | { close } while an unsaved draft blocks a move */
  undo: null,                  /* { rule, index } after a card is removed */
  flash: ''                    /* what the last successful write said */
};

async function loadOverlays() {
  ovl.busy = true; ovl.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/overlays');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the overlay rules (' + r.status + ')'));
    ovl.data = r.body; ovl.loaded = true;
    if (ovl.scope !== '*' && ovl.data.variants.indexOf(ovl.scope) === -1) ovl.scope = '*';
  } catch (err) { ovl.error = err.message; }
  ovl.busy = false;
  render();
  loadOverlayHistory();
}

async function loadOverlayHistory() {
  var scope = ovl.scope;
  ovl.historyBusy = true;
  try {
    var r = await api('GET', '/scenario/repository/overlays/history?scope=' + encodeURIComponent(scope));
    if (r && r.ok && scope === ovl.scope) ovl.history = { scope: scope, entries: r.body.history || [] };
  } catch (err) { /* the history is a side panel; the rules themselves still show */ }
  ovl.historyBusy = false;
  if (repo.open && repo.view === 'overlays') render();
}

/* ---- what is in force, and the draft ---- */
function ovlInForce() {
  var d = ovl.data; if (!d) return null;
  if (ovl.scope === '*') return { entry: d.house, inherited: false };
  var own = (d.overrides || {})[ovl.scope];
  return own ? { entry: own, inherited: false } : { entry: d.house, inherited: true };
}
function ovlClone(x) { return JSON.parse(JSON.stringify(x)); }
/* a rule as the draft holds it: the size and the weights as the text typed */
function ovlDraftRule(rule) {
  var r = ovlClone(rule);
  r.size = String(rule.size);
  r.sources = (rule.sources || []).map(function (s) { return { category: s.category, weightPct: String(s.weightPct) }; });
  r.currencies = (rule.currencies || []).slice();
  return r;
}
function ovlList() {
  if (ovl.draft) return ovl.draft;
  var now = ovlInForce();
  return now ? now.entry.rules.map(ovlDraftRule) : [];
}
function ovlStartDraft() {
  if (ovl.draft) return;
  var now = ovlInForce();
  ovl.draft = ovlList().map(ovlClone);
  ovl.base = now ? { scope: now.entry.scope, revision: now.entry.revision } : null;
  ovl.flash = '';
}
function ovlDropDraft() {
  ovl.draft = null; ovl.base = null; ovl.note = ''; ovl.error = null; ovl.stale = false;
  ovl.edit = null; ovl.editSnap = null; ovl.undo = null; ovl.leaving = null;
}
/* the text of a size or a weight as a number, or NaN unless it is a clean
   one - '1,5' and '5abc' are not numbers here */
function ovlNum(text) {
  if (typeof text === 'number') return isFinite(text) ? text : NaN;
  return OVL_NUMBER.test(String(text)) ? parseFloat(String(text).replace(/[%\s]/g, '')) : NaN;
}
/* the rules as the engine and the server read them: numbers, not text */
function ovlNumeric(rule) {
  var r = ovlClone(rule);
  r.size = ovlNum(rule.size);
  r.sources = (rule.sources || []).map(function (s) { return { category: s.category, weightPct: ovlNum(s.weightPct) }; });
  r.name = (rule.name || '').trim(); r.into = (rule.into || '').trim();
  r.row = (rule.row || '').trim() || r.into;
  /* a rule with no place of its own sits after its first source */
  r.place = rule.place || (r.sources[0] && r.sources[0].category) || 'end';
  return r;
}
function ovlPayload(list) { return list.map(ovlNumeric); }
function ovlDirty() {
  if (!ovl.draft) return false;
  var now = ovlInForce();
  if (!now || now.inherited) return true;           /* a type's own list is a change */
  return JSON.stringify(ovlPayload(ovl.draft)) !== JSON.stringify(ovlPayload(now.entry.rules.map(ovlDraftRule)));
}

/* ---- whom a list applies to, and the sample ---- */
function ovlVariants() {
  var d = ovl.data; if (!d) return [];
  if (ovl.scope !== '*') return [ovl.scope];
  var inheriting = d.variants.filter(function (v) { return !(d.overrides || {})[v]; });
  return inheriting.length ? inheriting : d.variants.slice();
}
/* the portfolios the types in scope offer, as the picker judges it */
function ovlPortfolios() {
  var d = ovl.data; if (!d) return [];
  var offered = {};
  ovlVariants().forEach(function (v) { (d.offered[v] || []).forEach(function (k) { offered[k] = 1; }); });
  return d.portfolios.filter(function (p) { return offered[p.keyStr]; });
}
function ovlSample() {
  var d = ovl.data; if (!d) return null;
  var scope = ovl.scope === '*' ? d.variants[0] : ovl.scope;
  var inScope = ovlPortfolios();
  var want = ovl.sample || d.samples[scope];
  return inScope.filter(function (p) { return p.keyStr === want; })[0]
    || inScope.filter(function (p) { return p.keyStr === d.samples[scope]; })[0] || inScope[0] || null;
}
function ovlCategoriesOf(portfolio) {
  var d = ovl.data;
  return d.tableCategories.filter(function (c) { return portfolio.weights[c] != null; }).map(function (c) {
    return { name: c, weightPct: portfolio.weights[c], assets: [] };
  });
}
/* every setting of the proposal's switches, as overlayRules._selections */
function ovlSelections() {
  var out = [{}];
  ((ovl.data && ovl.data.toggles) || []).forEach(function (t) {
    var next = [];
    out.forEach(function (s) {
      [true, false].forEach(function (on) { var c = ovlClone(s); c[t] = on; next.push(c); });
    });
    out = next;
  });
  return out;
}
function ovlTraceSel() {
  if (ovl.traceSel) return ovl.traceSel;
  var all = {}; ((ovl.data && ovl.data.toggles) || []).forEach(function (t) { all[t] = true; });
  return all;
}
function ovlResolve(list) {
  var sample = ovlSample();
  return sample ? App.resolveOverlays(ovlCategoriesOf(sample), ovlPayload(list), ovlTraceSel(), sample.currency) : null;
}

/* ---- the checks the server makes, in its words ---- */
function ovlNth(n) {
  var v = n % 100, suffix = (v >= 10 && v <= 20) ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' })[n % 10] || 'th';
  return n + suffix;
}
function ovlNumberProblem(text, what) {
  var v = ovlNum(text);
  if (String(text).trim() === '') return 'Give ' + what + '.';
  if (isNaN(v)) return what.charAt(0).toUpperCase() + what.slice(1) + ' must be a number, such as 7.5 - not “' + String(text).trim() + '”.';
  return null;
}
function ovlRuleProblems(list) {
  var d = ovl.data, strategic = d ? d.categories : [], groups = d ? d.groups : [];
  var taken = {};
  strategic.concat(groups).forEach(function (c) { taken[c.toLowerCase()] = 1; });
  var names = {}, intos = {}, toggles = {}, above = [];
  return list.map(function (rule, i) {
    var out = [], name = (rule.name || '').trim(), into = (rule.into || '').trim();
    if (!name) out.push('Give the rule a name.');
    else if (names[name.toLowerCase()]) out.push('Two rules are called ' + name + '.');
    names[name.toLowerCase()] = 1;
    if (!into) out.push('Name the category it goes into.');
    else if (taken[into.toLowerCase()]) out.push('It cannot go into ' + into + ', a strategic category: an overlay goes into a category of its own.');
    else if (into.toLowerCase() === 'end') out.push('It cannot go into a category called “end”.');
    else if (intos[into.toLowerCase()] != null) out.push('Rule ' + (intos[into.toLowerCase()] + 1) + ' already goes into ' + into + '.');
    if (into) intos[into.toLowerCase()] = i;
    var scale = Math.pow(10, OVL_PLACES);
    var bad = ovlNumberProblem(rule.size, 'the size');
    var size = ovlNum(rule.size);
    if (bad) out.push(bad);
    else if (!(size > 0)) out.push('The size must be above zero.');
    else if (size > 100) out.push('The size is over 100%.');
    else if (Math.abs(size * scale - Math.round(size * scale)) > 1e-6) out.push('The size has more than ' + OVL_PLACES + ' decimal places.');
    var sources = rule.sources || [], seen = {}, units = 0, broken = false;
    if (!sources.length) out.push('Name at least one category it is funded from.');
    if (sources.length > ((d && d.maxSources) || 4)) out.push('At most ' + ((d && d.maxSources) || 4) + ' sources.');
    sources.forEach(function (s) {
      if (seen[s.category]) out.push(s.category + ' is named twice.');
      seen[s.category] = 1;
      var wrong = ovlNumberProblem(s.weightPct, 'the weight on ' + s.category);
      var w = ovlNum(s.weightPct);
      if (wrong) { out.push(wrong); broken = true; return; }
      if (!(w > 0)) { out.push('Give ' + s.category + ' a weight above zero.'); broken = true; return; }
      if (w > 100) out.push('The weight on ' + s.category + ' is over 100%.');
      if (Math.abs(w * scale - Math.round(w * scale)) > 1e-6) out.push('The weight on ' + s.category + ' has more than ' + OVL_PLACES + ' decimal places.');
      units += Math.round(w * scale);
    });
    if (sources.length && !broken && units !== 100 * scale) {
      out.push('The weights add up to ' + (units / scale).toFixed(OVL_PLACES) + '%; they must add up to exactly 100%.');
    }
    var place = rule.place || (sources[0] && sources[0].category) || 'end';
    if (place !== 'end' && strategic.indexOf(place) < 0 && above.indexOf(place) < 0) {
      out.push('It sits after ' + place + ', which is not above it: a rule sits at the end, after a strategic category, or after the category of a rule above it.');
    }
    if (rule.toggle) {
      if (toggles[rule.toggle]) out.push('Two rules answer to the same switch on the proposal.');
      toggles[rule.toggle] = 1;
    }
    if (into) above.push(into);
    return out;
  });
}
/* per rule, the worst portfolio in scope that holds its sources but could
   not fund it at its step under some setting of the switches - what the
   server refuses (overlayRules.shortfalls) */
function ovlShortfalls(list) {
  var worst = list.map(function () { return null; });
  var numeric = ovlPayload(list);
  if (numeric.some(function (r) { return !(r.size > 0) || !r.sources.length || r.sources.some(function (s) { return !(s.weightPct > 0); }); })) return worst;
  var tol = (ovl.data && ovl.data.tolerance) || 1e-9, selections = ovlSelections();
  ovlPortfolios().forEach(function (p) {
    var strategic = ovlCategoriesOf(p);
    selections.forEach(function (sel) {
      var result = strategic;
      numeric.forEach(function (rule, i) {
        if (rule.toggle && !sel[rule.toggle]) return;
        if (rule.currencies && rule.currencies.length && rule.currencies.indexOf(p.currency) < 0) return;
        App.overlayShortfall(rule, result, strategic).forEach(function (s) {
          if (!worst[i] || s.after < worst[i].after - tol) {
            worst[i] = { portfolio: p.label, keyStr: p.keyStr, category: s.category, after: s.after, selection: ovlClone(sel) };
          }
        });
        result = App.resolveOverlays(result, [rule], sel, p.currency).categories;
      });
    });
  });
  return worst;
}
function ovlSwitchWords(sel, list) {
  var used = list.filter(function (r) { return r.toggle; }).map(function (r) { return r.toggle; });
  var parts = ((ovl.data && ovl.data.toggles) || []).filter(function (t) { return used.indexOf(t) >= 0; })
    .map(function (t) { return OVL_SWITCH_NAMES[t] + ' ' + (sel[t] ? 'on' : 'off'); });
  return parts.length ? 'with ' + parts.join(' and ') : '';
}
/* is *after* the list in force with only the order changed? */
function ovlOrderOnly(before, after) {
  if (!before || before.length !== after.length) return false;
  var old = {};
  before.forEach(function (r) { old[r.id] = JSON.stringify(ovlNumeric(r)); });
  var same = after.every(function (r) { return r.id && old[r.id] === JSON.stringify(ovlNumeric(r)); });
  return same && before.map(function (r) { return r.id; }).join() !== after.map(function (r) { return r.id; }).join();
}
function ovlChecks(list) {
  var per = ovlRuleProblems(list), worst = ovlShortfalls(list), now = ovlInForce();
  var inForce = now ? now.entry.rules : null;
  worst.forEach(function (w, i) {
    if (!w) return;
    var rule = list[i], lead = '';
    if (ovlOrderOnly(inForce, list)) {
      var was = inForce.map(function (r) { return r.id; }).indexOf(rule.id);
      var below = inForce.slice(was + 1).map(function (r) { return r.id; });
      var moved = list.slice(0, i).filter(function (r) { return below.indexOf(r.id) >= 0; });
      if (moved.length) {
        lead = 'Moving ' + moved.map(function (r) { return r.name; }).join(' and ') + ' above ' + rule.name
          + ' leaves ' + rule.name + ' unable to fund itself: ';
      }
    }
    var when = ovlSwitchWords(w.selection, list);
    per[i].push(lead + (lead ? 'it' : 'It') + ' would take ' + w.category + ' to ' + w.after.toFixed(2) + '% in ' + w.portfolio
      + (when ? ' ' + when : '') + '. Every portfolio it applies to that holds '
      + rule.sources.map(function (s) { return s.category; }).join(' and ') + ' must be able to fund it.');
  });
  return { per: per, bad: per.some(function (p) { return p.length; }), worst: worst };
}
/* the types in scope with no sleeve in a rule's category: the rule is not
   applied under them (D191) - saved, with a warning */
function ovlUnsleeved(rule) {
  var d = ovl.data, into = (rule.into || '').trim();
  if (!d || !into) return [];
  return ovlVariants().filter(function (v) { return (d.sleeved[v] || []).indexOf(into) < 0; });
}
function ovlWarnings(list) {
  var out = [];
  list.forEach(function (rule) {
    var missing = ovlUnsleeved(rule);
    if (missing.length) {
      out.push('No sleeve in ' + rule.into.trim() + ' for ' + missing.join(', ') + ': '
        + (rule.name || 'this rule') + ' is not applied there until one is created in the Sleeves view.');
    }
  });
  return out;
}
/* what changed from the list in force, as the history will say it */
function ovlFieldChanges(was, now) {
  var a = ovlNumeric(was), b = ovlNumeric(now), out = [];
  var srcText = function (r) { return r.sources.map(function (s) { return s.category + ' ' + App.overlayPct(s.weightPct) + '%'; }).join(' and '); };
  if (a.name !== b.name) out.push('renamed from ' + a.name);
  if (a.into !== b.into) out.push('goes into ' + b.into + ' (was ' + a.into + ')');
  if (a.row !== b.row) out.push('row ' + b.row + ' (was ' + a.row + ')');
  if (a.place !== b.place) out.push('sits after ' + b.place + ' (was ' + a.place + ')');
  if (a.size !== b.size) out.push('size ' + App.overlayPct(a.size) + '% → ' + App.overlayPct(b.size) + '%');
  if (a.basis !== b.basis) out.push('of ' + (b.basis === 'portfolio' ? 'the portfolio' : 'its sources') + ' (was of ' + (a.basis === 'portfolio' ? 'the portfolio' : 'its sources') + ')');
  if (srcText(a) !== srcText(b)) out.push('funded from ' + srcText(b) + ' (was ' + srcText(a) + ')');
  if ((a.currencies || []).join() !== (b.currencies || []).join()) out.push('held in ' + ((b.currencies || []).join(' · ') || 'any currency'));
  return out;
}
function ovlChange(before, after) {
  var old = {}, now = {}, parts = [];
  before.forEach(function (r) { old[r.id] = r; });
  after.forEach(function (r) { if (r.id) now[r.id] = r; });
  after.forEach(function (r, i) { if (!r.id || !old[r.id]) parts.push('Added ' + (r.name || 'a rule') + ' (' + ovlNth(i + 1) + ')'); });
  before.forEach(function (r) { if (!now[r.id]) parts.push('Removed ' + r.name); });
  after.forEach(function (r) {
    if (r.id && old[r.id] && JSON.stringify(ovlNumeric(r)) !== JSON.stringify(ovlNumeric(old[r.id]))) {
      parts.push(r.name + ': ' + (ovlFieldChanges(old[r.id], r).join(', ') || 'changed'));
    }
  });
  var common = after.filter(function (r) { return r.id && old[r.id]; }).map(function (r) { return r.id; });
  var previously = before.filter(function (r) { return now[r.id]; }).map(function (r) { return r.id; });
  for (var i = 0; i < common.length; i++) {
    if (common[i] !== previously[i]) { parts.push('Order changed: ' + now[common[i]].name + ' moved above ' + now[previously[i]].name); break; }
  }
  return parts.join('; ');
}

/* ---- drawing ---- */
function ovlColour(into, i) {
  return App.categoryColour(into) || OVL_COLOURS[i % OVL_COLOURS.length];
}
function ovlCatSw(name) {
  var c = App.categoryColour(name);
  return '<i class="ovl-sw" style="background:' + (c || '#9AA7B5') + '"></i>';
}
function ovlPc(v) { return (isFinite(v) ? v : 0).toFixed(2) + '%'; }
function ovlWords(rule) {
  var n = ovlNumeric(rule);
  if (!(n.size > 0) || !n.sources.length || n.sources.some(function (s) { return !(s.weightPct > 0); })) return 'Not yet complete';
  return App.overlayWords(n);
}
function ovlScopeHtml(now) {
  var d = ovl.data;
  var scopes = '<option value="*"' + (ovl.scope === '*' ? ' selected' : '') + '>Default list · every implementation type</option>'
    + d.variants.map(function (v) {
        var own = (d.overrides || {})[v];
        return '<option value="' + esc(v) + '"' + (ovl.scope === v ? ' selected' : '') + '>'
          + esc(v) + (own ? ' · its own list' : ' · uses the default list') + '</option>';
      }).join('');
  var said = ovl.scope === '*'
    ? 'Applies to every implementation type that has no list of its own.'
    : now.inherited && !ovl.draft ? esc(ovl.scope) + ' has no list of its own: it uses the default list.'
    : now.inherited ? 'Saving gives ' + esc(ovl.scope) + ' a list of its own.'
    : 'Applies to ' + esc(ovl.scope) + ' only. Remove it to put the type back on the default list.';
  return '<div class="ucap-scope"><label for="ovlScope">Rules for</label><select id="ovlScope">' + scopes + '</select>'
    + '<span class="ucap-said">' + said + '</span></div>';
}
function ovlLeavingHtml() {
  if (!ovl.leaving) return '';
  var to = ovl.leaving.close ? 'close the repository' : 'switch to ' + (ovl.leaving.scope === '*' ? 'the default list' : ovl.leaving.scope);
  return '<div class="repo-notice ovl-leaving" role="alertdialog" aria-live="assertive" aria-label="Unsaved changes">'
    + '<span>You have unsaved changes to the ' + (ovl.scope === '*' ? 'default list' : esc(ovl.scope) + ' list') + '.</span>'
    + '<button type="button" class="btn" data-ovl="leavekeep">Keep editing</button>'
    + '<button type="button" class="btn btn-danger" data-ovl="leavego">Discard them and ' + esc(to) + '</button></div>';
}
function ovlCardsHtml(list, chk, res, readOnly) {
  var sample = ovlSample();
  var h = '<ol class="ovl-list" id="ovlList" aria-label="Overlay rules, resolved top to bottom">';
  list.forEach(function (rule, i) {
    var step = res ? res.steps[i] : null, problems = chk.per[i];
    var tags = (rule.toggle ? '<span class="ovl-tag">Switch on the proposal</span>' : '<span class="ovl-tag always">Every portfolio</span>')
      + (rule.currencies && rule.currencies.length ? '<span class="ovl-tag">' + esc(rule.currencies.join(' · ')) + ' only</span>' : '')
      + (ovlUnsleeved(rule).length ? '<span class="ovl-tag" title="No sleeve in ' + esc(rule.into.trim()) + ' under these types, so the rule is not applied there">Not under '
          + esc(ovlUnsleeved(rule).join(' · ')) + '</span>' : '');
    var effect;
    if (problems.length) {
      effect = '<em>' + esc(problems[0]) + (problems.length > 1 ? ' (+' + (problems.length - 1) + ' more)' : '') + '</em>'
        + (chk.worst[i] ? ' <button type="button" class="cat-link ovl-show" data-ovl="showcase" data-i="' + i + '">Show it on ' + esc(chk.worst[i].portfolio) + '</button>' : '');
    } else if (!step || !sample) {
      effect = '';
    } else if (step.status === 'applied') {
      effect = 'On ' + esc(sample.label) + ': <b>' + ovlPc(step.amount) + '</b>'
        + (i ? ', from what the rules above left' : ', from the strategic allocation');
    } else if (step.status === 'off') {
      effect = 'Switched off in the panel on the right: not applied to ' + esc(sample.label);
    } else if (step.status === 'currency') {
      effect = 'Not held in ' + esc(sample.currency) + ', so not applied to ' + esc(sample.label);
    } else {
      effect = esc(sample.label) + ' does not hold ' + esc(rule.sources.map(function (s) { return s.category; }).join(' and ')) + ' at this step: not applied';
    }
    var label = esc(rule.name || 'rule ' + (i + 1));
    h += '<li class="ovl-card' + (problems.length ? ' bad' : '') + '" data-ovlcard="' + i + '"'
      + (readOnly ? '' : ' draggable="true"') + ' style="--cc:' + ovlColour(rule.into, i) + '">'
      + (readOnly ? '' : '<span class="ovl-grip" aria-hidden="true" title="Drag to change the order">⠿</span>')
      + '<span class="ovl-ord">' + ovlNth(i + 1) + '</span>'
      + '<div class="ovl-cb"><b>' + esc(rule.name || '(unnamed rule)') + ' <span class="ovl-into">→ ' + esc(rule.into || '?') + '</span></b>'
      + '<span class="ovl-w">' + esc(ovlWords(rule)) + '</span>'
      + '<span class="ovl-tags">' + tags + '</span>'
      + '<span class="ovl-fx">' + effect + '</span></div>'
      + (readOnly ? '' : '<span class="ovl-mv"><button type="button" class="ovl-mb" data-ovl="up" data-i="' + i + '"' + (i ? '' : ' disabled') + ' aria-label="Move ' + label + ' up, to ' + ovlNth(i) + '">↑</button>'
        + '<button type="button" class="ovl-mb" data-ovl="down" data-i="' + i + '"' + (i < list.length - 1 ? '' : ' disabled') + ' aria-label="Move ' + label + ' down, to ' + ovlNth(i + 2) + '">↓</button></span>'
        + '<button type="button" class="btn ovl-edit" data-ovl="edit" data-i="' + i + '" aria-label="Edit ' + label + '">Edit</button>'
        + '<button type="button" class="ovl-x" data-ovl="remove" data-i="' + i + '" aria-label="Remove ' + label + '">×</button>')
      + '</li>';
  });
  if (!list.length) h += '<li class="ovl-empty">No overlay rules: every portfolio of ' + (ovl.scope === '*' ? 'these types' : esc(ovl.scope)) + ' is implemented as its strategic allocation stands.</li>';
  return h + '</ol>';
}
function ovlTraceHtml(list, chk, res) {
  var sample = ovlSample(); if (!sample) return '';
  var inScope = ovlPortfolios(), sel = ovlTraceSel(), numeric = ovlPayload(list);
  var start = ovlCategoriesOf(sample);
  var used = list.filter(function (r) { return r.toggle; }).map(function (r) { return r.toggle; });
  var h = '<div class="ovl-sample"><label for="ovlSample">Resolved on</label><select id="ovlSample">'
    + inScope.map(function (p) {
        return '<option value="' + esc(p.keyStr) + '"' + (p.keyStr === sample.keyStr ? ' selected' : '') + '>' + esc(p.label) + '</option>';
      }).join('') + '</select></div>'
    + '<div class="ovl-switches" role="group" aria-label="The proposal’s switches">'
    + ((ovl.data && ovl.data.toggles) || []).filter(function (t) { return used.indexOf(t) >= 0; }).map(function (t) {
        return '<label><input type="checkbox" data-ovltrace="' + t + '"' + (sel[t] ? ' checked' : '') + '> ' + esc(OVL_SWITCH_NAMES[t]) + '</label>';
      }).join('')
    + '<span class="ovl-note">' + esc(sample.currency) + ' base currency</span></div>'
    + '<ol class="ovl-trace" id="ovlTrace"><li class="t0"><b>Start</b> · the strategic allocation: '
    + start.map(function (c) { return esc(c.name) + ' ' + ovlPc(c.weightPct); }).join(' · ') + '</li>';
  res.steps.forEach(function (step, i) {
    var rule = list[i], bad = chk.per[i].length;
    h += '<li class="' + (bad ? 'tbad' : '') + (step.status !== 'applied' ? ' tskip' : '') + '" style="--cc:' + ovlColour(rule.into, i) + '"><b>' + ovlNth(i + 1) + ' · ' + esc(rule.name || '(unnamed rule)') + '</b> <span class="tw">' + esc(ovlWords(rule)) + '</span>';
    if (step.status !== 'applied') {
      var note = step.status === 'off' ? 'Switched off.' : step.status === 'currency' ? 'Not held in ' + esc(sample.currency) + '.' : '';
      var shortfall = [];
      if (step.status === 'unfundable') {
        var at = App.resolveOverlays(start, numeric.slice(0, i), sel, sample.currency).categories;
        shortfall = App.overlayShortfall(numeric[i], at, start);
        var byName = {}; at.forEach(function (c) { byName[c.name] = c.weightPct; });
        note = shortfall.length ? 'Cannot be funded here: it would leave'
          : 'Not applied: this portfolio holds none of ' + esc(rule.sources.map(function (s) { return s.category; }).join(' and ')) + ' at this step.';
        if (shortfall.length) {
          h += '<div class="tf neg">' + note + '</div><table class="ovl-tt"><tbody>' + shortfall.map(function (s) {
            return '<tr class="neg"><td>' + ovlCatSw(s.category) + esc(s.category) + '</td><td>' + ovlPc(byName[s.category] || 0) + '</td><td>→</td><td>' + ovlPc(s.after) + '</td><td></td></tr>';
          }).join('') + '</tbody></table></li>';
          return;
        }
      }
      h += '<div class="tf">' + note + '</div></li>';
      return;
    }
    h += '<table class="ovl-tt"><tbody>';
    step.takes.forEach(function (t) {
      h += '<tr><td>' + ovlCatSw(t.category) + esc(t.category) + '</td><td>' + ovlPc(t.before) + '</td><td>→</td><td>' + ovlPc(t.after) + '</td><td class="d">−' + t.take.toFixed(2) + '</td></tr>';
    });
    h += '<tr class="ovr"><td><i class="ovl-sw" style="background:' + ovlColour(rule.into, i) + '"></i>' + esc(rule.into) + '</td><td></td><td></td><td>' + ovlPc(step.amount) + '</td><td class="d">+' + step.amount.toFixed(2) + '</td></tr>';
    h += '</tbody></table></li>';
  });
  h += '</ol>';
  var total = 0;
  h += '<table class="ovl-fin"><caption>Implemented allocation</caption><thead><tr><th scope="col">Category</th><th scope="col">Strategic</th><th scope="col">Implemented</th></tr></thead><tbody>';
  res.categories.forEach(function (c) {
    var index = list.map(function (r) { return (r.into || '').trim(); }).indexOf(c.name);
    var strategicW = sample.weights[c.name];
    total += c.weightPct;
    h += '<tr class="' + (index >= 0 ? 'ov' : '') + (Math.abs((strategicW || 0) - c.weightPct) > 1e-9 ? ' moved' : '') + '"><td>'
      + (index >= 0 ? '<i class="ovl-sw" style="background:' + ovlColour(c.name, index) + '"></i><span class="ovl-ord sm">' + ovlNth(index + 1) + '</span>' : ovlCatSw(c.name))
      + esc(c.name) + '</td><td>' + (strategicW != null ? ovlPc(strategicW) : '–') + '</td><td>' + ovlPc(c.weightPct) + '</td></tr>';
  });
  h += '</tbody><tfoot><tr><td>Total</td><td>100.00%</td><td>' + ovlPc(total) + '</td></tr></tfoot></table>';
  return h;
}
function ovlHistoryHtml(now) {
  var hist = ovl.history && ovl.history.scope === ovl.scope ? ovl.history.entries : null;
  if (hist == null) return '<p class="repo-loading">' + (ovl.historyBusy ? 'Loading…' : '') + '</p>';
  if (!hist.length) return '<p class="fund-none">No revisions yet: ' + esc(ovl.scope) + ' has always used the default list.</p>';
  return '<ol class="fund-hist">' + hist.map(function (h, i) {
    var restorable = i > 0 && h.rules;
    return '<li><div class="fund-hist-h"><b>r' + h.revision + '</b> <span class="act">' + esc(h.action) + '</span>'
      + (i === 0 && !now.inherited ? ' <span class="now">in force</span>' : '')
      + (restorable ? '<button type="button" class="cat-link" data-ovl="restore" data-rev="' + h.revision + '"'
          + (ovl.saving || ovl.draft ? ' disabled' : '') + ' aria-label="Restore revision ' + h.revision + '">Restore r' + h.revision + '</button>' : '')
      + '</div><div class="fund-hist-w">' + esc(h.change || '') + '</div>'
      + (h.rules ? '<div class="ovl-hist-o">' + h.rules.map(function (r, j) { return esc(ovlNth(j + 1) + ' ' + r.name); }).join(' · ') + '</div>' : '')
      + (h.note ? '<div class="fund-hist-n">' + esc(h.note) + '</div>' : '')
      + '<div class="fund-hist-by">' + esc(h.actor || '') + ' · ' + esc(shortDateTime(h.at)) + '</div></li>';
  }).join('') + '</ol>';
}
function ovlDrawerHtml(list, chk) {
  var i = ovl.edit, rule = list[i]; if (!rule) return '';
  var d = ovl.data;
  /* only what is above it: a rule placed after a rule below it would land
     at the end of the table */
  var above = list.slice(0, i).map(function (r) { return (r.into || '').trim(); }).filter(Boolean);
  var place = rule.place || (rule.sources[0] && rule.sources[0].category) || 'end';
  var placeOptions = [['end', 'At the end of the table']].concat(d.categories.map(function (c) { return [c, 'After ' + c]; }))
    .concat(above.map(function (c) { return [c, 'After ' + c + ' (a rule above)']; }));
  if (!placeOptions.some(function (o) { return o[0] === place; })) placeOptions.push([place, 'After ' + place + ' (not above this rule)']);
  var sizeBad = !!ovlNumberProblem(rule.size, 'the size');
  var h = '<div class="ovl-scrim" data-ovl="cancel"></div>'
    + '<aside class="ovl-drawer" id="ovlDrawer" role="dialog" aria-modal="true" aria-labelledby="ovlDrawerTitle">'
    + '<h4 id="ovlDrawerTitle">' + esc(rule.name || 'New rule') + '</h4>'
    + '<p class="ovl-lede">Resolves <b>' + ovlNth(i + 1) + '</b> · ' + (i ? 'reads the allocation as ' + list.slice(0, i).map(function (x) { return esc(x.name); }).join(', then ') + ' left it' : 'reads the strategic allocation as it stands') + '.</p>'
    + '<div class="ovl-row"><label for="ovlName">Name</label><input id="ovlName" type="text" autocomplete="off" maxlength="' + d.nameMax + '" data-ovlf="name" value="' + esc(rule.name) + '"></div>'
    + '<div class="ovl-row"><label for="ovlInto">Goes into</label><input id="ovlInto" type="text" autocomplete="off" maxlength="' + d.nameMax + '" data-ovlf="into" value="' + esc(rule.into) + '" placeholder="A category of its own"></div>'
    + '<div class="ovl-row"><label for="ovlRowName">Row</label><input id="ovlRowName" type="text" autocomplete="off" maxlength="' + d.nameMax + '" data-ovlf="row" value="' + esc(rule.row || '') + '" placeholder="' + esc(rule.into || 'The asset-class row') + '"></div>'
    + '<div class="ovl-row"><label for="ovlPlace">Sits</label><select id="ovlPlace" data-ovlf="place">'
    + placeOptions.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (o[0] === place ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('') + '</select></div>'
    + '<div class="ovl-row"><label for="ovlSize">Size</label><span class="fund-w"><input id="ovlSize" inputmode="decimal" autocomplete="off" data-ovlf="size" value="' + esc(rule.size) + '"'
    + (sizeBad ? ' aria-invalid="true"' : '') + '><span>%</span></span>'
    + '<select id="ovlBasis" data-ovlf="basis" aria-label="Of what">'
    + '<option value="portfolio"' + (rule.basis === 'portfolio' ? ' selected' : '') + '>of the portfolio, split by weight</option>'
    + '<option value="sources"' + (rule.basis === 'sources' ? ' selected' : '') + '>of each source as it stands</option></select></div>'
    + '<table class="fund-ed ovl-src"><colgroup><col><col class="w"><col class="x"></colgroup>'
    + '<thead><tr><th scope="col">Funded from</th><th scope="col" class="num">Weight</th><th><span class="sr-only">Remove</span></th></tr></thead><tbody>';
  rule.sources.forEach(function (s, j) {
    var wBad = !!ovlNumberProblem(s.weightPct, 'the weight');
    h += '<tr><td><select id="ovlSrc' + j + '" data-ovlf="src" data-j="' + j + '" aria-label="Source ' + (j + 1) + '">'
      + d.categories.map(function (c) { return '<option value="' + esc(c) + '"' + (c === s.category ? ' selected' : '') + '>' + esc(c) + '</option>'; }).join('')
      + '</select></td><td class="num"><span class="fund-w"><input id="ovlW' + j + '" inputmode="decimal" autocomplete="off" data-ovlf="w" data-j="' + j + '" value="' + esc(s.weightPct) + '"'
      + (wBad ? ' aria-invalid="true"' : '') + ' aria-label="Weight on ' + esc(s.category) + ', percent"><span>%</span></span></td>'
      + '<td>' + (rule.sources.length > 1 ? '<button type="button" class="ovl-x" data-ovl="rmsrc" data-j="' + j + '" aria-label="Remove ' + esc(s.category) + '">×</button>' : '') + '</td></tr>';
  });
  h += '</tbody><tfoot><tr><th scope="row">Total</th><td class="num" id="ovlSum">' + ovlSumText(rule) + '</td><td></td></tr></tfoot></table>'
    + (rule.sources.length < d.maxSources ? '<button type="button" class="btn ovl-addsrc" data-ovl="addsrc">+ Add a source</button>' : '')
    + '<fieldset class="ovl-ccy"><legend>Held in</legend>'
    + d.currencies.map(function (c) {
        return '<label><input type="checkbox" data-ovlf="ccy" value="' + esc(c) + '"' + (rule.currencies.indexOf(c) >= 0 ? ' checked' : '') + '> ' + esc(c) + '</label>';
      }).join('') + '<span class="ovl-hint" id="ovlCcyHint">' + (rule.currencies.length ? '' : 'None ticked: any base currency.') + '</span></fieldset>'
    + '<p class="ovl-hint">' + (rule.toggle ? 'Applies when ' + OVL_TOGGLE_WORDS[rule.toggle] + ' is on.' : 'Applies to every portfolio of the type that can fund it.') + '</p>'
    + '<div id="ovlDrawerCheck" aria-live="polite">' + ovlDrawerCheckHtml(list, chk) + '</div>'
    + '<div class="ovl-dfoot"><button type="button" class="btn btn-primary" data-ovl="done">Done</button>'
    + '<button type="button" class="btn" data-ovl="cancel">Cancel</button>'
    + '<span class="ovl-hint">Done keeps the change in the list; Save records it.</span></div></aside>';
  return h;
}
function ovlSumText(rule) {
  var scale = Math.pow(10, OVL_PLACES), units = 0;
  rule.sources.forEach(function (s) { var w = ovlNum(s.weightPct); if (w > 0) units += Math.round(w * scale); });
  return (units / scale).toFixed(OVL_PLACES) + '%';
}
function ovlDrawerCheckHtml(list, chk) {
  var i = ovl.edit; if (list[i] == null) return '';
  return chk.per[i].length
    ? '<ul class="fund-msgs">' + chk.per[i].map(function (m) { return '<li>' + esc(m) + '</li>'; }).join('') + '</ul>'
    : '<p class="ovl-ok">Every portfolio it applies to can fund it at this step, whatever the switches.</p>';
}
function ovlActionsHtml(list, readOnly, now) {
  var editing = !!ovl.draft, max = ovl.data.maxRules;
  return '<div class="fund-acts" id="ovlActs">'
    + (readOnly ? '' : list.length < max ? '<button type="button" class="btn" id="ovlAdd" data-ovl="add">+ Add rule</button>'
        : '<button type="button" class="btn" disabled>' + max + ' rules at most</button>')
    + (ovl.scope !== '*' && now.inherited && !editing ? '<button type="button" class="btn" data-ovl="own">Give ' + esc(ovl.scope) + ' its own list</button>' : '')
    + (ovl.scope !== '*' && !now.inherited && !editing ? '<button type="button" class="btn btn-danger" data-ovl="drop">Put ' + esc(ovl.scope) + ' back on the default list</button>' : '')
    + (ovl.undo ? '<span class="ovl-undo" role="status">Removed ' + esc(ovl.undo.rule.name || 'a rule') + ' <button type="button" class="cat-link" id="ovlUndo" data-ovl="undo">Undo</button></span>' : '')
    + '</div>';
}

function overlaysViewHtml() {
  if (!ovl.data) {
    return '<div class="ucap-b"><p class="repo-loading">' + (ovl.error ? esc(ovl.error) : 'Loading the overlay rules…') + '</p></div>';
  }
  var now = ovlInForce(), list = ovlList(), editing = !!ovl.draft;
  var readOnly = now.inherited && !editing;
  var chk = ovlChecks(list), res = ovlResolve(list), warn = ovlWarnings(list);
  var modal = ovl.edit != null ? ' inert' : '';
  return ovlLeavingHtml() + '<div class="ucap-b ovl-b">'
    + '<section class="ucap-main" aria-labelledby="ovlTitle"' + modal + '>'
    + '<h3 id="ovlTitle">Overlay funding</h3>'
    + '<p class="ucap-lede">Overlays move weight out of strategic categories into a category of their own as a portfolio is implemented. '
    + 'The rules resolve <b>top to bottom</b>: each reads the allocation as the rules above it left it, so the order matters. '
    + 'Drag a card by its handle, or use its arrows, to change the order. The Implementation screen, the workbook and the deck all follow these rules; '
    + 'a change applies to scenarios in progress at once, and the register records which rules each delivered proposal was built with.</p>'
    + ovlScopeHtml(now)
    + ovlCardsHtml(list, chk, res, readOnly)
    + ovlActionsHtml(list, readOnly, now)
    + '<ul class="ovl-warn" id="ovlWarn">' + warn.map(function (m) { return '<li>' + esc(m) + '</li>'; }).join('') + '</ul>'
    + '</section>'
    + '<aside class="ucap-side ovl-side" aria-label="The rules resolved, and their history"' + modal + '>'
    + '<h4>Resolved, step by step</h4><div id="ovlTraceBox">' + (res ? ovlTraceHtml(list, chk, res) : '') + '</div>'
    + '<h4 class="ovl-hh">History · ' + (ovl.scope === '*' ? 'default list' : esc(ovl.scope)) + '</h4>' + ovlHistoryHtml(now)
    + '</aside>'
    + (ovl.edit != null ? ovlDrawerHtml(list, chk) : '')
    + '</div>';
}

function ovlStatusText(dirty, chk, now, list) {
  if (ovl.error) return '';
  if (!dirty) return ovl.flash || '';
  var change = ovlChange(now.entry.rules, list);
  var what = now.inherited ? 'Own list for ' + ovl.scope + (change ? ': ' + change : '') : change;
  return (chk.bad ? 'Fix the red rules first · ' : ovl.edit != null ? 'Close the rule first · ' : '')
    + 'Unsaved' + (what ? ': ' + what : '');
}
function overlaysFooterHtml() {
  var list = ovlList(), dirty = ovlDirty(), chk = ovlChecks(list), now = ovlInForce();
  var ok = dirty && !chk.bad && ovl.note.trim() && !ovl.saving && ovl.edit == null && !ovl.stale;
  var status = now ? ovlStatusText(dirty, chk, now, list) : '';
  return '<div class="repo-f ovl-f"' + (ovl.edit != null ? ' inert' : '') + '>'
    + '<label class="fund-note" for="ovlNote">Note</label>'
    + '<input id="ovlNote" class="fund-note-in" type="text" autocomplete="off" value="' + esc(ovl.note) + '"'
    + ' placeholder="Why the rules are changing (required)">'
    + '<span class="spacer"></span>'
    + '<span class="ovl-pend' + (chk.bad && dirty ? ' bad' : '') + '" id="ovlPending" role="status">' + esc(status) + '</span>'
    + (ovl.error ? '<span class="md-err" role="alert">' + esc(ovl.error) + '</span>' : '')
    + (ovl.stale ? '<button type="button" class="btn" data-ovl="reload">Reload the rules</button>' : '')
    + (ovl.draft ? '<button type="button" class="btn" data-ovl="discard">Discard</button>' : '')
    + '<button type="button" class="btn btn-primary" id="ovlSave" data-ovl="save"' + (ok ? '' : ' disabled') + '>'
    + (ovl.saving ? 'Saving…' : 'Save rules') + '</button></div>';
}

/* the header and footer sit outside the view; while the drawer is open they
   are inert too, so the keyboard stays in the drawer */
function ovlAfterRender() {
  var dialog = document.querySelector('#repoDialog .dialog.repo'); if (!dialog) return;
  var modal = repo.view === 'overlays' && ovl.edit != null;
  ['.repo-h', '.repo-f'].forEach(function (sel) {
    var el = dialog.querySelector(':scope > ' + sel);
    if (el) { if (modal) el.setAttribute('inert', ''); else el.removeAttribute('inert'); }
  });
}

/* the parts that follow typing in the drawer, redrawn without its boxes so
   the caret stays where it was */
function ovlUpdate() {
  var list = ovlList(), chk = ovlChecks(list), now = ovlInForce();
  var res = ovlResolve(list);
  var put = function (id, html, outer) { var el = document.getElementById(id); if (el) { if (outer) el.outerHTML = html; else el.innerHTML = html; } };
  put('ovlList', ovlCardsHtml(list, chk, res, now.inherited && !ovl.draft), true);
  put('ovlTraceBox', res ? ovlTraceHtml(list, chk, res) : '');
  put('ovlDrawerCheck', ovlDrawerCheckHtml(list, chk));
  put('ovlWarn', ovlWarnings(list).map(function (m) { return '<li>' + esc(m) + '</li>'; }).join(''));
  var rule = list[ovl.edit];
  if (rule) {
    put('ovlSum', ovlSumText(rule));
    put('ovlCcyHint', rule.currencies.length ? '' : 'None ticked: any base currency.');
    var title = document.getElementById('ovlDrawerTitle'); if (title) title.textContent = rule.name || 'New rule';
    var size = document.getElementById('ovlSize');
    if (size) { if (ovlNumberProblem(rule.size, 'the size')) size.setAttribute('aria-invalid', 'true'); else size.removeAttribute('aria-invalid'); }
    rule.sources.forEach(function (s, j) {
      var w = document.getElementById('ovlW' + j);
      if (w) { if (ovlNumberProblem(s.weightPct, 'the weight')) w.setAttribute('aria-invalid', 'true'); else w.removeAttribute('aria-invalid'); }
    });
  }
  var foot = document.querySelector('.dialog.repo > .repo-f');
  if (foot) {
    var focused = document.activeElement && document.activeElement.id;
    foot.outerHTML = overlaysFooterHtml();
    ovlAfterRender();
    if (focused === 'ovlNote') { var n = document.getElementById('ovlNote'); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }
  }
}

async function ovlPost(method, path, body) {
  ovl.saving = true; ovl.error = null; ovl.stale = false; ovl.flash = ''; render();
  try {
    var r = await api(method, path, body);
    if (!r) return false;
    if (!r.ok) {
      ovl.error = r.body.error || ('Could not save (' + r.status + ')');
      ovl.stale = r.status === 409;
      return false;
    }
    ovl.data = r.body.overlays || ovl.data;
    ovlDropDraft();
    ovl.flash = 'Saved' + (r.body.warnings && r.body.warnings.length ? ' · ' + r.body.warnings.length + ' warning' + (r.body.warnings.length > 1 ? 's' : '') : '');
    /* the implementation screen reads the rules from the schema */
    if (App.refetchSchema) {
      try {
        var again = App.refetchSchema();
        if (again && again.catch) again.catch(function () { /* the page refetches on its own next */ });
      } catch (e) { /* likewise */ }
    }
    return true;
  } catch (err) { ovl.error = err.message; return false; }
  finally {
    ovl.saving = false; render(); loadOverlayHistory();
  }
}
function ovlBaseNow() {
  if (ovl.base) return ovl.base;
  var now = ovlInForce();
  return now ? { scope: now.entry.scope, revision: now.entry.revision } : null;
}

/* a new rule that every portfolio in scope can fund: from the category the
   portfolios that hold it hold the most of at worst, at the largest of a
   few small sizes the checks pass */
function ovlNewRule(list) {
  var d = ovl.data, n = list.length + 1, names = {}, intos = {};
  list.forEach(function (r) { names[(r.name || '').toLowerCase()] = 1; intos[(r.into || '').toLowerCase()] = 1; });
  while (names[('New overlay ' + n).toLowerCase()] || intos[('New Overlay ' + n).toLowerCase()]) n += 1;
  var best = d.categories[0], bestMin = -1;
  d.categories.forEach(function (c) {
    var min = Infinity;
    ovlPortfolios().forEach(function (p) { var w = p.weights[c] || 0; if (w > 0 && w < min) min = w; });
    if (min !== Infinity && min > bestMin) { bestMin = min; best = c; }
  });
  var rule = { id: '', name: 'New overlay ' + n, into: 'New Overlay ' + n, row: '', place: '', size: '1', basis: 'portfolio',
               sources: [{ category: best, weightPct: '100' }], toggle: null, currencies: [] };
  var sizes = ['1', '0.5', '0.25', '0.1'];
  for (var i = 0; i < sizes.length; i++) {
    rule.size = sizes[i];
    if (!ovlChecks(list.concat([rule])).per[list.length].length) break;
  }
  return rule;
}
function ovlMove(from, to) {
  ovlStartDraft();
  var len = ovl.draft.length;
  if (from == null || isNaN(from) || from < 0 || from >= len || to < 0 || to >= len || from === to) return false;
  var rule = ovl.draft.splice(from, 1)[0];
  ovl.draft.splice(to, 0, rule);
  ovl.undo = null; ovl.flash = '';
  return true;
}
function ovlFocus(selector) {
  var all = document.querySelectorAll(selector);
  for (var k = 0; k < all.length; k++) { if (!all[k].disabled) { all[k].focus(); return true; } }
  return false;
}
function ovlFocusRule(i) {
  return ovlFocus('[data-ovl="edit"][data-i="' + i + '"]') || ovlFocus('#ovlAdd');
}
function ovlCloseDrawer(keep) {
  var i = ovl.edit, fresh = ovl.editFresh;
  if (!keep && ovl.editSnap) ovl.draft = ovl.editSnap;
  ovl.edit = null; ovl.editSnap = null; ovl.editFresh = false;
  if (!ovlDirty() && !(ovlInForce() || {}).inherited) ovl.draft = null;   /* nothing changed */
  render();
  if (!keep && fresh) ovlFocus('#ovlAdd'); else ovlFocusRule(i);
}
function ovlTrySwitch(scope) {
  if (ovlDirty()) { ovl.leaving = { scope: scope }; render(); ovlFocus('[data-ovl="leavekeep"]'); return; }
  ovlDropDraft();
  ovl.scope = scope; ovl.history = null; ovl.sample = null; ovl.traceSel = null; ovl.flash = '';
  render(); loadOverlayHistory();
}

function ovlClick(el) {
  var act = el.dataset.ovl; if (act === undefined) return false;
  var i = el.dataset.i != null ? parseInt(el.dataset.i, 10) : null;
  var j = el.dataset.j != null ? parseInt(el.dataset.j, 10) : null;
  if (act === 'up' || act === 'down') {
    var to = act === 'up' ? i - 1 : i + 1;
    if (ovlMove(i, to)) {
      render();
      ovlFocus('[data-ovl="' + act + '"][data-i="' + to + '"]')
        || ovlFocus('[data-ovl="' + (act === 'up' ? 'down' : 'up') + '"][data-i="' + to + '"]');
      App.announce('polite', (ovl.draft[to].name || 'The rule') + ' is now ' + ovlNth(to + 1) + '.');
    }
    return true;
  }
  if (act === 'add') {
    ovlStartDraft();
    ovl.editSnap = ovlClone(ovl.draft);
    ovl.draft.push(ovlNewRule(ovl.draft));
    ovl.edit = ovl.draft.length - 1; ovl.editFresh = true; ovl.undo = null;
    render(); var f = document.getElementById('ovlName'); if (f) { f.focus(); f.select(); }
    return true;
  }
  if (act === 'edit') {
    ovlStartDraft();
    if (i == null || i < 0 || i >= ovl.draft.length) return true;
    ovl.editSnap = ovlClone(ovl.draft); ovl.edit = i; ovl.editFresh = false; ovl.undo = null;
    render(); var g = document.getElementById('ovlName'); if (g) g.focus();
    return true;
  }
  if (act === 'remove') {
    ovlStartDraft();
    if (i == null || i < 0 || i >= ovl.draft.length) return true;
    var gone = ovl.draft.splice(i, 1)[0];
    ovl.undo = { rule: gone, index: i }; ovl.flash = '';
    render();
    App.announce('polite', 'Removed ' + (gone.name || 'a rule') + '. Undo is beside Add rule.');
    ovlFocus('#ovlUndo');
    return true;
  }
  if (act === 'undo') {
    if (ovl.undo && ovl.draft) {
      ovl.draft.splice(Math.min(ovl.undo.index, ovl.draft.length), 0, ovl.undo.rule);
      var back = ovl.undo.index; ovl.undo = null;
      if (!ovlDirty() && !(ovlInForce() || {}).inherited) ovl.draft = null;
      render(); ovlFocusRule(back);
    }
    return true;
  }
  if (act === 'done') { ovlCloseDrawer(true); return true; }
  if (act === 'cancel') { ovlCloseDrawer(false); return true; }
  if (act === 'addsrc') {
    var rule = ovl.draft[ovl.edit];
    var free = ovl.data.categories.filter(function (c) { return !rule.sources.some(function (s) { return s.category === c; }); })[0];
    if (free) rule.sources.push({ category: free, weightPct: '' });
    render(); var w = document.getElementById('ovlW' + (rule.sources.length - 1)); if (w) w.focus();
    return true;
  }
  if (act === 'rmsrc') {
    ovl.draft[ovl.edit].sources.splice(j, 1); render();
    ovlFocus('#ovlW' + Math.max(0, j - 1));
    return true;
  }
  if (act === 'showcase') {
    var list = ovlList(), worst = ovlChecks(list).worst[i];
    if (worst) { ovl.sample = worst.keyStr; ovl.traceSel = worst.selection; render(); ovlFocus('#ovlSample'); }
    return true;
  }
  if (act === 'own') { ovlStartDraft(); render(); return true; }
  if (act === 'discard') { ovlDropDraft(); ovl.flash = ''; render(); return true; }
  if (act === 'reload') { ovlDropDraft(); ovl.flash = ''; loadOverlays(); return true; }
  if (act === 'leavekeep') { ovl.leaving = null; render(); ovlFocus('#ovlNote'); return true; }
  if (act === 'leavego') {
    var leaving = ovl.leaving;
    ovlDropDraft();
    if (leaving && leaving.close) { closeRepository(true); return true; }
    ovlTrySwitch(leaving ? leaving.scope : ovl.scope);
    return true;
  }
  if (act === 'save') {
    ovlPost('PUT', '/scenario/repository/overlays', { scope: ovl.scope, note: ovl.note, rules: ovlPayload(ovl.draft), base: ovlBaseNow() });
    return true;
  }
  if (act === 'drop') {
    if (!ovl.note.trim()) { ovl.error = 'Write a note first: putting a type back on the default list is a change like any other.'; ovl.flash = ''; render(); return true; }
    ovlPost('POST', '/scenario/repository/overlays/remove', { scope: ovl.scope, note: ovl.note, base: ovlBaseNow() });
    return true;
  }
  if (act === 'restore') {
    if (ovl.saving || ovl.draft) return true;
    if (!ovl.note.trim()) { ovl.error = 'Write a note first: restoring r' + el.dataset.rev + ' is a new revision, and it says why.'; ovl.flash = ''; render(); ovlFocus('#ovlNote'); return true; }
    ovlPost('POST', '/scenario/repository/overlays/revert', { scope: ovl.scope, revision: parseInt(el.dataset.rev, 10), note: ovl.note, base: ovlBaseNow() });
    return true;
  }
  return false;
}

document.addEventListener('change', function (e) {
  if (!repo.open || repo.view !== 'overlays') return;
  var el = e.target;
  if (el.id === 'ovlScope') {
    var want = el.value;
    el.value = ovl.scope;                         /* until the move is allowed */
    ovlTrySwitch(want);
    return;
  }
  if (el.id === 'ovlSample') { ovl.sample = el.value; ovlUpdate(); return; }
  if (el.dataset && el.dataset.ovltrace) {
    var sel = ovlClone(ovlTraceSel()); sel[el.dataset.ovltrace] = el.checked; ovl.traceSel = sel; ovlUpdate(); return;
  }
  var f = el.dataset && el.dataset.ovlf;
  if (!f || ovl.edit == null || !ovl.draft) return;
  var rule = ovl.draft[ovl.edit];
  if (f === 'basis') { rule.basis = el.value; ovlUpdate(); return; }
  if (f === 'place') { rule.place = el.value; ovlUpdate(); return; }
  if (f === 'src') { rule.sources[parseInt(el.dataset.j, 10)].category = el.value; render(); ovlFocus('#ovlSrc' + el.dataset.j); return; }
  if (f === 'ccy') {
    var c = el.value, at = rule.currencies.indexOf(c);
    if (el.checked && at < 0) rule.currencies.push(c);
    if (!el.checked && at >= 0) rule.currencies.splice(at, 1);
    ovlUpdate(); return;
  }
});

document.addEventListener('input', function (e) {
  if (!repo.open || repo.view !== 'overlays') return;
  var el = e.target;
  if (el.id === 'ovlNote') { ovl.note = el.value; ovl.error = null; ovl.stale = false; ovl.flash = ''; ovlUpdate(); return; }
  var f = el.dataset && el.dataset.ovlf;
  if (!f || ovl.edit == null || !ovl.draft) return;
  var rule = ovl.draft[ovl.edit];
  if (f === 'name') rule.name = el.value;
  else if (f === 'into') {
    var was = (rule.into || '').trim();
    rule.into = el.value;
    /* a rule placed after this one's category follows the rename */
    ovl.draft.forEach(function (r) { if (r !== rule && was && r.place === was) r.place = el.value.trim(); });
  }
  else if (f === 'row') rule.row = el.value;
  else if (f === 'size') rule.size = el.value.trim();
  else if (f === 'w') rule.sources[parseInt(el.dataset.j, 10)].weightPct = el.value.trim();
  else return;
  ovlUpdate();
});

/* drag a card by its handle: the card under the pointer shows where it would
   land, above or below, and the drop moves it there */
function ovlDropMark(card, after) {
  document.querySelectorAll('.ovl-card.drop-above, .ovl-card.drop-below').forEach(function (c) {
    c.classList.remove('drop-above'); c.classList.remove('drop-below');
  });
  if (card) card.classList.add(after ? 'drop-below' : 'drop-above');
}
document.addEventListener('dragstart', function (e) {
  if (!repo.open || repo.view !== 'overlays' || ovl.edit != null) return;
  var card = e.target.closest && e.target.closest('.ovl-card[draggable="true"]');
  if (!card) return;
  ovl.drag = parseInt(card.dataset.ovlcard, 10);
  card.classList.add('dragging');
  if (e.dataTransfer) { e.dataTransfer.effectAllowed = 'move'; try { e.dataTransfer.setData('text/plain', String(ovl.drag)); } catch (err) { /* old engines */ } }
});
document.addEventListener('dragover', function (e) {
  if (ovl.drag == null || !repo.open || repo.view !== 'overlays') return;
  var card = e.target.closest && e.target.closest('.ovl-card');
  if (!card) return;
  e.preventDefault();
  var box = card.getBoundingClientRect();
  ovlDropMark(card, e.clientY > box.top + box.height / 2);
});
document.addEventListener('drop', function (e) {
  if (ovl.drag == null || !repo.open || repo.view !== 'overlays') return;
  var card = e.target.closest && e.target.closest('.ovl-card');
  if (!card) return;
  e.preventDefault();
  var box = card.getBoundingClientRect();
  var over = parseInt(card.dataset.ovlcard, 10);
  var after = e.clientY > box.top + box.height / 2;
  var from = ovl.drag, to = over + (after ? 1 : 0);
  if (from < to) to -= 1;
  ovl.drag = null;
  if (ovlMove(from, to)) {
    render(); ovlFocusRule(to);
    App.announce('polite', (ovl.draft[to].name || 'The rule') + ' is now ' + ovlNth(to + 1) + '.');
  } else { ovlDropMark(null); }
});
document.addEventListener('dragend', function () {
  if (ovl.drag == null) return;
  ovl.drag = null; ovlDropMark(null);
  document.querySelectorAll('.ovl-card.dragging').forEach(function (c) { c.classList.remove('dragging'); });
});


/* a product row dragged by its grip within the sleeve being edited (D201) */
document.addEventListener('dragstart', function (e) {
  var grip = e.target.closest && e.target.closest('[data-repogrip],[data-svgrip]');
  if (!grip || !repo.open || !repo.draft) return;
  /* on a sleeve's page, or in its editor */
  repo.dragRead = grip.dataset.svgrip !== undefined;
  repo.drag = parseInt(repo.dragRead ? grip.dataset.svgrip : grip.dataset.repogrip, 10);
  var row = grip.closest('[data-reporow],[data-svrow]');
  if (row) row.classList.add('dragging');
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move';
    try { e.dataTransfer.setData('text/plain', String(repo.drag)); if (row) e.dataTransfer.setDragImage(row, 20, 16); } catch (err) { /* old engines */ }
  }
});
function repoDropMark(row, after) {
  document.querySelectorAll('[data-reporow].drop-before, [data-reporow].drop-after, [data-svrow].drop-before, [data-svrow].drop-after').forEach(function (r) {
    r.classList.remove('drop-before'); r.classList.remove('drop-after'); });
  if (row) row.classList.add(after ? 'drop-after' : 'drop-before');
}
document.addEventListener('dragover', function (e) {
  if (repo.drag == null || !repo.open) return;
  var row = e.target.closest && e.target.closest(repo.dragRead ? '[data-svrow]' : '[data-reporow]');
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect();
  repoDropMark(row, e.clientY > box.top + box.height / 2);
});
document.addEventListener('drop', function (e) {
  if (repo.drag == null || !repo.open) return;
  var read = repo.dragRead;
  var row = e.target.closest && e.target.closest(read ? '[data-svrow]' : '[data-reporow]');
  if (!row) return;
  e.preventDefault();
  var box = row.getBoundingClientRect(), over = parseInt(read ? row.dataset.svrow : row.dataset.reporow, 10);
  var from = repo.drag, to = over + (e.clientY > box.top + box.height / 2 ? 1 : 0);
  if (from < to) to -= 1;
  repo.drag = null; repoDropMark(null);
  if (read) {
    var entry = svOpenEntry();
    if (entry && svMoveRead(entry, from, to)) { sv.focus = '[data-svmove="' + to + '|-1"]:not([disabled])||[data-svmove="' + to + '|1"]'; render(); }
    return;
  }
  if (moveRow(from, to)) { sv.focus = '[data-repomove="' + to + '|-1"]:not([disabled])||[data-repomove="' + to + '|1"]'; render(); }
});
document.addEventListener('dragend', function () {
  if (repo.drag == null) return;
  repo.drag = null; repo.dragRead = false; repoDropMark(null);
  document.querySelectorAll('[data-reporow].dragging, [data-svrow].dragging').forEach(function (r) { r.classList.remove('dragging'); });
});

/* ---- the Fees tab (D166, D168) -------------------------------------------
   The fee card every priced proposal reads, kept in the repository. Laid
   out as group cards - CASP's and each fee group's, its tiers down and its
   levels across, the shape a block copied in Excel pastes into - or, a
   switch away, as a price list: one source at a time, the groups down and
   the tiers across, each figure the target over its floor - ceiling. Edit
   the card puts every rate in a box; a group is added, renamed where its
   name is printed (its products follow) or removed (refused while a product
   uses it), a tier split in two or merged with the next, an edge moved.
   Review and save lists every change in the history's words and asks for
   the note every change to the card carries. A save is a new version; the
   history puts any earlier one back as a new version too. */
var FEE_LAYOUT_KEY = 'pmg.repository.feesLayout';
var fct = {
  loaded: false, busy: false, saving: false, error: null, stale: false, flash: '',
  data: null,                  /* describe(): the card, its version, the vocabulary, usage */
  draft: null,                 /* the editor's copy (fee-editor-helpers), while editing */
  layout: 'cards',             /* 'cards' - a card a group | 'list' - a price list, one source */
  source: 0,                   /* the price list's source: an index into data.sources */
  openCell: null,              /* the price list's figure open for editing: 'schedule|row|tier' */
  tiersOpen: false,            /* the cards' tier editor, unfolded */
  pasteAt: null,               /* the card waiting for a paste: 'schedule|row' */
  pasted: null,                /* { id, text, undo } - the last paste, which can be taken back */
  pasteError: null,            /* { id, text } - a paste refused */
  note: '',
  history: null, historyBusy: false,
  review: null,                /* null | 'save' | { revert: n } - the dialog asking first */
  touched: false,              /* a save was asked for: show every problem */
  addName: '', addLike: ''
};
try { if (window.localStorage.getItem(FEE_LAYOUT_KEY) === 'list') fct.layout = 'list'; } catch (e) { /* private window */ }

async function loadFeeCard() {
  fct.busy = true; fct.error = null; render();
  try {
    var r = await api('GET', '/scenario/repository/fees');
    if (!r) return;
    if (!r.ok) throw new Error(r.body.error || ('Could not load the fee card (' + r.status + ')'));
    fct.data = r.body; fct.loaded = true;
  } catch (err) { fct.error = err.message; }
  fct.busy = false;
  render();
  loadFeeHistory();
}
async function loadFeeHistory() {
  fct.historyBusy = true;
  try {
    var r = await api('GET', '/scenario/repository/fees/history');
    if (r && r.ok) fct.history = r.body.history || [];
  } catch (err) { /* the side panel only */ }
  fct.historyBusy = false;
  if (repo.open && repo.view === 'fees') render();
}
function feeCtx() {
  var d = fct.data;
  return { schedules: d.schedules, sources: d.sources, points: d.points, levels: d.levels,
           rateMax: d.rateMax, groupMax: d.groupMax, requiredSource: d.requiredSource };
}
function feeDraftNow() { return fct.draft || feeDraftFrom(fct.data.card, fct.data.levels); }
function feeDirty() {
  /* a change to save, or something typed that could not be saved */
  if (!fct.draft) return false;
  return feeChanges(fct.data.card, fct.draft, feeCtx()).lines.length > 0
    || feeProblems(fct.draft, feeCtx()).length > 0;
}
function feeRefetchSchema() {
  /* the step 2 table prices from the schema, which carries the card */
  if (App.refetchSchema) {
    try {
      var again = App.refetchSchema();
      if (again && again.catch) again.catch(function () { /* the page refetches on its own next */ });
    } catch (e) { /* likewise */ }
  }
}
function feeUsage(group) {
  var u = ((fct.data && fct.data.usage) || {})[group];
  return u ? u.length : 0;
}

/* ---- rendering ---- */
function feeStampHtml() {
  var d = fct.data;
  return '<span class="fee-stamp">Last edited ' + esc(shortDateTime(d.lastEditedAt))
    + (d.lastEditedBy ? ' · ' + esc(d.lastEditedBy === 'seed' ? 'loaded from the fee card file' : d.lastEditedBy) : '')
    + ' · version ' + d.revision + '</span>'
    + (d.placeholder ? ' <span class="fee-ph" title="The card the tool was installed with, not yet edited or imported">placeholder card</span>' : '');
}
function feeGroupOf(d, key) { return d.feeGroups.filter(function (x) { return x.key === key; })[0] || null; }
function feeRowId(row) { return row.schedule + '|' + row.key; }
function feeCellSel(key) { return '[data-feecell="' + String(key).replace(/["\\]/g, '\\$&') + '"]'; }
function feeTierText(d, key) {
  var t = d.tiers.filter(function (x) { return x.key === key; })[0];
  return t ? feeTierLabel(t.min, t.max) : '';
}
/* the point a card prints in bold, and the price list prints large */
function feeTargetIdx() {
  var points = fct.data.points, i = points.indexOf('Target');
  return i >= 0 ? i : Math.floor(points.length / 2);
}
function feeChanged(d, schedule, rowKey, tierKey, level) {
  return feeCellMoved(feeOldRate(fct.data.card, d, schedule, rowKey, tierKey, level),
                      feeRateText(d, schedule, rowKey, tierKey, level));
}
function feeCellHtml(d, schedule, rowKey, tierKey, level, editing, bad, cls) {
  var key = feeCellKey(schedule, rowKey, tierKey, level);
  var text = feeRateText(d, schedule, rowKey, tierKey, level);
  var old = feeOldRate(fct.data.card, d, schedule, rowKey, tierKey, level);
  var changed = editing && feeChanged(d, schedule, rowKey, tierKey, level);
  var fresh = editing && old === undefined;
  var c = 'num fee-c' + (cls ? ' ' + cls : '') + (changed ? ' chg' : '') + (fresh ? ' new' : '') + (bad[key] ? ' bad' : '');
  if (!editing) return '<td class="' + c + '">' + esc(text === undefined ? '—' : feeShow(text)) + '</td>';
  return '<td class="' + c + '" data-feecellbox="' + esc(key) + '"><input class="fee-in" inputmode="decimal" autocomplete="off" data-feecell="' + esc(key) + '"'
    + ' value="' + esc(text === undefined ? '' : feeShow(text)) + '" aria-label="' + esc(level + ', ' + feeTierText(d, tierKey)) + '"' + (bad[key] ? ' aria-invalid="true"' : '') + '>'
    + (changed ? '<s>' + esc(feeOldText(old)) + '</s>' : '') + '</td>';
}
/* a row's changes and problems: its card's foot, and its mark in the list */
function feeRowStat(d, row, probs) {
  var prefix = feeRowId(row) + '|', changed = 0;
  var problems = probs.filter(function (p) {
    return p.key && (p.key.indexOf(prefix) === 0 || (row.key && p.key === 'group|' + row.key));
  }).length;
  d.tiers.forEach(function (t) {
    fct.data.levels.forEach(function (l) { if (feeChanged(d, row.schedule, row.key, t.key, l)) changed += 1; });
  });
  var g = row.key ? feeGroupOf(d, row.key) : null;
  var fresh = !!(g && !g.from), renamed = !!(g && g.from && feeName(g.name) !== g.from);
  var bits = [];
  if (fresh) bits.push('new group');
  if (renamed) bits.push('renamed');
  if (changed) bits.push(changed + ' rate' + (changed === 1 ? '' : 's') + ' changed');
  if (problems) bits.push(problems + ' problem' + (problems === 1 ? '' : 's'));
  return { text: bits.join(' · '), cls: problems ? 'bad' : (changed || renamed || fresh) ? 'chg' : '' };
}
/* who a row prices */
function feeGroupNote(d, row) {
  if (!row.key) {
    var s = fct.data.schedules.filter(function (x) { return x.id === row.schedule; })[0];
    return s && s.marginal ? 'marginal, then one blended rate' : 'one rate for all';
  }
  var g = feeGroupOf(d, row.key);
  if (!g) return '';
  if (!g.from) return 'new';
  var used = feeUsage(g.from);
  return (used ? used + ' product' + (used === 1 ? '' : 's') : 'no product uses it')
    + (feeName(g.name) !== g.from ? ' · was ' + g.from + (used ? ', its products follow' : '') : '');
}
function feeRowNameHtml(d, row, editing, bad) {
  if (!row.key) return '<b class="fee-rn">Every product</b>';
  var g = feeGroupOf(d, row.key);
  if (!editing || !g) return '<b class="fee-rn">' + esc(row.name) + '</b>';
  return '<span class="fee-gbox' + (bad['group|' + g.key] ? ' bad' : '') + '" data-feegroupbox="' + esc(g.key) + '">'
    + '<input type="text" class="fee-gn" data-feegroup="' + esc(g.key) + '" value="' + esc(g.name) + '" maxlength="' + fct.data.groupMax + '"'
    + ' autocomplete="off" aria-label="Name of the fee group"' + (bad['group|' + g.key] ? ' aria-invalid="true"' : '') + '></span>';
}
function feeRemoveHtml(d, row) {
  var g = feeGroupOf(d, row.key), used = g && g.from ? feeUsage(g.from) : 0;
  return '<button type="button" class="cat-link fee-x" data-fee="rmgroup" data-key="' + esc(row.key) + '"'
    + (used ? ' disabled title="It prices ' + used + ' product' + (used === 1 ? '' : 's') + ': move them to another group first"' : '') + '>Remove</button>';
}
function feeAddHtml(d) {
  var likes = d.feeGroups.map(function (g) {
    return '<option value="' + esc(g.key) + '"' + (fct.addLike === g.key ? ' selected' : '') + '>' + esc(feeName(g.name) || 'new group') + '</option>';
  }).join('');
  return '<div class="fee-add"><input type="text" id="feeAddName" maxlength="' + fct.data.groupMax + '" placeholder="New group name" value="' + esc(fct.addName) + '" autocomplete="off" aria-label="New group name">'
    + '<label for="feeAddLike">with the rates of</label><select id="feeAddLike"><option value="">no group: no rates yet (-)</option>' + likes + '</select>'
    + '<button type="button" class="btn" data-fee="addgroup">Add the group</button></div>';
}
function feeEdgeInputHtml(t, i) {
  return '<input type="text" inputmode="decimal" class="fee-edge" data-feeedge="' + i + '" value="' + esc(t.maxText !== undefined ? t.maxText : feeG(t.max / 1e6)) + '"'
    + ' autocomplete="off" aria-label="Upper edge of ' + esc(feeTierLabel(t.min, t.max)) + ', in millions">';
}
function feeTiersHtml(d, bad) {
  return '<ol class="fee-tiers">' + d.tiers.map(function (t, i) {
    var last = i === d.tiers.length - 1;
    return '<li class="' + (bad['tier|' + t.key] ? 'bad' : '') + '" data-feetierbox="' + esc(t.key) + '">'
      + '<span class="fee-tl" data-feetlabel="' + esc(t.key) + '">' + esc(feeTierLabel(t.min, t.max)) + '</span>'
      + '<span class="fee-te">' + (last ? 'and up' : 'up to $' + feeEdgeInputHtml(t, i) + 'm') + '</span>'
      + '<button type="button" class="btn btn-ghost" data-fee="split" data-i="' + i + '">Split</button>'
      + (last ? '' : '<button type="button" class="btn btn-ghost" data-fee="merge" data-i="' + i + '" title="Join this tier and the next into one">Merge with next</button>')
      + '</li>';
  }).join('') + '</ol>';
}
function feePasteKey() { return /Mac|iPhone|iPad/.test(navigator.platform || '') ? '⌘V' : 'Ctrl+V'; }
/* a paste's word, in the card it went to */
function feePasteMsgHtml(d, id) {
  if (fct.pasteError && (fct.pasteError.id === id || id === null)) return '<p class="fee-pmsg bad" role="alert">' + esc(fct.pasteError.text) + '</p>';
  if (fct.pasted && (fct.pasted.id === id || id === null)) {
    return '<p class="fee-pmsg ok" role="status">' + esc(fct.pasted.text) + ' <button type="button" class="cat-link" data-fee="unpaste">Undo the paste</button></p>';
  }
  if (id !== null && fct.pasteAt === id) {
    return '<p class="fee-pmsg" role="status">Press ' + feePasteKey() + ' to paste the block copied in Excel: ' + d.tiers.length + ' tiers down, '
      + fct.data.levels.length + ' levels across. Tier names and headings copied with it are left out.</p>';
  }
  return '';
}

function feeToolsHtml(editing) {
  var points = fct.data.points;
  var lay = '<div class="repo-seg" role="tablist" aria-label="Lay the card out">'
    + '<button type="button" role="tab" data-fee="layout" data-to="cards" aria-selected="' + (fct.layout === 'cards') + '">Group cards</button>'
    + '<button type="button" role="tab" data-fee="layout" data-to="list" aria-selected="' + (fct.layout === 'list') + '">Price list</button></div>';
  var src = fct.layout !== 'list' ? '' : '<div class="repo-seg" role="tablist" aria-label="Which rates the list shows">'
    + fct.data.sources.map(function (s, i) {
      return '<button type="button" role="tab" data-fee="source" data-i="' + i + '" aria-selected="' + (fct.source === i) + '">' + esc(s) + '</button>';
    }).join('') + '</div>';
  var hint = fct.layout === 'list'
    ? 'The large figure is the ' + points[feeTargetIdx()].toLowerCase() + '; ' + points[0].toLowerCase() + ' – ' + points[points.length - 1].toLowerCase() + ' beneath.'
      + (editing ? ' Click a figure to change its rates.' : '')
    : 'Copy a group’s rates in Excel - tiers down, the ' + fct.data.levels.length + ' levels across - and paste them into its card.';
  return '<div class="fee-tools">' + lay + src + '<span class="fee-hint">' + esc(hint) + '</span><span class="spacer"></span>'
    + (editing ? '' : '<button type="button" class="btn btn-primary" data-fee="edit"' + (fct.saving ? ' disabled' : '') + '>Edit the card</button>')
    + '</div>';
}
/* the cards' tiers: read along the top, changed in a panel that unfolds */
function feeTierStripHtml(d, editing, bad) {
  return '<div class="fee-tstrip"><span class="fee-eyebrow">Account-size tiers</span>'
    + d.tiers.map(function (t, i) {
      return (i ? '<span class="fee-arr" aria-hidden="true">›</span>' : '')
        + '<span class="fee-tchip' + (bad['tier|' + t.key] ? ' bad' : '') + '" data-feetierbox="' + esc(t.key) + '" data-feetlabel="' + esc(t.key) + '">'
        + esc(feeTierLabel(t.min, t.max)) + '</span>';
    }).join('')
    + '<span class="spacer"></span>'
    + (editing ? '<button type="button" class="btn btn-ghost" data-fee="tiers" aria-expanded="' + fct.tiersOpen + '">'
        + (fct.tiersOpen ? 'Done with the tiers' : 'Change the tiers') + '</button>' : '')
    + '</div>'
    + (editing && fct.tiersOpen ? '<div class="fee-tpanel"><p class="fee-help">CASP fills the tiers in turn; RDR reads the tier the top account size falls in. '
        + 'A split copies the tier’s rates into both halves, on every card.</p>' + feeTiersHtml(d, bad) + '</div>' : '');
}
/* Group cards: a card a row of the card - the uniform schedule's, then a
   group's each - its tiers down and its levels across, the shape a block
   copied from a spreadsheet pastes into */
function feeCardsHtml(d, editing, bad, probs) {
  var levels = fct.data.levels, sources = fct.data.sources, points = fct.data.points, ti = feeTargetIdx();
  var colCls = function (i) {
    var k = i % points.length;
    return (k === ti ? 'tg' : '') + (k === points.length - 1 && i < levels.length - 1 ? ' gap' : '');
  };
  var cols = '<colgroup><col class="fee-ct-l">' + levels.map(function () { return '<col>'; }).join('') + '</colgroup>';
  var head = '<thead><tr><th></th>' + sources.map(function (s, i) {
      return '<th scope="colgroup" colspan="' + points.length + '"' + (i < sources.length - 1 ? ' class="gap"' : '') + '>' + esc(s) + '</th>';
    }).join('') + '</tr>'
    + '<tr><th scope="col" class="l">Tier</th>' + levels.map(function (l, i) {
      return '<th scope="col" class="num ' + colCls(i) + '" title="' + esc(l) + '">' + esc(points[i % points.length]) + '</th>';
    }).join('') + '</tr></thead>';
  return '<div class="fee-cards">' + feeRowsOf(d, fct.data.schedules).map(function (row) {
    var id = feeRowId(row), stat = editing ? feeRowStat(d, row, probs) : { text: '', cls: '' };
    var body = d.tiers.map(function (t) {
      return '<tr><th scope="row" class="l" data-feetlabel="' + esc(t.key) + '">' + esc(feeTierLabel(t.min, t.max)) + '</th>'
        + levels.map(function (l, i) { return feeCellHtml(d, row.schedule, row.key, t.key, l, editing, bad, colCls(i)); }).join('') + '</tr>';
    }).join('');
    return '<section class="fee-card' + (stat.cls ? ' ' + stat.cls : '') + '" data-feecard="' + esc(id) + '" aria-label="' + esc(row.label) + '">'
      + '<div class="fee-card-h"><span class="fee-sch">' + esc(row.schedule) + '</span>' + feeRowNameHtml(d, row, editing, bad)
      + '<small class="fee-gnote" data-feegroupnote="' + esc(id) + '">' + esc(feeGroupNote(d, row)) + '</small></div>'
      + '<table class="fee-ct' + (editing ? ' editing' : '') + '">' + cols + head + '<tbody>' + body + '</tbody></table>'
      + feePasteMsgHtml(d, id)
      + '<div class="fee-card-f"><span class="fee-cstat" data-feecardstat="' + esc(id) + '">' + esc(stat.text) + '</span><span class="spacer"></span>'
      + '<button type="button" class="cat-link" data-fee="pastehere" data-row="' + esc(id) + '"' + (fct.saving ? ' disabled' : '') + '>Paste from Excel</button>'
      + (editing && row.key ? feeRemoveHtml(d, row) : '')
      + '</div></section>';
  }).join('')
    + (editing ? '<section class="fee-card fee-newg" aria-labelledby="feeNewG"><h4 id="feeNewG">A new fee group</h4>'
        + '<p class="fee-help">Start it from another group’s rates, or with no rates yet - a - in every box - and paste them in when you have them.</p>' + feeAddHtml(d) + '</section>' : '')
    + '</div>';
}
/* Price list: one source at a time, the groups down and the tiers across,
   each figure the target large over its floor - ceiling; the tiers' edges
   and the groups' names edited where they are printed */
function feeListCellHtml(d, row, t, lv, editing, bad) {
  var id = feeRowId(row) + '|' + t.key, points = fct.data.points, ti = feeTargetIdx();
  var keys = lv.map(function (l) { return feeCellKey(row.schedule, row.key, t.key, l); });
  var texts = lv.map(function (l) { return feeRateText(d, row.schedule, row.key, t.key, l); });
  var changed = editing && lv.some(function (l) { return feeChanged(d, row.schedule, row.key, t.key, l); });
  var wrong = editing && keys.some(function (k) { return bad[k]; });
  var cls = 'fee-lc' + (changed ? ' chg' : '') + (wrong ? ' bad' : '');
  if (editing && fct.openCell === id) {
    return '<td class="' + cls + ' open"><div class="fee-trio">' + lv.map(function (l, k) {
      var old = feeOldRate(fct.data.card, d, row.schedule, row.key, t.key, l), c = feeChanged(d, row.schedule, row.key, t.key, l);
      return '<span class="fee-c' + (c ? ' chg' : '') + (bad[keys[k]] ? ' bad' : '') + '" data-feecellbox="' + esc(keys[k]) + '">'
        + '<label for="feeO' + k + '">' + esc(points[k]) + '</label>'
        + '<input id="feeO' + k + '" class="fee-in" inputmode="decimal" autocomplete="off" data-feecell="' + esc(keys[k]) + '"'
        + ' value="' + esc(texts[k] === undefined ? '' : feeShow(texts[k])) + '"' + (bad[keys[k]] ? ' aria-invalid="true"' : '') + '>'
        + (c ? '<s>' + esc(feeOldText(old)) + '</s>' : '') + '</span>';
    }).join('') + '</div></td>';
  }
  var show = function (x) { return x === undefined || x === '' ? '—' : feeShow(x); };
  var inner = '<span class="fee-big">' + esc(show(texts[ti])) + '</span>'
    + '<span class="fee-rng">' + esc(show(texts[0])) + ' – ' + esc(show(texts[texts.length - 1])) + '</span>';
  if (!editing) return '<td class="' + cls + '">' + inner + '</td>';
  return '<td class="' + cls + '"><button type="button" class="fee-lb" data-fee="open" data-cell="' + esc(id) + '"'
    + ' aria-label="' + esc(row.label + ', ' + feeTierLabel(t.min, t.max) + ': change its rates') + '">' + inner + '</button></td>';
}
function feeListHtml(d, editing, bad, probs) {
  var sources = fct.data.sources, points = fct.data.points;
  if (!(fct.source < sources.length)) fct.source = 0;
  var lv = points.map(function (p) { return sources[fct.source] + ' ' + p; });
  var cols = '<colgroup><col class="fee-lg">' + d.tiers.map(function () { return '<col>'; }).join('') + '</colgroup>';
  var head = '<thead><tr><th scope="col" class="l">Fee group</th>' + d.tiers.map(function (t, i) {
    var last = i === d.tiers.length - 1;
    return '<th scope="col"' + (bad['tier|' + t.key] ? ' class="bad"' : '') + ' data-feetierbox="' + esc(t.key) + '">'
      + '<span class="fee-lt" data-feetlabel="' + esc(t.key) + '">' + esc(feeTierLabel(t.min, t.max)) + '</span>'
      + (editing ? '<span class="fee-te">' + (last ? 'and up' : 'up to $' + feeEdgeInputHtml(t, i) + 'm') + '</span>'
          + '<span class="fee-tacts"><button type="button" class="cat-link" data-fee="split" data-i="' + i + '">Split</button>'
          + (last ? '' : '<button type="button" class="cat-link" data-fee="merge" data-i="' + i + '" title="Join this tier and the next into one">Merge</button>')
          + '</span>' : '')
      + '</th>';
  }).join('') + '</tr></thead>';
  var body = feeRowsOf(d, fct.data.schedules).map(function (row) {
    var id = feeRowId(row), stat = editing ? feeRowStat(d, row, probs) : { cls: '' };
    return '<tr data-feecard="' + esc(id) + '"' + (stat.cls ? ' class="' + stat.cls + '"' : '') + '><th scope="row" class="l">'
      + '<span class="fee-sch">' + esc(row.schedule) + '</span>' + feeRowNameHtml(d, row, editing, bad)
      + '<span class="fee-gline"><small class="fee-gnote" data-feegroupnote="' + esc(id) + '">' + esc(feeGroupNote(d, row)) + '</small>'
      + (editing && row.key ? feeRemoveHtml(d, row) : '') + '</span></th>'
      + d.tiers.map(function (t) { return feeListCellHtml(d, row, t, lv, editing, bad); }).join('') + '</tr>';
  }).join('');
  return feePasteMsgHtml(d, null)
    + '<div class="fee-listwrap"><table class="fee-list' + (editing ? ' editing' : '') + '">' + cols + head + '<tbody>' + body + '</tbody></table></div>'
    + (editing ? '<div class="fee-listadd"><h4>A new fee group</h4>' + feeAddHtml(d) + '</div>' : '');
}
function feeHistoryHtml() {
  var h = fct.history;
  if (h == null) return '<p class="repo-loading">' + (fct.historyBusy ? 'Reading…' : '') + '</p>';
  return '<ol class="fund-hist">' + h.map(function (v) {
    var lines = v.changes || [];
    return '<li><div class="fund-hist-h"><b>v' + v.revision + '</b> <span class="act">' + esc(FEE_ACTION_WORDS[v.action] || v.action) + '</span>'
      + (v.current ? ' <span class="now">in force</span>' : '')
      + (!v.current ? '<button type="button" class="cat-link" data-fee="askrevert" data-rev="' + v.revision + '"'
          + (fct.saving || fct.draft ? ' disabled' : '') + ' aria-label="Restore version ' + v.revision + '">Restore v' + v.revision + '</button>' : '')
      + '</div>'
      + (lines.length ? '<ul class="rev-changes fee-hl">' + lines.slice(0, 8).map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('')
          + (lines.length > 8 ? '<li class="mut">and ' + (lines.length - 8) + ' more</li>' : '') + '</ul>' : '')
      + (v.note ? '<div class="fund-hist-n">“' + esc(v.note) + '”</div>' : '')
      + '<div class="fund-hist-by">' + esc(v.actor === 'seed' ? 'loaded from the fee card file' : (v.actor || 'unknown')) + ' · ' + esc(shortDateTime(v.at)) + '</div></li>';
  }).join('') + '</ol>';
}
var FEE_ACTION_WORDS = { seeded: 'loaded', updated: 'edited', imported: 'imported', reverted: 'an earlier version put back' };

function feeReviewHtml() {
  if (!fct.review) return '';
  var restoring = fct.review.revert !== undefined;
  var lines = restoring ? [] : feeChanges(fct.data.card, fct.draft, feeCtx()).lines;
  return '<div class="imp-scrim" data-fee="unreview"></div>'
    + '<div class="imp-dlg fee-review" role="dialog" aria-modal="true" aria-labelledby="feeReviewTitle">'
    + '<button type="button" class="dlg-close" data-fee="unreview" aria-label="Close">×</button>'
    + '<h3 id="feeReviewTitle">' + (restoring ? 'Restore version ' + fct.review.revert : 'Review the change to the fee card') + '</h3>'
    + (restoring
        ? '<p class="imp-lede">Version ' + fct.review.revert + '’s card is put back as a new version. Nothing is rewound: the versions since stay on the record.</p>'
        : '<p class="imp-lede">This becomes version ' + (fct.data.revision + 1) + '. Proposals being priced use it from their next calculation; a proposal already delivered keeps the card it was priced with.</p>'
          + '<ul class="rev-changes imp-lines">' + lines.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>')
    + '<label class="prd-note-l" for="feeNote">Note <small>required: every change to the fee card says why</small></label>'
    + '<input id="feeNote" class="prd-note" type="text" maxlength="' + fct.data.noteMax + '" autocomplete="off" value="' + esc(fct.note) + '" placeholder="For example: 2027 pricing round, approved 14 Oct">'
    + (fct.error ? '<p class="md-err" role="alert">' + esc(fct.error) + '</p>' : '')
    + '<div class="imp-acts">'
    + (fct.stale ? '<button type="button" class="btn" data-fee="reload">Reload the card</button>' : '')
    + '<button type="button" class="btn btn-primary" id="feeSaveGo" data-fee="' + (restoring ? 'revert' : 'save') + '"'
    + (fct.note.trim() && !fct.saving && !fct.stale ? '' : ' disabled') + '>'
    + (fct.saving ? 'Saving…' : restoring ? 'Restore version ' + fct.review.revert : 'Save the card') + '</button>'
    + '<button type="button" class="btn" data-fee="unreview"' + (fct.saving ? ' disabled' : '') + '>Back</button>'
    + '</div></div>';
}

function feesViewHtml() {
  if (!fct.data) {
    return '<div class="ucap-b"><p class="repo-loading">' + (fct.error ? esc(fct.error) : 'Loading the fee card…') + '</p></div>';
  }
  var d = feeDraftNow(), editing = !!fct.draft;
  var probs = editing ? feeProblems(d, feeCtx()) : [];
  var bad = {};
  probs.forEach(function (p) { if (p.key) bad[p.key] = true; if (p.also) bad[p.also] = true; });
  var shown = editing && (fct.touched ? probs : probs.filter(function (p) { return p.field !== 'rates' || !/has no rate/.test(p.message); }));
  return '<div class="ucap-b fee-b">'
    + '<section class="ucap-main" aria-labelledby="feeTitle">'
    + '<div class="fee-h"><h3 id="feeTitle">Fees</h3>' + feeStampHtml() + '</div>'
    + '<p class="ucap-lede">Every proposal that includes fees is priced from this card: CASP charges every product one blended rate, '
    + 'RDR charges each product by its fee group, and each has six levels - Management and PMG, at Floor, Target and Ceiling. '
    + 'A change applies to proposals being built at once; a delivered proposal keeps its workbook, and the register records the version that priced it.</p>'
    + (fct.flash ? '<p class="prd-flash" role="status">' + esc(fct.flash) + '</p>' : '')
    + feeToolsHtml(editing)
    + '<ul class="fund-msgs" id="feeProblems">' + (shown || []).slice(0, 8).map(function (p) { return '<li>' + esc(p.message) + '</li>'; }).join('')
    + ((shown || []).length > 8 ? '<li>and ' + (shown.length - 8) + ' more</li>' : '') + '</ul>'
    + (fct.layout === 'list' ? feeListHtml(d, editing, bad, probs) : feeTierStripHtml(d, editing, bad) + feeCardsHtml(d, editing, bad, probs))
    + '</section>'
    + '<aside class="ucap-side fee-side" aria-label="The card’s files and history">'
    + '<div class="fee-files"><button type="button" class="btn" data-fee="import"' + (editing ? ' disabled' : '') + '>Import a file</button>'
    + '<a class="btn arc-export" href="' + esc(window.API_BASE + '/scenario/repository/fees.csv') + '" download>Download the card</a></div>'
    + '<h4>History</h4>' + feeHistoryHtml()
    + '</aside>'
    + feeReviewHtml()
    + '</div>';
}
function feeStatusText(d) {
  if (!fct.draft) return fct.flash ? '' : '';
  var probs = feeProblems(d, feeCtx()), ch = feeChanges(fct.data.card, d, feeCtx());
  var bits = [];
  if (ch.rates) bits.push(ch.rates + ' rate' + (ch.rates === 1 ? '' : 's') + ' changed');
  if (ch.structure) bits.push(ch.structure + ' change' + (ch.structure === 1 ? '' : 's') + ' to the groups or tiers');
  if (probs.length) bits.push(probs.length + ' problem' + (probs.length === 1 ? '' : 's'));
  return bits.join(' · ') || 'No changes yet';
}
function feesFooterHtml() {
  var d = fct.data ? feeDraftNow() : null;
  var ready = !!(fct.draft && d && !feeProblems(d, feeCtx()).length && feeChanges(fct.data.card, d, feeCtx()).lines.length);
  return '<div class="repo-f fee-f"' + (fct.review ? ' inert' : '') + '>'
    + '<span class="ovl-pend' + (fct.draft && d && feeProblems(d, feeCtx()).length ? ' bad' : '') + '" id="feePending" role="status">' + esc(d ? feeStatusText(d) : '') + '</span>'
    + '<span class="spacer"></span>'
    + (fct.error && !fct.review ? '<span class="md-err" role="alert">' + esc(fct.error) + '</span>' : '')
    + (fct.draft ? '<button type="button" class="btn" data-fee="discard"' + (fct.saving ? ' disabled' : '') + '>Discard changes</button>' : '')
    + (fct.draft ? '<button type="button" class="btn btn-primary" id="feeReview" data-fee="review"' + (ready && !fct.saving ? '' : ' disabled') + '>Review and save</button>' : '')
    + '</div>';
}
/* typing in a rate, a name or an edge: the marks, the cards' counts, the
   tiers' labels, the problems and the footer follow without the boxes
   being redrawn */
function feeUpdate() {
  if (!fct.draft) return;
  var d = fct.draft, probs = feeProblems(d, feeCtx()), bad = {};
  probs.forEach(function (p) { if (p.key) bad[p.key] = true; if (p.also) bad[p.also] = true; });
  document.querySelectorAll('#repoDialog [data-feecellbox]').forEach(function (td) {
    /* a card's cell, or one of the three in the price list's open figure */
    var key = td.dataset.feecellbox, parts = key.split('|');
    var schedule = parts[0], level = parts[parts.length - 1], tierKey = parts[parts.length - 2];
    var rowKey = parts.slice(1, parts.length - 2).join('|');
    var old = feeOldRate(fct.data.card, d, schedule, rowKey, tierKey, level);
    var changed = feeCellMoved(old, feeRateText(d, schedule, rowKey, tierKey, level));
    td.classList.toggle('chg', changed);
    td.classList.toggle('bad', !!bad[key]);
    var input = td.querySelector('input');
    if (input) { if (bad[key]) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid'); }
    var s = td.querySelector('s');
    if (changed && !s) td.insertAdjacentHTML('beforeend', '<s>' + esc(feeOldText(old)) + '</s>');
    if (!changed && s) s.remove();
    if (changed && s) s.textContent = feeOldText(old);
  });
  var shown = fct.touched ? probs : probs.filter(function (p) { return p.field !== 'rates' || !/has no rate/.test(p.message); });
  var list = document.getElementById('feeProblems');
  if (list) list.innerHTML = shown.slice(0, 8).map(function (p) { return '<li>' + esc(p.message) + '</li>'; }).join('')
    + (shown.length > 8 ? '<li>and ' + (shown.length - 8) + ' more</li>' : '');
  document.querySelectorAll('#repoDialog [data-feegroupbox]').forEach(function (box) {
    box.classList.toggle('bad', !!bad['group|' + box.dataset.feegroupbox]);
  });
  document.querySelectorAll('#repoDialog [data-feetierbox]').forEach(function (box) {
    box.classList.toggle('bad', !!bad['tier|' + box.dataset.feetierbox]);
  });
  d.tiers.forEach(function (t) {
    document.querySelectorAll('#repoDialog [data-feetlabel="' + String(t.key).replace(/["\\]/g, '\\$&') + '"]').forEach(function (n) {
      n.textContent = feeTierLabel(t.min, t.max);
    });
  });
  var rows = {};
  feeRowsOf(d, fct.data.schedules).forEach(function (r) { rows[feeRowId(r)] = r; });
  document.querySelectorAll('#repoDialog [data-feecard]').forEach(function (box) {
    var row = rows[box.dataset.feecard]; if (!row) return;
    var stat = feeRowStat(d, row, probs);
    box.classList.toggle('chg', stat.cls === 'chg');
    box.classList.toggle('bad', stat.cls === 'bad');
    var said = box.querySelector('[data-feecardstat]'); if (said) said.textContent = stat.text;
    var note = box.querySelector('[data-feegroupnote]'); if (note) note.textContent = feeGroupNote(d, row);
  });
  var foot = document.querySelector('.dialog.repo > .repo-f');
  if (foot) foot.outerHTML = feesFooterHtml();
}

async function feePost(method, path, body, said) {
  fct.saving = true; fct.error = null; fct.stale = false; render();
  try {
    var r = await api(method, path, body);
    if (!r) return false;
    if (!r.ok) { fct.error = r.body.error || ('Could not save (' + r.status + ')'); fct.stale = r.status === 409; return false; }
    fct.data = r.body.fees; fct.draft = null; fct.review = null; fct.note = ''; fct.touched = false;
    fct.flash = said(r.body.saved);
    loadFeeHistory(); feeRefetchSchema();
    await prdRefreshData();
    return true;
  } catch (err) { fct.error = err.message; return false; }
  finally { fct.saving = false; render(); }
}
function feeSave() {
  var payload = feePayload(fct.draft, fct.data.schedules, fct.data.levels);
  return feePost('PUT', '/scenario/repository/fees',
    { card: payload.card, renames: payload.renames, note: fct.note, base: fct.data.revision },
    function (saved) {
      return 'Saved as version ' + saved.revision + (saved.productsMoved
        ? ' · ' + saved.productsMoved + ' product' + (saved.productsMoved === 1 ? '' : 's') + ' moved with the renamed group' : '');
    });
}
function feeRevert(revision) {
  return feePost('POST', '/scenario/repository/fees/revert', { revision: revision, note: fct.note, base: fct.data.revision },
    function (saved) { return 'Version ' + revision + ' put back as version ' + saved.revision; });
}

/* the draft's own copy of the card, begun by Edit the card or by a paste */
function feeBegin() {
  fct.draft = feeDraftFrom(fct.data.card, fct.data.levels); fct.flash = ''; fct.error = null; fct.touched = false;
  fct.pasted = null; fct.pasteError = null; fct.pasteAt = null;
}
/* a block pasted into a box: into that box's row of the card */
function feePasteInto(cellKey, text) {
  var d = fct.draft; if (!d) return;
  var parts = cellKey.split('|'), schedule = parts[0], level = parts[parts.length - 1], tierKey = parts[parts.length - 2];
  var rowKey = parts.slice(1, parts.length - 2).join('|'), id = schedule + '|' + rowKey;
  var row = feeRowsOf(d, fct.data.schedules).filter(function (r) { return feeRowId(r) === id; })[0];
  var at = { tier: d.tiers.map(function (t) { return t.key; }).indexOf(tierKey), level: fct.data.levels.indexOf(level) };
  fct.pasteAt = null; fct.pasted = null; fct.pasteError = null;
  var block = feeReadBlock(text), before = feeClone(d), done = block.error ? block
    : feePasteBlock(d, schedule, rowKey, fct.data.levels, block.cells, at);
  if (done.error) fct.pasteError = { id: id, text: done.error };
  else {
    fct.pasted = { id: id, undo: before,
                   text: 'Pasted ' + done.count + ' rate' + (done.count === 1 ? '' : 's') + ' into ' + (row ? row.label : schedule)
                     + (done.changed ? ': ' + done.changed + ' changed.' : ': the same as before.') };
  }
  render(); prdFocus(feeCellSel(cellKey));
}

function feeClick(el) {
  var act = el.dataset.fee; if (act === undefined) return false;
  if (act === 'layout') {
    fct.layout = el.dataset.to === 'list' ? 'list' : 'cards'; fct.openCell = null; fct.pasteAt = null;
    try { window.localStorage.setItem(FEE_LAYOUT_KEY, fct.layout); } catch (e) { /* private window */ }
    render(); return true;
  }
  if (act === 'source') { fct.source = parseInt(el.dataset.i, 10) || 0; fct.openCell = null; render(); return true; }
  if (act === 'edit') { feeBegin(); render(); prdFocus('.fee-in, .fee-lb'); return true; }
  if (act === 'pastehere') {
    /* the clipboard is not the page's to read: the card's first box takes
       the focus, and the paste that follows lands there */
    if (!fct.draft) feeBegin();
    fct.pasteAt = el.dataset.row; fct.pasted = null; fct.pasteError = null;
    render();
    var at = String(el.dataset.row).split('|');
    prdFocus(feeCellSel(feeCellKey(at[0], at.slice(1).join('|'), fct.draft.tiers[0].key, fct.data.levels[0])));
    return true;
  }
  if (act === 'discard') {
    fct.draft = null; fct.error = null; fct.stale = false; fct.touched = false;
    fct.openCell = null; fct.tiersOpen = false; fct.pasteAt = null; fct.pasted = null; fct.pasteError = null;
    render(); return true;
  }
  if (act === 'review') {
    fct.touched = true;
    if (feeProblems(fct.draft, feeCtx()).length) { render(); return true; }
    fct.review = 'save'; fct.error = null; render(); prdFocus('#feeNote'); return true;
  }
  if (act === 'askrevert') { fct.review = { revert: parseInt(el.dataset.rev, 10) }; fct.error = null; render(); prdFocus('#feeNote'); return true; }
  if (act === 'unreview') { if (!fct.saving) { fct.review = null; fct.error = null; render(); } return true; }
  if (act === 'save') { feeSave(); return true; }
  if (act === 'revert') { feeRevert(fct.review.revert); return true; }
  if (act === 'reload') { fct.review = null; fct.draft = null; fct.stale = false; fct.error = null; loadFeeCard(); return true; }
  if (act === 'import') { impOpen('fees'); return true; }
  if (!fct.draft) return true;
  var d = fct.draft, i = el.dataset.i != null ? parseInt(el.dataset.i, 10) : null;
  if (act === 'open') { fct.openCell = el.dataset.cell; render(); prdFocus('#feeO' + feeTargetIdx()); return true; }
  if (act === 'unpaste') { if (fct.pasted) { fct.draft = fct.pasted.undo; fct.pasted = null; render(); } return true; }
  if (act === 'tiers') { fct.tiersOpen = !fct.tiersOpen; render(); if (fct.tiersOpen) prdFocus('.fee-tpanel .fee-edge'); return true; }
  if (act === 'split') { if (feeSplitTier(d, i)) { fct.openCell = null; render(); } return true; }
  if (act === 'merge') { if (feeMergeTier(d, i)) { fct.openCell = null; render(); } return true; }
  if (act === 'rmgroup') {
    var g = d.feeGroups.filter(function (x) { return x.key === el.dataset.key; })[0];
    if (g && !(g.from && feeUsage(g.from))) {
      feeRemoveGroup(d, g.key);
      fct.openCell = null;
      render();
    }
    return true;
  }
  if (act === 'addgroup') {
    var name = feeName(fct.addName);
    if (!name) { prdFocus('#feeAddName'); return true; }
    var key = feeAddGroup(d, name, fct.addLike || null, fct.data.schedules, fct.data.levels);
    fct.addName = '';
    var grouped = fct.data.schedules.filter(function (s) { return s.byGroup; })[0];
    if (grouped && fct.layout === 'cards') {
      /* its card waits for a paste, the first box ready */
      fct.pasteAt = grouped.id + '|' + key; fct.pasted = null; fct.pasteError = null;
      render(); prdFocus(feeCellSel(feeCellKey(grouped.id, key, d.tiers[0].key, fct.data.levels[0])));
    } else render();
    return true;
  }
  return true;
}

/* ---- the product form, the import dialog and the Fees tab: their keys and
   their typing (D165, D166). Registered before the console's own key handler,
   which is a capture handler too, so a dialog of theirs hears Escape first. */
document.addEventListener('keydown', function (e) {
  if (!repo.open) return;
  if (e.key !== 'Escape' && e.key !== 'Enter') return;
  if (e.key === 'Enter') {
    /* Enter in the product form's boxes saves, as the sleeve name's does */
    var t = e.target;
    if (t && t.dataset && t.dataset.prdf !== undefined && t.tagName === 'INPUT' && prd.mode) {
      e.preventDefault(); e.stopImmediatePropagation();
      var save = document.getElementById('prdSave'); if (save && !save.disabled) prdSave();
      return;
    }
    if (t && t.id === 'feeAddName' && fct.draft) {
      e.preventDefault(); e.stopImmediatePropagation();
      feeClick({ dataset: { fee: 'addgroup' } }); return;
    }
    /* Enter in the price list's open figure closes it */
    if (t && t.dataset && t.dataset.feecell !== undefined && repo.view === 'fees' && fct.openCell) {
      e.preventDefault(); e.stopImmediatePropagation();
      var shut = fct.openCell; fct.openCell = null; render();
      prdFocus('[data-fee="open"][data-cell="' + shut.replace(/["\\]/g, '\\$&') + '"]'); return;
    }
    return;
  }
  if (imp) {
    e.preventDefault(); e.stopImmediatePropagation();
    if (!imp.busy) impClose();
    return;
  }
  if (repo.view === 'fees' && fct.review) {
    e.preventDefault(); e.stopImmediatePropagation();
    if (!fct.saving) { fct.review = null; fct.error = null; render(); prdFocus('#feeReview'); }
    return;
  }
  if (repo.view === 'catalogue' && prd.confirm) {
    e.preventDefault(); e.stopImmediatePropagation();
    prd.confirm = null; render(); return;
  }
  if (repo.view === 'catalogue' && cat.bulk) {
    e.preventDefault(); e.stopImmediatePropagation();
    if (!cat.bulk.saving) { cat.bulk = null; render(); prdFocus('[data-catbulk]'); }
    return;
  }
  if (repo.view === 'catalogue' && prd.mode) {
    e.preventDefault(); e.stopImmediatePropagation();
    /* a form with changes in it is not thrown away by a key */
    if (prdDirty()) { prd.leaving = true; render(); prdFocus('#prdSave'); return; }
    prdCancel(); return;
  }
  if (repo.view === 'fees' && fct.openCell) {
    e.preventDefault(); e.stopImmediatePropagation();
    var was = fct.openCell; fct.openCell = null; render();
    prdFocus('[data-fee="open"][data-cell="' + was.replace(/["\\]/g, '\\$&') + '"]'); return;
  }
  if (repo.view === 'fees' && fct.draft && feeDirty()) {
    /* nor is a card with changes in it */
    e.preventDefault(); e.stopImmediatePropagation();
    fct.flash = 'Save or discard the changes to the card first.'; render();
  }
}, true);

document.addEventListener('input', function (e) {
  if (!repo.open) return;
  var el = e.target;
  if (el.id === 'impNote' && imp) {
    imp.note = el.value;
    var go = document.querySelector('#repoDialog [data-imp="apply"]'); if (go) go.disabled = !impCanApply();
    return;
  }
  if (el.id === 'prdNote') { prd.note = el.value; return; }
  if (el.dataset && el.dataset.prdf !== undefined && prd.draft) {
    /* a list's choice is its change's (below) */
    if (el.tagName === 'SELECT') return;
    var key = el.dataset.prdf;
    /* a tick is Yes when ticked (D224) */
    prdSetDraft(key, el.type === 'checkbox' ? (el.checked ? 'Yes' : '') : el.value);
    if (el.type === 'checkbox') prd.shown[key] = true;
    if (prd.serverError && prd.serverError.field === key) prd.serverError = null;
    prd.leaving = false;
    if (key === 'productId') prd.idTyped = el.value.trim() !== '';
    if (key === 'name' && prd.mode === 'new' && !prd.idTyped) {
      prd.draft.productId = prdSlug(el.value);
      var idBox = document.getElementById('prdF-productId'); if (idBox) idBox.value = prd.draft.productId;
    }
    prdUpdate(); return;
  }
  if (el.id === 'feeNote') {
    fct.note = el.value;
    var go2 = document.getElementById('feeSaveGo'); if (go2) go2.disabled = !(fct.note.trim() && !fct.saving && !fct.stale);
    return;
  }
  if (el.id === 'feeAddName') { fct.addName = el.value; return; }
  if (!fct.draft) return;
  if (el.dataset && el.dataset.feecell !== undefined) {
    var parts = el.dataset.feecell.split('|');
    var schedule = parts[0], level = parts[parts.length - 1], tierKey = parts[parts.length - 2];
    var rowKey = parts.slice(1, parts.length - 2).join('|');
    var rows = fct.draft.rates[schedule] = fct.draft.rates[schedule] || {};
    var tiers = rows[rowKey] = rows[rowKey] || {};
    var levels = tiers[tierKey] = tiers[tierKey] || {};
    levels[level] = el.value.trim();
    fct.flash = '';
    if (fct.pasted || fct.pasteError || fct.pasteAt) {
      /* typing after a paste: its word, and its undo, go */
      fct.pasted = null; fct.pasteError = null; fct.pasteAt = null;
      document.querySelectorAll('#repoDialog .fee-pmsg').forEach(function (n) { n.remove(); });
    }
    feeUpdate(); return;
  }
  if (el.dataset && el.dataset.feegroup !== undefined) {
    var g = fct.draft.feeGroups.filter(function (x) { return x.key === el.dataset.feegroup; })[0];
    if (g) {
      g.name = el.value;
      /* the group's name in the lists that offer it, without a redraw */
      document.querySelectorAll('#feeAddLike option[value="' + g.key.replace(/"/g, '\\"') + '"]').forEach(function (o) { o.textContent = feeName(g.name) || 'new group'; });
      feeUpdate();
    }
    return;
  }
  if (el.dataset && el.dataset.feeedge !== undefined) {
    var i = parseInt(el.dataset.feeedge, 10), m = feeNum(el.value);
    fct.draft.tiers[i].maxText = el.value;
    feeSetEdge(fct.draft, i, m === null || isNaN(m) ? NaN : Math.round(m * 1e6 * 100) / 100);
    feeUpdate(); return;
  }
});

document.addEventListener('change', function (e) {
  if (!repo.open) return;
  var el = e.target;
  if (el.id === 'impFile' && imp && el.files && el.files[0]) { impChoose(el.files[0]); return; }
  if (el.dataset && el.dataset.impwd !== undefined && imp) {
    var id = el.dataset.impwd;
    imp.withdraw = imp.withdraw.filter(function (x) { return x !== id; });
    if (el.checked) imp.withdraw.push(id);
    var go = document.querySelector('#repoDialog [data-imp="apply"]'); if (go) go.disabled = !impCanApply();
    return;
  }
  if (el.id === 'prdCopyOf' && prd.mode === 'new') { prdUseCopy(el.value); render(); prdFocus('#prdF-name'); return; }
  if (el.dataset && el.dataset.prdf !== undefined && prd.draft && el.tagName === 'SELECT') {
    var picked = el.dataset.prdf;
    prdSetDraft(picked, el.value);
    prd.shown[picked] = true;
    if (prd.serverError && prd.serverError.field === picked) prd.serverError = null;
    prd.leaving = false;
    /* the card's template comes with the vehicle (D207, D218): an SMA's
       rows are a mandate code each, a Mutual Fund's classes have letters */
    if (picked === 'vehicle') {
      /* and the fee group goes with it (D263): an SMA's mandates each
         name one, anything else has the one */
      if (prdIsSma(prd.draft)) prdKeep(function () { prdSplitClasses(prd.draft); });
      else prdJoinFeeGroups(prd.draft);
      render(); prdFocus('#prdF-vehicle'); return;
    }
    /* a listing given to another class stands with that class's (D218) */
    var moved = /^listing(\d+)cls$/.exec(picked);
    if (moved) {
      var l = prd.draft.listings[+moved[1]];
      prdKeep(function () { prdNormalise(prd.draft); });
      render(); prdFocus('#prdF-listing' + prd.draft.listings.indexOf(l) + 'cls'); return;
    }
    prdUpdate(); return;
  }
  if (el.id === 'feeAddLike') { fct.addLike = el.value; return; }
});

/* a block copied in Excel, pasted into a box of the Fees tab: the whole of
   the box's row when it is the card's shape, else from the box on. One
   figure pastes into the box as typed. */
document.addEventListener('paste', function (e) {
  if (!repo.open || repo.view !== 'fees' || !fct.draft) return;
  var el = e.target;
  if (!el || !el.dataset || el.dataset.feecell === undefined) return;
  var text = e.clipboardData ? e.clipboardData.getData('text/plain') : '';
  if (!/[\t\n]/.test(String(text).replace(/\r/g, '\n').trim())) return;
  e.preventDefault();
  feePasteInto(el.dataset.feecell, text);
});

/* a block copied in Excel, pasted into a grid of the PM Minimums tab (D200) */
document.addEventListener('paste', function (e) {
  if (!repo.open || repo.view !== 'minimums') return;
  var el = e.target;
  if (!el || !el.dataset || el.dataset.pmmv === undefined) return;
  var text = e.clipboardData ? e.clipboardData.getData('text/plain') : '';
  if (!/[\t\n]/.test(String(text).replace(/\r/g, '\n').trim())) return;
  e.preventDefault();
  pmmPasteInto(el.dataset.pmmv, text);
});

/* a field's problem shows once it has been left, not while it is first typed */
document.addEventListener('focusout', function (e) {
  if (!repo.open || !prd.draft) return;
  var el = e.target;
  if (el && el.dataset && el.dataset.prdf !== undefined) {
    prd.shown[el.dataset.prdf] = true;
    /* and its class's own problem: the same class twice, say (D218) */
    var cls = /^(class\d+)/.exec(el.dataset.prdf);
    if (cls) prd.shown[cls[1]] = true;
    prdUpdate();
  }
});

/* ---- events ------------------------------------------------------------- */
document.addEventListener('click', function (e) {
  var t = e.target.closest ? e.target.closest('#repolink, #catlink') : null;
  if (t) { e.preventDefault(); openRepository(t, t.id.indexOf('cat') !== -1 ? 'catalogue' : 'sleeves'); return; }
  /* the landing strip (D106). Real anchors carrying the same hashes the
     console already answers to, so a middle click opens a second tab and a
     copied link works - the handler only saves the round trip. */
  var go = e.target.closest ? e.target.closest('[data-repoopen]') : null;
  if (go) {
    e.preventDefault();
    var view = go.dataset.repoopen;
    openRepository(go, view === 'repository' ? 'sleeves' : view);
    return;
  }
  var host = document.getElementById('repoDialog');
  if (!host || !repo.open || !host.contains(e.target)) return;
  var el = e.target.closest ? e.target.closest(
    '[data-repoclose],[data-reposcrim],[data-repoview],[data-repogo],[data-rnopen],[data-repovariant],'
    + '[data-qstgo],[data-qstnew],[data-qstedit],[data-qsttoggle],[data-qstback],[data-qstsave],[data-qstremove],[data-qstunask],'
    + '[data-qstremoveyes],[data-qstrestore],[data-qstadd],[data-qstrm],[data-qstmv],'
    + '[data-ntcnew],[data-ntcedit],[data-ntctoggle],[data-ntcfilter],[data-ntcback],[data-ntcsave],[data-ntcremove],[data-ntcunask],'
    + '[data-ntcremoveyes],[data-ntcrestore],[data-ntcadd],[data-ntcrm],[data-pmm],[data-aor],[data-aormove],[data-aoc],[data-aosub],[data-pbm],'
    + '[data-svmode],[data-svtile],[data-svcard],[data-svcrumb],[data-svedit],[data-svcancel],[data-svrow],[data-svclose],[data-svprod],[data-svprodclose],[data-svprodcat],'
    + '[data-svsort],[data-svcompare],[data-svcmpclose],[data-svclearticks],[data-svexport],[data-svshare],[data-svsplit],[data-svunshare],[data-svopen],'
    + '[data-svkeptopen],[data-svkeptdrop],[data-svreload],[data-svrenameall],[data-svrenamego],[data-svrenamecancel],[data-repomenukeep],[data-reporemoveyes],[data-svoffer],[data-svaccess],[data-exportlock],'
    + '[data-reponew],[data-repoadd],[data-reporm],[data-repomove],[data-svmove],[data-svorder],[data-repopick],[data-repochoose],[data-reposave],'
    + '[data-ncstart],[data-nccat],[data-ncsrc],[data-nckeepmine],[data-ncreplace],[data-ncadd],[data-ncspread],[data-nccreate],[data-nccancel],'
    + '[data-ncdlgclose],[data-ncdlgscrim],[data-ncusename],[data-ncdscope],[data-ncdclear],[data-ncdsort],[data-ncdrow],[data-ncdadd],'
    + '[data-nemode],[data-negcell],[data-negcol],[data-negrow],[data-nealloc],[data-neexra],[data-neentity],[data-negridreset],[data-negridundo],[data-repoappliesall],[data-neclashall],[data-newhich],[data-necreate],[data-necancel],'
    + '[data-repodelete],[data-repocanceldelete],[data-repokeep],[data-repodiscard],'
    + '[data-repokeptrestore],[data-repokeptdrop],'
    + '[data-catcols],[data-catshowall],[data-catdensity],[data-catclearall],[data-catsort],[data-catcsv],'
    + '[data-catpin],[data-catunpin],[data-catclearpins],[data-catcompare],[data-catdetailclose],[data-catpinall],[data-catbulk],[data-catbulkgo],[data-catbulkno],'
    + '[data-acomove],[data-acocat],[data-acodiscard],[data-acosave],[data-typmove],[data-typrm],[data-typback],[data-typadd],[data-typren],[data-typrengo],[data-typrencancel],[data-typdiscard],[data-typsave],'
    + '[data-catrow],[data-catopen],[data-catorphans],[data-catgroup],[data-catfold],[data-catfoldall],[data-catlst],[data-catmore],[data-catfilt],[data-catfclear],'
    + '[data-repocopy],[data-reporemove],[data-repoedition],[data-reporuleadd],[data-reporulerm],'
    + '[data-repohistory],[data-reporev],[data-reporevert],'
    + '[data-arcsort],[data-arcrow],[data-arcclear],[data-arcclearsel],[data-arcrestore],[data-arcrestoresel],[data-arcdetailclose],'
    + '[data-acttoggle],[data-actclear],[data-actseed],[data-actmore],[data-actview],[data-actsleeve],[data-actrestore],[data-actrange],'
    + '[data-regrow],[data-regclear],[data-regmore],[data-regpic],[data-regdetailclose],[data-regtolib],'
    + '[data-regview],[data-regfilters],[data-reguid],'
    + '[data-fundadd],[data-fundrm],[data-fundsave],[data-funddiscard],[data-fundown],[data-funddrop],[data-fundrestore],'
    + '[data-ovl],[data-prd],[data-fee],[data-imp],[data-actopen]') : null;
  if (!el) {
    /* a click anywhere else closes an open picker, chip menu or context menu */
    if (repo.picker && !e.target.closest('.repo-menu, #repoSearch')) closePicker();
    if (cat.openChip && !e.target.closest('.cat-chipwrap, .cat-fpop')) { cat.openChip = null; render(); }
    if (repo.menu && !e.target.closest('.repo-ctx')) { repo.menu = null; render(); }
    /* a click on the table's empty space, or anywhere outside the panel, closes the panel -
       never an open form, which closes by its own Cancel (D165) */
    if (cat.detail && repo.view === 'catalogue' && !prd.mode && !imp && !e.target.closest('.cat-detail, .prd-sizer, .imp-dlg, .cat-fpop')) { cat.detail = null; prd.confirm = null; prd.flash = ''; render(); }
    return;
  }
  var ds = el.dataset;
  /* a column's menu shuts at a click on anything but itself and its funnel (D301) */
  if (catFiltOpenKey() && ds.catfilt === undefined && !el.closest('.cat-fpop')) { cat.openChip = null; cat.filtFind = ''; }
  /* only the close button closes it: a click beside the dialog does nothing */
  if (ds.reposcrim !== undefined) return;
  if (ds.repoclose !== undefined) { if (!repo.saving) closeRepository(false); return; }
  /* the header's menus (D212): a menu's own button only opens it */
  if (ds.rnopen !== undefined) {
    var g = el.closest('.rn-grp'), opening = g && !g.classList.contains('open');
    document.querySelectorAll('.rn-grp.open').forEach(function (x) { x.classList.remove('open'); });
    if (g && opening) {
      g.classList.remove('shut'); repo.navShut = null; g.classList.add('open');
      /* from the keyboard, straight onto the first item */
      if (e.detail === 0) { var first = g.querySelector('.rn-item'); if (first) first.focus(); }
    }
    return;
  }
  if (ds.repoview !== undefined || ds.repogo !== undefined) {
    var grp = el.closest('.rn-grp');
    repo.navShut = grp && grp.dataset.rngrp ? grp.dataset.rngrp : null;
    if (ds.repogo !== undefined) { var go = ds.repogo.split('|'); repoGo(go[0], go[1]); }
    else switchView(ds.repoview);
    return;
  }
  if (fundClick(ds)) return;
  if (acoClick(ds)) return;
  if (typClick(ds)) return;
  if (qstClick(ds)) return;
  if (ntcClick(ds)) return;
  /* the PM Minimums tab (D200) */
  if (pmmClick(ds)) return;
  /* the Account Opening tab (D203) */
  if (aorClick(ds)) return;
  if (aocClick(ds)) return;
  if (pbmClick(ds)) return;
  if (ovlClick(el)) return;
  if (impClick(el)) return;
  if (prdClick(el)) return;
  if (feeClick(el)) return;
  if (ds.actopen !== undefined) { actOpen(ds.actopen, ds.actid); return; }
  /* the Sleeves view (D156): every move that leaves the open sleeve goes
     through goTo, so an unsaved draft asks first in either view */
  if (ds.svmode !== undefined) { svSwitchMode(ds.svmode); return; }
  if (ds.repovariant !== undefined) {
    sv.focus = '[data-repovariant="' + ds.repovariant.replace(/"/g, '\\"') + '"]';
    goTo({ variant: ds.repovariant, sv: { level: sv.level === 2 ? 1 : sv.level } }); return;
  }
  if (ds.svtile !== undefined) { sv.focus = '#svCatTitle'; goTo({ category: ds.svtile, sv: { level: 1 } }); return; }
  if (ds.svcard !== undefined) { svOpen(parseInt(ds.svcard, 10)); return; }
  if (ds.svcrumb !== undefined) {
    var lvl = parseInt(ds.svcrumb, 10);
    sv.focus = lvl === 0 ? '.sv-tile' : '#svCatTitle';
    goTo({ sv: { level: lvl } }); return;
  }
  if (ds.svedit !== undefined) { svEdit(); return; }
  /* a product's card over the sleeve (D233) */
  if (ds.svprod !== undefined) { sv.returnProd = sv.product ? sv.returnProd : el; sv.product = ds.svprod; sv.focus = '#svProdT'; render(); return; }
  if (ds.svprodclose !== undefined) { svProdClose(); return; }
  if (ds.svprodcat !== undefined) { var pid = ds.svprodcat; sv.product = null; sv.returnProd = null; actOpen('products', pid); return; }
  /* a row moved on a sleeve's page (D201) */
  if (ds.svmove !== undefined) {
    var me = svOpenEntry(), sm = ds.svmove.split('|'), sat = parseInt(sm[0], 10), sby = parseInt(sm[1], 10);
    if (me && svMoveRead(me, sat, sat + sby)) {
      sv.focus = '[data-svmove="' + (sat + sby) + '|' + sby + '"]:not([disabled])||[data-svmove="' + (sat + sby) + '|' + (-sby) + '"]';
      render();
    }
    return;
  }
  if (ds.svorder === 'save') { svSaveOrder(); return; }
  if (ds.svorder === 'undo') { sv.order = null; sv.focus = '[data-svmove="0|1"]'; render(); App.announce('polite', 'Back to the order saved.'); return; }
  if (ds.svcancel !== undefined) { svCancel(); return; }
  if (ds.svrow !== undefined) {
    if (e.target.closest('input')) return;                 /* the compare box has its own handler */
    svOpen(parseInt(ds.svrow, 10)); return;
  }
  if (ds.svclose !== undefined) {
    if (repo.saving) return;                 /* a save in flight lands first */
    if (ncOpen()) ncCancel(); else if (neOpen()) neCancel(); else svCloseDrawer();
    return;
  }
  if (ds.svsort !== undefined) {
    var key = ds.svsort;
    if (!key) { sv.sort = null; sv.focus = '[data-svsort="category"]'; render(); return; }   /* library order */
    if (sv.sort && sv.sort.key === key) sv.sort.dir = sv.sort.dir === 'asc' ? 'desc' : 'asc';
    else sv.sort = { key: key, dir: (key === 'products' || key === 'cost' || key === 'created') ? 'desc' : 'asc' };
    sv.focus = '[data-svsort="' + key + '"]'; render(); return;
  }
  if (ds.svcompare !== undefined) { if (sv.sel.length >= 2) { sv.compare = true; sv.focus = '#svCmpTitle'; render(); } return; }
  if (ds.svcmpclose !== undefined) { sv.compare = false; sv.focus = '[data-svcompare]||.sv-rowbtn'; render(); return; }
  if (ds.svexport !== undefined) { svExport(); return; }
  if (ds.svclearticks !== undefined) { sv.sel = []; sv.compare = false; sv.focus = '.sv-rowbtn||[data-svfv]'; render(); return; }
  if (ds.svkeptopen !== undefined) { svOpenKept(); return; }
  if (ds.svkeptdrop !== undefined) {
    sv.keptOffer = null; forgetKeptDraft(); repo.kept = null;
    sv.focus = '[data-reponew]||[data-svmode][aria-pressed="true"]';
    App.announce('polite', 'The kept changes are discarded.'); render(); return;
  }
  if (ds.svrenameall !== undefined) {
    if (!repo.draft || repo.dirty) return;
    repo.renameAll = { to: repo.draft.name, saving: false, error: null };
    sv.focus = '#svRenameAllTo'; render(); return;
  }
  if (ds.svrenamego !== undefined) { svRenameAll(); return; }
  if (ds.svrenamecancel !== undefined) {
    repo.renameAll = null; sv.focus = '[data-svrenameall]'; render(); return;
  }
  if (ds.svreload !== undefined) {
    /* someone else's save stands: read the library again and open what is stored */
    var reId = repo.draft && repo.draft.id;
    repo.stale = null; repo.dirty = false; repo.error = null;
    if (repo.draft && keptDraftFor(repo.draft)) forgetKeptDraft();
    repo.pending = reId ? { variant: repo.variant, category: repo.category } : null;
    loadRepository().then(function () {
      if (reId && sleeveById(reId)) { sv.focus = sv.mode === 'table' ? '#svDrawerTitle' : '#svTitle'; loadDraft(reId); render(); }
      App.announce('polite', 'Reloaded. Your changes were not saved.');
    });
    return;
  }
  if (ds.repomenukeep !== undefined) { repo.menu = null; render(); return; }
  if (ds.reporemoveyes !== undefined) { removeFromCategory(parseInt(ds.reporemoveyes, 10)); return; }
  if (ds.svoffer !== undefined) { setOffered(parseInt(ds.svoffer, 10), ds.to === '1'); return; }
  /* the custom workflows (D172): opened to PWAs or closed */
  if (ds.svaccess !== undefined) { setCustomAccess(ds.to === '1'); return; }
  if (ds.exportlock !== undefined) { setExportLock(ds.to === '1'); return; }
  if (ds.svopen !== undefined) { sv.compare = false; svOpen(parseInt(ds.svopen, 10)); return; }
  /* where it is offered (D179): shared with a type, a type given a copy of its own, or left out */
  if (ds.svshare !== undefined) { svTypeAction(repo.draft && repo.draft.id, 'share', ds.svshare); return; }
  if (ds.svsplit !== undefined || ds.svunshare !== undefined) {
    var pick = document.getElementById('svSplitType');
    if (pick) svTypeAction(repo.draft && repo.draft.id, ds.svsplit !== undefined ? 'split' : 'unshare', pick.value);
    return;
  }
  /* One create path (B2), from wherever the admin is standing: the cards'
     type and category, or the table's filters, fill the form in (D156) */
  if (ds.reponew !== undefined) {
    /* the category in hand fills the form in; with none in hand the desk
       chooses it there, in plain sight (D157) */
    var here = svNewContext();
    var onForm = ncOpen() && (sv.mode === 'table' ? sv.drawer : sv.level === 2);
    var back = onForm && nc.back ? nc.back : {
      level: sv.level, category: sv.mode === 'table' ? sv.fc : (sv.level >= 1 ? repo.category : null),
      variant: here.variant,
      sleeveId: (sv.mode === 'table' ? sv.drawer : sv.level === 2) && repo.draft && repo.draft.id ? repo.draft.id : null };
    sv.focus = here.category ? '#repoName' : '[data-nccat]:not([disabled])';
    goTo({ fresh: true, create: true, variant: here.variant || repo.variant, category: here.category, noVariant: !here.variant,
           sv: sv.mode === 'table' ? { drawer: true, compare: false } : { level: 2 },
           then: function () { nc.back = back; } });
    return;
  }
  /* the New sleeve form (D157) */
  if (ds.ncstart !== undefined) { ncSetStart(ds.ncstart === 'existing' ? 'existing' : 'blank'); return; }
  if (ds.nccat !== undefined) { ncSetCategory(ds.nccat); return; }
  if (ds.ncsrc !== undefined) { ncPick(parseInt(ds.ncsrc, 10)); return; }
  if (ds.nckeepmine !== undefined) {
    var keptFor = nc.ask; nc.ask = null;
    sv.focus = '[data-ncsrc="' + keptFor + '"]||#ncSrcQ'; render(); return;
  }
  if (ds.ncreplace !== undefined) { if (nc.ask != null) ncUseSource(nc.ask); return; }
  if (ds.ncadd !== undefined) { ncOpenDialog(el.classList.contains('nc-addbtn') ? '[data-ncadd]' : '.nc-addrow [data-ncadd]'); return; }
  if (ds.ncspread !== undefined) {
    var spread = svSpread(repo.draft.products.length);
    repo.draft.products.forEach(function (r, i) { r.weightPct = spread[i]; r.weightText = null; });
    markDirty(); sv.focus = '[data-ncspread]'; render(); return;
  }
  if (ds.nccreate !== undefined) { ncCreate(); return; }
  if (ds.nccancel !== undefined) { ncCancel(); return; }
  if (ds.ncdlgclose !== undefined) { ncCloseDialog(); return; }
  if (ds.ncdlgscrim !== undefined) {
    if (nc.dlg && nc.dlg.sel.length) { nc.dlg.nudge = true; ncDlgRefresh(); var addB = document.querySelector('#repoDialog [data-ncdadd]'); if (addB) addB.focus(); return; }
    ncCloseDialog(); return;
  }
  if (ds.ncusename !== undefined) {
    repo.draft.name = ds.ncusename; markDirty(); repo.fieldError = null;
    sv.focus = '#repoName'; render(); App.announce('polite', 'Name set to ' + ds.ncusename + '.'); return;
  }
  if (ds.ncdscope !== undefined) { nc.dlg.scope = ds.ncdscope === 'all' ? 'all' : 'cat'; sv.focus = '[data-ncdscope="' + nc.dlg.scope + '"]||#ncDlgQ'; render(); return; }
  if (ds.ncdclear !== undefined) { nc.dlg.q = ''; nc.dlg.vehicle = ''; nc.dlg.style = ''; nc.dlg.source = ''; sv.focus = '#ncDlgQ'; render(); return; }
  if (ds.ncdsort !== undefined) {
    var g = nc.dlg, k = ds.ncdsort;
    if (g.sort === k) g.dir = g.dir === 'asc' ? 'desc' : 'asc'; else { g.sort = k; g.dir = 'asc'; }
    ncDlgRefresh(); var sb = document.querySelector('#repoDialog [data-ncdsort="' + k + '"]'); if (sb) sb.focus(); return;
  }
  if (ds.ncdrow !== undefined) {
    if (e.target.closest('input')) return;                 /* the box has its own handler */
    ncDlgTick(ds.ncdrow, nc.dlg.sel.indexOf(ds.ncdrow) === -1); return;
  }
  if (ds.ncdadd !== undefined) { ncDlgAdd(); return; }
  /* the New edition form (D158) */
  if (ds.nemode !== undefined) { neSetMode(ds.nemode); return; }
  if (ds.ner !== undefined && el.closest('.ne-grid')) nc.gridAt = ds.ner + '|' + ds.nec;
  if (ds.negcell !== undefined) { neCellClick(ds.negcell); return; }
  if (ds.negcol !== undefined) { neLineClick('currency', ds.negcol); return; }
  if (ds.negrow !== undefined) { neLineClick('riskLevel', ds.negrow); return; }
  if (ds.nealloc !== undefined) { neAllocClick(ds.nealloc); return; }
  if (ds.neexra !== undefined) { neExraClick(ds.neexra); return; }
  if (ds.neentity !== undefined) { neEntityClick(ds.neentity); return; }
  if (ds.negridreset !== undefined) { neGridReset(); return; }
  if (ds.negridundo !== undefined) { neGridUndo(); return; }
  if (ds.repoappliesall !== undefined) { repo.appliesAll = !repo.appliesAll; updateApplies(); var aa = document.querySelector('#repoDialog [data-repoappliesall]'); if (aa) aa.focus(); return; }
  if (ds.neclashall !== undefined) { nc.clashAll = !nc.clashAll; sv.focus = '[data-neclashall]'; render(); return; }
  if (ds.newhich !== undefined) { nc.which = !nc.which; sv.focus = '[data-newhich]'; render(); return; }
  if (ds.necreate !== undefined) { neCreate(); return; }
  if (ds.necancel !== undefined) { neCancel(); return; }
  if (ds.repocopy !== undefined) { svTypeAction(repo.menu && repo.menu.id, 'share', ds.repocopy); return; }
  /* editions (D89) */
  if (ds.repoedition !== undefined) {
    var ofId = parseInt(ds.repoedition, 10); var of = sleeveById(ofId); repo.menu = null;
    if (of) goTo({ variant: of.variant, category: of.category, fresh: true, edition: { ofId: ofId, name: of.name },
                   sv: sv.mode === 'table' ? { drawer: true, compare: false } : { level: 2 } });
    return;
  }
  if (ds.reporuleadd !== undefined) {
    var blank = {}; RULE_FIELDS.forEach(function (f) { blank[f] = []; });
    repo.draft.rules.push(blank); markDirty(); repo.fieldError = null;
    if (repo.draft.edition) sv.focus = '[data-reporule="' + (repo.draft.rules.length - 1) + '"]';
    render(); return;
  }
  if (ds.reporulerm !== undefined) {
    var rmAt = parseInt(ds.reporulerm, 10);
    repo.draft.rules.splice(rmAt, 1); markDirty(); repo.fieldError = null;
    /* the New edition form's builder keeps a rule to tick in, and focus near the one removed (D158) */
    if (repo.draft.edition) {
      if (!repo.draft.rules.length) repo.draft.rules.push(neBlankRule());
      sv.focus = '[data-reporule="' + Math.max(0, rmAt - 1) + '"]||[data-reporuleadd]';
      App.announce('polite', 'Removed rule ' + (rmAt + 1) + '.');
    }
    render(); schedulePreview(); return;
  }
  /* archiving from the menu asks first, as it does on the page (D156 QA 15) */
  if (ds.reporemove !== undefined) { if (repo.menu) { repo.menu.confirm = true; sv.focus = '[data-repomenukeep]'; render(); } return; }
  /* the record (D65) */
  if (ds.repohistory !== undefined) { toggleHistory(parseInt(ds.repohistory, 10)); return; }
  if (ds.reporev !== undefined) {
    var n = parseInt(ds.reporev, 10);
    repo.openRevision = repo.openRevision === n ? null : n;
    render();
    /* a revision opened at the foot of the page comes into view (D156) */
    var opened = document.querySelector('#repoDialog .rev.open');
    if (opened && opened.scrollIntoView) opened.scrollIntoView({ block: 'nearest' });
    return;
  }
  if (ds.reporevert !== undefined) {
    /* putting a version back replaces the sleeve in force: unsaved changes
       to it ask first, like any other move away from them (D156) */
    var revN = parseInt(ds.reporevert, 10);
    if (repo.view === 'sleeves' && repo.dirty && repo.draft && repo.draft.id) {
      var revE = sleeveById(repo.draft.id);
      goTo({ to: repo.draft.id, variant: revE ? revE.variant : repo.variant, category: revE ? revE.category : repo.category,
             sv: sv.mode === 'table' ? { drawer: true } : { level: 2 }, then: function () { revertTo(revN); } });
      return;
    }
    revertTo(revN); return;
  }
  /* the archive (D66) */
  if (ds.arcsort !== undefined) {
    if (arc.sort.key === ds.arcsort) arc.sort.dir = arc.sort.dir === 'asc' ? 'desc' : 'asc';
    else arc.sort = { key: ds.arcsort, dir: ds.arcsort === 'archivedAt' || ds.arcsort === 'createdAt' || ds.arcsort === 'revisions' ? 'desc' : 'asc' };
    updateArchive(); return;
  }
  if (ds.arcrow !== undefined) {
    if (e.target.closest('input')) return;                 /* the tick box has its own handler */
    var id = parseInt(ds.arcrow, 10);
    var same = arc.detail === id;
    arc.detail = same ? null : id;
    repo.historyOpen = false; repo.history = null; repo.openRevision = null;
    render(); return;
  }
  if (ds.arcdetailclose !== undefined) { arc.detail = null; repo.historyOpen = false; render(); return; }
  if (ds.arcclear !== undefined) { arc.query = ''; arc.filters = {}; render(); return; }
  if (ds.arcclearsel !== undefined) { arc.selected = []; updateArchive(); return; }
  if (ds.arcrestore !== undefined) { restoreArchived([parseInt(ds.arcrestore, 10)]); return; }
  if (ds.arcrestoresel !== undefined) { restoreArchived(arc.selected.slice()); return; }
  /* the feed (D66) */
  if (ds.acttoggle !== undefined) {
    var at = act.actions.indexOf(ds.acttoggle);
    if (at === -1) act.actions.push(ds.acttoggle); else act.actions.splice(at, 1);
    loadActivity(true); return;
  }
  if (ds.actrange !== undefined) { act.range = ds.actrange; loadActivity(true); return; }
  if (ds.actseed !== undefined) { writeSeedFiles(); return; }
  if (ds.actclear !== undefined) { act.query = ''; act.actions = []; act.actor = ''; act.variant = ''; act.area = ''; act.range = '30d'; loadActivity(true); return; }
  if (ds.actmore !== undefined) { loadActivity(false); return; }
  if (ds.actview !== undefined) { openRevisionFrom(parseInt(ds.actview, 10), parseInt(ds.actrev, 10), ds.actarchived === '1'); return; }
  if (ds.actrestore !== undefined) { restoreArchived([parseInt(ds.actrestore, 10)]); return; }
  if (ds.actsleeve !== undefined) {
    var onOff = sleeveById(parseInt(ds.actsleeve, 10));
    if (onOff) goTo({ variant: onOff.variant, category: onOff.category, to: onOff.id });
    return;
  }
  /* the register (D69) */
  if (ds.regrow !== undefined) {
    if (e.target.closest('a')) return;
    var same = reg.detail === ds.regrow;
    reg.detail = same ? null : ds.regrow;
    if (!same) loadProposal(ds.regrow); else render();
    return;
  }
  if (ds.regdetailclose !== undefined) { reg.detail = null; syncHash(); render(); return; }
  if (ds.regtolib !== undefined) { regToLibrary(ds.regtolib); return; }
  if (ds.regview !== undefined) {
    if (reg.view !== ds.regview) { regApplyView(ds.regview); syncHash(); loadRegister(true); }
    return;
  }
  if (ds.regfilters !== undefined) { reg.openFilters = !reg.openFilters; render(); return; }
  if (ds.reguid !== undefined) { copyProposalUid(e.target, ds.reguid); return; }
  if (ds.regpic !== undefined) { reg.picture = ds.regpic === 'allocation' ? 'allocation' : 'implemented'; render(); return; }
  if (ds.regclear !== undefined) {
    reg.query = ''; regApplyView('recent'); syncHash(); loadRegister(true); return;
  }
  if (ds.regmore !== undefined) { loadRegister(false); return; }
  if (ds.repoadd !== undefined) { addRow(); return; }
  if (ds.reporm !== undefined) { removeRow(parseInt(ds.reporm, 10)); return; }
  /* a row moved up or down its sleeve (D201) */
  if (ds.repomove !== undefined && repo.draft) {
    var mv = ds.repomove.split('|'), at = parseInt(mv[0], 10), by = parseInt(mv[1], 10);
    if (moveRow(at, at + by)) {
      sv.focus = '[data-repomove="' + (at + by) + '|' + by + '"]:not([disabled])||[data-repomove="' + (at + by) + '|' + (-by) + '"]';
      render();
    }
    return;
  }
  if (ds.repopick !== undefined) { openPicker(parseInt(ds.repopick, 10)); return; }
  if (ds.repochoose !== undefined) { choose(ds.repochoose); return; }
  if (ds.reposave !== undefined) { saveDraft(); return; }
  if (ds.repodelete !== undefined) {
    if (!repo.confirmDelete) sv.focus = '[data-repocanceldelete]';
    deleteCurrent(); return;
  }
  if (ds.repocanceldelete !== undefined) { repo.confirmDelete = false; sv.focus = '[data-repodelete]'; render(); return; }
  if (ds.repokeptrestore !== undefined) {
    var held = repo.kept; repo.kept = null;
    if (held && held.draft) {
      repo.draft = ncRevive(held.draft); markDirty(); sv.editing = true;
      sv.focus = '#repoName||#repoLabel||#repoNote';
      App.announce('polite', 'Unsaved changes restored.');
    }
    render(); return;
  }
  if (ds.repokeptdrop !== undefined) { repo.kept = null; forgetKeptDraft(); sv.focus = '[data-svedit]'; render(); return; }
  if (ds.repokeep !== undefined) { resolveLeaving(false); return; }
  if (ds.repodiscard !== undefined) { resolveLeaving(true); return; }
  /* the catalogue (D63) */
  if (ds.catcsv !== undefined) { downloadCatalogue(); return; }
  if (ds.catcols !== undefined) { cat.openChip = cat.openChip === 'cols' ? null : 'cols'; render(); return; }
  if (ds.catfilt !== undefined) { catFiltOpen(ds.catfilt); return; }
  if (ds.catfclear !== undefined) { catFiltClear(ds.catfclear); return; }
  if (ds.catshowall !== undefined) { cat.hidden = []; render(); return; }
  if (ds.catdensity !== undefined) { cat.density = ds.catdensity === 'comfortable' ? 'comfortable' : 'dense'; render(); return; }
  if (ds.catgroup !== undefined) { catSetRows(ds.catgroup); return; }
  if (ds.catlst !== undefined) {
    var opened = cat.open.indexOf(ds.catlst);
    if (opened === -1) cat.open.push(ds.catlst); else cat.open.splice(opened, 1);
    render();
    var lstId = ds.catlst;
    window.setTimeout(function () {
      var again = document.querySelector('#repoDialog [data-catlst="' + svCssEscape(lstId) + '"]'); if (again) again.focus();
    }, 0);
    return;
  }
  if (ds.catfoldall !== undefined) { catFoldAll(ds.catfoldall === 'shut'); return; }
  /* the next part of the rows, or all the rest (D300) */
  if (ds.catmore !== undefined) {
    catDrawMore(ds.catmore === 'all');
    var moreBtn = document.querySelector('#repoDialog [data-catmore="part"]') || document.getElementById('catTblWrap');
    if (moreBtn) moreBtn.focus({ preventScroll: true });
    return;
  }
  if (ds.catfold !== undefined) { catFold(ds.catfold); return; }
  if (ds.catclearall !== undefined) { cat.query = ''; cat.filters = {}; cat.where = {}; cat.openChip = null; render(); return; }
  if (ds.catsort !== undefined) {
    /* ascending, then descending, then back to the delivery's own order */
    if (!cat.sort || cat.sort.key !== ds.catsort) cat.sort = { key: ds.catsort, dir: 'asc' };
    else if (cat.sort.dir === 'asc') cat.sort.dir = 'desc';
    else cat.sort = null;
    /* a new order reads from the top - and stays on the column that was
       clicked, however far along the table it is */
    render(); catScrollTo(0); return;
  }
  if (ds.catpin !== undefined) { catTogglePin(ds.catpin); render(); return; }
  if (ds.catpinall !== undefined) { catPinAll(); render(); return; }
  if (ds.catbulk !== undefined) { cat.bulk = { saving: false, error: '' }; cat.detail = null; render(); prdFocus('#catBulkNote'); return; }
  if (ds.catbulkgo !== undefined) { catBulkWithdraw(); return; }
  if (ds.catbulkno !== undefined) { if (cat.bulk && !cat.bulk.saving) { cat.bulk = null; render(); prdFocus('[data-catbulk]'); } return; }
  if (ds.catunpin !== undefined) {
    cat.pins = cat.pins.filter(function (id) { return id !== ds.catunpin; });
    if (!cat.pins.length) cat.compare = false;
    render(); return;
  }
  if (ds.catclearpins !== undefined) { cat.pins = []; cat.compare = false; render(); return; }
  if (ds.catcompare !== undefined) { if (cat.pins.length || cat.compare) { cat.compare = !cat.compare; cat.detail = null; render(); } return; }
  if (ds.catdetailclose !== undefined) { cat.detail = null; prd.confirm = null; prd.flash = ''; render(); catFocusCursor(); return; }
  if (ds.catorphans !== undefined) { cat.orphansOpen = !cat.orphansOpen; render(); return; }
  if (ds.catopen !== undefined) {
    var used = sleeveById(parseInt(ds.catopen, 10));
    if (used) {
      cat.detail = null; cat.compare = false;
      goTo({ to: used.id, variant: used.variant, category: used.category });
    }
    return;
  }
  if (ds.catrow !== undefined) {
    /* an open form keeps its changes: another row waits for Save or Cancel (D165) */
    if (prd.mode) { if (prdDirty()) { prd.leaving = true; render(); prdFocus('#prdSave'); return; } prdStop(); }
    var lid = ds.catlisting === undefined ? null : ds.catlisting;
    /* listed by listing (D300), another listing of the open product moves
       the card's mark rather than shutting the card */
    var shut = catClickShuts(cat, ds.catrow, lid);
    cat.cursor = ds.catrow;
    cat.cursorBand = ds.catband === undefined ? null : ds.catband;
    cat.cursorListing = lid;
    cat.detail = shut ? null : ds.catrow;
    prd.confirm = null; prd.flash = ''; cat.importSaid = '';
    if (prd.historyOpen && cat.detail && !(prd.history && prd.history.productId === cat.detail)) loadProductHistory(cat.detail);
    render(); return;
  }
});

/* a chip's boxes: change, not click, so the state read is the state the
   box is in after the browser has toggled it, however the click arrived */
document.addEventListener('change', function (e) {
  if (!repo.open || !e.target.dataset) return;
  var ds = e.target.dataset;
  /* a column's Select all (D301): every value it lists, or found, at once */
  if (ds.catfall !== undefined) {
    var fv = catFiltValues(ds.catfall);
    var chosenAll = catTickAll(fv.chosen, fv.found.map(function (v) { return v.value; }), e.target.checked);
    if (chosenAll.length) cat.filters[fv.def.key] = chosenAll; else delete cat.filters[fv.def.key];
    updateCatalogue(); return;
  }
  if (ds.catfacet !== undefined && ds.catval !== undefined) {
    var chosen = (cat.filters[ds.catfacet] || []).slice();
    var at = chosen.indexOf(ds.catval);
    if (e.target.checked && at === -1) chosen.push(ds.catval);
    if (!e.target.checked && at !== -1) chosen.splice(at, 1);
    cat.filters[ds.catfacet] = chosen;
    updateCatalogue(); return;
  }
  if (ds.catcol !== undefined) {
    var hidden = cat.hidden.filter(function (k) { return k !== ds.catcol; });
    if (!e.target.checked) hidden.push(ds.catcol);
    cat.hidden = hidden; catLetGoHidden(); render(); return;
  }
  /* the Sleeves table's compare boxes and filters (D156) */
  if (ds.svtick !== undefined) {
    var tid = parseInt(ds.svtick, 10);
    sv.sel = svTick(sv.sel, tid, e.target.checked, SV_COMPARE_MAX);
    if (sv.sel.length < 2) sv.compare = false;
    sv.focus = '[data-svtick="' + tid + '"]'; render(); return;
  }
  if (ds.svfv !== undefined) { sv.fv = e.target.value; sv.focus = '[data-svfv]'; render(); return; }
  if (ds.svsplittype !== undefined) { sv.splitType = e.target.value; return; }
  /* the Notices tab (D199) */
  if (qstChange(ds, e.target)) return;
  if (ntcChange(ds, e.target)) return;
  if (pmmChange(e.target)) return;
  if (aocChange(e.target)) return;
  if (pbmChange(e.target)) return;
  /* the product held below a row's minimum (D192) */
  if (ds.repoalt !== undefined && repo.draft) {
    var arow = repo.draft.products[parseInt(ds.repoalt, 10)];
    if (arow) { arow.alternative = e.target.value; markDirty(); sv.focus = '[data-repoalt="' + ds.repoalt + '"]'; render(); }
    return;
  }
  if (ds.svfc !== undefined) { sv.fc = e.target.value; sv.focus = '[data-svfc]'; render(); return; }
  /* the archive's filters and tick boxes (D66) */
  if (ds.arcfilter !== undefined) { arc.filters[ds.arcfilter] = e.target.value; render(); return; }
  if (ds.arcsel !== undefined) {
    var sid = parseInt(ds.arcsel, 10);
    arc.selected = arc.selected.filter(function (x) { return x !== sid; });
    if (e.target.checked) arc.selected.push(sid);
    updateArchive(); return;
  }
  if (ds.arcselall !== undefined) {
    var shown = arcVisible().map(function (r) { return r.s.id; });
    arc.selected = e.target.checked
      ? arc.selected.concat(shown.filter(function (id) { return arc.selected.indexOf(id) === -1; }))
      : arc.selected.filter(function (id) { return shown.indexOf(id) === -1; });
    updateArchive(); return;
  }
  /* the feed's selects (D66) */
  if (ds.actwho !== undefined) { act.actor = e.target.value; loadActivity(true); return; }
  if (ds.actarea !== undefined) { act.area = e.target.value; loadActivity(true); return; }
  if (ds.actbook !== undefined) { act.variant = e.target.value; loadActivity(true); return; }
  if (ds.actrange !== undefined) { act.range = e.target.value; loadActivity(true); return; }
  /* the register's selects (D69) */
  if (ds.regwho !== undefined) { reg.exportedBy = e.target.value; loadRegister(true); return; }
  if (ds.regpwa !== undefined) { reg.primaryPwa = e.target.value; loadRegister(true); return; }
  if (ds.regccy !== undefined) { reg.currency = e.target.value; loadRegister(true); return; }
  if (ds.regbook !== undefined) { reg.variant = e.target.value; loadRegister(true); return; }
  if (ds.regrange !== undefined) { reg.range = e.target.value; loadRegister(true); return; }
});

document.addEventListener('contextmenu', function (e) {
  if (!repo.open || repo.view !== 'sleeves') return;
  var row = e.target.closest ? e.target.closest('[data-svmenu]') : null;
  if (!row) return;
  e.preventDefault();
  var id = parseInt(row.dataset.svmenu, 10);
  var host = document.getElementById('repoDialog');
  var box = host.querySelector('.dialog.repo').getBoundingClientRect();
  /* positioned inside the dialog, and kept off its edges so the menu is
     never half outside the thing it belongs to */
  repo.menu = { id: id,
                x: Math.min(e.clientX - box.left, box.width - 250),
                y: Math.min(e.clientY - box.top, box.height - 210) };
  /* it acts on the sleeve it was opened on, by id; the draft in hand and
     the place it reads its checks from are left alone (D156) */
  sv.focus = '.repo-ctx .repo-mi:not([disabled])';
  render();
});

document.addEventListener('change', function (e) {
  if (!repo.open || !repo.draft) return;
  var el = e.target;
  /* the New sleeve form and its Add a product dialog (D157) */
  if (el.dataset && el.dataset.ncvar !== undefined) { ncToggleType(el.dataset.ncvar, el.checked); return; }
  if (el.dataset && el.dataset.ncallv !== undefined) {
    nc.allV = el.checked;
    var list = document.getElementById('ncSrcList'); if (list) list.innerHTML = ncSourcesHtml(repo.draft);
    var count = document.getElementById('ncSrcCount'); if (count) count.textContent = ncSourceCount(repo.draft);
    return;
  }
  if (el.dataset && el.dataset.ncdtick !== undefined) { ncDlgTick(el.dataset.ncdtick, el.checked); return; }
  if (el.dataset && el.dataset.ncdf !== undefined && nc.dlg) { nc.dlg[el.dataset.ncdf] = el.value; ncDlgRefresh(); return; }
  /* a rule's chip (D89): the value goes in or out of that rule's field, in
     the vocabulary's order, and the count is asked for again */
  if (el.dataset && el.dataset.reporule !== undefined && el.dataset.repofld !== undefined) {
    var rule = repo.draft.rules[parseInt(el.dataset.reporule, 10)]; if (!rule) return;
    var field = el.dataset.repofld, value = el.dataset.repoval;
    var have = (rule[field] || []).filter(function (v) { return v !== value; });
    if (el.checked) have.push(value);
    var order = (repo.data.ruleVocabulary || {})[field] || [];
    rule[field] = order.filter(function (v) { return have.indexOf(v) !== -1; });
    markDirty(); repo.fieldError = null;
    el.closest('.repo-chip').classList.toggle('on', el.checked);
    schedulePreview(); updateTotals();
  }
});

document.addEventListener('input', function (e) {
  if (!repo.open) return;
  var el = e.target;
  if (el.id === 'catSearch') { cat.query = el.value; catTyped(); return; }
  /* a column's text or bound (D301): filters after the same pause; a bound
     that cannot be read says so, and filters nothing */
  if (el.dataset && el.dataset.catwhere !== undefined) {
    var wk = el.dataset.catwhere, part = el.dataset.part;
    var cur = cat.where[wk] || (part === 'text' ? { text: '' } : { min: '', max: '' });
    cur[part] = el.value; cat.where[wk] = cur;
    if (part !== 'text') {
      var good = catAmountOk(el.value);
      el.classList.toggle('bad', !good);
      if (good) el.removeAttribute('aria-invalid'); else el.setAttribute('aria-invalid', 'true');
    }
    catTyped(); return;
  }
  if (el.id === 'catFFind') {
    cat.filtFind = el.value;
    var fl = document.getElementById('catFList'), fk = catFiltOpenKey();
    if (fl && fk) { fl.innerHTML = catFiltListHtml(fk); catFiltSync(); }
    return;
  }
  if (el.id === 'arcSearch') { arc.query = el.value; updateArchive(); return; }
  if (el.id === 'actSearch') { act.query = el.value; syncHash(); actRefresh(); return; }
  if (el.id === 'regSearch') { reg.query = el.value; syncHash(); regRefresh(); return; }
  /* the Notices tab (D199): typing changes the draft and the preview,
     not the page under the caret */
  var eds = el.dataset || {};
  if (qstInput(eds, el)) return;
  if (ntcInput(eds, el)) return;
  /* the PM Minimums tab (D200): a value typed changes its cell, not the grid */
  if (pmmInput(eds, el)) return;
  if (aorInput(eds, el)) return;
  if (aocInput(eds, el)) return;
  if (pbmInput(eds, el)) return;
  if (!repo.draft) return;
  if (el.id === 'svRenameAllTo' && repo.renameAll) {
    repo.renameAll.to = el.value;
    if (repo.renameAll.error) { repo.renameAll.error = null; el.removeAttribute('aria-invalid'); }
    return;
  }
  if (el.id === 'repoName') {
    repo.draft.name = el.value;
    if (repo.fieldError && repo.fieldError.field === 'name') { repo.fieldError = null; el.removeAttribute('aria-invalid'); }
    markDirty(); updateTotals(); return;
  }
  if (el.id === 'repoNote') { repo.draft.note = el.value; markDirty(); updateTotals(); return; }
  if (el.id === 'repoLabel') {
    repo.draft.label = el.value; markDirty(); repo.fieldError = null;
    /* the words under the rules speak of the label */
    var applies = document.getElementById('repoApplies'); if (applies && !(repo.draft.rules || []).length) applies.innerHTML = appliesHtml();
    updateTotals(); return;
  }
  if (el.dataset && el.dataset.repoweight !== undefined) {
    var i = parseInt(el.dataset.repoweight, 10);
    /* a plain number or nothing: '1,5' is not 15 (D156 QA 15) */
    var v = svWeight(el.value);
    repo.draft.products[i].weightText = el.value;
    repo.draft.products[i].weightPct = v;
    if (repo.fieldError && (repo.fieldError.field === 'weights' || repo.fieldError.field === 'products')) repo.fieldError = null;
    if (el.value.trim() !== '' && !isFinite(v)) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid');
    markDirty(); updateTotals(); return;
  }
  if (el.id === 'repoSearch' && repo.picker) {
    repo.picker.query = el.value; repo.picker.index = 0; updatePickerList();
  }
  /* the New sleeve form's two searches redraw their results, never the box (D157) */
  if (el.id === 'ncSrcQ') {
    nc.srcq = el.value;
    var list = document.getElementById('ncSrcList'); if (list) list.innerHTML = ncSourcesHtml(repo.draft);
    var count = document.getElementById('ncSrcCount'); if (count) count.textContent = ncSourceCount(repo.draft);
    return;
  }
  if (el.id === 'ncDlgQ' && nc.dlg) { nc.dlg.q = el.value; ncDlgRefresh(); }
});

/* The sleeve search redraws the results, never the box, so the caret stays
   where it was typed (C1): the cards' results, or the table's rows (D156). */
document.addEventListener('input', function (e) {
  if (!repo.open || repo.view !== 'sleeves' || !e.target || e.target.id !== 'repoFind') return;
  repo.query = e.target.value;
  svRefreshResults();
});

/* Capture phase, on purpose: the fee card's own Escape handler was
   registered first and hides the card synchronously, and a bubbling handler
   here would then find no card open and close this dialog as well. Seen
   first, the card's presence is real and the key is left to it. */
document.addEventListener('keydown', function (e) {
  if (!repo.open) return;
  /* the Add a product dialog is modal (D157): it keeps the keyboard, and
     Escape closes it before anything else hears the key */
  /* a save in flight: nothing closes or discards until it lands (D157 review) */
  if (repo.view === 'sleeves' && repo.saving && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); return; }
  /* the rename-all box (D313): Escape closes it, and nothing else */
  if (e.key === 'Escape' && e.target.id === 'svRenameAllTo' && repo.renameAll && !repo.renameAll.saving) {
    e.preventDefault(); e.stopPropagation(); repo.renameAll = null; sv.focus = '[data-svrenameall]'; render(); return;
  }
  /* a product's card over the sleeve (D233): Escape closes it first */
  if (repo.view === 'sleeves' && sv.product && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); svProdClose(); return; }
  if (repo.view === 'sleeves' && nc.dlg && ncFormOpen()) {
    if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      var q = document.getElementById('ncDlgQ');
      if (q && e.target === q && q.value) { q.value = ''; nc.dlg.q = ''; ncDlgRefresh(); return; }
      ncCloseDialog(); return;
    }
    if (e.key === 'Tab') {
      var ring = [].slice.call(document.querySelectorAll('#repoDialog .nc-dlg button, #repoDialog .nc-dlg input, #repoDialog .nc-dlg select'))
        .filter(function (x) { return !x.disabled && x.offsetParent !== null; });
      if (ring.length) {
        var at = ring.indexOf(document.activeElement);
        var next = at === -1 ? (e.shiftKey ? ring.length - 1 : 0)
          : e.shiftKey ? (at === 0 ? ring.length - 1 : -1) : (at === ring.length - 1 ? 0 : -1);
        if (next !== -1) { e.preventDefault(); ring[next].focus(); }
      }
      return;
    }
    if (e.key === 'Enter' && e.target && e.target.id === 'ncDlgQ') { e.preventDefault(); return; }
    return;
  }
  if (repo.view === 'sleeves' && e.key === 'Escape' && nc.ask != null && ncOpen()) {
    e.preventDefault(); e.stopPropagation();
    var keptFor = nc.ask; nc.ask = null; sv.focus = '[data-ncsrc="' + keptFor + '"]||#ncSrcQ'; render(); return;
  }
  if (repo.view === 'sleeves' && e.key === 'Escape' && ncOpen() && e.target && e.target.id === 'ncSrcQ' && e.target.value) {
    e.preventDefault(); e.stopPropagation();
    e.target.value = ''; nc.srcq = '';
    var srcList = document.getElementById('ncSrcList'); if (srcList) srcList.innerHTML = ncSourcesHtml(repo.draft);
    var srcCount = document.getElementById('ncSrcCount'); if (srcCount) srcCount.textContent = ncSourceCount(repo.draft);
    return;
  }
  /* the overlay drawer, then the unsaved-changes notice, take Escape
     before the console does (D155) */
  if (repo.view === 'overlays' && e.key === 'Escape' && ovl.edit != null) {
    e.preventDefault(); e.stopPropagation(); ovlCloseDrawer(false); return;
  }
  if (repo.view === 'overlays' && e.key === 'Escape' && ovl.leaving) {
    e.preventDefault(); e.stopPropagation(); ovl.leaving = null; render(); ovlFocus('#ovlNote'); return;
  }
  if (repo.picker && e.target.id === 'repoSearch') {
    var hits = pickerMatches();
    if (e.key === 'ArrowDown') { e.preventDefault(); repo.picker.index = Math.min(repo.picker.index + 1, Math.min(hits.length, 40) - 1); updatePickerList(); return; }
    if (e.key === 'ArrowUp') { e.preventDefault(); repo.picker.index = Math.max(repo.picker.index - 1, 0); updatePickerList(); return; }
    if (e.key === 'Enter') { e.preventDefault(); if (hits[repo.picker.index]) choose(hits[repo.picker.index].productId); return; }
    if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      sv.focus = '[data-repopick="' + repo.picker.row + '"]||[data-repoadd]';
      closePicker(); return;
    }
    return;
  }
  if (repo.view === 'archive' || repo.view === 'activity' || repo.view === 'proposals') {
    var box2 = document.getElementById(repo.view === 'archive' ? 'arcSearch' : repo.view === 'activity' ? 'actSearch' : 'regSearch');
    var inField2 = e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT' || e.target.tagName === 'TEXTAREA');
    if (e.key === '/' && !inField2) { e.preventDefault(); if (box2) { box2.focus(); box2.select(); } return; }
    if (e.key === 'Escape') {
      e.preventDefault();
      if (box2 && e.target === box2) {
        if (box2.value) {
          box2.value = '';
          if (repo.view === 'archive') { arc.query = ''; updateArchive(); }
          else if (repo.view === 'activity') { act.query = ''; loadActivity(true); }
          else { reg.query = ''; loadRegister(true); }
        }
        else box2.blur();
        return;
      }
      if (repo.view === 'archive' && arc.detail != null) { arc.detail = null; repo.historyOpen = false; render(); return; }
      if (repo.view === 'proposals' && reg.detail) { reg.detail = null; render(); return; }
      closeRepository(false); return;
    }
    return;
  }
  if (repo.view === 'catalogue') {
    /* the fee card, if open above this dialog, takes every key first */
    var feeUp = document.getElementById('feeDialog');
    if (feeUp && !feeUp.hidden) return;
    var inField = e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT' || e.target.tagName === 'TEXTAREA');
    if (e.key === '/' && !inField) {
      e.preventDefault(); var box = document.getElementById('catSearch'); if (box) { box.focus(); box.select(); } return;
    }
    if (e.key === 'Escape' && catFiltOpenKey()) { e.preventDefault(); e.stopPropagation(); catFiltClose(true); return; }
    if (e.key === 'Escape' && e.target.id === 'catSearch') {
      e.preventDefault(); e.stopPropagation();
      if (cat.query) { cat.query = ''; e.target.value = ''; updateCatalogue(); } else { e.target.blur(); catFocusCursor(); }
      return;
    }
    if (!inField) {
      /* space and enter on a button are that button's: a header sorts, a
         band folds, a pin box pins. Anywhere else they are the cursor row's. */
      var onButton = e.target && e.target.tagName === 'BUTTON';
      var plain = !e.metaKey && !e.ctrlKey && !e.altKey;
      if (e.key === 'ArrowDown') { e.preventDefault(); catMoveCursor(1); return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); catMoveCursor(-1); return; }
      if (e.key === ' ' && cat.cursor && !onButton) { e.preventDefault(); catToggleCursorPin(); render(); catFocusCursor(); return; }
      if (e.key === 'Enter' && cat.cursor && !cat.compare && !onButton) { e.preventDefault(); cat.detail = cat.detail === cat.cursor ? null : cat.cursor; render(); catFocusCursor(); return; }
      if ((e.key === 'c' || e.key === 'C') && plain && (cat.pins.length || cat.compare)) { e.preventDefault(); cat.compare = !cat.compare; cat.detail = null; render(); return; }
      /* by category, flat, by listing (D300), and round again */
      if ((e.key === 'g' || e.key === 'G') && plain && !cat.compare) {
        e.preventDefault(); catSetRows(catNextRows(cat)); return;
      }
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      if (cat.detail) { cat.detail = null; render(); catFocusCursor(); return; }
      if (cat.compare) { cat.compare = false; render(); return; }
      if (cat.openChip) { cat.openChip = null; render(); return; }
      closeRepository(false); return;
    }
    return;
  }
  /* the drawer keeps the keyboard (D156): Tab cycles through it and the view
     switch above it - the one control outside it that still applies - and
     never wanders to the page behind the console */
  if (repo.view === 'sleeves' && e.key === 'Tab' && sv.mode === 'table' && sv.drawer && !repo.leaving) {
    var ring = [].slice.call(document.querySelectorAll('#repoDialog .sv-mode button, #repoDialog .sv-drawer button, '
      + '#repoDialog .sv-drawer input, #repoDialog .sv-drawer select, #repoDialog .sv-drawer [tabindex="0"]'))
      .filter(function (el) { return !el.disabled && el.offsetParent !== null; });
    if (ring.length) {
      var at = ring.indexOf(document.activeElement);
      var next = at === -1 ? (e.shiftKey ? ring.length - 1 : 0)
        : e.shiftKey ? (at === 0 ? ring.length - 1 : -1) : (at === ring.length - 1 ? 0 : -1);
      if (next !== -1) { e.preventDefault(); ring[next].focus(); return; }
    }
  }
  /* Escape climbs the Sleeves view a level at a time - the comparison, the
     drawer, a sleeve's page, a category - and closes the console only from
     the top, as the catalogue and the archive do once their panels are shut
     (D156). Unsaved changes still ask first: every step goes through goTo. */
  if (repo.view === 'sleeves' && e.key === 'Escape' && !repo.leaving && !repo.menu && !repo.confirmDelete && !repo.picker) {
    var feeOn = document.getElementById('feeDialog');
    if (!(feeOn && !feeOn.hidden) && e.target.id !== 'repoFind') {
      if (sv.compare && !sv.drawer) { e.preventDefault(); e.stopPropagation(); sv.compare = false; sv.focus = '[data-svcompare]||.sv-rowbtn'; render(); return; }
      if (sv.mode === 'table' && sv.drawer) { e.preventDefault(); e.stopPropagation(); if (ncOpen()) ncCancel(); else if (neOpen()) neCancel(); else svCloseDrawer(); return; }
      if (sv.mode !== 'table' && sv.level > 0 && !repo.query.trim()) { e.preventDefault(); e.stopPropagation(); svUp(); return; }
    }
  }
  if (repo.view === 'sleeves') {
    var find = document.getElementById('repoFind');
    var typing = e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT'
                              || e.target.tagName === 'TEXTAREA');
    if (e.key === '/' && !typing && find) { e.preventDefault(); find.focus(); find.select(); return; }
    if (e.key === 'Escape' && find && e.target === find) {
      e.preventDefault(); e.stopPropagation();
      if (repo.query) { repo.query = ''; find.value = ''; render(); }
      else find.blur();
      return;
    }
  }
  if (e.key === 'Escape') {
    /* the fee card, if open above this dialog, takes the key first */
    var fee = document.getElementById('feeDialog');
    if (fee && !fee.hidden) return;
    e.preventDefault();
    if (repo.menu) { repo.menu = null; render(); return; }
    if (cat.openChip) { cat.openChip = null; render(); return; }
    if (repo.leaving) { resolveLeaving(false); return; }
    if (repo.confirmDelete) { repo.confirmDelete = false; render(); return; }
    closeRepository(false);
    return;
  }
  if (e.key === 'Enter' && e.target.id === 'svRenameAllTo') { e.preventDefault(); svRenameAll(); return; }
  if (e.key === 'Enter' && (e.target.id === 'repoName' || e.target.id === 'repoLabel')) {
    e.preventDefault();
    if (repo.draft && repo.draft.create) ncCreate(); else if (repo.draft && repo.draft.edition) neCreate(); else saveDraft();
  }
}, true);

/* The New edition grid is one Tab stop; the arrow keys move inside it, cell
   to cell and out to the row and column headers (D158). Modified arrows are
   left alone - they belong to the browser. */
document.addEventListener('keydown', function (e) {
  var t = e.target;
  if (!repo.open || !t || !t.dataset || t.dataset.ner === undefined || !t.closest('.ne-grid')) return;
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
  var dr = { ArrowUp: -1, ArrowDown: 1 }[e.key] || 0, dc = { ArrowLeft: -1, ArrowRight: 1 }[e.key] || 0;
  if (!dr && !dc) return;
  e.preventDefault();
  var r = parseInt(t.dataset.ner, 10) + dr, c = parseInt(t.dataset.nec, 10) + dc;
  if (r === -1 && c === -1) { r += dr; c += dc; }            /* the corner holds nothing */
  var next = document.querySelector('#repoDialog .ne-grid [data-ner="' + r + '"][data-nec="' + c + '"]');
  if (next) next.focus();
});
/* the grid's Tab stop follows focus, without a redraw */
document.addEventListener('focusin', function (e) {
  var t = e.target;
  if (!repo.open || !t || !t.dataset || t.dataset.ner === undefined || !t.closest || !t.closest('.ne-grid')) return;
  nc.gridAt = t.dataset.ner + '|' + t.dataset.nec;
  document.querySelectorAll('#repoDialog .ne-grid [data-ner]').forEach(function (el) {
    el.setAttribute('tabindex', el === t ? '0' : '-1');
  });
});

/* The catalogue's edge shadow follows its table's scroll (D99). A scroll does
   not bubble, and every redraw makes a new box to listen on, so it is caught
   on the way down instead. */
document.addEventListener('scroll', function (e) {
  if (repo.open && e.target && e.target.id === 'catTblWrap') { catEdge(); catNearEnd(e.target); catPlacePop(); }
}, true);
/* Every band the scroll has passed is held under the header, beneath the one
   on show - and the Tab key still reaches it there. Focus is never left on a
   band that cannot be seen: the keyboard's arrival brings it back. */
document.addEventListener('focusout', function (e) {
  var el = e.target;
  if (repo.open && ncFormOpen() && el && el.dataset && el.dataset.repoweight !== undefined && !nc.touched) {
    nc.touched = true;
    window.setTimeout(function () { ncRefresh(); neRefresh(); }, 0);
  }
});
document.addEventListener('focusin', function (e) {
  var el = e.target;
  if (repo.open && el && el.closest && el.closest('#repoDialog .sv-edit, #repoDialog .nc')) {
    var dsf = el.dataset || {};
    sv.editFocus = el.id ? '#' + svCssEscape(el.id)
      : dsf.repoweight !== undefined ? '[data-repoweight="' + dsf.repoweight + '"]'
      /* the New edition form's chips and grid cells (D158) */
      : dsf.reporule !== undefined ? '[data-reporule="' + dsf.reporule + '"][data-repofld="' + svCssEscape(dsf.repofld) + '"][data-repoval="' + svCssEscape(dsf.repoval) + '"]'
      : dsf.negcell !== undefined ? '[data-negcell="' + svCssEscape(dsf.negcell) + '"]'
      : null;
  }
  if (!repo.open || !el.classList || !el.classList.contains('cat-fold')) return;
  if (el.matches && el.matches(':focus-visible')) catBandIntoView(el.closest('tr'));
});
/* The pinned summary of the New sleeve and New edition forms fits the part
   of its box that is on screen: before the box scrolls, the summary starts
   below an introduction and must stop short of the foot by as much, so
   Create is in view from the first frame (D158). */
function ncFitSide() {
  var side = document.querySelector('#repoDialog #ncSide'), box = side && side.closest('.sv-scroll');
  if (!side || !box) return;
  var top = side.getBoundingClientRect().top - box.getBoundingClientRect().top;
  var room = box.clientHeight - Math.max(0, top) - 24;
  side.style.maxHeight = Math.max(260, Math.min(box.clientHeight - 30, room)) + 'px';
}
document.addEventListener('scroll', function (e) {
  if (repo.open && e.target && e.target.classList && e.target.classList.contains('sv-scroll') && document.getElementById('ncSide')) ncFitSide();
}, true);
window.addEventListener('resize', function () {
  ncFitSide();
  if (repo.open && repo.view === 'catalogue') { catEdge(); catPlacePop(); }
});

App.addRenderer(renderEntryLinks);
App.openRepository = openRepository;
})();
