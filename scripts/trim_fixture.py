#!/usr/bin/env python3
"""公式ページをテスト用の fixture に縮める。説明文(長い文章)・画像・スクリプトを落とし、構造と開催概要だけを残す。

usage: python3 scripts/trim_fixture.py 元ファイル 出力ファイル
公式の説明文・画像をリポジトリに入れないため、tests/fixtures/ に置くページは必ずこれを通す。
残すのは、40字以下の文字列、「。」を含まない120字以下の文字列(展覧会名など)、日付・金額・時刻を含む200字以下・2文以内の文字列(開催概要の値)だけ。
"""
import re
import sys


def trim(s: str) -> str:
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<(script|style|noscript|svg|iframe)\b[^>]*>.*?</\1>", "", s, flags=re.S | re.I)
    s = re.sub(r"<(img|source|picture|link)\b[^>]*>", "", s, flags=re.I)
    s = re.sub(r"<meta\b(?![^>]*og:title)[^>]*>", "", s, flags=re.I)  # og:title だけ残す(タイトルの取り出しに使う)
    s = re.sub(r'\s(?:style|srcset|data-[a-z-]+|onclick)="[^"]*"', "", s, flags=re.I)

    def text(m):
        t = m.group(0)
        body = t[1:-1].strip()
        if len(body) <= 40:
            return t
        if "。" not in body and len(body) <= 120:  # 展覧会名・短い値(文になっていないもの)
            return t
        # 40字を超える文字列は、開催概要の値(日付・金額・時刻・休館の曜日を含み、200字以下・2文以内)だけ残す
        if (re.search(r"\d{1,2}\s*[月./]\s*\d{1,2}|\d[\d,]*\s*円|\d{1,2}[:：]\d{2}|無料|[月火水木金土日]曜", body)
                and len(body) <= 200 and body.count("。") <= 1):
            return t
        return ">（説明文は省略）<"
    s = re.sub(r">[^<>]+<", text, s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s


def trim_json(text: str) -> str:
    """WordPress REST の応答: 使う欄だけ残し、本文は trim() を通す。"""
    import json
    posts = json.loads(text)
    keep = ("id", "slug", "link", "title", "modified", "date", "content", "exhibition_type")
    out = []
    for p in posts:
        q = {k: p[k] for k in keep if k in p}
        if "content" in q:
            q["content"] = {"rendered": trim(q["content"].get("rendered", ""))}
        out.append(q)
    return json.dumps(out, ensure_ascii=False, indent=0)


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    data = open(src, encoding="utf-8", errors="replace").read()
    if data.lstrip().startswith("["):
        out = trim_json(data)
    elif data.lstrip().startswith("<?xml"):
        out = data  # サイトマップ・RSS は説明文を含まない形だけ使う(RSS は description を落とす)
        out = re.sub(r"<description>.*?</description>|<content:encoded>.*?</content:encoded>", "", out, flags=re.S)
    else:
        out = trim(data)
    open(dst, "w", encoding="utf-8").write(out)
