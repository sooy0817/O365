import json
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.agent.domains.sales.temporal_resolver import SalesTemporalResolver
from app.observability.langfuse_tracing import get_langchain_config


class SalesTemporalInterpretation(BaseModel):
    status: Literal["resolved", "needs_clarification", "not_provided"]
    scope_type: Literal["date_range", "all_time"] | None = None
    raw_expression: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    display_label: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = Field(default="No temporal reasoning was provided.", min_length=1)
    clarification_question: str | None = None


def build_sales_temporal_prompt(
    *,
    planning_context: dict[str, Any],
    timezone: str,
) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    today = datetime.now(ZoneInfo(timezone)).date().isoformat()
    return f"""
당신은 영업 질의의 기간 표현만 해석하는 Sales Temporal Interpreter입니다.

현재 기준 날짜(KST): {today}
타임존: {timezone}

실행 환경:
{context_json}

반드시 SalesTemporalInterpretation 구조로만 답하세요.

목표:
- 사용자 질문에서 기간 표현을 해석한다.
- 표현이 다양하더라도 사용자의 의도를 보존한다.
- 해석에 성공하면 반드시 절대 날짜 범위(date_from/date_to)를 YYYY-MM-DD 형식으로 준다.
- 사용자가 기간 제한 없이 전체/모든 목록/전체 리스트/전체 기간을 원한다는 의미라면 status="resolved", scope_type="all_time"으로 둔다. 이때 date_from/date_to는 비운다.
- display_label은 반드시 "YYYY-MM-DD부터 YYYY-MM-DD까지" 형식으로 만든다.
- 기간 정보가 아예 없으면 status="not_provided"로 둔다.
- 표현이 모호하거나 여러 해석이 가능하면 status="needs_clarification"으로 두고 clarification_question을 만든다.

중요 규칙:
- period enum 집합에 억지로 맞추지 않는다.
- "올해 하반기", "이번주", "연말까지", "7월 이후", "작년 2분기", "다음 달 말" 같은 자연어를 절대 기간으로 바꾼다.
- 사용자가 기간을 말하지 않았는데 현재 월/분기/연도로 임의 보정하지 않는다.
- 질문에 기간과 날짜 기준(date_basis/date_field)이 함께 있더라도, 이 단계에서는 기간만 해석한다.
- 사용자 문장과 추출된 temporal_scope가 충돌하면 사용자 원문을 우선한다.
- confidence가 낮으면 무리하게 확정하지 말고 clarification으로 보낸다.
""".strip()


class SalesTemporalInterpreter:
    def __init__(
        self,
        llm: Any,
        *,
        timezone: str = "Asia/Seoul",
        resolver: SalesTemporalResolver | None = None,
    ):
        self.timezone = timezone
        self.resolver = resolver or SalesTemporalResolver(timezone=timezone)
        self.interpreter = llm.with_structured_output(
            SalesTemporalInterpretation,
            method="function_calling",
        )

    async def interpret(
        self,
        *,
        user_message: str,
        planning_context: dict[str, Any],
        temporal_scope: dict[str, Any] | None,
        temporal_hint: str | None = None,
    ) -> dict[str, Any]:
        scope = {
            key: value
            for key, value in dict(temporal_scope or {}).items()
            if value not in (None, "", [])
        }
        if not user_message.strip() and not scope and not temporal_hint:
            return self._empty_result()

        weekday_scope = self.resolver.resolve(
            {"raw_expression": temporal_hint or user_message}
        )
        if any(
            weekday_scope.get(key) not in (None, "", [])
            for key in ("date_from", "date_to", "period", "within_days", "all_time")
        ):
            return {
                "temporal_scope": weekday_scope,
                "raw_expression": temporal_hint or user_message,
                "display_label": weekday_scope.get("period_label"),
                "confidence": 1.0,
                "reason": "Resolved a weekday-based temporal expression deterministically.",
                "needs_clarification": False,
                "clarification_question": None,
            }

        input_payload = {
            "user_message": user_message,
            "temporal_scope": scope,
            "temporal_hint": temporal_hint,
        }
        result = await self.interpreter.ainvoke(
            [
                (
                    "system",
                    build_sales_temporal_prompt(
                        planning_context=planning_context,
                        timezone=self.timezone,
                    ),
                ),
                ("user", json.dumps(input_payload, ensure_ascii=False, default=str)),
            ],
            config=get_langchain_config(
                tags=["sales-temporal-interpreter"],
                metadata={"component": "sales-temporal-interpreter"},
            ),
        )
        interpretation = (
            result
            if isinstance(result, SalesTemporalInterpretation)
            else SalesTemporalInterpretation.model_validate(result)
        )
        return self._to_frame(interpretation, fallback_scope=scope)

    @staticmethod
    def _empty_result() -> dict[str, Any]:
        return {
            "temporal_scope": {},
            "raw_expression": None,
            "display_label": None,
            "confidence": 0.0,
            "reason": "No temporal information was provided.",
            "needs_clarification": False,
            "clarification_question": None,
        }

    def _to_frame(
        self,
        interpretation: SalesTemporalInterpretation,
        *,
        fallback_scope: dict[str, Any],
    ) -> dict[str, Any]:
        if interpretation.status == "not_provided":
            return self._empty_result()

        if interpretation.status == "needs_clarification":
            return {
                "temporal_scope": {},
                "raw_expression": interpretation.raw_expression,
                "display_label": None,
                "confidence": interpretation.confidence,
                "reason": interpretation.reason,
                "needs_clarification": True,
                "clarification_question": (
                    interpretation.clarification_question
                    or "어느 기간을 기준으로 볼까요?"
                ),
            }

        if interpretation.scope_type == "all_time":
            label = interpretation.display_label or "전체 기간"
            return {
                "temporal_scope": {
                    "all_time": True,
                    "period_label": label,
                },
                "raw_expression": interpretation.raw_expression,
                "display_label": label,
                "confidence": interpretation.confidence,
                "reason": interpretation.reason,
                "needs_clarification": False,
                "clarification_question": None,
            }

        normalized_scope = self.resolver.resolve(
            {
                "date_from": interpretation.date_from,
                "date_to": interpretation.date_to,
            }
        )
        if not normalized_scope and fallback_scope:
            normalized_scope = self.resolver.resolve(fallback_scope)
        if not normalized_scope:
            return {
                "temporal_scope": {},
                "raw_expression": interpretation.raw_expression,
                "display_label": None,
                "confidence": min(float(interpretation.confidence or 0.0), 0.5),
                "reason": interpretation.reason,
                "needs_clarification": True,
                "clarification_question": (
                    interpretation.clarification_question
                    or "기간을 정확히 어떻게 볼지 한 번만 더 알려주세요."
                ),
            }

        if interpretation.display_label:
            normalized_scope["period_label"] = interpretation.display_label
        elif normalized_scope.get("date_from") or normalized_scope.get("date_to"):
            normalized_scope["period_label"] = self._display_label(
                normalized_scope.get("date_from"),
                normalized_scope.get("date_to"),
            )

        return {
            "temporal_scope": normalized_scope,
            "raw_expression": interpretation.raw_expression,
            "display_label": normalized_scope.get("period_label"),
            "confidence": interpretation.confidence,
            "reason": interpretation.reason,
            "needs_clarification": False,
            "clarification_question": None,
        }

    @staticmethod
    def _display_label(date_from: str | None, date_to: str | None) -> str | None:
        if date_from and date_to:
            return f"{date_from}부터 {date_to}까지"
        if date_from:
            return f"{date_from}부터"
        if date_to:
            return f"{date_to}까지"
        return None
