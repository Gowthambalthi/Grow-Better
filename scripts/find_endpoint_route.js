const fs = require('fs');
const lines = fs.readFileSync('Server.js', 'utf8').split('\n');
let currentEndpoint = '';
for (let i = 0; i < 6060; i++) {
  if (lines[i].includes('app.get(') || lines[i].includes('app.post(')) {
    currentEndpoint = (i + 1) + ': ' + lines[i].trim();
  }
}
console.log('Endpoint containing line 6034:', currentEndpoint);
