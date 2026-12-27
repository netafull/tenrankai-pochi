"""泉屋博古館東京(六本木)。京都の泉屋博古館とサイト(sen-oku.or.jp)が共通なので、東京館の展覧会だけを選ぶ。

一覧: 東京館の展覧会 /tokyo/program_t/(開催中・開催予定。展覧会名・会期)と、東京館の開催終了 /tokyo/program_t/past_t/ の1ページ目。
2リクエスト。開催終了の1ページ目も毎日読む(開催中・予定だけだと件数が少なく、件数の急減の歯止めに当たるため)。
  東京館の選び方:
  ・/tokyo/program_t/ は、本文の一覧(div.exhibitionList の md_card--media)だけを読む。ページ下の「京都東山・鹿ヶ谷の展覧会情報」
    (aside 内の md_card--media--sub)は京都館なので読まない(aside より後ろを切り捨ててから読む)。
  ・開催終了 /tokyo/program_t/past_t/ は東京館だけの一覧。
  ・念のため、個別ページの会場欄が「京都」を含み「東京」を含まないときは東京館ではないとして使わない(読み取り失敗にする)。
  会期は「2027.01.30 土」「2027.03.22 月」のように開始と終了が2つの span に分かれていて区切り記号が無い。「～」でつないで読む。
  カードの説明文(p.copy)は読まない。
ID: 個別ページのURLの末尾(例 t_202701_collectiondig)。2008〜2016年ごろのページはスラッグが日本語(パーセントエンコード)なので、
  ハッシュで短い英数字(「u<10桁>」)にする(URLが同じなら同じID)。
個別: 開催中・開催予定だけ、インフォメーション欄の休館日・開館時間・会場・入館料を読む。
過去分(--backfill): 開催終了の2ページ目以降(ページ送りの最後まで)。
"""
import hashlib
import re

import museum_common as mc

MUSEUM = {
    "slug": "senoku", "name": "泉屋博古館東京", "short": "泉屋博古館東京", "pref": "東京都", "city": "港区",
    "area": "六本木", "address": "東京都港区六本木1-5-1",
    "official_url": "https://sen-oku.or.jp/tokyo/", "base_url": "https://sen-oku.or.jp",
    "list_url": "https://sen-oku.or.jp/tokyo/program_t/",
    "kind": "私立", "order": 165, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 10,
    "source_note": "東京館の展覧会（開催中・開催予定・開催終了）の一覧と各展覧会ページ",
}
LIST = MUSEUM["list_url"]
PAST = "https://sen-oku.or.jp/tokyo/program_t/past_t/"
PAST_PAGE = "https://sen-oku.or.jp/tokyo/program_t/past_t/page/{n}/"
PAGE_RE = re.compile(r"^https://sen-oku\.or\.jp/program/([^/?#]+)/$")
FIXTURE_MAP = {LIST: "senoku-program.html", PAST: "senoku-past.html",
               PAST_PAGE.format(n=4): "senoku-past-4.html",
               "https://sen-oku.or.jp/program/t_202701_collectiondig/": "senoku-collectiondig.html"}


def _id(url: str) -> str | None:
    m = PAGE_RE.match(url)
    if not m:
        return None
    slug = m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", slug):
        return slug
    return "u" + hashlib.sha1(slug.lower().encode()).hexdigest()[:10]


def _period(block: str) -> str | None:
    nums = re.findall(r'<span class="num">([^<]+)</span>', block)
    if len(nums) >= 2:
        return f"{nums[0].strip()}～{nums[1].strip()}"
    if len(nums) == 1:
        return nums[0].strip()
    return None


def parse_program(html: str, today=None) -> list[mc.Entry]:
    """東京館の開催中・開催予定。aside(京都館の展覧会情報)より後ろは読まない。"""
    main = re.split(r'<aside\b|md_contentUnit--other', html or "")[0]
    out = []
    for href, card in re.findall(r'<a class="md_card md_card--media" href="([^"]+)">(.*?)</a>', main, re.S):
        h2 = re.search(r'<h2 class="catch[^"]*">(.*?)</h2>', card, re.S)
        ptext = _period(card)
        eid = _id(href)
        if not (h2 and ptext and eid):
            continue
        out.append(mc.Entry(id=eid, url=href, title=mc.clean_title(h2.group(1)), period_text=ptext,
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def parse_past(html: str, today=None) -> list[mc.Entry]:
    out = []
    for href, row in re.findall(r'<li class="row">\s*<a href="([^"]+)" class="list">(.*?)</a>', html or "", re.S):
        h2 = re.search(r'<h2 class="main">(.*?)</h2>', row, re.S)
        ptext = _period(row)
        eid = _id(href)
        if not (h2 and ptext and eid):
            continue
        out.append(mc.Entry(id=eid, url=href, title=mc.clean_title(h2.group(1)), period_text=ptext,
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def last_page(html: str) -> int:
    nums = [int(n) for n in re.findall(r"/tokyo/program_t/past_t/page/(\d+)/", html or "")]
    return max(nums) if nums else 1


def list_entries(get, today, known=None, backfill=False):
    entries = parse_program(get(LIST), today)
    first = get(PAST)
    past = parse_past(first, today)
    if not past:
        raise ValueError("開催終了の一覧に展覧会がありません(書式が変わった可能性)")
    if backfill:
        # ページ送りは前後数ページしか出ないので、読んだページのページ送りで最後を更新しながら進む
        n, last = 2, last_page(first)
        while n <= last and n <= 30:
            html = get(PAST_PAGE.format(n=n))
            past += parse_past(html, today)
            last = max(last, last_page(html))
            n += 1
    ids = {e.id for e in entries}
    for e in past:
        if e.id not in ids:
            ids.add(e.id)
            entries.append(e)
    return mc.ListResult(entries)


def parse_detail(html, entry=None, today=None):
    lines = mc.html_to_lines(html)
    facts = mc.overview_facts(lines)
    venue = facts.get("venue") or ""
    if "京都" in venue and "東京" not in venue:
        raise ValueError(f"会場が京都館です: {venue}")
    facts["title"] = None   # 一覧の展覧会名を使う
    return facts
