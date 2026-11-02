# kr-llm-trader

국내 주식 LLM 자동매매 에이전트 기획서의 **로드맵 1단계(한국 데이터 층) 검증 코드**입니다.
주문 실행은 포함하지 않습니다. 투자 조언이 아니라 개발·검증용 도구입니다.
기획서와 진행 상황은 `docs/plan.md`, `docs/progress.md`(Claude Doc 원본의 읽기 전용 사본)에 있습니다.

## 구성
- `gate1/`: 검증 도구 전체
  - `dart.py`: OpenDART 재무제표로 기준값 생성(TTM, 재작성 값, 업종코드). 계정 후보 값이 갈리면 `PickError`
  - `baseline.py`: Yahoo·SEC 기준값, DART 값 병합, `data/baselines/<티커>.json` 저장
  - `claims.py`: 보고서 마크다운에서 금액 주장(지표·기간·값) 추출
  - `compare.py`: 주장과 기준값 대조(PASS / FAIL / NO_BASELINE)
  - `rules.py`: 교차 검증 규칙(FCF ≤ CFO, Yahoo·DART CFO 교차 확인, forward P/E 내재 순이익, 금융업은 N/A)
  - `inject.py`: 오류 주입으로 검출률 측정
- `scripts/run_check.py`: 여러 종목의 TTM 지표와 규칙 결과 표(`out/`에 저장)
- `scripts/inspect_rows.py`: 지표가 어느 DART 행에 매칭됐는지 확인(`PickError` 디버깅)
- `colab/run_sample.py`: TradingAgents로 판정용 보고서 생성 (Gemini 무료 티어 기준, 하루 한도에 걸리면 남은 종목을 출력하고 종료)
- `data/`: 기준값(`baselines/`)과 보고서 표본. DART 원본 캐시(`data/dart/`)는 커밋하지 않습니다

## 설치
```
pip install -r requirements.txt
```
TradingAgents는 보고서를 만들 때만 필요하며 커밋 해시로 고정돼 있습니다. 가상환경(`.ta/`, 커밋 제외)을 따로 두는 것을 권합니다.
관문 판정과 같은 조건으로 재현하려면 모든 패키지 버전을 고정한 `requirements-lock.txt`로 설치합니다.

## 사용
```
python -m gate1.run fetch 005930.KS ...        # 기준값 생성·저장 (data/baselines)
python -m gate1.run batch data/holdout4/kr_sample   # 폴더 안 보고서 일괄 대조
python -m gate1.run inject data/kr_sample      # 오류 주입 검출률
python -m gate1.run check <보고서.md> <티커>     # 보고서 1건 대조
python -m gate1.run rules 005930.KS ...        # 교차 검증 규칙
python scripts/run_check.py                     # 기본 5종목 표
```

## 키 관리
키는 파일에 쓰지 않고 환경 변수로만 읽습니다: `DART_API_KEY`(기준값), `GOOGLE_API_KEY`(보고서 생성), `SEC_USER_AGENT`(선택, 미국 종목).
`.cache/`, `out/`, `.env`는 `.gitignore`에 있습니다.

```
$env:DART_API_KEY = "여기에 키"      # PowerShell, 이 창에서만 유효. 채팅이나 파일에 붙이지 마세요
```

## 테스트 (네트워크·키 불필요)
```
python -m pytest -q
```

## 상태
관문 1 통과(2026-11-02, 사용자 확정). 자세한 판정 이력과 다음 할 일은 `docs/progress.md`를 보세요.
규칙 임계값과 대조 허용 오차는 관문 1 표본에 맞춘 **임시값**입니다.
