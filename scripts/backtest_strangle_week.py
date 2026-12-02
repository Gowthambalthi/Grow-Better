"""
scripts/backtest_strangle_week.py
-----------------------------------
Real historical backtest of 09:20 AM Systematic Strangle Engine (Theta Harvester).
Uses Angel One NFO historical candle API for actual intraday data.

Strategy Rules:
- Entry @ 09:20 AM candle open
- Sell strikes: NIFTY +1.0% OTM (rounded 50), BANKNIFTY +1.2% OTM (rounded 100)
- Hedge strikes: NIFTY +2.5% OTM (rounded 50), BANKNIFTY +2.8% OTM (rounded 100)
- Stop Loss: 25% gain on individual sold leg premium
- Exit: 15:15 IST or SL hit (whichever first)
- Lot sizes: NIFTY=25, BANKNIFTY=15
- Friction: 0.28% round-trip (Zerodha/NSE delivery cost model)
"""

import sys
import os
import json
import subprocess
import time
from datetime import date, datetime

sys.path.insert(0, 'scripts')
import options_helper as oh

# ─── Config ───────────────────────────────────────────────────────────────────
LOT_NF  = 25
LOT_BN  = 15
SL_PCT  = 0.25          # 25% SL on sold leg premium
MARGIN_NF = 48500
MARGIN_BN = 55000
FRICTION_RT = 0.0028    # 0.28% round-trip

# Past week trading dates (Tue-Mon, Nov 11-18 excluding today since market open)
BACKTEST_DATES = [
    '2026-11-11',  # Tuesday
    '2026-11-12',  # Wednesday
    '2026-11-13',  # Thursday
    '2026-11-14',  # Friday
    '2026-11-17',  # Monday
]

# ─── Angel One Historical Candle Fetcher ──────────────────────────────────────
def fetch_candles(token, exchange, date_str, interval='ONE_MINUTE'):
    """Fetch intraday candles from Angel One for a specific date and token."""
    from_dt = f"{date_str} 09:15"
    to_dt   = f"{date_str} 15:30"

    node_script = f"""
const axios = require('axios');
const angelAuth = require('./angelone/auth');
const env = require('./config/env');

(async () => {{
  try {{
    const authRes = await angelAuth.login();
    const session = authRes.session;
    const apiKey = env.angel.apiKey();
    const headers = {{
      'Authorization': 'Bearer ' + session.jwtToken,
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      'X-UserType': 'USER',
      'X-SourceID': 'WEB',
      'X-ClientLocalIP': '127.0.0.1',
      'X-ClientPublicIP': '127.0.0.1',
      'X-MACAddress': 'fe80::1',
      'X-PrivateKey': apiKey
    }};

    const res = await axios.post(
      'https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData',
      {{
        exchange: '{exchange}',
        symboltoken: '{token}',
        interval: '{interval}',
        fromdate: '{from_dt}',
        todate: '{to_dt}'
      }},
      {{ headers, timeout: 20000 }}
    );

    const data = res.data?.data || [];
    console.log(JSON.stringify({{ ok: true, data }}));
  }} catch (err) {{
    console.log(JSON.stringify({{ ok: false, error: err.message, status: err.response?.status }}));
  }}
}})();
"""
    try:
        proc = subprocess.run(
            ['node', '-e', node_script],
            capture_output=True, text=True, cwd='.', timeout=35
        )
        if proc.returncode == 0 and proc.stdout.strip():
            res = json.loads(proc.stdout.strip())
            if res.get('ok'):
                return res.get('data', [])
            else:
                print(f"  [API ERROR] token={token} date={date_str}: {res.get('error')} (HTTP {res.get('status')})")
        else:
            print(f"  [PROC ERROR] token={token} date={date_str}: {proc.stderr[:200]}")
    except Exception as e:
        print(f"  [EXCEPTION] fetch_candles({token}, {date_str}): {e}")
    return []


def get_0920_open(candles):
    """Extract the open price of the 09:20:00 AM candle."""
    for c in candles:
        ts = c[0] if isinstance(c, list) else ''
        if '09:20:00' in str(ts):
            return float(c[1])
    # Fallback: use 2nd candle (index 1 = 09:16, etc.) — approximate
    if len(candles) >= 6:
        return float(candles[5][1])  # ~09:20
    if candles:
        return float(candles[0][1])
    return None


def find_token_for_strike(symbol, strike, opt_type, expiry_str):
    """Find Angel One NFO token for a given strike + expiry + type."""
    master = oh.load_master()
    target = f"{symbol}{expiry_str}{int(strike)}{opt_type}"
    for rec in master:
        if rec.get('exchange') == 'NFO' and rec.get('tradingsymbol','').upper() == target.upper():
            return str(rec['symboltoken'])
    # Try alternate format
    for rec in master:
        name = rec.get('tradingsymbol','').upper()
        if (rec.get('exchange') == 'NFO'
                and symbol.upper() in name
                and str(int(strike)) in name
                and opt_type.upper() in name
                and expiry_str[:5].upper() in name):
            return str(rec['symboltoken'])
    return None


# ─── Simulate one strangle day ────────────────────────────────────────────────
def simulate_day(date_str, nf_spot, bn_spot, nf_strikes, bn_strikes,
                 nf_tokens, bn_tokens, nf_candles_map, bn_candles_map):
    """
    Runs the strangle simulation for one trading day.
    Returns detailed P&L dict.
    """
    results = {}

    for label, spot, strikes, tokens, candles_map, lot, margin in [
        ('NIFTY',    nf_spot, nf_strikes, nf_tokens, nf_candles_map, LOT_NF, MARGIN_NF),
        ('BANKNIFTY', bn_spot, bn_strikes, bn_tokens, bn_candles_map, LOT_BN, MARGIN_BN),
    ]:
        sell_ce_strike, sell_pe_strike, hedge_ce_strike, hedge_pe_strike = strikes
        t_ce_sell, t_pe_sell, t_ce_buy, t_pe_buy = tokens

        # Entry premiums @ 09:20
        def entry_prem(tok, cmap):
            if tok and tok in cmap:
                return get_0920_open(cmap[tok])
            return None

        ep_ce_sell = entry_prem(t_ce_sell, candles_map)
        ep_pe_sell = entry_prem(t_pe_sell, candles_map)
        ep_ce_buy  = entry_prem(t_ce_buy,  candles_map)
        ep_pe_buy  = entry_prem(t_pe_buy,  candles_map)

        if any(x is None for x in [ep_ce_sell, ep_pe_sell, ep_ce_buy, ep_pe_buy]):
            print(f"  [{label}] ⚠️  Missing entry prems: CE_sell={ep_ce_sell} PE_sell={ep_pe_sell} CE_buy={ep_ce_buy} PE_buy={ep_pe_buy}")
            results[label] = {'error': 'missing_data', 'ep_ce_sell': ep_ce_sell, 'ep_pe_sell': ep_pe_sell}
            continue

        net_credit = (ep_ce_sell + ep_pe_sell - ep_ce_buy - ep_pe_buy) * lot

        # SL levels (25% above entry for sold legs)
        sl_ce = ep_ce_sell * (1 + SL_PCT)
        sl_pe = ep_pe_sell * (1 + SL_PCT)

        # Walk forward minute-by-minute
        sl_ce_hit = False
        sl_pe_hit = False
        sl_ce_price = None
        sl_pe_price = None
        sl_ce_time  = None
        sl_pe_time  = None
        exit_ce_sell = ep_ce_sell
        exit_pe_sell = ep_pe_sell
        exit_ce_buy  = ep_ce_buy
        exit_pe_buy  = ep_pe_buy
        max_pnl = -999999
        min_pnl =  999999

        # Build timeline from candles
        def build_timeline(tok, cmap):
            if tok and tok in cmap:
                return {c[0][:16]: float(c[4]) for c in cmap[tok] if len(c) >= 5}  # close price by minute
            return {}

        tl_ce_sell = build_timeline(t_ce_sell, candles_map)
        tl_pe_sell = build_timeline(t_pe_sell, candles_map)
        tl_ce_buy  = build_timeline(t_ce_buy,  candles_map)
        tl_pe_buy  = build_timeline(t_pe_buy,  candles_map)

        # Collect all timestamps
        all_ts = sorted(set(list(tl_ce_sell.keys()) + list(tl_pe_sell.keys())))
        all_ts = [t for t in all_ts if '09:20' <= t[11:16] <= '15:15']

        for ts in all_ts:
            ltp_ce = tl_ce_sell.get(ts, exit_ce_sell)
            ltp_pe = tl_pe_sell.get(ts, exit_pe_sell)
            ltp_ce_b = tl_ce_buy.get(ts, exit_ce_buy)
            ltp_pe_b = tl_pe_buy.get(ts, exit_pe_buy)

            if not sl_ce_hit and ltp_ce >= sl_ce:
                sl_ce_hit   = True
                sl_ce_price = ltp_ce
                sl_ce_time  = ts[11:16]
                exit_ce_sell = sl_ce_price

            if not sl_pe_hit and ltp_pe >= sl_pe:
                sl_pe_hit   = True
                sl_pe_price = ltp_pe
                sl_pe_time  = ts[11:16]
                exit_pe_sell = sl_pe_price

            # Running P&L
            pnl_now = (
                (ep_ce_sell - (exit_ce_sell if sl_ce_hit else ltp_ce)) * lot
              + (ep_pe_sell - (exit_pe_sell if sl_pe_hit else ltp_pe)) * lot
              + (ltp_ce_b - ep_ce_buy) * lot
              + (ltp_pe_b - ep_pe_buy) * lot
            )
            max_pnl = max(max_pnl, pnl_now)
            min_pnl = min(min_pnl, pnl_now)

        # Final exit values (15:15 or SL)
        last_ts = all_ts[-1] if all_ts else None
        if last_ts:
            exit_ce_sell_final = exit_ce_sell if sl_ce_hit else tl_ce_sell.get(last_ts, ep_ce_sell)
            exit_pe_sell_final = exit_pe_sell if sl_pe_hit else tl_pe_sell.get(last_ts, ep_pe_sell)
            exit_ce_buy_final  = tl_ce_buy.get(last_ts, ep_ce_buy)
            exit_pe_buy_final  = tl_pe_buy.get(last_ts, ep_pe_buy)
        else:
            exit_ce_sell_final = ep_ce_sell
            exit_pe_sell_final = ep_pe_sell
            exit_ce_buy_final  = ep_ce_buy
            exit_pe_buy_final  = ep_pe_buy

        gross_pnl = (
            (ep_ce_sell - exit_ce_sell_final) * lot
          + (ep_pe_sell - exit_pe_sell_final) * lot
          + (exit_ce_buy_final - ep_ce_buy) * lot
          + (exit_pe_buy_final - ep_pe_buy) * lot
        )

        # Friction: 0.28% on gross traded value
        gross_traded = (ep_ce_sell + ep_pe_sell + ep_ce_buy + ep_pe_buy +
                        exit_ce_sell_final + exit_pe_sell_final + exit_ce_buy_final + exit_pe_buy_final) * lot
        friction = gross_traded * FRICTION_RT / 2  # half for 1 side already in round-trip
        net_pnl = gross_pnl - friction

        roi_pct = (net_pnl / margin) * 100

        # Breakeven analysis
        # Net credit collected = (CE_sell + PE_sell - CE_buy - PE_buy)
        net_credit_per_lot = ep_ce_sell + ep_pe_sell - ep_ce_buy - ep_pe_buy
        # Simple breakeven % (how much spot must move for sold leg to double)
        # CE breakeven: spot moves up by (strike - spot) + net_credit_per_lot / 2
        be_up_pct   = ((sell_ce_strike - spot) / spot) * 100 if spot > 0 else 0
        be_down_pct = ((spot - sell_pe_strike) / spot) * 100 if spot > 0 else 0

        # Max profit scenario (both legs expire worthless → keep full net credit)
        max_profit_scenario = net_credit_per_lot * lot - friction / 2

        # Max loss scenario (both sold legs hit SL simultaneously, hedges at market)
        max_loss_scenario = -(
            (sl_ce - ep_ce_sell) * lot
          + (sl_pe - ep_pe_sell) * lot
        ) + net_credit_per_lot * lot  # partial offset from full credit

        results[label] = {
            'spot': spot,
            'sell_ce': sell_ce_strike, 'sell_pe': sell_pe_strike,
            'hedge_ce': hedge_ce_strike, 'hedge_pe': hedge_pe_strike,
            'ep_ce_sell': ep_ce_sell, 'ep_pe_sell': ep_pe_sell,
            'ep_ce_buy': ep_ce_buy, 'ep_pe_buy': ep_pe_buy,
            'net_credit_pt': net_credit_per_lot,
            'sl_ce': sl_ce, 'sl_pe': sl_pe,
            'sl_ce_hit': sl_ce_hit, 'sl_pe_hit': sl_pe_hit,
            'sl_ce_price': sl_ce_price, 'sl_ce_time': sl_ce_time,
            'sl_pe_price': sl_pe_price, 'sl_pe_time': sl_pe_time,
            'exit_ce_sell': exit_ce_sell_final, 'exit_pe_sell': exit_pe_sell_final,
            'exit_ce_buy': exit_ce_buy_final, 'exit_pe_buy': exit_pe_buy_final,
            'gross_pnl': round(gross_pnl, 2),
            'friction': round(friction, 2),
            'net_pnl': round(net_pnl, 2),
            'roi_pct': round(roi_pct, 2),
            'max_pnl_intraday': round(max_pnl, 2),
            'min_pnl_intraday': round(min_pnl, 2),
            'be_up_pct': round(be_up_pct, 2),
            'be_down_pct': round(be_down_pct, 2),
            'max_profit_scenario': round(max_profit_scenario, 2),
            'max_loss_scenario': round(max_loss_scenario, 2),
            'candle_count_ce': len(tl_ce_sell),
            'candle_count_pe': len(tl_pe_sell),
        }

    return results


# ─── Main Backtest Loop ────────────────────────────────────────────────────────
def main():
    print("\n" + "="*70)
    print("  09:20 AM STRANGLE ENGINE — REAL HISTORICAL BACKTEST")
    print("  Period: Nov 11–17, 2026 (Past 5 Trading Days)")
    print("  Data Source: Angel One Historical API (NFO 1-min candles)")
    print("="*70 + "\n")

    all_results = []

    for date_str in BACKTEST_DATES:
        d = datetime.strptime(date_str, '%Y-%m-%d').date()
        is_hol, hol_reason = oh.is_market_holiday(d)
        if is_hol:
            print(f"⏭  {date_str} — HOLIDAY/WEEKEND ({hol_reason}), skipping")
            continue

        print(f"\n{'─'*60}")
        print(f"📅  {date_str} ({d.strftime('%A')})")
        print(f"{'─'*60}")

        # Step 1: Get 09:20 spot for NIFTY and BANKNIFTY
        print("  Fetching 09:20 spot prices...")
        nf_spot, bn_spot = oh.fetch_0920_spot(date_str)
        print(f"  NIFTY spot: {nf_spot:.2f} | BANKNIFTY spot: {bn_spot:.2f}")

        if nf_spot <= 0 or bn_spot <= 0:
            print("  ❌ Could not fetch spot — skipping day")
            continue

        # Step 2: Compute dynamic strikes
        nf_params = oh.compute_dynamic_strikes('NIFTY', nf_spot)
        bn_params = oh.compute_dynamic_strikes('BANKNIFTY', bn_spot)

        nf_strikes = (nf_params['sellCE'], nf_params['sellPE'], nf_params['hedgeCE'], nf_params['hedgePE'])
        bn_strikes = (bn_params['sellCE'], bn_params['sellPE'], bn_params['hedgeCE'], bn_params['hedgePE'])

        print(f"  NF strikes → SELL {nf_strikes[0]}CE / {nf_strikes[1]}PE  |  HEDGE {nf_strikes[2]}CE / {nf_strikes[3]}PE")
        print(f"  BN strikes → SELL {bn_strikes[0]}CE / {bn_strikes[1]}PE  |  HEDGE {bn_strikes[2]}CE / {bn_strikes[3]}PE")

        # Step 3: Find tokens for each leg
        # Need expiry string for the week's expiry
        # For past dates, the weekly expiry would have been the nearest Thursday
        # Nov 11 Tue → expiry Nov 13 (Thu) [but Nov 13 itself, let's check]
        # Actually for Nov 2026 weekly NFO expiry: 13NOV2026, 20NOV2026, 27NOV2026
        # For current week (11-17): expiry 13NOV2026
        # For next week (18+): expiry 20NOV2026
        # Nov 13 is a Thursday so it's the expiry date that week.

        # Determine expiry for this date
        d_obj = d
        # Find Thursday of the same week
        days_to_thu = (3 - d_obj.weekday()) % 7  # 3 = Thursday
        if days_to_thu == 0 and d_obj.weekday() == 3:
            # today is Thursday, expiry is today
            expiry_nf = d_obj
        elif d_obj.weekday() > 3:
            # Friday/Saturday/Sunday → next Thursday
            expiry_nf = d_obj + __import__('datetime').timedelta(days=(10 - d_obj.weekday()))
        else:
            expiry_nf = d_obj + __import__('datetime').timedelta(days=(3 - d_obj.weekday()))

        # BANKNIFTY monthly: last Thursday of month
        # Nov 2026: last Thursday = Nov 26 (Mon 24, Tue 25, Wed 26 — no, let me compute)
        # Nov 1 is Sunday → Thursdays: 6,13,20,27 → last Thursday = Nov 27
        # But check if 27 is holiday...
        from datetime import timedelta
        # Find last Thursday of November 2026
        last_day = date(2026, 11, 30)
        while last_day.weekday() != 3:  # 3 = Thursday
            last_day -= timedelta(days=1)
        expiry_bn = last_day  # Last Thursday of November

        def exp_str(d): return d.strftime('%d%b%Y').upper()  # e.g. 13NOV2026

        nf_exp = exp_str(expiry_nf)
        bn_exp = exp_str(expiry_bn)
        print(f"  Expiries: NF={nf_exp}, BN={bn_exp}")

        # Find tokens
        def tok(sym, strike, opt, exp):
            t = find_token_for_strike(sym, strike, opt, exp)
            if not t:
                print(f"    ⚠️  Token not found: {sym}{exp}{int(strike)}{opt}")
            return t

        nf_tokens = (
            tok('NIFTY', nf_strikes[0], 'CE', nf_exp),
            tok('NIFTY', nf_strikes[1], 'PE', nf_exp),
            tok('NIFTY', nf_strikes[2], 'CE', nf_exp),
            tok('NIFTY', nf_strikes[3], 'PE', nf_exp),
        )
        bn_tokens = (
            tok('BANKNIFTY', bn_strikes[0], 'CE', bn_exp),
            tok('BANKNIFTY', bn_strikes[1], 'PE', bn_exp),
            tok('BANKNIFTY', bn_strikes[2], 'CE', bn_exp),
            tok('BANKNIFTY', bn_strikes[3], 'PE', bn_exp),
        )

        print(f"  NF tokens: {nf_tokens}")
        print(f"  BN tokens: {bn_tokens}")

        # Step 4: Fetch intraday candles for all 8 tokens
        print("  Fetching NFO intraday candles (1-min)...")
        nf_candles_map = {}
        bn_candles_map = {}

        for tok_id in nf_tokens:
            if tok_id:
                print(f"    NF token {tok_id}...", end=' ')
                candles = fetch_candles(tok_id, 'NFO', date_str)
                nf_candles_map[tok_id] = candles
                print(f"{len(candles)} candles")
                time.sleep(0.3)  # rate limit

        for tok_id in bn_tokens:
            if tok_id:
                print(f"    BN token {tok_id}...", end=' ')
                candles = fetch_candles(tok_id, 'NFO', date_str)
                bn_candles_map[tok_id] = candles
                print(f"{len(candles)} candles")
                time.sleep(0.3)

        # Step 5: Simulate
        print("  Simulating strangle...")
        day_results = simulate_day(
            date_str, nf_spot, bn_spot,
            nf_strikes, bn_strikes,
            nf_tokens, bn_tokens,
            nf_candles_map, bn_candles_map
        )

        day_results['date'] = date_str
        day_results['day'] = d.strftime('%a')
        all_results.append(day_results)

        # Print day summary
        for sym in ['NIFTY', 'BANKNIFTY']:
            r = day_results.get(sym, {})
            if r.get('error'):
                print(f"  {sym}: ❌ {r['error']}")
                continue
            sl_info = []
            if r.get('sl_ce_hit'): sl_info.append(f"CE SL@{r['sl_ce_time']}")
            if r.get('sl_pe_hit'): sl_info.append(f"PE SL@{r['sl_pe_time']}")
            sl_str = ', '.join(sl_info) if sl_info else 'No SL'
            print(f"  {sym}: Net P&L ₹{r['net_pnl']:+,.0f}  ROI {r['roi_pct']:+.2f}%  {sl_str}")

    # ─── Aggregate Summary ─────────────────────────────────────────────────────
    print("\n\n" + "="*70)
    print("  BACKTEST SUMMARY")
    print("="*70)
    print(f"\n{'Date':<12} {'Day':<4} {'NF Spot':>8} {'NF P&L':>9} {'BN P&L':>9} {'Combined':>10} {'ROI%':>7} {'SL?'}")
    print("-"*70)

    total_nf = 0
    total_bn = 0
    total_comb = 0
    wins = 0
    days_traded = 0

    for r in all_results:
        nf = r.get('NIFTY', {})
        bn = r.get('BANKNIFTY', {})
        if nf.get('error') or bn.get('error'):
            print(f"{r['date']:<12} {r['day']:<4} {'DATA ERR':>8}")
            continue

        nf_pnl = nf['net_pnl']
        bn_pnl = bn['net_pnl']
        comb   = nf_pnl + bn_pnl
        roi_nf = nf['roi_pct']
        roi_bn = bn['roi_pct']
        roi_total = (comb / (MARGIN_NF + MARGIN_BN)) * 100

        sl_flags = []
        if nf.get('sl_ce_hit'): sl_flags.append('NF-CE')
        if nf.get('sl_pe_hit'): sl_flags.append('NF-PE')
        if bn.get('sl_ce_hit'): sl_flags.append('BN-CE')
        if bn.get('sl_pe_hit'): sl_flags.append('BN-PE')
        sl_str = ','.join(sl_flags) if sl_flags else '✅'

        print(f"{r['date']:<12} {r['day']:<4} {nf['spot']:>8.0f} {nf_pnl:>+9,.0f} {bn_pnl:>+9,.0f} {comb:>+10,.0f} {roi_total:>+6.2f}%  {sl_str}")

        total_nf   += nf_pnl
        total_bn   += bn_pnl
        total_comb += comb
        if comb > 0: wins += 1
        days_traded += 1

    print("-"*70)
    print(f"{'TOTAL':<12} {'':4} {'':8} {total_nf:>+9,.0f} {total_bn:>+9,.0f} {total_comb:>+10,.0f}")
    print(f"\nWin Rate: {wins}/{days_traded} = {100*wins/max(days_traded,1):.1f}%")
    print(f"Total Combined P&L: ₹{total_comb:+,.0f}")

    # ─── Breakeven / Risk Analysis ────────────────────────────────────────────
    print("\n" + "="*70)
    print("  RISK ANALYSIS — BREAKEVEN & MAX SCENARIOS")
    print("="*70)
    print(f"\n{'Date':<12} {'Idx':<10} {'Spot':>8} {'SellStrike':>11} {'BE_Up%':>7} {'BE_Dn%':>7} {'MaxProfit':>10} {'MaxLoss':>10}")
    print("-"*80)

    for r in all_results:
        for sym in ['NIFTY', 'BANKNIFTY']:
            d = r.get(sym, {})
            if d.get('error'): continue
            print(f"{r['date']:<12} {sym:<10} {d['spot']:>8.0f} "
                  f"{d['sell_ce']:>6}/{d['sell_pe']:<6} "
                  f"{d['be_up_pct']:>+7.2f}% {d['be_down_pct']:>+7.2f}%  "
                  f"₹{d['max_profit_scenario']:>+9,.0f}  ₹{d['max_loss_scenario']:>+9,.0f}")

    # ─── Save Results ──────────────────────────────────────────────────────────
    out_path = 'data/options/strangle_backtest_results.json'
    os.makedirs('data/options', exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f"\n✅ Full results saved → {out_path}")

    return all_results


if __name__ == '__main__':
    main()
