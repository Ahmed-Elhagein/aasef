"""AASEF ML core: normal-behaviour models (NBM) for a Vestas V52 turbine.

Idea: learn what a HEALTHY turbine does (expected power, expected temperatures),
then flag sustained deviations (residuals). An alert is evidence for review,
NOT a confirmed fault.
"""
import json, warnings
import numpy as np, pandas as pd, joblib
from pathlib import Path
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest
from sklearn.metrics import mean_absolute_error

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
DATA, ART = ROOT / "data", ROOT / "backend" / "ml" / "artifacts"
ART.mkdir(parents=True, exist_ok=True)

# Vestas V52 constants (same as the evaluation notebook)
AREA, P_RATED, CUT_IN, R_AIR, P_ATM = 2124.0, 850.0, 4.0, 287.05, 101325.0
TRAIN_END, VAL_YEARS, TEST_YEARS = 2011, (2012, 2013), (2014, 2015)

POWER_FEATS = ["WindSpeed", "StdDevWindSpeed", "WindDirRel", "EnvirTemp", "rho", "V_corr", "TI", "cos_yaw"]
THERM_FEATS = ["Power", "P_roll1h", "P_roll3h", "P_roll12h", "EnvirTemp", "WindSpeed"]
# Generator models also see nacelle temperature: it cut validation MAE 3.7->3.0 (winding) and 5.9->4.7 (bearing)
# but hurt the gearbox-oil model (1.1->1.8), so only the generator channels use it.
THERM_FEATS_GEN = THERM_FEATS + ["NacelTemp"]
CHANNELS = {  # channel -> (target column, feature list)
    "Power": ("Power", POWER_FEATS),
    "GearOilTemp": ("GearOilTemp", THERM_FEATS),
    "GearBearTemp": ("GearBearTemp", THERM_FEATS),
    "GenWindingTemp": ("GenWindingTemp", THERM_FEATS_GEN),
    "GenBearTemp": ("GenBearTemp", THERM_FEATS_GEN),
}
# Generator temperatures show a ~-15 degC level shift across a data gap in early 2011
# (probable maintenance / sensor change). Their models are trained and scored only after it.
CHANNEL_START = {"GenWindingTemp": "2011-04-01", "GenBearTemp": "2011-04-01"}
TEMP_RANGES = {"GearOilTemp": (0, 120), "GearBearTemp": (0, 130), "GenPh1Temp": (0, 200),
               "GenPh2Temp": (0, 200), "GenPh3Temp": (0, 200), "GenBearTemp": (0, 150)}


# ---------------------------------------------------------------- data
def load_clean(path=DATA / "scada.parquet") -> pd.DataFrame:
    df = pd.read_parquet(path).drop_duplicates("Timestamps").sort_values("Timestamps")
    df = df.drop(columns=["GenTemp"])  # constant 999 in the whole file = dead sensor
    ok = (df.WindSpeed.between(0, 30) & df.Power.between(-20, P_RATED * 1.05)
          & df.StdDevWindSpeed.between(0, 10) & df.WindDirRel.between(-180, 180)
          & df.EnvirTemp.between(-20, 45) & (df.RotorRPM <= 31.4))
    df = df[ok].copy()
    for c, (lo, hi) in TEMP_RANGES.items():       # invalid thermal readings -> NaN (per channel)
        df.loc[~df[c].between(lo, hi), c] = np.nan
    return df.set_index("Timestamps")


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["rho"] = P_ATM / (R_AIR * (d.EnvirTemp + 273.15))
    d["V_corr"] = d.WindSpeed * (d.rho / 1.225) ** (1 / 3)
    d["TI"] = d.StdDevWindSpeed / d.WindSpeed.clip(lower=0.5)
    d["cos_yaw"] = np.cos(np.deg2rad(d.WindDirRel))
    for name, w in [("P_roll1h", "1h"), ("P_roll3h", "3h"), ("P_roll12h", "12h")]:
        d[name] = d.Power.rolling(w, min_periods=2).mean()   # thermal inertia
    d["GenWindingTemp"] = d[["GenPh1Temp", "GenPh2Temp", "GenPh3Temp"]].mean(axis=1)
    d["op"] = (d.WindSpeed > CUT_IN) & (d.Power > 0)          # normal operation only
    d["year"] = d.index.year
    return d


def split(d):
    op = d[d.op]
    return op[op.year <= TRAIN_END], op[op.year.isin(VAL_YEARS)], op[op.year.isin(TEST_YEARS)]


# ---------------------------------------------------------------- models
def fit_nbm(d: pd.DataFrame):
    """Fit one gradient-boosting NBM per channel on TRAIN; pick #iterations on VALIDATION."""
    train, val, test = split(d)
    models, stats, report = {}, {}, {}
    for ch, (target, feats) in CHANNELS.items():
        tr, va, te = [x.dropna(subset=feats + [target]) for x in (train, val, test)]
        if ch in CHANNEL_START:
            tr = tr[tr.index >= CHANNEL_START[ch]]
        gb = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                           early_stopping=False, random_state=0).fit(tr[feats], tr[target])
        curve = [mean_absolute_error(va[target], p) for p in gb.staged_predict(va[feats])]
        n = int(np.argmin(curve)) + 1
        m = HistGradientBoostingRegressor(max_iter=n, learning_rate=0.05, max_leaf_nodes=31,
                                          early_stopping=False, random_state=0).fit(tr[feats], tr[target])
        res_va = va[target] - m.predict(va[feats])
        med = float(res_va.median()); mad = float(1.4826 * (res_va - med).abs().median())
        models[ch], stats[ch] = m, {"median": med, "mad": mad}
        report[ch] = {"iterations": n, "val_MAE": round(mean_absolute_error(va[target], m.predict(va[feats])), 3),
                      "test_MAE": round(mean_absolute_error(te[target], m.predict(te[feats])), 3),
                      "test_bias": round(float((m.predict(te[feats]) - te[target]).mean()), 3),
                      "unit": "kW" if ch == "Power" else "degC"}
    return models, stats, report


def channel_scores(d: pd.DataFrame, models, stats, smooth="6h"):
    """Expected, residual, robust z, smoothed z for every channel (operating rows only)."""
    out = {}
    op = d[d.op]
    for ch, (target, feats) in CHANNELS.items():
        ok = op.dropna(subset=feats + [target])
        if ch in CHANNEL_START:
            ok = ok[ok.index >= CHANNEL_START[ch]]
        exp = pd.Series(models[ch].predict(ok[feats]), index=ok.index)
        if ch == "Power":
            exp = exp.clip(0, P_RATED)
        res = ok[target] - exp
        z = (res - stats[ch]["median"]) / stats[ch]["mad"]
        sm_w = smooth.get(ch, "6h") if isinstance(smooth, dict) else smooth
        sm = z.rolling(sm_w, min_periods=6).mean()
        out[ch] = pd.DataFrame({"actual": ok[target], "expected": exp, "residual": res, "z": z, "z_smooth": sm})
    return out


# ---------------------------------------------------------------- events
def events_from_score(score: pd.Series, thr: float, two_sided=True, max_gap="12h", min_span="3h", min_n=12):
    """Group consecutive flagged timestamps into events."""
    s = score.dropna()
    flag = s.abs() > thr if two_sided else s > thr
    t = s.index[flag.values]
    if len(t) == 0:
        return []
    gaps = pd.Series(t[1:] - t[:-1])
    breaks = np.where(gaps > pd.Timedelta(max_gap))[0] + 1
    evs = []
    for g in np.split(np.arange(len(t)), breaks):
        a, b = t[g[0]], t[g[-1]]
        if len(g) >= min_n and (b - a) >= pd.Timedelta(min_span):
            seg = s.loc[a:b]
            evs.append({"start": a, "end": b, "n": int(len(g)),
                        "peak": float(seg.loc[seg.abs().idxmax()]), "peak_time": seg.abs().idxmax()})
    return evs


def calibrate_threshold(score, val_mask_years=VAL_YEARS, max_events=12, grid=None, two_sided=True):
    """Smallest threshold giving <= max_events events on validation (<=0.5 false alerts/month)."""
    grid = grid if grid is not None else np.arange(1.5, 12.01, 0.25)
    v = score[score.index.year.isin(val_mask_years)]
    for thr in grid:
        if len(events_from_score(v, thr, two_sided)) <= max_events:
            return float(thr)
    return float(grid[-1])


def merge_events(ch_events, gap="24h"):
    """Merge channel events at most `gap` apart into turbine-level alerts. When a channel has several events
    in one alert, its largest deviation is kept, whichever event it came from."""
    alerts = []
    for e in sorted(ch_events, key=lambda e: e["start"]):
        peak = {"peak_z": e["peak"], "peak_time": e["peak_time"]}
        if alerts and e["start"] <= alerts[-1]["end"] + pd.Timedelta(gap):
            a = alerts[-1]
            a["end"] = max(a["end"], e["end"])
            old = a["channels"].get(e["channel"])
            if old is None or abs(peak["peak_z"]) > abs(old["peak_z"]):
                a["channels"][e["channel"]] = peak
        else:
            alerts.append({"start": e["start"], "end": e["end"], "channels": {e["channel"]: peak}})
    return alerts


def severity(peak_z, thr, span_hours):
    r = abs(peak_z) / thr
    if r >= 2 or span_hours >= 72:
        return "high"
    return "medium" if (r >= 1.4 or span_hours >= 24) else "low"


# ---------------------------------------------------------------- baselines
RAW_COLS = ["WindSpeed", "Power", "EnvirTemp", "GearOilTemp", "GearBearTemp", "GenWindingTemp", "GenBearTemp"]


def fit_iforest(d):
    train, val, _ = split(d)
    X = train[RAW_COLS].dropna()
    iso = IsolationForest(n_estimators=150, max_samples=20000, contamination="auto", random_state=0, n_jobs=-1).fit(X)
    return iso


def iforest_score(d, iso, smooth="6h"):
    X = d[d.op][RAW_COLS].dropna()
    s = pd.Series(-iso.score_samples(X), index=X.index)   # higher = more anomalous
    return s.rolling(smooth, min_periods=6).mean()


def static_limits(d):
    train, _, _ = split(d)
    return {c: float(train[c].quantile(0.999)) for c in ["GearOilTemp", "GearBearTemp", "GenWindingTemp", "GenBearTemp"]}


# ---------------------------------------------------------------- injected-fault evaluation
FAULTS = {  # name: (affected channel, duration days)
    "power_derate_10pct": ("Power", 7),
    "gear_oil_drift_12C": ("GearOilTemp", 14),
    "gen_winding_drift_10C": ("GenWindingTemp", 14),
    "gen_bearing_step_8C": ("GenBearTemp", 7),
}


def inject(raw: pd.DataFrame, kind: str, t0, dur_days: int) -> pd.DataFrame:
    d = raw.copy()
    t1 = t0 + pd.Timedelta(days=dur_days)
    m = (d.index >= t0) & (d.index < t1)
    frac = ((d.index - t0) / pd.Timedelta(days=dur_days)).values.clip(0, 1)
    if kind == "power_derate_10pct":
        d.loc[m & (d.Power > 0), "Power"] *= 0.90
    elif kind == "gear_oil_drift_12C":
        d.loc[m, "GearOilTemp"] += 12 * frac[m]
    elif kind == "gen_winding_drift_10C":
        for c in ["GenPh1Temp", "GenPh2Temp", "GenPh3Temp"]:
            d.loc[m, c] += 10 * frac[m]
    elif kind == "gen_bearing_step_8C":
        d.loc[m, "GenBearTemp"] += 8
    return d


def evaluate_injection(d_all, models, stats, thr, iso, iso_thr, limits, n_per=20, seed=42,
                       years=TEST_YEARS, smooth="6h", with_baselines=True):
    """Inject simulated faults into the TEST years and measure detection by 3 detectors."""
    rng = np.random.RandomState(seed)
    test = d_all[d_all.year.isin(years)]
    raw_cols = [c for c in d_all.columns if c not in ("rho", "V_corr", "TI", "cos_yaw", "P_roll1h", "P_roll3h",
                                                       "P_roll12h", "GenWindingTemp", "op", "year")]
    res = []
    lo, hi = test.index.min() + pd.Timedelta(days=12), test.index.max() - pd.Timedelta(days=30)
    for kind, (ch, dur) in FAULTS.items():
        done = 0
        while done < n_per:
            t0 = (lo + (hi - lo) * rng.rand()).floor("10min")
            sl = test.loc[t0 - pd.Timedelta(days=10): t0 + pd.Timedelta(days=dur + 8), raw_cols]
            if (sl.loc[t0: t0 + pd.Timedelta(days=dur)].eval("WindSpeed>4 and Power>0")).sum() < dur * 40:
                continue          # skip calm periods where there is nothing to observe
            done += 1
            d = add_features(inject(sl, kind, t0, dur))
            end = t0 + pd.Timedelta(days=dur)
            row = {"fault": kind, "start": t0}
            sc = channel_scores(d, models, stats, smooth)
            evs = events_from_score(sc[ch]["z_smooth"], thr[ch])
            hit = [e for e in evs if t0 <= e["start"] <= end + pd.Timedelta(days=1)]
            row["nbm_delay_h"] = (hit[0]["start"] - t0) / pd.Timedelta(hours=1) if hit else np.nan
            if not with_baselines:
                res.append(row); continue
            ev_if = events_from_score(iforest_score(d, iso), iso_thr, two_sided=False)
            hit = [e for e in ev_if if t0 <= e["start"] <= end + pd.Timedelta(days=1)]
            row["iforest_delay_h"] = (hit[0]["start"] - t0) / pd.Timedelta(hours=1) if hit else np.nan
            if ch != "Power":
                lim = limits[ch]
                s = d[d.op][ch].rolling("6h", min_periods=6).mean()
                hit = [e for e in events_from_score(s - lim, 0.0, two_sided=False) if t0 <= e["start"] <= end + pd.Timedelta(days=1)]
                row["static_delay_h"] = (hit[0]["start"] - t0) / pd.Timedelta(hours=1) if hit else np.nan
            else:
                row["static_delay_h"] = np.nan
            res.append(row)
    return pd.DataFrame(res)


def summarize_injection(df, n_per):
    out = {}
    for kind, g in df.groupby("fault"):
        r = {}
        for det in ["nbm", "iforest", "static"]:
            col = f"{det}_delay_h"
            if kind == "power_derate_10pct" and det == "static":
                r[det] = {"recall": None, "median_delay_h": None, "note": "static limit cannot see underperformance"}
                continue
            hit = g[col].notna()
            r[det] = {"recall": round(float(hit.mean()), 3),
                      "median_delay_h": round(float(g.loc[hit, col].median()), 1) if hit.any() else None}
        out[kind] = r
    return out


# ---------------------------------------------------------------- tuning + explainability
def tune_smoothing(d, models, stats, candidates=("6h", "24h", "72h"), n_per=10):
    """Pick the smoothing window per channel using faults injected into the VALIDATION years only.
    The threshold for each candidate is calibrated on validation (<= 12 events in 2 years), so a longer
    window cannot win just by being more permissive. Ties go to the shorter window (faster alerts)."""
    table, thrs = {}, {}
    for cand in candidates:
        sc = channel_scores(d, models, stats, cand)
        thr = {ch: calibrate_threshold(s["z_smooth"]) for ch, s in sc.items()}
        inj = evaluate_injection(d, models, stats, thr, None, None, None, n_per=n_per, seed=7,
                                 years=VAL_YEARS, smooth=cand, with_baselines=False)
        for kind, (ch, _) in FAULTS.items():
            g = inj[inj.fault == kind]
            hit = g.nbm_delay_h.notna()
            table.setdefault(ch, {})[cand] = {
                "recall": round(float(hit.mean()), 3), "threshold": thr[ch],
                "median_delay_h": round(float(g.loc[hit, "nbm_delay_h"].median()), 1) if hit.any() else None}
    choice = {}
    for ch in CHANNELS:
        t = table.get(ch)
        choice[ch] = max(candidates, key=lambda c: (t[c]["recall"], -candidates.index(c))) if t else "6h"
    return choice, table


def feature_importance(d, models, n=20000):
    """Permutation importance (increase in MAE when a feature is shuffled) on validation data."""
    from sklearn.inspection import permutation_importance
    val = split(d)[1]
    out = {}
    for ch, (target, feats) in CHANNELS.items():
        v = val.dropna(subset=feats + [target])
        v = v.sample(min(n, len(v)), random_state=0)
        r = permutation_importance(models[ch], v[feats], v[target], scoring="neg_mean_absolute_error",
                                   n_repeats=3, random_state=0)
        out[ch] = {f: round(float(m), 3) for f, m in sorted(zip(feats, r.importances_mean), key=lambda x: -x[1])}
    return out
