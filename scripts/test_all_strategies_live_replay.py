"""
scripts/test_all_strategies_live_replay.py
------------------------------------------
Multi-day live-data stress test & PASS/FAIL verifier for all strategies in
backend_py/engine/strategy_live_tracker.py.

Runs against real saved live snapshots in data/live_15m/*.json across multiple
sessions (without mutating data/strategy_live_history.json or sending Telegram
messages) and writes results to data/live_pipeline_stress_test.json.
"""

import datetime
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend_py.engine import strategy_live_tracker as slt

LIVE_DIR = ROOT / "data" / "live_15m"
OUT_PATH = ROOT / "data" / "live_pipeline_stress_test.json"


def _list_sessions() -> List[str]:
    days = []
    for p in sorted(LIVE_DIR.glob("202*-??-??.json")):
        if "_m1" in p.name:
            continue
        day = p.stem
        try:
            dt = datetime.date.fromisoformat(day)
            if dt.weekday() < 5 and p.stat().st_size > 300_000:
                days.append(day)
        except Exception:
            continue
    return days


def _check_static_gates() -> Dict[str, Any]:
    meta = slt._strategy_meta_map()
    tok, cid = slt._get_telegram_creds()
    tg_muted = [k for k in meta if not slt.is_strategy_tg_enabled(k)]
    no_tg_title = [k for k in meta if k not in slt._TG_TITLES]
    return {
        "active_strategies": len(meta),
        "retired_count": len(slt.RETIRED_STRATEGY_IDS),
        "retired_all_cleared": len(slt.RETIRED_STRATEGY_IDS) == 0,
        "paused": slt.is_strategies_paused(),
        "telegram_creds_present": bool(tok and cid),
        "tg_muted_count": len(tg_muted),
        "tg_muted": tg_muted,
        "no_tg_title_count": len(no_tg_title),
        "no_tg_title": no_tg_title,
        "legacy_15m_active": not (slt._LEGACY_15M_IDS <= set(slt.RETIRED_STRATEGY_IDS)),
    }


def _replay_day(day: str) -> Dict[str, Any]:
    bars_p = LIVE_DIR / f"{day}.json"
    m1_p = LIVE_DIR / f"{day}_m1.json"
    bars_all = json.loads(bars_p.read_text(encoding="utf-8"))
    m1_all = json.loads(m1_p.read_text(encoding="utf-8")) if m1_p.exists() else {}
    ref = (slt._angel_ref_load(day).get("symbols") or {})

    # Count sweep funnel on this day's live_15m bars
    bars_checked = 0
    hi_candidates = 0
    lo_candidates = 0
    hi_strict_w70_v2 = 0
    lo_strict_w70_v2 = 0
    ctx_ok = 0
    ctx_checked = 0

    with slt._LIVE_BARS_LOCK:
        slt._LIVE_BARS["date"] = day
        slt._LIVE_BARS["bars"] = bars_all
        slt._LIVE_BARS["m1"] = m1_all
        slt._LIVE_BARS["m5"] = {}

    for sym, rows in bars_all.items():
        r = ref.get(sym)
        if not r or not isinstance(rows, dict):
            continue
        pdh = float(r.get("pdh") or 0)
        pdl = float(r.get("pdl") or 0)
        h3 = float(r.get("h3_max") or pdh)
        v1l = r.get("v1_levels") or {}
        hi_lvls = [v for v in (pdh, h3, *[float(x) for x in v1l.values()]) if v > 0]
        lo_lvls = [v for v in (pdl, float(r.get("eql_30d") or 0)) if v > 0]
        meta = slt._get_local_hist_meta(sym) or {}
        v20 = float(meta.get("vol20") or 0.0)
        for lbl, q in rows.items():
            if not ("09:30" <= lbl <= "14:45"):
                continue
            if not (isinstance(q, list) and len(q) >= 5):
                continue
            o, h, l, c, v = [float(x) for x in q[:5]]
            rng = h - l
            if rng <= 0:
                continue
            bars_checked += 1
            hi_w = (h - max(o, c)) / rng
            lo_w = (min(o, c) - l) / rng
            vr = (v / v20) if v20 > 0 else 0.0
            if hi_lvls and any(h > lv and c <= lv * 1.0015 for lv in hi_lvls) and hi_w >= 0.50:
                if v20 <= 0 or vr >= 1.2:
                    hi_candidates += 1
                    if hi_w >= 0.70 and vr >= 2.0:
                        hi_strict_w70_v2 += 1
                        if ctx_checked < 15:
                            ctx_checked += 1
                            if slt._exact_ctx_from_live_bars(sym, day) is not None:
                                ctx_ok += 1
            if lo_lvls and any(l < lv and c >= lv * 0.9985 for lv in lo_lvls) and lo_w >= 0.50:
                if v20 <= 0 or vr >= 1.2:
                    lo_candidates += 1
                    if lo_w >= 0.70 and vr >= 2.0:
                        lo_strict_w70_v2 += 1

    # Dry-run _fast_sweep_tick at the latest closed bar of that day
    last_labels = sorted({t for rows in list(bars_all.values())[:50] if isinstance(rows, dict) for t in rows.keys() if "09:30" <= t <= "14:30"})
    emitted_dry = []
    state_last: Dict[str, Any] = {}
    if last_labels:
        # Use 1m window end if present so confirmation window matches live
        m1_sample = next((m1_all[s] for s in m1_all if isinstance(m1_all[s], dict) and m1_all[s]), {})
        if m1_sample:
            last_m1 = sorted(m1_sample.keys())[-1]
            hh, mm = int(last_m1[:2]), int(last_m1[3:5])
        else:
            ll = last_labels[-1]
            hh, mm = int(ll[:2]), int(ll[3:5]) + 16
            if mm >= 60:
                hh, mm = hh + 1, mm - 60
        fake_now = datetime.datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:10+05:30")
        orig_now = slt._now_ist
        orig_save = slt._save_history
        orig_tg = slt._send_telegram_message
        orig_fresh = slt._exact_df_fresh
        orig_write = slt._fast_state_write
        try:
            slt._now_ist = lambda fn=fake_now: fn
            slt._save_history = lambda h: None
            slt._send_telegram_message = lambda msg: False
            slt._exact_df_fresh = lambda sym, td: None
            def _cap(d: Dict[str, Any]) -> None:
                state_last.clear()
                state_last.update(d)
            slt._fast_state_write = _cap
            slt._LIVE_SWEEP_REJECTED.clear()
            emitted_dry = slt._fast_sweep_tick()
        finally:
            slt._now_ist = orig_now
            slt._save_history = orig_save
            slt._send_telegram_message = orig_tg
            slt._exact_df_fresh = orig_fresh
            slt._fast_state_write = orig_write

    return {
        "date": day,
        "symbols_in_bars": len(bars_all),
        "symbols_in_m1": len(m1_all),
        "symbols_in_ref": len(ref),
        "bars_checked": bars_checked,
        "hi_candidates": hi_candidates,
        "lo_candidates": lo_candidates,
        "hi_strict_w70_v2": hi_strict_w70_v2,
        "lo_strict_w70_v2": lo_strict_w70_v2,
        "ctx_checked": ctx_checked,
        "ctx_ok": ctx_ok,
        "ctx_pass_pct": round(ctx_ok / ctx_checked * 100.0, 1) if ctx_checked else 0.0,
        "dry_tick_state": state_last,
        "dry_tick_emitted": len(emitted_dry),
        "dry_tick_strategies": dict(Counter(c.get("strategy_id") for c in emitted_dry)),
        "passed_data_gate": bool(len(bars_all) >= 900 and len(ref) >= 900 and (ctx_checked == 0 or ctx_ok == ctx_checked)),
    }


def _check_live_history_today() -> Dict[str, Any]:
    h = json.loads((ROOT / "data" / "strategy_live_history.json").read_text(encoding="utf-8"))
    today = slt._now_ist().strftime("%Y-%m-%d")
    today_calls = [c for c in h.get("calls", []) if c.get("date") == today]
    by_sid = dict(Counter(c.get("strategy_id") for c in today_calls))
    tg_sent = sum(1 for c in today_calls if c.get("tg_notified") is True)
    return {
        "last_scan_at": h.get("last_scan_at"),
        "today": today,
        "today_calls": len(today_calls),
        "tg_sent_today": tg_sent,
        "by_strategy": by_sid,
    }


def main() -> None:
    gates = _check_static_gates()
    sessions = _list_sessions()
    day_results = [_replay_day(d) for d in sessions]
    live_today = _check_live_history_today()

    all_passed = (
        gates["retired_all_cleared"]
        and not gates["paused"]
        and gates["telegram_creds_present"]
        and gates["tg_muted_count"] == 0
        and gates["legacy_15m_active"]
        and all(r["passed_data_gate"] for r in day_results)
    )

    report = {
        "run_at": slt._now_ist().isoformat(),
        "overall_pass": all_passed,
        "static_gates": gates,
        "sessions_tested": sessions,
        "session_results": day_results,
        "live_today_status": live_today,
    }
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== LIVE PIPELINE STRESS TEST ===")
    print(f"OVERALL: {'PASS' if all_passed else 'FAIL'}")
    print(f"Active strategies: {gates['active_strategies']} | Retired: {gates['retired_count']} | Paused: {gates['paused']}")
    print(f"Telegram creds: {gates['telegram_creds_present']} | Muted: {gates['tg_muted_count']} | Legacy 15m active: {gates['legacy_15m_active']}")
    print(f"Missing _TG_TITLES ({gates['no_tg_title_count']}): {gates['no_tg_title']}")
    print("\nSession Replay Results:")
    for r in day_results:
        st = "PASS" if r["passed_data_gate"] else "FAIL"
        print(
            f"  [{st}] {r['date']} | bars={r['symbols_in_bars']:4d} m1={r['symbols_in_m1']:4d} ref={r['symbols_in_ref']:4d} "
            f"| HI={r['hi_candidates']:3d} (strict={r['hi_strict_w70_v2']:2d}) LO={r['lo_candidates']:3d} (strict={r['lo_strict_w70_v2']:2d}) "
            f"| ctx={r['ctx_ok']}/{r['ctx_checked']} | dry_emit={r['dry_tick_emitted']}"
        )
    print(f"\nLive Today ({live_today['today']}): calls={live_today['today_calls']} tg_sent={live_today['tg_sent_today']} last_scan={live_today['last_scan_at']}")
    print(f"  by_strategy: {live_today['by_strategy']}")
    print(f"\nWrote {OUT_PATH}")


if __name__ == "__main__":
    main()
