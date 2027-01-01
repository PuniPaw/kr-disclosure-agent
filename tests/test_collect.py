"""공시 목록·원문 조회, 공시 종류 규칙, 수집 재실행 수렴 테스트. 네트워크를 쓰지 않는다.
응답 모양은 DART 공식 가이드(공시검색 2019001, 공시서류원본파일 2019003)의 필드를 따른다."""
import io
import sqlite3
import zipfile

import pytest
import requests

from kdisclose import collect, dart, kinds, store


class Resp:
    def __init__(self, data=None, content=b""):
        self._data, self.content = data, content

    def json(self):
        return self._data


def zip_bytes(text="<DOCUMENT>본문</DOCUMENT>"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.xml", text)
    return buf.getvalue()


ERROR_XML = ("<?xml version='1.0' encoding='UTF-8'?><result><status>{}</status>"
             "<message>{}</message></result>").encode()


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "x" * 40)


# ── dart.disclosures / dart.document ──

def test_disclosures_follows_pages():
    pages = {"1": [{"rcept_no": "1"}] * 100, "2": [{"rcept_no": "2"}]}
    seen = []

    def get(url, params, timeout):
        assert url.endswith("/list.json") and params["page_count"] == "100"
        assert params["last_reprt_at"] == "N" and params["pblntf_detail_ty"] == "B001"
        seen.append(params["page_no"])
        return Resp({"status": "000", "total_page": 2, "list": pages[params["page_no"]]})

    assert len(dart.disclosures("c", "20260101", "20261228", "B001", get)) == 101
    assert seen == ["1", "2"]


def test_disclosures_status_codes():
    assert dart.disclosures("c", "a", "b", "B001", lambda *a, **k: Resp(
        {"status": "013", "message": "조회된 데이타가 없습니다."})) == []
    with pytest.raises(dart.RateLimitError):
        dart.disclosures("c", "a", "b", "B001", lambda *a, **k: Resp(
            {"status": "020", "message": "요청 제한을 초과하였습니다."}))
    with pytest.raises(dart.DartError, match="100"):
        dart.disclosures("c", "a", "b", "B001", lambda *a, **k: Resp(
            {"status": "100", "message": "필드의 부적절한 값입니다."}))


def test_document_zip_and_errors():
    z = zip_bytes()
    assert dart.document("1", lambda *a, **k: Resp(content=z)) == z
    with pytest.raises(dart.NoFileError, match="014"):
        dart.document("1", lambda *a, **k: Resp(content=ERROR_XML.replace(b"{}", b"014", 1)))
    with pytest.raises(dart.RateLimitError):
        dart.document("1", lambda *a, **k: Resp(content=ERROR_XML.replace(b"{}", b"020", 1)))
    with pytest.raises(dart.DartError):
        dart.document("1", lambda *a, **k: Resp(content=b"not xml"))


# ── 공시 종류 ──

@pytest.mark.parametrize("name, expected", [
    ("주요사항보고서(유상증자결정)", "유상증자"),
    ("[기재정정]주요사항보고서(자기주식취득결정)", "자기주식취득"),
    ("[기재정정][첨부추가]주요사항보고서 (회사분할결정) ", "회사분할"),
    ("주요사항보고서(소송등의제기)", "소송등의제기"),
    ("연결재무제표기준영업(잠정)실적(공정공시)", "잠정실적"),
    ("영업(잠정)실적(공정공시)", "잠정실적"),
    ("매출액또는손익구조30%(대규모법인은15%)이상변경", "손익구조변경"),
    ("기업설명회(IR)개최(안내공시)", "기업설명회(IR)개최"),
    ("현금ㆍ현물배당결정", "현금ㆍ현물배당"),
])
def test_kind(name, expected):
    assert kinds.kind(name) == expected


def test_major_filter():
    assert collect.is_major("I001", "[기재정정]연결재무제표기준영업(잠정)실적(공정공시)")
    assert collect.is_major("I001", "매출액또는손익구조30%(대규모법인은15%)이상변경")
    assert not collect.is_major("I001", "단일판매ㆍ공급계약체결")
    assert not collect.is_major("I001", "결산실적공시예고(안내공시)")
    assert not collect.is_major("I001", "[기재정정]결산실적공시예고")
    assert collect.is_major("I002", "기업설명회(IR)개최(안내공시)")
    assert collect.is_major("B001", "주요사항보고서(자기주식취득결정)")
    assert collect.is_major("B001", "[기재정정]주요사항보고서(회사합병결정)")
    assert not collect.is_major("B001", "[첨부정정]주요사항보고서(회사합병결정)")
    assert not collect.is_major("B001", "[기재정정][첨부추가]주요사항보고서(유상증자결정)")
    assert not collect.is_major("I002", "[첨부정정]연결재무제표기준영업(잠정)실적(공정공시)")


# ── 수집 ──

LISTS = {
    "B001": [{"rcept_no": "20260115000001", "rcept_dt": "20260115", "flr_nm": "삼성전자",
              "report_nm": "주요사항보고서(자기주식취득결정)", "rm": ""}],
    "I001": [{"rcept_no": "20260130000002", "rcept_dt": "20260130", "flr_nm": "삼성전자",
              "report_nm": "단일판매ㆍ공급계약체결", "rm": "유"},
             {"rcept_no": "20260130000003", "rcept_dt": "20260130", "flr_nm": "삼성전자",
              "report_nm": "매출액또는손익구조30%(대규모법인은15%)이상변경", "rm": "유"}],
    "I002": [{"rcept_no": "20260108000004", "rcept_dt": "20260108", "flr_nm": "삼성전자",
              "report_nm": "연결재무제표기준영업(잠정)실적(공정공시)", "rm": "유"}],
}
WATCH = [("005930", "삼성전자")]


class FakeDart:
    """URL로 나눠 응답한다. fail 에 든 접수번호는 원문 호출이 한 번 실패한다."""

    def __init__(self, fail=(), limit_after=None, missing=()):
        self.calls, self.fail, self.limit_after = [], set(fail), limit_after
        self.missing = set(missing)

    def __call__(self, url, params, timeout):
        name = url.rsplit("/", 1)[1]
        self.calls.append((name, params.get("rcept_no") or params.get("pblntf_detail_ty")))
        if name == "company.json":
            return Resp({"status": "000", "induty_code": "264"})
        if name == "list.json":
            return Resp({"status": "000", "total_page": 1, "list": LISTS[params["pblntf_detail_ty"]]})
        assert name == "document.xml"
        docs = sum(1 for n, _ in self.calls if n == "document.xml")
        if self.limit_after is not None and docs > self.limit_after:
            return Resp(content=ERROR_XML.replace(b"{}", b"020", 1).replace(b"{}", b"limit", 1))
        if params["rcept_no"] in self.missing:
            return Resp(content=ERROR_XML.replace(b"{}", b"014", 1))
        if params["rcept_no"] in self.fail:
            self.fail.discard(params["rcept_no"])
            raise requests.ConnectionError("끊김")
        return Resp(content=zip_bytes(params["rcept_no"]))

    def count(self, name):
        return sum(1 for n, _ in self.calls if n == name)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(dart, "corp_code", lambda code, get: "00126380")
    db = store.connect(tmp_path / "t.db")
    return db, tmp_path


class FakeYahoo:
    """yfinance 대신. 날짜별 (종가, 거래량) 표에서 start~end(둘 다 포함)를 돌려준다."""

    def __init__(self, days=None, fail=()):
        self.days = {"2026-01-02": (100.0, 10), "2026-01-05": (101.0, 11)} if days is None else days
        self.fail, self.calls = set(fail), []

    def __call__(self, code, start, end):
        self.calls.append((code, start, end))
        if code in self.fail:
            raise ValueError("응답 없음")
        return [(d, c, v) for d, (c, v) in sorted(self.days.items()) if start <= d <= end]


def run(db, data_dir, fake, yahoo=None):
    collect.run(db, since="20260101", until="20261228", watchlist=WATCH, data_dir=data_dir,
                get=fake, log=lambda m: None, history=yahoo or FakeYahoo())


def test_collect_stores_major_disclosures_and_documents(env):
    db, data_dir = env
    run(db, data_dir, FakeDart())
    rows = {r["rcept_no"]: r for r in db.execute("SELECT * FROM disclosures")}
    assert set(rows) == {"20260115000001", "20260130000003", "20260108000004"}  # 수주 공시 제외
    assert rows["20260115000001"]["kind"] == "자기주식취득"
    assert rows["20260108000004"]["kind"] == "잠정실적"
    assert all(r["doc_status"] == "done" and len(r["doc_sha256"]) == 64 for r in rows.values())
    path = data_dir / rows["20260115000001"]["doc_path"]
    assert zipfile.ZipFile(path).read("doc.xml") == b"20260115000001"
    s = store.stock(db, "005930")
    assert s["corp_code"] == "00126380" and s["is_financial"] == 0


def test_collect_rerun_skips_finished(env):
    db, data_dir = env
    run(db, data_dir, FakeDart())
    before = [tuple(r) for r in db.execute("SELECT * FROM disclosures ORDER BY rcept_no")]
    again = FakeDart()
    run(db, data_dir, again)
    assert again.count("document.xml") == 0 and again.count("company.json") == 0
    assert [tuple(r) for r in db.execute("SELECT * FROM disclosures ORDER BY rcept_no")] == before


def test_collect_retries_only_failed(env):
    db, data_dir = env
    run(db, data_dir, FakeDart(fail={"20260115000001"}))
    r = db.execute("SELECT * FROM disclosures WHERE rcept_no = '20260115000001'").fetchone()
    assert r["doc_status"] == "failed" and r["doc_attempts"] == 1 and "끊김" in r["doc_error"]
    second = FakeDart()
    run(db, data_dir, second)
    assert [p for n, p in second.calls if n == "document.xml"] == ["20260115000001"]
    r = db.execute("SELECT * FROM disclosures WHERE rcept_no = '20260115000001'").fetchone()
    assert r["doc_status"] == "done" and r["doc_attempts"] == 2 and r["doc_error"] is None


def test_collect_stops_on_rate_limit_and_resumes(env):
    db, data_dir = env
    with pytest.raises(dart.RateLimitError):
        run(db, data_dir, FakeDart(limit_after=1))
    assert store.counts(db) == {"done": 1, "pending": 2}   # 020 뒤로는 호출하지 않는다
    run(db, data_dir, FakeDart())
    assert store.counts(db) == {"done": 3}


def test_list_update_keeps_document_state(env):
    """다시 조회한 목록의 비고(rm)가 바뀌어도 원문 상태는 그대로다."""
    db, data_dir = env
    run(db, data_dir, FakeDart())
    LISTS["B001"][0]["rm"] = "정"
    try:
        run(db, data_dir, FakeDart())
    finally:
        LISTS["B001"][0]["rm"] = ""
    r = db.execute("SELECT * FROM disclosures WHERE rcept_no = '20260115000001'").fetchone()
    assert r["rm"] == "정" and r["doc_status"] == "done" and r["doc_attempts"] == 1


def test_missing_file_is_not_retried(env):
    """DART가 014(파일 없음)로 답한 원문은 missing 으로 두고 다음 실행에 다시 부르지 않는다."""
    db, data_dir = env
    run(db, data_dir, FakeDart(missing={"20260115000001"}))
    r = store.disclosure(db, "20260115000001")
    assert r["doc_status"] == "missing" and "014" in r["doc_error"] and r["doc_attempts"] == 1
    again = FakeDart()
    run(db, data_dir, again)
    assert again.count("document.xml") == 0
    assert store.counts(db) == {"done": 2, "missing": 1}


def test_attachment_only_excluded_and_dropped(env):
    """[첨부정정]은 넣지 않는다. 이미 들어 있던 행은 다음 목록 조회 때 원문 파일과 함께 지운다."""
    db, data_dir = env
    run(db, data_dir, FakeDart())
    path = data_dir / store.disclosure(db, "20260115000001")["doc_path"]
    assert path.exists()
    LISTS["B001"][0]["report_nm"] = "[첨부정정]주요사항보고서(자기주식취득결정)"
    try:
        run(db, data_dir, FakeDart())
    finally:
        LISTS["B001"][0]["report_nm"] = "주요사항보고서(자기주식취득결정)"
    assert store.disclosure(db, "20260115000001") is None and not path.exists()
    assert store.counts(db) == {"done": 2}


# ── 주가 ──

def prices(db):
    return [tuple(r) for r in db.execute("SELECT * FROM prices ORDER BY stock_code, date")]


def test_prices_stored_from_since(env):
    db, data_dir = env
    yahoo = FakeYahoo()
    run(db, data_dir, FakeDart(), yahoo)
    assert yahoo.calls == [("005930", "2026-01-01", "2026-12-28")]
    assert prices(db) == [("005930", "2026-01-02", 100.0, 10), ("005930", "2026-01-05", 101.0, 11)]


def test_prices_rerun_replaces_whole_period(env):
    """다시 돌리면 기간 전체를 다시 받아 바꾼다. 분할로 과거 종가가 고쳐지거나 Yahoo에서 빠진 날도
    DB에 남지 않는다. 같은 응답이면 바뀐 날은 0."""
    db, data_dir = env
    run(db, data_dir, FakeDart())
    split = FakeYahoo({"2026-01-02": (50.0, 20), "2026-01-06": (52.0, 22)})
    collect.sync_stocks(db, WATCH, FakeDart())
    changed, _ = collect.fetch_prices(db, "20260101", "20261228", WATCH, split, lambda m: None)
    assert split.calls == [("005930", "2026-01-01", "2026-12-28")]
    assert prices(db) == [("005930", "2026-01-02", 50.0, 20), ("005930", "2026-01-06", 52.0, 22)]
    assert changed == 3   # 01-02 수정, 01-05 삭제, 01-06 추가
    same = FakeYahoo(split.days)
    assert collect.fetch_prices(db, "20260101", "20261228", WATCH, same, lambda m: None) == (0, [])


def test_prices_outside_period_are_kept(env):
    db, data_dir = env
    run(db, data_dir, FakeDart())
    collect.fetch_prices(db, "20260105", "20261228", WATCH,
                         FakeYahoo({"2026-01-05": (99.0, 9)}), lambda m: None)
    assert prices(db) == [("005930", "2026-01-02", 100.0, 10), ("005930", "2026-01-05", 99.0, 9)]


def test_prices_nan_days_skipped(env):
    """yfinance가 종가·거래량 NaN 인 날을 주면 그날만 빼고 넣는다(SQLite는 NaN을 NULL로 저장해
    NOT NULL에 걸린다)."""
    db, data_dir = env
    nan = float("nan")
    logs = []
    collect.sync_stocks(db, WATCH, FakeDart())
    yahoo = FakeYahoo({"2026-01-02": (100.0, 10), "2026-01-05": (nan, 0), "2026-01-06": (101.0, nan)})
    assert collect.fetch_prices(db, "20260101", "20261228", WATCH, yahoo, logs.append) == (1, [])
    assert prices(db) == [("005930", "2026-01-02", 100.0, 10)]
    assert "빈 2일" in logs[0]


def test_prices_empty_response_keeps_stored(env):
    """빈 응답은 실패로 본다. 저장된 주가를 지우지 않는다."""
    db, data_dir = env
    run(db, data_dir, FakeDart())
    before = prices(db)
    changed, failed = collect.fetch_prices(db, "20260101", "20261228", WATCH,
                                           FakeYahoo({}), lambda m: None)
    assert (changed, failed) == (0, ["005930"]) and prices(db) == before


def test_prices_store_error_fails_only_that_stock(env, monkeypatch):
    db, data_dir = env
    watch = [("005930", "삼성전자"), ("000660", "SK하이닉스")]
    collect.sync_stocks(db, watch, FakeDart())
    real = store.replace_prices

    def boom(db_, code, *a):
        if code == "005930":
            raise sqlite3.IntegrityError("NOT NULL constraint failed")
        return real(db_, code, *a)
    monkeypatch.setattr(store, "replace_prices", boom)
    changed, failed = collect.fetch_prices(db, "20260101", "20261228", watch, FakeYahoo(),
                                           lambda m: None)
    assert failed == ["005930"] and {r[0] for r in prices(db)} == {"000660"}


def test_cli_rejects_reversed_period(capsys):
    from kdisclose.collect.__main__ import main
    assert main(["--since", "2026-12-31", "--until", "2026-01-01"]) == 1
    assert "거꾸로" in capsys.readouterr().err


def test_summary_counts_per_stock(env):
    db, data_dir = env
    run(db, data_dir, FakeDart())
    [row] = store.summary(db)
    assert row["kinds"] == {"손익구조변경": 1, "자기주식취득": 1, "잠정실적": 1}
    assert row["docs"] == {"done": 3}
    assert (row["price_first"], row["price_last"], row["price_days"]) == ("2026-01-02", "2026-01-05", 2)
    assert "005930 삼성전자 | 3 |" in collect.format_summary(db)
