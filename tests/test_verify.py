from collections import Counter
from pathlib import Path

import pytest

from kdisclose.verify import baseline, claims, compare, rules

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPORTS = FIXTURES / "reports"


@pytest.fixture(autouse=True)
def fixture_baselines(monkeypatch):
    """회귀 테스트는 보고서를 만든 시점의 기준값 스냅샷(tests/fixtures/baselines)으로 대조한다."""
    monkeypatch.setattr(baseline, "BASE_DIR", FIXTURES / "baselines")


def one(text):
    """text의 첫 번째 claim."""
    return claims.extract(text)[0]


# --- 추출 ---------------------------------------------------------------

@pytest.mark.parametrize("text, metric, period, value", [
    ("* 영업이익: 2025년 기준 약 43조 6,010억 원으로", "operating_income", "FY2025", 43.601e12),
    ("CFO 전년(약 72조 9,826억 원) 대비 2025년 85조 원", "cfo", None, 72.9826e12),
    ("CFO는 2025년 기준 약 85조 원", "cfo", "FY2025", 85e12),
    ("총 매출(TTM) 약 485조 2,720억 원", "revenue", "TTM", 485.272e12),
    ("* 시가총액: 약 1,445조 6,468억 원", "market_cap", "LATEST", 1445.6468e12),
    ("2026년 7월 종료된 분기 기준 순이익 약 596억 달러", "net_income", "Q2026-07", 59.6e9),
    ("현금성 자산은 2026년 7월 기준 224억 달러", "cash", "AT2026-07", 22.4e9),
    ("순이익이 약 59,600백만 달러", "net_income", None, 59.6e9),
])
def test_extract_metric_period_value(text, metric, period, value):
    c = one(text)
    assert (c["metric"], c["period"]) == (metric, period)
    assert c["value"] == pytest.approx(value)


def test_ratios_and_prices_are_not_claims():
    assert claims.extract("영업이익률 52.18%, 진입 222,000원, 목표 216.47달러") == []


def test_lower_bound_and_modifier():
    c = one("TTM 기준 매년 50조 원이 넘는 대규모 CapEx를 집행")
    assert (c["metric"], c["bound"]) == ("capex", "min")
    first, second = claims.extract("단일 분기 매출이 2026년 7월 종료 분기 900억 달러(약 962억 달러)를 돌파")
    assert (first["value"], first["bound"]) == (900e8, "min")
    assert (second["value"], second["bound"]) == (962e8, "eq")  # 괄호 안 값은 실제치


def test_table_in_million_usd():
    md = ("| 구분 | 주요 재무 항목 (단위: 백만 USD) | 비고 |\n| :--- | :--- | :--- |\n"
          "| **매출액 (Revenue)** | 96,221 (2026-07-26 분기) | x |\n"
          "| **영업활동현금흐름** | 74,421 (2026-07-26 6개월 누적) | x |\n")
    got = [(c["metric"], c["period"], c["value"]) for c in claims.extract(md)]
    assert got == [("revenue", "Q2026-07", 96221e6), ("cfo", "YTD6-2026-07", 74421e6)]


# --- 대조 ---------------------------------------------------------------

BASE = {"currency": "KRW", "values": [
    {"metric": "fcf", "period": "FY2025", "value": 33.162e12},
    {"metric": "cfo", "period": "YTD6-2026-06", "value": 10e12},
    {"metric": "total_assets", "period": "AT2026-03", "value": 1},
    {"metric": "total_assets", "period": "AT2026-06", "value": 1},
]}


def claim(metric, period, value, bound="eq", currency="KRW"):
    return dict(metric=metric, period=period, value=value, bound=bound, currency=currency)


def test_unit_error_is_flagged():
    r = compare.check(claim("fcf", "FY2025", 331e12, "min"), BASE)
    assert r["status"] == "FAIL" and "x10^1" in r["reason"]


def test_within_tolerance_passes_and_outside_fails():
    assert compare.check(claim("fcf", "FY2025", 33.2e12), BASE)["status"] == "PASS"
    r = compare.check(claim("fcf", "FY2025", 36e12), BASE)
    assert r["status"] == "FAIL" and "단위" not in r["reason"]


def test_period_prefix_unique_vs_ambiguous():
    assert compare.check(claim("cfo", "YTD6-2026", 10e12), BASE)["status"] == "PASS"
    r = compare.check(claim("total_assets", "AT2026", 1), BASE)
    assert (r["status"], r["reason"]) == ("NO_BASELINE", "기간 모호")


def test_alternative_definition_is_named():
    base = {"currency": "KRW", "values": [
        {"metric": "fcf", "period": "TTM", "value": 138.8e12},
        {"metric": "fcf_levered", "period": "TTM", "value": 69.55e12}]}
    r = compare.check(claim("fcf", "TTM", 69.55e12), base)
    assert r["status"] == "FAIL" and "fcf_levered" in r["reason"]


def test_currency_mismatch_is_not_judged():
    r = compare.check(claim("fcf", "FY2025", 33e9, currency="USD"), BASE)
    assert r["status"] == "NO_BASELINE"


# --- 규칙 ---------------------------------------------------------------

def test_financial_sector_is_not_applicable():
    app, _ = rules.cashflow_applicability("Financial Services", 6e12, -29e12)
    assert app == "N/A" and rules.fcf_le_cfo(None, -29e12, app) == "N/A"


def test_negative_cfo_with_profit_needs_review():
    assert rules.cashflow_applicability("Consumer Cyclical", 7e12, -2e12)[0] == "REVIEW"


def test_fcf_le_cfo():
    assert rules.fcf_le_cfo(331e12, 85e12) == "FAIL"
    assert rules.fcf_le_cfo(33e12, 85e12) == "PASS"


def test_implied_ni_grade_samsung_numbers():
    # 시가총액 1,461.9조, forward P/E 3.106, 최근 분기 순이익 71.27조 → 1.65
    ratio, grade = rules.implied_ni_grade(1461.9e12, 3.106, 71.27e12)
    assert ratio == pytest.approx(1.65, abs=0.01) and grade == "공시로 확인 불가"
    assert rules.implied_ni_grade(1e12, -5, 1e10) == (None, "N/A")


# --- 실제 보고서 회귀 (tests/fixtures/baselines 스냅샷 기준) ----------------------

def run(report, ticker):
    text = (REPORTS / report / "complete_report.md").read_text(encoding="utf-8")
    return [compare.check(c, baseline.load(ticker)) for c in claims.extract(text)]


def test_samsung_report_regression():
    results = run("005930.KS_20261027_074910", "005930.KS")
    fails = [r for r in results if r["status"] == "FAIL"]
    # 세 번째는 기간 미표기 "FCF 약 69.5조" — 같은 levered FCF 를 다시 인용한 것
    assert [(r["metric"], r["period"]) for r in fails] == [("fcf", "FY2025"), ("fcf", "TTM"),
                                                           ("fcf", None)]
    assert "x10^1" in fails[0]["reason"]
    # 보고서의 TTM FCF 69.55조는 Yahoo levered FCF 값이고, CFO-CapEx(DART 138.8조)와 다르다
    assert "정의 차이" in fails[1]["reason"]
    assert Counter(r["status"] for r in results)["PASS"] >= 14


def test_nvda_report_generalization_has_no_false_fail():
    results = run("NVDA_20261027_033751", "NVDA")
    assert not [r for r in results if r["status"] == "FAIL"]
    assert Counter(r["status"] for r in results)["PASS"] >= 10


def test_batch_over_report_folder(capsys):
    from kdisclose.verify import run as cli
    total = cli.batch(REPORTS)
    assert total["FAIL"] == 3 and total["PASS"] >= 30


def test_precision_and_skipped_items():
    c = one("2022년 당기순이익 약 4.1조 원")
    assert c["precision"] == pytest.approx(0.1e12)
    base = {"currency": "KRW", "values": [{"metric": "net_income", "period": "FY2022", "value": 4.153e12}]}
    assert compare.check(c, base)["status"] == "PASS"               # 버림 표기 허용
    assert compare.check({**c, "value": 4.4e12}, base)["status"] == "FAIL"
    # 자사주 매입액이 앞의 '당기순이익'에 붙지 않아야 한다
    got = claims.extract("2025년 기준 5.8조 원을 상회하는 당기순이익, 연간 1.48조 원에 달하는 자사주 매입")
    assert [(x["metric"], x["value"], x["bound"]) for x in got] == [("net_income", 5.8e12, "min")]


def test_parenthetical_amount_is_its_own_claim():
    got = claims.extract("* 매출액 (TTM): 약 189조 1,706억 KRW (2025년 연간 매출액 약 97조 1,467억 KRW)")
    assert [(x["period"], round(x["value"] / 1e12, 2)) for x in got] == [("TTM", 189.17), ("FY2025", 97.15)]


def test_cash_including_short_term_investments():
    c = one("현금 및 현금성 자산(단기투자자산 포함)이 2023년 약 5조 824억 원")
    assert (c["metric"], c["period"]) == ("cash_sti", "AT2023")


def test_injection_detects_known_error_shapes():
    from kdisclose.verify import inject
    md = "* 영업활동현금흐름: 2025년 기준 약 3조 958억 원\n* 잉여현금흐름: 2025년 기준 약 1조 원"
    base = {"currency": "KRW", "values": [
        {"metric": "cfo", "period": "FY2025", "value": 3.0958e12},
        {"metric": "fcf", "period": "FY2025", "value": 1.0e12}]}
    results = inject.run(md, base)
    kinds = {k for k, _, _ in results}
    assert {"x10", "div10", "digit_drop", "transpose", "metric_swap"} <= kinds
    assert all(detected for _, detected, _ in results)
    assert inject.fmt(3.0096e12, {"text": "3조 958억", "currency": "KRW", "precision": 1e8}) == "3조 96억 원"


def test_table_row_with_eok_won_is_not_a_unit_header():
    got = claims.extract("| 재무구조 | 유동비율 1.33, 총자산 36조 8,000억 원 | 탄탄 |")
    assert [(c["metric"], c["value"]) for c in got] == [("total_assets", 36.8e12)]


def test_negative_and_loss_amounts():
    got = claims.extract("- 잉여현금흐름: 대규모 CAPEX 집행으로 인해 2024년(-7조 4,087억 KRW) 마이너스")
    assert [(c["metric"], c["period"], c["value"]) for c in got] == [("fcf", "FY2024", -7.4087e12)]
    (c,) = claims.extract("2025년 당기순손실 약 1조 728억 원")
    assert (c["metric"], c["value"]) == ("net_income", -1.0728e12)
    (c,) = claims.extract("2025년에도 6조 원이 넘는 대규모 마이너스 FCF")
    assert (c["value"], c["bound"]) == (-6e12, "max")
    base = {"currency": "KRW", "values": [{"metric": "fcf", "period": "FY2025", "value": -6.57e12}]}
    assert compare.check(c, base)["status"] == "PASS"


def test_period_less_amount_uses_recent_values():
    base = {"currency": "KRW", "values": [
        {"metric": "revenue", "period": "TTM", "value": 188.7e12},
        {"metric": "revenue", "period": "FY2025", "value": 186.2e12},
        {"metric": "revenue", "period": "FY2023", "value": 162.7e12}]}
    (c,) = claims.extract("매출액은 최근 회계연도 기준 1,862조 원 규모")
    r = compare.check(c, base)
    assert r["status"] == "FAIL" and "x10^1" in r["reason"]           # 현대차 실제 오류
    (c,) = claims.extract("매출액 약 162조 7,000억 원")
    assert compare.check(c, base)["status"] == "NO_BASELINE"           # 옛 연도 값: 판정 보류
    (c,) = claims.extract("과거 호황기 매출액 최대 200조 원 대")
    assert compare.check(c, base)["status"] == "NO_BASELINE"           # 시점 모호


def test_amount_attached_to_following_noun():
    """금액 뒤에 꾸밈을 받는 명사가 오면 앞쪽 지표에 붙이지 않는다(2026-10-30 판정에서 찾은 경우)."""
    got = claims.extract("Total Revenue(총영업수익)은 18조 3,908억 원, Pretax Income(세전이익)은 6조 9,290억 원")
    assert [(c["metric"], c["value"]) for c in got] == [("revenue", 18.3908e12)]
    got = claims.extract("9,000억 원 이상의 잉여현금흐름(FCF), 대규모 주주환원(1.25조 원 규모 자사주 취득)")
    assert [(c["metric"], c["value"]) for c in got] == [("fcf", 0.9e12)]
    (c,) = claims.extract("연간 약 71조 원에 달하는 거대한 매출 외형과 105조 원 규모의 우량한 자산 총계")[1:]
    assert c["metric"] == "total_assets"
    got = claims.extract("연간 6.24조 원 규모의 CapEx로 인해 TTM FCF가 -3.46조 원 적자를 기록")
    assert [(c["metric"], c["value"]) for c in got] == [("capex", 6.24e12), ("fcf", -3.46e12)]


def test_equity_parent_or_total():
    base = {"currency": "KRW", "values": [
        {"metric": "equity", "period": "AT2025-12", "value": 9.6849e12},
        {"metric": "equity_total", "period": "AT2025-12", "value": 16.7882e12}]}
    for text in ("2025년 말 자본총계 9조 6,849억 원", "2025년 말 자본총계 16조 7,881억 원"):
        assert compare.check(one(text), base)["status"] == "PASS"


def test_unknown_financial_term_stops_attribution():
    """금액 앞에서 처음 만나는 재무 용어가 지표 목록에 없으면 붙이지 않는다(2026-11-02 최종 판정)."""
    got = claims.extract("2025년 기준 영업이익은 약 1조 150억 KRW, EBITDA는 약 4조 5,726억 KRW를 기록")
    assert [(c["metric"], c["value"]) for c in got] == [("operating_income", 1.015e12)]
    got = claims.extract("영업현금흐름 4조 2,805억 원을 창출했습니다. 운전자본 변동(-2조 431억 원)에도 "
                         "감가상각비 등 비현금성 비용(약 3.6조 원)이 뒷받침")
    assert [c["value"] for c in got] == [4.2805e12]
    got = claims.extract("순이익이 눌린 이유는 일시적이며, 자산 손상차손 등 비경상적 손실(약 4,216억 원)")
    assert got == []
    # 서술어나 화살표는 건너뛴다
    (c,) = claims.extract("* 2025년 총 매출액: 2023년의 저점을 지나 2024년(약 300조 8,709억 원)")
    assert (c["metric"], c["period"]) == ("revenue", "FY2024")
    # 원인·목적어로 쓰인 지표는 주어가 아니다
    (c,) = claims.extract("- 잉여현금흐름 (FCF): 자본적 지출(CapEx)을 안정적으로 소화하며, TTM 기준 약 9,397억 KRW")
    assert (c["metric"], c["period"], c["value"]) == ("fcf", "TTM", 0.9397e12)


def test_annual_period_and_range():
    (c,) = claims.extract("TTM 매출 93.3조 원, 연간 4.28조 원의 견고한 영업현금흐름")[1:]
    assert (c["metric"], c["period"]) == ("cfo", None)                 # "연간"은 최근 값과 대조
    (c,) = claims.extract("| 매출 | 매출액 TTM 약 93.3조 KRW / 영업이익 2.48조 KRW |")[1:]
    assert c["period"] is None                                          # " / " 너머 TTM은 안 이어받음
    (c,) = claims.extract("잉여현금흐름: TTM 기준 약 3조 4,160억 KRW (연간 기준 대규모 투자 반영)")
    assert c["period"] == "TTM"                                         # 뒤 괄호의 "연간"은 설명
    (c,) = claims.extract("FCF(2025년 기준 약 1.1조~1.9조 원 수준)")
    assert (c["bound"], c["value"], c["high"]) == ("range", 1.1e12, 1.9e12)
    base = {"currency": "KRW", "values": [{"metric": "fcf", "period": "FY2025", "value": 1.12e12}]}
    assert compare.check(c, base)["status"] == "PASS"
    (c,) = claims.extract("매년 13조~14조 원대의 막대한 자본적 지출")
    assert (c["metric"], c["bound"], c["high"]) == ("capex", "range", 14e12)


def test_financial_by_ksic_overrides_yahoo_sector():
    assert rules.cashflow_applicability("Consumer Cyclical", 6e12, 9e12, "64192")[0] == "N/A"
    assert rules.cashflow_applicability("Financial Services", 6e12, 9e12, "30121")[0] == "OK"


def test_implied_ni_three_levels():
    assert rules.implied_ni_grade(100e12, 10, 2.5e12)[1] == "확인 가능"                    # 1.0
    assert rules.implied_ni_grade(100e12, 10, 2e12)[1] == "확인 가능(공시 범위 초과, 주의)"  # 1.25
    assert rules.implied_ni_grade(100e12, 10, 1.5e12)[1] == "공시로 확인 불가"              # 1.67


def test_cfo_crosscheck():
    assert rules.cfo_crosscheck(85e12, 86e12)[0] == "PASS"
    assert rules.cfo_crosscheck(6.4e12, -29.3e12)[0] == "FLAG"   # KB금융 사례
    assert rules.cfo_crosscheck(6.4e12, -29.3e12, "N/A")[0] == "N/A"
    assert rules.cfo_crosscheck(None, 1e12)[0] == "NO_DATA"


def test_holdout4_remaining_weaknesses():
    """관문 1 통과 판정(holdout4)에서 남은 도구 원인 FAIL 3건의 문장 모양."""
    # "전년 대비"는 비교 표현이라 기간(전년도)으로 읽지 않는다(삼성생명)
    text = "2025년 총수익은 약 28조 4,913억 KRW를 기록하며 전년 대비 큰 폭의 외형 성장을 이뤄냈고, 당기순이익 역시 2조 3,028억 KRW를 달성"
    ni = [c for c in claims.extract(text) if c["metric"] == "net_income"]
    assert [c["period"] for c in ni] == ["FY2025"]
    assert [c["period"] for c in claims.extract("2025년 매출은 4조 원으로 전년 3조 원보다 늘었다")
            if c["value"] == 3e12] == ["FY2024"]  # 기간인 "전년"은 그대로
    text = "자본총계: 2025년 기준 약 62조 7,243억 KRW로 전년 대비(36조 원 대) 대폭 확충"
    assert [c["period"] for c in claims.extract(text)] == ["AT2025", "AT2024"]  # 괄호 안은 전년 값
    # "지속영업이익"은 영업이익이 아니다(하나금융)
    text = "2025년 지배주주 순이익은 약 4조 3억원(연결기준 지속영업이익 포함 약 4조 366억 원)을 기록"
    assert [c["metric"] for c in claims.extract(text)] == ["net_income"]
    # "Net Loan"·대출채권 금액을 앞의 자본총계에 붙이지 않는다(하나금융)
    found = claims.extract("| 재무 건전성 | 자본총계 약 45.6조 원, Net Loan 404조 원 |")
    assert [(c["metric"], c["value"]) for c in found] == [("equity", 45.6e12)]
    assert claims.extract("자본총계는 45.6조 원이며 총대출채권은 404조 원입니다.")[1:] == []
