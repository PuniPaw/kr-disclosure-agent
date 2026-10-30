"""DART 재무제표 행에서 지표를 고르고 TTM을 계산한다. 네트워크 없이 테스트 가능한 순수 함수들.

단위는 원(KRW). 조 원으로 바꿀 때는 to_jo()를 쓴다.
"""
import re
from dataclasses import dataclass, field

CFO_ID = "ifrs-full_CashFlowsFromUsedInOperatingActivities"
NI_ID = "ifrs-full_ProfitLossAttributableToOwnersOfParent"

# kind: flow = 손익 항목(연간 thstrm_amount, 누적 thstrm_add_amount, 분기 thstrm_amount)
#       cash = 현금흐름 항목(보고서마다 누적값이 thstrm_amount에 들어 있음)
# 계정 ID와 이름 패턴은 삼성전자·SK하이닉스 등에서 일부만 확인했다. 새 종목에서 오류가 나면 여기부터 고친다.
METRICS = {
    "revenue": dict(kind="flow", ids=("ifrs-full_Revenue",),
                    names=r"^(매출액|수익\(매출액\)|영업수익|매출)$", name_sj=("IS", "CIS")),
    "op_income": dict(kind="flow", ids=("dart_OperatingIncomeLoss",),
                      names=r"^영업이익", name_sj=("IS", "CIS")),
    "net_income": dict(kind="flow", ids=(NI_ID,),
                       names=r"지배", exclude=r"비지배|주당|포괄", name_sj=("IS",)),   # CIS 이름 매칭 금지(총포괄손익)
    "cfo": dict(kind="cash", ids=(CFO_ID,), names=r"^영업활동\s*현금흐름$", name_sj=("CF",)),
    "capex_ppe": dict(kind="cash",
                      ids=("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                           "ifrs-full_PurchaseOfPropertyPlantAndEquipment"),
                      names=r"^유형자산의?\s*취득", name_sj=("CF",)),
}


class PickError(ValueError):
    pass


def to_int(x):
    try:
        s = str(x).replace(",", "").strip()
        return int(s) if s not in ("", "-") else None
    except ValueError:
        return None


def to_jo(won):
    return None if won is None else won / 1e12


def pick(rows, metric):
    """rows(dict 목록)에서 지표 한 줄을 골라 {'amount':, 'add':}를 돌려준다. 못 찾으면 None, 값이 갈리면 PickError."""
    spec = METRICS[metric]
    cand = [r for r in rows if r.get("account_id") in spec["ids"]]
    if not cand:
        pat, ex = re.compile(spec["names"]), spec.get("exclude")
        cand = [r for r in rows
                if r.get("sj_div") in spec["name_sj"]
                and pat.search(r.get("account_nm", ""))
                and not (ex and re.search(ex, r.get("account_nm", "")))]
    if not cand:
        return None
    pairs = {(to_int(r.get("thstrm_amount")), to_int(r.get("thstrm_add_amount"))) for r in cand}
    if len(pairs) != 1:
        raise PickError(f"{metric}: 후보 값이 갈립니다 {[(r['sj_div'], r['account_nm'], r.get('thstrm_amount'), r.get('thstrm_add_amount')) for r in cand]}")
    amount, add = pairs.pop()
    return {"amount": amount, "add": add}


@dataclass
class Snapshot:
    """한 종목의 TTM 계산에 필요한 보고서 묶음."""
    fy_year: int
    fy: list                       # 직전 사업보고서 행
    tag: str = "FY"                # '3Q' | '반기' | '1Q' | 'FY'
    cur: list = field(default_factory=list)     # 올해 최신 분기/반기 행
    prior: list = field(default_factory=list)   # 전년도 같은 보고서 행

    @property
    def label(self):
        return f"FY{self.fy_year}" + ("" if self.tag == "FY" else f"+{self.fy_year + 1} {self.tag}")


def build_snapshot(fetch, today_year):
    """fetch(year, reprt) -> rows|None. 네트워크 함수를 주입해서 테스트할 수 있게 했다."""
    for fy_year in (today_year - 1, today_year - 2):
        fy = fetch(fy_year, "11011")
        if fy is not None:
            break
    else:
        raise ValueError("최근 사업보고서를 찾지 못했습니다")
    for reprt, tag in (("11014", "3Q"), ("11012", "반기"), ("11013", "1Q")):
        cur = fetch(fy_year + 1, reprt)
        if cur is not None:
            prior = fetch(fy_year, reprt)
            if prior is None:
                raise ValueError(f"전년 동기 보고서({fy_year}/{reprt})가 없어 TTM을 못 구합니다")
            return Snapshot(fy_year, fy, tag, cur, prior)
    return Snapshot(fy_year, fy)


def series(snap, metric):
    """{'fy','cum','prior','ttm','q','q_ann'} (원). 없는 값은 None."""
    kind = METRICS[metric]["kind"]
    fy = pick(snap.fy, metric)
    if fy is None:
        return None
    out = {"fy": fy["amount"], "cum": None, "prior": None, "ttm": fy["amount"], "q": None, "q_ann": None}
    if snap.tag == "FY":
        return out
    cur, prior = pick(snap.cur, metric), pick(snap.prior, metric)
    if cur is None or prior is None:
        return out
    if kind == "flow":
        out["cum"], out["prior"] = cur["add"], prior["add"]
        out["q"] = cur["amount"]
        out["q_ann"] = None if cur["amount"] is None else cur["amount"] * 4
    else:
        out["cum"], out["prior"] = cur["amount"], prior["amount"]
    if None not in (out["fy"], out["cum"], out["prior"]):
        out["ttm"] = out["fy"] + out["cum"] - out["prior"]
    return out


def reference_values(snap, extra=None):
    """보고서 대조용 기준값(조 원). extra는 {'fcf': [33.16, 69.55]} 같은 외부 값(출처가 약함)."""
    ref = {}
    for m in METRICS:
        s = series(snap, m)
        if s:
            vals = [to_jo(s[k]) for k in ("fy", "ttm", "cum") if s.get(k) is not None]
            ref[m] = sorted({round(v, 4) for v in vals if v is not None})
    cfo, cap = series(snap, "cfo"), series(snap, "capex_ppe")
    if cfo and cap:
        f = [to_jo(cfo[k] - abs(cap[k])) for k in ("fy", "ttm") if cfo.get(k) is not None and cap.get(k) is not None]
        ref["fcf"] = sorted({round(v, 4) for v in f})
    for k, vals in (extra or {}).items():
        ref[k] = sorted(set(ref.get(k, [])) | {round(float(v), 4) for v in vals if v is not None})
    return ref
