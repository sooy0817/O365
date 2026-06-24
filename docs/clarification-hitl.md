# Clarification HITL

## 목적

사용자 질문이 모호하지만 추가 정보로 실행 가능해지는 경우, Tool을 추측해서 호출하지 않고 LLM이 실제 Lists 컬럼과 Tool 스키마를 근거로 후속 질문을 생성한다.

## 처리 흐름

| 단계 | 처리 |
|---|---|
| 1 | O365 Router가 도메인을 선택한다. 사업 마감 질문은 SALES로 전달한다. |
| 2 | Sales Query Planner가 실제 Lists 컬럼과 Tool JSON Schema를 확인한다. |
| 3 | 실행 가능하면 `READY`, 추가 정보가 필요하면 `NEEDS_CLARIFICATION`, 기능이 없으면 `UNSUPPORTED`를 반환한다. |
| 4 | `NEEDS_CLARIFICATION`이면 질문과 2~6개의 선택지를 LLM이 생성한다. |
| 5 | Orchestrator가 `PendingClarification`을 대화별로 저장한다. |
| 6 | 사용자가 번호, 선택지 이름 또는 자유 문장으로 답한다. |
| 7 | Clarification Resolver가 답변을 해석하고 원래 질문과 합쳐 Sales Query Planner를 다시 실행한다. |
| 8 | 충분한 정보가 모이면 Tool을 실행한다. 다시 부족하면 다음 clarification을 생성한다. |

## 실행 승인과의 차이

| 종류 | 목적 | 저장 모델 |
|---|---|---|
| Clarification HITL | 조회 의도와 누락 조건 확정 | `PendingClarification` |
| Confirmation HITL | 생성·수정·삭제 실행 승인 | `PendingAction` |

Clarification 완료만으로 쓰기 작업을 실행하지 않는다. 쓰기 작업은 기존 Confirmation HITL을 추가로 통과해야 한다.

## 현재 범위

- 공통 Orchestrator 저장·재개 구조는 도메인 공용이다.
- 동적 Query Planner는 우선 SALES에 적용되어 있다.
- 탭은 선택 버튼과 자유 입력을 지원한다.
- Teams는 번호, 선택지 이름, 자유 입력을 지원한다.
- 상태는 현재 프로세스 메모리에 저장되므로 다중 인스턴스 배포 전에는 Redis 또는 DB 저장소로 교체해야 한다.
