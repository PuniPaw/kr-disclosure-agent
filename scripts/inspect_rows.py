"""지표가 어떤 DART 행에 매칭됐는지, 그리고 후보 행 전체를 보여 준다 (PickError·이상치 디버깅용).

사용:
  python scripts/inspect_rows.py 000660 --year 2026 --reprt 11012
  python scripts/inspect_rows.py 000660 --year 2025 --reprt 11011 --grep 영업이익
reprt: 11011 사업보고서, 11012 반기, 11013 1분기, 11014 3분기
"""
import argparse
import re

import _bootstrap  # noqa: F401
from kdisclose import dart

COLUMNS = ("sj_div", "account_id", "account_nm", "thstrm_amount", "thstrm_add_amount", "frmtrm_amount")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stock")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--reprt", required=True)
    ap.add_argument("--grep", help="계정명 정규식으로 전체 행을 추가 출력")
    a = ap.parse_args()

    rows = dart.statements(dart.corp_code(a.stock), a.year, a.reprt)
    if not rows:
        raise SystemExit("해당 보고서에 데이터가 없습니다 (013)")
    print(f"행 {len(rows)}개, sj_div: {sorted({r['sj_div'] for r in rows})}\n")
    for m in dart.ACCOUNTS:
        try:
            got = dart.pick(rows, m, "thstrm_amount")
        except dart.PickError as e:
            got = f"PickError: {e}"
        print(f"[{m}] -> {got}")
    ids = {i for _, acc_ids, _ in dart.ACCOUNTS.values() for i in acc_ids}
    pat = re.compile(a.grep) if a.grep else None
    print("\n관련 행 (" + " | ".join(COLUMNS) + "):")
    for r in rows:
        if r.get("account_id") in ids or (pat and pat.search(r.get("account_nm", ""))):
            print(" | ".join(str(r.get(k, "")) for k in COLUMNS))


if __name__ == "__main__":
    main()
