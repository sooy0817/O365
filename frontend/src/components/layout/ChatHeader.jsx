const LABELS = {
  subtitle: "영업 데이터와 Microsoft 365 업무를 대화처럼 빠르게 정리합니다.",
  connected: "연결됨",
  disconnected: "로그인 필요",
};

export default function ChatHeader({ linkCode }) {
  return (
    <header className="chatHeader">
      <div>
        <div className="chatHeaderEyebrow">AI Assistant Workspace</div>
        <h2>O365 Assistant</h2>
        <p>{LABELS.subtitle}</p>
      </div>
      <span className="status">
        {linkCode ? LABELS.connected : LABELS.disconnected}
      </span>
    </header>
  );
}
