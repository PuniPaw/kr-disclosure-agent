"""LLM 보고서의 'N조 M억 원' 금액을 기준값과 대조한다 (관문 1의 회귀 테스트).

판정:
  PASS        기준값 중 하나와 허용 오차 안에서 일치
  FAIL        기준값과 다르다 (예: 33조를 331조로 쓴 단위 오류)
  UNVERIFIED  '전년/2023/2024' 등 다른 기간 값이라 기준이 없음
  (미대조)    가까운 곳에 지표 키워드가 없는 금액. 건수만 센다
허용 오차 1.5%, '넘는' 하한 표현 +10%는 삼성전자 보고서 1건에 맞춘 임시값이다.
"""
import re
from dataclasses import dataclass

AMT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*조(?:\s*(\d[\d,]*)\s*억)?")
TOL = 0.015
LOWER_BOUND_UP = 1.10

# 키워드 -> 지표. 값 없는 지표(gross_profit)는 '대상이지만 기준 없음'으로 무시한다.
KEYS = {
    "fcf": r"FCF|잉여현금흐름|자유현금흐름|Free Cash Flow",
    "capex_ppe": r"CapEx|자본적 ?지출|설비투자",
    "cfo": r"CFO|영업활동\s*현금흐름|영업현금흐름",
    "gross_profit": r"매출총이익",
    "op_income": r"영업이익",
    "net_income": r"당기순이익|순이익",
    "revenue": r"매출(?!총)",
}
OTHER_PERIOD = re.compile(r"전년|2023|2024")


@dataclass
class Finding:
    line: int
    keys: str
    raw: str
    value: float
    status: str


def _amount(m):
    v = float(m.group(1).replace(",", ""))
    if m.group(2):
        v += float(m.group(2).replace(",", "")) / 10000
    return v


def _nearest_before(line, pos, window=80):
    best = None
    lo = max(0, pos - window)
    for k, pat in KEYS.items():
        for m in re.finditer(pat, line[lo:pos]):
            end = lo + m.end()
            if best is None or end > best[1]:
                best = (k, end)
    return best[0] if best else None


def _first_after(line, end, window=25):
    seg = line[end:end + window]
    hits = [(m.start(), k) for k, pat in KEYS.items() for m in [re.search(pat, seg)] if m]
    return min(hits)[1] if hits else None


def _match(v, vals, lower):
    for r in vals:
        if lower:
            if v <= r <= v * LOWER_BOUND_UP:
                return True
        elif r and abs(v / r - 1) <= TOL:
            return True
    return False


def check_text(text, ref):
    """ref: {'net_income': [44.26, ...조], ...}. (findings, skipped_raw_list) 반환."""
    findings, skipped = [], []
    for ln, line in enumerate(text.splitlines(), 1):
        for m in AMT.finditer(line):
            v = _amount(m)
            keys = [k for k in (_nearest_before(line, m.start()), _first_after(line, m.end())) if k]
            keys = [k for k in keys if k != "gross_profit"] if len(keys) > 1 else keys
            if not keys or keys == ["gross_profit"]:
                skipped.append((ln, m.group(0)))
                continue
            lower = bool(re.match(r"\s*원?(이)?\s*(이상|넘)", line[m.end():m.end() + 6]))
            usable = [k for k in keys if ref.get(k)]
            if not usable:
                skipped.append((ln, m.group(0)))
                continue
            if any(_match(v, ref[k], lower) for k in usable):
                status = "PASS"
            elif OTHER_PERIOD.search(line[max(0, m.start() - 25):m.start()]):
                status = "UNVERIFIED"
            else:
                status = "FAIL"
            findings.append(Finding(ln, "/".join(keys), m.group(0), v, status))
    return findings, skipped


def summarize(findings, skipped):
    n = lambda s: sum(f.status == s for f in findings)
    return f"대조 {len(findings)}건: PASS {n('PASS')}, FAIL {n('FAIL')}, UNVERIFIED {n('UNVERIFIED')} / 미대조 {len(skipped)}건"
