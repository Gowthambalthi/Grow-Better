import os
import json
import math
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data

def run_anatomy_study():
    print("Loading data for Failed vs Successful Breakout Anatomy Study...", flush=True)
    stock_data, nifty_data = load_all_data()
    
    events = []
    split_date = '2025-09-16'
    friction = 0.0028
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema20 = d['ema20']
        ema200 = d['ema200']
        cap = d['cap']
        n = len(dates)
        
        for i in range(50, n - 25):
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            prior_c = mat[i-1, 3]
            sma_v = v_sma[i]
            cur_atr = atr[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0:
                continue
            if c < ema200[i]:
                continue
                
            # Base definition: 40 bars
            base_window = mat[max(0, i-40) : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            if not (0.04 <= base_depth <= 0.20):
                continue
            if h < ceil:
                continue
                
            touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
            if touches < 2:
                continue
                
            # Feature extraction for Breakout Bar:
            rng = max(h - l, 1e-4)
            body = c - o
            body_ratio = body / rng
            close_loc = (c - l) / rng
            upper_wick = (h - max(o, c)) / rng
            rvol = v / sma_v if sma_v > 0 else 1.0
            
            # Extension & Buffers
            pen_atr = (c - ceil) / cur_atr
            candle_expansion_atr = rng / cur_atr
            pct_change_day = (c - prior_c) / prior_c
            
            # Gap features
            gap_pct = (o - prior_c) / prior_c
            is_gap_over_ceil = (o >= ceil)
            
            # Next day reaction
            next_bar_o = mat[i+1, 0]
            next_bar_c = mat[i+1, 3]
            next_day_closed_below_ceil = (next_bar_c < ceil)
            
            # Simulate Trade under Asymmetric Runner model (with realistic next-day open entry)
            entry_p = next_bar_o
            initial_stop = max(l, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.05 or risk / entry_p < 0.012:
                continue
                
            t1_p = entry_p + 1.5 * risk
            hit_t1 = False
            t1_ret = 0.0
            pnl = 0.0
            r_mult = 0.0
            outcome_reason = 'Time Exit'
            
            for j in range(i+1, min(n, i+45)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                if not hit_t1:
                    if bj_l <= initial_stop:
                        exit_p = min(bj_o, initial_stop)
                        pnl = (exit_p - entry_p) / entry_p - friction
                        r_mult = (exit_p - entry_p) / risk
                        outcome_reason = 'Stop Loss Hit'
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - friction
                        initial_stop = entry_p * 1.003
                else:
                    if bj_l <= initial_stop:
                        pnl = 0.333 * t1_ret
                        r_mult = 0.333 * 1.5
                        outcome_reason = 'Breakeven Trailed'
                        break
                    if bj_c < ema20[j] and j + 1 < n:
                        exit_p2 = mat[j+1, 0]
                        t2_ret = (exit_p2 - entry_p) / entry_p - friction
                        pnl = 0.333 * t1_ret + 0.667 * t2_ret
                        r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p) / risk
                        outcome_reason = '20 EMA Trailing Exit'
                        break
            else:
                last_p = mat[min(n-1, i+44), 3]
                if not hit_t1:
                    pnl = (last_p - entry_p) / entry_p - friction
                    r_mult = (last_p - entry_p) / risk
                else:
                    t2_ret = (last_p - entry_p) / entry_p - friction
                    pnl = 0.333 * t1_ret + 0.667 * t2_ret
                    r_mult = 0.333 * 1.5 + 0.667 * (last_p - entry_p) / risk
                outcome_reason = 'Time Exit'
                
            is_win = (pnl > 0)
            is_severe_loss = (r_mult <= -1.25 or pnl <= -0.05) # PTC type blow-off gap/collapse
            
            events.append({
                'symbol': sym,
                'signal_date': dates[i],
                'entry_date': dates[i+1],
                'ceil': ceil,
                'entry_p': entry_p,
                'pnl': pnl,
                'r': r_mult,
                'is_win': is_win,
                'is_severe_loss': is_severe_loss,
                'outcome_reason': outcome_reason,
                'cap': cap,
                'is_oos': dates[i+1] >= split_date,
                
                # The exact requested features:
                'rvol': rvol,
                'pen_atr': pen_atr,
                'candle_expansion_atr': candle_expansion_atr,
                'pct_change_day': pct_change_day,
                'upper_wick': upper_wick,
                'gap_pct': gap_pct,
                'is_gap_over_ceil': is_gap_over_ceil,
                'next_day_closed_below_ceil': next_day_closed_below_ceil
            })
            
    df = pd.DataFrame(events).drop_duplicates(subset=['entry_date', 'symbol'])
    print(f"Total evaluated breakout events: {len(df)}", flush=True)
    
    # Let's write the forensic analysis function
    def analyze_feature(df_sub, col_name, bins, labels, feature_title):
        df_sub = df_sub.copy()
        df_sub['bucket'] = pd.cut(df_sub[col_name], bins=bins, labels=labels, right=False)
        
        rows = []
        for b in labels:
            grp = df_sub[df_sub['bucket'] == b]
            n_tot = len(grp)
            if n_tot == 0:
                continue
            wins = grp[grp['is_win']]
            losses = grp[~grp['is_win']]
            severe = grp[grp['is_severe_loss']]
            
            n_win = len(wins)
            n_loss = len(losses)
            n_sev = len(severe)
            
            wr = (n_win / n_tot) * 100
            sev_rate = (n_sev / n_tot) * 100
            
            tot_w_pnl = wins['pnl'].sum()
            tot_l_pnl = abs(losses['pnl'].sum()) if n_loss > 0 else 1e-4
            pf = tot_w_pnl / tot_l_pnl
            
            avg_w = wins['pnl'].mean() * 100 if n_win > 0 else 0.0
            avg_l = losses['pnl'].mean() * 100 if n_loss > 0 else 0.0
            exp_r = grp['r'].mean()
            
            rows.append({
                'Feature': b,
                'Total': n_tot,
                'Successful (Win)': f"{n_win} ({wr:.1f}%)",
                'Failed (Loss)': f"{n_loss} ({100-wr:.1f}%)",
                'Blow-off Traps (Severe)': f"{n_sev} ({sev_rate:.1f}%)",
                'Profit Factor': f"{pf:.2f}",
                'Expectancy': f"{exp_r:+.2f}R",
                'Avg Win / Loss': f"+{avg_w:.1f}% / {avg_l:.1f}%"
            })
        print(f"\n================================================================================")
        print(f"  {feature_title.upper()}")
        print(f"================================================================================")
        df_res = pd.DataFrame(rows)
        print(df_res.to_string(index=False))
        return df_res

    # 1. RVOL Brackets (The Core Question: 2-3x vs 3-5x vs >5x)
    analyze_feature(
        df, 'rvol',
        bins=[0.0, 2.0, 3.0, 5.0, 100.0],
        labels=['< 2.0x (Sub-Threshold)', 'RVOL 2x – 3x (Optimal Volume)', 'RVOL 3x – 5x (Heavy Institutional)', 'RVOL > 5x (Extreme / Climax Trap)'],
        feature_title='1. Relative Volume (RVOL) Brackets'
    )
    
    # 2. Breakout Move / Extension (in ATR units)
    analyze_feature(
        df, 'pen_atr',
        bins=[-10.0, 0.5, 1.0, 100.0],
        labels=['< 0.5 ATR (Tight Pivot Break)', '0.5 – 1.0 ATR (Normal Break)', '> 1.0 ATR (Overextended / Chased)'],
        feature_title='2. Breakout Distance from Resistance (in ATR Units)'
    )
    
    # 3. Candle Range / Expansion (Range in ATR units)
    analyze_feature(
        df, 'candle_expansion_atr',
        bins=[0.0, 1.5, 2.5, 100.0],
        labels=['< 1.5 ATR (Normal Candle)', '1.5 – 2.5 ATR (Large Candle)', '> 2.5 ATR (Huge / Blow-Off Candle)'],
        feature_title='3. Breakout Day Candle Expansion (Range in ATR)'
    )
    
    # 4. Upper Wick Ratio
    analyze_feature(
        df, 'upper_wick',
        bins=[0.0, 0.15, 0.30, 1.0],
        labels=['< 0.15 (Closes near absolute high)', '0.15 – 0.30 (Moderate upper wick)', '> 0.30 (Heavy Rejection Wick)'],
        feature_title='4. Upper Rejection Wick Ratio'
    )
    
    # 5. Gap Breakout
    df['gap_bucket'] = df['gap_pct'].apply(lambda x: '> 2.0% Gap-Up at Open' if x >= 0.02 else ('1.0% – 2.0% Gap' if x >= 0.01 else '< 1.0% Flat / Controlled Open'))
    gap_summary = df.groupby('gap_bucket').agg(
        Total=('is_win', 'count'),
        Wins=('is_win', 'sum'),
        Severe=('is_severe_loss', 'sum'),
        Mean_R=('r', 'mean'),
        PF=('pnl', lambda x: x[x>0].sum() / abs(x[x<=0].sum()) if len(x[x<=0])>0 else 1.0)
    ).reset_index()
    gap_summary['Win_Rate'] = (gap_summary['Wins'] / gap_summary['Total'] * 100).round(1)
    gap_summary['Severe_Rate'] = (gap_summary['Severe'] / gap_summary['Total'] * 100).round(1)
    print("\n================================================================================")
    print("  5. OPENING GAP AT BREAKOUT")
    print("================================================================================")
    print(gap_summary[['gap_bucket', 'Total', 'Win_Rate', 'Severe_Rate', 'PF', 'Mean_R']].to_string(index=False))

    # 6. Next-Day Rejection (Closed Back Below Resistance)
    df['rejection_bucket'] = df['next_day_closed_below_ceil'].apply(lambda x: 'Next-Day Closed BELOW Resistance' if x else 'Next-Day HELD Above Resistance')
    rej_summary = df.groupby('rejection_bucket').agg(
        Total=('is_win', 'count'),
        Wins=('is_win', 'sum'),
        Severe=('is_severe_loss', 'sum'),
        Mean_R=('r', 'mean'),
        PF=('pnl', lambda x: x[x>0].sum() / abs(x[x<=0].sum()) if len(x[x<=0])>0 else 1.0)
    ).reset_index()
    rej_summary['Win_Rate'] = (rej_summary['Wins'] / rej_summary['Total'] * 100).round(1)
    rej_summary['Severe_Rate'] = (rej_summary['Severe'] / rej_summary['Total'] * 100).round(1)
    print("\n================================================================================")
    print("  6. NEXT-DAY FOLLOW-THROUGH (RETEST vs REJECTION)")
    print("================================================================================")
    print(rej_summary[['rejection_bucket', 'Total', 'Win_Rate', 'Severe_Rate', 'PF', 'Mean_R']].to_string(index=False))

    # --------------------------------------------------------------------------
    # 7. THE CLIMAX EXHAUSTION FILTER TEST
    # --------------------------------------------------------------------------
    print("\n" + "="*80)
    print("  7. ABLATION TEST: ADDING THE CLIMAX / BLOW-OFF EXHAUSTION FILTER")
    print("="*80)
    
    # Baseline rules: Close > Ceil + 0.2 ATR, RVOL >= 2.0x, Large Cap, NIFTY Bull
    # Now let's compare:
    # Option A: Baseline (RVOL >= 2.0x, allows RVOL > 5x, allows candle > 2.5 ATR)
    # Option B: Climax Filtered (Rejects RVOL > 5.0x, Rejects Candle Range > 2.5 ATR, Rejects Gap > 2.5%)
    
    # Filter to qualified candidates:
    base_mask = (df['pen_atr'] >= 0.2) & (df['rvol'] >= 2.0) & (df['upper_wick'] <= 0.30)
    
    climax_trap_mask = (df['rvol'] > 5.0) | (df['candle_expansion_atr'] > 2.5) | (df['gap_pct'] > 0.025)
    
    df_base = df[base_mask].copy()
    df_filtered = df[base_mask & (~climax_trap_mask)].copy()
    df_traps_removed = df[base_mask & climax_trap_mask].copy()
    
    print(f"\n[Baseline Sample]:           {len(df_base)} trades")
    print(f"[Climax Traps Isolated]:     {len(df_traps_removed)} trades (Eliminated by Exhaustion Filter)")
    print(f"[Clean Breakouts Kept]:      {len(df_filtered)} trades")
    
    def print_perf_comparison(label, d_sub):
        nt = len(d_sub)
        w = d_sub[d_sub['is_win']]
        l = d_sub[~d_sub['is_win']]
        sev = d_sub[d_sub['is_severe_loss']]
        wr = len(w) / nt * 100 if nt > 0 else 0
        pf = w['pnl'].sum() / abs(l['pnl'].sum()) if len(l) > 0 else 1.0
        exp_r = d_sub['r'].mean()
        sev_r = len(sev) / nt * 100 if nt > 0 else 0
        avg_w = w['pnl'].mean() * 100 if len(w) > 0 else 0
        avg_l = l['pnl'].mean() * 100 if len(l) > 0 else 0
        payoff = abs(avg_w / avg_l) if abs(avg_l) > 0 else 0
        print(f"  {label:<32}: Trades: {nt:3d} | WR: {wr:4.1f}% | Trap%: {sev_r:4.1f}% | PF: {pf:4.2f} | E(R): {exp_r:+.3f}R | Payoff: {payoff:4.2f}")

    print("\n--- Performance Impact on Full 3-Year Dataset ---")
    print_perf_comparison("1. Baseline (Without Filter)", df_base)
    print_perf_comparison("2. The Eliminated Traps (PTC group)", df_traps_removed)
    print_perf_comparison("3. With Climax Filter Active", df_filtered)

    print("\n--- Out-of-Sample (OOS 2025-2026) Impact ---")
    print_perf_comparison("1. Baseline OOS", df_base[df_base['is_oos']])
    print_perf_comparison("2. Eliminated Traps OOS", df_traps_removed[df_traps_removed['is_oos']])
    print_perf_comparison("3. With Climax Filter Active OOS", df_filtered[df_filtered['is_oos']])

if __name__ == '__main__':
    run_anatomy_study()
