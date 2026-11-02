"""여러 종목의 기준값(TTM 주요 지표)과 교차 검증 규칙 결과를 표로 보여 준다.

사용:
  python scripts/run_check.py                          # 기본 5종목, 저장된 기준값 사용
  python scripts/run_check.py 005930.KS 000660.KS      # 종목 지정
  python scripts/run_check.py --refresh                # 기준값을 새로 받는다(Yahoo, DART_API_KEY 가 있으면 DART)
결과는 out/check_YYYYMMDD.json 에도 저장한다.
"""
import argparse
import json
import os
import sys
from datetime import date

import _bootstrap as B
from gate1 import baseline, rules

DEFAULT = ["005930.KS", "000660.KS", "005380.KS", "105560.KS", "035420.KS"]
TTM = ("revenue", "operating_income", "net_income", "cfo", "fcf")


def run_one(ticker, refresh):
    if refresh or not (baseline.BASE_DIR / f"{ticker}.json").exists():
        baseline.fetch(ticker)
    base = baseline.load(ticker)
    by = {(v["metric"], v["period"]): v["value"] for v in base["values"]}
    row = {"종목": ticker, "기준": base.get("dart_report") or base.get("fetched"),
           "업종코드": base.get("induty_code"), "sector": base.get("sector")}
    row.update({f"TTM_{m}_조": round(by[(m, "TTM")] / 1e12, 2) for m in TTM if (m, "TTM") in by})
    return {**row, **rules.run_rules(base)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="*", default=DEFAULT)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    rows = []
    for t in a.tickers:
        try:
            rows.append(run_one(t, a.refresh))
        except Exception as e:  # 한 종목 실패가 전체를 막지 않게
            print(f"실패: {t} -> {type(e).__name__}: {e}", file=sys.stderr)
    for r in rows:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    os.makedirs(B.OUT, exist_ok=True)
    path = os.path.join(B.OUT, f"check_{date.today():%Y%m%d}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    print("저장:", path)


if __name__ == "__main__":
    main()
