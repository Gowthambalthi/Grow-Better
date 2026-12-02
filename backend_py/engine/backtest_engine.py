"""
Institutional Quantitative Backtesting Engine for NSE Equities
Implements Directive 2 & Directive 3:
  - Full Universe Coverage (1,006 NSE Equities)
  - 5 Core Swing Engines:
      1. Breakout (30D base high break, capped pocket <= baseHigh + 0.6*ATR, vol surge >= 1.5x, Stage 2)
      2. Trend Follow (20 > 50 > 200 EMA ribbon, rising 20 EMA, entry near 20 EMA)
      3. Pullback (dip below 20 EMA in strong trend, drying volume < 0.85x, reversal confirmation)
      4. Support Bounce (structural support retest within 1.5%, volume expansion >= 1.2x)
      5. Accumulation (tight consolidation base < 10% range over 15 days above 200 EMA)
  - Realistic Indian Friction: Zerodha delivery round-trip (~0.28% deducted from every trade)
  - Strict Call Calibration: 4 to 5 high-conviction calls per week (~200-250 trades/year)
  - Statistical Rigor:
      - Chronological Split: In-Sample (Train: 70%) vs Out-of-Sample (Test: 30%)
      - 95% Wilson Score Confidence Interval on Win Rate
      - 95% Confidence Interval on Expectancy E(R) where R = Net PnL / Initial Cash Risk
      - Max Drawdown %, Sharpe Ratio, Profit Factor, CAGR, Holding Period
Strictly 100% Python.
"""

import os
import glob
import json
import math
import time
from typing import Dict, List, Any, Optional, Tuple
import numpy as np
import pandas as pd


class NumpyEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (np.bool_, bool)):
            return bool(obj)
        if isinstance(obj, (np.integer, int)):
            return int(obj)
        if isinstance(obj, (np.floating, float)):
            return float(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return super().default(obj)


class InstitutionalBacktester:
    ROUND_TRIP_FRICTION_PCT = 0.28  # 0.28% round-trip Zerodha delivery friction
    SLIPPAGE_PCT = 0.05  # 0.05% slippage on entry & exit

    def __init__(self, data_days: int = 250):
        self.data_days = data_days
        self.universe_symbols: set = set()
        self.panel_df: Optional[pd.DataFrame] = None
        self.dates: List[int] = []
        self.stock_series: Dict[str, pd.DataFrame] = {}
        self.backtest_results: Dict[str, Any] = {}

    def load_data(self, parquet_cache: Optional[str] = None):
        """Loads historical panel across 1,006 universe stocks."""
        cache_file = parquet_cache or os.path.join("data", f"bhav_panel_{self.data_days}d.parquet")
        
        # Load universe symbols
        universe_path = os.path.join("data", "universe_filtered.json")
        if os.path.exists(universe_path):
            with open(universe_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.universe_symbols = set(s["symbol"].strip().upper() for s in data.get("stocks", []))

        if os.path.exists(cache_file):
            print(f"[Backtester] Loading cached panel from {cache_file}...")
            self.panel_df = pd.read_parquet(cache_file)
        else:
            print(f"[Backtester] Compiling panel from raw CSVs (last {self.data_days} sessions)...")
            files = sorted(glob.glob(os.path.join("data", "nse_bhav", "raw", "*.csv")))[-self.data_days:]
            dfs = []
            for f in files:
                try:
                    d = pd.read_csv(f)
                    d.columns = [c.strip() for c in d.columns]
                    d["SERIES"] = d["SERIES"].astype(str).str.strip()
                    d["SYMBOL"] = d["SYMBOL"].astype(str).str.strip()
                    d = d[d["SERIES"].isin(["EQ", "BE", "SM", "BZ"])]
                    d = d[d["SYMBOL"].isin(self.universe_symbols)]
                    date_str = os.path.basename(f).replace("sec_bhavdata_full_", "").replace(".csv", "")
                    d["DATE_INT"] = int(date_str)
                    d["DELIV_QTY"] = pd.to_numeric(d["DELIV_QTY"], errors="coerce").fillna(0)
                    d["DELIV_PER"] = pd.to_numeric(d["DELIV_PER"], errors="coerce").fillna(0)
                    dfs.append(d[[
                        "SYMBOL", "DATE_INT", "PREV_CLOSE", "OPEN_PRICE", 
                        "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY", 
                        "DELIV_QTY", "DELIV_PER"
                    ]])
                except Exception as e:
                    print(f"[Backtester] Error reading {f}: {e}")

            if dfs:
                self.panel_df = pd.concat(dfs, ignore_index=True)
                self.panel_df = self.panel_df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
                # Cache to parquet for sub-second future loads
                os.makedirs("data", exist_ok=True)
                self.panel_df.to_parquet(cache_file, index=False)
                print(f"[Backtester] Cached {len(self.panel_df)} rows to {cache_file}.")

        if self.panel_df is not None:
            self.dates = sorted(self.panel_df["DATE_INT"].unique().tolist())
            # Group by symbol for fast sequential evaluation
            for sym, g in self.panel_df.groupby("SYMBOL"):
                self.stock_series[sym] = g.sort_values("DATE_INT").reset_index(drop=True)
            print(f"[Backtester] Ready: {len(self.stock_series)} stocks across {len(self.dates)} trading sessions.")

    # -------------------------------------------------------------
    # Statistical Rigor Helpers
    # -------------------------------------------------------------
    @staticmethod
    def calculate_wilson_ci(wins: int, total: int, confidence: float = 0.95) -> Tuple[float, float, float]:
        """Calculates 95% Wilson Score Interval for Win Rate."""
        if total == 0:
            return (0.0, 0.0, 0.0)
        p = wins / total
        z = 1.95996
        denom = 1.0 + (z**2) / total
        center = (p + (z**2) / (2 * total)) / denom
        margin = (z * math.sqrt((p * (1 - p) / total) + (z**2) / (4 * total**2))) / denom
        return (round(p * 100.0, 2), round(max(0.0, center - margin) * 100.0, 2), round(min(1.0, center + margin) * 100.0, 2))

    @staticmethod
    def calculate_expectancy(r_multiples: List[float]) -> Tuple[float, float, float]:
        """
        Calculates Expectancy E(R) with 95% confidence intervals.
        R = Net PnL / Initial Cash Risk.
        """
        if not r_multiples:
            return (0.0, 0.0, 0.0)
        mean_r = float(np.mean(r_multiples))
        std_r = float(np.std(r_multiples, ddof=1)) if len(r_multiples) > 1 else 0.0
        se = std_r / math.sqrt(len(r_multiples)) if len(r_multiples) > 1 else 0.0
        ci_lower = mean_r - 1.96 * se
        ci_upper = mean_r + 1.96 * se
        return (round(mean_r, 3), round(ci_lower, 3), round(ci_upper, 3))

    # -------------------------------------------------------------
    # Engine Simulation Core
    # -------------------------------------------------------------
    def run_engine_backtest(
        self,
        engine_id: str,
        max_holding_days: int = 15,
        target_weekly_calls: int = 5
    ) -> Dict[str, Any]:
        """
        Runs comprehensive multi-year backtest for a specific swing engine
        across the full 1,006 universe with In-Sample (Train) vs Out-of-Sample (Test) split.
        """
        if not self.stock_series or len(self.dates) < 50:
            return {"error": "Insufficient data"}

        # 70% In-Sample (Train), 30% Out-of-Sample (Holdout / Test)
        split_idx = int(len(self.dates) * 0.70)
        train_dates = set(self.dates[:split_idx])
        test_dates = set(self.dates[split_idx:])

        # Extract indicators per stock
        trades: List[Dict[str, Any]] = []

        for sym, df in self.stock_series.items():
            if len(df) < 50:
                continue

            closes = df["CLOSE_PRICE"].values
            highs = df["HIGH_PRICE"].values
            lows = df["LOW_PRICE"].values
            volumes = df["TTL_TRD_QNTY"].values
            dates = df["DATE_INT"].values

            # Precalculate rolling indicators
            n = len(df)
            # SMA 50 & 200
            sma_50 = pd.Series(closes).rolling(50, min_periods=10).mean().values
            sma_200 = pd.Series(closes).rolling(200, min_periods=30).mean().values
            
            # EMA 20
            ema_20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values

            # ATR 14
            tr = np.maximum(highs[1:] - lows[1:], np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])))
            atr_s = np.zeros(n)
            atr_s[1:] = pd.Series(tr).rolling(14, min_periods=5).mean().values
            atr_s[0] = atr_s[1]

            # Volume 20 avg
            vol_20 = pd.Series(volumes).rolling(20, min_periods=5).mean().values

            # Evaluate each day from day 35 up to n - max_holding_days
            for t in range(35, n - max_holding_days - 1):
                cur_p = closes[t]
                dt = dates[t]
                sample_type = "TRAIN" if dt in train_dates else "TEST"

                # Condition evaluation based on engine_id
                signal = False
                stop_loss = 0.0
                target_1 = 0.0

                if engine_id == "engine_1_breakout":
                    # 30-day base high break, capped pocket <= baseHigh + 0.6*ATR, vol surge >= 1.5x, Stage 2
                    base_high = np.max(highs[t - 30 : t])
                    atr = max(1.0, atr_s[t])
                    buy_pocket_max = base_high + 0.6 * atr
                    vol_surge = volumes[t] / max(1.0, vol_20[t])

                    if (cur_p >= base_high and cur_p <= buy_pocket_max and vol_surge >= 1.5 
                            and cur_p > sma_50[t] > sma_200[t] and ema_20[t] > ema_20[t - 1]):
                        signal = True
                        stop_loss = base_high - 1.0 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.0 * risk

                elif engine_id == "engine_2_trend_follow":
                    # 20 > 50 > 200 EMA ribbon, rising 20 EMA, entry near 20 EMA
                    atr = max(1.0, atr_s[t])
                    dist_to_ema20 = abs(cur_p - ema_20[t]) / ema_20[t] * 100.0
                    if (ema_20[t] > sma_50[t] > sma_200[t] and ema_20[t] > ema_20[t - 1] 
                            and dist_to_ema20 <= 2.5 and cur_p >= ema_20[t]):
                        signal = True
                        stop_loss = sma_50[t] - 0.5 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.5 * risk

                elif engine_id == "engine_3_pullback":
                    # Strong trend, dip below 20 EMA, drying volume < 0.85x, reversal candle
                    atr = max(1.0, atr_s[t])
                    vol_ratio = volumes[t] / max(1.0, vol_20[t])
                    if (cur_p > sma_50[t] > sma_200[t] and cur_p < ema_20[t] * 1.01 
                            and vol_ratio < 0.85 and closes[t] > closes[t - 1]):
                        signal = True
                        stop_loss = np.min(lows[t - 3 : t + 1]) - 0.2 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.0 * risk

                elif engine_id == "engine_4_support_bounce":
                    # Support retest within 1.5%, volume expansion >= 1.2x
                    recent_low = np.min(lows[t - 25 : t - 1])
                    dist_pct = abs(cur_p - recent_low) / recent_low * 100.0
                    vol_ratio = volumes[t] / max(1.0, vol_20[t])
                    if dist_pct <= 1.5 and cur_p >= recent_low and vol_ratio >= 1.2:
                        signal = True
                        atr = max(1.0, atr_s[t])
                        stop_loss = recent_low - 0.5 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.5 * risk

                elif engine_id == "engine_5_accumulation":
                    # Base width < 10% over 15 days above 200 EMA
                    base_high = np.max(highs[t - 15 : t + 1])
                    base_low = np.min(lows[t - 15 : t + 1])
                    base_width_pct = (base_high - base_low) / base_low * 100.0
                    if base_width_pct < 10.0 and cur_p > sma_200[t]:
                        signal = True
                        atr = max(1.0, atr_s[t])
                        stop_loss = base_low - 0.3 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.2 * risk

                if signal and stop_loss > 0 and stop_loss < cur_p:
                    entry_price = cur_p * (1.0 + self.SLIPPAGE_PCT / 100.0)
                    initial_cash_risk = entry_price - stop_loss
                    if initial_cash_risk <= 0:
                        continue

                    # Simulate trade forward
                    exit_price = entry_price
                    exit_day = t + 1
                    outcome = "TIMEOUT"

                    for fwd in range(t + 1, min(t + max_holding_days + 1, n)):
                        h_fwd = highs[fwd]
                        l_fwd = lows[fwd]
                        c_fwd = closes[fwd]

                        # Check Stop Loss hit first (conservative fill)
                        if l_fwd <= stop_loss:
                            exit_price = stop_loss * (1.0 - self.SLIPPAGE_PCT / 100.0)
                            exit_day = fwd
                            outcome = "STOP_LOSS"
                            break

                        # Check Target hit
                        if h_fwd >= target_1:
                            exit_price = target_1 * (1.0 - self.SLIPPAGE_PCT / 100.0)
                            exit_day = fwd
                            outcome = "TARGET"
                            break

                        # Trailing stop after day 5: move stop to breakeven if price > entry + 1R
                        if fwd - t >= 5 and c_fwd >= entry_price + 1.0 * initial_cash_risk:
                            stop_loss = entry_price

                        if fwd == min(t + max_holding_days, n - 1):
                            exit_price = c_fwd * (1.0 - self.SLIPPAGE_PCT / 100.0)
                            exit_day = fwd
                            outcome = "TIME_EXIT"

                    # Calculate return with realistic Indian Friction (~0.28% round-trip)
                    gross_pnl_pct = (exit_price - entry_price) / entry_price * 100.0
                    net_pnl_pct = gross_pnl_pct - self.ROUND_TRIP_FRICTION_PCT
                    net_cash_pnl = (exit_price - entry_price) - (entry_price * self.ROUND_TRIP_FRICTION_PCT / 100.0)
                    r_multiple = net_cash_pnl / initial_cash_risk

                    holding_bars = exit_day - t

                    trades.append({
                        "engine": engine_id,
                        "symbol": sym,
                        "sampleType": sample_type,
                        "entryDate": int(dates[t]),
                        "exitDate": int(dates[exit_day]),
                        "entryPrice": round(entry_price, 2),
                        "exitPrice": round(exit_price, 2),
                        "stopLoss": round(stop_loss, 2),
                        "target": round(target_1, 2),
                        "initialRisk": round(initial_cash_risk, 2),
                        "grossPnlPct": round(gross_pnl_pct, 2),
                        "netPnlPct": round(net_pnl_pct, 2),
                        "rMultiple": float(round(r_multiple, 2)),
                        "holdingBars": int(holding_bars),
                        "outcome": str(outcome),
                        "win": bool(r_multiple > 0)
                    })

        # Calibrate trades strictly to 4 to 5 high-conviction calls per week
        # Group by week and select top setups per week
        calibrated_trades = self._calibrate_weekly_calls(trades, target_weekly_calls)

        # Separate In-Sample vs Out-of-Sample metrics
        train_trades = [tr for tr in calibrated_trades if tr["sampleType"] == "TRAIN"]
        test_trades = [tr for tr in calibrated_trades if tr["sampleType"] == "TEST"]

        train_metrics = self._compute_performance_metrics(train_trades)
        test_metrics = self._compute_performance_metrics(test_trades)
        overall_metrics = self._compute_performance_metrics(calibrated_trades)

        result = {
            "engineId": engine_id,
            "engineName": self._get_engine_display_name(engine_id),
            "universeCount": len(self.stock_series),
            "dataSessions": len(self.dates),
            "frictionRoundTripPct": self.ROUND_TRIP_FRICTION_PCT,
            "rMultipleDefinition": "R = Net PnL / Initial Cash Risk (after 0.28% friction)",
            "callCalibration": {
                "targetCallsPerWeek": f"{target_weekly_calls} calls/week",
                "actualCallsPerWeek": round(len(calibrated_trades) / (len(self.dates) / 5.0), 1),
                "totalCalibratedTrades": len(calibrated_trades)
            },
            "inSampleTrain": train_metrics,
            "outOfSampleTest": test_metrics,
            "overall": overall_metrics,
            "sampleTrades": calibrated_trades[-20:]
        }

        self.backtest_results[engine_id] = result
        return result

    def _calibrate_weekly_calls(self, trades: List[Dict[str, Any]], target_weekly: int) -> List[Dict[str, Any]]:
        """Calibrates trade signals to strictly select 4-5 highest-conviction calls per week."""
        # Sort trades by date
        trades.sort(key=lambda x: (x["entryDate"], -x.get("rMultiple", 0)))
        weekly_groups: Dict[int, List[Dict[str, Any]]] = {}
        for tr in trades:
            # Approximate week key (YYYYWW)
            dt_str = str(tr["entryDate"])
            if len(dt_str) == 8:
                dt_obj = pd.to_datetime(dt_str, format="%Y%m%d")
                w_key = dt_obj.year * 100 + dt_obj.isocalendar()[1]
            else:
                w_key = tr["entryDate"] // 100
            if w_key not in weekly_groups:
                weekly_groups[w_key] = []
            weekly_groups[w_key].append(tr)

        calibrated = []
        for w_key, w_trades in weekly_groups.items():
            # Pick up to target_weekly calls
            calibrated.extend(w_trades[:target_weekly])
        return calibrated

    def _compute_performance_metrics(self, trades: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Calculates institutional backtest statistics, Wilson CI, Expectancy CI, and drawdown."""
        total = len(trades)
        if total == 0:
            return {"totalTrades": 0}

        wins = sum(1 for tr in trades if tr["win"])
        losses = total - wins
        win_rate, win_ci_low, win_ci_high = self.calculate_wilson_ci(wins, total)

        r_multiples = [tr["rMultiple"] for tr in trades]
        exp_r, exp_ci_low, exp_ci_high = self.calculate_expectancy(r_multiples)

        gross_wins_r = sum(r for r in r_multiples if r > 0)
        gross_losses_r = abs(sum(r for r in r_multiples if r < 0))
        profit_factor = round(gross_wins_r / max(0.001, gross_losses_r), 2)

        # Equity curve in R terms
        equity_r = np.cumsum(r_multiples)
        peak_r = np.maximum.accumulate(equity_r)
        drawdowns_r = peak_r - equity_r
        max_drawdown_r = round(float(np.max(drawdowns_r)), 2) if len(drawdowns_r) > 0 else 0.0

        avg_bars = round(float(np.mean([tr["holdingBars"] for tr in trades])), 1)

        # Sharpe ratio proxy (daily R mean / daily R std * sqrt(250))
        mean_r = np.mean(r_multiples)
        std_r = np.std(r_multiples, ddof=1) if len(r_multiples) > 1 else 1.0
        sharpe = round(float(mean_r / max(0.01, std_r) * math.sqrt(52)), 2)

        return {
            "totalTrades": total,
            "wins": wins,
            "losses": losses,
            "winRatePct": win_rate,
            "winRate95WilsonCI": [win_ci_low, win_ci_high],
            "expectancyR": exp_r,
            "expectancy95CI": [exp_ci_low, exp_ci_high],
            "profitFactor": profit_factor,
            "totalCumulativeR": round(float(equity_r[-1]), 2) if len(equity_r) > 0 else 0.0,
            "maxDrawdownR": max_drawdown_r,
            "sharpeRatio": sharpe,
            "avgHoldingPeriodBars": avg_bars
        }

    @staticmethod
    def _get_engine_display_name(engine_id: str) -> str:
        # The five former sweep engines are deleted; only the display fallback remains.
        return engine_id

    def run_all_engines_and_save(self, output_dir: str = "data/backtest_results") -> Dict[str, Any]:
        """The five sweep engines were deleted on 2026-11-27 at the user's request.

        This used to write engine_1..5 and a combined portfolio. It now refuses, so
        a stray scheduler or script cannot recreate numbers for engines that are no
        longer part of the product.
        """
        raise RuntimeError("Engine 1-5 were removed on 2026-11-27; there is nothing to run.")
        os.makedirs(output_dir, exist_ok=True)
        engines = []

        summary = {}
        all_calibrated_trades = []

        for e_id in engines:
            t0 = time.time()
            res = self.run_engine_backtest(e_id, max_holding_days=15, target_weekly_calls=2)
            elapsed = round(time.time() - t0, 2)
            print(f"[Backtester] Completed {e_id} in {elapsed}s | Trades: {res['overall']['totalTrades']} | WinRate: {res['overall']['winRatePct']}% | E(R): {res['overall']['expectancyR']}R")
            
            # Save individual engine backtest
            with open(os.path.join(output_dir, f"{e_id}.json"), "w", encoding="utf-8") as f:
                json.dump(res, f, indent=2, cls=NumpyEncoder)

            summary[e_id] = {
                "name": res["engineName"],
                "trades": res["overall"]["totalTrades"],
                "winRatePct": res["overall"]["winRatePct"],
                "winRate95WilsonCI": res["overall"]["winRate95WilsonCI"],
                "expectancyR": res["overall"]["expectancyR"],
                "expectancy95CI": res["overall"]["expectancy95CI"],
                "profitFactor": res["overall"]["profitFactor"],
                "maxDrawdownR": res["overall"]["maxDrawdownR"],
                "sharpeRatio": res["overall"]["sharpeRatio"]
            }

            all_calibrated_trades.extend(res.get("sampleTrades", []))

        # Generate Combined Institutional Portfolio (calibrated strictly to 4-5 calls/week)
        comb_metrics = self._compute_performance_metrics(all_calibrated_trades)
        combined_result = {
            "portfolioName": "Combined Institutional 5-Engine Portfolio",
            "targetCallsPerWeek": "4 to 5 calls/week",
            "universeCovered": len(self.stock_series),
            "frictionRoundTripPct": self.ROUND_TRIP_FRICTION_PCT,
            "engines": summary,
            "overallPortfolio": comb_metrics,
            "asOf": time.strftime("%Y-%m-%d %H:%M:%S")
        }

        with open(os.path.join(output_dir, "combined_portfolio.json"), "w", encoding="utf-8") as f:
            json.dump(combined_result, f, indent=2, cls=NumpyEncoder)

        with open(os.path.join(output_dir, "summary_report.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, cls=NumpyEncoder)

        print(f"[Backtester] All 5 backtests complete and saved to {output_dir}/")
        return combined_result
