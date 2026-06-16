"""Response handling for Microsoft Graph API"""

from typing import Any, Dict, Optional


class GraphResponse:
    def __init__(self, status_code: int, data: Dict[str, Any]):
        self.status_code = status_code
        self.data = data
        
    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300
    
    @property
    def error_message(self) -> Optional[str]:
        if not self.is_success and "error" in self.data:
            return self.data["error"].get("message")
        return None
    
    def get_value(self, default=None):
        """Get 'value' field from response (common in list responses)"""
        return self.data.get("value", default)
