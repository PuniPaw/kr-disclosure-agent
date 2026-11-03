"""2단계 하루 실행: 오늘 할 종목을 TradingAgents로 판단하고, 기준값을 받아 보고서 숫자를 대조한 뒤
data/stage2/decisions.csv 에 한 줄씩 남긴다.

사용(저장소 루트): .ta/Scripts/python -m stage2.daily [--dry-run]
매 거래일 17시 이후에 돌린다(장 마감 15:30, Gemini 하루 한도는 태평양 자정에 갱신: 서머타임 기간 16시,
그 밖에는 17시 KST). 실행 날짜가 오늘이어야
한국 종목 재무가 보고서에 들어간다(TradingAgents가 과거 날짜 실행에서 막는다).
같은 날 다시 돌리면 이미 끝난 (종목, 반복)은 건너뛴다. 하루 한도에 걸리면 종료 코드 2로,
503(모델 과부하)으로 판단이 연달아 실패하면 종료 코드 3으로 끝난다.
"""
import csv
import datetime as dt
import json
import subprocess
import sys
import time
import traceback
from importlib import metadata
from pathlib import Path

from . import plan

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "stage2"
LOG = OUT / "decisions.csv"
FIELDS = ["date", "ticker", "name", "rep", "phase", "status", "rating", "deep_model", "quick_model",
          "ta_commit", "code_commit", "report", "pass", "fail", "no_baseline", "error",
          "exit_date", "ret5", "kospi_ret5"]

# colab/run_sample.py 와 같은 설정(관문 1 표본을 만든 설정)
CONFIG = dict(llm_provider="google", deep_think_llm="gemini-3.8-flash",
              quick_think_llm="gemini-3.5-flash-lite", max_debate_rounds=1,
              max_risk_discuss_rounds=1, output_language="Korean", llm_max_retries=3)
ANALYSTS = ("market", "news", "fundamentals")
PAUSE_SEC = 60       # 무료 티어 분당 한도 여유
MINUTE_RETRIES = 2
BUSY_PAUSE_SEC = 600  # 503으로 판단이 실패하면 다음 판단 전에 쉰다(곧바로 다시 두드리면 한도만 탄다)
BUSY_STOP = 2         # 503 실패가 이만큼 연달으면 그날은 멈춘다


def read_log():
    if not LOG.exists():
        return []
    with LOG.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_log(rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with LOG.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def append(row):
    rows = read_log()
    rows.append({k: row.get(k, "") for k in FIELDS})
    write_log(rows)


def done(rows, day):
    return {(r["ticker"], int(r["rep"])) for r in rows
            if r["date"] == day.isoformat() and r["status"] == "ok"}


def trading_day(day):
    """KOSPI 지수에 그날 봉이 있으면 거래일."""
    import yfinance as yf
    hist = yf.Ticker("^KS11").history(start=day, end=day + dt.timedelta(days=1))
    return not hist.empty


def ta_commit():
    try:
        info = json.loads(metadata.distribution("tradingagents").read_text("direct_url.json"))
        return info["vcs_info"]["commit_id"][:7]
    except Exception:
        return metadata.version("tradingagents")


def code_commit():
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                          capture_output=True, text=True).stdout.strip()


def check(report, ticker):
    """생성 직후 기준값을 받고(시가총액이 실시간 값이라) 보고서 금액을 대조한다."""
    from gate1 import baseline, run
    baseline.fetch(ticker)
    statuses = [r["status"] for r in run.run_report(report, ticker)]
    return {s.lower(): statuses.count(s.upper()) for s in ("pass", "fail", "no_baseline")}


def main(argv):
    day = dt.date.today()
    todo = [j for j in plan.jobs(day) if j not in done(read_log(), day)]
    print(f"{day} {plan.phase(day)} 남은 작업 {len(todo)}건: {todo}")
    if "--dry-run" in argv or not todo:
        return 0
    if not trading_day(day):
        print("휴장일이라 건너뜀")
        return 0

    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph
    config = {**DEFAULT_CONFIG, **CONFIG}
    common = dict(date=day.isoformat(), phase=plan.phase(day), deep_model=CONFIG["deep_think_llm"],
                  quick_model=CONFIG["quick_think_llm"], ta_commit=ta_commit(),
                  code_commit=code_commit())
    busy = 0  # 503으로 연달아 실패한 판단 수
    for i, (ticker, rep) in enumerate(todo):
        if i:
            time.sleep(BUSY_PAUSE_SEC if busy else PAUSE_SEC)
        row = dict(common, ticker=ticker, name=plan.NAMES.get(ticker, ""), rep=rep)
        for attempt in range(MINUTE_RETRIES + 1):
            try:
                ta = TradingAgentsGraph(selected_analysts=ANALYSTS, config=config)
                state, rating = ta.propagate(ticker, day.isoformat())
                path = Path(ta.save_reports(state, ticker, OUT / "reports" / day.isoformat()
                                            / f"{ticker}_r{rep}"))
                report = path if path.suffix == ".md" else path / "complete_report.md"
                row.update(status="ok", rating=str(rating).strip(),
                           report=report.relative_to(ROOT).as_posix())
                try:
                    row.update(check(report, ticker))
                except Exception as e:  # 대조 실패는 판단 기록을 막지 않는다
                    row["error"] = f"check: {e}"[:200]
                append(row)
                print(f"OK   {ticker} r{rep} {row['rating']} FAIL {row.get('fail', '-')}")
                busy = 0
                break
            except Exception as e:
                if "PerDay" in str(e):
                    # 못 한 작업도 남겨야 완료율(관문 2-1)의 분모가 맞는다. 다시 돌리면 이어서 한다
                    for t, r in todo[i:]:
                        append(dict(common, ticker=t, name=plan.NAMES.get(t, ""), rep=r,
                                    status="quota"))
                    left = [f"{t} r{r}" for t, r in todo[i:]]
                    print(f"QUOTA_DAY 하루 한도 초과. 남은 작업: {' '.join(left)}")
                    return 2
                if "RESOURCE_EXHAUSTED" in str(e) and attempt < MINUTE_RETRIES:
                    print(f"WAIT {ticker} r{rep} 분당 한도, 65초 뒤 다시 시도")
                    time.sleep(65)
                    continue
                traceback.print_exc()
                append(dict(row, status="error", error=str(e)[:200]))
                print(f"FAIL {ticker} r{rep}")
                busy = busy + 1 if "503" in str(e) or "UNAVAILABLE" in str(e) else 0
                if busy >= BUSY_STOP:
                    for t, r in todo[i + 1:]:
                        append(dict(common, ticker=t, name=plan.NAMES.get(t, ""), rep=r,
                                    status="busy"))
                    left = [f"{t} r{r}" for t, r in todo[i + 1:]]
                    print(f"STOP_BUSY 503 실패 {busy}건 연속이라 멈춤. 남은 작업: {' '.join(left)}")
                    return 3
                if busy:
                    print(f"REST 503 실패, 다음 판단 전 {BUSY_PAUSE_SEC // 60}분 쉼")
                break
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
