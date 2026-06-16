from datetime import datetime, timedelta
from app.graph.graph_client import GraphClient


class CalendarService:
    def __init__(self):
        self.client = GraphClient()
        self.timezone = "Asia/Seoul"

    def get_events_between(self, start: datetime, end: datetime):
        params = {
            "startDateTime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "endDateTime": end.strftime("%Y-%m-%dT%H:%M:%S"),
            "$orderby": "start/dateTime",
            "$top": 50,
        }

        res = self.client.get("/me/calendarView", params=params)
        res.raise_for_status()
        return res.json()["value"]

    def get_today_events(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        return self.get_events_between(start, end)

    def get_tomorrow_events(self):
        start = (datetime.now() + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end = start + timedelta(days=1)
        return self.get_events_between(start, end)

    def get_this_week_events(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=7)
        return self.get_events_between(start, end)

    def create_event(self, title: str, start: datetime, end: datetime, body: str = ""):
        payload = {
            "subject": title,
            "body": {
                "contentType": "HTML",
                "content": body,
            },
            "start": {
                "dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": self.timezone,
            },
            "end": {
                "dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": self.timezone,
            },
        }

        res = self.client.post("/me/events", json=payload)
        res.raise_for_status()
        return res.json()

    def update_event(
        self,
        event_id: str,
        title: str | None = None,
        body: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ):
        payload = {}

        if title is not None:
            payload["subject"] = title

        if body is not None:
            payload["body"] = {
                "contentType": "HTML",
                "content": body,
            }

        if start is not None:
            payload["start"] = {
                "dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": self.timezone,
            }

        if end is not None:
            payload["end"] = {
                "dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": self.timezone,
            }

        encoded_id = self.client.encode_id(event_id)

        res = self.client.patch(f"/me/events/{encoded_id}", json=payload)
        res.raise_for_status()

        return res.json() if res.text else {"success": True}

    def delete_event(self, event_id: str):
        encoded_id = self.client.encode_id(event_id)

        res = self.client.delete(f"/me/events/{encoded_id}")
        res.raise_for_status()

        return {"success": True}