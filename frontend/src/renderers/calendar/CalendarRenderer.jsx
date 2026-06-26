import Field from "../../components/common/Field";
import OpenLink from "../../components/common/OpenLink";
import ResultCard from "../../components/common/ResultCard";
import SummaryCard from "../../components/common/SummaryCard";
import {
  formatDateTime,
  formatPeople,
  formatTimeRange,
} from "../../utils/formatters";

export function CalendarListRenderer({ payload }) {
  const events = payload?.data?.events ?? [];
  const title = payload?.message || payload?.title || "일정 조회 결과";

  return (
    <ResultCard badge="일정 조회" title={title}>
      {events.length === 0 ? (
        <div className="empty">등록된 일정이 없습니다.</div>
      ) : (
        <div className="genericList">
          {events.map((event, index) => (
            <div className="dataItem calendarItem" key={event.id ?? index}>
              <div className="itemTitle">
                {event.subject || event.title || "제목 없음"}
              </div>
              <Field label="시작">{formatDateTime(event.start)}</Field>
              <Field label="종료">{formatDateTime(event.end)}</Field>
              <Field label="참석자">{formatPeople(event.attendees)}</Field>
              <Field label="장소">{event.location}</Field>
              <Field label="메모">{event.bodyPreview || event.memo}</Field>
              <OpenLink href={event.webLink}>Outlook에서 보기</OpenLink>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function CalendarCreatedRenderer({ payload }) {
  const event = payload?.data?.event ?? {};
  const title = payload?.title || "일정 생성 완료";

  return (
    <ResultCard badge="일정 생성" title={title}>
      <SummaryCard
        eyebrow="핵심 요약"
        title={event.subject || event.title || title}
        meta={[
          event.start ? formatDateTime(event.start) : null,
          event.location || null,
        ]}
      />
      <Field label="제목">{event.subject || event.title}</Field>
      <Field label="시작">{formatDateTime(event.start)}</Field>
      <Field label="종료">{formatDateTime(event.end)}</Field>
      <Field label="참석자">{formatPeople(event.attendees)}</Field>
      <Field label="장소">{event.location}</Field>
      <Field label="메모">{event.bodyPreview || event.memo}</Field>
      <OpenLink href={event.webLink}>Outlook에서 보기</OpenLink>
    </ResultCard>
  );
}

export function CalendarConflictRenderer({ payload }) {
  const conflicts =
    payload?.data?.conflicts ??
    payload?.data?.events ??
    payload?.data?.conflict_events ??
    [];
  const requested = payload?.data?.event;
  const title = payload?.title || "일정 충돌 확인";

  return (
    <ResultCard badge="일정 충돌" title={title} message={payload?.message}>
      {requested && (
        <SummaryCard
          eyebrow="요청 일정"
          title={requested.title || requested.subject || "새 일정"}
          meta={[formatTimeRange(requested.start, requested.end)]}
        />
      )}

      {conflicts.length === 0 ? (
        <div className="empty">겹치는 일정이 없습니다.</div>
      ) : (
        <div className="genericList">
          {conflicts.map((event, index) => (
            <div className="dataItem conflictItem" key={event.id ?? index}>
              <div className="itemTitle">
                {event.subject || event.title || "제목 없음"}
              </div>
              <div className="itemSubtitle">
                {formatTimeRange(event.start, event.end)}
              </div>
              <Field label="참석자">{formatPeople(event.attendees)}</Field>
              <Field label="장소">{event.location}</Field>
              <Field label="메모">{event.bodyPreview || event.memo}</Field>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function CalendarConfirmRenderer({ payload }) {
  const event = payload?.data?.event ?? {};
  const title = payload?.title || "일정 등록 확인";
  const message = payload?.message;

  return (
    <ResultCard badge="일정 확인" title={title} message={message}>
      <SummaryCard
        eyebrow="요청 요약"
        title={event.subject || event.title || title}
        meta={[
          event.start ? formatDateTime(event.start) : null,
          event.location || null,
        ]}
      />
      <Field label="제목">{event.subject || event.title}</Field>
      <Field label="시작">{formatDateTime(event.start)}</Field>
      <Field label="종료">{formatDateTime(event.end)}</Field>
      <Field label="참석자">{formatPeople(event.attendees)}</Field>
      <Field label="장소">{event.location}</Field>
      <Field label="메모">
        {event.description || event.bodyPreview || event.memo}
      </Field>
    </ResultCard>
  );
}
