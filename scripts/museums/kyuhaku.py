"""九州国立博物館(太宰府)。

一覧: 展示室年間スケジュール /exhibition/exhibition_schedule.html の1ページだけ(3階の特別展と4階の文化交流展示室)。1リクエスト。
  各展示(div.entry.t-schedule)に、区分(h5)・展示名(h3。ルビつき)・会期と展示室(p.mb-3)・個別ページへのリンクが載る。
  HTMLコメントの中に古いリンクやチラシが残っているので、コメントは先に捨てる。説明文の段落は読まない。
  会期は和暦(「令和8年10月31日(土)~令和9年1月11日(月・祝)」。periods.norm が西暦に直す)。
  展示名のふりがな: <rt> のルビと、「科学(かがく)の眼(め)」のように括弧で書いたひらがなのふりがなを捨てる。
  入れる範囲(判断点。2026-12-27 の実装報告に記載): 3階の特別展と、4階の文化交流展示室で会期を区切って開く展示
  (区分「特集展示」「新春特別公開」「文化交流展示室」(新収品展など))。区分(category)で特別展と区別できる。
  4階の展示は会場を「文化交流展示室 <展示室>」とする。
  入れないもの: 「きゅーはくツアー」(文化交流展示室全体を回る周遊の企画で、展示室の展示ではない。区分に「ツアー」を含むもの)。
  INCLUDE_4F を False にすると特別展だけになる。
ID: 個別ページのファイル名の末尾(exhibition_s78.html → 「s78」、exhibition_pre204.html → 「pre204」)。
  個別ページがまだ無い特別展は、チラシのフォルダ名(img/s_79/ → 「s79」。個別ページができても同じIDになる)。
  どちらも無いものは「x<開始日 YYYYMMDD>」。公式URLは年間スケジュール。
個別: 開催中・開催予定だけ、開催情報の休館日・開館時間・観覧料を読む(「開館時間：」「観覧料（当日券）」のような見出しの揺れを直してから)。
過去分: 過去の展覧会の一覧ページがサイト内のリンクで見つからなかったため取り込んでいない(URLの推測はしない)。
"""
import re

import museum_common as mc

MUSEUM = {
    "slug": "kyuhaku", "name": "九州国立博物館", "short": "九州国立博物館", "pref": "福岡県", "city": "太宰府市",
    "area": "太宰府", "address": "福岡県太宰府市石坂4-7-2",
    "official_url": "https://www.kyuhaku.jp/", "base_url": "https://www.kyuhaku.jp",
    "list_url": "https://www.kyuhaku.jp/exhibition/exhibition_schedule.html",
    "kind": "国立", "order": 115, "max_requests_per_run": 4, "detail_per_run": 2, "min_entries": 2,
    "source_note": "展示室年間スケジュールと各展示ページ",
}
LIST = MUSEUM["list_url"]
INCLUDE_4F = True
FOURTH_FLOOR = ("特集展示", "新春特別公開", "文化交流展示室")
FIXTURE_MAP = {LIST: "kyuhaku-schedule.html",
               "https://www.kyuhaku.jp/exhibition/exhibition_s78.html": "kyuhaku-s78.html",
               "https://www.kyuhaku.jp/exhibition/exhibition_pre204.html": "kyuhaku-pre204.html"}
PAGE_RE = re.compile(r'href="(https://www\.kyuhaku\.jp/exhibition/exhibition_([a-z]+\d+)\.html)"')
FLYER_RE = re.compile(r'href="https://www\.kyuhaku\.jp/exhibition/img/s_(\d+)/')
FURIGANA_RE = re.compile(r"[(（][ぁ-ゖー・\s]+[)）]")


def clean_name(fragment: str) -> str:
    s = re.sub(r"<(rt|rp)\b[^>]*>.*?</\1>", "", fragment or "", flags=re.S | re.I)
    s = FURIGANA_RE.sub("", mc.clean_title(s))
    return re.sub(r"\s+", " ", s).strip()


def parse_schedule(html: str, today=None) -> list[mc.Entry]:
    html = re.sub(r"<!--.*?-->", "", html or "", flags=re.S)
    out = []
    for blk in re.split(r'<div class="entry col-12 t-schedule"', html)[1:]:
        h5 = re.search(r"<h5[^>]*>(.*?)</h5>", blk, re.S)
        h3 = re.search(r"<h3[^>]*>(.*?)</h3>", blk, re.S)
        p = re.search(r'<p class="mb-3">(.*?)</p>', blk, re.S)
        if not (h5 and h3 and p):
            continue
        category = mc.clean_title(h5.group(1))
        if category == "特別展":
            fourth = False
        elif category in FOURTH_FLOOR and INCLUDE_4F:
            fourth = True
        else:
            continue   # きゅーはくツアーなど
        line = mc.html_text(p.group(1))
        m = re.match(r"(.*?[日)）])\s*([A-ZＡ-Ｚ]室.*)?$", line)
        ptext, room = (m.group(1), m.group(2)) if m else (line, None)
        per = mc.periods.parse_period(ptext, today=today)
        if not per:
            continue
        page = PAGE_RE.search(blk)
        flyer = FLYER_RE.search(blk)
        if page:
            eid, url, need = page.group(2), page.group(1), not mc.ended_by_text(ptext, today)
        elif flyer and not fourth:
            eid, url, need = f"s{int(flyer.group(1))}", LIST, False
        else:
            eid, url, need = "x" + per["start"].replace("-", ""), LIST, False
        venue = f"文化交流展示室 {room}".strip() if fourth else None
        out.append(mc.Entry(id=eid, url=url, title=clean_name(h3.group(1)), period_text=ptext, category=category,
                            facts={"venue": venue}, need_detail=need))
    return out


def list_entries(get, today, known=None):
    entries = parse_schedule(get(LIST), today)
    if not entries:
        raise ValueError("展示室年間スケジュールに展示がありません(書式が変わった可能性)")
    seen, uniq = set(), []
    for e in entries:
        if e.id in seen:
            continue
        seen.add(e.id)
        uniq.append(e)
    return mc.ListResult(uniq)


def _norm_label(line: str) -> str:
    t = line.strip()
    if re.fullmatch(r"(開館時間|休館日|会期|会場)\s*[:：]", t):
        return t.rstrip(":：").strip()
    if re.match(r"観覧料\s*[（(【]", t) and len(t) <= 30:
        return "観覧料"
    return line


def _fee(lines: list[str]) -> str | None:
    """観覧料の欄: 「一　般」「2,000円」「高校生以下・18歳未満」「無料」のような区分と金額の行を、注記(*・＊・※)か文の行まで。"""
    try:
        i = lines.index("観覧料")
    except ValueError:
        return None
    kept = []
    for ln in lines[i + 1:i + 13]:
        if ln.startswith(("*", "＊", "※")) or "。" in ln or mc._label_of(ln)[0] or mc._is_stop(ln):
            break
        if len(ln) <= 30:
            kept.append(ln)
    return mc.clip(kept, mc.TEXT_LIMIT["fee"]) if any(re.search(r"円|無料", x) for x in kept) else None


def parse_detail(html, entry=None, today=None):
    lines = [_norm_label(ln) for ln in mc.html_to_lines(html)]
    facts = mc.overview_facts(lines)
    facts["fee"] = _fee(lines) or facts.get("fee")
    facts["venue"] = (entry.facts or {}).get("venue") if entry else None   # 会場は一覧の展示室にそろえる
    facts["title"] = None   # 一覧の展示名を使う
    return facts
