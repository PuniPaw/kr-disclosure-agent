"""오류 주입 테스트: PASS 판정된 금액을 일부러 틀리게 바꿔 다시 대조하고, FAIL로 잡히는 비율을 잰다.

주입 유형(보고서에서 실제로 본 오류를 본뜸)
- x10 / div10: 단위 오류(삼성전자 FCF 331조)
- digit_drop: 억 자리 끝자리 누락(NAVER "3조 958억" → "3조 96억")
- transpose: 인접한 두 숫자 자리 바꿈
- metric_swap: 같은 기간의 헷갈리기 쉬운 다른 지표 값(삼성전자·SK하이닉스 FCF 혼동)
하한 표현("넘는")은 줄이는 오류를 원래 잡을 수 없으므로 "약 X" 주장만 대상으로 한다.
"""
from collections import Counter

from . import claims, compare

SWAP = {"fcf": "cfo", "cfo": "fcf", "net_income": "operating_income",
        "operating_income": "net_income", "revenue": "gross_profit", "gross_profit": "revenue",
        "cash": "cash_sti", "cash_sti": "cash", "total_assets": "equity", "equity": "total_assets"}


def fmt(value, claim):
    """금액을 보고서와 같은 꼴의 글자로 만든다."""
    if claim["text"].replace(",", "").replace(".", "").isdigit():  # 표 안의 백만 단위 숫자
        return f"{value / claim['precision']:,.0f}"
    if claim["currency"] == "USD":
        return f"{value / 1e8:,.0f}억 달러"
    jo, eok = divmod(round(value / 1e8), 10000)
    if not jo:
        return f"{eok:,}억 원"
    return f"{jo:,}조" + (f" {eok:,}억" if eok else "") + " 원"


def _transpose(value, unit):
    digits = list(str(round(value / unit)))
    for i in range(len(digits) - 1):
        if digits[i] != digits[i + 1] and not (i == 0 and digits[1] == "0"):
            digits[i], digits[i + 1] = digits[i + 1], digits[i]
            return int("".join(digits)) * unit
    return None


def mutations(claim, base_values):
    """바꾼 금액의 크기. 부호는 문맥("-", "마이너스", "순손실")이 그대로 정한다."""
    v, unit = abs(claim["value"]), claim["precision"] or 1e8
    yield "x10", v * 10
    yield "div10", v / 10
    eok = round(v % 1e12 / 1e8)
    if claim["currency"] == "KRW" and v >= 1e12 and eok >= 10 and "억" in claim["text"]:
        yield "digit_drop", v - eok * 1e8 + (eok // 10) * 1e8
    t = _transpose(v, unit)
    if t:
        yield "transpose", t
    other = base_values.get((SWAP.get(claim["metric"]), claim["baseline_period"]))
    if other is not None:
        yield "metric_swap", abs(other)


def run(markdown, baseline):
    """보고서 하나에 대해 (유형, 검출 여부, 설명) 목록."""
    text = markdown.replace("**", "")
    lines = text.splitlines()
    base_values = {(v["metric"], v["period"]): v["value"] for v in baseline["values"]}
    out = []
    for c in claims.extract(text):
        r = compare.check(c, baseline)
        if r["status"] != "PASS" or c["bound"] != "eq":
            continue
        slack = max(compare.TOLERANCE.get(c["metric"], compare.DEFAULT_TOL) * abs(r["expected"]),
                    c["precision"])
        sign = -1 if c["value"] < 0 else 1
        for kind, size in mutations(r, base_values):
            new = sign * size
            if abs(new - r["expected"]) <= slack:  # 바꿔도 맞는 값이면 오류가 아니다
                continue
            line = lines[c["line_no"]]
            if c["text"] not in line:
                continue
            mutated = lines.copy()
            mutated[c["line_no"]] = line.replace(c["text"], fmt(size, c), 1)
            found = [x for x in claims.extract("\n".join(mutated))
                     if x["line_no"] == c["line_no"] and x["metric"] == c["metric"]
                     and abs(x["value"] - new) <= max(x["precision"], abs(new) * 1e-4)]
            detected = bool(found) and compare.check(found[0], baseline)["status"] == "FAIL"
            why = "추출 못함" if not found else compare.check(found[0], baseline)["status"]
            out.append((kind, detected, f"{c['metric']} {c['period']} {why}"))
    return out


def summarize(results):
    by = Counter((k, d) for k, d, _ in results)
    kinds = sorted({k for k, _, _ in results})
    rows = {k: (by[(k, True)], by[(k, True)] + by[(k, False)]) for k in kinds}
    hit = sum(h for h, _ in rows.values())
    total = sum(n for _, n in rows.values())
    return rows, hit, total
