from datetime import datetime, timedelta

from app.notification.notification_types import NotificationRuleType
from app.teams.teams_conversation_repository import TeamsConversationRepository
from app.teams.teams_service import send_teams_message
from app.calendar.calendar_service import CalendarService
from app.todo.todo_service import TodoService


class NotificationService:
    def __init__(self, db):
        self.db = db
        self.teams_repo = TeamsConversationRepository(db)

    async def send_by_rule(self, rule):
        message = await self.build_message(rule)

        if rule.channel == "TEAMS":
            target = self.teams_repo.find_by_user_id(rule.user_id)

            if not target:
                print(f"[Notification Skip] Teams target not found: {rule.user_id}")
                return

            await send_teams_message(target, message)

    async def build_message(self, rule) -> str:
        if rule.rule_type == NotificationRuleType.TODAY_SCHEDULE_SUMMARY:
            return await self.build_today_schedule_summary(rule.user_id)

        if rule.rule_type == NotificationRuleType.DAILY_PROGRESS_SUMMARY:
            return await self.build_daily_progress_summary(rule.user_id)

        if rule.rule_type == NotificationRuleType.TODO_DUE_SUMMARY:
            return await self.build_todo_due_summary(rule.user_id)

        if rule.rule_type == NotificationRuleType.UNFINISHED_TASK_REMINDER:
            return await self.build_unfinished_task_reminder(rule.user_id)

        if rule.rule_type == NotificationRuleType.TOMORROW_SCHEDULE_SUMMARY:
            return await self.build_tomorrow_schedule_summary(rule.user_id)

        return "알림 내용이 설정되지 않았습니다."

    async def build_today_schedule_summary(self, user_id: str) -> str:
        service = CalendarService(user_id=user_id)
        events = service.get_today_events()

        if not events:
            return "📅 오늘 예정된 일정이 없습니다."

        lines = ["📅 오늘 일정 요약입니다.", ""]

        for event in events:
            subject = event.get("subject", "제목 없음")
            start = event.get("start", {}).get("dateTime", "")
            end = event.get("end", {}).get("dateTime", "")

            start_text = self._format_time(start)
            end_text = self._format_time(end)

            lines.append(f"- {start_text}~{end_text} | {subject}")

        return "\n".join(lines)

    async def build_tomorrow_schedule_summary(self, user_id: str) -> str:
        service = CalendarService(user_id=user_id)
        events = service.get_tomorrow_events()

        if not events:
            return "📅 내일 예정된 일정이 없습니다."

        lines = ["📅 내일 일정 요약입니다.", ""]

        for event in events:
            subject = event.get("subject", "제목 없음")
            start = event.get("start", {}).get("dateTime", "")
            end = event.get("end", {}).get("dateTime", "")

            start_text = self._format_time(start)
            end_text = self._format_time(end)

            lines.append(f"- {start_text}~{end_text} | {subject}")

        return "\n".join(lines)

    async def build_daily_progress_summary(self, user_id: str) -> str:
        calendar_service = CalendarService(user_id=user_id)
        todo_service = TodoService(user_id=user_id)

        events = calendar_service.get_today_events()
        todos = todo_service.get_today_tasks()

        completed_events = self._filter_past_events(events)
        remaining_events = self._filter_remaining_events(events)

        completed_todos = [
            todo for todo in todos
            if todo.get("status") == "completed"
        ]

        remaining_todos = [
            todo for todo in todos
            if todo.get("status") != "completed"
        ]

        lines = ["📌 오늘 진행 현황입니다.", ""]

        lines.append("✅ 완료된 일정")
        if completed_events:
            for event in completed_events:
                lines.append(f"- {event.get('subject', '제목 없음')}")
        else:
            lines.append("- 완료된 일정이 없습니다.")

        lines.append("")
        lines.append("🕒 남은 일정")
        if remaining_events:
            for event in remaining_events:
                start = self._format_time(event.get("start", {}).get("dateTime", ""))
                lines.append(f"- {start} | {event.get('subject', '제목 없음')}")
        else:
            lines.append("- 남은 일정이 없습니다.")

        lines.append("")
        lines.append("✅ 완료한 To Do")
        if completed_todos:
            for todo in completed_todos:
                lines.append(f"- {todo.get('title', '제목 없음')}")
        else:
            lines.append("- 완료한 To Do가 없습니다.")

        lines.append("")
        lines.append("📝 남은 To Do")
        if remaining_todos:
            for todo in remaining_todos:
                lines.append(f"- {todo.get('title', '제목 없음')}")
        else:
            lines.append("- 남은 To Do가 없습니다.")

        return "\n".join(lines)

    async def build_todo_due_summary(self, user_id: str) -> str:
        todo_service = TodoService(user_id=user_id)
        todos = todo_service.get_today_tasks()

        due_todos = [
            todo for todo in todos
            if todo.get("status") != "completed"
        ]

        if not due_todos:
            return "✅ 오늘 마감인 미완료 To Do가 없습니다."

        lines = ["📝 오늘 마감인 To Do입니다.", ""]

        for todo in due_todos:
            lines.append(f"- {todo.get('title', '제목 없음')}")

        return "\n".join(lines)

    async def build_unfinished_task_reminder(self, user_id: str) -> str:
        todo_service = TodoService(user_id=user_id)
        todos = todo_service.get_today_tasks()

        unfinished = [
            todo for todo in todos
            if todo.get("status") != "completed"
        ]

        if not unfinished:
            return "✅ 오늘 남은 미완료 To Do가 없습니다."

        lines = ["⚠️ 아직 완료되지 않은 To Do가 있습니다.", ""]

        for todo in unfinished:
            lines.append(f"- {todo.get('title', '제목 없음')}")

        return "\n".join(lines)

    def _format_time(self, value: str) -> str:
        if not value:
            return "시간 없음"

        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%H:%M")
        except Exception:
            return value

    def _filter_past_events(self, events: list[dict]) -> list[dict]:
        now = datetime.now()

        result = []
        for event in events:
            end = event.get("end", {}).get("dateTime")
            if not end:
                continue

            try:
                end_dt = datetime.fromisoformat(end.replace("Z", "+00:00")).replace(tzinfo=None)
                if end_dt <= now:
                    result.append(event)
            except Exception:
                pass

        return result

    def _filter_remaining_events(self, events: list[dict]) -> list[dict]:
        now = datetime.now()

        result = []
        for event in events:
            end = event.get("end", {}).get("dateTime")
            if not end:
                continue

            try:
                end_dt = datetime.fromisoformat(end.replace("Z", "+00:00")).replace(tzinfo=None)
                if end_dt > now:
                    result.append(event)
            except Exception:
                pass

        return result