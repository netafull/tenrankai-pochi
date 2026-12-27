"""SOMPO美術館(西新宿。旧 東郷青児記念 損保ジャパン日本興亜美術館)。

一覧: 展覧会スケジュール /exhibitions/schedule/(これからの展覧会。展覧会名・会期)と、WordPress のサイトマップ
/wp-sitemap-posts-exhibitions-1.xml(展覧会ページの全件と lastmod)。2リクエスト。
  サイトマップも毎日読む(スケジュールは予告だけで件数が少なく、件数の急減の歯止めに当たりやすいため)。
  サイトマップにしか無い展覧会は、展覧会名・会期を個別ページから取る(新しく見つかったときと lastmod が変わったとき)。
  会期は「2027.01.09（土）- 02.21（日）」の形(終了の年は省略)。
個別: /exhibitions/<年>/<名前>/。見出しの展覧会名・会期と、開館時間・休館日・観覧料の欄(独自の欄なので専用に読む)。
ID: 「<年>-<名前>」(URL の年はページを作った年で、会期の年とは限らない)。名前が日本語(パーセントエンコード)の古いページは
  「<年>-u<名前のSHA-1の先頭10桁>」。
規約: リンクは申請不要・新しいウインドウで開く形(サイトの公式リンクは target="_blank" rel="noopener")。画像への直リンクは不可。
"""
import hashlib
import re

import museum_common as mc

MUSEUM = {
    "slug": "sompo", "name": "SOMPO美術館", "short": "SOMPO美術館", "pref": "東京都", "city": "新宿区",
    "area": "西新宿・新宿", "address": "東京都新宿区西新宿1-26-1",
    "official_url": "https://www.sompo-museum.org/", "base_url": "https://www.sompo-museum.org",
    "list_url": "https://www.sompo-museum.org/exhibitions/schedule/",
    "kind": "私立", "order": 140, "max_requests_per_run": 5, "detail_per_run": 2, "min_entries": 30,
    "detail_title_wins": True,
    "source_note": "展覧会スケジュール・サイトマップと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
SITEMAP = "https://www.sompo-museum.org/wp-sitemap-posts-exhibitions-1.xml"
FIXTURE_MAP = {LIST: "sompo-schedule.html", SITEMAP: "sompo-sitemap.xml",
               "https://www.sompo-museum.org/exhibitions/2025/togoseiji-130th-anniversary/": "sompo-togoseiji.html",
               "https://www.sompo-museum.org/exhibitions/2019/leo-lionni/": "sompo-leo-lionni.html"}
PAGE_RE = re.compile(r"^https://www\.sompo-museum\.org/exhibitions/(\d{4})/([A-Za-z0-9_%.-]+)/$")


def _id(url: str) -> str | None:
    m = PAGE_RE.match(url)
    if not m:
        return None
    slug = m.group(2)
    if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", slug):
        return f"{m.group(1)}-{slug}"
    # 2013〜2016年ごろのページはスラッグが日本語(パーセントエンコード)。ハッシュで短い英数字にする(URLが同じなら同じID)
    return f"{m.group(1)}-u{hashlib.sha1(slug.lower().encode()).hexdigest()[:10]}"


def parse_schedule(html: str, today=None) -> list[mc.Entry]:
    out, seen = [], set()
    for it in re.split(r'<li class="p-exhibitions-schedule__item">', html or "")[1:]:
        a = re.search(r'href="([^"]+)" class="p-exhibitions-schedule__main-link"', it)
        t = re.search(r'class="p-exhibitions-schedule__title">(.*?)</h3>', it, re.S)
        d = re.search(r'class="p-exhibitions-schedule__date">(.*?)</p>', it, re.S)
        if not (a and t and d):
            continue
        eid = _id(a.group(1))
        if not eid or eid in seen:
            continue
        seen.add(eid)
        ptext = mc.html_text(d.group(1))
        out.append(mc.Entry(id=eid, url=a.group(1), title=mc.clean_title(t.group(1)), period_text=ptext,
                            need_detail=not mc.ended_by_text(ptext, today)))
    return out


def list_entries(get, today, known=None):
    entries = parse_schedule(get(LIST), today)
    by_id = {e.id: e for e in entries}
    for loc, lastmod in mc.sitemap_urls(get(SITEMAP)):
        eid = _id(loc)
        if not eid:
            continue
        if eid in by_id:
            by_id[eid].lastmod = lastmod
        else:
            by_id[eid] = mc.Entry(id=eid, url=loc, lastmod=lastmod)
            entries.append(by_id[eid])
    if not entries:
        raise ValueError("スケジュール・サイトマップに展覧会がありません(書式が変わった可能性)")
    return mc.ListResult(entries)


BLOCKS = ("p-details-day__open", "p-details-day__holiday", "p-details-price", "p-details-ticket")


def _text(cls, html):
    m = re.search(rf'class="{cls}[^"]*"[^>]*>(.*?)</(?:p|h1)>', html, re.S)
    return mc.html_text(m.group(1)) if m else ""


def parse_detail(html, entry=None, today=None):
    title = _text("p-exhibitions-detail-data__title", html)
    ptext = _text("p-exhibitions-detail-data__date", html)
    if not (title and ptext):
        raise ValueError("展覧会名・会期の欄がありません(書式が変わった可能性)")
    facts = {"title": mc.clean_title(title), "period_text": ptext, "period_extra": "", "venue": None}

    def block(cls):
        # 欄の始まりから、次の欄の始まり(無ければ6000字)まで。HTMLコメントの目印には頼らない(保存ページでは消えるため)
        i = html.find(f'class="{cls}')
        if i < 0:
            return ""
        ends = [j for j in (html.find(f'class="{c}', i + 1) for c in BLOCKS if c != cls) if j > i]
        return html[i:min(ends + [i + 6000])]
    op = block("p-details-day__open")
    facts["hours"] = mc.clip([_text("p-details-day__text", op)], mc.TEXT_LIMIT["hours"]) if op else None
    ho = block("p-details-day__holiday")
    if ho:
        parts = [_text("p-details-day__text", ho)]
        # 「※ただし1月11日は開館」のような短い注記だけ。臨時休館の案内などの文章は載せない
        parts += [mc.html_text(n) for n in re.findall(r'class="p-details-day__note">(.*?)</p>', ho, re.S)
                  if mc.html_text(n).startswith("※") and len(mc.html_text(n)) <= 40]
        facts["closed"] = mc.clip([p for p in parts if p], mc.TEXT_LIMIT["closed"])
    else:
        facts["closed"] = None
    pr = block("p-details-price")
    rows = []
    heads = [mc.html_text(h) for h in re.findall(r"<thead>.*?</thead>", pr, re.S)[:1]
             for h in re.findall(r"<th[^>]*>(.*?)</th>", h, re.S)][1:]
    for tr in re.findall(r"<tr>(.*?)</tr>", pr.split("</thead>")[-1].split("</table>")[0], re.S):
        th = re.search(r"<th[^>]*>(.*?)</th>", tr, re.S)
        tds = [mc.html_text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if not th or not tds:
            continue
        if len(heads) == len(tds) and len(tds) > 1:
            val = "・".join(f"{h}{v}" for h, v in zip(heads, tds))
        else:
            val = "・".join(tds)
        rows.append(f"{mc.html_text(th.group(1))} {val}")
        if len(rows) >= 4:
            break
    facts["fee"] = mc.clip(["、".join(rows)], mc.TEXT_LIMIT["fee"]) if rows else None
    return facts
