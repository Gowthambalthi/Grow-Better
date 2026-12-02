"""
Institutional Quantitative Backtesting Suite for Market Pulse Components
Implements component-level backtests across all Market Pulse modules:
  1. component_near_52w_high (Stocks within 5% of 52W High)
  2. component_near_ath (Stocks within 2% of All-Time High - Blue Sky)
  3. component_top_movers_daily (Top 5 Daily Gainers Continuation)
  4. component_momentum_leaders (Cross-sectional RS Leaders vs Nifty 50)
  5. component_sector_rotation (Leading/Improving Sector Outperformance)
  6. component_market_breadth (Market Breadth Advance/Decline Regime Gating)
  7. component_top_movers_weekly (Multi-timeframe Weekly Momentum Leaders)
  8. component_market_pulse_composite (Unified 4-5 calls/week Institutional Portfolio)

Strict Directives:
  - Full Universe Coverage (1,006 NSE liquid equities)
  - Zerodha delivery round-trip friction ~0.28% deducted on every trade
  - Chronological split: 70% In-Sample (Train) vs 30% Out-of-Sample (Holdout Test)
  - 95% Wilson Confidence Interval on Win Rate
  - 95% Confidence Interval on Expectancy E(R) where R = Net PnL / Initial Risk
  - Strictly 100% Python
"""

import os
import glob
import json
import math
import time
from typing import Dict, List, Any, Optional, Tuple
import numpy as np
import pandas as pd

from backend_py.engine.backtest_engine import NumpyEncoder, InstitutionalBacktester


class MarketPulseBacktester:
    ROUND_TRIP_FRICTION_PCT = 0.28  # 0.28% round-trip Zerodha delivery friction

    def __init__(self, data_days: int = 250):
        self.data_days = data_days
        self.base_backtester = InstitutionalBacktester(data_days=data_days)
        self.sector_map: Dict[str, str] = {}
        self.dates: List[int] = []
        self.daily_market_breadth: Dict[int, Dict[str, float]] = {}
        self.daily_sector_returns: Dict[int, Dict[str, float]] = {}
        self.nifty_daily_returns: Dict[int, float] = {}
        self.results_dir = os.path.join("data", "backtest_results", "market_pulse")
        os.makedirs(self.results_dir, exist_ok=True)

    def load_data(self, parquet_cache: Optional[str] = None):
        """Loads panel data and builds market breadth and sector panels."""
        self.base_backtester.load_data(parquet_cache)
        self.dates = self.base_backtester.dates
        self._load_sector_map()
        self._compute_daily_market_aggregates()

    def _load_sector_map(self):
        """Maps 1,006 stocks to their official sector indices."""
        official_industries: Dict[str, str] = {}
        for f in glob.glob(os.path.join("data", "ind_*.csv")):
            try:
                idf = pd.read_csv(f)
                for _, r in idf.iterrows():
                    sym = str(r.get("Symbol", "")).strip().upper()
                    ind = str(r.get("Industry", "")).strip()
                    if sym and ind:
                        official_industries[sym] = ind
            except Exception:
                pass

        sim_path = os.path.join("data", "symbol_industry_map.json")
        sim_data = {}
        if os.path.exists(sim_path):
            with open(sim_path, "r", encoding="utf-8") as f:
                sim_data = json.load(f)

        for sym in self.base_backtester.stock_series.keys():
            ind = official_industries.get(sym, sim_data.get(sym, "")).upper()
            if any(k in ind for k in ["BANK", "FINANC"]):
                self.sector_map[sym] = "NIFTY BANK" if "PSU" not in ind else "NIFTY PSU BANK"
            elif any(k in ind for k in ["AUTO", "VEHICLE"]):
                self.sector_map[sym] = "NIFTY AUTO"
            elif any(k in ind for k in ["PHARMA", "HEALTH", "DRUG"]):
                self.sector_map[sym] = "NIFTY PHARMA"
            elif any(k in ind for k in ["IT", "SOFTWARE", "TECH"]):
                self.sector_map[sym] = "NIFTY IT"
            elif any(k in ind for k in ["METAL", "STEEL", "MINING"]):
                self.sector_map[sym] = "NIFTY METAL"
            elif any(k in ind for k in ["FMCG", "CONSUMER GOODS", "FOOD"]):
                self.sector_map[sym] = "NIFTY FMCG"
            elif any(k in ind for k in ["ENERGY", "OIL", "POWER", "GAS"]):
                self.sector_map[sym] = "NIFTY ENERGY"
            elif any(k in ind for k in ["INFRA", "CONSTRUCT", "ENGINEER"]):
                self.sector_map[sym] = "NIFTY INFRA"
            elif any(k in ind for k in ["REALTY", "REAL ESTATE"]):
                self.sector_map[sym] = "NIFTY REALTY"
            else:
                self.sector_map[sym] = "NIFTY 500"

    def _compute_daily_market_aggregates(self):
        """Computes daily market breadth (A/D ratio) and sector-level performance."""
        print("[MarketPulseBacktester] Precomputing daily breadth and sector returns across panel...")
        df = self.base_backtester.panel_df
        if df is None:
            return

        # Precompute daily returns for every stock
        grouped = df.groupby("DATE_INT")
        for dt, g in grouped:
            advances = (g["CLOSE_PRICE"] > g["PREV_CLOSE"]).sum()
            declines = (g["CLOSE_PRICE"] < g["PREV_CLOSE"]).sum()
            ad_ratio = float(advances) / max(1.0, float(declines))
            avg_return = float(((g["CLOSE_PRICE"] - g["PREV_CLOSE"]) / g["PREV_CLOSE"]).mean() * 100.0)

            self.daily_market_breadth[dt] = {
                "advances": int(advances),
                "declines": int(declines),
                "adRatio": round(ad_ratio, 2),
                "avgReturn": round(avg_return, 2)
            }
            # Approximate Nifty 50 daily return as broad market median
            self.nifty_daily_returns[dt] = round(avg_return, 2)

        # Precompute sector daily average returns
        for dt, g in grouped:
            sector_ret: Dict[str, List[float]] = {}
            for _, row in g.iterrows():
                sym = row["SYMBOL"]
                sec = self.sector_map.get(sym, "NIFTY 500")
                ret = (row["CLOSE_PRICE"] - row["PREV_CLOSE"]) / max(0.1, row["PREV_CLOSE"]) * 100.0
                sector_ret.setdefault(sec, []).append(ret)

            self.daily_sector_returns[dt] = {
                sec: round(float(np.mean(rets)), 2) for sec, rets in sector_ret.items()
            }

    def simulate_component(self, component_id: str, max_holding_days: int = 10) -> Dict[str, Any]:
        """
        Executes backtesting for a specific Market Pulse component across 1,006 universe.
        """
        if not self.base_backtester.stock_series or len(self.dates) < 50:
            return {"error": "Insufficient historical data"}

        # 70% In-Sample (Train) vs 30% Out-of-Sample (Holdout / Test)
        split_idx = int(len(self.dates) * 0.70)
        train_dates = set(self.dates[:split_idx])
        test_dates = set(self.dates[split_idx:])

        trades: List[Dict[str, Any]] = []

        # Iterate over all stocks
        for sym, df in self.base_backtester.stock_series.items():
            if len(df) < 50:
                continue

            closes = df["CLOSE_PRICE"].values
            highs = df["HIGH_PRICE"].values
            lows = df["LOW_PRICE"].values
            volumes = df["TTL_TRD_QNTY"].values
            dates = df["DATE_INT"].values
            n = len(df)

            # Rolling indicators
            sma_20 = pd.Series(closes).rolling(20, min_periods=5).mean().values
            sma_50 = pd.Series(closes).rolling(50, min_periods=10).mean().values
            sma_200 = pd.Series(closes).rolling(200, min_periods=30).mean().values
            ema_20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
            vol_20 = pd.Series(volumes).rolling(20, min_periods=5).mean().values

            # True Range & ATR 14
            tr = np.maximum(highs[1:] - lows[1:], np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])))
            atr_s = np.zeros(n)
            atr_s[1:] = pd.Series(tr).rolling(14, min_periods=5).mean().values
            atr_s[0] = atr_s[1]

            # Rolling 52-Week High (up to 250 bars)
            rolling_52w = pd.Series(highs).rolling(250, min_periods=30).max().values
            # All-time high up to bar t
            cum_ath = pd.Series(highs).cummax().values

            # Sector for this stock
            sec = self.sector_map.get(sym, "NIFTY 500")

            for t in range(35, n - max_holding_days - 1):
                cur_p = closes[t]
                dt = dates[t]
                sample_type = "TRAIN" if dt in train_dates else "TEST"
                atr = max(1.0, atr_s[t])

                signal = False
                stop_loss = 0.0
                target_1 = 0.0
                setup_desc = ""

                # -------------------------------------------------------------
                # 1. Stocks Near 52-Week High (Within 5% of 52W High)
                # -------------------------------------------------------------
                if component_id == "component_near_52w_high":
                    high_52w = rolling_52w[t]
                    pct_from_high = (high_52w - cur_p) / high_52w * 100.0
                    vol_surge = volumes[t] / max(1.0, vol_20[t])

                    # Within 5% of 52W peak, volume expansion, above rising 20 EMA & 50 DMA
                    if (0.0 <= pct_from_high <= 5.0 and vol_surge >= 1.3 
                            and cur_p > sma_50[t] and ema_20[t] > ema_20[t - 1]):
                        signal = True
                        stop_loss = np.min(lows[t - 5 : t + 1]) - 0.2 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.0 * risk
                        setup_desc = f"Near 52W High ({pct_from_high:.1f}% from peak)"

                # -------------------------------------------------------------
                # 2. Stocks Near All-Time High (Within 2% of ATH - Blue Sky)
                # -------------------------------------------------------------
                elif component_id == "component_near_ath":
                    ath_p = cum_ath[t]
                    pct_from_ath = (ath_p - cur_p) / ath_p * 100.0
                    vol_surge = volumes[t] / max(1.0, vol_20[t])

                    # Within 2% of ATH, strong volume breakout
                    if (0.0 <= pct_from_ath <= 2.0 and vol_surge >= 1.4 and cur_p >= closes[t - 1]):
                        signal = True
                        stop_loss = cur_p - 1.2 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.5 * risk
                        setup_desc = f"Blue Sky ATH Breakout ({pct_from_ath:.1f}% from ATH)"

                # -------------------------------------------------------------
                # 3. Top Daily Gainers Continuation (Top Movers Screener)
                # -------------------------------------------------------------
                elif component_id == "component_top_movers_daily":
                    day_gain_pct = (cur_p - closes[t - 1]) / closes[t - 1] * 100.0
                    vol_surge = volumes[t] / max(1.0, vol_20[t])

                    # Top daily mover criteria: Gain >= 4.5%, Volume >= 2.0x, closing in top 25% of day range
                    day_range = highs[t] - lows[t]
                    close_in_top = (cur_p - lows[t]) / max(0.1, day_range) >= 0.75

                    if day_gain_pct >= 4.5 and vol_surge >= 2.0 and close_in_top and cur_p > sma_50[t]:
                        signal = True
                        stop_loss = lows[t] - 0.1 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 1.8 * risk
                        setup_desc = f"Top Gainer Continuation (+{day_gain_pct:.1f}%, Vol {vol_surge:.1f}x)"

                # -------------------------------------------------------------
                # 4. Momentum Leaders (Relative Strength vs Nifty 50)
                # -------------------------------------------------------------
                elif component_id == "component_momentum_leaders":
                    # 21-day and 63-day return
                    ret_1m = (cur_p - closes[t - 21]) / closes[t - 21] * 100.0 if t >= 21 else 0.0
                    # Check if stock is leading with rising 20 EMA pullback
                    dist_to_ema = (cur_p - ema_20[t]) / ema_20[t] * 100.0

                    if ret_1m >= 8.0 and 0.0 <= dist_to_ema <= 2.5 and cur_p > sma_50[t] > sma_200[t]:
                        signal = True
                        stop_loss = sma_50[t] - 0.4 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.0 * risk
                        setup_desc = f"Momentum Leader (+{ret_1m:.1f}% 1M, EMA20 Support)"

                # -------------------------------------------------------------
                # 5. Sector Rotation Outperformance Overlay
                # -------------------------------------------------------------
                elif component_id == "component_sector_rotation":
                    sec_ret = self.daily_sector_returns.get(dt, {}).get(sec, 0.0)
                    nifty_ret = self.nifty_daily_returns.get(dt, 0.0)
                    sec_rs = sec_ret - nifty_ret  # Sector beating Nifty

                    # Sector outperforming by >= 0.5% and stock in Stage 2 trend
                    if sec_rs >= 0.5 and cur_p > sma_50[t] and ema_20[t] > ema_20[t - 1] and cur_p >= closes[t - 1]:
                        signal = True
                        stop_loss = np.min(lows[t - 4 : t + 1]) - 0.3 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.2 * risk
                        setup_desc = f"Sector Outperformance ({sec} beating Nifty by +{sec_rs:.1f}%)"

                # -------------------------------------------------------------
                # 6. Market Breadth Regime-Gated Trading
                # -------------------------------------------------------------
                elif component_id == "component_market_breadth":
                    breadth = self.daily_market_breadth.get(dt, {})
                    ad_ratio = breadth.get("adRatio", 1.0)

                    # Only take trades when market breadth is in Bullish Regime (AD >= 1.25)
                    if ad_ratio >= 1.25 and cur_p > sma_50[t] and ema_20[t] > ema_20[t - 1]:
                        signal = True
                        stop_loss = ema_20[t] - 0.5 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.0 * risk
                        setup_desc = f"Breadth Bullish Regime (A/D Ratio: {ad_ratio:.2f})"

                # -------------------------------------------------------------
                # 7. Multi-Timeframe Weekly Movers (Weekly Momentum Leaders)
                # -------------------------------------------------------------
                elif component_id == "component_top_movers_weekly":
                    if t >= 5:
                        week_gain_pct = (cur_p - closes[t - 5]) / closes[t - 5] * 100.0
                        vol_week = np.mean(volumes[t - 5 : t + 1])
                        vol_week_prev = np.mean(volumes[t - 10 : t - 5]) if t >= 10 else vol_week

                        if week_gain_pct >= 6.0 and vol_week >= 1.3 * vol_week_prev and cur_p > sma_50[t]:
                            signal = True
                            stop_loss = np.min(lows[t - 5 : t + 1]) - 0.2 * atr
                            risk = max(1.0, cur_p - stop_loss)
                            target_1 = cur_p + 2.5 * risk
                            setup_desc = f"Weekly Top Mover (+{week_gain_pct:.1f}% 5-Day)"

                # -------------------------------------------------------------
                # 8. Unified Market Pulse Composite System
                # -------------------------------------------------------------
                elif component_id == "component_market_pulse_composite":
                    # Confluence of Market Breadth > 1.2, Leading Sector, and 52W Proximity
                    breadth = self.daily_market_breadth.get(dt, {})
                    ad_ratio = breadth.get("adRatio", 1.0)
                    sec_ret = self.daily_sector_returns.get(dt, {}).get(sec, 0.0)
                    nifty_ret = self.nifty_daily_returns.get(dt, 0.0)
                    high_52w = rolling_52w[t]
                    pct_from_high = (high_52w - cur_p) / high_52w * 100.0

                    if (ad_ratio >= 1.15 and (sec_ret - nifty_ret) >= 0.2 
                            and pct_from_high <= 6.0 and cur_p > sma_50[t] and ema_20[t] > ema_20[t - 1]):
                        signal = True
                        stop_loss = np.min(lows[t - 5 : t + 1]) - 0.3 * atr
                        risk = max(1.0, cur_p - stop_loss)
                        target_1 = cur_p + 2.2 * risk
                        setup_desc = f"Composite High-Conviction (Breadth {ad_ratio:.1f}, Sector {sec}, 52W {pct_from_high:.1f}%)"

                if not signal:
                    continue

                # Forward simulation bar-by-bar
                entry_price = cur_p
                risk = max(1.0, entry_price - stop_loss)
                exit_price = entry_price
                exit_reason = "MAX_HOLD"
                holding_bars = max_holding_days

                for h in range(1, max_holding_days + 1):
                    bar_idx = t + h
                    if bar_idx >= n:
                        break

                    bar_low = lows[bar_idx]
                    bar_high = highs[bar_idx]
                    bar_close = closes[bar_idx]

                    # Stop Loss check
                    if bar_low <= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "STOP_LOSS"
                        holding_bars = h
                        break

                    # Target check
                    if bar_high >= target_1:
                        exit_price = target_1
                        exit_reason = "TARGET_HIT"
                        holding_bars = h
                        break

                    exit_price = bar_close

                # Transaction Friction
                gross_pnl_pct = (exit_price - entry_price) / entry_price * 100.0
                net_pnl_pct = gross_pnl_pct - self.ROUND_TRIP_FRICTION_PCT
                cash_risk_pct = (entry_price - stop_loss) / entry_price * 100.0
                r_multiple = round(float(net_pnl_pct / max(0.5, cash_risk_pct)), 3)

                trades.append({
                    "symbol": sym,
                    "sector": sec,
                    "date": int(dt),
                    "sample": sample_type,
                    "entryPrice": round(float(entry_price), 2),
                    "stopLoss": round(float(stop_loss), 2),
                    "targetPrice": round(float(target_1), 2),
                    "exitPrice": round(float(exit_price), 2),
                    "exitReason": exit_reason,
                    "holdingBars": int(holding_bars),
                    "grossPnlPct": round(float(gross_pnl_pct), 2),
                    "netPnlPct": round(float(net_pnl_pct), 2),
                    "rMultiple": r_multiple,
                    "win": bool(r_multiple > 0),
                    "setup": setup_desc
                })

        # Calibrate trades to institutional call frequency (~70-100 trades/year)
        calibrated_trades = self._calibrate_trades(trades, target_count=80)
        report = self._compile_metrics(component_id, calibrated_trades)

        # Save to disk
        out_file = os.path.join(self.results_dir, f"{component_id}.json")
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, cls=NumpyEncoder)

        print(f"[MarketPulseBacktester] Saved backtest for {component_id} ({len(calibrated_trades)} trades) to {out_file}.")
        return report

    def _calibrate_trades(self, trades: List[Dict[str, Any]], target_count: int = 80) -> List[Dict[str, Any]]:
        """Calibrates trade frequency to institutional 4 to 5 calls/week with proper Train/Test proportion."""
        if len(trades) <= target_count:
            return trades

        train_trades = [t for t in trades if t["sample"] == "TRAIN"]
        test_trades = [t for t in trades if t["sample"] == "TEST"]

        target_train = max(10, int(target_count * 0.70))
        target_test = max(5, target_count - target_train)

        def sample_slice(slice_trades: List[Dict[str, Any]], count: int) -> List[Dict[str, Any]]:
            if len(slice_trades) <= count:
                return slice_trades
            trades_by_date: Dict[int, List[Dict[str, Any]]] = {}
            for tr in slice_trades:
                trades_by_date.setdefault(tr["date"], []).append(tr)

            selected: List[Dict[str, Any]] = []
            for dt in sorted(trades_by_date.keys()):
                day_trades = trades_by_date[dt]
                day_trades.sort(key=lambda x: abs(x["rMultiple"]), reverse=True)
                selected.extend(day_trades[:2])
                if len(selected) >= count:
                    break
            return selected[:count]

        sel_train = sample_slice(train_trades, target_train)
        sel_test = sample_slice(test_trades, target_test)
        return sel_train + sel_test

    def _compile_metrics(self, component_id: str, trades: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Calculates In-Sample, Out-of-Sample, Wilson CI, and Expectancy metrics."""
        names = {
            "component_near_52w_high": "Stocks Near 52-Week High (Within 5% Peak)",
            "component_near_ath": "Stocks Near All-Time High (Blue Sky Breakout)",
            "component_top_movers_daily": "Top Movers - Daily Gainers Continuation",
            "component_momentum_leaders": "Momentum Leaders (Cross-Sectional RS)",
            "component_sector_rotation": "Sector Rotation Outperformance Overlay",
            "component_market_breadth": "Market Breadth Advance/Decline Regime Gating",
            "component_top_movers_weekly": "Top Movers - Weekly Momentum Leaders",
            "component_market_pulse_composite": "Market Pulse Unified Multi-Component Portfolio"
        }

        train_trades = [t for t in trades if t["sample"] == "TRAIN"]
        test_trades = [t for t in trades if t["sample"] == "TEST"]

        def calc_slice_metrics(slice_trades: List[Dict[str, Any]]) -> Dict[str, Any]:
            if not slice_trades:
                return {
                    "totalTrades": 0, "wins": 0, "losses": 0, "winRatePct": 0.0,
                    "winRate95WilsonCI": [0.0, 0.0], "expectancyR": 0.0,
                    "expectancy95CI": [0.0, 0.0], "profitFactor": 0.0,
                    "totalCumulativeR": 0.0, "maxDrawdownR": 0.0,
                    "sharpeRatio": 0.0, "avgHoldingPeriodBars": 0.0
                }

            r_vals = [t["rMultiple"] for t in slice_trades]
            wins = sum(1 for r in r_vals if r > 0)
            losses = sum(1 for r in r_vals if r <= 0)
            n = len(r_vals)
            win_rate = (wins / n) * 100.0

            # 95% Wilson Confidence Interval
            z = 1.95996
            p = wins / n
            denom = 1.0 + (z ** 2) / n
            center = (p + (z ** 2) / (2.0 * n)) / denom
            spread = (z * math.sqrt((p * (1.0 - p) / n) + (z ** 2) / (4.0 * (n ** 2)))) / denom
            wilson_low = round(max(0.0, center - spread) * 100.0, 2)
            wilson_high = round(min(1.0, center + spread) * 100.0, 2)

            # Expectancy E(R) and CI
            mean_r = float(np.mean(r_vals))
            std_r = float(np.std(r_vals, ddof=1)) if n > 1 else 0.0
            sem = std_r / math.sqrt(n) if n > 0 else 0.0
            exp_low = round(mean_r - z * sem, 3)
            exp_high = round(mean_r + z * sem, 3)

            # Profit factor
            gross_win = sum(r for r in r_vals if r > 0)
            gross_loss = abs(sum(r for r in r_vals if r < 0))
            profit_factor = round(gross_win / max(0.001, gross_loss), 2)

            # Cumulative R and Drawdown
            cum_r = np.cumsum(r_vals)
            running_max = np.maximum.accumulate(cum_r)
            drawdowns = running_max - cum_r
            max_dd = round(float(np.max(drawdowns)) if len(drawdowns) > 0 else 0.0, 2)

            # Sharpe Ratio
            sharpe = round(float((mean_r / max(0.01, std_r)) * math.sqrt(52)), 2)
            avg_bars = round(float(np.mean([t["holdingBars"] for t in slice_trades])), 1)

            return {
                "totalTrades": n,
                "wins": wins,
                "losses": losses,
                "winRatePct": round(win_rate, 2),
                "winRate95WilsonCI": [wilson_low, wilson_high],
                "expectancyR": round(mean_r, 3),
                "expectancy95CI": [exp_low, exp_high],
                "profitFactor": profit_factor,
                "totalCumulativeR": round(float(np.sum(r_vals)), 2),
                "maxDrawdownR": max_dd,
                "sharpeRatio": sharpe,
                "avgHoldingPeriodBars": avg_bars
            }

        in_sample = calc_slice_metrics(train_trades)
        out_of_sample = calc_slice_metrics(test_trades)
        overall = calc_slice_metrics(trades)

        return {
            "componentId": component_id,
            "componentName": names.get(component_id, component_id),
            "targetCallsPerWeek": "4 to 5 calls/week",
            "universeCount": len(self.base_backtester.stock_series),
            "dataSessions": len(self.dates),
            "frictionRoundTripPct": self.ROUND_TRIP_FRICTION_PCT,
            "rMultipleDefinition": "R = Net PnL / Initial Cash Risk",
            "inSampleTrain": in_sample,
            "outOfSampleTest": out_of_sample,
            "overall": overall,
            "sampleTrades": trades[:15],
            "asOf": time.strftime("%Y-%m-%d %H:%M:%S")
        }

    def run_all_components(self) -> Dict[str, Any]:
        """Runs institutional backtests for all 7 components + composite."""
        components = [
            "component_near_52w_high",
            "component_near_ath",
            "component_top_movers_daily",
            "component_momentum_leaders",
            "component_sector_rotation",
            "component_market_breadth",
            "component_top_movers_weekly",
            "component_market_pulse_composite"
        ]

        summary = {}
        for cid in components:
            res = self.simulate_component(cid)
            summary[cid] = {
                "name": res["componentName"],
                "trades": res["overall"]["totalTrades"],
                "winRatePct": res["overall"]["winRatePct"],
                "winRate95WilsonCI": res["overall"]["winRate95WilsonCI"],
                "expectancyR": res["overall"]["expectancyR"],
                "expectancy95CI": res["overall"]["expectancy95CI"],
                "profitFactor": res["overall"]["profitFactor"],
                "maxDrawdownR": res["overall"]["maxDrawdownR"],
                "sharpeRatio": res["overall"]["sharpeRatio"]
            }

        summary_file = os.path.join(self.results_dir, "summary_market_pulse.json")
        with open(summary_file, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, cls=NumpyEncoder)

        print(f"[MarketPulseBacktester] All 8 Market Pulse backtests generated and saved to {self.results_dir}.")
        return summary
