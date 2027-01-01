"""DART OpenAPI(단일회사 전체 재무제표, fnlttSinglAcntAll) 기준값.

키는 환경 변수 DART_API_KEY 에서만 읽는다.
기간 규칙(공식 가이드 기준):
- 분/반기 보고서의 (포괄)손익계산서 thstrm_amount 는 3개월, thstrm_add_amount 는 누적
- 현금흐름표는 thstrm_amount 가 누적이다(가이드에 명시 없음. 삼성전자 2026 반기로 확인:
  반기 CFO 145.36조 = 1분기 40.27조 + 2분기 105.08조, thstrm_add_amount 는 비어 있음)
- 12월 결산을 가정한다(1분기=03, 반기=06, 3분기=09)
"""
import datetime as dt
import io
import os
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import requests

API = "https://opendart.fss.or.kr/api"
CACHE = Path(__file__).resolve().parent.parent / "data" / "dart"
QUARTERLY = [("11014", 9), ("11012", 6), ("11013", 3)]  # 최신 보고서부터 시도

ACCOUNTS = {  # metric: (재무제표 구분, XBRL 표준계정 ID들, 계정명 대체)
    "revenue": (("IS", "CIS"), ("ifrs-full_Revenue",), ("매출액", "영업수익", "수익(매출액)")),
    "gross_profit": (("IS", "CIS"), ("ifrs-full_GrossProfit",), ("매출총이익",)),
    "operating_income": (("IS", "CIS"), ("dart_OperatingIncomeLoss",), ("영업이익", "영업이익(손실)")),
    "net_income": (("IS", "CIS"), ("ifrs-full_ProfitLossAttributableToOwnersOfParent",), ()),
    "cfo": (("CF",), ("ifrs-full_CashFlowsFromUsedInOperatingActivities",), ("영업활동현금흐름",)),
    # CapEx는 Yahoo와 같은 정의(유형 + 무형자산 취득)로 맞춘다. pick() 참고
    "capex": (("CF",), ("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                        "ifrs-full_PurchaseOfPropertyPlantAndEquipment"), ("유형자산의취득",)),
    "capex_intangible": (("CF",), ("ifrs-full_PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",
                                   "ifrs-full_PurchaseOfIntangibleAssets"), ("무형자산의취득",)),
    # 유형자산 취득만(예전 src/krtrader 정의). 보고서가 이 정의로 쓴 CapEx·FCF를 구분해 보려고 둔다
    "capex_ppe": (("CF",), ("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                            "ifrs-full_PurchaseOfPropertyPlantAndEquipment"), ("유형자산의취득",)),
    "total_assets": (("BS",), ("ifrs-full_Assets",), ("자산총계",)),
    "cash": (("BS",), ("ifrs-full_CashAndCashEquivalents",), ("현금및현금성자산",)),
    # 보고서와 Yahoo(Stockholders Equity)는 대개 지배기업 소유주지분을 쓴다. 총계는 따로 둔다
    "equity": (("BS",), ("ifrs-full_EquityAttributableToOwnersOfParent",),
               ("지배기업의소유주에게귀속되는자본", "지배기업주주지분", "지배기업소유주지분")),
    "equity_total": (("BS",), ("ifrs-full_Equity",), ("자본총계",)),
}
FLOW = {"revenue", "gross_profit", "operating_income", "net_income", "cfo", "capex", "capex_ppe"}
FINANCIAL_KSIC_PREFIX = ("64", "65", "66")  # 금융·보험업(한국표준산업분류)


class DartError(RuntimeError):
    pass


class PickError(DartError):
    """한 지표에 맞는 행이 여럿인데 값이 갈린다. 메시지의 후보 행을 보고 ACCOUNTS 를 고친다."""


def _key():
    key = os.environ.get("DART_API_KEY")
    if not key:
        raise DartError("DART_API_KEY 환경 변수가 없습니다")
    return key


def _amount(s):
    s = (s or "").replace(",", "").strip()
    return int(s) if s.lstrip("-").isdigit() else None


def corp_code(stock_code, get=requests.get):
    """6자리 종목코드 → 8자리 고유번호. corpCode.xml 은 data/dart 에 캐시."""
    path = CACHE / "CORPCODE.xml"
    if not path.exists():
        r = get(f"{API}/corpCode.xml", params={"crtfc_key": _key()}, timeout=60)
        try:
            z = zipfile.ZipFile(io.BytesIO(r.content))
        except zipfile.BadZipFile:  # 오류 시 zip 대신 상태 메시지가 온다
            raise DartError(r.text[:200])
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(z.read(z.namelist()[0]))
    for el in ET.parse(path).getroot().iter():
        if el.findtext("stock_code", "").strip() == stock_code:
            return el.findtext("corp_code")
    raise DartError(f"종목코드 {stock_code} 를 찾지 못했습니다")


def industry(corp, get=requests.get):
    """기업개황(company.json)의 업종코드(KSIC). 못 받으면 None."""
    r = get(f"{API}/company.json", params={"crtfc_key": _key(), "corp_code": corp},
            timeout=30).json()
    return r.get("induty_code") if r.get("status") == "000" else None


def is_financial(induty_code):
    return bool(induty_code) and str(induty_code).startswith(FINANCIAL_KSIC_PREFIX)


def statements(corp, year, reprt_code, get=requests.get):
    """보고서 한 건의 연결재무제표 행 목록. 데이터 없음(013)이면 []."""
    r = get(f"{API}/fnlttSinglAcntAll.json", timeout=30, params={
        "crtfc_key": _key(), "corp_code": corp, "bsns_year": str(year),
        "reprt_code": reprt_code, "fs_div": "CFS"}).json()
    status = r.get("status") or r.get("result")
    if status == "013":
        return []
    if status != "000":
        raise DartError(f"{status} {r.get('message')}")
    return r["list"]


def pick(rows, metric, column):
    if metric == "capex":
        ppe = _pick(rows, "capex", column)
        return None if ppe is None else ppe + (_pick(rows, "capex_intangible", column) or 0)
    if metric == "equity":  # 비지배지분이 없어 지배기업 지분 행이 없으면 총계와 같다
        return _first(_pick(rows, "equity", column), _pick(rows, "equity_total", column))
    return _pick(rows, metric, column)


def _pick(rows, metric, column):
    """맞는 행이 여럿이면 값이 같을 때만 쓴다. 갈리면 조용히 첫 행을 고르지 않고 PickError."""
    sj_divs, ids, names = ACCOUNTS[metric]
    for sj in sj_divs:
        for match in (lambda x: x.get("account_id") in ids,
                      lambda x: x.get("account_nm", "").replace(" ", "") in names):
            found = [(row, _amount(row.get(column))) for row in rows
                     if row.get("sj_div") == sj and match(row)]
            found = [(row, v) for row, v in found if v is not None]
            if not found:
                continue
            if len({v for _, v in found}) > 1:
                raise PickError(f"{metric}/{column}: 후보 값이 갈립니다 " + str(
                    [(r.get("sj_div"), r.get("account_id"), r.get("account_nm"), v) for r, v in found]))
            v = found[0][1]
            return abs(v) if metric.startswith("capex") else v
    return None


def ytd(rows, metric):
    """분/반기 보고서의 누적 금액."""
    if ACCOUNTS[metric][0][0] == "CF":
        return pick(rows, metric, "thstrm_amount")
    v = pick(rows, metric, "thstrm_add_amount")
    return v if v is not None else pick(rows, metric, "thstrm_amount")


def prior_ytd(rows, metric):
    """분/반기 보고서에 함께 실린 전년 같은 기간 누적 금액. 분할 등으로 재작성된 값이라
    당해 금액과 기준이 같다(삼성바이오로직스 2026 반기: 전년 반기 매출 2.01조, 원래 반기
    보고서에는 2.59조)."""
    if ACCOUNTS[metric][0][0] == "CF":
        return pick(rows, metric, "frmtrm_amount")
    v = pick(rows, metric, "frmtrm_add_amount")
    return v if v is not None else pick(rows, metric, "frmtrm_amount")


def _first(*values):
    return next((v for v in values if v is not None), None)


def build_values(year, annual, months, cur, prev, older=()):
    """annual: (year-1) 사업보고서, cur/prev: year·year-1 의 같은 분/반기 보고서,
    older: (year-3) 사업보고서(그 해와 전년 값으로 연간 기준을 4년치까지 넓힌다).
    같은 기간이 여러 보고서에 있으면 최신 보고서의 재작성 값을 쓴다(전전기 bfefrmtrm,
    분/반기 보고서의 전년 누적)."""
    values = []

    def put(metric, period, v):
        if v is not None:
            values.append({"metric": metric, "period": period, "value": float(v),
                           "source": "dart"})

    fy = year - 1
    for metric in ACCOUNTS:
        if metric == "capex_intangible":
            continue
        if metric in FLOW:
            put(metric, f"FY{fy}", pick(annual, metric, "thstrm_amount"))
            put(metric, f"FY{fy - 1}", pick(annual, metric, "frmtrm_amount"))
            put(metric, f"FY{fy - 2}", _first(pick(annual, metric, "bfefrmtrm_amount"),
                                              pick(older, metric, "thstrm_amount")))
            put(metric, f"FY{fy - 3}", pick(older, metric, "frmtrm_amount"))
            cur_ytd = ytd(cur, metric)
            prev_ytd = _first(prior_ytd(cur, metric), ytd(prev, metric))
            fy_v = pick(annual, metric, "thstrm_amount")
            if months == 6:
                put(metric, f"YTD6-{year}-06", cur_ytd)
                put(metric, f"YTD6-{fy}-06", prev_ytd)
            if None not in (fy_v, cur_ytd, prev_ytd):
                put(metric, "TTM", fy_v + cur_ytd - prev_ytd)
            if ACCOUNTS[metric][0][0] != "CF":  # 현금흐름표는 3개월 금액이 없다
                put(metric, f"Q{year}-{months:02d}", pick(cur, metric, "thstrm_amount"))
        else:
            put(metric, f"AT{fy}-12", pick(annual, metric, "thstrm_amount"))
            put(metric, f"AT{fy - 1}-12", pick(annual, metric, "frmtrm_amount"))
            put(metric, f"AT{fy - 2}-12", _first(pick(annual, metric, "bfefrmtrm_amount"),
                                                 pick(older, metric, "thstrm_amount")))
            put(metric, f"AT{year}-{months:02d}", pick(cur, metric, "thstrm_amount"))
    by = {(v["metric"], v["period"]): v["value"] for v in values}
    for (m, p), cfo in list(by.items()):
        if m == "cfo" and ("capex", p) in by:
            put("fcf", p, cfo - by[("capex", p)])
    return values


class RateLimitError(DartError):
    """020: 요청 제한 초과. OpenDART FAQ: 개인 키는 오픈API 전체 합계 하루 20,000건,
    분당 1,000회 이상이면 이용이 제한될 수 있다. 이 오류가 나면 그날 수집을 멈춘다."""


class NoFileError(DartError):
    """014: 파일이 존재하지 않습니다. 다시 요청해도 같으므로 재시도하지 않는다."""


def _check(r):
    status = r.get("status")
    if status == "020":
        raise RateLimitError(f"020 {r.get('message')}")
    if status not in ("000", "013"):
        raise DartError(f"{status} {r.get('message')}")
    return status


def disclosures(corp, bgn_de, end_de, detail_ty, get=requests.get):
    """공시검색(list.json) 한 회사·한 상세유형의 전체 목록(정정보고서 포함, 접수일 오름차순).
    page_count 최대 100이라 total_page 까지 넘겨 받는다. 날짜는 YYYYMMDD."""
    out, page = [], 1
    while True:
        r = get(f"{API}/list.json", timeout=30, params={
            "crtfc_key": _key(), "corp_code": corp, "bgn_de": bgn_de, "end_de": end_de,
            "pblntf_detail_ty": detail_ty, "last_reprt_at": "N", "sort": "date",
            "sort_mth": "asc", "page_no": str(page), "page_count": "100"}).json()
        if _check(r) == "013":
            return out
        out += r["list"]
        if page >= int(r.get("total_page") or 1):
            return out
        page += 1


def document(rcept_no, get=requests.get):
    """공시서류원본파일(document.xml)의 ZIP 바이트. 가이드는 출력이 ZIP이라고만 하고 오류 때의
    응답 형식은 적지 않아서(확인 필요), ZIP이 아니면 본문의 status 를 찾아 오류로 낸다."""
    r = get(f"{API}/document.xml", params={"crtfc_key": _key(), "rcept_no": rcept_no},
            timeout=60)
    if zipfile.is_zipfile(io.BytesIO(r.content)):
        return r.content
    text = r.content.decode("utf-8", errors="ignore")
    try:
        root = ET.fromstring(text)
        status, message = root.findtext("status"), root.findtext("message")
    except ET.ParseError:
        status, message = None, text[:200]
    if status == "020":
        raise RateLimitError(f"020 {message}")
    if status == "014":
        raise NoFileError(f"014 {message}")
    raise DartError(f"{status} {message}")


def from_dart(stock_code, today=None, get=requests.get):
    corp = corp_code(stock_code, get)
    year = (today or dt.date.today()).year
    for y in (year, year - 1):
        for code, months in QUARTERLY:
            cur = statements(corp, y, code, get)
            if cur:
                annual = statements(corp, y - 1, "11011", get)
                older = statements(corp, y - 3, "11011", get)
                prev = statements(corp, y - 1, code, get)
                return {"corp_code": corp, "report": f"{y}-{code}",
                        "values": build_values(y, annual, months, cur, prev, older)}
    raise DartError(f"{stock_code}: 최근 분/반기 보고서가 없습니다")
