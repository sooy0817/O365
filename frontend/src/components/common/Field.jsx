export default function Field({ label, children }) {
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

