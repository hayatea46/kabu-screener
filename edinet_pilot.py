"""試験取得: 指定日の有報から5条件に必要な数字を抜き、通過件数を数える。キーは出さない。
使い方: python edinet_pilot.py 2023-06-29 2020-06-26 ...
"""
import io, os, sys, zipfile, time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import requests
import yfinance as yf

KEY = os.environ["EDINET_API_KEY"].strip()
B = "https://api.edinet-fsa.go.jp/api/v2"
S = requests.Session()


def get(path, **p):
    p["Subscription-Key"] = KEY
    for k in range(7):
        try:
            r = S.get(f"{B}/{path}", params=p, timeout=120)
            # 混雑時は HTTP 200 のまま {"statusCode":"429"} が返る → 空と誤認しないよう再試行
            if r.status_code == 200 and b'"statusCode"' not in r.content[:60]:
                return r
        except Exception as e:
            err = type(e).__name__
        time.sleep(4 * (k + 1))
    return None


SALES = ["jppfs_cor:NetSales", "jppfs_cor:OperatingRevenue1", "jppfs_cor:Revenues", "jpigp_cor:RevenueIFRS",
         "jpigp_cor:NetSalesIFRS", "jpcrp_cor:NetSalesSummaryOfBusinessResults", "jpcrp_cor:RevenueIFRSSummaryOfBusinessResults"]
OP = ["jppfs_cor:OperatingIncome", "jpigp_cor:OperatingProfitLossIFRS"]
NI = ["jppfs_cor:ProfitLossAttributableToOwnersOfParent", "jppfs_cor:NetIncomeLoss", "jpigp_cor:ProfitLossAttributableToOwnersOfParentIFRS"]
SHARES = ["jpcrp_cor:TotalNumberOfIssuedSharesSummaryOfBusinessResults",
          "jpcrp_cor:NumberOfIssuedSharesAsOfFiscalYearEndIssuedSharesTotalNumberOfSharesEtc",
          "jpcrp_cor:NumberOfIssuedSharesAsOfFilingDateIssuedSharesTotalNumberOfSharesEtc"]
EQR = "jpcrp_cor:EquityToAssetRatioSummaryOfBusinessResults"
ROE = "jpcrp_cor:RateOfReturnOnEquitySummaryOfBusinessResults"
EQ_IFRS = "jpigp_cor:EquityAttributableToOwnersOfParentIFRS"


def num(v):
    try:
        return float(v.replace(",", ""))
    except Exception:
        return None


def parse(content):
    z = zipfile.ZipFile(io.BytesIO(content))
    names = [n for n in z.namelist() if n.endswith(".csv") and "jpcrp" in n]
    if not names:
        return None
    rows = {}
    for ln in z.read(names[0]).decode("utf-16", "replace").splitlines()[1:]:
        c = ln.split("\t")
        if len(c) < 9:
            continue
        rows[(c[0].strip('"'), c[2].strip('"'))] = c[8].strip('"')
    return rows


def pick(rows, els, ctx):
    for suf in ["", "_NonConsolidatedMember"]:   # 連結を優先、なければ単体
        for e in els:
            v = num(rows.get((e, ctx + suf), ""))
            if v is not None:
                return v
    return None


def one(d):
    out = {"code": d["secCode"][:4], "name": d["filerName"], "submit": d["submitDateTime"][:10], "periodEnd": d.get("periodEnd")}
    rows = None
    for k in range(4):
        r = get(f"documents/{d['docID']}", type=5)
        if r is None:
            out["err"] = "dl"; time.sleep(3); continue
        try:
            rows = parse(r.content)
            out.pop("err", None)
            if rows:
                break
            out["err"] = "nocsv"
        except Exception as e:
            out["err"] = "parse:" + type(e).__name__ + ":" + r.content[:60].decode("utf-8", "replace").replace(KEY, "***")
        time.sleep(3)
    if not rows:
        return out
    s1 = pick(rows, SALES, "CurrentYearDuration"); s0 = pick(rows, SALES, "Prior1YearDuration")
    out["sales"], out["sales_prev"] = s1, s0
    out["op"] = pick(rows, OP, "CurrentYearDuration")
    out["ni"] = pick(rows, NI, "CurrentYearDuration")
    out["ta"] = pick(rows, ["jppfs_cor:LiabilitiesAndNetAssets", "jpigp_cor:AssetsIFRS"], "CurrentYearInstant")
    out["eqr"] = pick(rows, [EQR], "CurrentYearInstant")
    out["roe"] = pick(rows, [ROE], "CurrentYearDuration")
    if out["roe"] is None:
        ni = pick(rows, NI, "CurrentYearDuration")
        eq1 = pick(rows, ["jppfs_cor:ShareholdersEquity", EQ_IFRS], "CurrentYearInstant")
        eq0 = pick(rows, ["jppfs_cor:ShareholdersEquity", EQ_IFRS], "Prior1YearInstant")
        if ni is not None and eq1 and eq0:
            out["roe"] = ni / ((eq1 + eq0) / 2); out["roe_src"] = "calc"
    sh = None
    for e in SHARES:
        for ctx in ["CurrentYearInstant", "FilingDateInstant"]:
            v = pick(rows, [e], ctx)
            if v:
                sh = v; out["sh_src"] = e.split(":")[1][:30]; break
        if sh: break
    out["shares"] = sh
    return out


def main(dates):
    docs = []
    for day in dates:
        r = get("documents.json", date=day, type=2)
        res = r.json().get("results", []) if r else []
        n = [d for d in res if d.get("docTypeCode") == "120" and d.get("secCode")]
        print(day, "有報(上場):", len(n)); docs += n
    t = time.time()
    with ThreadPoolExecutor(2) as ex:
        res = list(ex.map(one, docs))
    print("取得秒:", round(time.time() - t))
    df = pd.DataFrame(res)
    print("取得失敗:", df.get("err", pd.Series(dtype=str)).str[:80].value_counts().head(8).to_dict())
    print("列の埋まり件数:\n", df[["sales", "sales_prev", "op", "eqr", "roe", "shares"]].notna().sum().to_string())
    print("株式数の取得元:", df.get("sh_src", pd.Series(dtype=str)).value_counts().to_dict())
    print("ROEを計算で補った件数:", (df.get("roe_src") == "calc").sum())
    # 株価
    tick = [c + ".T" for c in df["code"].unique()]
    lo = (pd.to_datetime(min(dates)) - pd.Timedelta(days=45)).strftime("%Y-%m-%d")
    hi = (pd.to_datetime(max(dates)) + pd.Timedelta(days=5)).strftime("%Y-%m-%d")
    px = {}; vol = {}
    for i in range(0, len(tick), 200):
        h = yf.download(tick[i:i + 200], start=lo, end=hi, progress=False, auto_adjust=False, group_by="ticker", threads=True)
        for tk in tick[i:i + 200]:
            try:
                x = h[tk][["Close", "Volume"]].dropna()
                if len(x): px[tk] = x
            except Exception:
                pass
    print("株価が取れた銘柄:", len(px), "/", len(tick))
    caps, turn = [], []
    for _, r in df.iterrows():
        x = px.get(r["code"] + ".T")
        if x is None or not r.get("shares"):
            caps.append(None); turn.append(None); continue
        before = x[x.index < pd.to_datetime(r["submit"]) + pd.Timedelta(days=1)]
        if len(before) < 5:
            caps.append(None); turn.append(None); continue
        caps.append(before["Close"].iloc[-1] * r["shares"])
        turn.append((before["Close"] * before["Volume"]).iloc[-20:].mean())
    df["cap"] = caps; df["turn20"] = turn
    df["growth"] = df["sales"] / df["sales_prev"] - 1
    df["opm"] = df["op"] / df["sales"]
    c = {"時価総額300億円以下": df["cap"] <= 3e10, "売上高+20%以上": df["growth"] >= 0.20, "営業利益率10%以上": df["opm"] >= 0.10,
         "ROE15%以上": df["roe"] >= 0.15, "自己資本比率40%以上": df["eqr"] >= 0.40}
    print("\n■ 条件ごとの通過件数 (全%d件中)" % len(df))
    for k, v in c.items():
        print(f"  {k}: {int(v.sum())}")
    allp = pd.concat(c.values(), axis=1).all(axis=1)
    print("  5条件すべて:", int(allp.sum()))
    print("  5条件すべて かつ 20日平均売買代金1億円以上:", int((allp & (df["turn20"] >= 1e8)).sum()))
    print("  5条件すべて かつ 売買代金3000万円以上:", int((allp & (df["turn20"] >= 3e7)).sum()))
    print("\n通過銘柄(先頭15):")
    print(df[allp][["code", "name", "submit", "cap", "growth", "opm", "roe", "eqr", "turn20"]].head(15).round(3).to_string())
    df.to_csv("pilot.csv", index=False)


if __name__ == "__main__":
    main(sys.argv[1:])
