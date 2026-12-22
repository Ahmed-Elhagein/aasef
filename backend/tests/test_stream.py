"""Live monitoring: record-by-record scoring must match the offline pipeline, and the API must control the stream."""
import os
os.environ.setdefault("ADMIN_PASSWORD", "TestPass123!")
import json
import pandas as pd
from fastapi.testclient import TestClient
from backend.app import store
from backend.app.main import app
from backend.app.streaming import LiveEngine, RAW_FIELDS, BUFFER


def test_live_scores_match_offline():
    sc, t0 = store.scored(), pd.Timestamp("2014-03-01")
    f = store.raw_period(RAW_FIELDS, t0 - BUFFER, pd.Timestamp("2014-03-07"))          # what a replay reads
    e = LiveEngine(); e.reset("replay")
    e.prime(f.loc[t0 - BUFFER: t0 - pd.Timedelta(minutes=1), RAW_FIELDS])         # vectorised warm-up, as a replay does
    out = []
    for ts, r in f.loc[t0: "2014-03-06", RAW_FIELDS].iterrows():
        res, _ = e.process(ts, r.to_dict())
        if res:
            out.append(res)
    assert len(out) > 300 and out[0]["channels"]["GearOilTemp"]["z_smooth"] is not None   # no warm-up gap after priming
    for ch in ("Power", "GearOilTemp"):
        live = pd.Series({pd.Timestamp(x["t"]): x["channels"][ch]["z_smooth"] for x in out}).dropna().astype(float)
        assert len(live) > 100
        assert (live - sc[f"{ch}__z_smooth"].reindex(live.index)).abs().max() < 0.01
    assert e.process(out[0]["t"], {"WindSpeed": 8, "Power": 300})[0] is None          # out of order is rejected
    assert e.process("2030-01-01", {"WindSpeed": None, "Power": 300})[0] is None       # wind and power are required


def test_live_alert_matches_offline_alert():
    off = json.load(open(store.DATA / "alerts.json"))[0]
    t0 = pd.Timestamp(off["start"]) - pd.Timedelta(days=1)
    e = LiveEngine(); e.reset("replay")
    new = []
    for ts, r in store.raw_period(RAW_FIELDS, t0 - BUFFER, pd.Timestamp(off["end"])).iterrows():
        _, msgs = e.process(ts, r.to_dict())
        new += [m["alert"] for m in msgs if m["event"] == "new" and ts >= t0]
    assert any(a["start"] == off["start"] and a["primary_channel"] in off["channels"] for a in new)


def test_frames_kept_in_memory_are_compact():
    """The whole record stays loaded, so 64-bit floats here would not fit in a 1 GB container."""
    exact = pd.read_parquet(store.DATA / "features.parquet", columns=["GearOilTemp"]).GearOilTemp
    for df in (store.features(), store.scored()):
        assert not (df.dtypes == "float64").any() and isinstance(df.index, pd.DatetimeIndex)
    assert store.features().index.equals(exact.index)
    assert (store.features().GearOilTemp - exact).abs().max() < 1e-4


def test_stream_api():
    with TestClient(app) as c:
        H = {"Authorization": "Bearer " + c.post("/api/auth/login", data={"username": "admin@aasef.local", "password": "TestPass123!"}).json()["access_token"]}
        assert c.get("/api/stream/status").status_code == 401
        assert c.post("/api/stream/readings", headers=H, json={"readings": [{"timestamp": "2014-01-01", "values": {}}]}).status_code == 409
        s = c.post("/api/stream/start", headers=H, json={"source": "ingest"}).json()
        assert s["state"] == "running" and s["config"]["save_alerts"] is True
        f = store.features().loc["2014-03-01":"2014-03-02", RAW_FIELDS]
        rd = [{"timestamp": t.isoformat(), "values": {k: (None if v != v else float(v)) for k, v in r.items()}} for t, r in f.iterrows()]
        j = c.post("/api/stream/readings", headers=H, json={"readings": rd}).json()
        assert j["accepted"] == len(rd) and j["last"]["t"] == f.index[-1].isoformat()
        assert c.post("/api/stream/readings", headers=H, json={"readings": rd[:3]}).json()["skipped"] == 3
        lat = c.get("/api/stream/latest", headers=H, params={"limit": 10}).json()
        assert len(lat["readings"]) == 10 and "GearOilTemp" in lat["readings"][-1]["channels"]
        assert c.post("/api/stream/start", headers=H, json={"source": "replay", "start": "2031-01-01"}).status_code == 422
        assert c.post("/api/stream/start", headers=H, json={"source": "import", "dataset_id": "nope"}).status_code == 404
        assert c.post("/api/stream/stop", headers=H).json()["state"] == "stopped"


def test_ingest_survives_bad_clock_and_replay():
    v = {"WindSpeed": 8.2, "Power": 410}
    with TestClient(app) as c:
        H = {"Authorization": "Bearer " + c.post("/api/auth/login", data={"username": "admin@aasef.local", "password": "TestPass123!"}).json()["access_token"]}
        start = lambda **b: c.post("/api/stream/start", headers=H, json=b)
        push = lambda *ts: c.post("/api/stream/readings", headers=H, json={"readings": [{"timestamp": t, "values": v} for t in ts]}).json()
        assert start(source="ingest").status_code == 200
        j = push("2020-01-01T10:00", "2099-01-01T00:00", "2099-01-01T00:00Z", "2020-01-01T10:10")
        assert (j["accepted"], j["skipped"], j["skipped_future"]) == (2, 2, 2)              # the reading after the bad ones is scored
        local = pd.Timestamp.now(tz="UTC").tz_localize(None) + pd.Timedelta(hours=14)       # local time at UTC+14, sent without an offset
        assert push(local.isoformat())["accepted"] == 1

        assert start(source="replay", start="2014-03-01").status_code == 409                # does not silently end real monitoring
        assert start(source="ingest").status_code == 409
        s = c.get("/api/stream/status", headers=H).json()
        assert s["state"] == "running" and s["config"]["source"] == "ingest" and s["processed"] == 3
        assert start(source="replay", start="2014-03-01", replace=True).json()["config"]["source"] == "replay"
        assert start(source="replay", start="2014-03-02").status_code == 200                # a replay can still be restarted freely
        c.post("/api/stream/stop", headers=H)
