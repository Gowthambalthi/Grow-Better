const fs = require('fs');
const path = require('path');

const htmlPath = path.join(__dirname, '../public/scalping.html');
let html = fs.readFileSync(htmlPath, 'utf8');
const newTag = '<script src="/js/scalping-app.js?v=20261030_tape_velocity_' + Date.now() + '"></script>';
const m = html.match(/<script src="\/js\/scalping-app\.js[^"]*"><\/script>/);
if (m) {
  html = html.replace(m[0], newTag);
  fs.writeFileSync(htmlPath, html, 'utf8');
  console.log('SUCCESS: Bumped cache buster to ' + newTag);
} else {
  console.error('Could not find scalping-app.js script tag');
}
