import json
import os
import sys
import unittest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from krtrader import report_check as R  # noqa: E402

# 삼성전자 2026-10-28 대화에서 DART/Yahoo로 확인한 기준값(조 원)
SAMSUNG_REF = {"net_income": [44.26, 149.67], "cfo": [85.32, 196.73], "fcf": [33.16, 37.79, 69.55],
               "capex_ppe": [47.52, 52.15]}


def statuses(text, ref=SAMSUNG_REF):
    f, s = R.check_text(text, ref)
    return [(x.raw, x.status) for x in f], s


class ReportCheckTest(unittest.TestCase):
    def test_unit_error_is_fail(self):
        f, _ = statuses("자유현금흐름은 약 331조원입니다.")
        self.assertEqual(f, [("331조", "FAIL")])

    def test_correct_values_pass(self):
        f, _ = statuses("FCF는 약 37조 7,900억 원이고 CFO는 85조 3,151억 원입니다.")
        self.assertEqual([s for _, s in f], ["PASS", "PASS"])

    def test_lower_bound_phrase(self):
        f, _ = statuses("매년 50조 원이 넘는 대규모 CapEx를 집행합니다.")
        self.assertEqual(f, [("50조", "PASS")])

    def test_lower_bound_does_not_hide_big_error(self):
        f, _ = statuses("FCF는 331조원이 넘는 현금입니다.")
        self.assertEqual(f[0][1], "FAIL")

    def test_prior_year_is_unverified_not_fail(self):
        f, _ = statuses("CFO는 85조 3,151억 원으로 전년(약 72조 9,826억 원) 대비 증가했습니다.")
        self.assertEqual([s for _, s in f], ["PASS", "UNVERIFIED"])

    def test_gross_profit_is_not_checked_as_revenue(self):
        f, skipped = statuses("총 매출 485조 2,720억 원 중 매출총이익이 278조 9,570억 원입니다.", {"revenue": [333.6]})
        self.assertEqual(f[0][1], "FAIL")          # 매출 485조는 기준(333.6조)과 다르다
        self.assertEqual(len(f), 1)                 # 매출총이익 278조는 대조 대상이 아님
        self.assertEqual(len(skipped), 1)

    def test_no_reference_means_skipped(self):
        f, skipped = statuses("영업이익은 43조 6,010억 원입니다.")
        self.assertEqual(f, [])
        self.assertEqual(len(skipped), 1)

    def test_amount_parsing(self):
        f, _ = R.check_text("순이익은 44.26조 입니다.", SAMSUNG_REF)
        self.assertAlmostEqual(f[0].value, 44.26)

    def test_samsung_report_regression(self):
        """2026-10-27 실제 보고서: FCF 331조 1건만 FAIL이어야 한다. 새 휴리스틱이 이 결과를 깨면 알려 준다."""
        with open(os.path.join(HERE, "fixtures", "samsung_20261027_report.md"), encoding="utf-8") as fh:
            findings, skipped = R.check_text(fh.read(), SAMSUNG_REF)
        fails = {(f.raw, f.line) for f in findings if f.status == "FAIL"}
        self.assertEqual({raw for raw, _ in fails}, {"331조"}, R.summarize(findings, skipped))
        self.assertGreaterEqual(sum(f.status == "PASS" for f in findings), 10)


if __name__ == "__main__":
    unittest.main()
