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
        self.assertEqual(len(self.slugs), 27)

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

    def test_nezu_schedule_past_and_plans(self):
        r = self.rec("nezu", "v122")
        self.assertEqual((r["title"], r["start"], r["end"], r["venue"]), ("彫る漆", "2026-12-05", "2027-01-17", "展示室 1・2"))
        self.assertIn("1400円", r["fee"])
        self.assertTrue(r["closed"] and r["hours"])
        # 個別ページの無い予告は仮ID、過去一覧は2009年の新創から
        self.assertEqual(self.rec("nezu", "plan-20270130")["title"], "根津美術館の仏像コレクション")
        self.assertEqual(self.rec("nezu", "v1")["start"] if ("nezu", "v1") in self.recs else "2009-10-07",
                         min(x["start"] for (m, _), x in self.recs.items() if m == "nezu"))
        # スケジュールと過去一覧の両方にある展覧会はスケジュールの展覧会名
        self.assertEqual(self.rec("nezu", "v121")["title"], "舞楽装束")

    def test_yamatane_double_dash_and_fee_cut(self):
        r = self.rec("yamatane", "2026-yamatane-collection2")
        self.assertEqual((r["start"], r["end"]), ("2026-12-12", "2027-03-07"))
        self.assertEqual(r["category"], "開館60周年記念特別展 4")
        self.assertNotIn("相互割引", r["fee"])
        self.assertEqual(self.rec("yamatane", "2026-flower2026")["start"], "2026-02-28")
        self.assertGreaterEqual(self.summary["museums"]["yamatane"]["listed"], 50)  # サイトマップの展覧会ページも一覧に入る

    def test_sompo_schedule_and_detail(self):
        r = self.rec("sompo", "2025-togoseiji-130th-anniversary")
        self.assertEqual((r["title"], r["start"], r["end"]), ("生誕130年 東郷青児展", "2027-01-09", "2027-02-21"))
        self.assertIn("1,600円", r["fee"])
        self.assertIn("月曜日", r["closed"])
        self.assertNotIn("説明文", r["closed"])
        self.assertIn("10:00", r["hours"])
        self.assertTrue(r["lastmod"])
        self.assertTrue(self.rec("sompo", "2026-photography_and_architecture")["tentative"])

    def test_hanga_ids_across_fiscal_years(self):
        r = self.rec("hanga", "e638")
        self.assertEqual((r["start"], r["end"], r["venue"], r["fee"]), ("2026-11-27", "2027-02-23", "常設展示室", "無料"))
        self.assertEqual(r["category"], "ミニ企画展")
        # 前年度の過去ページと今年度のスケジュールの両方にある展覧会は1件(番号のID)
        self.assertEqual(self.rec("hanga", "e628")["url"], "https://hanga-museum.jp/exhibition/schedule/2026-628")
        # HTMLコメントの中の古い年度(2017年度)は拾わない
        self.assertNotIn(("hanga", "e333"), self.recs)

    def test_kanagawamoma_venues(self):
        r = self.rec("kanagawamoma", "2026-matsumoto-yoko")
        self.assertEqual((r["venue"], r["start"], r["end"]), ("葉山館", "2026-11-28", "2027-02-28"))
        self.assertIn("午前9時30分", r["hours"])
        self.assertNotIn("開催時間", r["closed"])
        self.assertEqual(self.rec("kanagawamoma", "2026-a-collection1")["venue"], "鎌倉別館")
        self.assertEqual(self.rec("kanagawamoma", "x-h-20270313-k")["title"], "須田悦弘")
        venues = {x["venue"] for (m, _), x in self.recs.items() if m == "kanagawamoma"}
        self.assertEqual(venues, {"葉山館", "鎌倉別館"})
        self.assertNotRegex(self.rec("kanagawamoma", "2025-uchima-ansei-and-toshiko")["title"], "あんせい")

    def test_mitsui_schedule_past_and_current_page(self):
        r = self.rec("mitsui", "s20261212")
        self.assertEqual((r["title"], r["start"], r["end"]), ("国宝 雪松図と四季", "2026-12-12", "2027-01-30"))
        self.assertEqual(r["url"], "https://www.mitsui-museum.jp/exhibition/index.html")
        self.assertIn("1,200", r["fee"])
        self.assertTrue(r["closed"] and r["hours"])
        r = self.rec("mitsui", "s20270413")
        self.assertEqual((r["category"], r["title"]), ("特別展", "ワンニャン対決！ 犬と猫の日本美術史"))
        self.assertEqual(self.rec("mitsui", "s20051008")["category"], "開館記念特別展 I")
        # [第1部][第2部]の会期
        self.assertEqual([p["label"] for p in self.rec("mitsui", "s20200701")["parts"]], ["第1部", "第2部"])

    def test_ota_schedule_parts_fee_and_old_pages(self):
        r = self.rec("ota", "anatanoshiranai")
        self.assertEqual((r["start"], r["end"]), ("2026-12-12", "2027-01-17"))
        self.assertIn("10時30分", r["hours"])
        self.assertIn("1000円", r["fee"])
        self.assertIn("休館", r["closed"])
        r = self.rec("ota", "yukakubijutsu")
        self.assertEqual([p["label"] for p in r["parts"]], ["前期", "後期"])
        self.assertIn("1200円", r["fee"])
        self.assertEqual(self.rec("ota", "80oharakoson")["start"], "2025-04-03")   # 前年度の年度別ページ

    def test_senoku_tokyo_only(self):
        ids = {i for m, i in self.recs if m == "senoku"}
        self.assertIn("t_202701_collectiondig", ids)
        self.assertNotIn("20270327_bronzegallery", ids)   # 京都館(ページ下の京都の展覧会情報)
        self.assertNotIn("202703_bambooart", ids)
        r = self.rec("senoku", "t_202701_collectiondig")
        self.assertEqual((r["start"], r["end"]), ("2027-01-30", "2027-03-22"))
        self.assertIn("六本木", r["venue"])
        self.assertIn("1200円", r["fee"])
        self.assertEqual(self.rec("senoku", "t_202611_karamono")["end"], "2026-12-13")

    def test_fuchu_kara_made(self):
        r = self.rec("fuchu", "2026_PostalArt")
        self.assertEqual((r["start"], r["end"]), ("2026-12-12", "2027-02-21"))
        self.assertIn("800円", r["fee"])
        self.assertNotIn("注記", r["fee"])
        self.assertEqual(self.rec("fuchu", "2027_TaniBuncho")["end"], "2027-05-09")
        # これまでの企画展は会期が無いので、個別ページを読むまでは記録しない(一覧の件数には入る)
        self.assertGreaterEqual(self.summary["museums"]["fuchu"]["listed"], 100)

    def test_momas_schedule_and_kikaku_archive(self):
        r = self.rec("momas", "2026uchima")
        self.assertEqual((r["start"], r["end"], r["category"]), ("2026-10-10", "2027-01-17", "企画展"))
        self.assertEqual([p["label"] for p in r["parts"]], ["前期", "後期"])
        self.assertIn("2階企画展示室", r["venue"])
        self.assertIn("1,400円", r["fee"])
        self.assertTrue(r["hours"] and r["closed"])
        self.assertEqual(self.rec("momas", "2026momas03")["category"], "MOMASコレクション")
        self.assertEqual(self.rec("momas", "artist-project210")["fee"], "無料")
        self.assertEqual(self.rec("momas", "k19821103")["start"], "1982-11-03")   # 開館記念展(リンクなし)
        titles = {x["title"] for (m, _), x in self.recs.items() if m == "momas"}
        self.assertFalse(any("県展" in t for t in titles))   # 公募展は対象外

    def test_chiba_excludes_traveling_and_ticket(self):
        ids = {i for m, i in self.recs if m == "chiba"}
        self.assertNotIn("event-12397", ids)   # 千葉県移動美術館(柏市の会場)
        titles = {x["title"] for (m, _), x in self.recs.items() if m == "chiba"}
        self.assertFalse(any("移動美術館" in t or "チケット" in t for t in titles))
        r = self.rec("chiba", "event-11041")
        self.assertEqual((r["start"], r["end"], r["category"]), ("2027-01-30", "2027-04-11", "企画展"))
        self.assertIn("1,000円", r["fee"])
        self.assertIn("千葉県立美術館", r["venue"])
        self.assertEqual(self.rec("chiba", "event-11025")["category"], "コレクション展")

    def test_yokosuka_categories_and_taniuchi(self):
        r = self.rec("yokosuka", "20260905-996")
        self.assertEqual((r["category"], r["venue"]), ("谷内六郎館", "谷内六郎館"))
        self.assertIn("12月29日", r["closed"])
        self.assertEqual(self.rec("yokosuka", "20270313-931")["start"], "2027-03-13")
        self.assertEqual(self.rec("yokosuka", "20250913-1004")["end"], "2025-11-03")   # 前年度のアーカイブ

    def test_kyuhaku_special_and_4f(self):
        r = self.rec("kyuhaku", "s78")
        self.assertEqual((r["start"], r["end"], r["category"]), ("2026-10-31", "2027-01-11", "特別展"))
        self.assertIn("2,000円", r["fee"])
        self.assertNotIn("。", r["fee"])
        self.assertEqual(self.rec("kyuhaku", "s79")["start"], "2027-04-24")   # 個別ページ前の特別展はチラシのフォルダ名
        r = self.rec("kyuhaku", "pre204")
        self.assertEqual((r["category"], r["venue"]), ("新春特別公開", "文化交流展示室 J室（旧 第9室）"))
        self.assertEqual(self.rec("kyuhaku", "pre200")["title"], "科学の眼でみる遼の金工品")   # 括弧のふりがなを捨てる
        ids = {i for m, i in self.recs if m == "kyuhaku"}
        self.assertFalse(any(i.startswith("t") for i in ids))   # きゅーはくツアーは対象外

    def test_titles_have_no_markup_leftovers(self):
        for r in self.recs.values():
            self.assertNotRegex(r["title"], r"-->|<|>", r["id"])
        self.assertEqual(self.rec("ejrcf", "202611_astrup")["title"], "ニコライ・アストルップ 創造する庭")

    def test_ids_are_safe(self):
        for (_, i) in self.recs:
            self.assertRegex(i, crawl.ID_RE)


class OldDetailPagesTest(unittest.TestCase):
    """過去分(--backfill)で読む古い個別ページ。日次の保存ページ巡回では予算の都合で読まない分を直接確かめる。"""

    def test_sompo_2019(self):
        from museums import sompo
        f = sompo.parse_detail((FIX / "sompo-leo-lionni.html").read_text(encoding="utf-8"))
        self.assertEqual(f["title"], "みんなのレオ・レオーニ展")
        self.assertTrue(crawl.periods.parse_period(f["period_text"]))
        self.assertTrue(f["fee"] and f["hours"])

    def test_yamatane_2016(self):
        from museums import yamatane
        e = crawl.mc.Entry(id="2016-jakuchu", url="https://www.yamatane-museum.jp/exhibitions/2016/jakuchu.html")
        f = yamatane.parse_detail((FIX / "yamatane-jakuchu.html").read_text(encoding="utf-8"), e)
        self.assertTrue(f["title"].startswith("伊藤若冲"))
        self.assertNotIn("（2016年）", f["title"])
        self.assertEqual(crawl.periods.parse_period(f["period_text"])["start"], "2016-01-03")

    def test_yamatane_fee_drops_promotion_before_mutual_discount(self):
        from museums import yamatane
        fee = "一般1400円(1200円)、中学生以下無料(付添者の同伴が必要です)"
        self.assertEqual(yamatane.cut_fee(fee + " 作品を一堂に展示！特別展です。相互割引サービス 100円引き"), fee)
        self.assertEqual(yamatane.cut_fee(fee + " 相互割引サービス 100円引き"), fee)

    def test_ota_before2007_and_2015(self):
        from museums import ota
        u = "https://www.ukiyoe-ota-muse.jp/exhibition/before2007"
        es = ota.parse_index((FIX / "ota-before2007.html").read_text(encoding="utf-8"), u, TODAY)
        self.assertGreater(len(es), 200)
        self.assertEqual(len({e.id for e in es}), len(es))
        self.assertTrue(all(e.id.startswith("o") and e.url == u for e in es))
        es = ota.parse_index((FIX / "ota-2015.html").read_text(encoding="utf-8"), "x", TODAY)
        e = next(x for x in es if x.id == "2015_hirosige_kiyochika")
        self.assertEqual(e.category, "特別展")
        rec = crawl.build_record("ota", e, TODAY)
        self.assertEqual([p["label"] for p in rec["parts"]], ["前期", "後期"])

    def test_senoku_old_japanese_slugs_and_kyoto_guard(self):
        from museums import senoku
        es = senoku.parse_past((FIX / "senoku-past-4.html").read_text(encoding="utf-8"), TODAY)
        self.assertEqual(len(es), 20)
        self.assertTrue(any(e.id.startswith("u") for e in es))
        for e in es:
            self.assertRegex(e.id, crawl.ID_RE)
        with self.assertRaises(ValueError):
            senoku.parse_detail("<dl><dt>会期</dt><dd>2027.1.1～2027.2.1</dd><dt>会場</dt><dd>泉屋博古館（京都・鹿ヶ谷）</dd></dl>")

    def test_fuchu_old_detail_with_parts(self):
        from museums import fuchu
        f = fuchu.parse_detail((FIX / "fuchu-haeru.html").read_text(encoding="utf-8"))
        e = crawl.mc.Entry(id="2021_1_haeru", url="x", title="映えるNIPPON", period_text=f["period_text"],
                           period_extra=f["period_extra"])
        rec = crawl.build_record("fuchu", e, TODAY)
        self.assertEqual((rec["start"], rec["end"]), ("2021-05-22", "2021-07-11"))
        self.assertEqual([p["label"] for p in rec["parts"]], ["前期", "後期"])

    def test_fuchu_period_without_year(self):
        from museums import fuchu
        html = ("<title>x</title><h2>会期</h2><p>3月4日（土曜日）から4月16日（日曜日）</p>"
                "<h2>開館時間</h2><p>午前10時から午後5時</p><p>注記：入場は午後4時半まで</p>")
        past = {e.id: e for e in fuchu.parse_past((FIX / "fuchu-kikakuitiran.html").read_text(encoding="utf-8"))}
        e = past["aododenzen"]
        self.assertEqual(e.ref_year, 2006)
        f = fuchu.parse_detail(html, e, TODAY)
        self.assertNotIn("注記", f["hours"] or "")
        e.period_text = f["period_text"]
        rec = crawl.build_record("fuchu", e, TODAY)
        self.assertEqual((rec["start"], rec["end"]), ("2006-03-04", "2006-04-16"))
        unknown = crawl.mc.Entry(id="unknown", url="https://www.city.fuchu.tokyo.jp/art/x.html", title="x")
        self.assertIsNone(fuchu.parse_detail(html, unknown, TODAY)["period_text"])
        self.assertTrue(set(fuchu.YEARS) <= set(past))

    def test_fuchu_old_combined_heading_and_no_heading(self):
        # 「会期・開館時間」とまとめた見出し(2008〜2012年ごろ)と、見出しが無いページ(南蛮)
        from museums import fuchu
        f = fuchu.parse_detail((FIX / "fuchu-jinbutsu.html").read_text(encoding="utf-8"))
        e = crawl.mc.Entry(id="jinbutsu", url="x", title="x", period_text=f["period_text"],
                           period_extra=f["period_extra"])
        rec = crawl.build_record("fuchu", e, TODAY)
        self.assertEqual((rec["start"], rec["end"]), ("2011-03-25", "2011-05-08"))
        self.assertEqual([p["label"] for p in rec["parts"]], ["前期", "後期"])
        n = fuchu.parse_detail((FIX / "fuchu-nanban.html").read_text(encoding="utf-8"))
        e = crawl.mc.Entry(id="nanban", url="x", title="x", period_text=n["period_text"])
        rec = crawl.build_record("fuchu", e, TODAY)
        self.assertEqual((rec["start"], rec["end"]), ("2008-03-15", "2008-05-11"))
        self.assertNotIn("注記", f["fee"] or "")

    def test_ota_japanese_slug_id(self):
        # 日本語(%エンコード)の slug は「u」+ハッシュ。英数字の slug はそのまま
        from museums import ota
        u = "https://www.ukiyoe-ota-muse.jp/%e6%9c%88%e5%b2%a1%e8%8a%b3%e5%b9%b4/"
        self.assertRegex(ota._id_from_url(u), r"^u[0-9a-f]{10}$")
        self.assertRegex(ota._id_from_url(u), crawl.ID_RE)
        self.assertEqual(ota._id_from_url(u), ota._id_from_url(u.upper().replace("HTTPS://WWW.UKIYOE-OTA-MUSE.JP", "https://www.ukiyoe-ota-muse.jp")))
        self.assertEqual(ota._id_from_url("https://www.ukiyoe-ota-muse.jp/yukakubijutsu/"), "yukakubijutsu")

    def test_chiba_old_page_slug(self):
        from museums import chiba
        es = chiba.parse_list((FIX / "chiba-past-9.html").read_text(encoding="utf-8"), TODAY)
        self.assertEqual([e.id for e in es], ["page-1518668908293"])

    def test_yokosuka_detail_and_old_archive(self):
        from museums import yokosuka
        e = crawl.mc.Entry(id="20261114-1008", url="x", category="企画展")
        f = yokosuka.parse_detail((FIX / "yokosuka-migishi.html").read_text(encoding="utf-8"), e)
        self.assertEqual(f["hours"], "10:00～18:00")
        self.assertIn("1,500", f["fee"])
        self.assertIsNone(f["venue"])
        es = yokosuka.parse_archive((FIX / "yokosuka-2010.html").read_text(encoding="utf-8"), TODAY)
        self.assertEqual(len(es), 6)

    def test_kyuhaku_can_exclude_4f(self):
        from museums import kyuhaku
        html = (FIX / "kyuhaku-schedule.html").read_text(encoding="utf-8")
        try:
            kyuhaku.INCLUDE_4F = False
            self.assertEqual({e.category for e in kyuhaku.parse_schedule(html, TODAY)}, {"特別展"})
        finally:
            kyuhaku.INCLUDE_4F = True

    def test_mitsui_detail_must_match_period(self):
        from museums import mitsui
        html = (FIX / "mitsui-index.html").read_text(encoding="utf-8")
        with self.assertRaises(ValueError):   # 案内ページの展覧会が替わっていたら使わない
            mitsui.parse_detail(html, crawl.mc.Entry(id="s20270211", url="x"), TODAY)
        self.assertTrue(mitsui.parse_detail(html, crawl.mc.Entry(id="s20261212", url="x"), TODAY)["fee"])

    def test_sompo_japanese_slug_id(self):
        from museums import sompo
        u = "https://www.sompo-museum.org/exhibitions/2014/%e3%82%af%e3%82%a4%e3%83%b3%e3%83%86%e3%83%83%e3%83%88/"
        self.assertRegex(sompo._id(u), r"^2014-u[0-9a-f]{10}$")
        self.assertEqual(sompo._id(u), sompo._id(u.upper().replace("HTTPS://WWW.SOMPO-MUSEUM.ORG/EXHIBITIONS/", "https://www.sompo-museum.org/exhibitions/")))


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
