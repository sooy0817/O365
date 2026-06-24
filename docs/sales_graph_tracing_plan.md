# Sales Graph + Langfuse Tracing Plan

## Goal

Move sales question handling from a single-tool selection flow to a staged execution graph.

We want one traceable pipeline that records:

- the original user question
- routing result and reason
- sales planning result
- clarification requirement and reason
- executed query/tool
- selected filters and interpretation basis
- final response payload

---

## Target runtime structure

### Outside the sales domain

- `O365Orchestrator`
  - starts the top-level request trace
  - decides the domain
  - resumes pending clarification
  - hands the request to `SalesAgent`

### Inside the sales domain

- `SalesAgent`
  - loads tools and SharePoint column context
  - delegates execution to a graph runner

- `SalesGraphRunner`
  - executes the sales request as a sequence of graph nodes

- `SalesToolRouter`
  - no longer acts as a plain tool selector
  - acts as a planner that returns `SalesExecutionPlan`

- `SalesService`
  - provides reusable query/summary primitives

---

## Concrete node split

The current recommended split is:

1. `ingest_context`
2. `plan_sales_query`
3. `check_plan_result`
4. `select_execution_target`
5. `execute_plan`
6. `finalize_response`

This is intentionally small. It is enough to separate concerns without over-fragmenting the code.

---

## Node details

### 1. ingest_context

Purpose:

- receive user message, thread id, planning context, and available tools
- build initial graph state

Input:

- `user_message`
- `thread_id`
- `planning_context`
- `tools`

Output state fields:

- `user_message`
- `thread_id`
- `planning_context`
- `tools`

Langfuse:

- node name: `sales-ingest-context`
- metadata:
  - `component=sales-graph`
  - `thread_id`
  - `tool_count`
  - `available_column_count`

---

### 2. plan_sales_query

Purpose:

- ask the planner to convert the user request into `SalesExecutionPlan`

Output state fields:

- `decision`

Important output:

- `status`
- `tool_name`
- `intent`
- `response_mode`
- `arguments`
- `reason`
- `confidence`

Langfuse:

- node name: `sales-plan`
- metadata:
  - `component=sales-planner`
  - `thread_id`
- output:
  - `status`
  - `tool_name`
  - `intent`
  - `response_mode`
  - `reason`
  - `confidence`
  - `arguments`

---

### 3. check_plan_result

Purpose:

- branch by planner result
- clarification and unsupported requests exit early here

Branches:

- `READY` -> continue
- `NEEDS_CLARIFICATION` -> build clarification payload and stop
- `UNSUPPORTED` -> build unsupported payload and stop

Why this node matters:

- keeps graph control flow explicit
- keeps clarification handling separate from query execution

Langfuse:

- node name: `sales-check-plan`
- metadata:
  - `status`
  - `reason`
  - `needs_clarification`

---

### 4. select_execution_target

Purpose:

- choose which execution path to run

For now:

- if the plan maps to exactly one known tool, execute direct tool path
- otherwise use fallback React agent path

Later extension:

- direct summary engine path
- direct query engine path
- recommendation engine path
- fallback agent path

Output state fields:

- `selected_tools`
- `execution_mode`

Langfuse:

- node name: `sales-select-execution`
- metadata:
  - `selected_tool_names`
  - `execution_mode`
  - `selection_reason`

---

### 5. execute_plan

Purpose:

- run the chosen execution path

Current execution modes:

- `direct_tool`
- `react_agent_fallback`

Future execution modes:

- `direct_query_engine`
- `direct_summary_engine`
- `direct_recommendation_engine`

Output state fields:

- `structured_response`

Langfuse:

- node name: `sales-execute-tool` or `sales-react-agent`
- metadata:
  - `tool_name`
  - `execution_mode`
  - `reason`
- output:
  - `payload_type`
  - `success`

---

### 6. finalize_response

Purpose:

- inject `response_lead`
- normalize final payload shape
- return the finished response

Output state fields:

- `final_response`

Langfuse:

- node name: `sales-finalize-response`
- metadata:
  - `payload_type`
  - `has_message`
  - `has_error`

---

## State model

Recommended runtime state:

```python
SalesGraphState(
    user_message: str,
    thread_id: str,
    planning_context: dict,
    tools: list,
    decision: SalesExecutionPlan | None = None,
    selected_tools: list | None = None,
    execution_mode: str | None = None,
    structured_response: dict | None = None,
    final_response: dict | None = None,
)
```

This is intentionally simple. It is enough for deterministic graph execution and tracing.

---

## Why this split works well

### Keeps clarification stable

The existing clarification payload contract stays intact:

- `type = clarification_required`
- `pending_clarification.target_tool`
- `pending_clarification.base_arguments`
- `options[].arguments_patch`

That means tab UI and bot rendering do not need to change yet.

### Makes Langfuse much clearer

Instead of one large sales span, traces now show:

- what the planner decided
- why it decided that
- whether clarification was required
- which execution path was used
- what response payload came out

### Allows gradual migration

We do not need to jump directly to a fully custom LangGraph workflow.

We can migrate in phases:

1. runner with explicit node methods
2. direct query and summary execution nodes
3. aggregator nodes
4. optional full LangGraph state graph later

---

## Mapping current code to target structure

### Already done

- `SalesExecutionPlan` introduced
- `query_sales_projects(...)` introduced
- `trace_step(...)` introduced
- planner result traces introduced

### Next refactor step

Move the orchestration logic currently inside `SalesAgent.run()` into a dedicated graph runner:

- `app/agent/domains/sales/graph.py`

This runner should own:

- plan
- branch
- execution selection
- execution
- finalize

`SalesAgent.run()` should then become a thin wrapper:

1. build planning context
2. create runner
3. execute runner

---

## Langfuse tracing policy

### Top-level trace

Owned by orchestrator:

- request input
- route domain
- route reason

### Sales nested steps

Owned by sales graph runner:

- `sales-ingest-context`
- `sales-plan`
- `sales-check-plan`
- `sales-select-execution`
- `sales-execute-tool`
- `sales-finalize-response`

### Sensitive data

Continue using existing sanitization:

- access token
- link code
- bearer token
- email addresses

---

## Immediate implementation plan

1. Add `SalesGraphState` and `SalesGraphRunner`
2. Move `SalesAgent.run()` logic into the runner node methods
3. Keep behavior identical
4. Keep clarification contract identical
5. Keep existing tests green

---

## Follow-up after the runner lands

1. add `build_query_spec` node
2. add `execute_query_engine` node
3. add `aggregate_summary` node
4. add `build_response_message` node
5. retire old wrapper tools gradually

