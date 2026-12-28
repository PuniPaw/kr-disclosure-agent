"""보고서 금액 주장을 기준값과 대조한다: PASS / FAIL / NO_BASELINE."""
import math

from .claims import INSTANT

TOLERANCE = {"market_cap": 0.05}  # 시점값이라 넓게. 나머지는 DEFAULT_TOL
DEFAULT_TOL = 0.01
ALT_DEFINITION = {"fcf": "fcf_levered"}  # FAIL 시 다른 정의 값과 맞는지 알려준다
# 보고서가 섞어 쓰는 같은 뜻의 지표: "현금성 자산"은 흔히 단기투자자산까지 포함하고,
# "자본총계"는 지배기업 소유주지분과 비지배지분 포함 총계를 섞어 쓴다
EQUIVALENT = {"cash": "cash_sti", "equity": "equity_total"}
SOURCE_GAP = 0.03  # 보고서가 Yahoo 값을 옮겼고 DART 와 3% 이내면 출처 간 정의 차이로 허용


def find_baseline(claim, baseline):
    if claim["period"] is None:
        return None, "기간 없음"
    if claim["period"] == "VAGUE":
        return None, "시점 모호"
    if claim["period"] == "QLATEST":
        qs = sorted(p for p in {v["period"] for v in baseline["values"]
                                if v["metric"] == claim["metric"]} if p.startswith("Q"))
        claim = {**claim, "period": qs[-1]} if qs else claim
    if claim["currency"] != baseline["currency"]:
        return None, "통화 불일치"
    hits = [v for v in baseline["values"] if v["metric"] == claim["metric"]
            and (v["period"] == claim["period"] or v["period"].startswith(claim["period"] + "-"))]
    year_end = claim["period"] + "-12"  # "2023년 현금"처럼 연도만 있으면 연말 잔액
    exact = [v for v in hits if v["period"] in (claim["period"], year_end)]
    if exact:
        return exact[0], None
    if len(hits) == 1:
        return hits[0], None
    return None, "기간 모호" if hits else "기준값 없음"


def recent_periods(claim, baseline):
    """기간이 안 적힌 금액은 최근 값으로 본다: 흐름은 TTM·최근 연도, 잔액은 최근 시점."""
    if claim["currency"] != baseline["currency"]:
        return []
    periods = {v["period"] for v in baseline["values"] if v["metric"] == claim["metric"]}
    if claim["metric"] in INSTANT:  # 최근 시점과 최근 연말
        at = sorted(p for p in periods if p.startswith("AT"))
        year_end = [p for p in at if p.endswith("-12")]
        return list(dict.fromkeys(at[-1:] + year_end[-1:]))
    fy = sorted(p for p in periods if p.startswith("FY"))
    return [p for p in ["TTM"] + fy[-1:] if p in periods]


def unit_error(ratio):
    """비율이 10의 거듭제곱에 가까우면 그 지수를 돌려준다."""
    if ratio <= 0:
        return None
    k = round(math.log10(ratio))
    return k if k != 0 and abs(ratio / 10 ** k - 1) < 0.05 else None


def _within(claim, expected, slack):
    if claim["bound"] == "min":   # "X를 넘는": 실제 ≥ X
        return claim["value"] <= expected + slack
    if claim["bound"] == "max":   # "X가 넘는 마이너스": 실제 ≤ -X
        return expected <= claim["value"] + slack
    if claim["bound"] == "range":  # "약 1.1조~1.9조"
        return claim["value"] - slack <= expected <= claim["high"] + slack
    return abs(claim["value"] - expected) <= slack


def check(claim, baseline):
    note = None
    if claim["period"] is None:
        candidates = recent_periods(claim, baseline)
        if not candidates:
            return {**claim, "status": "NO_BASELINE", "reason": "기간 없음"}
        by = {(v["metric"], v["period"]): v for v in baseline["values"]}
        bases = [by[(claim["metric"], p)] for p in candidates]
        tol = TOLERANCE.get(claim["metric"], DEFAULT_TOL)
        base = next((b for b in bases if _within(
            claim, b["value"], max(tol * abs(b["value"]), claim.get("precision", 0)))), None)
        note = f"기간 미표기 → 최근 값({'/'.join(candidates)})으로 대조"
        if base is None:
            older = [v for v in baseline["values"] if v["metric"] == claim["metric"]
                     and _within(claim, v["value"], max(tol * abs(v["value"]),
                                                        claim.get("precision", 0)))]
            if older:  # 숫자는 맞지만 최근 값이 아닌 옛 기간: 판정하지 않는다
                return {**claim, "status": "NO_BASELINE",
                        "reason": f"기간 미표기, {older[0]['period']} 값과 일치(최근 값 아님)"}
            base = min(bases, key=lambda b: abs(claim["value"] - b["value"]))
    else:
        base, why = find_baseline(claim, baseline)
        if base is None:
            return {**claim, "status": "NO_BASELINE", "reason": why}
    tol = TOLERANCE.get(claim["metric"], DEFAULT_TOL)
    expected = base["value"]
    ratio = claim["value"] / expected if expected else float("inf")
    slack = max(tol * abs(expected), claim.get("precision", 0))  # "약 55조"는 1조 오차 허용
    ok = _within(claim, expected, slack)
    result = {**claim, "expected": expected, "baseline_period": base["period"],
              "baseline_source": base.get("source"),
              "status": "PASS" if ok else "FAIL", "reason": note}
    periods = [base["period"]] + (recent_periods(claim, baseline) if note else [])
    if not ok and claim["metric"] in EQUIVALENT:
        for p in periods:
            eq = find_baseline({**claim, "metric": EQUIVALENT[claim["metric"]], "period": p},
                               baseline)[0]
            if eq and _within(claim, eq["value"], max(tol * abs(eq["value"]), slack)):
                return {**result, "status": "PASS", "expected": eq["value"],
                        "reason": f"{EQUIVALENT[claim['metric']]}({eq['period']})와 일치"}
    if not ok and abs(ratio - 1) <= SOURCE_GAP:
        for v in baseline.get("shadow", []):  # DART 가 대신한 Yahoo 값
            if ((v["metric"], v["period"]) == (claim["metric"], base["period"])
                    and _within(claim, v["value"], max(tol * abs(v["value"]), slack))):
                return {**result, "status": "PASS",
                        "reason": f"출처 차이 허용: Yahoo 값과 일치, DART 대비 {ratio - 1:+.1%}"}
    if not ok:
        k = unit_error(ratio)
        reason = f"단위 오류 의심(x10^{k})" if k else f"차이 {ratio - 1:+.1%}"
        result["reason"] = f"{note} / {reason}" if note else reason
        for p in periods:
            alt = find_baseline({**claim, "metric": ALT_DEFINITION.get(claim["metric"]),
                                 "period": p}, baseline)[0]
            if alt and abs(claim["value"] - alt["value"]) <= max(tol * abs(alt["value"]), slack):
                result["reason"] += f" / 정의 차이: {alt['metric']}({alt['period']})와 일치"
                break
        for v in baseline.get("shadow", []):  # DART 가 대신한 Yahoo 값
            if ((v["metric"], v["period"]) == (claim["metric"], base["period"])
                    and abs(claim["value"] - v["value"]) <= max(tol * abs(v["value"]), slack)):
                result["reason"] += " / 출처 차이: Yahoo 값과 일치"
    return result
