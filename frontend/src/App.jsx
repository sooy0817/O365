import { useState, useEffect } from "react";
import "./App.css";

const API_BASE_URL = "http://localhost:8000";

function normalizeAssistantResponse(data) {
  let raw = data.reply ?? data;

  if (typeof raw === "string") {
    try {
      raw = JSON.parse(raw);
    } catch {
      return {
        type: "text",
        message: raw,
        data: {},
      };
    }
  }

  if (raw?.payload) return raw.payload;
  if (raw?.reply?.payload) return raw.reply.payload;

  return raw;
}

function formatDateTime(value) {
  if (!value) return "-";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  const yyyy = date.getFullYear();
  const mm = String(date.getMonth() + 1).padStart(2, "0");
  const dd = String(date.getDate()).padStart(2, "0");
  const hh = String(date.getHours()).padStart(2, "0");
  const min = String(date.getMinutes()).padStart(2, "0");

  return `${yyyy}-${mm}-${dd} ${hh}:${min}`;
}

function formatTimeRange(start, end) {
  return `${formatDateTime(start)} ~ ${formatDateTime(end)}`;
}

function formatPeople(attendees = []) {
  if (!Array.isArray(attendees) || attendees.length === 0) return "";

  return attendees
    .map((a) => a.name || a.email || a.address)
    .filter(Boolean)
    .join(", ");
}

function formatListValue(key, value) {
  if (value === null || value === undefined || value === "") return "";

  if (key === "Created" || key === "Modified") {
    return formatDateTime(value);
  }

  if (key === "Attachments") {
    return value ? "있음" : "없음";
  }

  if (typeof value === "boolean") {
    return value ? "예" : "아니오";
  }

  if (typeof value === "object") {
    return JSON.stringify(value);
  }

  return String(value);
}

function Field({ label, children }) {
  if (
    children === null ||
    children === undefined ||
    children === "" ||
    children === "-"
  ) {
    return null;
  }

  return (
    <div className="detailRow">
      <div className="detailLabel">{label}</div>
      <div className="detailValue">{children}</div>
    </div>
  );
}

function OpenLink({ href, children = "열기" }) {
  if (!href) return null;

  return (
    <a href={href} target="_blank" rel="noreferrer" className="openLink">
      {children}
    </a>
  );
}

function ResultCard({ badge, title, message, children }) {
  return (
    <div className="structuredCard">
      <div className="structuredHeader">
        <div>
          {badge && <div className="structuredType">{badge}</div>}
          <div className="structuredTitle">{title}</div>
        </div>
      </div>

      {message && <div className="structuredMessage">{message}</div>}

      {children}
    </div>
  );
}

function CalendarListRenderer({ payload }) {
  const events = payload?.data?.events ?? [];
  const title = payload?.message || payload?.title || "일정 조회 결과";

  return (
    <ResultCard badge="일정 조회" title={title}>
      {events.length === 0 ? (
        <div className="empty">등록된 일정이 없어요.</div>
      ) : (
        <div className="genericList">
          {events.map((event, index) => (
            <div className="dataItem calendarItem" key={event.id ?? index}>
              <div className="itemTitle">
                {event.subject || event.title || "제목 없음"}
              </div>

              <Field label="시작 시간">
                {formatDateTime(event.start)}
              </Field>

              <Field label="종료 시간">
                {formatDateTime(event.end)}
              </Field>

              <Field label="참석자">
                {formatPeople(event.attendees)}
              </Field>

              <Field label="장소">{event.location}</Field>

              <Field label="메모">
                {event.bodyPreview || event.memo}
              </Field>

              <OpenLink href={event.webLink}>Outlook에서 보기</OpenLink>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

function CalendarCreatedRenderer({ payload }) {
  const event = payload?.data?.event ?? {};
  const title = payload?.title || "일정 생성 완료";

  return (
    <ResultCard badge="일정 생성" title={`✅ ${title}`}>
      <Field label="제목">{event.subject || event.title}</Field>
      <Field label="시작 시간">{formatDateTime(event.start)}</Field>
      <Field label="종료 시간">{formatDateTime(event.end)}</Field>
      <Field label="참석자">{formatPeople(event.attendees)}</Field>
      <Field label="장소">{event.location}</Field>
      <Field label="메모">{event.bodyPreview || event.memo}</Field>

      <OpenLink href={event.webLink}>Outlook에서 보기</OpenLink>
    </ResultCard>
  );
}

function CalendarConflictRenderer({ payload }) {
  const conflicts =
    payload?.data?.conflicts ??
    payload?.data?.events ??
    payload?.data?.conflict_events ??
    [];

  const requested = payload?.data?.event;
  const title = payload?.title || "일정 충돌 확인";

  return (
    <ResultCard
      badge="일정 충돌"
      title={`⚠️ ${title}`}
      message={payload?.message}
    >
      {requested && (
        <div className="dataItem">
          <div className="itemTitle">요청한 일정</div>
          <div className="itemSubtitle">
            {requested.title} · {formatTimeRange(requested.start, requested.end)}
          </div>
        </div>
      )}

      {conflicts.length === 0 ? (
        <div className="empty">겹치는 일정이 없어요.</div>
      ) : (
        <div className="genericList">
          {conflicts.map((event, index) => (
            <div className="dataItem conflictItem" key={event.id ?? index}>
              <div className="itemTitle">{event.subject || event.title || "제목 없음"}</div>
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

function CalendarConfirmRenderer({ payload }) {
  const event = payload?.data?.event ?? {};
  const title = payload?.title || "일정 등록 확인";
  const message = payload?.message;

  return (
    <ResultCard badge="일정 확인" title={`📝 ${title}`} message={message}>
      <Field label="제목">{event.subject || event.title}</Field>

      <Field label="시작 시간">
        {formatDateTime(event.start)}
      </Field>

      <Field label="종료 시간">
        {formatDateTime(event.end)}
      </Field>

      <Field label="참석자">
        {formatPeople(event.attendees)}
      </Field>

      <Field label="장소">{event.location}</Field>
      <Field label="메모">{event.description || event.bodyPreview || event.memo}</Field>
    </ResultCard>
  );
}

function TodoListRenderer({ payload }) {
  const tasks =
    payload?.data?.tasks ??
    payload?.data?.todos ??
    payload?.data?.items ??
    [];

  const title = payload?.message || payload?.title || "To Do 조회 결과";

  return (
    <ResultCard badge="To Do 조회" title={title}>
      {tasks.length === 0 ? (
        <div className="empty">등록된 To Do가 없어요.</div>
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

function TodoCreatedRenderer({ payload }) {
  const task = payload?.data?.task ?? payload?.data ?? {};
  const title = payload?.title || "To Do 생성 완료";

  return (
    <ResultCard badge="To Do 생성" title={`✅ ${title}`}>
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

function TodoListsRenderer({ payload }) {
  const lists = payload?.data?.lists ?? [];
  const title = payload?.title || "To Do 목록";

  return (
    <ResultCard badge="To Do 목록" title={title}>
      {lists.length === 0 ? (
        <div className="empty">To Do 목록이 없어요.</div>
      ) : (
        <div className="genericList">
          {lists.map((list, index) => (
            <div className="dataItem" key={list.id ?? index}>
              <div className="itemTitle">{list.displayName || list.name || "제목 없음"}</div>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

function TodoCompletedRenderer({ payload }) {
  const result = payload?.data?.result ?? {};
  const title = payload?.title || "To Do 완료";

  return (
    <ResultCard badge="To Do 완료" title={`✅ ${title}`}>
      <div className="content">작업을 완료했습니다.</div>
      {result.id && <Field label="작업 ID">{result.id}</Field>}
    </ResultCard>
  );
}

function TodoDeletedRenderer({ payload }) {
  const result = payload?.data?.result ?? {};
  const title = payload?.title || "To Do 삭제";

  return (
    <ResultCard badge="To Do 삭제" title={`✅ ${title}`}>
      <div className="content">작업을 삭제했습니다.</div>
      {result.id && <Field label="작업 ID">{result.id}</Field>}
    </ResultCard>
  );
}

function NotificationListRenderer({ payload }) {
  const rules = payload?.data?.rules ?? [];
  const title = payload?.title || "알림 설정 목록";

  return (
    <ResultCard badge="알림 설정" title={title}>
      {rules.length === 0 ? (
        <div className="empty">설정된 알림이 없어요.</div>
      ) : (
        <div className="genericList">
          {rules.map((rule, index) => (
            <div className="dataItem" key={rule.id ?? index}>
              <div className="itemTitle">{rule.title || "알림"}</div>
              <div className="itemSubtitle">
                {rule.send_time} · {rule.rule_type || rule.type}
              </div>

              <Field label="요일">
                {Array.isArray(rule.days_of_week)
                  ? rule.days_of_week.join(", ")
                  : rule.days_of_week || "매일"}
              </Field>
              <Field label="채널">{rule.channel}</Field>
              <Field label="상태">
                {rule.is_active === false ? "비활성" : "활성"}
              </Field>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

function NotificationCreatedRenderer({ payload }) {
  const rule = payload?.data?.rule ?? {};
  const title = payload?.title || "알림 설정 완료";

  return (
    <ResultCard badge="알림 설정" title={`🔔 ${title}`}>
      <Field label="알림명">{rule.title}</Field>
      <Field label="유형">{rule.rule_type || rule.type}</Field>
      <Field label="시간">{rule.send_time}</Field>
      <Field label="요일">
        {Array.isArray(rule.days_of_week)
          ? rule.days_of_week.join(", ")
          : rule.days_of_week || "매일"}
      </Field>
      <Field label="채널">{rule.channel}</Field>
      <Field label="상태">
        {rule.is_active === false ? "비활성" : "활성"}
      </Field>
    </ResultCard>
  );
}

function NotificationDisabledRenderer({ payload }) {
  const disabled_rules = payload?.data?.disabled_rules ?? [];
  const title = payload?.title || "알림 비활성화";
  const message = payload?.message;

  return (
    <ResultCard badge="알림 비활성화" title={`🔕 ${title}`} message={message}>
      {disabled_rules.length > 0 && (
        <div className="genericList">
          {disabled_rules.map((rule, index) => (
            <div className="dataItem" key={rule.id ?? index}>
              <div className="itemTitle">{rule.title || "알림"}</div>
              <div className="itemSubtitle">{rule.send_time}</div>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

function TeamsListRenderer({ payload }) {
  const teams = payload?.data?.teams ?? [];
  const title = payload?.title || "Teams 목록";

  return (
    <ResultCard badge="Teams" title={title}>
      {teams.length === 0 ? (
        <div className="empty">참여 중인 팀이 없어요.</div>
      ) : (
        <div className="genericList">
          {teams.map((team, index) => (
            <div className="dataItem" key={team.id ?? index}>
              <div className="itemTitle">{team.display_name || team.displayName || "팀 이름 없음"}</div>
              <Field label="설명">{team.description}</Field>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

function TeamListsRenderer({ payload }) {
  const lists = payload?.data?.lists ?? [];
  const teamName = payload?.data?.team_name;
  const title = payload?.title || "Lists 목록";

  return (
    <ResultCard badge="Lists" title={title}>
      {teamName && <div className="structuredMessage">팀: {teamName}</div>}
      
      {lists.length === 0 ? (
        <div className="empty">목록이 없어요.</div>
      ) : (
        <div className="genericList">
          {lists.map((list, index) => (
            <div className="dataItem" key={list.id ?? index}>
              <div className="itemTitle">{list.display_name || list.displayName || list.name || "목록 이름 없음"}</div>
              <OpenLink href={list.web_url || list.webUrl}>SharePoint에서 보기</OpenLink>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}
const HIDDEN_LIST_FIELDS = [
  "id",
  "ContentType",
  "LinkTitle",
  "LinkTitleNoMenu",
  "AuthorLookupId",
  "EditorLookupId",
  "ItemChildCount",
  "FolderChildCount",
];

function ListItemsRenderer({ payload }) {
  const items = payload?.data?.items ?? [];
  const listName = payload?.data?.list_name;
  const teamName = payload?.data?.team_name;
  const title = payload?.title || "목록 항목";

  return (
    <ResultCard badge="목록 항목" title={title}>
      {teamName && listName && (
        <div className="structuredMessage">
          {teamName} / {listName}
        </div>
      )}

      {items.length === 0 ? (
        <div className="empty">항목이 없어요.</div>
      ) : (
        <div className="genericList">
          {items.map((item, index) => {
            const fields = item.fields || {};

            const displayTitle =
              fields.Title ||
              fields.LinkTitle ||
              item.name ||
              `항목 #${item.id || index + 1}`;

            const fieldEntries = Object.entries(fields).filter(([key, value]) => {
              if (key.startsWith("@") || key.startsWith("_")) return false;
              if (HIDDEN_LIST_FIELDS.includes(key)) return false;
              if (value === null || value === undefined || value === "") return false;
              return true;
            });

            return (
              <div className="dataItem" key={item.id ?? index}>
                <div className="itemTitle">{displayTitle}</div>

                <Field label="작성일">
                  {formatListValue("Created", fields.Created)}
                </Field>

                <Field label="수정일">
                  {formatListValue("Modified", fields.Modified)}
                </Field>

                <Field label="첨부파일">
                  {formatListValue("Attachments", fields.Attachments)}
                </Field>

                {fieldEntries
                  .filter(
                    ([key]) =>
                      !["Title", "Created", "Modified", "Attachments"].includes(
                        key
                      )
                  )
                  .map(([key, value]) => (
                    <Field key={key} label={key}>
                      {formatListValue(key, value)}
                    </Field>
                  ))}
              </div>
            );
          })}
        </div>
      )}
    </ResultCard>
  );
}

function AuthRequiredRenderer({ payload }) {
  const loginUrl = payload?.data?.login_url;
  const message = payload?.message || "로그인이 필요합니다.";

  return (
    <ResultCard badge="로그인 필요" title="🔐 Microsoft 365 로그인">
      <div className="structuredMessage">{message}</div>
      
      {loginUrl && (
        <div style={{ marginTop: "16px" }}>
          <a
            href={loginUrl}
            target="_blank"
            rel="noreferrer"
            className="openLink"
            style={{
              display: "inline-block",
              padding: "12px 24px",
              backgroundColor: "#0078d4",
              color: "white",
              textDecoration: "none",
              borderRadius: "4px",
              fontWeight: "500",
            }}
          >
            Microsoft 365 로그인
          </a>
        </div>
      )}
    </ResultCard>
  );
}

function GenericRenderer({ payload }) {
  const { type, title, message, data } = payload;

  if (type === "text") {
    return <div className="content">{message || title || "처리했습니다."}</div>;
  }

  return (
    <ResultCard
      badge={String(type ?? "response")}
      title={String(message ?? title ?? "결과")}
    >
      <pre className="jsonView">{JSON.stringify(data ?? payload, null, 2)}</pre>
    </ResultCard>
  );
}

function PayloadRenderer({ response }) {
  if (!response) return <div className="content">응답이 비어 있어요.</div>;

  if (typeof response === "string") {
    return <div className="content">{response}</div>;
  }

  if (typeof response !== "object") {
    return <div className="content">{String(response)}</div>;
  }

  const type = String(response.type ?? "")
    .trim()
    .toUpperCase();

  switch (type) {
    case "TEXT":
      return <div className="content">{response.message || response.title || "처리했습니다."}</div>;


    case "AUTH_REQUIRED":
      return <AuthRequiredRenderer payload={response} />;
    // Calendar
    case "CALENDAR_LIST":
      return <CalendarListRenderer payload={response} />;

    case "CALENDAR_EVENT_CREATED":
      return <CalendarCreatedRenderer payload={response} />;

    case "CALENDAR_CONFLICT":
      return <CalendarConflictRenderer payload={response} />;

    case "CALENDAR_CREATE_CONFIRM_REQUIRED":
      return <CalendarConfirmRenderer payload={response} />;

    // Todo
    case "TODO_LISTS":
      return <TodoListsRenderer payload={response} />;

    case "TODO_LIST":
      return <TodoListRenderer payload={response} />;

    case "TODO_CREATED":
      return <TodoCreatedRenderer payload={response} />;

    case "TODO_COMPLETED":
      return <TodoCompletedRenderer payload={response} />;

    case "TODO_DELETED":
      return <TodoDeletedRenderer payload={response} />;

    // Notification
    case "NOTIFICATION_LIST":
      return <NotificationListRenderer payload={response} />;

    case "NOTIFICATION_CREATED":
      return <NotificationCreatedRenderer payload={response} />;

    case "NOTIFICATION_DISABLED":
      return <NotificationDisabledRenderer payload={response} />;

    // Teams/Lists
    case "TEAMS_LIST":
      return <TeamsListRenderer payload={response} />;

    case "TEAM_LISTS":
      return <TeamListsRenderer payload={response} />;

    case "LIST_ITEMS":
      return <ListItemsRenderer payload={response} />;

    default:
      console.log("UNMATCHED TYPE:", response.type, response);
      return <GenericRenderer payload={response} />;
  }
}
function App() {
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content:
        "안녕하세요. O365 Assistant입니다. 먼저 Microsoft 로그인을 진행해 주세요.",
    },
  ]);
  const [loading, setLoading] = useState(false);
  const [linkCode, setLinkCode] = useState(() => {
    return localStorage.getItem("link_code") || "";
  });

  const startLogin = async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/auth/start`);
      const data = await response.json();

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: {
            type: "AUTH_REQUIRED",
            title: "Microsoft 365 로그인",
            message: `1. 아래 버튼으로 로그인하세요.\n2. 로그인 완료 후 아래 인증코드를 채팅창에 입력하세요.\n\n인증코드: ${data.link_code}`,
            data: {
              login_url: data.login_url,
              link_code: data.link_code,
            },
          },
        },
      ]);
    } catch (error) {
      console.error(error);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "로그인 링크 생성 중 오류가 발생했습니다.",
        },
      ]);
    }
  };

  const checkAuthCode = async (code) => {
    const response = await fetch(
      `${API_BASE_URL}/auth/status?link_code=${encodeURIComponent(code)}`
    );
    const data = await response.json();

    if (data.connected) {
      localStorage.setItem("link_code", code);
      setLinkCode(code);

      setMessages((prev) => [
        ...prev,
        { role: "user", content: code },
        {
          role: "assistant",
          content: `Microsoft 365 연결 완료: ${
            data.name || data.ms_email || "사용자"
          }`,
        },
      ]);
    } else {
      setMessages((prev) => [
        ...prev,
        { role: "user", content: code },
        {
          role: "assistant",
          content:
            "아직 Microsoft 365 연결이 완료되지 않았어요. 로그인 완료 후 인증코드를 다시 입력해 주세요.",
        },
      ]);
    }
  };

  const sendMessage = async () => {
    const trimmed = message.trim();
    if (!trimmed || loading) return;

    setMessage("");

    const looksLikeAuthCode = /^[A-Za-z0-9_-]{10,}$/.test(trimmed);

    if (looksLikeAuthCode) {
      await checkAuthCode(trimmed);
      return;
    }

    if (!linkCode) {
      setMessages((prev) => [
        ...prev,
        { role: "user", content: trimmed },
        {
          role: "assistant",
          content:
            "Microsoft 365 연결이 필요합니다. 왼쪽의 Microsoft 로그인 버튼을 먼저 눌러주세요.",
        },
      ]);
      return;
    }

    setMessages((prev) => [...prev, { role: "user", content: trimmed }]);
    setLoading(true);

    try {
      const response = await fetch(`${API_BASE_URL}/tab/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          link_code: linkCode,
          message: trimmed,
        }),
      });

      const data = await response.json();
      console.log("API RESPONSE:", data);

      const normalized = normalizeAssistantResponse(data);
      console.log("NORMALIZED:", normalized);

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: normalized,
        },
      ]);
    } catch (error) {
      console.error(error);

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content:
            "요청 중 오류가 발생했어요. FastAPI 서버를 확인해 주세요.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const quickPrompts = [
    "금융AI팀 목록 보여줘",
    "금융AI팀 영업자료 분석해줘",
    "오늘 일정 알려줘",
    "오늘 To Do 알려줘",
  ];

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brandIcon">O</div>
          <div>
            <h1>O365 Assistant</h1>
            <p>Teams 업무 자동화</p>
          </div>
        </div>

        <div className="sectionTitle">인증</div>

        <div className="quickList">
          <button className="quickButton" onClick={startLogin}>
            Microsoft 로그인
          </button>

          {linkCode && (
            <button
              className="quickButton"
              onClick={() => {
                localStorage.removeItem("link_code");
                setLinkCode("");
                setMessages((prev) => [
                  ...prev,
                  {
                    role: "assistant",
                    content: "저장된 인증코드를 삭제했습니다.",
                  },
                ]);
              }}
            >
              인증 초기화
            </button>
          )}
        </div>

        <div className="sectionTitle">빠른 실행</div>

        <div className="quickList">
          {quickPrompts.map((prompt) => (
            <button
              key={prompt}
              className="quickButton"
              onClick={() => setMessage(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>
      </aside>

      <main className="chat">
        <header className="chatHeader">
          <div>
            <h2>금융AI팀 Assistant</h2>
            <p>목록, 일정, To Do, 문서 분석을 채팅으로 처리합니다.</p>
          </div>
          <span className="status">{linkCode ? "인증됨" : "로그인 필요"}</span>
        </header>

        <section className="messages">
          {messages.map((m, index) => (
            <div
              key={index}
              className={`messageRow ${
                m.role === "user" ? "user" : "assistant"
              }`}
            >
              <div className="bubble">
                <div className="role">
                  {m.role === "user" ? "나" : "O365 Assistant"}
                </div>

                {m.role === "assistant" ? (
                  typeof m.content === "string" ? (
                    <div className="content">{m.content}</div>
                  ) : (
                    <PayloadRenderer response={m.content} />
                  )
                ) : (
                  <div className="content">{m.content}</div>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="messageRow assistant">
              <div className="bubble">
                <div className="role">O365 Assistant</div>
                <div className="content">분석 중...</div>
              </div>
            </div>
          )}
        </section>

        <footer className="composer">
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="예: 인증코드 입력 또는 오늘 일정 알려줘"
            rows={2}
          />
          <button onClick={sendMessage} disabled={loading}>
            전송
          </button>
        </footer>
      </main>
    </div>
  );
}

export default App;