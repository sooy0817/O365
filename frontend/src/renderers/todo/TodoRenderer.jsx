import Field from "../../components/common/Field";
import OpenLink from "../../components/common/OpenLink";
import ResultCard from "../../components/common/ResultCard";
import SummaryCard from "../../components/common/SummaryCard";
import { formatDateTime } from "../../utils/formatters";

export function TodoListRenderer({ payload }) {
  const tasks =
    payload?.data?.tasks ?? payload?.data?.todos ?? payload?.data?.items ?? [];
  const title = payload?.message || payload?.title || "To Do 조회 결과";

  return (
    <ResultCard badge="To Do 조회" title={title}>
      {tasks.length === 0 ? (
        <div className="empty">등록된 To Do가 없습니다.</div>
      ) : (
        <div className="genericList">
          {tasks.map((task, index) => (
            <div className="dataItem" key={task.id ?? index}>
              <div className="itemTitle">
                {task.title || task.subject || "제목 없음"}
              </div>
              <Field label="기한">
                {task.due || task.dueDateTime
                  ? formatDateTime(task.due || task.dueDateTime)
                  : ""}
              </Field>
              <Field label="상태">{task.status}</Field>
              <Field label="목록">{task.list_name || task.listName}</Field>
              <Field label="메모">{task.bodyPreview || task.memo}</Field>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function TodoCreatedRenderer({ payload }) {
  const task = payload?.data?.task ?? payload?.data ?? {};
  const title = payload?.title || "To Do 생성 완료";

  return (
    <ResultCard badge="To Do 생성" title={title}>
      <SummaryCard
        eyebrow="핵심 요약"
        title={task.title || task.subject || title}
        meta={[task.status || null, task.list_name || task.listName || null]}
      />
      <Field label="제목">{task.title || task.subject}</Field>
      <Field label="기한">
        {task.due || task.dueDateTime
          ? formatDateTime(task.due || task.dueDateTime)
          : ""}
      </Field>
      <Field label="상태">{task.status}</Field>
      <Field label="목록">{task.list_name || task.listName}</Field>
      <Field label="메모">{task.bodyPreview || task.memo}</Field>
      <OpenLink href={task.webLink}>To Do에서 보기</OpenLink>
    </ResultCard>
  );
}

export function TodoListsRenderer({ payload }) {
  const lists = payload?.data?.lists ?? [];
  const title = payload?.title || "To Do 목록";

  return (
    <ResultCard badge="To Do 목록" title={title}>
      {lists.length === 0 ? (
        <div className="empty">To Do 목록이 없습니다.</div>
      ) : (
        <div className="genericList">
          {lists.map((list, index) => (
            <div className="dataItem" key={list.id ?? index}>
              <div className="itemTitle">
                {list.displayName || list.name || "제목 없음"}
              </div>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function TodoCompletedRenderer({ payload }) {
  const result = payload?.data?.result ?? {};
  const title = payload?.title || "To Do 완료";

  return (
    <ResultCard badge="To Do 완료" title={title}>
      <div className="content">작업을 완료했습니다.</div>
      {result.id && <Field label="작업 ID">{result.id}</Field>}
    </ResultCard>
  );
}

export function TodoDeletedRenderer({ payload }) {
  const result = payload?.data?.result ?? {};
  const title = payload?.title || "To Do 삭제";

  return (
    <ResultCard badge="To Do 삭제" title={title}>
      <div className="content">작업을 삭제했습니다.</div>
      {result.id && <Field label="작업 ID">{result.id}</Field>}
    </ResultCard>
  );
}
