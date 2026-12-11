"""CSV imports (with column mapping) and background exports."""
import secrets
import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from . import imports, exports, store
from .core import get_db, User, ImportedDataset, Export, current_user, require

router = APIRouter(prefix="/api")
ENG = require("admin", "engineer")


# ------------------------------------------------------------------ imports
@router.post("/imports/preview", tags=["imports"])
async def import_preview(file: UploadFile = File(...), _: User = Depends(ENG)):
    """Step 1: upload a CSV. Returns its columns, a sample and a suggested mapping onto AASEF signals."""
    data = await file.read(imports.MAX_BYTES + 1)
    try:
        return imports.preview(file.filename or "", data)
    except imports.ImportError_ as e:
        raise HTTPException(422, str(e))


class ImportIn(BaseModel):
    token: str
    name: str = Field(min_length=1, max_length=200)
    filename: str = Field("", max_length=255)
    mapping: dict[str, str]
    units: dict[str, str] = {}
    timestamp_format: str | None = Field(None, max_length=60)
    dayfirst: bool = False
    dry_run: bool = False


def ds_out(d: ImportedDataset, full=False):
    o = {"id": d.id, "name": d.name, "filename": d.filename, "rows": d.rows, "created": d.created.isoformat(),
         "start": d.quality.get("start"), "end": d.quality.get("end"), "total_events": d.scoring.get("total_events", 0),
         "scored_channels": [c for c, v in d.scoring.get("channels", {}).items() if v.get("scored")]}
    if full:
        o.update(mapping=d.mapping, quality=d.quality, scoring=d.scoring)
    return o


@router.post("/imports", tags=["imports"])
def import_commit(body: ImportIn, db: Session = Depends(get_db), u: User = Depends(ENG)):
    """Step 2: apply the mapping. With dry_run=true only validates and returns the quality report and model results."""
    try:
        data, quality = imports.build(body.token, body.mapping, body.units, body.timestamp_format, body.dayfirst)
    except imports.ImportError_ as e:
        raise HTTPException(422, str(e))
    scored, scoring = imports.score(data)
    if body.dry_run:
        return {"dry_run": True, "quality": quality, "scoring": scoring}
    ds = ImportedDataset(id=f"IMP-{secrets.token_hex(3).upper()}", name=body.name.strip(),
                         filename=(body.filename or "upload.csv")[-255:], rows=len(data), quality=quality, scoring=scoring,
                         mapping={"columns": {k: v for k, v in body.mapping.items() if v}, "units": quality["units"],
                                  "timestamp_format": body.timestamp_format, "dayfirst": body.dayfirst}, user_id=u.id)
    imports.save(ds.id, data, scored)
    db.add(ds); db.commit()
    imports.staged(body.token).unlink(missing_ok=True)
    return ds_out(ds, True)


@router.get("/imports", tags=["imports"])
def list_imports(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return [ds_out(d) for d in db.scalars(select(ImportedDataset).order_by(ImportedDataset.created.desc()))]


def _ds(db, dsid) -> ImportedDataset:
    d = db.get(ImportedDataset, dsid)
    if not d: raise HTTPException(404, "Imported dataset not found")
    return d


@router.get("/imports/{dsid}", tags=["imports"])
def get_import(dsid: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    return ds_out(_ds(db, dsid), True)


@router.get("/imports/{dsid}/series", tags=["imports"])
def import_series(dsid: str, name: str, start: str | None = None, end: str | None = None,
                  points: int = Query(1500, ge=50, le=5000), db: Session = Depends(get_db), _: User = Depends(current_user)):
    _ds(db, dsid)
    data, scored = imports.load(dsid)
    if name not in data.columns:
        raise HTTPException(422, f"'{name}' is not in this dataset")
    out = {}
    t, v = store.series(data, name, start, end, points)
    out[name] = {"unit": store.unit(name), "timestamps": t, "values": v}
    if f"{name}__expected" in scored:
        for k in ("expected", "z_smooth"):
            t2, v2 = store.series(scored, f"{name}__{k}", start, end, points)
            out[f"{name}.{k}"] = {"unit": store.unit(name) if k == "expected" else "z", "timestamps": t2, "values": v2}
    return {"series": out}


@router.delete("/imports/{dsid}", tags=["imports"])
def delete_import(dsid: str, db: Session = Depends(get_db), _: User = Depends(ENG)):
    d = _ds(db, dsid)
    imports.remove(d.id); db.delete(d); db.commit()
    return {"deleted": dsid}


# ------------------------------------------------------------------ exports
class ExportIn(BaseModel):
    kind: str
    params: dict = {}


def ex_out(e: Export):
    return {"id": e.id, "kind": e.kind, "kind_label": exports.KINDS.get(e.kind, e.kind), "params": e.params, "status": e.status,
            "error": e.error or None, "filename": e.filename or None, "size_bytes": e.size_bytes, "rows": e.rows,
            "created": e.created.isoformat(), "finished": e.finished.isoformat() if e.finished else None,
            "expires": exports.expires(e).isoformat(), "user_id": e.user_id}


def _mine(db, eid, u) -> Export:
    e = db.get(Export, eid)
    if not e or (e.user_id != u.id and u.role != "admin"):
        raise HTTPException(404, "Export not found")
    return e


@router.post("/exports", status_code=202, tags=["exports"])
def create_export(body: ExportIn, bg: BackgroundTasks, db: Session = Depends(get_db), u: User = Depends(current_user)):
    """Queue an export. Poll GET /api/exports/{id} (or the Exports screen) until it is completed, then download it."""
    try:
        params = exports.validate(body.kind, body.params)
    except exports.ExportError as e:
        raise HTTPException(422, str(e))
    e = Export(kind=body.kind, params=params, user_id=u.id)
    db.add(e); db.commit()
    bg.add_task(exports.run, e.id)
    return ex_out(e)


@router.get("/exports", tags=["exports"])
def list_exports(db: Session = Depends(get_db), u: User = Depends(current_user)):
    exports.purge_expired(db)
    q = select(Export).order_by(Export.created.desc()).limit(200)
    if u.role != "admin":
        q = q.where(Export.user_id == u.id)
    return [ex_out(e) for e in db.scalars(q)]


@router.get("/exports/{eid}", tags=["exports"])
def get_export(eid: int, db: Session = Depends(get_db), u: User = Depends(current_user)):
    return ex_out(_mine(db, eid, u))


@router.get("/exports/{eid}/download", tags=["exports"])
def download_export(eid: int, db: Session = Depends(get_db), u: User = Depends(current_user)):
    e = _mine(db, eid, u)
    p = exports.path_for(e)
    if e.status != "completed" or not p.exists():
        raise HTTPException(409, "This export is not ready to download.")
    media = "application/pdf" if e.filename.endswith(".pdf") else "text/csv"
    return FileResponse(p, media_type=media, filename=e.filename)


@router.delete("/exports/{eid}", tags=["exports"])
def delete_export(eid: int, db: Session = Depends(get_db), u: User = Depends(current_user)):
    e = _mine(db, eid, u)
    if e.filename:
        exports.path_for(e).unlink(missing_ok=True)
    db.delete(e); db.commit()
    return {"deleted": eid}
