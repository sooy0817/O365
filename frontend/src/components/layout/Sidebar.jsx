export default function Sidebar({
  linkCode,
  onLogin,
  onLogout,
  quickPrompts,
  onSelectPrompt,
}) {
  return (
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
        <button className="quickButton" onClick={onLogin}>
          Microsoft 로그인
        </button>
        {linkCode && (
          <button className="quickButton" onClick={onLogout}>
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
            onClick={() => onSelectPrompt(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>
    </aside>
  );
}

