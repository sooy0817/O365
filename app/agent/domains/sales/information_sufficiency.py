from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesResponseMode,
)


RequirementKind = Literal[
    "metric",
    "dimension",
    "state",
    "temporal",
    "identifier",
    "grouping",
    "derived",
]


class RequirementField(BaseModel):
    field: str
    kind: RequirementKind
    required: bool = True


class RequirementSpec(BaseModel):
    intent: str | None = None
    answer_mode: str | None = None
    topic_anchor: str | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
    requirements: list[RequirementField] = Field(default_factory=list)


class FieldDescriptor(BaseModel):
    available: bool = False
    non_null_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    granularity: Literal["none", "summary", "grouped", "row", "detail"] = "none"
    semantic_fitness: float = Field(default=0.0, ge=0.0, le=1.0)


class ResultDescriptor(BaseModel):
    tool: str | None = None
    payload_type: str | None = None
    aggregation_level: Literal["none", "summary", "grouped", "row", "detail"] = "none"
    row_count: int = 0
    time_scope_applied: dict[str, Any] = Field(default_factory=dict)
    fields: dict[str, FieldDescriptor] = Field(default_factory=dict)


class SufficiencyDecision(BaseModel):
    status: Literal["sufficient", "need_retrieval", "need_hitl", "unsupported"]
    sufficient: bool = False
    missing_information: list[str] = Field(default_factory=list)
    recoverable_by_retrieval: bool = False
    coverage_score: float = Field(default=0.0, ge=0.0, le=1.0)
    quality_score: float = Field(default=0.0, ge=0.0, le=1.0)
    granularity_fit: Literal["sufficient", "insufficient", "unknown"] = "unknown"
    recommended_next_goal: str | None = None
    recommended_tool: str | None = None
    reason: str
    clarification_question: str | None = None
    clarification_options: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("missing_information", "clarification_options", mode="before")
    @classmethod
    def _normalize_lists(cls, value: Any) -> list[Any]:
        return value or []


METRIC_FIELD_ALIASES = {
    "business_amount": "business_amount",
    "advance_amount": "advance_amount",
    "interim_amount": "interim_amount",
    "balance_amount": "balance_amount",
    "collection_amount": "expected_collection_amount",
    "expected_collection_amount": "expected_collection_amount",
    "uncollected_amount": "uncollected_amount",
    "overdue_amount": "overdue_amount",
}

SUMMARY_DATA_FIELD_ALIASES = {
    "total_business_amount": "business_amount",
    "total_advance_amount": "advance_amount",
    "total_interim_amount": "interim_amount",
    "total_balance_amount": "balance_amount",
    "total_expected_collection_amount": "expected_collection_amount",
    "total_uncollected_amount": "uncollected_amount",
    "total_overdue_amount": "overdue_amount",
}


class RequirementExtractor:
    def extract(
        self,
        *,
        decision: SalesExecutionPlan | None,
        intent_frame: dict[str, Any],
        slot_frame: dict[str, Any],
        project_reference_frame: dict[str, Any],
    ) -> RequirementSpec:
        arguments = dict(decision.arguments or {}) if decision else {}
        answer_mode = (
            decision.response_mode.value
            if decision and decision.response_mode
            else str(intent_frame.get("response_mode") or "") or None
        )
        intent = (
            decision.intent.value
            if decision and decision.intent
            else str(intent_frame.get("intent") or "") or None
        )

        topic_anchor = None
        anchor_terms = list(project_reference_frame.get("anchor_terms") or [])
        if anchor_terms:
            topic_anchor = str(anchor_terms[0])

        requirements: list[RequirementField] = []

        def add_requirement(field: str, kind: RequirementKind, required: bool = True) -> None:
            if not field:
                return
            if any(item.field == field for item in requirements):
                return
            requirements.append(
                RequirementField(field=field, kind=kind, required=required)
            )

        requested_fields = list(slot_frame.get("requested_fields") or [])
        metric = str(slot_frame.get("metric") or arguments.get("metric") or "").strip()
        metric_field = METRIC_FIELD_ALIASES.get(metric)

        if answer_mode == SalesResponseMode.DETAIL.value or intent == SalesExecutionIntent.PROJECT_LOOKUP.value:
            add_requirement("project_name", "dimension")
            add_requirement("project_id", "identifier", required=False)
            for field in requested_fields:
                add_requirement(str(field), self._infer_kind(str(field)))
        elif answer_mode == SalesResponseMode.LIST.value or intent == SalesExecutionIntent.PROJECT_LIST.value:
            add_requirement("project_name", "dimension")
            add_requirement("project_id", "identifier", required=False)
            for field in requested_fields:
                add_requirement(str(field), self._infer_kind(str(field)))
            if arguments.get("date_field"):
                add_requirement(str(arguments["date_field"]), "temporal")
            elif arguments.get("date_basis"):
                add_requirement(str(arguments["date_basis"]), "temporal")
            if arguments.get("collection_status") or slot_frame.get("collection_state"):
                add_requirement("collection_status", "state")
        elif answer_mode == SalesResponseMode.GROUP_SUMMARY.value or intent == SalesExecutionIntent.GROUP_SUMMARY.value:
            if arguments.get("group_by"):
                add_requirement(str(arguments["group_by"]), "grouping")
            if metric_field:
                add_requirement(metric_field, "metric")
            else:
                add_requirement("business_amount", "metric")
        else:
            if metric_field:
                add_requirement(metric_field, "metric")
            elif metric:
                add_requirement(metric, "metric")

        if not requirements and metric_field:
            add_requirement(metric_field, "metric")

        filters = {
            key: value
            for key, value in arguments.items()
            if key
            in {
                "keyword",
                "date_field",
                "date_basis",
                "date_from",
                "date_to",
                "period",
                "within_days",
                "sales_stage",
                "contract_status",
                "collection_status",
                "inspection_status",
                "owner_name",
                "department",
                "priority",
            }
            and value not in (None, "", [])
        }

        return RequirementSpec(
            intent=intent,
            answer_mode=answer_mode,
            topic_anchor=topic_anchor,
            filters=filters,
            requirements=requirements,
        )

    @staticmethod
    def _infer_kind(field: str) -> RequirementKind:
        if field.endswith("_date") or field.endswith("_due_date"):
            return "temporal"
        if field.endswith("_status"):
            return "state"
        if field.endswith("_amount") or field.endswith("_rate"):
            return "metric"
        if field in {"project_id"}:
            return "identifier"
        return "dimension"


class ResultDescriptorBuilder:
    def build(
        self,
        *,
        structured: dict[str, Any] | None,
        query_arguments: dict[str, Any] | None,
        tool_name: str | None,
    ) -> ResultDescriptor:
        if not isinstance(structured, dict):
            return ResultDescriptor(tool=tool_name)

        payload = structured.get("payload")
        if not isinstance(payload, dict):
            return ResultDescriptor(tool=tool_name)

        payload_type = payload.get("type")
        data = payload.get("data")
        if not isinstance(data, dict):
            data = {}

        aggregation_level = self._aggregation_level_for(payload_type)
        row_count = self._row_count_for(payload_type, data)
        fields = self._fields_for(payload_type, data, aggregation_level)
        time_scope_applied = {
            key: value
            for key, value in dict(query_arguments or {}).items()
            if key in {"date_field", "date_basis", "date_from", "date_to", "period", "within_days"}
            and value not in (None, "", [])
        }

        return ResultDescriptor(
            tool=tool_name,
            payload_type=str(payload_type) if payload_type not in (None, "") else None,
            aggregation_level=aggregation_level,
            row_count=row_count,
            time_scope_applied=time_scope_applied,
            fields=fields,
        )

    @staticmethod
    def _aggregation_level_for(payload_type: str | None) -> Literal["none", "summary", "grouped", "row", "detail"]:
        if payload_type == "sales_summary" or payload_type == "sales_amount_summary":
            return "summary"
        if payload_type == "sales_group_summary" or payload_type == "sales_ranking":
            return "grouped"
        if payload_type == "sales_project_list" or payload_type == "sales_collection_list":
            return "row"
        if payload_type == "sales_project_detail":
            return "detail"
        return "none"

    @staticmethod
    def _row_count_for(payload_type: str | None, data: dict[str, Any]) -> int:
        if payload_type == "sales_project_detail":
            return 1 if data.get("project") or data.get("answer") else 0
        if isinstance(data.get("projects"), list):
            return len(data.get("projects") or [])
        if isinstance(data.get("groups"), list):
            return len(data.get("groups") or [])
        for key in ("count", "returned_count", "total_projects", "project_count"):
            value = data.get(key)
            if isinstance(value, int):
                return value
        return 0

    def _fields_for(
        self,
        payload_type: str | None,
        data: dict[str, Any],
        aggregation_level: Literal["none", "summary", "grouped", "row", "detail"],
    ) -> dict[str, FieldDescriptor]:
        if aggregation_level == "summary":
            return self._summary_fields(data)
        if aggregation_level == "row":
            return self._row_fields(list(data.get("projects") or []))
        if aggregation_level == "detail":
            project = data.get("project")
            if isinstance(project, dict):
                return self._row_fields([project], granularity="detail")
            answer = data.get("answer")
            if isinstance(answer, dict) and answer.get("field"):
                field = str(answer["field"])
                return {
                    field: FieldDescriptor(
                        available=answer.get("value") is not None,
                        non_null_ratio=1.0 if answer.get("value") is not None else 0.0,
                        granularity="detail",
                        semantic_fitness=1.0 if answer.get("value") is not None else 0.0,
                    )
                }
        if aggregation_level == "grouped":
            return self._grouped_fields(data)
        return {}

    def _summary_fields(self, data: dict[str, Any]) -> dict[str, FieldDescriptor]:
        fields: dict[str, FieldDescriptor] = {}
        for payload_key, semantic_field in SUMMARY_DATA_FIELD_ALIASES.items():
            value = data.get(payload_key)
            fields[semantic_field] = FieldDescriptor(
                available=value is not None,
                non_null_ratio=1.0 if value is not None else 0.0,
                granularity="summary",
                semantic_fitness=1.0 if value is not None else 0.0,
            )
        return fields

    def _grouped_fields(self, data: dict[str, Any]) -> dict[str, FieldDescriptor]:
        groups = list(data.get("groups") or data.get("items") or [])
        if not groups:
            return {}
        return self._row_fields(groups, granularity="grouped")

    def _row_fields(
        self,
        rows: list[dict[str, Any]],
        *,
        granularity: Literal["row", "detail", "grouped"] = "row",
    ) -> dict[str, FieldDescriptor]:
        if not rows:
            return {}

        field_counts: dict[str, int] = {}
        total_rows = len(rows)
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key, value in row.items():
                field_counts.setdefault(str(key), 0)
                if value not in (None, "", []):
                    field_counts[str(key)] += 1

        return {
            field: FieldDescriptor(
                available=count > 0,
                non_null_ratio=(count / total_rows) if total_rows else 0.0,
                granularity=granularity,
                semantic_fitness=1.0 if count > 0 else 0.0,
            )
            for field, count in field_counts.items()
        }


class SufficiencyEvaluator:
    def evaluate(
        self,
        *,
        requirement_spec: RequirementSpec | dict[str, Any],
        result_descriptor: ResultDescriptor | dict[str, Any],
    ) -> SufficiencyDecision:
        if isinstance(requirement_spec, dict):
            requirement_spec = RequirementSpec.model_validate(requirement_spec)
        if isinstance(result_descriptor, dict):
            result_descriptor = ResultDescriptor.model_validate(result_descriptor)

        requirements = [item for item in requirement_spec.requirements if item.required]
        if not requirements:
            return SufficiencyDecision(
                status="unsupported",
                sufficient=False,
                recoverable_by_retrieval=False,
                reason="No explicit information requirements were extracted.",
            )

        required_granularity = self._required_granularity(requirement_spec.answer_mode)
        if (
            result_descriptor.row_count == 0
            and result_descriptor.aggregation_level != "none"
            and self._granularity_satisfies(
                required_granularity,
                result_descriptor.aggregation_level,
            )
        ):
            return SufficiencyDecision(
                status="sufficient",
                sufficient=True,
                recoverable_by_retrieval=False,
                coverage_score=1.0,
                quality_score=1.0,
                granularity_fit="sufficient",
                reason="The retrieval completed successfully and no matching rows were found.",
            )

        missing: list[str] = []
        covered = 0
        quality_scores: list[float] = []

        for requirement in requirements:
            descriptor = result_descriptor.fields.get(requirement.field)
            if not descriptor or not descriptor.available:
                missing.append(requirement.field)
                continue
            if not self._granularity_satisfies(required_granularity, descriptor.granularity):
                missing.append(requirement.field)
                continue
            if descriptor.non_null_ratio <= 0:
                missing.append(requirement.field)
                continue
            covered += 1
            quality_scores.append(
                min(max((descriptor.non_null_ratio + descriptor.semantic_fitness) / 2.0, 0.0), 1.0)
            )

        coverage_score = covered / len(requirements) if requirements else 0.0
        quality_score = sum(quality_scores) / len(quality_scores) if quality_scores else 0.0
        granularity_fit = (
            "sufficient"
            if all(
                self._granularity_satisfies(required_granularity, descriptor.granularity)
                for descriptor in result_descriptor.fields.values()
                if descriptor.available
            )
            else "insufficient"
        )

        if not missing:
            return SufficiencyDecision(
                status="sufficient",
                sufficient=True,
                recoverable_by_retrieval=False,
                coverage_score=coverage_score,
                quality_score=quality_score,
                granularity_fit=granularity_fit,
                reason="All required information is available with compatible granularity.",
            )

        recommended_tool = self._recommended_tool(requirement_spec.answer_mode)
        return SufficiencyDecision(
            status="need_retrieval",
            sufficient=False,
            missing_information=missing,
            recoverable_by_retrieval=True,
            coverage_score=coverage_score,
            quality_score=quality_score,
            granularity_fit="insufficient",
            recommended_next_goal=self._recommended_goal(requirement_spec.answer_mode),
            recommended_tool=recommended_tool,
            reason=(
                "The current retrieval does not provide all required fields or granularity "
                f"for this answer mode. Missing: {', '.join(missing)}."
            ),
        )

    @staticmethod
    def _required_granularity(answer_mode: str | None) -> Literal["summary", "grouped", "row", "detail"]:
        if answer_mode == SalesResponseMode.DETAIL.value:
            return "detail"
        if answer_mode == SalesResponseMode.LIST.value:
            return "row"
        if answer_mode == SalesResponseMode.GROUP_SUMMARY.value:
            return "grouped"
        return "summary"

    @staticmethod
    def _granularity_satisfies(
        required: Literal["summary", "grouped", "row", "detail"],
        actual: str,
    ) -> bool:
        order = {
            "none": 0,
            "summary": 1,
            "grouped": 2,
            "row": 3,
            "detail": 4,
        }
        if required == "grouped":
            return actual in {"grouped", "row", "detail"}
        if required == "summary":
            return actual in {"summary", "grouped", "row", "detail"}
        if required == "row":
            return actual in {"row", "detail"}
        return actual == "detail"

    @staticmethod
    def _recommended_goal(answer_mode: str | None) -> str | None:
        if answer_mode == SalesResponseMode.LIST.value:
            return "row_level_project_list"
        if answer_mode == SalesResponseMode.DETAIL.value:
            return "project_detail_resolution"
        if answer_mode == SalesResponseMode.GROUP_SUMMARY.value:
            return "grouped_aggregation"
        return "summary_completion"

    @staticmethod
    def _recommended_tool(answer_mode: str | None) -> str | None:
        if answer_mode == SalesResponseMode.LIST.value:
            return "query_sales_projects"
        if answer_mode == SalesResponseMode.DETAIL.value:
            return "resolve_sales_project"
        if answer_mode == SalesResponseMode.GROUP_SUMMARY.value:
            return "get_sales_group_summary"
        return "get_sales_summary"
