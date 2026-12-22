const { getCandleData } = require('./angelone/historical');
const SYMBOL_TOKEN_MAP = require('./symbol_token_map.js');

const FROM_DATE = '2026-10-01 09:15';
const TO_DATE = '2026-10-30 15:30';
const INTERVAL = 'ONE_DAY';
const EXCHANGE = 'NSE';
const DELAY_MS = 200;
const BATCH_SIZE = 50;

async function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

async function fetchSymbol(symbol, token) {
    try {
        const data = await getCandleData({
            symboltoken: token,
            fromdate: FROM_DATE,
            todate: TO_DATE,
            interval: INTERVAL,
            exchange: EXCHANGE
        });
        return { symbol, token, data, error: null };
    } catch (e) {
        return { symbol, token, data: null, error: e.message };
    }
}

async function fetchAll() {
    const symbols = Object.entries(SYMBOL_TOKEN_MAP);
    console.log('Total symbols to fetch:', symbols.length);
    
    const results = [];
    let success = 0;
    let failed = 0;
    
    for (let i = 0; i < symbols.length; i += BATCH_SIZE) {
        const batch = symbols.slice(i, i + BATCH_SIZE);
        console.log('Processing batch ' + (Math.floor(i/BATCH_SIZE) + 1) + '/' + Math.ceil(symbols.length/BATCH_SIZE) + ' (' + batch.length + ' symbols)...');
        
        for (const [symbol, token] of batch) {
            const result = await fetchSymbol(symbol, token);
            results.push(result);
            
            if (result.error) {
                failed++;
                console.log('  FAILED ' + symbol + ' (' + token + '): ' + result.error);
            } else {
                success++;
                console.log('  OK ' + symbol + ' (' + token + '): ' + result.data.length + ' candles');
            }
            
            await sleep(DELAY_MS);
        }
        
        if (i + BATCH_SIZE < symbols.length) {
            console.log('  Batch complete, waiting 2s...');
            await sleep(2000);
        }
    }
    
    console.log('\n=== SUMMARY ===');
    console.log('Total:', symbols.length);
    console.log('Success:', success);
    console.log('Failed:', failed);
    
    const fs = require('fs');
    const path = require('path');
    const outputDir = 'data/oct_2026_daily';
    if (!fs.existsSync(outputDir)) fs.mkdirSync(outputDir, { recursive: true });
    
    for (const result of results) {
        if (result.data && result.data.length > 0) {
            const output = {
                symbol: result.symbol,
                token: result.token,
                interval: INTERVAL,
                from: FROM_DATE,
                to: TO_DATE,
                candles: result.data
            };
            fs.writeFileSync(path.join(outputDir, result.symbol + '.json'), JSON.stringify(output));
        }
    }
    
    const summary = {
        date: new Date().toISOString(),
        from: FROM_DATE,
        to: TO_DATE,
        interval: INTERVAL,
        total: symbols.length,
        success,
        failed,
        results: results.map(r => ({ symbol: r.symbol, token: r.token, candles: r.data?.length || 0, error: r.error }))
    };
    fs.writeFileSync(path.join(outputDir, '_summary.json'), JSON.stringify(summary, null, 2));
    
    console.log('Data saved to', outputDir);
}

fetchAll().then(() => console.log('Done')).catch(e => console.error('Fatal error:', e));
