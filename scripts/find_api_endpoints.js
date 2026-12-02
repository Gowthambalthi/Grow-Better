const fs = require('fs');
const path = require('path');

const assetDir = path.join(__dirname, '..', 'data', 'volumelens_dump', 'assets');
const files = fs.readdirSync(assetDir).filter(f => f.endsWith('.js'));

const endpoints = new Set();
for (const file of files) {
  const content = fs.readFileSync(path.join(assetDir, file), 'utf8');
  // Match string literals starting with /api/ or /desks or /market or /sector-map or /auth
  const matches = content.match(/["'](\/(?:api\/[a-zA-Z0-9_\-\/]+|[a-zA-Z0-9_\-]+(?:\/[a-zA-Z0-9_\-]+)*))["']/g);
  if (matches) {
    for (const m of matches) {
      const route = m.replace(/['"]/g, '');
      if (route.startsWith('/api') || route.startsWith('/market') || route.startsWith('/sector-map') || route.startsWith('/desks') || route.startsWith('/custom-scanner') || route.startsWith('/stocks') || route.startsWith('/auth')) {
        endpoints.add(`${file} -> ${route}`);
      }
    }
  }
}

fs.writeFileSync(path.join(__dirname, '..', 'data', 'discovered_endpoints.txt'), Array.from(endpoints).sort().join('\n'));
console.log('Total discovered API references:', endpoints.size);
