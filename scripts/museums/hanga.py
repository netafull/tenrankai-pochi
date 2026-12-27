"""町田市立国際版画美術館。

一覧: 年間スケジュール /exhibition/schedule(今年度。展覧会名・会期・区分)と、前年度の過去の展覧会 /exhibition/past/<年度>。
2リクエスト。前年度も毎日読む(今年度だけだと年度の切り替えで件数が大きく減り、件数の急減の歯止めに当たるため)。
  前年度のページがまだ無い(404)ときは今年度だけで続ける。
  スケジュールのページには、HTMLコメントの中に古い年度(2017年度)の項目が残っている。コメントは先に捨てる。
  会期は「2026年11月27日（金）〜2月23日（火）」の形(終了の年は省略。英語の曜日の年もある)。
個別: /exhibition/schedule/<年度>-<番号>(過去は /exhibition/past/<年度>-<番号>)の「展覧会情報」の表。
  休館日・開館時間・会場・観覧料。開催中・開催予定だけ取る。
過去分(--backfill): /exhibition/past/<年度>(2010年度〜)。
ID: 公式の展覧会番号「e<番号>」(年度をまたぐ展覧会は両方の年度に載り、URLの年度が違うため番号だけにする)。
"""
import re

import museum_common as mc
from fetch import NotFoundError

MUSEUM = {
    "slug": "hanga", "name": "町田市立国際版画美術館", "short": "町田市立国際版画美術館", "pref": "東京都", "city": "町田市",
    "area": "町田", "address": "東京都町田市原町田4-28-1",
    "official_url": "https://hanga-museum.jp/", "base_url": "https://hanga-museum.jp",
    "list_url": "https://hanga-museum.jp/exhibition/schedule",
    "kind": "公立", "order": 145, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 4,
    "source_note": "年間スケジュール・年度別の過去の展覧会と各展覧会ページ",
}
LIST = MUSEUM["list_url"]
PAST = "https://hanga-museum.jp/exhibition/past/{y}"
BACKFILL_FROM = 2010
FIXTURE_MAP = {LIST: "hanga-schedule.html", PAST.format(y=2025): "hanga-past-2025.html",
               PAST.format(y=2010): "hanga-past-2010.html",
               "https://hanga-museum.jp/exhibition/schedule/2026-638": "hanga-638.html"}
LI_RE = re.compile(r'<li class="clearfix">(.*?)</li>', re.S)
HREF_RE = re.compile(r'<a href="(/exhibition/(?:schedule|past)/(\d{4})-(\d+))" class="text">(.*?)</a>', re.S)


def parse_list(html: str, today=None) -> list[mc.Entry]:
    html = re.sub(r"<!--.*?-->", "", html or "", flags=re.S)
    out = []
    for li in LI_RE.findall(html):
        a = HREF_RE.search(li)
        if not a:
            continue
        inner = a.group(4)
        t = re.search(r'<div class="title">(.*?)</div>', inner, re.S)
        d = re.search(r'<div class="date">(.*?)</div>', inner, re.S)
        if not (t and d):
            continue
        cats = [mc.clean_title(c) for c in re.findall(r'<div class="icon(?!Free)[A-Za-z]*_s">(.*?)</div>', inner, re.S)]
        ptext = mc.html_text(d.group(1))
        out.append(mc.Entry(id=f"e{a.group(3)}", url=mc.absolute(LIST, a.group(1)), title=mc.clean_title(t.group(1)),
                            period_text=ptext, category=cats[0] if cats else None, ref_year=int(a.group(2)),
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def _fiscal_year(today) -> int:
    return today.year if today.month >= 4 else today.year - 1


def list_entries(get, today, known=None, backfill=False):
    entries = parse_list(get(LIST), today)
    if not entries:
        raise ValueError("年間スケジュールに展覧会がありません(書式が変わった可能性)")
    fy = _fiscal_year(today)
    years = range(fy - 1, BACKFILL_FROM - 1, -1) if backfill else [fy - 1]
    ids = {e.id for e in entries}
    notes = []
    for y in years:
        try:
            past = parse_list(get(PAST.format(y=y)), today)
        except NotFoundError as ex:   # まだ無い年度・消えた年度
            notes.append(f"{y}年度の過去ページが取れませんでした: {ex}")
            continue
        for e in past:
            if e.id not in ids:   # 今年度のスケジュールにもある展覧会は、スケジュールの方を使う
                ids.add(e.id)
                entries.append(e)
    return mc.ListResult(entries, notes=notes)


def parse_detail(html, entry=None, today=None):
    facts = mc.overview_facts(mc.html_to_lines(html))
    facts["title"] = None   # 一覧の展覧会名を使う
    return facts

