"""CSV import with column mapping, background exports and user administration."""
import os
os.environ["ADMIN_PASSWORD"] = "TestPass123!"
import io
import numpy as np, pandas as pd
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app import store


def H(c, email="admin@aasef.local", pw="TestPass123!"):
    r = c.post("/api/auth/login", data={"username": email, "password": pw}); assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def vendor_csv(days=20, minute_rows=False) -> bytes:
    """A CSV in another vendor's layout: own column names, semicolons, decimal commas, W and degF, no gearbox bearing."""
    f = store.features()
    d = f.loc["2014-05-01":pd.Timestamp("2014-05-01") + pd.Timedelta(days=days)]
    out = pd.DataFrame({
        "Date/Time": d.index.strftime("%d/%m/%Y %H:%M"),
        "Wind Speed (m/s)": d.WindSpeed, "WS std": d.StdDevWindSpeed, "Yaw error": d.WindDirRel,
        "Active Power [W]": d.Power * 1000, "Ambient Temp F": d.EnvirTemp * 9 / 5 + 32,
        "Nacelle temp F": d.NacelTemp * 9 / 5 + 32, "Gearbox oil temp F": d.GearOilTemp * 9 / 5 + 32,
        "Comment": "ok",
    })
    if minute_rows:   # 1-minute rows -> must be averaged to 10 minutes
        out = out.loc[out.index.repeat(10)].reset_index(drop=True)
        ts = pd.to_datetime(out["Date/Time"], format="%d/%m/%Y %H:%M") + pd.to_timedelta(np.tile(np.arange(10), len(out) // 10), unit="min")
        out["Date/Time"] = ts.dt.strftime("%d/%m/%Y %H:%M")
    return out.to_csv(sep=";", decimal=",", index=False).encode()


def test_csv_import_with_mapping():
    with TestClient(app) as c:
        A = H(c)
        c.post("/api/auth/register", json={"email": "imp-viewer@x.com", "name": "V", "password": "Viewer1234"})
        V = H(c, "imp-viewer@x.com", "Viewer1234")
        up = lambda h, name, data: c.post("/api/imports/preview", headers=h, files={"file": (name, data)})
        assert up(V, "a.csv", vendor_csv(3)).status_code == 403                  # viewers cannot import
        assert up(A, "a.xlsx", b"PK..").status_code == 422
        assert up(A, "a.csv", b"").status_code == 422
        assert up(A, "a.csv", b"one,two\n1,2\n").status_code == 422              # too few columns

        p = up(A, "vendor export.csv", vendor_csv()).json()
        assert p["delimiter"] == ";" and p["decimal"] == ","
        m = p["suggested_mapping"]
        assert m["Timestamps"] == "Date/Time" and m["WindSpeed"] == "Wind Speed (m/s)" and m["Power"] == "Active Power [W]"
        assert m.get("GearOilTemp") == "Gearbox oil temp F" and "Comment" not in m.values()
        assert any(x["name"] == "Date/Time" and x["looks_like_time"] for x in p["profiles"])

        body = {"token": p["token"], "name": "May 2014 vendor export", "filename": p["filename"], "mapping": m,
                "units": {"power": "W", "temp": "degF"}, "timestamp_format": "%d/%m/%Y %H:%M"}
        # blocking validation
        bad = c.post("/api/imports", headers=A, json={**body, "mapping": {**m, "Power": ""}})
        assert bad.status_code == 422 and "Active power" in bad.json()["detail"]
        twice = c.post("/api/imports", headers=A, json={**body, "mapping": {**m, "NacelTemp": m["GearOilTemp"]}})
        assert twice.status_code == 422 and "one field only" in twice.json()["detail"]
        txt = c.post("/api/imports", headers=A, json={**body, "mapping": {**m, "Pitch": "Comment"}})
        assert txt.status_code == 422 and "numbers" in txt.json()["detail"]
        assert c.post("/api/imports", headers=A, json={**body, "units": {"power": "GW"}}).status_code == 422

        dry = c.post("/api/imports", headers=A, json={**body, "dry_run": True}).json()
        assert dry["dry_run"] and dry["quality"]["rows_usable"] > 500
        assert c.get("/api/imports", headers=A).json() == []                     # dry run stores nothing

        r = c.post("/api/imports", headers=A, json=body)
        assert r.status_code == 200, r.text
        ds = r.json()
        sc = ds["scoring"]["channels"]
        assert sc["Power"]["scored"] and sc["GearOilTemp"]["scored"]
        assert not sc["GearBearTemp"]["scored"] and "GearBearTemp" in sc["GearBearTemp"]["reason"]
        assert sc["Power"]["mae"] < 40                                           # units converted W -> kW
        assert abs(sc["GearOilTemp"]["mae"]) < 5                                 # degF -> degC
        assert ds["quality"]["start"].startswith("2014-05-01")
        assert c.post("/api/imports", headers=A, json=body).status_code == 422    # staged file consumed

        assert [d["id"] for d in c.get("/api/imports", headers=V).json()] == [ds["id"]]
        s = c.get(f"/api/imports/{ds['id']}/series", headers=V, params={"name": "GearOilTemp"}).json()["series"]
        assert "GearOilTemp.expected" in s and len(s["GearOilTemp"]["values"]) > 100
        assert c.get(f"/api/imports/{ds['id']}/series", headers=V, params={"name": "Pitch"}).status_code == 422
        assert c.delete(f"/api/imports/{ds['id']}", headers=V).status_code == 403

        # 1-minute data is averaged to 10 minutes
        p2 = up(A, "minute.csv", vendor_csv(3, minute_rows=True)).json()
        q = c.post("/api/imports", headers=A, json={**body, "token": p2["token"], "dry_run": True}).json()["quality"]
        assert q["rows_in_file"] > 5 * q["rows_usable"] and q["notes"]

        # export the imported dataset, then delete it
        e = c.post("/api/exports", headers=A, json={"kind": "import_csv", "params": {"dataset_id": ds["id"]}}).json()
        assert c.get(f"/api/exports/{e['id']}", headers=A).json()["status"] == "completed"
        csv = pd.read_csv(io.BytesIO(c.get(f"/api/exports/{e['id']}/download", headers=A).content))
        assert "GearOilTemp_expected" in csv.columns and len(csv) == ds["rows"]
        assert c.delete(f"/api/imports/{ds['id']}", headers=A).status_code == 200
        assert c.get(f"/api/imports/{ds['id']}", headers=A).status_code == 404


def test_exports_status_and_download():
    with TestClient(app) as c:
        A = H(c)
        c.post("/api/auth/register", json={"email": "exp-viewer@x.com", "name": "V", "password": "Viewer1234"})
        V = H(c, "exp-viewer@x.com", "Viewer1234")
        assert c.post("/api/exports", headers=V, json={"kind": "nope"}).status_code == 422
        assert c.post("/api/exports", headers=V, json={"kind": "signals_csv", "params": {"names": ["Power"], "start": "2010-01-01", "end": "2014-01-01"}}).status_code == 422
        assert c.post("/api/exports", headers=V, json={"kind": "signals_csv", "params": {"names": ["Bogus"], "start": "2014-01-01", "end": "2014-01-05"}}).status_code == 422

        r = c.post("/api/exports", headers=V, json={"kind": "alerts_csv", "params": {"severity": "high"}})
        assert r.status_code == 202 and r.json()["status"] == "queued"            # returned before the job runs
        j = c.get(f"/api/exports/{r.json()['id']}", headers=V).json()
        assert j["status"] == "completed" and j["rows"] > 0 and j["filename"] == "aasef-alerts.csv"
        df = pd.read_csv(io.BytesIO(c.get(f"/api/exports/{j['id']}/download", headers=V).content))
        assert set(df.severity) == {"high"} and len(df) == j["rows"]

        s = c.post("/api/exports", headers=V, json={"kind": "signals_csv", "params": {"names": ["GearOilTemp", "WindSpeed"], "start": "2014-03-01", "end": "2014-03-08"}}).json()
        df = pd.read_csv(io.BytesIO(c.get(f"/api/exports/{s['id']}/download", headers=V).content))
        assert {"timestamp", "GearOilTemp", "GearOilTemp_expected", "GearOilTemp_deviation_sd", "WindSpeed"} <= set(df.columns)
        assert "WindSpeed_expected" not in df.columns and 100 < len(df) <= 1009

        failed = c.post("/api/exports", headers=V, json={"kind": "investigation_pdf", "params": {"investigation_id": 99999}}).json()
        f = c.get(f"/api/exports/{failed['id']}", headers=V).json()
        assert f["status"] == "failed" and "no longer exists" in f["error"]
        assert c.get(f"/api/exports/{failed['id']}/download", headers=V).status_code == 409

        # privacy: viewers see only their own jobs, the admin sees all
        mine = {e["id"] for e in c.get("/api/exports", headers=V).json()}
        assert {j["id"], s["id"], failed["id"]} <= mine
        a_job = c.post("/api/exports", headers=A, json={"kind": "alerts_csv", "params": {}}).json()
        assert a_job["id"] not in {e["id"] for e in c.get("/api/exports", headers=V).json()}
        assert c.get(f"/api/exports/{a_job['id']}/download", headers=V).status_code == 404
        assert a_job["id"] in {e["id"] for e in c.get("/api/exports", headers=A).json()}
        assert c.delete(f"/api/exports/{j['id']}", headers=V).status_code == 200
        assert c.get(f"/api/exports/{j['id']}", headers=V).status_code == 404


def test_user_roles_admin_screen_api():
    with TestClient(app) as c:
        A = H(c)
        c.post("/api/auth/register", json={"email": "role@x.com", "name": "R", "password": "Viewer1234"})
        users = c.get("/api/users", headers=A).json()
        me = next(u for u in users if u["email"] == "admin@aasef.local")
        r = next(u for u in users if u["email"] == "role@x.com")
        assert c.patch(f"/api/users/{r['id']}/role", headers=H(c, "role@x.com", "Viewer1234"), json={"role": "admin"}).status_code == 403
        assert c.patch(f"/api/users/{r['id']}/role", headers=A, json={"role": "engineer"}).json()["role"] == "engineer"
        if sum(u["role"] == "admin" for u in users) == 1:
            assert c.patch(f"/api/users/{me['id']}/role", headers=A, json={"role": "viewer"}).status_code == 409
