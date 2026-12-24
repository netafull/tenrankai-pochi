"""東京国立博物館(特別展・特集)。

一覧: 区分ごとのRSS(特別展 cid=1、特集 cid=6)。2リクエスト。各 item の説明欄の末尾に「会場<br>会期」があり、
そこだけを読む(説明文は読まない・保存しない)。総合文化展(常設)の小さな展示替えは対象外。
個別: /modules/r_free_page/index.php?id=<番号> の開催概要(休館日・開館時間・観覧料)。開催中・開催予定だけ取る。
過去分: RSS には開催中・開催予定しか無いため、取り込んでいない(過去の特別展の一覧ページは未対応)。
ID: 個別ページの id 番号(「p<番号>」)。
"""
import re
import urllib.parse

import museum_common as mc

MUSEUM = {
    "slug": "tnm", "name": "東京国立博物館", "short": "東京国立博物館", "pref": "東京都", "city": "台東区",
    "area": "上野", "address": "東京都台東区上野公園13-9",
    "official_url": "https://www.tnm.jp/", "base_url": "https://www.tnm.jp",
    "list_url": "https://www.tnm.jp/modules/r_exhibition/index.php?controller=ctg&cid=1",
    "kind": "国立", "order": 50, "max_requests_per_run": 6, "detail_per_run": 2, "min_entries": 1,
    "source_note": "特別展・特集のRSSと各展覧会ページ",
}
FEEDS = {"特別展": "https://www.tnm.jp/modules/r_exhibition/index.php?controller=ctg_feed&cid=1&lang=ja",
         "特集": "https://www.tnm.jp/modules/r_exhibition/index.php?controller=ctg_feed&cid=6&lang=ja"}
FIXTURE_MAP = {FEEDS["特別展"]: "tnm-feed-special.xml", FEEDS["特集"]: "tnm-feed-tokushu.xml",
               "https://www.tnm.jp/modules/r_free_page/index.php?id=2763": "tnm-genji.html"}
ITEM_RE = re.compile(r"<item\b[^>]*>(.*?)</item>", re.S)


def _id(link: str) -> str | None:
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)
    v = (q.get("id") or [""])[0]
    return f"p{v}" if v.isdigit() else None


def parse_feed(xml: str, category: str, today=None) -> list[mc.Entry]:
    if "<rss" not in xml:
        raise ValueError("RSS ではありません")
    out = []
    for block in ITEM_RE.findall(xml):
        title = re.search(r"<title>(.*?)</title>", block, re.S)
        link = re.search(r"<link>(.*?)</link>", block, re.S)
        desc = re.search(r"<description>(.*?)</description>", block, re.S)
        if not (title and link):
            continue
        url = link.group(1).strip().replace("&amp;", "&")
        eid = _id(url)
        if not eid:
            continue
        lines = mc.html_to_lines(mc.htmllib.unescape(desc.group(1))) if desc else []
        # 説明欄の末尾の「会場」「会期」だけを読む
        ptext, venue = None, None
        for i in range(len(lines) - 1, max(-1, len(lines) - 4), -1):
            if mc.periods.parse_period(lines[i], today=today):
                ptext = lines[i]
                if i > 0 and len(lines[i - 1]) <= 40:
                    venue = lines[i - 1]
                break
        out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(mc.htmllib.unescape(title.group(1))),
                            period_text=ptext, category=category, facts={"venue": venue},
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today):
    entries, seen = [], set()
    for cat, url in FEEDS.items():
        for e in parse_feed(get(url), cat, today):
            if e.id not in seen:
                seen.add(e.id)
                entries.append(e)
    return mc.ListResult(entries)


def parse_detail(html, entry=None, today=None):
    facts = mc.overview_facts(mc.html_to_lines(html))
    if entry is not None and entry.facts.get("venue"):
        facts["venue"] = entry.facts["venue"]  # RSS の会場(「平成館 特別展示室」)のほうが具体的
    return facts
