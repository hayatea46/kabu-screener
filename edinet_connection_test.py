"""EDINET API v2 接続テスト（キーはログに出さない）。
判定: SECRET_MISSING / KEY_REJECTED / NETWORK_BLOCKED / OK
"""
import os
import sys

import requests

KEY = os.environ.get("EDINET_API_KEY", "").strip()


def mask(text):
    s = str(text)
    if KEY:
        s = s.replace(KEY, "***")
    return s


if not KEY:
    print("RESULT: SECRET_MISSING (シークレット EDINET_API_KEY が空。未登録か名前違い)")
    sys.exit(1)
print(f"キー長: {len(KEY)} 文字（値は出さない）")

URL = "https://api.edinet-fsa.go.jp/api/v2/documents.json"
# 有価証券報告書の提出が多い日（2025-06-27）と約10年前の日付で取れる範囲も見る
for day in ["2025-06-27", "2022-06-29", "2020-06-26", "2018-06-28", "2017-06-29", "2016-12-22", "2016-06-24"]:
    try:
        r = requests.get(URL, params={"date": day, "type": 2, "Subscription-Key": KEY}, timeout=60)
    except Exception as e:  # URLにキーが入るため例外文も伏せ字にする
        print(f"RESULT: NETWORK_BLOCKED {type(e).__name__}: {mask(e)[:200]}")
        sys.exit(1)
    try:
        j = r.json()
    except Exception:
        print(f"{day}: HTTP {r.status_code} (JSONでない) 先頭: {mask(r.text[:150])}")
        continue
    status = j.get("metadata", {}).get("status") or j.get("statusCode")
    n = len(j.get("results", []) or [])
    msg = j.get("metadata", {}).get("message") or j.get("message")
    print(f"{day}: HTTP {r.status_code} status={status} 件数={n} msg={mask(msg)}")
    if r.status_code in (401, 403) or str(status) in ("401", "403"):
        print("RESULT: KEY_REJECTED (キー不一致・期限切れ・未有効化)")
        sys.exit(1)
    if r.status_code == 200 and n:
        yuho = [d for d in j["results"] if d.get("docTypeCode") == "120"]
        print(f"  うち有価証券報告書(120): {len(yuho)} 件 / 例: {[ (d.get('secCode'), d.get('submitDateTime')) for d in yuho[:3] ]}")
print("RESULT: OK")
