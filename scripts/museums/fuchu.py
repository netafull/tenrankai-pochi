"""府中市美術館(府中の森公園)。市のサイト(www.city.fuchu.tokyo.jp/art/)の中にある。

一覧: 年間スケジュール /art/tenrankai/schedule/index.html(今年度の企画展。展覧会名・会期)と、
これまでの企画展 /art/tenrankai/kikakuitiran/index.html(2000年の開館からの企画展の題とリンク。会期は載っていない)。2リクエスト。
  これまでの企画展も毎日読む(スケジュールだけだと年度の切り替えで件数が大きく減り、件数の急減の歯止めに当たるため)。
  スケジュールの各展覧会は div.wysiwyg_wp に、h2 の展覧会名(リンク)・説明文(p)・h3 の会期が並ぶ。説明文は読まない。
  会期は「2026年12月12日(土曜日) から2027年2月21日(日曜日) まで」の「から〜まで」形(periods の区切り「から」で読める)。
  これまでの企画展にしか無い展覧会は、会期を個別ページから取る(新しく見つかったときだけ。記録済みなら取らない)。
  コレクション展(常設)・公開制作・市民ギャラリーは対象外(会期つきの一覧が無い)。
ID: 個別ページのファイル名(例 2026_PostalArt)。開催中・開催予定は /kikakutenkaisai/、終わると /kikakuitiran/ に移るが、
  ファイル名は同じなのでIDは変わらない(公式URLは一覧に載っている方に更新される)。
個別: 「会期」「休館日」「開館時間」「観覧料」の見出しの欄。開催中・開催予定と、会期が一覧に無い展覧会だけ取る。
過去分: これまでの企画展に全件あるので --backfill でも一覧の追加取得は無い(個別ページを --detail-budget の分だけ読む)。
"""
import re

import museum_common as mc
import periods

MUSEUM = {
    "slug": "fuchu", "name": "府中市美術館", "short": "府中市美術館", "pref": "東京都", "city": "府中市",
    "area": "府中", "address": "東京都府中市浅間町1-3（都立府中の森公園内）",
    "official_url": "https://www.city.fuchu.tokyo.jp/art/", "base_url": "https://www.city.fuchu.tokyo.jp",
    "list_url": "https://www.city.fuchu.tokyo.jp/art/tenrankai/schedule/index.html",
    "kind": "公立", "order": 170, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 50,
    "source_note": "年間スケジュール・これまでの企画展と各展覧会ページ",
}
LIST = MUSEUM["list_url"]
PAST = "https://www.city.fuchu.tokyo.jp/art/tenrankai/kikakuitiran/index.html"
PAGE_RE = re.compile(r'href="(/art/tenrankai/(?:kikakuitiran|kikakutenkaisai)/([A-Za-z0-9_.-]+)\.html)"[^>]*>(.*?)</a>', re.S)
FIXTURE_MAP = {LIST: "fuchu-schedule.html", PAST: "fuchu-kikakuitiran.html",
               "https://www.city.fuchu.tokyo.jp/art/tenrankai/kikakutenkaisai/2026_PostalArt.html": "fuchu-postalart.html",
               "https://www.city.fuchu.tokyo.jp/art/tenrankai/kikakuitiran/2021_1_haeru.html": "fuchu-haeru.html"}


# 会期に年が書かれていない古いページの開催年。これまでの企画展の並び(新しい順)で前後の展覧会の年と、会期の曜日の両方に
# 合う年で決めた(2026-12-27。田善は2000年も曜日が合うが、開館が2000年10月なので2006年)。
# 年を補わないと「今日に一番近い年」になり、昔の展覧会がこれからの予定として載ってしまう。
YEARS = {
    "honoonohissenntenn": 2020, "gulliver": 2014, "east-asian-art": 2014, "Rockwell": 2010, "kuniyoshi": 2010,
    "kikakuten_yukainamokuhanga": 2008, "kisu": 2007, "denen": 2007, "kodomo": 2007, "dobutu": 2007, "umi": 2007,
    "aododenzen": 2006,
}
YEAR_RE = re.compile(r"\d{4}|平成|令和")


def parse_schedule(html: str, today=None) -> list[mc.Entry]:
    out = []
    for blk in re.split(r'<div class="wysiwyg_wp">', html or "")[1:]:
        h2 = re.search(r"<h2>(.*?)</h2>", blk, re.S)
        a = PAGE_RE.search(h2.group(1)) if h2 else None
        if not a or a.group(2) == "index":
            continue
        ptext = next((mc.html_text(h) for h in re.findall(r"<h3>(.*?)</h3>", blk, re.S)
                      if mc.periods.parse_range(mc.html_text(h), today=today)), None)
        if not ptext:
            continue
        out.append(mc.Entry(id=a.group(2), url=mc.absolute(LIST, a.group(1)), title=mc.clean_title(a.group(3)),
                            period_text=ptext, need_detail=not mc.ended_by_text(ptext, today)))
    return out


def parse_past(html: str) -> list[mc.Entry]:
    """これまでの企画展の本文のリンク(会期は無い)。ページ左のメニューにも同じリンクが出るので、IDで1件にまとめる。"""
    out, seen = [], set()
    for path, eid, text in PAGE_RE.findall(html or ""):
        if eid == "index" or eid in seen:
            continue
        seen.add(eid)
        out.append(mc.Entry(id=eid, url=mc.absolute(PAST, path), title=mc.clean_title(text),
                            ref_year=YEARS.get(eid)))
    return out


def list_entries(get, today, known=None):
    entries = parse_schedule(get(LIST), today)
    if not entries:
        raise ValueError("年間スケジュールに企画展がありません(書式が変わった可能性)")
    ids = {e.id for e in entries}
    past = parse_past(get(PAST))
    if not past:
        raise ValueError("これまでの企画展にリンクがありません(書式が変わった可能性)")
    for e in past:
        if e.id not in ids:   # スケジュールにもある展覧会は、スケジュールの方を使う
            ids.add(e.id)
            entries.append(e)
    return mc.ListResult(entries)


PERIOD_HEAD_RE = re.compile(r"^(会期|展示期間)[・･]")


def _fallback_period(lines: list[str]) -> str | None:
    """2008〜2012年ごろの古いページ。見出しが「会期・開館時間」「展示期間・開館時間」「会期・休館日」のように
    まとめて書かれているので、その次の行を会期とみる。見出しが無いページ(南蛮)は、年から書かれた最初の会期の行。"""
    for i, ln in enumerate(lines[:-1]):
        if PERIOD_HEAD_RE.match(ln.strip()) and periods.parse_range(lines[i + 1]):
            return lines[i + 1].strip()
    for ln in lines:
        t = ln.strip()
        if re.match(r"^(\d{4}|平成\d{1,2}|令和\d{1,2})年", t) and len(t) <= 60 and periods.parse_range(t):
            return t
    return None


def parse_detail(html, entry=None, today=None):
    lines = mc.html_to_lines(html)
    facts = mc.overview_facts(lines)
    if not facts.get("period_text"):
        facts["period_text"] = _fallback_period(lines)
        if facts["period_text"]:   # 「【前期】3月25日…から4月17日…まで」のように区切りの見出しがある行だけ添える
            i = [ln.strip() for ln in lines].index(facts["period_text"])
            extra = [ln.strip() for ln in lines[i + 1:i + 6] if re.match(r"^[【\[(（]?(前期|後期|中期)", ln.strip())]
            facts["period_extra"] = "\n".join(extra) or facts.get("period_extra")
    if (facts.get("period_text") and not YEAR_RE.search(mc.nfkc(facts["period_text"]))
            and entry is not None and entry.ref_year is None):
        facts["period_text"] = None   # 年が分からない会期は使わない(推測で今年・来年の予定にしない)
    if facts.get("hours"):   # 「注記：入場は…」「主催等」の見出しから先は載せない
        facts["hours"] = re.split(r"\s*(?:注記\s*[0-9０-９]*\s*[:：]|主催等)", facts["hours"])[0].strip() or None
    if facts.get("fee"):   # 「注記：未就学児は無料。」「注記1：団体料金…」などの注記から先は載せない
        facts["fee"] = re.split(r"\s*注記\s*[0-9０-９]*\s*[:：]", facts["fee"])[0].strip() or None
    facts["title"] = None   # 一覧の展覧会名を使う
    facts["venue"] = None
    return facts
