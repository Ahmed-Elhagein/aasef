"""AASEF API.  Run:  uvicorn backend.app.main:app --reload   (from the project root)"""
import json, os, secrets
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from .core import Base, engine, SessionLocal, User, Alert, hash_pw, DATA, ROOT
from . import routes_data, routes_work, routes_io, routes_stream
from .streaming import engine as live_engine


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not db.scalar(select(func.count()).select_from(Alert)) and (DATA / "alerts.json").exists():
            for a in json.load(open(DATA / "alerts.json")):
                db.add(Alert(id=a["id"], start=a["start"], end=a["end"], span_hours=a["span_hours"],
                             primary_channel=a["primary_channel"], severity=a["severity"], status="open",
                             payload={"channels": a["channels"], "evidence": a["evidence"]}))
            db.commit()
        if not db.scalar(select(func.count()).select_from(User)):
            given = os.getenv("ADMIN_PASSWORD")
            pw = given or secrets.token_urlsafe(10)
            email = os.getenv("ADMIN_EMAIL", "admin@aasef.local")
            db.add(User(email=email, name="Administrator", role="admin", password_hash=hash_pw(pw)))
            db.commit()
            # Never log a password that was configured: logs are readable by everyone with access to the host.
            # A generated one is shown once, because otherwise nobody could sign in.
            print(f"\n[AASEF] First run: admin user created -> {email}"
                  + (" (password from ADMIN_PASSWORD)" if given else f" / generated password: {pw} (change it after signing in)") + "\n")
        demo_pw = os.getenv("AASEF_DEMO_PASSWORD")      # optional read-only and engineer accounts for evaluators
        if demo_pw:
            for email, name, role in (("engineer@aasef.local", "Demo Engineer", "engineer"), ("viewer@aasef.local", "Demo Viewer", "viewer")):
                if not db.scalar(select(User).where(User.email == email)):
                    db.add(User(email=email, name=name, role=role, password_hash=hash_pw(demo_pw)))
            db.commit()
    yield
    await live_engine.stop(announce=False)


app = FastAPI(title="AASEF API", version="0.1.0", lifespan=lifespan,
              description="AI-assisted wind turbine monitoring and maintenance decision support (academic prototype).")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("AASEF_CORS", "http://localhost:5173").split(","),
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(routes_data.router)
app.include_router(routes_work.router)
app.include_router(routes_io.router)
app.include_router(routes_stream.router)


@app.get("/api/health", tags=["meta"])
def health(): return {"status": "ok"}


# ------------------------------------------------------------------ built frontend (production / Docker)
DIST = os.getenv("AASEF_FRONTEND_DIR") or str(ROOT / "frontend" / "dist")
if os.path.isdir(DIST):
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = os.path.realpath(os.path.join(DIST, path))
        if path and f.startswith(os.path.realpath(DIST) + os.sep) and os.path.isfile(f):
            return FileResponse(f)
        return FileResponse(os.path.join(DIST, "index.html"))     # client-side routes
