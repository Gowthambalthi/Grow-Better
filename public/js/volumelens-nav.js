/**
 * public/js/volumelens-nav.js
 * 
 * Unified VolumeLens Navigation, Collapsible Sidebar, and Global AI Mentor Engine.
 * Provides consistent VolumeLens UI architecture across all pages:
 * - Top Header with Live 0ms Angel One feed badge, symbol quick-search (Ctrl+K)
 * - Sleek Collapsible Sidebar with active state and persistence
 * - Global AI Mentor slide-over drawer with speech synthesis and institutional tape analysis
 */

(function () {
  'use strict';

  // Inject CSS Styles for Sidebar and AI Mentor Drawer
  const styleEl = document.createElement('style');
  styleEl.textContent = `
    /* VolumeLens Sidebar & Layout Styles */
    :root {
      --vl-sidebar-width: 240px;
      --vl-sidebar-collapsed: 64px;
      --vl-accent: #00c08b;
      --vl-accent-glow: rgba(0, 192, 139, 0.25);
      --vl-bg-dark: #080f1c;
      --vl-bg-card: #0b1526;
      --vl-border: rgba(255, 255, 255, 0.08);
      --vl-green: #10b981;
      --vl-red: #ef4444;
      --vl-purple: #a855f7;
    }

    body.vl-layout-active {
      display: flex;
      flex-direction: row;
      min-height: 100vh;
      background: var(--vl-bg-dark);
      color: #f8fafc;
      overflow-x: hidden;
    }

    /* Fixed Left Sidebar */
    .vl-sidebar {
      width: var(--vl-sidebar-width);
      min-width: var(--vl-sidebar-width);
      height: 100vh;
      background: #080d1a;
      border-right: 1px solid var(--vl-border);
      position: sticky;
      top: 0;
      left: 0;
      z-index: 900;
      display: flex;
      flex-direction: column;
      transition: width 0.25s cubic-bezier(0.4, 0, 0.2, 1), min-width 0.25s cubic-bezier(0.4, 0, 0.2, 1);
      overflow-y: auto;
      overflow-x: hidden;
      user-select: none;
    }
    .vl-sidebar::-webkit-scrollbar { width: 4px; }
    .vl-sidebar::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.1); border-radius: 4px; }

    .vl-sidebar.collapsed {
      width: var(--vl-sidebar-collapsed);
      min-width: var(--vl-sidebar-collapsed);
    }

    .vl-sidebar-header {
      padding: 16px 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-bottom: 1px solid var(--vl-border);
      min-height: 60px;
    }
    .vl-brand {
      display: flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      color: #fff;
    }
    .vl-logo-badge {
      width: 32px;
      height: 32px;
      background: linear-gradient(135deg, #00c08b 0%, #059669 100%);
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 900;
      color: #080f1c;
      font-size: 16px;
      box-shadow: 0 0 16px rgba(0, 192, 139, 0.3);
      flex-shrink: 0;
    }
    .vl-brand-text {
      font-size: 17px;
      font-weight: 800;
      letter-spacing: -0.5px;
      white-space: nowrap;
      transition: opacity 0.2s ease;
    }
    .vl-sidebar.collapsed .vl-brand-text {
      display: none;
    }
    .vl-collapse-btn {
      background: transparent;
      border: 1px solid var(--vl-border);
      color: #94a3b8;
      width: 28px;
      height: 28px;
      border-radius: 6px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: all 0.2s;
    }
    .vl-collapse-btn:hover {
      color: #fff;
      border-color: rgba(255, 255, 255, 0.2);
      background: rgba(255, 255, 255, 0.05);
    }
    .vl-sidebar.collapsed .vl-collapse-btn {
      margin: 0 auto;
    }

    .vl-nav-content {
      padding: 12px 8px;
      flex: 1;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    .vl-nav-group-title {
      font-size: 10px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 1px;
      color: #64748b;
      padding: 0 10px;
      margin-bottom: 4px;
      white-space: nowrap;
    }
    .vl-sidebar.collapsed .vl-nav-group-title {
      text-align: center;
      padding: 0;
      font-size: 8px;
    }

    .vl-nav-link {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 9px 12px;
      border-radius: 8px;
      color: #94a3b8;
      text-decoration: none;
      font-size: 13.5px;
      font-weight: 500;
      transition: all 0.15s ease;
      white-space: nowrap;
      border: 1px solid transparent;
      position: relative;
    }
    .vl-nav-link:hover {
      color: #f8fafc;
      background: rgba(255, 255, 255, 0.04);
      border-color: rgba(255, 255, 255, 0.05);
    }
    .vl-nav-link.active {
      color: #00c08b;
      background: rgba(0, 192, 139, 0.08);
      border-color: rgba(0, 192, 139, 0.25);
      font-weight: 600;
      box-shadow: inset 0 0 12px rgba(0, 192, 139, 0.05);
    }
    .vl-nav-icon {
      font-size: 16px;
      width: 20px;
      text-align: center;
      flex-shrink: 0;
    }
    .vl-nav-label {
      flex: 1;
      transition: opacity 0.2s ease;
    }
    .vl-sidebar.collapsed .vl-nav-label {
      display: none;
    }
    .vl-nav-badge {
      font-size: 9px;
      font-weight: 700;
      padding: 2px 6px;
      border-radius: 10px;
      background: rgba(0, 192, 139, 0.15);
      color: #00c08b;
      border: 1px solid rgba(0, 192, 139, 0.3);
    }
    .vl-sidebar.collapsed .vl-nav-badge {
      display: none;
    }

    /* Main Content Wrapper */
    .vl-main-area {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-width: 0;
      height: 100vh;
      overflow-x: hidden !important;
      overflow-y: auto;
    }
    body.vl-page-chart .vl-main-area {
      overflow: hidden !important;
      height: 100vh !important;
      max-height: 100vh !important;
    }

    /* Top Strip Header */
    .vl-topstrip {
      background: rgba(9, 14, 26, 0.85);
      backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--vl-border);
      padding: 10px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      position: sticky;
      top: 0;
      z-index: 100;
    }
    .vl-top-left {
      display: flex;
      align-items: center;
      gap: 14px;
    }
    .vl-search-box {
      display: flex;
      align-items: center;
      gap: 8px;
      background: #0b1526;
      border: 1px solid var(--vl-border);
      padding: 6px 12px;
      border-radius: 8px;
      width: 280px;
      transition: all 0.2s;
    }
    .vl-search-box:focus-within {
      border-color: var(--vl-accent);
      box-shadow: 0 0 12px var(--vl-accent-glow);
    }
    .vl-search-input {
      background: transparent;
      border: none;
      outline: none;
      color: #f8fafc;
      font-size: 13px;
      width: 100%;
      font-family: inherit;
    }
    .vl-search-input::placeholder { color: #64748b; }
    .vl-search-kbd {
      font-size: 10px;
      font-family: monospace;
      padding: 2px 5px;
      border-radius: 4px;
      background: rgba(255, 255, 255, 0.08);
      color: #94a3b8;
    }

    .vl-top-right {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .vl-live-badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-weight: 600;
      color: var(--vl-green);
      background: rgba(16, 185, 129, 0.1);
      border: 1px solid rgba(16, 185, 129, 0.3);
      padding: 5px 10px;
      border-radius: 20px;
    }
    .vl-live-pulse {
      width: 7px;
      height: 7px;
      background: var(--vl-green);
      border-radius: 50%;
      animation: vl-pulse-anim 1.6s infinite;
    }
    @keyframes vl-pulse-anim {
      0% { transform: scale(0.9); opacity: 1; box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
      70% { transform: scale(1.1); opacity: 0.8; box-shadow: 0 0 0 6px rgba(16, 185, 129, 0); }
      100% { transform: scale(0.9); opacity: 1; box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
    }

    .vl-mentor-top-btn {
      background: linear-gradient(135deg, rgba(168, 85, 247, 0.2) 0%, rgba(5, 150, 105, 0.2) 100%);
      border: 1px solid rgba(168, 85, 247, 0.4);
      color: #d8b4fe;
      font-size: 12.5px;
      font-weight: 600;
      padding: 6px 12px;
      border-radius: 8px;
      cursor: pointer;
      display: flex;
      align-items: center;
      gap: 6px;
      transition: all 0.2s;
    }
    .vl-mentor-top-btn:hover {
      background: linear-gradient(135deg, rgba(168, 85, 247, 0.3) 0%, rgba(5, 150, 105, 0.3) 100%);
      box-shadow: 0 0 14px rgba(168, 85, 247, 0.3);
      color: #fff;
    }

    /* AI Mentor Drawer */
    .vl-drawer-backdrop {
      position: fixed;
      top: 0;
      left: 0;
      width: 100vw;
      height: 100vh;
      background: rgba(0, 0, 0, 0.65);
      backdrop-filter: blur(4px);
      z-index: 1000;
      opacity: 0;
      visibility: hidden;
      transition: all 0.25s ease;
    }
    .vl-drawer-backdrop.active {
      opacity: 1;
      visibility: visible;
    }
    .vl-drawer {
      position: fixed;
      top: 0;
      right: 0;
      transform: translateX(100%);
      visibility: hidden;
      width: 500px;
      max-width: 92vw;
      height: 100vh;
      background: #0a1322;
      border-left: 1px solid var(--vl-border);
      z-index: 1001;
      display: flex;
      flex-direction: column;
      box-shadow: -10px 0 40px rgba(0, 0, 0, 0.8);
      transition: transform 0.3s cubic-bezier(0.16, 1, 0.3, 1), visibility 0.3s;
    }
    .vl-drawer.active {
      transform: translateX(0);
      visibility: visible;
    }
    .vl-drawer-header {
      padding: 18px 22px;
      border-bottom: 1px solid var(--vl-border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      background: rgba(13, 21, 39, 0.6);
    }
    .vl-drawer-title {
      font-size: 18px;
      font-weight: 800;
      color: #fff;
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .vl-drawer-close {
      background: transparent;
      border: none;
      color: #94a3b8;
      font-size: 22px;
      cursor: pointer;
      line-height: 1;
      padding: 4px;
      border-radius: 4px;
      transition: color 0.15s;
    }
    .vl-drawer-close:hover { color: #fff; }
    .vl-drawer-body {
      padding: 22px;
      flex: 1;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    .vl-drawer-card {
      background: var(--vl-bg-card);
      border: 1px solid var(--vl-border);
      border-radius: 12px;
      padding: 16px;
    }
    .vl-card-header-label {
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      color: #94a3b8;
      margin-bottom: 8px;
    }
    .vl-voice-bar {
      display: flex;
      align-items: center;
      gap: 10px;
      background: rgba(168, 85, 247, 0.12);
      border: 1px solid rgba(168, 85, 247, 0.3);
      padding: 10px 14px;
      border-radius: 10px;
    }
    .vl-voice-btn {
      background: var(--vl-purple);
      border: none;
      color: #fff;
      font-weight: 700;
      font-size: 12px;
      padding: 6px 14px;
      border-radius: 6px;
      cursor: pointer;
      display: flex;
      align-items: center;
      gap: 6px;
      transition: all 0.2s;
    }
    .vl-voice-btn:hover { background: #9333ea; }
    .vl-level-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 10px;
      margin-top: 8px;
    }
    .vl-level-box {
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid rgba(255, 255, 255, 0.05);
      border-radius: 8px;
      padding: 10px;
    }
    .vl-level-lbl { font-size: 10px; color: #64748b; text-transform: uppercase; }
    .vl-level-val { font-size: 15px; font-weight: 700; font-family: monospace; color: #f8fafc; margin-top: 2px; }
  `;
  document.head.appendChild(styleEl);

  // Initialize Layout on DOM ready
  document.addEventListener('DOMContentLoaded', initVolumeLensLayout);

  function initVolumeLensLayout() {
    // Only wrap if not already wrapped
    if (document.querySelector('.vl-sidebar')) return;

    // Pages that load /gb-shell.js already have the shared Grow Better rail and
    // top bar. Injecting this sidebar too would show two navigations, so only
    // the AI Mentor drawer (window.openAIMentor) is added there.
    if (window.__GB_SHELL__) {
      createAIMentorDrawer();
      return;
    }

    document.body.classList.add('vl-layout-active');
    if (window.location.pathname.startsWith('/chart')) {
      document.body.classList.add('vl-page-chart');
    }

    // Sidebar navigation structure
    const navSections = [
      {
        title: 'Analyze',
        items: [
          { label: 'Market Pulse', path: '/market-pulse', icon: '⚡', badge: 'Live' },
          { label: 'Sector Map', path: '/sector-map', icon: '🗺️' },
          { label: 'Volume Shockers', path: '/dashboard2', icon: '📊' }
        ]
      },
      {
        title: 'Scanners',
        items: [
          { label: 'Custom Scanner', path: '/custom-scanner', icon: '⚙️', badge: '6 Setups' },
          { label: 'Delivery Scanner', path: '/delivery-scanner', icon: '📦' },
          { label: 'Rocket Breakouts', path: '/scanner?scan=rocket', icon: '🚀' },
          { label: 'Sniper SEA', path: '/scanner?scan=sea', icon: '🎯' }
        ]
      },
      {
        title: 'Order Flow & Terminal',
        items: [
          { label: 'VolumeLens Terminal', path: '/dashboard2', icon: '🖥️' },
          { label: 'Chart & Footprint', path: '/chart/RELIANCE', icon: '📈' },
          { label: 'Stock Lens', path: '/stocks', icon: '🔍' },
          { label: 'Scalping Board', path: '/scalping.html', icon: '⚡' }
        ]
      },
      {
        title: 'Execution & F&O',
        items: [
          { label: 'Live Tape (0ms)', path: '/tape.html', icon: '🔴' },
          { label: 'F&O Screener', path: '/screener.html', icon: '📑' }
        ]
      }
    ];

    const currentPath = window.location.pathname.toLowerCase();
    const isCollapsed = localStorage.getItem('vl_sidebar_collapsed') === 'true';

    // Build Sidebar HTML
    const sidebar = document.createElement('aside');
    sidebar.className = `vl-sidebar ${isCollapsed ? 'collapsed' : ''}`;
    sidebar.id = 'vl-global-sidebar';

    let sectionsHtml = '';
    for (const sec of navSections) {
      sectionsHtml += `<div class="vl-nav-group-title">${sec.title}</div>`;
      for (const it of sec.items) {
        const isActive = currentPath === it.path.toLowerCase() || 
          (it.path === '/market-pulse' && (currentPath === '/public-market-pulse' || currentPath.includes('market-pulse'))) ||
          (it.path === '/custom-scanner' && currentPath.includes('custom-scanner')) ||
          (it.path === '/delivery-scanner' && currentPath.includes('delivery-scanner')) ||
          (it.path === '/sector-map' && currentPath.includes('sector-map')) ||
          (it.path === '/dashboard2' && (currentPath === '/dashboard' || currentPath.includes('dashboard2'))) ||
          (it.path === '/chart/INFY' && currentPath.includes('/chart')) ||
          (it.path === '/stocks' && currentPath.includes('/stocks')) ||
          (it.path === '/scalping.html' && currentPath.includes('scalping'));

        sectionsHtml += `
          <a href="${it.path}" class="vl-nav-link ${isActive ? 'active' : ''}">
            <span class="vl-nav-icon">${it.icon}</span>
            <span class="vl-nav-label">${it.label}</span>
            ${it.badge ? `<span class="vl-nav-badge">${it.badge}</span>` : ''}
          </a>
        `;
      }
    }

    sidebar.innerHTML = `
      <div class="vl-sidebar-header">
        <a href="/market-pulse" class="vl-brand">
          <div class="vl-logo-badge">VL</div>
          <span class="vl-brand-text">VolumeLens</span>
        </a>
        <button class="vl-collapse-btn" id="vl-toggle-sidebar" title="Toggle Sidebar ([)">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M15 18l-6-6 6-6"/></svg>
        </button>
      </div>
      <div class="vl-nav-content">
        ${sectionsHtml}
      </div>
      <div style="padding: 12px 14px; border-top: 1px solid var(--vl-border);">
        <button class="vl-mentor-top-btn" style="width: 100%; justify-content: center;" onclick="window.openAIMentor('INFY')">
          <span>🤖</span>
          <span class="vl-nav-label">AI Mentor</span>
        </button>
      </div>
    `;

    // Wrap current document body elements into .vl-main-area
    const mainArea = document.createElement('div');
    mainArea.className = 'vl-main-area';

    // Move existing body children to mainArea
    while (document.body.firstChild) {
      mainArea.appendChild(document.body.firstChild);
    }

    // Attach sidebar and mainArea back to body
    document.body.appendChild(sidebar);
    document.body.appendChild(mainArea);

    // Toggle button handler
    const toggleBtn = document.getElementById('vl-toggle-sidebar');
    if (toggleBtn) {
      toggleBtn.addEventListener('click', () => {
        sidebar.classList.toggle('collapsed');
        const nowCollapsed = sidebar.classList.contains('collapsed');
        localStorage.setItem('vl_sidebar_collapsed', nowCollapsed);
      });
    }

    // Keyboard shortcut `[`
    window.addEventListener('keydown', (e) => {
      if (e.key === '[' && !['INPUT', 'TEXTAREA'].includes(e.target.tagName)) {
        sidebar.classList.toggle('collapsed');
        localStorage.setItem('vl_sidebar_collapsed', sidebar.classList.contains('collapsed'));
      }
    });

    // Create AI Mentor Slide-Over Drawer
    createAIMentorDrawer();
  }

  function createAIMentorDrawer() {
    if (document.getElementById('vl-mentor-drawer-root')) return;

    const root = document.createElement('div');
    root.id = 'vl-mentor-drawer-root';
    root.innerHTML = `
      <div class="vl-drawer-backdrop" id="vl-mentor-backdrop"></div>
      <div class="vl-drawer" id="vl-mentor-drawer">
        <div class="vl-drawer-header">
          <div class="vl-drawer-title">
            <span>🤖</span>
            <span>AI Order Flow Mentor</span>
            <span id="vl-mentor-sym-badge" class="vl-nav-badge" style="font-size: 11px; margin-left: 6px;">INFY</span>
          </div>
          <button class="vl-drawer-close" id="vl-mentor-close-btn">&times;</button>
        </div>
        <div class="vl-drawer-body" id="vl-mentor-body">
          <div style="text-align: center; padding: 40px; color: #94a3b8;">
            Loading institutional order flow tape...
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(root);

    document.getElementById('vl-mentor-backdrop').addEventListener('click', closeAIMentor);
    document.getElementById('vl-mentor-close-btn').addEventListener('click', closeAIMentor);
  }

  let _speechUtterance = null;
  function speakNarration(text) {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    _speechUtterance = new SpeechSynthesisUtterance(text);
    _speechUtterance.rate = 1.0;
    _speechUtterance.pitch = 1.0;
    const voices = window.speechSynthesis.getVoices();
    const indVoice = voices.find(v => v.lang.includes('en-IN') || v.name.includes('India')) || voices.find(v => v.lang.includes('en'));
    if (indVoice) _speechUtterance.voice = indVoice;
    window.speechSynthesis.speak(_speechUtterance);
  }

  function pauseNarration() {
    if ('speechSynthesis' in window) {
      if (window.speechSynthesis.speaking) window.speechSynthesis.cancel();
    }
  }

  // Global window.openAIMentor
  window.openAIMentor = async function (symbol = 'INFY') {
    const sym = String(symbol || 'INFY').toUpperCase().trim();
    const drawer = document.getElementById('vl-mentor-drawer');
    const backdrop = document.getElementById('vl-mentor-backdrop');
    const badge = document.getElementById('vl-mentor-sym-badge');
    const body = document.getElementById('vl-mentor-body');

    if (!drawer || !backdrop) return;

    badge.textContent = sym;
    backdrop.classList.add('active');
    drawer.classList.add('active');

    body.innerHTML = `
      <div style="text-align: center; padding: 40px; color: #94a3b8;">
        <div style="font-size: 28px; margin-bottom: 12px; animation: vl-pulse-anim 1s infinite;">🤖</div>
        Analyzing Order Flow, POC & Institutional Delivery for ${sym}...
      </div>
    `;

    try {
      const res = await fetch(`/api/chart-mentor/${encodeURIComponent(sym)}?tf=day`);
      const data = await res.json();

      if (!data.success) {
        body.innerHTML = `<div style="color: #ef4444; padding: 20px;">Could not analyze ${sym}: ${data.error || 'Unknown error'}</div>`;
        return;
      }

      const q = data.quote;
      const ex = data.executionPlan;
      const of = data.orderFlowLevels;
      const fullNarrationText = data.narration.join(' ');

      body.innerHTML = `
        <div class="vl-voice-bar">
          <div style="flex: 1;">
            <div style="font-size: 13px; font-weight: 700; color: #fff;">Voice Walkthrough</div>
            <div style="font-size: 11px; color: #c084fc;">Spoken Institutional Order Flow Lesson</div>
          </div>
          <button class="vl-voice-btn" id="vl-voice-play-btn">
            <span>🔊</span> Play Audio
          </button>
          <button class="vl-voice-btn" id="vl-voice-stop-btn" style="background: rgba(255,255,255,0.1);">
            <span>⏹</span> Stop
          </button>
        </div>

        <div class="vl-drawer-card">
          <div class="vl-card-header-label">Institutional Tape Verdict</div>
          <div style="display: flex; align-items: baseline; justify-content: space-between;">
            <div style="font-size: 18px; font-weight: 800; color: #00c08b;">${data.verdict.replace(/_/g, ' ')}</div>
            <div style="font-size: 13px; font-weight: 700; color: ${q.changePct >= 0 ? '#10b981' : '#ef4444'};">
              ₹${q.ltp} (${q.changePct >= 0 ? '+' : ''}${q.changePct}%)
            </div>
          </div>
          <div style="font-size: 12px; color: #94a3b8; margin-top: 4px;">
            Institutional Tone: <strong style="color: #f8fafc;">${data.tone}</strong> · ${data.bias}
          </div>
        </div>

        <div class="vl-drawer-card">
          <div class="vl-card-header-label">Volume Profile & Key POC Levels</div>
          <div class="vl-level-grid">
            <div class="vl-level-box">
              <div class="vl-level-lbl">Point of Control (POC)</div>
              <div class="vl-level-val" style="color: #00c08b;">₹${of.poc}</div>
            </div>
            <div class="vl-level-box">
              <div class="vl-level-lbl">Value Area High (VAH)</div>
              <div class="vl-level-val" style="color: #10b981;">₹${of.vah}</div>
            </div>
            <div class="vl-level-box">
              <div class="vl-level-lbl">Value Area Low (VAL)</div>
              <div class="vl-level-val" style="color: #ef4444;">₹${of.val}</div>
            </div>
            <div class="vl-level-box">
              <div class="vl-level-lbl">Delivery Conviction</div>
              <div class="vl-level-val" style="color: #a855f7;">${data.delivery.deliveryPct}% (${data.delivery.deliveryMultiple}x)</div>
            </div>
          </div>
        </div>

        <div class="vl-drawer-card">
          <div class="vl-card-header-label">Institutional Swing Execution Blueprint</div>
          <div style="display: flex; flex-direction: column; gap: 8px; font-size: 12.5px;">
            <div style="display: flex; justify-content: space-between;">
              <span style="color: #94a3b8;">Suggested Action:</span>
              <strong style="color: #10b981;">${ex.suggestedAction.replace(/_/g, ' ')}</strong>
            </div>
            <div style="display: flex; justify-content: space-between;">
              <span style="color: #94a3b8;">Entry Pocket:</span>
              <strong style="color: #f8fafc;">₹${ex.entryPocket[0]} - ₹${ex.entryPocket[1]}</strong>
            </div>
            <div style="display: flex; justify-content: space-between;">
              <span style="color: #94a3b8;">Invalidation Stop Loss:</span>
              <strong style="color: #ef4444;">₹${ex.stopLoss}</strong>
            </div>
            <div style="display: flex; justify-content: space-between;">
              <span style="color: #94a3b8;">Target 1 (1.5R):</span>
              <strong style="color: #00c08b;">₹${ex.target1}</strong>
            </div>
            <div style="display: flex; justify-content: space-between;">
              <span style="color: #94a3b8;">Target 2 (2.6R+):</span>
              <strong style="color: #10b981;">₹${ex.target2}</strong>
            </div>
            <div style="display: flex; justify-content: space-between; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 6px;">
              <span style="color: #94a3b8;">Calibrated Risk : Reward:</span>
              <strong style="color: #00c08b;">${ex.riskRewardRatio}</strong>
            </div>
          </div>
        </div>

        <div class="vl-drawer-card">
          <div class="vl-card-header-label">Narrated Breakdown</div>
          <div style="display: flex; flex-direction: column; gap: 12px; font-size: 12.5px; line-height: 1.6; color: #cbd5e1;">
            ${data.narration.map((p, i) => `
              <div style="display: flex; gap: 10px; align-items: flex-start;">
                <span style="background: rgba(0,192,139,0.15); color: #00c08b; width: 20px; height: 20px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 10px; font-weight: 800; flex-shrink: 0; margin-top: 2px;">${i + 1}</span>
                <div>${p}</div>
              </div>
            `).join('')}
          </div>
        </div>

        <div style="margin-top: auto; padding-top: 12px;">
          <a href="/chart/${sym}" style="display: flex; align-items: center; justify-content: center; gap: 8px; width: 100%; background: linear-gradient(135deg, #00c08b 0%, #059669 100%); color: #080f1c; font-weight: 800; font-size: 13px; padding: 12px; border-radius: 8px; text-decoration: none;">
            <span>📈</span> Open Interactive Candlestick & Footprint Chart
          </a>
        </div>
      `;

      // Hook audio buttons
      document.getElementById('vl-voice-play-btn').addEventListener('click', () => {
        speakNarration(fullNarrationText);
      });
      document.getElementById('vl-voice-stop-btn').addEventListener('click', () => {
        pauseNarration();
      });

    } catch (err) {
      body.innerHTML = `<div style="color: #ef4444; padding: 20px;">Error loading AI Mentor: ${err.message}</div>`;
    }
  };

  function closeAIMentor() {
    const drawer = document.getElementById('vl-mentor-drawer');
    const backdrop = document.getElementById('vl-mentor-backdrop');
    if (drawer) drawer.classList.remove('active');
    if (backdrop) backdrop.classList.remove('active');
    pauseNarration();
  }

})();
