"""開催概要の欄の後始末(museum_common.sanitize_facts・料金表のまとめ・写真美術館の読む範囲)のテスト。

2026-12-27 の監査(開館時間などへの文章混入・観覧料の料金区分欠け)で見つかった形を、短く切った値で確かめる。
ネットワークには触れない。最後に data/exhibitions の全件が後始末済みであることも確かめる(再発の見張り)。
"""
import glob
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import museum_common as mc  # noqa: E402
from museums import topmuseum  # noqa: E402

KEYS = ("venue", "closed", "hours", "fee")


def s(**kw):
    return mc.sanitize_facts({k: kw.get(k) for k in KEYS})


class SanitizeHoursClosedTest(unittest.TestCase):
    def test_cuts_copyright(self):
        self.assertEqual(s(hours="午前9時30分-午後5時30分 ※入館時間は閉館30分前まで ©2023 Example Inc.")["hours"],
                         "午前9時30分-午後5時30分 ※入館時間は閉館30分前まで")

    def test_cuts_place_and_access(self):
        self.assertEqual(s(hours="午前10時－午後5時（入館は午後4時30分まで） 場所 東京都千代田区 交通 竹橋駅徒歩8分")["hours"],
                         "午前10時－午後5時（入館は午後4時30分まで）")
        self.assertEqual(s(closed="月曜日 ただし4月26日は開館。 交通 JR上野駅公園口より徒歩10分")["closed"],
                         "月曜日 ただし4月26日は開館。")

    def test_cuts_link_text(self):
        self.assertEqual(s(hours="10:00-18:00（入場は閉館の30分前まで） 夜間開館など開館時間の詳細はこちら")["hours"],
                         "10:00-18:00（入場は閉館の30分前まで）")
        self.assertEqual(s(hours="午前10時～午後5時（入館は午後4時30分まで）。 詳しくは、こちら → 夜間開館のお知らせ")["hours"],
                         "午前10時～午後5時（入館は午後4時30分まで）。")

    def test_event_values_dropped(self):
        # 関連イベントの時刻・案内を開館時間として拾ったもの
        for v in ("14:00-15:00 ■ガイドスタッフによる鑑賞プログラム ※参加無料（要観覧券）／申込不要",
                  "18:00 定員｜50名（事前申込制、先着順）",
                  "14:00～16:00 会場｜1Fスタジオ 定員｜50名 参加費｜無料",
                  "14:00- 日程： 2007年9月9日(日)",
                  "15:00～16:30"):
            self.assertIsNone(s(hours=v)["hours"], v)
        self.assertIsNone(s(venue="東京都写真美術館 1階アトリエ（定員 50名）")["venue"])
        self.assertIsNone(s(venue="イタリア文化会館 ホール ＊事前予約制")["venue"])

    def test_hours_in_closed_moved(self):
        r = s(closed="月曜日 年末年始(12月28日（水）～1月4日（木）)午前10時～午後5時（入館は、午後4時30分まで）")
        self.assertEqual(r["closed"], "月曜日 年末年始(12月28日（水）～1月4日（木）)")
        self.assertEqual(r["hours"], "午前10時～午後5時（入館は、午後4時30分まで）")
        r = s(closed="毎週月曜日 時間：10:00～20:00(入館は閉館の30分前まで、最終日は18:00まで)")
        self.assertEqual(r["closed"], "毎週月曜日")
        self.assertEqual(r["hours"], "10:00～20:00(入館は閉館の30分前まで、最終日は18:00まで)")
        # 開館時間がもうあるときは、休館日から切るだけで上書きしない
        r = s(closed="月曜日 午前10時～午後5時（入館は午後4時30分まで）", hours="10:00-17:00")
        self.assertEqual((r["closed"], r["hours"]), ("月曜日", "10:00-17:00"))

    def test_ordinary_values_unchanged(self):
        ok = {"hours": "10:00～22:00 ※火曜日のみ17:00まで",
              "closed": "毎週月曜日（ただし月曜日が祝日の場合は開館し、翌平日休館） ※2018年1月2日･3日は11:00～18:00開館",
              "venue": "東京都庭園美術館（本館＋新館）",
              "fee": "一般 1,200(1,000)円 大学・高校生 700(600)円 中学生以下 無料"}
        self.assertEqual(mc.sanitize_facts(ok), ok)
        for h in ("午前11時00分～ 午後6時00分", "平日：午前10時～午後5時", "2月 9:30～16:30（入館は16:00まで）", "調整中"):
            self.assertEqual(s(hours=h)["hours"], h)


class FeeTest(unittest.TestCase):
    def test_unlabeled_amounts_dropped(self):
        for v in ("一般 1,400円 1,120円 1,120円 890円", "一般 300円 250円 250円 大学生 150円",
                  "一般 ４２０円 ２１０円 学生 １３０円 ７０円"):
            self.assertIsNone(s(fee=v)["fee"], v)

    def test_labeled_amounts_kept(self):
        for v in ("一般 2,400円（前売 2,200円） 大学生 1,300円（前売 1,100円）",
                  "当日券 1,500円（一般）、 1,200円（大学生）、 800円（高校生）",
                  "一般200円（100円） 大学生70円（40円）",
                  "一般 800（640）円／学生 700（560）円",
                  "一般：個人 1,000円／団体（20名以上） 900円"):
            self.assertEqual(s(fee=v)["fee"], v)

    def test_fee_table_flattened_with_column_labels(self):
        html = ("<h2>観覧料</h2><table><thead><tr><th></th><th>当日</th><th>団体</th></tr></thead><tbody>"
                "<tr><th>一般</th><td>1,400円</td><td>1,120円</td></tr>"
                "<tr><th>大学生</th><td><span>1,120</span><span>円</span></td><td>890円</td></tr>"
                "</tbody></table>")
        lines = mc.html_to_lines("<p>会期</p><p>2027年1月16日（土）～3月28日（日）</p>" + html.replace("<h2>観覧料</h2>", "<p>観覧料</p>"))
        self.assertIn("一般：当日 1,400円／団体 1,120円", lines)
        f = mc.overview_facts(lines)
        self.assertEqual(f["fee"], "一般：当日 1,400円／団体 1,120円 大学生：当日 1,120円／団体 890円")

    def test_non_fee_table_unchanged(self):
        html = "<table><tr><th>会期</th><td>2027年1月16日</td></tr></table>"
        self.assertEqual(mc.html_to_lines(html), ["会期", "2027年1月16日"])

    def test_table_without_header_unchanged(self):
        html = "<table><tr><th>一般</th><td>1,000円</td></tr><tr><th>大学生</th><td>800円</td></tr></table>"
        self.assertEqual(mc.html_to_lines(html), ["一般", "1,000円", "大学生", "800円"])


class StopLabelTest(unittest.TestCase):
    def test_access_and_copyright_lines_stop_field(self):
        lines = ["会期", "2027年4月20日（火）～6月13日（日）", "休館日", "月曜日", "交通", "JR上野駅より徒歩10分",
                 "開館時間", "9:30～17:00", "©2027 Example"]
        f = mc.overview_facts(lines)
        self.assertEqual(f["closed"], "月曜日")
        self.assertEqual(f["hours"], "9:30～17:00")


class TopmuseumWindowTest(unittest.TestCase):
    def test_event_section_not_read(self):
        html = ("<p>開催期間：2027年3月6日（土）～6月6日（日）</p><p>休館日：毎週月曜日</p><p>料金：一般 700円</p>"
                "<p>（説明文）</p>" + "".join(f"<p>行{i}</p>" for i in range(6)) +
                "<h3>関連イベント</h3><p>時間：14:00～16:00</p><p>会場：1Fスタジオ</p>")
        f = topmuseum.parse_detail(html)
        self.assertEqual(f["closed"], "毎週月曜日")
        self.assertEqual(f["fee"], "一般 700円")
        self.assertIsNone(f["hours"])
        self.assertIsNone(f["venue"])


class DataAlreadySanitizedTest(unittest.TestCase):
    """保存済みのデータが後始末済みであること(監査の形が data/ に戻ってこない見張り)。"""

    def test_all_records(self):
        bad = []
        for f in sorted(glob.glob(str(ROOT / "data/exhibitions/*/*.json"))):
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            cur = {k: d.get(k) for k in KEYS}
            if mc.sanitize_facts(cur) != cur:
                bad.append(f"{d['museum']}/{d['id']}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
