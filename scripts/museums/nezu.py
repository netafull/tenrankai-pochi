"""根津美術館(南青山)。

一覧: 年間スケジュール /jp/exhibitions/schedule/(年度別。開催中・予告を含む)と、これまでの展覧会 /jp/exhibitions/past/
(2009年の新創以降の全件。会期つき)。2リクエスト。どちらも区分(span.type)・展覧会名(span.ttl＋span.sub)・会期(p.term)が載る。
  過去一覧も毎日読む(スケジュールだけだと年度の切り替えで件数が大きく減り、件数の急減の歯止めに当たるため)。
  ・個別ページ(/jp/exhibitions/view-<番号>.html)のある展覧会: ID は「v<番号>」。
  ・個別ページがまだ無い予告: ID を「plan-<開始日 YYYYMMDD>」とし、公式URLは年間スケジュール。
    同じ開始日の個別ページが出てきたら、予告の記録は消して個別ページの記録に置き換える(drop_ids)。
個別: 開催中・開催予定だけ、休館日・開館時間・入館料を読む。会場はスケジュールの展示室(p.room)を使う
(個別ページの会場欄と書き方が違うため。読んだ日と読まない日で会場が行き来しないように、一覧の値にそろえる)。
同じ展覧会がスケジュールと過去一覧の両方にあるときは、スケジュールの展覧会名を使う。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "nezu", "name": "根津美術館", "short": "根津美術館", "pref": "東京都", "city": "港区",
    "area": "南青山・表参道", "address": "東京都港区南青山6-5-1",
    "official_url": "https://www.nezu-muse.or.jp/", "base_url": "https://www.nezu-muse.or.jp",
    "list_url": "https://www.nezu-muse.or.jp/jp/exhibitions/schedule/",
    "kind": "私立", "order": 130, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 50,
    "source_note": "年間スケジュール・これまでの展覧会と各展覧会ページ",
}
LIST = MUSEUM["list_url"]
PAST = "https://www.nezu-muse.or.jp/jp/exhibitions/past/"
FIXTURE_MAP = {LIST: "nezu-schedule.html", PAST: "nezu-past.html",
               "https://www.nezu-muse.or.jp/jp/exhibitions/view-122.html": "nezu-view-122.html"}
ITEM_RE = re.compile(r'<section class="item">(.*?)</section>', re.S)
VIEW_RE = re.compile(r'href="(/jp/exhibitions/view-(\d+)\.html)"')


def _span(cls, s):
    m = re.search(rf'<span class="{cls}">(.*?)</span>', s, re.S)
    return mc.clean_title(m.group(1)) if m else ""


def parse_items(html: str, base: str, today=None) -> list[mc.Entry]:
    out = []
    for it in ITEM_RE.findall(html or ""):
        term = re.search(r'<p class="term">(.*?)</p>', it, re.S)
        ttl = _span("ttl", it)
        if not (term and ttl):
            continue
        ptext = mc.html_text(term.group(1))
        title = " ".join(x for x in (ttl, _span("sub", it)) if x)
        room = re.search(r'<p class="room">(.*?)</p>', it, re.S)
        venue = mc.clean_title(room.group(1)) if room else None
        h = VIEW_RE.search(it)
        if h:
            eid, url, need = f"v{h.group(2)}", mc.absolute(base, h.group(1)), not mc.ended_by_text(ptext, today)
        else:
            per = mc.periods.parse_period(ptext, today=today)
            if not per:
                continue
            eid, url, need = "plan-" + per["start"].replace("-", ""), LIST, False
        out.append(mc.Entry(id=eid, url=url, title=title, period_text=ptext, category=_span("type", it) or None,
                            facts={"venue": venue}, need_detail=need))
    return out


def list_entries(get, today, known=None):
    entries, seen = [], set()
    for e in parse_items(get(LIST), LIST, today) + parse_items(get(PAST), PAST, today):
        if e.id in seen:
            if e.id.startswith("plan-"):
                e.id += "-2"   # 同じ開始日の予告が2つ(今は無い)。重複IDで止まらないように
            else:
                continue
        seen.add(e.id)
        entries.append(e)
    if not entries:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    # 個別ページのある展覧会と同じ開始日の予告は、個別ページ側に置き換える
    real = {mc.periods.parse_period(e.period_text, today=today)["start"] for e in entries if not e.id.startswith("plan-")}
    real |= {r.get("start") for k, r in (known or {}).items() if not k.startswith("plan-")}
    keep = [e for e in entries if not (e.id.startswith("plan-") and _plan_start(e.id) in real)]
    drop = [k for k in (known or {}) if k.startswith("plan-") and _plan_start(k) in real]
    return mc.ListResult(keep, drop_ids=drop)


def _plan_start(eid: str) -> str:
    d = eid.split("-")[1]
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}"


def parse_detail(html, entry=None, today=None):
    facts = mc.overview_facts(mc.html_to_lines(html))
    facts["venue"] = (entry.facts or {}).get("venue") if entry else None
    facts["title"] = None   # 一覧の展覧会名を使う(個別ページの題には区分が混ざる)
    return facts
