"""国立歴史民俗博物館(千葉県佐倉市)。

一覧: トップページの「展示・イベント」のスライダー(区分・展示名・開催期間・個別ページへのリンク)。1リクエスト。
企画展示・特集展示だけを入れる(くらしの植物苑の催し・講演会・映画会は入れない)。
展示・イベントの一覧ページ /event/ はJavaScriptで描画されるため使わない。
個別: /event/<年>_exhibitions_<区分>_<名前>.html の休館日・開館時間・会場・料金・前期後期。開催中・開催予定だけ取る。
過去分: 未対応(トップに出ているものだけ)。ID: 個別ページのファイル名。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "rekihaku", "name": "国立歴史民俗博物館", "short": "歴博", "pref": "千葉県", "city": "佐倉市",
    "area": "佐倉", "address": "千葉県佐倉市城内町117",
    "official_url": "https://www.rekihaku.ac.jp/", "base_url": "https://www.rekihaku.ac.jp",
    "list_url": "https://www.rekihaku.ac.jp/",
    "kind": "国立", "order": 120, "max_requests_per_run": 4, "detail_per_run": 2, "min_entries": 1,
    "source_note": "トップページの展示案内と各展示ページ",
}
TOP = MUSEUM["list_url"]
FIXTURE_MAP = {TOP: "rekihaku-top.html",
               "https://www.rekihaku.ac.jp/event/2027_exhibitions_kikaku_hatamoto.html": "rekihaku-hatamoto.html"}
TAGS = ("企画展示", "特集展示")


def parse_top(html: str, today=None) -> list[mc.Entry]:
    out, seen = [], set()
    for body in re.findall(r'<li class="slider02__item[^"]*">(.*?)</li>', html, re.S):
        h = re.search(r'href="(/event/[^"]+\.html)"', body)
        tag = re.search(r'class="slider02__tag">(.*?)</p>', body, re.S)
        t = re.search(r'class="slider02__tt">(.*?)</p>', body, re.S)
        d = re.search(r'class="slider02__date">(.*?)</p>', body, re.S)
        if not (h and tag and t and d) or mc.clean_title(tag.group(1)) not in TAGS:
            continue
        url = mc.absolute(TOP, h.group(1))
        eid = mc.slug_from_url(url)
        if eid in seen:
            continue
        seen.add(eid)
        ptext = mc.html_text(re.sub(r"<span>.*?</span>", "", d.group(1), flags=re.S))
        out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(t.group(1)), period_text=ptext,
                            category=mc.clean_title(tag.group(1)), need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today):
    return mc.ListResult(parse_top(get(TOP), today))
