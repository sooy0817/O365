from datetime import datetime

from fastapi import APIRouter

from app.calendar.calendar_service import CalendarService
from app.calendar.calendar_schema import (
    CreateEventRequest,
    UpdateEventRequest,
    BulkCreateEventRequest,
    CalendarFormResponse,
)

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.get("/today")
def get_today_events():
    service = CalendarService()
    return {"events": service.get_today_events()}


@router.get("/tomorrow")
def get_tomorrow_events():
    service = CalendarService()
    return {"events": service.get_tomorrow_events()}


@router.get("/week")
def get_this_week_events():
    service = CalendarService()
    return {"events": service.get_this_week_events()}


@router.get("/range")
def get_events_range(start: datetime, end: datetime):
    service = CalendarService()
    return {"events": service.get_events_between(start, end)}


@router.post("/events")
def create_event(request: CreateEventRequest):
    service = CalendarService()

    event = service.create_event(
        title=request.title,
        start=request.start,
        end=request.end,
        description=request.description,
        attendees=request.attendees,
        reminder_minutes=request.reminder_minutes,
        create_todo=request.create_todo,
    )

    return {"event": event}


@router.patch("/events/{event_id}")
def update_event(event_id: str, request: UpdateEventRequest):
    service = CalendarService()

    event = service.update_event(
        event_id=event_id,
        title=request.title,
        description=request.description,
        start=request.start,
        end=request.end,
        attendees=request.attendees,
        reminder_minutes=request.reminder_minutes,
    )

    return {"event": event}


@router.delete("/events/{event_id}")
def delete_event(event_id: str):
    service = CalendarService()
    return service.delete_event(event_id)


@router.post("/events/bulk")
def bulk_create_events(request: BulkCreateEventRequest):
    service = CalendarService()

    created_events = []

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
        created_events.append(event)

    return {
        "count": len(created_events),
        "events": created_events,
    }

    
@router.get("/form", response_model=CalendarFormResponse)
def get_calendar_form():
    service = CalendarService()
    return service.get_calendar_form()