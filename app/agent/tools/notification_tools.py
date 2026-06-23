from datetime import time
from typing import Optional

from langchain.tools import tool

from app.agent.o365_response import build_tool_response
from app.agent.tools.formatters import format_notification_rule
from app.db.database import SessionLocal
from app.notification.notification_rule_repository import NotificationRuleRepository


def create_notification_tools(user_id: str) -> dict[str, object]:
    @tool
    def get_notification_rules() -> str:
        """사용자의 Teams 알림 설정을 조회한다."""
        db = SessionLocal()

        try:
            repo = NotificationRuleRepository(db)
            rules = repo.find_by_user_id(user_id)

            return build_tool_response(
                type_="notification_list",
                title="알림 설정 목록",
                data={
                    "rules": [format_notification_rule(rule) for rule in rules],
                },
            )

        finally:
            db.close()

    @tool
    def create_notification_rule(
        rule_type: str,
        title: str,
        send_time: str,
        days_of_week: Optional[str] = None,
        channel: str = "TEAMS",
    ) -> str:
        """
        사용자의 Teams 알림 설정을 생성한다.

        예:
        - 매일 오후 1시에 남은 일정 알려줘
          rule_type=DAILY_SUMMARY
          title=오늘 일정 요약
          send_time=13:00

        days_of_week:
        - None이면 매일
        - 평일이면 MON,TUE,WED,THU,FRI
        - 토요일이면 SAT
        """
        db = SessionLocal()

        try:
            repo = NotificationRuleRepository(db)

            hour, minute = send_time.split(":")
            parsed_time = time(int(hour), int(minute))

            rule = repo.create_rule(
                user_id=user_id,
                rule_type=rule_type,
                title=title,
                send_time=parsed_time,
                days_of_week=days_of_week,
                channel=channel,
                is_default=False,
            )

            return build_tool_response(
                type_="notification_created",
                title="알림 설정 생성 완료",
                data={
                    "rule": format_notification_rule(rule),
                },
            )

        finally:
            db.close()

    @tool
    def disable_notification_by_time(send_time: str) -> str:
        """
        특정 시간의 Teams 알림을 끈다.
        예: "8시45분 알림 꺼줘", "오후 1시 알림 끄기"
        send_time은 HH:MM 형식이다.
        """
        db = SessionLocal()

        try:
            repo = NotificationRuleRepository(db)

            hour, minute = send_time.split(":")
            parsed_time = time(int(hour), int(minute))

            rules = repo.find_active_by_time(
                user_id=user_id,
                send_time=parsed_time,
            )

            if not rules:
                return build_tool_response(
                    type_="notification_disabled",
                    title="알림 비활성화 실패",
                    message=f"{send_time} 알림을 찾을 수 없습니다.",
                    success=False,
                )

            disabled = repo.deactivate_rules(rules)

            return build_tool_response(
                type_="notification_disabled",
                title="알림 비활성화 완료",
                message=f"{send_time} 알림 {len(disabled)}개를 껐습니다.",
                data={
                    "disabled_rules": [
                        format_notification_rule(rule)
                        for rule in disabled
                    ],
                },
            )

        finally:
            db.close()

    @tool
    def disable_notification_by_title(keyword: str) -> str:
        """
        제목/이름으로 Teams 알림을 끈다.
        예: "오늘 일정 알림 꺼줘", "점심 알림 끄기"
        """
        db = SessionLocal()

        try:
            repo = NotificationRuleRepository(db)

            rules = repo.find_active_by_title_keyword(
                user_id=user_id,
                keyword=keyword,
            )

            if not rules:
                return build_tool_response(
                    type_="notification_disabled",
                    title="알림 비활성화 실패",
                    message=f"'{keyword}' 알림을 찾을 수 없습니다.",
                    success=False,
                )

            disabled = repo.deactivate_rules(rules)

            return build_tool_response(
                type_="notification_disabled",
                title="알림 비활성화 완료",
                message=f"'{keyword}' 알림 {len(disabled)}개를 껐습니다.",
                data={
                    "disabled_rules": [
                        format_notification_rule(rule)
                        for rule in disabled
                    ],
                },
            )

        finally:
            db.close()

    return {
        "get_notification_rules": get_notification_rules,
        "create_notification_rule": create_notification_rule,
        "disable_notification_by_time": disable_notification_by_time,
        "disable_notification_by_title": disable_notification_by_title,
    }

