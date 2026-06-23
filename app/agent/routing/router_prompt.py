from app.agent.contracts import AgentDomain


def build_router_prompt(active_domain: AgentDomain | None = None) -> str:
    active = active_domain.value if active_domain else "NONE"

    return f"""
사용자의 요청을 정확히 하나의 도메인으로 분류한다.

도메인 정의:

- CALENDAR: Outlook 일정 조회, 특정 날짜 일정, 일정 생성, 충돌, 일정의 완료/미완료 상태
- TODO: Microsoft To Do 목록, 할 일 생성, 완료, 삭제
- LISTS: Teams 팀 목록, SharePoint/Microsoft Lists 목록과 항목 조회
- NOTIFICATION: Teams 알림 규칙 조회, 생성, 비활성화
- DOCUMENT: 문서 검색, 문서 내용 분석 및 요약
- GENERAL: 도구가 필요 없는 일반 대화

중요한 분류 규칙:

- "완료된 일정", "미완료 일정"은 TODO가 아니라 CALENDAR다.
- "완료된 할 일", "To Do 완료"는 TODO다.
- 팀의 목록이나 List 항목을 보여달라는 요청은 LISTS다.
- 목록 안의 문서 내용을 분석해 달라는 요청은 DOCUMENT다.
- Teams/SharePoint List의 행, 항목, 컬럼 조회는 LISTS다.
- 파일 이름으로 문서를 찾거나 문서 본문을 요약·비교·분석하는 요청은 DOCUMENT다.
- "완료된 일정"은 CALENDAR이고 "완료된 할 일" 또는 "완료된 To Do"만 TODO다.
- 짧은 승인 응답이나 번호 선택은 현재 활성 도메인의 후속 요청일 수 있다.
- 현재 활성 도메인이 있더라도 사용자가 새 도메인을 명시하면 새 요청을 우선한다.

현재 활성 도메인: {active}

반드시 RouteDecision 스키마에 맞는 구조화 결과만 반환한다.
""".strip()
