from typing import Any

from pydantic import BaseModel


class AuthStartResponse(BaseModel):
    success: bool
    link_code: str
    login_url: str


class AuthStatusResponse(BaseModel):
    success: bool
    connected: bool
    link_code: str
    ms_user_id: str | None = None
    ms_email: str | None = None
    name: str | None = None
    login_url: str | None = None


class EventsResponse(BaseModel):
    success: bool = True
    count: int
    message: str
    events: list[dict[str, Any]]

class CalendarEventSummary(BaseModel):
    id: str | None = None
    subject: str | None = None
    start: str | None = None
    end: str | None = None
    timeZone: str | None = None
    isAllDay: bool | None = None
    location: str | None = None
    attendees: list[dict[str, str | None]] = []


class CalendarEventAttendee(BaseModel):
    name: str | None = None
    email: str | None = None
    type: str | None = None


class CalendarEventSummary(BaseModel):
    id: str | None = None
    subject: str | None = None
    start: str | None = None
    end: str | None = None
    timeZone: str | None = None
    isAllDay: bool | None = None
    location: str | None = None
    attendees: list[CalendarEventAttendee] = []

class CalendarActionResponse(BaseModel):
    success: bool
    count: int | None = None
    message: str | None = None
    events: list[CalendarEventSummary] = []
    code: str | None = None
    link_code: str | None = None
    status_code: int | None = None
    graph_response: str | None = None
    login_url: str | None = None

class ApiErrorResponse(BaseModel):
    success: bool
    code: str | None = None
    message: str | None = None
    link_code: str | None = None
    status_code: int | None = None
    graph_response: Any | None = None
    login_url: str | None = None


class GraphEventsResponse(BaseModel):
    value: list[dict[str, Any]] | None = None
    odata_context: str | None = None

    class Config:
        populate_by_name = True
