"""Balance audit of the live strategy set.

Reads data/all_strategies_final_ranking.json (577 sessions, 995 stocks, 0.06% cost)
and reports:
  - BEFORE: trade-count share and calls/day by family (the board had 11 V1 lookback
    copies and 3 V3 copies of one sweep rule)
  - AFTER: the same after the 27 Dec 2026 retirement list in
    backend_py/engine/strategy_live_tracker.py (RETIRED_STRATEGY_IDS)
  - BALANCED CORE: rows with >= 200 trades, PF >= 1.2, in-sample PF >= 1.05 and
    out-of-sample PF >= 1.15, with a combined calls/day figure.

Output: data/strategy_balance_audit.json
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RANK = ROOT / "data/all_strategies_final_ranking.json"
OUT = ROOT / "data/strategy_balance_audit.json"

RETIRED_27DEC = [
    "intraday_v1_3d_sweep", "intraday_v1_7d_sweep", "intraday_v1_10d_sweep",
    "intraday_v1_14d_sweep", "intraday_v1_20d_sweep", "intraday_v1_22d_sweep",
    "intraday_v1_30d_sweep", "intraday_v1_60d_sweep", "intraday_v3_3d_delta_flip",
    "ssrn_fake_breakout_v2",
    # second pass: high call flow, PF <= 1.13
    "intraday_15m_sweep_v6", "intraday_15m_sweep_v8", "intraday_gap_go_aligned",
    "intraday_fvg_morning_short", "intraday_15m_sweep_allhighs",
]
# already retired before this cleanup (kept out of the BEFORE board picture where known)
ALREADY_RETIRED = {"intraday_eql_30d_sweep", "intraday_eql_60d_sweep", "intraday_15m_ssrn_delta_flip_pdh"}


def fam(sid):
    if sid.startswith("intraday_v1_"):
        return "V1 lookback copies"
    if sid.startswith("intraday_v3_"):
        return "V3 lookback copies"
    if "sweep" in sid or "eqh" in sid or "eql" in sid or "pdh" in sid:
        return "Sweep / level family"
    if "gap" in sid:
        return "Gap family"
    return sid


def r(x, n=2):
    return round(x, n)


def main():
    rows = json.loads(RANK.read_text(encoding="utf-8"))["ranking"]

    def summary(rs):
        tot = sum(x["trades"] for x in rs)
        fams = {}
        for x in rs:
            f = fam(x["strategy_id"])
            fams.setdefault(f, []).append(x)
        out = {"rows": len(rs), "trades": tot,
               "calls_per_day": r(sum(x["calls_per_day"] for x in rs)),
               "families": {}}
        for f, v in sorted(fams.items(), key=lambda kv: -sum(x["trades"] for x in kv[1])):
            n = sum(x["trades"] for x in v)
            out["families"][f] = {"rows": len(v), "trades": n,
                                  "trade_share_pct": r(n / tot * 100, 1) if tot else 0,
                                  "calls_per_day": r(sum(x["calls_per_day"] for x in v))}
        return out

    before = summary(rows)
    after_rows = [x for x in rows if x["strategy_id"] not in RETIRED_27DEC]
    after = summary(after_rows)
    core = [x for x in after_rows
            if x["trades"] >= 200 and x["pf"] >= 1.2 and x["train_pf"] >= 1.05
            and x["oos_pf"] >= 1.15]
    board_ids = None
    try:
        import sys
        sys.path.insert(0, str(ROOT))
        from backend_py.engine import strategy_live_tracker as _t
        board_ids = set(_t._strategy_meta_map().keys())
    except Exception:
        pass
    core_live = [x for x in core
                 if x["strategy_id"] not in ALREADY_RETIRED
                 and (board_ids is None or x["strategy_id"] in board_ids)]
    payload = {
        "source": "data/all_strategies_final_ranking.json (577 sessions, 995 stocks)",
        "before": before,
        "after_27dec_retirements": after,
        "retired_27dec": RETIRED_27DEC,
        "balanced_core_all": [{"strategy_id": x["strategy_id"], "trades": x["trades"],
                               "pf": x["pf"], "train_pf": x["train_pf"], "oos_pf": x["oos_pf"],
                               "calls_per_day": x["calls_per_day"]} for x in core],
        "balanced_core_live": [x["strategy_id"] for x in core_live],
        "balanced_core_live_calls_per_day": r(sum(x["calls_per_day"] for x in core_live)),
        "balanced_core_live_trades": sum(x["trades"] for x in core_live),
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"BEFORE: {before['rows']} ranked rows, {before['trades']} trades, {before['calls_per_day']} calls/day")
    for f, v in before["families"].items():
        print(f"  {f:24s} rows={v['rows']:2d} trades={v['trades']:5d} share={v['trade_share_pct']:4.1f}% calls/day={v['calls_per_day']}")
    print(f"\nAFTER retire {len(RETIRED_27DEC)}: {after['rows']} rows, {after['trades']} trades, {after['calls_per_day']} calls/day")
    for f, v in after["families"].items():
        print(f"  {f:24s} rows={v['rows']:2d} trades={v['trades']:5d} share={v['trade_share_pct']:4.1f}% calls/day={v['calls_per_day']}")
    print(f"\nBalanced core rule: trades>=200, PF>=1.2, IS PF>=1.05, OOS PF>=1.15 -> {len(core)} rows ({len(core_live)} live)")
    for x in core:
        tag = "" if x["strategy_id"] not in ALREADY_RETIRED else "  (already retired earlier)"
        board_tag = "" if (board_ids is None or x["strategy_id"] in board_ids) else "  (not on the board)"
        print(f"  {x['strategy_id']:34s} n={x['trades']:5d} PF={x['pf']:.2f} IS={x['train_pf']:.2f} OOS={x['oos_pf']:.2f} {x['calls_per_day']:.2f}/day{tag}{board_tag}")
    print(f"live core: {payload['balanced_core_live_trades']} trades, {payload['balanced_core_live_calls_per_day']} calls/day")
    print(f"written: {OUT}")


if __name__ == "__main__":
    main()
