"""RAG tests use a fixture document written inside the test; it is not an approved maintenance document."""
import os
os.environ["ADMIN_PASSWORD"] = "TestPass123!"
os.environ.pop("ANTHROPIC_API_KEY", None)
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import rag
from backend.app.main import app

FIXTURE = """# Fixture notes (for tests only)
When gearbox oil temperature stays high, check the oil level and the oil cooler fan, and compare with the nacelle temperature.
A rising trend over several days is different from a sudden step: a step often follows a sensor replacement or maintenance.
Blade pitch calibration should be verified after any hub work.
"""


def H(c, email="admin@aasef.local", pw="TestPass123!"):
    r = c.post("/api/auth/login", data={"username": email, "password": pw}); assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_retrieval_and_extractive_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(rag, "DOCS", tmp_path); rag.reset_index()
    assert rag.answer("gearbox oil temperature high")["mode"] == "no_documents"
    (tmp_path / "fixture.md").write_text(FIXTURE); rag.reset_index()
    r = rag.answer("what should I check when gearbox oil temperature is high?")
    assert r["mode"] == "extractive" and r["sources"][0]["doc"] == "fixture.md" and "oil cooler" in r["sources"][0]["text"]
    assert rag.answer("quarterly financial statements and tax")["mode"] == "no_match"   # no invented answers
    rag.reset_index()


def test_upload_list_delete_and_permissions(tmp_path, monkeypatch):
    monkeypatch.setattr(rag, "DOCS", tmp_path); rag.reset_index()
    with TestClient(app) as c:
        A = H(c)
        c.post("/api/auth/register", json={"email": "v2@x.com", "name": "V", "password": "Viewer1234"})
        V = H(c, "v2@x.com", "Viewer1234")
        up = lambda h, name, data: c.post("/api/assistant/documents", headers=h, files={"file": (name, data)})
        assert up(V, "a.md", FIXTURE.encode()).status_code == 403                     # viewers cannot upload
        assert up(A, "virus.exe", b"MZ").status_code == 422                            # wrong type
        assert up(A, "fake.pdf", b"not a pdf").status_code == 422                      # wrong content
        assert up(A, "empty.txt", b"   ").status_code == 422                           # nothing readable
        assert up(A, "../../evil.md", FIXTURE.encode()).json()["name"] == "evil.md"    # path stripped
        assert not (tmp_path.parent / "evil.md").exists()
        ok = up(A, "gearbox notes.md", FIXTURE.encode()); assert ok.status_code == 201 and ok.json()["passages"] >= 1
        names = [d["name"] for d in c.get("/api/assistant/documents", headers=V).json()]
        assert "gearbox notes.md" in names
        q = c.post("/api/assistant/query", headers=V, json={"question": "gearbox oil temperature is high, what to check?"}).json()
        assert q["mode"] == "extractive" and q["sources"][0]["doc"] in names
        assert c.delete("/api/assistant/documents/gearbox%20notes.md", headers=V).status_code == 403
        assert c.delete("/api/assistant/documents/gearbox%20notes.md", headers=A).status_code == 200
        assert c.delete("/api/assistant/documents/nothing.md", headers=A).status_code == 404
    rag.reset_index()


def test_pdf_pages_are_cited(tmp_path, monkeypatch):
    import io
    from reportlab.pdfgen import canvas
    monkeypatch.setattr(rag, "DOCS", tmp_path); rag.reset_index()
    buf = io.BytesIO(); cv = canvas.Canvas(buf)
    cv.drawString(72, 750, "Page one covers rotor blade inspection intervals and bolt torque checks."); cv.showPage()
    cv.drawString(72, 750, "Page two covers generator bearing temperature limits and grease replacement."); cv.showPage(); cv.save()
    with TestClient(app) as c:
        A = H(c)
        r = c.post("/api/assistant/documents", headers=A, files={"file": ("test_manual.pdf", buf.getvalue())})
        assert r.status_code == 201, r.text
        q = c.post("/api/assistant/query", headers=A, json={"question": "generator bearing temperature grease"}).json()
        assert q["sources"][0]["doc"] == "test_manual.pdf" and q["sources"][0]["page"] == 2
    rag.reset_index()
