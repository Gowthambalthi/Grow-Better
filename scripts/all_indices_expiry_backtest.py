#!/usr/bin/env python3
"""
scripts/all_indices_expiry_backtest.py
---------------------------------------
Afternoon Gamma Breakout on ALL F&O indexes using REAL 5-min candles from Angel One.

Indexes (NSE tokens from liveQuoteEngine.js):
  NIFTY      99926000  lot 50
  BANKNIFTY  99926009  lot 15
  FINNIFTY   99926037  lot 50
  MIDCPNIFTY 99926074  lot 50

INDEX-ONLY strategy (no option premiums — option-chain history not available):
  - Morning range (09:15-12:30): high, low, VWAP.
  - Afternoon (12:30-14:30): breakout above morning high + VWAP => LONG 1 lot index futures.
  - Breakout below morning low + VWAP => SHORT 1 lot index futures.
  - Target: +80 pts => exit at +80 (gamma surge proxy).
  - Trend: +40 pts => exit at +40.
  - Stop: -35 pts adverse => cut at -35.
  - Time exit: 15:15 close otherwise.
  - Friction: Rs 241 round trip (futures brokerage Rs 20 + STT 0.0125% sell + GST + exch + stamp).
  - Capital: Rs 50,000 per index. Lot sizes as above.

Index fut quote convention in Angel 5-min bars: [ts, open, high, low, close, volume].
"""

import os
import sys
import json
import math
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, 'data', 'options', 'all_indices_expiry_backtest_results.json')

INITIAL_CAPITAL = 50000.0
FRICTION_PER_TRADE = 241.0  # futures round trip

# Index config: token, lot, name
INDEXES = [
    {'key': 'NIFTY',      'token': '99926000', 'lot': 50,  'name': 'NIFTY 50'},
    {'key': 'BANKNIFTY',  'token': '99926009', 'lot': 15,  'name': 'BANK NIFTY'},
    {'key': 'FINNIFTY',   'token': '99926037', 'lot': 50,  'name': 'FIN NIFTY'},
    {'key': 'MIDCPNIFTY', 'token': '99926074', 'lot': 50,  'name': 'MIDCAP NIFTY'},
]

# 20 weekly expiry Thursdays: Jul 2026 -> Nov 2026
ALL_EXPIRY_DATES = [
    '2026-07-09', '2026-07-16', '2026-07-23', '2026-07-30',
    '2026-08-06', '2026-08-13', '2026-08-20', '2026-08-27',
    '2026-09-03', '2026-09-10', '2026-09-17', '2026-09-24',
    '2026-10-01', '2026-10-08', '2026-10-15', '2026-10-22',
    '2026-10-29', '2026-11-05', '2026-11-12', '2026-11-19',
]


def fetch_index_candles(token, date_str):
    """Fetch real 5-minute candles for an index via Angel One. Retries 3x."""
    for attempt in range(3):
        node_cmd = f"""
        const h = require('./angelone/historical');
        (async () => {{
          try {{
            const c = await h.getCandleData({{
              exchange: 'NSE',
              symboltoken: '{token}',
              fromdate: '{date_str} 09:15',
              todate: '{date_str} 15:30',
              interval: 'FIVE_MINUTE'
            }});
            console.log(JSON.stringify(c || []));
          }} catch(e) {{
            console.log(JSON.stringify([]));
          }}
        }})();
        """
        try:
            proc = subprocess.run(['node', '-e', node_cmd],
                                  capture_output=True, text=True,
                                  cwd=ROOT, timeout=20)
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout.strip())
                if isinstance(data, list) and len(data) >= 60:
                    return data
                if attempt < 2:
                    time.sleep(1.5)
                    continue
                return data
            if attempt < 2:
                time.sleep(1.5)
                continue
            return []
        except Exception as e:
            print(f"  fetch attempt {attempt+1} failed for {date_str} ({token}): {e}")
            if attempt < 2:
                time.sleep(2)
            else:
                return []
    return []


def wilson_ci(wins, total):
    if total == 0:
        return 0.0, 0.0
    z = 1.95996
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return round(max(0.0, centre - spread) * 100, 1), round(min(1.0, centre + spread) * 100, 1)


def simulate_index_trades(candles, lot_multiplier):
    """Simulate afternoon gamma breakout on index futures for one expiry day.
    Returns list of trade dicts (max 1 per day: first breakout wins).
    lot_multiplier: multiply raw points by this to get rupee value (e.g. 50 for NIFTY lot-50).
    """
    global LOT_SIZE_MULTIPLIER
    LOT_SIZE_MULTIPLIER = lot_multiplier
    morning = candles[:39]
    afternoon = candles[39:]

    m_high = max(c[2] for c in morning)
    m_low = min(c[3] for c in morning)
    cum_pv = sum((c[1] + c[2] + c[3] + c[4]) / 4.0 for c in morning)
    vwap = cum_pv / len(morning)

    for idx, bar in enumerate(afternoon[:24]):
        _, _, bhi, blo, bclose, _ = bar

        # CALL breakout
        if bclose > m_high and bclose > vwap:
            entry_spot = bclose
            rest = afternoon[idx:]
            max_up = max(b[2] for b in rest) - entry_spot
            min_dn = min(b[3] for b in rest)
            exit_spot = rest[-2][4] if len(rest) >= 2 else rest[-1][4]
            spot_chg = exit_spot - entry_spot

            if max_up >= 80:
                exit_prem = entry_spot + 80
                reason = 'TARGET_GAMMA_SURGE'
            elif spot_chg >= 40:
                exit_prem = entry_spot + 40
                reason = 'TREND_CONTINUATION'
            elif (min_dn - entry_spot) <= -35:
                exit_prem = entry_spot - 35
                reason = 'STOP_LOSS_HIT'
            else:
                exit_prem = exit_spot
                reason = 'EXPIRY_TIME_EXIT'

            pts = exit_prem - entry_spot
            gross = pts * LOT_SIZE_MULTIPLIER
            net = gross - FRICTION_PER_TRADE
            return [{
                'date': None,  # filled by caller
                'direction': 'LONG',
                'entry_spot': entry_spot,
                'exit_spot': exit_spot,
                'pts': round(pts, 1),
                'net_pnl_inr': round(net, 2),
                'exit_reason': reason,
            }]

        # PUT breakout
        if bclose < m_low and bclose < vwap:
            entry_spot = bclose
            rest = afternoon[idx:]
            max_dn = entry_spot - min(b[3] for b in rest)
            worst_up = max(b[2] for b in rest) - entry_spot
            exit_spot = rest[-2][4] if len(rest) >= 2 else rest[-1][4]
            spot_chg = entry_spot - exit_spot

            if max_dn >= 80:
                exit_prem = entry_spot - 80
                reason = 'TARGET_GAMMA_SURGE'
            elif spot_chg >= 40:
                exit_prem = entry_spot - 40
                reason = 'TREND_CONTINUATION'
            elif worst_up >= 35:
                exit_prem = entry_spot + 35
                reason = 'STOP_LOSS_HIT'
            else:
                exit_prem = exit_spot
                reason = 'EXPIRY_TIME_EXIT'

            pts = entry_spot - exit_prem
            gross = pts * LOT_SIZE_MULTIPLIER
            net = gross - FRICTION_PER_TRADE
            return [{
                'date': None,
                'direction': 'SHORT',
                'entry_spot': entry_spot,
                'exit_spot': exit_spot,
                'pts': round(pts, 1),
                'net_pnl_inr': round(net, 2),
                'exit_reason': reason,
            }]

    return []  # no breakout


def run_all_indices_backtest():
    print("=" * 100)
    print("  ALL-INDEX EXPIRY DAY BACKTEST (ANGEL ONE SMARTAPI — REAL 5-MIN CANDLES)")
    print(f"  4 Indexes  |  20 Weekly Expiry Thursdays (Jul-Nov 2026)  |  Capital Rs 50,000/index")
    print("=" * 100)

    # ---- Fetch all data ----
    print("\n[1/3] Fetching real 5-min index tape from Angel One for all 20 expiry days...")
    all_data = {}  # {index_key: {date_str: candles}}
    for idx in INDEXES:
        all_data[idx['key']] = {}
        print(f"\n  --- {idx['name']} (token {idx['token']}, lot {idx['lot']}) ---")
        for day in ALL_EXPIRY_DATES:
            candles = fetch_index_candles(idx['token'], day)
            if len(candles) >= 60:
                o = candles[0][1]
                hi = max(c[2] for c in candles)
                lo = min(c[3] for c in candles)
                cl = candles[-1][4]
                r = hi - lo
                all_data[idx['key']][day] = candles
                print(f"    ok {day} | {len(candles):>2} bars | range {r:6.1f} ({r/o*100:5.2f}%) | O {o:.1f} -> C {cl:.1f}")
            else:
                print(f"    -- {day} | {len(candles)} bars -- SKIPPED")

    # ---- Simulate ----
    print("\n[2/3] Simulating Afternoon Gamma Breakout (index futures, 1 lot) on all indexes...")
    results_by_index = {}

    for idx in INDEXES:
        key = idx['key']
        lot = idx['lot']
        data = all_data[key]
        trades = []
        capital = INITIAL_CAPITAL
        peak = INITIAL_CAPITAL
        max_dd_inr = 0.0
        no_trade_days = 0

        for day in sorted(data.keys()):
            candles = data[day]
            day_trades = simulate_index_trades(candles, lot)
            if not day_trades:
                no_trade_days += 1
                continue
            for t in day_trades:
                t['date'] = day
                t['index'] = key
                t['lot'] = lot
                t['friction_inr'] = FRICTION_PER_TRADE
                t['capital_at_entry'] = round(capital, 2)
                trades.append(t)
                capital += t['net_pnl_inr']
                if capital > peak:
                    peak = capital
                dd = peak - capital
                if dd > max_dd_inr:
                    max_dd_inr = dd

        wins = [t for t in trades if t['net_pnl_inr'] > 0]
        losses = [t for t in trades if t['net_pnl_inr'] <= 0]
        n = len(trades)
        wr = len(wins) / n * 100 if n else 0
        ci_lo, ci_hi = wilson_ci(len(wins), n)
        tot_win = sum(t['net_pnl_inr'] for t in wins)
        tot_loss = abs(sum(t['net_pnl_inr'] for t in losses))
        pf = tot_win / tot_loss if tot_loss else 999.0
        avg_win = tot_win / len(wins) if wins else 0
        avg_loss = tot_loss / len(losses) if losses else 0
        payoff = avg_win / avg_loss if avg_loss else 0
        total_pnl = sum(t['net_pnl_inr'] for t in trades)
        final_eq = INITIAL_CAPITAL + total_pnl
        roi = total_pnl / INITIAL_CAPITAL * 100
        max_dd_pct = max_dd_inr / peak * 100 if peak else 0

        # monthly
        by_month = {}
        for t in trades:
            mm = t['date'][:7]
            by_month.setdefault(mm, []).append(t)
        monthly = []
        for mm in sorted(by_month):
            mt = by_month[mm]
            monthly.append({
                'month': mm,
                'trades': len(mt),
                'net_pnl': round(sum(t['net_pnl_inr'] for t in mt), 2),
            })

        # per-direction
        longs = [t for t in trades if t['direction'] == 'LONG']
        shorts = [t for t in trades if t['direction'] == 'SHORT']

        results_by_index[key] = {
            'index': key,
            'name': idx['name'],
            'token': idx['token'],
            'lot': lot,
            'capital_inr': INITIAL_CAPITAL,
            'final_equity_inr': round(final_eq, 2),
            'net_profit_inr': round(total_pnl, 2),
            'roi_pct': round(roi, 1),
            'expiry_sessions': len(data),
            'no_trade_sessions': no_trade_days,
            'executed_trades': n,
            'win_rate_pct': round(wr, 1),
            'wilson_95_ci': [ci_lo, ci_hi],
            'profit_factor': round(pf, 2),
            'avg_winner_inr': round(avg_win, 2),
            'avg_loser_inr': round(avg_loss, 2),
            'payoff_ratio': round(payoff, 2),
            'max_drawdown_pct': round(max_dd_pct, 1),
            'max_drawdown_inr': round(max_dd_inr, 2),
            'longs': len(longs),
            'shorts': len(shorts),
            'avg_long_pts': round(sum(t['pts'] for t in longs) / len(longs), 1) if longs else 0,
            'avg_short_pts': round(sum(t['pts'] for t in shorts) / len(shorts), 1) if shorts else 0,
            'trades': trades,
            'monthly_summary': monthly,
            'dates_used': sorted(data.keys()),
        }

    # ---- Overall across all indexes ----
    all_trades = []
    for key in results_by_index:
        all_trades.extend(results_by_index[key]['trades'])
    all_wins = [t for t in all_trades if t['net_pnl_inr'] > 0]
    all_losses = [t for t in all_trades if t['net_pnl_inr'] <= 0]
    all_n = len(all_trades)
    all_wr = len(all_wins) / all_n * 100 if all_n else 0
    all_ci_lo, all_ci_hi = wilson_ci(len(all_wins), all_n)
    all_tot_win = sum(t['net_pnl_inr'] for t in all_wins)
    all_tot_loss = abs(sum(t['net_pnl_inr'] for t in all_losses))
    all_pf = all_tot_win / all_tot_loss if all_tot_loss else 999.0
    all_avg_win = all_tot_win / len(all_wins) if all_wins else 0
    all_avg_loss = all_tot_loss / len(all_losses) if all_losses else 0
    all_total_pnl = sum(t['net_pnl_inr'] for t in all_trades)
    all_final = INITIAL_CAPITAL * len(INDEXES) + all_total_pnl

    # Combined monthly (sum across indexes)
    combined_monthly = {}
    for t in all_trades:
        mm = t['date'][:7]
        combined_monthly.setdefault(mm, 0.0)
        combined_monthly[mm] += t['net_pnl_inr']
    combined_monthly_list = [{'month': mm, 'net_pnl': round(v, 2)}
                             for mm, v in sorted(combined_monthly.items())]

    overall = {
        'total_indexes': len(INDEXES),
        'total_capital_all_indexes': INITIAL_CAPITAL * len(INDEXES),
        'final_equity_all_indexes': round(all_final, 2),
        'total_net_profit_all_indexes': round(all_total_pnl, 2),
        'total_roi_all_indexes_pct': round(all_total_pnl / (INITIAL_CAPITAL * len(INDEXES)) * 100, 1),
        'total_trades': all_n,
        'total_wins': len(all_wins),
        'total_losses': len(all_losses),
        'overall_win_rate_pct': round(all_wr, 1),
        'overall_wilson_95_ci': [all_ci_lo, all_ci_hi],
        'overall_profit_factor': round(all_pf, 2),
        'overall_avg_winner_inr': round(all_avg_win, 2),
        'overall_avg_loser_inr': round(all_avg_loss, 2),
        'combined_monthly': combined_monthly_list,
    }

    results = {
        'strategy': 'All-Index Expiry Day Afternoon Gamma Breakout (Index Futures, 1 Lot) — REAL TAPE',
        'capital_per_index_inr': INITIAL_CAPITAL,
        'friction_per_trade_inr': FRICTION_PER_TRADE,
        'expiry_dates': ALL_EXPIRY_DATES,
        'indexes': results_by_index,
        'overall': overall,
    }

    with open(OUT_PATH, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)

    # ---- Print report ----
    print("\n" + "=" * 100)
    print("  RESULTS BY INDEX (real tape, post-friction)")
    print("=" * 100)

    for key in [i['key'] for i in INDEXES]:
        r = results_by_index[key]
        print(f"\n  [{r['name']}]  token={r['token']}  lot={r['lot']}")
        print(f"    Capital        : Rs {r['capital_inr']:,.0f}")
        print(f"    Final equity   : Rs {r['final_equity_inr']:,.0f}")
        print(f"    Net profit     : Rs {r['net_profit_inr']:+,.0f}  ({r['roi_pct']:+.1f}%)")
        print(f"    Expiry sessions: {r['expiry_sessions']}  (no-trade: {r['no_trade_sessions']})")
        print(f"    Trades         : {r['executed_trades']}  (longs {r['longs']} / shorts {r['shorts']})")
        print(f"    Win rate       : {r['win_rate_pct']:.1f}%  (95% CI: [{r['wilson_95_ci'][0]}%, {r['wilson_95_ci'][1]}%])")
        print(f"    Profit factor  : {r['profit_factor']:.2f}")
        print(f"    Avg winner     : +Rs {r['avg_winner_inr']:,.0f}")
        print(f"    Avg loser      : -Rs {r['avg_loser_inr']:,.0f}")
        print(f"    Payoff ratio   : {r['payoff_ratio']:.2f}x")
        print(f"    Max drawdown   : -{r['max_drawdown_pct']:.1f}% (-Rs {r['max_drawdown_inr']:,.0f})")
        print(f"    Avg long pts   : {r['avg_long_pts']:+.1f}   avg short pts: {r['avg_short_pts']:+.1f}")
        print(f"    Monthly:")
        for m in r['monthly_summary']:
            print(f"      {m['month']}  trades={m['trades']}  net={m['net_pnl']:+8,.0f}")
        print(f"    Trade list:")
        for t in r['trades']:
            print(f"      {t['date']}  {t['direction']:<6}  entry {t['entry_spot']:8.1f}  exit {t['exit_spot']:8.1f}  "
                  f"pts {t['pts']:+6.1f}  net {t['net_pnl_inr']:+8,.0f}  {t['exit_reason']}")

    print("\n" + "=" * 100)
    print("  OVERALL (all 4 indexes combined)")
    print("=" * 100)
    print(f"  Total capital (4 x Rs 50,000) : Rs {overall['total_capital_all_indexes']:,.0f}")
    print(f"  Final equity all indexes      : Rs {overall['final_equity_all_indexes']:,.0f}")
    print(f"  Total net profit              : Rs {overall['total_net_profit_all_indexes']:+,.0f}  ({overall['total_roi_all_indexes_pct']:+.1f}%)")
    print(f"  Total trades across all indexes: {overall['total_trades']}  ({overall['total_wins']}W / {overall['total_losses']}L)")
    print(f"  Overall win rate              : {overall['overall_win_rate_pct']:.1f}%  (95% CI: [{overall['overall_wilson_95_ci'][0]}%, {overall['overall_wilson_95_ci'][1]}%])")
    print(f"  Overall profit factor         : {overall['overall_profit_factor']:.2f}")
    print(f"  Overall avg winner / loser    : +Rs {overall['overall_avg_winner_inr']:,.0f} / -Rs {overall['overall_avg_loser_inr']:,.0f}")
    print(f"\n  Combined monthly (sum of all 4 indexes):")
    print(f"  {'Month':<8} {'Net P&L Rs':>12}  {'Cumulative Rs':>14}")
    cum = INITIAL_CAPITAL * len(INDEXES)
    for m in combined_monthly_list:
        cum += m['net_pnl']
        print(f"  {m['month']}   {m['net_pnl']:+11,.0f}   {cum:13,.0f}")

    print("\n" + "=" * 100)
    print(f"\n  Saved to: {OUT_PATH}")
    print("=" * 100)

    return results


if __name__ == '__main__':
    run_all_indices_backtest()
