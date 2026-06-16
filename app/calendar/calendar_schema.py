"""Calendar event schemas and data models"""

from datetime import datetime
from typing import Optional


def create_event_payload(
    subject: str,
    start: datetime,
    end: datetime,
    content: str = "",
    timezone: str = "Asia/Seoul"
):
    return {
        "subject": subject,
        "body": {
            "contentType": "HTML",
            "content": content,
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
