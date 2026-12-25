/**
 * Central API / WebSocket endpoint configuration.
 *
 * BUILD TIME (Vite inlines every VITE_* value into the bundle — setting these
 * on a running container has NO effect, they must be passed as build args):
 *
 *   VITE_API_URL  Absolute origin of the backend, e.g. "https://api.example.com".
 *                 Leave EMPTY (the default) whenever the UI is served behind the
 *                 nginx reverse proxy: every request then stays same-origin and
 *                 is routed by the proxy's /api, /ws and /health locations, so
 *                 there is no CORS involved.
 *   VITE_WS_URL   Full WebSocket URL including path. Optional — derived from
 *                 VITE_API_URL, or from the page origin, when unset.
 *
 * The Vite dev-server proxy target is a *separate*, server-side-only variable
 * named API_PROXY_TARGET (see vite.config.js). It is deliberately not a VITE_*
 * name so that it never leaks into the browser bundle.
 */

// Trailing slashes are stripped so `${API_BASE}/api/...` can never double up.
export const API_BASE = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '');

export const WS_ANOMALIES_PATH = '/ws/anomalies';

/** Build an absolute ws:// or wss:// URL for `path`. */
const buildWsUrl = (path) => {
  const explicit = (import.meta.env.VITE_WS_URL || '').trim();
  if (explicit) return explicit;

  // Resolve against the configured API origin when there is one, otherwise
  // against the page itself (the normal reverse-proxy deployment).
  const base = new URL(API_BASE || window.location.href, window.location.href);
  const scheme = base.protocol === 'https:' ? 'wss:' : 'ws:';
  // Keep any sub-path prefix from VITE_API_URL (e.g. "/backend"), drop "/".
  const prefix = API_BASE ? base.pathname.replace(/\/+$/, '') : '';
  return `${scheme}//${base.host}${prefix}${path}`;
};

export const WS_URL = buildWsUrl(WS_ANOMALIES_PATH);
