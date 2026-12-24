"""東京ステーションギャラリー(東京駅丸の内北口)。

一覧: 展覧会ページ /gallery/exhibition.html。1リクエスト。
  ・開催中・次回: 展覧会名・会期・個別ページへのリンク。
  ・今後の展覧会: 展覧会名と会期だけ(個別ページはまだ無い)。ID を「<開始年月>-plan」とし、公式URLは一覧ページ。
    同じ開始年月の個別ページが出てきたら、予告の記録は消して個別ページの記録に置き換える(drop_ids)。
  ・過去の展覧会: リンクと展覧会名だけ。--backfill のときだけ入れ、会期は個別ページから取る。
個別: /gallery/exhibition/<年月>_<名前>.html。題の直後に会期の行、「休館日」「開館時間」の欄。
ID: 個別ページのファイル名(例 202611_astrup)。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "ejrcf", "name": "東京ステーションギャラリー", "short": "東京ステーションギャラリー", "pref": "東京都",
    "city": "千代田区", "area": "東京駅", "address": "東京都千代田区丸の内1-9-1",
    "official_url": "https://www.ejrcf.or.jp/gallery/", "base_url": "https://www.ejrcf.or.jp",
    "list_url": "https://www.ejrcf.or.jp/gallery/exhibition.html",
    "kind": "私立", "order": 80, "max_requests_per_run": 4, "detail_per_run": 2, "min_entries": 1,
    "source_note": "展覧会ページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
FIXTURE_MAP = {LIST: "ejrcf-list.html",
               "https://www.ejrcf.or.jp/gallery/exhibition/202611_astrup.html": "ejrcf-astrup.html",
               "https://www.ejrcf.or.jp/gallery/exhibition/202304_oosaka.html": "ejrcf-oosaka.html"}
DETAIL_RE = re.compile(r"^https://www\.ejrcf\.or\.jp/gallery/exhibition/(\d{6})_[A-Za-z0-9_-]+\.html$")


def parse_list(html: str, today=None, backfill: bool = False):
    out, seen, plans = [], set(), []
    for sec in re.findall(r'<section class="exhibition__section">(.*?)</section>', html, re.S):
        t = re.search(r'class="exhibition__title">(.*?)</h4>', sec, re.S)
        p = re.search(r'class="exhibition__term">(.*?)</p>', sec, re.S)
        h = re.search(r'href="(/gallery/exhibition/\d{6}_[^"#]+\.html)"', sec)
        if not (t and p and h):
            continue
        url = mc.absolute(LIST, h.group(1))
        eid = mc.slug_from_url(url)
        if eid in seen:
            continue
        seen.add(eid)
        ptext = mc.html_text(p.group(1))
        out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(t.group(1)), period_text=ptext, category="企画展",
                            need_detail=not mc.ended_by_text(ptext, today)))
    for a in re.findall(r'<a class="upcoming__link"[^>]*>(.*?)</a>', html, re.S):
        t = re.search(r'class="upcoming__title">(.*?)</h3>', a, re.S)
        p = re.search(r'class="upcoming__term">(.*?)</p>', a, re.S)
        if not (t and p):
            continue
        ptext = mc.html_text(p.group(1))
        per = mc.periods.parse_period(ptext, today=today)
        if not per:
            continue
        plans.append(mc.Entry(id=per["start"][:7].replace("-", "") + "-plan", url=LIST + "#section03",
                              title=mc.clean_title(t.group(1)), period_text=ptext, category="企画展", need_detail=False))
    if backfill:
        past = html.split('class="past__contents"', 1)[1] if 'class="past__contents"' in html else ""
        for href, title in re.findall(r'<a href="(/gallery/exhibition/\d{6}_[^"#]+\.html)">(.*?)</a>', past, re.S):
            url = mc.absolute(LIST, href)
            eid = mc.slug_from_url(url)
            if eid not in seen:
                seen.add(eid)
                out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(title), category="企画展"))
    return out, plans


def list_entries(get, today, known=None, backfill=False):
    out, plans = parse_list(get(LIST), today, backfill)
    if not out and not plans:
        raise ValueError("一覧に展覧会がありません(書式が変わった可能性)")
    # 個別ページのある展覧会と同じ開始年月の予告は、個別ページ側に置き換える
    real_months = {e.id[:6] for e in out}
    real_months |= {k[:6] for k in (known or {}) if not k.endswith("-plan")}
    keep = [p for p in plans if p.id[:6] not in real_months]
    drop = [k for k in (known or {}) if k.endswith("-plan") and k[:6] in real_months]
    return mc.ListResult(out + keep, drop_ids=drop)


def parse_detail(html, entry=None, today=None):
    lines = mc.html_to_lines(html)
    facts = mc.overview_facts(lines)
    if not facts.get("period_text"):
        for ln in lines[:40]:  # 題の直後の会期の行(見出しが無い)
            if mc.periods.parse_range(ln):
                facts["period_text"] = ln
                break
    facts["title"] = mc.page_title(html, " | ")
    return facts
