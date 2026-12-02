const fs = require('fs');
let s = fs.readFileSync('public/js/scalping-app.js', 'utf8');

const target = `const CatalystCard = React.memo(function CatalystCard2({
  c,
  onCopy,
  isCopied
}) {
  const ltp = Number(c.ltp || 0);`;

const replace = `const CatalystCard = React.memo(function CatalystCard2({
  c,
  onCopy,
  isCopied,
  liveQuote
}) {
  const quote = liveQuote || null;
  const ltp = Number((quote && quote.ltp > 0) ? quote.ltp : (c.ltp || c.price || 0));`;

// Regex replace to handle CRLF vs LF
const regex = /const CatalystCard = React\.memo\(function CatalystCard2\(\{\s+c,\s+onCopy,\s+isCopied\s+\}\) \{\s+const ltp = Number\(c\.ltp \|\| 0\);/;

if (regex.test(s)) {
  s = s.replace(regex, replace);
  fs.writeFileSync('public/js/scalping-app.js', s, 'utf8');
  console.log('Successfully fixed CatalystCard signature and defined quote');
} else {
  console.error('Target regex did not match in scalping-app.js');
}
