"""横須賀美術館(観音崎)。本館の企画展・所蔵品展と、別館の谷内六郎館。

一覧: 展覧会(開催中・予告) /exhibition/index.html と、展覧会アーカイブの今年度・前年度 /exhibition/archive/<年度>/index.html。
3リクエスト。前年度も毎日読む(今年度だけだと年度の切り替えで件数が大きく減り、件数の急減の歯止めに当たるため)。
  開催中・予告のページ(a.Exhibitionblock__box)には、区分(企画展・所蔵品展・谷内六郎館)・展覧会名(h4。<br> は空白に)・会期・
  休館日の行が載る。アーカイブ(a.archive__list-exhibition)には区分・展覧会名・会期が載る。
  年間スケジュール /exhibition/schedule_reading.html は説明文と開催概要が1つの文書に混ざった形なので読まない。
  画像のキャプション(p.Infobox__caption)は読まない。
ID: 個別ページのファイル名(例 20261114-1008。開始日と館の番号)。
会場: 区分が「谷内六郎館」なら会場は「谷内六郎館」。それ以外は個別ページの会場欄があればそれ(無ければ空)。
個別: 開催中・予告だけ、基本情報の休館日・開館時間・観覧料を読む。
過去分(--backfill): アーカイブの2000年度〜前々年度。
規約: サイトポリシーの「リンクについて」に、営業や勧誘を目的とするなど当サイトの趣旨にそぐわないリンクは解消を求める場合がある、
という文言がある(広告を載せる当サイトが当たるかは所有者の判断。2026-12-27 の実装報告に記載)。
"""
import re

import museum_common as mc
from fetch import NotFoundError

MUSEUM = {
    "slug": "yokosuka", "name": "横須賀美術館", "short": "横須賀美術館", "pref": "神奈川県", "city": "横須賀市",
    "area": "観音崎", "address": "神奈川県横須賀市鴨居4-1",
    "official_url": "https://www.yokosuka-moa.jp/", "base_url": "https://www.yokosuka-moa.jp",
    "list_url": "https://www.yokosuka-moa.jp/exhibition/index.html",
    "kind": "公立", "order": 185, "max_requests_per_run": 6, "detail_per_run": 2, "min_entries": 6,
    "source_note": "展覧会（開催中・予告）・展覧会アーカイブと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
ARCHIVE = "https://www.yokosuka-moa.jp/exhibition/archive/{y}/index.html"
BACKFILL_FROM = 2000
PAGE_RE = re.compile(r"^/archive/exhibition/\d{4}/([0-9]{8}-[0-9]+)\.html$")
FIXTURE_MAP = {LIST: "yokosuka-current.html", ARCHIVE.format(y=2025): "yokosuka-2025.html",
               ARCHIVE.format(y=2010): "yokosuka-2010.html",
               "https://www.yokosuka-moa.jp/archive/exhibition/2026/20261114-1008.html": "yokosuka-migishi.html"}


def _tag(s: str) -> str | None:
    m = re.search(r'<div class="tag">(.*?)</div>', s, re.S)
    return mc.clean_title(m.group(1)) if m else None


def _entry(href: str, title_html: str, ptext: str, category: str | None, closed: str | None, today) -> mc.Entry | None:
    m = PAGE_RE.match(href)
    if not (m and ptext and mc.periods.parse_range(ptext, today=today)):
        return None
    facts = {"closed": closed, "venue": "谷内六郎館" if category == "谷内六郎館" else None}
    return mc.Entry(id=m.group(1), url=mc.absolute(LIST, href), title=mc.clean_title(title_html), period_text=ptext,
                    category=category, facts=facts, need_detail=not mc.ended_by_text(ptext, today))


def parse_current(html: str, today=None) -> list[mc.Entry]:
    out = []
    for href, box in re.findall(r'<a href="([^"]+)" class="Exhibitionblock__box[^"]*">(.*?)</a>', html or "", re.S):
        h4 = re.search(r'<h4 class="Infobox__title">(.*?)</h4>', box, re.S)
        date = re.search(r'<div class="Infobox__date">(.*?)</div>', box, re.S)
        if not (h4 and date):
            continue
        ps = [mc.html_text(p) for p in re.findall(r"<p>(.*?)</p>", date.group(1), re.S)]
        ptext = next((p for p in ps if mc.periods.parse_range(p, today=today)), None)
        closed = next((re.sub(r"^休館日\s*[:：]\s*", "", p) for p in ps if p.startswith("休館日")), None)
        e = _entry(href, h4.group(1), ptext, _tag(box), closed, today)
        if e and all(x.id != e.id for x in out):
            out.append(e)
    return out


def parse_archive(html: str, today=None) -> list[mc.Entry]:
    out = []
    for href, box in re.findall(r'<a href="([^"]+)" class="archive__list-exhibition">(.*?)</a>', html or "", re.S):
        txt = re.search(r'<div class="txt">(.*?)</div>', box, re.S)
        if not txt:
            continue
        h4 = re.search(r"<h4>(.*?)</h4>", txt.group(1), re.S)
        p = re.search(r"<p>(.*?)</p>", txt.group(1), re.S)
        e = _entry(href, h4.group(1) if h4 else "", mc.html_text(p.group(1)) if p else "", _tag(box), None, today)
        if e and all(x.id != e.id for x in out):
            out.append(e)
    return out


def _fiscal_year(today) -> int:
    return today.year if today.month >= 4 else today.year - 1


def list_entries(get, today, known=None, backfill=False):
    entries = parse_current(get(LIST), today)
    fy = _fiscal_year(today)
    years = range(fy, BACKFILL_FROM - 1, -1) if backfill else [fy, fy - 1]
    ids = {e.id for e in entries}
    notes = []
    for y in years:
        try:
            got = parse_archive(get(ARCHIVE.format(y=y)), today)
        except NotFoundError as ex:   # 年度の切り替え直後で、今年度のアーカイブがまだ無いとき
            notes.append(f"{y}年度のアーカイブが取れませんでした: {ex}")
            continue
        for e in got:
            if e.id not in ids:   # 開催中・予告にもある展覧会は、そちらを使う(休館日がある)
                ids.add(e.id)
                entries.append(e)
    if not entries:
        raise ValueError("展覧会の一覧が空です(書式が変わった可能性)")
    return mc.ListResult(entries, notes=notes)


def parse_detail(html, entry=None, today=None):
    lines = mc.html_to_lines(html)
    facts = mc.overview_facts(lines)
    if entry is not None and entry.category == "谷内六郎館":
        facts["venue"] = "谷内六郎館"
    if not facts.get("closed") and entry is not None:
        facts["closed"] = (entry.facts or {}).get("closed")
    facts["title"] = None   # 一覧の展覧会名を使う
    return facts
