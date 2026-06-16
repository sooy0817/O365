"""Todo task schemas and data models"""

from typing import Optional
from datetime import datetime


def create_task_payload(
    title: str,
    body: Optional[str] = None,
    due_date: Optional[datetime] = None,
    importance: str = "normal"
):
    payload = {
        "title": title,
        "importance": importance,
    }
    
    if body:
        payload["body"] = {
            "content": body,
            "contentType": "text"
        }
    
    if due_date:
        payload["dueDateTime"] = {
            "dateTime": due_date.isoformat(),
            "timeZone": "Asia/Seoul"
        }
    
    return payload
