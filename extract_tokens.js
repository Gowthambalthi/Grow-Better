const fs = require('fs');
const path = require('path');

const dir = 'data/ohlcv_1m_full';
const files = fs.readdirSync(dir).filter(f => f.endsWith('.json'));

const mapping = {};
let processed = 0;
for (const f of files) {
    const filePath = path.join(dir, f);
    try {
        const content = fs.readFileSync(filePath, 'utf8');
        // Find token in first 200 chars
        const match = content.match(/\"token\":\"(\d+)\"/);
        if (match) {
            const token = match[1];
            const sym = f.replace('.json', '');
            mapping[sym] = token;
        }
    } catch (e) {
        // skip
    }
    processed++;
    if (processed % 200 === 0) {
        console.error('Processing ' + processed + '/' + files.length + '...');
    }
}

console.log('Total symbols with tokens:', Object.keys(mapping).length);

// Write mapping to file
const output = 'const SYMBOL_TOKEN_MAP = ' + JSON.stringify(mapping, null, 2) + ';\nmodule.exports = SYMBOL_TOKEN_MAP;';
fs.writeFileSync('symbol_token_map.js', output);
console.log('Mapping written to symbol_token_map.js');
