export default function Field({ label, children, highlight = false }) {
  if (
    children === null ||
    children === undefined ||
    children === "" ||
    children === "-"
  ) {
    return null;
  }

  return (
    <div className={`detailRow${highlight ? " detailRowHighlight" : ""}`}>
      <div className="detailLabel">{label}</div>
      <div className={`detailValue${highlight ? " detailValueHighlight" : ""}`}>
        {children}
      </div>
    </div>
  );
}
