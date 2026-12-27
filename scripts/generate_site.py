#!/usr/bin/env python3
"""data/exhibitions/*/*.json から docs/ 一式を生成する静的サイトジェネレータ(展覧会ポチ tenrankai.netaful.jp)。

100均ポチ・キャンペーンポチの骨格(ページ外枠・CSS・広告枠・検索・パンくず・sitemap・robots・feed.json)を踏襲。
ページ: トップ(今週末行ける・もうすぐ終わる・これから始まる)・開催中・これから・個別(/ex/<館>/<ID>/)・
館別・都道府県別・月別(開幕月/終了月)・検索・このサイトについて。

表示するのは事実(展覧会名・館名・会期・会場・休館日・開館時間・観覧料の要点・公式リンク)だけ。公式の説明文と画像は載せない。
読者の表示時に公式サイトへは問い合わせない(すべて生成時に書き出す)。
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from crawl import load_all, load_museums  # noqa: E402
from fileio import atomic_write_text  # noqa: E402

CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
JST = datetime.timezone(datetime.timedelta(hours=9))
DOCS = ROOT / "docs"
WEEKDAYS = "月火水木金土日"

PREF_SLUGS = {"東京都": "tokyo", "神奈川県": "kanagawa", "埼玉県": "saitama", "千葉県": "chiba", "茨城県": "ibaraki",
              "栃木県": "tochigi", "群馬県": "gunma", "山梨県": "yamanashi", "愛知県": "aichi", "京都府": "kyoto",
              "大阪府": "osaka", "石川県": "ishikawa", "兵庫県": "hyogo", "奈良県": "nara", "福岡県": "fukuoka"}

SERIES_INDEX_HTML = (
    '<nav class="sites"><span class="lbl">ポチシリーズ一覧：</span>\n'
    '<a href="https://pochi.netaful.jp/">ポチフル</a>\n</nav>'
)

AI_TRAINING_BOTS = ["GPTBot", "CCBot", "Google-Extended", "Applebot-Extended", "anthropic-ai", "ClaudeBot",
                    "Bytespider", "meta-externalagent", "cohere-training-data-crawler", "Diffbot", "Omgilibot"]

MUSEUMS: dict[str, dict] = {}


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def safe_http_url(url) -> str:
    if not isinstance(url, str):
        return ""
    u = url.strip()
    return u if re.match(r"https?://", u, re.I) and not re.search(r"[\x00-\x20]", u) else ""


def site_url() -> str:
    return CONFIG.get("site_url", "")


def has_asset(name: str) -> bool:
    return (DOCS / "assets" / name).is_file()


# ---------------------------------------------------------------------------
# 日付と状態
# ---------------------------------------------------------------------------

def d(s: str | None) -> datetime.date | None:
    return datetime.date.fromisoformat(s) if s else None


def jp(dt: datetime.date, year: bool = True) -> str:
    w = WEEKDAYS[dt.weekday()]
    return f"{dt.year}年{dt.month}月{dt.day}日（{w}）" if year else f"{dt.month}月{dt.day}日（{w}）"


def period_label(ex: dict) -> str:
    s, e = d(ex["start"]), d(ex.get("end"))
    if e:
        return f"{jp(s)}～{jp(e, year=e.year != s.year)}"
    return f"{jp(s)}～{ex.get('end_note') or '終了日は公式サイトで確認'}"


YEAR_GAP_DAYS = 330   # 今日からこれより離れた日付には年を付ける(月日だけだと何年か紛らわしいため)


def period_html(ex: dict, today: datetime.date) -> str:
    """一覧・表・個別ページ上部の会期(エスケープ済みHTML)。例 10/24（土）～1/17（日）。
    年は紛らわしいときだけ、曜日は終わっていない展覧会だけに付ける。SEARCH_JS の per() と同じ決まり(直すときは両方)。"""
    s, e = d(ex["start"]), d(ex.get("end"))
    ended = status(ex, today) == "ended"

    def far(x):
        return abs((x - today).days) > YEAR_GAP_DAYS

    def day(x, year):
        y = f"<i>{x.year}/</i>" if year else ""
        w = "" if ended else f"<i>（{WEEKDAYS[x.weekday()]}）</i>"
        return f'<span class="dt">{y}<b>{x.month}/{x.day}</b>{w}</span>'
    s_year = ended or far(s)
    tail = day(e, (e.year != s.year) if ended else far(e)) if e else esc(ex.get("end_note") or "")
    return f'<span class="per">{day(s, s_year)}<i class="to">～</i>{tail}</span>'


def status(ex: dict, today: datetime.date) -> str:
    """'current' 開催中 / 'upcoming' 開催予定 / 'ended' 終了。"""
    s, e = d(ex["start"]), d(ex.get("end"))
    if s > today:
        return "upcoming"
    if e and e < today:
        return "ended"
    return "current"


def badge(ex: dict, today: datetime.date) -> tuple[str, str]:
    st = status(ex, today)
    if st == "upcoming":
        n = (d(ex["start"]) - today).days
        return "up", ("明日から" if n == 1 else f"あと{n}日で開幕" if n <= 30 else f"{d(ex['start']).month}月{d(ex['start']).day}日から")
    if st == "ended":
        return "end", "終了"
    e = d(ex.get("end"))
    if e:
        n = (e - today).days
        if n == 0:
            return "last", "今日まで"
        if n <= int(CONFIG.get("ending_soon_days", 14)):
            return "last", f"あと{n}日"
    return "now", "開催中"


def weekend(today: datetime.date) -> tuple[datetime.date, datetime.date]:
    """今週末(土・日)。日曜は今日だけ、土曜は今日と明日。"""
    wd = today.weekday()
    if wd == 6:
        return today, today
    sat = today + datetime.timedelta(days=5 - wd)
    return sat, sat + datetime.timedelta(days=1)


def open_on(ex: dict, a: datetime.date, b: datetime.date) -> bool:
    """[a, b] のどこかで会期に入っているか(休館日は考えない)。"""
    s, e = d(ex["start"]), d(ex.get("end"))
    return s <= b and (e is None or e >= a)


def ex_path(ex: dict) -> str:
    return f"ex/{ex['museum']}/{ex['id']}/"


def museum_of(ex: dict) -> dict:
    return MUSEUMS.get(ex["museum"]) or {"slug": ex["museum"], "name": ex["museum"], "pref": "", "city": ""}


def lastmod(ex: dict) -> str:
    return ex.get("updated_on") or ex.get("first_seen") or ex["start"]


def sort_by_end(items):
    return sorted(items, key=lambda x: (x.get("end") or "9999", x["start"], x["museum"], x["id"]))


def sort_by_start(items, reverse=False):
    return sorted(items, key=lambda x: (x["start"], x.get("end") or "9999", x["museum"], x["id"]), reverse=reverse)


# ---------------------------------------------------------------------------
# CSS・広告・外枠(100均ポチと同じ骨格)
# ---------------------------------------------------------------------------

CSS = """
:root { --bg: #f8f7f6; --card: #ffffff; --text: #1f1d1d; --muted: #66605f; --accent: __ACCENT__; --line: #e6e1df; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #151313; --card: #1f1c1c; --text: #ece8e7; --muted: #a39b99; --line: #393433; --accent: __ACCENT_DARK__; }
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--text); font-family: "Hiragino Sans", "Noto Sans JP", sans-serif; line-height: 1.6; }
a { color: inherit; }
header { padding: 24px 16px 12px; max-width: 980px; margin: 0 auto; }
header h1 a, header .site-title a { text-decoration: none; font-size: 22px; display: inline-flex; align-items: center; gap: 8px; }
header h1 img, header .site-title img { width: 44px; height: 44px; }
header .site-title { font-size: 2em; font-weight: 700; }
header p { color: var(--muted); font-size: 13px; margin-top: 4px; }
nav.gnav { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
nav.gnav a { text-decoration: none; padding: 5px 12px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--card); font-size: 13px; }
nav.gnav a:hover { border-color: var(--accent); }
nav.crumbs { font-size: 12px; color: var(--muted); margin-top: 8px; }
nav.crumbs a { text-decoration: none; color: var(--accent); }
.sites { margin-top: 10px; display: flex; gap: 8px; flex-wrap: wrap; align-items: baseline; }
.sites .lbl { font-size: 12px; color: var(--muted); }
.sites a { font-size: 12px; padding: 3px 10px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--card); text-decoration: none; }
main { max-width: 980px; margin: 0 auto; padding: 8px 16px 48px; }
h2, h1.pt { font-size: 18px; padding-left: 10px; border-left: 4px solid var(--accent); margin: 24px 0 12px; }
.lead { color: var(--muted); font-size: 13px; margin: 4px 0 10px; }
.grid { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); }
.item { display: block; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px;
  text-decoration: none; }
.item:hover { border-color: var(--accent); }
.item .mu { font-size: 12px; color: var(--muted); }
.item .t { font-size: 15px; font-weight: 600; margin-top: 2px; display: -webkit-box; -webkit-line-clamp: 3;
  -webkit-box-orient: vertical; overflow: hidden; }
.item .p, .detail .p { margin-top: 6px; font-size: 16px; }
.item .p .b, .detail .p .b { vertical-align: 2px; }
.per { font-variant-numeric: tabular-nums; }
.per .dt { white-space: nowrap; }
.per b { font-weight: 600; }
.per i { font-style: normal; font-size: .75em; color: var(--muted); }
.per i.to { font-size: .85em; margin: 0 4px; }
.b { display: inline-block; font-size: 11px; font-weight: 700; padding: 1px 8px; border-radius: 999px; margin-right: 6px;
  vertical-align: 1px; border: 1px solid var(--accent); color: var(--accent); }
.b.last { background: var(--accent); color: var(--card); }
.b.end { border-color: var(--line); color: var(--muted); }
@media (prefers-color-scheme: dark) { .b.last { color: #151313; } }
.tag { font-size: 11px; color: var(--muted); border: 1px solid var(--line); border-radius: 4px; padding: 0 5px; margin-left: 4px; }
.more { margin: 14px 0; font-size: 14px; }
.more a { color: var(--accent); }
.monthlist { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
.monthlist a { text-decoration: none; padding: 8px 12px; background: var(--card); border: 1px solid var(--line);
  border-radius: 8px; font-size: 13px; }
.monthlist a:hover { border-color: var(--accent); }
.monthlist .n { color: var(--muted); font-size: 12px; margin-left: 6px; }
.tablewrap { overflow-x: auto; background: var(--card); border: 1px solid var(--line); border-radius: 10px; }
table.list { width: 100%; border-collapse: collapse; font-size: 13px; }
table.list th, table.list td { border-bottom: 1px solid var(--line); text-align: left; padding: 7px 8px; vertical-align: top; }
table.list th { color: var(--muted); font-weight: 500; white-space: nowrap; background: var(--bg); }
table.list td.d { white-space: nowrap; }
table.list .per i { font-size: .9em; }
table.list a { color: var(--accent); text-decoration: none; }
.detail { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 20px; margin-top: 12px; }
.detail h1 { font-size: 21px; line-height: 1.45; }
.detail .mu { font-size: 14px; color: var(--muted); margin-bottom: 6px; }
.detail .mu a { color: var(--accent); }
.detail h2 { margin: 18px 0 6px; font-size: 15px; padding: 0; border: 0; }
.detail table.facts { border-collapse: collapse; font-size: 14px; margin-top: 12px; width: 100%; }
.detail table.facts th, .detail table.facts td { border-bottom: 1px solid var(--line); text-align: left; padding: 8px 4px;
  vertical-align: top; }
.detail table.facts th { color: var(--muted); font-weight: 500; width: 7.5em; white-space: nowrap; }
.detail .note { font-size: 12px; color: var(--muted); margin-top: 8px; }
.detail a { color: var(--accent); }
.official { display: inline-block; margin-top: 14px; padding: 9px 18px; border-radius: 8px; border: 1px solid var(--accent);
  text-decoration: none; font-size: 14px; }
.searchbox { margin: 12px 0; }
.searchbox input { width: 100%; font-size: 15px; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--line);
  background: var(--card); color: var(--text); font-family: inherit; }
.filters { display: flex; gap: 12px; flex-wrap: wrap; font-size: 13px; margin: 6px 0; }
.filters select { font-size: 13px; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--line); background: var(--card);
  color: var(--text); }
#search-status { font-size: 12px; color: var(--muted); margin: 6px 0; }
.about-body p { margin-top: 10px; font-size: 14px; }
.about-body a { color: var(--accent); }
.about { max-width: 980px; margin: 40px auto 0; padding: 20px 16px 0; border-top: 1px solid var(--line);
  color: var(--muted); font-size: 13px; line-height: 1.9; }
.about h2 { font-size: 14px; border-left-width: 3px; margin-bottom: 8px; color: var(--text); }
.about a { color: var(--accent); }
.empty { color: var(--muted); font-size: 14px; padding: 12px 0; }
footer { max-width: 980px; margin: 0 auto; padding: 16px; color: var(--muted); font-size: 12px; border-top: 1px solid var(--line); }
footer a { color: inherit; }
/* 手動のAdSense広告枠。設定が空の間は何も出力しない(width:100%必須、未充填は畳む) */
.ad-slot { width: 100%; max-width: 960px; margin: 16px auto; background: var(--card); border: 1px solid var(--line);
  border-radius: 10px; padding: 12px; text-align: center; }
.ad-slot:has(ins[data-ad-status="unfilled"]) { display: none; }
.grid > .ad-slot { max-width: none; margin: 0; }
"""


def build_css() -> str:
    return (CSS.replace("__ACCENT__", CONFIG.get("site_accent") or "#8E3B46")
            .replace("__ACCENT_DARK__", CONFIG.get("site_accent_dark") or "#E8A0AA"))


ADS_EVERY = 12
ADS_MAX_PER_GRID = 3


def render_ad_slot() -> str:
    """手動設置のディスプレイ広告。adsense_client_id / adsense_ad_slot のどちらかが空なら何も出さない。"""
    ad_slot = CONFIG.get("adsense_ad_slot", "")
    adsense_id = CONFIG.get("adsense_client_id", "")
    if not ad_slot or not adsense_id:
        return ""
    return f"""<div class="ad-slot">
<ins class="adsbygoogle" style="display:block" data-ad-client="{esc(adsense_id)}" data-ad-slot="{esc(ad_slot)}"
     data-ad-format="rectangle" data-full-width-responsive="true"></ins>
</div>"""


AD_JS = """
<script>
function syncAds() {
  document.querySelectorAll("ins[data-ad-slot]").forEach(function (ins) {
    if (ins.dataset.pushed) return;
    if (ins.offsetParent === null) { ins.classList.remove("adsbygoogle"); return; }
    ins.classList.add("adsbygoogle");
    ins.dataset.pushed = "1";
    (window.adsbygoogle = window.adsbygoogle || []).push({});
  });
}
syncAds();
</script>
"""


def disclosure_text() -> str:
    """フッター開示文(ポチ共通の統一文。2026-11-23)。実際に使っているものだけを書く。"""
    ads = bool(CONFIG.get("adsense_client_id"))
    ga = bool(CONFIG.get("ga_measurement_id"))
    if ads and ga:
        return "当サイトはGoogle AdSenseを掲載し、Googleアナリティクスを使っています。いずれもCookieを使うことがあります。"
    if ga:
        return "Googleアナリティクス（Cookie）を利用しています。"
    if ads:
        return "当サイトはGoogle AdSenseを掲載しています。Cookieを使うことがあります。"
    return ""


GNAV = ('<nav class="gnav"><a href="/">今週末・もうすぐ終わる</a><a href="/current/">開催中</a><a href="/upcoming/">これから</a>'
        '<a href="/museums/">館別</a><a href="/pref/">都道府県別</a><a href="/month/">月別</a><a href="/search/">検索</a>'
        '<a href="/about/">このサイトについて</a></nav>')


def page_shell(title: str, description: str, body: str, path: str, extra_head: str = "",
               header_ad: bool = False, is_top: bool = False) -> str:
    canonical = site_url() + path
    page_title = (f'{esc(title)}｜{esc(CONFIG["site_title"])}' if title != CONFIG["site_title"]
                  else esc(CONFIG.get("top_title") or title))
    ga_id = CONFIG.get("ga_measurement_id")
    ga_tag = ""
    if ga_id:  # 未設定(空)の間はタグを出さない
        ga_tag = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={esc(ga_id)}"></script>\n'
                  "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
                  f"gtag('js',new Date());gtag('config','{esc(ga_id)}');</script>")
    adsense_id = CONFIG.get("adsense_client_id", "")
    adsense_tag = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                   f'adsbygoogle.js?client={esc(adsense_id)}" crossorigin="anonymous"></script>' if adsense_id else "")
    ad_js = AD_JS if adsense_id and CONFIG.get("adsense_ad_slot") else ""
    header_ad_html = render_ad_slot() if header_ad else ""

    logo_img = '<img src="/assets/logo.png" alt="" width="44" height="44">' if has_asset("logo.png") else ""
    icon_tags = []
    if has_asset("favicon.png"):
        icon_tags.append('<link rel="icon" type="image/png" sizes="96x96" href="/assets/favicon.png">')
    if has_asset("apple-touch-icon.png"):
        icon_tags.append('<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">')
    ogp_tags = []
    if has_asset("ogp.jpg"):
        ogp_tags = [f'<meta property="og:image" content="{esc(site_url())}assets/ogp.jpg">',
                    '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
                    '<meta name="twitter:card" content="summary_large_image">']

    related = CONFIG.get("related_sites") or []
    links = "\n".join(f'<a href="{esc(s["url"])}">{esc(s["name"])}'
                      + (f'<span class="lbl"> {esc(s["desc"])}</span>' if s.get("desc") else "") + "</a>"
                      for s in related)
    related_html = f'<nav class="sites"><span class="lbl">関連サイト</span>\n{links}\n</nav>' if related else ""
    disclosure = disclosure_text()
    site_name = f'<a href="/">{logo_img}{esc(CONFIG["site_title"])}</a>'
    site_head = f"<h1>{site_name}</h1>" if is_top else f'<div class="site-title">{site_name}</div>'

    out = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page_title}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
{ga_tag}
{adsense_tag}
{chr(10).join(icon_tags)}
<meta property="og:type" content="website">
<meta property="og:title" content="{page_title}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="{esc(CONFIG['site_title'])}">
<meta property="og:locale" content="ja_JP">
{chr(10).join(ogp_tags)}
<style>{build_css()}</style>
{extra_head}
</head>
<body>
<header>
{site_head}
<p>{esc(CONFIG["site_tagline"])}</p>
{GNAV}
</header>
{header_ad_html}
<main>
{body}
</main>
<footer>
会期・休館日・開館時間・観覧料は、各館の公式サイトから取得した時点のものです。変更や日時指定予約がある場合があります。お出かけの前に必ず公式サイトでご確認ください。
当サイトは各美術館・博物館とは関係のない非公式サイトです。
{disclosure}
｜ <a href="/about/">このサイトについて</a>
{related_html}
{SERIES_INDEX_HTML}
</footer>
{ad_js}
</body>
</html>
"""
    if adsense_id:
        out = re.sub(r'<a (?![^>]*data-google-vignette)', '<a data-google-vignette="false" ', out)
    return out


def breadcrumb_ld(crumbs: list[tuple[str, str]]) -> str:
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": site_url() + p}
                                for i, (n, p) in enumerate(crumbs, 1)]}
    return ('<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
            + "</script>")


def breadcrumb_nav(crumbs: list[tuple[str, str]]) -> str:
    parts = [f'<a href="/{esc(p)}">{esc(n)}</a>' for n, p in crumbs[:-1]]
    if crumbs:
        parts.append(f'<span aria-current="page">{esc(crumbs[-1][0])}</span>')
    return '<nav class="crumbs" aria-label="パンくずリスト">' + " &gt; ".join(parts) + "</nav>"


def list_page(title: str, h1: str, description: str, path: str, crumbs, body: str, lead: str = "") -> str:
    lead_html = f'<p class="lead">{esc(lead)}</p>' if lead else ""
    inner = f'<h1 class="pt">{esc(h1)}</h1>\n{breadcrumb_nav(crumbs)}\n{lead_html}\n{body}'
    return page_shell(title, description, inner, path, extra_head=breadcrumb_ld(crumbs), header_ad=True)


# ---------------------------------------------------------------------------
# 部品
# ---------------------------------------------------------------------------

def render_card(ex: dict, today: datetime.date) -> str:
    cls, label = badge(ex, today)
    m = museum_of(ex)
    tag = '<span class="tag">仮称</span>' if ex.get("tentative") else ""
    return (f'<a class="item" href="/{ex_path(ex)}"><div class="mu">{esc(m["name"])}・{esc(m.get("pref", ""))}</div>'
            f'<div class="t">{esc(ex["title"])}{tag}</div>'
            f'<div class="p"><span class="b {cls}">{esc(label)}</span>{period_html(ex, today)}</div></a>')


def render_grid(items: list[dict], today: datetime.date, empty: str = "該当する展覧会はありません。") -> str:
    if not items:
        return f'<p class="empty">{esc(empty)}</p>'
    parts, ads = [], 0
    for i, ex in enumerate(items):
        if i and i % ADS_EVERY == 0 and ads < ADS_MAX_PER_GRID:
            slot = render_ad_slot()
            if slot:
                parts.append(slot)
                ads += 1
        parts.append(render_card(ex, today))
    return '<div class="grid">\n' + "\n".join(parts) + "\n</div>"


def render_table(items: list[dict], today: datetime.date, show_museum: bool = True) -> str:
    if not items:
        return '<p class="empty">該当する展覧会はありません。</p>'
    trs = []
    for ex in items:
        mu = f'<td>{esc(museum_of(ex)["name"])}</td>' if show_museum else ""
        trs.append(f'<tr><td class="d">{period_html(ex, today)}</td><td><a href="/{ex_path(ex)}">{esc(ex["title"])}</a></td>{mu}</tr>')
    th = "<th>館</th>" if show_museum else ""
    return ('<div class="tablewrap"><table class="list"><thead><tr><th>会期</th><th>展覧会</th>' + th
            + "</tr></thead><tbody>\n" + "\n".join(trs) + "\n</tbody></table></div>")


def classify(items: list[dict], today: datetime.date) -> dict[str, list[dict]]:
    out = {"current": [], "upcoming": [], "ended": []}
    for ex in items:
        out[status(ex, today)].append(ex)
    out["current"] = sort_by_end(out["current"])
    out["upcoming"] = sort_by_start(out["upcoming"])
    out["ended"] = sort_by_start(out["ended"], reverse=True)
    return out


# ---------------------------------------------------------------------------
# 各ページ
# ---------------------------------------------------------------------------

def render_top(items: list[dict], today: datetime.date, now: datetime.datetime) -> str:
    c = classify(items, today)
    sat, sun = weekend(today)
    wk = sort_by_end([ex for ex in c["current"] + c["upcoming"] if open_on(ex, sat, sun)])
    soon_days = int(CONFIG.get("ending_soon_days", 14))
    ending = [ex for ex in c["current"] if ex.get("end") and (d(ex["end"]) - today).days <= soon_days]
    up_days = int(CONFIG.get("upcoming_days", 60))
    starting = [ex for ex in c["upcoming"] if (d(ex["start"]) - today).days <= up_days]
    wk_label = f"{sat.month}月{sat.day}日（土）・{sun.month}月{sun.day}日（日）" if sat != sun else f"{sun.month}月{sun.day}日（日）"
    body = [
        render_search_box(),
        f'<h2>今週末行ける展覧会</h2><p class="lead">{esc(wk_label)}に会期中の展覧会（{len(wk)}件、終わる順）。'
        '休館日・日時指定予約は各館の公式サイトでご確認ください。</p>',
        render_grid(wk, today, "今週末に会期中の展覧会はありません。"),
        f'<h2>もうすぐ終わる（残り{soon_days}日以内）</h2><p class="lead">{len(ending)}件。終わる順。</p>',
        render_grid(ending, today, f"残り{soon_days}日以内に終わる展覧会はありません。"),
        f'<h2>これから始まる（{up_days}日以内）</h2><p class="lead">{len(starting)}件。始まる順。'
        '<a href="/upcoming/">もっと先の予定も見る</a></p>',
        render_grid(starting, today, f"{up_days}日以内に始まる展覧会はありません。"),
        f'<p class="lead">開催中 {len(c["current"])}件・開催予定 {len(c["upcoming"])}件・記録 {len(items):,}件（{museums_with_records(items)}館）。'
        f'最終更新: {esc(now.strftime("%Y年%m月%d日 %H:%M"))}</p>',
        '<p class="more"><a href="/current/">開催中をすべて見る</a> ｜ <a href="/museums/">館別</a> ｜ '
        '<a href="/pref/">都道府県別</a> ｜ <a href="/month/">月別</a></p>',
        render_about_block(),
    ]
    return page_shell(CONFIG["site_title"], CONFIG["site_description"], "\n".join(body), "", header_ad=True, is_top=True)


def render_current(items, today) -> str:
    c = classify(items, today)["current"]
    crumbs = [("トップ", ""), ("開催中の展覧会", "current/")]
    return list_page("開催中の展覧会", f"開催中の展覧会（{len(c)}件）", "いま開催中の展覧会を、終わる順にまとめた一覧。",
                     "current/", crumbs, render_grid(c, today), lead="終わる順。休館日は各館の公式サイトでご確認ください。")


def render_upcoming(items, today) -> str:
    u = classify(items, today)["upcoming"]
    crumbs = [("トップ", ""), ("これから始まる展覧会", "upcoming/")]
    return list_page("これから始まる展覧会", f"これから始まる展覧会（{len(u)}件）",
                     "これから開幕する展覧会を、始まる順にまとめた一覧。1年以上先の予定も含みます。",
                     "upcoming/", crumbs, render_grid(u, today),
                     lead="始まる順。「仮称」は公式の発表が仮のタイトルのものです。会期・タイトルは変わることがあります。")


def facts_rows(ex: dict) -> list[tuple[str, str]]:
    m = museum_of(ex)
    rows = [("会期", period_label(ex))]
    for p in ex.get("parts") or []:
        rows.append((p["label"], f"{jp(d(p['start']))}～{jp(d(p['end']), year=d(p['end']).year != d(p['start']).year)}"))
    if ex.get("category"):
        rows.append(("区分", ex["category"]))
    rows.append(("館", m["name"]))
    if ex.get("venue"):
        rows.append(("会場", ex["venue"]))
    # 会場ごとに所在地が違う館(神奈川県立近代美術館の葉山館・鎌倉別館)は、会場の所在地を出す
    addr = (m.get("venue_addresses") or {}).get(ex.get("venue")) or m.get("address")
    loc = addr if addr and addr.startswith(m.get("pref", "")) else f'{m.get("pref", "")}{m.get("city", "")}' + (f" {addr}" if addr else "")
    rows.append(("所在地", loc))
    for k, label in (("closed", "休館日"), ("hours", "開館時間"), ("fee", "観覧料")):
        if ex.get(k):
            rows.append((label, ex[k]))
    return rows


def render_ex_page(ex: dict, today: datetime.date, same_museum: list[dict]) -> str:
    m = museum_of(ex)
    cls, label = badge(ex, today)
    official = safe_http_url(ex.get("url"))
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in facts_rows(ex))
    crumbs = [("トップ", ""), ("館別", "museums/"), (m["name"], f"museums/{m['slug']}/"), (ex["title"], ex_path(ex))]
    tag = '<span class="tag">仮称</span>' if ex.get("tentative") else ""
    parts = [f'<div class="detail"><div class="mu"><a href="/museums/{esc(m["slug"])}/">{esc(m["name"])}</a>'
             f'（{esc(m.get("pref", ""))}{esc(m.get("city", ""))}）</div>',
             f'<h1>{esc(ex["title"])}{tag}</h1>', breadcrumb_nav(crumbs),
             f'<p class="p"><span class="b {cls}">{esc(label)}</span>{period_html(ex, today)}</p>',
             f'<table class="facts">{rows}</table>']
    if not (ex.get("closed") or ex.get("hours") or ex.get("fee")):
        parts.append('<p class="note">休館日・開館時間・観覧料は、まだ公式サイトに載っていないか、当サイトで取得できていません。</p>')
    if official:
        parts.append(f'<a class="official" href="{esc(official)}" target="_blank" rel="noopener">公式サイトで見る（展覧会の内容・チケット）</a>')
    hist = ex.get("history") or []
    if hist:
        lis = "".join(f"<li>{esc(h['date'])}：" + "、".join(f"{esc(c['field'])}が「{esc(c['before'])}」から「{esc(c['after'])}」に"
                                                          for c in h["changes"]) + "</li>" for h in hist)
        parts.append(f'<h2>記録の更新（公式の変更）</h2><ul class="note" style="padding-left:1.2em">{lis}</ul>')
    parts.append(f'<p class="note">会期・休館日・開館時間・観覧料は{esc(m["name"])}の公式サイトの記載から取り出したものです'
                 f'（観覧料は一般の料金など要点のみ）。展覧会の内容・画像・割引・予約は公式サイトでご覧ください。'
                 f'当サイトでの最終確認：{esc(ex.get("detail_on") or ex.get("updated_on") or ex.get("first_seen"))}</p></div>')
    others = [x for x in same_museum if x["id"] != ex["id"] and status(x, today) != "ended"][:6]
    if others:
        parts.append(f'<h2>{esc(m["name"])}の開催中・これからの展覧会</h2>' + render_grid(others, today))
    desc = f"{m['name']}（{m.get('pref', '')}）で{period_label(ex)}に開催の「{ex['title']}」。会期・休館日・開館時間・観覧料と公式サイトへのリンク。"
    return page_shell(f"{ex['title']}（{m['name']}）", desc[:160], "\n".join(parts), ex_path(ex),
                      extra_head=breadcrumb_ld(crumbs), header_ad=True)


def museums_with_records(items) -> int:
    """展覧会の記録がある館の数(巡回を止めていて記録が0件の館は数えない)。トップと館別の館数はこの数にそろえる。"""
    return len({ex["museum"] for ex in items} & set(MUSEUMS))


def museums_lead(items) -> str:
    n = museums_with_records(items)
    rest = len(MUSEUMS) - n
    note = f"（このほか、いまは展覧会情報を取得できていない館が{rest}館あります）" if rest else ""
    return f"展覧会を掲載している{n}館{note}。過去の記録は各館の公式サイトに残っている範囲から取り込んだものです。"


def render_museums_index(items, today) -> str:
    by = defaultdict(list)
    for ex in items:
        by[ex["museum"]].append(ex)
    rows = []
    for slug, m in MUSEUMS.items():
        c = classify(by.get(slug, []), today)
        rows.append(f'<tr><td><a href="/museums/{esc(slug)}/">{esc(m["name"])}</a></td><td>{esc(m["pref"])}{esc(m.get("city", ""))}</td>'
                    f'<td class="d">{len(c["current"])}</td><td class="d">{len(c["upcoming"])}</td><td class="d">{len(c["ended"])}</td></tr>')
    table = ('<div class="tablewrap"><table class="list"><thead><tr><th>館</th><th>所在地</th><th>開催中</th><th>これから</th>'
             '<th>過去の記録</th></tr></thead><tbody>\n' + "\n".join(rows) + "\n</tbody></table></div>")
    crumbs = [("トップ", ""), ("館別", "museums/")]
    return list_page("館別の展覧会", "館別の展覧会", "掲載している美術館・博物館の一覧と、館ごとの開催中・これからの展覧会。",
                     "museums/", crumbs, table, lead=museums_lead(items))


def render_museum_page(m: dict, items, today, status_info: dict) -> str:
    c = classify(items, today)
    addr = m.get("address")
    loc = addr if addr and addr.startswith(m["pref"]) else f'{m["pref"]}{m.get("city", "")}' + (f" {addr}" if addr else "")
    if m.get("venue_addresses"):
        loc = "、".join(f"{k}（{v}）" for k, v in m["venue_addresses"].items())
    off = safe_http_url(m.get("official_url"))
    last_ok = status_info.get("last_ok")
    body = [f'<p class="lead">所在地：{esc(loc)} ｜ <a href="{esc(off)}" target="_blank" rel="noopener">公式サイト</a>'
            + (f" ｜ 当サイトの最終確認：{esc(last_ok)}" if last_ok else "") + "</p>",
            ]
    if not items:
        # 取得できていない館(ブロック・歯止めで止まったまま等)に「開催中はありません」と出すと誤解させるので、案内に替える
        body.append('<p class="empty">現在、当サイトではこの館の展覧会情報を取得できていません。開催中・開催予定の展覧会は'
                    f'<a href="{esc(off)}" target="_blank" rel="noopener">公式サイト</a>でご確認ください。</p>')
    else:
        body += [
            f'<h2>開催中（{len(c["current"])}件）</h2>', render_grid(c["current"], today, "開催中の展覧会はありません（当サイトで把握している範囲）。"),
            f'<h2>これから（{len(c["upcoming"])}件）</h2>', render_grid(c["upcoming"], today, "予定の展覧会はまだありません。"),
            f'<h2>過去の展覧会（{len(c["ended"])}件）</h2>', render_table(c["ended"], today, show_museum=False)]
    crumbs = [("トップ", ""), ("館別", "museums/"), (m["name"], f"museums/{m['slug']}/")]
    return list_page(f"{m['name']}の展覧会", f"{m['name']}の展覧会",
                     f"{m['name']}（{m['pref']}）で開催中・開催予定の展覧会と、過去の展覧会の一覧。会期つき。",
                     f"museums/{m['slug']}/", crumbs, "\n".join(body),
                     lead=f"出典：{m['name']}公式サイト（{m.get('source_note', '')}）")


def pref_groups(items) -> dict[str, list[dict]]:
    by = defaultdict(list)
    for ex in items:
        by[museum_of(ex).get("pref", "")].append(ex)
    return by


def render_pref_index(items, today) -> str:
    by = pref_groups(items)
    prefs = [p for p in PREF_SLUGS if any(m["pref"] == p for m in MUSEUMS.values())]
    links = "\n".join(f'<a href="/pref/{PREF_SLUGS[p]}/">{esc(p)}<span class="n">開催中{len(classify(by.get(p, []), today)["current"])}件</span></a>'
                      for p in prefs)
    crumbs = [("トップ", ""), ("都道府県別", "pref/")]
    return list_page("都道府県別の展覧会", "都道府県別の展覧会", "都道府県ごとの開催中・これからの展覧会。", "pref/", crumbs,
                     f'<div class="monthlist">{links}</div>', lead="掲載している館のある都道府県だけです（首都圏の主要館と国立の美術館）。")


def render_pref_page(pref: str, items, today) -> str:
    c = classify(items, today)
    mus = [m for m in MUSEUMS.values() if m["pref"] == pref]
    mlinks = "、".join(f'<a href="/museums/{esc(m["slug"])}/">{esc(m["name"])}</a>' for m in mus)
    body = (f'<p class="lead">掲載している館：{mlinks}</p>'
            f'<h2>開催中（{len(c["current"])}件）</h2>' + render_grid(c["current"], today)
            + f'<h2>これから（{len(c["upcoming"])}件）</h2>' + render_grid(c["upcoming"], today))
    slug = PREF_SLUGS[pref]
    crumbs = [("トップ", ""), ("都道府県別", "pref/"), (pref, f"pref/{slug}/")]
    return list_page(f"{pref}の展覧会", f"{pref}の展覧会", f"{pref}の美術館・博物館で開催中・開催予定の展覧会。会期つき。",
                     f"pref/{slug}/", crumbs, body)


def month_label(key: str) -> str:
    y, m = key.split("-")
    return f"{int(y)}年{int(m)}月"


def month_groups(items) -> tuple[dict, dict]:
    starts, ends = defaultdict(list), defaultdict(list)
    for ex in items:
        starts[ex["start"][:7]].append(ex)
        if ex.get("end"):
            ends[ex["end"][:7]].append(ex)
    return starts, ends


def render_month_index(items) -> str:
    starts, ends = month_groups(items)
    keys = sorted(set(starts) | set(ends), reverse=True)
    by_year = defaultdict(list)
    for k in keys:
        by_year[k[:4]].append(k)
    body = []
    for y in sorted(by_year, reverse=True):
        links = "\n".join(f'<a href="/month/{k}/">{int(k[5:])}月<span class="n">開幕{len(starts.get(k, []))}・終了{len(ends.get(k, []))}</span></a>'
                          for k in sorted(by_year[y]))
        body.append(f'<h2>{y}年</h2><div class="monthlist">{links}</div>')
    crumbs = [("トップ", ""), ("月別", "month/")]
    return list_page("月別の展覧会", "月別の展覧会（開幕月・終了月）", "展覧会を開幕した月・終わる月で分けた一覧。過去の展覧会もたどれます。",
                     "month/", crumbs, "\n".join(body))


def render_month_page(key: str, starts: list[dict], ends: list[dict], today) -> str:
    label = month_label(key)
    body = (f'<h2>{esc(label)}に始まる展覧会（{len(starts)}件）</h2>' + render_table(sort_by_start(starts), today)
            + f'<h2>{esc(label)}に終わる展覧会（{len(ends)}件）</h2>' + render_table(sort_by_end(ends), today))
    crumbs = [("トップ", ""), ("月別", "month/"), (label, f"month/{key}/")]
    return list_page(f"{label}に始まる・終わる展覧会", f"{label}の展覧会",
                     f"{label}に開幕する展覧会{len(starts)}件と、{label}に終わる展覧会{len(ends)}件。", f"month/{key}/", crumbs, body)


SEARCH_JS = """
<script>
(function () {
  var box = document.getElementById('search-input');
  var results = document.getElementById('search-results');
  var status = document.getElementById('search-status');
  var fs = document.getElementById('f-status'), fp = document.getElementById('f-pref');
  if (!box || !results) return;
  var index = null;
  function esc(v) {
    return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function norm(s) { return String(s || '').normalize('NFKC').toLowerCase(); }
  var today = new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
  function st(it) { return it.s > today ? 'upcoming' : (it.e && it.e < today ? 'ended' : 'current'); }
  // 会期の見せ方。generate_site.period_html と同じ決まり(直すときは両方)
  function per(it, ended) {
    function t(x) { return Date.parse(x + 'T00:00:00Z'); }
    function far(x) { return Math.abs(t(x) - t(today)) / 86400000 > __YEAR_GAP__; }
    function day(x, year) {
      var a = x.split('-');
      return '<span class="dt">' + (year ? '<i>' + a[0] + '/</i>' : '') + '<b>' + (+a[1]) + '/' + (+a[2]) + '</b>' +
        (ended ? '' : '<i>（' + '日月火水木金土'.charAt(new Date(t(x)).getUTCDay()) + '）</i>') + '</span>';
    }
    var tail = it.e ? day(it.e, ended ? it.e.slice(0, 4) !== it.s.slice(0, 4) : far(it.e)) : esc(it.n);
    return '<span class="per">' + day(it.s, ended || far(it.s)) + '<i class="to">～</i>' + tail + '</span>';
  }
  function run() {
    var q = norm(box.value.trim());
    var sv = fs ? fs.value : '', pv = fp ? fp.value : '';
    if (!q && !sv && !pv) { results.innerHTML = ''; status.textContent = ''; return; }
    if (!index) {
      status.textContent = '読み込み中…';
      fetch('/search-index.json').then(function (r) { return r.json(); }).then(function (data) {
        index = data.map(function (it) { it.k = norm(it.t + ' ' + it.m + ' ' + it.pr + ' ' + it.c); return it; }); run();
      }).catch(function () { status.textContent = '検索データを読み込めませんでした'; });
      return;
    }
    var words = q ? q.split(/\\s+/) : [];
    var hits = index.filter(function (it) {
      if (sv && st(it) !== sv) return false;
      if (pv && it.pr !== pv) return false;
      return words.every(function (w) { return it.k.indexOf(w) !== -1; });
    });
    status.textContent = hits.length + '件' + (hits.length > 100 ? '（100件まで表示）' : '');
    results.innerHTML = hits.slice(0, 100).map(function (it) {
      var s = st(it), lb = s === 'upcoming' ? '開催予定' : (s === 'ended' ? '終了' : '開催中');
      return '<a class="item" href="/' + esc(it.u) + '"><div class="mu">' + esc(it.m) + '・' + esc(it.pr) +
        '</div><div class="t">' + esc(it.t) + '</div><div class="p"><span class="b ' + (s === 'ended' ? 'end' : 'now') +
        '">' + lb + '</span>' + per(it, s === 'ended') + '</div></a>';
    }).join('');
  }
  box.addEventListener('input', run);
  if (fs) fs.addEventListener('change', run);
  if (fp) fp.addEventListener('change', run);
  var q0 = new URLSearchParams(location.search).get('q');
  if (q0) { box.value = q0; run(); }
})();
</script>
"""


def render_search_box(autofocus: bool = False) -> str:
    return (f'<form class="searchbox" action="/search/" role="search"><input id="search-input" name="q" type="search"'
            f'{" autofocus" if autofocus else ""} placeholder="展覧会名・作家名・館名で検索（例: モネ、写真、上野）">'
            '</form>')


def build_search_index(items: list[dict]) -> list[dict]:
    out = []
    for ex in sort_by_start(items, reverse=True):
        m = museum_of(ex)
        out.append({"u": ex_path(ex), "t": ex["title"], "m": m["name"], "pr": m.get("pref", ""), "c": m.get("area", ""),
                    "s": ex["start"], "e": ex.get("end") or "", "n": ex.get("end_note") or ""})
    return out


def render_search_page() -> str:
    prefs = [p for p in PREF_SLUGS if any(m["pref"] == p for m in MUSEUMS.values())]
    opts = "".join(f'<option value="{esc(p)}">{esc(p)}</option>' for p in prefs)
    body = (render_search_box(autofocus=True)
            + '<div class="filters"><label>状態 <select id="f-status"><option value="">すべて</option><option value="current">開催中</option>'
            '<option value="upcoming">開催予定</option><option value="ended">終了</option></select></label>'
            f'<label>都道府県 <select id="f-pref"><option value="">すべて</option>{opts}</select></label></div>'
            + '<p id="search-status"></p><div class="grid" id="search-results"></div>'
            + '<p class="lead">展覧会名・館名・地域（上野・六本木など）で探せます。スペースで区切ると、すべてを含むものに絞ります。</p>'
            + SEARCH_JS.replace("__YEAR_GAP__", str(YEAR_GAP_DAYS)))
    crumbs = [("トップ", ""), ("検索", "search/")]
    return list_page("検索", "展覧会を検索", "展覧会名・館名・地域で展覧会を検索。", "search/", crumbs, body)


def render_about_block() -> str:
    paras = "\n".join(f"<p>{esc(x)}</p>" for x in CONFIG.get("about") or [])
    return f'<section class="about"><h2>{esc(CONFIG["site_title"])}について</h2>\n{paras}\n<p><a href="/about/">詳しく</a></p></section>'


def render_about_page(items) -> str:
    paras = "".join(f"<p>{esc(x)}</p>" for x in CONFIG.get("about") or [])
    lis = "".join(f'<li><a href="{esc(safe_http_url(m["official_url"]))}" target="_blank" rel="noopener">{esc(m["name"])}</a>'
                  f'（{esc(m["pref"])}）：{esc(m.get("source_note", ""))}</li>' for m in MUSEUMS.values())
    extra = (f'<p>出典（各館の公式サイト）：</p><ul style="padding-left:1.2em;font-size:14px">{lis}</ul>'
             f'<p>記録している展覧会は{len(items):,}件です。前期・後期は同じページにまとめています。'
             'タイトルや会期が公式で変わったときは、各展覧会のページに変更の記録を残します。</p>')
    crumbs = [("トップ", ""), ("このサイトについて", "about/")]
    return list_page("このサイトについて", "このサイトについて", "展覧会ポチについて。出典・掲載している情報・非公式である旨。",
                     "about/", crumbs, f'<div class="about-body">{paras}{extra}</div>')


def generate_robots() -> str:
    lines = [f"User-agent: {bot}" for bot in AI_TRAINING_BOTS]
    lines += ["Disallow: /", "", "User-agent: *", "Allow: /", "", f"Sitemap: {site_url()}sitemap.xml", ""]
    return "\n".join(lines)


def generate_sitemap(items, starts, ends, today) -> str:
    base = site_url()
    latest = max((lastmod(ex) for ex in items), default=None)
    urls = [(base, latest), (base + "current/", latest), (base + "upcoming/", latest), (base + "museums/", latest),
            (base + "pref/", latest), (base + "month/", latest), (base + "search/", None), (base + "about/", None)]
    by_m = defaultdict(list)
    for ex in items:
        by_m[ex["museum"]].append(ex)
    for slug in MUSEUMS:
        urls.append((f"{base}museums/{slug}/", max((lastmod(x) for x in by_m.get(slug, [])), default=None)))
    for p in sorted({m["pref"] for m in MUSEUMS.values()}):
        urls.append((f"{base}pref/{PREF_SLUGS[p]}/", None))
    for k in sorted(set(starts) | set(ends), reverse=True):
        urls.append((f"{base}month/{k}/", max((lastmod(x) for x in starts.get(k, []) + ends.get(k, [])), default=None)))
    for ex in sort_by_start(items, reverse=True):
        urls.append((base + ex_path(ex), lastmod(ex)))
    body = "\n".join(f"<url><loc>{esc(u)}</loc>" + (f"<lastmod>{dt}</lastmod>" if dt else "") + "</url>" for u, dt in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}\n</urlset>\n'


def generate_feed(items, today: datetime.date, now: datetime.datetime) -> dict:
    """ポチフル連携用の feed.json(ポチフルの feed 仕様 v1)。開幕日が直近 feed_days 日以内の展覧会を新しい順に最大 feed_max_items 件。
    date は開幕日、note は館名と会期の終わり。画像は無し(公式画像は使わない)。brand に館名。"""
    days = int(CONFIG.get("feed_days", 3))
    out = []
    for ex in sort_by_start(items, reverse=True):
        s = d(ex["start"])
        if not 0 <= (today - s).days <= days:
            continue
        m = museum_of(ex)
        e = d(ex.get("end"))
        note = "開幕" + (f"・{e.month}月{e.day}日まで" if e else "")
        out.append({"id": f"tenrankai:{ex['museum']}:{ex['id']}", "title": ex["title"], "url": site_url() + ex_path(ex),
                    "date": s.isoformat(), "note": note, "brand": m["name"], "source": "tenrankai",
                    "source_name": CONFIG["site_title"], "icon": None})
    return {"version": 1, "site": "tenrankai", "site_name": CONFIG["site_title"], "site_url": site_url(),
            "generated": now.isoformat(timespec="seconds"), "items": out[:int(CONFIG.get("feed_max_items", 20))]}


# ---------------------------------------------------------------------------
# 書き出し
# ---------------------------------------------------------------------------

def write(path: Path, text: str) -> None:
    atomic_write_text(path, text)


def load_status(data_dir: Path) -> dict:
    p = Path(data_dir) / "status.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def generate(data_dir: Path, docs_dir: Path, today: datetime.date, now: datetime.datetime | None = None) -> dict:
    global DOCS
    DOCS = Path(docs_dir)
    now = now or datetime.datetime.now(JST)
    MUSEUMS.clear()
    for mod in load_museums():
        MUSEUMS[mod.MUSEUM["slug"]] = dict(mod.MUSEUM)
    items = [ex for ex in load_all(Path(data_dir)) if ex["museum"] in MUSEUMS]
    st = load_status(Path(data_dir))
    DOCS.mkdir(parents=True, exist_ok=True)

    write(DOCS / "index.html", render_top(items, today, now))
    write(DOCS / "current" / "index.html", render_current(items, today))
    write(DOCS / "upcoming" / "index.html", render_upcoming(items, today))
    by_m = defaultdict(list)
    for ex in items:
        by_m[ex["museum"]].append(ex)
    for slug, exs in by_m.items():
        ordered = sort_by_start(exs, reverse=True)
        for ex in exs:
            write(DOCS / ex_path(ex) / "index.html", render_ex_page(ex, today, sort_by_start(ordered)))
    write(DOCS / "museums" / "index.html", render_museums_index(items, today))
    for slug, m in MUSEUMS.items():
        write(DOCS / "museums" / slug / "index.html", render_museum_page(m, by_m.get(slug, []), today, st.get(slug) or {}))
    write(DOCS / "pref" / "index.html", render_pref_index(items, today))
    pg = pref_groups(items)
    for p in {m["pref"] for m in MUSEUMS.values()}:
        write(DOCS / "pref" / PREF_SLUGS[p] / "index.html", render_pref_page(p, pg.get(p, []), today))
    starts, ends = month_groups(items)
    write(DOCS / "month" / "index.html", render_month_index(items))
    for k in set(starts) | set(ends):
        write(DOCS / "month" / k / "index.html", render_month_page(k, starts.get(k, []), ends.get(k, []), today))
    write(DOCS / "search" / "index.html", render_search_page())
    write(DOCS / "about" / "index.html", render_about_page(items))

    # データから消えた展覧会・館のページを片付ける(予告の置き換えなど)
    stale = 0
    valid = {ex_path(ex).rstrip("/") for ex in items}
    exdir = DOCS / "ex"
    if exdir.is_dir():
        for p in exdir.glob("*/*/"):
            if p.is_dir() and str(p.relative_to(DOCS)) not in valid:
                shutil.rmtree(p)
                stale += 1
        for p in exdir.glob("*/"):
            if p.is_dir() and p.name not in MUSEUMS:
                shutil.rmtree(p)
                stale += 1

    write(DOCS / "search-index.json", json.dumps(build_search_index(items), ensure_ascii=False, separators=(",", ":")))
    write(DOCS / "sitemap.xml", generate_sitemap(items, starts, ends, today))
    write(DOCS / "robots.txt", generate_robots())
    write(DOCS / "feed.json", json.dumps(generate_feed(items, today, now), ensure_ascii=False, indent=1) + "\n")
    write(DOCS / "CNAME", site_url().replace("https://", "").strip("/") + "\n")
    write(DOCS / ".nojekyll", "")
    return {"items": len(items), "museums": len(MUSEUMS), "months": len(set(starts) | set(ends)), "stale_removed": stale}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="展覧会ポチの静的サイト生成")
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--docs-dir", default=str(ROOT / "docs"))
    ap.add_argument("--today", help="今日の日付(YYYY-MM-DD。テスト・ローカル確認用)")
    args = ap.parse_args(argv)
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.datetime.now(JST).date()
    r = generate(Path(args.data_dir), Path(args.docs_dir), today)
    print(f"generated: {r['items']} exhibition pages, {r['museums']} museums, {r['months']} month pages, "
          "current/upcoming/pref/search/about, sitemap.xml, search-index.json, feed.json"
          + (f" / removed {r['stale_removed']} stale pages" if r["stale_removed"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
