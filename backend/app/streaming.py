"""Live monitoring: readings arrive one 10-minute record at a time, are scored by the trained healthy-turbine
models as soon as they arrive, and every result is pushed to the connected browsers (Server-Sent Events).

Sources
  replay  - plays the stored SCADA history (or an imported CSV dataset) back as if it were live, one record
            every `interval_s` seconds. Useful for demos and for checking how fast an alert would have appeared.
  ingest  - waits for real readings POSTed to /api/stream/readings by a SCADA gateway or script.

Scoring is the same as the offline pipeline (backend.ml.aasef_ml): features over a rolling buffer, model
prediction, robust z, time-window smoothing, and the event rule (|z_smooth| above the calibrated threshold,
flags no more than 12 h apart, at least 12 flags spanning 3 h). Live alerts follow the same merge rule as
training (channel events within 24 h form one turbine-level alert).
"""
import asyncio, copy, json, time
from collections import deque
import numpy as np, pandas as pd
from threadpoolctl import threadpool_limits
from sqlalchemy import select
from . import store, imports
from .core import SessionLocal, Alert, now
from ..ml import aasef_ml as M

RAW_FIELDS = [f[0] for f in imports.FIELDS if f[0] != "Timestamps"]
BUFFER = pd.Timedelta(hours=84)          # 72 h longest smoothing window + 12 h longest power average
MAX_GAP, MIN_SPAN, MIN_N, MERGE = pd.Timedelta("12h"), pd.Timedelta("3h"), 12, pd.Timedelta("24h")
FUTURE_OFFSET, FUTURE_NAIVE = pd.Timedelta("1h"), pd.Timedelta("15h")   # clock error; no offset = may be local time (up to UTC+14)
KEEP_RECENT = 432                        # 3 days of 10-minute results for clients that join late


def _win(ch, smooth):
    return pd.Timedelta(smooth.get(ch, "6h") if isinstance(smooth, dict) else smooth)


class StreamBusy(RuntimeError):
    """Real readings are being received; replacing that stream must be asked for explicitly."""


def in_future(ts) -> bool:
    """True if a pushed reading is dated later than any plausible clock. Accepting one would make every
    correct reading after it look out of order."""
    ts = pd.Timestamp(ts)
    utc = pd.Timestamp.now(tz="UTC")
    return ts > utc + FUTURE_OFFSET if ts.tzinfo is not None else ts > utc.tz_localize(None) + FUTURE_NAIVE


class LiveEngine:
    def __init__(self):
        self.subs: set[asyncio.Queue] = set()
        self.lock = asyncio.Lock()
        self.task: asyncio.Task | None = None
        self.reset()

    # ------------------------------------------------------------------ state
    def reset(self, source="idle", **cfg):
        self.cfg = {"source": source, **cfg}
        self.state = "idle" if source == "idle" else "running"
        self.error = ""
        self.buf = pd.DataFrame(columns=RAW_FIELDS, dtype=float)
        self.zh = {ch: deque() for ch in M.CHANNELS}          # (timestamp, z) inside the smoothing window
        self.ev = {ch: None for ch in M.CHANNELS}             # open channel event
        self.alerts: list[dict] = []                          # live turbine-level alerts (newest last)
        self.recent: deque = deque(maxlen=KEEP_RECENT)
        self.seq = 0
        self.processed = self.skipped = 0
        self.last_ts: pd.Timestamp | None = None
        self.started = time.time()

    def status(self):
        return {"state": self.state, "error": self.error, "config": self.cfg, "processed": self.processed,
                "skipped": self.skipped, "last_timestamp": self.last_ts.isoformat() if self.last_ts is not None else None,
                "subscribers": len(self.subs), "running_for_s": round(time.time() - self.started, 1),
                "thresholds": store.bundle()["thr"], "smoothing": store.bundle()["smooth"],
                "active_alerts": sum(a["state"] == "active" for a in self.alerts), "model_version": store.model_version()}

    def snapshot(self):
        alerts = [{k: v for k, v in a.items() if k != "_sig"} for a in self.alerts[-50:]]
        return {"type": "snapshot", "status": self.status(), "readings": list(self.recent), "alerts": alerts}

    # ------------------------------------------------------------------ scoring of one record
    def process(self, ts, values: dict) -> tuple[dict | None, list[dict]]:
        """Score one reading. Returns (result or None if rejected, alert messages)."""
        # One row at a time: a single thread is faster than an OpenMP team, and cannot stall when the CPU is busy.
        with threadpool_limits(limits=1, user_api="openmp"):
            return self._process(ts, values)

    def _process(self, ts, values: dict) -> tuple[dict | None, list[dict]]:
        ts = pd.Timestamp(ts)
        if self.cfg["source"] == "ingest" and in_future(ts):
            self.skipped += 1
            return None, []
        if ts.tzinfo is not None:
            ts = ts.tz_convert("UTC").tz_localize(None)
        if self.last_ts is not None and ts <= self.last_ts:
            self.skipped += 1
            return None, []                                   # duplicate or out of order
        row = {}
        for k in RAW_FIELDS:
            v = values.get(k)
            try:
                v = float(v) if v is not None else np.nan
            except (TypeError, ValueError):
                v = np.nan
            lo, hi = imports.VALID.get(k, (-np.inf, np.inf))
            row[k] = v if np.isfinite(v) and lo <= v <= hi else np.nan
        if np.isnan(row["WindSpeed"]) or np.isnan(row["Power"]):
            self.skipped += 1
            return None, []
        self.last_ts = ts
        self.buf.loc[ts] = row
        self.buf = self.buf[self.buf.index > ts - BUFFER]
        d = M.add_features(self.buf)
        r = d.iloc[[-1]]
        b = store.bundle()
        out, msgs = {}, []
        for ch, (target, feats) in M.CHANNELS.items():
            thr = b["thr"][ch]
            res = {"threshold": thr, "actual": store.js(r[target].iloc[0]), "expected": None, "residual": None,
                   "z": None, "z_smooth": None, "status": "not_scored"}
            ok = bool(r.op.iloc[0]) and not r[feats + [target]].isna().any(axis=1).iloc[0] \
                and not (ch in M.CHANNEL_START and ts < pd.Timestamp(M.CHANNEL_START[ch]))
            if ok:
                exp = float(b["models"][ch].predict(r[feats])[0])
                if ch == "Power":
                    exp = min(max(exp, 0.0), M.P_RATED)
                resid = float(r[target].iloc[0]) - exp
                z = (resid - b["stats"][ch]["median"]) / b["stats"][ch]["mad"]
                q = self.zh[ch]
                q.append((ts, z))
                while q and q[0][0] <= ts - _win(ch, b["smooth"]):
                    q.popleft()
                zs = float(np.mean([x[1] for x in q])) if len(q) >= 6 else None
                res.update(expected=round(exp, 3), residual=round(resid, 3), z=round(z, 3),
                           z_smooth=None if zs is None else round(zs, 3))
                msgs += self._event(ch, ts, zs, thr, res)
                res["status"] = self._status(ch, zs, thr)
            out[ch] = res
        msgs += self._close_stale(ts)
        self.processed += 1
        self.seq += 1
        inputs = {k: store.js(row[k]) for k in ("WindSpeed", "Power", "EnvirTemp", "NacelTemp", "RotorRPM", "Pitch")}
        result = {"type": "reading", "seq": self.seq, "t": ts.isoformat(), "operating": bool(r.op.iloc[0]),
                  "inputs": inputs, "channels": out}
        self.recent.append(result)
        return result, msgs

    def prime(self, frame: pd.DataFrame):
        """Load the history before the first live record in one vectorised pass: fills the feature buffer and the
        smoothing windows so the first live reading is scored exactly as it would be mid-stream. Alerts are not
        raised for this history."""
        f = frame[[c for c in RAW_FIELDS if c in frame.columns]].reindex(columns=RAW_FIELDS).astype(float)
        for k in RAW_FIELDS:
            lo, hi = imports.VALID.get(k, (-np.inf, np.inf))
            f.loc[~f[k].between(lo, hi), k] = np.nan
        f = f.dropna(subset=["WindSpeed", "Power"])
        f = f[~f.index.duplicated()].sort_index()
        if f.empty:
            return
        end = f.index[-1]
        self.buf, self.last_ts = f[f.index > end - BUFFER].copy(), end
        b = store.bundle()
        sc = M.channel_scores(M.add_features(self.buf), b["models"], b["stats"], b["smooth"])
        for ch, d in sc.items():
            z = d["z"].dropna()
            z = z[z.index > end - _win(ch, b["smooth"])]
            self.zh[ch] = deque(zip(z.index, z.values))

    def _status(self, ch, zs, thr):
        if zs is None:
            return "warming_up"
        e = self.ev[ch]
        if abs(zs) > thr:
            return "alert" if e and e.get("alert_id") else "watch"
        return "watch" if abs(zs) > 0.75 * thr else "ok"

    # ------------------------------------------------------------------ events and alerts
    def _event(self, ch, ts, zs, thr, res):
        if zs is None or abs(zs) <= thr:
            return []
        e = self.ev[ch]
        if e and ts - e["last"] > MAX_GAP:
            e = None
        if e is None:
            e = self.ev[ch] = {"start": ts, "last": ts, "n": 0, "peak": zs, "peak_time": ts, "evidence": None, "alert_id": None}
        e["last"], e["n"] = ts, e["n"] + 1
        if abs(zs) >= abs(e["peak"]) or e["evidence"] is None:
            e.update(peak=zs, peak_time=ts, evidence={"actual": res["actual"], "expected": res["expected"],
                                                       "residual": res["residual"], "unit": "kW" if ch == "Power" else "degC"})
        if e["n"] >= MIN_N and e["last"] - e["start"] >= MIN_SPAN:
            m = self._upsert_alert(ch, e, thr)
            return [m] if m else []
        return []

    def _close_stale(self, ts):
        msgs = []
        for ch, e in self.ev.items():
            if e and ts - e["last"] > MAX_GAP:
                self.ev[ch] = None
        for a in self.alerts:
            if a["state"] == "active" and all(self.ev[c] is None or self.ev[c].get("alert_id") != a["id"] for c in a["channels"]) \
                    and ts - pd.Timestamp(a["end"]) > MAX_GAP:
                a["state"] = "closed"
                msgs.append({"type": "alert", "event": "closed", "alert": {k: v for k, v in copy.deepcopy(a).items() if k != "_sig"}})
        return msgs

    def _upsert_alert(self, ch, e, thr):
        b = store.bundle()
        new = e["alert_id"] is None
        if new:                                               # join a live alert that is recent enough, else open one
            near = [a for a in self.alerts if e["start"] <= pd.Timestamp(a["end"]) + MERGE]
            a = near[-1] if near else None
            if a is None:
                a = {"id": "LIVE-" + e["start"].strftime("%Y%m%d%H%M"), "start": e["start"].isoformat(), "end": e["last"].isoformat(),
                     "channels": {}, "state": "active", "detected_at": e["last"].isoformat()}
                self.alerts.append(a)
                self.alerts = self.alerts[-200:]
            e["alert_id"] = a["id"]
        a = next(x for x in self.alerts if x["id"] == e["alert_id"])
        a["state"] = "active"
        a["end"] = max(pd.Timestamp(a["end"]), e["last"]).isoformat()
        old = a["channels"].get(ch)                           # an earlier event of this alert may hold the larger peak
        if old is None or abs(e["peak"]) >= abs(old["peak_z"]):
            a["channels"][ch] = {"peak_z": round(e["peak"], 2), "peak_time": e["peak_time"].isoformat(), "evidence": e["evidence"]}
        span_h = (pd.Timestamp(a["end"]) - pd.Timestamp(a["start"])) / pd.Timedelta(hours=1)
        ratio = {c: abs(v["peak_z"]) / b["thr"][c] for c, v in a["channels"].items()}
        a["primary_channel"] = max(ratio, key=ratio.get)
        a["span_hours"] = round(span_h, 1)
        a["severity"] = max((M.severity(v["peak_z"], b["thr"][c], span_h) for c, v in a["channels"].items()),
                            key=["low", "medium", "high"].index)
        a["evidence"] = a["channels"][a["primary_channel"]]["evidence"]
        # announce (and save) only meaningful changes: a new alert, a new channel, a peak that grew by a whole
        # standard deviation, another severity,
        # or every 6 hours of duration so the end time stays current
        sig = (tuple(sorted((c, round(v["peak_z"])) for c, v in a["channels"].items())), a["severity"], int(span_h // 6))
        if not new and sig == a.get("_sig"):
            return None
        a["_sig"] = sig
        if self.cfg.get("save_alerts"):
            self._save(a)
        out = {k: v for k, v in copy.deepcopy(a).items() if k != "_sig"}
        return {"type": "alert", "event": "new" if new and len(a["channels"]) == 1 else "updated", "alert": out}

    def _save(self, a):
        """Write the live alert to the alert register so it can be reviewed and investigated like any other."""
        payload = {"channels": {c: {"peak_z": v["peak_z"], "peak_time": v["peak_time"]} for c, v in a["channels"].items()},
                   "evidence": a["evidence"], "source": "live"}
        with SessionLocal() as db:
            row = db.get(Alert, a["id"])
            if row is None:
                row = Alert(id=a["id"], status="open")
                db.add(row)
            row.start, row.end, row.span_hours = a["start"], a["end"], a["span_hours"]
            row.primary_channel, row.severity, row.payload, row.updated = a["primary_channel"], a["severity"], payload, now()
            db.commit()

    # ------------------------------------------------------------------ fan-out
    def subscribe(self) -> asyncio.Queue:
        q = asyncio.Queue(maxsize=2000)
        self.subs.add(q)
        return q

    def unsubscribe(self, q):
        self.subs.discard(q)

    def publish(self, msg: dict):
        for q in list(self.subs):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:                         # a slow client: drop its backlog, resend the state
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(self.snapshot())

    async def feed(self, ts, values, broadcast=True):
        async with self.lock:
            result, msgs = await asyncio.to_thread(self.process, ts, values)
        if broadcast:
            if result:
                self.publish(result)
            for m in msgs:
                self.publish(m)
        return result, msgs

    # ------------------------------------------------------------------ control
    async def start(self, source: str, start=None, end=None, dataset_id=None, interval_s=1.0, save_alerts=False,
                    replace=False):
        warm = play = None
        if source in ("replay", "import"):                    # check the period before touching a running stream
            if source == "replay":
                index = store.features().index
            else:
                frame = imports.load(dataset_id)[0]
                index = frame.index
            t0 = pd.Timestamp(start) if start else index.min()
            t1 = pd.Timestamp(end) if end else index.max()
            if source == "replay":
                frame = await asyncio.to_thread(store.raw_period, RAW_FIELDS, t0 - BUFFER, t1)
            warm = frame.loc[t0 - BUFFER: t0 - pd.Timedelta(minutes=1)]
            play = frame.loc[t0:t1]
            if play.empty:
                raise ValueError("No records in the chosen period.")
        if self.cfg["source"] == "ingest" and self.state == "running" and not replace:
            raise StreamBusy("The stream is receiving readings from an external system. Stop it first, or send replace=true to end it.")
        await self.stop(announce=False)
        self.reset(source, start=start, end=end, dataset_id=dataset_id, interval_s=interval_s, save_alerts=save_alerts)
        if play is None:                                      # ingest: readings arrive over HTTP
            self.publish({"type": "status", "status": self.status()})
            return self.status()
        self.cfg.update(start=play.index.min().isoformat(), end=play.index.max().isoformat(), records=int(len(play)))
        self.task = asyncio.create_task(self._run(warm, play, interval_s))
        return self.status()

    async def _run(self, warm, play, interval_s):
        try:
            self.state = "warming_up"
            self.publish({"type": "status", "status": self.status()})
            async with self.lock:                             # history before the start fills the buffers, not shown
                await asyncio.to_thread(self.prime, warm)
            self.state = "running"
            self.publish(self.snapshot())
            for ts, r in play.iterrows():
                t = time.monotonic()
                await self.feed(ts, r.to_dict())
                await asyncio.sleep(max(0.0, interval_s - (time.monotonic() - t)))
            self.state = "finished"
        except asyncio.CancelledError:
            raise
        except Exception as x:                                # keep the server alive, show the reason in the UI
            self.state, self.error = "failed", f"{type(x).__name__}: {x}"
        self.publish({"type": "status", "status": self.status()})

    async def stop(self, announce=True):
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        self.task = None
        if self.state != "idle":
            self.state = "stopped"
        if not announce:                                       # internal use (restart, server shutdown): no status needed
            return None
        self.publish({"type": "status", "status": self.status()})
        return self.status()


engine = LiveEngine()


def sse(msg: dict) -> str:
    return f"event: {msg['type']}\ndata: {json.dumps(msg, default=str)}\n\n"
