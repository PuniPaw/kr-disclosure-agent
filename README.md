# kr-llm-trader

국내 주식 LLM 자동매매 에이전트 기획서의 **로드맵 1단계(한국 데이터 층) 검증 코드**입니다.
주문 실행은 포함하지 않습니다. 관문 1을 통과하기 전에는 다음 단계 코드를 만들지 않습니다.
투자 조언이 아니라 개발·검증용 도구입니다.

## 하는 일
- `src/krtrader/dart.py`: OpenDART 호출 (표준 라이브러리만 사용)
- `src/krtrader/metrics.py`: 재무제표 행에서 매출·영업이익·지배주주 순이익·영업현금흐름·CapEx를 고르고 TTM, 최근 분기 연환산을 계산
- `src/krtrader/validate.py`: 규칙 검증 (forward P/E 공시 범위 확인, CFO 교차 확인, FCF ≤ CFO, 금융업은 N/A)
- `src/krtrader/report_check.py`: LLM 보고서의 "N조 M억 원" 금액을 기준값과 대조 (FCF 331조 같은 단위 오류 탐지)
- `scripts/run_check.py`: 여러 종목 표 / `scripts/check_report.py`: 보고서 대조
- `gate1/`: 관문 1 검증 도구. 보고서 금액을 추출해 DART·Yahoo 기준값과 대조하고, 오류 주입으로 검출률을 잰다 (`src/krtrader`와 아직 통합 전)
- `colab/run_sample.py`: TradingAgents로 판정용 보고서 생성 (Gemini 무료 티어 기준, 하루 한도에 걸리면 남은 종목을 출력하고 종료)
- `data/`: 기준값(`baselines/`)과 보고서 표본. DART 원본 캐시(`data/dart/`)는 커밋하지 않습니다

## 관문 1 검증 (`gate1`)
```
python -m gate1.run fetch 005930.KS ...        # 기준값 생성·저장 (data/baselines)
python -m gate1.run batch data/holdout          # 폴더 안 보고서 일괄 대조
python -m gate1.run inject data/kr_sample       # 오류 주입 검출률
python -m gate1.run check <보고서.md> <티커>     # 보고서 1건 대조
```
보고서 생성에 쓰는 TradingAgents는 `requirements.txt`에 커밋 해시로 고정돼 있습니다.

## 키 관리
DART 키는 파일에 쓰지 않습니다. 환경 변수 `DART_API_KEY` 또는 Colab 보안 비밀로만 읽습니다.
`.cache/`, `out/`, `.env`는 `.gitignore`에 있습니다.

## 오프라인 테스트 (네트워크·키 불필요)
```
python -m pytest -q
```

## 로컬 PC (Windows PowerShell)
```
$env:DART_API_KEY = "여기에 키"      # 이 창에서만 유효. 채팅이나 파일에 붙이지 마세요
python scripts\run_check.py
python scripts\check_report.py tests\fixtures\samsung_20261027_report.md --stock 005930 --save-refs
```
`--yahoo`는 yfinance(pandas 필요)가 있어야 합니다. 이 PC는 pandas DLL이 차단되어 있어 Colab에서 실행하세요.

## Colab
폴더를 zip으로 묶어 업로드한 뒤:
```python
from google.colab import files, userdata
import os, zipfile
up = files.upload()                      # kr-llm-trader.zip
zipfile.ZipFile(next(iter(up))).extractall(".")
os.chdir("kr-llm-trader")
os.environ["DART_API_KEY"] = userdata.get("DART_API_KEY")
!python scripts/run_check.py --yahoo
```
코드를 고칠 때마다 zip을 다시 올려야 합니다. 번거로우면 GitHub 레포로 옮기는 편이 낫습니다.

## 상태 (2026-10-28)
- 관문 1: 조건부 근접, 미통과 (기획서 참고)
- 임계값(`validate.py`의 `FORWARD_WARN_RATIO` 등)과 보고서 대조 허용 오차(`report_check.py`의 `TOL`)는 삼성전자 등 5종목·보고서 1건에 맞춘 **임시값**입니다.
- `metrics.py`의 계정 ID·이름 패턴은 삼성전자·SK하이닉스 등 일부만 실제 응답으로 확인했습니다. 새 종목에서 `PickError`가 나오면 그 메시지의 행 목록을 보고 `METRICS`를 고치세요.
- 매출·영업이익·CapEx 계정 ID는 **확인 필요**입니다.
