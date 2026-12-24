"""愛知県美術館(愛知芸術文化センター10階。2025年にドメインが apmoa.museum へ移転)。

一覧: 「開催中・開催予定の展覧会」/exhibition/。1リクエスト。区分・展覧会名・会期つき。
同じページの「8Fギャラリー」の欄は貸しギャラリー(団体の展示)なので入れない。
個別: /exhibition/<名前> は開催が近づくと開催概要が載る。開催中・開催予定だけ1日1件まで取る。
過去分: 未対応(/exhibition/archive の書式は未確認)。ID: URLの末尾(例 ekin)。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "aichi", "name": "愛知県美術館", "short": "愛知県美術館", "pref": "愛知県", "city": "名古屋市東区",
    "area": "栄", "address": "愛知県名古屋市東区東桜一丁目13番2号",
    "official_url": "https://apmoa.museum/", "base_url": "https://apmoa.museum",
    "list_url": "https://apmoa.museum/exhibition/",
    "kind": "公立", "order": 90, "max_requests_per_run": 3, "detail_per_run": 1, "min_entries": 1,
    "source_note": "開催中・開催予定の展覧会ページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
FIXTURE_MAP = {LIST: "aichi-list.html", "https://apmoa.museum/exhibition/ekin": "aichi-ekin.html"}
ITEM_RE = re.compile(r'<div class="image-list-item">\s*<a href="([^"]+)">(.*?)</a>', re.S)


def parse_list(html: str, today=None) -> list[mc.Entry]:
    html = html.split('<section id="eightf"')[0]  # 8Fギャラリー(貸し会場)より前だけ
    out, seen = [], set()
    for href, body in ITEM_RE.findall(html):
        url = mc.absolute(LIST, href)
        if not re.match(r"^https://apmoa\.museum/exhibition/[A-Za-z0-9_-]+$", url):
            continue
        if url.rsplit("/", 1)[-1] in ("archive", "calendar", "event", "event-list"):
            continue
        eid = mc.slug_from_url(url)
        t = re.search(r'class="list-item-title">(.*?)</p>', body, re.S)
        d = re.search(r'class="list-item-date">(.*?)</div>', body, re.S)
        tags = re.findall(r'class="tag[^"]*">(.*?)</span>', body, re.S)
        if not t or eid in seen:
            continue
        seen.add(eid)
        sub = re.search(r'title-sub-top">(.*?)</p>', body, re.S)
        title = " ".join(x for x in (mc.clean_title(sub.group(1)) if sub else "", mc.clean_title(t.group(1))) if x)
        ptext = mc.html_text(d.group(1)) if d else None
        out.append(mc.Entry(id=eid, url=url, title=title, period_text=ptext,
                            category=mc.clean_title(tags[0]) if tags else None,
                            need_detail=not mc.ended_by_text(ptext, today)))
    if not out:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    return out


def list_entries(get, today):
    return mc.ListResult(parse_list(get(LIST), today))
