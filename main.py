import json, os, secrets, sqlite3, threading, time, uuid
from contextlib import asynccontextmanager, closing
from pathlib import Path
from fastapi import FastAPI, UploadFile, HTTPException, Depends, Header
from fastapi.responses import FileResponse
from sklearn.feature_extraction.text import TfidfVectorizer
from . import pipeline as P

DATA = Path(os.getenv("DATA_DIR", "data")); MAX = 50*1024*1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY, filename TEXT NOT NULL, path TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'queued', text TEXT, result TEXT, errors TEXT, method TEXT, seconds REAL,
 needs_review INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_status ON documents(status);
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, document_id INTEGER REFERENCES documents(id),
 event TEXT, detail TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
"""

def q(sql, *args):
    with closing(sqlite3.connect(DATA/"docs.db", timeout=30)) as c, c:
        c.row_factory = sqlite3.Row
        cur = c.execute(sql, args)
        return [dict(r) for r in cur.fetchall()] if cur.description else cur.lastrowid

def log(i, event, detail=""): q("INSERT INTO history(document_id,event,detail) VALUES(?,?,?)", i, event, detail)

def others(i):
    return [(r["id"], json.loads(r["result"])) for r in q("SELECT id,result FROM documents WHERE id<? AND status='done'", i)]

def process(i):
    d = q("SELECT * FROM documents WHERE id=?", i)[0]; t = time.time()
    try:
        text, used_ocr = P.extract_text(d["path"])
        if not text.strip(): raise ValueError("no readable text")
        data, method = P.extract_fields(text)
        errs = P.validate(data, others(i))
        q("UPDATE documents SET status='done',text=?,result=?,errors=?,method=?,seconds=?,needs_review=? WHERE id=?",
          text, json.dumps(data), json.dumps(errs), method + (" + OCR" if used_ocr else ""), time.time()-t, bool(errs), i)
        log(i, "processed", method)
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"[:300]
        q("UPDATE documents SET status='failed',errors=?,seconds=? WHERE id=?", json.dumps([msg]), time.time()-t, i)
        log(i, "failed", msg)

def work_once():
    rows = q("SELECT id FROM documents WHERE status='queued' ORDER BY id LIMIT 1")
    if rows:
        q("UPDATE documents SET status='processing' WHERE id=?", rows[0]["id"]); process(rows[0]["id"])
    return bool(rows)

@asynccontextmanager
async def life(app):
    (DATA/"files").mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATA/"docs.db")) as c: c.executescript(SCHEMA)
    q("UPDATE documents SET status='queued' WHERE status='processing'")  # crash recovery
    stop = threading.Event()
    def loop():
        while not stop.is_set():
            try:
                if not work_once(): stop.wait(0.5)
            except Exception as e:
                print("worker:", e); stop.wait(2)
    w = threading.Thread(target=loop, daemon=True)
    if os.getenv("WORKER", "1") == "1": w.start()
    yield
    stop.set()

def auth(x_api_key: str = Header("")):
    key = os.getenv("API_KEY")
    if key and not secrets.compare_digest(x_api_key.encode(), key.encode()):
        raise HTTPException(401, "invalid API key")

app = FastAPI(title="Document Intelligence", lifespan=life)
guard = [Depends(auth)]

def view(d):
    d.pop("path", None)
    d["result"] = json.loads(d["result"]) if d.get("result") else None
    d["errors"] = json.loads(d["errors"]) if d.get("errors") else []
    return d

def get(i):
    r = q("SELECT * FROM documents WHERE id=?", i)
    if not r: raise HTTPException(404, "not found")
    return r[0]

@app.get("/")
def home(): return FileResponse(Path(__file__).parent.parent/"static"/"index.html")

@app.post("/api/documents", dependencies=guard, status_code=202)
def upload(files: list[UploadFile]):
    out = []
    for f in files:
        name = Path(f.filename or "").name; ext = Path(name).suffix.lower()
        blob = f.file.read(MAX+1)
        if ext not in P.EXTS or not blob or len(blob) > MAX:
            out.append({"filename": name, "error": "unsupported, empty, or over 50 MB"}); continue
        path = DATA/"files"/f"{uuid.uuid4().hex}{ext}"; path.write_bytes(blob)
        i = q("INSERT INTO documents(filename,path) VALUES(?,?)", name, str(path)); log(i, "uploaded")
        out.append({"id": i, "filename": name, "status": "queued"})
    return out

@app.get("/api/documents", dependencies=guard)
def search(search: str = "", status: str = "", review: bool = False, mode: str = "keyword", limit: int = 100):
    rows = q("SELECT * FROM documents WHERE (?='' OR status=?) AND (?=0 OR needs_review=1) ORDER BY id DESC",
             status, status, review)
    corpus = [f'{r["filename"]} {r["text"] or ""} {r["result"] or ""}' for r in rows]
    if search and rows:
        if mode == "similar":  # character n-gram similarity: tolerates typos and OCR noise
            v = TfidfVectorizer(analyzer="char_wb", ngram_range=(3,5))
            m = v.fit_transform(corpus); s = (m @ v.transform([search]).T).toarray().ravel()
            rows = [r for score, r in sorted(zip(s, rows), key=lambda x: -x[0]) if score > 0.03]
        else:
            rows = [r for r, c in zip(rows, corpus) if all(w in c.casefold() for w in search.casefold().split())]
    return [view({k: v for k, v in r.items() if k != "text"}) for r in rows[:max(1, min(limit, 500))]]

@app.get("/api/documents/{i}", dependencies=guard)
def detail(i: int):
    return view(get(i)) | {"history": q("SELECT event,detail,at FROM history WHERE document_id=? ORDER BY id", i)}

@app.patch("/api/documents/{i}", dependencies=guard)
def correct(i: int, changes: dict):
    d = get(i)
    if d["status"] != "done": raise HTTPException(409, "document is not processed")
    bad = set(changes) - set(P.FIELDS) - {"line_items"}
    items = changes.get("line_items", [])
    if bad or not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise HTTPException(422, "unknown field or bad line_items")
    data = json.loads(d["result"]) | changes
    errs = P.validate(data, others(i))
    q("UPDATE documents SET result=?,errors=?,needs_review=? WHERE id=?", json.dumps(data), json.dumps(errs), bool(errs), i)
    log(i, "corrected", json.dumps(changes)[:500])
    return detail(i)

@app.post("/api/documents/{i}/reprocess", dependencies=guard, status_code=202)
def reprocess(i: int):
    if get(i)["status"] != "failed": raise HTTPException(409, "only failed jobs can be reprocessed")
    q("UPDATE documents SET status='queued' WHERE id=?", i); log(i, "requeued")
    return {"id": i, "status": "queued"}
