"""OpenDART 호출 (표준 라이브러리만 사용).

API 키는 코드나 파일에 쓰지 않는다. 환경 변수 DART_API_KEY 또는 Colab 보안 비밀에서 읽는다.
"""
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

BASE = "https://opendart.fss.or.kr/api"
NO_DATA = "013"          # 조회된 데이터가 없습니다
_MIN_INTERVAL = 0.2      # 호출 간격(초). 공식 한도는 확인 필요


class DartError(RuntimeError):
    pass


def load_key():
    key = os.environ.get("DART_API_KEY")
    if key:
        return key.strip()
    try:  # Colab 보안 비밀
        from google.colab import userdata  # type: ignore
        return userdata.get("DART_API_KEY").strip()
    except Exception:
        raise DartError("DART_API_KEY 환경 변수(또는 Colab 보안 비밀)가 필요합니다")


def _open(url, timeout=60):
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            time.sleep(1 + attempt)
    raise DartError(f"요청 실패: {last}")


def _json(path, key, **params):
    params["crtfc_key"] = key
    url = f"{BASE}/{path}?{urllib.parse.urlencode(params)}"
    data = json.loads(_open(url).decode("utf-8"))
    time.sleep(_MIN_INTERVAL)
    return data


def corp_code_of(stock_code, key, cache_path=None):
    """종목코드(6자리) -> DART 고유번호(8자리). cache_path가 있으면 corpCode.xml을 한 번만 받는다."""
    table = None
    if cache_path and os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            table = json.load(f)
    if table is None:
        raw = _open(f"{BASE}/corpCode.xml?{urllib.parse.urlencode({'crtfc_key': key})}", timeout=120)
        z = zipfile.ZipFile(io.BytesIO(raw))
        root = ET.fromstring(z.read("CORPCODE.xml"))
        table = {}
        for it in root.iter("list"):
            sc = (it.findtext("stock_code") or "").strip()
            if sc:
                table[sc] = it.findtext("corp_code")
        if cache_path:
            os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(table, f)
    if stock_code not in table:
        raise DartError(f"종목코드 {stock_code}를 corpCode에서 찾지 못했습니다")
    return table[stock_code]


def company_info(corp_code, key):
    d = _json("company.json", key, corp_code=corp_code)
    if d.get("status") != "000":
        raise DartError(f"company.json: {d.get('status')} {d.get('message')}")
    return d


def fetch_fs(key, corp_code, year, reprt, fs_div="CFS"):
    """단일회사 전체 재무제표 행 목록. 데이터가 없으면 None.

    reprt: 11011 사업보고서, 11012 반기, 11013 1분기, 11014 3분기
    """
    d = _json("fnlttSinglAcntAll.json", key, corp_code=corp_code,
              bsns_year=str(year), reprt_code=reprt, fs_div=fs_div)
    st = d.get("status")
    if st == "000":
        return d["list"]
    if st == NO_DATA:
        return None
    raise DartError(f"fnlttSinglAcntAll {year}/{reprt}: {st} {d.get('message')}")
