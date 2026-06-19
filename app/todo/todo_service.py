from datetime import datetime, timedelta

from app.graph.graph_client import GraphClient


class TodoService:
    def __init__(self, access_token: str | None = None):
        self.client = GraphClient(access_token=access_token)
        self.timezone = "Asia/Seoul"

    def get_lists(self):
        res = self.client.get("/me/todo/lists")
        res.raise_for_status()
        return res.json().get("value", [])

    def get_default_list(self):
        lists = self.get_lists()

        if not lists:
            raise RuntimeError("Microsoft To Do 목록을 찾을 수 없습니다.")

        for todo_list in lists:
            if todo_list.get("wellknownListName") == "defaultList":
                return todo_list

        return lists[0]

    def create_task(
        self,
        title: str,
        due_datetime: datetime,
        description: str = "",
        reminder_minutes: int | None = None,
        list_id: str | None = None,
    ):
        if list_id is None:
            list_id = self.get_default_list()["id"]

        payload = {
            "title": title,
            "body": {
                "content": description,
                "contentType": "text",
            },
            "dueDateTime": {
                "dateTime": due_datetime.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": self.timezone,
            },
        }

        if reminder_minutes is not None:
            reminder_datetime = due_datetime - timedelta(minutes=reminder_minutes)

            payload["isReminderOn"] = True
            payload["reminderDateTime"] = {
                "dateTime": reminder_datetime.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": self.timezone,
            }

        print("CREATE TODO TASK PAYLOAD:", payload)

        res = self.client.post(
            f"/me/todo/lists/{list_id}/tasks",
            json=payload,
        )
        res.raise_for_status()

        task = res.json()
        task["_list_id"] = list_id

        return task

    def complete_task(self, list_id: str, task_id: str):
        payload = {
            "status": "completed",
        }

        res = self.client.patch(
            f"/me/todo/lists/{list_id}/tasks/{task_id}",
            json=payload,
        )
        res.raise_for_status()

        return res.json() if res.text else {"success": True}

    def delete_task(self, list_id: str, task_id: str):
        res = self.client.delete(
            f"/me/todo/lists/{list_id}/tasks/{task_id}",
        )
        res.raise_for_status()

        return {"success": True}