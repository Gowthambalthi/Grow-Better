const fs = require('fs');
const lines = fs.readFileSync('Server.js', 'utf8').split('\n');
lines.forEach((l, i) => {
  if (l.includes("app.get('/api/scalping/board'") || l.includes('allFilings:')) {
    console.log(i + 1, l.trim());
  }
});
