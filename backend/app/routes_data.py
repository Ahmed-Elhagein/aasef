"""Auth, fleet overview, signals, alerts, datasets."""
import json
import numpy as np, pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from . import store
from .core import (get_db, User, Alert, Investigation, hash_pw, check_pw, make_token, current_user, require, now, DATA)

router = APIRouter(prefix="/api")

# ------------------------------------------------------------------ auth
class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=72)


def user_out(u: User): return {"id": u.id, "email": u.email, "name": u.name, "role": u.role,
                               "created": u.created.isoformat() if u.created else None}


@router.post("/auth/register", status_code=201, tags=["auth"])
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    u = User(email=body.email.lower(), name=body.name, role="viewer", password_hash=hash_pw(body.password))
    db.add(u); db.commit()
    return user_out(u)


@router.post("/auth/login", tags=["auth"])
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == form.username.lower()))
    if not u or not check_pw(form.password, u.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    return {"access_token": make_token(u), "token_type": "bearer", "user": user_out(u)}


@router.get("/auth/me", tags=["auth"])
def me(u: User = Depends(current_user)): return user_out(u)


@router.get("/users", tags=["auth"])
def users(db: Session = Depends(get_db), _: User = Depends(require("admin", "engineer"))):
    return [user_out(u) for u in db.scalars(select(User))]


class RoleIn(BaseModel):
    role: str = Field(pattern="^(admin|engineer|viewer)$")


@router.patch("/users/{uid}/role", tags=["auth"])
def set_role(uid: int, body: RoleIn, db: Session = Depends(get_db), _: User = Depends(require("admin"))):
    u = db.get(User, uid)
    if not u: raise HTTPException(404, "User not found")
    if u.role == "admin" and body.role != "admin" and db.scalar(select(func.count()).select_from(User).where(User.role == "admin")) <= 1:
        raise HTTPException(409, "This is the only administrator. Make someone else an administrator first.")
    u.role = body.role; db.commit()
    return user_out(u)


# ------------------------------------------------------------------ fleet overview
@router.get("/overview", tags=["overview"])
def overview(db: Session = Depends(get_db), _: User = Depends(current_user)):
    f = store.features()
    last = f.index.max()
    year = f.loc[last - pd.Timedelta(days=365):last]
    sev = dict(db.execute(select(Alert.severity, func.count()).where(Alert.status == "open").group_by(Alert.severity)).all())
    stat = dict(db.execute(select(Alert.status, func.count()).group_by(Alert.status)).all())
    monthly = pd.Series([a[0][:7] for a in db.execute(select(Alert.start)).all()]).value_counts().sort_index()
    en = (f.Power.clip(lower=0).resample("MS").mean() / store.P_RATED).dropna()  # monthly capacity factor
    return {
        "asset": {"name": "Vestas V52 (DkIT)", "rated_kw": store.P_RATED, "data_start": f.index.min().isoformat(), "data_end": last.isoformat()},
        "kpis": {
            "capacity_factor_last_12m": round(float(year.Power.clip(lower=0).mean() / store.P_RATED), 4),
            "operating_share_last_12m": round(float(year.op.mean()), 4),
            "records_total": int(len(f)),
            "open_alerts": int(sum(sev.values())),
        },
        "open_alerts_by_severity": {k: int(sev.get(k, 0)) for k in ("high", "medium", "low")},
        "alerts_by_status": {k: int(v) for k, v in stat.items()},
        "alerts_per_month": [{"month": m, "count": int(c)} for m, c in monthly.items()],
        "capacity_factor_monthly": [{"month": t.strftime("%Y-%m"), "value": round(float(v), 4)} for t, v in en.items()],
        "model": {"version": store.model_version(), "test_mae": {k: v["test_MAE"] for k, v in store.metrics()["nbm"].items()}},
    }


# ------------------------------------------------------------------ signals
@router.get("/signals", tags=["signals"])
def signals(names: str = Query("Power", description="comma separated"), start: str | None = None, end: str | None = None,
            points: int = Query(1500, ge=50, le=5000), with_model: bool = False, _: User = Depends(current_user)):
    f, sc = store.features(), store.scored()
    out, ts_ref = {}, None
    for n in [x.strip() for x in names.split(",") if x.strip()]:
        if n not in store.RAW_SIGNALS:
            raise HTTPException(422, f"Unknown signal '{n}'")
        t, v = store.series(f, n, start, end, points)
        out[n] = {"unit": store.unit(n), "timestamps": t, "values": v}
        if with_model and n in store.NBM_CHANNELS:
            for k in ("expected", "z_smooth"):
                t2, v2 = store.series(sc, f"{n}__{k}", start, end, points)
                out[f"{n}.{k}"] = {"unit": store.unit(n) if k == "expected" else "z", "timestamps": t2, "values": v2}
    return {"series": out, "note": "Model series exist for operating periods only (wind > 4 m/s and power > 0)."}


@router.get("/signals/catalog", tags=["signals"])
def catalog(_: User = Depends(current_user)):
    return [{"name": n, "unit": store.unit(n), "has_model": n in store.NBM_CHANNELS} for n in store.RAW_SIGNALS]


# ------------------------------------------------------------------ alerts
def alert_out(a: Alert, full=False):
    d = {"id": a.id, "start": a.start, "end": a.end, "span_hours": a.span_hours, "primary_channel": a.primary_channel,
         "severity": a.severity, "status": a.status, "channels": list(a.payload["channels"].keys()),
         "evidence": a.payload["evidence"]}
    if full:
        d["channels_detail"] = a.payload["channels"]
    return d


@router.get("/alerts", tags=["alerts"])
def list_alerts(status: str | None = None, severity: str | None = None, channel: str | None = None,
                start: str | None = None, end: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
                db: Session = Depends(get_db), _: User = Depends(current_user)):
    q = select(Alert)
    if status: q = q.where(Alert.status == status)
    if severity: q = q.where(Alert.severity == severity)
    if channel: q = q.where(Alert.primary_channel == channel)
    if start: q = q.where(Alert.start >= start)
    if end: q = q.where(Alert.start <= end)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Alert.start.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "page": page, "page_size": page_size, "items": [alert_out(a) for a in rows]}


SIGNAL_LABELS = {"Power": "Active power", "GearOilTemp": "Gearbox oil temperature", "GearBearTemp": "Gearbox bearing temperature",
                 "GenWindingTemp": "Generator winding temperature", "GenBearTemp": "Generator bearing temperature"}
FEATURE_LABELS = {"Power": "Power right now", "P_roll1h": "Average power, last hour", "P_roll3h": "Average power, last 3 hours",
                  "P_roll12h": "Average power, last 12 hours", "EnvirTemp": "Ambient temperature", "WindSpeed": "Wind speed",
                  "NacelTemp": "Nacelle temperature", "rho": "Air density", "V_corr": "Wind speed corrected for air density",
                  "TI": "Turbulence intensity", "cos_yaw": "Alignment with wind", "StdDevWindSpeed": "Wind gustiness", "WindDirRel": "Wind direction vs nacelle"}


def drivers(ch: str, t: pd.Timestamp, k=3) -> list:
    """Inputs the healthy model relies on most for this signal (permutation importance), with their values at the peak."""
    from ..ml.aasef_ml import CHANNELS
    imp = store.metrics().get("importance", {}).get(ch, {})
    f = store.features()
    if not imp or t not in f.index:
        return []
    top = [x for x in list(imp)[:k] if x in CHANNELS[ch][1]]
    return [{"feature": x, "label": FEATURE_LABELS.get(x, x), "value": store.js(f.at[t, x]) if x in f.columns else None,
             "importance": imp[x]} for x in top]


def explain(a: Alert) -> dict:
    """Plain-language evidence. Describes what the model observed; it never asserts a root cause."""
    ch = a.primary_channel; ev = a.payload["evidence"]; unit = ev["unit"]
    pk = a.payload["channels"][ch]
    direction = "above" if ev["residual"] > 0 else "below"
    f = store.features()
    t = pd.Timestamp(pk["peak_time"])
    ctx = f.loc[t, ["WindSpeed", "Power", "EnvirTemp", "NacelTemp"]].to_dict() if t in f.index else {}
    text = (f"{SIGNAL_LABELS.get(ch, ch)} stayed {direction} the healthy-turbine expectation for about {a.span_hours:.0f} h. "
            f"At the peak it read {ev['actual']} {unit} against {ev['expected']} {unit} expected (difference {ev['residual']:+.2f} {unit}, "
            f"{pk['peak_z']:+.1f} standard deviations of normal model error). This is a statistical deviation to investigate, not a confirmed fault.")
    others = [c for c in a.payload["channels"] if c != ch]
    if others:
        text += " Other signals also deviated: " + ", ".join(SIGNAL_LABELS.get(c, c).lower() for c in others) + "."
    dr = drivers(ch, t)
    if dr:
        text += " The healthy expectation depends mainly on " + ", ".join(d["label"].lower() for d in dr) + "."
    return {"summary": text, "model_drivers": dr, "operating_context_at_peak": {k: store.js(v) for k, v in ctx.items()},
            "limitations": ["Deviation can also come from sensor changes, maintenance or operating-regime changes.",
                            "No documented fault label exists for this period; verify against the maintenance log."]}


@router.get("/alerts/{aid}", tags=["alerts"])
def alert_detail(aid: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    a = db.get(Alert, aid)
    if not a: raise HTTPException(404, "Alert not found")
    inv = db.scalars(select(Investigation.id).where(Investigation.alert_id == aid)).all()
    return {**alert_out(a, True), "explanation": explain(a), "investigations": list(inv),
            "window": {"start": (pd.Timestamp(a.start) - pd.Timedelta(days=3)).isoformat(),
                       "end": (pd.Timestamp(a.end) + pd.Timedelta(days=3)).isoformat()}}


class AlertPatch(BaseModel):
    status: str = Field(pattern="^(open|acknowledged|dismissed|investigating)$")


@router.patch("/alerts/{aid}", tags=["alerts"])
def patch_alert(aid: str, body: AlertPatch, db: Session = Depends(get_db), _: User = Depends(require("admin", "engineer"))):
    a = db.get(Alert, aid)
    if not a: raise HTTPException(404, "Alert not found")
    a.status = body.status; a.updated = now(); db.commit()
    return alert_out(a)


# ------------------------------------------------------------------ datasets & data quality
@router.get("/datasets", tags=["datasets"])
def datasets(_: User = Depends(current_user)):
    return [_quality()]


def _quality():
    raw = pd.read_parquet(DATA / "scada.parquet")
    f = store.features()
    ts = raw.Timestamps.sort_values()
    gaps = ts.diff().dt.total_seconds().div(60)
    miss = {c: round(float(f[c].isna().mean()), 4) for c in store.RAW_SIGNALS if c in f}
    dead = [c for c in raw.columns if c != "Timestamps" and raw[c].nunique() == 1]
    return {"id": "dkit-v52", "name": "DkIT Vestas V52 10-min SCADA", "interval_min": 10,
            "rows_raw": int(len(raw)), "rows_clean": int(len(f)), "duplicate_timestamps": int(raw.Timestamps.duplicated().sum()),
            "start": ts.min().isoformat(), "end": ts.max().isoformat(),
            "gaps_over_10min": int((gaps > 10).sum()), "largest_gap_days": round(float(gaps.max() / 1440), 1),
            "constant_columns": dead, "missing_share_after_cleaning": miss,
            "operating_share": round(float(f.op.mean()), 4),
            "rows_per_year": {str(k): int(v) for k, v in raw.groupby(raw.Timestamps.dt.year).size().items()},
            "known_issues": ["GenTemp is constant (dead sensor) and excluded.",
                             "Generator temperatures show a ~15 degC level shift across a data gap in early 2011; their models start 2011-04.",
                             "Behaviour changes after 2016 and in 2019 raise many alerts; review before trusting."]}
