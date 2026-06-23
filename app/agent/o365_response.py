import json
from typing import Any

from app.agent.response_schema import AgentResponse, AgentPayload


def to_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def build_tool_response(
    type_: str,
    title: str | None = None,
    data: dict[str, Any] | None = None,
    message: str | None = None,
    success: bool = True,
    error: str | None = None,
) -> str:
    response = AgentResponse(
        success=success,
        payload=AgentPayload(
            type=type_,
            title=title,
            message=message,
            data=data or {},
        ),
        error=error,
    )

    return response.model_dump_json(exclude_none=True)