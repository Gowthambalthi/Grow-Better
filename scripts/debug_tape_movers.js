const http = require('http');

fetch('http://localhost:4000/api/tape/live?windowMs=60000')
  .then(r => r.json())
  .then(tape => {
    const rows = tape.rows || [];
    const now = Date.now();
    console.log('Total rows:', rows.length);
    console.log('now:', now, 'tape newestTickAgeMs:', tape.newestTickAgeMs);
    const non999 = rows.filter(r => !r.symbol.startsWith('999') && r.price >= 30);
    console.log('non999 price>=30:', non999.length);
    
    // Check roc10 values
    const withRoc10 = non999.filter(r => r.roc10 != null);
    console.log('rows with r.roc10 != null:', withRoc10.length);
    if (withRoc10.length > 0) {
      console.log('Sample 5 with roc10:', withRoc10.slice(0, 5).map(r => ({
        sym: r.symbol, price: r.price, roc10: r.roc10, ageMs: now - r.lastT, ticks: r.ticks
      })));
    }
  });
