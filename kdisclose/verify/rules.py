"""LLM 없이 도는 교차 검증 규칙."""
from ..dart import is_financial

# 5종목(2026-10-28/30) 표본에서 0.75~1.18 과 1.65 를 가르는 잠정값. 표본 확대 후 재확정.
# 오류 판정이 아니라 정보 표시다.
IMPLIED_NI_THRESHOLD = 1.5
CFO_DIFF_FLAG = 0.05  # Yahoo 와 DART TTM 영업현금흐름 차이 허용


def cashflow_applicability(sector, ttm_ni, ttm_cfo, induty_code=None):
    """현금흐름 규칙을 적용해도 되는지: OK / N/A / REVIEW.
    금융업은 DART 업종코드(KSIC 64~66)로 판정하고, 없을 때만 Yahoo sector 를 쓴다."""
    financial = is_financial(induty_code) if induty_code else sector == "Financial Services"
    if financial:
        return "N/A", "금융업: 영업현금흐름에 대출·예금 증감이 섞여 규칙이 맞지 않음"
    if ttm_ni and ttm_cfo is not None and ttm_ni > 0 and ttm_cfo < 0:
        return "REVIEW", "순이익 흑자인데 연결 영업현금흐름 음수(금융 계열 연결 영향 가능)"
    return "OK", None


def fcf_le_cfo(fcf, cfo, applicability="OK"):
    if applicability != "OK":
        return applicability
    if fcf is None or cfo is None:
        return "NO_DATA"
    return "PASS" if fcf <= cfo else "FAIL"


def implied_ni_grade(market_cap, forward_pe, latest_q_ni, threshold=IMPLIED_NI_THRESHOLD):
    """Forward P/E가 암시하는 순이익을 최근 분기 연환산과 비교해 등급화(오류 판정 아님).
    1배 이하는 공시로 확인 가능, 임계값까지는 공시 범위를 넘어 주의, 그 위는 추정치 의존."""
    if not market_cap or not forward_pe or forward_pe <= 0 or not latest_q_ni or latest_q_ni <= 0:
        return None, "N/A"
    ratio = (market_cap / forward_pe) / (latest_q_ni * 4)
    if ratio <= 1.0:
        return ratio, "확인 가능"
    return ratio, "확인 가능(공시 범위 초과, 주의)" if ratio <= threshold else "공시로 확인 불가"


def cfo_crosscheck(dart_cfo, yahoo_cfo, applicability="OK"):
    """Yahoo 와 DART 의 TTM 영업현금흐름 비교. 같은 공시가 출처라 독립 검증은 아니고,
    연결 범위·정의가 크게 어긋난 경우(KB금융 DART 6.4조 vs Yahoo -29.3조)를 잡는 용도."""
    if applicability == "N/A":
        return "N/A", "금융업 적용 불가"
    if not dart_cfo or yahoo_cfo is None:
        return "NO_DATA", None
    diff = yahoo_cfo / dart_cfo - 1
    return ("FLAG" if abs(diff) > CFO_DIFF_FLAG else "PASS"), f"Yahoo 대비 DART 차이 {diff:+.1%}"


def run_rules(baseline):
    by = {(v["metric"], v["period"]): v["value"] for v in baseline["values"]}
    yahoo = {(v["metric"], v["period"]): v["value"] for v in baseline.get("shadow", [])}
    quarters = sorted(p for m, p in by if m == "net_income" and p.startswith("Q"))
    latest_q = by[("net_income", quarters[-1])] if quarters else None
    ttm_ni = by.get(("net_income", "TTM"))
    app, why = cashflow_applicability(baseline.get("sector"), ttm_ni, by.get(("cfo", "TTM")),
                                      baseline.get("induty_code"))
    market_cap, forward_pe = by.get(("market_cap", "LATEST")), baseline.get("forward_pe")
    ratio, grade = implied_ni_grade(market_cap, forward_pe, latest_q)
    vs_ttm = (market_cap / forward_pe) / ttm_ni if ratio is not None and ttm_ni else None
    cfo_check, cfo_why = cfo_crosscheck(by.get(("cfo", "TTM")), yahoo.get(("cfo", "TTM")), app)
    return {"ticker": baseline["ticker"], "cashflow_rules": app, "why": why,
            "fcf_le_cfo": fcf_le_cfo(by.get(("fcf", "TTM")), by.get(("cfo", "TTM")), app),
            "cfo_crosscheck": cfo_check, "cfo_why": cfo_why,
            "implied_ni_ratio": ratio, "implied_ni_vs_ttm": vs_ttm, "implied_ni_grade": grade,
            "latest_quarter": quarters[-1] if quarters else None}
