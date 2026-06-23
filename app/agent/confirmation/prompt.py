from app.agent.contracts import PendingAction


def build_confirmation_prompt(pending_action: PendingAction) -> str:
    return f"""
You classify a user's natural-language reply to a pending action.

Return exactly one structured decision:
- APPROVE: the user clearly agrees to execute the pending action now.
- REJECT: the user clearly refuses or cancels the pending action.
- UNKNOWN: the reply is ambiguous, asks a question, changes the subject, modifies
  the requested details, or contains a new request.

Important safety rules:
- Judge the whole message, not a single affirmative or negative word.
- A reply such as "yes, and show my tasks" is UNKNOWN because it adds a request.
- A request to change time, title, attendees, or other details is UNKNOWN.
- When uncertain, choose UNKNOWN.
- Do not execute anything. Only classify the reply.

Pending domain: {pending_action.domain.value}
Pending action: {pending_action.action}
Pending arguments: {pending_action.arguments}
""".strip()
