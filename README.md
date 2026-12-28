# kdisclose: 국내 주식 공시 분석 에이전트

> **English summary.** An agent that collects Korean DART corporate disclosures and stock prices, pre-analyzes each disclosure with a local LLM (summary, risk factors with verbatim source quotes, neutral financial-impact tags), and answers questions with citations through an MCP server. The LLM never writes numbers: financial figures come from the DART API and quotes are checked against the source text in code. No trading, no buy/sell recommendations. Portfolio project, in progress.

DART 공시와 주가를 조회·분석하고, 출처와 함께 답하는 에이전트입니다. 투자 조언이 아니며, 주문이나 매수·매도 추천 기능은 없습니다.

- 기획서: `docs/plan.md`
- 진행 상황: `docs/progress.md`
- 용어: `CONTEXT.md`
- 결정 기록: `docs/adr/`

## 구성
- `kdisclose/dart.py`: OpenDART 재무제표 클라이언트(TTM, 재작성 값, 업종코드). 계정 후보 값이 갈리면 `PickError`
- `kdisclose/verify/`: 텍스트의 금액 주장(지표·기간·값)을 뽑아 DART·Yahoo 기준값과 대조
  - `python -m kdisclose.verify.run fetch 005930.KS`: 기준값 생성(`data/baselines/`)
  - `python -m kdisclose.verify.run check <파일.md> <티커>`: 한 건 대조
- `scripts/inspect_rows.py`: 지표가 어느 DART 행에 매칭됐는지 확인(`PickError` 디버깅)
- 수집(`collect`), 분석(`analyze`), 저장(`store`), MCP 서버(`mcp`), 화면(`web/`)은 기획서 일정에 따라 추가합니다.

## 설치
```
pip install -r requirements.txt
```

## 키 관리
키는 파일에 쓰지 않고 환경 변수로만 읽습니다: `DART_API_KEY`.

```
$env:DART_API_KEY = "여기에 키"      # PowerShell, 이 창에서만 유효. 채팅이나 파일에 붙이지 마세요
```

## 테스트
```
python -m pytest -q
```
`tests/test_dart.py`의 실제 응답 테스트 2개는 로컬 DART 캐시(`data/dart/`)가 있어야 통과합니다.

## 이력
이 저장소는 LLM 자동매매 에이전트로 시작했고, 2026-12-28 공시 분석 에이전트로 방향을 바꿨습니다(ADR `0001`). 이전 코드는 태그 `archive/trading-v1`, 2단계 기록은 `stage2-data` 브랜치에 있습니다.
