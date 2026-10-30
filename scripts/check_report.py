"""TradingAgents 보고서의 '조 원' 금액을 DART 기준값과 대조한다. 불일치(FAIL)가 있으면 종료 코드 1.

사용:
  python scripts/check_report.py <complete_report.md> --stock 005930 --save-refs      # DART 호출, 기준값 저장
  python scripts/check_report.py <complete_report.md> --refs refs/005930.json         # 저장된 기준값으로 오프라인 대조
  --extra fcf=33.16,69.55    Yahoo 등 외부 값을 약한 기준으로 추가 (DART로 확인한 값이 아님)
"""
import argparse
import json
import os
import sys
from datetime import date

import _bootstrap as B
from krtrader import dart, metrics, report_check


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--stock", help="종목코드 6자리 (DART로 기준값 생성)")
    ap.add_argument("--refs", help="저장된 기준값 JSON 경로")
    ap.add_argument("--save-refs", action="store_true")
    ap.add_argument("--extra", nargs="*", default=[], help="지표=값,값 (조 원)")
    ap.add_argument("--year", type=int, default=date.today().year)
    a = ap.parse_args()

    if a.refs:
        with open(a.refs, encoding="utf-8") as f:
            ref = json.load(f)["ref"]
    elif a.stock:
        key = dart.load_key()
        corp = dart.corp_code_of(a.stock, key, os.path.join(B.CACHE, "corp_codes.json"))
        snap = metrics.build_snapshot(lambda y, r: dart.fetch_fs(key, corp, y, r), a.year)
        extra = {k: [float(x) for x in v.split(",")] for k, _, v in (e.partition("=") for e in a.extra)}
        ref = metrics.reference_values(snap, extra)
        if a.save_refs:
            os.makedirs(os.path.join(B.ROOT, "refs"), exist_ok=True)
            path = os.path.join(B.ROOT, "refs", f"{a.stock}.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"stock": a.stock, "basis": snap.label, "ref": ref}, f, ensure_ascii=False, indent=2)
            print("기준값 저장:", path)
    else:
        sys.exit("--stock 또는 --refs 가 필요합니다")

    print("기준값(조 원):", json.dumps(ref, ensure_ascii=False))
    with open(a.report, encoding="utf-8") as f:
        findings, skipped = report_check.check_text(f.read(), ref)
    print(report_check.summarize(findings, skipped))
    for x in findings:
        print(x.status, f"line {x.line}", x.keys, x.raw, f"={x.value:.4f}조")
    print("미대조 예:", sorted({raw for _, raw in skipped})[:8])
    sys.exit(1 if any(x.status == "FAIL" for x in findings) else 0)


if __name__ == "__main__":
    main()
