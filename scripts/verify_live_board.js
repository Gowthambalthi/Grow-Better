const http = require('http');

setTimeout(async () => {
  try {
    const res = await fetch('http://localhost:4000/api/scalping/board');
    const data = await res.json();
    console.log('=== VERIFY /api/scalping/board ===');
    console.log('movers10s length:', (data.movers10s || []).length);
    console.log('Top 5 movers10s:');
    (data.movers10s || []).slice(0, 5).forEach((m, i) => {
      console.log(`  ${i+1}. ${m.symbol} | ₹${m.price} | ⚡ ROC-10: ${m.roc10 >= 0 ? '+' : ''}${m.roc10}% | 1m: ${m.move1mPct >= 0 ? '+' : ''}${m.move1mPct}% | ticks: ${m.ticks} | direction: ${m.direction}`);
    });

    console.log('\nmovers1m length:', (data.movers1m || []).length);
    console.log('Top 5 movers1m:');
    (data.movers1m || []).slice(0, 5).forEach((m, i) => {
      console.log(`  ${i+1}. ${m.symbol} | ₹${m.price} | ⚡ 1m ROC: ${m.move1mPct >= 0 ? '+' : ''}${m.move1mPct}% | 10s: ${m.roc10 >= 0 ? '+' : ''}${m.roc10}% | ticks: ${m.ticks} | direction: ${m.direction}`);
    });

    // Verify ghost stocks are completely eliminated
    const ghostChecks = ['AMJLAND', 'SAHLIBHFI', 'DOLLEX'];
    console.log('\n=== GHOST STOCKS AUDIT ===');
    ghostChecks.forEach(sym => {
      const in10s = (data.movers10s || []).some(m => m.symbol === sym);
      const in1m = (data.movers1m || []).some(m => m.symbol === sym);
      console.log(`  ${sym}: in 10s? ${in10s} | in 1m? ${in1m}`);
    });

  } catch (err) {
    console.error('Error fetching board:', err);
  }
}, 3000);
