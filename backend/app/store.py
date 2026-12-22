"""Lazy, cached access to the scored data and the trained models."""
import json, hashlib
from functools import lru_cache
import numpy as np, pandas as pd, joblib
import pyarrow as pa, pyarrow.parquet as pq
from .core import DATA, ROOT

NBM_CHANNELS = ["Power", "GearOilTemp", "GearBearTemp", "GenWindingTemp", "GenBearTemp"]
RAW_SIGNALS = ["WindSpeed", "Power", "Pitch", "GenRPM", "RotorRPM", "EnvirTemp", "NacelTemp", "GearOilTemp",
               "GearBearTemp", "GenWindingTemp", "GenBearTemp", "GenPh1Temp", "GenPh2Temp", "GenPh3Temp"]
UNITS = {"WindSpeed": "m/s", "Power": "kW", "Pitch": "deg", "GenRPM": "rpm", "RotorRPM": "rpm"}
P_RATED = 850.0


def _load(name: str) -> pd.DataFrame:
    """Read a whole-record frame with 32-bit floats. These frames stay in memory for the life of the process, and
    values are shown with 3 decimals, so 32 bits are enough and take half the memory. Columns are converted one at
    a time: reading everything as 64-bit first would need the memory this is meant to save."""
    f = pq.ParquetFile(DATA / name)
    index = f.schema_arrow.pandas_metadata["index_columns"]
    if not index or not isinstance(index[0], str):          # no stored index column: nothing to do column by column
        return pd.read_parquet(DATA / name)
    idx = pd.DatetimeIndex(f.read(columns=index, use_threads=False).column(0).to_pandas(), name=index[0])
    if index[0].startswith("__index_level"):
        idx.name = None
    cols = {}
    for c in f.schema_arrow.names:
        if c in index:
            continue
        v = f.read(columns=[c], use_threads=False).column(c).to_pandas().to_numpy()
        cols[c] = v.astype("float32") if v.dtype == "float64" else v
    pa.default_memory_pool().release_unused()
    return pd.DataFrame(cols, index=idx, copy=False)


@lru_cache
def features() -> pd.DataFrame:
    return _load("features.parquet")


def raw_period(columns, start, end) -> pd.DataFrame:
    """Raw signals of one period in full precision, read from disk. Live scoring compares inputs with the trees'
    split points, so it must see exactly the values the offline pipeline scored."""
    cols = [c for c in columns if c in features().columns]
    df = pd.read_parquet(DATA / "features.parquet", columns=cols, filters=[("Timestamps", ">=", start), ("Timestamps", "<=", end)])
    return df.sort_index()


@lru_cache
def scored() -> pd.DataFrame:
    return _load("scored.parquet")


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
