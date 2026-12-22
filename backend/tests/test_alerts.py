"""Merging channel events into turbine-level alerts must keep the largest deviation of each channel."""
import pandas as pd
from backend.app.streaming import LiveEngine
from backend.app import store
from backend.ml import aasef_ml as M

T = pd.Timestamp


def ev(ch, start, end, peak):
    return {"channel": ch, "start": T(start), "end": T(end), "peak": peak, "peak_time": T(start)}


def test_merge_keeps_largest_peak():
    big, small = ev("GearOilTemp", "2015-01-01 00:00", "2015-01-01 06:00", -9.0), ev("GearOilTemp", "2015-01-02 00:00", "2015-01-02 06:00", 4.5)
    a, = M.merge_events([small, big])                                      # input order does not matter
    assert a["channels"]["GearOilTemp"] == {"peak_z": -9.0, "peak_time": big["start"]}
    assert (a["start"], a["end"]) == (big["start"], small["end"])
    a, = M.merge_events([{**big, "peak": 4.5}, {**small, "peak": -9.0}])   # a later, larger peak still wins
    assert a["channels"]["GearOilTemp"]["peak_z"] == -9.0
    assert len(M.merge_events([big, ev("Power", "2015-01-03 00:00", "2015-01-03 06:00", 3.0)])) == 2   # over 24 h apart


def test_live_alert_keeps_largest_peak():
    e, ch = LiveEngine(), "GearOilTemp"
    thr = store.bundle()["thr"][ch]
    def event(start, end, peak):
        return {"start": T(start), "last": T(end), "n": 20, "peak": peak, "peak_time": T(start), "alert_id": None,
                "evidence": {"actual": 1.0, "expected": 0.0, "residual": peak, "unit": "degC"}}
    e._upsert_alert(ch, event("2015-01-01 00:00", "2015-01-01 06:00", 3 * thr), thr)
    e._upsert_alert(ch, event("2015-01-02 00:00", "2015-01-02 06:00", 1.1 * thr), thr)
    a, = e.alerts
    assert a["channels"][ch]["peak_z"] == round(3 * thr, 2) and a["evidence"]["residual"] == 3 * thr
    assert a["severity"] == "high" and a["end"] == "2015-01-02T06:00:00"
