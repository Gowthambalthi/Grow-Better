const fs = require('fs');
let content = fs.readFileSync('news/fastWire.js', 'utf8');

if (!content.includes('const _listeners = new Set();')) {
  content = content.replace('const seen = new Set();', 'const seen = new Set();\nconst _listeners = new Set();\nfunction onNewItems(cb) { if (typeof cb === "function") { _listeners.add(cb); return () => _listeners.delete(cb); } }');
  content = content.replace(
    'for (const row of fresh) { seen.add(row.id); rememberTitle(row.title, now); rememberRecent(row); }',
    'for (const row of fresh) { seen.add(row.id); rememberTitle(row.title, now); rememberRecent(row); }\n      if (added > 0 && _listeners.size > 0) {\n        for (const cb of _listeners) { try { cb(fresh); } catch (_) {} }\n      }'
  );
  content = content.replace(
    'recentSince, _recent: recent,',
    'recentSince, _recent: recent,\n  onNewItems,'
  );
  fs.writeFileSync('news/fastWire.js', content, 'utf8');
  console.log('Successfully updated news/fastWire.js');
} else {
  console.log('Already updated');
}
