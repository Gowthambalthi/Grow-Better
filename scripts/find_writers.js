const { execSync } = require('child_process');
try {
  const grep1 = execSync('git grep -n "unified_clean_wire.json"', { encoding: 'utf8' });
  console.log('grep results:\n' + grep1);
} catch (e) {
  console.log(e.stdout || e.message);
}
