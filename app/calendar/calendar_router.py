from datetime import datetime

from fastapi import APIRouter
import requests

from app.auth.auth_schema import CalendarActionResponse
from app.auth.link_code_service import auth_required_response
from app.auth.ms_graph_token_service import acquire_access_token
from app.calendar.calendar_service import CalendarService
from app.calendar.calendar_schema import (
    CreateEventRequest,
    UpdateEventRequest,
    DeleteEventRequest,
    BulkCreateEventRequest,
    CalendarFormResponse,
    CreateEventResponse,
    EventTodoMappingRequest,
)
from app.db.database import SessionLocal
from app.db.repositories.calendar_todo_repository import CalendarTodoRepository

router = APIRouter(prefix="/calendar", tags=["calendar"])


def _calendar_service_for_link_code(link_code: str | None):
    if not link_code:
        return None, auth_required_response()

    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        return None, error

    return CalendarService(access_token=access_token), None


def _simplify_event(event: dict):
    return {
        "id": event.get("id"),
        "subject": event.get("subject"),
        "start": event.get("start", {}).get("dateTime"),
        "end": event.get("end", {}).get("dateTime"),
        "timeZone": event.get("start", {}).get("timeZone"),
        "isAllDay": event.get("isAllDay"),
        "location": event.get("location", {}).get("displayName"),
        "attendees": [
            {
                "name": a.get("emailAddress", {}).get("name"),
                "email": a.get("emailAddress", {}).get("address"),
                "type": a.get("type"),
            }
            for a in event.get("attendees", [])
        ],
    }


def _events_response(events: list[dict], label: str = ""):
    simple_events = [_simplify_event(e) for e in events]
    count = len(simple_events)

    return {
        "success": True,
        "count": count,
        "message": (
            f"{label} 등록된 일정이 없습니다."
            if count == 0 and label
            else "등록된 일정이 없습니다."
            if count == 0
            else f"{label} {count}개의 일정이 있습니다."
            if label
            else f"{count}개의 일정이 있습니다."
        ),
        "events": simple_events,
    }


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


@router.get("/today", response_model=CalendarActionResponse)
def get_today_events(link_code: str):
    service, error = _calendar_service_for_link_code(link_code)
    if error:
        return error

    try:
        return _events_response(service.get_today_events(), "오늘")
    except requests.HTTPError as exc:
        return _graph_error_response(exc)


@router.get("/tomorrow", response_model=CalendarActionResponse)
def get_tomorrow_events(link_code: str):
    service, error = _calendar_service_for_link_code(link_code)
    if error:
        return error

    try:
        return _events_response(service.get_tomorrow_events(), "내일")
    except requests.HTTPError as exc:
        return _graph_error_response(exc)


@router.get("/week", response_model=CalendarActionResponse)
def get_this_week_events(link_code: str):
    service, error = _calendar_service_for_link_code(link_code)
    if error:
        return error

    try:
        return _events_response(service.get_this_week_events(), "이번 주")
    except requests.HTTPError as exc:
        return _graph_error_response(exc)


@router.get("/range", response_model=CalendarActionResponse)
def get_events_range(start: datetime, end: datetime, link_code: str):
    service, error = _calendar_service_for_link_code(link_code)
    if error:
        return error

    try:
        return _events_response(service.get_events_between(start, end), "해당 기간")
    except requests.HTTPError as exc:
        return _graph_error_response(exc)


@router.post("/events", response_model=CreateEventResponse)
def create_event(request: CreateEventRequest):
    service, error = _calendar_service_for_link_code(request.link_code)
    if error:
        return error

    try:
        event = service.create_event(
            title=request.title,
            start=request.start,
            end=request.end,
            description=request.description,
            attendees=request.attendees,
            reminder_minutes=request.reminder_minutes,
            create_todo=request.create_todo,
        )

        simple_event = _simplify_event(event)

        return {
            "success": True,
            "message": "일정이 생성되었습니다.",
            "event_id": event.get("id"),
            "subject": event.get("subject"),
            "start": event.get("start", {}).get("dateTime"),
            "end": event.get("end", {}).get("dateTime"),
            "event": simple_event,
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


@router.patch("/events")
def update_event(request: UpdateEventRequest):
    service, error = _calendar_service_for_link_code(request.link_code)
    if error:
        return error

    try:
        event = service.update_event(
            event_id=request.event_id,
            title=request.title,
            description=request.description,
            start=request.start,
            end=request.end,
            attendees=request.attendees,
            reminder_minutes=request.reminder_minutes,
        )

        return {
            "success": True,
            "message": "일정이 수정되었습니다.",
            "event": _simplify_event(event) if isinstance(event, dict) else event,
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


@router.post("/events/delete")
def delete_event(request: DeleteEventRequest):
    service, error = _calendar_service_for_link_code(request.link_code)
    if error:
        return error

    try:
        service.delete_event(request.event_id)

        return {
            "success": True,
            "message": "일정이 삭제되었습니다.",
            "event_id": request.event_id,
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


@router.post("/events/bulk")
def bulk_create_events(request: BulkCreateEventRequest):
    service, error = _calendar_service_for_link_code(request.link_code)
    if error:
        return error

    created_events = []

    try:
        for event_request in request.events:
            event = service.create_event(
                title=event_request.title,
                start=event_request.start,
                end=event_request.end,
                description=event_request.description,
                attendees=event_request.attendees,
                reminder_minutes=event_request.reminder_minutes,
                create_todo=event_request.create_todo,
            )
            created_events.append(_simplify_event(event))

        return {
            "success": True,
            "message": f"{len(created_events)}개의 일정이 생성되었습니다.",
            "count": len(created_events),
            "events": created_events,
        }

    except requests.HTTPError as exc:
        return _graph_error_response(exc)
    except Exception as exc:
        return {
            "success": False,
            "code": "INTERNAL_ERROR",
            "message": str(exc),
            "error_type": type(exc).__name__,
            "partial_success": len(created_events) > 0,
            "created_count": len(created_events),
        }


@router.get("/form", response_model=CalendarFormResponse)
def get_calendar_form(link_code: str):
    service, error = _calendar_service_for_link_code(link_code)
    if error:
        return error

    return service.get_calendar_form()

@router.post("/events/todo")
def get_event_todo_mapping(request: EventTodoMappingRequest):
    service, error = _calendar_service_for_link_code(request.link_code)

    if error:
        return error

    db = SessionLocal()
    try:
        # 현재 저장할 때 user_id를 organizer email로 넣고 있으므로
        # event를 조회해서 organizer email을 얻음
        event = service.client.get(
            f"/me/events/{service.client.encode_id(request.event_id)}"
        )
        event.raise_for_status()
        event_body = event.json()

        user_id = event_body["organizer"]["emailAddress"]["address"]

        mapping = CalendarTodoRepository(db).find_by_event_id(
            user_id=user_id,
            calendar_event_id=request.event_id,
        )

        if not mapping:
            return {
                "success": False,
                "code": "TODO_MAPPING_NOT_FOUND",
                "message": "이 일정에 연결된 To Do 작업을 찾을 수 없습니다.",
                "event_id": request.event_id,
            }

        return {
            "success": True,
            "event_id": request.event_id,
            "todo_list_id": mapping.todo_list_id,
            "todo_task_id": mapping.todo_task_id,
            "status": mapping.status,
            "sync_status": mapping.sync_status,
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
    finally:
        db.close()