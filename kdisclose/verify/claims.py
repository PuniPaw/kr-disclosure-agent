"""보고서 마크다운에서 재무 금액 주장(claim)을 뽑아낸다.

claim = {metric, period, value, currency, bound, precision, line}
- period 키: FY2025, TTM, Q2026-07, YTD6-2026-07(또는 YTD6-2026), AT2026-07, LATEST
- bound: "eq"(약 X), "min"(X를 넘는/돌파), "max"(X가 넘는 마이너스·손실: 실제 ≤ -X),
  "range"(약 X~Y: value=X, high=Y)
- 지표: 금액에서 거슬러 올라가 처음 만나는 재무 용어로 정한다(scoped_metric)
- 음수: "-7조", "마이너스 6조", "순손실 1조"는 value 를 음수로 둔다
- precision: 적힌 마지막 자리 한 단위("약 55조" → 1조, "약 4.1조" → 0.1조, "5조 824억" → 1억).
  보고서가 반올림 대신 버림을 자주 써서(4.153조 → "약 4.1조") 반 단위가 아닌 한 단위로 둔다
"""
import re

INSTANT = {"total_assets", "cash", "cash_sti", "equity", "equity_total"}
OTHER = "other"  # 대조하지 않는 항목. 금액이 앞쪽 지표에 잘못 붙지 않게 끊는다

# 순서 무관: 금액 직전에 가장 가까이 나온 키워드가 이긴다
METRICS = {
    "gross_profit": r"매출총이익(?![률율])|Gross Profit(?! Margin)",
    "revenue": r"총\s*매출|매출(?:액)?(?![총원])|Total Revenue|Revenue",
    # "지속영업이익·계속영업이익"(계속영업 손익)은 영업이익이 아니다
    "operating_income": r"(?<![속])영업(?:이익|손실)(?![률율])|Operating Income",
    "net_income": r"(?:당기)?순(?:이익|손실)(?![률율])|Net Income|Net Loss",
    "cfo": r"영업활동\s*현금흐름|영업현금흐름|(?<![A-Za-z])CFO(?![A-Za-z])|Operating Cash Flow",
    "fcf": r"잉여현금흐름|자유현금흐름|(?<![A-Za-z])FCF(?![A-Za-z])|Free Cash Flow",
    "capex": r"(?i:capex)|설비\s*투자|시설\s*투자|자본적\s*지출",
    "market_cap": r"시가총액|Market Cap",
    "total_assets": r"총자산|자산\s*총계|Total Assets",
    "cash": r"현금(?:\s*및\s*현금)?성\s*자산|Cash and (?:Cash )?Equivalents",
    "cash_sti": r"현금(?:\s*및\s*현금)?성\s*자산\s*\(단기(?:투자자산|금융상품)\s*포함\)"
                r"|현금\s*및\s*단기\s*(?:투자\s*자산|금융\s*상품)",
    "equity": r"주주\s*자본|자본총계|Stockholders' Equity",
    OTHER: r"자사주|배당|유동자산|부채|차입금|충당금|주당|무형자산|영업권|Goodwill|Received CFO"
           r"|세전\s*(?:순)?이익|법인세\s*(?:비용\s*)?차감\s*전\s*(?:순)?이익|Pre-?tax|Income Before Tax",
}
_METRIC_RE = [(m, re.compile(p)) for m, p in METRICS.items()]

_NUM = r"\d[\d,]*(?:\.\d+)?"
AMOUNT = re.compile(
    rf"(?P<jo>{_NUM})\s*조(?:\s*(?P<jo_eok>{_NUM})\s*억)?\s*(?:원|KRW)?"
    rf"|(?P<eok>{_NUM})\s*억\s*(?:원|KRW)"
    rf"|(?P<usd_eok>{_NUM})\s*억\s*달러"
    rf"|(?P<usd_mil>{_NUM})\s*백만\s*달러"
    rf"|\$\s*(?P<usd_bil>{_NUM})\s*(?:billion|B)\b"
)
MIN_BOUND = re.compile(r"^\s*(?:\([^)]*\))?\s*(?:원|달러)?\s*(?:이|을|를)?\s*(?:넘|돌파|이상|초과|상회)")
# "50조 원이 넘는 대규모 CapEx"처럼 금액이 뒤의 지표를 꾸미는 경우
MODIFIER = re.compile(r"^\s*(?:원|달러|KRW)?\s*(?:이 넘는|을 넘는|를 넘는|을 상회하는|를 상회하는|"
                      r"에 달하는|에 육박하는|이상의|규모의?|수준의|대\s*(?:초반|중반|후반)?\s*의|의)\s")
# "약 1.1조~1.9조 원": 범위 주장. 앞 숫자에 단위가 없으면 뒤 금액의 단위를 쓴다
_RANGE_LOW = re.compile(rf"({_NUM})\s*(조|억)?\s*(?:원|KRW)?\s*[~∼]\s*$")

PERIODS = [
    ("date", re.compile(r"(\d{4})-(\d{2})-\d{2}\s*(분기|기준|6개월 누적)?")),
    ("q_end", re.compile(r"(?:(\d{4})년\s*)?(\d{1,2})월\s*종료(?:된)?\s*분기")),
    ("ym", re.compile(r"(\d{4})년\s*(\d{1,2})월\s*기준(\s*분기)?")),
    ("ttm", re.compile(r"TTM")),
    # 연도 없는 "연간"은 최근 연도(기간 미표기와 같게 최근 값과 대조). 앞의 "TTM"을 덮는다
    ("recent", re.compile(r"(?<!년 )(?<!년)연간")),
    ("year", re.compile(r"(\d{4})년(?:\s*중반)?(?:\s*기준)?\s*(6개월 누적)?")),
    # "전년 대비 성장"은 비교이지 기간이 아니다. "전년 대비(36조 원 대)"처럼 바로 금액이 오면 전년 값
    ("prev", re.compile(r"전년(?!\s*(?:동기\s*)?대비(?!\s*[(\d]))")),
    ("ytd6", re.compile(r"6개월 누적")),
    ("vague", re.compile(r"과거")),  # "과거 호황기 15조 원 대"처럼 시점이 없는 표현
    ("quarter", re.compile(r"분기")),  # 연·월 없이 "분기 매출"만 있으면 최근 분기
]
_YEAR = re.compile(r"(\d{4})(?:년|-\d{2}-\d{2})")


def _num(s):
    return float(s.replace(",", ""))


def _value(m):
    if m["jo"]:
        return _num(m["jo"]) * 1e12 + (_num(m["jo_eok"]) * 1e8 if m["jo_eok"] else 0), "KRW"
    if m["eok"]:
        return _num(m["eok"]) * 1e8, "KRW"
    if m["usd_eok"]:
        return _num(m["usd_eok"]) * 1e8, "USD"
    if m["usd_mil"]:
        return _num(m["usd_mil"]) * 1e6, "USD"
    return _num(m["usd_bil"]) * 1e9, "USD"


def _precision(m):
    """가장 작은 단위로 적힌 숫자의 마지막 자리 한 단위."""
    for group, unit in (("jo_eok", 1e8), ("jo", 1e12), ("eok", 1e8), ("usd_eok", 1e8),
                        ("usd_mil", 1e6), ("usd_bil", 1e9)):
        if m[group]:
            decimals = len(m[group].split(".")[1]) if "." in m[group] else 0
            return unit * 10 ** -decimals


_CAUSE = re.compile(r"[^,.]{0,6}?(?:으로|로)\s*인(?:해|한)")


def find_metric_match(text, first=False):
    """text 안에서 가장 뒤에 나온 지표 키워드(같은 위치면 긴 것)와 그 글자.
    first: 금액 뒤 꾸밈 구간용. 꾸밈을 받는 것은 맨 앞 키워드다("6.24조 원 규모의 CapEx로
    인해 TTM FCF가"의 CapEx)."""
    best = None
    for metric, rx in _METRIC_RE:
        for m in rx.finditer(text):
            if first:
                key = (-m.start(), m.end() - m.start())
            elif _CAUSE.match(text, m.end()):  # "CAPEX 집행으로 인해"는 원인이지 주어가 아니다
                continue
            else:
                key = (m.end(), m.end() - m.start())  # 가장 뒤에서 끝나는 것, 같으면 긴 것
            if best is None or key > best[0]:
                best = (key, metric, m[0])
    return (best[1], best[2]) if best else (None, "")


def find_metric(text):
    return find_metric_match(text)[0]


# 기간은 금액이 속한 문장 안에서만 찾는다. 문장 끝과 " / " 너머의 "TTM"은 이어받지 않는다
_SENTENCE_END = re.compile(r"다\.|[.!?。]\s|\s/\s")
# 재무 용어로 보이는 말(형태소). 금액 앞에서 지표 키워드보다 먼저 만나면 그 말이 금액의 주어다
_FIN_TERM = re.compile(r"비용|손실|손익|차손|이익|수익|흐름|자본|부채|자산|채무|차입|이자|법인세|상각|투자"
                       r"|배당|변동|지분|대출|여신|예금|EBITDA|EBIT"
                       r"|(?i:income|expense|cost|loss|assets?|debt|flow|loans?|deposits?)")
_RATIO = re.compile(r"[률율]|비율")  # "영업이익률", "부채비율"은 금액의 주어가 아니다


def _object_of_clause(before, m):
    """"자본적 지출(CapEx, …)을 소화하며, TTM 기준 약 9,397억"처럼 목적어로 쓰이고 구절이 끝난
    지표는 그 뒤 금액의 주어가 아니다. 괄호 안 키워드는 괄호가 닫힌 곳에서 본다."""
    end = m.end()
    if before.rfind("(", 0, m.start()) > before.rfind(")", 0, m.start()):
        close = before.find(")", end)
        if close < 0:
            return False
        end = close + 1
    else:
        paren = re.match(r"\s*\([^)]*\)", before[end:])
        end += paren.end() if paren else 0
    return bool(re.match(r"\s*[을를]", before[end:])) and "," in before[end:]


def scoped_metric(before):
    """금액에서 앞으로 거슬러 올라가며 처음 만나는 재무 용어가 금액의 주어다. 그것이 지표
    키워드면 그 지표, 목록에 없는 재무 용어면 붙이지 않고 대조에서 뺀다("영업이익은 1조,
    EBITDA는 4.5조"의 4.5조, "운전자본 변동(-2조)"). 대조하지 않을 용어를 하나씩 목록에
    더하던 방식 대신, 모르는 재무 용어를 만나면 멈춘다(2026-11-02 최종 판정의 오탐 대책).
    "저점을 지나", "→" 같은 서술은 건너뛴다."""
    keywords, passed = [], []  # passed: 원인·목적어로 쓰인 키워드. 주어도 아니고 멈출 이유도 아니다
    for metric, rx in _METRIC_RE:
        for m in rx.finditer(before):
            if _CAUSE.match(before, m.end()) or _object_of_clause(before, m):
                passed.append(m)
            else:
                keywords.append((m, metric))
    for tok in reversed(list(re.finditer(r"\S+", before))):
        hits = [(m, metric) for m, metric in keywords
                if m.start() < tok.end() and m.end() > tok.start()]
        if not hits and any(m.start() < tok.end() and m.end() > tok.start() for m in passed):
            continue
        if hits:
            m, metric = max(hits, key=lambda h: (h[0].end(), h[0].end() - h[0].start()))
            return metric, m[0]
        if (_FIN_TERM.search(tok[0]) and not _RATIO.search(tok[0])
                and not _CAUSE.match(before, tok.start())):  # "투자로 인해"는 원인
            return None, ""
    return None, ""


_LOSS = re.compile(r"손실|Loss")
_NEG_BEFORE = re.compile(r"(?:[-−–]\s*|마이너스\s*|적자\s*)$")


def find_period(before, metric, paren=""):
    if metric == "market_cap":
        return "LATEST"
    text = before + " " + paren
    last = None
    instant = metric in INSTANT
    for kind, rx in PERIODS:
        if instant and kind == "ytd6":  # 누적 기간은 흐름 지표에만 해당
            continue
        for m in rx.finditer(text):
            if kind == "recent" and m.start() > len(before):  # 뒤 괄호의 "연간 기준 …"은 설명
                continue
            if last is None or m.end() > last[1].end():
                last = (kind, m)
    if last is None:
        return None
    kind, m = last
    years = _YEAR.findall(text[: m.end()])
    year = years[-1] if years else None
    if kind == "date":
        ym = f"{m[1]}-{m[2]}"
        if m[3] == "분기":
            return f"Q{ym}"
        if m[3] == "6개월 누적":
            return f"YTD6-{ym}"
        return f"AT{ym}" if instant else f"Q{ym}"
    if kind == "q_end":
        y = m[1] or year
        return f"Q{y}-{int(m[2]):02d}" if y else None
    if kind == "ym":
        ym = f"{m[1]}-{int(m[2]):02d}"
        if instant:
            return f"AT{ym}"
        return f"Q{ym}" if m[3] else None
    if kind == "ttm":
        return "TTM"
    if kind == "recent":
        return None
    if kind == "year":
        if m[2] and not instant:
            return f"YTD6-{m[1]}"
        return f"AT{m[1]}" if instant else f"FY{m[1]}"
    if kind == "prev":
        prior = _YEAR.findall(text[: m.start()])
        if not prior:
            return None
        return f"AT{int(prior[-1]) - 1}" if instant else f"FY{int(prior[-1]) - 1}"
    if kind == "ytd6":
        return f"YTD6-{year}" if year else "YTD6"
    if kind == "vague":
        return "VAGUE"
    if kind == "quarter":
        return "QLATEST"
    return None


def _table_unit(header):
    if "단위" not in header:  # 데이터 행의 "8,000억 원"을 머리말로 오인하지 않게
        return None
    if "백만 USD" in header or "백만 달러" in header:
        return 1e6, "USD"
    if "백만 원" in header or "백만원" in header:
        return 1e6, "KRW"
    if "억 원" in header or "억원" in header:
        return 1e8, "KRW"
    return None


def extract(markdown):
    claims, seen = [], set()
    table_unit = None

    def add(metric, period, value, currency, bound, line, precision=0.0, text="", high=None):
        key = (metric, period, round(value), currency, bound)
        if metric and metric != OTHER and key not in seen:
            seen.add(key)
            claims.append(dict(metric=metric, period=period, value=value, currency=currency,
                               bound=bound, precision=precision, line=line.strip(),
                               line_no=line_no, text=text))
            if high is not None:
                claims[-1]["high"] = high

    for line_no, line in enumerate(markdown.replace("**", "").splitlines()):
        if line.lstrip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            unit = _table_unit(line)
            if unit:
                table_unit = unit
                continue
            if table_unit and len(cells) >= 2:
                m = re.match(rf"\s*({_NUM})\s*(?:\(([^)]*)\))?", cells[1])
                metric = find_metric(cells[0])
                if m and metric and not AMOUNT.search(cells[1]):
                    scale, cur = table_unit
                    add(metric, find_period("", metric, m[2] or ""),
                        _num(m[1]) * scale, cur, "eq", line, scale, m[1])
                    continue
        else:
            table_unit = None
        for m in AMOUNT.finditer(line):
            before = line[: m.start()]
            after = line[m.end():]
            if re.search(r"[~∼]\s*$", before) and AMOUNT.search(before[-25:]):
                continue  # 범위의 위쪽 끝. 아래쪽 끝 금액에서 함께 처리했다
            value, cur = _value(m)
            high = None
            dash = re.match(r"\s*[~∼]\s*", after)
            upper = dash and AMOUNT.match(after, dash.end())
            low = _RANGE_LOW.search(before)
            if upper:
                high, after = _value(upper)[0], after[upper.end():]
            elif low and not AMOUNT.search(before[-25:]):
                unit = {"조": 1e12, "억": 1e8}.get(low[2]) or (1e12 if m["jo"] else 1e8)
                value, high = _num(low[1]) * unit, value
            metric, keyword = scoped_metric(before)
            window = ""
            if MODIFIER.match(after):
                # "KRW의 마이너스(-) 잉여현금흐름"처럼 괄호가 끼어도 꾸밈을 받는 명사까지 본다
                window = re.split(r"[,.()\n]", re.sub(r"\([^)]*\)", "", after[:40]))[0][:25]
                found = find_metric_match(window, first=True)
                metric, keyword = found if found[0] else (metric, keyword)
            if not metric:
                continue
            negative = bool(_NEG_BEFORE.search(before[-8:]) or "마이너스" in window
                            or "적자" in window
                            or (_LOSS.search(keyword) and "이익" not in keyword))
            # 바로 뒤 괄호는 기간 표기일 때만 쓴다. "(2025년 연간 매출액 약 97조)"는 다른 주장
            paren = re.match(r"\s*\(([^)]*)\)", after)
            paren = paren[1] if paren and not AMOUNT.search(paren[1]) else ""
            bound = "min" if MIN_BOUND.match(after) else "eq"
            if high is not None:
                bound = "range"
            sentence = _SENTENCE_END.split(before)[-1]
            if negative:
                value = -value
                bound = "max" if bound == "min" else bound
                if high is not None:
                    value, high = -high, value
            add(metric, find_period(sentence, metric, paren), value, cur, bound, line,
                _precision(m), m[0], high)
    return claims
