"""東京都美術館。

一覧: /exhibition/index.html の1ページに、開催中・これから・2012年度以降の過去の展覧会が
区分(特別展・企画展・コレクション展など)・展覧会名・会期つきで全部載っている。1リクエスト。
個別: /exhibition/<年>_<名前>.html の「展覧会基本情報」(会場・休室日・開室時間・観覧料)。終わった展覧会は個別ページを取らない。
ID: 個別ページのファイル名(拡張子なし)。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "tobikan", "name": "東京都美術館", "short": "東京都美術館", "pref": "東京都", "city": "台東区",
    "area": "上野", "address": None,  # 番地は公式ページで未確認
    "official_url": "https://www.tobikan.jp/", "base_url": "https://www.tobikan.jp",
    "list_url": "https://www.tobikan.jp/exhibition/index.html",
    "kind": "公立", "order": 20, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 30,
    "source_note": "展覧会一覧ページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
FIXTURE_MAP = {LIST: "tobikan-list.html",
               "https://www.tobikan.jp/exhibition/2026_orsay.html": "tobikan-orsay.html"}
ITEM_RE = re.compile(r'<a class="exhibition-item[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)


def parse_list(html: str, today=None) -> list[mc.Entry]:
    out, seen = [], set()
    for href, body in ITEM_RE.findall(html):
        url = mc.absolute(LIST, href)
        if not url.startswith("https://www.tobikan.jp/exhibition/"):
            continue
        eid = mc.slug_from_url(url)
        if eid in seen:  # 開催中とその年度の過去の欄に同じ展覧会が出ることがある
            continue
        t = re.search(r'class="-title[^"]*"[^>]*>(.*?)</p>', body, re.S)
        p = re.search(r'class="-period[^"]*"[^>]*>(.*?)</p>', body, re.S)
        cats = re.findall(r'<span class="-(?:special|project|collection|cooperation|other)[^"]*">(.*?)</span>', body)
        if not t or not p:
            continue
        seen.add(eid)
        ptext = mc.html_text(p.group(1))
        out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(t.group(1)), period_text=ptext,
                            category=(mc.clean_title(cats[0]) if cats else None),
                            need_detail=not mc.ended_by_text(ptext, today)))
    if not out:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    return out


def list_entries(get, today):
    return mc.ListResult(parse_list(get(LIST), today))
