pending_actions = {}


def save_pending_action(user_id: str, action: dict):
    pending_actions[user_id] = action


def get_pending_action(user_id: str) -> dict | None:
    return pending_actions.get(user_id)


def clear_pending_action(user_id: str):
    pending_actions.pop(user_id, None)