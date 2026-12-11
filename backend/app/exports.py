"""Background export jobs. Each job writes one file into VAR/exports and records its status for the Exports screen."""
import datetime as dt, io, logging, re
import pandas as pd
from sqlalchemy import select
from . import store, imports
from .core import VAR, SessionLocal, Export, Alert, now

DIR = VAR / "exports"
RETENTION_DAYS = 7
MAX_SIGNAL_DAYS = 400
log = logging.getLogger("aasef.exports")
KINDS = {"alerts_csv": "Alerts (CSV)", "signals_csv": "Signals (CSV)", "investigation_pdf": "Investigation report (PDF)",
         "import_csv": "Imported dataset with model results (CSV)"}


class ExportError(ValueError):
    pass


def path_for(e: Export):
    return DIR / f"{e.id}-{e.filename}"


def expires(e: Export) -> dt.datetime:
    return e.created + dt.timedelta(days=RETENTION_DAYS)


def purge_expired(db):
    for e in db.scalars(select(Export).where(Export.created < now() - dt.timedelta(days=RETENTION_DAYS))):
        if e.filename:
            path_for(e).unlink(missing_ok=True)
        db.delete(e)
    db.commit()


def validate(kind: str, p: dict) -> dict:
    """Check parameters before the job is queued, so the user gets the error at once."""
    if kind not in KINDS:
        raise ExportError(f"Unknown export type '{kind}'.")
    if kind == "signals_csv":
        names = [n for n in (p.get("names") or []) if n]
        if not names:
            raise ExportError("Choose at least one signal.")
        bad = [n for n in names if n not in store.RAW_SIGNALS]
        if bad:
            raise ExportError(f"Unknown signal(s): {', '.join(bad)}.")
        try:
            s, e = pd.Timestamp(p["start"]), pd.Timestamp(p["end"])
        except Exception:
            raise ExportError("Give a valid start and end date.")
        if e <= s:
            raise ExportError("The end date must be after the start date.")
        if e - s > pd.Timedelta(days=MAX_SIGNAL_DAYS):
            raise ExportError(f"Signal exports are limited to {MAX_SIGNAL_DAYS} days of 10-minute data. Split the period.")
        return {"names": names, "start": s.isoformat(), "end": e.isoformat(), "with_model": bool(p.get("with_model", True))}
    if kind == "alerts_csv":
        return {k: p[k] for k in ("status", "severity", "channel", "start", "end") if p.get(k)}
    if kind == "investigation_pdf":
        if not isinstance(p.get("investigation_id"), int):
            raise ExportError("investigation_id is required.")
        return {"investigation_id": p["investigation_id"]}
    if kind == "import_csv":
        if not p.get("dataset_id"):
            raise ExportError("dataset_id is required.")
        return {"dataset_id": str(p["dataset_id"])}
    return p


def _alerts_csv(db, p):
    q = select(Alert)
    for k, col in (("status", Alert.status), ("severity", Alert.severity), ("channel", Alert.primary_channel)):
        if p.get(k): q = q.where(col == p[k])
    if p.get("start"): q = q.where(Alert.start >= p["start"])
    if p.get("end"): q = q.where(Alert.start <= p["end"])
    rows = [{"id": a.id, "start": a.start, "end": a.end, "span_hours": a.span_hours, "primary_signal": a.primary_channel,
             "severity": a.severity, "status": a.status, "signals": ";".join(a.payload["channels"]),
             "measured_at_peak": a.payload["evidence"]["actual"], "expected_at_peak": a.payload["evidence"]["expected"],
             "difference": a.payload["evidence"]["residual"], "unit": a.payload["evidence"]["unit"]}
            for a in db.scalars(q.order_by(Alert.start))]
    df = pd.DataFrame(rows, columns=["id", "start", "end", "span_hours", "primary_signal", "severity", "status", "signals",
                                     "measured_at_peak", "expected_at_peak", "difference", "unit"])
    return "aasef-alerts.csv", df


def _signals_csv(db, p):
    f, sc = store.features(), store.scored()
    s, e = pd.Timestamp(p["start"]), pd.Timestamp(p["end"])
    cols = {n: f.loc[s:e, n] for n in p["names"]}
    if p.get("with_model"):
        for n in p["names"]:
            if n in store.NBM_CHANNELS:
                cols[f"{n}_expected"] = sc.loc[s:e, f"{n}__expected"]
                cols[f"{n}_deviation_sd"] = sc.loc[s:e, f"{n}__z_smooth"]
    df = pd.DataFrame(cols).round(3)
    df.index.name = "timestamp"
    return f"aasef-signals-{s:%Y%m%d}-{e:%Y%m%d}.csv", df.reset_index()


def _import_csv(db, p):
    from .core import ImportedDataset
    ds = db.get(ImportedDataset, p["dataset_id"])
    if not ds:
        raise ExportError("The imported dataset no longer exists.")
    data, scored = imports.load(ds.id)
    scored = scored[[c for c in scored.columns if not c.endswith("__actual")]]
    scored.columns = [c.replace("__expected", "_expected").replace("__z_smooth", "_deviation_sd") for c in scored.columns]
    df = data.join(scored, how="left").round(3)
    df.index.name = "timestamp"
    safe = re.sub(r"[^\w-]+", "-", ds.name).strip("-").lower()[:40] or ds.id.lower()
    return f"aasef-import-{safe}.csv", df.reset_index()


def run(export_id: int):
    """Executed by FastAPI BackgroundTasks after the response is sent."""
    with SessionLocal() as db:
        e = db.get(Export, export_id)
        if not e:
            return
        e.status = "running"; db.commit()
        try:
            DIR.mkdir(parents=True, exist_ok=True)
            if e.kind == "investigation_pdf":
                from .routes_work import build_report
                from .core import Investigation
                iid = e.params["investigation_id"]
                if not db.get(Investigation, iid):
                    raise ExportError("The investigation no longer exists.")
                e.filename, data, e.rows = f"aasef-investigation-{iid}.pdf", build_report(iid, db), None
            else:
                name, df = {"alerts_csv": _alerts_csv, "signals_csv": _signals_csv, "import_csv": _import_csv}[e.kind](db, e.params)
                buf = io.StringIO(); df.to_csv(buf, index=False)
                e.filename, data, e.rows = name, buf.getvalue().encode(), int(len(df))
            path_for(e).write_bytes(data)
            e.size_bytes, e.status = len(data), "completed"
        except ExportError as x:
            e.status, e.error = "failed", str(x)
        except Exception:                                     # never leak internals to the UI
            log.exception("export %s failed", export_id)
            e.status, e.error = "failed", "The export could not be produced. Try again, or contact the administrator if it keeps failing."
        e.finished = now(); db.commit()
