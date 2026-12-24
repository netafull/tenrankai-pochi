"""館ごとのパーサーのテスト。tests/fixtures の保存ページ(各館の FIXTURE_MAP)だけを使い、ネットワークに触れない。

保存ページは説明文・画像を含む公式ページそのものだが、テストで確かめるのは事実(展覧会名・会期・会場など)だけ。
"""
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import crawl  # noqa: E402

TODAY = datetime.date(2026, 12, 24)
FIX = ROOT / "tests" / "fixtures"


class OfflineCrawlTest(unittest.TestCase):
    """全館を保存ページで1回巡回し、館ごとの代表的な1件を確かめる。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        mods = crawl.load_museums()
        cls.slugs = [m.MUSEUM["slug"] for m in mods]
        # 巡回を止めている館(paused)もパーサーは保存ページで確かめる
        cls.paused = {m.MUSEUM["slug"]: m.MUSEUM.pop("paused") for m in mods if "paused" in m.MUSEUM}
        try:
            cls.summary = crawl.run(mods, crawl.OfflineGetter(FIX, mods), crawl.Store(cls.tmp.name), TODAY, detail_budget=5)
        finally:
            for m in mods:
                if m.MUSEUM["slug"] in cls.paused:
                    m.MUSEUM["paused"] = cls.paused[m.MUSEUM["slug"]]
        cls.recs = {(r["museum"], r["id"]): r for r in crawl.load_all(cls.tmp.name)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rec(self, museum, eid):
        r = self.recs.get((museum, eid))
        self.assertIsNotNone(r, f"{museum}/{eid} が記録されていません")
        return r

    def test_museum_count(self):
        self.assertGreaterEqual(len(self.slugs), 14)
        self.assertLessEqual(len(self.slugs), 20)

    def test_all_museums_ok(self):
        bad = {s: r for s, r in self.summary["museums"].items() if r["status"] not in ("ok", "paused")}
        self.assertEqual(bad, {})

    def test_every_museum_has_records(self):
        have = {m for m, _ in self.recs}
        active = {s for s, r in self.summary["museums"].items() if r["status"] != "paused"}
        self.assertEqual(have, active)

    def test_no_description_fields(self):
        allowed = {"museum", "id", "url", "title", "category", "start", "end", "end_note", "parts", "period_text",
                   "venue", "closed", "hours", "fee", "tentative", "lastmod", "first_seen", "initial", "detail_on",
                   "updated_on", "history"}
        for r in self.recs.values():
            self.assertLessEqual(set(r), allowed)
            for k in ("closed", "hours", "fee"):
                self.assertLessEqual(len(r.get(k) or ""), 241)

    def test_nact_zenki_kouki(self):
        r = self.rec("nact", "2026-shojomanga")
        self.assertEqual((r["start"], r["end"]), ("2026-10-28", "2027-02-08"))
        self.assertEqual([p["label"] for p in r["parts"]], ["前期", "後期"])
        self.assertIn("企画展示室2E", r["venue"])
        self.assertTrue(r["closed"] and r["hours"] and r["fee"])

    def test_nact_sitemap_all_listed(self):
        self.assertEqual(self.summary["museums"]["nact"]["listed"], 160)

    def test_tobikan_list_covers_past(self):
        r = self.rec("tobikan", "h24_mauritshuis")
        self.assertEqual((r["start"], r["end"]), ("2012-06-30", "2012-09-17"))
        self.assertEqual(r["category"], "特別展")
        r = self.rec("tobikan", "2026_orsay")
        self.assertEqual((r["start"], r["end"]), ("2026-11-14", "2027-03-28"))
        self.assertTrue(r["fee"])

    def test_momat_rest_and_tentative(self):
        r = self.rec("momat", "576")
        self.assertTrue(r["tentative"])
        self.assertEqual(r["start"], "2027-10-09")
        r = self.rec("momat", "570")
        self.assertEqual(len(r["parts"]), 2)
        self.assertEqual(self.rec("momat", "r8-2")["category"], "所蔵作品展")

    def test_craft(self):
        self.assertEqual(self.rec("craft", "574")["start"], "2027-02-26")

    def test_nmwa_open_end_kept_as_text(self):
        r = self.rec("nmwa", "2026cinf")
        self.assertIsNone(r["end"])
        self.assertEqual(r["end_note"], "2027年1月中旬予定")
        self.assertEqual(self.rec("nmwa", "2026turner")["end"], "2027-02-21")

    def test_tnm_rss(self):
        r = self.rec("tnm", "p2763")
        self.assertEqual((r["start"], r["end"]), ("2027-01-19", "2027-03-14"))
        self.assertEqual(r["venue"], "平成館 特別展示室")

    def test_mori_excludes_other_facilities(self):
        ids = {i for m, i in self.recs if m == "mori"}
        self.assertIn("marikomori", ids)
        self.assertEqual(self.rec("mori", "marikomori")["end"], "2027-03-28")

    def test_ejrcf_plans(self):
        r = self.rec("ejrcf", "202704-plan")
        self.assertTrue(r["tentative"])
        self.assertTrue(r["url"].startswith("https://www.ejrcf.or.jp/gallery/exhibition.html"))
        self.assertEqual(self.rec("ejrcf", "202611_astrup")["end"], "2027-01-31")

    def test_artizon_shared_period(self):
        a, b = self.rec("artizon", "d616"), self.rec("artizon", "d617")
        self.assertEqual((a["start"], a["end"]), (b["start"], b["end"]))

    def test_aichi_excludes_8f_gallery(self):
        self.assertEqual({i for m, i in self.recs if m == "aichi"},
                         {"centralasia", "ekin", "kimuraceramic", "kumagai", "wheredowestand"})

    def test_topmuseum(self):
        self.assertEqual(self.rec("topmuseum", "x13703")["start"], "2027-02-23")

    def test_teien_period_from_slug(self):
        r = self.rec("teien", "20280122-0409_tanakachiyo")
        self.assertEqual((r["start"], r["end"]), ("2028-01-22", "2028-04-09"))

    def test_momak_short_end_year(self):
        self.assertEqual(self.rec("momak", "p130297")["end"], "2027-01-17")

    def test_rekihaku_parts(self):
        r = self.rec("rekihaku", "2027_exhibitions_kikaku_hatamoto")
        self.assertEqual([p["label"] for p in r["parts"]], ["前期", "後期"])

    def test_titles_have_no_markup_leftovers(self):
        for r in self.recs.values():
            self.assertNotRegex(r["title"], r"-->|<|>", r["id"])
        self.assertEqual(self.rec("ejrcf", "202611_astrup")["title"], "ニコライ・アストルップ 創造する庭")

    def test_ids_are_safe(self):
        for (_, i) in self.recs:
            self.assertRegex(i, crawl.ID_RE)


class CleanTitleTest(unittest.TestCase):
    def test_comment_with_tags_is_removed(self):
        import museum_common as mc
        self.assertEqual(mc.clean_title('<!--<span class="x">旧</span>-->ニコライ・アストルップ<br>創造する庭'),
                         "ニコライ・アストルップ 創造する庭")


class OverviewFactsTest(unittest.TestCase):
    def test_stops_at_address_and_next_label(self):
        import museum_common as mc
        lines = ["会期", "2014年12月14日（日）～2015年3月1日（日）", "休館日", "火曜日、12月29日（月）～1月1日（木・祝）",
                 "入館料 一般1100円、小・中・高校生500円", "〒330-0852 埼玉県さいたま市", "東京駅開業とその時代",
                 "大正3年東海道本線の起点は…"]
        f = mc.overview_facts(lines)
        self.assertEqual(f["closed"], "火曜日、12月29日（月）～1月1日（木・祝）")
        self.assertEqual(f["fee"], "一般1100円、小・中・高校生500円")


class FixturePolicyTest(unittest.TestCase):
    """公式の説明文をリポジトリに入れない(fixture は scripts/trim_fixture.py を通す)。"""

    # 開催概要の値らしさ(日付・金額・時刻・無料・曜日)。trim_fixture.py と同じ目安
    FACT_RE = r"\d{1,2}\s*[月./]\s*\d{1,2}|\d[\d,]*\s*円|\d{1,2}[:：]\d{2}|無料|[月火水木金土日]曜"
    # 文の途中の注記(「…出品<span>（会期中、展示替えあり）</span>。」)で1文が分かれた形は、つないでから調べる
    JOIN_RE = r"<(span|a|em|strong|b|i|small)\b[^>]*>([^<>]*)</\1>(?=[。？！])"

    @classmethod
    def violations(cls, fix_dir):
        import re
        out = []
        for f in sorted(Path(fix_dir).iterdir()):
            text = f.read_text(encoding="utf-8")
            if f.suffix == ".json":
                bodies = [(p.get("content") or {}).get("rendered", "") for p in json.loads(text)]
            else:
                bodies = [text]
            for body in bodies:
                body = re.sub(cls.JOIN_RE, r"\2", body, flags=re.I)
                for node in re.findall(r">([^<>]+)<", body):
                    node = node.strip()
                    if len(node) > 200 or (len(node) > 120 and node.count("。") >= 2):
                        out.append(f"{f.name}: {node[:50]}…")
                    # 80字以上で文の終わり(。？！)があり、開催概要の値を含まない文は説明文とみなす
                    elif len(node) >= 80 and re.search(r"[。？！]", node) and not re.search(cls.FACT_RE, node):
                        out.append(f"{f.name}: {node[:50]}…")
        return out

    def test_detects_mid_length_description(self):
        # 「。」を含まない・注記で文が分かれた・「？」で終わる、80〜120字の説明文も拾う(2026-12-24 に見つかった形)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.html"
            p.write_text("<p>" + "あ" * 70 + "をあわせた約150点を出品<span>（会期中、展示替えあり）</span>。<br></p>"
                         "<p>" + "い" * 80 + "でしょうか？</p>", encoding="utf-8")
            self.assertEqual(len(self.violations(d)), 2)
            p.write_text("<p>" + "う" * 90 + "は、2027年1月10日まで無料。</p>", encoding="utf-8")
            self.assertEqual(self.violations(d), [])

    def test_fixtures_have_no_long_descriptions(self):
        self.assertEqual(self.violations(FIX), [])


class MuseumMasterTest(unittest.TestCase):
    def test_required_keys_and_prefs(self):
        for mod in crawl.load_museums():
            m = mod.MUSEUM
            self.assertIn(m["pref"], crawl.PREFS)
            self.assertTrue(m["official_url"].startswith("https://"))
            self.assertLessEqual(int(m["max_requests_per_run"]), 10, m["slug"])

    def test_same_host_museums_paused_together(self):
        # 403で止めた館と同じホストの館は、同じく巡回を止める(東京国立近代美術館と国立工芸館は www.momat.go.jp)
        import urllib.parse
        mods = crawl.load_museums()
        host = {m.MUSEUM["slug"]: urllib.parse.urlsplit(m.MUSEUM["base_url"]).netloc for m in mods}
        paused_hosts = {host[m.MUSEUM["slug"]] for m in mods if m.MUSEUM.get("paused")}
        for m in mods:
            if host[m.MUSEUM["slug"]] in paused_hosts:
                self.assertTrue(m.MUSEUM.get("paused"), m.MUSEUM["slug"])
        self.assertEqual(host["momat"], host["craft"])
        self.assertIn("www.momat.go.jp", paused_hosts)

    def test_excluded_museums_not_present(self):
        # リンク条件(京博・上野の森)・403(中之島)・JS必須(MOT)で最初は外す館(依頼文 2026-12-24)
        slugs = {m.MUSEUM["slug"] for m in crawl.load_museums()}
        for host in ("kyohaku", "uenomori", "nakka", "mot"):
            self.assertNotIn(host, slugs)
        urls = json.dumps([m.MUSEUM for m in crawl.load_museums()], ensure_ascii=False)
        for host in ("kyohaku.go.jp", "ueno-mori.org", "nakka-art.jp", "mot-art-museum.jp"):
            self.assertNotIn(host, urls)


if __name__ == "__main__":
    unittest.main()
