/* Grow Better shell - one sidebar + one top bar for every page that is not the
 * main terminal (final.html) or the Board (board.html), which already carry a rail.
 *
 * Drop it in before </body>:
 *   <script src="/gb-shell.js" data-hide=".topbar"></script>
 *
 *   data-title  ignored by the bar (it always reads Grow Better); still accepted so
 *               existing tags keep working
 *   data-hide   comma separated selectors of the page's own header/nav to remove,
 *               so the page does not show two brands and two navigations
 *   data-sync-only  publish GB_PAGES/GB_ICONS for a page that has its own rail
 *
 * Layout: the rail is fixed on the left, the top bar fixed across the top, and the
 * page body gets matching padding, so nothing in the page has to know about it.
 */
(function () {
  if (window.__GB_SHELL__) return;
  window.__GB_SHELL__ = true;

  var script = document.currentScript || (function () {
    var all = document.getElementsByTagName("script");
    return all[all.length - 1];
  })();
  var cfg = (script && script.dataset) || {};
  var COLLAPSED_KEY = "gb.rail.collapsed";
  var RAIL_W = 236;
  var RAIL_W_MINI = 72;
  var TOP_H = 58;

  /* ---------------------------------------------------------------- pages ---
   * One list drives both the rail and the route matching, so a page added here
   * is linked (and highlighted) everywhere at once. */
  /* The Grow Better app's own sidebar, word for word: Dashboard, then Scan /
   * Analyze / F&O / Trade. The satellite pages carry this rail, so clicking one
   * of these opens that section of the app. */
  var PAGES = [
    { id: "core-strategies", label: "3 Core Strategies", href: "/board.html", icon: "bolt" },
    { id: "premium-strategy-1", label: "Premium Strategy 1", href: "/premium-strategy-1.html", icon: "target", ai: true },
    { id: "strategy-history", label: "Strategy History", href: "/strategy-history.html", icon: "history" },
    { id: "news", label: "News & Events", href: "/news.html", icon: "news" },
    { id: "portfolio-board", label: "Portfolio (GrowBetter)", href: "/board.html#portfolio", icon: "arrows" },
    { id: "orders-board", label: "Orders", href: "/board.html#orders", icon: "list" },
    { id: "positions-board", label: "Positions", href: "/board.html#positions", icon: "candles" },
    { id: "holdings-board", label: "Stock Holdings", href: "/board.html#stock-holdings", icon: "layers" },

    { group: "Scan" },
    { id: "scanner", label: "Custom Scanner", href: "/custom-scanner", icon: "search", ai: true },
    { id: "rocket-sniper", label: "Rocket & Sniper", href: "/scanner", icon: "bolt" },
    { id: "delivery-scanner", label: "Delivery Scanner", href: "/delivery-scanner.html", icon: "box" },
    { id: "market-pulse", label: "Market Pulse", href: "/market-pulse", icon: "activity" },
    { id: "smart-money", label: "Smart Money", href: "/smart-money", icon: "grid" },

    { group: "Analyze" },
    { id: "charts", label: "Charts", href: "/order-flow", icon: "candles", ai: true },
    { id: "mentor", label: "AI Mentor", href: "/mentor", icon: "cap", ai: true },
    { id: "deepview", label: "DeepView", href: "/research", icon: "filesearch", ai: true },

    { group: "F&O" },
    { id: "options-lens", label: "Options Lens", href: "/fno-command-center", icon: "target", ai: true },
    { id: "strategy-builder", label: "Strategy Builder", href: "/fno-strategy-builder", icon: "grid2" },
    { id: "fno-brain", label: "F&O Brain", href: "/fno-brain", icon: "brain" },

    { group: "Trade" },
    { id: "portfolio", label: "Portfolio", href: "/portfolio", icon: "arrows" }
  ];
  /* The one list every rail reads from. Board and Terminal load this file with
   * data-sync-only and gb-nav-sync.js appends whatever they are missing. */
  window.GB_PAGES = PAGES;

  var ICONS = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/>',
    pulse: '<path d="M3 12h4l2.5-7L13 19l3-7h5"/>',
    terminal: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M13 15h4"/>',
    radar: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12 19 6"/>',
    history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
    box: '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
    bolt: '<path d="M13 2 4 14h6l-1 8 9-12h-6l1-8Z"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/>',
    activity: '<path d="M3 12h3l2-5 3 10 2.5-6 2 3h5.5"/>',
    map: '<path d="M9 3 3 5.5v15L9 18l6 3 6-2.5v-15L15 6 9 3Z"/><path d="M9 3v15M15 6v15"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"/>',
    news: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 8h10M7 12h10M7 16h6"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    candles: '<path d="M7 4v3m0 10v3M7 7h0M4.5 7h5v10h-5zM17 2v4m0 12v4M14.5 6h5v12h-5z"/>',
    gauge: '<path d="M12 21a9 9 0 1 1 9-9"/><path d="m12 12 4.5-4.5"/><circle cx="12" cy="12" r="1.6"/>',
    search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    cap: '<path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z"/><path d="M22 10v6"/><path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5"/>',
    filesearch: '<path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M4.268 21a2 2 0 0 0 1.727 1H18a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v3"/><path d="m9 18-1.5-1.5"/><circle cx="5" cy="14" r="3"/>',
    target: '<circle cx="12" cy="12" r="9"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21"/><circle cx="12" cy="12" r="2.6"/>',
    grid2: '<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/><rect x="3" y="13" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>',
    brain: '<path d="M12 5a3 3 0 0 0-6 0v.5A3.5 3.5 0 0 0 4 9v1a3 3 0 0 0 1 2.2A3 3 0 0 0 6 18a3 3 0 0 0 6 0Z"/><path d="M12 5a3 3 0 0 1 6 0v.5A3.5 3.5 0 0 1 20 9v1a3 3 0 0 1-1 2.2A3 3 0 0 1 18 18a3 3 0 0 1-6 0Z"/>',
    arrows: '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>'
  };

  window.GB_ICONS = ICONS;

  function icon(name) {
    return '<svg class="gb-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
      (ICONS[name] || ICONS.grid) + "</svg>";
  }

  /* ---------------------------------------------------------- route match ---
   * "/custom-scanner.html" and "/custom-scanner" are the same page; "/" only
   * matches itself. */
  function norm(p) {
    p = String(p || "/").split("?")[0].split("#")[0];
    if (p === "" || p === "/index.html") return "/";
    p = p.replace(/\/index\.html$/, "/");
    if (p.length > 1) p = p.replace(/\/+$/, "").replace(/\.html$/, "");
    return p.toLowerCase();
  }
  var here = norm(location.pathname);
  function isActive(page) {
    var target = norm(page.href);
    var at = norm(location.pathname);
    if (target === "/") return at === "/" || at === "/dashboard";
    return at === target;
  }

  /* ---------------------------------------------------------------- style --- */
  var CSS = [
    ":root{--gb-rail-w:" + RAIL_W + "px;--gb-top-h:" + TOP_H + "px;",
    "--gb-rail-bg:#FFFFFF;--gb-rail-bg-2:#F1F5F9;--gb-rail-line:#E2E8F0;",
    "--gb-rail-ink:#0F172A;--gb-rail-muted:#64748B;--gb-accent:#00A86B;--gb-top-bg:#FFFFFF;}",
    "html.gb-has-shell body{padding-left:var(--gb-rail-w)!important;padding-top:var(--gb-top-h)!important;",
    "min-height:100vh;}",
    "html.gb-rail-mini{--gb-rail-w:" + RAIL_W_MINI + "px;}",

    ".gb-rail{position:fixed;z-index:9000;inset:0 auto 0 0;width:var(--gb-rail-w);background:var(--gb-rail-bg);",
    "border-right:1px solid var(--gb-rail-line);display:flex;flex-direction:column;color:var(--gb-rail-ink);",
    "font-family:'DM Sans','IBM Plex Sans',system-ui,-apple-system,'Segoe UI',sans-serif;",
    "overflow:hidden;}",
    ".gb-brand{display:flex;align-items:center;gap:10px;padding:14px 16px 12px;text-decoration:none;color:inherit;flex:none;border-bottom:1px solid var(--gb-rail-line);}",
    ".gb-brand img{width:30px;height:30px;object-fit:contain;flex:none;}",
    ".gb-brand-txt{display:flex;flex-direction:column;line-height:1.05;white-space:nowrap;}",
    ".gb-brand-txt b{font-size:14.5px;letter-spacing:.14em;font-weight:700;color:#0F172A;}",
    ".gb-brand-txt b i{font-style:normal;color:var(--gb-accent);}",
    ".gb-brand-txt span{font-size:9.5px;letter-spacing:.18em;color:var(--gb-rail-muted);text-transform:uppercase;margin-top:3px;}",

    ".gb-nav{flex:1;overflow-y:auto;overflow-x:hidden;padding:6px 8px 10px;scrollbar-width:thin;}",
    ".gb-nav::-webkit-scrollbar{width:6px;}",
    ".gb-nav::-webkit-scrollbar-thumb{background:#CBD5E1;border-radius:3px;}",
    ".gb-sec{font-size:9.5px;letter-spacing:.14em;text-transform:uppercase;color:#94A3B8;font-weight:700;padding:14px 10px 6px;white-space:nowrap;}",
    ".gb-link{display:flex;align-items:center;gap:10px;padding:8px 10px;border-radius:8px;color:#334155;",
    "text-decoration:none;font-size:13px;font-weight:500;line-height:1.2;position:relative;white-space:nowrap;}",
    ".gb-link:hover{background:var(--gb-rail-bg-2);color:#0F172A;}",
    ".gb-link.on{background:rgba(0,168,107,.12);color:#059669;font-weight:700;}",
    ".gb-link.on::before{content:'';position:absolute;left:-8px;top:6px;bottom:6px;width:3px;border-radius:0 3px 3px 0;background:var(--gb-accent);}",
    ".gb-link.on .gb-ico{color:var(--gb-accent);}",
    ".gb-ico{width:17px;height:17px;flex:none;opacity:.88;}",
    ".gb-split{margin-left:auto;font-size:9.5px;padding:1px 5px;border-radius:4px;background:#F1F5F9;color:#64748B;}",
    ".gb-ai{font-style:normal;font-size:8.5px;font-weight:800;letter-spacing:.02em;color:#7C3AED;",
    "background:rgba(124,58,237,.12);border:1px solid rgba(124,58,237,.24);border-radius:4px;",
    "padding:0 3px;line-height:13px;margin-left:6px;}",

    ".gb-foot{flex:none;border-top:1px solid var(--gb-rail-line);padding:8px;display:flex;align-items:center;gap:6px;}",
    ".gb-mini{margin-left:auto;background:#F8FAFC;border:1px solid var(--gb-rail-line);color:#475569;",
    "width:28px;height:28px;border-radius:6px;cursor:pointer;display:grid;place-items:center;}",
    ".gb-mini:hover{color:#0F172A;border-color:#CBD5E1;}",
    ".gb-mini svg{width:13px;height:13px;}",
    "html.gb-rail-mini .gb-brand-txt,html.gb-rail-mini .gb-sec,html.gb-rail-mini .gb-link span,",
    "html.gb-rail-mini .gb-ai,html.gb-rail-mini .gb-split{display:none;}",
    "html.gb-rail-mini .gb-link{justify-content:center;padding:9px 0;}",
    "html.gb-rail-mini .gb-brand{justify-content:center;padding:14px 0 12px;}",
    "html.gb-rail-mini .gb-mini{margin:0 auto;}",
    "html.gb-rail-mini .gb-mini svg{transform:rotate(180deg);}",

    ".gb-top{position:fixed;z-index:9100;top:0;left:var(--gb-rail-w);right:0;height:var(--gb-top-h);",
    "background:var(--gb-top-bg);border-bottom:1px solid var(--gb-rail-line);display:flex;align-items:center;",
    "gap:12px;padding:0 16px;color:#0F172A;font-family:'DM Sans','IBM Plex Sans',system-ui,-apple-system,'Segoe UI',sans-serif;}",
    ".gb-burger{display:none;background:none;border:1px solid #E2E8F0;border-radius:6px;color:#334155;",
    "width:30px;height:30px;cursor:pointer;place-items:center;}",
    ".gb-crumb{display:flex;align-items:baseline;gap:9px;min-width:0;}",
    ".gb-crumb b{font-size:14px;font-weight:700;color:#059669;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:38vw;}",
    ".gb-crumb span{font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:#64748B;white-space:nowrap;}",
    ".gb-top-right{margin-left:auto;display:flex;align-items:center;gap:10px;}",
    ".gb-idx{display:flex;align-items:center;gap:12px;font-size:11.5px;padding:5px 11px;border-radius:7px;",
    "background:#F8FAFC;border:1px solid #E2E8F0;white-space:nowrap;color:#0F172A;}",
    ".gb-idx em{font-style:normal;color:#64748B;letter-spacing:.06em;font-size:10px;font-weight:600;margin-right:5px;}",
    ".gb-idx b{font-weight:600;font-variant-numeric:tabular-nums;}",
    ".gb-idx .up{color:#059669;}.gb-idx .down{color:#DC2626;}",
    ".gb-idx .sep{width:1px;height:14px;background:#E2E8F0;}",
    ".gb-cash{display:inline-flex;align-items:center;gap:6px;font-size:11.5px;padding:5px 10px;border-radius:7px;",
    "background:rgba(0,168,107,.08);border:1px solid rgba(0,168,107,.25);color:#059669;font-weight:600;white-space:nowrap;}",
    ".gb-chip{display:inline-flex;align-items:center;gap:6px;font-size:11px;padding:5px 10px;border-radius:20px;",
    "background:#F8FAFC;border:1px solid #E2E8F0;color:#334155;white-space:nowrap;}",
    ".gb-dot{width:6px;height:6px;border-radius:50%;background:#94A3B8;}",
    ".gb-dot.open{background:#10B981;box-shadow:0 0 0 3px rgba(16,185,129,.16);}",
    ".gb-dot.closed{background:#EF4444;box-shadow:0 0 0 3px rgba(239,68,68,.14);}",
    ".gb-clock{font-size:11px;color:#64748B;font-variant-numeric:tabular-nums;white-space:nowrap;}",
    ".gb-btn{background:#F8FAFC;border:1px solid #E2E8F0;color:#334155;font-size:11.5px;font-weight:600;padding:6px 11px;",
    "border-radius:7px;cursor:pointer;font-family:inherit;}",
    ".gb-btn:hover{border-color:#00A86B;color:#059669;}",
    ".gb-backdrop{position:fixed;inset:0;background:rgba(15,23,42,.35);z-index:8900;display:none;}",
    "html.gb-drawer .gb-backdrop{display:block;}",


    "@media(max-width:900px){",
    "html.gb-has-shell body{padding-left:0!important;}",
    ".gb-rail{transform:translateX(-100%);width:" + RAIL_W + "px;box-shadow:0 0 40px rgba(0,0,0,.5);}",
    "html.gb-drawer .gb-rail{transform:none;}",
    ".gb-top{left:0;}",
    ".gb-burger{display:grid;}",
    ".gb-crumb span{display:none;}",
    ".gb-idx{display:none;}",
    ".gb-clock{display:none;}",
    "}"
  ].join("");

  /* data-hide: remove the page's own header/nav row, so embedding it (or giving
   * it the shell) never shows two navigations. */
  function applyHide() {
    if (!cfg.hide) return;
    var hide = document.createElement("style");
    hide.textContent = cfg.hide.split(",").map(function (s) {
      return s.trim() + "{display:none!important}";
    }).join("");
    document.head.appendChild(hide);
  }

  /* ------------------------------------------------------------- skeleton --- */
  var navEl = null;

  function railLinksHtml() {
    return PAGES.map(function (p) {
      if (p.group) return '<div class="gb-sec">' + p.group + "</div>";
      var on = isActive(p) ? " on" : "";
      var cur = isActive(p) ? ' aria-current="page"' : "";
      var ai = p.ai ? '<i class="gb-ai">AI</i>' : "";
      return '<a class="gb-link' + on + '" href="' + p.href + '"' + cur +
        ' title="' + p.label + '">' + icon(p.icon) + "<span>" + p.label + "</span>" + ai + "</a>";
    }).join("");
  }

  function renderRail() {
    if (navEl) navEl.innerHTML = railLinksHtml();
  }

  function build() {
    var style = document.createElement("style");
    style.id = "gb-shell-style";
    style.textContent = CSS;
    document.head.appendChild(style);

    applyHide();

    var rail = document.createElement("aside");
    rail.className = "gb-rail";
    rail.id = "gbRail";
    rail.innerHTML =
      '<a class="gb-brand" href="/board">' +
        '<img src="/logo.png" alt="Grow Better">' +
        '<span class="gb-brand-txt"><b>GROW <i>BETTER</i></b><span>Trading Desk</span></span>' +
      "</a>" +
      '<nav class="gb-nav" aria-label="Grow Better sections">' + railLinksHtml() + "</nav>" +
      '<div class="gb-foot">' +
        '<button class="gb-mini" id="gbMini" title="Collapse sidebar" aria-label="Collapse sidebar">' +
          '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"/></svg>' +
        "</button>" +
      "</div>";

    /* One brand, nothing else: the bar never shows a page name, so no page can
     * read like a second product beside the Grow Better rail. */
    var top = document.createElement("header");
    top.className = "gb-top";
    top.innerHTML =
      '<button class="gb-burger" id="gbBurger" aria-label="Open menu">' +
        '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>' +
      "</button>" +
      '<div class="gb-crumb"><b>Grow Better</b></div>' +
      '<div class="gb-top-right">' +
        '<div class="gb-idx" id="gbIdx"></div>' +
        '<span class="gb-cash" id="gbCash">Cash: —</span>' +
        '<span class="gb-chip" id="gbStatus"><i class="gb-dot" id="gbDot"></i><span id="gbStatusTxt">—</span></span>' +
        '<span class="gb-clock" id="gbClock">—</span>' +
        '<button class="gb-btn" id="gbRefresh" title="Reload this page">Refresh</button>' +
      "</div>";

    var back = document.createElement("div");
    back.className = "gb-backdrop";
    back.id = "gbBackdrop";

    navEl = rail.querySelector(".gb-nav");

    document.body.appendChild(back);
    document.body.appendChild(rail);
    document.body.appendChild(top);

    document.documentElement.classList.add("gb-has-shell");

    try {
      if (localStorage.getItem(COLLAPSED_KEY) === "1") {
        document.documentElement.classList.add("gb-rail-mini");
      }
    } catch (e) {}

    document.getElementById("gbMini").addEventListener("click", function () {
      var mini = document.documentElement.classList.toggle("gb-rail-mini");
      try { localStorage.setItem(COLLAPSED_KEY, mini ? "1" : "0"); } catch (e) {}
    });
    document.getElementById("gbBurger").addEventListener("click", function () {
      document.documentElement.classList.add("gb-drawer");
    });
    back.addEventListener("click", function () {
      document.documentElement.classList.remove("gb-drawer");
    });
    document.getElementById("gbRefresh").addEventListener("click", function () {
      location.reload();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") document.documentElement.classList.remove("gb-drawer");
    });

    clock();
    setInterval(clock, 15000);
    tickers();
    setInterval(tickers, 30000);
  }

  function istNow() {
    return new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
  }

  function clock() {
    var el = document.getElementById("gbClock");
    if (!el) return;
    var d = istNow();
    var hh = String(d.getHours()).padStart(2, "0");
    var mm = String(d.getMinutes()).padStart(2, "0");
    el.textContent = hh + ":" + mm + " IST";
  }

  function num(v, digits) {
    var n = Number(v);
    if (!isFinite(n)) return "—";
    return n.toLocaleString("en-IN", {
      minimumFractionDigits: digits == null ? 2 : digits,
      maximumFractionDigits: digits == null ? 2 : digits
    });
  }

  /* NIFTY / BANKNIFTY in the top bar, from the same endpoint the Board uses.
   * Anything missing renders as an em dash - no invented numbers. */
  function tickers() {
    var box = document.getElementById("gbIdx");
    if (!box) return;
    fetch("/api/market/indices", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var list = (d && (d.indices || d.data)) || [];
        var want = ["NIFTY 50", "NIFTY BANK"];
        var parts = want.map(function (name) {
          var row = null;
          for (var i = 0; i < list.length; i++) {
            var s = String(list[i].symbol || list[i].index || list[i].name || "").toUpperCase();
            if (s === name || s.indexOf(name) === 0) { row = list[i]; break; }
          }
          var label = name === "NIFTY 50" ? "NIFTY" : "BANKNIFTY";
          if (!row) return "<span><em>" + label + "</em><b>—</b></span>";
          var pct = row.pChange != null ? Number(row.pChange) : (row.percentChange != null ? Number(row.percentChange) : null);
          var cls = pct == null ? "" : (pct >= 0 ? "up" : "down");
          var arrow = pct == null ? "" : (pct >= 0 ? "▲ " : "▼ ");
          return "<span><em>" + label + "</em><b>" + num(row.lastPrice != null ? row.lastPrice : row.last_price) +
            '</b> <b class="' + cls + '">' + arrow + (pct == null ? "—" : Math.abs(pct).toFixed(2) + "%") + "</b></span>";
        });
        box.innerHTML = parts.join('<i class="sep"></i>');
      })
      .catch(function () {
        box.innerHTML = "<span><em>NIFTY</em><b>—</b></span><i class='sep'></i><span><em>BANKNIFTY</em><b>—</b></span>";
      });

    fetch("/api/market/market-status", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var open = !!(d && (d.isOpen || String(d.status).toLowerCase() === "open"));
        var dot = document.getElementById("gbDot");
        var txt = document.getElementById("gbStatusTxt");
        if (dot) dot.className = "gb-dot " + (open ? "open" : "closed");
        if (txt) txt.textContent = (d && (d.label || d.status)) || (open ? "Market Open" : "Market Closed");
      })
      .catch(function () {});

    fetch("/api/broker/angelone/funds", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var el = document.getElementById("gbCash");
        if (!el) return;
        var f = (d && d.funds) || d || {};
        var cash = f.availablecash != null ? f.availablecash : (d && d.data && d.data.availablecash);
        if (cash != null) {
          el.textContent = "Cash: ₹" + num(cash, 0);
        }
      })
      .catch(function () {});
  }

  /* data-sync-only or embedded inside board.html (?embed=1 / iframe): do not inject a second rail/topbar. */
  var isEmbed = (location.search.indexOf("embed=1") !== -1) || (window.self !== window.top);
  if (cfg.syncOnly != null || isEmbed) return;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", build);
  } else {
    build();
  }

  /* Global live-call popup on any Grow Better page (strategy-history.html runs its own) */
  if (location.pathname.indexOf("strategy-history") === -1 && location.search.indexOf("chartonly=1") === -1) {
    var _gbSeenIds = null;
    function _gbChartUrl(c) {
      var q = new URLSearchParams({ sym: c.symbol || "", chartonly: "1" });
      if (c.entry_price > 0 && c.stop_loss > 0) {
        q.set("side", c.side || "LONG");
        q.set("entry", String(c.entry_price));
        q.set("sl", String(c.stop_loss));
        if (c.target_price > 0) q.set("target", String(c.target_price));
        if (c.date) q.set("date", String(c.date));
        if (c.time) q.set("time", String(c.time));
        if (c.status) q.set("status", String(c.status));
        if (c.strategy_name || c.strategy_label || c.strategy_id) q.set("strat", String(c.strategy_name || c.strategy_label || c.strategy_id));
      }
      return "/smart.html?" + q.toString();
    }
    function _gbShowToast(c) {
      var wrap = document.getElementById("gbGlobalCallPopups");
      if (!wrap) {
        wrap = document.createElement("div");
        wrap.id = "gbGlobalCallPopups";
        wrap.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:99999;display:flex;flex-direction:column;gap:10px;max-width:360px;";
        document.body.appendChild(wrap);
      }
      var url = _gbChartUrl(c);
      var card = document.createElement("div");
      card.style.cssText = "background:#0f172a;color:#f8fafc;border-radius:12px;padding:12px 14px;box-shadow:0 12px 28px rgba(0,0,0,.35);border-left:4px solid " + (c.side === "SHORT" ? "#ef4444" : "#10b981") + ";cursor:pointer;font-family:Inter,system-ui,sans-serif;";
      card.innerHTML =
        '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:4px">' +
          '<div style="font-size:13px;font-weight:800">' + (c.side || "") + " " + (c.symbol || "") + " · " + (c.strategy_name || c.strategy_id || "") + "</div>" +
          '<button type="button" style="background:none;border:none;color:#94a3b8;font-size:16px;cursor:pointer;padding:0 2px" onclick="event.stopPropagation();this.parentNode.parentNode.remove()">×</button>' +
        "</div>" +
        '<div style="font-size:11.5px;color:#cbd5e1;margin-bottom:6px">Entry ₹' + c.entry_price + " | SL ₹" + c.stop_loss + (c.target_price ? " | T ₹" + c.target_price : "") + " (" + (c.time || "") + ")</div>" +
        '<div style="display:flex;justify-content:space-between;font-size:11px"><span style="color:#34d399;font-weight:700">' + (c.time || "LIVE") + ' IST</span><span style="color:#38bdf8;font-weight:700">Chart ↗</span></div>';
      card.onclick = function () { window.open(url, "_blank", "noopener,noreferrer"); };
      wrap.appendChild(card);
      while (wrap.children.length > 4) wrap.firstElementChild.remove();
      setTimeout(function () { if (card.parentNode) card.remove(); }, 20000);
    }
    setInterval(function () {
      fetch("/api/strategies/live-history?lite=1", { cache: "no-store" })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          var rows = (d && d.today_calls) || [];
          if (_gbSeenIds === null) {
            _gbSeenIds = new Set(rows.map(function (c) { return c.id; }));
            return;
          }
          rows.forEach(function (c) {
            if (c.id && !_gbSeenIds.has(c.id)) {
              _gbSeenIds.add(c.id);
              _gbShowToast(c);
            }
          });
        })
        .catch(function () {});
    }, 5000);
  }
})();
