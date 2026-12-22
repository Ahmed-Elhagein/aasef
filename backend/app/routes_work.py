"""Investigations, notes, runs, PDF reports, assistant."""
import io
from xml.sax.saxutils import escape
import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from . import store, rag
from .core import get_db, User, Alert, Investigation, Note, Run, current_user, require, now
from .routes_data import explain, alert_out
from ..ml import aasef_ml as M

router = APIRouter(prefix="/api")
ENG = require("admin", "engineer")


# ------------------------------------------------------------------ investigations
class InvIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    alert_id: str | None = None
    priority: str = Field("medium", pattern="^(low|medium|high)$")


class InvPatch(BaseModel):
    status: str | None = Field(None, pattern="^(open|in_review|closed)$")
    priority: str | None = Field(None, pattern="^(low|medium|high)$")
    outcome: str | None = Field(None, pattern="^(unconfirmed|confirmed_fault|false_positive)$")
    summary: str | None = Field(None, max_length=5000)
    owner_id: int | None = None


def inv_out(i: Investigation, db: Session, full=False):
    d = {"id": i.id, "title": i.title, "alert_id": i.alert_id, "status": i.status, "priority": i.priority,
         "outcome": i.outcome, "owner_id": i.owner_id, "created": i.created.isoformat(), "updated": i.updated.isoformat()}
    if full:
        notes = db.scalars(select(Note).where(Note.investigation_id == i.id).order_by(Note.created)).all()
        names = {u.id: u.name for u in db.scalars(select(User))}
        d["summary"] = i.summary
        d["notes"] = [{"id": n.id, "author": names.get(n.author_id), "text": n.text, "created": n.created.isoformat()} for n in notes]
        a = db.get(Alert, i.alert_id) if i.alert_id else None
        d["alert"] = {**alert_out(a, True), "explanation": explain(a)} if a else None
    return d


@router.post("/investigations", status_code=201, tags=["investigations"])
def create_inv(body: InvIn, db: Session = Depends(get_db), u: User = Depends(ENG)):
    a = None
    if body.alert_id:
        a = db.get(Alert, body.alert_id)
        if not a: raise HTTPException(404, "Alert not found")
    i = Investigation(title=body.title, alert_id=body.alert_id, priority=body.priority, owner_id=u.id,
                      summary=explain(a)["summary"] if a else "")
    db.add(i)
    if a: a.status = "investigating"
    db.commit()
    return inv_out(i, db, True)


@router.get("/investigations", tags=["investigations"])
def list_inv(status: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
             db: Session = Depends(get_db), _: User = Depends(current_user)):
    q = select(Investigation)
    if status: q = q.where(Investigation.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Investigation.updated.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": [inv_out(i, db) for i in rows]}


@router.get("/investigations/{iid}", tags=["investigations"])
def get_inv(iid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    i = db.get(Investigation, iid)
    if not i: raise HTTPException(404, "Investigation not found")
    return inv_out(i, db, True)


@router.patch("/investigations/{iid}", tags=["investigations"])
def patch_inv(iid: int, body: InvPatch, db: Session = Depends(get_db), _: User = Depends(ENG)):
    i = db.get(Investigation, iid)
    if not i: raise HTTPException(404, "Investigation not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(i, k, v)
    i.updated = now()
    if i.status == "closed" and i.alert_id:
        a = db.get(Alert, i.alert_id)
        if a: a.status = "dismissed" if i.outcome == "false_positive" else "acknowledged"
    db.commit()
    return inv_out(i, db, True)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/investigations/{iid}/notes", status_code=201, tags=["investigations"])
def add_note(iid: int, body: NoteIn, db: Session = Depends(get_db), u: User = Depends(ENG)):
    i = db.get(Investigation, iid)
    if not i: raise HTTPException(404, "Investigation not found")
    db.add(Note(investigation_id=iid, author_id=u.id, text=body.text)); i.updated = now(); db.commit()
    return inv_out(i, db, True)


# ------------------------------------------------------------------ reports (PDF)
@router.get("/investigations/{iid}/report.pdf", tags=["reports"])
def report(iid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    pdf = build_report(iid, db)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="aasef-investigation-{iid}.pdf"'})


def build_report(iid: int, db: Session) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    i = db.get(Investigation, iid)
    if not i: raise HTTPException(404, "Investigation not found")
    d = inv_out(i, db, True)
    ss = getSampleStyleSheet(); buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"AASEF investigation {iid}", leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=40)
    el = [Paragraph(f"AASEF Investigation #{iid}: {escape(i.title)}", ss["Title"]),
          Paragraph(f"Status: {i.status} | Priority: {i.priority} | Outcome: {i.outcome} | Generated: {now():%Y-%m-%d %H:%M} UTC", ss["Normal"]), Spacer(1, 10)]
    if d["alert"]:
        a = d["alert"]; ev = a["evidence"]
        el += [Paragraph("Alert evidence", ss["Heading2"]),
               Table([["Alert", a["id"]], ["Window", f"{a['start'][:16]} to {a['end'][:16]}"], ["Primary channel", a["primary_channel"]],
                      ["Severity", a["severity"]], ["Actual / expected", f"{ev['actual']} / {ev['expected']} {ev['unit']}"],
                      ["Channels involved", ", ".join(a["channels"])]],
                     colWidths=[120, 380], style=TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.grey), ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke)])),
               Spacer(1, 8), Paragraph(escape(a["explanation"]["summary"]), ss["Normal"])]
    if i.summary and not d["alert"]:
        el += [Paragraph(escape(i.summary), ss["Normal"])]
    el += [Paragraph("Investigation notes", ss["Heading2"])]
    el += [Paragraph(f"<b>{escape(n['author'] or 'Unknown')}</b> ({n['created'][:16]}): {escape(n['text'])}", ss["Normal"]) for n in d["notes"]] or [Paragraph("No notes.", ss["Normal"])]
    el += [Spacer(1, 12), Paragraph("Disclaimer: AASEF is an academic decision-support prototype. Alerts are statistical deviations and do not confirm a physical fault. "
                                     "Maintenance decisions must follow official procedures and qualified engineers.", ss["Italic"])]
    doc.build(el)
    return buf.getvalue()


# ------------------------------------------------------------------ analysis runs
class RunIn(BaseModel):
    start: str
    end: str


@router.post("/runs", status_code=201, tags=["runs"])
def create_run(body: RunIn, db: Session = Depends(get_db), u: User = Depends(ENG)):
    try:
        s, e = pd.Timestamp(body.start), pd.Timestamp(body.end)
    except Exception:
        raise HTTPException(422, "Invalid date")
    if e <= s: raise HTTPException(422, "end must be after start")
    if (e - s) > pd.Timedelta(days=3700): raise HTTPException(422, "Range too long")
    sc, thr = store.scored(), store.bundle()["thr"]
    w = sc.loc[s:e]
    per = {}
    for ch in store.NBM_CHANNELS:
        z = w[f"{ch}__z_smooth"]
        evs = M.events_from_score(z, thr[ch])
        per[ch] = {"events": len(evs), "scored_rows": int(z.notna().sum()),
                   "max_abs_z": store.js(z.abs().max()) if z.notna().any() else None,
                   "mae": store.js(w[f"{ch}__residual"].abs().mean()) if z.notna().any() else None}
    run = Run(params={"start": s.isoformat(), "end": e.isoformat()}, model_version=store.model_version(), user_id=u.id,
              summary={"operating_rows_scored": int(len(w)), "channels": per, "total_events": sum(v["events"] for v in per.values())})
    db.add(run); db.commit()
    return run_out(run)


def run_out(r: Run): return {"id": r.id, "status": r.status, "params": r.params, "summary": r.summary,
                              "model_version": r.model_version, "created": r.created.isoformat()}


@router.get("/runs", tags=["runs"])
def list_runs(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return [run_out(r) for r in db.scalars(select(Run).order_by(Run.created.desc()).limit(100))]


@router.get("/runs/{rid}", tags=["runs"])
def get_run(rid: int, db: Session = Depends(get_db), _: User = Depends(current_user)):
    r = db.get(Run, rid)
    if not r: raise HTTPException(404, "Run not found")
    return run_out(r)


# ------------------------------------------------------------------ model card
@router.get("/models/metrics", tags=["runs"])
def model_metrics(_: User = Depends(current_user)):
    return {"version": store.model_version(), **store.metrics()}


# ------------------------------------------------------------------ assistant (RAG)
class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    alert_id: str | None = None


@router.post("/assistant/query", tags=["assistant"])
def ask(body: AskIn, db: Session = Depends(get_db), _: User = Depends(current_user)):
    ctx = None
    if body.alert_id:
        a = db.get(Alert, body.alert_id)
        if not a: raise HTTPException(404, "Alert not found")
        ctx = explain(a)["summary"]
    return {**rag.answer(body.question, ctx), "disclaimer": "Decision support only. It does not authorise maintenance actions."}


@router.post("/assistant/reindex", tags=["assistant"])
def reindex(_: User = Depends(require("admin"))):
    rag.reset_index()
    ix = rag.index()
    return {"chunks": len(ix["items"]) if ix else 0, "documents": sorted({i["doc"] for i in ix["items"]}) if ix else []}


@router.get("/assistant/documents", tags=["assistant"])
def documents(_: User = Depends(current_user)):
    return rag.list_documents()


@router.post("/assistant/documents", status_code=201, tags=["assistant"])
async def upload_document(file: UploadFile = File(...), _: User = Depends(require("admin"))):
    data = await file.read(rag.MAX_BYTES + 1)
    try:
        return rag.save_document(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.delete("/assistant/documents/{name}", tags=["assistant"])
def remove_document(name: str, _: User = Depends(require("admin"))):
    if not rag.delete_document(name):
        raise HTTPException(404, "Document not found")
    return {"deleted": name}
