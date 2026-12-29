"""관문 표본 추출: 비율 배분, 재현성, 종목·종류 분산."""
from collections import Counter

from kdisclose import sample


def test_allocate_largest_remainder():
    # 2026-12-29 수집 결과의 묶음 크기
    sizes = {"B001": 79, "잠정실적": 106, "I002": 34, "I001": 37}
    assert sample.allocate(sizes, 20) == {"B001": 6, "잠정실적": 8, "I002": 3, "I001": 3}
    assert sum(sample.allocate({"B001": 1, "I001": 1, "I002": 1}, 2).values()) == 2


def test_group():
    assert sample.group("I002", "잠정실적") == "잠정실적"
    assert sample.group("I001", "잠정실적") == "잠정실적"
    assert sample.group("I002", "결산실적공시예고") == "I002"
    assert sample.group("B001", "유상증자") == "B001"


def rows():
    out = []
    for i in range(60):
        g = sample.GROUPS[i % 4]
        out.append({"rcept_no": f"2026{i:010d}", "stock_code": f"{i % 6:06d}",
                    "kind": f"{g}-{i % 3}", "group": g})
    return out


def test_draw_is_reproducible_and_spread():
    a = sample.draw(rows(), 8, seed=1)
    assert [r["rcept_no"] for r in a] == [r["rcept_no"] for r in sample.draw(rows(), 8, seed=1)]
    assert [r["rcept_no"] for r in a] != [r["rcept_no"] for r in sample.draw(rows(), 8, seed=2)]
    assert Counter(r["group"] for r in a) == {g: 2 for g in sample.GROUPS}
    stocks = Counter(r["stock_code"] for r in a)
    assert len(stocks) == 6 and max(stocks.values()) == 2   # 6종목 모두 들어가고 쏠리지 않음
    for g in sample.GROUPS:                                  # 묶음 안에서 종류가 겹치지 않음
        kinds = [r["kind"] for r in a if r["group"] == g]
        assert len(set(kinds)) == len(kinds)


def test_draw_ignores_input_order():
    rs = rows()
    assert [r["rcept_no"] for r in sample.draw(rs, 8, 1)] == \
        [r["rcept_no"] for r in sample.draw(list(reversed(rs)), 8, 1)]
