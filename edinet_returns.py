"""5条件の通過銘柄の6・12ヶ月後リターンを計算する(financials.csv が入力)。
買い: 有報提出日の翌営業日の始値。6ヶ月=126営業日後の終値、12ヶ月=252営業日後の終値。
比較: (a)同じ日に買った時価総額300億円以下の全銘柄の平均 (b)TOPIX連動ETF(1306)
"""
import sys
import numpy as np
import pandas as pd

H6, H12 = 126, 252


def load_prices(tickers, start, end, batch=40):
    """Yahooの混雑(YFRateLimitError)で空になった銘柄は、待って再試行する。
    「上場廃止などで本当に無い」銘柄(rate limit以外のエラー)は再試行しない。"""
    import time
    import yfinance as yf
    import yfinance.shared as ysh
    px, gone = {}, set()
    pending = list(tickers)
    for rnd in range(8):
        retry = []
        for i in range(0, len(pending), batch):
            part = pending[i:i + batch]
            ysh._ERRORS.clear()
            h = yf.download(part, start=start, end=end, progress=False, auto_adjust=False, group_by="ticker", threads=False)
            errs = dict(ysh._ERRORS)
            limited = 0
            for tk in part:
                got = False
                try:
                    x = h[tk][["Open", "High", "Low", "Close", "Volume"]].dropna()
                    if len(x) > 30:
                        px[tk] = x; got = True
                except Exception:
                    pass
                if not got:
                    if "RateLimit" in str(errs.get(tk, "")) or "Too Many" in str(errs.get(tk, "")):
                        retry.append(tk); limited += 1
                    else:
                        gone.add(tk)
            time.sleep(60 if limited else 1.5)
        print(f"株価 round{rnd}: 取得済み{len(px)} 無し{len(gone)} 再試行{len(retry)} / 全{len(tickers)}", flush=True)
        if not retry:
            break
        pending = retry
        time.sleep(120)
    return px


def build(fin, px, topix):
    rows = []
    tdates = topix.index
    for r in fin.itertuples():
        x = px.get(r.code + ".T")
        if x is None or not r.shares or r.shares != r.shares:
            continue
        sub = pd.Timestamp(r.submit)
        pos = x.index.searchsorted(sub, side="right")        # sub より後の最初の営業日 = 買い日
        if pos < 25 or pos >= len(x):
            continue
        before = x.iloc[:pos]                                # 提出日までの株価
        entry = x.iloc[pos]
        o = entry["Open"]
        if not o or o != o:
            continue
        d = {"code": r.code, "submit": r.submit, "entry": x.index[pos], "cap": before["Close"].iloc[-1] * r.shares,
             "turn20": (before["Close"] * before["Volume"]).iloc[-20:].mean(),
             "growth": r.sales / r.sales_prev - 1 if r.sales_prev else np.nan,
             "opm": r.op / r.sales if r.sales else np.nan, "roe": r.roe, "eqr": r.eqr}
        ni, ta = getattr(r, "ni", np.nan), getattr(r, "ta", np.nan)
        d["per"] = d["cap"] / ni if ni and ni > 0 else np.nan
        d["pbr"] = d["cap"] / (r.eqr * ta) if r.eqr and ta and r.eqr * ta > 0 else np.nan
        for name, h in (("6", H6), ("12", H12)):
            if pos + h < len(x):
                seg = x.iloc[pos:pos + h + 1]
                d["r" + name] = seg["Close"].iloc[-1] / o - 1
                d["mdd" + name] = seg["Low"].min() / o - 1
            else:
                d["r" + name] = np.nan; d["mdd" + name] = np.nan
            tp = tdates.searchsorted(x.index[pos])
            if tp + h < len(tdates):
                d["tp" + name] = topix["Close"].iloc[tp + h] / topix["Open"].iloc[tp] - 1
            else:
                d["tp" + name] = np.nan
        rows.append(d)
    return pd.DataFrame(rows)


def summarize(df, mask, label, out):
    s = df[mask]
    for hz in ("6", "12"):
        t = s.dropna(subset=["r" + hz])
        if len(t) == 0:
            out.append(f"{label} | {hz}ヶ月 | 0件"); continue
        base = t["base" + hz]
        ex = t["r" + hz] - base
        exT = t["r" + hz] - t["tp" + hz]
        # 提出月ごとの超過平均 → 月単位のt値(同じ時期の重なりを1つとみなす)
        m = ex.groupby(t["entry"].dt.to_period("M")).mean()
        tv = m.mean() / (m.std(ddof=1) / np.sqrt(len(m))) if len(m) > 2 and m.std(ddof=1) > 0 else np.nan
        out.append(f"{label} | {hz}ヶ月 | n={len(t)} 社数={t['code'].nunique()} | 平均{t['r'+hz].mean()*100:+.1f}% 中央値{t['r'+hz].median()*100:+.1f}% "
                   f"勝率{(t['r'+hz]>0).mean()*100:.0f}% | 同日小型株平均比{ex.mean()*100:+.1f}% (月単位t={tv:+.1f}) | TOPIX比{exT.mean()*100:+.1f}% "
                   f"| 保有中の最大下落(平均){t['mdd'+hz].mean()*100:.0f}% 最悪{t['mdd'+hz].min()*100:.0f}%")


def run(df):
    small = df["cap"] <= 3e10
    for hz in ("6", "12"):
        df["base" + hz] = df[small].groupby("entry")["r" + hz].transform("mean")
        mp = df[small].groupby("entry")["r" + hz].mean()
        df["base" + hz] = df["entry"].map(mp)
    c = {"cap": small, "g": df["growth"] >= 0.20, "opm": df["opm"] >= 0.10, "roe": df["roe"] >= 0.15, "eqr": df["eqr"] >= 0.40}
    five = pd.concat(c.values(), axis=1).all(axis=1)
    out = []
    summarize(df, small, "【基準】小型株全体(時価総額300億円以下)", out)
    summarize(df, five, "5条件", out)
    summarize(df, five & (df["turn20"] >= 1e8), "5条件+売買代金1億円以上", out)
    summarize(df, five & (df["turn20"] >= 3e7), "5条件+売買代金3千万円以上", out)
    summarize(df, five & (df["per"] <= 20), "5条件+PER20倍以下", out)
    summarize(df, five & (df["pbr"] <= 3), "5条件+PBR3倍以下", out)
    summarize(df, five & (df["per"] <= 20) & (df["pbr"] <= 3) & (df["turn20"] >= 3e7), "5条件+PER20以下+PBR3以下+売買代金3千万円以上", out)
    # 1つ外した場合(どの条件が効いているか)
    names = {"cap": "時価総額", "g": "売上増", "opm": "営業利益率", "roe": "ROE", "eqr": "自己資本比率"}
    for k in c:
        rest = pd.concat([v for kk, v in c.items() if kk != k], axis=1).all(axis=1)
        summarize(df, rest, f"4条件({names[k]}を外す)", out)
    # 年別(5条件)
    out.append("\n■ 年別(5条件・買い日の年)")
    t = df[five].copy(); t["y"] = t["entry"].dt.year
    for y, g in t.groupby("y"):
        g6 = g.dropna(subset=["r6"])
        out.append(f"{y}: 件数{len(g)} (6ヶ月あり{len(g6)}) 平均6ヶ月{g6['r6'].mean()*100:+.1f}% 同日小型株比{(g6['r6']-g6['base6']).mean()*100:+.1f}%" if len(g6) else f"{y}: 件数{len(g)} (6ヶ月まだなし)")
    return out, five


if __name__ == "__main__":
    fin = pd.read_csv("financials.csv", dtype={"code": str})
    fin = fin[fin["err"].isna()] if "err" in fin else fin
    print("財務件数:", len(fin))
    tickers = sorted({c + ".T" for c in fin["code"]})
    start = (pd.to_datetime(fin["submit"].min()) - pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    end = pd.Timestamp.today().strftime("%Y-%m-%d")
    topix = None
    for etf in ["1306.T", "1308.T", "1305.T", "1473.T"]:   # TOPIX連動ETF。取れたものを使う
        t = load_prices([etf], start, end)
        if etf in t:
            topix = t[etf]; print("TOPIX代わり:", etf, len(topix), "日"); break
    if topix is None:
        sys.exit("TOPIX連動ETFが取得できない")
    px = load_prices(tickers, start, end)
    df = build(fin, px, topix)
    print("株価つきで判定できた決算:", len(df), "/", len(fin), "(株価なし=上場廃止などで欠落:", len(fin) - len(df), ")")
    out, five = run(df)
    print("\n".join(out))
    df.to_csv("returns.csv", index=False)
