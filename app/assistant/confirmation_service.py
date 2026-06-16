"""User confirmation service for sensitive operations"""

from typing import Dict, Any


class ConfirmationService:
    """Handles user confirmations for sensitive operations"""
    
    def requires_confirmation(self, intent: str, command: str) -> bool:
        """Check if command requires user confirmation"""
        
        sensitive_operations = {
            "calendar": ["delete_event"],
            "todo": ["delete_task"],
            "mail": ["send_mail", "delete_message"],
        }
        
        return command in sensitive_operations.get(intent, [])
    
    def format_confirmation_message(
        self, 
        intent: str, 
        command: str, 
        params: Dict[str, Any]
    ) -> str:
        """Format a confirmation message for the user"""
        
        if command == "delete_event":
            return f"일정을 삭제하시겠습니까? (ID: {params.get('event_id')})"
        elif command == "send_mail":
            return f"메일을 전송하시겠습니까? (받는사람: {params.get('to_recipients')})"
        elif command == "delete_task":
            return f"할일을 삭제하시겠습니까? (ID: {params.get('task_id')})"
        
        return f"{command} 작업을 실행하시겠습니까?"
