import asyncio
from datetime import datetime

from app.db.database import SessionLocal
from app.notification.notification_rule_repository import NotificationRuleRepository
from app.notification.notification_service import NotificationService


DAY_CODE_MAP = {
    0: "MON",
    1: "TUE",
    2: "WED",
    3: "THU",
    4: "FRI",
    5: "SAT",
    6: "SUN",
}


async def run_notification_tick():
    now = datetime.now()
    current_time = now.time().replace(second=0, microsecond=0)
    day_code = DAY_CODE_MAP[now.weekday()]

    db = SessionLocal()

    try:
        rule_repo = NotificationRuleRepository(db)
        service = NotificationService(db)

        rules = rule_repo.find_active_rules_by_time(
            target_time=current_time,
            day_code=day_code,
        )

        for rule in rules:
            try:
                await service.send_by_rule(rule)
            except Exception as e:
                print(
                    f"[Notification Error] "
                    f"user_id={rule.user_id}, "
                    f"rule_type={rule.rule_type}, "
                    f"error={e}"
                )

    finally:
        db.close()


def run_notification_tick_sync():
    asyncio.run(run_notification_tick())