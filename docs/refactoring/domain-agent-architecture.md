# 도메인 Agent 구조

요청은 `O365Router`에서 `CALENDAR`, `TODO`, `LISTS`, `NOTIFICATION`, `DOCUMENT`, `GENERAL` 중 하나로 분류한 뒤 해당 전용 Agent로 전달한다. 기존 `O365GraphAgent`와 모든 도구를 합치던 `o365_tools.py`는 제거했다.

## 변경 작업 승인

Calendar, Todo, Notification의 변경 요청은 다음 순서를 따른다.

1. Domain Agent가 조회·검증 도구 또는 `prepare_*` 도구를 호출한다.
2. Orchestrator가 tool payload에서 허용된 action과 arguments만 구조화 `PendingAction`으로 저장한다.
3. 사용자의 자연어 답변을 `ConfirmationResolver`가 `APPROVE`, `REJECT`, `UNKNOWN`으로 분류한다.
4. `APPROVE`일 때만 pending action을 원자적으로 claim한 뒤 Domain Agent의 실행 도구를 호출한다.
5. claim된 action은 다시 실행할 수 없다. 거절·만료·새 요청은 pending action을 제거한다.

pending action은 `channel + conversation_id`별 프로세스 메모리에 저장한다. 서버 재시작 시 의도적으로 폐기하며 재승인을 요구한다.

## 도메인별 경계

- Calendar: 일정 조회, 충돌 확인, 승인 후 생성
- Todo: 목록·오늘 작업 조회, 번호 선택, 승인 후 생성·완료·삭제
- Lists: 팀 → Lists → List 항목의 대화 문맥 유지
- Notification: 알림 조회, 시간·요일 정규화, 승인 후 생성·비활성화
- Document: Graph Search, 텍스트·HTML·DOCX 본문 분석. PDF 본문 분석은 현재 명시적으로 지원하지 않는다.
- General: 도구 없는 일반 대화

Langfuse는 환경변수로 활성화하며 기본 정책에서는 대화 본문을 수집하지 않는다.
