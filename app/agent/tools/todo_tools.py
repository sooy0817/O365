from datetime import datetime
from typing import Optional

from langchain.tools import tool

from app.agent.o365_response import build_tool_response
from app.agent.tools.formatters import format_todo
from app.todo.todo_service import TodoService


TODO_EXECUTION_TOOL_NAMES = {"create_todo", "complete_todo", "delete_todo"}
TODO_AGENT_TOOL_NAMES = (
    "get_todo_lists",
    "get_today_todos",
    "prepare_create_todo",
    "prepare_complete_todo",
    "prepare_delete_todo",
)


def _validate_graph_id(list_id: str, task_id: str):
    if list_id.strip().isdigit() or task_id.strip().isdigit():
        raise ValueError(
            "list_id/task_id에 선택지 번호가 들어왔습니다. "
            "사용자가 '1번', '2번'처럼 말한 경우에는 get_today_todos 결과에서 "
            "해당 번호의 실제 list_id와 id 값을 찾아서 호출해야 합니다."
        )


def create_todo_tools(user_id: str, access_token: str) -> dict[str, object]:
    @tool
    def get_todo_lists() -> str:
        """Microsoft To Do 목록을 조회한다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        lists = service.get_lists()

        return build_tool_response(
            type_="todo_lists",
            title="To Do 목록",
            data={
                "lists": lists,
            },
        )

    @tool
    def get_today_todos() -> str:
        """
        오늘 마감인 Microsoft To Do 작업을 조회한다.
        완료/삭제 요청에서 사용자가 번호로 선택하면 이 결과의 list_id와 id를 사용해야 한다.
        """
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        tasks = service.get_today_tasks()

        return build_tool_response(
            type_="todo_list",
            title="오늘 마감 작업",
            data={
                "tasks": [format_todo(task) for task in tasks],
            },
        )

    @tool
    def create_todo(
        title: str,
        due_datetime: str,
        description: str = "",
        reminder_minutes: Optional[int] = None,
    ) -> str:
        """Microsoft To Do 작업을 생성한다. 사용자가 명확히 승인한 뒤에만 호출한다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        task = service.create_task(
            title=title,
            due_datetime=datetime.fromisoformat(due_datetime),
            description=description,
            reminder_minutes=reminder_minutes,
        )

        return build_tool_response(
            type_="todo_created",
            title="To Do 작업 생성 완료",
            data={
                "task": format_todo(task),
            },
        )

    @tool
    def complete_todo(list_id: str, task_id: str) -> str:
        """
        Microsoft To Do 작업을 완료 처리한다.
        list_id와 task_id는 Microsoft Graph가 반환한 실제 ID여야 한다.
        """
        _validate_graph_id(list_id, task_id)

        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        result = service.complete_task(
            list_id=list_id,
            task_id=task_id,
        )

        return build_tool_response(
            type_="todo_completed",
            title="To Do 작업 완료",
            data={
                "result": result,
            },
        )

    @tool
    def delete_todo(list_id: str, task_id: str) -> str:
        """
        Microsoft To Do 작업을 삭제한다.
        list_id와 task_id는 Microsoft Graph가 반환한 실제 ID여야 한다.
        """
        _validate_graph_id(list_id, task_id)

        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        result = service.delete_task(
            list_id=list_id,
            task_id=task_id,
        )

        return build_tool_response(
            type_="todo_deleted",
            title="To Do 작업 삭제 완료",
            data={
                "result": result,
            },
        )

    @tool
    def prepare_create_todo(
        title: str,
        due_datetime: str,
        description: str = "",
        reminder_minutes: Optional[int] = None,
    ) -> str:
        """To Do 생성 내용을 검증하고 사용자 승인용 payload를 만든다."""
        datetime.fromisoformat(due_datetime)
        arguments = {
            "title": title,
            "due_datetime": due_datetime,
            "description": description,
            "reminder_minutes": reminder_minutes,
        }
        return build_tool_response(
            type_="todo_confirm_required",
            title="To Do 생성 확인",
            message="이 내용으로 To Do를 생성할까요?",
            data={
                "operation": "create",
                "task": arguments,
                "pending_action": {
                    "action": "create_todo",
                    "arguments": arguments,
                },
            },
        )

    @tool
    def prepare_complete_todo(
        list_id: str,
        task_id: str,
        title: str = "",
    ) -> str:
        """선택한 To Do 완료 작업의 사용자 승인용 payload를 만든다."""
        _validate_graph_id(list_id, task_id)
        arguments = {"list_id": list_id, "task_id": task_id}
        return build_tool_response(
            type_="todo_confirm_required",
            title="To Do 완료 확인",
            message=f"'{title or task_id}' 작업을 완료 처리할까요?",
            data={
                "operation": "complete",
                "task": {"title": title, **arguments},
                "pending_action": {
                    "action": "complete_todo",
                    "arguments": arguments,
                },
            },
        )

    @tool
    def prepare_delete_todo(
        list_id: str,
        task_id: str,
        title: str = "",
    ) -> str:
        """선택한 To Do 삭제 작업의 사용자 승인용 payload를 만든다."""
        _validate_graph_id(list_id, task_id)
        arguments = {"list_id": list_id, "task_id": task_id}
        return build_tool_response(
            type_="todo_confirm_required",
            title="To Do 삭제 확인",
            message=f"'{title or task_id}' 작업을 삭제할까요?",
            data={
                "operation": "delete",
                "task": {"title": title, **arguments},
                "pending_action": {
                    "action": "delete_todo",
                    "arguments": arguments,
                },
            },
        )

    return {
        "get_todo_lists": get_todo_lists,
        "get_today_todos": get_today_todos,
        "create_todo": create_todo,
        "complete_todo": complete_todo,
        "delete_todo": delete_todo,
        "prepare_create_todo": prepare_create_todo,
        "prepare_complete_todo": prepare_complete_todo,
        "prepare_delete_todo": prepare_delete_todo,
    }


def get_todo_tools_for_user(user_id: str, access_token: str) -> list[object]:
    tools = create_todo_tools(user_id, access_token)
    return [tools[name] for name in TODO_AGENT_TOOL_NAMES]
