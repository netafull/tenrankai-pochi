"""神奈川県立近代美術館(葉山館・鎌倉別館)。

1つの館として収録し、展覧会ごとに会場(葉山館・鎌倉別館)を振り分ける。会場は一覧の会場名(span.museum-name)を使い、
所在地は会場ごとに MUSEUM["venue_addresses"] から出す(サイト側の facts_rows)。
一覧: 展覧会 /exhibition/(開催中・これから)と、年度別の過去の展覧会 /exhibition/?term=<年度>(今年度と前年度)。3リクエスト。
  過去の年度も毎日読む(開催中・これからだけだと件数が少なく、年度の切り替えで件数の急減の歯止めに当たるため)。
  一覧に会場・区分(企画展・コレクション展)・会期(「2026年10月17日 – 2027年1月31日」)・展覧会名・副題が載る。
  展覧会名はルビ(<rt>)を捨てて読む。副題(p.content)は展覧会名のあとに続ける。
  ・個別ページのある展覧会: ID は URL の末尾(例 2026-matsumoto-yoko)。
  ・個別ページの無い展覧会(予告・一部のコレクション展): ID を「x-<会場 h/a>-<開始日 YYYYMMDD>-<区分 k/c/o>」とし、
    公式URLは一覧ページ。同じ会場・開始日・区分の個別ページが出てきたら、こちらの記録は消して置き換える(drop_ids)。
個別: 開催中・開催予定だけ、休館日・開館時間(公式の見出しは「開催時間」)・観覧料を読む。
過去分(--backfill): ?term=2021〜(WordPress になってからの年度)。それより前(2020年度以前)の静的ページは未対応。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "kanagawamoma", "name": "神奈川県立近代美術館", "short": "神奈川県立近代美術館", "pref": "神奈川県",
    "city": "三浦郡葉山町・鎌倉市", "area": "葉山・鎌倉", "address": None,
    "venue_addresses": {"葉山館": "神奈川県三浦郡葉山町一色2208-1", "鎌倉別館": "神奈川県鎌倉市雪ノ下2-8-1"},
    "official_url": "https://www.moma.pref.kanagawa.jp/", "base_url": "https://www.moma.pref.kanagawa.jp",
    "list_url": "https://www.moma.pref.kanagawa.jp/exhibition/",
    "kind": "公立", "order": 150, "max_requests_per_run": 6, "detail_per_run": 2, "min_entries": 8,
    "source_note": "展覧会ページ・年度別の過去の展覧会ページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
TERM = "https://www.moma.pref.kanagawa.jp/exhibition/?term={y}"
BACKFILL_FROM = 2021
VENUES = {"hayama": ("葉山館", "h"), "kamakura": ("鎌倉別館", "a")}
CATS = {"企画展": "k", "コレクション展": "c"}
FIXTURE_MAP = {LIST: "kanagawamoma-list.html", TERM.format(y=2025): "kanagawamoma-2025.html",
               TERM.format(y=2026): "kanagawamoma-2026.html",
               "https://www.moma.pref.kanagawa.jp/exhibition/2026-matsumoto-yoko/": "kanagawamoma-matsumoto.html"}
PAGE_RE = re.compile(r'^https://www\.moma\.pref\.kanagawa\.jp/exhibition/([A-Za-z0-9_-]+)/$')


def _title(fragment: str) -> str:
    s = re.sub(r"<(rt|rp)\b[^>]*>.*?</\1>", "", fragment or "", flags=re.S | re.I)
    return mc.clean_title(s)


def parse_list(html: str, page_url: str, today=None) -> list[mc.Entry]:
    out = []
    for it in re.split(r'<div class="exhibition-list-items">', html or "")[1:]:
        mn = re.search(r'class="museum-name ([a-z]+)">', it)
        d = re.search(r'<span class="date">(.*?)</span>', it, re.S)
        h3 = re.search(r"<h3[^>]*>(.*?)</h3>", it, re.S)
        if not (mn and d and h3) or mn.group(1) not in VENUES:
            continue
        venue, vcode = VENUES[mn.group(1)]
        cat = re.search(r'class="cat-name">(.*?)</span>', it, re.S)
        category = mc.clean_title(cat.group(1)) if cat else None
        sub = re.search(r'<p class="content fs-small">(.*?)</p>', it, re.S)
        subtitle = _title(sub.group(1)) if sub else ""
        title = " ".join(x for x in (_title(h3.group(1)), subtitle if len(subtitle) <= 60 else "") if x)
        ptext = mc.html_text(d.group(1))
        a = re.search(r'href="([^"]+)"', h3.group(1))
        m = PAGE_RE.match(a.group(1)) if a else None
        if m:
            eid, url, need = m.group(1), a.group(1), not mc.ended_by_text(ptext, today)
        else:
            per = mc.periods.parse_period(ptext, today=today)
            if not per:
                continue
            eid = f"x-{vcode}-{per['start'].replace('-', '')}-{CATS.get(category or '', 'o')}"
            url, need = page_url, False
        out.append(mc.Entry(id=eid, url=url, title=title, period_text=ptext, category=category,
                            facts={"venue": venue}, need_detail=need))
    return out


def _fiscal_year(today) -> int:
    return today.year if today.month >= 4 else today.year - 1


def _key(start, venue, category):
    return (start, venue, category)


def list_entries(get, today, known=None, backfill=False):
    entries = parse_list(get(LIST), LIST, today)
    fy = _fiscal_year(today)
    years = range(fy, BACKFILL_FROM - 1, -1) if backfill else [fy, fy - 1]
    ids = {e.id for e in entries}
    for y in years:
        url = TERM.format(y=y)
        for e in parse_list(get(url), url, today):
            if e.id not in ids:
                ids.add(e.id)
                entries.append(e)
    if not entries:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    # 個別ページのある展覧会と同じ会場・開始日・区分の仮IDは、個別ページ側に置き換える
    real = {_key(mc.periods.parse_period(e.period_text, today=today)["start"], e.facts.get("venue"), e.category)
            for e in entries if not e.id.startswith("x-")}
    real |= {_key(r.get("start"), r.get("venue"), r.get("category")) for k, r in (known or {}).items()
             if not k.startswith("x-")}

    def replaced(eid, start, venue, category):
        return eid.startswith("x-") and _key(start, venue, category) in real
    keep = [e for e in entries if not replaced(e.id, mc.periods.parse_period(e.period_text, today=today)["start"],
                                               e.facts.get("venue"), e.category)]
    drop = [k for k, r in (known or {}).items() if replaced(k, r.get("start"), r.get("venue"), r.get("category"))]
    return mc.ListResult(keep, drop_ids=drop)


def parse_detail(html, entry=None, today=None):
    lines = ["開館時間" if ln == "開催時間" else ln for ln in mc.html_to_lines(html)]
    facts = mc.overview_facts(lines)
    facts["venue"] = (entry.facts or {}).get("venue") if entry else None   # 会場は一覧の会場名にそろえる
    facts["title"] = None   # 一覧の展覧会名を使う
    return facts
