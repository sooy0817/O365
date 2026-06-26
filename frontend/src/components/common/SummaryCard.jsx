export default function SummaryCard({ eyebrow, title, meta = [], children }) {
  const visibleMeta = meta.filter(Boolean);

  return (
    <section className="summaryCard">
      {eyebrow && <div className="summaryCardEyebrow">{eyebrow}</div>}
      {title && <div className="summaryCardTitle">{title}</div>}
      {children && <div className="summaryCardBody">{children}</div>}
      {visibleMeta.length > 0 && (
        <div className="summaryMeta">
          {visibleMeta.map((item) => (
            <span className="summaryMetaPill" key={item}>
              {item}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}
