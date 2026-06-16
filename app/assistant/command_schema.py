"""Command schemas for assistant"""

from typing import Any, Dict, Optional
from dataclasses import dataclass


@dataclass
class Command:
    intent: str  # calendar, todo, mail
    action: str  # list, create, update, delete
    params: Dict[str, Any]
    requires_confirmation: bool = False


@dataclass
class CommandResult:
    success: bool
    data: Optional[Any] = None
    error: Optional[str] = None
