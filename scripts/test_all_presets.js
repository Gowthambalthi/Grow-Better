const fs = require('fs');
const http = require('http');

const code = fs.readFileSync('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'utf8');
const idxOe = code.indexOf('Oe=[');
const idxOeEnd = code.indexOf('];', idxOe);
const oeStr = code.substring(idxOe + 3, idxOeEnd + 1);

// Safely evaluate Oe array
const presets = eval(oeStr);
console.log(`Parsed ${presets.length} presets.`);

async function runPreset(p) {
    const payload = JSON.stringify({
        filters: p.filters,
        logic: p.logic || "AND",
        page: 1,
        pageSize: 50
    });

    return new Promise((resolve) => {
        const req = http.request({
            hostname: 'localhost',
            port: 4000,
            path: '/custom-scanner/run',
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Content-Length': Buffer.byteLength(payload)
            }
        }, (res) => {
            let data = '';
            res.on('data', chunk => data += chunk);
            res.on('end', () => {
                try {
                    const json = JSON.parse(data);
                    resolve({ id: p.id, name: p.name, logic: p.logic || 'AND', total: json.total || 0 });
                } catch(e) {
                    resolve({ id: p.id, name: p.name, logic: p.logic || 'AND', total: 'ERR' });
                }
            });
        });
        req.on('error', () => resolve({ id: p.id, name: p.name, logic: p.logic || 'AND', total: 'CONN_ERR' }));
        req.write(payload);
        req.end();
    });
}

(async () => {
    for (const p of presets) {
        const res = await runPreset(p);
        console.log(`[${res.id}] '${res.name}' (${res.logic}): ${res.total} matches`);
    }
})();
