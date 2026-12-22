import os
os.environ["ADMIN_PASSWORD"] = "TestPass123!"
from pathlib import Path
db = Path(__file__).resolve().parents[2] / "data" / "aasef.db"
db.unlink(missing_ok=True)
from fastapi.testclient import TestClient
from backend.app.main import app


def auth(c, email="admin@aasef.local", pw="TestPass123!"):
    r = c.post("/api/auth/login", data={"username": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_full_flow():
    with TestClient(app) as c:
        assert c.get("/api/health").json() == {"status": "ok"}
        assert c.get("/api/overview").status_code == 401                       # auth required
        assert c.post("/api/auth/login", data={"username": "admin@aasef.local", "password": "bad"}).status_code == 401
        H = auth(c)

        ov = c.get("/api/overview", headers=H).json()
        assert ov["kpis"]["records_total"] > 600000 and ov["asset"]["rated_kw"] == 850
        import json; assert sum(ov["alerts_by_status"].values()) == len(json.load(open(db.parent / "alerts.json")))

        cat = c.get("/api/signals/catalog", headers=H).json()
        assert any(x["name"] == "GearOilTemp" and x["has_model"] for x in cat)
        s = c.get("/api/signals", headers=H, params={"names": "GearOilTemp,Power", "start": "2014-03-01", "end": "2014-03-20", "with_model": "true"}).json()
        assert "GearOilTemp.expected" in s["series"] and len(s["series"]["Power"]["timestamps"]) > 50
        assert c.get("/api/signals", headers=H, params={"names": "Nope"}).status_code == 422

        al = c.get("/api/alerts", headers=H, params={"severity": "high", "page_size": 5}).json()
        assert al["total"] > 0 and len(al["items"]) <= 5
        aid = al["items"][0]["id"]
        d = c.get(f"/api/alerts/{aid}", headers=H).json()
        assert "not a confirmed fault" in d["explanation"]["summary"]
        assert len(d["explanation"]["model_drivers"]) >= 1
        assert c.get("/api/alerts/ALR-9999", headers=H).status_code == 404

        # viewer cannot change state
        c.post("/api/auth/register", json={"email": "v@x.com", "name": "V", "password": "Viewer1234"})
        HV = auth(c, "v@x.com", "Viewer1234")
        assert c.patch(f"/api/alerts/{aid}", headers=HV, json={"status": "acknowledged"}).status_code == 403
        assert c.post("/api/investigations", headers=HV, json={"title": "abc"}).status_code == 403
        assert c.post("/api/auth/register", json={"email": "v@x.com", "name": "V", "password": "Viewer1234"}).status_code == 409

        inv = c.post("/api/investigations", headers=H, json={"title": "Check gearbox oil", "alert_id": aid, "priority": "high"})
        assert inv.status_code == 201, inv.text
        iid = inv.json()["id"]
        assert c.get(f"/api/alerts/{aid}", headers=H).json()["status"] == "investigating"
        n = c.post(f"/api/investigations/{iid}/notes", headers=H, json={"text": "Inspected oil level, normal."})
        assert n.json()["notes"][0]["text"].startswith("Inspected")
        p = c.patch(f"/api/investigations/{iid}", headers=H, json={"status": "closed", "outcome": "false_positive"})
        assert p.json()["status"] == "closed"
        assert c.get(f"/api/alerts/{aid}", headers=H).json()["status"] == "dismissed"
        pdf = c.get(f"/api/investigations/{iid}/report.pdf", headers=H)
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

        run = c.post("/api/runs", headers=H, json={"start": "2014-01-01", "end": "2014-12-31"}).json()
        assert run["summary"]["operating_rows_scored"] > 30000 and "GearOilTemp" in run["summary"]["channels"]
        assert c.post("/api/runs", headers=H, json={"start": "2014-12-31", "end": "2014-01-01"}).status_code == 422
        assert len(c.get("/api/runs", headers=H).json()) == 1

        q = c.post("/api/assistant/query", headers=H, json={"question": "What causes high gearbox oil temperature?", "alert_id": aid}).json()
        assert q["mode"] == "no_documents" and q["answer"] is None            # no invented content without documents

        ds = c.get("/api/datasets", headers=H).json()[0]
        assert "GenTemp" in ds["constant_columns"] and ds["duplicate_timestamps"] == 20
        mm = c.get("/api/models/metrics", headers=H).json()
        assert mm["nbm"]["Power"]["test_MAE"] < 15


def test_report_accepts_markup_characters():
    import io
    from pypdf import PdfReader
    with TestClient(app) as c:
        H = auth(c)
        iid = c.post("/api/investigations", headers=H, json={"title": "Oil <b & </para>"}).json()["id"]
        c.patch(f"/api/investigations/{iid}", headers=H, json={"summary": "summary </para> end"})
        c.post(f"/api/investigations/{iid}/notes", headers=H, json={"text": "temp <b 60 & rising </para>"})
        r = c.get(f"/api/investigations/{iid}/report.pdf", headers=H)
        assert r.status_code == 200
        text = PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
        assert "temp <b 60 & rising </para>" in text and "summary </para> end" in text
