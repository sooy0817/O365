"""Todo command routing and execution"""

from typing import Dict, Any
from app.todo.todo_service import get_headers
import requests


def route_todo_command(command: str, params: Dict[str, Any]):
    """Route todo commands to appropriate handlers"""
    
    if command == "list_tasks":
        return list_tasks(params.get("list_id"))
    elif command == "create_task":
        return create_task(params)
    elif command == "update_task":
        return update_task(params)
    elif command == "delete_task":
        return delete_task(params)
    else:
        raise ValueError(f"Unknown todo command: {command}")


def list_tasks(list_id: str = None):
    headers = get_headers()
    if list_id:
        url = f"https://graph.microsoft.com/v1.0/me/todo/lists/{list_id}/tasks"
    else:
        url = "https://graph.microsoft.com/v1.0/me/todo/lists"
    
    res = requests.get(url, headers=headers)
    return res.json()


def create_task(params: Dict[str, Any]):
    list_id = params.pop("list_id")
    headers = get_headers()
    res = requests.post(
        f"https://graph.microsoft.com/v1.0/me/todo/lists/{list_id}/tasks",
        headers=headers,
        json=params,
    )
    return res.json()


def update_task(params: Dict[str, Any]):
    list_id = params.pop("list_id")
    task_id = params.pop("task_id")
    headers = get_headers()
    res = requests.patch(
        f"https://graph.microsoft.com/v1.0/me/todo/lists/{list_id}/tasks/{task_id}",
        headers=headers,
        json=params,
    )
    return res.json()


def delete_task(params: Dict[str, Any]):
    list_id = params["list_id"]
    task_id = params["task_id"]
    headers = get_headers()
    res = requests.delete(
        f"https://graph.microsoft.com/v1.0/me/todo/lists/{list_id}/tasks/{task_id}",
        headers=headers,
    )
    return {"status_code": res.status_code}
