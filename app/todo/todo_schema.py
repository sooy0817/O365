from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class CreateTodoTaskRequest(BaseModel):
    title: str
    due_datetime: datetime
    description: str = ""
    reminder_minutes: int | None = None

class CompleteTodoTaskRequest(BaseModel):
    list_id: str
    task_id: str