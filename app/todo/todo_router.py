from fastapi import APIRouter

from app.todo.todo_service import TodoService
from app.todo.todo_schema import (
    CreateTodoTaskRequest,
    CompleteTodoTaskRequest,
)

router = APIRouter(prefix="/todo", tags=["todo"])


@router.get("/lists")
def get_todo_lists():
    service = TodoService()
    return {"lists": service.get_lists()}


@router.post("/tasks")
def create_todo_task(request: CreateTodoTaskRequest):
    service = TodoService()

    task = service.create_task(
        title=request.title,
        due_datetime=request.due_datetime,
        description=request.description,
        reminder_minutes=request.reminder_minutes,
    )

    return {"task": task}


@router.patch("/tasks/complete")
def complete_todo_task(request: CompleteTodoTaskRequest):
    service = TodoService()

    task = service.complete_task(
        list_id=request.list_id,
        task_id=request.task_id,
    )

    return {"task": task}