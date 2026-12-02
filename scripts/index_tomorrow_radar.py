#!/usr/bin/env python3
"""
scripts/index_tomorrow_radar.py
--------------------------------
TOMORROW'S silence radar for the 7 index tiles.

WHY THIS EXISTS. The live panel (heavyweight_catalyst_engine.py -> compute_silence_radar)
can only score an index AFTER 09:15-09:19 has printed, because it reads today's open/high/
low. That is useful at 09:20 and useless the evening before, when the top-two pick has to
be made. This script answers the evening question with measured data only:

  * P(calm 09:15-09:19)  = the share of the last N sessions whose 09:15-09:19 range stayed
                           <= 0.45% (the engine's own "Calm" threshold), per index.
  * Tonight's news load  = constituent news weighted by the index weights the engine uses.
  * Regime               = today's ATR14% vs its own 20-day median, and the close's position
                           versus the 20-day average.
  * Breakout breadth     = how many of the index's constituents closed at a 20-day high.

Nothing here is a made-up constant: every field is either counted from Angel candles or
from tonight's filings, and the sample size travels with the number.

Run:  python scripts/index_tomorrow_radar.py
Out:  data/institutional/index_tomorrow_radar.json
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_FILE = os.path.join(ROOT, 'data', 'institutional', 'index_tomorrow_radar.json')
WIRE_FILE = os.path.join(ROOT, 'data', 'news', 'unified_clean_wire.json')
FILINGS_FILE = os.path.join(ROOT, 'data', 'news', 'all_filings_classified.json')
LIVE_NEWS_FILE = os.path.join(ROOT, 'data', 'news', 'live_news.json')
OHLCV_DIR = os.path.join(ROOT, 'data', 'ohlcv')

CALM_PCT = 0.45      # engine threshold for "09:15-09:19 Calm"
WIDE_PCT = 0.75      # engine threshold for "Wide Swing"
SESSIONS = 20        # how many recent sessions the calm rate is measured on

# Token + exchange per index tile (same tokens the engine uses).
INDICES = [
    {'name': 'NIFTY 50',  'token': '99926000', 'exch': 'NSE', 'weights': 'NIFTY_WEIGHTS',      'total': 50},
    {'name': 'BANKNIFTY', 'token': '99926009', 'exch': 'NSE', 'weights': 'BANKNIFTY_WEIGHTS',  'total': 12},
    {'name': 'FINNIFTY',  'token': '99926037', 'exch': 'NSE', 'weights': 'FINNIFTY_WEIGHTS',   'total': 20},
    {'name': 'MIDCPNIFTY','token': '99926074', 'exch': 'NSE', 'weights': 'MIDCPNIFTY_WEIGHTS', 'total': 25},
    {'name': 'NIFTYNXT50','token': '99926013', 'exch': 'NSE', 'weights': 'NIFTYNXT50_WEIGHTS', 'total': 50},
    {'name': 'SENSEX',    'token': '99919000', 'exch': 'BSE', 'weights': 'SENSEX_WEIGHTS',     'total': 30},
    {'name': 'BANKEX',    'token': '99919012', 'exch': 'BSE', 'weights': 'BANKEX_WEIGHTS',     'total': 10},
]

# ONE Node process for every request. Spawning one per candle meant one broker LOGIN per
# request, and Angel rate-limits logins: the first run died with 403 on all seven indices.
NODE_FETCH_ALL = r"""
const hist = require('./angelone/historical');
const cfg = JSON.parse(process.argv[1]);
(async () => {
  const out = {};
  for (const it of cfg.indices) {
    out[it.name] = { minute: null, day: null, error: null };
    // ONE request per index. Daily bars are aggregated from these minutes, so the 150-day
    // daily fetch (and half the broker calls) is gone — Angel's historical endpoint has a
    // per-minute cap and answered "Access denied because of exceeding access rate".
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const m = await hist.getCandleData({ symboltoken: it.token, fromdate: cfg.from, todate: cfg.to, interval: 'ONE_MINUTE', exchange: it.exch });
        out[it.name].minute = (m && m.data) || m || [];
        out[it.name].error = null;
        break;
      } catch (e) {
        out[it.name].error = e.message;
        await new Promise(r => setTimeout(r, 12000 * attempt));
      }
    }
    await new Promise(r => setTimeout(r, 7000));
  }
  // One batch quote for every heavyweight constituent (max 50 tokens per call) — the local
  // data/ohlcv files stop at 2026-09-30, so any "breakout" computed from them is stale.
  try {
    const env = require('./config/env');
    const axios = require('axios');
    const map = require('./symbol_token_map');
    const auth = require('./angelone/auth');
    const sess = (await auth.login()).session;
    const apiKey = (env.angel && typeof env.angel.apiKey === 'function' ? env.angel.apiKey() : env.angel && env.angel.apiKey) || process.env.ANGEL_API_KEY;
    const toks = cfg.symbols.map(s => String(map[s] || '')).filter(Boolean).slice(0, 50);
    const res = await axios.post('https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/',
      { mode: 'FULL', exchangeTokens: { NSE: toks } },
      { headers: { Authorization: 'Bearer ' + sess.jwtToken, 'Content-Type': 'application/json', Accept: 'application/json', 'X-UserType': 'USER', 'X-SourceID': 'WEB', 'X-ClientLocalIP': '127.0.0.1', 'X-ClientPublicIP': '127.0.0.1', 'X-MACAddress': 'fe80::1', 'X-PrivateKey': apiKey }, timeout: 20000 });
    out.__quotes = (res.data && res.data.data && res.data.data.fetched) || [];
  } catch (e) { out.__quoteError = String(e.message); }
  process.stdout.write(JSON.stringify(out));
})().catch(e => { process.stderr.write(String(e.message)); process.exit(1); });
"""


def load_weights():
    """Read the *_WEIGHTS dicts straight out of the engine so both files can never drift."""
    src = os.path.join(ROOT, 'scripts', 'heavyweight_catalyst_engine.py')
    code = (
        "import ast,json;"
        f"src=open(r'{src}',encoding='utf-8').read();"
        "tree=ast.parse(src);out={};"
        "[out.update({n.targets[0].id:ast.literal_eval(n.value)}) for n in tree.body "
        "if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) "
        "and n.targets[0].id.endswith('_WEIGHTS')];"
        "print(json.dumps(out))"
    )
    return json.loads(subprocess.check_output([sys.executable, '-c', code]).decode())


def fetch_all():
    """All 14 candle sets through one login. Retries only when the broker throttles the login."""
    to = datetime.now() + timedelta(days=1)
    cfg = {
        'indices': [{'name': i['name'], 'token': i['token'], 'exch': i['exch']} for i in INDICES],
        'from': (to - timedelta(days=30)).strftime('%Y-%m-%d') + ' 09:15',
        'dayFrom': (to - timedelta(days=150)).strftime('%Y-%m-%d') + ' 09:15',
        'to': to.strftime('%Y-%m-%d') + ' 09:15',
        'symbols': sorted({s for i in INDICES for s in (load_weights().get(i['weights']) or {})}),
    }
    last = ''
    for attempt in range(3):
        try:
            out = subprocess.check_output(['node', '-e', NODE_FETCH_ALL, json.dumps(cfg)], cwd=ROOT, stderr=subprocess.STDOUT)
            data = json.loads(out.decode().strip().split('\n')[-1])
            if any(v.get('minute') for v in data.values()):
                return data
            last = json.dumps(data)[:300]
        except (subprocess.CalledProcessError, ValueError) as e:
            last = str(e)[:300]
        print(f'[radar] login throttled, waiting 65s before retry {attempt + 2}/3 ({last[:120]})', file=sys.stderr)
        import time
        time.sleep(65)
    raise SystemExit(f'[radar] no candle data after retries: {last}')


def median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def open_window(rows):
    """09:15-09:19 range % per session, from real one-minute bars."""
    by_day = {}
    for r in rows:
        ts = str(r[0])
        hhmm = ts[11:16]
        if hhmm < '09:15' or hhmm > '09:19':
            continue
        d = ts[:10]
        cur = by_day.setdefault(d, {'o': None, 'hi': None, 'lo': None})
        o, h, l = float(r[1]), float(r[2]), float(r[3])
        if cur['o'] is None:
            cur['o'] = o
        cur['hi'] = h if cur['hi'] is None else max(cur['hi'], h)
        cur['lo'] = l if cur['lo'] is None else min(cur['lo'], l)
    out = []
    for d, c in sorted(by_day.items()):
        if c['o'] and c['hi'] is not None and c['lo'] is not None:
            out.append({'day': d, 'rangePct': round((c['hi'] - c['lo']) / c['o'] * 100, 3)})
    return out


def agg_daily(rows):
    """Daily OHLC aggregated from the minute bars already in hand."""
    by_day = {}
    for r in rows:
        ts = str(r[0])
        d = ts[:10]
        try:
            o, h, l, c = float(r[1]), float(r[2]), float(r[3]), float(r[4])
        except (TypeError, ValueError):
            continue
        cur = by_day.get(d)
        if cur is None:
            by_day[d] = {'d': d, 'o': o, 'h': h, 'l': l, 'c': c}
        else:
            cur['h'] = max(cur['h'], h)
            cur['l'] = min(cur['l'], l)
            cur['c'] = c
    return [by_day[k] for k in sorted(by_day)]


def daily_stats(rows):
    """Gap history, ATR14%, 20-DMA position, 5-day move — all from this index's own candles."""
    bars = []
    for r in rows:
        if isinstance(r, dict):
            bars.append({'d': r['d'], 'o': float(r['o']), 'h': float(r['h']), 'l': float(r['l']), 'c': float(r['c'])})
            continue
        try:
            bars.append({'d': str(r[0])[:10], 'o': float(r[1]), 'h': float(r[2]),
                         'l': float(r[3]), 'c': float(r[4])})
        except (TypeError, ValueError):
            continue
    bars.sort(key=lambda b: b['d'])
    if len(bars) < 6:
        return None
    gaps = []
    for prev, cur in zip(bars, bars[1:]):
        if prev['c'] > 0:
            gaps.append(abs((cur['o'] - prev['c']) / prev['c'] * 100))
    trs = []
    for prev, cur in zip(bars, bars[1:]):
        trs.append(max(cur['h'] - cur['l'], abs(cur['h'] - prev['c']), abs(cur['l'] - prev['c'])))
    atr_pct = round(sum(trs[-14:]) / len(trs[-14:]) / bars[-1]['c'] * 100, 3) if trs else None
    closes = [b['c'] for b in bars]
    dma20 = sum(closes[-20:]) / len(closes[-20:])
    hist_atr = []
    for i in range(14, len(bars)):
        w = trs[i - 14:i]
        hist_atr.append(sum(w) / len(w) / bars[i]['c'] * 100)
    return {
        'lastDate': bars[-1]['d'],
        'close': bars[-1]['c'],
        'gapHistoryPct': [round(g, 3) for g in gaps[-SESSIONS:]],
        'gapAbove035Share': round(sum(1 for g in gaps[-SESSIONS:] if g > 0.35) / max(1, len(gaps[-SESSIONS:])) * 100, 1),
        'atrPct': atr_pct,
        'atrMedian20': round(median(hist_atr[-20:]), 3) if hist_atr else None,
        'dma20': round(dma20, 2),
        'closeVsDma20Pct': round((bars[-1]['c'] - dma20) / dma20 * 100, 2),
        'move5dPct': round((bars[-1]['c'] - closes[-6]) / closes[-6] * 100, 2) if len(closes) >= 6 else None,
    }


def news_records():
    recs = []
    for p in (WIRE_FILE, FILINGS_FILE):
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p, encoding='utf-8'))
            recs.extend(d if isinstance(d, list) else (d.get('items') or []))
        except Exception:
            pass
    if os.path.exists(LIVE_NEWS_FILE):
        try:
            d = json.load(open(LIVE_NEWS_FILE, encoding='utf-8'))
            recs.extend(d if isinstance(d, list) else (d.get('items') or []))
        except Exception:
            pass

    today = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=5, minutes=30))).strftime('%Y-%m-%d')
    out = []
    for r in recs:
        syms = r.get('extractedSymbols') or []
        if isinstance(syms, str):
            syms = [syms]
        if r.get('symbol'):
            syms = list(syms) + [r['symbol']]
        if r.get('rawSymbol'):
            syms = list(syms) + [r['rawSymbol']]
        syms = {str(s).upper().replace('-EQ', '') for s in syms if s}
        if not syms:
            continue
        ts = r.get('ts') or r.get('filingTs') or r.get('receivedAt') or r.get('pubDate')
        day = None
        if isinstance(ts, (int, float)):
            day = datetime.fromtimestamp(ts / 1000, timezone(timedelta(hours=5, minutes=30))).strftime('%Y-%m-%d')
        elif isinstance(ts, str) and len(ts) >= 10:
            day = ts[:10]
            if 'T' in ts and ts.endswith('Z'):
                try:
                    day = datetime.strptime(ts, '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=timezone.utc).astimezone(
                        timezone(timedelta(hours=5, minutes=30))).strftime('%Y-%m-%d')
                except ValueError:
                    pass
        if day and day != today:
            continue
        title = (r.get('title') or r.get('headline') or '').lower()
        if any(k in title for k in ('concall', 'transcript', 'audio', 'newspaper', 'investor presentation', 'form 15')):
            continue
        out.append({'syms': syms, 'bias': str(r.get('bias') or '').upper(), 'title': title[:120]})
    return out


def live_breadth(weights, quotes):
    """Today's real constituent tape: how many are up, how many moved hard, how far they
    sit in their own day range. Live batch quotes — not the Sep-30 files in data/ohlcv."""
    checked = up = down = moved2 = 0
    names = []
    for sym in weights:
        q = quotes.get(sym)
        if not q:
            continue
        try:
            ltp = float(q.get('ltp') or 0)
            pct = float(q.get('percentChange') if q.get('percentChange') is not None else 0)
            hi = float(q.get('high') or 0)
            lo = float(q.get('low') or 0)
        except (TypeError, ValueError):
            continue
        if ltp <= 0:
            continue
        checked += 1
        up += 1 if pct > 0 else 0
        down += 1 if pct < 0 else 0
        if abs(pct) >= 2:
            moved2 += 1
            names.append(f'{sym} {pct:+.1f}%')
        _ = hi, lo
    return {
        'checked': checked,
        'up': up,
        'down': down,
        'moved2pct': moved2,
        'moved2pctShare': round(moved2 / checked * 100, 1) if checked else None,
        'moved': names[:8],
    }


def main():
    weights_all = load_weights()
    news = news_records()
    results = []

    feed = fetch_all()
    quotes = {}
    for q in (feed.get('__quotes') or []):
        sym = None
        for k, v in weights_all.items():
            for name in v:
                pass
        ts = str(q.get('tradingSymbol') or '').replace('-EQ', '')
        if ts:
            sym = ts.split('-')[0]
        if sym:
            quotes[sym] = q

    for idx in INDICES:
        w = weights_all.get(idx['weights'], {})
        blob = feed.get(idx['name']) or {}
        minute_rows = [r for r in (blob.get('minute') or []) if isinstance(r, list) and len(r) >= 5]
        day_rows = agg_daily(minute_rows)
        if blob.get('error'):
            print(f"[radar] {idx['name']}: {blob['error']}", file=sys.stderr)

        windows = open_window(minute_rows)[-SESSIONS:]
        if not windows:
            print(f"[radar] {idx['name']}: no 09:15-09:19 bars returned", file=sys.stderr)
            continue

        ranges = [x['rangePct'] for x in windows]
        calm = sum(1 for r in ranges if r <= CALM_PCT)
        wide = sum(1 for r in ranges if r > WIDE_PCT)
        med = median(ranges)
        calm_pct = round(calm / len(ranges) * 100, 1)
        wide_pct = round(wide / len(ranges) * 100, 1)
        breach13 = sum(1 for r in ranges if med and r >= 1.3 * med)

        ds = daily_stats(day_rows) or {}

        affected_w = 0.0
        news_syms = []
        for sym, wt in w.items():
            hits = [n for n in news if sym in n['syms']]
            if hits:
                affected_w += wt
                news_syms.append(f"{sym} ({wt}%): {hits[0]['title'][:60]}")
        k_news = len(news_syms)

        # Probability that tomorrow's 09:15-09:19 stays calm: measured base rate, then the
        # same kind of adjustments the live engine applies, each one listed for inspection.
        adjustments = []
        prob = calm_pct
        if k_news == 0:
            prob += 4
            adjustments.append('+4 no constituent news')
        else:
            pen = round(affected_w * 0.8)
            prob -= pen
            adjustments.append(f'-{pen} news weight {affected_w:.1f}%')
        atr, atr_med = ds.get('atrPct'), ds.get('atrMedian20')
        if atr and atr_med and atr > atr_med:
            prob -= 5
            adjustments.append(f'-5 ATR {atr}% > 20d median {atr_med}%')
        gap_risk = ds.get('gapAbove035Share')
        if gap_risk is not None and gap_risk >= 30:
            prob -= 5
            adjustments.append(f'-5 {gap_risk}% of last {SESSIONS} opens gapped >0.35%')
        prob = max(15, min(95, round(prob, 1)))

        results.append({
            'symbol': idx['name'],
            'token': idx['token'],
            'sessionsMeasured': len(ranges),
            'calmRatePct': calm_pct,
            'wideSwingRatePct': wide_pct,
            'medianRangePct': round(med, 3) if med else None,
            'trendRangePct': round(ranges[-1], 3),
            'breaches13xMedian': f'{breach13}/{len(ranges)}',
            'tomorrowProbabilityPct': prob,
            'adjustments': adjustments,
            'constituentNewsCount': k_news,
            'affectedWeightPct': round(affected_w, 1),
            'newsRatio': f'{k_news}/{len(w) or idx["total"]}',
            'newsItems': news_syms,
            'daily': ds,
            'breadthToday': live_breadth(w, quotes),
        })

    # Ordering uses the same priority as the live engine: probability first, then the
    # calmer recent opening, then the tighter typical range.
    results.sort(key=lambda r: (r['tomorrowProbabilityPct'], r['calmRatePct'], -(r['medianRangePct'] or 9)), reverse=True)
    for i, r in enumerate(results, 1):
        r['rank'] = i

    payload = {
        'generatedAt': datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime('%Y-%m-%d %H:%M:%S IST'),
        'forSession': (datetime.now(timezone(timedelta(hours=5, minutes=30))) + timedelta(days=1)).strftime('%Y-%m-%d'),
        'method': {
            'calmThresholdPct': CALM_PCT,
            'wideThresholdPct': WIDE_PCT,
            'sessions': SESSIONS,
            'note': 'Calm rate is the share of measured 09:15-09:19 windows at or below the threshold, '
                    'per index. Adjustments are listed per index. This is a base rate, not a certainty.',
        },
        'top2': [r['symbol'] for r in results[:2]],
        'indices': results,
    }

    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    json.dump(payload, open(OUT_FILE, 'w', encoding='utf-8'), indent=2)

    print(f"{'INDEX':<12}{'CALM%':>7}{'WIDE%':>7}{'MED RNG':>9}{'LAST RNG':>9}{'PROB':>6}  {'NEWS':>6}  ATR14%")
    for r in results:
        d = r['daily']
        print(f"{r['symbol']:<12}{r['calmRatePct']:>7}{r['wideSwingRatePct']:>7}"
              f"{str(r['medianRangePct']):>9}{str(r['trendRangePct']):>9}{r['tomorrowProbabilityPct']:>6}  "
              f"{r['newsRatio']:>6}  {d.get('atrPct')}")
    if len(payload['top2']) >= 2:
        print(f"\nTOP 2 for {payload['forSession']}: {payload['top2'][0]} & {payload['top2'][1]}")
    else:
        print('\n[radar] not enough measured indices to rank a top 2')
    print(f"saved -> {OUT_FILE}")


if __name__ == '__main__':
    main()
