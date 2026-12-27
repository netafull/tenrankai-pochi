"""三井記念美術館(日本橋)。

一覧: 展覧会スケジュール /exhibition/schedule.html(今年度と来年度。区分・展覧会名・副題・会期)と、
過去の展覧会一覧 /exhibition/list.html(2005年度の開館から全件。会期つき)。2リクエスト。
  過去一覧も毎日読む(スケジュールだけだと年度の切り替えで件数が大きく減り、件数の急減の歯止めに当たるため)。
  スケジュールの各展覧会の説明文(p)と英語の題(div.en-title)は読まない。
ID: 展覧会ごとの個別ページが無いため「s<開始日 YYYYMMDD>」(開幕日は1日に1つ)。
  公式URLは、開催中・次回の展覧会ならその案内ページ(/exhibition/index.html・next.html。スケジュールの「詳しく見る」の行き先)、
  それ以外はスケジュールか過去一覧のページ。
個別: 開催中・次回の案内ページの開催概要(休館日・開館時間・入館料)。案内ページは展覧会が替わると中身が替わるので、
  ページの会期の開始日が一覧と同じときだけ使う(違えば読み取り失敗として飛ばし、翌日以降にやり直す)。
過去分: 過去一覧に全件あるので --backfill でも追加の取得は無い。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "mitsui", "name": "三井記念美術館", "short": "三井記念美術館", "pref": "東京都", "city": "中央区",
    "area": "日本橋", "address": "東京都中央区日本橋室町2-1-1 三井本館7階",
    "official_url": "https://www.mitsui-museum.jp/", "base_url": "https://www.mitsui-museum.jp",
    "list_url": "https://www.mitsui-museum.jp/exhibition/schedule.html",
    "kind": "私立", "order": 155, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 50,
    "source_note": "展覧会スケジュール・過去の展覧会一覧と開催中・次回の展覧会ページ",
}
LIST = MUSEUM["list_url"]
PAST = "https://www.mitsui-museum.jp/exhibition/list.html"
FIXTURE_MAP = {LIST: "mitsui-schedule.html", PAST: "mitsui-list.html",
               "https://www.mitsui-museum.jp/exhibition/index.html": "mitsui-index.html"}


def _eid(ptext: str, today) -> str | None:
    per = mc.periods.parse_period(ptext, today=today)
    return "s" + per["start"].replace("-", "") if per else None


def _title_of(h5: str) -> tuple[str, str | None]:
    """h5 の中身から (展覧会名, 区分)。区分は span.sp-exhibition / span.sp-title / span.exhibition-type。"""
    s = re.sub(r"<(rt|rp)\b[^>]*>.*?</\1>", "", h5 or "", flags=re.S | re.I)
    cat = re.search(r'<span class="(?:sp-exhibition|sp-title|exhibition-type)">(.*?)</span>', s, re.S)
    category = mc.clean_title(cat.group(1)) if cat else None
    if cat:
        s = s.replace(cat.group(0), "")
    return mc.clean_title(s), category or None


def parse_schedule(html: str, today=None) -> list[mc.Entry]:
    out = []
    for blk in re.split(r'<div class="exhibition-title">', html or "")[1:]:
        blk = re.split(r'<div class="en-title"', blk)[0]   # 英語の題と会期は読まない
        h5 = re.search(r"<h5>(.*?)</h5>", blk, re.S)
        d = re.search(r'<p class="period">(.*?)</p>', blk, re.S)
        if not (h5 and d):
            continue
        ptext = mc.html_text(d.group(1))
        eid = _eid(ptext, today)
        if not eid:
            continue
        title, category = _title_of(h5.group(1))
        out.append(mc.Entry(id=eid, url=LIST, title=title, period_text=ptext, category=category, need_detail=False))
    # 「詳しく見る」(開催中・次回の案内ページ)は en-title の後ろにあるので、ブロックごとに別に拾う
    links = []
    for blk in re.split(r'<div class="exhibition-title">', html or "")[1:]:
        d = re.search(r'<p class="period">(.*?)</p>', blk, re.S)
        a = re.search(r'<p class="btn"><a href="(index\.html|next\.html)"', blk)
        if d and a:
            links.append((_eid(mc.html_text(d.group(1)), today), mc.absolute(LIST, a.group(1))))
    for eid, url in links:
        for e in out:
            if e.id == eid:
                e.url, e.need_detail = url, not mc.ended_by_text(e.period_text, today)
    return out


def parse_past(html: str, today=None) -> list[mc.Entry]:
    out = []
    for fig in re.findall(r"<figcaption>(.*?)</figcaption>", html or "", re.S):
        h5 = re.search(r'<h5 class="exhibition-title">(.*?)</h5>', fig, re.S)
        d = re.search(r'<p class="period">(.*?)</p>', fig, re.S)
        if not (h5 and d):
            continue
        lines = mc.html_to_lines(d.group(1))
        # 「[第1部]2020年7月1日(水)～7月29日(水)」「[第2部]…」のように部ごとに会期が並ぶ形は、ラベルつき会期として読む
        ptext, extra = (lines[0], "\n".join(lines[1:])) if lines else ("", "")
        eid = _eid(ptext, today) or _eid(" ".join(lines), today)
        if not eid:
            continue
        title, category = _title_of(h5.group(1))
        out.append(mc.Entry(id=eid, url=PAST, title=title, period_text=ptext, period_extra=extra, category=category,
                            need_detail=False))
    return out


def list_entries(get, today, known=None):
    entries = parse_schedule(get(LIST), today)
    if not entries:
        raise ValueError("展覧会スケジュールに展覧会がありません(書式が変わった可能性)")
    ids = {e.id for e in entries}
    for e in parse_past(get(PAST), today):
        if e.id not in ids:   # スケジュールにもある展覧会は、スケジュールの方を使う
            ids.add(e.id)
            entries.append(e)
    return mc.ListResult(entries)


def parse_detail(html, entry=None, today=None):
    lines = mc.html_to_lines(html)
    facts = mc.overview_facts(lines)
    per = mc.periods.parse_period(facts.get("period_text") or "", today=today)
    want = entry.id[1:] if entry is not None else None
    if want and (not per or per["start"].replace("-", "") != want):
        raise ValueError("案内ページの会期が一覧の展覧会と違います(展覧会が替わった可能性)")
    facts["title"] = None   # 一覧の展覧会名を使う
    facts["venue"] = None
    return facts
