// Bootstrap. The script tags sit at the end of <body>, so the DOM is parsed by
// the time this runs; the readyState guard covers a deferred load anyway.
// App.boot() paints the landing at once, fetches the schema, and rehydrates
// from a ?scenario= id when one is present (spec 11.1, 11.8).
(function () {
    'use strict';
    function boot() { App.boot(); }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
