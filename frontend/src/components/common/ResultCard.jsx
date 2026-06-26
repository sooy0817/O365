export default function ResultCard({
  badge,
  title,
  message,
  summary,
  children,
  className = "",
  collapsible = false,
  detailLabel = "상세 정보 보기",
  defaultExpanded = false,
}) {
  return (
    <section className={`resultCard ${className}`.trim()}>
      <div className="structuredHeader">
        <div>
          {badge && <div className="structuredType">{badge}</div>}
          <div className="structuredTitle message-result-title">{title}</div>
        </div>
      </div>

      {message && (
        <div className="structuredMessage message-result-description">
          {message}
        </div>
      )}
      {summary}

      {collapsible ? (
        <details className="resultDetails" open={defaultExpanded}>
          <summary>{detailLabel}</summary>
          <div className="resultDetailsBody">{children}</div>
        </details>
      ) : (
        children && <div className="resultBody">{children}</div>
      )}
    </section>
  );
}
