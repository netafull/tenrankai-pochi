"""サイト生成(scripts/generate_site.py)のテスト。小さな架空データで生成し、ページ・feed.json・sitemap・開示文を確かめる。"""
import datetime
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import generate_site as gs  # noqa: E402

TODAY = datetime.date(2026, 12, 24)  # 木曜。今週末は 12/26(土)・27(日)
NOW = datetime.datetime(2026, 12, 24, 8, 0, tzinfo=gs.JST)


def rec(museum, eid, title, start, end, **kw):
    r = {"museum": museum, "id": eid, "url": f"https://example.com/{eid}", "title": title, "category": "企画展",
         "start": start, "end": end, "end_note": None, "parts": [], "period_text": f"{start}～{end}",
         "venue": None, "closed": None, "hours": None, "fee": None, "tentative": False, "lastmod": None,
         "first_seen": "2026-12-01", "initial": False, "detail_on": None, "updated_on": "2026-12-01", "history": []}
    r.update(kw)
    return r


RECORDS = [
    rec("nact", "2026-shojomanga", "少女漫画展", "2026-10-28", "2027-02-08", closed="火曜日", hours="10:00～18:00",
        fee="一般2,000円", parts=[{"label": "前期", "start": "2026-10-28", "end": "2026-12-14"},
                                 {"label": "後期", "start": "2026-12-16", "end": "2027-02-08"}],
        history=[{"date": "2026-12-10", "changes": [{"field": "タイトル", "before": "少女漫画展（仮称）", "after": "少女漫画展"}]}]),
    rec("tobikan", "2026_archives", "年明けに終わる展", "2026-11-19", "2027-01-04"),
    rec("tobikan", "2027_dufy", "デュフィ展", "2027-01-20", "2027-03-01", tentative=True, title_note=None),
    rec("tobikan", "h24_old", "昔の展覧会 <script>", "2012-06-30", "2012-09-17"),
    rec("momat", "576", "新しく始まった展", "2026-12-22", "2027-03-01"),
    rec("nmwa", "2026cinf", "終了未定の展", "2026-03-28", None, end_note="2027年1月中旬予定"),
    rec("mori", "old-initial", "初期取り込みの展", "2026-12-23", "2027-01-31", initial=True),
    rec("kanagawamoma", "2026-a-collection1", "鎌倉別館の展", "2026-10-17", "2027-01-31", venue="鎌倉別館"),
]


class GenerateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        data = Path(cls.tmp.name) / "data"
        for r in RECORDS:
            p = data / "exhibitions" / r["museum"] / f"{r['id']}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        cls.docs = Path(cls.tmp.name) / "docs"
        cls.saved = dict(gs.CONFIG)
        gs.CONFIG.update(ga_measurement_id="", adsense_client_id="", adsense_ad_slot="")
        cls.result = gs.generate(data, cls.docs, TODAY, NOW)

    @classmethod
    def tearDownClass(cls):
        gs.CONFIG.clear()
        gs.CONFIG.update(cls.saved)
        gs.DOCS = ROOT / "docs"
        cls.tmp.cleanup()

    def read(self, path):
        return (self.docs / path).read_text(encoding="utf-8")

    def test_pages_exist(self):
        for p in ("index.html", "current/index.html", "upcoming/index.html", "museums/index.html",
                  "museums/nact/index.html", "pref/index.html", "pref/tokyo/index.html", "pref/ishikawa/index.html",
                  "month/index.html", "month/2027-01/index.html", "search/index.html", "about/index.html",
                  "ex/nact/2026-shojomanga/index.html", "sitemap.xml", "robots.txt", "feed.json",
                  "search-index.json", "CNAME", ".nojekyll"):
            self.assertTrue((self.docs / p).exists(), p)
        self.assertEqual(self.read("CNAME").strip(), "tenrankai.netaful.jp")

    def test_period_html(self):
        """会期は月日と曜日。年は、終わった展覧会と、今日から遠い日付だけに付ける。"""
        def text(start, end, **kw):
            return re.sub(r"<[^>]+>", "", gs.period_html(rec("nact", "x", "展", start, end, **kw), TODAY))
        self.assertEqual(text("2026-10-24", "2027-01-17"), "10/24（土）～1/17（日）")
        self.assertEqual(text("2027-02-02", "2027-03-14"), "2/2（火）～3/14（日）")
        self.assertEqual(text("2012-06-30", "2012-09-17"), "2012/6/30～9/17")
        self.assertEqual(text("2025-12-01", "2026-02-01"), "2025/12/1～2026/2/1")
        self.assertEqual(text("2025-12-01", "2027-01-11"), "2025/12/1（月）～1/11（月）")
        self.assertEqual(text("2026-12-01", "2028-01-23"), "12/1（火）～2028/1/23（日）")
        self.assertEqual(text("2026-03-28", None, end_note="2027年1月<中旬>予定"), "3/28（土）～2027年1月&lt;中旬&gt;予定")
        self.assertIn('<b>10/28</b>', self.read("index.html"))
        self.assertNotIn("__YEAR_GAP__", self.read("search/index.html"))

    def test_top_sections(self):
        top = self.read("index.html")
        self.assertIn("今週末行ける展覧会", top)
        self.assertIn("もうすぐ終わる（残り14日以内）", top)
        self.assertIn("これから始まる", top)
        weekend = top.split("<h2>今週末行ける展覧会</h2>")[1].split("<h2>もうすぐ終わる")[0]
        self.assertIn("少女漫画展", weekend)
        self.assertNotIn("昔の展覧会", weekend)
        self.assertNotIn("デュフィ展", weekend)
        ending = top.split("<h2>もうすぐ終わる（残り14日以内）</h2>")[1].split("<h2>これから始まる")[0]
        self.assertIn("年明けに終わる展", ending)
        self.assertNotIn("少女漫画展", ending)
        starting = top.split("<h2>これから始まる")[1]
        self.assertIn("デュフィ展", starting)

    def test_detail_page(self):
        page = self.read("ex/nact/2026-shojomanga/index.html")
        for s in ("前期", "後期", "火曜日", "一般2,000円", "公式サイトで見る", "記録の更新", "少女漫画展（仮称）",
                  "非公式サイト", 'rel="canonical" href="https://tenrankai.netaful.jp/ex/nact/2026-shojomanga/"'):
            self.assertIn(s, page)
        self.assertNotIn("<img", page.split("<main>")[1].split("</main>")[0])

    def test_museum_without_data_points_to_official(self):
        page = self.read("museums/tnm/index.html")  # テストデータに東博は無い
        self.assertIn("取得できていません", page)
        self.assertNotIn("開催中の展覧会はありません", page)

    def test_museum_count_matches_records(self):
        # 館数は展覧会の記録がある館の数(館マスタの数ではない)。記録の無い館は別に書く
        n = len({r["museum"] for r in RECORDS})
        self.assertIn(f"（{n}館）", self.read("index.html"))
        lead = self.read("museums/index.html")
        self.assertIn(f"展覧会を掲載している{n}館", lead)
        self.assertIn(f"取得できていない館が{len(gs.MUSEUMS) - n}館", lead)

    def test_venue_address(self):
        page = self.read("ex/kanagawamoma/2026-a-collection1/index.html")
        self.assertIn("神奈川県鎌倉市雪ノ下2-8-1", page)
        self.assertNotIn("葉山町一色", page)
        self.assertIn("葉山館（神奈川県三浦郡葉山町一色2208-1）", self.read("museums/kanagawamoma/index.html"))

    def test_official_links_open_new_window(self):
        # SOMPO美術館の規約(新しいウインドウで開く)。公式へのリンクは全館 target="_blank" rel="noopener"
        page = self.read("museums/sompo/index.html")
        for a in re.findall(r'<a [^>]*href="https://www\.sompo-museum\.org/[^"]*"[^>]*>', page):
            self.assertIn('target="_blank"', a)
            self.assertIn('rel="noopener"', a)
        self.assertRegex(page, r'href="https://www\.sompo-museum\.org/"')

    def test_open_end_shown_as_text(self):
        self.assertIn("2027年1月中旬予定", self.read("ex/nmwa/2026cinf/index.html"))

    def test_escape(self):
        page = self.read("ex/tobikan/h24_old/index.html")
        self.assertIn("昔の展覧会 &lt;script&gt;", page)
        self.assertNotIn("昔の展覧会 <script>", page)
        self.assertNotIn("<script>", page.replace('<script type="application/ld+json">', ""))

    def test_tentative_tag(self):
        self.assertIn("仮称", self.read("ex/tobikan/2027_dufy/index.html"))

    def test_no_ads_or_ga_when_unset(self):
        top = self.read("index.html")
        self.assertNotIn("googletagmanager", top)
        self.assertNotIn("adsbygoogle", top)
        self.assertNotIn("Cookie", top)

    def test_feed(self):
        feed = json.loads(self.read("feed.json"))
        self.assertEqual((feed["version"], feed["site"], feed["site_url"]), (1, "tenrankai", "https://tenrankai.netaful.jp/"))
        ids = [i["id"] for i in feed["items"]]
        # 直近3日以内に開幕したものだけ(開幕日の新しい順)。開幕のお知らせなので、初期取り込みの記録でも入る
        self.assertEqual(ids[:2], ["tenrankai:mori:old-initial", "tenrankai:momat:576"])
        self.assertNotIn("tenrankai:tobikan:2027_dufy", ids)  # 未来
        self.assertNotIn("tenrankai:nact:2026-shojomanga", ids)  # 古い
        for i in feed["items"]:
            for k in ("id", "title", "url", "date", "source", "source_name"):
                self.assertTrue(i.get(k), k)
            self.assertTrue(i["url"].startswith("https://tenrankai.netaful.jp/ex/"))
            self.assertNotIn("image", i)

    def test_sitemap_and_robots(self):
        sm = self.read("sitemap.xml")
        self.assertIn("<loc>https://tenrankai.netaful.jp/ex/tobikan/h24_old/</loc>", sm)
        self.assertIn("<loc>https://tenrankai.netaful.jp/museums/nact/</loc>", sm)
        robots = self.read("robots.txt")
        self.assertIn("Sitemap: https://tenrankai.netaful.jp/sitemap.xml", robots)
        self.assertIn("User-agent: *\nAllow: /", robots)

    def test_search_index(self):
        idx = json.loads(self.read("search-index.json"))
        self.assertEqual(len(idx), len(RECORDS))

    def test_month_archive(self):
        page = self.read("month/2027-01/index.html")
        self.assertIn("デュフィ展", page)  # 1月に開幕
        self.assertIn("年明けに終わる展", page)  # 1月に終了

    def test_stale_pages_removed(self):
        stale = self.docs / "ex" / "nact" / "gone"
        stale.mkdir(parents=True)
        (stale / "index.html").write_text("x", encoding="utf-8")
        data = Path(self.tmp.name) / "data"
        r = gs.generate(data, self.docs, TODAY, NOW)
        self.assertFalse(stale.exists())
        self.assertEqual(r["stale_removed"], 1)


class DisclosureTest(unittest.TestCase):
    def setUp(self):
        self.saved = dict(gs.CONFIG)

    def tearDown(self):
        gs.CONFIG.clear()
        gs.CONFIG.update(self.saved)

    def test_unified_texts(self):
        gs.CONFIG.update(ga_measurement_id="G-TEST", adsense_client_id="ca-pub-1")
        self.assertEqual(gs.disclosure_text(),
                         "当サイトはGoogle AdSenseを掲載し、Googleアナリティクスを使っています。いずれもCookieを使うことがあります。")
        gs.CONFIG.update(adsense_client_id="")
        self.assertEqual(gs.disclosure_text(), "Googleアナリティクス（Cookie）を利用しています。")
        gs.CONFIG.update(ga_measurement_id="")
        self.assertEqual(gs.disclosure_text(), "")

    def test_ga_tag_when_set(self):
        gs.CONFIG.update(ga_measurement_id="G-TEST", adsense_client_id="", adsense_ad_slot="")
        html = gs.page_shell("t", "d", "<p>x</p>", "about/")
        self.assertIn("gtag/js?id=G-TEST", html)
        self.assertNotIn("adsbygoogle.js", html)


class PrefSlugTest(unittest.TestCase):
    def test_every_pref_has_slug(self):
        import crawl
        self.assertEqual(set(crawl.PREFS), set(gs.PREF_SLUGS))


class WeekendTest(unittest.TestCase):
    def test_weekend(self):
        self.assertEqual(gs.weekend(datetime.date(2026, 12, 24)), (datetime.date(2026, 12, 26), datetime.date(2026, 12, 27)))
        self.assertEqual(gs.weekend(datetime.date(2026, 12, 26)), (datetime.date(2026, 12, 26), datetime.date(2026, 12, 27)))
        self.assertEqual(gs.weekend(datetime.date(2026, 12, 27)), (datetime.date(2026, 12, 27), datetime.date(2026, 12, 27)))


if __name__ == "__main__":
    unittest.main()
