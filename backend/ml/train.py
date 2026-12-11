"""Train AASEF models and write artifacts:  python -m backend.ml.train"""
import json, time
import numpy as np, pandas as pd, joblib
from . import aasef_ml as M

t0 = time.time()
log = lambda *a: print(f"[{time.time()-t0:5.0f}s]", *a, flush=True)

raw = M.load_clean()
d = M.add_features(raw)
train, val, test = M.split(d)
log("rows clean:", len(raw), "| op rows train/val/test:", len(train), len(val), len(test))

models, stats, nbm_report = M.fit_nbm(d)
log("NBM fitted", json.dumps(nbm_report))

smooth_choice, tune_table = M.tune_smoothing(d, models, stats)
log("smoothing chosen on validation-injected faults:", smooth_choice)
scores = M.channel_scores(d, models, stats, smooth_choice)
importance = M.feature_importance(d, models)
thr = {ch: M.calibrate_threshold(s["z_smooth"]) for ch, s in scores.items()}
log("thresholds", thr)

iso = M.fit_iforest(d)
iso_s = M.iforest_score(d, iso)
iso_thr = M.calibrate_threshold(iso_s, grid=np.quantile(iso_s.dropna(), np.linspace(0.90, 0.9999, 60)), two_sided=False)
limits = M.static_limits(d)
log("iforest thr", round(iso_thr, 4), "| static limits", limits)

# ---- false alerts on the (un-injected) TEST years, per detector
def per_month(n, years=2):
    return round(n / (12 * years), 2)

fa = {"nbm": {}, "iforest": None, "static": {}}
for ch in scores:
    s = scores[ch]["z_smooth"]
    fa["nbm"][ch] = per_month(len(M.events_from_score(s[s.index.year.isin(M.TEST_YEARS)], thr[ch])))
s = iso_s[iso_s.index.year.isin(M.TEST_YEARS)]
fa["iforest"] = per_month(len(M.events_from_score(s, iso_thr, two_sided=False)))
for ch, lim in limits.items():
    x = d[d.op & d.year.isin(M.TEST_YEARS)][ch].rolling("6h", min_periods=6).mean()
    fa["static"][ch] = per_month(len(M.events_from_score(x - lim, 0.0, two_sided=False)))
log("false alerts / month on test", fa)

# ---- injected-fault evaluation (simulated faults on the held-out test years)
N_PER = 20
inj = M.evaluate_injection(d, models, stats, thr, iso, iso_thr, limits, n_per=N_PER, smooth=smooth_choice)
inj_summary = M.summarize_injection(inj, N_PER)
log("injection summary", json.dumps(inj_summary))

# ---- full-timeline alerts (NBM): merge channel events into turbine-level alerts
ch_events = []
for ch, s in scores.items():
    for e in M.events_from_score(s["z_smooth"], thr[ch]):
        ch_events.append({**e, "channel": ch})
ch_events.sort(key=lambda e: e["start"])
alerts = []
for e in ch_events:
    if alerts and e["start"] <= alerts[-1]["end"] + pd.Timedelta(hours=24):
        a = alerts[-1]
        a["end"] = max(a["end"], e["end"])
        a["channels"][e["channel"]] = {"peak_z": e["peak"], "peak_time": e["peak_time"]}
    else:
        alerts.append({"start": e["start"], "end": e["end"],
                       "channels": {e["channel"]: {"peak_z": e["peak"], "peak_time": e["peak_time"]}}})
out = []
for i, a in enumerate(alerts, 1):
    span_h = (a["end"] - a["start"]) / pd.Timedelta(hours=1)
    ratio = {c: abs(v["peak_z"]) / thr[c] for c, v in a["channels"].items()}
    primary = max(ratio, key=ratio.get)
    pk = a["channels"][primary]
    row = scores[primary].loc[pk["peak_time"]]
    out.append({
        "id": f"ALR-{i:04d}", "start": a["start"].isoformat(), "end": a["end"].isoformat(),
        "span_hours": round(span_h, 1), "primary_channel": primary,
        "channels": {c: {"peak_z": round(v["peak_z"], 2), "peak_time": v["peak_time"].isoformat()} for c, v in a["channels"].items()},
        "severity": max((M.severity(v["peak_z"], thr[c], span_h) for c, v in a["channels"].items()),
                        key=["low", "medium", "high"].index),
        "evidence": {"actual": round(float(row.actual), 2), "expected": round(float(row.expected), 2),
                     "residual": round(float(row.residual), 2), "unit": "kW" if primary == "Power" else "degC"},
        "status": "open",
    })
by_year = pd.Series([int(x["start"][:4]) for x in out]).value_counts().sort_index().to_dict()
log("alerts:", len(out), "by year", by_year)

# ---- save
joblib.dump({"models": models, "stats": stats, "thr": thr, "smooth": smooth_choice, "iso": iso, "iso_thr": iso_thr, "limits": limits},
            M.ART / "aasef_models.joblib")
flat = pd.concat({ch: s for ch, s in scores.items()}, axis=1)
flat.columns = [f"{a}__{b}" for a, b in flat.columns]
flat["iforest_score"] = iso_s
flat.to_parquet(M.DATA / "scored.parquet")
d.drop(columns=["op"]).assign(op=d.op).to_parquet(M.DATA / "features.parquet")
json.dump(out, open(M.DATA / "alerts.json", "w"), indent=1)
json.dump({"nbm": nbm_report, "thresholds": thr, "iforest_threshold": iso_thr, "static_limits": limits,
           "false_alerts_per_month_test": fa, "injection": inj_summary, "n_injections_per_type": N_PER,
           "smoothing": smooth_choice, "smoothing_tuning_validation": tune_table, "importance": importance,
           "alerts_total": len(out), "alerts_by_year": by_year,
           "split": {"train": "2006-2011", "validation": "2012-2013", "test": "2014-2015"},
           "note": "Detection rates come from fault-injection testing on the held-out 2014-2015 test years, the standard evaluation when no labelled failures are available. Field detection rates need confirmed maintenance records."},
          open(M.DATA / "metrics.json", "w"), indent=1)
log("saved")
