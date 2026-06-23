from datetime import datetime, timedelta
from typing import Optional


def to_kst(graph_time: dict) -> Optional[str]:
    value = graph_time.get("dateTime")
    timezone = graph_time.get("timeZone")

    if not value:
        return None

    clean = value.split(".")[0]
    dt = datetime.fromisoformat(clean)

    if timezone == "UTC":
        dt += timedelta(hours=9)

    return dt.strftime("%Y-%m-%d %H:%M")


def format_event(event: dict) -> dict:
    return {
        "id": event.get("id"),
        "title": event.get("subject", "제목 없음"),
        "start": to_kst(event.get("start", {})),
        "end": to_kst(event.get("end", {})),
        "location": event.get("location", {}).get("displayName"),
        "bodyPreview": event.get("bodyPreview"),
        "webLink": event.get("webLink"),
    }


def format_todo(task: dict) -> dict:
    return {
        "id": task.get("id"),
        "list_id": task.get("_list_id"),
        "list_name": task.get("_list_name"),
        "title": task.get("title", "제목 없음"),
        "status": task.get("status"),
        "due": to_kst(task.get("dueDateTime", {})),
        "body": task.get("body", {}).get("content"),
    }


def format_notification_rule(rule) -> dict:
    return {
        "id": rule.id,
        "rule_type": rule.rule_type,
        "title": rule.title,
        "send_time": rule.send_time.strftime("%H:%M"),
        "timezone": rule.timezone,
        "days_of_week": rule.days_of_week,
        "channel": rule.channel,
        "is_active": rule.is_active,
        "is_default": getattr(rule, "is_default", False),
    }

