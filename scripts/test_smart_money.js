const fs = require('fs');
const http = require('http');

http.get('http://localhost:4000/api/order-blocks/board', res => {
  let raw = '';
  res.on('data', chunk => raw += chunk);
  res.on('end', () => {
    const data = JSON.parse(raw);
    const board = data.board;
    console.log('Board keys:', Object.keys(board));
    console.log('Stocks count:', (board.stocks || []).length);
    console.log('Indices count:', (board.indices || []).length);
    console.log('Top bull:', board.top?.bull);
    console.log('Top bear:', board.top?.bear);

    const ds = [
      { count: 8, first: 13, frac: 0.205, size: "s" },
      { count: 5, first: 8,  frac: 0.232, size: "m" },
      { count: 4, first: 4,  frac: 0.258, size: "l" },
      { count: 3, first: 1,  frac: 0.305, size: "xl" }
    ];

    const s = board.stocks || [];
    const bull = s.filter(c => c.dir > 0).sort((c, u) => c.rank - u.rank);
    const bear = s.filter(c => c.dir < 0).sort((c, u) => c.rank - u.rank);

    console.log('Filtered bull count:', bull.length);
    console.log('Filtered bear count:', bear.length);

    // Let us trace un()
    const l = 1400 * 0.598;
    const o = (1400 - 10) - l;
    const i = 5, r = 16, n = 6;
    const a = (900 - 10 - n - r) / 2;
    const d = ds.map(u => (o - i * 3) * u.frac);
    const h = [];

    [["bull", bull], ["bear", bear]].forEach(([u, f], m) => {
      const N = n + m * (a + r);
      let x = l;
      ds.forEach((g, b) => {
        const arr = Array.from({ length: g.count }, (v, E) => g.first + E);
        if (u === "bear") arr.reverse();
        arr.forEach(v => {
          const A = f[v - 1];
          if (A) {
            h.push({ sym: A.sym, rank: v, side: u });
          }
        });
      });
    });

    console.log('Total cards built by un():', h.length);
    console.log('Cards:', h);
  });
});
