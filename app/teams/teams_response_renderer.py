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


def _render_site_lists(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    lists = data.get("lists") or []
    lines = [f"**📚 {_title(payload, '사이트 목록')}**"]
    if data.get("site_name") or data.get("site_path"):
        lines.append(f"사이트: {data.get('site_name') or data.get('site_path')}")
    if not lists:
        return "\n\n".join([*lines, "이 사이트에 표시할 목록이 없어요."])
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
                    f"   - 사업금액: {_money(owner.get('amount'))}",
                ]
            )
        _append_truncation(lines, len(owners))
        return "\n".join(lines)

    lines.extend(
        [
            "",
            f"- 전체 사업: {_value(data.get('total_projects'), '0')}건",
            f"- 전체 사업금액: {_money(data.get('total_business_amount'))}",
            f"- 미수 예정금액: {_money(data.get('total_uncollected_amount'))}",
        ]
    )
    for label, key in (
        ("사업 단계", "stage_counts"),
        ("계약 상태", "contract_status_counts"),
        ("수금 상태", "collection_status_counts"),
        ("검수 상태", "inspection_status_counts"),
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
            f"{_value(stage.get('count'), '0')}건 · {_money(stage.get('business_amount'))}"
        )
    _append_truncation(lines, len(stages))
    return "\n".join(lines)


def _append_sales_project(
    lines: list[str],
    project: dict[str, Any],
    index: int | None = None,
    display_fields: list[str] | None = None,
    highlight_fields: list[str] | None = None,
) -> None:
    prefix = f"{index}. " if index is not None else ""
    effective_highlight_fields = set(project.get("highlight_fields") or highlight_fields or [])
    effective_display_fields = list(project.get("display_fields") or display_fields or [])
    display_set = set(effective_display_fields)

    def _field_line(label: str, value: Any, field_key: str = "", is_money: bool = False) -> str:
        if field_key and effective_display_fields and field_key not in display_set:
            return ""
        if value in (None, ""):
            return ""
        formatted = _money(value) if is_money else _value(value)
        if field_key and field_key in effective_highlight_fields:
            return f"   - **{label}: {formatted}**"
        return f"   - {label}: {formatted}"

    lines.extend(["", f"{prefix}**{_value(project.get('project_name'), '??? ??')}**"])

    field_specs = [
        ("???", "customer_name", False),
        ("???", "owner_name", False),
        ("???", "contract_date", False),
        ("????", "contract_due_date", False),
        ("?? ??", "bid_due_date", False),
        ("??? ??", "proposal_due_date", False),
        ("???? ??", "project_end_date", False),
        ("????", "collection_status", False),
        ("????", "contract_status", False),
        ("????", "sales_stage", False),
        ("??", "department", False),
        ("????", "priority", False),
        ("????", "business_amount", True),
        ("?? ??", "start_due_date", False),
        ("????", "inspection_status", False),
        ("????", "payment_terms", False),
        ("????? ???", "tax_invoice_date", False),
        ("??", "project_type", False),
    ]

    if effective_display_fields:
        spec_by_key = {key: (label, money) for label, key, money in field_specs}
        for field_key in effective_display_fields:
            if field_key in {"project_name", "project_id", "collection_schedules"}:
                continue
            spec = spec_by_key.get(field_key)
            if spec is None:
                continue
            label, is_money = spec
            line = _field_line(label, project.get(field_key), field_key, is_money)
            if line:
                lines.append(line)
    else:
        for label, key, is_money in field_specs:
            line = _field_line(label, project.get(key), key, is_money)
            if line:
                lines.append(line)

    if not effective_display_fields or "project_id" in display_set:
        lines.append(f"   - ?? ID: {_value(project.get('project_id'))}")
    if project.get("memo") and (not effective_display_fields or "memo" in display_set):
        lines.append(f"   - ??: {project['memo']}")
    for schedule in project.get("matched_installments") or []:
        label = schedule.get("label")
        amount = _money(schedule.get("amount"))
        due_date = _value(schedule.get("due_date"))
        status = _value(schedule.get("status"))
        schedule_type = schedule.get("type", "")

        if effective_display_fields and "collection_schedules" not in display_set and (
            not schedule_type or f"{schedule_type}_due_date" not in display_set
        ):
            continue
        if schedule_type and f"{schedule_type}_due_date" in effective_highlight_fields:
            lines.append(f"   - **{label}**: {amount} ? ?? {due_date} ? {status}")
        elif "collection_schedules" in effective_highlight_fields:
            lines.append(f"   - **{label}**: {amount} ? ?? {due_date} ? {status}")
        else:
            lines.append(f"   - **{label}**: {amount} ? ?? {due_date} ? {status}")


def _render_sales_collection_list(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    lines = [f"**💰 {_title(payload, '수금 일정')}**"]
    if payload.get("message"):
        lines.extend(["", str(payload["message"])])
    amount = data.get("total_expected_collection_amount", data.get("total_overdue_amount"))
    lines.extend(["", f"총 {_value(data.get('count'), '0')}건 · 대상 금액 {_money(amount)}"])
    for index, project in enumerate((data.get("projects") or [])[:MAX_ITEMS], start=1):
        _append_sales_project(lines, project, index)
    _append_truncation(lines, len(data.get("projects") or []))
    return "\n".join(lines)


def _render_sales_amount_summary(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    amount = data.get("total_business_amount", data.get("expected_revenue"))
    lines = [
        f"**💵 {_title(payload, '영업 금액 분석')}**",
        "",
        f"대상 {_value(data.get('count', data.get('project_count')), '0')}건 · 합계 {_money(amount)}",
    ]
    for index, project in enumerate((data.get("projects") or [])[:MAX_ITEMS], start=1):
        _append_sales_project(lines, project, index)
    _append_truncation(lines, len(data.get("projects") or []))
    return "\n".join(lines)


def _render_sales_ranking(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    lines = [f"**🏆 {_title(payload, '담당자별 매출 순위')}**", ""]
    for index, item in enumerate((data.get("managers") or [])[:MAX_ITEMS], start=1):
        lines.append(
            f"{index}. **{_value(item.get('owner_name'), '미정')}** · "
            f"{_value(item.get('project_count'), '0')}건 · {_money(item.get('amount'))}"
        )
    return "\n".join(lines)


def _render_sales_group_summary(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    legacy_groups = [
        {
            "group": item.get("department"),
            "project_count": item.get("project_count"),
            "business_amount": item.get("amount"),
        }
        for item in (data.get("departments") or [])
    ]
    groups = data.get("groups") or legacy_groups
    lines = [f"**📊 {_title(payload, '그룹별 영업 현황')}**", ""]
    lines.append(f"대상 사업: {_value(data.get('total_projects'), '0')}건")
    lines.append("")
    for index, item in enumerate(groups[:MAX_ITEMS], start=1):
        lines.append(
            f"{index}. **{_value(item.get('group'), '미정')}** · "
            f"{_value(item.get('project_count'), '0')}건 · {_money(item.get('business_amount'))}"
        )
    _append_truncation(lines, len(groups))
    return "\n".join(lines)


def _render_sales_project_list(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    projects = data.get("projects") or []
    display_fields = list(data.get("display_fields") or payload.get("display_fields") or [])
    highlight_fields = list(data.get("highlight_fields") or payload.get("highlight_fields") or [])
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
        _append_sales_project(
            lines,
            project,
            index,
            display_fields=display_fields,
            highlight_fields=highlight_fields,
        )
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
    "site_lists": _render_site_lists,
    "list_items": _render_list_items,
    "sales_summary": _render_sales_summary,
    "sales_pipeline": _render_sales_pipeline,
    "sales_project_list": _render_sales_project_list,
    "sales_project_detail": _render_sales_project_detail,
    "sales_collection_list": _render_sales_collection_list,
    "sales_amount_summary": _render_sales_amount_summary,
    "sales_ranking": _render_sales_ranking,
    "sales_group_summary": _render_sales_group_summary,
    "sales_recommendations": _render_sales_recommendations,
    "document_search": _render_generic,
    "document_content": _render_generic,
}
