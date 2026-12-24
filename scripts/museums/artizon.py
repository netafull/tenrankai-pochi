"""アーティゾン美術館(京橋。旧ブリヂストン美術館)。

一覧: 年間スケジュール /exhibition/schedule。1リクエスト。会期の見出しの下に、同じ会期の展覧会(6F・5F・4F)が
個別ページ /exhibition/detail/<番号> へのリンクつきで並ぶ。同時開催の展覧会は会期が同じなので、見出しの会期を各展覧会に付ける。
個別: 展覧会名(og:title)・会場(展示室)・休館日・開館時間。開催中・開催予定だけ取り、展覧会名は個別ページのものを使う
(スケジュールでは副題と区分が混ざるため)。
過去分(--backfill): /exhibition/schedule?year=<年>(2020年〜)。ID: 「d<番号>」。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "artizon", "name": "アーティゾン美術館", "short": "アーティゾン美術館", "pref": "東京都", "city": "中央区",
    "area": "京橋", "address": "東京都中央区京橋1-7-2",
    "official_url": "https://www.artizon.museum/", "base_url": "https://www.artizon.museum",
    "list_url": "https://www.artizon.museum/exhibition/schedule",
    "kind": "私立", "order": 85, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 1,
    "detail_title_wins": True,
    "source_note": "年間スケジュールページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
BACKFILL_FROM = 2020
FIXTURE_MAP = {LIST: "artizon-schedule.html",
               "https://www.artizon.museum/exhibition/detail/608": "artizon-608.html"}
BLOCK_RE = re.compile(r'<h3 class="eventBlock__TitleH3">(.*?)</h3>(.*?)(?=<h3 class="eventBlock__TitleH3">|</section>)', re.S)


def parse_schedule(html: str, today=None) -> list[mc.Entry]:
    out, seen = [], set()
    for head, body in BLOCK_RE.findall(html):
        ptext = mc.html_text(head)
        if not mc.periods.parse_period(ptext, today=today):
            continue
        for href, inner in re.findall(r'<a\b[^>]*href="(/exhibition/detail/(?:\d+))"[^>]*>(.*?)</a>', body, re.S):
            eid = "d" + href.rsplit("/", 1)[-1]
            if eid in seen:
                continue
            seen.add(eid)
            title = re.sub(r"\s+", " ", " ".join(mc.html_to_lines(inner))).strip()
            out.append(mc.Entry(id=eid, url=mc.absolute(LIST, href), title=title, period_text=ptext,
                                need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today, backfill=False):
    entries = parse_schedule(get(LIST), today)
    if not entries:
        raise ValueError("スケジュールに展覧会がありません(書式が変わった可能性)")
    if backfill:
        ids = {e.id for e in entries}
        for y in range(today.year, BACKFILL_FROM - 1, -1):
            for e in parse_schedule(get(f"{LIST}?year={y}"), today):
                if e.id not in ids:
                    ids.add(e.id)
                    entries.append(e)
    return mc.ListResult(entries)


def parse_detail(html, entry=None, today=None):
    facts = mc.overview_facts(mc.html_to_lines(html))
    t = mc.og_title(html) or mc.page_title(html)
    facts["title"] = t.split(" | ")[0].strip() if t else None
    return facts
