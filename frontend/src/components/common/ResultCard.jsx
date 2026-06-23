export default function ResultCard({ badge, title, message, children }) {
  return (
    <div className="structuredCard">
      <div className="structuredHeader">
        <div>
          {badge && <div className="structuredType">{badge}</div>}
          <div className="structuredTitle">{title}</div>
        </div>
      </div>

      {message && <div className="structuredMessage">{message}</div>}

      {children}
    </div>
  );
}

