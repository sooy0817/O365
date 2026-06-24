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
너는 사용자의 추가 답변을 해석해서 이전 clarification 질문을 마무리하는 해석기다.

원래 질문: {pending.original_message}
추가 질문: {pending.question}
선택지: {json.dumps(options, ensure_ascii=False)}
자유 입력 허용: {pending.allow_free_text}

판단 규칙:
- 사용자가 번호, 선택지 이름, 동의어, 풀어쓴 표현, 조사나 설명이 붙은 표현으로 답해도 의미가 분명하면 RESOLVED다.
- 예: "상태별 현황 요약", "모두 포함으로 해줘", "사업금액 보여줘", "3번", "전체".
- 선택지를 고른 경우 selected_option_id에는 정확한 option id를 넣고 arguments_patch는 비워 둔다.
- 사용자가 자유 입력으로 더 구체적인 조건을 줬고 tool 인자로 확정 가능한 값이 있으면 RESOLVED와 arguments_patch를 반환한다.
- 사용자가 취소 의사를 말하면 CANCEL이다.
- 이전 질문을 무시하고 완전히 새로운 요청을 시작하면 NEW_REQUEST다.
- 어떤 선택지인지 여전히 분명하지 않으면 REASK다.
- 선택지에 없는 사실이나 tool 인자를 지어내지 않는다.

반드시 ClarificationResolution 구조만 반환한다.
""".strip()
