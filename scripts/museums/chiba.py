"""千葉県立美術館(千葉みなと)。サイトは千葉県文化振興財団の館共通サイト(www.chiba-muse.or.jp)の /ART/ 以下。

一覧: 展覧会 /ART/exhibition/(開催中・開催予定)と、過去の展覧会 /ART/exhibition/category/exhibition/?date=past の1ページ目。
2リクエスト。過去の1ページ目も毎日読む(開催中・予定だけだと件数が少なく、件数の急減の歯止めに当たるため)。
  各項目(li.item)に、状態(開催中など)・「展覧会」・区分(企画展・コレクション展・その他の展覧会)のラベル、展覧会名(h3.title)、
  会期(p.time「2026年10月31日（土）～2027年01月17日（日）」)が載る。説明文(div.detail_area)は読まない。
  振り分け(館の展示室で開く展覧会だけにする):
  ・館の展覧会ページ(/ART/exhibition/events/event-<番号>/)以外へのリンク(オンラインチケットの案内など)は読まない。
  ・「千葉県移動美術館」(県内のほかの市の会場で開く巡回展)は対象外(展覧会名で判定)。
  ・美術館団体展(/ART/exhibition/exhibition-group/ の別一覧。県内の美術団体の展覧会)は読まない。ラベルに「団体展」が付いたものも除く。
  ・念のため、個別ページの会場欄があって「千葉県立美術館」を含まないときは、館の外の会場として使わない(読み取り失敗にする)。
ID: 個別ページのURLの末尾(「event-<番号>」。2017年ごろの古いページは「page-<番号>」)。
個別: 開催中・開催予定だけ、「会　　期」「休 館 日」「入 場 料」のように字間の空いた見出しを詰めてから、休館日・開館時間・会場・入場料を読む。
過去分(--backfill): 過去の展覧会の2ページ目以降(ページ送りの最後まで。2017年度〜)。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "chiba", "name": "千葉県立美術館", "short": "千葉県立美術館", "pref": "千葉県", "city": "千葉市",
    "area": "千葉みなと", "address": "千葉県千葉市中央区中央港1-10-1",
    "official_url": "https://www.chiba-muse.or.jp/ART/", "base_url": "https://www.chiba-muse.or.jp",
    "list_url": "https://www.chiba-muse.or.jp/ART/exhibition/",
    "kind": "公立", "order": 180, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 6,
    "source_note": "展覧会（開催中・開催予定・過去の展覧会）の一覧と各展覧会ページ",
}
LIST = MUSEUM["list_url"]
PAST = "https://www.chiba-muse.or.jp/ART/exhibition/category/exhibition/?date=past"
PAST_PAGE = "https://www.chiba-muse.or.jp/ART/exhibition/category/exhibition/page/{n}/?date=past"
PAGE_RE = re.compile(r"^https://www\.chiba-muse\.or\.jp/ART/exhibition/events/((?:event|page)-\d+)/$")
STATUS = {"開催中", "開催予定", "開催終了", "展覧会"}
FIXTURE_MAP = {LIST: "chiba-list.html", PAST: "chiba-past.html", PAST_PAGE.format(n=9): "chiba-past-9.html",
               "https://www.chiba-muse.or.jp/ART/exhibition/events/event-11041/": "chiba-ootaka.html"}


def parse_list(html: str, today=None) -> list[mc.Entry]:
    out = []
    for href, item in re.findall(r'<li class="item">\s*<a href="([^"]+)"[^>]*>(.*?)</a>\s*</li>', html or "", re.S):
        m = PAGE_RE.match(href)
        h3 = re.search(r'<h3 class="title">(.*?)</h3>', item, re.S)
        tm = re.search(r'<p class="time">(.*?)</p>', item, re.S)
        if not (m and h3 and tm):
            continue
        title = mc.clean_title(h3.group(1))
        labels = [mc.clean_title(x) for x in re.findall(r'<p class="label_category[^"]*"[^>]*>(.*?)</p>', item, re.S)]
        if "移動美術館" in title or any("団体展" in x for x in labels):
            continue
        cats = [x for x in labels if x and x not in STATUS]
        ptext = mc.html_text(tm.group(1))
        out.append(mc.Entry(id=m.group(1), url=href, title=title, period_text=ptext, category=cats[0] if cats else None,
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def last_page(html: str) -> int:
    nums = [int(n) for n in re.findall(r"/ART/exhibition/category/exhibition/page/(\d+)/\?date=past", html or "")]
    return max(nums) if nums else 1


def list_entries(get, today, known=None, backfill=False):
    entries = parse_list(get(LIST), today)
    first = get(PAST)
    past = parse_list(first, today)
    if not past:
        raise ValueError("過去の展覧会の一覧に展覧会がありません(書式が変わった可能性)")
    if backfill:
        n, last = 2, last_page(first)
        while n <= last and n <= 30:
            html = get(PAST_PAGE.format(n=n))
            past += parse_list(html, today)
            last = max(last, last_page(html))
            n += 1
    ids = {e.id for e in entries}
    for e in past:
        if e.id not in ids:
            ids.add(e.id)
            entries.append(e)
    return mc.ListResult(entries)


def _squeeze_label(line: str) -> str:
    """「会　　期」「休 館 日」「入 場 料」のような字間の空いた短い見出しを詰める。"""
    t = line.replace("　", " ").strip()
    if len(t) <= 8 and " " in t and re.fullmatch(r"[^\d\s]+(?: +[^\d\s]+)+", t):
        return t.replace(" ", "")
    return line


def parse_detail(html, entry=None, today=None):
    lines = [_squeeze_label(ln) for ln in mc.html_to_lines(html)]
    facts = mc.overview_facts(lines)
    venue = facts.get("venue")
    if venue and "千葉県立美術館" not in venue:
        raise ValueError(f"会場が館の外です: {venue}")
    facts["title"] = None   # 一覧の展覧会名を使う
    return facts
