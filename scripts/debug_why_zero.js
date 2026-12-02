const fs = require('fs');

fetch('http://localhost:4000/api/tape/live?windowMs=60000')
  .then(r => r.json())
  .then(tape => {
    const rows = tape.rows || [];
    const now = Date.now();
    console.log('Total tape rows:', rows.length);
    console.log('newestTickAgeMs:', tape.newestTickAgeMs);

    const non999 = rows.filter(r => !r.symbol.startsWith('999'));
    console.log('non999:', non999.length);

    const price30 = non999.filter(r => Number(r.price || 0) >= 30);
    console.log('price >= 30:', price30.length);

    const ticks4 = price30.filter(r => (r.ticks || 0) >= 4);
    console.log('ticks >= 4:', ticks4.length);

    const qualified = ticks4.filter(r => {
      const p = Number(r.price || 0);
      const dayTurnover = (Number(r.volTotal) || 0) * p;
      const m1Turnover = (Number(r.volDelta) || 0) * p;
      return dayTurnover >= 2500000 || m1Turnover >= 25000;
    });
    console.log('qualified (turnover >= 25L):', qualified.length);

    // Now check movers10s filters:
    // r.roc10 != null && r.lastT && (now - r.lastT <= 20000) && Math.abs(r.roc10) >= 0.04
    const f1 = qualified.filter(r => r.roc10 != null);
    console.log('filter roc10 != null:', f1.length);

    const f2 = f1.filter(r => r.lastT && (now - r.lastT <= 20000));
    console.log('filter (now - r.lastT <= 20000):', f2.length);
    if (f2.length === 0) {
      console.log('Sample 3 lastT diffs:', f1.slice(0, 3).map(r => ({
        sym: r.symbol, now, lastT: r.lastT, diff: now - r.lastT
      })));
    }

    const f3 = f2.filter(r => Math.abs(r.roc10) >= 0.04);
    console.log('filter Math.abs(roc10) >= 0.04:', f3.length);

  });
