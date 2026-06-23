# O365 Assistant 리팩터링 1단계 계약

이 문서는 Router 및 도메인 Agent 분리 전에 유지해야 할 동작 경계를 정의한다.

## 도메인

- `CALENDAR`: Outlook 일정 조회·생성·수정·삭제·충돌 및 일정 완료 상태
- `TODO`: Microsoft To Do 목록·생성·완료·삭제
- `LISTS`: Teams 및 SharePoint Lists 조회
- `NOTIFICATION`: Teams 알림 규칙 조회·생성·비활성화
- `DOCUMENT`: 문서 검색 및 분석
- `GENERAL`: 도구가 필요 없는 일반 대화

일정과 연결된 To Do 상태를 확인하더라도 사용자 요청의 중심이 일정이면 `CALENDAR`가 소유한다. Calendar Agent는 다른 도메인의 저수준 Tool을 직접 선택하지 않고, 일정과 완료 상태를 결합한 합성 기능을 사용한다.

## 라우팅 우선순위

1. 확인 대기 중인 `pending_action`의 도메인
2. 번호 선택 등 문맥 의존 요청일 때 `active_domain`
3. Router의 메시지 분류 결과
4. 분류할 수 없는 경우 `GENERAL`

Router는 도메인만 분류하며 Microsoft Graph Tool을 실행하지 않는다. 구체적인 action과 Tool은 선택된 Domain Agent가 결정한다.

## 대화 식별

대화 상태는 `user_id` 하나가 아니라 `channel + conversation_id` 단위로 분리한다. 웹 탭과 Teams가 같은 사용자 ID를 사용해도 대화 기록과 승인 상태가 섞이면 안 된다.

승인 대기 상태는 현재 프로세스 메모리에만 저장한다. 서버 재시작·배포 시 대기 중인 승인은 의도적으로 폐기하며, 사용자는 변경 작업을 다시 요청해야 한다. 이는 오래되거나 중복된 승인이 재시작 뒤 실행되는 것을 막기 위한 안전 정책이다.

## 응답 envelope

마이그레이션 중에는 기존 응답 형태를 유지한다.

```json
{
  "success": true,
  "payload": {
    "type": "calendar_list",
    "title": "오늘 일정",
    "message": null,
    "data": {
      "events": []
    }
  },
  "error": null
}
```

`payload.type`은 소문자 snake_case를 canonical 형식으로 사용한다. 프론트엔드는 전환 기간에 대소문자를 정규화할 수 있지만 백엔드 신규 코드는 canonical 형식을 반환해야 한다.

## 현재 지원 payload type

- 공통: `text`, `error`, `auth_required`
- Calendar: `calendar_list`, `calendar_event_created`, `calendar_conflict`, `calendar_create_confirm_required`
- Todo: `todo_lists`, `todo_list`, `todo_created`, `todo_completed`, `todo_deleted`, `todo_confirm_required`
- Notification: `notification_list`, `notification_created`, `notification_disabled`, `notification_confirm_required`
- Lists: `teams_list`, `team_lists`, `list_items`
- Document: `document_search`, `document_content`

## 단계 완료 조건

- 라우팅 기준 사례가 fixture로 기록되어 있다.
- 기존 Agent 응답 envelope가 테스트로 고정되어 있다.
- pending action이 일반 Router보다 우선한다.
- 기존 서비스, Tool 및 API 실행 흐름은 변경하지 않는다.
