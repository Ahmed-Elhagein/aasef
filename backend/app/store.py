"""Lazy, cached access to the scored data and the trained models."""
import json, hashlib
from functools import lru_cache
import numpy as np, pandas as pd, joblib
from .core import DATA, ROOT

NBM_CHANNELS = ["Power", "GearOilTemp", "GearBearTemp", "GenWindingTemp", "GenBearTemp"]
RAW_SIGNALS = ["WindSpeed", "Power", "Pitch", "GenRPM", "RotorRPM", "EnvirTemp", "NacelTemp", "GearOilTemp",
               "GearBearTemp", "GenWindingTemp", "GenBearTemp", "GenPh1Temp", "GenPh2Temp", "GenPh3Temp"]
UNITS = {"WindSpeed": "m/s", "Power": "kW", "Pitch": "deg", "GenRPM": "rpm", "RotorRPM": "rpm"}
P_RATED = 850.0


@lru_cache
def features() -> pd.DataFrame:
    return pd.read_parquet(DATA / "features.parquet")


@lru_cache
def scored() -> pd.DataFrame:
    return pd.read_parquet(DATA / "scored.parquet")


@lru_cache
def bundle():
    return joblib.load(ROOT / "backend" / "ml" / "artifacts" / "aasef_models.joblib")


@lru_cache
def metrics() -> dict:
    return json.load(open(DATA / "metrics.json"))


def model_version() -> str:
    p = ROOT / "backend" / "ml" / "artifacts" / "aasef_models.joblib"
    return hashlib.md5(f"{p.stat().st_size}{int(p.stat().st_mtime)}".encode()).hexdigest()[:10]


def unit(ch): return UNITS.get(ch, "degC" if "Temp" in ch else "")


def js(v):
    """NaN/inf -> None, numpy -> python."""
    if v is None: return None
    f = float(v)
    return None if (np.isnan(f) or np.isinf(f)) else round(f, 3)


def series(df: pd.DataFrame, col: str, start, end, points: int = 1500):
    """Downsample a column to ~points by mean resample; returns (timestamps, values)."""
    s = df.loc[start:end, col] if col in df else pd.Series(dtype=float)
    if s.empty:
        return [], []
    span = (s.index[-1] - s.index[0])
    step_min = max(10, int(np.ceil(span / pd.Timedelta(minutes=10) / max(points, 10)) * 10))
    r = s.resample(f"{step_min}min").mean().dropna() if step_min > 10 else s.dropna()
    return [t.isoformat() for t in r.index], [js(v) for v in r.values]
