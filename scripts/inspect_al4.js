const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

// Search for Al as imported or declared:
// let's search from the beginning of the file for `Al,` or `,Al` or `Al as` or `Al=`
const matches = content.slice(0, 3000).match(/[a-zA-Z0-9_$]+ as Al|Al as [a-zA-Z0-9_$]+|\bAl\b/g);
console.log('Al matches in first 3k chars:', matches);

// Let's find where Al is defined in the whole file
let pos = 0;
while ((pos = content.indexOf('Al', pos)) !== -1) {
  const chBefore = content[pos - 1];
  const chAfter = content[pos + 2];
  if (!/[a-zA-Z0-9_$]/.test(chBefore) && !/[a-zA-Z0-9_$]/.test(chAfter)) {
    console.log('Match at', pos, ':', content.slice(Math.max(0, pos - 30), pos + 50));
  }
  pos += 2;
}
