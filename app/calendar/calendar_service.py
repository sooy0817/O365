from datetime import datetime, timedelta

from app.auth.ms_graph_token_service import acquire_access_token
from app.graph.graph_client import GraphClient
from app.calendar.calendar_schema import (
    Attendee,
    create_event_payload,
    update_event_payload,
    build_attendees_payload,
)
from app.todo.todo_service import TodoService
from app.db.database import SessionLocal
from app.db.repositories.calendar_todo_repository import CalendarTodoRepository


class CalendarService:
    def __init__(
        self,
        access_token: str | None = None,
        ms_user_id: str | None = None,
        link_code: str | None = None,
    ):
        self.ms_user_id = ms_user_id
        self.link_code = link_code
        self.timezone = "Asia/Seoul"

        if access_token is None:
            access_token, error = acquire_access_token(
                ms_user_id=ms_user_id,
                link_code=link_code,
            )

            if error:
                raise PermissionError(error)

        self.client = GraphClient(access_token=access_token)

    def _parse_graph_datetime(self, graph_time: dict) -> datetime:
        value = graph_time.get("dateTime")
        timezone = graph_time.get("timeZone")

        if not value:
            raise ValueError("Graph dateTime 값이 없습니다.")

        clean = value.split(".")[0]
        dt = datetime.fromisoformat(clean)

        if timezone == "UTC":
            dt += timedelta(hours=9)

        return dt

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

    def check_conflicts(
        self,
        title: str,
        start: datetime,
        end: datetime,
        description: str = "",
        attendees: list[Attendee] | None = None,
    ):
        conflicts = self.find_conflicting_events(
            start=start,
            end=end,
        )

        return {
            "success": True,
            "status": "CONFLICT" if conflicts else "AVAILABLE",
            "title": title,
            "start": start.strftime("%Y-%m-%d %H:%M"),
            "end": end.strftime("%Y-%m-%d %H:%M"),
            "description": description,
            "attendees": [
                attendee.email for attendee in attendees
            ] if attendees else [],
            "conflicts": conflicts,
        }

    def find_conflicting_events(
        self,
        start: datetime,
        end: datetime,
    ):
        events = self.get_events_between(
            start=start - timedelta(days=1),
            end=end + timedelta(days=1),
        )

        conflicts = []

        for event in events:
            event_start = self._parse_graph_datetime(event["start"])
            event_end = self._parse_graph_datetime(event["end"])

            print("[CONFLICT CHECK]")
            print("target:", start, "~", end)
            print("event :", event.get("subject"), event_start, "~", event_end)

            if event_start < end and event_end > start:
                conflicts.append(event)

        return conflicts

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

        print("CREATE EVENT PAYLOAD:", payload)

        res = self.client.post("/me/events", json=payload)
        res.raise_for_status()

        event = res.json()

        if create_todo:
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
                    user_id=self.ms_user_id
                    or event["organizer"]["emailAddress"]["address"],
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

    def update_event_attendees(
        self,
        event_id: str,
        attendees: list[Attendee],
    ):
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