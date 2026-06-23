from typing import Any, Literal
from pydantic import BaseModel, Field


class AgentPayload(BaseModel):
    type: str
    title: str | None = None
    message: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class AgentResponse(BaseModel):
    success: bool = True
    payload: AgentPayload
    error: str | None = None