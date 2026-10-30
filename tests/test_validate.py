import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from krtrader import validate as V  # noqa: E402

JO = 10**12


class ValidateTest(unittest.TestCase):
    def test_forward_pe_flags_samsung_like_case(self):
        # 대화 수치: 시총 약 1,510.8조, forward P/E 3.2097, TTM 149.67조, 분기 연환산 285.08조
        r = V.rule_forward_pe(1510.77 * JO, 3.2097, 149.67 * JO, 285.08 * JO)
        self.assertEqual(r.status, "FLAG")

    def test_forward_pe_within_filings(self):
        r = V.rule_forward_pe(1004 * JO, 3.05, 161.97 * JO, 375.28 * JO)   # 내재/연환산 약 0.88
        self.assertEqual(r.status, "PASS")

    def test_forward_pe_threshold_boundaries(self):
        """FORWARD_WARN_RATIO 값 자체를 지키는 테스트: 임계값을 바꾸면 여기서 깨져야 한다."""
        base = 100 * JO
        def at(ratio):   # 내재 순이익 = base * ratio 가 되도록 시총과 forward P/E를 맞춘다
            return V.rule_forward_pe(base * ratio * 10, 10.0, base, base)
        self.assertEqual(at(1.0).status, "PASS")
        mid = at(1.18)                                   # 현대차 같은 값: 공시 범위 초과지만 PASS(주의 메모)
        self.assertEqual(mid.status, "PASS")
        self.assertIn("주의", mid.detail)
        self.assertEqual(at(V.FORWARD_WARN_RATIO).status, "PASS")        # 경계값은 PASS
        self.assertEqual(at(V.FORWARD_WARN_RATIO + 0.01).status, "FLAG")
        self.assertEqual(at(1.65).status, "FLAG")        # 삼성전자 같은 값

    def test_forward_pe_missing_inputs(self):
        self.assertEqual(V.rule_forward_pe(None, 3.0, 1, 1).status, "N/A")
        self.assertEqual(V.rule_forward_pe(100, -2.0, 1, 1).status, "N/A")

    def test_financial_sector_is_not_applicable(self):
        self.assertTrue(V.is_financial("64191"))
        self.assertFalse(V.is_financial("26110"))
        self.assertEqual(V.rule_cfo_crosscheck(6.4 * JO, -29.3 * JO, True).status, "N/A")
        self.assertEqual(V.rule_fcf_le_cfo(1, 2, True).status, "N/A")

    def test_cfo_match_and_mismatch(self):
        self.assertEqual(V.rule_cfo_crosscheck(196.73 * JO, 196.73 * JO, False).status, "PASS")
        self.assertEqual(V.rule_cfo_crosscheck(100 * JO, 120 * JO, False).status, "FLAG")

    def test_negative_cfo_is_flagged_for_review(self):
        self.assertEqual(V.rule_cfo_crosscheck(-2.1 * JO, -2.1 * JO, False).status, "FLAG")

    def test_fcf_le_cfo(self):
        self.assertEqual(V.rule_fcf_le_cfo(69.55 * JO, 196.73 * JO, False).status, "PASS")
        self.assertEqual(V.rule_fcf_le_cfo(331 * JO, 85 * JO, False).status, "FLAG")


if __name__ == "__main__":
    unittest.main()
