# Sales Domain Question Map

영업 팀이 Teams에서 자주 물을 질문을 기준으로, 어떤 tool과 응답 형태가 필요한지 정리한 문서다.

## 목표

- 사용자의 자연어 질문을 `sales` 도메인의 tool로 연결한다.
- tool은 답변 문장을 직접 만들지 않고 구조화된 데이터를 반환한다.
- AI는 반환값을 요약하고, 필요하면 추천만 제시한다.
- 실제 실행은 사용자 승인 후에만 진행한다.

## 질문 유형별 매핑

| 사용자 질문 예시 | 의도 | 권장 tool | 반환 데이터 | 응답 포인트 |
|---|---|---|---|---|
| 이번 달 계약 예정 건 보여줘 | 계약 예정 목록 조회 | `filter_sales_projects(contract_due_period="this_month")` | 계약 예정 프로젝트 목록 | 건수, 주요 사업명, 담당자, 예정일 |
| 다음 주 납품 건 알려줘 | 납품 예정 목록 조회 | `filter_sales_projects(delivery_due_period="next_week")` | 납품 예정 프로젝트 목록 | 기간 내 납품 예정 사업만 보여주기 |
| 이번 주 수금 예정 건 보여줘 | 수금 예정 목록 조회 | `filter_sales_projects(payment_due_period="this_week")` | 수금 예정 프로젝트 목록 | 수금 예정일 기준 정렬이 유용함 |
| 미수금 연체 건 보여줘 | 연체/미수금 조회 | `filter_sales_projects(payment_overdue=true, unpaid_amount_min=1)` | 연체 미수금 프로젝트 목록 | 미수금 금액과 지연 여부 강조 |
| 김팀장의 이번 달 계약 예정 사업 보여줘 | 복합조건 조회 | `filter_sales_projects(owner_name="김팀장", contract_due_period="this_month")` | 모든 조건을 만족한 사업 목록 | 선택된 조건은 AND로 적용 |
| 예상매출 1억 이상이며 미수인 사업 보여줘 | 금액/상태 복합조건 | `filter_sales_projects(expected_amount_min=100000000, payment_status="미수")` | 모든 조건을 만족한 사업 목록 | 금액 경계값 포함 |
| 이번 달 입찰 마감 사업 보여줘 | 입찰 마감 조회 | `filter_sales_projects(bid_due_period="this_month")` | 입찰 마감 사업 목록 | 입찰 마감일 기준 |
| 3일 이내 제안서 제출 건 보여줘 | 제안서 제출 조회 | `filter_sales_projects(proposal_due_within_days=3)` | 제안서 제출 사업 목록 | 오늘부터 3일 이내 |
| 다음 달 프로젝트 종료 건 보여줘 | 프로젝트 종료 조회 | `filter_sales_projects(project_end_period="next_month")` | 프로젝트 종료 사업 목록 | 프로젝트 종료일 기준 |
| 담당자별 실적 알려줘 | 담당자 대시보드 조회 | `get_owner_dashboard()` | 담당자별 요약 | 예상 매출, 예상 이익, 미수금, 건수 |
| 전체 사업 현황 요약해줘 | 전체 요약 | `get_sales_summary()` | 전체 집계 지표 | 총 사업 수, 매출, 이익, 상태 분포 |
| 사업 단계별 현황 보여줘 | 파이프라인 분포 | `get_sales_pipeline_by_stage()` | 단계별 건수/금액 | 리드, 제안, 협상, 계약완료 등 |
| 위험한 사업 알려줘 | 추천 조회 | `get_sales_recommendations(period="this_month")` | 추천 후보 목록 | 계약/납품/수금 임박, 연체 포함 |
| 특정 사업 자세히 보여줘 | 상세 조회 | `get_sales_project_detail(project_id=...)` | 단일 프로젝트 상세 | project_id로 정확히 찾기 |
| 고객명으로 찾아줘 | 키워드 검색 | `search_sales_projects(keyword=...)` | 검색 결과 목록 | 고객명, 사업명, 담당자, 메모 검색 |

## 질문별 판단 기준

| 질문 패턴 | 해석 우선순위 |
|---|---|
| `이번 달`, `다음 주`, `이번 주`, `오늘` | 기간 필터를 먼저 적용한다 |
| `계약 예정`, `납품 예정`, `수금 예정` | 해당 날짜 필드 기준으로 조회한다 |
| `미수금`, `연체`, `지연` | `payment_due_date`와 `unpaid_amount`를 함께 본다 |
| `담당자별`, `팀별`, `실적` | 담당자 대시보드를 우선 사용한다 |
| `추천`, `위험`, `챙겨야 할 것` | 추천 목록을 먼저 보여준다 |
| `자세히`, `이 건`, `특정 사업` | 상세 조회를 사용한다 |
| `찾아줘`, `검색`, `고객명` | 키워드 검색을 사용한다 |

## 권장 응답 구조

sales tool 결과는 아래 순서로 설명하는 것이 좋다.

1. 핵심 요약
2. 건수 또는 금액
3. 대표 항목 몇 개
4. 필요한 경우 추천 또는 다음 행동

예시:

- `이번 달 계약 예정 12건입니다.`
- `그중 계약 예정일이 3일 이내인 건은 4건입니다.`
- `담당자별로 보면 A가 5건, B가 3건입니다.`

## 확장 예정 항목

향후에는 아래 액션으로 확장할 수 있다.

| 추천 결과 | 다음 액션 |
|---|---|
| 계약 예정 임박 | Planner follow-up task 생성 |
| 납품 임박 | Outlook Calendar 일정 생성 |
| 미수금 연체 | Microsoft To Do 또는 후속 조치 task 생성 |
| 고객 미팅 필요 | Calendar 또는 Planner로 연결 |

## 설계 원칙

- 조회와 실행을 분리한다.
- 추천은 먼저 보여주고, 실행은 승인 후에만 한다.
- tool은 항상 구조화된 JSON을 반환한다.
- 날짜와 금액은 tool 내부에서 정규화한다.
- 에이전트는 설명과 선택만 담당한다.
