"""관심 종목의 주요 공시 목록과 원문을 받아 SQLite 와 data/docs/ 에 저장한다. LLM 은 쓰지 않는다.

여러 번 돌려도 같은 결과로 수렴한다.
- 관심 종목: 고유번호·업종을 이미 받았으면 건너뛴다.
- 공시 목록: 매번 기간 전체를 다시 조회해 upsert 한다(비고 rm 이 정정·철회로 바뀌기 때문).
  종목당 상세유형 3개 × 페이지 수만큼 호출한다.
- 원문: done 은 건너뛰고 pending·failed 만 받는다. DART가 014(파일 없음)로 답하면 missing 으로
  두고 다시 시도하지 않는다.
- 규칙이 바뀌어 주요 공시에서 빠진 공시는 DB 행과 원문 파일을 지운다.
- DART 020(요청 제한 초과)이 나오면 그 자리에서 멈춘다. 다음 날 다시 돌리면 이어서 받는다.

주요 공시(CONTEXT.md)의 1차 범위(기획서 6절):
- B001 주요사항보고서 전체
- I002 거래소 공정공시 전체
- I001 거래소 수시공시 가운데 실적 공시(kinds.is_earnings). 결산실적공시예고는 뺀다
- 셋 모두 [첨부정정]·[첨부추가]는 뺀다(kinds.is_attachment_only)
"""
import hashlib
import time

import requests

from .. import dart, kinds, store

WATCHLIST = [
    ("005930", "삼성전자"), ("000660", "SK하이닉스"), ("005380", "현대차"),
    ("035420", "NAVER"), ("035720", "카카오"), ("105560", "KB금융"), ("032830", "삼성생명"),
    ("373220", "LG에너지솔루션"), ("051910", "LG화학"), ("207940", "삼성바이오로직스"),
    ("005490", "POSCO홀딩스"), ("015760", "한국전력"), ("017670", "SK텔레콤"),
    ("012450", "한화에어로스페이스"), ("028260", "삼성물산"),
]
SINCE = "20260101"
DETAIL_TYPES = ("B001", "I001", "I002")


def is_major(detail_ty, report_nm):
    if kinds.is_attachment_only(report_nm):
        return False
    return detail_ty != "I001" or kinds.is_earnings(report_nm)


def sync_stocks(db, watchlist=WATCHLIST, get=requests.get):
    for code, name in watchlist:
        if store.stock(db, code) is None:
            corp = dart.corp_code(code, get)
            induty = dart.industry(corp, get)
            store.put_stock(db, code, name, corp, induty, dart.is_financial(induty))


def _drop(db, rcept_no, data_dir):
    old = store.disclosure(db, rcept_no)
    if old is None:
        return 0
    if old["doc_path"]:
        (data_dir / old["doc_path"]).unlink(missing_ok=True)
    store.delete_disclosure(db, rcept_no)
    return 1


def sync_lists(db, since, until, watchlist=WATCHLIST, get=requests.get, log=print,
               data_dir=store.DATA):
    """공시 목록을 받아 주요 공시만 넣고, 주요 공시가 아니게 된 건은 지운다. 종목 하나가
    실패해도 나머지는 계속한다. (새로 넣은 건수, 지운 건수, 실패한 종목 목록)을 돌려준다."""
    added, dropped, failed = 0, 0, []
    for code, name in watchlist:
        corp = store.stock(db, code)["corp_code"]
        try:
            for ty in DETAIL_TYPES:
                for row in dart.disclosures(corp, since, until, ty, get):
                    if not is_major(ty, row["report_nm"]):
                        dropped += _drop(db, row["rcept_no"], data_dir)
                        continue
                    added += store.put_disclosure(db, {
                        "rcept_no": row["rcept_no"], "stock_code": code,
                        "rcept_dt": row["rcept_dt"], "report_nm": row["report_nm"].strip(),
                        "kind": kinds.kind(row["report_nm"]), "detail_ty": ty,
                        "flr_nm": row.get("flr_nm"), "rm": row.get("rm")})
        except dart.RateLimitError:
            raise
        except (dart.DartError, requests.RequestException) as e:
            log(f"목록 실패 {code} {name}: {e}")
            failed.append(code)
    return added, dropped, failed


def fetch_documents(db, data_dir=store.DATA, get=requests.get, delay=0.0, log=print):
    """원문 ZIP을 data/docs/<접수번호>.zip 에 저장한다. (받은 건수, 실패 건수)."""
    docs = data_dir / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    done = failed = 0
    for (rcept_no,) in store.documents_to_fetch(db):
        try:
            content = dart.document(rcept_no, get)
        except dart.RateLimitError:
            raise
        except dart.NoFileError as e:
            store.document_failed(db, rcept_no, e, status="missing")
            log(f"원문 없음(다시 시도 안 함) {rcept_no}: {e}")
            failed += 1
            continue
        except (dart.DartError, requests.RequestException) as e:
            store.document_failed(db, rcept_no, e)
            log(f"원문 실패 {rcept_no}: {e}")
            failed += 1
            continue
        path = docs / f"{rcept_no}.zip"
        tmp = path.with_suffix(".part")
        tmp.write_bytes(content)
        tmp.replace(path)
        store.document_done(db, rcept_no, path.relative_to(data_dir).as_posix(),
                            hashlib.sha256(content).hexdigest())
        done += 1
        if done % 50 == 0:
            log(f"원문 {done}건 저장")
        time.sleep(delay)
    return done, failed


def run(db, since=SINCE, until=None, watchlist=WATCHLIST, data_dir=store.DATA,
        get=requests.get, delay=0.0, log=print):
    until = until or time.strftime("%Y%m%d")
    try:
        sync_stocks(db, watchlist, get)
        added, dropped, list_failed = sync_lists(db, since, until, watchlist, get, log, data_dir)
        log(f"목록: 새 공시 {added}건, 범위에서 빠져 지운 공시 {dropped}건, "
            f"실패 종목 {list_failed or '없음'}")
        got, doc_failed = fetch_documents(db, data_dir, get, delay, log)
        log(f"원문: 저장 {got}건, 실패 {doc_failed}건")
    except dart.RateLimitError as e:
        log(f"DART 요청 제한으로 멈춤: {e}. 다시 실행하면 남은 건부터 이어서 받는다")
        raise
    finally:
        log(f"상태: {store.counts(db)}")
