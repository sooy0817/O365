from app.calendar.calendar_service import CalendarService
from app.todo.todo_service import TodoService


class CalendarCompletionService:
    def __init__(self, access_token: str, ms_user_id: str):
        self.calendar_service = CalendarService(
            access_token=access_token,
            ms_user_id=ms_user_id,
        )
        self.todo_service = TodoService(
            access_token=access_token,
            ms_user_id=ms_user_id,
        )

    def get_today_events_by_completion(self, completed: bool) -> list[dict]:
        events = self.calendar_service.get_today_events()
        tasks = self.todo_service.get_today_tasks()
        task_status_by_title = {
            self._normalize_title(task.get("title")): task.get("status")
            for task in tasks
            if task.get("title")
        }

        return [
            event
            for event in events
            if self._matches_completion(
                event=event,
                task_status_by_title=task_status_by_title,
                completed=completed,
            )
        ]

    @staticmethod
    def _normalize_title(value: str | None) -> str:
        return (value or "").strip().casefold()

    def _matches_completion(
        self,
        event: dict,
        task_status_by_title: dict[str, str | None],
        completed: bool,
    ) -> bool:
        status = task_status_by_title.get(
            self._normalize_title(event.get("subject"))
        )
        is_completed = status == "completed"
        return is_completed if completed else not is_completed

