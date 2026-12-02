'use strict';

const fs = require('fs');
const path = require('path');

const commonNewsDir = path.join(__dirname, '..', 'common', 'news');
const files = fs.readdirSync(commonNewsDir).filter(f => f.endsWith('.js'));

for (const f of files) {
  const content = f === 'index.js'
    ? `'use strict';\n\n// Canonical master location is openalgo/news\nmodule.exports = require('../../news');\n`
    : `'use strict';\n\n// Canonical master location is openalgo/news/${f}\nmodule.exports = require('../../news/${f}');\n`;
  fs.writeFileSync(path.join(commonNewsDir, f), content, 'utf8');
}

const readmeContent = `# OpenAlgo News Engine (Forwarder)

Canonical implementation and master documentation have moved directly to [\`openalgo/news/\`](../../news/README.md).
Files in this directory (\`common/news/*.js\`) are light pass-through forwarders that re-export from \`openalgo/news/\` to ensure backwards compatibility across legacy callers.
`;

fs.writeFileSync(path.join(commonNewsDir, 'README.md'), readmeContent, 'utf8');

console.log(`Successfully converted ${files.length} common/news files to canonical pass-through re-exports.`);
