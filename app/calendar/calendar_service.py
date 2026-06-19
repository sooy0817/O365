from datetime import datetime, timedelta

from app.graph.graph_client import GraphClient
from app.calendar.calendar_schema import (
    Attendee,
    create_event_payload,
    update_event_payload,
    build_attendees_payload
)
from app.todo.todo_service import TodoService
from app.db.database import SessionLocal
from app.db.repositories.calendar_todo_repository import CalendarTodoRepository

class CalendarService:
    def __init__(self, access_token: str | None = None):
        self.client = GraphClient(access_token=access_token)
        self.timezone = "Asia/Seoul"

    def get_events_between(self, start: datetime, end: datetime):
        params = {
            "startDateTime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "endDateTime": end.strftime("%Y-%m-%dT%H:%M:%S"),
            "$orderby": "start/dateTime",
            "$top": 50,
        }

        res = self.client.get("/me/calendarView", params=params)
        res.raise_for_status()
        return res.json()["value"]

    def get_today_events(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        return self.get_events_between(start, end)

    def get_tomorrow_events(self):
        start = (datetime.now() + timedelta(days=1)).replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        end = start + timedelta(days=1)
        return self.get_events_between(start, end)

    def get_this_week_events(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=7)
        return self.get_events_between(start, end)

    def create_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        description: str = "",
        attendees: list[Attendee] | None = None,
        reminder_minutes: int | None = None,
        create_todo: bool = True,

    ):
        payload = create_event_payload(
            subject=title,
            start=start,
            end=end,
            description=description,
            attendees=attendees,
            reminder_minutes=reminder_minutes,
            timezone=self.timezone,
        )

        res = self.client.post("/me/events", json=payload)
        print("CREATE EVENT PAYLOAD:", payload)
        res.raise_for_status()

        event = res.json()

        if create_todo:
            # ✅ CalendarService와 같은 access_token 사용
            todo_service = TodoService(access_token=self.client.access_token)

            task = todo_service.create_task(
                title=title,
                due_datetime=end,
                description=description,
                reminder_minutes=reminder_minutes,
            )

            db = SessionLocal()
            try:
                repo = CalendarTodoRepository(db)

                repo.save_mapping(
                    user_id=event["organizer"]["emailAddress"]["address"],
                    calendar_event_id=event["id"],
                    todo_list_id=task["_list_id"],
                    todo_task_id=task["id"],
                )
            finally:
                db.close()

            event["_todo_task"] = task

        return event


    def update_event(
        self,
        event_id: str,
        title: str | None = None,
        description: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        attendees: list[Attendee] | None = None,
        reminder_minutes: int | None = None,
    ):
        payload = update_event_payload(
            title=title,
            description=description,
            start=start,
            end=end,
            attendees=attendees,
            reminder_minutes=reminder_minutes,
            timezone=self.timezone,
        )

        encoded_id = self.client.encode_id(event_id)
        print("UPDATE EVENT PAYLOAD:", payload)

        res = self.client.patch(f"/me/events/{encoded_id}", json=payload)
        res.raise_for_status()

        return res.json() if res.text else {"success": True}

    def delete_event(self, event_id: str):
        encoded_id = self.client.encode_id(event_id)

        res = self.client.delete(f"/me/events/{encoded_id}")
        res.raise_for_status()

        return {"success": True}


    def update_event_attendees(self, event_id: str, attendees: list[Attendee]):
        payload = {
            "attendees": build_attendees_payload(attendees)
        }

        encoded_id = self.client.encode_id(event_id)

        print("UPDATE EVENT ATTENDEES PAYLOAD:", payload)

        res = self.client.patch(f"/me/events/{encoded_id}", json=payload)
        res.raise_for_status()

        return res.json() if res.text else {"success": True}


    def get_calendar_form(self):
        return {
            "message": "일정을 등록하려면 아래 정보를 알려주세요.",
            "template": {
                "title": "",
                "start": "",
                "end": "",
                "attendees": [],
                "description": "",
            },
            "example": {
                "title": "AI 2차 회의",
                "start": "2026-06-18 15:00",
                "end": "2026-06-18 16:00",
                "attendees": ["abc@datasolution.pro"],
                "description": "AI 프로젝트 진행 회의",
            },
        }
