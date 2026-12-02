const fs = require('fs');
const path = require('path');

const filePath = path.join(__dirname, '..', 'public', 'scalping.html');
let content = fs.readFileSync(filePath, 'utf8');

// 1. Add filter pills under Pre-Market News Catalysts
const targetHeader = `      <div style="font-size:12px;color:var(--text-muted);">
        Corporate announcements from 15:30 yesterday to 09:15 today: Active early execution lane (09:15 - 09:30 AM) with Gap-Down Protection
      </div>
    </div>`;

const replHeader = `      <div style="font-size:12px;color:var(--text-muted);">
        Corporate announcements from 15:30 yesterday to 09:15 today: Active early execution lane (09:15 - 09:30 AM) with Gap-Down Protection
      </div>
      <div style="display:flex; align-items:center; gap:8px; margin-top:10px; margin-bottom:12px; flex-wrap:wrap;">
        <button class="filter-pill active" id="catFilterAll" onclick="setCatFilter('ALL')">All Catalysts</button>
        <button class="filter-pill" id="catFilterBuy" onclick="setCatFilter('BUY')">🟢 Buy / Go Up</button>
        <button class="filter-pill" id="catFilterSell" onclick="setCatFilter('SELL')">🔴 Sell / Fade</button>
        <button class="filter-pill" id="catFilterNeutral" onclick="setCatFilter('NEUTRAL')">⚪ Neutral / Watch</button>
      </div>
    </div>`;

// Check CRLF or LF
if (content.includes(targetHeader.replace(/\n/g, '\r\n'))) {
  content = content.replace(targetHeader.replace(/\n/g, '\r\n'), replHeader.replace(/\n/g, '\r\n'));
  console.log('Header replaced CRLF');
} else if (content.includes(targetHeader)) {
  content = content.replace(targetHeader, replHeader);
  console.log('Header replaced LF');
} else {
  console.log('Header target not found');
}

// 2. Update loadPreMarketCatalystsUI and render logic
const targetJS = `    async function loadPreMarketCatalystsUI() {
      try {
        const res = await fetch('/api/scalping/catalysts');
        if (!res.ok) return;
        const data = await res.json();
        const list = data.highPriority || [];
        const badge = document.getElementById('catalystsCountBadge');
        if (badge) badge.textContent = '(' + list.length + ' Priority Catalysts)';

        const container = document.getElementById('preMarketCatalystsGrid');
        if (!container) return;
        if (!list.length) {
          container.innerHTML = '<div style="grid-column: 1/-1; padding: 18px; text-align: center; color: var(--text-muted); background: var(--card-bg); border: 1px solid var(--card-border); border-radius: 12px;">No major overnight corporate filings detected for today.</div>';
          return;
        }

        container.innerHTML = list.slice(0, 16).map(c => {
          const ltp = Number(c.ltp || 0);
          const movePct = Number(c.movePct || 0);
          const move5m = Number(c.move5mPct || 0);
          const isLive = !!c.isLive;
          const isFast = Math.abs(movePct) >= 0.70;

          const sign = movePct > 0 ? '+' : (movePct < 0 ? '−' : '');
          const badgeColor = movePct > 0 ? 'var(--gain)' : (movePct < 0 ? 'var(--loss)' : 'var(--text-muted)');
          const badgeBg = movePct > 0 ? 'rgba(16, 185, 129, 0.12)' : (movePct < 0 ? 'rgba(239, 68, 68, 0.12)' : 'rgba(100, 116, 139, 0.1)');
          const borderColor = movePct > 0 ? 'rgba(16, 185, 129, 0.35)' : (movePct < 0 ? 'rgba(239, 68, 68, 0.35)' : 'rgba(100, 116, 139, 0.2)');

          return \`
            <div class="rocket-card" style="border-left: 3.5px solid \${isFast ? 'var(--gain)' : '#2563eb'}; padding: 14px 16px;">
              <div class="rocket-card-top" style="display:flex; justify-content:space-between; align-items:flex-start;">
                <div>
                  <div style="display:flex; align-items:center; gap:6px;">
                    <span style="font-family:'JetBrains Mono',monospace; font-weight:800; font-size:15px; letter-spacing:-0.3px;">\${esc(c.symbol)}</span>
                    <span class="setup-tag" style="background:rgba(37,99,235,0.1); border-color:rgba(37,99,235,0.3); color:#2563eb; font-weight:700;">\${esc(c.materiality)}</span>
                  </div>
                  <div style="font-size:10px; color:var(--text-muted); font-weight:600; margin-top:2px;">
                    \${isLive ? '🔴 LIVE STREAMING' : '⏱️ 09:15-09:30 Active'}
                  </div>
                </div>

                <!-- RIGHT SIDE: HOW MUCH IT IS MOVING -->
                <div style="display:flex; flex-direction:column; align-items:flex-end; gap:3px;">
                  <div style="display:flex; align-items:center; gap:6px;">
                    \${ltp > 0 ? \`<span style="font-family:'JetBrains Mono',monospace; font-weight:800; font-size:13.5px; color:var(--text);">₹\${ltp.toFixed(2)}</span>\` : ''}
                    <span style="font-family:'JetBrains Mono',monospace; font-size:11.5px; font-weight:800; padding:2px 7px; border-radius:6px; background:\${badgeBg}; color:\${badgeColor}; border:1px solid \${borderColor};">
                      \${isFast ? '🚀 ' : ''}\${sign}\${Math.abs(movePct).toFixed(2)}%
                    </span>
                  </div>
                  <div style="font-size:10px; color:var(--text-muted); font-weight:600;">
                    \${isLive ? \`5m: \${move5m >= 0 ? '+' : ''}\${move5m.toFixed(2)}%\` : 'Pre-Open Ready'}
                  </div>
                </div>
              </div>

              <!-- CLEAN HEADLINE SUMMARY (UNDERSCORES REPLACED) -->
              <div style="font-size:11px; color:var(--text-muted); line-height:1.4; margin-top:8px; overflow:hidden; text-overflow:ellipsis; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical;">
                \${esc((c.title || c.kind || '').replace(/_/g, ' '))}
              </div>
            </div>
          \`;
        }).join('');
      } catch (_) {}
    }`;

const replJS = `    let currentCatFilter = 'ALL';
    let cachedCatalystList = [];

    window.setCatFilter = function(filter) {
      currentCatFilter = filter;
      ['catFilterAll', 'catFilterBuy', 'catFilterSell', 'catFilterNeutral'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.classList.remove('active');
      });
      const activeBtn = document.getElementById(
        filter === 'BUY' ? 'catFilterBuy' :
        filter === 'SELL' ? 'catFilterSell' :
        filter === 'NEUTRAL' ? 'catFilterNeutral' : 'catFilterAll'
      );
      if (activeBtn) activeBtn.classList.add('active');
      renderCatalystsUI();
    };

    function renderCatalystsUI() {
      const container = document.getElementById('preMarketCatalystsGrid');
      if (!container) return;

      let list = cachedCatalystList;
      if (currentCatFilter === 'BUY') {
        list = list.filter(c => (c.bias === 'BULLISH' || (c.prediction && c.prediction.includes('BUY'))));
      } else if (currentCatFilter === 'SELL') {
        list = list.filter(c => (c.bias === 'BEARISH' || (c.prediction && c.prediction.includes('SELL'))));
      } else if (currentCatFilter === 'NEUTRAL') {
        list = list.filter(c => (c.bias === 'NEUTRAL' || (c.prediction && c.prediction.includes('NEUTRAL'))));
      }

      if (!list.length) {
        container.innerHTML = '<div style="grid-column: 1/-1; padding: 18px; text-align: center; color: var(--text-muted); background: var(--card-bg); border: 1px solid var(--card-border); border-radius: 12px;">No pre-market catalyst stocks match the "' + currentCatFilter + '" filter.</div>';
        return;
      }

      container.innerHTML = list.slice(0, 20).map(c => {
        const ltp = Number(c.ltp || 0);
        const movePct = Number(c.movePct || 0);
        const move5m = Number(c.move5mPct || 0);
        const isLive = !!c.isLive;
        const isFast = Math.abs(movePct) >= 0.70;

        const sign = movePct > 0 ? '+' : (movePct < 0 ? '−' : '');
        const badgeColor = movePct > 0 ? 'var(--gain)' : (movePct < 0 ? 'var(--loss)' : 'var(--text-muted)');
        const badgeBg = movePct > 0 ? 'rgba(16, 185, 129, 0.12)' : (movePct < 0 ? 'rgba(239, 68, 68, 0.12)' : 'rgba(100, 116, 139, 0.1)');
        const borderColor = movePct > 0 ? 'rgba(16, 185, 129, 0.35)' : (movePct < 0 ? 'rgba(239, 68, 68, 0.35)' : 'rgba(100, 116, 139, 0.2)');

        // Directional Prediction badge styling
        const pred = c.prediction || 'NEUTRAL / WATCH';
        const bias = c.bias || 'NEUTRAL';
        const conf = c.confidence || 50;
        const rationale = c.rationale || '';

        let predIcon = '⚪';
        let predColor = '#94a3b8';
        let predBg = 'rgba(148, 163, 184, 0.1)';
        let predBorder = 'rgba(148, 163, 184, 0.25)';
        let cardBorder = '#2563eb';

        if (bias === 'BULLISH' || pred.includes('BUY') || pred.includes('UP')) {
          predIcon = '🟢';
          predColor = 'var(--gain)';
          predBg = 'rgba(16, 185, 129, 0.12)';
          predBorder = 'rgba(16, 185, 129, 0.35)';
          cardBorder = 'var(--gain)';
        } else if (bias === 'BEARISH' || pred.includes('SELL') || pred.includes('FADE')) {
          predIcon = '🔴';
          predColor = 'var(--loss)';
          predBg = 'rgba(239, 68, 68, 0.12)';
          predBorder = 'rgba(239, 68, 68, 0.35)';
          cardBorder = 'var(--loss)';
        }

        return \`
          <div class="rocket-card" style="border-left: 3.5px solid \${cardBorder}; padding: 14px 16px;">
            <div class="rocket-card-top" style="display:flex; justify-content:space-between; align-items:flex-start;">
              <div>
                <div style="display:flex; align-items:center; gap:6px;">
                  <span style="font-family:'JetBrains Mono',monospace; font-weight:800; font-size:15px; letter-spacing:-0.3px;">\${esc(c.symbol)}</span>
                  <span class="setup-tag" style="background:rgba(37,99,235,0.1); border-color:rgba(37,99,235,0.3); color:#2563eb; font-weight:700;">\${esc(c.materiality)}</span>
                </div>
                <div style="font-size:10px; color:var(--text-muted); font-weight:600; margin-top:2px;">
                  \${isLive ? '🔴 LIVE STREAMING' : '⏱️ 09:15-09:30 Active'}
                </div>
              </div>

              <!-- RIGHT SIDE: HOW MUCH IT IS MOVING -->
              <div style="display:flex; flex-direction:column; align-items:flex-end; gap:3px;">
                <div style="display:flex; align-items:center; gap:6px;">
                  \${ltp > 0 ? \`<span style="font-family:'JetBrains Mono',monospace; font-weight:800; font-size:13.5px; color:var(--text);">₹\${ltp.toFixed(2)}</span>\` : ''}
                  <span style="font-family:'JetBrains Mono',monospace; font-size:11.5px; font-weight:800; padding:2px 7px; border-radius:6px; background:\${badgeBg}; color:\${badgeColor}; border:1px solid \${borderColor};">
                    \${isFast ? '🚀 ' : ''}\${sign}\${Math.abs(movePct).toFixed(2)}%
                  </span>
                </div>
                <div style="font-size:10px; color:var(--text-muted); font-weight:600;">
                  \${isLive ? \`5m: \${move5m >= 0 ? '+' : ''}\${move5m.toFixed(2)}%\` : 'Pre-Open Ready'}
                </div>
              </div>
            </div>

            <!-- AI / QUANT DIRECTIONAL PREDICTION BANNER -->
            <div style="display:flex; align-items:center; justify-content:space-between; margin-top:10px; padding:5px 9px; border-radius:6px; background:\${predBg}; border:1px solid \${predBorder};">
              <div style="display:flex; align-items:center; gap:5px;">
                <span style="font-size:11px;">\${predIcon}</span>
                <span style="font-family:'JetBrains Mono',monospace; font-weight:800; font-size:11.5px; color:\${predColor}; letter-spacing:0.3px;">
                  \${pred}
                </span>
                <span style="font-size:10px; font-weight:700; color:\${predColor}; opacity:0.85;">(\${conf}%)</span>
              </div>
              <span style="font-size:9.5px; font-weight:700; color:\${predColor}; text-transform:uppercase; letter-spacing:0.4px;">
                \${bias}
              </span>
            </div>

            <!-- RATIONALE / PREDICTION BASIS -->
            \${rationale ? \`<div style="font-size:10.5px; color:var(--text-muted); margin-top:6px; line-height:1.35; font-style:italic;">💡 \${esc(rationale)}</div>\` : ''}

            <!-- CLEAN HEADLINE SUMMARY (UNDERSCORES REPLACED) -->
            <div style="font-size:11px; color:var(--text-muted); line-height:1.4; margin-top:6px; overflow:hidden; text-overflow:ellipsis; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical;">
              \${esc((c.title || c.kind || '').replace(/_/g, ' '))}
            </div>
          </div>
        \`;
      }).join('');
    }

    async function loadPreMarketCatalystsUI() {
      try {
        const res = await fetch('/api/scalping/catalysts');
        if (!res.ok) return;
        const data = await res.json();
        const list = data.highPriority || [];
        cachedCatalystList = list;

        const badge = document.getElementById('catalystsCountBadge');
        if (badge) badge.textContent = '(' + list.length + ' Priority Catalysts)';

        renderCatalystsUI();
      } catch (_) {}
    }`;

if (content.includes(targetJS.replace(/\n/g, '\r\n'))) {
  content = content.replace(targetJS.replace(/\n/g, '\r\n'), replJS.replace(/\n/g, '\r\n'));
  console.log('JS replaced CRLF');
} else if (content.includes(targetJS)) {
  content = content.replace(targetJS, replJS);
  console.log('JS replaced LF');
} else {
  console.log('JS target not found');
}

fs.writeFileSync(filePath, content, 'utf8');
console.log('Done updating scalping.html');
