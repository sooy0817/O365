"""Calendar schemas and Graph API payload builders"""

from datetime import datetime
from typing import Optional, Literal, Any

from pydantic import BaseModel, Field


class Attendee(BaseModel):
    email: str = Field(..., description="참석자 이메일 주소")
    name: Optional[str] = Field(None, description="참석자 이름")
    type: Literal["required", "optional", "resource"] = Field(
        "required",
        description="참석자 유형",
    )


class CreateEventRequest(BaseModel):
    link_code: str
    title: str
    start: datetime
    end: datetime
    description: str = ""
    attendees: list[Attendee] = Field(default_factory=list)
    reminder_minutes: int | None = None
    create_todo: bool = True


class UpdateEventRequest(BaseModel):
    link_code: str
    event_id: str
    title: Optional[str] = None
    description: Optional[str] = None
    start: Optional[datetime] = None
    end: Optional[datetime] = None
    attendees: Optional[list[Attendee]] = None
    reminder_minutes: int | None = None


class DeleteEventRequest(BaseModel):
    link_code: str
    event_id: str


class BulkEventItem(BaseModel):
    title: str
    start: datetime
    end: datetime
    description: str = ""
    attendees: list[Attendee] = Field(default_factory=list)
    reminder_minutes: int | None = None
    create_todo: bool = True


class BulkCreateEventRequest(BaseModel):
    link_code: str
    events: list[BulkEventItem]


class CalendarFormResponse(BaseModel):
    message: str
    template: dict
    example: dict


class CreateEventResponse(BaseModel):
    success: bool
    message: str | None = None
    event_id: str | None = None
    subject: str | None = None
    start: str | None = None
    end: str | None = None
    event: dict[str, Any] | None = None
    code: str | None = None
    error_type: str | None = None


class EventTodoMappingRequest(BaseModel):
    link_code: str
    event_id: str

    

def build_attendees_payload(attendees: list[Attendee] | None) -> list[dict]:
    if not attendees:
        return []

    return [
        {
            "emailAddress": {
                "address": attendee.email,
                "name": attendee.name or attendee.email,
            },
            "type": attendee.type,
        }
        for attendee in attendees
    ]


def create_event_payload(
    subject: str,
    start: datetime,
    end: datetime,
    description: str = "",
    attendees: list[Attendee] | None = None,
    reminder_minutes: int | None = None,
    timezone: str = "Asia/Seoul",
) -> dict:
    payload = {
        "subject": subject,
        "body": {
            "contentType": "HTML",
            "content": description,
        },
        "start": {
            "dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "timeZone": timezone,
        },
        "end": {
            "dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"),
            "timeZone": timezone,
        },
    }

    if attendees:
        payload["attendees"] = build_attendees_payload(attendees)

    if reminder_minutes is not None:
        payload["isReminderOn"] = True
        payload["reminderMinutesBeforeStart"] = reminder_minutes

    return payload


def update_event_payload(
    title: str | None = None,
    description: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    attendees: list[Attendee] | None = None,
    reminder_minutes: int | None = None,
    timezone: str = "Asia/Seoul",
) -> dict:
    payload = {}

    if title is not None:
        payload["subject"] = title

    if description is not None:
        payload["body"] = {
            "contentType": "HTML",
            "content": description,
        }

    if start is not None:
        payload["start"] = {
            "dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "timeZone": timezone,
        }

    if end is not None:
        payload["end"] = {
            "dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"),
            "timeZone": timezone,
        }

    if attendees is not None:
        payload["attendees"] = build_attendees_payload(attendees)

    if reminder_minutes is not None:
        payload["isReminderOn"] = True
        payload["reminderMinutesBeforeStart"] = reminder_minutes

    return payload