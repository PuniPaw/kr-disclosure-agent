"""DART 파싱·기간 계산 테스트. 응답은 공식 가이드의 필드 구조를 따른 가짜 데이터이고,
금액은 기획서의 삼성전자 DART 대조값(2026-10-28)을 쓴다."""
import io
import zipfile

import pytest

from kdisclose import dart

JO = 10 ** 12


def row(sj, account_id, nm, thstrm="", add="", frmtrm=""):
    f = lambda v: "" if v == "" else str(round(v * JO))
    return {"sj_div": sj, "account_id": account_id, "account_nm": nm,
            "thstrm_amount": f(thstrm), "thstrm_add_amount": f(add), "frmtrm_amount": f(frmtrm)}


NI = "ifrs-full_ProfitLossAttributableToOwnersOfParent"
CFO = "ifrs-full_CashFlowsFromUsedInOperatingActivities"
PPE = "-표준계정코드 미사용-"  # 계정명 대체 매칭도 함께 시험

ANNUAL_2025 = [
    row("IS", NI, "지배기업 소유주지분", 44.26, frmtrm=33.62),
    row("CIS", NI, "지배기업 소유주지분", 44.26),
    row("CF", CFO, "영업활동현금흐름", 85.32),
    row("CF", PPE, "유형자산의 취득", -47.52),
    row("IS", "-표준계정코드 미사용-", "매출액", 333.61),
    row("BS", "ifrs-full_Assets", "자산총계", 566.0),
]
HALF_2026 = [row("IS", NI, "지배기업 소유주지분", 71.27, add=118.37),
             row("CF", CFO, "영업활동현금흐름", 111.4),
             row("CF", PPE, "유형자산의 취득", -30.0)]
HALF_2025 = [row("IS", NI, "지배기업 소유주지분", 7.0, add=12.96),
             row("CF", CFO, "영업활동현금흐름", 30.0),
             row("CF", PPE, "유형자산의 취득", -25.0)]


def by(values):
    return {(v["metric"], v["period"]): v["value"] / JO for v in values}


def test_build_values_matches_plan_numbers():
    got = by(dart.build_values(2026, ANNUAL_2025, 6, HALF_2026, HALF_2025))
    assert got[("net_income", "TTM")] == pytest.approx(149.67)       # 44.26 + 118.37 - 12.96
    assert got[("fcf", "FY2025")] == pytest.approx(37.80)            # CFO - 유형자산 취득
    assert got[("net_income", "Q2026-06")] == pytest.approx(71.27)   # 손익은 3개월 금액
    assert got[("net_income", "YTD6-2026-06")] == pytest.approx(118.37)
    assert got[("cfo", "YTD6-2026-06")] == pytest.approx(111.4)      # 현금흐름은 누적
    assert got[("cfo", "TTM")] == pytest.approx(85.32 + 111.4 - 30.0)
    assert got[("net_income", "FY2024")] == pytest.approx(33.62)
    assert got[("revenue", "FY2025")] == pytest.approx(333.61)       # 계정명 대체 매칭
    assert got[("total_assets", "AT2025-12")] == pytest.approx(566.0)
    assert ("cfo", "Q2026-06") not in got


def test_real_samsung_annual_response():
    """실제 DART 응답(삼성전자 2025 사업보고서, 연결) 스냅샷으로 계정 매핑 확인."""
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / "data" / "dart" / "005930_2025_11011_CFS.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["list"]
    got = {m: dart.pick(rows, m, "thstrm_amount") / JO for m in dart.ACCOUNTS
           if m != "capex_intangible"}
    assert got["revenue"] == pytest.approx(333.606, abs=1e-3)
    assert got["net_income"] == pytest.approx(44.261, abs=1e-3)   # 지배주주 기준
    # 유형 47.522 + 무형 4.631 = Yahoo CapEx 52.153 과 일치
    assert got["capex"] == pytest.approx(52.153, abs=1e-3)
    assert got["cfo"] - got["capex"] == pytest.approx(33.162, abs=1e-3)


def test_real_samsung_half_year_ttm():
    """실제 응답 3건(2025 사업, 2025·2026 반기)으로 TTM 계산 — 기획서 149.7조와 일치."""
    import json
    from pathlib import Path
    d = Path(__file__).resolve().parent.parent / "data" / "dart"
    load = lambda name: json.loads((d / name).read_text(encoding="utf-8"))["list"]
    got = by(dart.build_values(2026, load("005930_2025_11011_CFS.json"), 6,
                               load("005930_2026_11012_CFS.json"), load("005930_2025_11012_CFS.json")))
    assert got[("net_income", "TTM")] == pytest.approx(149.67, abs=0.01)
    assert got[("cfo", "TTM")] == pytest.approx(196.73, abs=0.01)   # Yahoo 분기 4개 합과 일치
    assert got[("cfo", "YTD6-2026-06")] == pytest.approx(145.36, abs=0.01)


class FakeResponse:
    def __init__(self, data=None, content=b""):
        self._data, self.content, self.text = data, content, content.decode(errors="ignore")

    def json(self):
        return self._data


def test_status_handling(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "x" * 40)
    assert dart.statements("1", 2026, "11012", get=lambda *a, **k: FakeResponse(
        {"status": "013", "message": "조회된 데이타가 없습니다."})) == []
    with pytest.raises(dart.DartError, match="010"):
        dart.statements("1", 2026, "11012", get=lambda *a, **k: FakeResponse(
            {"status": "010", "message": "등록되지 않은 키입니다."}))


def test_missing_key(monkeypatch):
    monkeypatch.delenv("DART_API_KEY", raising=False)
    with pytest.raises(dart.DartError, match="DART_API_KEY"):
        dart.statements("1", 2026, "11012")


def test_corp_code_from_zip(monkeypatch, tmp_path):
    monkeypatch.setenv("DART_API_KEY", "x" * 40)
    monkeypatch.setattr(dart, "CACHE", tmp_path)
    xml = ("<result><list><corp_code>00126380</corp_code><corp_name>삼성전자</corp_name>"
           "<stock_code>005930</stock_code></list><list><corp_code>00999999</corp_code>"
           "<stock_code> </stock_code></list></result>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("CORPCODE.xml", xml)
    assert dart.corp_code("005930", get=lambda *a, **k: FakeResponse(content=buf.getvalue())) \
        == "00126380"
    with pytest.raises(dart.DartError):
        dart.corp_code("000000")


def test_from_dart_picks_latest_report(monkeypatch, tmp_path):
    monkeypatch.setenv("DART_API_KEY", "x" * 40)
    monkeypatch.setattr(dart, "corp_code", lambda s, get: "00126380")
    data = {("2026", "11012"): HALF_2026, ("2025", "11012"): HALF_2025,
            ("2025", "11011"): ANNUAL_2025}
    calls = []

    def get(url, params, timeout):
        key = (params["bsns_year"], params["reprt_code"])
        calls.append(key)
        rows = data.get(key)
        return FakeResponse({"status": "000", "list": rows} if rows else {"status": "013"})

    import datetime as dt
    r = dart.from_dart("005930", today=dt.date(2026, 10, 30), get=get)
    assert r["report"] == "2026-11012"
    assert calls[0] == ("2026", "11014")  # 3분기 보고서부터 시도
    assert by(r["values"])[("net_income", "TTM")] == pytest.approx(149.67)


def test_restated_values_from_latest_report():
    """같은 기간은 최신 보고서의 재작성 값을 쓴다: 전전기는 사업보고서의 bfefrmtrm,
    TTM의 전년 누적은 이번 분/반기 보고서의 frmtrm(삼성바이오로직스·한화에어로스페이스 사례)."""
    rev, eq, eq_parent = "ifrs-full_Revenue", "ifrs-full_Equity", "ifrs-full_EquityAttributableToOwnersOfParent"
    f = lambda v: str(round(v * JO))
    annual = [{"sj_div": "CIS", "account_id": rev, "account_nm": "매출액", "thstrm_amount": f(4.557),
               "frmtrm_amount": f(3.497), "bfefrmtrm_amount": f(2.939)},
              {"sj_div": "BS", "account_id": eq, "account_nm": "자본 총계", "thstrm_amount": f(16.79)},
              {"sj_div": "BS", "account_id": eq_parent, "account_nm": "지배기업 주주지분",
               "thstrm_amount": f(9.68)}]
    older = [{"sj_div": "CIS", "account_id": rev, "account_nm": "매출액", "thstrm_amount": f(3.695)}]
    cur = [{"sj_div": "CIS", "account_id": rev, "account_nm": "매출액", "thstrm_amount": f(1.321),
            "thstrm_add_amount": f(2.578), "frmtrm_add_amount": f(2.014)}]
    prev = [{"sj_div": "CIS", "account_id": rev, "account_nm": "매출액", "thstrm_amount": f(1.29),
             "thstrm_add_amount": f(2.588)}]
    got = by(dart.build_values(2026, annual, 6, cur, prev, older))
    assert got[("revenue", "TTM")] == pytest.approx(4.557 + 2.578 - 2.014)
    assert got[("revenue", "YTD6-2025-06")] == pytest.approx(2.014)
    assert got[("revenue", "FY2023")] == pytest.approx(2.939)
    assert got[("equity", "AT2025-12")] == pytest.approx(9.68)
    assert got[("equity_total", "AT2025-12")] == pytest.approx(16.79)


def test_pick_conflicting_rows_raise():
    """같은 지표 후보 행의 값이 갈리면 첫 행을 조용히 고르지 않고 PickError(후보 행을 보여 준다)."""
    rows = [row("IS", NI, "지배기업 소유주지분", 44.26), row("IS", NI, "지배기업 소유주지분", 50.0)]
    with pytest.raises(dart.PickError, match="후보 값이 갈립니다"):
        dart.pick(rows, "net_income", "thstrm_amount")
    same = [row("IS", NI, "지배기업 소유주지분", 44.26), row("IS", NI, "지배기업 소유주지분", 44.26)]
    assert dart.pick(same, "net_income", "thstrm_amount") == round(44.26 * JO)


def test_capex_ppe_is_kept_beside_capex():
    intangible = row("CF", "ifrs-full_PurchaseOfIntangibleAssets", "무형자산의 취득", -4.63)
    got = by(dart.build_values(2026, ANNUAL_2025 + [intangible], 6, HALF_2026, HALF_2025))
    assert got[("capex", "FY2025")] == pytest.approx(47.52 + 4.63)   # 유형 + 무형(Yahoo 정의)
    assert got[("capex_ppe", "FY2025")] == pytest.approx(47.52)      # 유형만
    assert got[("fcf", "FY2025")] == pytest.approx(85.32 - 52.15)


def test_industry_and_financial_code(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "x" * 40)
    assert dart.industry("1", get=lambda *a, **k: FakeResponse(
        {"status": "000", "induty_code": "64192"})) == "64192"
    assert dart.industry("1", get=lambda *a, **k: FakeResponse({"status": "013"})) is None
    assert dart.is_financial("64192") and dart.is_financial("651")
    assert not dart.is_financial("264") and not dart.is_financial(None)
