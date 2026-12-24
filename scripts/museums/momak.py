"""京都国立近代美術館。

一覧: 展覧会ページ /Japanese/exhibitionArchive/ の「開催中」「これからの展覧会」。1リクエスト。
展覧会名と会期(「2026.10.24 sat. - 01.17 sun.」の形。終了の年は省略)と個別ページ(?p=<番号>)へのリンク。
個別: 開催中・開催予定だけ、休館日・開館時間・観覧料を読む。
過去分(--backfill): 年度別の「これまでの展覧会」/Japanese/exhibitionArchive/<年度>/(2015〜今年度)。
  過去分は公式の展覧会番号(/Japanese/event/<番号>)を ID にする(「e<番号>」)。開催中・予定の ID は「p<番号>」。
  同じ展覧会が両方に入らないよう、backfill では記録済みと同じ展覧会名のものは入れない。
"""
import re
import urllib.parse

import museum_common as mc

MUSEUM = {
    "slug": "momak", "name": "京都国立近代美術館", "short": "京都国立近代美術館", "pref": "京都府", "city": "京都市左京区",
    "area": "岡崎", "address": "京都府京都市左京区岡崎円勝寺町",  # 番地は公式ページで未確認
    "official_url": "https://www.momak.go.jp/Japanese/", "base_url": "https://www.momak.go.jp",
    "list_url": "https://www.momak.go.jp/Japanese/exhibitionArchive/",
    "kind": "国立", "order": 110, "max_requests_per_run": 4, "detail_per_run": 2, "min_entries": 1,
    "source_note": "展覧会ページ・年度別の過去の展覧会ページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
ARCHIVE = "https://www.momak.go.jp/Japanese/exhibitionArchive/{y}/"
BACKFILL_FROM = 2015
FIXTURE_MAP = {LIST: "momak-list.html", ARCHIVE.format(y=2025): "momak-2025.html",
               ARCHIVE.format(y=2026): "momak-2026.html"}


def parse_current(html: str, today=None) -> list[mc.Entry]:
    out = []
    for s in re.findall(r'<section class="layout[^"]*">(.*?)</section>', html, re.S):
        t = re.search(r"<h3>(.*?)</h3>", s, re.S)
        em = re.search(r"<em>(.*?)</em>", s, re.S)
        h = re.search(r'href="(https://www\.momak\.go\.jp/Japanese/\?p=(\d+))"', s)
        if not (t and em and h):
            continue
        ptext = mc.html_text(em.group(1))
        out.append(mc.Entry(id=f"p{h.group(2)}", url=h.group(1), title=mc.clean_title(t.group(1)), period_text=ptext,
                            category="企画展", need_detail=not mc.ended_by_text(ptext, today)))
    return out


def parse_archive(html: str, year: int) -> list[mc.Entry]:
    out = []
    content = html.split('<div class="content">', 1)[1] if '<div class="content">' in html else ""
    for s in re.findall(r"<section>(.*?)</section>", content, re.S):
        h = re.search(r'href="(https://www\.momak\.go\.jp/Japanese/event/(\d+))"', s)
        name = re.search(r'class="name">(.*?)</span>\s*<span class="date"', s, re.S)
        d = re.search(r'class="date">(.*?)</span>', s, re.S)
        if not (h and name and d):
            continue
        # 年度のページ(4月始まり)。年の無い開始日は年度で補う(1〜3月始まりは翌年)
        ptext = mc.html_text(d.group(1))
        ref = year
        m = re.match(r"\s*(\d{1,2})\s*月", mc.nfkc(ptext))
        if m and int(m.group(1)) < 4:
            ref = year + 1
        out.append(mc.Entry(id=f"e{h.group(2)}", url=h.group(1), title=mc.clean_title(name.group(1)),
                            period_text=ptext, category="企画展", ref_year=ref, need_detail=False))
    return out


def list_entries(get, today, known=None, backfill=False):
    entries = parse_current(get(LIST), today)
    if not entries:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    if backfill:
        titles = {mc.nfkc(e.title) for e in entries} | {mc.nfkc(r.get("title", "")) for r in (known or {}).values()}
        ids = {e.id for e in entries}
        fy = today.year if today.month >= 4 else today.year - 1
        for y in range(fy, BACKFILL_FROM - 1, -1):
            for e in parse_archive(get(ARCHIVE.format(y=y)), y):
                if e.id not in ids and mc.nfkc(e.title) not in titles:
                    ids.add(e.id)
                    entries.append(e)
    return mc.ListResult(entries)
