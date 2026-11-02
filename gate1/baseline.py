"""기준값 자동 생성. 한국 종목은 Yahoo(yfinance), 미국 종목은 SEC companyfacts.

결과는 data/baselines/<ticker>.json 으로 저장해 테스트가 오프라인으로 재현되게 한다.
한국 종목은 DART_API_KEY 가 있으면 같은 (지표, 기간)의 Yahoo 값을 DART 값으로 바꾼다(merge_dart).
"""
import datetime as dt
import json
import math
import os
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent / "data" / "baselines"


def _put(values, metric, period, v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return
    values.append({"metric": metric, "period": period, "value": float(v), "source": "yahoo"})


def from_yahoo(ticker):
    import yfinance as yf

    t = yf.Ticker(ticker)
    info, values = t.info, []
    tables = [
        (t.income_stmt, "FY", {"Total Revenue": "revenue", "Gross Profit": "gross_profit",
                               "Operating Income": "operating_income",
                               "Net Income Common Stockholders": "net_income"}),
        (t.cashflow, "FY", {"Operating Cash Flow": "cfo", "Capital Expenditure": "capex",
                            "Free Cash Flow": "fcf"}),
        (t.quarterly_income_stmt, "Q", {"Total Revenue": "revenue",
                                        "Operating Income": "operating_income",
                                        "Net Income Common Stockholders": "net_income"}),
        (t.quarterly_cashflow, "Q", {"Operating Cash Flow": "cfo", "Free Cash Flow": "fcf"}),
    ]
    balance = {"Total Assets": "total_assets", "Cash And Cash Equivalents": "cash",
               "Cash Cash Equivalents And Short Term Investments": "cash_sti",
               "Stockholders Equity": "equity",
               "Total Equity Gross Minority Interest": "equity_total"}
    tables += [(t.balance_sheet, "AT", balance), (t.quarterly_balance_sheet, "AT", balance)]
    for df, kind, rows in tables:
        for row, metric in rows.items():
            if row not in df.index:
                continue
            for col, v in df.loc[row].items():
                period = f"FY{col.year}" if kind == "FY" else f"{kind}{col:%Y-%m}"
                _put(values, metric, period, abs(v) if metric == "capex" else v)
    for key, metric in {"totalRevenue": "revenue", "grossProfits": "gross_profit",
                        "netIncomeToCommon": "net_income", "operatingCashflow": "cfo",
                        # info.freeCashflow 는 CFO-CapEx 가 아닌 levered FCF 라 따로 둔다
                        "freeCashflow": "fcf_levered"}.items():
        _put(values, metric, "TTM", info.get(key))
    q_fcf = sorted((v["period"], v["value"]) for v in values
                   if v["metric"] == "fcf" and v["period"].startswith("Q"))
    if len(q_fcf) >= 4:
        _put(values, "fcf", "TTM", sum(v for _, v in q_fcf[-4:]))
    _put(values, "market_cap", "LATEST", info.get("marketCap"))
    return {"ticker": ticker, "source": "yahoo", "currency": info.get("currency", "KRW"),
            "sector": info.get("sector"), "industry": info.get("industry"),
            "forward_pe": info.get("forwardPE"), "values": values}


SEC_CONCEPTS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "cfo": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "total_assets": ["Assets"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "equity": ["StockholdersEquity"],
}


def _sec_period(fact):
    end = dt.date.fromisoformat(fact["end"])
    if "start" not in fact:
        return f"AT{end:%Y-%m}"
    days = (end - dt.date.fromisoformat(fact["start"])).days
    if 80 <= days <= 100:
        return f"Q{end:%Y-%m}"
    if 170 <= days <= 190:
        return f"YTD6-{end:%Y-%m}"
    if 350 <= days <= 380:
        return f"FY{end.year}"
    return None


def from_sec(ticker):
    headers = {"User-Agent": os.environ["SEC_USER_AGENT"]}
    tickers = requests.get("https://www.sec.gov/files/company_tickers.json",
                           headers=headers, timeout=30).json()
    cik = next(v["cik_str"] for v in tickers.values() if v["ticker"] == ticker)
    facts = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
                         headers=headers, timeout=30).json()["facts"]["us-gaap"]
    latest = {}
    for metric, concepts in SEC_CONCEPTS.items():
        for concept in concepts:
            for f in facts.get(concept, {}).get("units", {}).get("USD", []):
                period = _sec_period(f)
                key = (metric, period)
                if period and (key not in latest or f["filed"] > latest[key]["filed"]):
                    latest[key] = f
            if any(k[0] == metric for k in latest):
                break
    values = [{"metric": m, "period": p, "value": float(f["val"])} for (m, p), f in latest.items()]
    by = {(v["metric"], v["period"]): v["value"] for v in values}
    for (m, p), cfo in list(by.items()):
        if m == "cfo" and ("capex", p) in by:
            values.append({"metric": "fcf", "period": p, "value": cfo - by[("capex", p)]})
    return {"ticker": ticker, "source": "sec", "currency": "USD", "values": values}


def fetch(ticker):
    # SEC는 연락처가 든 User-Agent를 요구한다. 없으면 Yahoo로 대체.
    use_sec = "." not in ticker and os.environ.get("SEC_USER_AGENT")
    data = from_sec(ticker) if use_sec else from_yahoo(ticker)
    if ticker.endswith((".KS", ".KQ")) and os.environ.get("DART_API_KEY"):
        merge_dart(data, ticker.split(".")[0])
    data["fetched"] = dt.date.today().isoformat()
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    (BASE_DIR / f"{ticker}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    return data


def merge_dart(data, stock_code):
    """같은 (지표, 기간)은 DART 값이 Yahoo 값을 대신한다."""
    from . import dart

    d = dart.from_dart(stock_code)
    keys = {(v["metric"], v["period"]) for v in d["values"]}
    data["shadow"] = [v for v in data["values"] if (v["metric"], v["period"]) in keys]
    data["values"] = d["values"] + [v for v in data["values"]
                                    if (v["metric"], v["period"]) not in keys]
    data["source"] = "dart+yahoo"
    data["dart_report"] = d["report"]
    data["induty_code"] = dart.industry(d["corp_code"])  # 금융업 판정은 Yahoo sector 보다 이것을 쓴다


def load(ticker):
    return json.loads((BASE_DIR / f"{ticker}.json").read_text(encoding="utf-8"))
