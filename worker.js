/**
 * Grow Better Cloudflare Worker
 * Serves the static dashboard from ./public and proxies /api/* to the
 * current live tunnel URL (public/live-link.json, updated by start-cloud-tunnel.js
 * and deployed with the Worker build).
 */
let cache = { base: '', at: 0 };
const CACHE_MS = 10000;

function parseBase(text) {
  try {
    const data = JSON.parse(text);
    if (data && typeof data.base === 'string' && /^https:\/\//i.test(data.base)) {
      return { base: data.base.replace(/\/+$/, ''), updatedAt: data.updatedAt || '' };
    }
  } catch (_) {}
  return null;
}

async function readLiveBase(env) {
  const bust = `${Date.now()}-${Math.random().toString(36).slice(2)}`;

  // 1. Read the live-link.json asset deployed with this Worker (updated by build).
  try {
    if (env && env.ASSETS) {
      const assetRes = await env.ASSETS.fetch(
        new Request(`https://assets.local/live-link.json?ts=${bust}`, { cache: 'no-store' })
      );
      if (assetRes.ok) {
        const parsed = parseBase(await assetRes.text());
        if (parsed) return { ...parsed, status: assetRes.status, source: 'assets' };
      }
    }
  } catch (_) {}

  // 2. Fallback: raw GitHub copy (GitHub caches raw files for a few minutes).
  try {
    const res = await fetch(
      `https://raw.githubusercontent.com/Gowthambalthi/Grow-Better/main/public/live-link.json?ts=${bust}`,
      { headers: { 'cache-control': 'no-cache', 'pragma': 'no-cache' } }
    );
    const text = await res.text();
    if (res.ok) {
      const parsed = parseBase(text);
      if (parsed) return { ...parsed, status: res.status, source: 'raw' };
    }
    return { base: '', status: res.status, error: `bad response: ${text.slice(0, 120)}` };
  } catch (e) {
    return { base: '', status: 0, error: String(e && e.message ? e.message : e) };
  }
}

async function getLiveBase(env, force) {
  const now = Date.now();
  if (!force && cache.base && now - cache.at < CACHE_MS) return cache.base;
  const result = await readLiveBase(env);
  if (result.base) {
    cache = { base: result.base, at: now };
    return result.base;
  }
  return cache.base;
}

function jsonError(status, message) {
  return new Response(JSON.stringify({ success: false, error: message }), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
  });
}

async function proxyApi(request, url, env) {
  let base = await getLiveBase(env, false);
  if (!base) return jsonError(503, 'Live engine link is not ready');

  const headers = new Headers(request.headers);
  headers.delete('host');
  headers.delete('origin');
  headers.delete('referer');
  headers.set('x-pinggy-no-screen', '1');

  const init = {
    method: request.method,
    headers,
    redirect: 'manual',
  };
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    init.body = await request.arrayBuffer();
  }

  let upstream = null;
  let fetchError = null;
  try {
    upstream = await fetch(base + url.pathname + url.search, init);
  } catch (e) {
    fetchError = e;
  }

  if ((!upstream || (!upstream.ok && upstream.status !== 404)) && request.method === 'GET') {
    const fresh = await getLiveBase(env, true);
    if (fresh && fresh !== base) {
      base = fresh;
      try {
        upstream = await fetch(fresh + url.pathname + url.search, init);
        fetchError = null;
      } catch (e) {
        fetchError = e;
      }
    }
  }

  if (!upstream) {
    return jsonError(502, `Live engine unreachable: ${fetchError ? fetchError.message : 'unknown error'}`);
  }

  const outHeaders = new Headers(upstream.headers);
  outHeaders.delete('content-encoding');
  outHeaders.delete('content-length');
  outHeaders.delete('transfer-encoding');
  outHeaders.delete('connection');
  outHeaders.delete('access-control-allow-origin');
  outHeaders.delete('access-control-allow-credentials');
  outHeaders.delete('access-control-allow-headers');
  outHeaders.delete('access-control-allow-methods');
  outHeaders.set('cache-control', 'no-store');

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: outHeaders,
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === '/__livecheck') {
      const result = await readLiveBase(env);
      return new Response(JSON.stringify(result), {
        headers: { 'content-type': 'application/json', 'cache-control': 'no-store' },
      });
    }

    if (url.pathname.startsWith('/api/')) {
      return proxyApi(request, url, env);
    }
    return env.ASSETS.fetch(request);
  },
};
