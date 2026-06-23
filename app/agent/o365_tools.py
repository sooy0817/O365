from app.agent.tools.calendar_tools import create_calendar_tools
from app.agent.tools.formatters import (
    format_event,
    format_notification_rule,
    format_todo,
    to_kst,
)
from app.agent.tools.lists_tools import create_lists_tools
from app.agent.tools.notification_tools import create_notification_tools
from app.agent.tools.todo_tools import _validate_graph_id, create_todo_tools


def get_tools_for_user(
    user_id: str,
    access_token: str,
):
    calendar_tools = create_calendar_tools(
        user_id=user_id,
        access_token=access_token,
    )
    todo_tools = create_todo_tools(
        user_id=user_id,
        access_token=access_token,
    )
    notification_tools = create_notification_tools(user_id=user_id)
    lists_tools = create_lists_tools(access_token=access_token)

    return [
        calendar_tools["get_today_events"],
        calendar_tools["get_tomorrow_events"],
        calendar_tools["get_this_week_events"],
        calendar_tools["check_calendar_conflicts"],
        calendar_tools["create_calendar_event"],
        calendar_tools["force_create_calendar_event"],
        todo_tools["get_todo_lists"],
        todo_tools["get_today_todos"],
        todo_tools["create_todo"],
        todo_tools["complete_todo"],
        todo_tools["delete_todo"],
        notification_tools["get_notification_rules"],
        notification_tools["create_notification_rule"],
        notification_tools["disable_notification_by_time"],
        notification_tools["disable_notification_by_title"],
        lists_tools["get_joined_teams"],
        lists_tools["get_team_lists"],
        lists_tools["get_list_items"],
        calendar_tools["get_calendar_events_between"],
    ]


__all__ = [
    "_validate_graph_id",
    "format_event",
    "format_notification_rule",
    "format_todo",
    "get_tools_for_user",
    "to_kst",
]
