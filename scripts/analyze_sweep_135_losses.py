"""
scripts/analyze_sweep_135_losses.py
-----------------------------------
Selects 15 losing trades from each of the 9 live Liquidity Sweep strategies
(9 x 15 = 135 losing trades), analyzes entry delta, exit type, and post-SL
price movement, and writes:
  - data/sweep_135_losses.json
  - reports/sweep_135_losses.html (interactive review sheet with /smart.html links)
"""

import html
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REPORTS_DIR = ROOT / "reports"
OUT_JSON = DATA_DIR / "sweep_135_losses.json"
OUT_HTML = REPORTS_DIR / "sweep_135_losses.html"

TARGET_STRATEGIES = [
    "ssrn_fake_breakout_v2_new",
    "intraday_pdh_pdl_sweep_v3",
    "intraday_15m_pdh_sweep_v3_new",
    "intraday_15m_sweep_v4",
    "intraday_15m_pdl_sweep_of",
    "ssrn_fake_breakout_v2",
    "intraday_15m_pdh_sweep_short",
    "intraday_5m_sweep_v10",
    "intraday_5m_pdh_sweep_short",
]
PER_STRATEGY = 15


def _load_merged_calls() -> List[Dict[str, Any]]:
    by_id: Dict[str, Dict[str, Any]] = {}
    for name in (
        "strategy_live_history.backup_before_cleanup_20261229.json",
        "strategy_live_history.json",
    ):
        p = DATA_DIR / name
        if not p.exists():
            continue
        raw = json.loads(p.read_text(encoding="utf-8"))
        for c in raw.get("calls", []):
            cid = str(c.get("id") or "")
            if cid:
                by_id[cid] = c
    return list(by_id.values())


def _time_bucket(t: str) -> str:
    t = str(t or "")[:5]
    if t < "10:00":
        return "09:15-09:59"
    if t < "11:30":
        return "10:00-11:29"
    if t < "13:30":
        return "11:30-13:29"
    return "13:30-15:15"


def _analyze_trade(c: Dict[str, Any]) -> Dict[str, Any]:
    side = str(c.get("side") or "SHORT").upper()
    ep = float(c.get("entry_price") or 0.0)
    sl = float(c.get("stop_loss") or 0.0)
    tgt = c.get("target_price")
    ex = float(c.get("exit_price") or 0.0)
    ltp = float(c.get("ltp") or 0.0)
    delta = c.get("delta_pct")
    prev_delta = c.get("prev_delta_pct")
    status = str(c.get("status") or "").upper()
    pnl = float(c.get("net_pnl") or 0.0)
    ret_pct = float(c.get("return_pct") or 0.0)

    delta_f = float(delta) if delta is not None else None
    delta_aligned = None
    if delta_f is not None:
        delta_aligned = (delta_f < 0) if side == "SHORT" else (delta_f > 0)

    reversed_after_sl = None
    post_move_pct = None
    if ep > 0 and ltp > 0:
        post_move_pct = round(((ep - ltp) / ep * 100.0) if side == "SHORT" else ((ltp - ep) / ep * 100.0), 2)
        if status == "SL":
            reversed_after_sl = post_move_pct > 0

    return {
        "id": c.get("id"),
        "strategy_id": c.get("strategy_id"),
        "strategy_name": c.get("strategy_name") or c.get("strategy_id"),
        "date": c.get("date"),
        "time": c.get("time"),
        "time_bucket": _time_bucket(c.get("time")),
        "symbol": c.get("symbol"),
        "is_fno": bool(c.get("is_fno")),
        "side": side,
        "entry_price": round(ep, 2),
        "stop_loss": round(sl, 2),
        "target_price": round(float(tgt), 2) if tgt is not None else None,
        "exit_price": round(ex, 2) if ex else None,
        "exit_time": c.get("exit_time"),
        "ltp": round(ltp, 2) if ltp else None,
        "status": status,
        "net_pnl": round(pnl, 2),
        "return_pct": round(ret_pct, 2),
        "rvol": round(float(c.get("rvol") or 0.0), 2),
        "delta_pct": round(delta_f, 1) if delta_f is not None else None,
        "prev_delta_pct": round(float(prev_delta), 1) if prev_delta is not None else None,
        "delta_aligned": delta_aligned,
        "post_move_pct": post_move_pct,
        "reversed_after_sl": reversed_after_sl,
        "orderflow_source": c.get("orderflow_source") or "1M_OHLCV_EST",
        "reason": c.get("reason") or "",
    }


def _build_html(payload: Dict[str, Any]) -> str:
    s = payload["summary"]
    rows_html = []
    for i, t in enumerate(payload["trades"], 1):
        d_txt = "—" if t["delta_pct"] is None else f"{t['delta_pct']:+.1f}%"
        d_cls = ""
        if t["delta_aligned"] is True:
            d_cls = "good"
        elif t["delta_aligned"] is False:
            d_cls = "bad"
        rev_txt = "—"
        if t["reversed_after_sl"] is True:
            rev_txt = f"<span class='tag rev'>REVERSED ({t['post_move_pct']:+.2f}%)</span>"
        elif t["reversed_after_sl"] is False:
            rev_txt = f"<span class='tag cont'>CONTINUED ({t['post_move_pct']:+.2f}%)</span>"
        elif t["post_move_pct"] is not None:
            rev_txt = f"{t['post_move_pct']:+.2f}%"
        chart_url = (
            f"/smart.html?sym={html.escape(str(t['symbol']))}&chartonly=1"
            f"&side={html.escape(t['side'])}&entry={t['entry_price']}&sl={t['stop_loss']}"
            f"&tgt={t['target_price'] or ''}&strat={html.escape(str(t['strategy_id']))}"
        )
        rows_html.append(
            f"<tr data-sid='{html.escape(str(t['strategy_id']))}' data-rev='{t['reversed_after_sl']}' data-da='{t['delta_aligned']}'>"
            f"<td>{i}</td>"
            f"<td><b>{html.escape(str(t['strategy_id']))}</b></td>"
            f"<td>{html.escape(str(t['date']))} {html.escape(str(t['time']))}</td>"
            f"<td><a href='{chart_url}' target='_blank' rel='noopener'>{html.escape(str(t['symbol']))} ↗</a></td>"
            f"<td><span class='tag {t['side'].lower()}'>{t['side']}</span></td>"
            f"<td class='num'>{t['entry_price']:.2f}</td>"
            f"<td class='num'>{t['stop_loss']:.2f}</td>"
            f"<td class='num'>{t['exit_price'] if t['exit_price'] is not None else '—'}</td>"
            f"<td class='num'>{t['ltp'] if t['ltp'] is not None else '—'}</td>"
            f"<td>{html.escape(t['status'])}</td>"
            f"<td class='num neg'>{t['net_pnl']:,.0f}</td>"
            f"<td class='num'>{t['rvol']:.2f}x</td>"
            f"<td class='num {d_cls}'>{d_txt}</td>"
            f"<td>{rev_txt}</td>"
            f"<td class='reason'>{html.escape(str(t['reason']))}</td>"
            f"</tr>"
        )
    strat_opts = "".join(
        f"<option value='{html.escape(st['strategy_id'])}'>{html.escape(st['strategy_id'])} ({st['count']})</option>"
        for st in payload["per_strategy"]
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Liquidity Sweep 135 Losses Study</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#f8fafc; color:#0f172a; margin:0; padding:16px; }}
  h1 {{ margin:0 0 6px; font-size:20px; }}
  .sub {{ color:#475569; font-size:13px; margin-bottom:14px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; margin-bottom:14px; }}
  .kpi {{ background:#fff; border:1px solid #e2e8f0; border-radius:8px; padding:10px 12px; }}
  .kpi .l {{ font-size:11px; text-transform:uppercase; color:#64748b; }}
  .kpi .v {{ font-size:20px; font-weight:700; margin-top:4px; }}
  .bar {{ display:flex; gap:8px; flex-wrap:wrap; margin-bottom:10px; align-items:center; }}
  select, input {{ padding:6px 10px; border:1px solid #cbd5e1; border-radius:6px; background:#fff; font-size:13px; }}
  .wrap {{ overflow-x:auto; background:#fff; border:1px solid #e2e8f0; border-radius:8px; }}
  table {{ width:100%; border-collapse:collapse; font-size:12px; }}
  th, td {{ padding:7px 8px; border-bottom:1px solid #f1f5f9; white-space:nowrap; text-align:left; }}
  th {{ background:#f1f5f9; position:sticky; top:0; font-size:11px; text-transform:uppercase; color:#475569; }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .neg, .bad {{ color:#dc2626; font-weight:600; }}
  .good {{ color:#059669; font-weight:600; }}
  .tag {{ display:inline-block; padding:2px 6px; border-radius:4px; font-size:10px; font-weight:700; }}
  .tag.short {{ background:#fee2e2; color:#b91c1c; }}
  .tag.long {{ background:#dcfce7; color:#15803d; }}
  .tag.rev {{ background:#fef3c7; color:#b45309; }}
  .tag.cont {{ background:#e2e8f0; color:#334155; }}
  .reason {{ max-width:280px; overflow:hidden; text-overflow:ellipsis; color:#64748b; }}
  a {{ color:#0284c7; text-decoration:none; font-weight:600; }}
</style></head><body>
  <h1>Liquidity Sweep Loss Study (9 Strategies × 15 Losses = {s['total_losses']})</h1>
  <div class="sub">Click any symbol link (↗) to open its chart in <code>/smart.html</code> with Entry/SL/Target markers.</div>
  <div class="kpis">
    <div class="kpi"><div class="l">Total Sampled Losses</div><div class="v">{s['total_losses']}</div></div>
    <div class="kpi"><div class="l">Total Loss (₹)</div><div class="v neg">₹{s['total_loss_inr']:,.0f}</div></div>
    <div class="kpi"><div class="l">Stopped Out (SL)</div><div class="v">{s['sl_count']} ({s['sl_pct']:.1f}%)</div></div>
    <div class="kpi"><div class="l">SL Then Reversed</div><div class="v">{s['sl_reversed']} / {s['sl_with_ltp']} ({s['sl_reversed_pct']:.1f}%)</div></div>
    <div class="kpi"><div class="l">Opposing Delta at Entry</div><div class="v bad">{s['delta_opposing']} / {s['delta_present']} ({s['delta_opposing_pct']:.1f}%)</div></div>
    <div class="kpi"><div class="l">Aligned Delta at Entry</div><div class="v good">{s['delta_aligned']} / {s['delta_present']}</div></div>
  </div>
  <div class="bar">
    <select id="sidFilter" onchange="apply()"><option value="">All 9 Strategies</option>{strat_opts}</select>
    <select id="revFilter" onchange="apply()">
      <option value="">All Outcomes</option>
      <option value="True">SL Then Reversed</option>
      <option value="False">SL Continued Against</option>
    </select>
    <select id="daFilter" onchange="apply()">
      <option value="">All Delta States</option>
      <option value="False">Opposing Delta Only</option>
      <option value="True">Aligned Delta Only</option>
    </select>
    <input id="q" placeholder="Search symbol..." oninput="apply()" />
  </div>
  <div class="wrap"><table>
    <thead><tr><th>#</th><th>Strategy</th><th>Date / Time</th><th>Symbol</th><th>Side</th><th>Entry</th><th>SL</th><th>Exit</th><th>LTP</th><th>Status</th><th>Net PnL</th><th>RVOL</th><th>Delta %</th><th>Post-Entry Move</th><th>Reason</th></tr></thead>
    <tbody id="tb">{''.join(rows_html)}</tbody>
  </table></div>
<script>
function apply() {{
  const sid = document.getElementById('sidFilter').value;
  const rev = document.getElementById('revFilter').value;
  const da = document.getElementById('daFilter').value;
  const q = document.getElementById('q').value.trim().toUpperCase();
  for (const tr of document.querySelectorAll('#tb tr')) {{
    const ok = (!sid || tr.dataset.sid === sid)
      && (!rev || tr.dataset.rev === rev)
      && (!da || tr.dataset.da === da)
      && (!q || tr.innerText.toUpperCase().includes(q));
    tr.style.display = ok ? '' : 'none';
  }}
}}
</script></body></html>"""


def main() -> None:
    calls = _load_merged_calls()
    by_strat: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in calls:
        sid = str(c.get("strategy_id") or "")
        if sid in TARGET_STRATEGIES and float(c.get("net_pnl") or 0.0) < 0:
            by_strat[sid].append(c)

    selected: List[Dict[str, Any]] = []
    per_strategy: List[Dict[str, Any]] = []
    for sid in TARGET_STRATEGIES:
        pool = by_strat.get(sid, [])
        # Prefer trades with delta_pct and ltp recorded, most recent first
        pool.sort(
            key=lambda x: (
                1 if x.get("delta_pct") is not None else 0,
                1 if x.get("ltp") is not None else 0,
                str(x.get("date") or ""),
                str(x.get("time") or ""),
            ),
            reverse=True,
        )
        pick = [_analyze_trade(c) for c in pool[:PER_STRATEGY]]
        selected.extend(pick)
        sl_n = sum(1 for t in pick if t["status"] == "SL")
        sl_rev = sum(1 for t in pick if t["reversed_after_sl"] is True)
        opp_d = sum(1 for t in pick if t["delta_aligned"] is False)
        pres_d = sum(1 for t in pick if t["delta_aligned"] is not None)
        per_strategy.append({
            "strategy_id": sid,
            "available_losses": len(pool),
            "count": len(pick),
            "total_loss_inr": round(sum(t["net_pnl"] for t in pick), 2),
            "sl_count": sl_n,
            "sl_reversed": sl_rev,
            "delta_present": pres_d,
            "delta_opposing": opp_d,
        })

    total_losses = len(selected)
    sl_count = sum(1 for t in selected if t["status"] == "SL")
    sl_with_ltp = sum(1 for t in selected if t["status"] == "SL" and t["reversed_after_sl"] is not None)
    sl_reversed = sum(1 for t in selected if t["reversed_after_sl"] is True)
    delta_present = sum(1 for t in selected if t["delta_aligned"] is not None)
    delta_opposing = sum(1 for t in selected if t["delta_aligned"] is False)
    delta_aligned = sum(1 for t in selected if t["delta_aligned"] is True)

    summary = {
        "total_losses": total_losses,
        "total_loss_inr": round(sum(t["net_pnl"] for t in selected), 2),
        "sl_count": sl_count,
        "sl_pct": round(sl_count / total_losses * 100.0, 1) if total_losses else 0.0,
        "sl_with_ltp": sl_with_ltp,
        "sl_reversed": sl_reversed,
        "sl_reversed_pct": round(sl_reversed / sl_with_ltp * 100.0, 1) if sl_with_ltp else 0.0,
        "delta_present": delta_present,
        "delta_opposing": delta_opposing,
        "delta_opposing_pct": round(delta_opposing / delta_present * 100.0, 1) if delta_present else 0.0,
        "delta_aligned": delta_aligned,
        "status_counts": dict(Counter(t["status"] for t in selected)),
        "time_buckets": dict(Counter(t["time_bucket"] for t in selected)),
        "side_counts": dict(Counter(t["side"] for t in selected)),
        "fno_counts": dict(Counter("FNO" if t["is_fno"] else "CASH" for t in selected)),
    }

    payload = {
        "summary": summary,
        "per_strategy": per_strategy,
        "trades": selected,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    OUT_HTML.write_text(_build_html(payload), encoding="utf-8")

    print(json.dumps(summary, indent=2))
    print("\nPer strategy:")
    for ps in per_strategy:
        print(f"  {ps['strategy_id']:32s} | n={ps['count']:2d}/{ps['available_losses']:3d} | loss={ps['total_loss_inr']:10.0f} | SL={ps['sl_count']:2d} (rev={ps['sl_reversed']:2d}) | opp_delta={ps['delta_opposing']:2d}/{ps['delta_present']:2d}")
    print(f"\nWrote {OUT_JSON} and {OUT_HTML}")


if __name__ == "__main__":
    main()
