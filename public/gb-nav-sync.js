/* gb-nav-sync.js - teach an existing rail (Board, Terminal bundle) the shared list.
 *
 * Those pages keep the app's original sidebar, so they do not get the shell rail.
 * They load instead:
 *
 *   <script src="/gb-shell.js" data-sync-only></script>
 *   <script src="/gb-nav-sync.js"></script>
 *
 * gb-shell publishes window.GB_PAGES (the same array its own rail renders) and
 * this script appends only the links the old rail does not already have, cloning
 * one of its own anchors so the entries keep the rail's native styling. Add a
 * page to GB_PAGES once and every rail picks it up; nothing is removed.
 *
 * Only page files (`*.html`, the VolumeLens standalone pages) are appended. A new
 * rail gets the sibling pages it is missing, not another app's in-app routes:
 * "/dashboard", "/order-flow" and "/smart-money" are the Terminal SPA's own routes
 * and would only drop the reader into a second application from this rail.
 */
(function () {
  "use strict";

  function norm(href) {
    var s = String(href || "");
    var hashIdx = s.indexOf("#");
    var hash = hashIdx !== -1 ? s.slice(hashIdx).toLowerCase() : "";
    var p = s.split("?")[0].split("#")[0].toLowerCase();
    if (p.length > 1) p = p.replace(/\/+$/, "").replace(/\.html$/, "");
    if (p === "/index") p = "/";
    return (p || "/") + hash;
  }

  function findRail() {
    return document.querySelector("nav.nav-sections") || document.querySelector("nav.sidebar-nav");
  }

  function linkSvg(sample, iconName) {
    var svg = sample && sample.querySelector("svg");
    if (!svg) return null;
    var path = window.GB_ICONS && window.GB_ICONS[iconName];
    if (!path) return svg;
    svg.innerHTML = path;
    svg.setAttribute("fill", "none");
    return svg;
  }

  function mount() {
    var nav = findRail();
    if (!nav || !window.GB_PAGES) return;

    var onBundle = nav.classList.contains("nav-sections");
    var have = {};
    Array.prototype.forEach.call(nav.querySelectorAll("a[href]"), function (a) {
      have[norm(a.getAttribute("href"))] = true;
    });

    var sample = nav.querySelector("a.nav-item");
    var labelSample = nav.querySelector(".nav-section-label");
    var here = norm(location.pathname);
    var added = 0;
    var label = null;

    window.GB_PAGES.forEach(function (page) {
      if (!page || page.group || !page.href) return;
      /* page files only - see the note at the top of the file */
      if (!/\.html(?:[?#]|$)/i.test(page.href)) return;
      var key = norm(page.href);
      if (have[key] || key === here) return;

      var a;
      if (sample) {
        a = sample.cloneNode(true);
        a.removeAttribute("id");
        a.removeAttribute("data-nav");
        a.removeAttribute("data-tour");
        a.removeAttribute("aria-current");
        a.setAttribute("href", page.href);
        a.setAttribute("title", page.label);
        a.setAttribute("data-gb-nav", "1");
        var span = a.querySelector("span");
        if (span) span.textContent = page.label;
        linkSvg(a, page.icon);
      } else {
        a = document.createElement("a");
        a.className = "nav-item";
        a.href = page.href;
        a.title = page.label;
        var s = document.createElement("span");
        s.textContent = page.label;
        a.appendChild(s);
      }

      if (onBundle && !label && labelSample) {
        label = labelSample.cloneNode(false);
        label.textContent = "Grow Better";
        nav.appendChild(label);
      }
      nav.appendChild(a);
      have[key] = true;
      added += 1;
    });

    if (added) nav.setAttribute("data-gb-synced", String(added));
  }

  /* The bundle re-renders its rail, so keep the extra links present. */
  function watch() {
    var nav = findRail();
    if (!nav || !window.MutationObserver) return;
    var busy = false;
    var pending = false;
    new MutationObserver(function () {
      if (busy) return;
      if (pending) return;
      pending = true;
      setTimeout(function () {
        pending = false;
        busy = true;
        try { mount(); } finally { setTimeout(function () { busy = false; }, 0); }
      }, 100);
    }).observe(nav, { childList: true });
  }

  /* gb-shell asks /api/gb-pages for the pages that exist and extends the list, so
   * a page added later is appended here too. */
  document.addEventListener("gb:pages", function () { mount(); });

  function mountTopbarIndices() {
    if (location.search.indexOf("embed=1") !== -1 || location.pathname.indexOf("/order-flow") !== -1) return;
    var hdr = document.querySelector("header");
    if (!hdr) {
      var brand = document.querySelector("a[href='/dashboard']");
      if (brand) hdr = brand.closest("header, div.flex");
    }
    if (!hdr || document.getElementById("gb-topbar-indices")) return;
    if ((hdr.textContent || "").indexOf("NIFTY") !== -1 && (hdr.textContent || "").indexOf("BANKNIFTY") !== -1) return;
    var box = document.createElement("div");
    box.id = "gb-topbar-indices";
    box.style.cssText = "display:inline-flex;align-items:center;gap:8px;margin-left:12px;font-family:'JetBrains Mono',monospace;font-size:12px;flex-shrink:0;";
    box.innerHTML =
      '<span id="gb-idx-nifty" style="display:inline-flex;align-items:center;gap:5px;padding:4px 9px;border-radius:8px;border:1px solid #e2e8f0;background:#f8fafc;color:#0f172a;font-weight:700;">NIFTY <span data-p>—</span> <span data-c style="font-size:11px;"></span></span>' +
      '<span id="gb-idx-bank" style="display:inline-flex;align-items:center;gap:5px;padding:4px 9px;border-radius:8px;border:1px solid #e2e8f0;background:#f8fafc;color:#0f172a;font-weight:700;">BANKNIFTY <span data-p>—</span> <span data-c style="font-size:11px;"></span></span>';
    var cashPill = hdr.querySelector("[id*='cash'], [class*='cash']") || hdr.firstElementChild;
    if (cashPill && cashPill.parentElement === hdr) {
      hdr.insertBefore(box, cashPill.nextSibling);
    } else {
      hdr.appendChild(box);
    }
    function refreshIndices() {
      fetch("/api/instruments/watchlist?symbols=NIFTY,BANKNIFTY")
        .then(function (r) { return r.json(); })
        .then(function (d) {
          var list = Array.isArray(d) ? d : ((d && (d.data || d.instruments || d.watchlist)) || []);
          list.forEach(function (item) {
            var sym = String(item.symbol || "").toUpperCase();
            var el = sym === "NIFTY" ? document.getElementById("gb-idx-nifty") : (sym === "BANKNIFTY" ? document.getElementById("gb-idx-bank") : null);
            if (!el) return;
            var q = item.quote || item;
            var price = Number(q.price || q.ltp || q.lastPrice || 0);
            var chg = Number(q.changePct != null ? q.changePct : (q.pChange != null ? q.pChange : (q.change_pct != null ? q.change_pct : 0)));
            if (price > 0) {
              el.querySelector("[data-p]").textContent = price.toLocaleString("en-IN", { maximumFractionDigits: 2 });
              var cel = el.querySelector("[data-c]");
              cel.textContent = (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%";
              cel.style.color = chg >= 0 ? "#059669" : "#dc2626";
            }
          });
        })
        .catch(function () {});
    }
    refreshIndices();
    setInterval(refreshIndices, 5000);
  }

  function applyEmbedChrome() {
    var isEmbed = (location.search.indexOf("embed=1") !== -1) || (window.self !== window.top);
    if (!isEmbed) return;
    if (!document.getElementById("gb-embed-hide-chrome")) {
      var st = document.createElement("style");
      st.id = "gb-embed-hide-chrome";
      st.textContent = [
        "aside, nav.nav-sections, .gb-rail, .gb-top, [data-gb-hide-embed='1'], div.w-20.shrink-0 { display: none !important; width: 0 !important; min-width: 0 !important; }",
        "html, body, #root, #root > div, #root > div > div, main, .fnob, .fnob-page { padding-left: 0 !important; padding-top: 0 !important; margin-left: 0 !important; margin-top: 0 !important; left: 0 !important; max-width: 100% !important; }",
        "main { flex: 1 1 auto !important; width: 100% !important; min-width: 0 !important; }",
        "main .main-content-inner { padding: 12px 16px 32px !important; max-width: 100% !important; width: 100% !important; margin: 0 !important; }",
        "main .max-w-7xl, main .mx-auto { max-width: 100% !important; width: 100% !important; margin-left: 0 !important; margin-right: 0 !important; }",
        "body { padding: 0 !important; margin: 0 !important; overflow-x: hidden !important; }"
      ].join("\n");
      (document.head || document.documentElement).appendChild(st);
    }
    var markOuterBar = function () {
      var tut = document.querySelector("a[href='/tutorials']");
      if (tut) {
        var bar = tut.parentElement;
        while (bar && bar !== document.body && bar.id !== "root") {
          var rect = bar.getBoundingClientRect();
          var txt = bar.textContent || "";
          if (rect.height > 20 && rect.height <= 80 && (txt.indexOf("Coins") !== -1 || txt.indexOf("Market") !== -1 || txt.indexOf("GrowBetter") !== -1)) {
            bar.setAttribute("data-gb-hide-embed", "1");
            bar.style.setProperty("display", "none", "important");
            break;
          }
          bar = bar.parentElement;
        }
      }
      var mainEl = document.querySelector("main");
      var cur = mainEl;
      while (cur && cur !== document.body) {
        cur.style.setProperty("padding-left", "0px", "important");
        cur.style.setProperty("margin-left", "0px", "important");
        cur.style.setProperty("padding-top", "0px", "important");
        cur.style.setProperty("margin-top", "0px", "important");
        cur = cur.parentElement;
      }
      // Hide Start here / Coins / YouTube promo cards inside embedded pages (lightweight check)
      if (!document.body.dataset.gbPromoChecked || document.body.dataset.gbPromoPath !== location.pathname) {
        document.body.dataset.gbPromoChecked = "1";
        document.body.dataset.gbPromoPath = location.pathname;
        document.querySelectorAll("section, a, button").forEach(function (el) {
          if (el.closest && el.closest(".csp-surface")) return;
          var t = el.textContent || "";
          if (el.tagName === "SECTION" && t.indexOf("Start here") !== -1 && t.indexOf("coins when you finish") !== -1) {
            el.style.setProperty("display", "none", "important");
          } else if ((el.tagName === "BUTTON" || el.tagName === "A") && (t.indexOf("Coins") !== -1 || t.indexOf("YouTube") !== -1) && t.length < 40) {
            el.style.setProperty("display", "none", "important");
          }
        });
      }
    };
    markOuterBar();
    setInterval(markOuterBar, 1500);
  }

  function start() {
    applyEmbedChrome();
    mount();
    mountTopbarIndices();
    watch();
    /* React mounts after DOMContentLoaded; retry briefly while the rail appears. */
    var tries = 0;
    var timer = setInterval(function () {
      tries += 1;
      mountTopbarIndices();
      var nav = findRail();
      if (nav) {
        mount();
        watch();
        clearInterval(timer);
      } else if (tries > 40) {
        clearInterval(timer);
      }
    }, 250);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
