const fs = require('fs');  
const c = fs.readFileSync('C:/Users/goutham/openalgo/src/scalping-app.jsx', 'utf8');  
const idx = c.indexOf('function Topbar(');  
const section = c.substring(idx, idx+12000);  
const insertAfter = 'title: \" BANKNIFTY Live Index "Quote\';  
const pos = section.indexOf(insertAfter);  
console.log('Found at relative pos:', pos);  
console.log(section.substring(pos+100, pos+300));  
