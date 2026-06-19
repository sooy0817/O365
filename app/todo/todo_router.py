from fastapi import APIRouter
import requests

from app.auth.link_code_service import auth_required_response
from app.auth.ms_graph_token_service import acquire_access_token
from app.todo.todo_service import TodoService
from app.todo.todo_schema import (
    CreateTodoTaskRequest,
    CompleteTodoTaskRequest,
)

router = APIRouter(prefix="/todo", tags=["todo"])


def _todo_service_for_link_code(link_code: str | None):
    if not link_code:
        return None, auth_required_response()

    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return None, error

    return TodoService(access_token=access_token), None


def _graph_error_response(error: requests.HTTPError):
    response = error.response

    if response is None:
        return {
            "success": False,
            "code": "GRAPH_HTTP_ERROR",
            "message": str(error),
        }

    try:
        body = response.json()
    except ValueError:
        body = response.text

    return {
        "success": False,
        "code": "MICROSOFT_GRAPH_ERROR",
        "status_code": response.status_code,
        "graph_response": str(body),
    }


def _simplify_todo_list(todo_list: dict):
    return {
        "id": todo_list.get("id"),
        "displayName": todo_list.get("displayName"),
        "isOwner": todo_list.get("isOwner"),
        "isShared": todo_list.get("isShared"),
        "wellknownListName": todo_list.get("wellknownListName"),
    }


def _simplify_task(task: dict):
    return {
        "id": task.get("id"),
        "title": task.get("title"),
        "status": task.get("status"),
        "importance": task.get("importance"),
        "createdDateTime": task.get("createdDateTime"),
        "lastModifiedDateTime": task.get("lastModifiedDateTime"),
        "dueDateTime": task.get("dueDateTime"),
        "reminderDateTime": task.get("reminderDateTime"),
        "bodyPreview": task.get("body", {}).get("content")
        if isinstance(task.get("body"), dict)
        else None,
        "list_id": task.get("_list_id"),
    }


@router.get("/lists")
def get_todo_lists(link_code: str):
    service, error = _todo_service_for_link_code(link_code)

    if error:
        return error

    try:
        lists = service.get_lists()
        simple_lists = [_simplify_todo_list(item) for item in lists]

        return {
            "success": True,
            "count": len(simple_lists),
            "lists": simple_lists,
        }

    except requests.HTTPError as exc:
        return _graph_error_response(exc)
    except Exception as exc:
        return {
            "success": False,
            "code": "INTERNAL_ERROR",
            "message": str(exc),
            "error_type": type(exc).__name__,
        }


@router.post("/tasks")
def create_todo_task(request: CreateTodoTaskRequest):
    service, error = _todo_service_for_link_code(request.link_code)

    if error:
        return error

    try:
        task = service.create_task(
            title=request.title,
            due_datetime=request.due_datetime,
            description=request.description,
            reminder_minutes=request.reminder_minutes,
        )

        return {
            "success": True,
            "message": "할 일이 생성되었습니다.",
            "task": _simplify_task(task),
        }

    except requests.HTTPError as exc:
        return _graph_error_response(exc)
    except Exception as exc:
        return {
            "success": False,
            "code": "INTERNAL_ERROR",
            "message": str(exc),
            "error_type": type(exc).__name__,
        }


@router.patch("/tasks/complete")
def complete_todo_task(request: CompleteTodoTaskRequest):
    service, error = _todo_service_for_link_code(request.link_code)

    if error:
        return error

    try:
        task = service.complete_task(
            list_id=request.list_id,
            task_id=request.task_id,
        )

        return {
            "success": True,
            "message": "할 일이 완료 처리되었습니다.",
            "task": _simplify_task(task) if isinstance(task, dict) else task,
        }

    except requests.HTTPError as exc:
        return _graph_error_response(exc)
    except Exception as exc:
        return {
            "success": False,
            "code": "INTERNAL_ERROR",
            "message": str(exc),
            "error_type": type(exc).__name__,
        }