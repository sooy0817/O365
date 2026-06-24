import ResultCard from "../../components/common/ResultCard";
import "./ClarificationRenderer.css";

const LABELS = {
  badge: "\uCD94\uAC00 \uC9C8\uBB38",
  title: "\uCD94\uAC00 \uC815\uBCF4\uAC00 \uD544\uC694\uD569\uB2C8\uB2E4.",
  hint:
    "\uC120\uD0DD\uC9C0 \uC678\uC5D0 \uC6D0\uD558\uB294 \uB0B4\uC6A9\uC744 \uC9C1\uC811 \uC785\uB825\uD574\uB3C4 \uB429\uB2C8\uB2E4.",
};

export default function ClarificationRenderer({ payload, onSelect }) {
  const options = payload?.data?.options ?? [];

  return (
    <ResultCard
      badge={LABELS.badge}
      title={payload?.title || LABELS.title}
      message={payload?.message}
    >
      <div className="clarificationOptions">
        {options.map((option) => (
          <button
            className="clarificationOption"
            key={option.id}
            type="button"
            onClick={() => onSelect?.(option)}
          >
            <span>{option.label}</span>
            {option.description && <small>{option.description}</small>}
          </button>
        ))}
      </div>
      {payload?.data?.allow_free_text && (
        <div className="clarificationHint">{LABELS.hint}</div>
      )}
    </ResultCard>
  );
}
