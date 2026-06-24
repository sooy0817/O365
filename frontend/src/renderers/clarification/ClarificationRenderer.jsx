import ResultCard from "../../components/common/ResultCard";
import "./ClarificationRenderer.css";

export default function ClarificationRenderer({ payload, onSelect }) {
  const options = payload?.data?.options ?? [];

  return (
    <ResultCard
      badge="추가 질문"
      title={payload?.title || "추가 정보가 필요합니다"}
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
        <div className="clarificationHint">
          선택지 대신 원하는 내용을 직접 입력해도 됩니다.
        </div>
      )}
    </ResultCard>
  );
}
