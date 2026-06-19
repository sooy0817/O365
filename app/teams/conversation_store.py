from typing import Dict, Any

_CONVERSATIONS: Dict[str, Any] = {}


def save_conversation_reference(user_id: str, reference: Any) -> None:
    _CONVERSATIONS[user_id] = reference
    print(f"[Teams] conversation saved: {user_id}")


def get_conversation_reference(user_id: str) -> Any | None:
    return _CONVERSATIONS.get(user_id)


def get_all_conversations() -> Dict[str, Any]:
    return _CONVERSATIONS