"""国立西洋美術館。

一覧: 「開催中の展覧会」/jp/exhibitions/current.html と「今後の展覧会予定」/jp/exhibitions/upcoming.html。2リクエスト。
企画展・小企画展・常設展の特集展示が、区分・展覧会名・会期つきのカードで並ぶ。
個別: /jp/exhibitions/<名前>.html の休館日・開館時間・観覧料。開催中・開催予定だけ取る。
過去分(--backfill): /jp/exhibitions/past/index.html(2020年以降が載っている)。
ID: 個別ページのファイル名。「2027年1月中旬予定」のような終了は日付にせず、原文のまま残す。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "nmwa", "name": "国立西洋美術館", "short": "国立西洋美術館", "pref": "東京都", "city": "台東区",
    "area": "上野", "address": "東京都台東区上野公園7番7号",
    "official_url": "https://www.nmwa.go.jp/jp/", "base_url": "https://www.nmwa.go.jp",
    "list_url": "https://www.nmwa.go.jp/jp/exhibitions/current.html",
    "kind": "国立", "order": 40, "max_requests_per_run": 6, "detail_per_run": 2, "min_entries": 1,
    "source_note": "開催中・今後の展覧会の一覧ページと各展覧会ページ",
}
CURRENT = "https://www.nmwa.go.jp/jp/exhibitions/current.html"
UPCOMING = "https://www.nmwa.go.jp/jp/exhibitions/upcoming.html"
PAST = "https://www.nmwa.go.jp/jp/exhibitions/past/index.html"
FIXTURE_MAP = {CURRENT: "nmwa-current.html", UPCOMING: "nmwa-upcoming.html", PAST: "nmwa-past.html",
               "https://www.nmwa.go.jp/jp/exhibitions/2026turner.html": "nmwa-turner.html"}
LI_RE = re.compile(r"<li\b[^>]*>(.*?)</li>", re.S)


def parse_cards(html: str, today=None) -> list[mc.Entry]:
    out, seen = [], set()
    for body in LI_RE.findall(html):
        t = re.search(r'class="nmwa-ui-card-title[^"]*"[^>]*>(.*?)</(?:p|span)>', body, re.S)
        p = re.search(r'class="nmwa-ui-card-term[^"]*"[^>]*>(.*?)</(?:p|span)>', body, re.S)
        h = re.search(r'href="((?:https://www\.nmwa\.go\.jp)?/jp/exhibitions/[^"#]+\.html)"', body)
        if not (t and p and h):
            continue
        url = mc.absolute(CURRENT, h.group(1))
        eid = mc.slug_from_url(url)
        if eid in seen or eid in ("current", "upcoming", "index"):
            continue
        seen.add(eid)
        cats = re.findall(r'is-category">(.*?)<', body)
        ptext = mc.html_text(p.group(1))
        out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(t.group(1)), period_text=ptext,
                            category=cats[0].strip() if cats else None,
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today, backfill=False):
    entries = parse_cards(get(CURRENT), today)
    entries += [e for e in parse_cards(get(UPCOMING), today) if e.id not in {x.id for x in entries}]
    if backfill:
        entries += [e for e in parse_cards(get(PAST), today) if e.id not in {x.id for x in entries}]
    if not entries:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    return mc.ListResult(entries)
