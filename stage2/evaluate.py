"""2단계 평가: 판단 5거래일 뒤 수익을 채우고, 일치율과 등급별 수익 차이를 요약한다.

사용(저장소 루트):
  python -m stage2.evaluate fill      판단일 종가 → 5거래일 뒤 종가 수익(종목, KOSPI)을 decisions.csv 에 채움
  python -m stage2.evaluate summary   요약을 출력하고 data/stage2/summary.md 로 저장

판단은 장 마감 뒤에 하므로 판단일 종가에 사서 5거래일 뒤 종가에 판다고 본다.
같은 날 같은 종목을 여러 번 판단했으면(1주차) 다수결 등급 하나로 센다. 다수가 없으면 보유(거래 안 함).
"""
import datetime as dt
import sys
from collections import Counter

from . import daily, plan

HOLD_DAYS = 5
# 관문 2-1 합격 기준(2026-11-02 사용자 결정). 1주차 기록으로 판정하고, 통과 확정은 사용자가 한다.
# 보고서 숫자 오류율은 합격 조건이 아니라 정보로만 기록한다
GATE2_1 = {"side": 0.80, "completion": 0.90}
# 가정값: 왕복 수수료 + 매도 시 거래세 + 슬리피지. 증권사·세율에 따라 다르므로 확인 필요
ROUND_TRIP_COST = 0.0025
BUY, SELL = {"buy", "overweight"}, {"sell", "underweight"}


def side(rating):
    r = rating.strip().lower()
    return "buy" if r in BUY else "sell" if r in SELL else "hold"


def forward_return(closes, day, n=HOLD_DAYS):
    """closes: [(날짜, 종가)] 날짜순. day 종가에서 n거래일 뒤 종가까지의 수익과 그 날짜. 모자라면 None."""
    dates = [d for d, _ in closes]
    if day not in dates:
        return None
    i = dates.index(day)
    if i + n >= len(closes):
        return None
    return closes[i + n][0], closes[i + n][1] / closes[i][1] - 1


def _closes(ticker, start):
    import yfinance as yf
    hist = yf.Ticker(ticker).history(start=start, end=start + dt.timedelta(days=HOLD_DAYS * 3 + 10))
    return [(ts.date(), float(c)) for ts, c in hist["Close"].items()]


def fill():
    rows, cache, filled = daily.read_log(), {}, 0
    for r in rows:
        if r["status"] != "ok" or r["ret5"]:
            continue
        day = dt.date.fromisoformat(r["date"])
        for t in (r["ticker"], "^KS11"):
            if (t, day) not in cache:
                cache[(t, day)] = forward_return(_closes(t, day), day)
        stock, kospi = cache[(r["ticker"], day)], cache[("^KS11", day)]
        if stock and kospi:
            r.update(exit_date=stock[0].isoformat(), ret5=f"{stock[1]:.6f}",
                     kospi_ret5=f"{kospi[1]:.6f}")
            filled += 1
    daily.write_log(rows)
    print(f"5거래일 수익 {filled}건 채움")


def decisions(rows):
    """(날짜, 종목)마다 다수결 등급 하나. 수익은 같은 값이라 첫 줄 것을 쓴다."""
    by = {}
    for r in rows:
        if r["status"] == "ok":
            by.setdefault((r["date"], r["ticker"]), []).append(r)
    out = []
    for (day, ticker), rs in by.items():
        top, n = Counter(side(r["rating"]) for r in rs).most_common(1)[0]
        out.append(dict(date=day, ticker=ticker, side=top if n * 2 > len(rs) else "hold",
                        ret5=rs[0]["ret5"], kospi_ret5=rs[0]["kospi_ret5"]))
    return out


def consistency(rows):
    """반복 판단의 일치율: 등급이 그대로 같은 비율, 매수·보유·매도 방향이 같은 비율."""
    by = {}
    for r in rows:
        if r["status"] == "ok":
            by.setdefault((r["date"], r["ticker"]), []).append(r["rating"].strip().lower())
    groups = [g for g in by.values() if len(g) >= 2]
    if not groups:
        return None
    exact = [Counter(g).most_common(1)[0][1] / len(g) for g in groups]
    sides = [Counter(map(side, g)).most_common(1)[0][1] / len(g) for g in groups]
    return dict(groups=len(groups), exact=sum(exact) / len(exact), side=sum(sides) / len(sides),
                unanimous=sum(e == 1 for e in exact) / len(exact))


def completion(rows):
    """실행한 날(기록이 있는 날)의 계획 대비 완료 건수. 앱이 꺼져 기록이 없는 날은 분모에서 뺀다."""
    days = {r["date"] for r in rows}
    planned = {(d, t, n) for d in days for t, n in plan.jobs(dt.date.fromisoformat(d))}
    ok = {(r["date"], r["ticker"], int(r["rep"])) for r in rows if r["status"] == "ok"}
    return len(planned & ok), len(planned)


def gate2_1(rows):
    week1 = [r for r in rows if plan.phase(dt.date.fromisoformat(r["date"])) == "week1"]
    c, (done, total) = consistency(week1), completion(week1)
    if not c or not total:
        return None
    rate = done / total
    return dict(side=c["side"], done=done, total=total, completion=rate,
                met=c["side"] >= GATE2_1["side"] and rate >= GATE2_1["completion"])


def returns(decs):
    done = [d for d in decs if d["ret5"]]
    if not done:
        return None
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    out = {"n": len(done), "equal_weight": mean([float(d["ret5"]) for d in done]),
           "kospi": mean([float(d["kospi_ret5"]) for d in done])}
    for s in ("buy", "hold", "sell"):
        g = [d for d in done if d["side"] == s]
        excess = [float(d["ret5"]) - float(d["kospi_ret5"]) for d in g]
        hit = [x > 0 if s == "buy" else x < 0 for x in excess] if s != "hold" else []
        out[s] = dict(n=len(g), ret=mean([float(d["ret5"]) for d in g]), excess=mean(excess),
                      hit=mean(hit) if hit else None)
    if out["buy"]["n"] and out["sell"]["n"]:
        out["spread"] = out["buy"]["ret"] - out["sell"]["ret"]
        out["spread_after_cost"] = out["spread"] - 2 * ROUND_TRIP_COST  # 매수·매도 양쪽 거래
    return out


def _pct(x):
    return "-" if x is None else f"{x:+.2%}"


def summary():
    rows = daily.read_log()
    lines = [f"# 2단계 요약 ({dt.date.today()})", ""]
    ok = [r for r in rows if r["status"] == "ok"]
    checked = [r for r in ok if r["pass"] != ""]
    fails = sum(int(r["fail"]) for r in checked)
    judged = fails + sum(int(r["pass"]) for r in checked)
    status = Counter(r["status"] for r in rows)
    lines += ["## 운영", f"- 기록 {len(rows)}건: 성공 {status['ok']}, 오류 {status['error']}, "
              f"하루 한도로 못 함 {status['quota']}, 503 연속으로 못 함 {status['busy']}",
              f"- 보고서 숫자 FAIL {fails} / 대조 {judged}"
              + (f" = {fails / judged:.1%}" if judged else ""), ""]
    c = consistency(rows)
    if c:
        lines += ["## 반복 일치율(같은 날·같은 종목)", f"- 묶음 {c['groups']}개",
                  f"- 등급 일치 {c['exact']:.0%}, 방향(매수·보유·매도) 일치 {c['side']:.0%}, "
                  f"만장일치 {c['unanimous']:.0%}", ""]
    g = gate2_1(rows)
    if g:
        lines += ["## 관문 2-1 (1주차)",
                  f"- 방향 일치 {g['side']:.0%} (기준 {GATE2_1['side']:.0%} 이상)",
                  f"- 계획 대비 완료 {g['done']}/{g['total']} = {g['completion']:.0%} "
                  f"(기준 {GATE2_1['completion']:.0%} 이상, 앱이 꺼진 날 제외)",
                  "- 판정: " + ("기준 충족 (통과 확정은 사용자)" if g["met"] else "기준 미달"), ""]
    r = returns(decisions(rows))
    if r:
        lines += [f"## 5거래일 수익 (판단 {r['n']}건, 왕복 비용 가정 {ROUND_TRIP_COST:.2%})",
                  f"- 기준선: KOSPI {_pct(r['kospi'])}, 균등 보유 {_pct(r['equal_weight'])}"]
        for s, label in (("buy", "매수·비중 확대"), ("hold", "보유"), ("sell", "매도·비중 축소")):
            g = r[s]
            lines.append(f"- {label} {g['n']}건: 평균 {_pct(g['ret'])}, KOSPI 대비 {_pct(g['excess'])}"
                         + (f", 적중 {g['hit']:.0%}" if g["hit"] is not None else ""))
        if "spread" in r:
            lines.append(f"- 매수 - 매도 차이: {_pct(r['spread'])} (비용 반영 {_pct(r['spread_after_cost'])})")
        lines.append("")
    text = "\n".join(lines)
    daily.OUT.mkdir(parents=True, exist_ok=True)
    (daily.OUT / "summary.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    {"fill": fill, "summary": summary}[sys.argv[1]]()
