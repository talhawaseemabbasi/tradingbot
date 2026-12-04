"""V2 machine-learning studies (all chronological; every transform fit on training data only).

* S  - predictive-signal study: does any model predict forward returns out of sample? (IC per block)
* F1 - direct AI strategies: calibrated classifier P(net>0) or LightGBM regression of net return
* F2 - meta-labelling: deterministic families propose trades; a calibrated model accepts or rejects them
"""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from trademind.research.engine import Market, dedupe_overlaps
from trademind.research.simulator import CostModel, outcomes, select_non_overlapping, sized_return, trades_frame
from trademind.research.strategies_v2 import FAMILIES, STOP_BOUNDS, Signals, permissive, signals

warnings.filterwarnings("ignore", category=UserWarning)
REGIME_COLS = ["reg_gate", "reg_vol", "reg_strength"]


# ---------------------------------------------------------------------------------------------- helpers
def design(frame: pd.DataFrame, feature_cols: list[str]) -> pd.DataFrame:
    X = frame[feature_cols].astype("float32").copy()
    for c in REGIME_COLS:
        for v in sorted(frame[c].dropna().unique()):
            X[f"{c}={v}"] = (frame[c] == v).astype("float32")
    return X


def prune_redundant(X: pd.DataFrame, threshold: float = 0.95, sample: int = 5000, seed: int = 0) -> list[str]:
    """Drop the later of any feature pair with |Spearman| > threshold (computed on TRAINING rows only)."""
    s = X.sample(min(len(X), sample), random_state=seed) if len(X) > sample else X
    corr = s.rank().corr().abs().to_numpy()
    cols = list(X.columns)
    drop: set[str] = set()
    for i in range(len(cols)):
        if cols[i] in drop:
            continue
        for j in range(i + 1, len(cols)):
            if cols[j] not in drop and np.isfinite(corr[i, j]) and corr[i, j] > threshold:
                drop.add(cols[j])
    return [c for c in cols if c not in drop]


def make_model(kind: str, task: str = "clf") -> Any:
    if kind == "logistic":
        return LogisticRegression(C=1.0, max_iter=2000)
    if kind == "random_forest":
        from sklearn.ensemble import RandomForestClassifier
        return RandomForestClassifier(n_estimators=200, max_depth=6, min_samples_leaf=50, n_jobs=4, random_state=42)
    if kind == "lightgbm":
        from lightgbm import LGBMClassifier, LGBMRegressor
        params = dict(n_estimators=200, learning_rate=0.03, num_leaves=15, min_child_samples=50, subsample=0.8,
                      subsample_freq=1, colsample_bytree=0.8, random_state=42, n_jobs=4, verbose=-1, deterministic=True,
                      force_row_wise=True)
        return LGBMClassifier(**params) if task == "clf" else LGBMRegressor(**params)
    if kind == "xgboost":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=200, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                             random_state=42, n_jobs=4, eval_metric="logloss")
    raise ValueError(kind)


class Prepared:
    """Median imputation + (for linear models) standardisation, fit on the training rows only."""

    def __init__(self, X: pd.DataFrame, scale: bool) -> None:
        self.cols = list(X.columns)
        self.med = X.median()
        self.scaler = StandardScaler().fit(X.fillna(self.med)) if scale else None

    def __call__(self, X: pd.DataFrame) -> np.ndarray:
        Z = X[self.cols].fillna(self.med).to_numpy(dtype=float)
        return self.scaler.transform(Z) if self.scaler is not None else Z


def fit_calibrated(kind: str, X: pd.DataFrame, y: np.ndarray) -> tuple[Any, Prepared, IsotonicRegression]:
    """Fit on the first 80% (chronological), isotonic calibration on the last 20%."""
    cut = int(len(X) * 0.8)
    prep = Prepared(X.iloc[:cut], scale=(kind == "logistic"))
    m = make_model(kind)
    m.fit(prep(X.iloc[:cut]), y[:cut])
    raw = m.predict_proba(prep(X.iloc[cut:]))[:, 1]
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(raw, y[cut:])
    return m, prep, iso


def importances(kind: str, model: Any, cols: list[str]) -> dict[str, float]:
    if kind == "logistic":
        v = np.abs(model.coef_[0])
    else:
        v = np.asarray(getattr(model, "feature_importances_", np.zeros(len(cols))), dtype=float)
    tot = v.sum() or 1.0
    return {c: float(x / tot) for c, x in zip(cols, v, strict=True)}


# ---------------------------------------------------------------------------------------------- F2 meta-labelling
def meta_candidates(market: Market, cost: CostModel) -> pd.DataFrame:
    """Candidate trades from each family's permissive config (per family one position per pair)."""
    rows = []
    for fam in FAMILIES:
        cfg = permissive(fam)
        for pair, fr in market.frames.items():
            s = signals(cfg, fr, market.tf)
            bars = np.flatnonzero(s.entry & np.isfinite(s.stop))
            o = outcomes(fr["open"].to_numpy(float), fr["high"].to_numpy(float), fr["low"].to_numpy(float),
                         fr["close"].to_numpy(float), s, bars, cost)
            take = select_non_overlapping(o)
            t = trades_frame(o, take, fr["date"], market.tf, pair, fam)
            t["family"] = fam
            rows.append(t)
    c = pd.concat(rows, ignore_index=True)
    c["r"] = sized_return(c["ret_net"], c["stop_frac"], cost.per_side)
    for col in ("reg_gate", "reg_vol", "reg_strength", "reg_trend"):
        c[col] = [market.frames[p][col].to_numpy()[b] for p, b in zip(c["pair"], c["signal_bar"], strict=True)]
    c["gate"] = c["reg_gate"]
    c["vol"] = c["reg_vol"]
    c["strength"] = c["reg_strength"]
    return c.sort_values("signal_time").reset_index(drop=True)


def meta_features(cands: pd.DataFrame, market: Market) -> pd.DataFrame:
    parts = []
    for pair, g in cands.groupby("pair", sort=False):
        fr = market.frames[pair]
        X = fr.loc[g["signal_bar"].to_numpy(), market.feature_cols].copy()
        X.index = g.index
        parts.append(X)
    X = pd.concat(parts).loc[cands.index].astype("float32")
    for fam in FAMILIES:
        X[f"fam={fam}"] = (cands["family"] == fam).astype("float32")
    for c in REGIME_COLS:
        for v in sorted(cands[c].dropna().unique()):
            X[f"{c}={v}"] = (cands[c] == v).astype("float32")
    X["stop_frac"] = cands["stop_frac"].astype("float32")
    return X


def run_meta(cands: pd.DataFrame, X: pd.DataFrame, kind: str, blks: list[tuple[pd.Timestamp, pd.Timestamp]],
             embargo_days: int, window_days: int, margin: float = 0.05, min_train: int = 200) -> dict[str, Any]:
    emb, win = pd.Timedelta(days=embargo_days), pd.Timedelta(days=window_days)
    y_all = (cands["ret_net"] > 0).astype(int).to_numpy()
    accepted, unfiltered, folds = [], [], []
    for b0, b1 in blks:
        tr = cands.index[(cands["signal_time"] >= b0 - win) & (cands["exit_time"] < b0 - emb)]
        te = cands.index[(cands["signal_time"] >= b0) & (cands["signal_time"] < b1)]
        base = cands.loc[te].copy()
        base["block"] = str(b0.date())
        unfiltered.append(base)
        if len(te) == 0:
            continue
        ytr = y_all[tr]
        if len(tr) < min_train or ytr.min() == ytr.max():
            folds.append({"block": str(b0.date()), "status": "abstain_insufficient_training", "n_train": int(len(tr))})
            continue
        cols = prune_redundant(X.loc[tr])
        model, prep, iso = fit_calibrated(kind, X.loc[tr, cols], ytr)
        rtr = cands.loc[tr, "r"].to_numpy()
        aw, al = rtr[rtr > 0].mean() if (rtr > 0).any() else 0.0, -rtr[rtr <= 0].mean() if (rtr <= 0).any() else 0.0
        p_star = al / (aw + al) if (aw + al) > 0 else 0.5
        p = iso.predict(model.predict_proba(prep(X.loc[te, cols]))[:, 1])
        yte = y_all[te]
        fold = {"block": str(b0.date()), "status": "ok", "n_train": int(len(tr)), "n_test": int(len(te)),
                "n_features": len(cols), "breakeven_p": float(p_star), "threshold": float(p_star + margin),
                "accepted": int((p >= p_star + margin).sum()),
                "brier": float(brier_score_loss(yte, p)), "base_rate_test": float(yte.mean()),
                "brier_climatology": float(brier_score_loss(yte, np.full(len(yte), ytr.mean()))),
                "log_loss": float(log_loss(yte, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1])),
                "auc": float(roc_auc_score(yte, p)) if 0 < yte.mean() < 1 else None,
                "importances": importances(kind, model, cols)}
        folds.append(fold)
        acc = base[p >= p_star + margin].copy()
        acc["p_win"] = p[p >= p_star + margin]
        accepted.append(acc)
    acc_df = dedupe_overlaps(pd.concat(accepted, ignore_index=True)) if accepted else pd.DataFrame()
    base_df = dedupe_overlaps(pd.concat(unfiltered, ignore_index=True)) if unfiltered else pd.DataFrame()
    return {"accepted": acc_df, "unfiltered": base_df, "folds": folds}


# ---------------------------------------------------------------------------------------------- F1 direct
def forward_net(fr: pd.DataFrame, h: int, cost: CostModel) -> np.ndarray:
    o = fr["open"].to_numpy(float)
    e = np.roll(o, -1)
    x = np.roll(o, -(1 + h))
    r = (x * (1 - cost.per_side)) / (e * (1 + cost.per_side)) - 1
    r[-(1 + h):] = np.nan
    return r


def run_direct(market: Market, h: int, kind: str, blks: list[tuple[pd.Timestamp, pd.Timestamp]], embargo_days: int,
               window_days: int, cost: CostModel) -> dict[str, Any]:
    """kind: 'logistic' (calibrated P(net>0) >= 0.55) or 'lightgbm_reg' (predicted net return > 0.001)."""
    emb, win = pd.Timedelta(days=embargo_days), pd.Timedelta(days=window_days)
    trades, folds = [], []
    rows = []
    for pair, fr in market.frames.items():
        X = design(fr, market.feature_cols)
        d = pd.DataFrame({"pair": pair, "bar": np.arange(len(fr)), "date": fr["date"], "y": forward_net(fr, h, cost)})
        d["label_time"] = fr["date"] + (h + 2) * (fr["date"].iloc[1] - fr["date"].iloc[0])
        rows.append((pair, fr, X, d))
    for b0, b1 in blks:
        trX, trY, te = [], [], []
        for pair, fr, X, d in rows:
            m_tr = (d["date"] >= b0 - win) & (d["label_time"] < b0 - emb) & d["y"].notna()
            trX.append(X[m_tr])
            trY.append(d.loc[m_tr, "y"].to_numpy())
            te.append((pair, fr, X, d, ((d["date"] >= b0) & (d["date"] < b1)).to_numpy()))
        Xtr = pd.concat(trX)
        ytr = np.concatenate(trY)
        if len(Xtr) < 2000:
            folds.append({"block": str(b0.date()), "status": "abstain_insufficient_training"})
            continue
        cols = prune_redundant(Xtr)
        if kind == "logistic":
            model, prep, iso = fit_calibrated("logistic", Xtr[cols], (ytr > 0).astype(int))
        else:
            prep = Prepared(Xtr[cols], scale=False)
            model = make_model("lightgbm", "reg")
            model.fit(prep(Xtr[cols]), ytr)
        n_acc = 0
        for pair, fr, X, _d, mask in te:
            if not mask.any():
                continue
            Z = prep(X.loc[mask, cols])
            if kind == "logistic":
                score = iso.predict(model.predict_proba(Z)[:, 1])
                ok = score >= 0.55
            else:
                score = model.predict(Z)
                ok = score > 0.001
            entry = np.zeros(len(fr), dtype=bool)
            entry[np.flatnonzero(mask)[ok]] = True
            lo, hi = STOP_BOUNDS[market.tf]
            stop = np.clip(2.0 * fr["atr_pct"].to_numpy(float), lo, hi)
            s = Signals(entry, None, stop, None, h, f"F1|{h}")
            bars = np.flatnonzero(entry & np.isfinite(stop))
            o = outcomes(fr["open"].to_numpy(float), fr["high"].to_numpy(float), fr["low"].to_numpy(float),
                         fr["close"].to_numpy(float), s, bars, cost)
            take = select_non_overlapping(o)
            t = trades_frame(o, take, fr["date"], market.tf, pair, f"F1_{kind}_h{h}")
            t["block"] = str(b0.date())
            for col, src in (("gate", "reg_gate"), ("vol", "reg_vol"), ("strength", "reg_strength")):
                t[col] = fr[src].to_numpy()[t["signal_bar"].to_numpy()] if len(t) else []
            trades.append(t)
            n_acc += int(ok.sum())
        folds.append({"block": str(b0.date()), "status": "ok", "n_train": int(len(Xtr)), "signals": n_acc,
                      "n_features": len(cols)})
    df = pd.concat(trades, ignore_index=True) if trades else pd.DataFrame()
    if len(df):
        df["r"] = sized_return(df["ret_net"], df["stop_frac"], cost.per_side)
    return {"trades": dedupe_overlaps(df) if len(df) else df, "folds": folds}


# ---------------------------------------------------------------------------------------------- S signal study
def signal_study(market: Market, h: int, kind: str, blks: list[tuple[pd.Timestamp, pd.Timestamp]], embargo_days: int,
                 window_days: int, subsample: int = 1, hurdle: float = 0.003) -> dict[str, Any]:
    emb, win = pd.Timedelta(days=embargo_days), pd.Timedelta(days=window_days)
    per_block = []
    data = []
    for _pair, fr in market.frames.items():
        o = fr["open"].to_numpy(float)
        y = np.log(np.roll(o, -(1 + h)) / np.roll(o, -1))
        y[-(1 + h):] = np.nan
        step = fr["date"].iloc[1] - fr["date"].iloc[0]
        d = pd.DataFrame({"date": fr["date"], "y": y, "label_time": fr["date"] + (h + 2) * step})
        data.append((design(fr, market.feature_cols), d))
    for b0, b1 in blks:
        Xtr = pd.concat([X[(d["date"] >= b0 - win) & (d["label_time"] < b0 - emb) & d["y"].notna()].iloc[::subsample]
                         for X, d in data])
        ytr = np.concatenate([d.loc[(d["date"] >= b0 - win) & (d["label_time"] < b0 - emb) & d["y"].notna(), "y"]
                              .to_numpy()[::subsample] for X, d in data])
        if len(Xtr) < 2000:
            continue
        cols = prune_redundant(Xtr)
        prep = Prepared(Xtr[cols], scale=(kind == "ridge"))
        if kind == "ridge":
            m = Ridge(alpha=1.0).fit(prep(Xtr[cols]), ytr)
        else:
            from lightgbm import LGBMRegressor
            m = LGBMRegressor(n_estimators=100, learning_rate=0.05, num_leaves=15, min_child_samples=100,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=42, n_jobs=4,
                              verbose=-1).fit(prep(Xtr[cols]), ytr)
        preds, ys = [], []
        for X, d in data:
            mk = (d["date"] >= b0) & (d["date"] < b1) & d["y"].notna()
            if mk.any():
                preds.append(m.predict(prep(X.loc[mk, cols])))
                ys.append(d.loc[mk, "y"].to_numpy())
        if not preds:
            continue
        p, yy = np.concatenate(preds), np.concatenate(ys)
        ic = sps.spearmanr(p, yy).statistic if len(p) > 10 else np.nan
        hit = p > hurdle
        per_block.append({"block": str(b0.date()), "n": int(len(p)), "ic": float(ic),
                          "n_above_hurdle": int(hit.sum()),
                          "mean_ret_above_hurdle_net": float(yy[hit].mean() - hurdle) if hit.any() else None})
    ics = np.array([b["ic"] for b in per_block if np.isfinite(b["ic"])])
    t = float(ics.mean() / (ics.std(ddof=1) / np.sqrt(len(ics)))) if len(ics) > 2 and ics.std(ddof=1) > 0 else None
    p = float(1 - sps.t.cdf(t, len(ics) - 1)) if t is not None else None
    hits = [b for b in per_block if b["mean_ret_above_hurdle_net"] is not None]
    n_hit = sum(b["n_above_hurdle"] for b in hits)
    hurdle_mean = (sum(b["mean_ret_above_hurdle_net"] * b["n_above_hurdle"] for b in hits) / n_hit) if n_hit else None
    return {"mean_ic": float(ics.mean()) if len(ics) else None, "ic_t": t, "p_value": p, "blocks": per_block,
            "share_positive_ic": float((ics > 0).mean()) if len(ics) else None,
            "rows_above_cost_hurdle": n_hit, "net_mean_above_hurdle": hurdle_mean}
