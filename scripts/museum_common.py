#!/usr/bin/env python3
"""館ごとのパーサー(scripts/museums/<slug>.py)が使う共通部品。ネットワークに触れない純粋関数だけ。

各館のパーサーは、一覧(サイトマップ・REST・RSS・一覧HTML)から Entry のリストを作り、
個別ページからは開催概要(会期・会場・休館日・開館時間・観覧料)だけを取り出す。説明文・画像は読み取らない。
"""

from __future__ import annotations

import html as htmllib
import re
import unicodedata
import urllib.parse
from dataclasses import dataclass, field

import periods

# 開催概要の見出し(館ごとの揺れをまとめる)。値は保存するキー
FIELD_LABELS = {
    "period": ("会期", "開催期間", "期間", "会　期"),
    "venue": ("会場", "展示室", "会　場", "開催場所"),
    "closed": ("休館日", "休室日", "休館", "休　館　日"),
    "hours": ("開館時間", "開室時間", "開場時間", "時間"),
    "fee": ("観覧料", "観覧料金", "入館料", "入場料", "料金", "チケット・観覧料", "観覧料（税込）", "観覧料(税込)"),
}
ALL_LABELS = {lab: key for key, labs in FIELD_LABELS.items() for lab in labs}
# 開催概要の欄の終わりとみなす見出し(これより先は読まない)
STOP_LABELS = ("主催", "共催", "後援", "協賛", "協力", "特別協力", "お問い合わせ", "問い合わせ", "チケット取扱い",
               "チケット販売", "前売券", "割引", "アクセス", "関連イベント", "関連プログラム", "展覧会公式サイト",
               "シェアする", "SHARE", "Share", "このページの先頭へ", "ページトップ", "PAGE TOP", "企画", "助成",
               "巡回", "展示替え", "出品リスト", "作品リスト", "音声ガイド", "図録", "グッズ",
               # 開館時間・休館日の後ろに続く案内(2026-12-27 監査で開館時間・休館日に混入していた見出し)
               "交通", "場所")
TEXT_LIMIT = {"venue": 120, "closed": 240, "hours": 240, "fee": 240}


@dataclass
class Entry:
    """一覧から取れた1件。period_text が無ければ個別ページ(detail)で補う。"""
    id: str
    url: str
    title: str | None = None
    period_text: str | None = None
    period_extra: str = ""
    category: str | None = None
    lastmod: str | None = None          # サイトマップの lastmod・REST の modified など(更新検知用)
    ref_year: int | None = None          # 年が省略された会期を補う年(一覧の年度など)
    facts: dict = field(default_factory=dict)   # 一覧から取れた venue/closed/hours/fee
    need_detail: bool = True             # 個別ページを取る必要があるか(一覧で足りる館は False)


@dataclass
class ListResult:
    entries: list[Entry]
    complete: bool = True               # 一覧を全部取れたか
    notes: list[str] = field(default_factory=list)
    # 正式なページができて置き換わった仮の記録(「今後の展覧会」の予告など)。館の側で明示したものだけ消す
    drop_ids: list[str] = field(default_factory=list)


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


_AMOUNT = re.compile(r"円|無料")


def _flatten_fee_table(m: re.Match) -> str:
    """料金表(1行目が列見出し、2行目以降が「区分の見出し＋金額」)を、行ごとに
    「一般：個人 1,000円／団体（20名以上） 900円」の1行にする。
    表をセルごとの行に分けると列見出し(個人・団体・当日・前売など)が金額から離れて落ちるため(2026-12-27 監査)。
    形が合わない表はそのまま返す(ほかの欄・ほかの館の読み取りを変えない)。"""
    tbl = m.group(0)
    if "円" not in tbl:
        return tbl
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", tbl, flags=re.S | re.I):
        rows.append([clean_title(c) for c in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", tr, flags=re.S | re.I)])
    rows = [r for r in rows if any(r)]
    if len(rows) < 2:
        return tbl
    head = rows[0]
    if any(_AMOUNT.search(c) for c in head) or sum(1 for c in head if c) < 2:
        return tbl
    out = []
    for r in rows[1:]:
        if len(r) == len(head):
            label, vals, cols = r[0], r[1:], head[1:]
        elif len(r) == len(head) + 1:   # 左上の空きセルが無い表
            label, vals, cols = r[0], r[1:], head
        else:
            return tbl
        if not label or _AMOUNT.search(label) or not any(_AMOUNT.search(v) for v in vals):
            return tbl
        cells = [f"{c} {v}".strip() for c, v in zip(cols, vals) if v]
        out.append(f"{label}：" + "／".join(cells))
    return "".join(f"<p>{htmllib.escape(x)}</p>" for x in out)


def html_to_lines(fragment: str) -> list[str]:
    """HTML を行のリストにする(script・style・コメントは捨てる。ブロック要素と<br>で改行)。
    列見出しのある料金表は、行ごとに区分と金額をまとめた1行にする(_flatten_fee_table)。"""
    s = re.sub(r"<!--.*?-->", " ", fragment or "", flags=re.S)
    s = re.sub(r"<(script|style|noscript|svg)\b[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<table\b[^>]*>.*?</table>", _flatten_fee_table, s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</?(p|div|li|ul|ol|dt|dd|dl|tr|td|th|table|h[1-6]|section|article|header|footer|span class=\"-period[^\"]*\")\b[^>]*>",
               "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = htmllib.unescape(s).replace("\xa0", " ").replace("　", " ")
    out = []
    for ln in s.split("\n"):
        ln = re.sub(r"[ \t\r\f\v]+", " ", ln).strip()
        if ln:
            out.append(ln)
    return out


def html_text(fragment: str) -> str:
    return " ".join(html_to_lines(fragment)).strip()


def clean_title(s: str) -> str:
    s = re.sub(r"<!--.*?-->", "", s or "", flags=re.S)  # コメントの中のタグで「-->」だけが残らないように先に消す
    s = htmllib.unescape(re.sub(r"<br\s*/?>", " ", s, flags=re.I))
    s = re.sub(r"<[^>]+>", "", s).replace("\xa0", " ").replace("　", " ")
    return re.sub(r"\s+", " ", s).strip()


def _label_of(line: str) -> tuple[str | None, str]:
    """行が見出し(「会期」「休館日：月曜日」など)なら (キー, 見出しの後ろの文字列)。"""
    t = line.strip()
    for lab in sorted(ALL_LABELS, key=len, reverse=True):
        if t == lab:
            return ALL_LABELS[lab], ""
        m = re.match(re.escape(lab) + r"\s*[:：|｜]\s*(.+)$", t)
        if m:
            return ALL_LABELS[lab], m.group(1).strip()
        # 「会期 2026年…」のように見出しと値が空白で続く形(値が数字・曜日で始まるときだけ)
        m = re.match(re.escape(lab) + r"\s+((?:[0-9０-９月火水木金土日毎原]|一般|当日|無料).+)$", t)
        if m:
            return ALL_LABELS[lab], m.group(1).strip()
    return None, ""


def _is_stop(line: str) -> bool:
    t = line.strip().rstrip("：:")
    # 住所・電話・URLの行から先は開催概要ではない(別会場の案内や説明文を拾わない)
    if re.match(r"^(〒|TEL|Tel|tel|電話)", t) or "http://" in t or "https://" in t:
        return True
    # 著作権表示(「©2023 …」「(C) …」)は欄の値ではない
    if re.match(r"^(©|Ⓒ|\(C\)|（C）)", t):
        return True
    return t in STOP_LABELS or any(t.startswith(s + "：") or t.startswith(s + ":") for s in STOP_LABELS)


def extract_fields(lines: list[str], start_at: int = 0, max_lines: int = 12, window: int | None = None) -> dict:
    """開催概要の見出しと値を拾う。{"period": [行...], "venue": [...], ...}。
    最初の「会期」見出しの位置から読み始め、止めの見出し(主催・お問い合わせ等)か max_lines で各欄を打ち切る。
    同じ欄が2回出たら最初のものを使う(説明文中の「会期」は見出し行ではないので拾わない)。
    window を渡すと、読み始めから window 行だけを見る(開催概要が冒頭の数行だけで、下に関連イベントの
    「時間」「会場」が続く館で、イベントの値を拾わないため)。"""
    out: dict[str, list[str]] = {}
    cur = None
    count = 0
    for ln in lines[start_at:(start_at + window) if window else None]:
        key, rest = _label_of(ln)
        if key:
            if key in out:
                cur = None
                continue
            cur, count = key, 0
            out[cur] = [rest] if rest else []
            continue
        if _is_stop(ln):
            cur = None
            continue
        if cur:
            if count >= max_lines:
                cur = None
                continue
            out[cur].append(ln)
            count += 1
    return out


def find_overview_start(lines: list[str]) -> int:
    """開催概要の欄の先頭らしい位置(見出し「会期」の行)。無ければ0。"""
    for i, ln in enumerate(lines):
        if _label_of(ln)[0] == "period":
            nxt = " ".join(lines[i:i + 3])
            if periods.parse_period(nxt) or re.search(r"\d{1,2}\s*月\s*\d{1,2}\s*日", nxt):
                return i
    return 0


def clip(lines: list[str] | None, limit: int) -> str | None:
    """欄の行を1つの文字列にまとめ、limit 字で切る(切ったら「…」)。注記の「※」行は2つまで。"""
    if not lines:
        return None
    kept, notes = [], 0
    for ln in lines:
        if ln.startswith(("※", "*", "＊")):
            notes += 1
            if notes > 2:
                continue
        kept.append(ln)
    s = " ".join(kept)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s*([（(])\s*", r"\1", s)
    s = re.sub(r"\s*([）)])", r"\1", s)
    if not s:
        return None
    return s if len(s) <= limit else s[:limit].rstrip() + "…"


# --- 欄の値の後始末(2026-12-27 監査: 開館時間などへの文章混入・観覧料の料金区分欠け) ---
# 料金表を _flatten_fee_table でまとめた行(「一般：個人 1,000円／団体 900円」)
_TABLE_ROW = re.compile(r"^[^：]{1,40}：.*(円|無料).*／")
_BARE_AMOUNT = re.compile(r"^[0-9０-９,，]+\s*円$")
# 区分の名前が無いまま金額が続く観覧料(「一般 1,400円 1,120円 1,120円 890円」)。どの金額が何の料金か読めない
_UNLABELED_FEE = re.compile(r"\d\s*円\s*[）)]?\s+[\d,]+\s*円")
# 関連イベント(講演会・ギャラリートーク等)の欄の言葉。開館時間・会場に入っていたらイベントの値を拾っている
_EVENT_WORDS = re.compile(r"定員|申込|申し込み|参加費|参加無料|整理券|ギャラリートーク|講演会|対談|鑑賞プログラム|"
                          r"解説します|日程\s*[:：]|手話通訳|予約制")
# 開館時間・休館日の値の後ろに続いてしまった別の案内(著作権表示・場所・交通・「詳しくはこちら」のリンク文字)
_TAIL = re.compile(r"\s*(?:©|Ⓒ|\(C\)|（C）|(?<!\S)場所\s|(?<!\S)交通\s|(?<!\S)\S*詳細はこちら|(?<!\S)詳しくは).*$", re.S)
_T = r"\d{1,2}\s*(?:時(?:\s*\d{1,2}\s*分)?|[:：]\s*\d{2})"
# 休館日の値の末尾に入った開館時間(「…年末年始(…)午前10時～午後5時（入館は、午後4時30分まで）」
# 「毎週月曜日 時間：10:00～20:00(入館は閉館の30分前まで…)」)。見出し「時間：」ごと開館時間へ移す
_HOURS_IN_CLOSED = re.compile(rf"(?:(?:開館|開室)?時間\s*[:：]\s*)?(?:午前\s*)?{_T}\s*[～〜~\-－–—ー]\s*(?:午後\s*)?{_T}\s*[（(](?:入館|入場)は[^）)]*[）)]$")
_FIRST_TIME = re.compile(r"^\D{0,2}?(午前|午後)?\s*(\d{1,2})\s*(?:[:：]\s*\d{2}|時)")


def _event_time(hours: str) -> bool:
    """開館時間が正午以降に始まる(「14:00-15:00」「18:00 定員…」)なら、イベントの時刻を拾っている。"""
    m = _FIRST_TIME.match(nfkc(hours))
    return bool(m) and (m.group(1) == "午後" or int(m.group(2)) >= 12)


def sanitize_facts(facts: dict) -> dict:
    """venue/closed/hours/fee の値から、別の欄の文章が混ざったものを落とす。混ざった部分だけ切れるものは切り、
    値そのものがイベント等のものなら None にする(公式ページで確認してもらう。推測で値を作らない)。
    観覧料は、区分の名前が無いまま金額が続くもの(どの金額が何の料金か読めない)を None にする。"""
    out = dict(facts)
    for k in ("hours", "closed"):
        v = out.get(k)
        if v:
            v = _TAIL.sub("", v).strip() or None
        out[k] = v
    closed = out.get("closed")
    if closed:
        m = _HOURS_IN_CLOSED.search(closed)
        if m:
            out["closed"] = closed[:m.start()].strip() or None
            if not out.get("hours"):
                out["hours"] = re.sub(r"^(?:開館|開室)?時間\s*[:：]\s*", "", m.group(0).strip())
    hours = out.get("hours")
    if hours and (_EVENT_WORDS.search(hours) or _event_time(hours)):
        out["hours"] = None
    venue = out.get("venue")
    if venue and _EVENT_WORDS.search(venue):
        out["venue"] = None
    fee = out.get("fee")
    if fee and _UNLABELED_FEE.search(nfkc(fee)):
        out["fee"] = None
    return out


def overview_facts(lines: list[str], window: int | None = None) -> dict:
    """個別ページの行から {period_text, period_extra, venue, closed, hours, fee} を作る。
    最後に sanitize_facts で混入・料金区分の欠けを落とす。window は extract_fields と同じ。"""
    f = extract_fields(lines, find_overview_start(lines), window=window)
    per = f.get("period") or []
    facts = {k: clip(f.get(k), TEXT_LIMIT[k]) for k in ("closed", "hours")}
    # 会場は最初の1行だけ(住所・アクセス案内・ナビの文字を拾わない)
    venue = [ln for ln in (f.get("venue") or [])[:1] if len(ln) <= 80]
    facts["venue"] = clip(venue, TEXT_LIMIT["venue"])
    # 観覧料は金額の書かれた行だけ、先頭から4行まで(割引・販売方法の注記は載せない)
    raw_fee = f.get("fee") or []
    fee = []
    table_seen = False
    for i, ln in enumerate(raw_fee):
        if ln.startswith(("※", "・", "*", "＊")):
            continue
        has_yen = re.search(r"円|無料", ln) and len(ln) <= 80
        # 「前売」「当日」「［平日］」のような短い見出しは、次の行が金額のときだけ残す
        is_head = len(ln) <= 8 and i + 1 < len(raw_fee) and re.search(r"円|無料", raw_fee[i + 1])
        if table_seen and (is_head or _BARE_AMOUNT.match(ln)):
            # 料金表のあとに同じ料金をスマートフォン用に並べ直した欄が続く館がある(国立工芸館)。二重に拾わない
            continue
        if _TABLE_ROW.match(ln):
            table_seen = True
        if has_yen or is_head:
            fee.append(ln)
        if sum(1 for x in fee if re.search(r"円|無料", x)) >= 4:
            break
    facts["fee"] = clip(fee, TEXT_LIMIT["fee"])
    # 「2027年10月9日(土)」「-」「12月19日(日)」のように会期が複数行に分かれた書き方をつなぐ
    if per and not periods.parse_range(per[0]) and len(per) > 1:
        for n in (2, 3):
            joined = " ".join(per[:n])
            if periods.parse_range(joined):
                per = [joined] + per[n:]
                break
    facts["period_text"] = per[0] if per else None
    facts["period_extra"] = "\n".join(per[1:6])
    return sanitize_facts(facts)


def slug_from_url(url: str, strip_ext: bool = True) -> str:
    """公式URLの末尾から館内で一意なIDを作る(英数字と . _ - だけ)。"""
    path = urllib.parse.urlsplit(url).path.rstrip("/")
    last = path.rsplit("/", 1)[-1]
    if strip_ext:
        last = re.sub(r"\.(html?|php)$", "", last)
    return re.sub(r"[^A-Za-z0-9._-]", "-", last)[:100] or "x"


def tentative(title: str) -> bool:
    return bool(re.search(r"[（(]\s*仮(称|題)\s*[）)]", title or ""))


def rss_items(xml: str) -> list[dict]:
    """RSS 2.0 の item を [{"title","link","pubDate"}] で返す(description は読まない)。"""
    out = []
    for block in re.findall(r"<item\b[^>]*>(.*?)</item>", xml or "", flags=re.S):
        def tag(name):
            m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, flags=re.S)
            if not m:
                return None
            v = m.group(1).strip()
            v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
            return htmllib.unescape(v).strip()
        out.append({"title": clean_title(tag("title") or ""), "link": tag("link") or "", "pubDate": tag("pubDate")})
    return out


def sitemap_urls(xml: str) -> list[tuple[str, str | None]]:
    """サイトマップの (loc, lastmod)。"""
    out = []
    for block in re.findall(r"<url>(.*?)</url>", xml or "", flags=re.S):
        loc = re.search(r"<loc>\s*(.*?)\s*</loc>", block, flags=re.S)
        lm = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", block, flags=re.S)
        if loc:
            out.append((htmllib.unescape(loc.group(1)), lm.group(1) if lm else None))
    return out


def absolute(base: str, href: str) -> str:
    return urllib.parse.urljoin(base, htmllib.unescape(href or ""))


def page_title(html: str, cut: str | None = None) -> str | None:
    """<title> の文字列。cut(「 | 」など)があれば、その前だけ。"""
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", flags=re.S | re.I)
    if not m:
        return None
    t = clean_title(m.group(1))
    if cut and cut in t:
        t = t.split(cut)[0].strip()
    return t or None


def og_title(html: str) -> str | None:
    m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', html or "", flags=re.I)
    return clean_title(m.group(1)) if m else None


def ended_by_text(period_text: str | None, today, ref_year: int | None = None) -> bool:
    """一覧の会期の文字列から、終わった展覧会か(終わっていれば個別ページを取らなくてよい)。"""
    if not period_text or today is None:
        return False
    p = periods.parse_period(period_text, ref_year, today)
    return bool(p and p["end"] and p["end"] < today.isoformat())
