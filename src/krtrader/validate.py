"""규칙 기반 검증. LLM 없이 동작하고, 결과는 PASS / FLAG / N/A 중 하나와 이유로 돌려준다.

임계값은 5종목 표본으로 정한 임시값이다(관문 1에서 확정). 상수로 분리해 두었다.
"""
from dataclasses import dataclass

FORWARD_WARN_RATIO = 1.5     # 내재 forward 순이익 / 최근 분기 연환산 순이익
CFO_DIFF_FLAG_PCT = 5.0      # Yahoo와 DART TTM 영업현금흐름 차이 허용(%)
FINANCIAL_KSIC_PREFIX = ("64", "65", "66")   # 금융·보험업. 현금흐름 규칙은 적용 불가


@dataclass
class Result:
    rule: str
    status: str       # PASS | FLAG | N/A
    detail: str


def is_financial(induty_code):
    return bool(induty_code) and str(induty_code).startswith(FINANCIAL_KSIC_PREFIX)


def rule_forward_pe(market_cap, forward_pe, ni_ttm, ni_q_ann):
    """Yahoo forward P/E가 요구하는 순이익이 공시로 확인 가능한 범위인지 본다. FLAG는 오류 판정이 아니라 '공시로 확인 불가' 표시."""
    if not market_cap or not forward_pe or forward_pe <= 0 or not ni_ttm:
        return Result("forward_pe", "N/A", "입력 부족")
    implied = market_cap / forward_pe
    base = ni_q_ann or ni_ttm
    ratio = implied / base
    note = f"내재 {implied/1e12:.1f}조 = TTM의 {implied/ni_ttm:.2f}배, 최근 분기 연환산의 {ratio:.2f}배"
    if ratio <= 1.0:
        return Result("forward_pe", "PASS", note)
    if ratio <= FORWARD_WARN_RATIO:
        return Result("forward_pe", "PASS", note + " (공시 범위 초과, 주의)")
    return Result("forward_pe", "FLAG", note + " (추정치 의존, 공시로 확인 불가)")


def rule_cfo_crosscheck(dart_cfo_ttm, yahoo_cfo, financial):
    if financial:
        return Result("cfo_crosscheck", "N/A", "금융업은 영업현금흐름 규칙 적용 불가")
    if dart_cfo_ttm in (None, 0) or yahoo_cfo is None:
        return Result("cfo_crosscheck", "N/A", "입력 부족")
    diff = (yahoo_cfo / dart_cfo_ttm - 1) * 100
    if dart_cfo_ttm < 0:
        return Result("cfo_crosscheck", "FLAG", f"DART TTM CFO 음수({dart_cfo_ttm/1e12:.2f}조), 차이 {diff:.1f}%: 금융 계열 포함 등 확인 필요")
    if abs(diff) > CFO_DIFF_FLAG_PCT:
        return Result("cfo_crosscheck", "FLAG", f"Yahoo와 DART 차이 {diff:.1f}%")
    return Result("cfo_crosscheck", "PASS", f"차이 {diff:.1f}% (같은 공시 출처라 독립 검증은 아님)")


def rule_fcf_le_cfo(fcf, cfo, financial):
    if financial:
        return Result("fcf_le_cfo", "N/A", "금융업 적용 불가")
    if fcf is None or cfo is None:
        return Result("fcf_le_cfo", "N/A", "입력 부족")
    return Result("fcf_le_cfo", "PASS" if fcf <= cfo else "FLAG", f"FCF {fcf/1e12:.2f}조 vs CFO {cfo/1e12:.2f}조")
