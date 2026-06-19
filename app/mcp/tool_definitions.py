"""MCP tool definitions and metadata"""

from typing import Dict, Any, List


ATTENDEES_PARAMETER = {
    "type": "array",
    "description": "List of calendar attendees",
    "items": {
        "type": "object",
        "properties": {
            "email": {
                "type": "string",
                "description": "Attendee email address",
            },
            "name": {
                "type": "string",
                "description": "Attendee display name",
            },
            "type": {
                "type": "string",
                "description": "Attendee type",
                "enum": ["required", "optional", "resource"],
                "default": "required",
            },
        },
        "required": ["email"],
    },
}


LINK_CODE_PARAMETER = {
    "type": "string",
    "description": "Account link code returned by /auth/start",
}


TOOL_DEFINITIONS = [
    {
        "name": "list_calendar_events",
        "description": "List upcoming calendar events",
        "parameters": {
            "link_code": LINK_CODE_PARAMETER,
            "top": {
                "type": "integer",
                "description": "Number of events to return",
                "default": 10,
            }
        },
    },
    {
        "name": "create_calendar_event",
        "description": "Create a new calendar event. Supports attendees invitation.",
        "parameters": {
            "link_code": LINK_CODE_PARAMETER,
            "subject": {
                "type": "string",
                "description": "Event title",
                "required": True,
            },
            "start": {
                "type": "string",
                "description": "Start datetime in ISO format",
                "required": True,
            },
            "end": {
                "type": "string",
                "description": "End datetime in ISO format",
                "required": True,
            },
            "description": {
                "type": "string",
                "description": "Event description",
            },
            "attendees": ATTENDEES_PARAMETER,
        },
    },
    {
        "name": "update_calendar_event",
        "description": "Update a calendar event. Supports attendees update.",
        "parameters": {
            "link_code": LINK_CODE_PARAMETER,
            "event_id": {
                "type": "string",
                "description": "Calendar event ID",
                "required": True,
            },
            "subject": {
                "type": "string",
                "description": "Updated event title",
            },
            "start": {
                "type": "string",
                "description": "Updated start datetime in ISO format",
            },
            "end": {
                "type": "string",
                "description": "Updated end datetime in ISO format",
            },
            "description": {
                "type": "string",
                "description": "Updated event description",
            },
            "attendees": ATTENDEES_PARAMETER,
        },
    },
    {
        "name": "delete_calendar_event",
        "description": "Delete a calendar event",
        "parameters": {
            "link_code": LINK_CODE_PARAMETER,
            "event_id": {
                "type": "string",
                "description": "Calendar event ID",
                "required": True,
            }
        },
    },
    {
        "name": "list_todo_tasks",
        "description": "List todo tasks",
        "parameters": {
            "list_id": {
                "type": "string",
                "description": "Todo list ID",
            }
        },
    },
    {
        "name": "send_email",
        "description": "Send an email message",
        "parameters": {
            "to_recipients": {
                "type": "array",
                "description": "List of recipient email addresses",
                "required": True,
            },
            "subject": {
                "type": "string",
                "description": "Email subject",
                "required": True,
            },
            "body": {
                "type": "string",
                "description": "Email body content",
                "required": True,
            },
        },
    },
]


def get_tool_definition(tool_name: str) -> Dict[str, Any]:
    for tool in TOOL_DEFINITIONS:
        if tool["name"] == tool_name:
            return tool

    raise ValueError(f"Tool not found: {tool_name}")


def list_all_tools() -> List[Dict[str, Any]]:
    return TOOL_DEFINITIONS
