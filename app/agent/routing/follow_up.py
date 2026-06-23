import re


CALENDAR_APPROVALS = {
    "응",
    "응진행해줘",
    "응등록해줘",
    "그래",
    "그래진행해",
    "진행해",
    "진행해줘",
    "확인",
    "등록해",
    "등록해줘",
    "추가해줘",
    "괜찮아",
    "좋아",
}

CALENDAR_CANCELLATIONS = {
    "취소",
    "취소해줘",
    "아니",
    "아니야",
    "하지마",
    "하지마줘",
}


def normalize_follow_up(value: str) -> str:
    return re.sub(r"[\s,.!?~]+", "", value.strip()).casefold()


def is_calendar_follow_up(value: str) -> bool:
    return is_calendar_approval(value) or is_calendar_cancellation(value)


def is_calendar_approval(value: str) -> bool:
    normalized = normalize_follow_up(value)
    if normalized in CALENDAR_APPROVALS:
        return True
    return normalized.startswith(("응", "그래")) and normalized.endswith(
        ("진행해", "진행해줘", "등록해", "등록해줘", "좋아")
    )


def is_calendar_cancellation(value: str) -> bool:
    normalized = normalize_follow_up(value)
    return (
        normalized in CALENDAR_CANCELLATIONS
        or "취소" in normalized
        or "하지마" in normalized
        or normalized.startswith("아니")
    )
