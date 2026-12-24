"""森美術館(六本木ヒルズ森タワー53階)。

一覧: 「開催中・開催予定の展覧会」/jp/exhibitions/index.html。1リクエスト。
企画展は展覧会名・会期つき。MAMスクリーン・MAMプロジェクトなどの小企画は一覧に会期が無いので個別ページで補う。
同じページにある東京シティビュー・森アーツセンターギャラリー(category-tcv・macg)は別施設なので入れない。
個別: /jp/exhibitions/<名前>/index.html の開館時間・料金(「会期中無休」は休館日の欄が無い)。
過去分(--backfill): /jp/exhibitions/past/index.html(2022年12月以降)のうち、一覧に会期のある企画展だけ。
ID: URLのフォルダ名(例 marikomori)。
"""
import re
import urllib.parse

import museum_common as mc

MUSEUM = {
    "slug": "mori", "name": "森美術館", "short": "森美術館", "pref": "東京都", "city": "港区",
    "area": "六本木", "address": "六本木ヒルズ森タワー53階",  # 番地は公式ページで未確認
    "official_url": "https://www.mori.art.museum/jp/", "base_url": "https://www.mori.art.museum",
    "list_url": "https://www.mori.art.museum/jp/exhibitions/index.html",
    "kind": "私立", "order": 60, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 1,
    "source_note": "開催中・開催予定の展覧会ページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
PAST = "https://www.mori.art.museum/jp/exhibitions/past/index.html"
FIXTURE_MAP = {LIST: "mori-list.html", PAST: "mori-past.html",
               "https://www.mori.art.museum/jp/exhibitions/marikomori/index.html": "mori-marikomori.html"}


def _id(url: str) -> str:
    parts = [p for p in urllib.parse.urlsplit(url).path.split("/") if p and p != "index.html"]
    return re.sub(r"[^A-Za-z0-9._-]", "-", parts[-1]) if parts else "x"


def parse_list(html: str, base: str, today=None, with_dates_only: bool = False) -> list[mc.Entry]:
    out, seen = [], set()
    for b in re.split(r'<div class="module-gridItem', html)[1:]:
        if not re.match(r"\d+\s+category-mam\b", b):
            continue
        h = re.search(r'<a href="([^"]+)"', b)
        if not h:
            continue
        url = mc.absolute(base, h.group(1))
        if not url.startswith("https://www.mori.art.museum/jp/exhibitions/"):
            continue
        if not url.endswith("/") and not url.endswith(".html"):
            url += "/"
        url = url if url.endswith("index.html") else url.rstrip("/") + "/index.html"
        eid = _id(url)
        if eid in seen:
            continue
        t = re.search(r'class="(?:exhibitions-title|thumbnailList-title)">(.*?)</h2>', b, re.S)
        d = re.search(r'class="exhibitions-date">(.*?)</p>', b, re.S)
        cat = re.search(r'class="category-name[^"]*">(.*?)</p>', b, re.S)
        if not t:
            continue
        ptext = mc.html_text(d.group(1)) if d else None
        if with_dates_only and not ptext:
            continue
        seen.add(eid)
        out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(t.group(1)), period_text=ptext,
                            category=mc.clean_title(cat.group(1)) if cat else "企画展",
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today, backfill=False):
    entries = parse_list(get(LIST), LIST, today)
    if not entries:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    if backfill:
        ids = {e.id for e in entries}
        entries += [e for e in parse_list(get(PAST), PAST, today, with_dates_only=True) if e.id not in ids]
    return mc.ListResult(entries)
