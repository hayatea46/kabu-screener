"""有報1件のCSV(type=5)の中身を調べる。キーは出さない。"""
import io, os, sys, zipfile
import requests

KEY = os.environ["EDINET_API_KEY"].strip()
B = "https://api.edinet-fsa.go.jp/api/v2"

def get(path, **p):
    p["Subscription-Key"] = KEY
    try:
        return requests.get(f"{B}/{path}", params=p, timeout=120)
    except Exception as e:
        print("ERR", type(e).__name__, str(e).replace(KEY, "***")[:200]); sys.exit(1)

r = get("documents.json", date="2023-06-29", type=2).json()
docs = [d for d in r["results"] if d.get("docTypeCode") == "120" and d.get("secCode")]
print("有報(上場コードあり):", len(docs))
for d in docs[:3]:
    print({k: d.get(k) for k in ["docID", "secCode", "filerName", "periodEnd", "submitDateTime"]})
d = docs[0]
resp = get(f"documents/{d['docID']}", type=5)
print("HTTP", resp.status_code, resp.headers.get("content-type"), len(resp.content))
z = zipfile.ZipFile(io.BytesIO(resp.content))
print([n for n in z.namelist()])
name = [n for n in z.namelist() if n.endswith(".csv") and "jpcrp" in n][0]
raw = z.read(name)
txt = raw.decode("utf-16")
lines = txt.splitlines()
print("header:", lines[0])
print("行数:", len(lines))
kw = ["NetSales", "Revenue", "OperatingIncome", "RateOfReturnOnEquity", "EquityToAsset", "NetAssets", "TotalAssets",
      "TotalNumberOfIssuedShares", "ProfitLossAttributable", "Equity"]
seen = set()
for ln in lines[1:]:
    c = ln.split("\t")
    if len(c) < 9:
        continue
    el, ctx, val = c[0].strip('"'), c[2].strip('"'), c[8].strip('"')
    if any(k in el for k in kw) and (el, ctx) not in seen and "Member" not in ctx.replace("NonConsolidatedMember", "NC"):
        seen.add((el, ctx))
        print(el, "|", ctx, "|", val[:30])
