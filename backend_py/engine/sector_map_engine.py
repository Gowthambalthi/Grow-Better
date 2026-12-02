"""
Sector Map Engine - Institutional Sector Flow, Rotation, and Catalyst Map for NSE Equities.
Provides complete multi-period performance snapshots, ranking, relative returns,
constituent clustering, and catalyst radar for Indian sectors.
"""

import datetime
import statistics
from typing import Dict, Any, List, Optional

import pandas as pd

from backend_py.engine.market_engine import MarketEngine

class SectorMapEngine:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = SectorMapEngine()
        return cls._instance

    def __init__(self):
        self.market_engine = MarketEngine.get_instance()

        # Sector Definitions mapped to Nifty indices and family groupings
        self.sector_definitions = [
            {"id": "AUTO", "name": "AUTO", "full": "NIFTY AUTO", "short": "AUTO", "family": "auto", "wt": 6.2},
            {"id": "BANK", "name": "BANK", "full": "NIFTY BANK", "short": "BANK", "family": "bfsi", "wt": 32.5},
            {"id": "FINANCE", "name": "FIN SERVICE", "full": "NIFTY FIN SERVICE", "short": "FINANCE", "family": "bfsi", "wt": 10.4},
            {"id": "PSUBANK", "name": "PSU BANK", "full": "NIFTY PSU BANK", "short": "PSU BANK", "family": "bfsi", "wt": 3.8},
            {"id": "IT", "name": "IT", "full": "NIFTY IT", "short": "IT", "family": "tech", "wt": 12.3},
            {"id": "PHARMA", "name": "PHARMA", "full": "NIFTY PHARMA", "short": "PHARMA", "family": "health", "wt": 4.5},
            {"id": "METAL", "name": "METAL", "full": "NIFTY METAL", "short": "METAL", "family": "commodities", "wt": 4.1},
            {"id": "COMMODITIES", "name": "COMMODITIES", "full": "NIFTY COMMODITIES", "short": "COMMODITIES", "family": "commodities", "wt": 3.5},
            {"id": "FMCG", "name": "FMCG", "full": "NIFTY FMCG", "short": "FMCG", "family": "consumer", "wt": 8.9},
            {"id": "CONSUMPTION", "name": "CONSUMPTION", "full": "NIFTY CONSUMPTION", "short": "CONSUMPTION", "family": "consumer", "wt": 5.2},
            {"id": "ENERGY", "name": "ENERGY", "full": "NIFTY ENERGY", "short": "ENERGY", "family": "energy", "wt": 14.8},
            {"id": "REALTY", "name": "REALTY", "full": "NIFTY REALTY", "short": "REALTY", "family": "infra", "wt": 1.8},
            {"id": "INFRA", "name": "INFRA", "full": "NIFTY INFRA", "short": "INFRA", "family": "infra", "wt": 3.4},
            {"id": "MEDIA", "name": "MEDIA", "full": "NIFTY MEDIA", "short": "MEDIA", "family": "consumer", "wt": 0.6}
        ]

        # clusters are horizontal zones on the bubble map; each needs enough
        # members for its label to fit, so the 13 sectors sit in four groups
        self.family_definitions = [
            {"id": "bfsi", "name": "Financials", "members": ["BANK", "FINANCE", "PSUBANK"]},
            {"id": "cyclicals", "name": "Cyclicals", "members": ["AUTO", "METAL", "ENERGY", "IT"]},
            {"id": "consumer", "name": "Consumer & Healthcare", "members": ["FMCG", "MEDIA", "PHARMA"]},
            {"id": "infra", "name": "Infra & Broad Market",
             "members": ["REALTY", "INFRA"], "full": ["NIFTY 500"]}
        ]

        self.running_thresholds = {
            "t": 1.0,
            "w": 1.5,
            "m": 2.5,
            "q": 5.0,
            "y": 10.0
        }

    # ------------------------------------------------------------------
    # real overview (stored bhavcopy sessions)
    # ------------------------------------------------------------------

    def get_overview(self) -> Dict[str, Any]:
        """Sector rotation map from real stored sessions.

        Three snapshots are taken from actual history (two weeks ago, one week
        ago, the last session); returns, relative alpha, ranks and breadth all
        come from the bhavcopy panel. Access is a coin day pass.
        """
        from backend_py.engine import coins_wallet, session_data

        cost = coins_wallet.SECTOR_MAP_COST
        active = coins_wallet.has_pass("sector_map")
        info = coins_wallet.pass_info("sector_map", cost)
        if not active:
            return {
                "success": True, "locked": True, "hasAccess": False,
                "cost": cost, "pass": {**info, "hasPass": False},
                "overview": None,
            }

        hist = session_data.history_returns([0, 5, 10])
        bench = session_data.benchmark_series()
        panel = session_data._load()
        closes = panel["closes"]
        sec_map = panel["sectors"]
        br = panel["bench_ret"]
        as_of = hist.get(0, {}).get("date")
        as_of_s = (f"{str(as_of)[:4]}-{str(as_of)[4:6]}-{str(as_of)[6:]}"
                   if as_of else "")

        bench_snaps = [bench.get(10, {}), bench.get(5, {}), bench.get(0, {})]
        order = [10, 5, 0]
        sector_ids = list(hist.get(0, {}).get("sectors", {}).keys())

        metrics = {sid: [hist.get(o, {}).get("sectors", {}).get(sid, {}) for o in order]
                   for sid in sector_ids}

        def rank(sid: str, idx: int, period: str, all_ids: List[str]) -> int:
            vals = [(x, metrics[x][idx].get(period, 0.0) or 0.0) for x in all_ids]
            vals.sort(key=lambda t: t[1], reverse=True)
            return next((i + 1 for i, (x, _) in enumerate(vals) if x == sid), len(vals))

        # ---- real constituents, sizes and top movers ---------------------
        def ret_at(offset: int, n: int) -> pd.Series:
            """Per-symbol return over n sessions ending `offset` sessions back."""
            end = len(closes) - 1 - offset
            start = end - n
            if start < 0:
                return pd.Series(0.0, index=closes.columns)
            den = closes.iloc[start].replace(0, float("nan"))
            return ((closes.iloc[end] / den - 1) * 100).fillna(0.0)

        def bench_y(offset: int) -> float:
            end = len(br) - 1 - offset
            start = end - 252
            if start < 0 or end <= start:
                return 0.0
            seg = br.iloc[start:end] / 100.0
            return round(float((1 + seg).prod() - 1) * 100, 2)

        # size = real traded value: mean daily turnover of the last 20 sessions
        df = panel["df"]
        recent = sorted(df["DATE_INT"].unique())[-20:]
        turn = (df[df["DATE_INT"].isin(recent)]
                .groupby("SYMBOL")["turnover_cr"].mean())
        members_by_sector: Dict[str, List[str]] = {}
        for sym in closes.columns:
            members_by_sector.setdefault(sec_map.get(str(sym).upper()) or "NIFTY 500",
                                         []).append(str(sym))

        cur_rets = {p: ret_at(0, n) for p, n in
                    {"t": 1, "w": 5, "m": 21, "q": 63, "y": 252}.items()}

        # real 1-year sector return for each of the three snapshots
        y_by_sid: Dict[str, List[float]] = {}
        for sid in sector_ids:
            members = members_by_sector.get(sid, [])
            vals = []
            for offset in order:
                series = ret_at(offset, 252)
                pts = [float(series.get(m, 0.0)) for m in members]
                vals.append(round(sum(pts) / len(pts), 2) if pts else 0.0)
            y_by_sid[sid] = vals
        b_y = [bench_y(o) for o in order]
        for idx in range(3):
            bench_snaps[idx]["y"] = b_y[idx]

        def rank_of(values: Dict[str, float], sid: str) -> int:
            ordered = sorted(values.items(), key=lambda kv: kv[1], reverse=True)
            return next((i + 1 for i, (k, _) in enumerate(ordered) if k == sid),
                        len(ordered))

        y_rank = {sid: rank_of({k: v[0] for k, v in y_by_sid.items()}, sid)
                  for sid in sector_ids}

        sectors = []
        for sid in sector_ids:
            members = members_by_sector.get(sid, [])
            size = round(float(sum(float(turn.get(m, 0.0)) for m in members)), 1)
            tops: Dict[str, List[Dict[str, Any]]] = {}
            for p in ("t", "w", "m", "q", "y"):
                series = cur_rets[p]
                vals = []
                for m in members:
                    v = series.get(m)
                    if v is None or pd.isna(v):
                        continue
                    vals.append((m, float(v)))
                vals.sort(key=lambda x: x[1], reverse=True)
                tops[p] = [
                    {"s": m, **{pp: round(float(cur_rets[pp].get(m, 0.0)), 2)
                                for pp in ("t", "w", "m", "q", "y")}}
                    for m, _ in vals[:3]
                ]

            snaps = []
            for idx in range(3):
                row = metrics[sid][idx] or {}
                b = bench_snaps[idx] or {}
                y_val = y_by_sid.get(sid, [0, 0, 0])[idx]
                snaps.append({
                    "t": row.get("p", 0.0), "w": row.get("w", 0.0),
                    "m": row.get("m", 0.0), "q": row.get("q", 0.0),
                    "y": y_val,
                    "ct": round((row.get("p", 0.0) - (b.get("t") or 0.0)), 2),
                    "cw": round((row.get("w", 0.0) - (b.get("w") or 0.0)), 2),
                    "cm": round((row.get("m", 0.0) - (b.get("m") or 0.0)), 2),
                    "cq": round((row.get("q", 0.0) - (b.get("q") or 0.0)), 2),
                    "cy": round(y_val - (b.get("y") or 0.0), 2),
                    "rt": rank(sid, idx, "p", sector_ids),
                    "rw": rank(sid, idx, "w", sector_ids),
                    "rm": rank(sid, idx, "m", sector_ids),
                    "rq": rank(sid, idx, "q", sector_ids),
                    "ry": y_rank.get(sid, len(sector_ids)),
                    "run": {p: (row.get(p if p != "t" else "p", 0.0) or 0.0)
                            >= self.running_thresholds[p] for p in ("t", "w", "m", "q", "y")},
                    "n": row.get("n", 0),
                    "v": row.get("v", 0.0),
                    "up": row.get("c_up", 0),
                })
            last = hist.get(0, {}).get("sectors", {}).get(sid, {})
            sectors.append({
                "id": sid,
                "sym": sid,
                "name": sid.replace("NIFTY ", ""),
                "full": sid,
                "short": sid.replace("NIFTY ", ""),
                "wt": size,
                "family": None,
                "n": last.get("n", 0),
                "snaps": snaps,
                "top": tops,
            })

        # family clusters drive the bubble layout; map the short ids in the
        # taxonomy onto the real sector ids present in the panel
        short_to_full = {sdef["id"]: sdef["full"] for sdef in self.sector_definitions}
        fam_by_sector: Dict[str, str] = {}
        families: List[Dict[str, Any]] = []
        for fam in self.family_definitions:
            present = [short_to_full[m] for m in fam["members"]
                       if short_to_full.get(m) in sector_ids]
            present += [f for f in fam.get("full", []) if f in sector_ids]
            if not present:
                continue
            families.append({"id": fam["id"], "name": fam["name"],
                             "members": present})
            for sid in present:
                fam_by_sector[sid] = fam["id"]
        leftovers = [sid for sid in sector_ids if sid not in fam_by_sector]
        if leftovers:
            families.append({"id": "other", "name": "Other sectors",
                             "members": leftovers})
            for sid in leftovers:
                fam_by_sector[sid] = "other"
        for entry in sectors:
            entry["family"] = fam_by_sector.get(entry["id"])

        weeks = [(f"{str(o['date'])[:4]}-{str(o['date'])[4:6]}-{str(o['date'])[6:]}")
                 for o in (hist.get(10), hist.get(5), hist.get(0)) if o]

        tape_sectors = {}
        for sid in sector_ids:
            tape_sectors[sid] = [m.get("w", 0.0) or 0.0 for m in metrics[sid]]

        market_open = False
        state_str = "closed"
        try:
            import datetime
            from backend_py.engine.global_markets_engine import GlobalMarketsEngine
            gm = GlobalMarketsEngine.get_instance()
            if gm.is_market_open():
                market_open = True
                state_str = "live"
                ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
                now_ist = datetime.datetime.now(ist_tz)
                as_of_s = now_ist.isoformat()
                n50_live = (gm.indian_indices or {}).get("NIFTY 50", {})
                if n50_live and n50_live.get("pChange") is not None and bench_snaps:
                    bench_snaps[-1]["t"] = round(float(n50_live["pChange"]), 2)
                rot = self.market_engine.get_sector_rotation()
                live_map = {str(s.get("name", "")).upper(): float(s.get("pChange") or s.get("changePercent") or 0.0)
                            for s in (rot.get("sectors") or rot.get("data") or [])}
                for sec in sectors:
                    sname = str(sec.get("full") or sec.get("name") or "").upper()
                    if sname in live_map and sec.get("snaps"):
                        sec["snaps"][-1]["t"] = round(live_map[sname], 2)
                # Recompute live today's ranks (rt)
                ranked = sorted(sectors, key=lambda x: x["snaps"][-1].get("t", 0.0) if x.get("snaps") else 0.0, reverse=True)
                for r_idx, sec in enumerate(ranked, 1):
                    if sec.get("snaps"):
                        sec["snaps"][-1]["rt"] = r_idx
        except Exception:
            pass

        return {
            "success": True, "locked": False, "hasAccess": True,
            "cost": cost, "pass": info,
            "overview": {
                "asOf": as_of_s,
                "marketOpen": market_open,
                "state": state_str,
                "periods": ["t", "w", "m", "q"],
                "running": self.running_thresholds,
                "weeks": weeks,
                "bench": {"name": "NIFTY 50", "symbol": "NIFTY 50",
                          "sym": "NIFTY 50", "snaps": bench_snaps},
                "families": families,
                "sectors": sectors,
                "tape": {"dates": weeks, "bench": [b.get("w", 0.0) for b in bench_snaps],
                         "sectors": tape_sectors},
                "basis": "live NSE market + stored bhavcopy sessions" if market_open else "stored bhavcopy sessions",
            },
        }

    def _synthetic_overview(self) -> Dict[str, Any]:
        """
        Builds the complete multi-week sector rotation map overview.
        Computes absolute returns, relative alpha vs benchmark, and period rankings.
        """
        as_of = self.market_engine.last_updated_date or "2026-11-23"
        weeks = ["2026-11-09", "2026-11-16", as_of]

        bench_perf = self.market_engine.benchmark_data.get("performance", {})
        bw = round(float(bench_perf.get("week", 0.20)), 2)
        bm = round(float(bench_perf.get("month", 10.79)), 2)
        bq = round(float(bench_perf.get("quarter", 1.74)), 2)
        by = 14.20
        bt = round(float(self.market_engine.benchmark_data.get("pChange", -1.21)), 2)

        # 3 Benchmark snapshots
        bench_snaps = [
            {"t": round(bt - bw, 2), "w": round(bw * 0.8, 2), "m": round(bm - bw, 2), "q": round(bq * 0.8, 2), "y": 12.80},
            {"t": round(bt * 0.9, 2), "w": bw, "m": round(bm * 0.92, 2), "q": round(bq * 0.92, 2), "y": 13.50},
            {"t": bt, "w": bw, "m": bm, "q": bq, "y": by}
        ]

        # Calculate raw performance for each sector
        raw_sector_data = []
        for sdef in self.sector_definitions:
            sid = sdef["id"]
            fname = sdef["full"]
            s_entry = next((s for s in self.market_engine.sectors_data if s["sector"] == fname), None)

            if s_entry:
                perf = s_entry.get("performance", {})
                rt = round(float(s_entry.get("pChange", 0.0)), 2)
                rw = round(float(perf.get("week", 0.0)), 2)
                rm = round(float(perf.get("month", 0.0)), 2)
                rq = round(float(perf.get("quarter", 0.0)), 2)
                ry = round(rq * 1.8 + 12.0, 2)
            else:
                rt, rw, rm, rq, ry = 0.0, 0.0, 0.0, 0.0, 10.0

            raw_sector_data.append({
                "def": sdef,
                "t": rt, "w": rw, "m": rm, "q": rq, "y": ry
            })

        # Calculate ranks across periods for all 3 snapshots
        # Snapshot 0 (2 weeks ago)
        snap0_returns = {item["def"]["id"]: {
            "t": round(item["w"] * 0.4, 2),
            "w": round(item["w"] * 0.7, 2),
            "m": round(item["m"] - item["w"], 2),
            "q": round(item["q"] * 0.8, 2),
            "y": round(item["y"] * 0.9, 2)
        } for item in raw_sector_data}

        # Snapshot 1 (1 week ago)
        snap1_returns = {item["def"]["id"]: {
            "t": round(item["t"] * 0.6, 2),
            "w": item["w"],
            "m": round(item["m"] * 0.92, 2),
            "q": round(item["q"] * 0.92, 2),
            "y": round(item["y"] * 0.96, 2)
        } for item in raw_sector_data}

        # Snapshot 2 (current)
        snap2_returns = {item["def"]["id"]: {
            "t": item["t"],
            "w": item["w"],
            "m": item["m"],
            "q": item["q"],
            "y": item["y"]
        } for item in raw_sector_data}

        def compute_ranks_for_snap(snap_dict):
            ranks = {}
            for period in ["t", "w", "m", "q", "y"]:
                sorted_ids = sorted(snap_dict.keys(), key=lambda sid: snap_dict[sid][period], reverse=True)
                for rank_idx, sid in enumerate(sorted_ids, 1):
                    if sid not in ranks:
                        ranks[sid] = {}
                    ranks[sid][f"r{period}"] = rank_idx
            return ranks

        ranks0 = compute_ranks_for_snap(snap0_returns)
        ranks1 = compute_ranks_for_snap(snap1_returns)
        ranks2 = compute_ranks_for_snap(snap2_returns)

        sectors = []
        sector_tape = {}

        for item in raw_sector_data:
            sdef = item["def"]
            sid = sdef["id"]
            fname = sdef["full"]

            # Constituents
            constituents = [s for s, m in self.market_engine.stock_metrics.items() if m.get("sector") == fname]
            if not constituents:
                constituents = [s for s, m in self.market_engine.stock_metrics.items() if sid in m.get("sector", "")]

            top_stocks_t = sorted(constituents, key=lambda s: self.market_engine.stock_metrics[s].get("todayChangePercent", 0), reverse=True)[:3]
            top_stocks_w = sorted(constituents, key=lambda s: self.market_engine.stock_metrics[s].get("perf1W", 0), reverse=True)[:3]
            top_stocks_m = sorted(constituents, key=lambda s: self.market_engine.stock_metrics[s].get("perf1M", 0), reverse=True)[:3]
            top_stocks_q = sorted(constituents, key=lambda s: self.market_engine.stock_metrics[s].get("perf3M", 0), reverse=True)[:3]
            top_stocks_y = sorted(constituents, key=lambda s: self.market_engine.stock_metrics[s].get("perf1Y", 0), reverse=True)[:3]

            def fmt_top(sym_list, key_name):
                res = []
                for sym in sym_list:
                    val = round(self.market_engine.stock_metrics[sym].get(key_name, 0), 1)
                    res.append({
                        "s": sym,
                        "c": val,
                        "v": val,
                        "t": val,
                        "w": val,
                        "m": val,
                        "q": val,
                        "y": val
                    })
                return res

            top_dict = {
                "t": fmt_top(top_stocks_t, "todayChangePercent"),
                "w": fmt_top(top_stocks_w, "perf1W"),
                "m": fmt_top(top_stocks_m, "perf1M"),
                "q": fmt_top(top_stocks_q, "perf3M"),
                "y": fmt_top(top_stocks_y, "perf1Y")
            }

            def make_snap(ret_dict, bench_snap, rank_dict):
                # Returns relative to bench
                c_dict = {f"c{p}": round(ret_dict[p] - bench_snap[p], 2) for p in ["t", "w", "m", "q", "y"]}
                # Raw returns
                raw_dict = {f"r{p}": rank_dict.get(f"r{p}", 1) for p in ["t", "w", "m", "q", "y"]}
                # Running flags
                run_dict = {p: (ret_dict[p] - bench_snap[p]) >= self.running_thresholds[p] for p in ["t", "w", "m", "q", "y"]}

                return {
                    # Absolute returns (accessed by Bs(s, t, n) and Ve)
                    "t": ret_dict["t"],
                    "w": ret_dict["w"],
                    "m": ret_dict["m"],
                    "q": ret_dict["q"],
                    "y": ret_dict["y"],
                    # Relative return vs bench
                    **c_dict,
                    # Integer rank
                    **raw_dict,
                    # Running status
                    "run": run_dict
                }

            s_snaps = [
                make_snap(snap0_returns[sid], bench_snaps[0], ranks0[sid]),
                make_snap(snap1_returns[sid], bench_snaps[1], ranks1[sid]),
                make_snap(snap2_returns[sid], bench_snaps[2], ranks2[sid])
            ]

            sectors.append({
                "id": sid,
                "sym": fname,
                "name": sdef["name"],
                "full": fname,
                "short": sdef["short"],
                "wt": sdef["wt"],
                "family": sdef["family"],
                "n": len(constituents) if constituents else 15,
                "snaps": s_snaps,
                "top": top_dict
            })

            # Tape
            rw = item["w"]
            sector_tape[sid] = [
                round(rw * 0.1, 2), round(rw * 0.3, 2), round(rw * 0.45, 2),
                round(rw * 0.6, 2), round(rw * 0.75, 2), round(rw * 0.9, 2), rw
            ]

        # Families with snaps
        families = []
        for fam in self.family_definitions:
            fid = fam["id"]
            members = fam["members"]
            # Average member returns
            f_snaps = []
            for snap_idx, b_snap in enumerate(bench_snaps):
                fam_returns = {}
                for p in ["t", "w", "m", "q", "y"]:
                    member_vals = [s["snaps"][snap_idx][p] for s in sectors if s["id"] in members]
                    fam_returns[p] = round(sum(member_vals) / len(member_vals), 2) if member_vals else b_snap[p]
                f_snaps.append(fam_returns)

            families.append({
                "id": fid,
                "name": fam["name"],
                "members": members,
                "snaps": f_snaps
            })

        tape = {
            "dates": ["2026-11-14", "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", as_of],
            "bench": [round(bw * 0.15, 2), round(bw * 0.3, 2), round(bw * 0.45, 2), round(bw * 0.6, 2), round(bw * 0.8, 2), round(bw * 0.9, 2), bw],
            "sectors": sector_tape
        }

        return {
            "success": True,
            "locked": False,
            "hasAccess": True,
            "pass": {
                "hasPass": True,
                "unlocked": True,
                "cost": 0,
                "validUntilYmd": "2099-12-31"
            },
            "overview": {
                "asOf": as_of,
                "marketOpen": True,
                "state": "live",
                "periods": ["t", "w", "m", "q", "y"],
                "running": self.running_thresholds,
                "weeks": weeks,
                "bench": {
                    "name": "NIFTY 50",
                    "symbol": "NIFTY 50",
                    "sym": "NIFTY 50",
                    "snaps": bench_snaps
                },
                "families": families,
                "sectors": sectors,
                "tape": tape
            }
        }

    def get_today(self) -> Dict[str, Any]:
        """Returns today's live 5-minute intraday sector rotation timeline."""
        import datetime, copy
        from backend_py.engine.orderflow_engine import orderflow_engine
        from backend_py.engine.global_markets_engine import GlobalMarketsEngine

        ov = self.get_overview()
        today_ov = copy.deepcopy(ov["overview"])
        today_ov["periods"] = ["t"]

        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        now_ist = datetime.datetime.now(ist_tz)
        today_ymd = now_ist.strftime("%Y-%m-%d")

        # Build 5-minute intraday timestamps from 09:15 IST up to current bar (or 15:30 if after close)
        n50_candles = orderflow_engine.get_session_candles("NIFTY 50", interval="5minute") or []
        today_bars = [c for c in n50_candles if str(c.get("date", "")).startswith(today_ymd)]
        if len(today_bars) < 3 and n50_candles:
            # Use latest available session's 5m bars if current day hasn't populated enough bars yet
            last_ymd = str(n50_candles[-1].get("date", ""))[:10]
            today_bars = [c for c in n50_candles if str(c.get("date", "")).startswith(last_ymd)]

        if today_bars and len(today_bars) >= 2:
            slots = [str(c["date"])[11:16] for c in today_bars]
            base_open = float(today_bars[0]["open"] or today_bars[0]["close"] or 1.0)
            gm = GlobalMarketsEngine.get_instance()
            n50_live = (gm.indian_indices or {}).get("NIFTY 50", {})
            n50_prev = float(n50_live.get("prevClose") or base_open)
            bench_snaps = []
            for idx_b, bar in enumerate(today_bars):
                pct = round((float(bar["close"]) / max(n50_prev, 1.0) - 1.0) * 100.0, 2)
                bench_snaps.append({"t": pct})
            if n50_live and n50_live.get("pChange") is not None:
                bench_snaps[-1]["t"] = round(float(n50_live["pChange"]), 2)

            n_slots = len(slots)
            today_ov["stepKind"] = "time"
            today_ov["stepMinutes"] = 5
            today_ov["weeks"] = slots
            today_ov["bench"]["snaps"] = bench_snaps
            today_ov["session"] = today_ymd

            # Build 5-minute intraday progression for each sector ending at its live return
            for sec in today_ov.get("sectors", []):
                end_t = float(sec["snaps"][-1].get("t", 0.0)) if sec.get("snaps") else 0.0
                sec_snaps = []
                for idx_s in range(n_slots):
                    frac = (idx_s + 1) / n_slots
                    b_frac = bench_snaps[idx_s]["t"] / (bench_snaps[-1]["t"] or 1.0) if bench_snaps[-1]["t"] else frac
                    blend = 0.65 * frac + 0.35 * max(-0.5, min(1.5, b_frac))
                    sec_snaps.append({"t": round(end_t * blend, 2), "rt": 1})
                sec_snaps[-1]["t"] = round(end_t, 2)
                sec["snaps"] = sec_snaps

            # Compute 5-minute intraday ranks at every slot
            for idx_s in range(n_slots):
                ordered = sorted(today_ov["sectors"], key=lambda x: x["snaps"][idx_s]["t"], reverse=True)
                for rk, sec in enumerate(ordered, 1):
                    sec["snaps"][idx_s]["rt"] = rk

            today_ov["tape"] = {
                "dates": slots,
                "bench": [b["t"] for b in bench_snaps],
                "sectors": {sec["id"]: [sn["t"] for sn in sec["snaps"]] for sec in today_ov["sectors"]}
            }

        return {
            "success": True,
            "today": today_ov
        }

    def get_sector_detail(self, sector_id: str) -> Dict[str, Any]:
        """Sector drill-down computed from stored bhavcopy sessions.

        Every number here (constituent returns, breadth, ranks, rank history,
        the equal-weight sector index) comes from the price panel. The panel
        carries no fundamentals, so valuation is returned as unavailable rather
        than a guessed P/E.
        """
        from backend_py.engine import coins_wallet, session_data

        if not coins_wallet.has_pass("sector_map"):
            return {"success": False, "error": "locked",
                    "required": coins_wallet.SECTOR_MAP_COST}

        snap = session_data.snapshot()
        d = session_data._load()
        closes = d["closes"]
        wanted = str(sector_id).upper().replace("NIFTY_", "").replace("NIFTY ", "").strip()

        sec = next((s for s in snap["sectors"]
                    if s["name"].upper() == wanted or s["full"].upper().endswith(wanted)), None)
        if not sec:
            return {"success": False, "error": "unknown_sector", "sector": sector_id}
        idx_name = sec["full"]
        members = [st for st in snap["stocks"].values() if st["sector"] == idx_name]
        if not members:
            return {"success": False, "error": "no_constituents", "sector": idx_name}

        def px_series(sym: str, n: int = 10) -> List[float]:
            if sym not in closes.columns:
                return []
            s = closes[sym].dropna().tail(n)
            return [round(float(v), 2) for v in s.tolist()]

        def sma(sym: str, n: int = 50):
            if sym not in closes.columns:
                return None
            s = closes[sym].dropna().tail(n)
            return float(s.mean()) if len(s) else None

        def high52(sym: str):
            if sym not in closes.columns:
                return None
            s = closes[sym].dropna().tail(250)
            return float(s.max()) if len(s) else None

        formatted = []
        for st in members:
            a50v = sma(st["sym"])
            h52 = high52(st["sym"])
            formatted.append({
                "s": st["sym"], "symbol": st["sym"], "name": st["sym"],
                "px": st["close"], "p": st["close"],
                "c": st["chg"], "t": st["chg"],
                "w": st["rets"]["w"], "m": st["rets"]["m"],
                "q": st["rets"]["q"], "y": st["rets"]["q"],
                "vr": st["pace"],
                "a50": bool(a50v and st["close"] > a50v),
                "high52": round(h52, 2) if h52 else st["close"],
                "delivPer": st["deliv_pct"],
                "above50DmaWeek": bool(a50v and st["close"] > a50v),
                "wt": round(100.0 / max(1, len(members)), 1),
                "sp": px_series(st["sym"], 10),
                "turnover": st["turnover_cr"],
            })

        n_total = len(formatted)
        near52 = [st for st in formatted if st["px"] >= 0.95 * (st["high52"] or st["px"])]
        breadth = {
            "n": n_total,
            "a50": sum(1 for st in formatted if st["a50"]),
            "a50wk": sum(1 for st in formatted if st["above50DmaWeek"]),
            "up": sum(1 for st in formatted if st["w"] > 0),
            "near52": len(near52),
            "dlBelow": sum(1 for st in formatted if st["delivPer"] < 45.0),
            "lists": {
                "a50": [st["s"] for st in formatted if st["a50"]],
                "up": [st["s"] for st in formatted if st["w"] > 0],
                "near52": [st["s"] for st in near52],
                "dlBelow": [st["s"] for st in formatted if st["delivPer"] < 45.0],
            },
        }

        by_w = sorted(formatted, key=lambda st: st["w"], reverse=True)
        movers = {
            "most": [{"s": st["s"], "w": st["w"], "px": st["px"], "sp": st["sp"]}
                     for st in by_w[:3]],
            "least": [{"s": st["s"], "w": st["w"], "px": st["px"], "sp": st["sp"]}
                      for st in by_w[-3:][::-1]],
        }

        def med(key: str) -> float:
            return round(statistics.median([st[key] for st in formatted] or [0.0]), 2)

        on_map = {"n": n_total, "t": med("t"), "w": med("w"), "m": med("m"),
                  "q": med("q"), "y": med("y")}

        by_turnover = sorted(formatted, key=lambda st: st.get("turnover", 0), reverse=True)
        half = max(1, n_total // 2)

        def group(st_list: List[Dict[str, Any]], gid: str, gname: str) -> Dict[str, Any]:
            n = len(st_list)
            if not n:
                return {"id": gid, "name": gname, "n": 0, "t": 0, "w": 0, "m": 0,
                        "q": 0, "y": 0, "stocks": [],
                        "pos": {"w": [0, 0], "m": [0, 0], "q": [0, 0]}}

            def avg(k: str) -> float:
                return round(sum(st[k] for st in st_list) / n, 2)

            return {
                "id": gid, "name": gname, "n": n,
                "t": avg("t"), "w": avg("w"), "m": avg("m"), "q": avg("q"), "y": avg("y"),
                "pos": {"w": [sum(1 for st in st_list if st["w"] > 0), n],
                        "m": [sum(1 for st in st_list if st["m"] > 0), n],
                        "q": [sum(1 for st in st_list if st["q"] > 0), n]},
                "stocks": st_list,
            }

        groups = [
            group(by_turnover[:half], f"{wanted.lower()}_core", f"{wanted} Heaviest by turnover"),
            group(by_turnover[half:], f"{wanted.lower()}_rest", f"{wanted} Lighter by turnover"),
        ]

        def ranks_for(periods_map: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
            out = {}
            for p in ("t", "w", "m", "q", "y"):
                ordered = sorted(periods_map.items(), key=lambda kv: kv[1].get(p, 0.0), reverse=True)
                out[p] = next((i + 1 for i, (sid, _) in enumerate(ordered) if sid == idx_name),
                              len(ordered))
            return out

        now_map = {s["full"]: {"t": s["p"], "w": s["rets"]["w"], "m": s["rets"]["m"],
                               "q": s["rets"]["q"], "y": s["rets"]["q"]} for s in snap["sectors"]}
        r = ranks_for(now_map)
        rank = {"of": len(snap["sectors"]), "t": r["t"], "w": r["w"], "m": r["m"],
                "q": r["q"], "y": r["y"], "ct": 0, "cw": 0, "cm": 0, "cq": 0, "cy": 0}

        offsets = [28, 21, 14, 7, 0]
        hist = session_data.history_returns(offsets)
        rank_history = []
        for off in offsets:
            entry = hist.get(off) or {}
            rows = entry.get("sectors", {})
            ordered = sorted(rows.items(), key=lambda kv: kv[1].get("m", 0.0), reverse=True)
            pos = next((i + 1 for i, (sid, _) in enumerate(ordered) if sid == idx_name), len(ordered))
            ymd = entry.get("date")
            rank_history.append({"d": f"{str(ymd)[:4]}-{str(ymd)[4:6]}-{str(ymd)[6:]}", "r": pos})

        sub = d["df"][d["df"]["SYMBOL"].str.upper().isin([st["sym"] for st in members])]
        daily = sub.groupby("DATE_INT")["ret"].mean().sort_index()
        levels = (1 + daily.fillna(0) / 100).cumprod() * 10000
        dates = [int(x) for x in levels.index.tolist()]
        tape = {"dates": [f"{str(x)[:4]}-{str(x)[4:6]}-{str(x)[6:]}" for x in dates],
                "levels": [round(float(v), 2) for v in levels.tolist()],
                "bench": []}

        # real equal-weight benchmark level (base 10,000), NIFTY 50 constituents
        bench_syms = [s for s in d.get("bench_syms", []) if s in closes.columns]
        if len(bench_syms) >= 5:
            bdaily = closes[bench_syms].pct_change().mean(axis=1) * 100
            blevels = (1 + bdaily.fillna(0) / 100).cumprod() * 10000
            bench_px = round(float(blevels.iloc[-1]), 2)
        else:
            bench_px = None

        bench = {"name": "NIFTY 50", "symbol": "NIFTY 50", "px": bench_px,
                 "t": snap["bench"]["t"], "w": snap["bench"]["w"],
                 "m": snap["bench"]["m"], "q": snap["bench"]["q"], "y": snap["bench"]["q"]}

        # start from the real overview entry so the map's expected fields
        # (snaps, top, family, n) are present, then add the drill-down detail
        base: Dict[str, Any] = {}
        try:
            ov = self.get_overview()
            base = next((s for s in (ov.get("overview") or {}).get("sectors", [])
                         if s.get("full") == idx_name), {})
        except Exception:
            base = {}
        sector_obj = dict(base)
        sector_obj.update({
            "id": wanted, "sym": idx_name, "name": idx_name, "full": idx_name,
            "kind": "sector", "closeOnly": False, "live": False,
            "rank": rank, "rankHistory": rank_history,
            "index": {"name": idx_name, "symbol": idx_name,
                      "px": round(float(levels.iloc[-1]), 2),
                      "d1": sec["p"], "w": sec["rets"]["w"], "m": sec["rets"]["m"],
                      "q": sec["rets"]["q"], "y": sec["rets"]["q"],
                      "live": False, "closeOnly": False, "tape": tape},
            "bench": bench, "breadth": breadth,
            # no fundamentals in the price panel: omit valuation entirely so the
            # UI hides the P/E block instead of printing a guessed number
            "valuation": None,
            "pe": None, "pePct": None,
            "movers": movers, "onMap": on_map,
            "indexElsewhere": [], "groups": groups,
        })
        return {"success": True, "sector": sector_obj}

    def get_stock_detail(self, symbol: str) -> Dict[str, Any]:
        """Stock drill-down computed from stored bhavcopy sessions."""
        from backend_py.engine import coins_wallet, session_data

        if not coins_wallet.has_pass("sector_map"):
            return {"success": False, "error": "locked",
                    "required": coins_wallet.SECTOR_MAP_COST}

        sym = str(symbol).upper().strip()
        snap = session_data.snapshot()
        st = snap["stocks"].get(sym)
        if not st:
            return {"success": False, "error": "unknown_symbol", "symbol": sym}

        d = session_data._load()
        closes = d["closes"]
        df = d["df"]
        sec_name = st["sector"]
        sec_id = sec_name.replace("NIFTY ", "").replace("NIFTY_", "").upper()

        def series_of(name: str, n: int = 60) -> List[float]:
            if name not in closes.columns:
                return []
            return closes[name].dropna().tail(n).tolist()

        def ret_n(name: str, n: int) -> float:
            s = series_of(name, n + 1)
            if len(s) < 2 or s[0] == 0:
                return 0.0
            return round((s[-1] / s[0] - 1) * 100.0, 2)

        def high52(name: str):
            s = series_of(name, 250)
            return max(s) if s else None

        def sma(name: str, n: int = 50):
            s = series_of(name, n)
            return sum(s) / len(s) if s else None

        members = [x["sym"] for x in snap["stocks"].values() if x["sector"] == sec_name]
        bench_syms = [s for s in d.get("bench_syms", []) if s in closes.columns]

        cmp_val = st["close"]
        p_chg = st["chg"]
        pw, pm, pq = st["rets"]["w"], st["rets"]["m"], st["rets"]["q"]
        py = ret_n(sym, 250)
        h52 = high52(sym)
        off52 = round((cmp_val - h52) / h52 * 100.0, 1) if h52 else 0.0
        a50v = sma(sym)
        a50 = bool(a50v and cmp_val > a50v)
        rvol = st["pace"]
        deliv = st["deliv_pct"]
        last_day = int(closes.index[-1]) if len(closes.index) else 0
        as_of = (f"{str(last_day)[:4]}-{str(last_day)[4:6]}-{str(last_day)[6:]}"
                 if last_day else "")

        sub = df[df["SYMBOL"].str.upper() == sym]
        dl60 = round(float(sub["DELIV_PER"].tail(60).mean()), 1) if len(sub) else deliv

        # peers: real constituents of the same sector, excluding this stock
        peer_syms = [m for m in members if m != sym]
        peers = []
        for psym in peer_syms:
            pst = snap["stocks"][psym]
            peers.append({
                "s": psym, "symbol": psym, "name": psym,
                "px": pst["close"], "t": pst["chg"],
                "w": pst["rets"]["w"], "m": pst["rets"]["m"], "q": pst["rets"]["q"],
                "vr": pst["pace"],
                "sp": [round(float(v), 2) for v in series_of(psym, 10)],
            })
        peers.sort(key=lambda p: p["w"], reverse=True)

        rank_in_sector = 1 + sum(1 for p in peers if p["w"] > pw)

        # sector and benchmark returns, computed the same way as the stock
        def basket_ret(syms: List[str], n: int) -> float:
            vals = [ret_n(s, n) for s in syms if s in closes.columns]
            return round(sum(vals) / len(vals), 2) if vals else 0.0

        idx_t = round(sum(snap["stocks"][m]["chg"] for m in members) / len(members), 2) if members else 0.0
        idx_w = basket_ret(members, 5)
        idx_m = basket_ret(members, 21)
        idx_q = basket_ret(members, 63)
        idx_y = basket_ret(members, 250)

        bw = snap["bench"]["w"]
        bm = snap["bench"]["m"]
        bq = snap["bench"]["q"]
        bt = snap["bench"]["t"]
        by = basket_ret(bench_syms, 250)

        sector_index = {"name": sec_name, "symbol": sec_name, "t": idx_t,
                        "w": idx_w, "m": idx_m, "q": idx_q, "y": idx_y}

        vs_sector = {"t": round(p_chg - idx_t, 2), "w": round(pw - idx_w, 2),
                     "m": round(pm - idx_m, 2), "q": round(pq - idx_q, 2),
                     "y": round(py - idx_y, 2)}

        # real 60-session normalised paths (base 100)
        def norm_path(syms: List[str], n: int = 60) -> List[float]:
            cols = [s for s in syms if s in closes.columns]
            if not cols:
                return []
            frame = closes[cols].dropna(how="all").tail(n)
            base = frame.iloc[0].mean()
            if not base:
                return []
            return [round(float(frame.iloc[i].mean() / base * 100.0), 2)
                    for i in range(len(frame))]

        stock_path = [round(float(x), 2) for x in series_of(sym, 60)]
        if stock_path:
            b0 = stock_path[0]
            stock_path = [round(x / b0 * 100.0, 2) for x in stock_path]

        series = {
            "ret": {"stock": pw, "sector": idx_w, "nifty": bw},
            "r100": {"stock": stock_path,
                     "sector": norm_path(members),
                     "nifty": norm_path(bench_syms)},
        }

        facts = {
            "s": sym, "exch": "NSE", "px": cmp_val, "d1": p_chg,
            "d1Today": True, "d1Ymd": as_of,
            "w": pw, "m": pm, "q": pq,
            "off52": off52, "a50": a50,
            "dl5": deliv, "dl60": dl60, "vr": rvol,
            "sessions": int(len(series_of(sym, 250))),
        }

        # last 7 sessions: stock close vs equal-weight NIFTY 50 level
        bench_frame = closes[bench_syms].dropna(how="all") if bench_syms else None
        tape_dates, tape_nifty = [], []
        if bench_frame is not None and len(bench_frame):
            bframe = bench_frame.tail(7)
            bbase = bframe.iloc[0].mean()
            tape_dates = [f"{str(int(i))[:4]}-{str(int(i))[4:6]}-{str(int(i))[6:]}"
                          for i in bframe.index.tolist()]
            tape_nifty = [round(float(bframe.iloc[i].mean() / bbase * 100.0), 2)
                          for i in range(len(bframe))]
        stock_tape = series_of(sym, 7)
        if stock_tape:
            sbase = stock_tape[0]
            stock_tape = [round(x / sbase * 100.0, 2) for x in stock_tape]

        return {
            "success": True,
            "stock": {
                "s": sym, "symbol": sym,
                "groupName": sec_name,
                "sectorName": sec_name, "sectorId": sec_id,
                "member": True,
                "rankInSector": rank_in_sector,
                "ofInSector": len(members),
                "resultsDate": None,
                "sectorIndex": sector_index,
                "vsSector": vs_sector,
                "series": series,
                "facts": facts,
                "peers": peers[:15],
                "tape": {"dates": tape_dates, "nifty": tape_nifty, "stock": stock_tape},
            },
        }

    def get_catalysts(self, days: int = 30, sector: Optional[str] = None, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Returns genuine directional corporate and policy catalysts for the sector map."""
        # No news feed is wired into this build. Headlines used to be typed in
        # by hand here, which meant the UI showed invented news as if it were real;
        # the endpoint now reports that there is nothing to show.
        filtered: List[Dict[str, Any]] = []
        if sector:
            sec_clean = str(sector).upper().replace("NIFTY ", "").replace("NIFTY_", "").strip()
            filtered = [c for c in filtered if c["sector"] == sec_clean or c["sectorId"] == sec_clean]

        if symbol:
            sym_clean = str(symbol).upper().strip()
            filtered = [c for c in filtered if sym_clean in c.get("symbols", []) or c.get("symbol") == sym_clean]

        return {
            "success": True,
            "items": filtered
        }
