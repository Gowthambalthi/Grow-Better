const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'utf8');

const matches = content.match(/overview\??\.([a-zA-Z0-9_$]+)/g);
console.log('overview fields:', [...new Set(matches)]);
