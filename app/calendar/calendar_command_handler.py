from datetime import datetime

from app.auth.ms_graph_token_service import acquire_access_token
from app.calendar.calendar_service import CalendarService
from app.calendar.calendar_schema import Attendee


def _parse_datetime(value: str | None):
    if value is None:
        return None
    return datetime.fromisoformat(value)


def _parse_attendees(value):
    if value is None:
        return None

    return [
        Attendee(
            email=item["email"],
            name=item.get("name"),
            type=item.get("type", "required"),
        )
        for item in value
    ]


def route_calendar_command(command: str, params: dict):
    link_code = params.get("link_code")

    if link_code:
        access_token, error = acquire_access_token(link_code=link_code)

        if error:
            return error

        service = CalendarService(access_token=access_token)
    else:
        service = CalendarService()

    if command == "list_events":
        top = params.get("top", 10)
        events = service.get_this_week_events()
        return events[:top]

    if command == "create_event":
        attendees = _parse_attendees(params.get("attendees")) or []

        return service.create_event(
            title=params.get("title") or params["subject"],
            start=_parse_datetime(params["start"]),
            end=_parse_datetime(params["end"]),
            description=params.get("description", ""),
            attendees=attendees,
        )

    if command == "update_event":
        attendees = None
        if "attendees" in params:
            attendees = _parse_attendees(params.get("attendees")) or []

        return service.update_event(
            event_id=params["event_id"],
            title=params.get("title") or params.get("subject"),
            description=params.get("description"),
            start=_parse_datetime(params.get("start")),
            end=_parse_datetime(params.get("end")),
            attendees=attendees,
        )

    if command == "delete_event":
        return service.delete_event(params["event_id"])

    raise ValueError(f"Unknown calendar command: {command}")
