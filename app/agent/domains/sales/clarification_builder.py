import json
from typing import Any

from pydantic import BaseModel, Field

from app.agent.domains.sales.semantic_plan import SalesClarificationOption
from app.agent.domains.sales.slot_definitions import SlotDefinition
from app.observability.langfuse_tracing import get_langchain_config


class SalesClarificationPlan(BaseModel):
    clarification_question: str
    clarification_options: list[SalesClarificationOption] = Field(default_factory=list)


class SalesClarificationQuestion(BaseModel):
    clarification_question: str


def build_sales_clarification_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)

    return f"""
너는 영업 HITL 질문과 선택지를 만드는 Sales Clarification Builder다.

실행 환경:
{context_json}

반드시 SalesClarificationPlan 구조로만 반환한다.
tool 이름은 절대 고르지 않는다.

목표:
- 사용자의 요청에서 부족한 정보를 확인하는 질문을 만든다.
- 사용자가 선택할 수 있는 선택지를 최소 2개 이상 만든다.
- 각 선택지는 id, label, description, arguments_patch를 가진다.
- arguments_patch에는 선택 시 실행 인자에 추가할 값을 넣는다.
- arguments_patch의 필드는 실행 환경 available_columns 또는 영업 스키마에 존재하는 필드만 사용한다.

주요 날짜 필드:
- bid_due_date: 입찰 마감일
- proposal_due_date: 제안서 제출일
- contract_due_date: 계약 예정일
- contract_date: 계약일
- start_due_date: 착수 예정일
- project_end_date: 프로젝트 종료일
- advance_due_date: 선금 예정일
- interim_due_date: 중도금 예정일
- balance_due_date: 잔금 예정일
- tax_invoice_date: 세금계산서 발행일

선택지 생성 규칙:
- "마감" 기준이 모호하면 date_field 후보를 만든다.
- 날짜 기준 모호성: 입찰 마감일, 제안서 제출일, 계약 예정일, 프로젝트 종료일을 우선 제시한다.
- 수금 기준 모호성: 선금 예정일, 중도금 예정일, 잔금 예정일, 세금계산서 발행일을 우선 제시한다.
- 금액/매출 기준 모호성: 사업금액, 선금액, 중도금액, 잔금액을 우선 제시한다.
- 선택지는 최소 2개, 가능하면 3~5개로 만든다.
- label은 사용자가 이해하기 쉬운 한글명으로 쓴다.
- description은 무엇을 기준으로 조회하는지 짧게 설명한다.
- 사용자가 이미 명시한 기간이나 필터는 선택지 arguments_patch에 반복하지 않아도 된다.
- 선택지 arguments_patch에는 부족한 조건만 넣는다.

예시:
입력 상황:
사용자 질문: 이번 주 마감되는 사업 보여줘
부족한 정보: 마감 기준 날짜 필드가 불명확합니다.
현재 추출 조건: {{"period": "this_week"}}

반환:
{{
  "clarification_question": "'마감 예정'을 어떤 날짜 기준으로 볼까요?",
  "clarification_options": [
    {{
      "id": "bid_due_date",
      "label": "입찰 마감일",
      "description": "입찰 마감일이 해당 기간에 포함되는 사업을 조회합니다.",
      "arguments_patch": {{
        "date_field": "bid_due_date"
      }}
    }},
    {{
      "id": "proposal_due_date",
      "label": "제안서 제출일",
      "description": "제안서 제출일이 해당 기간에 포함되는 사업을 조회합니다.",
      "arguments_patch": {{
        "date_field": "proposal_due_date"
      }}
    }},
    {{
      "id": "contract_due_date",
      "label": "계약 예정일",
      "description": "계약 예정일이 해당 기간에 포함되는 사업을 조회합니다.",
      "arguments_patch": {{
        "date_field": "contract_due_date"
      }}
    }},
    {{
      "id": "project_end_date",
      "label": "프로젝트 종료일",
      "description": "프로젝트 종료일이 해당 기간에 포함되는 사업을 조회합니다.",
      "arguments_patch": {{
        "date_field": "project_end_date"
      }}
    }}
  ]
}}
"""


def build_sales_required_slot_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)

    return f"""
당신은 영업 HITL 질문 문구를 만드는 Sales Clarification Writer입니다.

실행 환경:
{context_json}

반드시 SalesClarificationQuestion 구조로만 반환하세요.

목표:
- 사용자의 원문과 현재까지 확정된 인자, 부족한 슬롯 정보를 보고 가장 먼저 물어야 할 질문 한 문장을 만듭니다.
- 질문은 자연스럽고 간결해야 합니다.
- 질문은 한 번에 하나의 핵심 슬롯만 묻는 것을 우선합니다.
- option_candidates가 있으면 그 선택지들을 자연스럽게 고를 수 있도록 질문을 작성합니다.
- option_candidates의 arguments_patch를 새로 만들거나 변경하지 않습니다.
- slot_metadata의 description/examples를 참고하되 그대로 복사하지 말고 문맥에 맞게 표현합니다.
""".strip()


class SalesClarificationBuilder:
    def __init__(self, llm: Any):
        self.builder = llm.with_structured_output(
            SalesClarificationPlan,
            method="function_calling",
        )
        self.question_builder = llm.with_structured_output(
            SalesClarificationQuestion,
            method="function_calling",
        )

    async def build(
        self,
        *,
        user_message: str,
        planning_context: dict[str, Any],
        ambiguities: list[str],
        current_arguments: dict[str, Any],
        missing_information: list[str] | None = None,
        slot_metadata: dict[str, Any] | None = None,
        option_candidates: list[dict[str, Any]] | None = None,
    ) -> SalesClarificationPlan:
        missing_information = missing_information or []
        slot_metadata = slot_metadata or {}
        option_candidates = option_candidates or []

        if missing_information:
            question_payload = {
                "user_message": user_message,
                "missing_information": missing_information,
                "current_arguments": current_arguments,
                "slot_metadata": slot_metadata,
                "option_candidates": option_candidates,
            }

            result = await self.question_builder.ainvoke(
                [
                    ("system", build_sales_required_slot_prompt(planning_context)),
                    ("user", json.dumps(question_payload, ensure_ascii=False, default=str)),
                ],
                config=get_langchain_config(
                    tags=["sales-clarification-writer"],
                    metadata={"component": "sales-clarification-writer"},
                ),
            )
            if isinstance(result, SalesClarificationQuestion):
                question = result.clarification_question
            elif hasattr(result, "clarification_question"):
                question = str(getattr(result, "clarification_question"))
            else:
                question = SalesClarificationQuestion.model_validate(
                    result
                ).clarification_question
            return SalesClarificationPlan(
                clarification_question=question,
                clarification_options=[
                    SalesClarificationOption.model_validate(option)
                    for option in option_candidates
                ],
            )

        input_payload = {
            "user_message": user_message,
            "ambiguities": ambiguities,
            "current_arguments": current_arguments,
        }

        result = await self.builder.ainvoke(
            [
                ("system", build_sales_clarification_prompt(planning_context)),
                ("user", json.dumps(input_payload, ensure_ascii=False, default=str)),
            ],
            config=get_langchain_config(
                tags=["sales-clarification-builder"],
                metadata={"component": "sales-clarification-builder"},
            ),
        )

        if isinstance(result, SalesClarificationPlan):
            return result

        return SalesClarificationPlan.model_validate(result)

    async def build_required_slot_question(
        self,
        *,
        user_message: str,
        planning_context: dict[str, Any],
        expected_slot: str,
        missing_information: list[str],
        current_arguments: dict[str, Any],
        slot_definition: SlotDefinition,
        option_candidates: list[dict[str, Any]],
    ) -> SalesClarificationQuestion:
        question_payload = {
            "user_message": user_message,
            "expected_slot": expected_slot,
            "missing_information": missing_information,
            "current_arguments": current_arguments,
            "slot_definition": {
                "name": slot_definition.name,
                "description": slot_definition.description,
                "examples": list(slot_definition.examples),
            },
            "option_candidates": option_candidates,
        }
        result = await self.question_builder.ainvoke(
            [
                ("system", build_sales_required_slot_prompt(planning_context)),
                ("user", json.dumps(question_payload, ensure_ascii=False, default=str)),
            ],
            config=get_langchain_config(
                tags=["sales-clarification-writer"],
                metadata={"component": "sales-clarification-writer"},
            ),
        )
        if isinstance(result, SalesClarificationQuestion):
            return result
        if hasattr(result, "clarification_question"):
            return SalesClarificationQuestion(
                clarification_question=str(getattr(result, "clarification_question"))
            )
        return SalesClarificationQuestion.model_validate(result)
