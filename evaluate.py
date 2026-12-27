"""Builds a SYNTHETIC labelled set in several formats, runs the pipeline, reports measured metrics."""
import csv, json, random, time
from pathlib import Path
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from reportlab.pdfgen import canvas
from app import pipeline as P

def sample(n):
    r = random.Random(n)
    items = [{"description": r.choice(["Paper ream","Toner","Office chair","USB cable"]), "quantity": float(r.randint(1,9)),
              "unit_price": float(r.randint(50,900))} for _ in range(r.randint(1,4))]
    for i in items: i["amount"] = i["quantity"]*i["unit_price"]
    sub = sum(i["amount"] for i in items); tax = round(sub*.15, 2)
    return {"invoice_number": f"INV-{1000+n}", "invoice_date": f"2026-{r.randint(1,12):02}-{r.randint(1,28):02}",
            "supplier_name": r.choice(["Acme Traders","Padma Supplies Ltd","Delta Office Co"]),
            "customer_name": r.choice(["Northwind Ltd","Meghna Group"]), "subtotal": sub, "tax": tax,
            "total": round(sub+tax, 2), "currency": "BDT", "line_items": items}

def lines(d):
    return ["INVOICE", f"Invoice Number: {d['invoice_number']}", f"Date: {d['invoice_date']}",
            f"Supplier: {d['supplier_name']}", f"Customer: {d['customer_name']}", f"Currency: {d['currency']}",
            *[f"{i['description']}  {i['quantity']:.0f}  {i['unit_price']:.2f}  {i['amount']:.2f}" for i in d["line_items"]],
            f"Subtotal: {d['subtotal']:.2f}", f"Tax: {d['tax']:.2f}", f"Total: {d['total']:.2f}"]

def write(path, d):
    ls, ext = lines(d), path.suffix
    if ext == ".pdf":
        c = canvas.Canvas(str(path))
        for k, t in enumerate(ls): c.drawString(50, 800-18*k, t)
        c.save()
    elif ext == ".csv":
        with open(path, "w", newline="") as f: csv.writer(f).writerows([[t] for t in ls])
    elif ext == ".xlsx":
        wb = Workbook()
        for t in ls: wb.active.append([t])
        wb.save(path)
    else:
        im = Image.new("L", (1000, 700), 255); draw = ImageDraw.Draw(im); font = ImageFont.load_default(size=26)
        for k, t in enumerate(ls): draw.text((50, 40+40*k), t, fill=0, font=font)
        if ext == ".jpg":  # degraded scan: low resolution, rotation, blur
            im = im.resize((700, 490)).rotate(1.5, fillcolor=255).filter(ImageFilter.GaussianBlur(.6))
            im.save(path, quality=40)
        else: im.save(path)

def main():
    out = Path("eval_data"); out.mkdir(exist_ok=True)
    stats, labels = {}, {}
    for n in range(60):
        ext = [".pdf",".png",".jpg",".tiff",".xlsx",".csv"][n % 6]
        d = sample(n); p = out/f"doc{n:02}{ext}"; write(p, d); labels[p.name] = d
        s = stats.setdefault(ext, {"docs":0,"ok":0,"correct":0,"seconds":0.0})
        s["docs"] += 1; t = time.time()
        try:
            got, _ = P.extract_fields(P.extract_text(p)[0]); s["ok"] += 1
            s["correct"] += sum(got.get(k) == d[k] for k in P.FIELDS + ["line_items"])
        except Exception as e: print(p, e)
        s["seconds"] += time.time()-t
    for i, ext in enumerate([".pdf",".png",".xlsx"]):
        p = out/f"corrupt{i}{ext}"; p.write_bytes(b"not a real file")
        try: P.extract_text(p); print("corrupt file accepted:", p)
        except Exception: pass
    (out/"labels.json").write_text(json.dumps(labels, indent=1))
    rep = ["# Evaluation report", "", "Synthetic data, 60 invoices, one layout, rule-based extractor unless an API key was set.",
           "Scores are NOT representative of real-world invoices. 9 values per document.", "",
           "| Format | Docs | Success | Field accuracy | Avg seconds |", "|---|---|---|---|---|"]
    for e, s in stats.items():
        rep.append(f"| {e} | {s['docs']} | {s['ok']/s['docs']:.0%} | {s['correct']/(9*s['docs']):.1%} | {s['seconds']/s['docs']:.3f} |")
    N = 60; ok = sum(s["ok"] for s in stats.values())
    rep += ["", f"Overall: success {ok/N:.1%}, failure {1-ok/N:.1%}, field accuracy {sum(s['correct'] for s in stats.values())/(9*N):.1%}, "
            f"total time {sum(s['seconds'] for s in stats.values()):.1f}s.", "Three deliberately corrupted files are tested separately and excluded from these rates."]
    Path("EVALUATION.md").write_text("\n".join(rep)+"\n"); print("\n".join(rep))

if __name__ == "__main__": main()
