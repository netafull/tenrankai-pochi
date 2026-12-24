#!/usr/bin/env python3
"""ntfy (https://ntfy.sh/) で巡回の要約・失敗を知らせる(ガチャポチ・キャンペーンポチの notify.py と同じ方針)。

1日1回の実行なので、通知の設計は単純にしてある:
  ・全館が失敗してワークフローが失敗したら毎回鳴らす(--failure)
  ・成功して、新しく載った展覧会・公式の変更(仮称→正式名、会期変更)・止まった館があれば要約を送る(--summary)
    館ごとの失敗(ブロック・歯止め)はワークフローを失敗にしないので、ここで知らせる。

「今回の新規」は crawl.py が実行ごとに書く data/run_summary.json(gitには入れない)から数える。
トピック名は GitHub Secrets (NTFY_TOPIC) で管理し、リポジトリには書かない
(公開リポジトリなので、トピック名が漏れると誰でも通知を送りつけられる)。

使い方:
  python3 scripts/notify.py --summary   要約を送る(新規・変更・失敗がすべて無ければ送らない)
  python3 scripts/notify.py --failure   更新が失敗したことを知らせる

必要な環境変数:
  NTFY_TOPIC : ntfyのトピック名 (未設定なら何もしない)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

SITE_NAME = "展覧会ポチ"
ROOT = Path(__file__).resolve().parent.parent
RUN_SUMMARY = ROOT / "data" / "run_summary.json"


def send(topic: str, title: str, message: str, click: str = "", priority: int = 0) -> None:
    payload: dict = {"topic": topic, "title": title, "message": message}
    if click:
        payload["click"] = click
    if priority:
        payload["priority"] = priority
    req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10):
        pass


def _run_click() -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else ""


def read_run_summary(path: Path | None = None) -> dict:
    """{"new": {館: 件数}, "changed": {館: 件数}, "detail_failed": 件数, "failed": ["館: 理由", ...]}。"""
    try:
        data = json.loads((path or RUN_SUMMARY).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    museums = data.get("museums") if isinstance(data, dict) else None
    out = {"new": {}, "changed": {}, "detail_failed": 0, "failed": []}
    for slug, r in (museums or {}).items():
        if not isinstance(r, dict):
            continue
        if r.get("status") == "paused":
            continue  # 止めていることは運営側が承知済み。毎日は鳴らさない
        if r.get("status") == "ok":
            if r.get("new"):
                out["new"][slug] = len(r["new"])
            if r.get("changed"):
                out["changed"][slug] = len(r["changed"])
            out["detail_failed"] += len(r.get("detail_failed") or [])
        else:
            streak = r.get("fail_streak") or 1
            out["failed"].append(f"{slug}({r.get('status')}・{streak}日連続): {str(r.get('error') or '')[:80]}")
    return out


def build_message(s: dict) -> tuple[str, str] | None:
    """(タイトル, 本文)。新規・変更・失敗がすべて無ければ None。"""
    n_new, n_ch = sum(s["new"].values()), sum(s["changed"].values())
    if not (n_new or n_ch or s["failed"]):
        return None
    head, parts = [], []
    if n_new:
        head.append(f"新しい展覧会 {n_new}件")
        parts.append("新規: " + " / ".join(f"{k} {v}件" for k, v in s["new"].items()))
    if n_ch:
        head.append(f"公式の変更 {n_ch}件")
        parts.append("変更(タイトル・会期・会場): " + " / ".join(f"{k} {v}件" for k, v in s["changed"].items()))
    if s["detail_failed"]:
        parts.append(f"個別ページの取得・読み取りに失敗 {s['detail_failed']}件(翌日以降に再試行)")
    if s["failed"]:
        head.append(f"止まった館 {len(s['failed'])}")
        parts.append("止まった館(データは前回のまま。回避せず運営者が判断): " + " / ".join(s["failed"][:5])
                     + (" ほか" if len(s["failed"]) > 5 else ""))
    return f"{SITE_NAME}: " + "・".join(head), "今回の巡回の結果。" + "　".join(parts)


def main() -> int:
    args = sys.argv[1:]
    topic = os.environ.get("NTFY_TOPIC", "")
    if not topic:
        print("NTFY_TOPIC未設定のため通知はスキップします")
        return 0
    if "--summary" in args:
        msg = build_message(read_run_summary())
        if msg is None:
            print("新規・変更・失敗とも0件のため通知はスキップします")
            return 0
        try:
            send(topic, msg[0], msg[1], _run_click(), 4 if "止まった館" in msg[0] else 0)
            print(f"要約を通知しました: {msg[0]}")
        except (urllib.error.URLError, OSError) as e:
            print(f"[warn] ntfy通知に失敗しました: {e}", file=sys.stderr)
        return 0
    if "--failure" in args:
        try:
            send(topic, f"{SITE_NAME}: 更新に失敗しました",
                 "本日の巡回・サイト生成が失敗しました。サイトは前回の内容のままです。実行ログを確認してください"
                 "(ブロック・歯止めで止まった場合は回避せず運営者が判断します)。", _run_click(), 4)
            print("失敗を通知しました")
        except (urllib.error.URLError, OSError) as e:
            print(f"[warn] ntfy通知に失敗しました: {e}", file=sys.stderr)
        return 0
    print("usage: notify.py --summary|--failure", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
