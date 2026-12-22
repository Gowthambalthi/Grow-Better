"""Fast news reader: headline -> event type, polarity, direction and expected 30-minute move.

Two trained models sit behind the same read:
  * ML  : TF-IDF (word + char n-grams) + LightGBM (classifier + expected-move regressor)
          and a TF-IDF + Logistic Regression classifier. Artifacts in news_ml_artifacts.joblib.
  * DL  : DeepNewsNet (PyTorch token CNN + numeric head). Artifacts in news_dl_artifacts.pt.

The models were trained on NSE filings from Jun 2025 to Apr 2026 and tested out-of-time on
May-Oct 2026 news, plus an out-of-sector test. The reader only reads; it never trades.

Speed: one headline is scored in ~1-3 ms after load (ML), DL similar. Load is lazy.

Usage:
    from backend_py.engine.news_ml_reader import news_ml_reader
    r = news_ml_reader.read("Company bagged order worth Rs 500 crore", kind="Order")
    # r = {event_type, polarity, p_up, signal, direction, expected_move_pct, threshold, ...}
"""

import json
import os
import re
import time
from typing import Any, Dict, Optional

import numpy as np
from scipy import sparse

from backend_py.engine.news_event_rules import read_event_type, read_polarity

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NEWS_DIR = os.path.join(BASE_DIR, "data", "news")
ML_PATH = os.path.join(NEWS_DIR, "news_ml_artifacts.joblib")
DL_PATH = os.path.join(NEWS_DIR, "news_dl_artifacts.pt")
FAST_PATH = os.path.join(NEWS_DIR, "news_fast_model.joblib")
WIDE_V2_PATH = os.path.join(NEWS_DIR, "news_wide_v2_model.joblib")
WIDE_V3_PATH = os.path.join(NEWS_DIR, "news_wide_v3_model.joblib")
WIDE_V4_PATH = os.path.join(NEWS_DIR, "news_wide_v4_model.joblib")
WIDE_V5_PATH = os.path.join(NEWS_DIR, "news_wide_v5_model.joblib")
MOVE_V5_PATH = os.path.join(NEWS_DIR, "news_move_v5_model.joblib")

_TOK_RE = re.compile(r"[a-z0-9]+")

# Neutral defaults for context the caller does not have yet (e.g. pre-open).
_DEFAULT_CONTEXT = {
    "jump1": 0.0, "jump5": 0.0, "ret5_pre": 0.0, "ret20_pre": 0.0,
    "rvol": 0.0, "stock_vol20": 0.0, "day_pos": 0.5, "tmin": 660,
    "dow": 2, "nifty_jump5": 0.0, "nifty_jump30": 0.0, "nifty_vol20": 0.0,
    "entry": 0.0,
}


def _num_row(ctx: Dict[str, Any], num_cols):
    c = dict(_DEFAULT_CONTEXT)
    c.update({k: v for k, v in (ctx or {}).items() if k in c})
    rvol = min(max(float(c.get("rvol") or 0.0), 0.0), 20.0)
    entry = float(c.get("entry") or 0.0)
    vals = []
    for col in num_cols:
        if col == "rvol_log":
            vals.append(float(np.log1p(rvol)))
        elif col == "tmin_norm":
            vals.append(float(c.get("tmin") or 0) / 1440.0)
        elif col == "entry_log":
            vals.append(float(np.log(max(entry, 1.0))) if entry > 1.0 else 0.0)
        else:
            try:
                vals.append(float(c.get(col) or 0.0))
            except Exception:
                vals.append(0.0)
    return np.asarray(vals, dtype=np.float64)


class NewsMLReader:
    def __init__(self, ml_path: str = ML_PATH, dl_path: str = DL_PATH):
        self.ml_path = ml_path
        self.dl_path = dl_path
        self._ml = None
        self._dl = None
        self._dl_model = None
        self._fast = None
        self._wide = None
        self._wide3 = None
        self._wide4 = None
        self._wide5 = None
        self._move5 = None
        self._load_error: Optional[str] = None
        self.ml_load_ms = 0.0
        self.dl_load_ms = 0.0
        self.wide_load_ms = 0.0
        self.wide3_load_ms = 0.0
        self.wide4_load_ms = 0.0
        self.wide5_load_ms = 0.0
        self.move5_load_ms = 0.0

    # ── lazy loaders ────────────────────────────────────────────────────────
    def _load_ml(self):
        if self._ml is not None or self._load_error:
            return self._ml
        if not os.path.exists(self.ml_path):
            self._load_error = "missing ML artifacts"
            return None
        t0 = time.perf_counter()
        import joblib
        self._ml = joblib.load(self.ml_path)
        for k in ("lgbm", "reg"):
            try:
                self._ml[k].set_params(n_jobs=1)  # single-row scoring: no thread pool overhead
            except Exception:
                pass
        self.ml_load_ms = (time.perf_counter() - t0) * 1000.0
        return self._ml

    def _load_dl(self):
        if self._dl is not None:
            return self._dl
        if not os.path.exists(self.dl_path):
            return None
        t0 = time.perf_counter()
        import torch
        torch.set_num_threads(1)  # one headline is tiny; a thread pool costs more than it saves
        bundle = torch.load(self.dl_path, map_location="cpu", weights_only=False)
        from backend_py.engine.news_dl_model import DeepNewsNet
        model = DeepNewsNet(len(bundle["vocab"]), int(bundle["num_dim"]))
        model.load_state_dict(bundle["state_dict"])
        model.eval()
        bundle["_model"] = model
        self._dl = bundle
        self.dl_load_ms = (time.perf_counter() - t0) * 1000.0
        return self._dl

    def _load_fast(self):
        """Numeric-only LightGBM models: big-move probability + excess direction (fast)."""
        if self._fast is not None:
            return self._fast
        if not os.path.exists(FAST_PATH):
            return None
        try:
            import joblib
            self._fast = joblib.load(FAST_PATH)
            for m in (self._fast.get("models") or {}).values():
                try:
                    m.set_params(n_jobs=1)
                except Exception:
                    pass
        except Exception:
            self._fast = False
        return self._fast or None

    def _load_wide(self):
        """Wide v2 ensemble (text + numeric + flow, LGBM/XGB/MLP/3-class). Lazy, single-thread."""
        if self._wide is not None:
            return self._wide or None
        if not os.path.exists(WIDE_V2_PATH):
            self._wide = False
            return None
        try:
            t0 = time.perf_counter()
            import joblib
            art = joblib.load(WIDE_V2_PATH)
            for m in (art.get("models") or {}).values():
                try:
                    m.set_params(n_jobs=1)
                except Exception:
                    pass
            self._wide = art
            self.wide_load_ms = (time.perf_counter() - t0) * 1000.0
        except Exception:
            self._wide = False
        return self._wide or None

    def _load_wide3(self):
        """Wide v3 ensemble (time-safe history + text + stronger models). Lazy, single-thread."""
        if self._wide3 is not None:
            return self._wide3 or None
        if not os.path.exists(WIDE_V3_PATH):
            self._wide3 = False
            return None
        try:
            t0 = time.perf_counter()
            import joblib
            art = joblib.load(WIDE_V3_PATH)
            for m in (art.get("models") or {}).values():
                try:
                    m.set_params(n_jobs=1)
                except Exception:
                    pass
            self._wide3 = art
            self.wide3_load_ms = (time.perf_counter() - t0) * 1000.0
        except Exception:
            self._wide3 = False
        return self._wide3 or None

    def _load_wide4(self):
        """Wide v4 ensemble (more news rows: extra symbols + Nov 2026 filings). Lazy, single-thread."""
        if self._wide4 is not None:
            return self._wide4 or None
        if not os.path.exists(WIDE_V4_PATH):
            self._wide4 = False
            return None
        try:
            t0 = time.perf_counter()
            import joblib
            art = joblib.load(WIDE_V4_PATH)
            for m in (art.get("models") or {}).values():
                try:
                    m.set_params(n_jobs=1)
                except Exception:
                    pass
            self._wide4 = art
            self.wide4_load_ms = (time.perf_counter() - t0) * 1000.0
        except Exception:
            self._wide4 = False
        return self._wide4 or None

    def _load_wide5(self):
        """Wide v5 ensemble (sector/market breadth + previous-day levels + time-of-day volume)."""
        return self._load_art(WIDE_V5_PATH, "_wide5", "wide5_load_ms")

    def _load_move5(self):
        """Path-move v5 models: does the stock touch +-0.5% / +-1% within 30 minutes."""
        return self._load_art(MOVE_V5_PATH, "_move5", "move5_load_ms")

    def _load_art(self, path, attr, ms_attr):
        cur = getattr(self, attr)
        if cur is not None:
            return cur or None
        if not os.path.exists(path):
            setattr(self, attr, False)
            return None
        try:
            t0 = time.perf_counter()
            import joblib
            art = joblib.load(path)
            for m in (art.get("models") or {}).values():
                try:
                    m.set_params(n_jobs=1)
                except Exception:
                    pass
            setattr(self, attr, art)
            setattr(self, ms_attr, (time.perf_counter() - t0) * 1000.0)
        except Exception:
            setattr(self, attr, False)
        return getattr(self, attr) or None

    def _move5_read(self, title, kind, row, ctx, X=None):
        art = self._load_move5()
        if not art:
            return {}
        if X is None:
            X = self._wide_v3_X(art, title, kind, row, ctx)
        models = art["models"]
        p_m = float(models["lgb_move"].predict_proba(X)[0, 1])
        p_m1 = float(models["lgb_move1"].predict_proba(X)[0, 1])
        th = art.get("thresholds") or {}
        t_m = float(th.get("move", 0.44))
        t_m1 = float(th.get("move1", 0.3))
        return {
            "p_move_0p5": round(p_m, 4), "move_0p5": bool(p_m >= t_m),
            "p_move_1pct": round(p_m1, 4), "move_1pct": bool(p_m1 >= t_m1),
            "thresholds": {"move_0p5": round(t_m, 2), "move_1pct": round(t_m1, 2)},
            "target": "stock touches +-0.5% / +-1% in the next 30 minutes (any direction)",
        }

    @staticmethod
    def _wide_v3_X(art, title, kind, row, ctx):
        """Builds one feature row for the wide v3 model from live text + context."""
        from backend_py.engine.news_wide_features import text_extra, TEXT_EXTRA_COLS
        pack = art["pack"]
        c = dict(ctx or {})
        f = {}
        for k, v in c.items():
            try:
                fv = float(v)
                if np.isfinite(fv):
                    f[k] = fv
            except Exception:
                pass
        rvol = min(max(float(f.get("rvol") or f.get("rvol_cap") or 0.0), 0.0), 20.0)
        j1 = float(f.get("jump1") or 0.0)
        j5 = float(f.get("jump5") or 0.0)
        entry = float(f.get("entry") or 0.0)
        stock_vol = float(f.get("stock_vol20") or 0.0)
        nvol = float(f.get("nifty_vol20") or 0.0)
        pos = int(f.get("pos_hits") or 0)
        neg = int(f.get("neg_hits") or 0)
        rvol_log = float(np.log1p(rvol))
        tmin = float(f.get("tmin") or 0.0)
        hw = {
            "jump1": j1, "jump5": j5, "rvol_cap": rvol, "rvol_log": rvol_log,
            "ret5_pre": float(f.get("ret5_pre") or j5), "r1_pre": float(f.get("r1_pre") or j1),
            "ret20_pre": float(f.get("ret20_pre") or 0.0), "stock_vol20": stock_vol,
            "vol20_std": float(f.get("vol20_std") or stock_vol),
            "day_pos": float(f.get("day_pos") if f.get("day_pos") is not None else 0.5),
            "tmin_norm": tmin / 1440.0, "dow": float(f.get("dow") or 2),
            "entry_log": float(np.log(entry)) if entry > 1.0 else 0.0,
            "pos_hits": float(pos), "neg_hits": float(neg),
        }
        for k, v in hw.items():
            f.setdefault(k, v)
        atr20 = float(f.get("atr20") or 0.0); rng1 = float(f.get("range1") or 0.0)
        body = float(f.get("body") or 0.0); vwap = float(f.get("vwap_dist") or 0.0)
        day_ret = float(f.get("day_ret") or 0.0); rel_r5 = float(f.get("rel_r5") or 0.0)
        pol = pos - neg
        derived = {
            "pol": float(pol), "abs_jump1": abs(j1), "abs_jump5": abs(j5),
            "jump1_x_rvol": j1 * rvol_log, "jump5_x_rvol": j5 * rvol_log,
            "body_x_rvol": body * rvol_log, "vwap_x_rvol": vwap * rvol_log,
            "dayret_x_rvol": day_ret * rvol_log, "rel5_x_vol": rel_r5 * stock_vol,
            "jump1_over_vol": j1 / (stock_vol + 0.05), "jump5_over_vol": j5 / (stock_vol + 0.05),
            "pol_x_jump5": pol * j5, "pos_x_jump5": pos * j5, "neg_x_jump5": neg * j5,
            "range_pos": abs(j1) / (rng1 + 0.05),
            "atr_pct": float(np.clip(atr20 / entry * 100, -50, 50)) if entry > 0 else 0.0,
            "range_pct": float(np.clip(rng1 / entry * 100, -50, 50)) if entry > 0 else 0.0,
            "abs_day_ret": abs(day_ret), "vol_x_rvol": stock_vol * rvol_log,
            "stock_rel_vol": stock_vol / (abs(nvol) + 0.05),
            "jump1_over_jump5": j1 / (abs(j5) + 0.05), "jump5_vs_day": j5 - day_ret,
            "above_vwap": 1.0 if vwap > 0 else 0.0,
            "tmin_sin": float(np.sin(2 * np.pi * tmin / 1440.0)),
            "tmin_cos": float(np.cos(2 * np.pi * tmin / 1440.0)),
            "mins_to_close": 915.0 - tmin,
        }
        for k, v in derived.items():
            f.setdefault(k, v)
        for name, val in zip(TEXT_EXTRA_COLS, text_extra(kind, title)):
            f[name] = float(val)
        # time-safe history lookup (from artifact, trained on past data only)
        lookup = art.get("lookup") or {}
        tables = lookup.get("tables") or {}
        g = lookup.get("global") or [0.33, 0.8]
        miss = [g[0], g[1], 0.0]

        def te(prefix, key):
            return (tables.get(prefix) or {}).get(str(key or "")) or miss

        sym_key = c.get("sym") or c.get("symbol") or ""
        sy = te("sym", sym_key) if sym_key else miss
        se = te("sec", row.get("sector_group")); et = te("etype", row.get("event_type"))
        kd = te("kind", kind); mt = te("mat", row.get("mat"))
        f.update({
            "sym_big_rate": sy[0], "sym_absf_mean": sy[1], "sym_prior_n_log": sy[2],
            "sec_big_rate": se[0], "sec_absf_mean": se[1],
            "etype_big_rate": et[0], "etype_absf_mean": et[1],
            "kind_big_rate": kd[0], "mat_big_rate": mt[0],
            "mkt_big_rate_5d": float(lookup.get("mkt_big_rate_5d") or g[0]),
        })
        if pack.get("te_cols"):
            for col in pack["te_cols"]:
                f[col] = float(f.get(col) or 0.0)
        num_cols = pack["num_cols"]
        vals = []
        for col in num_cols:
            try:
                v = float(f.get(col) or 0.0)
            except Exception:
                v = 0.0
            vals.append(v if np.isfinite(v) else 0.0)
        x = pack["scaler"].transform(np.asarray(vals, dtype=np.float64)[None, :])[0]
        parts = [x.astype(np.float32)]
        for col in pack["cat_cols"]:
            names = pack["cats"].get(col) or []
            idx = {k: i for i, k in enumerate(names)}
            v = np.zeros(len(names), dtype=np.float32)
            key = str(row.get(col, "OTHER"))
            if key in idx:
                v[idx[key]] = 1.0
            parts.append(v)
        text = f"{kind} | {title}"[:700]
        Xw = pack["word"].transform([text])
        Xc = pack["char"].transform([text])
        comp = pack["svd"].components_
        nw = len(pack["word"].vocabulary_)
        svd = np.zeros(comp.shape[0], dtype=np.float64)
        if Xw.nnz:
            svd += comp[:, Xw.indices] @ Xw.data
        if Xc.nnz:
            svd += comp[:, nw + Xc.indices] @ Xc.data
        parts.append(svd.astype(np.float32))
        return np.concatenate(parts).astype(np.float32)[None, :]

    def _wide_v3_read(self, title, kind, row, ctx):
        return self._wide_art_read(self._load_wide3(), title, kind, row, ctx)

    def _wide4_read(self, title, kind, row, ctx):
        return self._wide_art_read(self._load_wide4(), title, kind, row, ctx)

    def _wide5_read(self, title, kind, row, ctx):
        return self._wide_art_read(self._load_wide5(), title, kind, row, ctx)

    def _wide_art_read(self, art, title, kind, row, ctx, X=None):
        if not art:
            return {}
        import torch
        if X is None:
            X = self._wide_v3_X(art, title, kind, row, ctx)
        models = art["models"]
        p_l = float(models["lgb_big"].predict_proba(X)[0, 1])
        p_x = float(models["xgb_big"].predict_proba(X)[0, 1])
        p3 = models["lgb3"].predict_proba(X)[0]
        p_b3 = float(p3[1] + p3[2])
        p_b1 = float(models["lgb_big1"].predict_proba(X)[0, 1])
        p_dir = float(models["dir_big"].predict_proba(X)[0, 1])
        states = (art.get("mlp") or {}).get("states") or []
        ps_m = []
        if states:
            torch.set_num_threads(1)

            class _WideMLP(torch.nn.Module):
                def __init__(self, d):
                    super().__init__()
                    self.net = torch.nn.Sequential(
                        torch.nn.Linear(d, 256), torch.nn.BatchNorm1d(256),
                        torch.nn.GELU(), torch.nn.Dropout(0.3),
                        torch.nn.Linear(256, 128), torch.nn.BatchNorm1d(128),
                        torch.nn.GELU(), torch.nn.Dropout(0.25),
                        torch.nn.Linear(128, 64), torch.nn.BatchNorm1d(64),
                        torch.nn.GELU(), torch.nn.Linear(64, 1))

                def forward(self, x):
                    return self.net(x).squeeze(-1)

            for st in states:
                net = _WideMLP(int(st["in_dim"]))
                net.load_state_dict(st["state"]); net.eval()
                with torch.no_grad():
                    ps_m.append(float(torch.sigmoid(net(torch.from_numpy(X)))[0]))
        p_m = float(np.mean(ps_m)) if ps_m else None
        ps = [p_l, p_x, p_b3] + ([p_m] if p_m is not None else [])
        p_avg = float(np.mean(ps))
        thrs = art.get("thresholds") or {}
        t_f1 = float(thrs.get("avg_f1", 0.5))
        t_prec = float(thrs.get("avg_prec", 0.5))
        t_rec = float(thrs.get("avg_rec", 0.5))
        t_b1 = float(thrs.get("lgb1", 0.43))
        return {
            "p_big": round(p_avg, 4),
            "big_move": bool(p_avg >= t_f1),
            "big_move_precision_mode": bool(p_avg >= t_prec),
            "big_move_recall_mode": bool(p_avg >= t_rec),
            "thresholds": {"f1": round(t_f1, 2), "precision_mode": round(t_prec, 2),
                           "recall_mode": round(t_rec, 2)},
            "p_big_lgb": round(p_l, 4), "p_big_xgb": round(p_x, 4),
            "p_big_mlp": round(p_m, 4) if p_m is not None else None,
            "p_big3": round(p_b3, 4), "p_big1": round(p_b1, 4),
            "p_up_big": round(float(p3[1]), 4), "p_down_big": round(float(p3[2]), 4),
            "p_flat": round(float(p3[0]), 4),
            "big_move_1pct": bool(p_b1 >= t_b1), "big_move_1pct_threshold": round(t_b1, 2),
            "p_dir_big": round(p_dir, 4),
            "direction": "UP" if p_dir >= 0.5 else "DOWN",
            "signal": ("LONG" if p_dir >= 0.5 else "SHORT") if p_avg >= t_f1 else "NONE",
            # F1 is much higher on active news (RVOL >= 2x): pooled OOS F1 0.74 vs 0.61 on all news
            "active_news": bool(float((ctx or {}).get("rvol") or (ctx or {}).get("rvol_cap") or 0.0) >= 2.0),
        }

    @staticmethod
    def _wide_features(art, title, kind, row, ctx):
        """Build one feature row for the wide v2 model from live text + context."""
        from backend_py.engine.news_wide_features import text_extra, TEXT_EXTRA_COLS
        pack = art["pack"]
        c = dict(ctx or {})
        f = {}
        rvol = min(max(float(c.get("rvol") or c.get("rvol_cap") or 0.0), 0.0), 20.0)
        j1 = float(c.get("jump1") or 0.0)
        j5 = float(c.get("jump5") or 0.0)
        entry = float(c.get("entry") or 0.0)
        stock_vol = float(c.get("stock_vol20") or 0.0)
        pos = int(c.get("pos_hits") or 0)
        neg = int(c.get("neg_hits") or 0)
        rvol_log = float(np.log1p(rvol))
        f.update({
            "jump1": j1, "jump5": j5,
            "rvol_cap": rvol, "rvol_log": rvol_log,
            "ret5_pre": float(c.get("ret5_pre") or j5),
            "r1_pre": float(c.get("r1_pre") or j1),
            "ret20_pre": float(c.get("ret20_pre") or 0.0),
            "stock_vol20": stock_vol, "vol20_std": float(c.get("vol20_std") or stock_vol),
            "day_pos": float(c.get("day_pos") or 0.5),
            "tmin_norm": float(c.get("tmin") or 0) / 1440.0,
            "dow": float(c.get("dow") or 2),
            "entry_log": float(np.log(entry)) if entry > 1.0 else 0.0,
            "pos_hits": pos, "neg_hits": neg,
            "nifty_jump5": float(c.get("nifty_jump5") or 0.0),
            "nifty_jump30": float(c.get("nifty_jump30") or 0.0),
            "nifty_vol20": float(c.get("nifty_vol20") or 0.0),
        })
        for col in ("vol1_ratio", "vol5_ratio", "body", "wick_up", "wick_dn", "range1", "atr20",
                    "range_ratio", "vol5", "day_ret", "gap_open", "vwap_dist", "accel",
                    "nifty_r1", "nifty_r5", "rel_r5", "rel_r20", "ret5d", "ret20d", "vol20d",
                    "prev_day_ret", "rel_vol_day", "log_turnover", "prior_today",
                    "days_since_last", "filings_30d", "n_filings_min", "late_min"):
            if c.get(col) is not None:
                f[col] = float(c.get(col) or 0.0)
        # interactions (same formulas as training)
        body = f.get("body", 0.0)
        vwap = f.get("vwap_dist", 0.0)
        day_ret = f.get("day_ret", 0.0)
        rel_r5 = f.get("rel_r5", 0.0)
        rng1 = f.get("range1", 0.0)
        f.update({
            "pol": pos - neg, "abs_jump1": abs(j1), "abs_jump5": abs(j5),
            "jump1_x_rvol": j1 * rvol_log, "jump5_x_rvol": j5 * rvol_log,
            "body_x_rvol": body * rvol_log, "vwap_x_rvol": vwap * rvol_log,
            "dayret_x_rvol": day_ret * rvol_log, "rel5_x_vol": rel_r5 * stock_vol,
            "jump1_over_vol": j1 / (stock_vol + 0.05), "jump5_over_vol": j5 / (stock_vol + 0.05),
            "pol_x_jump5": (pos - neg) * j5, "pos_x_jump5": pos * j5, "neg_x_jump5": neg * j5,
            "range_pos": abs(j1) / (rng1 + 0.05),
            "flow_sector_30m": float(c.get("flow_sector_30m") or 0.0),
            "flow_market_30m": float(c.get("flow_market_30m") or 0.0),
            "flow_sym_30m": float(c.get("flow_sym_30m") or 0.0),
            "flow_sym_5m": float(c.get("flow_sym_5m") or 0.0),
        })
        if pack.get("text_extra_cols"):
            extra_names = pack["text_extra_cols"]
        else:
            extra_names = TEXT_EXTRA_COLS
        for name, val in zip(extra_names, text_extra(kind, title)):
            f[name] = float(val)

        num_cols = pack["num_cols"]
        x = np.asarray([float(f.get(col) or 0.0) if np.isfinite(f.get(col) or 0.0) else 0.0
                        for col in num_cols], dtype=np.float64)[None, :]
        x = pack["scaler"].transform(x)[0]
        parts = [x.astype(np.float32)]
        for col in pack["cat_cols"]:
            names = pack["cats"].get(col) or []
            idx = {k: i for i, k in enumerate(names)}
            v = np.zeros(len(names), dtype=np.float32)
            key = str(row.get(col, "OTHER"))
            if key in idx:
                v[idx[key]] = 1.0
            parts.append(v)
        text = f"{kind} | {title}"[:700]
        Xw = pack["word"].transform([text])
        Xc = pack["char"].transform([text])
        comp = pack["svd"].components_
        nw = len(pack["word"].vocabulary_)
        svd = np.zeros(comp.shape[0], dtype=np.float64)
        if Xw.nnz:
            svd += comp[:, Xw.indices] @ Xw.data
        if Xc.nnz:
            svd += comp[:, nw + Xc.indices] @ Xc.data
        parts.append(svd.astype(np.float32))
        return np.concatenate(parts).astype(np.float32)[None, :]

    def _wide_read(self, title, kind, row, ctx):
        art = self._load_wide()
        if not art:
            return {}
        import torch
        X = self._wide_features(art, title, kind, row, ctx)
        models = art["models"]
        p_l = float(models["lgb_big"].predict_proba(X)[0, 1])
        p_x = float(models["xgb_big"].predict_proba(X)[0, 1])
        p3 = models["lgb3"].predict_proba(X)[0]
        p_b3 = float(p3[1] + p3[2])
        p_b1 = float(models["lgb_big1"].predict_proba(X)[0, 1])
        mlp = art.get("mlp") or {}
        p_m = None
        if mlp.get("state"):
            torch.set_num_threads(1)
            class _WideMLP(torch.nn.Module):
                def __init__(self, d):
                    super().__init__()
                    self.net = torch.nn.Sequential(
                        torch.nn.Linear(d, 256), torch.nn.BatchNorm1d(256),
                        torch.nn.GELU(), torch.nn.Dropout(0.25),
                        torch.nn.Linear(256, 128), torch.nn.BatchNorm1d(128),
                        torch.nn.GELU(), torch.nn.Dropout(0.2),
                        torch.nn.Linear(128, 64), torch.nn.BatchNorm1d(64),
                        torch.nn.GELU(), torch.nn.Linear(64, 1))

                def forward(self, x):
                    return self.net(x).squeeze(-1)

            net = _WideMLP(int(mlp["in_dim"]))
            net.load_state_dict(mlp["state"])
            net.eval()
            with torch.no_grad():
                p_m = float(torch.sigmoid(net(torch.from_numpy(X)))[0])
        ps = [p_l, p_x, p_b3] + ([p_m] if p_m is not None else [])
        p_avg = float(np.mean(ps))
        thrs = art.get("thresholds") or {}
        thr = float(thrs.get("avg", 0.5))
        thr1 = float(thrs.get("y_big1", 0.43))
        p_up = float(p3[1]); p_dn = float(p3[2])
        side = "UP" if p_up >= p_dn else "DOWN"
        return {
            "p_big": round(p_avg, 4), "big_move": bool(p_avg >= thr),
            "threshold": round(thr, 2), "p_big_lgb": round(p_l, 4),
            "p_big_xgb": round(p_x, 4), "p_big_mlp": round(p_m, 4) if p_m is not None else None,
            "p_big3": round(p_b3, 4), "p_big1": round(p_b1, 4),
            # >=1% move target: 86.6% out-of-sample accuracy at this validation threshold
            "big_move_1pct": bool(p_b1 >= thr1), "big_move_1pct_threshold": round(thr1, 2),
            # high-confidence calls: 85.5% precision on 691 OOS calls with p_big >= 0.80 (small sample)
            "high_conf_big_move": bool(p_avg >= 0.80), "high_conf_threshold": 0.80,
            "p_up_big": round(p_up, 4), "p_down_big": round(p_dn, 4),
            "direction": side, "signal": ("LONG" if side == "UP" else "SHORT") if p_avg >= thr else "NONE",
        }

    @staticmethod
    def _fast_numeric(ctx, num_cols):
        """Maps the live context onto the 39 v2 numeric features; missing bar fields become 0
        or the closest derivable value (basic mode), unless the caller passes them in."""
        c = dict(_DEFAULT_CONTEXT)
        c.update(ctx or {})
        rvol = min(max(float(c.get("rvol") or 0.0), 0.0), 20.0)
        entry = float(c.get("entry") or 0.0)
        j1 = float(c.get("jump1") or 0.0)
        j5 = float(c.get("jump5") or 0.0)
        ret5 = float(c.get("ret5_pre") or (j5 if j5 else j5))
        ret20 = float(c.get("ret20_pre") or 0.0)
        nj5 = float(c.get("nifty_jump5") or 0.0)
        nj30 = float(c.get("nifty_jump30") or 0.0)
        derived = {
            "rvol_log": float(np.log1p(rvol)),
            "tmin_norm": float(c.get("tmin") or 0) / 1440.0,
            "entry_log": float(np.log(max(entry, 1.0))) if entry > 1.0 else 0.0,
            "r1_pre": j1, "r20_pre": ret20,
            "vol20_std": float(c.get("stock_vol20") or 0.0),
            "ret5_pre": ret5,
            "rel_r5": ret5 - nj5, "rel_r20": ret20 - nj30,
        }
        vals = []
        for col in num_cols:
            v = (ctx or {}).get(col)
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                v = derived.get(col)
            if v is None:
                v = c.get(col, 0.0)
            try:
                fv = float(v)
            except Exception:
                fv = 0.0
            if not np.isfinite(fv):
                fv = 0.0
            vals.append(fv)
        return np.asarray(vals, dtype=np.float32)

    def _fast_read(self, ctx, row, event_type):
        fast = self._load_fast()
        if not fast:
            return {}
        num = self._fast_numeric(ctx, fast["num_cols"])
        scaler = fast["pack"]["scaler"]
        num = (num - scaler.mean_.astype(np.float32)) / scaler.scale_.astype(np.float32)
        cats = fast["pack"]["cats"]
        parts = []
        for c in fast["cat_cols"]:
            names = cats.get(c) or []
            idx = {k: i for i, k in enumerate(names)}
            v = np.zeros(len(names), dtype=np.float32)
            j = idx.get(str(row.get(c, "OTHER")))
            if j is not None:
                v[j] = 1.0
            parts.append(v)
        X = np.concatenate([num] + parts).astype(np.float32)[None, :]
        models = fast["models"]
        p_big = float(models["y_big"].predict_proba(X)[0, 1])
        has_bars = any(k in (ctx or {}) for k in ("range1", "atr20", "body", "vol1_ratio", "vol5_ratio"))
        thr = fast.get("threshold_big_full" if has_bars else "threshold_big_basic", 0.5)
        out = {
            "p_big_move": round(p_big, 4), "big_move": bool(p_big >= thr),
            "big_move_threshold": round(float(thr), 3),
            "big_move_basis": "full_bars" if has_bars else "basic_context",
        }
        return out

    # ── feature assembly ────────────────────────────────────────────────────
    @staticmethod
    def _cat_block(row, cats, cat_cols):
        parts = []
        for c in cat_cols:
            names = cats.get(c) or []
            idx = {k: i for i, k in enumerate(names)}
            v = np.zeros(len(names), dtype=np.float32)
            j = idx.get(str(row.get(c, "UNKNOWN")))
            if j is not None:
                v[j] = 1.0
            parts.append(v)
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)

    def _ml_features(self, ml, row):
        text = row["text"]
        Xw = ml["word"].transform([text])
        Xc = ml["char"].transform([text])
        num = ml["num_scaler"].transform(_num_row(row, ml["num_cols"])[None, :])[0]
        cat = self._cat_block(row, ml["cats"], ml["cat_cols"])
        return Xw, Xc, num.astype(np.float32), cat

    @staticmethod
    def _svd_fast(ml, Xw, Xc):
        """Exact SVD projection over the non-zero features only (~0.2 ms vs ~20 ms)."""
        comp = ml["svd"].components_
        nw = len(ml["word"].vocabulary_)
        out = np.zeros(comp.shape[0], dtype=np.float64)
        if Xw.nnz:
            out += comp[:, Xw.indices] @ Xw.data
        if Xc.nnz:
            out += comp[:, nw + Xc.indices] @ Xc.data
        return out

    @staticmethod
    def _lr_fast(ml, Xw, Xc, num, cat):
        """Logistic regression score from the saved weights, without rebuilding a sparse row."""
        coef = ml["lr"].coef_[0]
        nw = len(ml["word"].vocabulary_)
        nc = len(ml["char"].vocabulary_)
        s = float(ml["lr"].intercept_[0])
        if Xw.nnz:
            s += float(coef[:nw][Xw.indices] @ Xw.data)
        if Xc.nnz:
            s += float(coef[nw:nw + nc][Xc.indices] @ Xc.data)
        s += float(coef[nw + nc:] @ np.concatenate([num, cat]).astype(np.float64))
        return 1.0 / (1.0 + np.exp(-s))

    # ── public API ──────────────────────────────────────────────────────────
    def read(self, title: str, kind: str = "", context: Optional[Dict[str, Any]] = None,
             use_dl: bool = True, legacy: bool = False) -> Dict[str, Any]:
        """Reads one headline. Returns a compact read + model probabilities."""
        title = str(title or "").strip()[:600]
        kind = str(kind or "").strip()[:120]
        text = f"{kind} | {title}" if kind else title
        event_type = read_event_type(kind, title)
        pos_hits, neg_hits = read_polarity(f"{kind} {title}")
        ctx = dict(_DEFAULT_CONTEXT)
        if context:
            ctx.update(context)
        ctx.update({"pos_hits": pos_hits, "neg_hits": neg_hits})
        row = {
            "text": text, "event_type": event_type, "sector_group": str(ctx.get("sector_group") or "UNKNOWN"),
            "mat": str(ctx.get("mat") or "OTHER"), "pos_hits": pos_hits, "neg_hits": neg_hits,
        }
        row.update({k: ctx.get(k, 0.0) for k in ("jump1", "jump5", "ret5_pre", "ret20_pre", "rvol",
                                                 "stock_vol20", "day_pos", "tmin", "dow",
                                                 "nifty_jump5", "nifty_jump30", "nifty_vol20", "entry")})
        out: Dict[str, Any] = {
            "event_type": event_type,
            "polarity": "POS" if pos_hits > neg_hits else ("NEG" if neg_hits > pos_hits else "NEUTRAL"),
            "pos_hits": pos_hits, "neg_hits": neg_hits,
            "p_up": None, "p_logreg": None, "p_dl": None, "expected_move_pct": None,
            "direction": "NEUTRAL", "signal": "NONE", "confidence": 0.0,
            "threshold": 0.6, "model": None, "ms": None,
        }
        t0 = time.perf_counter()
        ml = self._load_ml()
        if ml is not None:
            Xw, Xc, num, cat = self._ml_features(ml, row)
            S = self._svd_fast(ml, Xw, Xc)
            G = np.concatenate([S, num, cat]).reshape(1, -1).astype(np.float32)
            p_gb = float(ml["lgbm"].predict_proba(G)[0, 1])
            pred_move = float(ml["reg"].predict(G)[0])
            p_lr = float(self._lr_fast(ml, Xw, Xc, num, cat))
            thr = float(ml["thresholds"].get("lightgbm", 0.58))
            out.update({
                "p_up": round(p_gb, 4), "p_logreg": round(p_lr, 4),
                "expected_move_pct": round(pred_move, 3),
                "threshold": thr, "model": "lightgbm",
                "confidence": round(abs(p_gb - 0.5) * 2.0, 3),
            })
            if p_gb >= thr:
                out["direction"], out["signal"] = "UP", "LONG"
            elif p_gb <= (1.0 - thr):
                out["direction"], out["signal"] = "DOWN", "SHORT"
        if use_dl:
            dl = self._load_dl()
            if dl is not None:
                import torch
                bundle = dl
                # numeric + one-hot with the DL scaler/cat lists
                num = (np.asarray(_num_row(row, bundle["num_cols"]), dtype=np.float32)
                       - np.asarray(bundle["num_scaler_mean"], dtype=np.float32)) / \
                      np.asarray(bundle["num_scaler_scale"], dtype=np.float32)
                cat = self._cat_block(row, bundle["cats"], bundle["cat_cols"])
                feats = np.concatenate([num, cat]).astype(np.float32)[None, :]
                ids = [bundle["vocab"].get(w, 0) for w in _TOK_RE.findall(text.lower())[:int(bundle["max_len"])]]
                arr = np.zeros((1, int(bundle["max_len"])), dtype=np.int64)
                if ids:
                    arr[0, :len(ids)] = ids
                with torch.no_grad():
                    p_dl = float(torch.sigmoid(bundle["_model"](torch.from_numpy(arr),
                                                                torch.from_numpy(feats)))[0])
                out["p_dl"] = round(p_dl, 4)
        out["trade_read"] = self.trade_read(ctx)
        try:
            out.update(self._fast_read(ctx, row, event_type))
        except Exception:
            pass
        # newest models first: wide v5 and path-move v5 share one feature row (same pack)
        try:
            a5 = self._load_wide5(); am = self._load_move5()
            X5 = self._wide_v3_X(a5, title, kind, row, ctx) if a5 else None
            out["wide_v5"] = self._wide_art_read(a5, title, kind, row, ctx, X=X5) if a5 else {}
            out["path_move_v5"] = self._move5_read(title, kind, row, ctx, X=X5) if am else {}
        except Exception as exc:
            out["wide_v5"] = {"error": str(exc)[:200]}
            out["path_move_v5"] = {"error": str(exc)[:200]}
        # older models only on request (they add ~40 ms per call)
        if legacy:
            try:
                out["wide_v2"] = self._wide_read(title, kind, row, ctx)
            except Exception as exc:
                out["wide_v2"] = {"error": str(exc)[:200]}
            try:
                out["wide_v3"] = self._wide_v3_read(title, kind, row, ctx)
            except Exception as exc:
                out["wide_v3"] = {"error": str(exc)[:200]}
            try:
                out["wide_v4"] = self._wide4_read(title, kind, row, ctx)
            except Exception as exc:
                out["wide_v4"] = {"error": str(exc)[:200]}
        out["ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
        return out

    @staticmethod
    def trade_read(ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Validated price-reaction rule (the part that survived out-of-time tests).

        Measured on 13,213 NSE filing events (Jun 2025 - Oct 2026, 30-min hold, cost 0.06%,
        1.5% stop):
          SHORT  jump1 <= -0.3% and RVOL >= 3x : train n=298 PF 1.27 avg +0.20% | test n=205 PF 1.29 avg +0.21%
          SHORT* jump1 <= -1.0% and RVOL >= 3x : train n=92  PF 1.47 avg +0.40% | test n=89  PF 1.48 avg +0.41%
          LONG   positive wording and jump5 <= -1%: train n=66 PF 1.39 avg +0.31% | test n=59 PF 1.73 avg +0.64%
        No reaction context (pre-news) -> NONE: wait for the price reaction before acting.
        """
        c = ctx or {}
        try:
            j1 = float(c.get("jump1") or 0.0)
            j5 = float(c.get("jump5") or 0.0)
            rv = float(c.get("rvol") or 0.0)
            pos = int(c.get("pos_hits") or 0)
            neg = int(c.get("neg_hits") or 0)
        except Exception:
            return {"signal": "NONE", "rule": None, "reason": "bad context"}
        if not any(k in c for k in ("jump1", "jump5", "rvol")):
            return {"signal": "NONE", "rule": None, "reason": "no price reaction context yet"}
        if j1 <= -0.3 and rv >= 3.0:
            strong = j1 <= -1.0
            return {"signal": "SHORT", "strength": "strong" if strong else "normal",
                    "rule": "fast-drop+rvol3", "expected_net_pct": 0.41 if strong else 0.21,
                    "history": "train/test avg net +0.41%/+0.41%" if strong else "train/test avg net +0.20%/+0.21%"}
        if pos > neg and j5 <= -1.0:
            return {"signal": "LONG", "strength": "normal", "rule": "positive-news-dip",
                    "expected_net_pct": 0.31, "history": "train/test avg net +0.31%/+0.64%"}
        return {"signal": "NONE", "rule": None, "reason": "no rule matched"}

    def read_many(self, rows, use_dl: bool = True):
        return [self.read(r.get("title", ""), r.get("kind", ""), r, use_dl=use_dl) for r in rows]


news_ml_reader = NewsMLReader()
