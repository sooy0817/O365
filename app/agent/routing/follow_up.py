import re


CALENDAR_FOLLOW_UPS = {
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
    "취소",
    "취소해줘",
    "아니",
}


def normalize_follow_up(value: str) -> str:
    return re.sub(r"[\s,.!?~]+", "", value.strip()).casefold()


def is_calendar_follow_up(value: str) -> bool:
    return normalize_follow_up(value) in CALENDAR_FOLLOW_UPS

