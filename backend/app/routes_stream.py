"""Live monitoring API: start/stop a stream, push readings, and subscribe to scored results (Server-Sent Events)."""
import asyncio
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from .core import get_db, User, ImportedDataset, current_user, require
from .streaming import engine, in_future, sse, StreamBusy

router = APIRouter(prefix="/api/stream", tags=["live"])
ENG = require("admin", "engineer")
HEARTBEAT_S = 15


class StartIn(BaseModel):
    source: Literal["replay", "import", "ingest"] = "replay"
    start: str | None = Field(None, description="First timestamp to play (replay/import). Default: start of the data.")
    end: str | None = None
    dataset_id: str | None = Field(None, description="Imported dataset id, for source=import")
    interval_s: float = Field(1.0, ge=0.05, le=600, description="Seconds between records (one record = 10 minutes)")
    save_alerts: bool | None = Field(None, description="Write live alerts to the alert register. Default: only for ingest.")
    replace: bool = Field(False, description="End a running ingest stream. Without it, starting over one returns 409.")


@router.post("/start")
async def start(body: StartIn, db: Session = Depends(get_db), _: User = Depends(ENG)):
    """Start a live stream. Replaces a running replay; a running ingest stream is replaced only with replace=true."""
    if body.source == "import" and (not body.dataset_id or not db.get(ImportedDataset, body.dataset_id)):
        raise HTTPException(404, "Imported dataset not found")
    save = body.source == "ingest" if body.save_alerts is None else body.save_alerts
    try:
        return await engine.start(body.source, body.start, body.end, body.dataset_id, body.interval_s, save, body.replace)
    except StreamBusy as e:
        raise HTTPException(409, str(e))
    except (ValueError, KeyError) as e:
        raise HTTPException(422, str(e))


@router.post("/stop")
async def stop(_: User = Depends(ENG)):
    return await engine.stop()


@router.get("/status")
def status(_: User = Depends(current_user)):
    return engine.status()


@router.get("/latest")
def latest(limit: int = 144, _: User = Depends(current_user)):
    """The most recent scored readings and live alerts (for clients that poll instead of subscribing)."""
    s = engine.snapshot()
    return {**s, "readings": s["readings"][-max(1, min(limit, 432)):]}


class Reading(BaseModel):
    timestamp: str
    values: dict[str, float | None] = Field(description="AASEF signal names, e.g. WindSpeed, Power, GearOilTemp, in kW / m/s / degC")


class ReadingsIn(BaseModel):
    readings: list[Reading] = Field(min_length=1, max_length=5000)


@router.post("/readings")
async def push_readings(body: ReadingsIn, _: User = Depends(ENG)):
    """Push real 10-minute readings (oldest first). Each one is scored at once and sent to all subscribers."""
    if engine.cfg["source"] != "ingest" or engine.state not in ("running",):
        raise HTTPException(409, "Start a stream with source 'ingest' first (POST /api/stream/start).")
    accepted, alerts, future, last = 0, 0, 0, None
    for r in body.readings:
        try:
            future += in_future(r.timestamp)
            res, msgs = await engine.feed(r.timestamp, r.values)
        except (ValueError, TypeError) as e:
            raise HTTPException(422, f"Reading {r.timestamp}: {e}")
        accepted += res is not None
        alerts += len(msgs)
        last = res or last
    return {"accepted": accepted, "skipped": len(body.readings) - accepted, "skipped_future": future,
            "alert_messages": alerts, "last": last}


@router.get("/events")
async def events(request: Request, _: User = Depends(current_user)):
    """Server-Sent Events. First a `snapshot`, then a `reading` for every scored record, `alert` when a live
    alert opens, grows or closes, and `status` when the stream starts or stops. A comment line every 15 s keeps
    proxies from closing the connection."""
    q = engine.subscribe()

    async def gen():
        try:
            yield "retry: 3000\n\n" + sse(engine.snapshot())
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), HEARTBEAT_S)
                    yield sse(msg)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            engine.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
