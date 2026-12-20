"""全期間(2016-12〜)の有報から5条件に必要な数字を取り、financials.csv に保存する。キーは出さない。"""
import sys, time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from edinet_pilot import get, one

START = sys.argv[1] if len(sys.argv) > 1 else "2016-12-01"
END = sys.argv[2] if len(sys.argv) > 2 else pd.Timestamp.today().strftime("%Y-%m-%d")
days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(START, END)]
print("対象日数:", len(days), START, END, flush=True)


def lst(day):
    r = get("documents.json", date=day, type=2)
    if r is None:
        return day, None
    try:
        return day, [d for d in r.json().get("results", []) if d.get("docTypeCode") == "120" and d.get("secCode")]
    except Exception:
        return day, None


t = time.time()
docs, failed = [], []
with ThreadPoolExecutor(2) as ex:
    for day, res in ex.map(lst, days):
        if res is None:
            failed.append(day)
        else:
            docs += res
print("一覧取得 秒:", round(time.time() - t), "有報:", len(docs), "一覧失敗日:", len(failed), failed[:10], flush=True)

out = []
t = time.time()
with ThreadPoolExecutor(2) as ex:
    for i, r in enumerate(ex.map(one, docs)):
        out.append(r)
        if i % 2000 == 0:
            print(i, "/", len(docs), "秒:", round(time.time() - t), flush=True)
            pd.DataFrame(out).to_csv("financials.csv", index=False)
df = pd.DataFrame(out)
df.to_csv("financials.csv", index=False)
print("完了 件数:", len(df), "失敗:", df["err"].notna().sum() if "err" in df else 0)
print("年別件数:\n", df.assign(y=df["submit"].str[:4]).groupby("y").size().to_string())
