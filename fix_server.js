const fs = require('fs');
 const c = fs.readFileSync('C:/Users/goutham/openalgo/Server.js', 'utf8');
 const n = c.replace("const BOARD_INDEX_SYMBOLS = ['NIFTY', 'BANKNIFTY', 'SENSEX', 'INDIAVI'];", "const BOARD_INDEX_SYMBOLS = ['NIFTY', 'BANKNIFTY', 'GIFTNIFTYI', 'SENSEX', 'INDIAVI'];").replace('setInterval(refreshBoardIndexQuotes, 3000)', 'setInterval(refreshBoardIndexQuotes, 500)');
  fs.writeFileSync('C:/Users/goutham/openalgo/Server.js', n);
  console.log('done');