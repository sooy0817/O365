"""Test calendar CRUD operations"""

from datetime import datetime, timedelta
import sys
sys.path.insert(0, '.')

from app.calendar.calendar_router import list_events, create_event, update_event, delete_event


if __name__ == "__main__":
    print("Testing Calendar CRUD...")
    
    # List events
    print("\n=== Listing Events ===")
    events = list_events()
    for event in events.get("value", [])[:5]:
        print(f"Subject: {event['subject']}")
        print(f"ID: {event['id'][:50]}...")
        print("-" * 50)
    
    # Create event example (uncomment to test)
    # print("\n=== Creating Event ===")
    # start = datetime.now() + timedelta(hours=1)
    # end = start + timedelta(hours=1)
    # event_data = {
    #     "subject": "Test Event",
    #     "start": {"dateTime": start.isoformat(), "timeZone": "Asia/Seoul"},
    #     "end": {"dateTime": end.isoformat(), "timeZone": "Asia/Seoul"},
    # }
    # result = create_event(event_data)
    # print(f"Created: {result.get('id')}")
