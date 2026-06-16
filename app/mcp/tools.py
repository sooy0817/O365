"""MCP tool definitions and metadata"""

from typing import Dict, Any, List


TOOL_DEFINITIONS = [
    {
        "name": "list_calendar_events",
        "description": "List upcoming calendar events",
        "parameters": {
            "top": {
                "type": "integer",
                "description": "Number of events to return",
                "default": 10
            }
        }
    },
    {
        "name": "create_calendar_event",
        "description": "Create a new calendar event",
        "parameters": {
            "subject": {
                "type": "string",
                "description": "Event title",
                "required": True
            },
            "start": {
                "type": "string",
                "description": "Start datetime (ISO format)",
                "required": True
            },
            "end": {
                "type": "string",
                "description": "End datetime (ISO format)",
                "required": True
            },
            "body": {
                "type": "string",
                "description": "Event description"
            }
        }
    },
    {
        "name": "list_todo_tasks",
        "description": "List todo tasks",
        "parameters": {
            "list_id": {
                "type": "string",
                "description": "Todo list ID"
            }
        }
    },
    {
        "name": "send_email",
        "description": "Send an email message",
        "parameters": {
            "to_recipients": {
                "type": "array",
                "description": "List of recipient email addresses",
                "required": True
            },
            "subject": {
                "type": "string",
                "description": "Email subject",
                "required": True
            },
            "body": {
                "type": "string",
                "description": "Email body content",
                "required": True
            }
        }
    }
]


def get_tool_definition(tool_name: str) -> Dict[str, Any]:
    """Get definition for a specific tool"""
    for tool in TOOL_DEFINITIONS:
        if tool["name"] == tool_name:
            return tool
    raise ValueError(f"Tool not found: {tool_name}")


def list_all_tools() -> List[Dict[str, Any]]:
    """Get all tool definitions"""
    return TOOL_DEFINITIONS
