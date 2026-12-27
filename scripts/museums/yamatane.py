"""山種美術館(広尾)。

一覧: 年間スケジュール /exhibitions/schedule.html(今年と来年。区分・展覧会名・副題・会期)と、サイトマップ /sitemap.xml の
展覧会ページ /exhibitions/<年>/<名前>.html(2016年以降の全件。日本語のページだけ)。2リクエスト。
  サイトマップも毎日読む(スケジュールだけだと年の切り替えで件数が大きく減り、件数の急減の歯止めに当たるため)。
  サイトマップにしか無い展覧会は、展覧会名・会期を個別ページから取る(新しく見つかったときだけ。lastmod は無い)。
  スケジュールの会期は「2026.2.28 [土] --2026.5.10 [日]」の形(区切りの「--」を「～」に直して読む)。
個別: 開催概要の会期・休館日・開館時間・入館料(「相互割引サービス」から先は載せない)。開催中・開催予定だけ取る。
ID: 「<年>-<ファイル名>」(例 2026-yamatane-collection2。同じファイル名が別の年にもあるため年を付ける)。
画像・PDFへの直リンクは規約で不可。公式ページ(HTML)へのリンクだけにする。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "yamatane", "name": "山種美術館", "short": "山種美術館", "pref": "東京都", "city": "渋谷区",
    "area": "広尾・恵比寿", "address": "東京都渋谷区広尾3-12-36",
    "official_url": "https://www.yamatane-museum.jp/", "base_url": "https://www.yamatane-museum.jp",
    "list_url": "https://www.yamatane-museum.jp/exhibitions/schedule.html",
    "kind": "私立", "order": 135, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 30,
    "source_note": "年間スケジュール・サイトマップと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
SITEMAP = "https://www.yamatane-museum.jp/sitemap.xml"
FIXTURE_MAP = {LIST: "yamatane-schedule.html", SITEMAP: "yamatane-sitemap.xml",
               "https://www.yamatane-museum.jp/exhibitions/2026/yamatane-collection2.html": "yamatane-collection2.html",
               "https://www.yamatane-museum.jp/exhibitions/2016/jakuchu.html": "yamatane-jakuchu.html"}
PAGE_RE = re.compile(r"^https://www\.yamatane-museum\.jp/exhibitions/(\d{4})/([A-Za-z0-9_-]+)\.html$")


def _id(url: str) -> str | None:
    m = PAGE_RE.match(url)
    return f"{m.group(1)}-{m.group(2)}" if m else None


def _category(before: str) -> str | None:
    s = mc.nfkc(before).strip().strip("【】[]").strip()
    return s or None


def fix_dash(text: str) -> str:
    return re.sub(r"\s*-{2,}\s*", "～", text or "")


def parse_schedule(html: str, today=None) -> list[mc.Entry]:
    out, seen = [], set()
    for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", html or "", re.S):
        term = re.search(r'class="c-label-term">(.*?)</span>\s*</div>', dt, re.S)
        a = re.search(r'<a href="([^"]+)" class="o-card-exhibition__title">(.*?)</a>', dd, re.S)
        if not (term and a):
            continue
        url = mc.absolute(LIST, a.group(1))
        eid = _id(url)
        if not eid or eid in seen:
            continue
        seen.add(eid)
        after = re.search(r'class="o-card-exhibition__title-after">(.*?)</p>', dd, re.S)
        before = re.search(r'class="o-card-exhibition__title-before">(.*?)</p>', dd, re.S)
        title = " ".join(x for x in (mc.clean_title(a.group(2)), mc.clean_title(after.group(1)) if after else "") if x)
        ptext = fix_dash(mc.html_text(term.group(1)))
        out.append(mc.Entry(id=eid, url=url, title=title, period_text=ptext,
                            category=_category(mc.clean_title(before.group(1))) if before else None,
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today, known=None):
    entries = parse_schedule(get(LIST), today)
    if not entries:
        raise ValueError("年間スケジュールに展覧会がありません(書式が変わった可能性)")
    ids = {e.id for e in entries}
    for loc, _ in mc.sitemap_urls(get(SITEMAP)):
        eid = _id(loc)
        if eid and eid not in ids:
            ids.add(eid)
            entries.append(mc.Entry(id=eid, url=loc))   # 展覧会名・会期は個別ページから(記録済みなら取らない)
    return mc.ListResult(entries)


def cut_fee(fee: str) -> str | None:
    """「相互割引」から先を捨て、その直前に残る紹介文(金額の無い文)も捨てる。"""
    parts = fee.split("相互割引")[0].split()
    while parts and not re.search(r"円|無料|半額", parts[-1]):
        parts.pop()
    return " ".join(parts) or None


def parse_detail(html, entry=None, today=None):
    lines = mc.html_to_lines(html)
    facts = mc.overview_facts(lines)
    fee = facts.get("fee") or ""
    if "相互割引" in fee:   # 割引の案内(公式の文章)は載せない
        facts["fee"] = cut_fee(fee)
    t = mc.og_title(html) or mc.page_title(html)
    if t:
        t = re.sub(r"[（(]\d{4}年[）)]\s*$", "", t.split(" | ")[0]).strip()
    facts["title"] = t or None
    if entry is not None and not entry.category:
        for ln in lines[:120]:
            m = re.fullmatch(r"【(.{1,30})】", ln)
            if m:
                entry.category = _category(m.group(1))
                break
    return facts
