"""国立新美術館(企画展)。

一覧: 企画展のサイトマップ /exhibition_special/sitemap.xml(2007年〜の全件と lastmod)。1リクエスト。
個別: /exhibition_special/<年>/<名前>/ の「開催概要」(会期・前期後期・休館日・開館時間・会場・観覧料)。
lastmod が変わったものと新規だけ個別ページを取る。公募展・団体展は対象外(このサイトマップに入っていない)。
ID: 「<年>-<名前>」(URLの年とスラッグ)。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "nact", "name": "国立新美術館", "short": "国立新美術館", "pref": "東京都", "city": "港区",
    "area": "六本木", "address": "東京都港区六本木7-22-2",
    "official_url": "https://www.nact.jp/", "base_url": "https://www.nact.jp",
    "list_url": "https://www.nact.jp/exhibition_special/sitemap.xml",
    "kind": "国立", "order": 10, "max_requests_per_run": 6, "detail_per_run": 3, "min_entries": 100,
    "source_note": "企画展のサイトマップと各展覧会ページ",
}
SITEMAP = MUSEUM["list_url"]
URL_RE = re.compile(r"^https://www\.nact\.jp/exhibition_special/(\d{4})/([A-Za-z0-9_.-]+)/?$")
FIXTURE_MAP = {SITEMAP: "nact-sitemap.xml",
               "https://www.nact.jp/exhibition_special/2026/shojomanga/": "nact-shojomanga.html",
               "https://www.nact.jp/exhibition_special/2010/shadows/": "nact-2010-shadows.html"}


def parse_list(xml: str) -> list[mc.Entry]:
    urls = mc.sitemap_urls(xml)
    if not urls:
        raise ValueError("サイトマップに url がありません")
    out = []
    for loc, lastmod in urls:
        m = URL_RE.match(loc)
        if not m:
            continue
        out.append(mc.Entry(id=f"{m.group(1)}-{m.group(2)}", url=loc, lastmod=lastmod, category="企画展"))
    return out


def list_entries(get, today):
    return mc.ListResult(parse_list(get(SITEMAP)))


def parse_detail(html, entry=None, today=None):
    facts = mc.overview_facts(mc.html_to_lines(html))
    facts["title"] = mc.page_title(html, " | ")
    return facts
