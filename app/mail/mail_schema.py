"""Mail message schemas and data models"""

from typing import List, Optional


def create_message_payload(
    to_recipients: List[str],
    subject: str,
    body: str,
    cc_recipients: Optional[List[str]] = None,
    content_type: str = "HTML"
):
    message = {
        "subject": subject,
        "body": {
            "contentType": content_type,
            "content": body
        },
        "toRecipients": [
            {"emailAddress": {"address": email}} 
            for email in to_recipients
        ]
    }
    
    if cc_recipients:
        message["ccRecipients"] = [
            {"emailAddress": {"address": email}} 
            for email in cc_recipients
        ]
    
    return message
