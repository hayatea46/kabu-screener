"""形式確認: 日付ごとに有報CSVの中身（ファイル名・エンコード）を調べる。キーは出さない。"""
import io, os, sys, zipfile
import requests
KEY = os.environ["EDINET_API_KEY"].strip()
B = "https://api.edinet-fsa.go.jp/api/v2"
def get(path, **p):
    p["Subscription-Key"] = KEY
    return requests.get(f"{B}/{path}", params=p, timeout=120)
for day in ["2023-06-29", "2020-06-26", "2018-06-28"]:
    docs = [d for d in get("documents.json", date=day, type=2).json()["results"] if d.get("docTypeCode") == "120" and d.get("secCode")]
    ok = bad = 0; shown = 0
    for d in docs[:40]:
        r = get(f"documents/{d['docID']}", type=5)
        try:
            z = zipfile.ZipFile(io.BytesIO(r.content))
            names = z.namelist()
            hit = [n for n in names if n.endswith(".csv") and "jpcrp" in n]
        except Exception as e:
            names, hit = [f"ZIPERR {type(e).__name__} http={r.status_code} len={len(r.content)} ct={r.headers.get('content-type')}"], []
        if hit: ok += 1
        else:
            bad += 1
            if shown < 2:
                shown += 1; print(day, d["docID"], d.get("formCode"), d.get("ordinanceCode"), "->", names[:8])
    print(day, "40件中 jpcrp CSVあり:", ok, "なし:", bad)
