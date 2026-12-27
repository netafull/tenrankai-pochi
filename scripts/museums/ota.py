"""太田記念美術館(原宿)。

一覧: 年間スケジュール /schedule/(今年度。展覧会名・会期・前期／後期・入場料)と、過去の展覧会 /exhibition/archive
(年度別ページへのリンク集)から前年度のページ。3リクエスト。
  前年度も毎日読む(今年度だけだと年度の切り替えで件数が大きく減り、件数の急減の歯止めに当たるため)。
  年度別ページの書き方は3通り:
  ・2022年度以降: スケジュールと同じブロック(h3 の展覧会名・会期の段落・前期／後期の段落・入場料の段落)。説明文の段落は読まない。
  ・2008〜2021年度: ul#exhibitionSchedule の li(区分のアイコン・div.title・div.date・前期／後期)。
  ・2007年度以前(/exhibition/before2007): 年ごとの li(展覧会名＋p.caption の会期)。個別ページは無い。
ID: 個別ページのURLの末尾(例 anatanoshiranai、2015_hirosige_kiyochika)。個別ページの無い2007年度以前は「o<開始日 YYYYMMDD>」。
個別: 開催中・開催予定だけ、ページ冒頭の会期の下の行(休館の案内・「開館時間：」・「入場料：」)を読む。
過去分(--backfill): 過去の展覧会のリンク集にある年度別ページすべて(2008〜前年度と2007年度以前)。
"""
import hashlib
import re
import urllib.parse

import museum_common as mc
from fetch import NotFoundError

MUSEUM = {
    "slug": "ota", "name": "太田記念美術館", "short": "太田記念美術館", "pref": "東京都", "city": "渋谷区",
    "area": "原宿・表参道", "address": "東京都渋谷区神宮前1-10-10",
    "official_url": "https://www.ukiyoe-ota-muse.jp/", "base_url": "https://www.ukiyoe-ota-muse.jp",
    "list_url": "https://www.ukiyoe-ota-muse.jp/schedule/",
    "kind": "私立", "order": 160, "max_requests_per_run": 6, "detail_per_run": 2, "min_entries": 6,
    "source_note": "年間スケジュール・年度別の過去の展覧会と各展覧会ページ",
}
LIST = MUSEUM["list_url"]
ARCHIVE = "https://www.ukiyoe-ota-muse.jp/exhibition202006/archive/"
BASE = MUSEUM["base_url"]
FIXTURE_MAP = {LIST: "ota-schedule.html", ARCHIVE: "ota-archive.html",
               "https://www.ukiyoe-ota-muse.jp/2025index/": "ota-2025.html",
               "https://www.ukiyoe-ota-muse.jp/exhibition/2015index": "ota-2015.html",
               "https://www.ukiyoe-ota-muse.jp/exhibition/before2007": "ota-before2007.html",
               "https://www.ukiyoe-ota-muse.jp/anatanoshiranai/": "ota-anatanoshiranai.html"}
YEAR_RE = re.compile(r'<h4><a href="([^"]+)">(\d{4})年度</a></h4>')
BEFORE_RE = re.compile(r'<h4><a href="([^"]+)">\d{4}年度以前の展覧会</a></h4>')


def _id_from_url(url: str) -> str:
    """URL の最後の部分。日本語（%エンコード）の slug はハッシュにして ID の形をそろえる。"""
    last = urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    last = re.sub(r"\.(html?|php)$", "", last)
    if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", last):
        return mc.slug_from_url(url)
    return "u" + hashlib.sha1(last.lower().encode()).hexdigest()[:10]


def _is_fee(text: str) -> bool:
    return bool(re.search(r"\d\s*円|無料", text)) and len(text) <= 120


def parse_blocks(html: str, today=None) -> list[mc.Entry]:
    """2022年度以降の書き方(WordPress のブロック)。"""
    out = []
    for col in re.split(r'<div class="wp-block-columns\b', html or "")[1:]:
        h3 = re.search(r"<h3[^>]*><a href=\"([^\"]+)\">(.*?)</a></h3>", col, re.S)
        if not h3:
            continue
        paras = [mc.html_text(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", col, re.S)]
        ptext = next((p for p in paras if mc.periods.parse_range(p, today=today)), None)
        if not ptext:
            continue
        # 前期・後期は1つの段落に<br>で並ぶので、行に分けてから読む
        plines = [ln for p in re.findall(r"<p\b[^>]*>(.*?)</p>", col, re.S) for ln in mc.html_to_lines(p)]
        extra = "\n".join(ln for ln in plines if re.match(r"(前期|中期|後期|第)", ln))
        fee = next((p for p in paras if _is_fee(p) and p != ptext), None)
        url = mc.absolute(LIST, h3.group(1))
        out.append(mc.Entry(id=_id_from_url(url), url=url, title=mc.clean_title(h3.group(2)), period_text=ptext,
                            period_extra=extra, facts={"fee": fee}, need_detail=not mc.ended_by_text(ptext, today)))
    return out


def parse_old_list(html: str, today=None) -> list[mc.Entry]:
    """2008〜2021年度の書き方(ul#exhibitionSchedule)。"""
    out = []
    for li in re.findall(r'<li class="clearfix">(.*?)</li>', html or "", re.S):
        t = re.search(r'<div class="title"><a href="([^"]+)">(.*?)</a></div>', li, re.S)
        d = re.search(r'<div class="date">(.*?)</div>', li, re.S)
        if not (t and d):
            continue
        cat = re.search(r'<div class="icon[A-Za-z]*_s">(.*?)</div>', li, re.S)
        extra = "\n".join(mc.html_to_lines(li.split(d.group(0), 1)[1]))
        url = mc.absolute(BASE + "/", t.group(1))
        ptext = mc.html_text(d.group(1))
        out.append(mc.Entry(id=_id_from_url(url), url=url, title=mc.clean_title(t.group(2)), period_text=ptext,
                            period_extra=extra, category=mc.clean_title(cat.group(1)) if cat else None,
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def parse_before2007(html: str, page_url: str, today=None) -> list[mc.Entry]:
    out = []
    for li in re.findall(r"<li>(.*?)</li>", html or "", re.S):
        cap = re.search(r'<p class="caption">(.*?)</p>', li, re.S)
        if not cap:
            continue
        title = mc.clean_title(li.split(cap.group(0))[0])
        text = mc.html_text(cap.group(1))
        # 「前期2007年11月1日（木）～11月25日（日）　後期…」はラベルつき会期として読む
        text = re.sub(r"(前期|中期|後期)(?=\s*\d)", r"\n\1：", text).strip()
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        per = mc.periods.build_periods(lines[0], "\n".join(lines[1:]), today=today) if lines else None
        if not (title and per):
            continue
        eid = "o" + per["start"].replace("-", "")
        n = 2
        while any(x.id == eid for x in out):   # 同じ日に始まる展覧会が2つ(重複IDで止まらないように)
            eid = "o" + per["start"].replace("-", "") + f"-{n}"
            n += 1
        out.append(mc.Entry(id=eid, url=page_url, title=title, period_text=lines[0],
                            period_extra="\n".join(lines[1:]), need_detail=False))
    return out


def parse_index(html: str, page_url: str, today=None) -> list[mc.Entry]:
    if 'id="exhibitionSchedule"' in (html or ""):
        return parse_old_list(html, today)
    if 'class="caption"' in (html or "") and "wp-block-columns" not in (html or ""):
        return parse_before2007(html, page_url, today)
    return parse_blocks(html, today)


def year_pages(html: str) -> tuple[dict[int, str], str | None]:
    years = {int(y): mc.absolute(ARCHIVE, u) for u, y in YEAR_RE.findall(html or "")}
    before = BEFORE_RE.search(html or "")
    return years, (mc.absolute(ARCHIVE, before.group(1)) if before else None)


def _fiscal_year(today) -> int:
    return today.year if today.month >= 4 else today.year - 1


def list_entries(get, today, known=None, backfill=False):
    entries = parse_blocks(get(LIST), today)
    if not entries:
        raise ValueError("年間スケジュールに展覧会がありません(書式が変わった可能性)")
    years, before = year_pages(get(ARCHIVE))
    if not years:
        raise ValueError("過去の展覧会のページに年度のリンクがありません(書式が変わった可能性)")
    fy = _fiscal_year(today)
    if backfill:
        pages = [years[y] for y in sorted(years, reverse=True)] + ([before] if before else [])
    else:
        pages = [years[fy - 1]] if fy - 1 in years else []
    ids = {e.id for e in entries}
    notes = []
    for url in pages:
        try:
            got = parse_index(get(url), url, today)
        except NotFoundError as ex:
            notes.append(f"年度別ページが取れませんでした: {ex}")
            continue
        for e in got:
            if e.id not in ids:   # スケジュールにもある展覧会は、スケジュールの方を使う
                ids.add(e.id)
                entries.append(e)
    return mc.ListResult(entries, notes=notes)


def parse_detail(html, entry=None, today=None):
    """ページ冒頭の会期の行の下(展覧会名・会期・休館の案内・開館時間・入場料)だけを読む。"""
    lines = mc.html_to_lines(html)
    start = None
    for i, ln in enumerate(lines[:200]):
        if mc.periods.parse_range(ln, today=today):
            start = i
            break
    facts = {"title": None, "venue": None, "closed": None, "hours": None,
             "fee": (entry.facts or {}).get("fee") if entry else None}
    if start is None:
        raise ValueError("会期の行が見つかりません")
    closed = []
    for ln in lines[start + 1:start + 8]:
        m = re.match(r"(開館時間|入場料|入館料)\s*[:：]\s*(.+)$", ln)
        if m:
            if m.group(1) == "開館時間":
                facts["hours"] = mc.clip([m.group(2)], mc.TEXT_LIMIT["hours"])
            else:
                facts["fee"] = mc.clip([m.group(2)], mc.TEXT_LIMIT["fee"])
            continue
        if "休館" in ln and len(ln) <= 120:
            closed.append(ln.lstrip("※＊* "))
    facts["closed"] = mc.clip(closed[:2], mc.TEXT_LIMIT["closed"])
    return facts
