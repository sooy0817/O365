from typing import Any

from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)

DEFAULT_PROJECT_DETAIL_FIELDS = [
    "project_name",
    "customer_name",
    "business_amount",
    "sales_stage",
    "contract_status",
    "collection_status",
    "owner_name",
    "department",
    "bid_due_date",
    "proposal_due_date",
    "contract_due_date",
    "contract_date",
    "advance_due_date",
    "interim_due_date",
    "balance_due_date",
]

QUERY_ALLOWED_KEYS = {
    "keyword",
    "sales_stage",
    "contract_status",
    "collection_status",
    "inspection_status",
    "owner_name",
    "department",
    "priority",
    "installment_type",
    "uncollected_only",
    "date_field",
    "date_from",
    "date_to",
    "period",
    "period_label",
    "within_days",
    "all_time",
    "business_amount_min",
    "business_amount_max",
    "aggregation",
    "metric",
    "date_basis",
    "requested_fields",
    "baseline_fields",
    "recommended_fields",
    "display_fields",
    "highlight_fields",
    "sort_field",
    "sort_direction",
    "top",
}

SUMMARY_ALLOWED_KEYS = {
    "sales_stage",
    "contract_status",
    "collection_status",
    "inspection_status",
    "owner_name",
    "department",
    "priority",
    "date_field",
    "date_from",
    "date_to",
    "period",
    "period_label",
    "within_days",
    "all_time",
    "business_amount_min",
    "business_amount_max",
    "aggregation",
    "metric",
    "date_basis",
    "requested_fields",
    "baseline_fields",
    "recommended_fields",
    "display_fields",
}

GROUP_ALLOWED_KEYS = {
    *SUMMARY_ALLOWED_KEYS,
    "group_by",
    "group_date_field",
}

LOOKUP_ALLOWED_KEYS = {
    "project_name",
    "project_id",
    "requested_fields",
    "candidate_limit",
}

VALID_GROUP_BY = {
    "owner_name",
    "department",
    "sales_stage",
    "contract_status",
    "collection_status",
    "inspection_status",
    "priority",
    "date",
}

VALID_DATE_FIELDS = {
    "bid_due_date",
    "proposal_due_date",
    "contract_due_date",
    "contract_date",
    "start_due_date",
    "project_end_date",
    "advance_due_date",
    "interim_due_date",
    "balance_due_date",
    "advance_collected_date",
    "interim_collected_date",
    "balance_collected_date",
    "tax_invoice_date",
}

VALID_SORT_FIELDS = {
    "business_amount",
    *VALID_DATE_FIELDS,
}

VALID_PERIODS = {
    "today",
    "tomorrow",
    "this_week",
    "next_week",
    "this_month",
    "next_month",
    "last_month",
    "this_quarter",
    "next_quarter",
    "last_quarter",
    "this_year",
    "next_year",
    "last_year",
}


class SalesExecutionValidator:
    """
    Semantic Planner가 만든 SalesExecutionPlan을 실행 가능한 형태로 검증/정리한다.

    원칙:
    - 자연어 추론을 하지 않는다.
    - 누락된 의미를 추측해서 채우지 않는다.
    - 허용되지 않은 key는 제거한다.
    - 필수값이 없으면 clarification으로 전환한다.
    """

    def validate(
        self,
        plan: SalesExecutionPlan | None,
        *,
        user_message: str | None = None,
    ) -> SalesExecutionPlan | None:
        if plan is None:
            return None

        if plan.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            return plan

        if plan.status != SalesPlanStatus.READY:
            return plan

        if plan.tool_name == SalesToolName.QUERY:
            return self._validate_query(plan, user_message=user_message)

        if plan.tool_name == SalesToolName.SUMMARY:
            return self._validate_summary(plan)

        if plan.tool_name == SalesToolName.GROUP_SUMMARY:
            return self._validate_group_summary(plan)

        if plan.tool_name == SalesToolName.PROJECT_LOOKUP:
            return self._validate_project_lookup(plan)

        if plan.tool_name == SalesToolName.RECOMMENDATIONS:
            return self._validate_recommendation(plan)

        return plan


    def _has_minimum_execution_conditions(self, plan: SalesExecutionPlan) -> bool:
        args = plan.arguments or {}

        if plan.tool_name == SalesToolName.QUERY:
            # 목록 조회는 필터/기간/키워드 중 하나라도 있으면 실행 가능
            return bool(
                args.get("keyword")
                or args.get("period")
                or args.get("within_days")
                or args.get("all_time")
                or args.get("date_from")
                or args.get("date_to")
                or args.get("date_field")
                or args.get("contract_status")
                or args.get("business_amount_min")
                or args.get("owner_name")
                or args.get("department")
                or args.get("sales_stage")
                or args.get("customer_name")
            )

        if plan.tool_name == SalesToolName.PROJECT_LOOKUP:
            return bool(args.get("project_id") or args.get("project_name"))

        if plan.tool_name in {SalesToolName.SUMMARY, SalesToolName.GROUP_SUMMARY}:
            return True

        return False


    def _validate_query(
        self,
        plan: SalesExecutionPlan,
        *,
        user_message: str | None = None,
    ) -> SalesExecutionPlan:
        arguments = self._filter_arguments(plan.arguments, QUERY_ALLOWED_KEYS)
        arguments = self._validate_common_temporal_arguments(arguments)

        ambiguity = self._relative_temporal_ambiguity(
            user_message=user_message,
            intent=plan.intent,
            response_mode=plan.response_mode,
            arguments=arguments,
        )
        if ambiguity is not None:
            return self._needs_clarification(
                plan,
                missing_information=ambiguity["missing_information"],
                question=ambiguity["question"],
                reason=ambiguity["reason"],
                arguments=arguments,
            )

        plan.arguments = arguments
        plan.intent = SalesExecutionIntent.PROJECT_LIST
        plan.response_mode = SalesResponseMode.LIST
        return plan

    def _validate_summary(self, plan: SalesExecutionPlan) -> SalesExecutionPlan:
        arguments = self._filter_arguments(plan.arguments, SUMMARY_ALLOWED_KEYS)
        arguments = self._validate_common_temporal_arguments(arguments)

        plan.arguments = arguments
        plan.intent = SalesExecutionIntent.SUMMARY
        plan.response_mode = SalesResponseMode.SUMMARY
        return plan

    def _validate_group_summary(self, plan: SalesExecutionPlan) -> SalesExecutionPlan:
        arguments = self._filter_arguments(plan.arguments, GROUP_ALLOWED_KEYS)
        arguments = self._validate_common_temporal_arguments(arguments)

        group_by = arguments.get("group_by")

        if group_by not in VALID_GROUP_BY:
            return self._needs_clarification(
                plan,
                missing_information=["group_by"],
                question="어떤 기준으로 묶어서 볼까요? 예: 담당자별, 부서별, 계약상태별",
                reason="group_summary 요청이지만 group_by가 없거나 허용되지 않은 값입니다.",
                arguments=arguments,
            )

        if group_by == "date":
            group_date_field = arguments.get("group_date_field") or arguments.get("date_field")
            if not group_date_field:
                return self._needs_clarification(
                    plan,
                    missing_information=["group_date_field"],
                    question="어떤 날짜 기준으로 묶을까요? 예: 입찰 마감일, 계약 예정일, 프로젝트 종료일",
                    reason="날짜별 그룹 요약에는 group_date_field가 필요합니다.",
                    arguments=arguments,
                )

            if group_date_field not in VALID_DATE_FIELDS:
                return self._needs_clarification(
                    plan,
                    missing_information=["group_date_field"],
                    question="날짜 기준을 다시 선택해 주세요. 예: 입찰 마감일, 계약 예정일, 프로젝트 종료일",
                    reason="허용되지 않은 group_date_field입니다.",
                    arguments=arguments,
                )

            arguments["group_date_field"] = group_date_field

        plan.arguments = arguments
        plan.intent = SalesExecutionIntent.GROUP_SUMMARY
        plan.response_mode = SalesResponseMode.GROUP_SUMMARY
        return plan

    def _validate_project_lookup(self, plan: SalesExecutionPlan) -> SalesExecutionPlan:
        arguments = self._filter_arguments(plan.arguments, LOOKUP_ALLOWED_KEYS)

        project_id = arguments.get("project_id")
        project_name = arguments.get("project_name")
        requested_fields = arguments.get("requested_fields") or []

        if not project_id and not project_name:
            return self._needs_clarification(
                plan,
                missing_information=["project_name"],
                question="어떤 사업을 조회할까요?",
                reason="특정 사업 조회에는 project_id 또는 project_name이 필요합니다.",
                arguments=arguments,
            )

        if not requested_fields:
            return self._needs_clarification(
                plan,
                missing_information=["requested_fields"],
                question="어떤 정보를 자세히 보고 싶은지 알려주세요.",
                reason="사업 상세 조회에는 확인할 정보 항목이 필요합니다.",
                arguments=arguments,
            )

        arguments["requested_fields"] = requested_fields
        
        if "candidate_limit" not in arguments:
            arguments["candidate_limit"] = 5

        plan.arguments = arguments
        plan.intent = SalesExecutionIntent.PROJECT_LOOKUP
        plan.response_mode = SalesResponseMode.DETAIL
        return plan

    def _validate_recommendation(self, plan: SalesExecutionPlan) -> SalesExecutionPlan:
        plan.arguments = dict(plan.arguments or {})
        plan.intent = SalesExecutionIntent.RECOMMENDATION
        plan.response_mode = SalesResponseMode.RECOMMENDATION
        return plan

    @staticmethod
    def _filter_arguments(
        arguments: dict[str, Any],
        allowed_keys: set[str],
    ) -> dict[str, Any]:
        return {
            key: value
            for key, value in dict(arguments or {}).items()
            if key in allowed_keys and value not in (None, "", [])
        }

    def _validate_common_temporal_arguments(
        self,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        normalized = dict(arguments)

        if normalized.get("period") not in (None, ""):
            if normalized["period"] not in VALID_PERIODS:
                normalized.pop("period", None)

        if normalized.get("date_field") not in (None, ""):
            if normalized["date_field"] not in VALID_DATE_FIELDS:
                normalized.pop("date_field", None)

        if normalized.get("sort_field") not in (None, ""):
            if normalized["sort_field"] not in VALID_SORT_FIELDS:
                normalized.pop("sort_field", None)

        if normalized.get("within_days") is not None:
            try:
                within_days = int(normalized["within_days"])
                if within_days > 0:
                    normalized["within_days"] = within_days
                else:
                    normalized.pop("within_days", None)
            except (TypeError, ValueError):
                normalized.pop("within_days", None)

        # period / within_days / date_from-date_to가 동시에 있으면 우선순위를 정리한다.
        # 추론이 아니라 중복 인자 제거다.
        if normalized.get("all_time") is True:
            normalized.pop("period", None)
            normalized.pop("within_days", None)
            normalized.pop("date_from", None)
            normalized.pop("date_to", None)

        if normalized.get("date_from") and normalized.get("date_to"):
            normalized.pop("period", None)
            normalized.pop("within_days", None)
        elif normalized.get("within_days") is not None:
            normalized.pop("period", None)

        return normalized

    @staticmethod
    def _relative_temporal_ambiguity(
        *,
        user_message: str | None,
        intent: SalesExecutionIntent | None,
        response_mode: SalesResponseMode | None,
        arguments: dict[str, Any],
    ) -> dict[str, Any] | None:
        if intent != SalesExecutionIntent.PROJECT_LIST and response_mode != SalesResponseMode.LIST:
            return None

        normalized = "".join(str(user_message or "").split()).casefold()
        has_recent_signal = any(
            token in normalized
            for token in ("최근", "최신", "요즘", "latest", "recent")
        )
        has_current_bound = any(
            token in normalized
            for token in ("오늘기준", "현재기준", "지금기준", "오늘", "현재", "지금", "today", "current")
        )
        if not has_recent_signal:
            return None
        if has_current_bound:
            return None
        has_temporal_scope = any(
            arguments.get(key) not in (None, "", [])
            for key in ("period", "date_from", "date_to", "within_days", "all_time")
        )
        if has_temporal_scope:
            return None
        return {
            "missing_information": ["temporal scope or date range to define 'recent'"],
            "question": "어떤 기간을 기준으로 최근 계약 사업을 볼까요? 예를 들어 오늘 기준, 이번 달, 지난달, 올해처럼 말씀해 주세요.",
            "reason": "상대적 시점 표현(최근/최신)은 기간 기준이 확정되어야 안전하게 목록을 조회할 수 있습니다.",
        }

    @staticmethod
    def _needs_clarification(
        plan: SalesExecutionPlan,
        *,
        missing_information: list[str],
        question: str,
        reason: str,
        arguments: dict[str, Any] | None = None,
    ) -> SalesExecutionPlan:
        plan.status = SalesPlanStatus.NEEDS_CLARIFICATION
        plan.arguments = arguments or dict(plan.arguments or {})
        plan.missing_information = missing_information
        plan.clarification_question = question
        plan.reason = reason
        return plan
