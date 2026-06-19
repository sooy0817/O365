from datetime import time
from sqlalchemy.orm import Session

from app.db.models.notification_rule import NotificationRule


class NotificationRuleRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_rule(
        self,
        user_id: str,
        rule_type: str,
        title: str,
        send_time: time,
        timezone: str = "Asia/Seoul",
        days_of_week: str | None = None,
        channel: str = "TEAMS",
    ) -> NotificationRule:
        rule = NotificationRule(
            user_id=user_id,
            rule_type=rule_type,
            title=title,
            send_time=send_time,
            timezone=timezone,
            days_of_week=days_of_week,
            channel=channel,
            is_active=True,
        )

        self.db.add(rule)
        self.db.commit()
        self.db.refresh(rule)

        return rule

    def find_active_rules_by_time(
        self,
        target_time: time,
        day_code: str,
    ) -> list[NotificationRule]:
        rules = (
            self.db.query(NotificationRule)
            .filter(
                NotificationRule.is_active == True,
                NotificationRule.send_time == target_time,
            )
            .all()
        )

        return [
            rule
            for rule in rules
            if rule.days_of_week is None or day_code in rule.days_of_week.split(",")
        ]

    def find_by_user_id(self, user_id: str) -> list[NotificationRule]:
        return (
            self.db.query(NotificationRule)
            .filter(NotificationRule.user_id == user_id)
            .order_by(NotificationRule.send_time.asc())
            .all()
        )