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
