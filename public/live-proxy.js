/* API calls on the Cloudflare Worker are now proxied by worker.js on the same
 * origin, so no client-side URL rewriting is needed. Kept as a no-op so old
 * cached HTML pages that still load this file keep working. */
