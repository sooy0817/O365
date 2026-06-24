from typing import Any, Callable


MAX_ITEMS = 20


def render_teams_response(response: Any) -> str:
    if response is None:
        return "응답이 비어 있어요."
    if isinstance(response, str):
        return response
    if not isinstance(response, dict):
        return str(response)

    payload = _extract_payload(response)
    payload_type = str(payload.get("type", "text")).strip().lower()
    renderer = RENDERERS.get(payload_type, _render_generic)
    return renderer(payload)


def _extract_payload(response: dict[str, Any]) -> dict[str, Any]:
    current: Any = response
    for _ in range(3):
        if not isinstance(current, dict):
            break
        if isinstance(current.get("payload"), dict):
            return current["payload"]
        if isinstance(current.get("reply"), dict):
            current = current["reply"]
            continue
        return current
    return {"type": "text", "message": str(current), "data": {}}


def _title(payload: dict[str, Any], fallback: str) -> str:
    return str(payload.get("title") or payload.get("message") or fallback)


def _value(value: Any, fallback: str = "-") -> str:
    if value is None or value == "":
        return fallback
    return str(value)


def _time_range(start: Any, end: Any) -> str:
    return f"{_value(start)} ~ {_value(end)}"


def _append_link(lines: list[str], label: str, url: Any) -> None:
    if url:
        lines.append(f"   - [{label}]({url})")


def _append_truncation(lines: list[str], total: int) -> None:
    if total > MAX_ITEMS:
        lines.extend(["", f"외 {total - MAX_ITEMS}개 항목은 Tab에서 확인해 주세요."])


def _render_text(payload: dict[str, Any]) -> str:
    return str(payload.get("message") or payload.get("title") or "처리했습니다.")


def _render_error(payload: dict[str, Any]) -> str:
    title = _title(payload, "처리 오류")
    message = payload.get("message")
    return f"**⚠️ {title}**\n\n{message}" if message else f"**⚠️ {title}**"


def _render_auth(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    message = payload.get("message") or "Microsoft 365 로그인이 필요합니다."
    login_url = data.get("login_url")
    lines = ["**🔐 Microsoft 365 로그인**", "", str(message)]
    if login_url:
        lines.extend(["", f"[Microsoft 365 로그인]({login_url})"])
    return "\n".join(lines)


def _render_clarification(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    options = data.get("options") or []
    lines = [f"**❓ {_title(payload, '추가 정보가 필요합니다')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    for index, option in enumerate(options, start=1):
        label = option.get("label") or option.get("id") or f"선택지 {index}"
        description = option.get("description")
        lines.append(f"{index}. **{label}**")
        if description:
            lines.append(f"   - {description}")
    if data.get("allow_free_text", True):
        lines.extend(["", "번호, 선택지 이름 또는 원하는 내용을 직접 입력해 주세요."])
    return "\n".join(lines)


def _render_calendar_list(payload: dict[str, Any]) -> str:
    events = (payload.get("data") or {}).get("events") or []
    lines = [f"**📅 {_title(payload, '일정 조회 결과')}**"]
    if not events:
        return "\n\n".join([*lines, "등록된 일정이 없어요."])

    for index, event in enumerate(events[:MAX_ITEMS], start=1):
        lines.extend(
            [
                "",
                f"{index}. **{event.get('title') or event.get('subject') or '제목 없음'}**",
                f"   - 시간: {_time_range(event.get('start'), event.get('end'))}",
            ]
        )
        if event.get("location"):
            lines.append(f"   - 장소: {event['location']}")
        if event.get("bodyPreview") or event.get("memo"):
            lines.append(f"   - 메모: {event.get('bodyPreview') or event.get('memo')}")
        _append_link(lines, "Outlook에서 보기", event.get("webLink"))
    _append_truncation(lines, len(events))
    return "\n".join(lines)


def _render_calendar_created(payload: dict[str, Any]) -> str:
    event = (payload.get("data") or {}).get("event") or {}
    lines = [f"**✅ {_title(payload, '일정 생성 완료')}**"]
    lines.extend(
        [
            "",
            f"- 제목: {_value(event.get('title') or event.get('subject'))}",
            f"- 시간: {_time_range(event.get('start'), event.get('end'))}",
        ]
    )
    if event.get("location"):
        lines.append(f"- 장소: {event['location']}")
    _append_link(lines, "Outlook에서 보기", event.get("webLink"))
    return "\n".join(lines)


def _render_calendar_conflict(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    requested = data.get("event") or {}
    conflicts = data.get("conflicts") or []
    lines = [f"**⚠️ {_title(payload, '일정 충돌 확인')}**"]
    if requested:
        lines.extend(
            [
                "",
                f"생성 예정: **{requested.get('title') or '제목 없음'}**",
                f"- 시간: {_time_range(requested.get('start'), requested.get('end'))}",
            ]
        )
    if not conflicts:
        lines.extend(["", "겹치는 일정이 없어요."])
    else:
        lines.extend(["", "겹치는 일정:"])
        for index, event in enumerate(conflicts[:MAX_ITEMS], start=1):
            lines.append(
                f"{index}. **{event.get('subject') or event.get('title') or '제목 없음'}** "
                f"({_time_range(event.get('start'), event.get('end'))})"
            )
        _append_truncation(lines, len(conflicts))
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    return "\n".join(lines)


def _render_calendar_confirmation(payload: dict[str, Any]) -> str:
    event = (payload.get("data") or {}).get("event") or {}
    lines = [f"**📝 {_title(payload, '일정 등록 확인')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    lines.extend(
        [
            "",
            f"- 제목: {_value(event.get('title') or event.get('subject'))}",
            f"- 시간: {_time_range(event.get('start'), event.get('end'))}",
        ]
    )
    return "\n".join(lines)


def _render_todo_lists(payload: dict[str, Any]) -> str:
    lists = (payload.get("data") or {}).get("lists") or []
    lines = [f"**📋 {_title(payload, 'To Do 목록')}**"]
    if not lists:
        return "\n\n".join([*lines, "To Do 목록이 없어요."])
    for index, item in enumerate(lists[:MAX_ITEMS], start=1):
        lines.append(f"{index}. {item.get('displayName') or item.get('name') or '제목 없음'}")
    _append_truncation(lines, len(lists))
    return "\n".join(lines)


def _render_todo_list(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    tasks = data.get("tasks") or data.get("todos") or data.get("items") or []
    lines = [f"**✅ {_title(payload, 'To Do 조회 결과')}**"]
    if not tasks:
        return "\n\n".join([*lines, "등록된 To Do가 없어요."])
    for index, task in enumerate(tasks[:MAX_ITEMS], start=1):
        lines.extend(
            [
                "",
                f"{index}. **{task.get('title') or task.get('subject') or '제목 없음'}**",
                f"   - 기한: {_value(task.get('due') or task.get('dueDateTime'))}",
                f"   - 상태: {_value(task.get('status'))}",
            ]
        )
    _append_truncation(lines, len(tasks))
    return "\n".join(lines)


def _render_todo_result(payload: dict[str, Any]) -> str:
    return f"**✅ {_title(payload, 'To Do 처리 완료')}**"


def _render_notification_list(payload: dict[str, Any]) -> str:
    rules = (payload.get("data") or {}).get("rules") or []
    lines = [f"**🔔 {_title(payload, '알림 설정 목록')}**"]
    if not rules:
        return "\n\n".join([*lines, "설정된 알림이 없어요."])
    for index, rule in enumerate(rules[:MAX_ITEMS], start=1):
        state = "활성" if rule.get("is_active", True) else "비활성"
        lines.append(
            f"{index}. **{rule.get('title') or '알림'}** · "
            f"{_value(rule.get('send_time'))} · {state}"
        )
    _append_truncation(lines, len(rules))
    return "\n".join(lines)


def _render_notification_result(payload: dict[str, Any]) -> str:
    message = payload.get("message")
    lines = [f"**🔔 {_title(payload, '알림 처리 완료')}**"]
    if message:
        lines.extend(["", str(message)])
    return "\n".join(lines)


def _render_teams_list(payload: dict[str, Any]) -> str:
    teams = (payload.get("data") or {}).get("teams") or []
    lines = [f"**👥 {_title(payload, 'Teams 목록')}**"]
    if not teams:
        return "\n\n".join([*lines, "참여 중인 팀이 없어요."])
    for index, team in enumerate(teams[:MAX_ITEMS], start=1):
        lines.append(
            f"{index}. **{team.get('display_name') or team.get('displayName') or '팀 이름 없음'}**"
        )
    _append_truncation(lines, len(teams))
    return "\n".join(lines)


def _render_team_lists(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    lists = data.get("lists") or []
    lines = [f"**📚 {_title(payload, 'Lists 목록')}**"]
    if data.get("team_name"):
        lines.append(f"팀: {data['team_name']}")
    if not lists:
        return "\n\n".join([*lines, "목록이 없어요."])
    for index, item in enumerate(lists[:MAX_ITEMS], start=1):
        name = item.get("display_name") or item.get("displayName") or item.get("name") or "목록 이름 없음"
        url = item.get("web_url") or item.get("webUrl")
        lines.append(f"{index}. [{name}]({url})" if url else f"{index}. {name}")
    _append_truncation(lines, len(lists))
    return "\n".join(lines)


def _render_list_items(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    items = data.get("items") or []
    lines = [f"**📄 {_title(payload, '목록 항목')}**"]
    if data.get("team_name") and data.get("list_name"):
        lines.append(f"{data['team_name']} / {data['list_name']}")
    if not items:
        return "\n\n".join([*lines, "항목이 없어요."])
    for index, item in enumerate(items[:MAX_ITEMS], start=1):
        fields = item.get("fields") or {}
        name = fields.get("Title") or fields.get("LinkTitle") or item.get("name") or f"항목 #{index}"
        lines.append(f"{index}. **{name}**")
    _append_truncation(lines, len(items))
    return "\n".join(lines)


def _money(value: Any) -> str:
    try:
        return f"{float(value):,.0f}원"
    except (TypeError, ValueError):
        return _value(value)


def _render_sales_summary(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    owners = data.get("owners") or []
    lines = [f"**📊 {_title(payload, '영업 현황 요약')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])

    if owners:
        for index, owner in enumerate(owners[:MAX_ITEMS], start=1):
            lines.extend(
                [
                    "",
                    f"{index}. **{_value(owner.get('owner_name'), '담당자 미정')}**",
                    f"   - 사업: {_value(owner.get('project_count'), '0')}건",
                    f"   - 예상 매출: {_money(owner.get('expected_amount'))}",
                    f"   - 예상 이익: {_money(owner.get('expected_profit'))}",
                    f"   - 미수금: {_money(owner.get('unpaid_amount'))}",
                ]
            )
        _append_truncation(lines, len(owners))
        return "\n".join(lines)

    lines.extend(
        [
            "",
            f"- 전체 사업: {_value(data.get('total_projects'), '0')}건",
            f"- 예상 매출: {_money(data.get('total_expected_amount'))}",
            f"- 예상 이익: {_money(data.get('total_expected_profit'))}",
            f"- 미수금: {_money(data.get('total_unpaid_amount'))}",
            f"- 계약 예정: {_value(data.get('contract_due_count'), '0')}건",
            f"- 납품 예정: {_value(data.get('delivery_due_count'), '0')}건",
            f"- 수금 예정: {_value(data.get('payment_due_count'), '0')}건",
            f"- 수금 연체: {_value(data.get('overdue_payment_count'), '0')}건",
        ]
    )
    for label, key in (
        ("사업 단계", "stage_counts"),
        ("계약 상태", "contract_status_counts"),
        ("수금 상태", "payment_status_counts"),
    ):
        values = data.get(key) or {}
        if values:
            summary = ", ".join(f"{name} {count}건" for name, count in values.items())
            lines.extend(["", f"- **{label}**: {summary}"])
    return "\n".join(lines)


def _render_sales_pipeline(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    stages = data.get("stages") or []
    lines = [f"**📈 {_title(payload, '사업 단계 현황')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    lines.append("")
    lines.append(f"전체 {_value(data.get('total_projects'), '0')}건")
    if not stages:
        lines.extend(["", "표시할 사업 단계가 없습니다."])
        return "\n".join(lines)
    for index, stage in enumerate(stages[:MAX_ITEMS], start=1):
        lines.append(
            f"{index}. **{_value(stage.get('sales_stage'), '단계 미정')}** · "
            f"{_value(stage.get('count'), '0')}건 · {_money(stage.get('expected_amount'))}"
        )
    _append_truncation(lines, len(stages))
    return "\n".join(lines)


def _append_sales_project(lines: list[str], project: dict[str, Any], index: int | None = None) -> None:
    prefix = f"{index}. " if index is not None else ""
    lines.extend(
        [
            "",
            f"{prefix}**{_value(project.get('project_name'), '사업명 미정')}**",
            f"   - 고객사: {_value(project.get('customer_name'), '미정')}",
            f"   - 담당자: {_value(project.get('owner_name'), '미정')}",
            f"   - 단계/계약: {_value(project.get('sales_stage'))} / {_value(project.get('contract_status'))}",
            f"   - 계약 예정: {_value(project.get('contract_due_date'))}",
            f"   - 납품 예정: {_value(project.get('delivery_due_date'))}",
            f"   - 수금 예정: {_value(project.get('payment_due_date'))}",
            f"   - 입찰 마감: {_value(project.get('bid_due_date'))}",
            f"   - 제안서 제출: {_value(project.get('proposal_due_date'))}",
            f"   - 프로젝트 종료: {_value(project.get('project_end_date'))}",
            f"   - 예상 매출: {_money(project.get('expected_amount'))}",
            f"   - 미수금: {_money(project.get('unpaid_amount'))}",
            f"   - 사업 ID: {_value(project.get('project_id'))}",
        ]
    )
    if project.get("next_action"):
        lines.append(f"   - 다음 업무: {project['next_action']}")


def _render_sales_project_list(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    projects = data.get("projects") or []
    lines = [f"**📋 {_title(payload, '영업 사업 목록')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    lines.append("")
    lines.append(f"총 {_value(data.get('count'), str(len(projects)))}건")
    if data.get("total_unpaid_amount") is not None:
        lines.append(f"미수금 합계: {_money(data.get('total_unpaid_amount'))}")
    if not projects:
        lines.extend(["", "조건에 해당하는 사업이 없습니다."])
        return "\n".join(lines)
    for index, project in enumerate(projects[:MAX_ITEMS], start=1):
        _append_sales_project(lines, project, index)
    _append_truncation(lines, len(projects))
    return "\n".join(lines)


def _render_sales_project_detail(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    lines = [f"**🔎 {_title(payload, '사업 상세 정보')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    project = data.get("project")
    if not data.get("found") or not isinstance(project, dict):
        lines.extend(["", "사업 정보를 찾지 못했습니다."])
        return "\n".join(lines)
    _append_sales_project(lines, project)
    return "\n".join(lines)


def _render_sales_recommendations(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    recommendations = data.get("recommendations") or []
    lines = [f"**💡 {_title(payload, '영업 추천 업무')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    lines.append("")
    lines.append(f"총 {_value(data.get('count'), str(len(recommendations)))}건")
    if not recommendations:
        lines.extend(["", "현재 추천할 업무가 없습니다."])
        return "\n".join(lines)
    for index, item in enumerate(recommendations[:MAX_ITEMS], start=1):
        lines.extend(
            [
                "",
                f"{index}. **{_value(item.get('project_name'), '사업명 미정')}** "
                f"[{_value(item.get('priority'), 'normal')}]",
                f"   - 담당자: {_value(item.get('owner_name'), '미정')}",
                f"   - 예정일: {_value(item.get('due_date'))}",
                f"   - 이유: {_value(item.get('reason'))}",
                f"   - 추천 업무: {_value(item.get('suggested_action'))}",
                f"   - 사업 ID: {_value(item.get('project_id'))}",
            ]
        )
    _append_truncation(lines, len(recommendations))
    return "\n".join(lines)


def _render_generic(payload: dict[str, Any]) -> str:
    return str(payload.get("message") or payload.get("title") or "요청을 처리했습니다.")


Renderer = Callable[[dict[str, Any]], str]

RENDERERS: dict[str, Renderer] = {
    "text": _render_text,
    "error": _render_error,
    "auth_required": _render_auth,
    "clarification_required": _render_clarification,
    "calendar_list": _render_calendar_list,
    "calendar_event_created": _render_calendar_created,
    "calendar_conflict": _render_calendar_conflict,
    "calendar_create_confirm_required": _render_calendar_confirmation,
    "todo_lists": _render_todo_lists,
    "todo_list": _render_todo_list,
    "todo_created": _render_todo_result,
    "todo_completed": _render_todo_result,
    "todo_deleted": _render_todo_result,
    "todo_confirm_required": _render_todo_result,
    "notification_list": _render_notification_list,
    "notification_created": _render_notification_result,
    "notification_disabled": _render_notification_result,
    "notification_confirm_required": _render_notification_result,
    "teams_list": _render_teams_list,
    "team_lists": _render_team_lists,
    "list_items": _render_list_items,
    "sales_summary": _render_sales_summary,
    "sales_pipeline": _render_sales_pipeline,
    "sales_project_list": _render_sales_project_list,
    "sales_project_detail": _render_sales_project_detail,
    "sales_recommendations": _render_sales_recommendations,
    "document_search": _render_generic,
    "document_content": _render_generic,
}
