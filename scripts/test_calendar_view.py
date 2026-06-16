from app.calendar.calendar_service import CalendarService

service = CalendarService()

events = service.get_today_events()

print("조회된 일정 수:", len(events))

if not events:
    print("오늘 일정이 없습니다.")

for event in events:
    print("=" * 50)
    print("제목:", event.get("subject"))
    print("시작:", event.get("start", {}).get("dateTime"))
    print("종료:", event.get("end", {}).get("dateTime"))
    print("ID:", event.get("id"))