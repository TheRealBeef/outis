// Global fetch wrapper: 401 -> /login, admin-only GETs answered locally, browser zone on every app request.
import { tzHeaders } from '../ui/boot/http.js';

const ADMIN_ONLY_GETS = new Set([
  '/api/agent/system-prompt/sections', '/api/agent/system-prompt/proposals',
  '/api/approval-reviews', '/api/approval-reviews/trust-options', '/api/approval-reviews/patterns',
  '/api/approval-reviews/decisions', '/api/approval-reviews/sandbox',
  '/api/auth/integrations', '/api/mcp/servers', '/api/tokens', '/api/webhooks',
  '/api/auth/settings/changes', '/api/auth/settings/sections', '/api/auth/settings/env-sources',
  '/api/model-endpoints', '/api/model-hosts/roles', '/api/diagnostics/webexplorer',
  '/api/diagnostics/agent-time',
  '/api/notifications/status', '/api/auth/users', '/api/shell/python-packages',
]);
function _adminOnlyForUser(args) {
  if (window._isAdmin !== false) return false;
  const [input, init] = args;
  const method = String((init && init.method) || (input && typeof input === 'object' && input.method) || 'GET').toUpperCase();
  if (method !== 'GET') return false;
  let path = '';
  try {
    const u = new URL(typeof input === 'string' ? input : (input && input.url) || String(input), window.location.href);
    if (u.origin !== window.location.origin) return false;
    path = u.pathname.replace(/\/+$/, '');
  } catch (_) { return false; }
  return ADMIN_ONLY_GETS.has(path);
}

function _withTz(args) {
  const [input, init] = args;
  try {
    const u = new URL(typeof input === 'string' ? input : (input && input.url) || String(input), window.location.href);
    if (u.origin !== window.location.origin) return args;
  } catch (_) { return args; }
  const base = (init && init.headers) || (input instanceof Request ? input.headers : undefined);
  const headers = new Headers(base);
  for (const [k, v] of Object.entries(tzHeaders())) if (!headers.has(k)) headers.set(k, v);
  return [input, { ...(init || {}), headers }];
}

export function installFetchGuard() {
  const _origFetch = window.fetch;
  window.fetch = async function(...args) {
    if (_adminOnlyForUser(args)) {
      return new Response(JSON.stringify({ detail: 'Admin only' }), { status: 403, headers: { 'Content-Type': 'application/json' } });
    }
    const res = await _origFetch.apply(this, _withTz(args));
    if (res.status === 401 && !String(args[0]).includes('/api/auth/')) {
      window.location.href = '/login';
    }
    return res;
  };
}
