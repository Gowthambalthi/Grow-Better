const fs = require('fs');

const files = ['public/scalping.html', 'public/index.html'];
const newVersion = 'scalping-app.js?v=20261118_v195_0920_locked_banner';

for (const f of files) {
  if (fs.existsSync(f)) {
    let content = fs.readFileSync(f, 'utf8');
    const updated = content.replace(/scalping-app\.js\?v=[^"'\s>]+/g, newVersion);
    if (updated !== content) {
      fs.writeFileSync(f, updated, 'utf8');
      console.log(`Updated cachebuster in ${f} to ${newVersion}`);
    } else {
      console.log(`No cachebuster pattern matched in ${f}`);
    }
  }
}
