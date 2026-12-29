"""보고서명 → 공시 종류(CONTEXT.md). LLM 없이 규칙으로만 정한다.

예: "[기재정정]주요사항보고서(유상증자결정)" → "유상증자",
    "연결재무제표기준영업(잠정)실적(공정공시)" → "잠정실적".
"""
import re

_TAGS = re.compile(r"^\s*(\[[^\]]*\]\s*)+")  # [기재정정], [첨부추가] 등 보고서명 앞 표시
_MAJOR = re.compile(r"주요사항보고서\s*\((.+)\)\s*$")


def base_name(report_nm):
    """앞의 [..] 표시와 공백을 뗀 보고서명."""
    return _TAGS.sub("", report_nm).strip()


def is_attachment_only(report_nm):
    """[첨부정정]·[첨부추가]: 첨부서류만 고치거나 더한 제출. 본문 원문이 없어 DART가 014로
    답한 사례가 있다(2026-12-29 첫 수집, 2건)."""
    tags = report_nm[: len(report_nm) - len(_TAGS.sub("", report_nm))]
    return "[첨부정정]" in tags.replace(" ", "") or "[첨부추가]" in tags.replace(" ", "")


def is_earnings(report_nm):
    """거래소 수시공시(I001) 가운데 실적 공시. 잠정실적과 손익구조 변경을 실적으로 본다.
    결산실적공시예고처럼 발표 일정만 알리는 예고는 뺀다(2026-12-29 결정)."""
    name = base_name(report_nm)
    return "손익구조" in name or ("실적" in name and "예고" not in name)


def kind(report_nm):
    name = base_name(report_nm)
    m = _MAJOR.match(name)
    if m:
        name = m.group(1).strip()
    if "잠정" in name and "실적" in name:
        return "잠정실적"
    if "손익구조" in name:
        return "손익구조변경"
    name = re.sub(r"\((공정공시|안내공시)\)$", "", name)
    return re.sub(r"\s*결정$", "", name) or base_name(report_nm)
