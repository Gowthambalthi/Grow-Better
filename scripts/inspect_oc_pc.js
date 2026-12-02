const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

function findAround(keyword) {
  let idx = content.indexOf(keyword);
  if (idx !== -1) {
    console.log('===', keyword, '===');
    console.log(content.slice(Math.max(0, idx - 50), Math.min(content.length, idx + 600)));
  }
}

findAround('const Oc=');
findAround('function Oc');
findAround('const Pc=');
findAround('function Pc');
findAround('const Zs=');
