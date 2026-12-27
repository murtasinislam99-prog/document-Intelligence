import os, tempfile
os.environ.update(DATA_DIR=tempfile.mkdtemp(), WORKER="0", API_KEY="k"); os.environ.pop("ANTHROPIC_API_KEY", None)
import pytest
from fastapi.testclient import TestClient
from app import main, pipeline as P
from evaluate import sample, write

@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        c.headers["X-API-Key"] = "k"; yield c

@pytest.mark.parametrize("ext", [".pdf",".png",".tiff",".csv",".xlsx"])
def test_extraction(tmp_path, ext):
    d = sample(1); p = tmp_path/f"a{ext}"; write(p, d)
    got, _ = P.extract_fields(P.extract_text(p)[0])
    assert got["invoice_number"] == d["invoice_number"] and got["total"] == d["total"]

def test_no_invention():
    got = P.rule_extract("hello")
    assert all(got[k] is None for k in P.FIELDS) and got["line_items"] == []

def test_validation():
    d = sample(2); assert P.validate(d) == []
    assert "subtotal + tax does not equal total" in P.validate(d | {"total": 1})
    assert "duplicate of document 7" in P.validate(d, [(7, d)])
    assert any("mismatch" in e for e in P.validate(d, [(7, d | {"total": 5})]))

def test_api_flow(client, tmp_path):
    p = tmp_path/"a.pdf"; write(p, sample(3))
    i = client.post("/api/documents", files=[("files", ("a.pdf", p.read_bytes()))]).json()[0]["id"]
    assert main.work_once()
    assert client.get(f"/api/documents/{i}").json()["status"] == "done"
    assert client.patch(f"/api/documents/{i}", json={"total": 1}).json()["needs_review"] == 1
    for mode in ("keyword", "similar"):
        assert client.get(f"/api/documents?search=INV-1003&mode={mode}").json()

def test_failures(client):
    assert client.get("/api/documents", headers={"X-API-Key": "bad"}).status_code == 401
    assert "error" in client.post("/api/documents", files=[("files", ("x.exe", b"1"))]).json()[0]
    i = client.post("/api/documents", files=[("files", ("bad.pdf", b"junk"))]).json()[0]["id"]
    main.work_once()
    assert client.get(f"/api/documents/{i}").json()["status"] == "failed"
    assert client.post(f"/api/documents/{i}/reprocess").status_code == 202
    assert client.get("/api/documents/999").status_code == 404

def test_scanned_pdf(tmp_path):
    from PIL import Image
    png = tmp_path/"a.png"; write(png, sample(4)); pdf = tmp_path/"scan.pdf"; Image.open(png).save(pdf)
    text, used_ocr = P.extract_text(pdf)
    assert used_ocr and "INV-1004" in text
