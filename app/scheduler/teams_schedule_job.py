from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.teams.conversation_store import get_all_conversations
from app.teams.teams_service import send_teams_message
from app.calendar.calendar_service import CalendarService
from apscheduler.triggers.interval import IntervalTrigger

scheduler = AsyncIOScheduler(timezone="Asia/Seoul")


def format_today_schedule(events: list[dict]) -> str:
    if not events:
        return "오늘 일정은 없습니다."

    lines = ["오늘의 일정 요약입니다.\n"]

    for event in events:
        title = event.get("subject") or event.get("title") or "제목 없음"

        start = event.get("start", {})
        end = event.get("end", {})

        start_time = start.get("dateTime", "") if isinstance(start, dict) else ""
        end_time = end.get("dateTime", "") if isinstance(end, dict) else ""

        lines.append(f"- {title}")
        if start_time and end_time:
            lines.append(f"  {start_time[11:16]} ~ {end_time[11:16]}")

    return "\n".join(lines)


async def send_daily_schedule_summary():
    print("===== JOB TRIGGERED =====")
    conversations = get_all_conversations()

    if not conversations:
        print("[Teams Scheduler] 등록된 conversation 없음")
        return

    for user_id in conversations.keys():
        try:
            service = CalendarService()
            events = service.get_today_events()

            message = format_today_schedule(events)

            await send_teams_message(
                user_id=user_id,
                text=message,
            )

            print(f"[Teams Scheduler] sent daily summary: {user_id}")

        except Exception as e:
            print(f"[Teams Scheduler] failed for {user_id}: {e}")


def start_teams_scheduler():
    print("===== Scheduler Started =====")
    if scheduler.running:
        return

    # scheduler.add_job(
    #     send_daily_schedule_summary,
    #     CronTrigger(hour=13, minute=30, timezone="Asia/Seoul"),
    #     id="daily_teams_schedule_summary",
    #     replace_existing=True,
    # )
    scheduler.add_job(
        send_daily_schedule_summary,
        IntervalTrigger(minutes=1),
        id="daily_teams_schedule_summary",
        replace_existing=True,
    )

    scheduler.start()
    print("[Teams Scheduler] started")