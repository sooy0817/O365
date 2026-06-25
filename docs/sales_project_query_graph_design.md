# 영업 질문 처리 Graph 설계안

이 문서는 영업 사용자의 자연어 질문을 `목록 조회`, `요약/집계`, `단건 사업 상세 조회`, `HITL`로 안정적으로 분기하기 위한 graph 설계 메모다.

핵심 목표는 단순 키워드 하드코딩이 아니라, 사용자 질문을 구성요소로 분해한 뒤 실제 Lists 데이터와 대조하여 실행 경로를 결정하는 것이다.

## 핵심 원칙

1. 단건 사업 조회는 실제 사업명 후보가 있을 때만 탄다.
2. `3일 내로`, `이번 주`, `9월에` 같은 표현은 사업명이 아니라 기간 조건으로 먼저 해석한다.
3. 사업명 fuzzy matching은 의도 판단이 아니라 데이터 검증 노드다.
4. HITL은 필수 조건이 부족하거나 실제 데이터 후보가 복수일 때만 발생한다.
5. `보여줘/목록/어떤 사업`은 목록 조회, `요약/현황/통계/별`은 집계/요약, `OOO 사업의 XXX`는 단건 상세 조회로 보내는 것을 기본으로 한다.

## 전체 Graph

```mermaid
flowchart TD
    A["사용자 질문"] --> B["Intent Planner"]
    B --> C["Temporal Scope Parser"]
    B --> D["Entity Candidate Extractor"]
    B --> E["Metric / Field Extractor"]

    C --> F{"기간 표현이 있는가?"}
    D --> G{"사업명 후보가 있는가?"}
    E --> H{"조회 필드/조건은 무엇인가?"}

    F -->|있음| I["기간 조건 생성<br/>within_days/date_from/date_to"]
    G -->|있음| J["사업명 Resolver<br/>전체 사업명과 fuzzy 검증"]
    G -->|없음| K["목록/집계 후보"]

    J --> L{"사업명 신뢰도"}
    L -->|정확/고신뢰| M["단건 상세 조회"]
    L -->|복수 후보| N["사업 선택 HITL"]
    L -->|낮음| K

    I --> O{"질문 목적"}
    K --> O
    H --> O

    O -->|보여줘/목록/어떤 사업| P["Project List Query"]
    O -->|요약/현황/통계/별| Q["Summary / Group Query"]
    O -->|특정 사업의 특정 값| M

    P --> R["응답 카드 목록"]
    Q --> S["집계/요약 응답"]
    M --> T["단건 상세 응답"]
```

## 노드별 역할

### 1. Intent Planner

사용자 질문의 대략적인 목적을 파악한다.

- 목록 조회인지
- 요약/현황인지
- 그룹 집계인지
- 단건 사업 상세인지
- 추가 질문이 필요한지

단, Planner의 판단만으로 최종 실행 경로를 확정하지 않는다. 이후 parser와 resolver가 보정한다.

### 2. Temporal Scope Parser

기간 표현을 구조화한다.

예시:

| 사용자 표현 | 구조화 결과 |
|---|---|
| 3일 내로 | `within_days=3` |
| 이번 주 | `period=this_week` |
| 다음 주 | `period=next_week` |
| 이번 달 | `period=this_month` |
| 9월에 | `date_from=2026-09-01`, `date_to=2026-09-30` |
| 오늘 | `period=today` |
| 내일 | `period=tomorrow` |

이 노드가 중요한 이유는 `3일 내로 입찰 마감인 사업`에서 `3일 내로`를 사업명 후보로 오해하지 않게 하기 위함이다.

### 3. Metric / Field Extractor

질문에 포함된 영업 필드와 조건을 추출한다.

예시:

| 표현 | 필드 |
|---|---|
| 입찰 마감 | `bid_due_date` |
| 제안서 제출 | `proposal_due_date` |
| 계약 예정 | `contract_due_date` |
| 프로젝트 종료 | `project_end_date` |
| 사업금액 | `business_amount` |
| 선금 | `advance_amount`, 또는 문맥에 따라 선금 수금 조건 |
| 잔금 | `balance_amount`, 또는 문맥에 따라 잔금 수금 조건 |
| 담당자 | `owner_name` |
| 부서 | `department` |

### 4. Entity Candidate Extractor

사업명처럼 보이는 후보 문자열을 추출한다.

중요한 제외 대상:

- 기간 표현: `3일 내로`, `이번 주`, `9월`
- 상태 조건: `진행중인`, `계약완료된`
- 금액 조건: `1억 이상`, `5000만원 이하`
- 일반 대상어: `사업`, `건`, `목록`

즉 `서울시설공단 유지보수사업의 사업금액 알려줘`에서는 `서울시설공단 유지보수사업`이 후보지만, `3일 내로 입찰 마감인 사업 알려줘`에서는 사업명 후보가 없어야 한다.

### 5. Project Entity Resolver

사업명 후보가 있을 때만 전체 Lists 사업명과 비교한다.

처리 방식:

1. 정확 일치
2. 정규화 일치
3. 부분 일치
4. fuzzy 유사도 비교

결과:

| 결과 | 다음 경로 |
|---|---|
| 정확히 1건 | 단건 상세 조회 |
| 복수 후보 | 사업 선택 HITL |
| 낮은 유사도 | 단건 조회 폐기 후 목록/요약 판단으로 복귀 |

여기서 중요한 점은 fuzzy resolver가 사용자의 아무 문자열이나 사업명으로 확정하면 안 된다는 것이다. resolver는 “이 후보가 실제 사업명인가?”만 검증한다.

### 6. Response Shape Classifier

최종 응답 형태를 결정한다.

| 질문 예시 | 응답 형태 |
|---|---|
| 3일 내로 입찰 마감인 사업 알려줘 | `project_list` |
| 이번 달 계약 예정 사업 보여줘 | `project_list` |
| 전체 영업 현황 요약해줘 | `summary` |
| 부서별 매출 현황 보여줘 | `group_summary` |
| 서울시설공단 유지보수사업의 사업금액 알려줘 | `project_detail` |
| 서울시설공단 사업의 사업금액 알려줘 | 후보가 복수면 `clarification_required` |

## 대표 케이스

### 케이스 1. 기간 조건 목록 조회

사용자 질문:

```text
3일 내로 입찰 마감인 사업 알려줘
```

기대 구조:

```json
{
  "response_shape": "project_list",
  "date_field": "bid_due_date",
  "within_days": 3,
  "project_candidate": null
}
```

기대 실행:

```python
query_sales_projects(
    date_field="bid_due_date",
    within_days=3
)
```

HITL은 발생하지 않아야 한다.

### 케이스 2. 특정 사업의 특정 필드 조회

사용자 질문:

```text
서울시설공단 유지보수사업의 사업금액과 입찰마감일을 알려줘
```

기대 구조:

```json
{
  "response_shape": "project_detail",
  "project_candidate": "서울시설공단 유지보수사업",
  "requested_fields": ["business_amount", "bid_due_date"]
}
```

기대 실행:

```python
resolve_sales_project(
    project_name="서울시설공단 유지보수사업",
    requested_fields=["business_amount", "bid_due_date"]
)
```

### 케이스 3. 사업명 후보가 복수인 경우

사용자 질문:

```text
서울시설공단 사업의 사업금액 알려줘
```

가능한 후보:

- 서울시설공단 유지보수사업
- 서울시설공단 통합관제사업

기대 응답:

```text
어떤 사업을 말씀하신 건가요?
```

후보 선택 후 해당 사업의 상세 조회로 재진입한다.

### 케이스 4. 마감 종류가 불명확한 경우

사용자 질문:

```text
마감 일정 알려줘
```

부족한 정보:

- 입찰 마감
- 제안서 제출
- 계약 예정
- 프로젝트 종료

기대 응답:

```text
어떤 마감 일정을 말씀하시나요?
```

이 경우에는 HITL이 필요하다.

## Langfuse Tracing 권장 구조

각 노드는 Langfuse에 다음 이름으로 남기는 것을 권장한다.

| Trace 이름 | 역할 |
|---|---|
| `sales-plan` | LLM planner 원본 판단 |
| `sales-parse-temporal-scope` | 기간 표현 파싱 |
| `sales-parse-business-fields` | 날짜/금액/상태/담당자 필드 추출 |
| `sales-extract-project-candidate` | 사업명 후보 추출 |
| `sales-resolve-project-entity` | 전체 사업명 기반 fuzzy 검증 |
| `sales-classify-response-shape` | 목록/요약/단건/집계 결정 |
| `sales-build-query-spec` | 최종 query arguments 생성 |
| `sales-check-hitl` | HITL 필요 여부 판단 |
| `sales-execute-query` | 실제 조회 실행 |
| `sales-finalize-response` | 최종 응답 payload 생성 |

특히 문제가 생겼을 때는 아래 순서로 보면 된다.

1. `sales-plan`: LLM이 처음 어떤 tool을 골랐는지
2. `sales-parse-temporal-scope`: `3일 내로`가 기간으로 잡혔는지
3. `sales-extract-project-candidate`: 잘못된 사업명 후보가 만들어졌는지
4. `sales-resolve-project-entity`: fuzzy 후보가 왜 만들어졌는지
5. `sales-classify-response-shape`: 최종 응답 타입이 왜 그렇게 결정됐는지

## 구현 시 주의점

- `입찰마감`이라는 단어 하나만 보고 단건 필드 조회로 보내면 안 된다.
- `입찰마감 + 기간 표현 + 사업`이면 목록 조회가 우선이다.
- `사업명 후보 + 의/에서 + 조회 필드`이면 단건 상세 조회가 우선이다.
- fuzzy 후보는 최소 유사도 기준을 통과한 경우에만 HITL로 보여준다.
- 유사도 기준 미달이면 “사업 선택 HITL”이 아니라 목록/요약 경로로 복귀해야 한다.
- HITL 재진입 시에는 기존 `original_message`, `base_arguments`, `arguments_patch`가 보존되어야 한다.

## 현재 반영 상태

2026-06-25 기준으로 아래 항목을 코드에 반영했다.

| 항목 | 반영 위치 | 내용 |
|---|---|---|
| 기간 조건 목록 조회 정규화 | `SalesToolRouter._normalize_temporal_project_list_scope` | `3일 내로 입찰 마감인 사업`처럼 기간 표현과 날짜 필드가 같이 있는 질문을 `query_sales_projects`로 보정 |
| 기간 파싱 trace node | `SalesGraphRunner.parse_temporal_scope` | `sales-plan` 이후 `sales-select-execution` 전에 `sales-parse-temporal-scope` trace를 남기고 실행 tool을 보정 |
| 낮은 유사도 fuzzy 후보 차단 | `SalesService.resolve_sales_project` | `3일내로`처럼 실제 사업명과 유사도가 낮은 문자열은 사업 선택 HITL 후보로 보여주지 않음 |
| 회귀 테스트 | `tests/test_sales_tool_router.py`, `tests/test_sales_graph.py`, `tests/test_sales_query_engine.py` | 잘못된 단건 lookup이 기간 조건 목록 조회로 전환되는지 검증 |
