"""관문 1 표본 확대: 4종목 TradingAgents 보고서를 기존 실행과 같은 설정으로 만든다.

Colab 사용법
  1. 왼쪽 열쇠 아이콘(보안 비밀)에 GOOGLE_API_KEY 를 등록하고 노트북 액세스를 켠다.
  2. 셀 1:  !pip install -q "git+https://github.com/TauricResearch/TradingAgents.git@f802271fb3fed3b778c7cb73fee365f20533770c"  (requirements.txt 와 같은 커밋)
  3. 셀 2:  이 파일 내용을 붙여 넣고 실행 (또는 업로드 후 %run run_sample.py)
  4. 끝나면 kr_sample.zip 이 내려받아진다. 그 파일을 Downloads 에 두면 검증을 돌린다.

설정은 2026-10-27 삼성전자 실행(보고서 머리말)과 같다:
  TradingAgents 0.7.0, google, deep gemini-3.8-flash, quick gemini-3.5-flash-lite,
  분석가 market·news·fundamentals, 토론 1라운드, 리스크 토론 1라운드.
"""
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

# SK하이닉스, 현대차, KB금융, NAVER. 명령행 인자로 일부만 다시 돌릴 수 있다(Colab 셀에서는 무시)
TICKERS = [a for a in sys.argv[1:] if a.endswith((".KS", ".KQ"))] or [
    "000660.KS", "005380.KS", "105560.KS", "035420.KS"]
# 실행 당일이어야 한다. v0.7.0 은 과거 날짜 실행에서 미국 외 종목 재무제표(Yahoo 실시간 값)를
# 사후 편향 방지로 막아, 펀더멘털 보고서에 숫자가 빠진다(dataflows/date_window.is_historical).
TRADE_DATE = time.strftime("%Y-%m-%d")
PAUSE_SEC = 60  # 무료 티어 분당 한도 여유

try:
    from google.colab import userdata
    os.environ.setdefault("GOOGLE_API_KEY", userdata.get("GOOGLE_API_KEY"))
except ImportError:
    pass  # Colab 밖에서는 환경 변수 GOOGLE_API_KEY 를 직접 설정

from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.graph.trading_graph import TradingAgentsGraph

config = DEFAULT_CONFIG.copy()
config.update(llm_provider="google", deep_think_llm="gemini-3.8-flash",
              quick_think_llm="gemini-3.5-flash-lite", max_debate_rounds=1,
              max_risk_discuss_rounds=1, output_language="Korean",
              # 클라이언트 재시도는 한도 종류를 구분하지 않아, 하루 한도에서 오래 멈춘다.
              # 짧게 두고 분당 한도는 아래 루프에서 기다렸다가 다시 돌린다.
              llm_max_retries=3)
MINUTE_RETRIES = 2

out = Path("kr_sample")
out.mkdir(exist_ok=True)
for i, ticker in enumerate(TICKERS):
    if i:
        time.sleep(PAUSE_SEC)
    for attempt in range(MINUTE_RETRIES + 1):
        try:
            ta = TradingAgentsGraph(selected_analysts=("market", "news", "fundamentals"),
                                    config=config)
            state, rating = ta.propagate(ticker, TRADE_DATE)
            path = ta.save_reports(state, ticker,
                                   out / f"{ticker}_{time.strftime('%Y%m%d_%H%M%S')}")
            print(f"OK   {ticker} {rating} -> {path}")
            break
        except Exception as e:
            if "PerDay" in str(e):  # 하루 한도: 기다려도 오늘은 안 되므로 바로 끝낸다
                print(f"QUOTA_DAY {ticker} 하루 한도 초과. 남은 종목: {' '.join(TICKERS[i:])}")
                print("한도가 풀린 뒤 위 종목만 인자로 다시 실행하세요.")
                raise SystemExit(2)
            if "RESOURCE_EXHAUSTED" in str(e) and attempt < MINUTE_RETRIES:
                print(f"WAIT {ticker} 분당 한도, 65초 뒤 다시 시도")
                time.sleep(65)
                continue
            print(f"FAIL {ticker}")  # 한 종목이 실패해도 나머지는 계속
            traceback.print_exc()
            break

shutil.make_archive("kr_sample", "zip", out)
try:
    from google.colab import files
    files.download("kr_sample.zip")
except ImportError:
    print("kr_sample.zip 생성")
