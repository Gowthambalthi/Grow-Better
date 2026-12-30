/* Grow Better live-data bridge for the static Cloudflare Worker page.
 * On workers.dev only, API calls are sent to the current public tunnel
 * (Pinggy). Localhost and all other hosts keep normal relative /api calls.
 */
(function () {
  try {
    var host = location.hostname || '';
    if (!/(^|\.)workers\.dev$/i.test(host)) return;

    var base = '';
    try {
      var xhr = new XMLHttpRequest();
      xhr.open('GET', 'https://raw.githubusercontent.com/Gowthambalthi/Grow-Better/main/public/live-link.json?ts=' + Date.now(), false);
      xhr.send(null);
      if (xhr.status === 200) {
        var data = JSON.parse(xhr.responseText);
        if (data && typeof data.base === 'string' && /^https:\/\//i.test(data.base)) {
          base = data.base.replace(/\/+$/, '');
        }
      }
    } catch (e) {}

    if (!base) {
      console.warn('Grow Better: live tunnel URL not available yet.');
      return;
    }
    window.__GB_LIVE_BASE__ = base;

    function rewrite(url) {
      if (typeof url !== 'string') return url;
      if (url.indexOf('/api/') === 0) return base + url;
      if (url.indexOf('api/') === 0) return base + '/' + url;
      return url;
    }

    var origFetch = window.fetch;
    if (typeof origFetch === 'function') {
      window.fetch = function (input, init) {
        if (typeof input === 'string') {
          input = rewrite(input);
        } else if (input && typeof input.url === 'string') {
          var next = rewrite(input.url);
          if (next !== input.url) input = new Request(next, input);
        }
        return origFetch.call(this, input, init);
      };
    }

    var origOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
      var args = Array.prototype.slice.call(arguments);
      if (typeof url === 'string') args[1] = rewrite(url);
      return origOpen.apply(this, args);
    };

    try {
      var origEventSource = window.EventSource;
      if (typeof origEventSource === 'function') {
        window.EventSource = function (url, cfg) {
          return new origEventSource(rewrite(String(url)), cfg);
        };
        window.EventSource.prototype = origEventSource.prototype;
      }
    } catch (e) {}
  } catch (e) {}
})();
