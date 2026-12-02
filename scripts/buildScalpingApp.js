const fs = require('fs');
const path = require('path');
const vm = require('vm');

// 1. Load Babel Standalone in a Node sandbox
const babelCode = fs.readFileSync(path.join(__dirname, '../public/js/vendor/babel.min.js'), 'utf8');
const sandbox = { window: {}, navigator: { userAgent: 'node' }, console };
vm.createContext(sandbox);
vm.runInContext(babelCode, sandbox);
const Babel = sandbox.Babel || sandbox.window.Babel;

if (!Babel) {
  console.error('Failed to initialize Babel');
  process.exit(1);
}

// 2. Read the JSX source
const jsxPath = path.join(__dirname, '../src/scalping/ScalpingApp.jsx');
if (!fs.existsSync(jsxPath)) {
  console.error('JSX source not found:', jsxPath);
  process.exit(1);
}

const source = fs.readFileSync(jsxPath, 'utf8');

// 3. Transform JSX to standard JS (react preset only, keeping modern ES6 syntax for modern browsers)
const result = Babel.transform(source, {
  presets: ['react'],
  sourceMaps: false
});

// 4. Output the compiled JS bundle
const outPath = path.join(__dirname, '../public/js/scalping-app.js');
fs.writeFileSync(outPath, result.code, 'utf8');
console.log('SUCCESS: Compiled ScalpingApp.jsx -> public/js/scalping-app.js (' + result.code.length + ' bytes)');
