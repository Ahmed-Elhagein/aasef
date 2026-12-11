"""CSV import with column mapping.

1. preview(): store the upload in a staging area, detect delimiter / decimal mark, profile the columns and
   suggest which CSV column feeds which AASEF signal.
2. build(): apply the user's mapping, units and timestamp options; validate; produce the canonical 10-minute frame.
3. score(): run the trained healthy-turbine models over the imported period (channels whose inputs are present).
"""
import csv, io, re, secrets, time
from pathlib import Path
import numpy as np, pandas as pd
from . import store
from .core import VAR
from ..ml import aasef_ml as M

STAGING = VAR / "imports" / "staging"
STORE = VAR / "imports"
MAX_BYTES = 100 * 1024 * 1024
STAGING_TTL_S = 24 * 3600

# name, label, required, unit kind, aliases (normalised: lower case, letters and digits only)
FIELDS = [
    ("Timestamps", "Timestamp", True, "time", ["timestamps", "timestamp", "time", "datetime", "date", "datetimeutc", "ts", "readtime", "pcttimestamp"]),
    ("WindSpeed", "Wind speed", True, "wind", ["windspeed", "wind", "ws", "windspeedavg", "wsavg", "windspeedms", "wspd", "ambwindspeedavg"]),
    ("Power", "Active power", True, "power", ["power", "activepower", "p", "powerkw", "activepowerkw", "gridpower", "lvactivepower", "pavg", "gridprodpoweravg"]),
    ("StdDevWindSpeed", "Wind speed standard deviation", False, "wind", ["stddevwindspeed", "windspeedstd", "windspeedsd", "wsstd", "wsstdev"]),
    ("WindDirRel", "Wind direction relative to nacelle", False, "angle", ["winddirrel", "relativewinddirection", "yawerror", "yawmisalignment", "winddirectionrel"]),
    ("Pitch", "Blade pitch angle", False, "angle", ["pitch", "pitchangle", "bladepitch", "bladeangle", "pitchavg"]),
    ("GenRPM", "Generator speed", False, "rpm", ["genrpm", "generatorspeed", "generatorrpm", "genspeed"]),
    ("RotorRPM", "Rotor speed", False, "rpm", ["rotorrpm", "rotorspeed", "rotspeed", "rotorrpmavg"]),
    ("EnvirTemp", "Ambient temperature", False, "temp", ["envirtemp", "ambienttemp", "ambienttemperature", "outsidetemp", "ambtemp", "temperature"]),
    ("NacelTemp", "Nacelle temperature", False, "temp", ["naceltemp", "nacelletemp", "nacelletemperature", "nactemp"]),
    ("GearOilTemp", "Gearbox oil temperature", False, "temp", ["gearoiltemp", "gearboxoiltemp", "gearboxoiltemperature", "gboiltemp"]),
    ("GearBearTemp", "Gearbox bearing temperature", False, "temp", ["gearbeartemp", "gearboxbearingtemp", "gearboxbearingtemperature", "gbbeartemp"]),
    ("GenPh1Temp", "Generator phase 1 temperature", False, "temp", ["genph1temp", "generatorphase1temp", "statorl1temp", "genwindingtemp1"]),
    ("GenPh2Temp", "Generator phase 2 temperature", False, "temp", ["genph2temp", "generatorphase2temp", "statorl2temp", "genwindingtemp2"]),
    ("GenPh3Temp", "Generator phase 3 temperature", False, "temp", ["genph3temp", "generatorphase3temp", "statorl3temp", "genwindingtemp3"]),
    ("GenBearTemp", "Generator bearing temperature", False, "temp", ["genbeartemp", "generatorbearingtemp", "generatorbearingtemperature", "genbearingtemp"]),
]
FIELD = {f[0]: f for f in FIELDS}
REQUIRED = [f[0] for f in FIELDS if f[2]]
UNITS = {
    "power": {"kW": lambda x: x, "W": lambda x: x / 1000, "MW": lambda x: x * 1000},
    "wind": {"m/s": lambda x: x, "km/h": lambda x: x / 3.6, "knots": lambda x: x * 0.514444, "mph": lambda x: x * 0.44704},
    "temp": {"degC": lambda x: x, "degF": lambda x: (x - 32) * 5 / 9, "K": lambda x: x - 273.15},
}
VALID = {"WindSpeed": (0, 30), "Power": (-20, M.P_RATED * 1.05), "StdDevWindSpeed": (0, 10), "WindDirRel": (-180, 180),
         "EnvirTemp": (-20, 45), "RotorRPM": (0, 31.4), "NacelTemp": (-20, 60), "Pitch": (-10, 95), "GenRPM": (0, 2200),
         "GearBearTemp": (0, 130), **M.TEMP_RANGES}


class ImportError_(ValueError):
    """A problem the user can fix (shown verbatim in the UI)."""


norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())


def _cleanup_staging():
    STAGING.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - STAGING_TTL_S
    for p in STAGING.glob("*.csv"):
        if p.stat().st_mtime < cutoff:
            p.unlink(missing_ok=True)


def _dialect(head: str) -> tuple[str, str]:
    """(delimiter, decimal mark) from the first lines of the file."""
    try:
        delim = csv.Sniffer().sniff(head, delimiters=",;\t|").delimiter
    except csv.Error:
        delim = ","
    decimal = "," if delim != "," and re.search(r"\d,\d", head) else "."
    return delim, decimal


def _read(path: Path, nrows=None) -> tuple[pd.DataFrame, str, str]:
    raw = path.read_bytes()[:65536]
    head = raw.decode("utf-8-sig", errors="replace")
    delim, decimal = _dialect(head)
    try:
        df = pd.read_csv(path, sep=delim, dtype=str, nrows=nrows, encoding="utf-8-sig", encoding_errors="replace",
                         skipinitialspace=True, on_bad_lines="skip")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError) as e:
        raise ImportError_(f"The file could not be read as CSV ({e.__class__.__name__}).")
    df.columns = [str(c).strip() for c in df.columns]
    if df.shape[1] < 3:
        raise ImportError_("The file has fewer than 3 columns. Check that it is a comma, semicolon or tab separated CSV with a header row.")
    if len(set(df.columns)) != len(df.columns):
        raise ImportError_("Two columns in the header have the same name. Rename one and upload again.")
    return df, delim, decimal


def _to_num(s: pd.Series, decimal: str) -> pd.Series:
    if decimal == ",":
        s = s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return pd.to_numeric(s.str.strip(), errors="coerce")


def suggest(columns: list[str]) -> dict:
    cols = {norm(c): c for c in columns}
    out, used = {}, set()
    for name, _, _, _, aliases in FIELDS:                       # exact alias match first
        for a in [norm(name)] + aliases:
            if a in cols and cols[a] not in used:
                out[name] = cols[a]; used.add(cols[a]); break
    for name, _, _, _, aliases in FIELDS:                       # then "column contains alias"
        if name in out:
            continue
        for a in sorted(aliases, key=len, reverse=True):
            hit = [c for k, c in cols.items() if len(a) >= 4 and a in k and c not in used]
            if len(hit) == 1:
                out[name] = hit[0]; used.add(hit[0]); break
    return out


def preview(filename: str, data: bytes) -> dict:
    if not filename.lower().endswith((".csv", ".txt", ".tsv")):
        raise ImportError_("Only .csv, .tsv or .txt files are accepted.")
    if len(data) > MAX_BYTES:
        raise ImportError_("The file is larger than 100 MB. Split it by period and import the parts.")
    if not data.strip():
        raise ImportError_("The file is empty.")
    _cleanup_staging()
    token = secrets.token_urlsafe(12)
    path = STAGING / f"{token}.csv"
    path.write_bytes(data)
    try:
        df, delim, decimal = _read(path)
    except ImportError_:
        path.unlink(missing_ok=True); raise
    profiles = []
    for c in df.columns:
        s = df[c].dropna()
        num_share = float(_to_num(s.head(2000), decimal).notna().mean()) if len(s) else 0.0
        ts_share = float(pd.to_datetime(s.head(200), errors="coerce", format="mixed").notna().mean()) if len(s) and num_share < 0.5 else 0.0
        profiles.append({"name": c, "numeric_share": round(num_share, 3), "looks_like_time": ts_share > 0.9,
                         "missing_share": round(float(df[c].isna().mean()), 3), "examples": s.head(3).tolist()})
    return {"token": token, "filename": Path(filename).name, "delimiter": {"\t": "tab"}.get(delim, delim), "decimal": decimal,
            "rows": int(len(df)), "columns": list(df.columns), "profiles": profiles,
            "sample": df.head(8).fillna("").to_dict(orient="records"), "suggested_mapping": suggest(list(df.columns)),
            "fields": [{"name": n, "label": l, "required": r, "unit_kind": k} for n, l, r, k, _ in FIELDS],
            "unit_options": {k: list(v) for k, v in UNITS.items()}}


def staged(token: str) -> Path:
    if not re.fullmatch(r"[\w-]{8,40}", token or ""):
        raise ImportError_("Unknown upload. Upload the file again.")
    p = STAGING / f"{token}.csv"
    if not p.exists():
        raise ImportError_("This upload has expired. Upload the file again.")
    return p


def build(token: str, mapping: dict, units: dict | None = None, timestamp_format: str | None = None,
          dayfirst: bool = False) -> tuple[pd.DataFrame, dict]:
    """Apply the mapping. Returns (canonical frame indexed by timestamp, quality report). Raises ImportError_ on blocking problems."""
    units = {"power": "kW", "wind": "m/s", "temp": "degC", **(units or {})}
    for k, v in units.items():
        if k not in UNITS or v not in UNITS[k]:
            raise ImportError_(f"Unknown unit '{v}' for {k}.")
    mapping = {k: v for k, v in (mapping or {}).items() if v}
    errors = []
    unknown = [k for k in mapping if k not in FIELD]
    if unknown:
        errors.append(f"Unknown AASEF field(s): {', '.join(unknown)}.")
    missing = [FIELD[k][1] for k in REQUIRED if k not in mapping]
    if missing:
        errors.append(f"Map the required field(s): {', '.join(missing)}.")
    seen = {}
    for k, c in mapping.items():
        seen.setdefault(c, []).append(k)
    twice = [c for c, ks in seen.items() if len(ks) > 1]
    if twice:
        errors.append(f"Each CSV column can feed one field only: {', '.join(twice)}.")
    df, _, decimal = _read(staged(token))
    absent = [c for c in mapping.values() if c not in df.columns]
    if absent:
        errors.append(f"Column(s) not in the file: {', '.join(absent)}.")
    if errors:
        raise ImportError_(" ".join(errors))

    rows_in = len(df)
    ts_raw = df[mapping["Timestamps"]]
    try:
        ts = pd.to_datetime(ts_raw.str.strip(), format=timestamp_format or "mixed", dayfirst=dayfirst, errors="coerce")
    except (ValueError, TypeError) as e:
        raise ImportError_(f"Timestamp format not understood: {e}")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("UTC").dt.tz_localize(None)
    ts_ok = float(ts.notna().mean()) if rows_in else 0.0
    if ts_ok < 0.9:
        ex = ts_raw[ts.isna()].head(3).tolist()
        raise ImportError_(f"Only {ts_ok:.0%} of the timestamps could be read (for example {ex}). "
                           "Set the timestamp format, for example %d/%m/%Y %H:%M.")

    out = pd.DataFrame(index=ts)
    field_report = {}
    for k, c in mapping.items():
        if k == "Timestamps":
            continue
        v = _to_num(df[c], decimal).to_numpy()
        share = float(np.isfinite(v).mean()) if len(v) else 0.0
        if share < 0.5:
            errors.append(f"{FIELD[k][1]} ('{c}'): only {share:.0%} of the values are numbers.")
            continue
        kind = FIELD[k][3]
        if kind in UNITS:
            v = UNITS[kind][units[kind]](v)
        out[k] = v
        field_report[k] = {"column": c, "parsed_share": round(share, 4)}
    if errors:
        raise ImportError_(" ".join(errors))

    out = out[out.index.notna()]
    dup = int(out.index.duplicated().sum())
    out = out[~out.index.duplicated()].sort_index()
    step = out.index.to_series().diff().median()
    notes = []
    if pd.notna(step) and step < pd.Timedelta(minutes=10):
        out = out.resample("10min").mean().dropna(how="all")
        notes.append(f"Records every {step} were averaged to 10-minute values, as the models expect.")
    elif pd.notna(step) and step > pd.Timedelta(minutes=10):
        notes.append(f"Records are every {step}; the models were trained on 10-minute averages, so scores are less reliable.")
    for k in out.columns:                                    # physically impossible values -> missing
        lo, hi = VALID.get(k, (-np.inf, np.inf))
        bad = ~out[k].between(lo, hi) & out[k].notna()
        field_report[k]["out_of_range"] = int(bad.sum())
        out.loc[bad, k] = np.nan
        field_report[k]["missing_share"] = round(float(out[k].isna().mean()), 4)
    out = out.dropna(subset=["WindSpeed", "Power"])
    if len(out) < 144:
        raise ImportError_(f"Only {len(out)} usable 10-minute records remain (at least 144, one day, are needed). "
                           "Check the wind speed and power columns and their units.")
    out.index.name = "Timestamps"
    gaps = out.index.to_series().diff().gt(pd.Timedelta(minutes=10))
    quality = {"rows_in_file": int(rows_in), "rows_usable": int(len(out)), "timestamps_parsed_share": round(ts_ok, 4),
               "duplicate_timestamps": dup, "start": out.index.min().isoformat(), "end": out.index.max().isoformat(),
               "median_interval_min": round(float(step / pd.Timedelta(minutes=1)), 1) if pd.notna(step) else None,
               "gaps_over_10min": int(gaps.sum()), "fields": field_report, "units": units, "notes": notes,
               "operating_share": round(float(((out.WindSpeed > M.CUT_IN) & (out.Power > 0)).mean()), 4)}
    return out, quality


DERIVED = {"rho": ["EnvirTemp"], "V_corr": ["WindSpeed", "EnvirTemp"], "TI": ["StdDevWindSpeed", "WindSpeed"],
           "cos_yaw": ["WindDirRel"], "P_roll1h": ["Power"], "P_roll3h": ["Power"], "P_roll12h": ["Power"],
           "GenWindingTemp": ["GenPh1Temp", "GenPh2Temp", "GenPh3Temp"]}


def score(data: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Score with the trained models. Channels whose inputs are not in the file are reported as not scored."""
    b = store.bundle()
    d = data.copy()
    for c in FIELD:
        if c != "Timestamps" and c not in d:
            d[c] = np.nan
    d = M.add_features(d)
    op = d[d.op]
    cols, summary = {}, {}
    for ch, (target, feats) in M.CHANNELS.items():
        need = [r for f in feats + [target] for r in DERIVED.get(f, [f]) if r not in data.columns]
        ok = op.dropna(subset=feats + [target])
        if need or len(ok) < 36:
            summary[ch] = {"scored": False, "reason": (f"Missing input(s): {', '.join(dict.fromkeys(need))}" if need
                                                      else "Too few operating records with all inputs")}
            continue
        exp = pd.Series(b["models"][ch].predict(ok[feats]), index=ok.index)
        if ch == "Power":
            exp = exp.clip(0, M.P_RATED)
        res = ok[target] - exp
        z = (res - b["stats"][ch]["median"]) / b["stats"][ch]["mad"]
        win = b["smooth"].get(ch, "6h") if isinstance(b["smooth"], dict) else b["smooth"]
        zs = z.rolling(win, min_periods=6).mean()
        evs = M.events_from_score(zs, b["thr"][ch])
        cols.update({f"{ch}__actual": ok[target], f"{ch}__expected": exp, f"{ch}__z_smooth": zs})
        summary[ch] = {"scored": True, "rows": int(len(ok)), "mae": store.js(res.abs().mean()),
                       "max_abs_z": store.js(zs.abs().max()), "threshold": b["thr"][ch], "events": [
                           {"start": e["start"].isoformat(), "end": e["end"].isoformat(), "peak_z": round(e["peak"], 2),
                            "peak_time": e["peak_time"].isoformat(),
                            "span_hours": round((e["end"] - e["start"]) / pd.Timedelta(hours=1), 1),
                            "severity": M.severity(e["peak"], b["thr"][ch], (e["end"] - e["start"]) / pd.Timedelta(hours=1))}
                           for e in evs][:100]}
    scored = pd.DataFrame(cols) if cols else pd.DataFrame(index=pd.DatetimeIndex([], name="Timestamps"))
    total = sum(len(v.get("events", [])) for v in summary.values())
    return scored, {"channels": summary, "total_events": total, "model_version": store.model_version()}


def save(dsid: str, data: pd.DataFrame, scored: pd.DataFrame):
    STORE.mkdir(parents=True, exist_ok=True)
    data.to_parquet(STORE / f"{dsid}.parquet")
    scored.to_parquet(STORE / f"{dsid}.scored.parquet")


def load(dsid: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    return pd.read_parquet(STORE / f"{dsid}.parquet"), pd.read_parquet(STORE / f"{dsid}.scored.parquet")


def remove(dsid: str):
    for p in (STORE / f"{dsid}.parquet", STORE / f"{dsid}.scored.parquet"):
        p.unlink(missing_ok=True)
