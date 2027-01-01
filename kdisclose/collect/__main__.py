"""사용법: python -m kdisclose.collect [--since 2026-01-01] [--until YYYY-MM-DD] [--delay 0.2]
       python -m kdisclose.collect --summary   (네트워크 없이 종목별 건수만 출력)

DART_API_KEY 환경 변수가 있어야 한다. 끝난 건은 건너뛰므로 몇 번이든 다시 실행해도 된다.
"""
import argparse
import sys

from .. import dart, store
from . import SINCE, format_summary, run


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kdisclose.collect")
    p.add_argument("--since", default=SINCE, help="접수일 시작(YYYY-MM-DD 또는 YYYYMMDD)")
    p.add_argument("--until", default=None, help="접수일 끝, 기본은 오늘")
    p.add_argument("--db", default=store.DB_PATH)
    p.add_argument("--delay", type=float, default=0.2, help="원문 호출 사이 대기(초)")
    p.add_argument("--summary", action="store_true", help="수집하지 않고 종목별 건수만 출력")
    a = p.parse_args(argv)
    if a.summary:
        print(format_summary(store.connect(a.db)))
        return 0
    ymd = lambda s: s and s.replace("-", "")
    if a.until and ymd(a.since) > ymd(a.until):
        print(f"기간이 거꾸로다: --since {a.since} > --until {a.until}", file=sys.stderr)
        return 1
    try:
        run(store.connect(a.db), since=ymd(a.since), until=ymd(a.until), delay=a.delay,
            log=lambda m: print(m, flush=True))
    except dart.RateLimitError:
        return 2
    except dart.DartError as e:
        print(f"수집 실패: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
