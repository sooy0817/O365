from app.calendar.calendar_service import CalendarService
from app.teams.teams_service import send_teams_message


def build_today_schedule_summary(events: list[dict]) -> str:
    if not events:
        return "📅 오늘 등록된 일정이 없습니다."

    lines = ["📅 오늘 일정 요약"]

    for event in events:
        title = event.get("subject", "제목 없음")
        start = event.get("start", {}).get("dateTime", "")
        end = event.get("end", {}).get("dateTime", "")

        start_time = start[11:16] if len(start) >= 16 else "-"
        end_time = end[11:16] if len(end) >= 16 else "-"

        lines.append(f"- {start_time} ~ {end_time} {title}")

    return "\n".join(lines)


async def send_my_today_schedule(user_id: str):
    events = CalendarService().get_today_events()
    message = build_today_schedule_summary(events)

    return await send_teams_message(
        user_id=user_id,
        text=message,
    )