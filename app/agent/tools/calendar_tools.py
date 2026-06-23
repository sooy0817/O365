from datetime import datetime, timedelta
from typing import Optional

from langchain.tools import tool

from app.agent.o365_response import build_tool_response
from app.agent.tools.formatters import format_event, to_kst
from app.calendar.calendar_completion_service import CalendarCompletionService
from app.calendar.calendar_schema import Attendee
from app.calendar.calendar_service import CalendarService


CALENDAR_AGENT_TOOL_NAMES = [
    "get_today_events",
    "get_tomorrow_events",
    "get_this_week_events",
    "get_calendar_events_between",
    "get_today_events_by_completion_status",
    "check_calendar_conflicts",
]

CALENDAR_EXECUTION_TOOL_NAMES = {
    "create_calendar_event",
    "force_create_calendar_event",
}


def create_calendar_tools(user_id: str, access_token: str) -> dict[str, object]:
    @tool
    def get_today_events() -> str:
        """오늘 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_today_events()

        return build_tool_response(
            type_="calendar_list",
            title="오늘 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def get_tomorrow_events() -> str:
        """내일 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_tomorrow_events()

        return build_tool_response(
            type_="calendar_list",
            title="내일 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def get_this_week_events() -> str:
        """이번 주 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_this_week_events()

        return build_tool_response(
            type_="calendar_list",
            title="이번 주 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def get_today_events_by_completion_status(completed: bool) -> str:
        """
        오늘 일정 중 연결된 Microsoft To Do 완료 상태에 맞는 일정만 조회한다.
        완료된 일정은 completed=true, 미완료 일정은 completed=false로 호출한다.
        """
        service = CalendarCompletionService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_today_events_by_completion(completed=completed)
        status_label = "완료된" if completed else "미완료"

        return build_tool_response(
            type_="calendar_list",
            title=f"오늘 {status_label} 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def get_calendar_events_between(
        start: str,
        end: str,
    ) -> str:
        """
        특정 기간의 Outlook Calendar 일정을 조회한다.
        """
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        events = service.get_events_between(
            start=datetime.fromisoformat(start),
            end=datetime.fromisoformat(end),
        )

        return build_tool_response(
            type_="calendar_list",
            title=f"{start} ~ {end} 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def check_calendar_conflicts(
        title: str,
        start: str,
        end: Optional[str] = None,
        description: str = "",
        attendees: Optional[list[str]] = None,
    ) -> str:
        """
        Outlook Calendar 일정 생성 전에 충돌 여부만 확인한다.
        실제 일정은 생성하지 않는다.
        """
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

        result = service.check_conflicts(
            title=title,
            start=start_dt,
            end=end_dt,
            description=description,
            attendees=attendee_objs,
        )

        return build_tool_response(
            type_="calendar_conflict",
            title="일정 충돌 확인",
            data={
                "status": result["status"],
                "event": {
                    "title": result["title"],
                    "start": result["start"],
                    "end": result["end"],
                    "description": result["description"],
                    "attendees": result["attendees"],
                },
                "conflicts": [
                    {
                        "subject": item.get("subject"),
                        "start": to_kst(item.get("start", {})),
                        "end": to_kst(item.get("end", {})),
                    }
                    for item in result["conflicts"]
                ],
            },
        )

    @tool
    def create_calendar_event(
        title: str,
        start: str,
        end: Optional[str] = None,
        description: str = "",
        attendees: Optional[list[str]] = None,
    ) -> str:
        """
        Outlook Calendar 일정을 생성하고 To Do도 함께 생성한다.
        사용자가 명확히 승인한 뒤에만 호출한다.
        충돌 일정이 있으면 생성하지 않고 CONFLICT를 반환한다.
        """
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

        conflicts = service.find_conflicting_events(
            start=start_dt,
            end=end_dt,
        )

        if conflicts:
            return build_tool_response(
                type_="calendar_conflict",
                title="일정 충돌",
                message="이미 해당 시간대에 일정이 있습니다.",
                success=False,
                data={
                    "status": "CONFLICT",
                    "event": {
                        "title": title,
                        "start": start,
                        "end": end,
                        "description": description,
                        "attendees": attendees,
                    },
                    "conflicts": [
                        {
                            "subject": item.get("subject"),
                            "start": to_kst(item.get("start", {})),
                            "end": to_kst(item.get("end", {})),
                        }
                        for item in conflicts
                    ],
                },
            )

        event = service.create_event(
            title=title,
            start=start_dt,
            end=end_dt,
            description=description,
            attendees=attendee_objs,
            create_todo=True,
        )

        return build_tool_response(
            type_="calendar_event_created",
            title="일정 생성 완료",
            data={
                "event": format_event(event),
            },
        )

    @tool
    def force_create_calendar_event(
        title: str,
        start: str,
        end: Optional[str] = None,
        description: str = "",
        attendees: Optional[list[str]] = None,
    ) -> str:
        """
        충돌 일정이 있어도 강제로 생성한다.
        사용자가 명확히 승인한 경우에만 호출한다.
        """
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

        return build_tool_response(
            type_="calendar_event_created",
            title="일정 생성 완료 (강제)",
            data={
                "event": format_event(event),
            },
        )

    return {
        "get_today_events": get_today_events,
        "get_tomorrow_events": get_tomorrow_events,
        "get_this_week_events": get_this_week_events,
        "get_today_events_by_completion_status": (
            get_today_events_by_completion_status
        ),
        "get_calendar_events_between": get_calendar_events_between,
        "check_calendar_conflicts": check_calendar_conflicts,
        "create_calendar_event": create_calendar_event,
        "force_create_calendar_event": force_create_calendar_event,
    }


def get_calendar_tools_for_user(user_id: str, access_token: str) -> list[object]:
    tools = create_calendar_tools(
        user_id=user_id,
        access_token=access_token,
    )
    return [tools[name] for name in CALENDAR_AGENT_TOOL_NAMES]
