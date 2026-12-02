with open('public/chart-viewer.html', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Add chips
target_chips = '''          <div class="level-chip ai-pred" id="chip-ai-pred" style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #10b981; font-weight: 700; cursor: pointer;" title="AI Directional Forecast">
            AI: <strong id="pred-text">CALCULATING...</strong>
          </div>'''

repl_chips = '''          <div class="level-chip delta" id="chip-cvd" style="background: rgba(59, 130, 246, 0.15); border: 1px solid rgba(59, 130, 246, 0.4); color: #3b82f6; font-weight: 700;" title="Cumulative Volume Delta (Total Session Order Flow)">CVD: <strong id="val-cvd">--</strong></div>
          <div class="level-chip delta" id="chip-delta" style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #10b981; font-weight: 700;" title="Latest Bar Delta">Bar Δ: <strong id="val-delta">--</strong></div>
          <div class="level-chip ai-pred" id="chip-ai-pred" style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #10b981; font-weight: 700; cursor: pointer;" title="AI Directional Forecast">
            AI: <strong id="pred-text">CALCULATING...</strong>
          </div>'''

assert target_chips in text, "target_chips not found"
text = text.replace(target_chips, repl_chips)

# 2. Update updateTopBar
target_topbar = '''      document.getElementById('chip-poc').textContent = `₹${k.poc}`;
      document.getElementById('chip-vah').textContent = `₹${k.vah}`;
      document.getElementById('chip-val').textContent = `₹${k.val}`;
      document.getElementById('chip-ema50').textContent = `₹${k.ema50}`;'''

repl_topbar = '''      document.getElementById('chip-poc').textContent = `₹${k.poc}`;
      document.getElementById('chip-vah').textContent = `₹${k.vah}`;
      document.getElementById('chip-val').textContent = `₹${k.val}`;
      document.getElementById('chip-ema50').textContent = `₹${k.ema50}`;

      const fmtDelta = (num) => {
        if (num == null) return '--';
        const s = num > 0 ? '+' : '';
        const abs = Math.abs(num);
        if (abs >= 100000) return `${s}${(num / 100000).toFixed(2)}L`;
        if (abs >= 1000) return `${s}${(num / 1000).toFixed(1)}k`;
        return `${s}${num.toLocaleString()}`;
      };

      const cvdVal = _chartData.sessionDelta != null ? _chartData.sessionDelta : (_chartData.cvd != null ? _chartData.cvd : (q.cvd != null ? q.cvd : 0));
      const barDeltaVal = _chartData.delta != null ? _chartData.delta : (q.delta != null ? q.delta : 0);

      const cvdEl = document.getElementById('val-cvd');
      if (cvdEl) {
        cvdEl.textContent = fmtDelta(cvdVal);
        const cvdChip = document.getElementById('chip-cvd');
        if (cvdChip) {
          cvdChip.style.color = cvdVal >= 0 ? '#3b82f6' : '#f97316';
          cvdChip.style.borderColor = cvdVal >= 0 ? 'rgba(59, 130, 246, 0.4)' : 'rgba(249, 115, 22, 0.4)';
        }
      }

      const deltaEl = document.getElementById('val-delta');
      if (deltaEl) {
        deltaEl.textContent = fmtDelta(barDeltaVal);
        const deltaChip = document.getElementById('chip-delta');
        if (deltaChip) {
          deltaChip.style.color = barDeltaVal >= 0 ? '#10b981' : '#ef4444';
          deltaChip.style.background = barDeltaVal >= 0 ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)';
          deltaChip.style.borderColor = barDeltaVal >= 0 ? 'rgba(16, 185, 129, 0.4)' : 'rgba(239, 68, 68, 0.4)';
        }
      }'''

assert target_topbar in text, "target_topbar not found"
text = text.replace(target_topbar, repl_topbar)

# 3. Update drawChart histogram scaling
target_hist = '''      // CVD Histogram Bars
      candles.forEach((c, i) => {
        const x = padLeft + i * stepX + stepX / 2;
        const isUp = c.delta >= 0;
        const barH = Math.min(hSub / 2 - 4, (Math.abs(c.delta) / Math.max(1, Math.abs(maxCVD))) * (hSub / 2));
        subCtx.fillStyle = isUp ? 'rgba(16, 185, 129, 0.4)' : 'rgba(239, 68, 68, 0.4)';
        if (isUp) {
          subCtx.fillRect(x - barW / 2, hSub / 2 - barH, barW, barH);
        } else {
          subCtx.fillRect(x - barW / 2, hSub / 2, barW, barH);
        }
      });'''

repl_hist = '''      // Calculate max bar delta for accurate proportional histogram scaling
      let maxBarDelta = 1;
      candles.forEach(c => {
        if (Math.abs(c.delta) > maxBarDelta) maxBarDelta = Math.abs(c.delta);
      });

      // CVD Histogram Bars
      candles.forEach((c, i) => {
        const x = padLeft + i * stepX + stepX / 2;
        const isUp = c.delta >= 0;
        const barH = Math.min(hSub / 2 - 4, (Math.abs(c.delta) / maxBarDelta) * (hSub / 2 - 4));
        subCtx.fillStyle = isUp ? 'rgba(16, 185, 129, 0.45)' : 'rgba(239, 68, 68, 0.45)';
        if (isUp) {
          subCtx.fillRect(x - barW / 2, hSub / 2 - barH, barW, barH);
        } else {
          subCtx.fillRect(x - barW / 2, hSub / 2, barW, barH);
        }
      });'''

assert target_hist in text, "target_hist not found"
text = text.replace(target_hist, repl_hist)

# 4. Update tooltip formatting
target_tip = '''            <div>Vol: ${(c.volume / 1e5).toFixed(1)}L | Delta: ${c.delta > 0 ? '+' : ''}${(c.delta / 1e5).toFixed(1)}L</div>
            <div style="color: #3b82f6;">CVD: ${(c.cvd / 1e5).toFixed(1)}L</div>'''

repl_tip = '''            <div>Vol: ${fmtDelta(c.volume)} | Delta: ${fmtDelta(c.delta)}</div>
            <div style="color: #3b82f6;">CVD: ${fmtDelta(c.cvd)}</div>'''

assert target_tip in text, "target_tip not found"
text = text.replace(target_tip, repl_tip)

with open('public/chart-viewer.html', 'w', encoding='utf-8') as f:
    f.write(text)
print('Successfully updated chart-viewer.html with unified delta & CVD!')
