"""EDINET API 接続テスト（検証用・mainには入れない）

GitHub Actions から EDINET 書類一覧API に接続できるかだけを確認する。
検証ロジック本体は含まない。

- APIキーは環境変数 EDINET_API_KEY（GitHub Actionsシークレット）から読む。
  値そのものはログに出さない。
- EDINET API v2 はキーをURLクエリ（Subscription-Key=…）で送る方式のため、
  URLや例外メッセージは伏せ字処理をしてから出す。
- 出力は「成功/失敗＋HTTPステータス＋書類件数」だけ。

終了コード:
  0 成功（HTTP 200 かつ書類件数1件以上）
  2 シークレット未登録（EDINET_API_KEY が空）
  3 キー不一致の可能性（HTTP 401/403）
  4 接続不可（ネットワークエラー・タイムアウト）
  5 その他のHTTPエラー／応答の解析失敗
  6 接続はできたが書類件数0件（判定基準未達）
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
API_BASE = "https://api.edinet-fsa.go.jp/api/v2/documents.json"


def mask(text, key):
    """文字列中のAPIキーを伏せ字にする。"""
    if not text:
        return text
    if key:
        text = text.replace(key, "***")
        text = text.replace(urllib.parse.quote(key, safe=""), "***")
    # キーの値が分からなくても Subscription-Key=… の形は伏せる
    text = re.sub(r"(Subscription-Key=)[^&\s'\"]+", r"\1***", text)
    return text


def target_date():
    """直近の平日（月〜金）の日付を返す。週末は提出件数がほぼ無いため。"""
    day = datetime.now(JST).date() - timedelta(days=1)
    while day.weekday() >= 5:  # 5=土, 6=日
        day -= timedelta(days=1)
    return day.isoformat()


def main():
    key = os.environ.get("EDINET_API_KEY", "").strip()
    if not key:
        print("失敗: シークレット未登録（EDINET_API_KEY が空です）")
        print("GitHubのリポジトリ Settings > Secrets and variables > Actions に")
        print("EDINET_API_KEY を登録してから、もう一度実行してください。")
        return 2
    print("シークレット確認: 登録あり（値は表示しません）")

    date = target_date()
    # type=1 はメタデータのみ（件数だけ取得する軽い問い合わせ）
    query = urllib.parse.urlencode(
        {"date": date, "type": "1", "Subscription-Key": key}
    )
    url = f"{API_BASE}?{query}"
    print(f"問い合わせ: EDINET書類一覧API（対象日 {date}、メタデータのみ）")

    request = urllib.request.Request(url, headers={"User-Agent": "kabu-screener-connection-test"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        # 例外メッセージにURLが含まれ得るため、伏せ字処理してから出す
        detail = mask(str(e), key)
        if e.code in (401, 403):
            print(f"失敗: キー不一致の可能性（HTTP {e.code}）")
            print("EDINETで発行したキーが、シークレットに正しく登録されているか確認してください。")
        else:
            print(f"失敗: HTTPエラー（HTTP {e.code}）")
        print(f"詳細: {detail}")
        return 3 if e.code in (401, 403) else 5
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        detail = mask(str(e), key)
        print("失敗: 接続不可（ネットワークエラーまたはタイムアウト）")
        print(f"詳細: {detail}")
        return 4

    try:
        data = json.loads(body)
        count = data["metadata"]["resultset"]["count"]
    except (ValueError, KeyError, TypeError):
        print(f"失敗: 応答の解析に失敗（HTTP {status}）")
        return 5

    if status == 200 and isinstance(count, int) and count >= 1:
        print(f"成功: HTTP {status}、書類件数 {count} 件（対象日 {date}）")
        print("ActionsからEDINETに接続できています。次の段階（通過件数の確認）に進めます。")
        return 0

    print(f"失敗: 接続はできましたが書類件数が0件です（HTTP {status}、対象日 {date}）")
    print("休日明けなど件数が少ない日は、別の日に再実行してください。")
    return 6


if __name__ == "__main__":
    sys.exit(main())
