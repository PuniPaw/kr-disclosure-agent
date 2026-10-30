"""LLM 없이 도는 교차 검증 규칙."""

# 5종목(2026-10-28/30) 표본에서 0.75~1.18 과 1.65 를 가르는 잠정값. 표본 확대 후 재확정.
IMPLIED_NI_THRESHOLD = 1.5


def cashflow_applicability(sector, ttm_ni, ttm_cfo):
    """현금흐름 규칙을 적용해도 되는지: OK / N/A / REVIEW."""
    if sector == "Financial Services":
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
    """Forward P/E가 암시하는 순이익을 최근 분기 연환산과 비교해 등급화(오류 판정 아님)."""
    if not market_cap or not forward_pe or forward_pe <= 0 or not latest_q_ni or latest_q_ni <= 0:
        return None, "N/A"
    ratio = (market_cap / forward_pe) / (latest_q_ni * 4)
    return ratio, "확인 가능" if ratio <= threshold else "공시로 확인 불가"


def run_rules(baseline):
    by = {(v["metric"], v["period"]): v["value"] for v in baseline["values"]}
    quarters = sorted(p for m, p in by if m == "net_income" and p.startswith("Q"))
    latest_q = by[("net_income", quarters[-1])] if quarters else None
    app, why = cashflow_applicability(baseline.get("sector"), by.get(("net_income", "TTM")),
                                      by.get(("cfo", "TTM")))
    ratio, grade = implied_ni_grade(by.get(("market_cap", "LATEST")), baseline.get("forward_pe"),
                                    latest_q)
    return {"ticker": baseline["ticker"], "cashflow_rules": app, "why": why,
            "fcf_le_cfo": fcf_le_cfo(by.get(("fcf", "TTM")), by.get(("cfo", "TTM")), app),
            "implied_ni_ratio": ratio, "implied_ni_grade": grade,
            "latest_quarter": quarters[-1] if quarters else None}
