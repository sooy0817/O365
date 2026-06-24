const LABELS = {
  subtitle:
    "\uC601\uC5C5 \uB370\uC774\uD130, \uBAA9\uB85D, \uC77C\uC815, To Do\uB97C \uC790\uC5F0\uC5B4\uB85C \uC870\uD68C\uD558\uACE0 \uC815\uB9AC\uD569\uB2C8\uB2E4.",
  connected: "\uC778\uC99D\uB428",
  disconnected: "\uB85C\uADF8\uC778 \uD544\uC694",
};

export default function ChatHeader({ linkCode }) {
  return (
    <header className="chatHeader">
      <div>
        <h2>O365 Assistant</h2>
        <p>{LABELS.subtitle}</p>
      </div>
      <span className="status">
        {linkCode ? LABELS.connected : LABELS.disconnected}
      </span>
    </header>
  );
}
