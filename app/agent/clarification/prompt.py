import json

from app.agent.contracts import PendingClarification


def build_clarification_prompt(pending: PendingClarification) -> str:
    options = [
        {
            "id": option.id,
            "label": option.label,
            "description": option.description,
            "arguments_patch": option.arguments_patch,
        }
        for option in pending.options
    ]
    return f"""
사용자의 답변을 이전 clarification 질문에 연결해 해석한다.

원래 질문: {pending.original_message}
추가 질문: {pending.question}
선택지: {json.dumps(options, ensure_ascii=False)}
자유 입력 허용: {pending.allow_free_text}

판단 규칙:
- 번호, option id, label, 동의어로 선택이 명확하면 RESOLVED다.
- 선택지를 고른 경우 selected_option_id를 정확한 id로 반환하고 arguments_patch는 비워도 된다.
- 자유 답변에서 필요한 Tool 인자를 명확히 추출할 수 있으면 RESOLVED와 arguments_patch를 반환한다.
- 취소 의도면 CANCEL이다.
- 이전 질문을 무시하고 완전히 새로운 요청을 했다면 NEW_REQUEST다.
- 여전히 모호하면 REASK다.
- 제공되지 않은 사실이나 Tool 인자를 추측하지 않는다.

반드시 ClarificationResolution 구조만 반환한다.
""".strip()
