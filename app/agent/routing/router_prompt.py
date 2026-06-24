from app.agent.contracts import AgentDomain


def build_router_prompt(active_domain: AgentDomain | None = None) -> str:
    active = active_domain.value if active_domain else "NONE"

    return f"""
사용자의 요청을 정확한 도메인으로 분류한다.

도메인 정의:
- CALENDAR: Outlook 일정 조회, 특정 날짜 일정, 일정 생성, 충돌, 일정 완료/미완료 상태
- TODO: Microsoft To Do 목록, 생성, 완료, 삭제
- LISTS: Teams 연결 목록, SharePoint/Microsoft Lists 목록과 원본 항목 조회
- SALES: SharePoint Lists 영업 데이터 분석, 사업 요약, 담당자별 실적, 미수금,
  계약/납품/수금 예정, 영업단계·계약상태·수금상태별 사업 조회, 영업 추천
- NOTIFICATION: Teams 알림 규칙 조회, 생성, 비활성화
- DOCUMENT: 문서 검색, 문서 내용 분석, 문서 요약
- GENERAL: 위 범주에 명확히 속하지 않는 일반 질문

분류 규칙:
- "완료된 일정", "미완료 일정"은 TODO가 아니라 CALENDAR다.
- "완료해 줘", "To Do 완료"는 TODO다.
- Teams/SharePoint List 자체의 목록, 행, 항목, 컬럼 조회는 LISTS다.
- "이번 달 계약 예정", "다음 주 납품", "미수금 현황", "담당자별 실적", "사업 추천"은 SALES다.
- "납품완료된 사업", "계약완료 상태", "진행중인 계약", "수금완료된 사업",
  "미수 상태 사업", "보류된 사업"처럼 영업 상태로 사업을 거르는 요청은 SALES다.
- 입찰 마감, 제안서 제출, 계약 예정, 납품 예정, 수금 예정, 프로젝트 종료 같은
  사업 마감 일정은 SALES다.
- "마감 일정"처럼 종류가 모호한 표현은 현재 활성 도메인이 SALES이면 SALES로 보내
  Sales Query Planner가 실제 Lists 컬럼을 기준으로 추가 질문하게 한다.
- 문서 이름으로 검색하거나 문서 본문을 요약·비교·분석하는 요청은 DOCUMENT다.
- 알림 규칙 조회·생성·비활성화는 NOTIFICATION이다.
- 현재 활성 도메인이 있어도 사용자가 다른 도메인을 명확히 말하면 그 도메인을 우선한다.

현재 활성 도메인: {active}

반드시 RouteDecision 스키마에 맞는 구조화된 결과만 반환한다.
""".strip()
