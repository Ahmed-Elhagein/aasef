"""Development data generator: a stand-in SCADA file for CI, Docker smoke tests and development
machines that do not have the DkIT xlsx.

    python -m backend.ml.demo_data            # writes data/scada.parquet (about 670k rows, 2006-2020)

The data imitates the column set and known quirks of the DkIT Vestas V52 file (dead GenTemp sensor at 999,
generator-temperature level shift across an early-2011 gap, 20 duplicate timestamps, invalid thermal readings,
multi-day gaps) and contains a few planted anomalies so the alert pipeline has something to find.
Results computed from it exercise the software only; the project's reported results come from the DkIT data.
"""
import argparse
import numpy as np, pandas as pd
from .aasef_ml import DATA, P_RATED

PLANTED = [  # (start, days, kind): planted so the alert pipeline has events to find
    ("2017-06-05", 14, "gear_oil_drift"),
    ("2018-02-10", 10, "power_derate"),
    ("2019-03-01", 21, "gen_bearing_step"),
    ("2019-10-12", 12, "gen_winding_drift"),
]


def _ar1(n, phi, rng):
    e = rng.standard_normal(n) * np.sqrt(1 - phi ** 2)
    x = np.empty(n); x[0] = e[0]
    for i in range(1, n):  # plain loop is fast enough for ~750k points
        x[i] = phi * x[i - 1] + e[i]
    return x


def _lag(x, span):
    """Exponential first-order lag (thermal inertia) over 10-minute steps."""
    return pd.Series(x).ewm(span=span, adjust=False).mean().to_numpy()


def power_curve(v):
    p = P_RATED / (1 + np.exp(-(v - 9.8) / 1.45))
    p = np.where(v < 4.0, 0.0, p - P_RATED / (1 + np.exp((9.8 - 4.0) / 1.45)))
    return np.where(v > 25, 0.0, np.clip(p, 0, P_RATED))


def generate(start="2006-01-30", end="2020-03-12", seed=7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = pd.date_range(start, end, freq="10min")
    n = len(ts)
    doy = ts.dayofyear.to_numpy(); hod = ts.hour.to_numpy() + ts.minute.to_numpy() / 60

    # wind: AR(1) gaussian -> Weibull(k=2) with a winter-high seasonal scale
    g = _ar1(n, 0.985, rng)
    u = pd.Series(g).rank(pct=True).to_numpy() * 0.9998   # gaussian -> uniform by rank
    scale = 7.6 + 1.4 * np.cos(2 * np.pi * (doy - 15) / 365.25)
    wind = scale * np.sqrt(-np.log(1 - u))
    std_wind = np.clip(wind * (0.11 + 0.03 * rng.standard_normal(n)), 0.05, None)
    wdir_abs = (200 + 60 * _ar1(n, 0.995, rng)) % 360
    wdir_rel = np.clip(6 * _ar1(n, 0.9, rng), -60, 60)

    env = 10 - 6 * np.cos(2 * np.pi * (doy - 20) / 365.25) + 2.5 * np.sin(2 * np.pi * (hod - 9) / 24) + 1.5 * _ar1(n, 0.99, rng)
    rho = 101325 / (287.05 * (env + 273.15))
    p = power_curve(wind * (rho / 1.225) ** (1 / 3)) * np.cos(np.deg2rad(wdir_rel)) ** 2
    p = np.clip(p + rng.normal(0, 8, n) * (p > 0), 0, P_RATED)
    idle = wind < 3.5
    p[idle] = rng.uniform(-6, 0, idle.sum())                    # standby consumption
    stopped = _ar1(n, 0.999, rng) > 2.6                          # occasional stops while windy
    p[stopped] = rng.uniform(-4, 0, stopped.sum())

    rotor = np.where(p > 0, np.clip(14 + 17 * (p / P_RATED) ** 0.5, 14, 31.2), rng.uniform(0, 2, n))
    gen_rpm = rotor * 61.7 + rng.normal(0, 3, n)
    pitch = np.where(wind > 14, np.clip((wind - 14) * 1.9, 0, 30), 0) + rng.normal(0, .3, n)
    pitch = np.where(p <= 0, 88 + rng.normal(0, 1, n), pitch)

    p1, p3, p12 = _lag(p, 6), _lag(p, 18), _lag(p, 72)
    nacel = env + 7 + 0.009 * p3 + rng.normal(0, .4, n)
    gear_oil = env * 0.35 + 36 + 0.026 * p3 + 0.006 * p12 + rng.normal(0, .5, n)
    gear_bear = env * 0.33 + 39 + 0.030 * p1 + 0.006 * p12 + rng.normal(0, .55, n)
    ph = env * 0.6 + 34 + 0.085 * p3 + 0.02 * p12
    gen_bear = env * 0.5 + 22 + 0.024 * p3 + 0.012 * p12 + rng.normal(0, .9, n)

    yr = ts.year.to_numpy()
    shift = (ts < "2011-03-15")                                  # level shift before the early-2011 gap
    ph = ph + 15 * shift; gen_bear = gen_bear + 12 * shift
    later = (yr >= 2017).astype(float)                            # mild regime change after 2016
    gear_oil += 0.8 * later; gen_bear += 1.2 * later

    t_idx = pd.Series(np.arange(n), index=ts)
    for s, days, kind in PLANTED:
        a, b = t_idx.index.searchsorted(pd.Timestamp(s)), t_idx.index.searchsorted(pd.Timestamp(s) + pd.Timedelta(days=days))
        frac = np.linspace(0, 1, b - a)
        if kind == "gear_oil_drift": gear_oil[a:b] += 11 * frac
        elif kind == "power_derate": p[a:b] = np.where(p[a:b] > 0, p[a:b] * .85, p[a:b])
        elif kind == "gen_bearing_step": gen_bear[a:b] += 9
        elif kind == "gen_winding_drift": ph[a:b] += 12 * frac

    df = pd.DataFrame({
        "Timestamps": ts, "WindSpeed": wind.round(2), "StdDevWindSpeed": std_wind.round(2), "WindDirAbs": wdir_abs.round(1),
        "WindDirRel": wdir_rel.round(1), "Power": p.round(1), "Pitch": pitch.round(2), "GenRPM": gen_rpm.round(1),
        "RotorRPM": rotor.round(2), "EnvirTemp": env.round(1), "NacelTemp": nacel.round(1), "GearOilTemp": gear_oil.round(1),
        "GearBearTemp": gear_bear.round(1), "GenTemp": 999.0,
        "GenPh1Temp": (ph + rng.normal(0, .8, n)).round(1), "GenPh2Temp": (ph + 0.6 + rng.normal(0, .8, n)).round(1),
        "GenPh3Temp": (ph - 0.4 + rng.normal(0, .8, n)).round(1), "GenBearTemp": gen_bear.round(1),
    })

    # quirks of the real file: gaps (one across early 2011), invalid thermal readings, missing values, duplicates
    drop = np.zeros(n, bool)
    drop |= (ts >= "2011-01-08") & (ts < "2011-03-15")
    for _ in range(140):
        a = rng.integers(0, n - 2000); drop[a:a + rng.integers(2, 900)] = True
    df = df[~drop].reset_index(drop=True)
    for c in ["GearOilTemp", "GenBearTemp", "GenPh2Temp"]:
        i = rng.choice(len(df), 300, replace=False); df.loc[i, c] = 205.0
    for c in ["NacelTemp", "GearBearTemp"]:
        i = rng.choice(len(df), 2000, replace=False); df.loc[i, c] = np.nan
    dup = df.sample(20, random_state=seed)
    return pd.concat([df, dup]).sort_values("Timestamps", kind="stable").reset_index(drop=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(DATA / "scada.parquet"))
    a = ap.parse_args()
    df = generate()
    DATA.mkdir(exist_ok=True)
    df.to_parquet(a.out, index=False)
    print(f"development data rows: {len(df)} -> {a.out}")
