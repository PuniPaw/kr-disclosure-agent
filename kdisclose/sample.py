"""관문 표본 추출. 공시 묶음별 건수 비율대로 n건을 나누고, 묶음 안에서는 종목과 공시 종류가
겹치지 않게 고른다. 시드가 같고 DB의 공시 집합이 같으면 같은 표본이 나온다.

사용법: python -m kdisclose.sample [--n 20] [--seed 20261229] [--out docs/gate0/sample.csv]
"""
import argparse
import csv
import random
import sys
from collections import Counter
from pathlib import Path

from . import store

GROUPS = ("B001", "잠정실적", "I002", "I001")  # 공시 묶음(CONTEXT.md)
FIELDS = ("no", "group", "rcept_no", "stock_code", "name", "rcept_dt", "kind", "report_nm", "url")


def group(detail_ty, kind):
    return "잠정실적" if kind == "잠정실적" else detail_ty


def allocate(sizes, n):
    """최대 나머지 방식으로 n건을 묶음 크기 비율대로 나눈다. 동률이면 GROUPS 순서."""
    total = sum(sizes.values())
    exact = {g: n * sizes[g] / total for g in sizes}
    out = {g: int(exact[g]) for g in sizes}
    order = sorted(sizes, key=lambda g: (-(exact[g] - out[g]), GROUPS.index(g)))
    for g in order[: n - sum(out.values())]:
        out[g] += 1
    return out


def draw(rows, n, seed):
    """rows: rcept_no, stock_code, kind, group 를 가진 dict. 뽑힌 행을 묶음 순서대로 돌려준다."""
    rng = random.Random(seed)
    by_group = {g: sorted((r for r in rows if r["group"] == g), key=lambda r: r["rcept_no"])
                for g in GROUPS}
    sizes = {g: len(v) for g, v in by_group.items() if v}
    quota = allocate(sizes, n)
    used_stock, picked = Counter(), []
    for g in GROUPS:
        pool = by_group[g]
        rng.shuffle(pool)
        used_kind = Counter()
        for _ in range(quota.get(g, 0)):
            best = min(range(len(pool)), key=lambda i: (used_stock[pool[i]["stock_code"]],
                                                        used_kind[pool[i]["kind"]], i))
            r = pool.pop(best)
            used_stock[r["stock_code"]] += 1
            used_kind[r["kind"]] += 1
            picked.append(r)
    return picked


def candidates(db):
    """원문을 받은(done) 주요 공시."""
    rows = db.execute("SELECT d.*, s.name FROM disclosures d JOIN stocks s USING(stock_code) "
                      "WHERE d.doc_status = 'done'").fetchall()
    return [dict(r, group=group(r["detail_ty"], r["kind"])) for r in rows]


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kdisclose.sample")
    p.add_argument("--n", type=int, default=20)
    p.add_argument("--seed", type=int, default=20261229)
    p.add_argument("--db", default=store.DB_PATH)
    p.add_argument("--out", default="docs/gate0/sample.csv")
    a = p.parse_args(argv)
    rows = candidates(store.connect(a.db))
    picked = draw(rows, a.n, a.seed)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        for i, r in enumerate(picked, 1):
            w.writerow(dict(r, no=i, url=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={r['rcept_no']}"))
    sizes = Counter(r["group"] for r in rows)
    print(f"후보 {len(rows)}건 {dict(sizes)} → 배분 {allocate(sizes, a.n)}, seed {a.seed}, {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
