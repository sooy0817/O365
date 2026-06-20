from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.db.database import SessionLocal
from app.notification.notification_rule_repository import NotificationRuleRepository
from app.teams.teams_service import send_my_schedule_summary_message


scheduler = AsyncIOScheduler(timezone="Asia/Seoul")


DAY_CODE_MAP = {
    0: "MON",
    1: "TUE",
    2: "WED",
    3: "THU",
    4: "FRI",
    5: "SAT",
    6: "SUN",
}


async def run_due_notification_rules():
    now = datetime.now().replace(second=0, microsecond=0)
    current_time = now.time()
    day_code = DAY_CODE_MAP[now.weekday()]

    print("===== NOTIFICATION SCHEDULER TICK =====")
    print("[Teams Scheduler] now:", now)
    print("[Teams Scheduler] current_time:", current_time)
    print("[Teams Scheduler] day_code:", day_code)

    db = SessionLocal()

    try:
        repo = NotificationRuleRepository(db)

        rules = repo.find_active_rules_by_time(
            target_time=current_time,
            day_code=day_code,
        )

        print("[Teams Scheduler] due rules count:", len(rules))

        for rule in rules:
            try:
                print(
                    "[Teams Scheduler] send rule:",
                    {
                        "rule_id": rule.id,
                        "user_id": rule.user_id,
                        "rule_type": rule.rule_type,
                        "title": rule.title,
                        "send_time": str(rule.send_time),
                    },
                )

                if rule.rule_type == "DAILY_SUMMARY":
                    result = await send_my_schedule_summary_message(
                        user_id=rule.user_id,
                        base_time=now,
                        rule_type=rule.rule_type,
                        rule_title=rule.title,
                    )

                    print("[Teams Scheduler] send result:", result)

                else:
                    print(
                        "[Teams Scheduler] unsupported rule_type:",
                        rule.rule_type,
                    )

            except Exception as e:
                print(
                    f"[Teams Scheduler] failed rule_id={rule.id}, user_id={rule.user_id}:",
                    repr(e),
                )

    finally:
        db.close()


def start_teams_scheduler():
    print("===== Scheduler Started =====")

    if scheduler.running:
        print("[Teams Scheduler] already running")
        return

    scheduler.add_job(
        run_due_notification_rules,
        IntervalTrigger(minutes=1),
        id="teams_notification_rule_runner",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.start()
    print("[Teams Scheduler] started")