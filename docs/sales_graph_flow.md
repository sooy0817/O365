# Sales Graph Flow

기준일: 2026-06-24

목적:

- 현재 영업 도메인 Graph가 어떤 순서로 동작하는지 한 문서에서 확인한다.
- 질문 해석, HITL, 필터 정규화, Tool 실행이 어디서 일어나는지 명확히 정리한다.
- 앞으로 node를 추가하거나 수정할 때 기준 설계 문서로 사용한다.

---

## 1. 한눈에 보는 전체 흐름

```mermaid
flowchart TD
    A["사용자 질문"] --> B["sales-ingest-context"]
    B --> C["sales-plan"]
    C --> D["sales-merge-previous-scope"]
    D --> E["sales-check-plan"]

    E -->|clarification 필요| F["clarification_required 응답"]
    E -->|READY| G["sales-select-execution"]

    G --> H["sales-normalize-query-scope"]
    G --> PL1["sales-build-project-lookup-spec"]
    PL1 --> PL2["sales-resolve-project-entity"]
    PL2 --> PL3["sales-check-project-match"]
    PL3 -->|정확/유일 부분 일치| PL4["sales_project_detail"]
    PL3 -->|복수/유사 후보| PL5["사업 후보 HITL"]
    PL5 -->|사용자 선택| PL1
    H --> I["sales-normalize-summary-scope"]
    I --> J["sales-normalize-group-scope"]
    J --> K["sales-build-query-spec"]

    K --> L["sales-execute-query"]
    K --> M["sales-execute-summary"]
    K --> N["sales-execute-group-summary"]
    K --> O["sales-execute-tool / react fallback"]

    L --> P["sales-aggregate-result"]
    M --> P
    N --> P
    O --> P
    PL4 --> P

    P --> Q["sales-build-response-message"]
    Q --> R["sales-finalize-response"]
```

핵심 요약:

- LLM은 먼저 질문의 의도와 필요한 조건을 계획한다.
- Graph node들은 그 계획을 실제 실행 가능한 형태로 정규화한다.
- 실제 SharePoint Lists 조회는 마지막 실행 단계에서 Tool이 담당한다.
- 일반 HITL은 필수 정보가 부족할 때만 `sales-check-plan` 이후 분기된다.
- 사업명 조회는 실제 Lists 사업명 후보를 확인한 뒤 `sales-check-project-match`에서도 HITL이 발생할 수 있다.

---

## 2. 구조의 핵심 철학

현재 구조는 "전용 Tool을 많이 두는 방식"보다 "범용 Query Engine + Graph 정규화 node"에 가깝다.

예를 들어 아래 두 요청은 별도 Tool을 직접 고르는 구조가 아니라, 같은 조회 엔진으로 수렴시킨다.

- `선금 못 받은 사업 보여줘`
- `잔금 못 받은 사업 중 영업1팀만 보여줘`

이때 Graph가 하는 일:

- `선금` -> `installment_type=advance`
- `잔금` -> `installment_type=balance`
- `못 받은`, `미수` -> `uncollected_only=true`
- `영업1팀` -> `department=영업1팀`

그 다음 최종적으로 `query_sales_projects`가 위 조건을 AND로 적용해서 조회한다.

즉:

- 질문 해석은 Graph
- 조건 정규화는 Node
- 실제 조회는 Tool

이 역할 분리가 현재 구조의 핵심이다.

---

## 3. Node별 역할

### 3.1 `sales-ingest-context`

역할:

- 사용자 질문
- thread id
- 사용 가능한 Tool 목록
- available columns
- previous query context

를 Graph 상태에 적재한다.

주요 의미:

- 이후 planner와 normalization node들이 참고할 입력 컨텍스트를 만드는 단계다.
- tracing 시작점 역할도 한다.

입력 예시:

- `3일 내로 입찰 마감인 사업 알려줘`

출력 상태 예시:

- `user_message`
- `planning_context.available_columns`
- `planning_context.previous_query_context`

---

### 3.2 `sales-plan`

역할:

- LLM이 질문의 intent를 해석한다.
- 어떤 Tool 계열로 가야 하는지 결정한다.
- 필요한 arguments를 초안 형태로 만든다.
- clarification이 필요한지 함께 판단한다.

대표 판단 항목:

- 목록 조회인지
- 요약인지
- group summary인지
- detail인지
- recommendation인지

대표 출력 예시:

```json
{
  "status": "READY",
  "tool_name": "query_sales_projects",
  "intent": "project_list",
  "response_mode": "list",
  "arguments": {
    "date_field": "bid_due_date",
    "within_days": 3
  }
}
```

주의:

- 이 단계의 결과는 아직 "초안"이다.
- 이후 normalize node들이 이 값을 보정하거나 확정한다.

---

### 3.3 `sales-merge-previous-scope`

역할:

- follow-up 질문일 경우 이전 조건과 현재 조건을 병합한다.
- 병합 방식은 AND 결합이다.

예시:

1. 이전 질문: `영업1팀 사업 보여줘`
2. 후속 질문: `이번 달만`

병합 결과:

```json
{
  "department": "영업1팀",
  "period": "this_month"
}
```

이 node가 필요한 이유:

- 사용자가 대화를 이어가면서 조건을 점진적으로 추가할 수 있게 하기 위해서다.
- 매번 처음부터 전체 질문을 다시 쓰지 않아도 된다.

현재 한계:

- 메모리 기반 컨텍스트이므로 서버 재시작 시 초기화된다.

---

### 3.4 `sales-check-plan`

역할:

- planner 결과가 그대로 실행 가능한지 검사한다.
- 부족한 정보가 있으면 HITL로 분기한다.

분기 기준 예시:

- `마감 일정 알려줘`
  - 어떤 마감인지 불명확
  - 입찰 / 제안서 제출 / 계약 예정 / 프로젝트 종료 중 추가 확인 필요

- `완료된 사업 보여줘`
  - `완료`가 사업단계인지 계약상태인지 모호하면 추가 확인 필요

바로 통과하는 경우:

- `전체 영업 현황 요약해줘`
- `이번 주 제안서 제출 예정 사업 보여줘`
- `계약상태가 진행중이고 사업금액 1억 이상인 사업 보여줘`

---

### 3.5 `sales-select-execution`

역할:

- planner가 선택한 tool_name을 기반으로 실제 실행 경로를 결정한다.

대표 실행 모드:

- `direct_query_engine`
- `direct_summary_engine`
- `direct_group_engine`
- `direct_tool`
- `react_agent_fallback`

현재 의미:

- 핵심 질의는 대부분 direct engine 경로를 타도록 정리되어 있다.
- 따라서 planner가 흔들려도 중간 node에서 제어하기 쉽다.

---

### 3.6 `sales-normalize-query-scope`

역할:

- 목록 조회 계열 arguments를 범용 query engine이 이해하는 스키마로 정규화한다.

대표 처리 내용:

- legacy date alias 정리
  - `bid_due` -> `bid_due_date`
  - `proposal_due` -> `proposal_due_date`

- 범용 필터 허용 키 정리
  - `sales_stage`
  - `contract_status`
  - `collection_status`
  - `inspection_status`
  - `owner_name`
  - `department`
  - `priority`
  - `installment_type`
  - `uncollected_only`
  - `date_field`
  - `date_from`
  - `date_to`
  - `period`
  - `within_days`
  - `business_amount_min`
  - `business_amount_max`

중요한 현재 규칙:

- `선금 못 받은 사업`
  - `installment_type=advance`
  - `uncollected_only=true`

- `잔금 못 받은 사업`
  - `installment_type=balance`
  - `uncollected_only=true`

즉, "선금 미수 / 잔금 미수"는 전용 툴보다 query filter로 흡수한 상태다.

---

### 3.7 `sales-normalize-summary-scope`

역할:

- summary 응답에서 허용 가능한 필터만 남긴다.
- query용 필터와 summary용 필터의 스키마를 정리한다.

대표 대상:

- `get_sales_summary`
- 일부 `get_sales_group_summary` 전처리

주요 목적:

- summary에 불필요한 키가 흘러가는 것을 막는다.
- 요약이 전체인지, 특정 조건 요약인지 일관되게 만든다.

예시:

- `솔루션영업팀의 이번 달 영업 현황 요약`
  - `department=솔루션영업팀`
  - `period=this_month`
  - 기본 business timeline이 필요하면 `contract_due_date` 기준 사용

---

### 3.8 `sales-normalize-group-scope`

역할:

- group by 요청일 때 grouping 기준을 확정한다.

대표 group 기준:

- `department`
- `owner_name`
- `sales_stage`
- `contract_status`
- `collection_status`
- `inspection_status`
- `priority`
- `date`

예시:

- `부서별 영업 현황 요약해줘`
  - `group_by=department`

- `담당자별 사업금액 순위 보여줘`
  - `group_by=owner_name`

주의:

- 단순히 `계약상태`라는 단어가 들어갔다고 자동으로 group by 하지 않는다.
- `계약상태별`, `계약상태 기준`, `계약상태 단위`처럼 명시적 grouping cue가 있어야 한다.

---

### 3.9 `sales-build-query-spec`

역할:

- 지금까지 정리한 결정을 최종 실행 사양으로 묶는다.

포함 정보:

- `tool_name`
- `intent`
- `response_mode`
- `arguments`
- `filter_keys`
- `group_keys`
- `has_keyword`

이 node가 중요한 이유:

- tracing에서 "최종적으로 어떤 조건이 실행되었는지"를 한눈에 볼 수 있다.
- 디버깅 시 planner 결과와 실제 실행 조건을 비교하기 쉽다.

---

### 3.10 `sales-execute-query`

역할:

- `query_sales_projects`를 직접 호출한다.

주요 대상 질문:

- 사업 목록 조회
- 일정 목록 조회
- 키워드 + 구조화 필터 조합
- 선금/잔금 미수 목록

예시:

- `3일 내로 입찰 마감인 사업 알려줘`
- `수금상태가 연체이고 사업금액 5천만 이상인 사업 보여줘`
- `선금 못 받은 사업 중 영업1팀만 보여줘`

현재 구조상 가장 핵심적인 실행 엔진이다.

---

### 3.11 `sales-execute-summary`

역할:

- `get_sales_summary`를 직접 호출한다.

주요 대상 질문:

- `전체 영업 현황 요약해줘`
- `영업1팀의 이번 달 영업 현황 요약해줘`
- `사업금액 1억 이상인 사업 현황 요약해줘`

출력 성격:

- 건수
- 금액 합계
- 상태별 카운트
- 요약 카드

---

### 3.12 `sales-execute-group-summary`

역할:

- `get_sales_group_summary`를 직접 호출한다.

주요 대상 질문:

- `부서별 영업 현황 요약`
- `담당자별 영업 현황 요약`
- `계약상태별 영업 현황 요약`

출력 성격:

- 그룹별 project count
- 그룹별 business amount
- 그룹별 uncollected amount

주의:

- "보여줘"는 기본적으로 목록 의도다.
- 진짜 group summary일 때만 이 경로로 보내는 것이 현재 라우팅 원칙이다.

---

### 3.13 `sales-execute-tool / react fallback`

역할:

- direct engine으로 처리하지 않는 Tool을 실행한다.
- 필요한 경우 react agent fallback을 수행한다.

예시:

- recommendation
- detail
- 일부 특수 tool

현재 방향:

- 핵심 영업 질문은 가능한 한 direct engine에서 안정적으로 처리하도록 설계하고 있다.

---

### 3.14 `sales-aggregate-result`

역할:

- 실행 결과에서 건수, 그룹 수, 총 사업 수 등 핵심 집계 정보를 정리한다.
- 다음 응답 메시지 생성 단계에서 활용할 준비를 한다.

대표 집계 항목:

- `count`
- `total_projects`
- `project_count`
- `groups.length`

---

### 3.15 `sales-build-response-message`

역할:

- 사용자에게 보여줄 설명 문장을 만든다.

예시:

- `이번 주 제안서 제출 예정 사업은 다음과 같습니다.`
- `진행중이면서 사업금액 1억 이상인 사업 목록입니다.`
- `부서별 기준으로 영업 현황을 집계한 결과입니다.`

현재 의도:

- 카드만 던지는 것이 아니라
- 질문을 해석한 결과를 먼저 자연어로 풀어서 설명한 뒤
- 카드가 이어지도록 만드는 단계다.

---

### 3.16 `sales-finalize-response`

역할:

- 최종 payload를 구성한다.
- 성공 응답이면 `last_query_context`를 저장한다.
- 이후 후속 질문에서 재사용 가능하게 한다.

여기서 저장되는 대표 정보:

- 직전 `tool_name`
- `intent`
- `response_mode`
- 직전 `arguments`

---

## 4. 현재 Tool 계층 구조

실행 관점에서 현재는 아래처럼 이해하면 된다.

### 4.1 메인 엔진

- `query_sales_projects`
- `get_sales_summary`
- `get_sales_group_summary`

### 4.2 특수 Tool

- `get_sales_project_detail`
- `get_sales_recommendations`
- 기타 직접 실행 Tool

### 4.3 남아 있지만 현재 메인 구조는 아닌 전용 Tool

- `get_unpaid_advance_projects`
- `get_unpaid_balance_projects`
- `get_bid_due_projects`
- `get_proposal_due_projects`
- `get_contract_due_projects`
- 기타 preset 성격 Tool

현재 방향:

- 전용 Tool은 레거시/프리셋 성격으로 남아 있다.
- 실제 메인 질문 처리는 범용 엔진 + normalize node 중심으로 가져가고 있다.

---

## 5. 실제 질문이 변환되는 방식

### 예시 1. `3일 내로 입찰 마감인 사업 알려줘`

변환 흐름:

1. planner가 목록 조회로 인식
2. `date_field=bid_due_date`
3. `within_days=3`
4. `query_sales_projects` 실행

최종 필터:

```json
{
  "date_field": "bid_due_date",
  "within_days": 3
}
```

---

### 예시 2. `계약상태가 진행중이고 사업금액 1억 이상인 사업 보여줘`

변환 흐름:

1. planner가 목록 조회로 인식
2. `contract_status=진행중`
3. `business_amount_min=100000000`
4. `query_sales_projects` 실행

최종 필터:

```json
{
  "contract_status": "진행중",
  "business_amount_min": 100000000
}
```

---

### 예시 3. `선금 못 받은 사업 보여줘`

변환 흐름:

1. planner가 목록 조회로 인식
2. normalize installment scope 적용
3. `installment_type=advance`
4. `uncollected_only=true`
5. `query_sales_projects` 실행

최종 필터:

```json
{
  "installment_type": "advance",
  "uncollected_only": true
}
```

실제 서비스 필터 의미:

- `advance_rate > 0`
- `advance_collected_date` 비어 있음

---

### 예시 4. `잔금 못 받은 사업 중 영업1팀만 보여줘`

최종 필터:

```json
{
  "installment_type": "balance",
  "uncollected_only": true,
  "department": "영업1팀"
}
```

이 조건들은 모두 AND로 결합된다.

---

### 예시 5. `부서별 영업 현황 요약해줘`

변환 흐름:

1. planner가 summary/group summary 성격으로 인식
2. `group_by=department`
3. `get_sales_group_summary` 실행

최종 필터:

```json
{
  "group_by": "department"
}
```

---

## 6. HITL이 타는 경우와 안 타는 경우

### HITL이 필요한 경우

- `마감 일정 알려줘`
- `완료된 사업 보여줘`
- `매출 알려줘`
- `미수 사업 보여줘`

이유:

- 어떤 필드 기준인지 불명확하기 때문이다.

예:

- `완료`
  - 사업단계 완료
  - 계약상태 완료

- `마감`
  - 입찰 마감
  - 제안서 제출 마감
  - 계약 예정
  - 프로젝트 종료

### HITL 없이 바로 가는 경우

- `전체 영업 현황 요약해줘`
- `3일 내로 입찰 마감인 사업 알려줘`
- `이번 주 제안서 제출 예정 사업 보여줘`
- `선금 못 받은 사업 보여줘`

이유:

- 필수 판단 기준이 충분히 명시되어 있기 때문이다.

---

## 7. AND 결합이 실제로 일어나는 위치

AND 결합은 여러 Tool을 단계적으로 따로 호출해서 만드는 구조가 아니라, 최종적으로 하나의 arguments dict에 필터를 모아 서비스 필터에 전달하는 방식이다.

실제 결합 지점:

1. planner가 arguments 초안 생성
2. `sales-merge-previous-scope`에서 이전 조건 병합
3. normalize node들이 필터 보정
4. `query_sales_projects` 또는 summary/group tool 실행
5. `SalesService._filter_projects_list()`에서 모든 필터를 AND 적용

즉, 핵심 AND 엔진은 서비스 레이어에 있다.

---

## 8. Tracing에서 봐야 하는 포인트

Langfuse 기준으로 디버깅할 때 특히 중요한 span:

- `sales-plan`
  - planner가 어떤 tool/intention으로 해석했는지

- `sales-merge-previous-scope`
  - 이전 질문 조건이 실제로 병합되었는지

- `sales-normalize-query-scope`
  - 자연어가 어떤 구조화 필터로 바뀌었는지

- `sales-build-query-spec`
  - 최종적으로 어떤 filter keys가 실행되는지

- `sales-execute-query`
  - direct query engine으로 탔는지

- `sales-check-plan`
  - HITL로 빠진 이유가 무엇인지

추천 디버깅 순서:

1. `sales-plan`
2. `sales-normalize-query-scope`
3. `sales-build-query-spec`
4. `sales-execute-*`

---

## 9. 현재 구조의 장점

- 질문 형태가 달라도 범용 Query Engine으로 수렴시킬 수 있다.
- 필터 조합이 강하다.
- follow-up 질문과 AND 결합이 자연스럽다.
- tracing 관점에서 어느 단계에서 잘못됐는지 찾기 쉽다.
- 전용 Tool을 계속 늘리지 않아도 된다.

---

## 10. 현재 구조의 한계

- planner가 애매하게 해석하면 normalize rule 보강이 계속 필요하다.
- status ambiguity, deadline ambiguity 같은 표현은 여전히 HITL 설계 품질이 중요하다.
- group summary와 list 의도 구분이 흔들리면 사용자 체감이 나빠질 수 있다.
- direct engine에 흡수되지 않은 특수 Tool은 아직 구조가 혼재되어 있다.

---

## 11. 앞으로 node로 확장하기 좋은 후보

### 현재 구현된 사업명 단건 조회 분기

`서울시설공단 유지보수사업의 사업금액과 입찰마감일을 알려줘` 같은 질문은 목록 조회와 다른 경로를 탄다.

1. `sales-build-project-lookup-spec`: 사업명 표현과 요청 필드를 구조화한다.
2. `sales-resolve-project-entity`: Lists의 실제 사업명과 정확/부분/유사 일치를 계산한다.
3. `sales-check-project-match`: 한 건이면 상세 응답, 여러 후보면 HITL로 분기한다.
4. 사용자가 후보를 선택하면 `project_id`를 유지한 채 같은 lookup 분기로 재진입한다.

Langfuse에서는 위 세 node와 `clarification-reentry`를 통해 사업명 추출값, 요청 필드, 후보 수, 매칭 방식, 최종 사업 ID를 확인할 수 있다.

### 11.1 metric disambiguation node

예:

- `매출`
- `미수`
- `실적`

이런 표현이 들어왔을 때

- 사업금액
- 예상 수금액
- 미수금
- 수금률

중 무엇을 의미하는지 더 정교하게 해석하는 node

### 11.2 installment summary node

예:

- 선금 미수 현황 요약
- 잔금 미수 현황 요약

목록이 아니라 summary로 보고 싶을 때 전용 summary normalization을 넣을 수 있다.

### 11.3 scoped group-by node

예:

- `이번 달 계약 예정 사업을 담당자별로 보여줘`
- `영업1팀 사업을 계약상태별로 요약해줘`

필터 + 그룹 집계를 더 안정적으로 수행하는 node

### 11.4 richer HITL writer node

예:

- 추가 질문을 더 자연스럽고 실무적인 문장으로 만드는 전용 node

---

## 12. 최종 정리

현재 영업 Graph는 다음 한 문장으로 정리할 수 있다.

"사용자 질문을 LLM이 해석하고, Graph node가 이를 실행 가능한 구조화 필터로 정규화한 뒤, 범용 조회/요약 Tool이 실제 데이터를 처리하는 구조"

현재 가장 중요한 실무 포인트는 아래 세 가지다.

- 목록 요청과 요약 요청을 명확히 분리한다.
- ambiguity가 있으면 HITL로 최소한만 되묻는다.
- 실제 필터 조합과 계산 기준은 가능한 한 범용 query/service 엔진으로 흡수한다.
