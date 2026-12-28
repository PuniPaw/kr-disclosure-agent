"""사용법:
  python -m kdisclose.verify.run fetch 005930.KS NVDA ...      기준값 생성·저장
  python -m kdisclose.verify.run check <보고서.md> <티커>       금액 회귀 테스트
  python -m kdisclose.verify.run rules 005930.KS ...           교차 검증 규칙
  python -m kdisclose.verify.run batch <폴더 또는 .zip>         보고서 여러 건 일괄 대조
  python -m kdisclose.verify.run inject <폴더> ...              오류 주입 테스트(검출률)
"""
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from . import baseline, claims, compare, rules


def _fmt(v, cur):
    return f"{v / 1e12:,.2f}조" if cur == "KRW" else f"${v / 1e9:,.2f}B"


def run_report(path, ticker):
    base = baseline.load(ticker)
    return [compare.check(c, base)
            for c in claims.extract(open(path, encoding="utf-8").read())]


def check(path, ticker):
    results = run_report(path, ticker)
    for r in results:
        exp = _fmt(r["expected"], r["currency"]) if "expected" in r else "-"
        print(f"{r['status']:12}{r['metric']:17}{str(r['period']):14}"
              f"{_fmt(r['value'], r['currency']):>12} {r['bound']:3} 기준 {exp:>12} "
              f"{r.get('baseline_source') or '':6} {r['reason'] or ''}")
    print(dict(Counter(r["status"] for r in results)))
    return results


def batch(source):
    """폴더명 <티커>_<시각> 아래 complete_report.md 를 모두 대조. 기준값이 없으면 받아온다."""
    root = Path(source)
    if root.suffix == ".zip":
        tmp = Path(tempfile.mkdtemp())
        zipfile.ZipFile(root).extractall(tmp)
        root = tmp
    total = Counter()
    for report in sorted(root.rglob("complete_report.md")):
        ticker = report.parent.name.split("_")[0]
        if not (baseline.BASE_DIR / f"{ticker}.json").exists():
            baseline.fetch(ticker)
        results = run_report(report, ticker)
        counts = Counter(r["status"] for r in results)
        total += counts
        print(f"{report.parent.name:32} PASS {counts['PASS']:3} FAIL {counts['FAIL']:3} "
              f"NO_BASELINE {counts['NO_BASELINE']:3}")
        for r in results:
            if r["status"] == "FAIL":
                print(f"    FAIL {r['metric']} {r['period']} {_fmt(r['value'], r['currency'])}"
                      f" 기준 {_fmt(r['expected'], r['currency'])}  {r['reason']}")
    print("합계", dict(total))
    return total


def inject_all(*sources):
    """오류 주입 테스트. 유형별 검출률과 놓친 사례를 보여준다."""
    from . import inject

    results = []
    for source in sources:
        for report in sorted(Path(source).rglob("complete_report.md")):
            ticker = report.parent.name.split("_")[0]
            results += inject.run(report.read_text(encoding="utf-8"), baseline.load(ticker))
    rows, hit, total = inject.summarize(results)
    for kind, (h, n) in rows.items():
        print(f"{kind:12} {h:3}/{n:<3} {h / n:.0%}")
    print(f"합계 {hit}/{total} {hit / total:.1%}")
    for kind, detected, desc in results:
        if not detected:
            print("  놓침", kind, desc)
    return hit, total


def main(argv):
    cmd, *args = argv
    if cmd == "fetch":
        for t in args:
            print(t, len(baseline.fetch(t)["values"]), "values")
    elif cmd == "check":
        check(*args)
    elif cmd == "batch":
        batch(*args)
    elif cmd == "inject":
        inject_all(*args)
    elif cmd == "rules":
        for t in args:
            r = rules.run_rules(baseline.load(t))
            ratio = f"{r['implied_ni_ratio']:.2f}" if r["implied_ni_ratio"] else "-"
            vs_ttm = f"{r['implied_ni_vs_ttm']:.2f}" if r["implied_ni_vs_ttm"] else "-"
            print(f"{t:10} 현금흐름규칙={r['cashflow_rules']:7} FCF<=CFO={r['fcf_le_cfo']:7} "
                  f"CFO교차={r['cfo_crosscheck']:7} 내재순이익비={ratio:5}(TTM의 {vs_ttm}배) "
                  f"{r['implied_ni_grade']}  {r['why'] or ''} {r['cfo_why'] or ''}")


if __name__ == "__main__":
    main(sys.argv[1:])
