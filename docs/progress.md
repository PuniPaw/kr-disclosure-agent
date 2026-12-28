# 진행 상황

이 파일이 진행 기록의 원본이다. 새 세션이나 다른 PC에서는 `docs/plan.md`와 이 파일부터 읽는다. 마지막 갱신: 2026-12-28.

## 1. 현재 상태

- 단계: 관문 0(공시 20건 검증) 준비. 기간 2026-12-28 ~ 2027-01-03.
- 2026-12-28: 자동매매 프로젝트에서 공시 분석 에이전트로 방향을 바꿨다(ADR `0001`). 기획서를 새로 쓰고, `gate1/`을 `kdisclose/`로 옮기고, 자동매매 코드를 지웠다. 브랜치 `pivot-disclosure`.
- 보관: 태그 `archive/trading-v1`(커밋 `543b0fb`)은 이 세션에서 push하지 못했다. 노트북에서 `git push origin archive/trading-v1`로 올린다.

## 2. 판정 이력 (최신순)

| 날짜 | 관문 | 표본 | 코드 | 측정 결과 | 판정 |
| --- | --- | --- | --- | --- | --- |
| (아직 없음) | | | | | |

이전 프로젝트의 판정 이력(관문 1, 2단계)은 태그 `archive/trading-v1`의 `docs/progress.md`에 있다.

## 3. 표본 사용 현황

| 표본 | 용도 | 상태 |
| --- | --- | --- |
| 관문 0 공시 20건 | 관문 0 판정 | 아직 뽑지 않음 |

판정에 쓴 표본으로 코드나 프롬프트를 고치면 그 표본은 튜닝 표본이 되고, 다음 판정에는 새 표본이 필요하다.

## 4. 다음 할 일

1. `pivot-disclosure` PR 검토와 main 병합.
2. 노트북에서 환경 확인: `ollama list`, `ollama ps`, OS, Python·Node 버전. 결과를 이 파일에 적는다.
3. DART 공시 목록 조회(`list.json`)와 원문 조회를 `kdisclose/dart.py`에 추가하고, 하루 호출 한도를 확인한다.
4. `kdisclose/collect`, `kdisclose/store`: 관심 종목 15개의 주요 공시를 2026-01-01부터 수집.
5. 관문 0 표본 20건을 뽑아 목록을 커밋하고, 정답표 초안을 쓴다(사용자가 원문과 대조해 확정).
6. `kdisclose/analyze`와 근거 인용 확인 구현, 20건 분석, 측정.

## 5. 재현에 필요한 것

- 저장소: PuniPaw/TradingAgent(private).
- 환경 변수(값은 어디에도 적지 않음): `DART_API_KEY`. 유료 API를 쓰면 그 키도 환경 변수로만 둔다.
- 분석 모델: 노트북의 Ollama 또는 llama-server. 정확한 모델 태그는 2번에서 확인한다.
- 테스트: `python -m pytest -q`. `tests/test_dart.py`의 실제 응답 테스트 2개는 로컬 DART 캐시(`data/dart/`)가 있어야 통과한다.
