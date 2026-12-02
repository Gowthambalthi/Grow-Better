with open('public/chart-viewer.html', 'r', encoding='utf-8') as f:
    text = f.read()

target1 = '''        <div class="quote-badge">
          <span class="quote-ltp" id="quote-ltp">₹--</span>
          <span class="quote-chg text-green" id="quote-chg">+0.00 (+0.00%)</span>
        </div>'''

replacement1 = '''        <div class="quote-badge">
          <span class="quote-ltp" id="quote-ltp">₹--</span>
          <span class="quote-chg text-green" id="quote-chg">+0.00 (+0.00%)</span>
          <span class="quote-ohl" id="quote-ohl" style="font-size: 11px; color: #94a3b8; margin-left: 8px; font-weight: 600;">O: ₹-- | H: ₹-- | L: ₹--</span>
        </div>'''

assert target1 in text, "Target 1 not found"
text = text.replace(target1, replacement1)

target2 = """      document.getElementById('quote-ltp').textContent = `₹${Number(q.ltp).toFixed(2)}`;
      const isUp = q.changePct >= 0;
      const chgEl = document.getElementById('quote-chg');
      chgEl.className = `quote-chg ${isUp ? 'text-green' : 'text-red'}`;
      chgEl.textContent = `${isUp ? '+' : ''}${Number(q.change).toFixed(2)} (${isUp ? '+' : ''}${Number(q.changePct).toFixed(2)}%)`;"""

replacement2 = """      document.getElementById('quote-ltp').textContent = `₹${Number(q.ltp).toFixed(2)}`;
      const isUp = q.changePct >= 0;
      const chgEl = document.getElementById('quote-chg');
      chgEl.className = `quote-chg ${isUp ? 'text-green' : 'text-red'}`;
      chgEl.textContent = `${isUp ? '+' : ''}${Number(q.change).toFixed(2)} (${isUp ? '+' : ''}${Number(q.changePct).toFixed(2)}%)`;
      if (q.open != null && q.high != null && q.low != null) {
        document.getElementById('quote-ohl').textContent = `O: ₹${Number(q.open).toFixed(2)} | H: ₹${Number(q.high).toFixed(2)} | L: ₹${Number(q.low).toFixed(2)}`;
      }"""

assert target2 in text, "Target 2 not found"
text = text.replace(target2, replacement2)

target3 = """        document.getElementById('pred-text').textContent = `${isUp ? '🟢 UP ↗' : '🔴 DOWN ↘'} ${p.probability}% Prob`;"""
replacement3 = """        document.getElementById('pred-text').textContent = `${isUp ? '🟢 UP ↗' : '🔴 DOWN ↘'} ${p.probability}% (Tgt: ₹${p.target} | SL: ₹${p.stopLoss})`;"""

assert target3 in text, "Target 3 not found"
text = text.replace(target3, replacement3)

with open('public/chart-viewer.html', 'w', encoding='utf-8') as f:
    f.write(text)
print('Successfully updated chart-viewer.html')
