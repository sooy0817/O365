import ResultCard from "../../components/common/ResultCard";
import "./NotificationRenderer.css";


const DAY_LABELS = {
  MON: "월",
  TUE: "화",
  WED: "수",
  THU: "목",
  FRI: "금",
  SAT: "토",
  SUN: "일",
};

function formatTime(time) {
  if (!time) return "-";
  return String(time).slice(0, 5);
}

function formatDays(days) {
  if (!days || days.length === 0) return "매일";

  const arr = Array.isArray(days)
    ? days
    : String(days)
        .split(",")
        .map((v) => v.trim())
        .filter(Boolean);

  const weekday = ["MON", "TUE", "WED", "THU", "FRI"];
  const weekend = ["SAT", "SUN"];

  if (weekday.every((d) => arr.includes(d)) && arr.length === 5) return "평일";
  if (weekend.every((d) => arr.includes(d)) && arr.length === 2) return "주말";

  return arr.map((d) => DAY_LABELS[d] || d).join(" · ");
}

function StatusBadge({ active }) {
  return (
    <span className={`notificationStatus ${active ? "active" : "inactive"}`}>
      <span className="notificationStatusDot" />
      {active ? "활성" : "비활성"}
    </span>
  );
}

function NotificationRuleItem({ rule }) {
  const active = rule?.is_active !== false;

  return (
    <div className={`notificationItem ${active ? "" : "disabled"}`}>
      <div className="notificationMain">
        <div className="notificationTime">{formatTime(rule?.send_time)}</div>

        <div className="notificationInfo">
          <div className="notificationDays">{formatDays(rule?.days_of_week)}</div>
          <div className="notificationDesc">{rule?.title || "알림"}</div>
        </div>
      </div>

      <StatusBadge active={active} />
    </div>
  );
}
export function NotificationListRenderer({ payload }) {
  const rules = payload?.data?.rules ?? [];
  const title = payload?.title || "알림 설정 목록";

  return (
    <ResultCard badge="알림 설정" title={title}>
      {rules.length === 0 ? (
        <div className="empty">설정된 알림이 없어요.</div>
      ) : (
        <div className="notificationList">
          {rules.map((rule, index) => (
            <NotificationRuleItem key={rule.id ?? index} rule={rule} />
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function NotificationCreatedRenderer({ payload }) {
  const rule = payload?.data?.rule ?? {};
  const title = payload?.title || "알림 설정 완료";

  return (
    <ResultCard badge="알림 설정" title={`🔔 ${title}`}>
      <NotificationRuleItem rule={rule} />
    </ResultCard>
  );
}

export function NotificationDisabledRenderer({ payload }) {
  const disabledRules = payload?.data?.disabled_rules ?? [];
  const title = payload?.title || "알림 비활성화";
  const message = payload?.message;

  return (
    <ResultCard badge="알림 비활성화" title={`🔕 ${title}`} message={message}>
      {disabledRules.length > 0 && (
        <div className="notificationList">
          {disabledRules.map((rule, index) => (
            <NotificationRuleItem
              key={rule.id ?? index}
              rule={{ ...rule, is_active: false }}
            />
          ))}
        </div>
      )}
    </ResultCard>
  );
}