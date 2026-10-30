import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from krtrader import metrics as M  # noqa: E402

JO = 10**12


def row(sj, aid, nm, amount, add=None):
    return {"sj_div": sj, "account_id": aid, "account_nm": nm,
            "thstrm_amount": f"{amount:,}", "thstrm_add_amount": "" if add is None else f"{add:,}"}


# 합성 데이터: 삼성전자 대화에서 확인한 순이익 값(44.26/118.37/12.96조)을 쓰고, 나머지는 로직 시험용 가짜 값이다.
FY = [row("IS", M.NI_ID, "지배기업 소유주지분", 44 * JO + 260 * 10**9),
      row("CF", M.CFO_ID, "영업활동현금흐름", 85 * JO)]
CUR = [row("IS", M.NI_ID, "지배회사지분 반기순이익", 71 * JO, 118 * JO),      # 분기 71, 누적 118
       row("CIS", "ifrs-full_ComprehensiveIncomeAttributableToOwnersOfParent", "지배기업 소유주지분", 84 * JO, 143 * JO),
       row("CF", M.CFO_ID, "영업활동현금흐름", 145 * JO)]
PRIOR = [row("IS", M.NI_ID, "지배기업 소유지분", 5 * JO, 13 * JO),
         row("CF", M.CFO_ID, "영업활동현금흐름", 34 * JO)]


class MetricsTest(unittest.TestCase):
    def test_pick_uses_id_and_ignores_comprehensive_income(self):
        self.assertEqual(M.pick(CUR, "net_income"), {"amount": 71 * JO, "add": 118 * JO})

    def test_pick_name_fallback_never_uses_cis(self):
        rows = [row("CIS", "x", "지배기업 소유주지분", 1 * JO)]
        self.assertIsNone(M.pick(rows, "net_income"))

    def test_pick_conflict_raises(self):
        rows = [row("IS", M.NI_ID, "a", 1 * JO), row("CIS", M.NI_ID, "b", 2 * JO)]
        with self.assertRaises(M.PickError):
            M.pick(rows, "net_income")

    def test_pick_same_value_in_is_and_cis_is_ok(self):
        rows = [row("IS", M.NI_ID, "a", 7 * JO), row("CIS", M.NI_ID, "a", 7 * JO)]
        self.assertEqual(M.pick(rows, "net_income")["amount"], 7 * JO)

    def test_ttm_flow_and_cash(self):
        snap = M.Snapshot(2025, FY, "반기", CUR, PRIOR)
        ni = M.series(snap, "net_income")
        self.assertEqual(ni["ttm"], (44 * JO + 260 * 10**9) + 118 * JO - 13 * JO)
        self.assertEqual(ni["q_ann"], 71 * JO * 4)
        cfo = M.series(snap, "cfo")
        self.assertEqual(cfo["ttm"], 85 * JO + 145 * JO - 34 * JO)
        self.assertIsNone(cfo["q_ann"])

    def test_fy_only(self):
        s = M.series(M.Snapshot(2025, FY), "net_income")
        self.assertEqual(s["ttm"], s["fy"])
        self.assertIsNone(s["q_ann"])

    def test_build_snapshot_prefers_latest_interim(self):
        calls = {(2025, "11011"): FY, (2026, "11012"): CUR, (2025, "11012"): PRIOR}
        snap = M.build_snapshot(lambda y, r: calls.get((y, r)), 2026)
        self.assertEqual((snap.fy_year, snap.tag, snap.label), (2025, "반기", "FY2025+2026 반기"))

    def test_build_snapshot_missing_prior_raises(self):
        calls = {(2025, "11011"): FY, (2026, "11012"): CUR}
        with self.assertRaises(ValueError):
            M.build_snapshot(lambda y, r: calls.get((y, r)), 2026)

    def test_reference_values_in_jo(self):
        ref = M.reference_values(M.Snapshot(2025, FY, "반기", CUR, PRIOR), {"fcf": [33.16]})
        self.assertIn(round((44 * JO + 260 * 10**9) / 1e12, 4), ref["net_income"])
        self.assertEqual(ref["fcf"], [33.16])


if __name__ == "__main__":
    unittest.main()
