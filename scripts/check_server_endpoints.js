const fs = require('fs');
const content = fs.readFileSync('Server.js', 'utf8');

const targets = [
  '/auth/me',
  '/feature-flags',
  '/desks',
  '/onboarding/missions',
  '/global-markets',
  '/market/indices',
  '/market/market-breadth',
  '/market/sector-rotation',
  '/sector-map/overview',
  '/sector-map/today',
  '/custom-scanner/run'
];

for (const t of targets) {
  let count = 0;
  let idx = 0;
  while ((idx = content.indexOf(t, idx)) !== -1) {
    count++;
    idx += t.length;
  }
  console.log(`${t}: ${count} occurrences`);
}
