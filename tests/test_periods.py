"""会期パーサー(scripts/periods.py)のテスト。館ごとの書式の揺れを実例で固定する。"""
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import periods  # noqa: E402

TODAY = datetime.date(2026, 12, 24)


def rng(text, ref_year=None, today=TODAY):
    p = periods.parse_period(text, ref_year, today)
    return (p["start"], p["end"]) if p else None


class ParseRangeTest(unittest.TestCase):
    def test_full_years_with_weekday(self):
        self.assertEqual(rng("2026年11月14日(土)～2027年3月28日(日)"), ("2026-11-14", "2027-03-28"))

    def test_end_year_omitted(self):
        self.assertEqual(rng("2027年4月24日(土)～8月22日(日)"), ("2027-04-24", "2027-08-22"))

    def test_end_year_omitted_crossing_new_year(self):
        # 終了の月日が開始より前なら翌年
        self.assertEqual(rng("2026年10月28日（水）～1月11日（月）"), ("2026-10-28", "2027-01-11"))

    def test_start_year_omitted(self):
        self.assertEqual(rng("10月10日 ( 土 ) 〜 2027年1月10日 ( 日 )"), ("2026-10-10", "2027-01-10"))

    def test_dotted(self):
        self.assertEqual(rng("2026.10.31（土）～ 2027.3.28（日）"), ("2026-10-31", "2027-03-28"))

    def test_english_weekday_and_short_end(self):
        self.assertEqual(rng("2026.10.24 sat. - 01.17 sun."), ("2026-10-24", "2027-01-17"))

    def test_square_bracket_weekday_and_fullwidth_dash(self):
        self.assertEqual(rng("2026年10月24日[土]－2027年2月21日[日]"), ("2026-10-24", "2027-02-21"))

    def test_long_vowel_separator_and_holiday(self):
        self.assertEqual(rng("2027.2.23 [火・祝] ー 5.30 [日]"), ("2027-02-23", "2027-05-30"))

    def test_fullwidth_digits(self):
        self.assertEqual(rng("２０２７年３月９日（火）～５月９日（日）"), ("2027-03-09", "2027-05-09"))

    def test_spaces_inside_dates(self):
        # 歴博の「2027年3月 9日(火)」のような桁そろえの空白
        self.assertEqual(rng("2027年3月 9日(火)～2027年5月 9日(日)"), ("2027-03-09", "2027-05-09"))

    def test_wareki_note(self):
        self.assertEqual(rng("2027(令和9)年1月19日(火)～3月14日(日)"), ("2027-01-19", "2027-03-14"))

    def test_no_year_uses_ref_year(self):
        self.assertEqual(rng("4月18日(土)～7月2日(日)", ref_year=2017), ("2017-04-18", "2017-07-02"))

    def test_no_year_uses_nearest_year(self):
        self.assertEqual(rng("1月19日(火)～3月14日(日)"), ("2027-01-19", "2027-03-14"))

    def test_garbled_question_mark_separator(self):
        # 国立新美術館の2007〜2009年のページは「〜」が「?」に化けている
        self.assertEqual(rng("2007年9月5日(水)?10月22日(月)"), ("2007-09-05", "2007-10-22"))
        self.assertEqual(rng("2009年3月25日（水） ? 6月１日（月）"), ("2009-03-25", "2009-06-01"))

    def test_figure_dash(self):
        # 国立工芸館の古い記録は U+2012(‒)
        self.assertEqual(rng("1990年1月5日‒2月12日（34日間）"), ("1990-01-05", "1990-02-12"))

    def test_box_drawing_dash(self):
        self.assertEqual(rng("2001年7月20日（祝・金）─9月9日（日）"), ("2001-07-20", "2001-09-09"))

    def test_wareki_only(self):
        self.assertEqual(rng("平成8年9月20日（金）～ 平成8年11月4日（月）"), ("1996-09-20", "1996-11-04"))
        self.assertEqual(rng("2000(平成12)年12月1日（金）～平成13年2月18日（日）"), ("2000-12-01", "2001-02-18"))
        self.assertEqual(rng("令和元年5月1日～令和2年1月5日"), ("2019-05-01", "2020-01-05"))
        self.assertEqual(rng("2003年（平成15年）1月18日（土）～3月9日（日）"), ("2003-01-18", "2003-03-09"))

    def test_wareki_with_western_year(self):
        self.assertEqual(rng("平成19（2007）年1月21日（日）?2月4日（日）"), ("2007-01-21", "2007-02-04"))

    def test_day_only_end(self):
        self.assertEqual(rng("2018年6月13日（水）～24日（日）"), ("2018-06-13", "2018-06-24"))

    def test_stray_gt_after_dash(self):
        self.assertEqual(rng("2021年2月3日（水）～>5月10日（月）4月24日（土） ※会期変更"), ("2021-02-03", "2021-05-10"))

    def test_invalid_date_is_rejected(self):
        self.assertIsNone(rng("2027年2月30日～3月5日"))

    def test_too_long_is_rejected(self):
        self.assertIsNone(rng("2020年1月1日～2027年1月1日"))

    def test_unreadable(self):
        self.assertIsNone(rng("会期未定"))
        self.assertIsNone(rng(""))


class OpenEndTest(unittest.TestCase):
    def test_end_note_kept_as_text(self):
        p = periods.parse_period("2026年3月28日[土]― 2027年1月中旬予定", today=TODAY)
        self.assertEqual(p["start"], "2026-03-28")
        self.assertIsNone(p["end"])
        self.assertEqual(p["end_note"], "2027年1月中旬予定")

    def test_single_day(self):
        p = periods.parse_period("2027年5月5日(水・祝)", today=TODAY)
        self.assertEqual((p["start"], p["end"]), ("2027-05-05", "2027-05-05"))


class LabeledPeriodsTest(unittest.TestCase):
    def test_zenki_kouki(self):
        text = "［前期］2026年10月28日（水）～12月14日（月）\n［後期］12月16日（水）～2027年2月8日（月）"
        parts = periods.find_labeled_periods(text, 2026, TODAY)
        self.assertEqual([p["label"] for p in parts], ["前期", "後期"])
        self.assertEqual(parts[0]["end"], "2026-12-14")
        self.assertEqual((parts[1]["start"], parts[1]["end"]), ("2026-12-16", "2027-02-08"))

    def test_dai_n_bu(self):
        text = "第1部：2027年4月1日～4月30日／第2部：2027年5月2日～5月31日"
        parts = periods.find_labeled_periods(text, 2027, TODAY)
        self.assertEqual([p["label"] for p in parts], ["第1部", "第2部"])

    def test_inline_comma_separated(self):
        text = "前期：3月9日(火)～4月11日(日)、後期：4月13日(火)～5月9日(日)"
        parts = periods.find_labeled_periods(text, 2027, TODAY)
        self.assertEqual([(p["label"], p["start"]) for p in parts], [("前期", "2027-03-09"), ("後期", "2027-04-13")])


class BuildPeriodsTest(unittest.TestCase):
    def test_main_and_parts(self):
        r = periods.build_periods("2027年3月9日(火)～5月9日(日)",
                                  "前期：3月9日(火)～4月11日(日)\n後期：4月13日(火)～5月9日(日)", today=TODAY)
        self.assertEqual((r["start"], r["end"]), ("2027-03-09", "2027-05-09"))
        self.assertEqual(len(r["parts"]), 2)

    def test_parts_outside_main_are_dropped(self):
        r = periods.build_periods("2027年3月9日～5月9日", "前期：2026年1月1日～2月1日", today=TODAY)
        self.assertEqual(r["parts"], [])

    def test_main_from_parts_only(self):
        r = periods.build_periods("前期：2027年3月9日～4月11日", "後期：2027年4月13日～5月9日", today=TODAY)
        self.assertEqual((r["start"], r["end"]), ("2027-03-09", "2027-05-09"))

    def test_text_is_first_line(self):
        r = periods.build_periods("2027年3月9日～5月9日\n※会期中、展示替えがあります", today=TODAY)
        self.assertEqual(r["text"], "2027年3月9日～5月9日")

    def test_none(self):
        self.assertIsNone(periods.build_periods("未定", today=TODAY))


if __name__ == "__main__":
    unittest.main()
