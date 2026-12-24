"""巡回エンジン(scripts/crawl.py)のテスト。歯止め・更新検知(履歴)・取得の決まり(間隔・上限・robots・ブロック)。"""
import datetime
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import crawl  # noqa: E402
import museum_common as mc  # noqa: E402
from fetch import BlockedError, NotFoundError  # noqa: E402

TODAY = datetime.date(2026, 12, 24)


def fake_museum(slug, entries_fn, detail=None, **extra):
    mod = types.ModuleType(f"museums.{slug}")
    mod.MUSEUM = {"slug": slug, "name": slug, "pref": "東京都", "official_url": "https://example.com/",
                  "base_url": "https://example.com", "max_requests_per_run": 5, **extra}
    mod.list_entries = entries_fn
    if detail:
        mod.parse_detail = detail
    return mod


def entry(eid, title="展A", period="2027年1月10日～3月1日", **kw):
    return mc.Entry(id=eid, url=f"https://example.com/{eid}.html", title=title, period_text=period,
                    need_detail=kw.pop("need_detail", False), **kw)


class StubGetter:
    """URL → 本文の辞書で答える取得器。"""

    def __init__(self, pages=None, error=None):
        self.pages, self.error, self.counts = pages or {}, error, {}

    def for_museum(self, m):
        def get(url):
            self.counts[m["slug"]] = self.counts.get(m["slug"], 0) + 1
            if self.error:
                raise self.error
            if url not in self.pages:
                raise NotFoundError(url)
            return self.pages[url]
        return get


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = crawl.Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_once(self, mods, getter=None, today=TODAY, **kw):
        return crawl.run(mods, getter or StubGetter(), self.store, today, **kw)


class GuardTest(Base):
    def test_zero_entries_aborts_only_that_museum(self):
        ok = fake_museum("aaa", lambda get, today: mc.ListResult([entry("x1")]))
        empty = fake_museum("bbb", lambda get, today: mc.ListResult([]))
        s = self.run_once([ok, empty])
        self.assertEqual(s["museums"]["aaa"]["status"], "ok")
        self.assertEqual(s["museums"]["bbb"]["status"], "aborted")
        self.assertEqual(len(crawl.load_all(self.tmp.name)), 1)
        self.assertEqual(self.store.status()["bbb"]["fail_streak"], 1)

    def test_big_drop_aborts_and_keeps_data(self):
        many = [entry(f"e{i}") for i in range(10)]
        cur = {"list": many}
        mod = fake_museum("aaa", lambda get, today: mc.ListResult(cur["list"]))
        self.run_once([mod])
        cur["list"] = many[:3]
        s = self.run_once([mod])
        self.assertEqual(s["museums"]["aaa"]["status"], "aborted")
        self.assertEqual(len(crawl.load_all(self.tmp.name)), 10)

    def test_backfill_count_is_not_the_baseline(self):
        """過去分込みの件数を基準にして、翌日の毎日の一覧を「急減」と判定しない。"""
        many = [entry(f"e{i}") for i in range(10)]

        def lister(get, today, backfill=False):
            return mc.ListResult(many if backfill else many[:3])
        mod = fake_museum("aaa", lister)
        self.run_once([mod], backfill=True, initial=True)
        self.assertNotIn("listed", self.store.status()["aaa"])
        s = self.run_once([mod])
        self.assertEqual(s["museums"]["aaa"]["status"], "ok")
        self.assertEqual(self.store.status()["aaa"]["listed"], 3)
        self.run_once([mod], backfill=True)
        self.assertEqual(self.store.status()["aaa"]["listed"], 3)

    def test_min_entries(self):
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1")]), min_entries=5)
        self.assertEqual(self.run_once([mod])["museums"]["aaa"]["status"], "aborted")

    def test_bad_and_duplicate_ids(self):
        bad = fake_museum("aaa", lambda get, today: mc.ListResult([entry("../x")]))
        dup = fake_museum("bbb", lambda get, today: mc.ListResult([entry("e1"), entry("e1")]))
        s = self.run_once([bad, dup])
        self.assertEqual(s["museums"]["aaa"]["status"], "aborted")
        self.assertEqual(s["museums"]["bbb"]["status"], "aborted")

    def test_unreadable_ratio(self):
        items = [entry(f"e{i}", period="会期未定") for i in range(4)] + [entry("ok")]
        mod = fake_museum("aaa", lambda get, today: mc.ListResult(items))
        s = self.run_once([mod])
        self.assertEqual(s["museums"]["aaa"]["status"], "aborted")
        self.assertEqual(crawl.load_all(self.tmp.name), [])

    def test_blocked_stops_museum_others_continue(self):
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1")] if get("https://example.com/l") else []))
        g = StubGetter(error=BlockedError("HTTP 429", status=429))
        s = self.run_once([mod], g)
        self.assertEqual(s["museums"]["aaa"]["status"], "blocked")
        self.assertEqual(s["museums"]["aaa"]["requests"], 1)

    def test_broken_module_error_isolated(self):
        def boom(get, today):
            raise RuntimeError("書式が変わった")
        ok = fake_museum("bbb", lambda get, today: mc.ListResult([entry("x1")]))
        s = self.run_once([fake_museum("aaa", boom), ok])
        self.assertEqual(s["museums"]["aaa"]["status"], "error")
        self.assertEqual(s["museums"]["bbb"]["status"], "ok")

    def test_paused_museum_is_not_requested(self):
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1")] if get("https://example.com/l") else []),
                          paused="403のため")
        g = StubGetter({"https://example.com/l": "x"})
        s = self.run_once([mod], g)
        self.assertEqual(s["museums"]["aaa"]["status"], "paused")
        self.assertEqual(g.counts, {})

    def test_main_exit_code_when_all_fail(self):
        # run の戻りに ok が無ければ main は 1 を返す(ワークフローを失敗にして通知する)
        s = self.run_once([fake_museum("aaa", lambda get, today: mc.ListResult([]))])
        self.assertFalse(any(r["status"] == "ok" for r in s["museums"].values()))


class HistoryTest(Base):
    def test_tentative_to_official_and_period_change(self):
        cur = {"title": "ミルトン・エイヴリー展（仮称）", "period": "2027年10月9日～2028年1月30日"}
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1", cur["title"], cur["period"])]))
        self.run_once([mod])
        r = crawl.load_all(self.tmp.name)[0]
        self.assertTrue(r["tentative"])
        self.assertEqual(r["history"], [])
        cur.update(title="ミルトン・エイヴリー展", period="2027年10月9日～2028年2月6日")
        s = self.run_once([mod], today=TODAY + datetime.timedelta(days=1))
        r = crawl.load_all(self.tmp.name)[0]
        self.assertFalse(r["tentative"])
        self.assertEqual(r["end"], "2028-02-06")
        fields = [c["field"] for c in r["history"][0]["changes"]]
        self.assertEqual(fields, ["タイトル", "終了日"])
        self.assertEqual(r["history"][0]["date"], "2026-12-25")
        self.assertEqual(r["history"][0]["changes"][1]["before"], "2028-01-30")
        self.assertEqual(len(s["museums"]["aaa"]["changed"]), 1)

    def test_no_change_no_write(self):
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1")]))
        self.run_once([mod])
        s = self.run_once([mod], today=TODAY + datetime.timedelta(days=1))
        self.assertEqual(s["museums"]["aaa"]["new"], [])
        self.assertEqual(crawl.load_all(self.tmp.name)[0]["updated_on"], "2026-12-24")

    def test_disappeared_entries_are_kept(self):
        cur = {"list": [entry("e1"), entry("e2")]}
        mod = fake_museum("aaa", lambda get, today: mc.ListResult(cur["list"]))
        self.run_once([mod])
        cur["list"] = [entry("e2")]
        self.run_once([mod])
        self.assertEqual(len(crawl.load_all(self.tmp.name)), 2)

    def test_drop_ids_remove_replaced_plan(self):
        cur = {"res": mc.ListResult([entry("202704-plan")])}
        mod = fake_museum("aaa", lambda get, today: cur["res"])
        self.run_once([mod])
        cur["res"] = mc.ListResult([entry("202704_real")], drop_ids=["202704-plan"])
        s = self.run_once([mod])
        self.assertEqual([r["id"] for r in crawl.load_all(self.tmp.name)], ["202704_real"])
        self.assertEqual(s["museums"]["aaa"]["dropped"], ["202704-plan"])

    def test_detail_fills_facts_and_keeps_them(self):
        def detail(html, entry=None, today=None):
            return {"venue": "企画展示室", "closed": "月曜日", "hours": "10:00～18:00", "fee": "一般2,000円"}
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1", need_detail=True)]), detail,
                          detail_per_run=2)
        g = StubGetter({"https://example.com/e1.html": "<html></html>"})
        self.run_once([mod], g)
        r = crawl.load_all(self.tmp.name)[0]
        self.assertEqual((r["venue"], r["fee"], r["detail_on"]), ("企画展示室", "一般2,000円", "2026-12-24"))
        # 翌日は個別ページを読まない(refresh_days 未満)。前の事実は消えない
        s = self.run_once([mod], g, today=TODAY + datetime.timedelta(days=1))
        self.assertEqual(s["museums"]["aaa"]["details"], 0)
        self.assertEqual(crawl.load_all(self.tmp.name)[0]["closed"], "月曜日")

    def test_parts_from_detail_are_kept(self):
        """前期・後期が個別ページにしか無くても、読まなかった日に消さない。会期が変わったら残さない。"""
        def detail(html, entry=None, today=None):
            return {"period_extra": "前期 2027年1月10日～2月1日\n後期 2027年2月3日～3月1日"}
        cur = {"period": "2027年1月10日～3月1日"}
        mod = fake_museum("aaa", lambda get, today: mc.ListResult(
            [entry("e1", period=cur["period"], need_detail=True)]), detail, detail_per_run=2)
        g = StubGetter({"https://example.com/e1.html": "x"})
        self.run_once([mod], g)
        self.assertEqual(len(crawl.load_all(self.tmp.name)[0]["parts"]), 2)
        self.run_once([mod], g, today=TODAY + datetime.timedelta(days=1))
        r = crawl.load_all(self.tmp.name)[0]
        self.assertEqual((len(r["parts"]), r["history"]), (2, []))
        cur["period"] = "2027年1月10日～4月1日"
        self.run_once([mod], g, today=TODAY + datetime.timedelta(days=2))
        self.assertEqual(crawl.load_all(self.tmp.name)[0]["parts"], [])

    def test_detail_wins_values_do_not_flip_back(self):
        """個別ページの展覧会名・会期を優先する館で、読まなかった日に一覧の値へ戻さない。"""
        def detail(html, entry=None, today=None):
            return {"title": "正式な展覧会名", "period_text": "2027年1月12日～3月5日"}
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1", need_detail=True)]), detail,
                          detail_per_run=2, detail_title_wins=True, detail_period_wins=True)
        g = StubGetter({"https://example.com/e1.html": "x"})
        self.run_once([mod], g)
        self.run_once([mod], g, today=TODAY + datetime.timedelta(days=1))
        r = crawl.load_all(self.tmp.name)[0]
        self.assertEqual((r["title"], r["start"], r["end"], r["history"]),
                         ("正式な展覧会名", "2027-01-12", "2027-03-05", []))

    def test_detail_budget(self):
        items = [entry(f"e{i}", title=None, period=None, need_detail=True) for i in range(5)]

        def detail(html, entry=None, today=None):
            return {"title": "展", "period_text": "2027年1月1日～2月1日"}
        mod = fake_museum("aaa", lambda get, today: mc.ListResult(items), detail, detail_per_run=2)
        g = StubGetter({f"https://example.com/e{i}.html": "x" for i in range(5)})
        s = self.run_once([mod], g)
        self.assertEqual(s["museums"]["aaa"]["details"], 2)
        self.assertEqual(s["museums"]["aaa"]["pending_details"], 3)

    def test_initial_flag(self):
        mod = fake_museum("aaa", lambda get, today: mc.ListResult([entry("e1")]))
        self.run_once([mod], initial=True)
        self.assertTrue(crawl.load_all(self.tmp.name)[0]["initial"])


class GetterTest(unittest.TestCase):
    def make(self, robots="User-agent: *\nAllow: /\n", pages=None):
        """robots: robots.txt の本文(None は404、例外ならそれを上げる)。pages: URL → 本文か例外。"""
        calls, sleeps, clock = [], [], {"t": 0.0}

        def fetcher(url, ua):
            calls.append(url)
            if url.endswith("/robots.txt"):
                if robots is None:
                    raise NotFoundError(url)
                if isinstance(robots, Exception):
                    raise robots
                return robots
            v = (pages or {}).get(url, "ok")
            if isinstance(v, Exception):
                raise v
            return v

        def sleep(s):
            sleeps.append(s)
            clock["t"] += s
        g = crawl.Getter(fetcher=fetcher, sleep=sleep, monotonic=lambda: clock["t"])
        return g, calls, sleeps

    def museum(self, slug="aaa", limit=5):
        return {"slug": slug, "max_requests_per_run": limit}

    def test_interval_per_host(self):
        g, calls, sleeps = self.make()
        get = g.for_museum(self.museum())
        get("https://a.example/1")
        get("https://a.example/2")
        self.assertEqual(calls, ["https://a.example/robots.txt", "https://a.example/1", "https://a.example/2"])
        self.assertEqual(len(sleeps), 2)
        self.assertTrue(all(s >= crawl.MIN_INTERVAL for s in sleeps))

    def test_robots_disallow(self):
        g, calls, _ = self.make("User-agent: *\nDisallow: /private/\n")
        get = g.for_museum(self.museum())
        with self.assertRaises(crawl.RobotsDisallowedError):
            get("https://a.example/private/x")

    def test_robots_missing_means_allowed(self):
        g, _, _ = self.make(None)
        self.assertEqual(g.for_museum(self.museum())("https://a.example/x"), "ok")

    def test_robots_401_403_stops(self):
        # robots.txt が401・403なら「全許可」とみなさず、その館を止める(本体のURLへは進まない)
        for status in (401, 403):
            g, calls, _ = self.make(BlockedError(f"HTTP {status}", status=status))
            with self.assertRaises(BlockedError):
                g.for_museum(self.museum())("https://a.example/x")
            self.assertEqual(calls, ["https://a.example/robots.txt"], status)

    def test_block_stops_same_host_for_other_museums(self):
        # 1館で403が出たら、その回は同じホストの別の館もアクセスしない。別ホストは続ける
        g, calls, _ = self.make(pages={"https://a.example/1": BlockedError("HTTP 403", status=403)})
        with self.assertRaises(BlockedError):
            g.for_museum(self.museum("aaa"))("https://a.example/1")
        n = len(calls)
        with self.assertRaises(crawl.HostBlockedError):
            g.for_museum(self.museum("bbb"))("https://a.example/2")
        self.assertEqual(len(calls), n)  # 同じホストへはリクエストしていない
        self.assertEqual(g.counts.get("bbb", 0), 0)
        self.assertEqual(g.for_museum(self.museum("ccc"))("https://b.example/1"), "ok")

    def test_429_also_stops_same_host(self):
        g, calls, _ = self.make(pages={"https://a.example/1": BlockedError("HTTP 429", status=429)})
        with self.assertRaises(BlockedError):
            g.for_museum(self.museum("aaa"))("https://a.example/1")
        with self.assertRaises(crawl.HostBlockedError):
            g.for_museum(self.museum("bbb"))("https://a.example/2")
        self.assertNotIn("https://a.example/2", calls)

    def test_run_stops_same_host_museum_and_keeps_data(self):
        # run 全体: 1館目が403 → 同じホストの2館目はリクエストせず blocked、データはそのまま。別ホストの館は ok
        with tempfile.TemporaryDirectory() as d:
            store = crawl.Store(d)
            old = {"museum": "bbb", "id": "e1", "title": "前の記録"}
            store.save(old)
            g, calls, _ = self.make(pages={"https://a.example/list1": BlockedError("HTTP 403", status=403)})

            def lister(url):
                return lambda get, today: mc.ListResult([entry("e1")] if get(url) else [])
            mods = [fake_museum("aaa", lister("https://a.example/list1"), order=1),
                    fake_museum("bbb", lister("https://a.example/list2"), order=2),
                    fake_museum("ccc", lister("https://b.example/list"), order=3)]
            s = crawl.run(mods, g, store, TODAY)
            self.assertEqual(s["museums"]["aaa"]["status"], "blocked")
            self.assertEqual(s["museums"]["bbb"]["status"], "blocked")
            self.assertIn("a.example", s["museums"]["bbb"]["error"])
            self.assertEqual(s["museums"]["bbb"]["requests"], 0)
            self.assertEqual(s["museums"]["ccc"]["status"], "ok")
            self.assertNotIn("https://a.example/list2", calls)
            self.assertEqual(store.load_museum("bbb"), {"e1": old})

    def test_request_limit(self):
        g, _, _ = self.make()
        get = g.for_museum(self.museum(limit=2))
        get("https://a.example/1")  # robots.txt と合わせて2回
        with self.assertRaises(crawl.RequestLimitError):
            get("https://a.example/2")


class LoadTest(unittest.TestCase):
    def test_broken_json_is_not_silently_empty(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "exhibitions" / "aaa"
            p.mkdir(parents=True)
            (p / "e1.json").write_text("{broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                crawl.load_all(d)

    def test_validate_museum_rejects_bad_slug(self):
        mod = fake_museum("Bad", lambda get, today: None)
        with self.assertRaises(ValueError):
            crawl.validate_museum(mod, "Bad")


if __name__ == "__main__":
    unittest.main()
