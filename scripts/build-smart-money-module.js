const fs = require('fs');

let script = fs.readFileSync('scripts/old_index_script.js', 'utf8');

// 1. Remove the force reload snippet at the beginning
const reloadMarker = "// Force reload if stale cached version";
if (script.includes(reloadMarker)) {
  const nextMarker = "// Mutual Funds Platform Controller & Resilient Server Failover Engine";
  const start = script.indexOf(reloadMarker);
  const end = script.indexOf(nextMarker);
  if (start !== -1 && end !== -1) {
    script = script.slice(end);
  }
}

// 2. Remove the sidebar hover snippet
const sidebarMarker = "// Sidebar: collapsed by default, expands on hover";
if (script.includes(sidebarMarker)) {
  const start = script.indexOf(sidebarMarker);
  const nextMarker = "// Init page";
  const end = script.indexOf(nextMarker, start);
  if (start !== -1 && end !== -1) {
    script = script.slice(0, start) + script.slice(end);
  }
}

// Save to public/js/modules/smartMoney.js
fs.writeFileSync('public/js/modules/smartMoney.js', script);
console.log('Successfully wrote public/js/modules/smartMoney.js, length:', script.length);
