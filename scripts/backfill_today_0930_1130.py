"""Backfill today's (2026-12-24) 09:30-11:30 qualifying sweep calls into data/strategy_live_history.json.

Marks every inserted call with data_source='BACKFILL_TODAY_0930_1130' and evaluates its
live status (OPEN / SL_HIT / TARGET_HIT) against subsequent bars from today's live_15m data.
"""

import datetime
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend_py"))
from engine.strategy_live_tracker import _angel_ref_load, _build_sweep_call, _load_fno_symbols

TODAY = "2026-12-24"
HIST_PATH = ROOT / "data" / "strategy_live_history.json"
BACKUP_PATH = ROOT / "data" / f"strategy_live_history.json.bak_bf_{TODAY}"

META = {
    "intraday_mtf_20d_sweep": "MTF 20D High Sweep",
    "intraday_15m_pdh_red_sweep": "SSRN Prior-Day Red PDH Sweep (2.0R)",
    "intraday_15m_ssrn_delta_flip_pdh": "SSRN Delta-Flip PDH Sweep (2.0R)",
    "intraday_15m_ssrn_mtf10_vwap": "SSRN MTF 10D Sweep (Below VWAP, 2.0R)",
    "intraday_15m_sweep_v5": "Liquidity Sweep V5",
    "intraday_15m_sweep_v6": "Liquidity Sweep V6 (New Filter)",
    "intraday_15m_sweep_v8": "Liquidity Sweep V8 (Confluence)",
    "intraday_15m_sweep_v9": "Liquidity Sweep V9 (3-Day High)",
}
for _lb in (3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60):
    META[f"intraday_v1_{_lb}d_sweep"] = f"V1 ({_lb}D High)"


def _delta(xs):
    bv = sum(float(v_[4]) for _, v_ in xs if float(v_[3]) >= float(v_[0]))
    sv = sum(float(v_[4]) for _, v_ in xs if float(v_[3]) < float(v_[0]))
    return (100.0 * (bv - sv) / (bv + sv)) if (bv + sv) > 0 else 0.0, int(bv), int(sv)


def main():
    ref = _angel_ref_load(TODAY).get("symbols") or {}
    fno = set(_load_fno_symbols())
    bars = json.loads((ROOT / "data" / "live_15m" / f"{TODAY}.json").read_text(encoding="utf-8"))
    m1_all = json.loads((ROOT / "data" / "live_15m" / f"{TODAY}_m1.json").read_text(encoding="utf-8"))

    # Backup before modifying
    if HIST_PATH.exists():
        shutil.copy2(HIST_PATH, BACKUP_PATH)
    hist = json.loads(HIST_PATH.read_text(encoding="utf-8")) if HIST_PATH.exists() else {"calls": []}
    existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol")) for c in hist.get("calls", [])}

    atr_map, vol_map, pred_map = {}, {}, {}
    for sym in bars:
        fp = ROOT / "data" / "ohlcv_15m" / f"{sym}.json"
        if fp.exists():
            try:
                sub = (json.loads(fp.read_text(encoding="utf-8")).get("candles") or [])[-30:]
                if len(sub) >= 15:
                    trs = [float(x[2]) - float(x[3]) for x in sub[-14:]]
                    pos_v = [float(x[5] or 0) for x in sub[-20:] if float(x[5] or 0) > 0]
                    if pos_v:
                        atr_map[sym] = float(np.mean(trs))
                        vol_map[sym] = float(np.median(pos_v))
            except Exception:
                pass
        fpa = ROOT / "data" / "ohlcv_angel" / f"{sym}.json"
        if fpa.exists():
            try:
                ca = json.loads(fpa.read_text(encoding="utf-8")).get("candles") or []
                if ca:
                    pred_map[sym] = float(ca[-1][4]) < float(ca[-1][1])
            except Exception:
                pass

    now_iso = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).isoformat()
    added = []
    for sym, rows in bars.items():
        r = ref.get(sym)
        if not r:
            continue
        pdh = float(r.get("pdh") or 0)
        h3 = float(r.get("h3_max") or pdh)
        h10 = float(r.get("h10_max") or h3)
        h20 = float(r.get("h20_max") or h3)
        v1l = r.get("v1_levels") or {}
        atr = atr_map.get(sym, 0.0)
        v20 = vol_map.get(sym, 0.0)
        if atr <= 0 or v20 <= 0 or pdh <= 0:
            continue
        is_fno = sym in fno
        req_vr = 1.5 if is_fno else 2.0
        prior_red = bool(pred_map.get(sym, False))
        m1 = m1_all.get(sym) or {}
        orb_row = rows.get("09:15")
        orb_hi = float(orb_row[1]) if (isinstance(orb_row, list) and len(orb_row) >= 5 and float(orb_row[1]) > 0) else 0.0
        pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)

        sorted_t = sorted(rows.keys())
        cpv = cv = 0.0
        for idx_t, t in enumerate(sorted_t):
            q = rows[t]
            if not (isinstance(q, list) and len(q) >= 5):
                continue
            o, h, l, c, v = [float(x) for x in q[:5]]
            cpv += ((h + l + c) / 3.0) * v
            cv += v
            vw = cpv / cv if cv > 0 else c
            if t < "09:30" or t > "11:15":
                continue
            rng = h - l
            if rng <= 0:
                continue
            hi_w = (h - max(o, c)) / rng
            vr = v / v20 if v20 > 0 else 0.0
            if vr < req_vr:
                continue
            b0 = int(t[:2]) * 60 + int(t[3:5])
            end_v = b0 + 15
            m_cur = [(int(k[:2]) * 60 + int(k[3:5]), m1[k]) for k in m1 if isinstance(m1[k], list) and len(m1[k]) >= 5 and b0 <= int(k[:2]) * 60 + int(k[3:5]) < end_v]
            m_prev = [(int(k[:2]) * 60 + int(k[3:5]), m1[k]) for k in m1 if isinstance(m1[k], list) and len(m1[k]) >= 5 and b0 - 15 <= int(k[:2]) * 60 + int(k[3:5]) < b0]
            m_last5 = [x for x in m_cur if x[0] >= end_v - 5]
            d_cur, bv, sv = _delta(m_cur)
            d_prev, _, _ = _delta(m_prev)
            d5, _, _ = _delta(m_last5)
            of_ctx = {
                "cur_delta": round(d_cur, 1), "prev_delta": round(d_prev, 1),
                "shift": round(d_cur - d_prev, 1), "prev_deltas": [],
                "buy_vol": bv, "sell_vol": sv,
                "m1_footprints": [], "m5_footprints": [{"delta_pct": round(d5, 1)}],
                "orderflow_source": "QUOTE_1M_REPLAY",
            }
            fut_ts = sorted_t[idx_t + 1:]

            def _emit_bf(sid, lvl, lvl_name, rmult=2.0, min_tgt=0.010):
                if (TODAY, sid, sym) in existing_keys:
                    return
                ep = round(c, 2)
                sl = round(h + 0.5 * atr, 2)
                rp = (sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.030) or sl <= ep:
                    return
                tgt = round(ep - max(rmult * (sl - ep), ep * min_tgt), 2)
                close_lbl = f"{end_v // 60:02d}:{end_v % 60:02d}"
                reason = (
                    f"REPLAY {META[sid]} SHORT Swept {lvl_name} {lvl:.2f} (Wick {hi_w * 100:.0f}%) | "
                    f"RVOL {vr:.1f}x | 5mD {d5:+.0f}% | 0.5 ATR SL, {rmult:.1f}R Target"
                )
                call = _build_sweep_call(sid, META[sid], TODAY, close_lbl, sym, is_fno, "SHORT", ep, sl, tgt, vr, of_ctx, reason, "BACKFILL_TODAY_0930_1130", now_iso)
                call["bar_time"] = t
                call["rvol_basis"] = "ohlcv15m_20"
                # Evaluate outcome on subsequent bars today
                status = "OPEN"
                exit_px = round(float(rows[sorted_t[-1]][3]), 2)
                exit_t = sorted_t[-1]
                for ft in fut_ts:
                    fq = rows[ft]
                    if not (isinstance(fq, list) and len(fq) >= 5):
                        continue
                    fh, fl = float(fq[1]), float(fq[2])
                    if fh >= sl:
                        status, exit_px, exit_t = "SL_HIT", sl, ft
                        break
                    if fl <= tgt:
                        status, exit_px, exit_t = "TARGET_HIT", tgt, ft
                        break
                raw_ret = (ep - exit_px) / ep
                net_ret = raw_ret - 0.0006
                call["status"] = status
                call["exit_price"] = exit_px
                call["exit_time"] = exit_t
                call["return_pct"] = round(net_ret * 100.0, 2)
                call["pnl"] = round(net_ret * 1000.0, 2)  # per ₹1,000 notional parity
                existing_keys.add((TODAY, sid, sym))
                hist.setdefault("calls", []).append(call)
                added.append(call)

            # Evaluate all active sweep strategies
            orb_ok = t >= "09:45" and orb_hi > 0 and h > orb_hi and c < orb_hi
            if hi_w >= 0.70 and d5 <= -10.0:
                if (pdh > 0 and h > pdh and c < pdh) or orb_ok:
                    _emit_bf("intraday_15m_sweep_v5", pdh if (h > pdh and c < pdh) else orb_hi, "PDH" if (h > pdh and c < pdh) else "ORB", 2.0, 0.010)
                if (pdh_fresh and h > pdh and c < pdh) or orb_ok:
                    _emit_bf("intraday_15m_sweep_v6", pdh if (pdh_fresh and h > pdh and c < pdh) else orb_hi, "PDH" if (pdh_fresh and h > pdh and c < pdh) else "ORB", 1.5, 0.008)
                if t >= "09:45" and pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008:
                    z_lo = min(pdh, orb_hi)
                    if h > z_lo and c < z_lo:
                        _emit_bf("intraday_15m_sweep_v8", z_lo, "PDH+ORB", 2.0, 0.010)
                if h3 > 0 and h > h3 and c < h3:
                    _emit_bf("intraday_15m_sweep_v9", h3, "3D-High", 2.0, 0.010)
                if prior_red and h > pdh and c < pdh:
                    _emit_bf("intraday_15m_pdh_red_sweep", pdh, "PDH-Red", 2.0, 0.010)
                for _lb in (3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60):
                    _lv = float(v1l.get(_lb) or 0)
                    if _lv > 0 and (orb_hi <= 0 or orb_hi < _lv) and h > _lv and c < _lv:
                        _emit_bf(f"intraday_v1_{_lb}d_sweep", _lv, f"{_lb}D-High", 2.0, 0.010)
            if hi_w >= 0.70 and d_prev >= 20.0 and d5 <= -15.0 and h > pdh and c < pdh:
                _emit_bf("intraday_15m_ssrn_delta_flip_pdh", pdh, "PDH-Flip", 2.0, 0.010)
            if hi_w >= 0.70 and h10 > 0 and h > h10 and c < h10 and vw > 0 and c < vw:
                _emit_bf("intraday_15m_ssrn_mtf10_vwap", h10, "10D-VWAP", 2.0, 0.010)
            if hi_w >= 0.65 and d5 <= -10.0 and h20 > 0 and h > h20 and c < h20:
                _emit_bf("intraday_mtf_20d_sweep", h20, "20D-High", 2.0, 0.010)

    HIST_PATH.write_text(json.dumps(hist, indent=2), encoding="utf-8")
    cnt = Counter(c["strategy_id"] for c in added)
    print(f"BACKFILLED {len(added)} calls (backup: {BACKUP_PATH.name}):")
    for k, v in sorted(cnt.items()):
        sub = [c for c in added if c["strategy_id"] == k]
        w = sum(1 for c in sub if c["return_pct"] > 0)
        l = sum(1 for c in sub if c["return_pct"] < 0)
        tot_r = round(sum(c["return_pct"] for c in sub), 2)
        print(f"  {k:<34}: {v:>2} calls | W/L={w}/{l} | SumNet={tot_r:+.2f}%")


if __name__ == "__main__":
    main()
