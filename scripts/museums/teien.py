"""東京都庭園美術館(白金台)。

一覧: WordPress REST /wp-json/wp/v2/exhibition を更新日時の新しい順に20件(展覧会名・URL・更新日時だけ)。1リクエスト。
本文は空で、会期は個別ページにある。公式URLのスラッグが「<開始年月日>-<終了月日>_<名前>」の形
(例 20271009-1219_yamanaayao)なので、個別ページを読むまでの仮の会期としてスラッグから会期を作り、
個別ページを読んだら個別ページの会期で上書きする(detail_period_wins)。
個別: /exhibition/<スラッグ>/ の「会期」「時間」「会場」「休館日」「観覧料」。開催中・開催予定だけ取る。
過去分(--backfill): REST を100件ずつ全ページ(会期はスラッグから)。ID: スラッグ。
"""
import json
import re

import museum_common as mc

MUSEUM = {
    "slug": "teien", "name": "東京都庭園美術館", "short": "東京都庭園美術館", "pref": "東京都", "city": "港区",
    "area": "白金台", "address": "東京都港区白金台5-21-9",
    "official_url": "https://www.teien-art-museum.ne.jp/", "base_url": "https://www.teien-art-museum.ne.jp",
    "list_url": "https://www.teien-art-museum.ne.jp/exhibition/",
    "kind": "公立", "order": 100, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 3,
    "detail_period_wins": True,
    "source_note": "公式サイトの展覧会データ(WordPress REST)と各展覧会ページ",
}
API = "https://www.teien-art-museum.ne.jp/wp-json/wp/v2/exhibition"
FIELDS = "id,slug,link,title,modified"
SLUG_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})-(?:(\d{4}))?(\d{2})(\d{2})(?:_|$)")


def url(per_page: int, page: int = 1) -> str:
    return f"{API}?per_page={per_page}&page={page}&orderby=modified&order=desc&_fields={FIELDS}"


FIXTURE_MAP = {url(20): "teien-rest.json",
               "https://www.teien-art-museum.ne.jp/exhibition/20271009-1219_yamanaayao/": "teien-yamanaayao.html"}


def period_from_slug(slug: str) -> str | None:
    """「20271009-1219_xxx」→「2027年10月9日～12月19日」(終了の年は会期パーサーが補う)。"""
    m = SLUG_RE.match(slug)
    if not m:
        return None
    y, mo, d, ey, emo, ed = m.groups()
    end = f"{int(ey)}年" if ey else ""
    return f"{int(y)}年{int(mo)}月{int(d)}日～{end}{int(emo)}月{int(ed)}日"


def parse_posts(text: str, today=None) -> list[mc.Entry]:
    try:
        posts = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"REST の応答がJSONではありません: {e}") from e
    if not isinstance(posts, list):
        raise ValueError("REST の応答がリストではありません")
    out = []
    for p in posts:
        link = p.get("link") or ""
        if not link.startswith("https://www.teien-art-museum.ne.jp/exhibition/"):
            continue
        slug = mc.slug_from_url(link)
        ptext = period_from_slug(slug)
        out.append(mc.Entry(id=slug, url=link, title=mc.clean_title((p.get("title") or {}).get("rendered", "")),
                            period_text=ptext, lastmod=p.get("modified"),
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today, backfill=False):
    if not backfill:
        return mc.ListResult(parse_posts(get(url(20)), today))
    out = []
    for page in range(1, 8):
        try:
            text = get(url(100, page))
        except Exception:  # noqa: BLE001  ページ範囲外(400)で終わり
            if page == 1:
                raise
            break
        got = parse_posts(text, today)
        if not got:
            break
        out.extend(got)
    return mc.ListResult(out)


def parse_detail(html, entry=None, today=None):
    return mc.overview_facts(mc.html_to_lines(html))
