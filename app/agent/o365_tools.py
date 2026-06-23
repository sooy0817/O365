from datetime import datetime, timedelta, time
from typing import Optional

from langchain.tools import tool

from app.calendar.calendar_service import CalendarService
from app.todo.todo_service import TodoService
from app.db.database import SessionLocal
from app.notification.notification_rule_repository import NotificationRuleRepository
from app.calendar.calendar_schema import Attendee
from app.lists.lists_service import ListsService
from app.agent.o365_response import build_tool_response



def to_kst(graph_time: dict) -> Optional[str]:
    value = graph_time.get("dateTime")
    timezone = graph_time.get("timeZone")

    if not value:
        return None

    clean = value.split(".")[0]
    dt = datetime.fromisoformat(clean)

    if timezone == "UTC":
        dt += timedelta(hours=9)

    return dt.strftime("%Y-%m-%d %H:%M")


def format_event(event: dict) -> dict:
    return {
        "id": event.get("id"),
        "title": event.get("subject", "제목 없음"),
        "start": to_kst(event.get("start", {})),
        "end": to_kst(event.get("end", {})),
        "location": event.get("location", {}).get("displayName"),
        "bodyPreview": event.get("bodyPreview"),
        "webLink": event.get("webLink"),
    }


def format_todo(task: dict) -> dict:
    return {
        "id": task.get("id"),
        "list_id": task.get("_list_id"),
        "list_name": task.get("_list_name"),
        "title": task.get("title", "제목 없음"),
        "status": task.get("status"),
        "due": to_kst(task.get("dueDateTime", {})),
        "body": task.get("body", {}).get("content"),
    }


def format_notification_rule(rule) -> dict:
    return {
        "id": rule.id,
        "rule_type": rule.rule_type,
        "title": rule.title,
        "send_time": rule.send_time.strftime("%H:%M"),
        "timezone": rule.timezone,
        "days_of_week": rule.days_of_week,
        "channel": rule.channel,
        "is_active": rule.is_active,
        "is_default": getattr(rule, "is_default", False),
    }





def _validate_graph_id(list_id: str, task_id: str):
    if list_id.strip().isdigit() or task_id.strip().isdigit():
        raise ValueError(
            "list_id/task_id에 선택지 번호가 들어왔습니다. "
            "사용자가 '1번', '2번'처럼 말한 경우에는 get_today_todos 결과에서 "
            "해당 번호의 실제 list_id와 id 값을 찾아서 호출해야 합니다."
        )


def get_tools_for_user(
    user_id: str,
    access_token: str,
):
    @tool
    def get_today_events() -> str:
        """오늘 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_today_events()
        
        return build_tool_response(
            type_="calendar_list",
            title="오늘 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def get_tomorrow_events() -> str:
        """내일 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_tomorrow_events()
        
        return build_tool_response(
            type_="calendar_list",
            title="내일 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def get_this_week_events() -> str:
        """이번 주 Outlook Calendar 일정을 조회한다."""
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        events = service.get_this_week_events()
        
        return build_tool_response(
            type_="calendar_list",
            title="이번 주 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def get_calendar_events_between(
        start: str,
        end: str,
    ) -> str:
        """
        특정 기간의 Outlook Calendar 일정을 조회한다.
        """

        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        events = service.get_events_between(
            start=datetime.fromisoformat(start),
            end=datetime.fromisoformat(end),
        )

        return build_tool_response(
            type_="calendar_list",
            title=f"{start} ~ {end} 일정",
            data={
                "events": [format_event(event) for event in events],
            },
        )

    @tool
    def check_calendar_conflicts(
        title: str,
        start: str,
        end: Optional[str] = None,
        description: str = "",
        attendees: Optional[list[str]] = None,
    ) -> str:
        """
        Outlook Calendar 일정 생성 전에 충돌 여부만 확인한다.
        실제 일정은 생성하지 않는다.
        """
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end) if end else start_dt + timedelta(hours=1)

        attendee_objs = [
            Attendee(email=email)
            for email in attendees
        ] if attendees else None

        result = service.check_conflicts(
            title=title,
            start=start_dt,
            end=end_dt,
            description=description,
            attendees=attendee_objs,
        )

        return build_tool_response(
            type_="calendar_conflict",
            title="일정 충돌 확인",
            data={
                "status": result["status"],
                "event": {
                    "title": result["title"],
                    "start": result["start"],
                    "end": result["end"],
                    "description": result["description"],
                    "attendees": result["attendees"],
                },
                "conflicts": [
                    {
                        "subject": item.get("subject"),
                        "start": to_kst(item.get("start", {})),
                        "end": to_kst(item.get("end", {})),
                    }
                    for item in result["conflicts"]
                ],
            },
        )

    @tool
    def create_calendar_event(
        title: str,
        start: str,
        end: Optional[str] = None,
        description: str = "",
        attendees: Optional[list[str]] = None,
    ) -> str:
        """
        Outlook Calendar 일정을 생성하고 To Do도 함께 생성한다.
        사용자가 명확히 승인한 뒤에만 호출한다.
        충돌 일정이 있으면 생성하지 않고 CONFLICT를 반환한다.
        """
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end) if end else start_dt + timedelta(hours=1)

        attendee_objs = [
            Attendee(email=email)
            for email in attendees
        ] if attendees else None

        conflicts = service.find_conflicting_events(
            start=start_dt,
            end=end_dt,
        )

        if conflicts:
            return build_tool_response(
                type_="calendar_conflict",
                title="일정 충돌",
                message="이미 해당 시간대에 일정이 있습니다.",
                success=False,
                data={
                    "status": "CONFLICT",
                    "event": {
                        "title": title,
                        "start": start,
                        "end": end,
                        "description": description,
                        "attendees": attendees,
                    },
                    "conflicts": [
                        {
                            "subject": item.get("subject"),
                            "start": to_kst(item.get("start", {})),
                            "end": to_kst(item.get("end", {})),
                        }
                        for item in conflicts
                    ],
                },
            )

        event = service.create_event(
            title=title,
            start=start_dt,
            end=end_dt,
            description=description,
            attendees=attendee_objs,
            create_todo=True,
        )

        return build_tool_response(
            type_="calendar_event_created",
            title="일정 생성 완료",
            data={
                "event": format_event(event),
            },
        )

    @tool
    def force_create_calendar_event(
        title: str,
        start: str,
        end: Optional[str] = None,
        description: str = "",
        attendees: Optional[list[str]] = None,
    ) -> str:
        """
        충돌 일정이 있어도 강제로 생성한다.
        사용자가 명확히 승인한 경우에만 호출한다.
        """
        service = CalendarService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end) if end else start_dt + timedelta(hours=1)

        attendee_objs = [
            Attendee(email=email)
            for email in attendees
        ] if attendees else None

        event = service.create_event(
            title=title,
            start=start_dt,
            end=end_dt,
            description=description,
            attendees=attendee_objs,
            create_todo=True,
        )

        return build_tool_response(
            type_="calendar_event_created",
            title="일정 생성 완료 (강제)",
            data={
                "event": format_event(event),
            },
        )

    @tool
    def get_todo_lists() -> str:
        """Microsoft To Do 목록을 조회한다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        lists = service.get_lists()
        
        return build_tool_response(
            type_="todo_lists",
            title="To Do 목록",
            data={
                "lists": lists,
            },
        )

    @tool
    def get_today_todos() -> str:
        """
        오늘 마감인 Microsoft To Do 작업을 조회한다.
        완료/삭제 요청에서 사용자가 번호로 선택하면 이 결과의 list_id와 id를 사용해야 한다.
        """
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )
        tasks = service.get_today_tasks()
        
        return build_tool_response(
            type_="todo_list",
            title="오늘 마감 작업",
            data={
                "tasks": [format_todo(task) for task in tasks],
            },
        )

    @tool
    def create_todo(
        title: str,
        due_datetime: str,
        description: str = "",
        reminder_minutes: Optional[int] = None,
    ) -> str:
        """Microsoft To Do 작업을 생성한다. 사용자가 명확히 승인한 뒤에만 호출한다."""
        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        task = service.create_task(
            title=title,
            due_datetime=datetime.fromisoformat(due_datetime),
            description=description,
            reminder_minutes=reminder_minutes,
        )

        return build_tool_response(
            type_="todo_created",
            title="To Do 작업 생성 완료",
            data={
                "task": format_todo(task),
            },
        )

    @tool
    def complete_todo(list_id: str, task_id: str) -> str:
        """
        Microsoft To Do 작업을 완료 처리한다.
        list_id와 task_id는 Microsoft Graph가 반환한 실제 ID여야 한다.
        """
        _validate_graph_id(list_id, task_id)

        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        result = service.complete_task(
            list_id=list_id,
            task_id=task_id,
        )

        return build_tool_response(
            type_="todo_completed",
            title="To Do 작업 완료",
            data={
                "result": result,
            },
        )

    @tool
    def delete_todo(list_id: str, task_id: str) -> str:
        """
        Microsoft To Do 작업을 삭제한다.
        list_id와 task_id는 Microsoft Graph가 반환한 실제 ID여야 한다.
        """
        _validate_graph_id(list_id, task_id)

        service = TodoService(
            access_token=access_token,
            ms_user_id=user_id,
        )

        result = service.delete_task(
            list_id=list_id,
            task_id=task_id,
        )

        return build_tool_response(
            type_="todo_deleted",
            title="To Do 작업 삭제 완료",
            data={
                "result": result,
            },
        )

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



    lists_service = ListsService(access_token)

    @tool
    def get_joined_teams():
        """
        사용자가 속한 Microsoft Teams 팀 목록을 조회한다.
        """
        teams = lists_service.get_joined_teams()
        
        return build_tool_response(
            type_="teams_list",
            title="참여 중인 Teams 목록",
            data={
                "teams": teams,
            },
        )

    @tool
    def get_team_lists(team_name: str):
        """
        특정 Teams 팀에 연결된 Microsoft Lists/SharePoint 목록들을 조회한다.
        예: team_name='금융AI팀'
        """
        result = lists_service.get_team_lists(team_name)
        
        return build_tool_response(
            type_="team_lists",
            title=f"{team_name} Lists 목록",
            data=result,
        )

    @tool
    def get_list_items(team_name: str, list_name: str, top: int = 20):
        """
        특정 Teams 팀의 Microsoft Lists 목록 항목들을 조회한다.
        예: team_name='금융AI팀', list_name='목록'
        """
        result = lists_service.get_list_items(
            team_name=team_name,
            list_name=list_name,
            top=top,
        )
        
        return build_tool_response(
            type_="list_items",
            title=f"{team_name} - {list_name} 항목",
            data=result,
        )

    return [
        get_today_events,
        get_tomorrow_events,
        get_this_week_events,
        check_calendar_conflicts,
        create_calendar_event,
        force_create_calendar_event,
        get_todo_lists,
        get_today_todos,
        create_todo,
        complete_todo,
        delete_todo,
        get_notification_rules,
        create_notification_rule,
        disable_notification_by_time,
        disable_notification_by_title,
        get_joined_teams,
        get_team_lists,
        get_list_items,
        get_calendar_events_between,
    ]