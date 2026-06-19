from datetime import datetime

from pydantic import BaseModel


class CreateTodoTaskRequest(BaseModel):
    link_code: str
    title: str
    due_datetime: datetime
    description: str = ""
    reminder_minutes: int | None = None


class CompleteTodoTaskRequest(BaseModel):
    link_code: str
    list_id: str
    task_id: str