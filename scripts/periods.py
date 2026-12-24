#!/usr/bin/env python3
"""会期の文字列を日付に直す共通パーサー(ネットワークに触れない純粋関数だけ)。

対応している書き方(館ごとの揺れ):
  2026年11月14日(土)～2027年3月28日(日)       年つき・曜日つき
  2027年4月24日(土)～8月22日(日)               終了の年を省略(開始と同じ年。終了が開始より前なら翌年)
  10月10日 ( 土 ) 〜 2027年1月10日 ( 日 )      開始の年を省略(終了と同じ年。開始が終了より後なら前年)
  2026.10.31（土）～ 2027.3.28（日）            ドット区切り
  2026.10.24 sat. - 01.17 sun.                  英語の曜日・終了の年を省略
  2026年10月24日[土]－2027年2月21日[日]        角カッコの曜日・全角ダッシュ
  2027.2.23 [火・祝] ー 5.30 [日]               長音記号の区切り
  2026年3月28日[土]― 2027年1月中旬予定          終了が日付でない(終了は None、原文は end_note に残す)
  ［前期］2026年10月28日（水）～12月14日（月）  前期・後期・第1部などのラベルつき(find_labeled_periods)
年がどこにも無い書き方は、呼び出し側が渡す ref_year(一覧の年度など)か、今日に一番近い年で補う。
日付として成り立たない値(2月30日など)は採らない。読めなければ None。
"""

from __future__ import annotations

import datetime
import re
import unicodedata

DASH = r"[～〜~\-－–—―ーｰ‐‑‒−─━?]"  # 「?」は古いページの文字化けした「〜」(国立新美術館の2007〜2009年)
SEP = r"\s*(?:" + DASH + r"|から)\s*>?\s*"  # 「～>」の打ち間違いも区切りとみなす
WEEKDAY = r"(?:\s*[（(\[［【]\s*[^）)\]］】]{1,12}?\s*[）)\]］】]|\s*(?:sun|mon|tue|wed|thu|fri|sat)\.?)?"
# 1つの日付: (年)?月日。年は「2026年」「2026.」「2026/」
DATE = (r"(?:(?P<{p}y>(?:19|20)\d\d)\s*[年./]\s*)?(?P<{p}m>\d{{1,2}})\s*[月./]\s*(?P<{p}d>\d{{1,2}})\s*日?")
RANGE_RE = re.compile(
    DATE.format(p="s") + WEEKDAY + SEP + DATE.format(p="e") + WEEKDAY, re.I)
# 終了が日だけの形(「2018年6月13日(水)～24日(日)」。終了は開始と同じ月)
RANGE_DAY_RE = re.compile(DATE.format(p="s") + WEEKDAY + SEP + r"(?P<ed>\d{1,2})\s*日" + WEEKDAY, re.I)
SINGLE_RE = re.compile(DATE.format(p="s") + WEEKDAY, re.I)
# 終了が日付でない形(「2027年1月中旬予定」「2027年春」「未定」)
OPEN_END_RE = re.compile(
    DATE.format(p="s") + WEEKDAY + r"\s*(?:" + DASH + r"|から)\s*(?P<note>(?:(?:19|20)\d\d\s*年\s*)?(?:\d{1,2}\s*月)?\s*"
    r"(?:上旬|中旬|下旬|頃|ごろ|予定|未定|春|夏|秋|冬)[^\s、。]*)", re.I)
LABEL_RE = re.compile(r"[［\[【〈<(（]?\s*(前期|中期|後期|第[一二三四五六七八九十\d]+(?:部|期|会期)|[ⅠⅡⅢⅣ]期|Part\s*\d)\s*(?:展示)?\s*[］\]】〉>)）]?\s*[:：]?")


ERA_BASE = {"令和": 2018, "平成": 1988, "昭和": 1925}


def _era_year(m) -> str:
    n = 1 if m.group(2) == "元" else int(m.group(2))
    return f"{ERA_BASE[m.group(1)] + n}年"


def norm(text: str) -> str:
    """全角数字・記号を半角に寄せ、空白をそろえる(「〜」「～」などの区切りは残す)。"""
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("　", " ").replace("\xa0", " ")
    t = re.sub(r"\((?:令和|平成|昭和)\s*(?:\d+|元)\s*年?\)", "", t)  # 「2027(令和9)年」「2003年(平成15年)」の和暦の注記
    t = re.sub(r"(?:令和|平成|昭和)\s*(?:\d+|元)\s*\(((?:19|20)\d\d)\)\s*年", r"\1年", t)  # 「平成19(2007)年」
    t = re.sub(r"(令和|平成|昭和)\s*(\d+|元)\s*年", _era_year, t)  # 和暦だけの年(「平成8年」)
    return re.sub(r"[ \t]+", " ", t)


def _mkdate(y: int | None, m: str, d: str) -> datetime.date | None:
    if y is None:
        return None
    try:
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def _nearest_year(m: int, d: int, today: datetime.date) -> int:
    """年の無い月日を、今日に一番近い年として補う。"""
    best = None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            cand = datetime.date(y, m, d)
        except ValueError:
            continue
        if best is None or abs((cand - today).days) < abs((best - today).days):
            best = cand
    return best.year if best else today.year


def _resolve(md: dict, ref_year: int | None, today: datetime.date | None):
    sy = int(md["sy"]) if md.get("sy") else None
    ey = int(md["ey"]) if md.get("ey") else None
    sm, sd, em, ed = int(md["sm"]), int(md["sd"]), int(md["em"]), int(md["ed"])
    if sy is None and ey is None:
        if ref_year is not None:
            sy = ref_year
        elif today is not None:
            sy = _nearest_year(sm, sd, today)
        else:
            return None
    if ey is None:
        ey = sy if (em, ed) >= (sm, sd) else sy + 1
    if sy is None:
        sy = ey if (sm, sd) <= (em, ed) else ey - 1
    s, e = _mkdate(sy, sm, sd), _mkdate(ey, em, ed)
    if not s or not e or e < s:
        return None
    if (e - s).days > 3 * 366:  # 3年を超える会期は読み違いとみなす(常設展示は対象外)
        return None
    return s, e


def parse_range(text: str, ref_year: int | None = None, today: datetime.date | None = None):
    """文字列の中の最初の「開始～終了」を (開始, 終了) で返す。読めなければ None。"""
    t = norm(text)
    for m in RANGE_RE.finditer(t):
        r = _resolve(m.groupdict(), ref_year, today)
        if r:
            return r
    if RANGE_RE.search(t):
        return None
    for m in RANGE_DAY_RE.finditer(t):
        md = dict(m.groupdict(), em=m["sm"], ey=m["sy"])
        r = _resolve(md, ref_year, today)
        if r:
            return r
    return None


def parse_period(text: str, ref_year: int | None = None, today: datetime.date | None = None) -> dict | None:
    """会期1つを {"start", "end", "end_note"} で返す(日付は YYYY-MM-DD)。
    範囲 → 終了が日付でない範囲(end=None, end_note=原文) → 1日だけ、の順に試す。読めなければ None。"""
    t = norm(text)
    r = parse_range(t, ref_year, today)
    if r:
        return {"start": r[0].isoformat(), "end": r[1].isoformat(), "end_note": None}
    if RANGE_RE.search(t) or RANGE_DAY_RE.search(t):
        return None  # 範囲の形なのに日付として成り立たない(長すぎる・逆順など)。1日だけと読み違えない
    m = OPEN_END_RE.search(t)
    if m:
        y = int(m["sy"]) if m["sy"] else (ref_year if ref_year is not None else
                                          (_nearest_year(int(m["sm"]), int(m["sd"]), today) if today else None))
        s = _mkdate(y, m["sm"], m["sd"])
        if s:
            return {"start": s.isoformat(), "end": None, "end_note": m["note"].strip()}
    m = SINGLE_RE.search(t)
    if m and (m["sy"] or ref_year is not None or today is not None):
        y = int(m["sy"]) if m["sy"] else (ref_year if ref_year is not None else _nearest_year(int(m["sm"]), int(m["sd"]), today))
        s = _mkdate(y, m["sm"], m["sd"])
        if s:
            return {"start": s.isoformat(), "end": s.isoformat(), "end_note": None}
    return None


def find_labeled_periods(text: str, base_year: int | None = None, today: datetime.date | None = None) -> list[dict]:
    """「前期」「後期」「第1部」などのラベルつき会期を、出てきた順に [{"label", "start", "end"}] で返す。
    年の省略はラベルの無い本会期の開始年(base_year)で補う。同じラベル・同じ日付の重複は1つにまとめる。"""
    t = norm(text)
    out, seen = [], set()
    for line in re.split(r"[\n。／]|(?=[［\[【](?:前期|中期|後期|第))|[、,/]\s*(?=(?:前期|中期|後期|第[一二三四五六七八九十\d]+(?:部|期|会期))\s*(?:展示)?\s*[:：]?)", t):
        lm = LABEL_RE.search(line)
        if not lm:
            continue
        rest = line[lm.end():]
        r = parse_range(rest, base_year, today)
        if not r:
            continue
        label = lm.group(1).replace(" ", "")
        key = (label, r[0], r[1])
        if key in seen:
            continue
        seen.add(key)
        out.append({"label": label, "start": r[0].isoformat(), "end": r[1].isoformat()})
    return out


def build_periods(main_text: str, extra_text: str = "", ref_year: int | None = None,
                  today: datetime.date | None = None) -> dict | None:
    """会期欄(main_text)と、その周辺の前期・後期の記述(extra_text)から保存用の会期をまとめて返す。
    {"start", "end", "end_note", "parts": [{"label","start","end"}], "text": 会期の原文(1行・200字まで)}。
    本会期が読めなければ、ラベルつき会期の最初と最後で補う。どれも無ければ None。"""
    main = parse_period(main_text, ref_year, today)
    if main and LABEL_RE.match(norm(main_text).strip()):
        main = None  # 会期欄の先頭が「前期」などのラベルなら、それは本会期ではない(ラベルつき会期から作る)
    base_year = int(main["start"][:4]) if main else ref_year
    parts = find_labeled_periods(main_text + "\n" + extra_text, base_year, today)
    if not main and parts:
        main = {"start": min(p["start"] for p in parts), "end": max(p["end"] for p in parts), "end_note": None}
    if not main:
        return None
    # 本会期の外に出るラベル(別の展覧会の前期・後期を拾ったもの)は捨てる
    if main["end"]:
        parts = [p for p in parts if main["start"] <= p["start"] and p["end"] <= main["end"]]
    first_line = next((ln for ln in (main_text or "").replace("\u3000", " ").split("\n") if ln.strip()), "")
    return {"start": main["start"], "end": main["end"], "end_note": main["end_note"], "parts": parts,
            "text": re.sub(r"\s+", " ", first_line).strip()[:200]}
