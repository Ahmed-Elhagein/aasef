"""Document-grounded maintenance assistant (RAG).
Retrieval = TF-IDF over chunks of the approved documents in backend/rag/docs (.md/.txt/.pdf).
Generation = Claude API when ANTHROPIC_API_KEY is set; otherwise returns the retrieved passages only.
The assistant never authorises maintenance actions and keeps documented guidance separate from interpretation."""
import os, re
from functools import lru_cache
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

DOCS = Path(os.getenv("AASEF_DOCS_DIR") or Path(__file__).resolve().parents[1] / "rag" / "docs")
ALLOWED = {".pdf", ".md", ".txt"}
MAX_BYTES = 25 * 1024 * 1024
MODEL = os.getenv("AASEF_LLM_MODEL", "claude-sonnet-5-5")
MIN_SCORE = 0.08


def _read(p: Path) -> list[tuple[int, str]]:
    if p.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return [(i + 1, (pg.extract_text() or "")) for i, pg in enumerate(PdfReader(str(p)).pages)]
    return [(1, p.read_text(errors="ignore"))]


def _chunks(text: str, size=900, overlap=150):
    text = re.sub(r"\s+", " ", text).strip()
    i = 0
    while i < len(text):
        yield text[i:i + size]
        i += size - overlap


@lru_cache
def index():
    items = []
    for p in sorted(DOCS.glob("*")):
        if p.suffix.lower() in ALLOWED and p.name.lower() != "readme.md":
            for page, txt in _read(p):
                for c in _chunks(txt):
                    items.append({"doc": p.name, "page": page, "text": c})
    if not items:
        return None
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True).fit([i["text"] for i in items])
    return {"items": items, "vec": vec, "mat": vec.transform([i["text"] for i in items])}


def reset_index():
    index.cache_clear()


def retrieve(q: str, k=4):
    ix = index()
    if not ix:
        return []
    sims = linear_kernel(ix["vec"].transform([q]), ix["mat"]).ravel()
    top = sims.argsort()[::-1][:k]
    return [{**ix["items"][i], "score": round(float(sims[i]), 3)} for i in top if sims[i] >= MIN_SCORE]


def answer(question: str, alert_context: str | None = None) -> dict:
    srcs = retrieve(question + " " + (alert_context or ""))
    if not srcs:
        return {"mode": "no_documents" if not index() else "no_match", "answer": None, "sources": [],
                "message": ("No approved documents are indexed yet. Add manuals to backend/rag/docs." if not index()
                            else "No passage in the approved documents matched this question closely enough.")}
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        return {"mode": "extractive", "answer": None, "sources": srcs,
                "message": "LLM key not configured; showing the matching passages only."}
    import anthropic
    ctx = "\n\n".join(f"[{i+1}] ({s['doc']}, p.{s['page']}) {s['text']}" for i, s in enumerate(srcs))
    system = ("You are a wind-turbine maintenance assistant. Answer ONLY from the numbered passages. Cite them like [1]. "
              "Write two sections: 'Documented guidance' (what the passages say) and 'Interpretation' (brief, clearly labelled as your "
              "reading of the alert context, not documented). If the passages do not cover the question, say so. "
              "Never authorise or instruct maintenance actions; recommend that a qualified engineer verifies. Do not claim a confirmed root cause.")
    user = f"Alert context:\n{alert_context or 'none'}\n\nPassages:\n{ctx}\n\nQuestion: {question}"
    msg = anthropic.Anthropic(api_key=key).messages.create(model=MODEL, max_tokens=700, system=system,
                                                           messages=[{"role": "user", "content": user}])
    return {"mode": "llm", "answer": "".join(b.text for b in msg.content if b.type == "text"), "sources": srcs}


def list_documents() -> list[dict]:
    ix = index()
    counts: dict[str, int] = {}
    for it in (ix["items"] if ix else []):
        counts[it["doc"]] = counts.get(it["doc"], 0) + 1
    out = []
    for p in sorted(DOCS.glob("*")):
        if p.suffix.lower() in ALLOWED and p.name.lower() != "readme.md":
            out.append({"name": p.name, "size_kb": round(p.stat().st_size / 1024, 1), "passages": counts.get(p.name, 0)})
    return out


def safe_name(name: str) -> str:
    base = Path(name or "").name
    base = re.sub(r"[^\w\-. ]", "_", base).strip(" .")
    if not base or base.lower() == "readme.md" or Path(base).suffix.lower() not in ALLOWED:
        raise ValueError("Only .pdf, .md and .txt files are accepted.")
    return base


def save_document(name: str, data: bytes) -> dict:
    name = safe_name(name)
    if len(data) > MAX_BYTES:
        raise ValueError("File is larger than 25 MB.")
    if name.lower().endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise ValueError("This file is not a valid PDF.")
    DOCS.mkdir(parents=True, exist_ok=True)
    path = DOCS / name
    path.write_bytes(data)
    reset_index()
    try:
        ix = index()
    except Exception:
        path.unlink(missing_ok=True); reset_index()
        raise ValueError("The file could not be read. It may be damaged or password protected.")
    n = sum(1 for i in (ix["items"] if ix else []) if i["doc"] == name)
    if n == 0:
        path.unlink(missing_ok=True); reset_index()
        raise ValueError("No text could be read from this file. Scanned documents need OCR first.")
    return {"name": name, "passages": n}


def delete_document(name: str) -> bool:
    path = DOCS / Path(name).name
    if path.is_file() and path.suffix.lower() in ALLOWED and path.name.lower() != "readme.md":
        path.unlink(); reset_index(); return True
    return False
