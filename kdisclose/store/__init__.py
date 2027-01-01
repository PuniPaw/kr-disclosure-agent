"""SQLite 저장소. DB 파일은 data/ 아래에 두고 커밋하지 않는다.

관문 0 수집 단계의 표: 관심 종목(stocks), 공시(disclosures), 주가(prices). 분석 작업·분석 결과·
채택본 표는 analyze 를 만들 때 추가한다(S04). 원문 ZIP은 파일로 두고 DB에는 위치(data/ 기준 상대 경로)와
SHA-256만 둔다.
"""
import sqlite3
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent.parent / "data"
DB_PATH = DATA / "kdisclose.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS stocks (
    stock_code   TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    corp_code    TEXT NOT NULL,
    induty_code  TEXT,
    is_financial INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS disclosures (
    rcept_no     TEXT PRIMARY KEY,
    stock_code   TEXT NOT NULL REFERENCES stocks(stock_code),
    rcept_dt     TEXT NOT NULL,              -- YYYYMMDD
    report_nm    TEXT NOT NULL,
    kind         TEXT NOT NULL,              -- 공시 종류(kdisclose.kinds)
    detail_ty    TEXT NOT NULL,              -- DART pblntf_detail_ty (B001, I001, I002)
    flr_nm       TEXT,
    rm           TEXT,
    doc_status   TEXT NOT NULL DEFAULT 'pending'
                 CHECK (doc_status IN ('pending', 'done', 'failed', 'missing')),
    doc_attempts INTEGER NOT NULL DEFAULT 0,
    doc_error    TEXT,
    doc_path     TEXT,
    doc_sha256   TEXT
);
CREATE INDEX IF NOT EXISTS disclosures_stock_dt ON disclosures(stock_code, rcept_dt);
CREATE TABLE IF NOT EXISTS prices (
    stock_code   TEXT NOT NULL REFERENCES stocks(stock_code),
    date         TEXT NOT NULL,              -- YYYY-MM-DD(거래일, 한국 시간)
    close        REAL NOT NULL,              -- 분할 반영·배당 미반영 종가(yfinance auto_adjust=False 의 Close)
    volume       INTEGER NOT NULL,
    PRIMARY KEY (stock_code, date)
);
"""


def connect(path=DB_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def stock(db, stock_code):
    return db.execute("SELECT * FROM stocks WHERE stock_code = ?", (stock_code,)).fetchone()


def put_stock(db, stock_code, name, corp_code, induty_code, is_financial):
    with db:
        db.execute("INSERT OR REPLACE INTO stocks VALUES (?, ?, ?, ?, ?)",
                   (stock_code, name, corp_code, induty_code, int(is_financial)))


def put_disclosure(db, d):
    """목록에서 온 필드만 갱신한다(비고 rm 은 정정·철회 뒤에 바뀐다). 원문 상태는 건드리지 않는다.
    새로 넣었으면 True."""
    with db:
        new = db.execute("SELECT 1 FROM disclosures WHERE rcept_no = ?",
                         (d["rcept_no"],)).fetchone() is None
        db.execute("""
            INSERT INTO disclosures (rcept_no, stock_code, rcept_dt, report_nm, kind, detail_ty,
                                     flr_nm, rm)
            VALUES (:rcept_no, :stock_code, :rcept_dt, :report_nm, :kind, :detail_ty, :flr_nm, :rm)
            ON CONFLICT(rcept_no) DO UPDATE SET
                report_nm = excluded.report_nm, kind = excluded.kind, rm = excluded.rm,
                flr_nm = excluded.flr_nm""", d)
    return new


def documents_to_fetch(db):
    """원문을 아직 못 받은 공시(pending, failed). 끝난 건(done)과 DART에 원문이 없는 건
    (missing, 014)은 건너뛴다."""
    return db.execute("SELECT rcept_no FROM disclosures WHERE doc_status IN ('pending', 'failed') "
                      "ORDER BY rcept_dt, rcept_no").fetchall()


def disclosure(db, rcept_no):
    return db.execute("SELECT * FROM disclosures WHERE rcept_no = ?", (rcept_no,)).fetchone()


def delete_disclosure(db, rcept_no):
    with db:
        db.execute("DELETE FROM disclosures WHERE rcept_no = ?", (rcept_no,))


def document_done(db, rcept_no, rel_path, sha256):
    with db:
        db.execute("UPDATE disclosures SET doc_status = 'done', doc_attempts = doc_attempts + 1, "
                   "doc_error = NULL, doc_path = ?, doc_sha256 = ? WHERE rcept_no = ?",
                   (rel_path, sha256, rcept_no))


def document_failed(db, rcept_no, error, status="failed"):
    """status: failed(다음 실행에 다시 시도) 또는 missing(DART에 원문 없음, 다시 시도 안 함)."""
    with db:
        db.execute("UPDATE disclosures SET doc_status = ?, doc_attempts = doc_attempts + 1, "
                   "doc_error = ? WHERE rcept_no = ?", (status, str(error)[:500], rcept_no))


def counts(db):
    return dict(db.execute("SELECT doc_status, COUNT(*) FROM disclosures GROUP BY doc_status"))


def replace_prices(db, stock_code, start, end, rows):
    """[start, end](YYYY-MM-DD, 둘 다 포함) 기간의 주가를 rows (날짜, 종가, 거래량)로 통째로 바꾼다.
    기간 밖의 행은 그대로 둔다. 바뀐 날 수(새로 생김·값이 바뀜·없어짐)를 돌려준다."""
    q = "SELECT date, close, volume FROM prices WHERE stock_code = ? AND date BETWEEN ? AND ?"
    with db:
        before = {d: (c, v) for d, c, v in db.execute(q, (stock_code, start, end))}
        db.execute("DELETE FROM prices WHERE stock_code = ? AND date BETWEEN ? AND ?",
                   (stock_code, start, end))
        db.executemany("INSERT INTO prices VALUES (?, ?, ?, ?)",
                       [(stock_code, d, c, v) for d, c, v in rows])
    after = {d: (c, v) for d, c, v in rows}
    return sum(before.get(d) != after.get(d) for d in before.keys() | after.keys())


def summary(db):
    """종목별 행: 종목코드, 이름, 공시 종류별 건수(dict), 원문 상태별 건수(dict), 주가 첫날·마지막 날·일수."""
    out = []
    for st in db.execute("SELECT stock_code, name FROM stocks ORDER BY stock_code"):
        code = st["stock_code"]
        kinds = dict(db.execute("SELECT kind, COUNT(*) FROM disclosures WHERE stock_code = ? "
                                "GROUP BY kind ORDER BY COUNT(*) DESC, kind", (code,)))
        docs = dict(db.execute("SELECT doc_status, COUNT(*) FROM disclosures WHERE stock_code = ? "
                               "GROUP BY doc_status", (code,)))
        first, last, days = db.execute("SELECT MIN(date), MAX(date), COUNT(*) FROM prices "
                                       "WHERE stock_code = ?", (code,)).fetchone()
        out.append({"stock_code": code, "name": st["name"], "kinds": kinds, "docs": docs,
                    "price_first": first, "price_last": last, "price_days": days})
    return out
