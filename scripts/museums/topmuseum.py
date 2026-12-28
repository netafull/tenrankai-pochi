"""東京都写真美術館(恵比寿)。

一覧: 展覧会のサイトマップ /exhibition-sitemap.xml(1990年〜の約580件と lastmod)。1リクエスト。
サイトマップには展覧会名・会期が無いので、個別ページ /exhibition/<番号>/ を読む。
古い展覧会まで毎日たどらないよう、日次は「記録済み」か「lastmod が直近 DAILY_WINDOW_DAYS 日以内」のものだけを対象にする。
個別: og:title(「展覧会：<名前> | 東京都写真美術館」)・会期・休館日・観覧料(「開催期間」から OVERVIEW_WINDOW 行だけ)。
過去分(--backfill): lastmod が BACKFILL_SINCE 以降のもの(古い展覧会ページの一括更新が2025〜2026年にあり、それ以前は未取り込み)。
ID: 「x<番号>」。
"""
import datetime
import re

import museum_common as mc

MUSEUM = {
    "slug": "topmuseum", "name": "東京都写真美術館", "short": "東京都写真美術館", "pref": "東京都", "city": "目黒区",
    "area": "恵比寿", "address": "東京都目黒区三田1-13-3 恵比寿ガーデンプレイス内",
    "official_url": "https://topmuseum.jp/", "base_url": "https://topmuseum.jp",
    "list_url": "https://topmuseum.jp/exhibition/",
    "kind": "公立", "order": 95, "max_requests_per_run": 5, "detail_per_run": 3, "min_entries": 1,
    "source_note": "展覧会のサイトマップと各展覧会ページ",
}
SITEMAP = "https://topmuseum.jp/exhibition-sitemap.xml"
DAILY_WINDOW_DAYS = 60
BACKFILL_SINCE = "2026-01-01"
SITEMAP_MIN = 300
URL_RE = re.compile(r"^https://topmuseum\.jp/exhibition/(\d+)/?$")
FIXTURE_MAP = {SITEMAP: "topmuseum-sitemap.xml", "https://topmuseum.jp/exhibition/13703/": "topmuseum-13703.html"}


def parse_sitemap(xml: str) -> list[tuple[str, str, str | None]]:
    urls = mc.sitemap_urls(xml)
    if not urls:
        raise ValueError("サイトマップに url がありません")
    return [(f"x{m.group(1)}", loc, lm) for loc, lm in urls if (m := URL_RE.match(loc))]


def list_entries(get, today, known=None, backfill=False):
    rows = parse_sitemap(get(SITEMAP))
    since = BACKFILL_SINCE if backfill else (today - datetime.timedelta(days=DAILY_WINDOW_DAYS)).isoformat()
    known = known or {}
    entries = []
    for eid, loc, lm in rows:
        if eid in known or (lm and lm[:10] >= since):
            rec = known.get(eid) or {}
            entries.append(mc.Entry(id=eid, url=loc, lastmod=lm, title=rec.get("title"),
                                    period_text=rec.get("period_text")))
    # 歯止めはサイトマップ全体の件数で見る(対象を絞った後の件数は日によって変わるため)
    if len(rows) < SITEMAP_MIN:
        raise ValueError(f"サイトマップの件数が少なすぎます({len(rows)}件)")
    return mc.ListResult(entries, notes=[f"sitemap {len(rows)}件"])


# 開催概要は「開催期間」の行から数行(休館日・料金)だけ。その下の関連イベントの「時間」「会場」を拾わない(2026-12-27 監査)
OVERVIEW_WINDOW = 6


def parse_detail(html, entry=None, today=None):
    facts = mc.overview_facts(mc.html_to_lines(html), window=OVERVIEW_WINDOW)
    t = mc.og_title(html) or mc.page_title(html)
    if t:
        t = t.split(" | ")[0].strip()
        t = re.sub(r"^展覧会[：:]\s*", "", t)
    facts["title"] = t
    return facts
