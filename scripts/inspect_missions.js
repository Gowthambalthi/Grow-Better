const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

function inspectFunc(name) {
  let idx = content.indexOf('function ' + name);
  if (idx !== -1) {
    console.log('=== FUNCTION', name, '===');
    console.log(content.slice(idx, idx + 1000));
  }
}

inspectFunc('Dr');
inspectFunc('bd');
inspectFunc('Fi');
inspectFunc('Li');
