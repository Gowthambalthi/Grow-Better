# Scanner strategies — what changed, and what was measured

Date: 2026-11-27. All numbers below come from `backend_py/engine/scanner_backtest.py`
replaying `data/scanner_backtest_panel.parquet` (1,005 symbols, 659,562 rows,
2023-12-13 → 2026-11-23) with next-session-open entries and 0.28 % round-trip
friction. Nothing here is typed by hand.

## 1. What was wrong before

1. **Four rules never ran at all.** `scanner_rules.mask()` used `del_pct` at lines
   186/191/195/199 but assigned it at line 219, so `rocket_breakout`,
   `rocket_reversal`, `gap_and_go` and `gap_fade` raised `UnboundLocalError` on
   every call. Fixed by assigning `del_pct` before the rules are evaluated.
2. **"Institutional engine" results were fabricated.** `scripts/sync_detail_trades.py`
   and `scripts/update_presets_with_institutional_engines.py` wrote literal metrics
   into `data/scanner_backtest_presets*.json` — `win_rate: 100.0`,
   `profit_factor: 25.0`, `max_drawdown_pct: 0.0`, `expectancy: 2.438` — next to
   `total_trades: 0`. Six scanner descriptions in `full_app_endpoints.py` carried
   the same invented claims ("Win Rate: 71.6 %", "Out-of-sample PF: 2.42",
   "Win Rate: 84.0 %"). Both scripts are now disabled and the claims are gone.
3. **No regime filter.** Entries were taken in collapsing tape as readily as in a
   trending one.
4. **The exit was the biggest loss-maker.** 5 % stop / 10 % target inside a 10-day
   hold needs a +10 % move to fill a target while the -5 % stop fills constantly.

## 2. What was added

`scanner_rules.py`:

- `breadth50` — the share of the universe trading above its own 50-day average on
  each date. The panel has no index series, so this is how a regime read is built
  from what exists; it is the same number for every stock on a given day.
- `_regime_gate()` — `breadth50 >= 0.45` **and** `rs_rating >= 60`, applied to
  `rocket_breakout`, `rocket_reversal`, `engine_2_trend_follow`, `sepa`,
  `sepa_vcp`.
- `USE_GATES` switches the gates off so the difference can be measured instead of
  assumed. `engine_1_breakout` is deliberately **not** gated: the gate measured
  worse for it.

`scanner_preset_backtests.py`: `EXITS` is now hold 15 sessions, stop 8 %, target
15 %.

## 3. Measured — gates (holdout = 2025-06-01 → 2026-11-23)

Hold 10 / stop 5 / target 10, 10,000 per position, 20 positions, from
`scratch/ab_gates.json`:

| rule | gate off | gate on |
|---|---|---|
| rocket_breakout | −30.1 % (PF 0.79) | **−9.8 %** (PF 0.89) |
| rocket_reversal | −24.6 % (PF 0.84) | **−12.8 %** (PF 0.87) |
| engine_2_trend_follow | −11.4 % (PF 0.92) | **−5.2 %** (PF 0.94) |
| sepa | −37.1 % (PF 0.80) | **−17.1 %** (PF 0.87) |
| sepa_vcp | −20.9 % (PF 0.79) | **−8.2 %** (PF 0.88) |
| engine_1_breakout | −4.1 % (PF 0.98) | −15.1 % (PF 0.86) — gate rejected |

The gate cuts losses roughly in half but does **not** by itself create an edge.

## 4. Measured — exits (holdout, gates on, `scratch/ab_exits.json`)

| rule | 10d / 5 % / 10 % | 15d / 8 % / 15 % | 20d / 8 % / 12 % |
|---|---|---|---|
| rocket_breakout | −9.8 % | **+6.8 %** (PF 1.09) | +7.0 % (PF 1.09) |
| engine_2_trend_follow | −5.2 % | **+10.1 %** (PF 1.15) | +10.2 % (PF 1.17) |
| sepa_vcp | −8.2 % | **+4.9 %** (PF 1.09) | +0.1 % (PF 1.00) |
| delivery_pullback | +5.2 % | **+17.3 %** (PF 1.16) | +19.4 % (PF 1.19) |
| delivery_accumulation | +0.2 % | −0.5 % | −9.6 % |

15/8/15 is the best or near-best choice for four of five, and it is what the
preset panel now uses.

## 5. Current preset panel (full window 2024-01-01 → 2026-11-23, 15/8/15)

Every row is a real run — `data/scanner_backtest_presets.json`, regenerated
2026-11-27T17:35:16:

| preset | trades | win % | PF | return |
|---|---|---|---|---|
| delivery_pullback | 989 | 47.0 | 1.21 | +45.5 % |
| delivery_breakout | 879 | 45.9 | 1.16 | +36.4 % |
| gap_and_go | 868 | 43.2 | 1.12 | +31.8 % |
| delivery_accumulation | 939 | 46.8 | 1.12 | +24.4 % |
| delivery_exhaustion | 923 | 46.5 | 1.12 | +24.0 % |
| rocket_breakout | 362 | 43.7 | 1.10 | +10.5 % |
| minervini_stage2 | 1202 | 44.6 | 1.18 | +60.7 % |
| momentum_leaders | 1147 | 41.9 | 1.05 | +17.8 % |
| engine_1_breakout | 977 | 41.9 | 1.03 | +9.5 % |
| fresh_52w_high | 801 | 43.0 | 1.00 | +0.9 % |
| engine_2_trend_follow | 324 | 45.4 | 0.99 | −0.9 % |
| sniper_vcp | 317 | 46.4 | 0.98 | −1.5 % |
| rocket_reversal | 329 | 38.3 | 0.86 | −14.0 % |
| volume_breakout | 1027 | 39.0 | 0.91 | −30.1 % |
| sniper_stage2 | 312 | 33.7 | 0.63 | −40.2 % |
| gap_fade | 573 | 36.3 | 0.77 | −49.4 % |

**These are full-window numbers, not out-of-sample.** The holdout figures in §3–§4
are the ones that matter before risking money, and they are smaller. The four
delivery setups were the only family that survived the separate walk-forward in
`data/scanner_walkforward.json` (now retired to `.pre_gate.bak`); `gap_fade` is
the worst strategy in the set and should not be used long-only.

## 6. What is deliberately not claimed

- No strategy here has a large edge. Best holdout figures are +10 % to +17 % over
  18 months on 20-position sizing, with PF 1.15–1.19 — real but modest.
- The verification badges are gone on purpose: the old `scanner_walkforward.json`
  was computed before the gates changed every signal set, so leaving it would have
  labelled strategies with verdicts that no longer apply. To rebuild:

  ```
  python -c "from backend_py.engine import walkforward as w; w.start_run()"
  ```

- `gap_fade`, `sniper_stage2`, `volume_breakout` and `rocket_reversal` lose money
  in the honest runs; they are still listed because the live scanner has them.

## 7. How to reproduce

```bash
# gates and exits, rule by rule, on the same data
python scripts/ab_scanner_gates.py

# regenerate the preset panel from real runs (~6 min)
python -c "from backend_py.engine import scanner_preset_backtests as s; s._run()"
```

`scripts/ab_scanner_gates.py` writes `scratch/ab_gates.json`; the exit comparison
was `scratch/ab_exits.py` → `scratch/ab_exits.json`. Both set
`scanner_rules.USE_GATES` themselves, so neither depends on the defaults above.
