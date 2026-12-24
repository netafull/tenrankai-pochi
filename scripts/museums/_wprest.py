"""WordPress REST の展覧会投稿型(本文に開催概要があるもの)を一覧として読む共通部品。

本文(content)は開催概要の見出し(会期・会場・休館日・開館時間・観覧料)を取り出すためだけに読み、保存しない。
"""
from __future__ import annotations

import json

import museum_common as mc

FIELDS = "id,slug,link,title,modified,content,exhibition_type"


def parse_posts(text: str, type_names: dict[int, str] | None = None, link_prefix: str = "") -> list[mc.Entry]:
    try:
        posts = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"REST の応答がJSONではありません: {e}") from e
    if not isinstance(posts, list):
        raise ValueError("REST の応答がリストではありません")
    out = []
    for p in posts:
        if not isinstance(p, dict) or "link" not in p or "title" not in p:
            raise ValueError("REST の投稿の形が想定と違います")
        link = p["link"]
        if link_prefix and not link.startswith(link_prefix):
            continue
        lines = mc.html_to_lines((p.get("content") or {}).get("rendered", ""))
        facts = mc.overview_facts(lines)
        types = p.get("exhibition_type") or []
        cat = next((type_names[t] for t in types if type_names and t in type_names), None)
        out.append(mc.Entry(id=mc.slug_from_url(link), url=link, title=mc.clean_title(p["title"].get("rendered", "")),
                            period_text=facts.get("period_text"), period_extra=facts.get("period_extra", ""),
                            category=cat, lastmod=p.get("modified"),
                            facts={k: facts.get(k) for k in ("venue", "closed", "hours", "fee")},
                            # タイトルが空の投稿(公式側の入力漏れ)だけ個別ページの<title>で補う
                            need_detail=not mc.clean_title(p["title"].get("rendered", ""))))
    return out


def list_url(api: str, per_page: int, page: int = 1, orderby: str = "modified") -> str:
    return f"{api}?per_page={per_page}&page={page}&orderby={orderby}&order=desc&_fields={FIELDS}"


BACKFILL_PER_PAGE = 50  # 本文込みで100件だと数MBになり、途中で切れることがあった(2026-12-24 国立工芸館)


def crawl(get, api: str, per_page: int, backfill: bool, type_names, link_prefix: str, max_pages: int = 20):
    """日次は更新日時の新しい順に per_page 件(1リクエスト)。backfill は50件ずつ全ページ。"""
    if not backfill:
        return mc.ListResult(parse_posts(get(list_url(api, per_page)), type_names, link_prefix))
    out, complete = [], True
    for page in range(1, max_pages + 1):
        try:
            text = get(list_url(api, BACKFILL_PER_PAGE, page))
        except Exception:  # noqa: BLE001  ページ範囲外(400)で終わり
            if page == 1:
                raise
            break
        got = parse_posts(text, type_names, link_prefix)
        if not got and json.loads(text) == []:
            break
        out.extend(got)
    else:
        complete = False
    seen, uniq = set(), []
    for e in out:
        if e.id not in seen:
            seen.add(e.id)
            uniq.append(e)
    return mc.ListResult(uniq, complete)
