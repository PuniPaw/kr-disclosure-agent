"""2단계 계획·평가 계산 테스트(네트워크 불필요)."""
import datetime as dt

import pytest

from stage2 import evaluate, plan

D = dt.date


def test_universe_and_groups():
    tickers = [t for t, _ in plan.UNIVERSE]
    assert len(tickers) == len(set(tickers)) == 50
    assert sorted(t for g in plan.GROUPS for t in g) == sorted(tickers)
    assert all(len(g) == 10 for g in plan.GROUPS)


def test_jobs_by_phase():
    assert plan.jobs(D(2026, 11, 2)) == []                       # 시작 전
    week1 = plan.jobs(D(2026, 11, 3))
    assert len(week1) == 9 and week1[:3] == [(t, 1) for t in plan.WEEK1]
    assert plan.jobs(D(2026, 11, 7)) == []                       # 토요일
    assert plan.jobs(D(2026, 11, 10)) == [(t, 1) for t in plan.GROUPS[1]]  # 화요일 묶음
    assert plan.jobs(D(2026, 12, 1)) == []                       # 끝난 뒤
    days = [D(2026, 11, 10) + dt.timedelta(n) for n in range(21)]
    counts = {t: sum(t in [j[0] for j in plan.jobs(d)] for d in days) for t, _ in plan.UNIVERSE}
    assert set(counts.values()) == {3}                           # 3주 동안 종목마다 3회


def test_forward_return():
    closes = [(D(2026, 11, 3) + dt.timedelta(n), 100.0 + n) for n in range(8)]
    exit_day, ret = evaluate.forward_return(closes, D(2026, 11, 3))
    assert exit_day == D(2026, 11, 8) and ret == pytest.approx(0.05)
    assert evaluate.forward_return(closes, D(2026, 11, 7)) is None  # 아직 5거래일이 안 지남
    assert evaluate.forward_return(closes, D(2026, 11, 1)) is None  # 거래일 아님


def row(day, ticker, rating, rep=1, ret="", kospi=""):
    return dict(date=day, ticker=ticker, rep=str(rep), status="ok", rating=rating,
                ret5=ret, kospi_ret5=kospi)


def test_majority_and_consistency():
    rows = [row("2026-11-03", "A", "Buy", 1), row("2026-11-03", "A", "Overweight", 2),
            row("2026-11-03", "A", "Hold", 3),
            row("2026-11-03", "B", "Buy", 1), row("2026-11-03", "B", "Hold", 2),
            row("2026-11-03", "B", "Sell", 3)]
    sides = {d["ticker"]: d["side"] for d in evaluate.decisions(rows)}
    assert sides == {"A": "buy", "B": "hold"}                     # 다수가 없으면 보유
    c = evaluate.consistency(rows)
    assert c["groups"] == 2 and c["exact"] == pytest.approx(1 / 3)
    assert c["side"] == pytest.approx((2 / 3 + 1 / 3) / 2) and c["unanimous"] == 0


def test_returns_by_side():
    decs = [dict(side="buy", ret5="0.03", kospi_ret5="0.01"),
            dict(side="buy", ret5="-0.01", kospi_ret5="0.01"),
            dict(side="sell", ret5="-0.02", kospi_ret5="0.01"),
            dict(side="hold", ret5="0.00", kospi_ret5="0.01"),
            dict(side="buy", ret5="", kospi_ret5="")]             # 아직 수익 없음
    r = evaluate.returns(decs)
    assert r["n"] == 4 and r["buy"]["n"] == 2
    assert r["buy"]["ret"] == pytest.approx(0.01) and r["buy"]["hit"] == 0.5
    assert r["sell"]["hit"] == 1.0
    assert r["spread"] == pytest.approx(0.03)
    assert r["spread_after_cost"] == pytest.approx(0.03 - 2 * evaluate.ROUND_TRIP_COST)


def test_gate2_1_completion_excludes_days_without_records():
    rows = []
    for day in ("2026-11-03", "2026-11-04"):           # 11-05~09는 앱이 꺼져 기록 없음
        for t, n in plan.jobs(D.fromisoformat(day)):
            rows.append(row(day, t, "Buy", n))
    rows[-1]["status"] = "quota"                          # 11-04 마지막 1건은 하루 한도
    done, total = evaluate.completion(rows)
    assert (done, total) == (17, 18)
    g = evaluate.gate2_1(rows)
    assert g["side"] == 1.0 and g["completion"] == pytest.approx(17 / 18) and g["met"]
    for r in rows[0:3] + rows[9:12]:                       # 두 날 모두 1회차만 매도: 묶음마다 2:1
        r["rating"] = "Sell"
    assert evaluate.gate2_1(rows)["side"] < evaluate.GATE2_1["side"]
    assert not evaluate.gate2_1(rows)["met"]
