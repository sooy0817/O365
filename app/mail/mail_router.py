"""Mail command routing and execution"""

from typing import Dict, Any
from app.mail.mail_service import get_headers
import requests


def route_mail_command(command: str, params: Dict[str, Any]):
    """Route mail commands to appropriate handlers"""
    
    if command == "list_messages":
        return list_messages()
    elif command == "send_mail":
        return send_mail(params)
    elif command == "read_message":
        return read_message(params)
    else:
        raise ValueError(f"Unknown mail command: {command}")


def list_messages():
    headers = get_headers()
    res = requests.get(
        "https://graph.microsoft.com/v1.0/me/messages?$top=10",
        headers=headers,
    )
    return res.json()


def send_mail(params: Dict[str, Any]):
    headers = get_headers()
    payload = {
        "message": params,
        "saveToSentItems": "true"
    }
    res = requests.post(
        "https://graph.microsoft.com/v1.0/me/sendMail",
        headers=headers,
        json=payload,
    )
    return {"status_code": res.status_code}


def read_message(params: Dict[str, Any]):
    message_id = params["message_id"]
    headers = get_headers()
    res = requests.get(
        f"https://graph.microsoft.com/v1.0/me/messages/{message_id}",
        headers=headers,
    )
    return res.json()
