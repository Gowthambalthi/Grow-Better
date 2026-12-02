const fs = require('fs');
const path = require('path');
const assetDir = path.join(__dirname, '..', 'data', 'volumelens_dump', 'assets');
const files = fs.readdirSync(assetDir).filter(f => f.endsWith('.js'));

for (const file of files) {
  const content = fs.readFileSync(path.join(assetDir, file), 'utf8');
  let idx = content.indexOf('/auth/dashboard-stats');
  if (idx !== -1) {
    console.log('File:', file);
    console.log(content.slice(Math.max(0, idx - 100), Math.min(content.length, idx + 300)));
  }
}
