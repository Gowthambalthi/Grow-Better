const fs = require('fs');

function inspectHeadAndScripts(file) {
  const content = fs.readFileSync(file, 'utf8');
  console.log('=== ' + file + ' ===');
  const headMatch = content.match(/<head[^>]*>([\s\S]*?)<\/head>/i);
  if (headMatch) {
    const head = headMatch[1];
    const links = head.match(/<link[^>]+>/gi) || [];
    const scripts = head.match(/<script[^>]*>[\s\S]*?<\/script>/gi) || [];
    console.log('Head links:');
    links.forEach(l => console.log('  ' + l.trim()));
    console.log('Head scripts count:', scripts.length);
    scripts.forEach(s => {
      const srcMatch = s.match(/src=["']([^"']+)["']/i);
      console.log('  Script src:', srcMatch ? srcMatch[1] : 'inline (' + s.length + ' chars)');
    });
  }

  // Also check all script tags in body
  const allScripts = content.match(/<script[^>]*>[\s\S]*?<\/script>/gi) || [];
  console.log('Total scripts in file:', allScripts.length);
  allScripts.forEach(s => {
    const srcMatch = s.match(/src=["']([^"']+)["']/i);
    if (srcMatch) {
      console.log('  External script:', srcMatch[1]);
    }
  });

  // Check fetch calls in the file
  const fetchCalls = content.match(/fetch\s*\(\s*["'`][^"'`]+["'`]/g) || [];
  console.log('Fetch calls count:', fetchCalls.length);
  const uniqueFetches = [...new Set(fetchCalls.map(f => f.replace(/\s+/g, ' ')))];
  uniqueFetches.forEach(f => console.log('  ' + f));
}

inspectHeadAndScripts('public/final.html');
inspectHeadAndScripts('public/scalping.html');
