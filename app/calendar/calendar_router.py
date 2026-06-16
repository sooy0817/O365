from datetime import datetime
from fastapi import APIRouter
from pydantic import BaseModel
from app.calendar.calendar_service import CalendarService

router = APIRouter(prefix="/calendar", tags=["calendar"])


class CreateEventRequest(BaseModel):
    title: str
    start: datetime
    end: datetime
    body: str = ""


class UpdateEventRequest(BaseModel):
    title: str | None = None
    body: str | None = None
    start: datetime | None = None
    end: datetime | None = None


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
    events = service.get_events_between(start, end)
    return {"events": events}

@router.post("/events")
def create_event(request: CreateEventRequest):
    service = CalendarService()
    event = service.create_event(
        title=request.title,
        start=request.start,
        end=request.end,
        body=request.body,
    )
    return {"event": event}


@router.patch("/events/{event_id}")
def update_event(event_id: str, request: UpdateEventRequest):
    service = CalendarService()
    event = service.update_event(
        event_id=event_id,
        title=request.title,
        body=request.body,
        start=request.start,
        end=request.end,
    )
    return {"event": event}


@router.delete("/events/{event_id}")
def delete_event(event_id: str):
    service = CalendarService()
    return service.delete_event(event_id)


class BulkCreateEventRequest(BaseModel):
    events: list[CreateEventRequest]


@router.post("/events/bulk")
def bulk_create_events(request: BulkCreateEventRequest):
    service = CalendarService()

    created_events = []

    for event_request in request.events:
        event = service.create_event(
            title=event_request.title,
            start=event_request.start,
            end=event_request.end,
            body=event_request.body,
        )
        created_events.append(event)

    return {
        "count": len(created_events),
        "events": created_events,
    }