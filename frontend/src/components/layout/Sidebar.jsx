const LABELS = {
  brandDescription:
    "\uC601\uC5C5, \uC77C\uC815, To Do\uB97C \uD55C \uACF3\uC5D0\uC11C \uB2E4\uB8E8\uB294 \uC5C5\uBB34 \uB3C4\uC6B0\uBBF8",
  connected: "\uC5F0\uACB0\uB428",
  loginRequired: "\uB85C\uADF8\uC778 \uD544\uC694",
  login: "\uB85C\uADF8\uC778",
  reset: "\uD574\uC81C",
  quickActions: "\uBE60\uB978 \uC2E4\uD589",
};

function SidebarGroup({ title, prompts, onSelectPrompt, defaultOpen = false }) {
  return (
    <details className="sidebarGroup" open={defaultOpen}>
      <summary className="sidebarGroupSummary">
        <span>{title}</span>
        <span className="sidebarGroupChevron" aria-hidden="true">
          {"\u25BE"}
        </span>
      </summary>

      <div className="quickList">
        {prompts.map((prompt) => (
          <button
            key={prompt}
            className="quickButton"
            type="button"
            onClick={() => onSelectPrompt(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>
    </details>
  );
}

export default function Sidebar({
  linkCode,
  onLogin,
  onLogout,
  quickPromptGroups,
  onSelectPrompt,
}) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brandIcon">O</div>
        <div className="brandCopy">
          <h1>O365 Assistant</h1>
          <p>{LABELS.brandDescription}</p>
        </div>
      </div>

      <div className="authBar">
        <span className={`authPill ${linkCode ? "connected" : ""}`}>
          {linkCode ? LABELS.connected : LABELS.loginRequired}
        </span>
        <div className="authActions">
          <button className="miniButton primary" type="button" onClick={onLogin}>
            {LABELS.login}
          </button>
          {linkCode && (
            <button className="miniButton" type="button" onClick={onLogout}>
              {LABELS.reset}
            </button>
          )}
        </div>
      </div>

      <div className="sidebarSectionHeading">{LABELS.quickActions}</div>

      <div className="quickGroups">
        {quickPromptGroups.map((group, index) => (
          <SidebarGroup
            key={group.title}
            title={group.title}
            prompts={group.prompts}
            onSelectPrompt={onSelectPrompt}
            defaultOpen={index === 0}
          />
        ))}
      </div>
    </aside>
  );
}
