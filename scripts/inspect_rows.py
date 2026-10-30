"""지표가 어떤 DART 행에 매칭됐는지, 그리고 후보 행 전체를 보여 준다 (PickError·이상치 디버깅용).

사용:
  python scripts/inspect_rows.py 000660 --year 2026 --reprt 11012
  python scripts/inspect_rows.py 000660 --year 2025 --reprt 11011 --grep 영업이익
reprt: 11011 사업보고서, 11012 반기, 11013 1분기, 11014 3분기
"""
import argparse
import os
import re

import _bootstrap as B
from krtrader import dart, metrics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stock")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--reprt", required=True)
    ap.add_argument("--fs", default="CFS")
    ap.add_argument("--grep", help="계정명 정규식으로 전체 행을 추가 출력")
    a = ap.parse_args()

    key = dart.load_key()
    corp = dart.corp_code_of(a.stock, key, os.path.join(B.CACHE, "corp_codes.json"))
    rows = dart.fetch_fs(key, corp, a.year, a.reprt, a.fs)
    if rows is None:
        raise SystemExit("해당 보고서에 데이터가 없습니다 (013)")
    print(f"행 {len(rows)}개, sj_div: {sorted({r['sj_div'] for r in rows})}\n")
    for m in metrics.METRICS:
        try:
            got = metrics.pick(rows, m)
        except metrics.PickError as e:
            got = f"PickError: {e}"
        print(f"[{m}] -> {got}")
    pat = re.compile(a.grep) if a.grep else None
    keys = [r for r in rows if r["account_id"] in {i for s in metrics.METRICS.values() for i in s["ids"]}
            or (pat and pat.search(r["account_nm"]))]
    print("\n관련 행 (sj_div | account_id | account_nm | thstrm_amount | thstrm_add_amount):")
    for r in keys:
        print(" | ".join(str(r.get(k, "")) for k in ("sj_div", "account_id", "account_nm", "thstrm_amount", "thstrm_add_amount")))


if __name__ == "__main__":
    main()
