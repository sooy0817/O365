export default function DetailGrid({ children, compact = false }) {
  return (
    <div className={`detailGrid${compact ? " detailGridCompact" : ""}`}>
      {children}
    </div>
  );
}
