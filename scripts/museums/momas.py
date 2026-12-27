"""埼玉県立近代美術館(北浦和)。サイトは県の学校等の共用CMS(pref.spec.ed.jp。NetCommons)の中にあり、ページのURLが日本語。

一覧: 年間スケジュール /momas/年間スケジュール(今年度。企画展等・MOMASコレクション・アーティスト・プロジェクト)と、
企画展 /momas/企画展(1982年の開館からの企画展を年度別に。会期つき)。2リクエスト。
  URL の日本語はパーセントエンコードした形で持つ(取得もこの形で送る)。
  年間スケジュール:
  ・企画展等(article.ys-exhibition-card): 年(「2026」「2026–27」)・月日(「10.10」→「1.17」)・観覧料・区分・展覧会名。
    年は最初の4桁を開始の年とし、終了の年は periods の「終了が開始より前なら翌年」で補う。
    区分が「公募展」のもの(埼玉県美術展覧会など。主催は県で、リンク先も県のページ)は対象外。
  ・MOMASコレクション(article.ys-collection-card): 会期(リンク)と、その期の小企画の題。展覧会名は「MOMASコレクション」＋小企画の題。
  ・アーティスト・プロジェクト(article.ys-ap-card): 番号・作家名・会期(「｜無料」つき)。
  企画展のページ: 2017年度以降は article.momas-ex-card(題・「2025.7.12 - 10.13」・リンク)、
    2016年度以前は ul.momas-ex-old-list の li(題・会期。2010年度ごろより前はリンクの無いものが多い)。
  説明文(tagline・text)は読まない。
ID: 個別ページのURLの末尾が英数字ならそのまま(例 2026uchima、2026momas03、artist-project210)。
  日本語・記号を含む古いページ(「2019.4.6-5.19---ブラジル…」)はハッシュで短い英数字(「u<10桁>」)にする(URLが同じなら同じID)。
  リンクの無い古い企画展は「k<開始日 YYYYMMDD>」で、公式URLは企画展のページ。
個別: 開催中・開催予定だけ、開催概要の休館日・開館時間・観覧料・会場を読む。
過去分: 企画展のページに全件あるので --backfill でも追加の取得は無い。MOMASコレクション・アーティスト・プロジェクトの過去分は未対応。
共用ホストなので、取得は1日2〜4リクエストに抑える(ブロックされると県のほかの施設のページにも響きかねないため)。
"""
import hashlib
import re
import urllib.parse

import museum_common as mc

BASE = "https://pref.spec.ed.jp/momas/"
MUSEUM = {
    "slug": "momas", "name": "埼玉県立近代美術館", "short": "埼玉県立近代美術館", "pref": "埼玉県", "city": "さいたま市",
    "area": "北浦和", "address": "埼玉県さいたま市浦和区常盤9-30-1（北浦和公園内）",
    "official_url": BASE, "base_url": "https://pref.spec.ed.jp",
    "list_url": BASE + urllib.parse.quote("年間スケジュール"),
    "kind": "公立", "order": 175, "max_requests_per_run": 4, "detail_per_run": 2, "min_entries": 50,
    "source_note": "年間スケジュール・企画展のページと各展覧会ページ",
}
LIST = MUSEUM["list_url"]
KIKAKU = BASE + urllib.parse.quote("企画展")
FIXTURE_MAP = {LIST: "momas-schedule.html", KIKAKU: "momas-kikaku.html",
               BASE + "2026uchima": "momas-uchima.html"}


def _id(url: str) -> str | None:
    if not url.startswith(BASE):
        return None
    slug = url[len(BASE):].strip("/")
    if not slug or "/" in slug:
        return None
    if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", slug):
        return slug
    return "u" + hashlib.sha1(urllib.parse.unquote(slug).encode()).hexdigest()[:10]


def _norm_url(href: str) -> str:
    """リンクのURLを、日本語をパーセントエンコードした形にそろえる(同じページを同じIDにするため)。"""
    u = mc.absolute(BASE, href)
    p = urllib.parse.urlsplit(u)
    path = urllib.parse.quote(urllib.parse.unquote(p.path), safe="/-._~!$&'()*+,;=:@")
    return urllib.parse.urlunsplit((p.scheme, p.netloc, path, p.query, ""))


def _span(cls, s):
    m = re.search(rf'<(?:span|p|h3)[^>]*class="{cls}"[^>]*>(.*?)</(?:span|p|h3)>', s, re.S)
    return mc.clean_title(m.group(1)) if m else ""


def parse_schedule(html: str, today=None) -> list[mc.Entry]:
    out = []
    # 企画展等
    for art in re.findall(r'<article id="[^"]*" class="ys-exhibition-card[^"]*"[^>]*>(.*?)</article>', html or "", re.S):
        year = re.search(r'class="ys-date-block__year">\s*(\d{4})', art)
        mds = re.findall(r'class="ys-date-block__md">([\d.]+)</span>', art)
        a = re.search(r'<h3><a href="([^"]+)"[^>]*>(.*?)</a></h3>', art, re.S)
        category = _span("ys-exhibition-card__category", art) or None
        if not (year and len(mds) == 2 and a) or category == "公募展":
            continue
        url = _norm_url(a.group(1))
        eid = _id(url)
        if not eid:   # 館のページ以外へのリンク(県のページなど)
            continue
        ptext = f"{year.group(1)}.{mds[0]}～{mds[1]}"
        fee = re.search(r'<p class="ys-date-block__fee">(.*?)</p>', art, re.S)
        out.append(mc.Entry(id=eid, url=url, title=mc.clean_title(a.group(2)), period_text=ptext, category=category,
                            facts={"fee": mc.html_text(fee.group(1)) if fee else None},
                            need_detail=not mc.ended_by_text(ptext, today)))
    # MOMASコレクション
    for art in re.findall(r'<article id="[^"]*" class="ys-collection-card">(.*?)</article>', html or "", re.S):
        a = re.search(r'<h3 class="ys-collection-card__period"><a href="([^"]+)">(.*?)</a></h3>', art, re.S)
        if not a:
            continue
        url = _norm_url(a.group(1))
        eid = _id(url)
        ptext = mc.html_text(a.group(2))
        progs = [mc.clean_title(t) for t in re.findall(
            r'<div class="ys-collection-program">\s*<h3>(.*?)</h3>', art, re.S)]
        if not (eid and mc.periods.parse_range(ptext, today=today)):
            continue
        title = "MOMASコレクション" + (" " + "／".join(p for p in progs if p) if progs else "")
        out.append(mc.Entry(id=eid, url=url, title=title, period_text=ptext, category="MOMASコレクション",
                            need_detail=not mc.ended_by_text(ptext, today)))
    # アーティスト・プロジェクト
    for art in re.findall(r'<article id="[^"]*" class="ys-ap-card">(.*?)</article>', html or "", re.S):
        a = re.search(r'<h3><a href="([^"]+)"[^>]*>(.*?)</a></h3>', art, re.S)
        d = _span("ys-ap-card__date", art)
        if not (a and d):
            continue
        url = _norm_url(a.group(1))
        eid = _id(url)
        ptext, _, fee = d.partition("｜")
        if not eid:
            continue
        number = _span("ys-ap-card__number", art)
        title = " ".join(x for x in (number, mc.clean_title(a.group(2))) if x)
        out.append(mc.Entry(id=eid, url=url, title=title, period_text=ptext.strip(), category="アーティスト・プロジェクト",
                            facts={"fee": fee.strip() or None}, need_detail=not mc.ended_by_text(ptext, today)))
    return out


def parse_kikaku(html: str, today=None) -> list[mc.Entry]:
    out = []
    # 2017年度以降(ポスターのカード)
    for art in re.findall(r'<article class="momas-ex-card">(.*?)</article>', html or "", re.S):
        t = _span("momas-ex-card-title", art)
        d = _span("momas-ex-card-date", art)
        a = re.search(r'<a class="momas-ex-card-overlay" href="([^"]+)"', art)
        out.append((t, d, a.group(1) if a else None))
    # 2016年度以前(文字の一覧)
    for li in re.findall(r"<li>(.*?)</li>", html or "", re.S):
        if "momas-ex-old-title" not in li:
            continue
        a = re.search(r'<a class="momas-ex-old-link" href="([^"]+)"', li)
        out.append((_span("momas-ex-old-title", li), _span("momas-ex-old-date", li), a.group(1) if a else None))
    entries = []
    for title, ptext, href in out:
        if not (title and ptext):
            continue
        url = _norm_url(href) if href else KIKAKU
        eid = _id(url) if href else None
        if not eid:
            per = mc.periods.parse_period(ptext, today=today)
            if not per:
                continue
            eid, url = "k" + per["start"].replace("-", ""), KIKAKU
        entries.append(mc.Entry(id=eid, url=url, title=title, period_text=ptext, category="企画展",
                                need_detail=bool(href) and not mc.ended_by_text(ptext, today)))
    return entries


def list_entries(get, today, known=None):
    entries = parse_schedule(get(LIST), today)
    if not entries:
        raise ValueError("年間スケジュールに展覧会がありません(書式が変わった可能性)")
    ids = {e.id for e in entries}
    kikaku = parse_kikaku(get(KIKAKU), today)
    if not kikaku:
        raise ValueError("企画展のページに展覧会がありません(書式が変わった可能性)")
    for e in kikaku:
        if e.id in ids:   # 年間スケジュールにもある企画展は、スケジュールの方を使う(観覧料・区分がある)
            continue
        while e.id.startswith("k") and e.id in ids:   # 同じ日に始まる古い企画展が2つ
            e.id += "-2"
        ids.add(e.id)
        entries.append(e)
    return mc.ListResult(entries)


def parse_detail(html, entry=None, today=None):
    # 開催概要は「<span class="…-label">会期</span><span class="…-main">2026年…</span>」のように span で並ぶ。
    # span ごとに行を分けてから読む(見出しと値が1行につながらないように)
    facts = mc.overview_facts(mc.html_to_lines(re.sub(r"<span\b", "\n<span", html or "").replace("\n", "<br>")))
    if not facts.get("fee") and entry is not None:
        facts["fee"] = (entry.facts or {}).get("fee")   # 個別ページに観覧料の欄が無ければ一覧の値
    facts["title"] = None   # 一覧の展覧会名を使う
    return facts
