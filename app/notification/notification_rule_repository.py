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
        is_default: bool = False,
    ) -> NotificationRule:
        rule = NotificationRule(
            user_id=user_id,
            rule_type=rule_type,
            title=title,
            send_time=send_time.replace(second=0, microsecond=0),
            timezone=timezone,
            days_of_week=days_of_week,
            channel=channel,
            is_active=True,
            is_default=is_default,
        )

        self.db.add(rule)
        self.db.commit()
        self.db.refresh(rule)

        return rule

    def ensure_default_daily_summary_rule(
        self,
        user_id: str,
    ) -> NotificationRule:
        existing = (
            self.db.query(NotificationRule)
            .filter(
                NotificationRule.user_id == user_id,
                NotificationRule.rule_type == "DAILY_SUMMARY",
                NotificationRule.is_default == True,
                NotificationRule.channel == "TEAMS",
            )
            .first()
        )

        if existing:
            return existing

        return self.create_rule(
            user_id=user_id,
            rule_type="DAILY_SUMMARY",
            title="오늘 일정 요약",
            send_time=time(8, 45),
            timezone="Asia/Seoul",
            days_of_week="MON,TUE,WED,THU,FRI",
            channel="TEAMS",
            is_default=True,
        )

    def find_active_rules_by_time(
        self,
        target_time: time,
        day_code: str,
    ) -> list[NotificationRule]:
        normalized_time = target_time.replace(second=0, microsecond=0)

        rules = (
            self.db.query(NotificationRule)
            .filter(
                NotificationRule.is_active == True,
                NotificationRule.channel == "TEAMS",
                NotificationRule.send_time == normalized_time,
            )
            .all()
        )

        return [
            rule
            for rule in rules
            if rule.days_of_week is None
            or day_code in rule.days_of_week.split(",")
        ]

    def find_by_user_id(self, user_id: str) -> list[NotificationRule]:
        return (
            self.db.query(NotificationRule)
            .filter(NotificationRule.user_id == user_id)
            .order_by(NotificationRule.send_time.asc())
            .all()
        )

    def deactivate_rule(
        self,
        user_id: str,
        rule_id: int,
    ) -> NotificationRule | None:
        rule = (
            self.db.query(NotificationRule)
            .filter(
                NotificationRule.user_id == user_id,
                NotificationRule.id == rule_id,
            )
            .first()
        )

        if not rule:
            return None

        rule.is_active = False
        self.db.commit()
        self.db.refresh(rule)

        return rule

    def find_active_by_time(
        self,
        user_id: str,
        send_time: time,
    ) -> list[NotificationRule]:
        normalized_time = send_time.replace(second=0, microsecond=0)

        return (
            self.db.query(NotificationRule)
            .filter(
                NotificationRule.user_id == user_id,
                NotificationRule.send_time == normalized_time,
                NotificationRule.is_active == True,
                NotificationRule.channel == "TEAMS",
            )
            .order_by(NotificationRule.id.asc())
            .all()
        )


    def find_active_by_title_keyword(
        self,
        user_id: str,
        keyword: str,
    ) -> list[NotificationRule]:
        return (
            self.db.query(NotificationRule)
            .filter(
                NotificationRule.user_id == user_id,
                NotificationRule.title.ilike(f"%{keyword}%"),
                NotificationRule.is_active == True,
                NotificationRule.channel == "TEAMS",
            )
            .order_by(NotificationRule.send_time.asc())
            .all()
        )


    def deactivate_rules(
        self,
        rules: list[NotificationRule],
    ) -> list[NotificationRule]:
        for rule in rules:
            rule.is_active = False

        self.db.commit()

        for rule in rules:
            self.db.refresh(rule)

        return rules