import Field from "../../components/common/Field";
import ResultCard from "../../components/common/ResultCard";

export function NotificationListRenderer({ payload }) {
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

export function NotificationCreatedRenderer({ payload }) {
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

export function NotificationDisabledRenderer({ payload }) {
  const disabledRules = payload?.data?.disabled_rules ?? [];
  const title = payload?.title || "알림 비활성화";
  const message = payload?.message;

  return (
    <ResultCard badge="알림 비활성화" title={`🔕 ${title}`} message={message}>
      {disabledRules.length > 0 && (
        <div className="genericList">
          {disabledRules.map((rule, index) => (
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

