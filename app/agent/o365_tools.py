import json
from datetime import datetime, timedelta, time
from typing import Optional

from langchain.tools import tool

from app.calendar.calendar_service import CalendarService
from app.todo.todo_service import TodoService
from app.db.database import SessionLocal
from app.notification.notification_rule_repository import NotificationRuleRepository
from app.calendar.calendar_schema import Attendee


def to_kst(graph_time: dict) -> Optional[str]:
    value = graph_time.get("dateTime")
    timezone = graph_time.get("timeZone")

    if not value:
        return None

    clean = value.split(".")[0]
    dt = datetime.fromisoformat(clean)

    if timezone == "UTC":
        dt += timedelta(hours=9)

    return dt.strftime("%Y-%m-%d %H:%M")


def format_event(event: dict) -> dict:
    return {
        "id": event.get("id"),
        "subject": event.get("subject", "제목 없음"),
        "start": to_kst(event.get("start", {})),
        "end": to_kst(event.get("end", {})),
        "location": event.get("location", {}).get("displayName"),
        "bodyPreview": event.get("bodyPreview"),
        "webLink": event.get("webLink"),
    }


def format_todo(task: dict) -> dict:
    return {
        "id": task.get("id"),
        "list_id": task.get("_list_id"),
        "list_name": task.get("_list_name"),
        "title": task.get("title", "제목 없음"),
        "status": task.get("status"),
        "due": to_kst(task.get("dueDateTime", {})),
        "body": task.get("body", {}).get("content"),
    }


def to_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def get_tools_for_user(
    user_id: str,
    access_token: str,
):
    @tool
    def get_today_events() -> str:
        """오늘 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_today_events()
        return to_json([format_event(event) for event in events])

    @tool
    def get_tomorrow_events() -> str:
        """내일 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_tomorrow_events()
        return to_json([format_event(event) for event in events])

    @tool
    def get_this_week_events() -> str:
        """이번 주 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_this_week_events()
        return to_json([format_event(event) for event in events])

    @tool
    def create_calendar_event(
        title: str,
        start: str,
        end: Optional[str] = None,
        description: str = "",
        attendees: Optional[list[str]] = None,
    ) -> str:
        """Outlook Calendar 일정을 생성하고 To Do도 함께 생성한다. 참석자 이메일도 추가할 수 있다. 사용자가 명확히 승인한 뒤에만 호출한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end) if end else start_dt + timedelta(hours=1)

        attendee_objs = [
            Attendee(email=email)
            for email in attendees
        ] if attendees else None

        event = service.create_event(
            title=title,
            start=start_dt,
            end=end_dt,
            description=description,
            attendees=attendee_objs,
            create_todo=True,
        )

        return to_json(format_event(event))

    @tool
    def get_todo_lists() -> str:
        """Microsoft To Do 목록을 조회한다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        return to_json(service.get_lists())

    @tool
    def get_today_todos() -> str:
        """오늘 마감인 Microsoft To Do 작업을 조회한다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        tasks = service.get_today_tasks()
        return to_json([format_todo(task) for task in tasks])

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

        return to_json(format_todo(task))

    @tool
    def complete_todo(list_id: str, task_id: str) -> str:
        """Microsoft To Do 작업을 완료 처리한다. list_id와 task_id가 필요하다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        return to_json(service.complete_task(list_id=list_id, task_id=task_id))

    @tool
    def delete_todo(list_id: str, task_id: str) -> str:
        """Microsoft To Do 작업을 삭제한다. 사용자가 명확히 승인한 뒤에만 호출한다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        return to_json(service.delete_task(list_id=list_id, task_id=task_id))

    @tool
    def get_notification_rules() -> str:
        """사용자의 Teams 알림 설정을 조회한다."""
        db = SessionLocal()
        try:
            repo = NotificationRuleRepository(db)
            rules = repo.find_by_user_id(user_id)

            return to_json([
                {
                    "id": rule.id,
                    "rule_type": rule.rule_type,
                    "title": rule.title,
                    "send_time": rule.send_time.strftime("%H:%M"),
                    "timezone": rule.timezone,
                    "days_of_week": rule.days_of_week,
                    "channel": rule.channel,
                    "is_active": rule.is_active,
                }
                for rule in rules
            ])
        finally:
            db.close()

    @tool
    def create_notification_rule(
        rule_type: str,
        title: str,
        send_time: str,
        days_of_week: Optional[str] = None,
        channel: str = "TEAMS",
    ) -> str:
        """사용자의 Teams 알림 설정을 생성한다."""
        db = SessionLocal()
        try:
            repo = NotificationRuleRepository(db)

            hour, minute = send_time.split(":")
            parsed_time = time(int(hour), int(minute))

            rule = repo.create_rule(
                user_id=user_id,
                rule_type=rule_type,
                title=title,
                send_time=parsed_time,
                days_of_week=days_of_week,
                channel=channel,
            )

            return to_json({
                "id": rule.id,
                "rule_type": rule.rule_type,
                "title": rule.title,
                "send_time": rule.send_time.strftime("%H:%M"),
                "timezone": rule.timezone,
                "days_of_week": rule.days_of_week,
                "channel": rule.channel,
                "is_active": rule.is_active,
            })
        finally:
            db.close()

    return [
        get_today_events,
        get_tomorrow_events,
        get_this_week_events,
        create_calendar_event,
        get_todo_lists,
        get_today_todos,
        create_todo,
        complete_todo,
        delete_todo,
        get_notification_rules,
        create_notification_rule,
    ]