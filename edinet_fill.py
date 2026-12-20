"""取りこぼし補完: 一覧を厳密に取り直し、financials.csv に無い有報・失敗行だけ取得して保存。キーは出さない。"""
import time
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
from edinet_pilot import get, one

fin = pd.read_csv("financials.csv", dtype={"code": str})
ok = fin[fin["err"].isna()] if "err" in fin else fin
have = set(zip(ok["code"], ok["submit"], ok["periodEnd"].astype(str)))
days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2016-12-01", pd.Timestamp.today())]


def lst(day):
    time.sleep(0.4)
    r = get("documents.json", date=day, type=2)
    if r is None:
        return day, None
    j = r.json()
    if "results" not in j:
        return day, None if j.get("metadata", {}).get("status") != "404" else []
    return day, [d for d in j["results"] if d.get("docTypeCode") == "120" and d.get("secCode")]


docs, bad = [], []
with ThreadPoolExecutor(1) as ex:
    for day, res in ex.map(lst, days):
        if res is None:
            bad.append(day); continue
        docs += res
print("一覧: 有報", len(docs), "取得不能日", len(bad), bad[:10], flush=True)
todo = [d for d in docs if (d["secCode"][:4], d["submitDateTime"][:10], str(d.get("periodEnd"))) not in have]
print("追加で取得する件数:", len(todo), flush=True)
out = []
with ThreadPoolExecutor(2) as ex:
    for i, r in enumerate(ex.map(one, todo)):
        out.append(r)
        if i % 1000 == 0:
            print(i, "/", len(todo), flush=True)
new = pd.DataFrame(out)
res = pd.concat([ok, new], ignore_index=True)
res = res.drop_duplicates(subset=["code", "submit", "periodEnd"], keep="last")
res.to_csv("financials.csv", index=False)
print("補完後 件数:", len(res), "失敗行:", res["err"].notna().sum() if "err" in res else 0)
print(res.assign(y=res["submit"].str[:4]).groupby("y").size().to_string())
