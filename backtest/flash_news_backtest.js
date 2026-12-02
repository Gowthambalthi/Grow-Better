const fs = require('fs');
const path = require('path');

// ==================== CONFIG ====================
const CFG = {
    session_start: 9 * 60 + 15,   // 09:15
    session_end: 15 * 60 + 15,    // 15:15
    blocked_start: 11 * 60 + 30,  // 11:30
    blocked_end: 13 * 60 + 30,    // 13:30
    
    // News-driven params
    min_impact_score: 20,         // Only high-impact news
    target_r: 4.0,                // 4R target (news moves trend)
    stop_atr_mult: 1.0,           // Tighter stop: 1R = 1×ATR
    max_hold_bars: 180,           // Max 3 hours (news moves can last)
    
    // Filters
    min_atr_pct: 0.15,
    max_atr_pct: 5.0,
    min_volume_ratio: 1.5,        // Need volume confirmation
    
    // Direction mapping from keywords
    bullish_keywords: [
        'result', 'earning', 'profit', 'beat', 'growth', 'revenue up',
        'order', 'contract', 'deal', 'agreement', 'mou', 'partnership',
        'acquisition', 'buyback', 'dividend', 'bonus', 'expansion',
        'appointment', 'ceo', 'cfo', 'md', 'director.*appoint',
        'capacity', 'plant', 'factory', 'new.*product', 'launch',
        'q1', 'q2', 'q3', 'q4', 'fy'
    ],
    bearish_keywords: [
        'loss', 'miss', 'decline', 'fall', 'drop',
        'resign', 'resignation', 'ceo.*resign', 'cfo.*resign', 'director.*resign',
        'insolvency', 'bankruptcy', 'nclt', 'nclat', 'sebi.*investigat',
        'shutdown', 'closure', 'strike', 'fire', 'accident', 'cyber',
        'hack', 'breach', 'penalty', 'fine', 'show cause'
    ]
};

const FROZEN_COST = 41.5578;
const DATA_CUTOFF = "2026-10-06";
const WIN_START = "2025-01-01";
const DISCOVERY_END = "2025-12-31";

function mm_of(ts) {
    try { return parseInt(ts.substring(11, 13)) * 60 + parseInt(ts.substring(14, 16)); }
    catch (e) { return null; }
}

function ema(values, period) {
    const n = values.length;
    if (n < period) return new Array(n).fill(NaN);
    const alpha = 2.0 / (period + 1);
    const result = new Array(n).fill(NaN);
    let sum = 0;
    for (let i = 0; i < period; i++) sum += values[i];
    result[period - 1] = sum / period;
    for (let i = period; i < n; i++) {
        result[i] = alpha * values[i] + (1 - alpha) * result[i - 1];
    }
    return result;
}

function atr(h, l, c, period) {
    const n = h.length;
    if (n < period + 1) return new Array(n).fill(NaN);
    const tr = new Array(n).fill(0);
    tr[0] = h[0] - l[0];
    for (let i = 1; i < n; i++) {
        tr[i] = Math.max(h[i] - l[i], Math.abs(h[i] - c[i-1]), Math.abs(l[i] - c[i-1]));
    }
    const result = new Array(n).fill(NaN);
    let sum = 0;
    for (let i = 0; i < period; i++) sum += tr[i];
    result[period - 1] = sum / period;
    const alpha = 1.0 / period;
    for (let i = period; i < n; i++) {
        result[i] = alpha * tr[i] + (1 - alpha) * result[i - 1];
    }
    return result;
}

function resample_to_5m(candles_1m) {
    const bars = [];
    let current_bar = null;
    let session_cum_pv = 0;
    let session_cum_vol = 0;
    let current_session_day = null;
    for (const c of candles_1m) {
        const ts = c[0];
        const o = c[1], h = c[2], l = c[3], close = c[4], v = c[5];
        const m = mm_of(ts);
        if (m === null) continue;
        const day = ts.substring(0, 10);
        if (day !== current_session_day) {
            session_cum_pv = 0; session_cum_vol = 0; current_session_day = day;
        }
        const bar_idx = Math.floor(m / 5);
        if (current_bar === null || bar_idx !== current_bar.idx) {
            if (current_bar !== null) bars.push(current_bar);
            session_cum_pv += close * v; session_cum_vol += v;
            const vwap = session_cum_vol > 0 ? session_cum_pv / session_cum_vol : close;
            current_bar = {idx: bar_idx, ts: ts, o: o, h: h, l: l, c: close, v: v, first_m: m, last_m: m, vwap: vwap};
        } else {
            current_bar.h = Math.max(current_bar.h, h);
            current_bar.l = Math.min(current_bar.l, l);
            current_bar.c = close;
            current_bar.v += v;
            current_bar.last_m = m;
            session_cum_pv += close * v; session_cum_vol += v;
            current_bar.vwap = session_cum_vol > 0 ? session_cum_pv / session_cum_vol : close;
        }
    }
    if (current_bar !== null) bars.push(current_bar);
    return bars;
}

function load_flash_news(split) {
    const file = 'C:/Users/goutham/openalgo/data/news/flash_history.jsonl';
    if (!fs.existsSync(file)) return {};
    
    
    const content = fs.readFileSync(file, 'utf8');
    const lines = content.trim().split('\n');
    
    let loaded = 0;
    for (const line of lines) {
        try {
            const item = JSON.parse(line);
            const date = item.date;
            if (!date) continue;
            
            if (split === 'discovery') {
                if (date < WIN_START || date > DISCOVERY_END) continue;
            } else if (split === 'heldout') {
                if (date <= DISCOVERY_END || date > DATA_CUTOFF) continue;
            }
            
            if (item.direction !== 'UP' && item.direction !== 'DOWN') continue;
            
            const direction = item.direction === 'UP' ? 'LONG' : 'SHORT';
            
            const news = {
                symbol: item.symbol,
                date: date,
                pubDate: new Date(item.ts).toISOString(),
                title: item.title,
                description: item.text,
                direction: direction,
                kind: item.kind,
                category: item.category,
                materiality: item.materiality,
                impactScore: 50
            };
            
            
            
            loaded++;
        } catch (e) {}
    }
    console.log('Loaded ' + loaded + ' high-impact news items for ' + split + ' (' + Object.keys(news_by_date).length + ' dates)');
    return news_by_date;
}

function determine_direction(title, description) {
    const text = (title + ' ' + description).toLowerCase();
    let bullish = 0, bearish = 0;
    
    for (const kw of CFG.bullish_keywords) {
        const regex = new RegExp(kw, 'i');
        if (regex.test(text)) bullish++;
    }
    for (const kw of CFG.bearish_keywords) {
        const regex = new RegExp(kw, 'i');
        if (regex.test(text)) bearish++;
    }
    
    if (bullish > bearish) return 'LONG';
    if (bearish > bullish) return 'SHORT';
    return null;
}

function load_news() {
    const news_file = 'C:/Users/goutham/openalgo/backtest/live_news.json';
    if (!fs.existsSync(news_file)) return [];
    try {
        const data = JSON.parse(fs.readFileSync(news_file, 'utf8'));
        return data.items || [];
    } catch (e) {
        return [];
    }
}

function load_symbol_data(symbol, split) {
    const data_path = path.join(__dirname, '..', 'data', 'ohlcv_1m_full', symbol + '.json');
    if (!fs.existsSync(data_path)) return [];
    const data = JSON.parse(fs.readFileSync(data_path, 'utf8'));
    const candles = data.candles || [];
    if (!candles.length) return [];
    
    const keep_days = new Set();
    for (const c of candles) {
        const d = c[0].substring(0, 10);
        if (split === 'discovery') { if (d >= WIN_START && d <= DISCOVERY_END) keep_days.add(d); }
        else if (split === 'heldout') { if (d > DISCOVERY_END && d <= DATA_CUTOFF) keep_days.add(d); }
    }
    
    const sessions = [];
    let cur = null;
    for (const c of candles) {
        const d = c[0].substring(0, 10);
        if (!keep_days.has(d)) continue;
        const [ts, o, h, l, close, v] = c;
        const m = mm_of(ts);
        if (m < 0) continue;
        if (!cur || cur.day !== d) {
            cur = {day: d, ts: [], o: [], h: [], l: [], c: [], v: [], m: []};
            sessions.push(cur);
        }
        cur.ts.push(ts); cur.m.push(m); cur.o.push(o); cur.h.push(h); cur.l.push(l); cur.c.push(close); cur.v.push(v);
    }
    const out = [];
    for (const s of sessions) {
        if (s.ts.length < 20) continue;
        s.n = s.ts.length;
        out.push(s);
    }
    return out;
}

function run_backtest(symbol, sessions, news_by_date) {
    const all_trades = [];
    
    for (const s of sessions) {
        const day_str = s.day;
        const n = s.n;
        const ts_arr = s.ts;
        const o = s.o; const h = s.h; const l = s.l; const c = s.c; const v = s.v; const m_arr = s.m;
        
        // Get news for this day
        const day_news = news_by_date[day_str] || [];
        if (day_news.length === 0) continue; // Only trade on news days
        
        // Resample to 5m for ATR/VWAP
        const candles_1m = [];
        for (let i = 0; i < n; i++) {
            candles_1m.push([ts_arr[i], o[i], h[i], l[i], c[i], v[i]]);
        }
        const bars_5m = resample_to_5m(candles_1m);
        if (bars_5m.length < 20) continue;
        
        const h5 = bars_5m.map(b => b.h);
        const l5 = bars_5m.map(b => b.l);
        const c5 = bars_5m.map(b => b.c);
        const v5 = bars_5m.map(b => b.v);
        const atr5 = atr(h5, l5, c5, 14);
        const vol_avg5 = ema(v5, 20);
        
        // Map 1m to 5m index
        const m_to_5m_idx = {};
        for (let i = 0; i < bars_5m.length; i++) {
            for (let m = bars_5m[i].first_m; m <= bars_5m[i].last_m; m++) {
                m_to_5m_idx[m] = i;
            }
        }
        
        // Process each news item for this symbol
        for (const news of day_news) {
            if (news.impactScore < CFG.min_impact_score) continue;
            if (news.symbol !== symbol) continue;
            
            const direction = news.direction;
            if (!direction) continue; // Neutral news, skip
            
            // Find entry time (next 5m bar after news timestamp)
            const news_time = new Date(news.pubDate);
            const news_minute = news_time.getHours() * 60 + news_time.getMinutes();
            
            // Only trade during session hours
            if (news_minute < CFG.session_start || news_minute >= CFG.session_end) continue;
            if (news_minute >= CFG.blocked_start && news_minute < CFG.blocked_end) continue;
            
            // Find 5m bar index at news time
            const idx5 = m_to_5m_idx[news_minute];
            if (idx5 === undefined || idx5 < 15) continue; // Need enough history for ATR
            
            const bar5 = bars_5m[idx5];
            const atr_val = atr5[idx5];
            const vol_avg = vol_avg5[idx5];
            if (!isFinite(atr_val) || !isFinite(vol_avg)) continue;
            
            // Volume confirmation
            const vol_ratio = vol_avg > 0 ? bar5.v / vol_avg : 0;
            if (vol_ratio < CFG.min_volume_ratio) continue;
            
            const atr_pct = (atr_val / bar5.c) * 100;
            if (atr_pct < CFG.min_atr_pct || atr_pct > CFG.max_atr_pct) continue;
            
            // Entry at next 1m bar open
            const entry_1m_idx = ts_arr.findIndex((_, i) => m_arr[i] > bar5.last_m);
            if (entry_1m_idx === -1 || entry_1m_idx >= n) continue;
            
            const entry_price = o[entry_1m_idx];
            const stop_dist = atr_val * CFG.stop_atr_mult;
            const stop_price = direction === 'LONG' ? entry_price - stop_dist : entry_price + stop_dist;
            const target_price = direction === 'LONG' ? entry_price + stop_dist * CFG.target_r : entry_price - stop_dist * CFG.target_r;
            
            const max_hold_idx = Math.min(n - 1, entry_1m_idx + CFG.max_hold_bars);
            let gross = null;
            
            for (let k = entry_1m_idx; k <= max_hold_idx; k++) {
                const mk = m_arr[k];
                if (mk >= CFG.session_end) {
                    const exit_price = c[k];
                    gross = direction === 'LONG' ? (exit_price / entry_price - 1) * 10000 : (entry_price / exit_price - 1) * 10000;
                    break;
                }
                if (direction === 'LONG' && l[k] <= stop_price) { gross = -stop_dist / entry_price * 10000; break; }
                if (direction === 'SHORT' && h[k] >= stop_price) { gross = -stop_dist / entry_price * 10000; break; }
                if (direction === 'LONG' && h[k] >= target_price) { gross = stop_dist * CFG.target_r / entry_price * 10000; break; }
                if (direction === 'SHORT' && l[k] <= target_price) { gross = stop_dist * CFG.target_r / entry_price * 10000; break; }
            }
            
            if (gross !== null) {
                const net = gross - FROZEN_COST;
                all_trades.push({
                    symbol, date: day_str, time: ts_arr[entry_1m_idx].substring(11, 16),
                    side: direction, news_title: news.title.substring(0, 80),
                    impact: news.impactScore, entry: entry_price, stop: stop_price,
                    target: target_price, gross_bps: gross, net_bps: net,
                    r: gross / (stop_dist / entry_price * 10000)
                });
            }
        }
    }
    return all_trades;
}

function judge(name, trades) {
    if (!trades || trades.length === 0) return {name, n: 0, win_rate: 0, gross_bps: 0, net_bps: 0, pf: 0};
    const n = trades.length;
    const wins = trades.filter(t => t.net_bps > 0);
    const losses = trades.filter(t => t.net_bps < 0);
    const win_rate = wins.length / n * 100;
    const gross = trades.reduce((sum, t) => sum + t.gross_bps, 0);
    const net = trades.reduce((sum, t) => sum + t.net_bps, 0);
    const gross_win = wins.reduce((sum, t) => sum + t.gross_bps, 0);
    const gross_loss = Math.abs(losses.reduce((sum, t) => sum + t.gross_bps, 0));
    const pf = gross_loss > 0 ? gross_win / gross_loss : 0;
    return {name, n, win_rate: win_rate.toFixed(1), gross_bps: gross.toFixed(1), net_bps: net.toFixed(1), pf: pf.toFixed(2)};
}

function main() {
    load_flash_news(split); // Just to ensure it works
    const args = process.argv.slice(2);
    let split = 'discovery';
    let limit = 0;
    for (let i = 0; i < args.length; i++) {
        if (args[i] === '--split' && i + 1 < args.length) split = args[i + 1];
        if (args[i] === '--limit' && i + 1 < args.length) limit = parseInt(args[i + 1]);
    }
    
    const data_dir = path.join(__dirname, '..', 'data', 'ohlcv_1m_full');
    if (!fs.existsSync(data_dir)) { console.error('Data directory not found'); process.exit(1); }
    
    let symbols = fs.readdirSync(data_dir).filter(f => f.endsWith('.json')).map(f => f.replace('.json', '')).sort();
    if (limit > 0) symbols = symbols.slice(0, limit);
    
    // Load all news once
    const news_by_date = load_flash_news(split);
    console.log(`Loaded ${all_news.length} news items`);
    
    // Group news by date
    
    
        
        
        
    }
    console.log(`News covers ${Object.keys(news_by_date).length} dates`);
    
    console.log('=== News-Driven Strategy ===');
    console.log(`split=${split} | symbols=${symbols.length} | impact>=${CFG.min_impact_score} | target=${CFG.target_r}R | stop=${CFG.stop_atr_mult}×ATR`);
    
    let all_trades = [];
    for (const sym of symbols) {
        const sessions = load_symbol_data(sym, split);
        const trades = run_backtest(sym, sessions, news_by_date);
        all_trades = all_trades.concat(trades);
    }
    
    const r = judge('NewsDriven', all_trades);
    console.log(`${r.name}  n=${r.n} win=${r.win_rate}% gross=${r.gross_bps} net=${r.net_bps} pf=${r.pf}`);
    
    // By side
    const longs = all_trades.filter(t => t.side === 'LONG');
    const shorts = all_trades.filter(t => t.side === 'SHORT');
    if (longs.length) console.log(`  LONG: n=${longs.length} win=${(longs.filter(t=>t.net_bps>0).length/longs.length*100).toFixed(1)}% net=${longs.reduce((s,t)=>s+t.net_bps,0).toFixed(1)}`);
    if (shorts.length) console.log(`  SHORT: n=${shorts.length} win=${(shorts.filter(t=>t.net_bps>0).length/shorts.length*100).toFixed(1)}% net=${shorts.reduce((s,t)=>s+t.net_bps,0).toFixed(1)}`);
    
    const out_dir = path.join(__dirname, 'news_driven_' + split);
    if (!fs.existsSync(out_dir)) fs.mkdirSync(out_dir, {recursive: true});
    if (all_trades.length > 0) {
        const headers = Object.keys(all_trades[0]).join(',');
        const rows = all_trades.map(t => Object.values(t).map(v => typeof v === 'string' ? '"' + v + '"' : v).join(',')).join('\n');
        fs.writeFileSync(path.join(out_dir, 'trades.csv'), headers + '\n' + rows);
        console.log('Saved ' + all_trades.length + ' trades to ' + out_dir);
    }
}

main();
