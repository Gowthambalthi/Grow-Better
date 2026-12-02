const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/index-BoKXV38K.js', 'utf8');

// The hook returns flags object or has a helper function like isFlagEnabled or flags[...]
const matches = content.match(/flags(\??\.|\??\[["'])([a-zA-Z0-9_-]+)/g);
console.log('Matches in index:', matches);
