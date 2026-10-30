"""여러 종목의 DART TTM 지표와 검증 규칙 결과를 표로 보여준다.

사용:
  python scripts/run_check.py                      # 기본 5종목, DART만
  python scripts/run_check.py --yahoo              # Yahoo 값(시총, forward P/E, CFO, FCF) 포함 (yfinance 필요)
  python scripts/run_check.py --stocks 005930:삼성전자 000660:SK하이닉스
결과는 out/check_YYYYMMDD.json 에도 저장한다.
"""
import argparse
import json
import os
import sys
from datetime import date

import _bootstrap as B
from krtrader import dart, metrics, validate

DEFAULT = ["005930:삼성전자", "000660:SK하이닉스", "005380:현대차", "105560:KB금융", "035420:NAVER"]


def yahoo_info(code):
    import yfinance as yf  # 선택 의존성
    info = yf.Ticker(f"{code}.KS").info
    return {k: info.get(k) for k in ("marketCap", "forwardPE", "operatingCashflow", "freeCashflow", "currentPrice")}


def run_one(key, code, name, use_yahoo, year):
    corp = dart.corp_code_of(code, key, os.path.join(B.CACHE, "corp_codes.json"))
    fin = validate.is_financial(dart.company_info(corp, key).get("induty_code"))
    fetch = lambda y, r: dart.fetch_fs(key, corp, y, r)
    snap = metrics.build_snapshot(fetch, year)
    S = {m: metrics.series(snap, m) for m in ("net_income", "cfo", "revenue", "op_income")}
    ni, cfo = S["net_income"], S["cfo"]
    row = {"종목": name, "코드": code, "금융업": fin, "기준": snap.label,
           "TTM순이익_조": round(metrics.to_jo(ni["ttm"]), 2) if ni else None,
           "분기연환산_조": round(metrics.to_jo(ni["q_ann"]), 2) if ni and ni["q_ann"] else None,
           "TTM영업이익_조": round(metrics.to_jo(S["op_income"]["ttm"]), 2) if S["op_income"] else None,
           "TTM매출_조": round(metrics.to_jo(S["revenue"]["ttm"]), 2) if S["revenue"] else None,
           "DART_TTM_CFO_조": round(metrics.to_jo(cfo["ttm"]), 2) if cfo else None}
    results = []
    if use_yahoo:
        y = yahoo_info(code)
        row.update({"시총_조": round(y["marketCap"] / 1e12, 1) if y["marketCap"] else None, "forwardPE": y["forwardPE"]})
        if ni:
            row["TTM_PER"] = round(y["marketCap"] / ni["ttm"], 1) if y["marketCap"] else None
            results.append(validate.rule_forward_pe(y["marketCap"], y["forwardPE"], ni["ttm"], ni["q_ann"]))
        results.append(validate.rule_cfo_crosscheck(cfo["ttm"] if cfo else None, y["operatingCashflow"], fin))
        results.append(validate.rule_fcf_le_cfo(y["freeCashflow"], y["operatingCashflow"], fin))
    row["규칙"] = {r.rule: f"{r.status}: {r.detail}" for r in results}
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stocks", nargs="*", default=DEFAULT, help="코드:이름")
    ap.add_argument("--yahoo", action="store_true")
    ap.add_argument("--year", type=int, default=date.today().year)
    a = ap.parse_args()
    key = dart.load_key()
    rows = []
    for item in a.stocks:
        code, _, name = item.partition(":")
        try:
            rows.append(run_one(key, code, name or code, a.yahoo, a.year))
        except Exception as e:  # 한 종목 실패가 전체를 막지 않게
            print(f"실패: {name or code} -> {type(e).__name__}: {e}", file=sys.stderr)
    for r in rows:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    os.makedirs(B.OUT, exist_ok=True)
    path = os.path.join(B.OUT, f"check_{date.today():%Y%m%d}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    print("저장:", path)


if __name__ == "__main__":
    main()
