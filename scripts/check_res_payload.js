const fs = require('fs');
const lines = fs.readFileSync('Server.js', 'utf8').split('\n');
lines.forEach((l, i) => {
  if (l.includes("res.json(payload)") || l.includes("res.send(payload)")) {
    console.log(i + 1, l.trim());
  }
});
