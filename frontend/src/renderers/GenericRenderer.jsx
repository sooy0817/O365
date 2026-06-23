import ResultCard from "../components/common/ResultCard";

export default function GenericRenderer({ payload }) {
  const { type, title, message, data } = payload;

  if (type === "text") {
    return <div className="content">{message || title || "처리했습니다."}</div>;
  }

  return (
    <ResultCard
      badge={String(type ?? "response")}
      title={String(message ?? title ?? "결과")}
    >
      <pre className="jsonView">{JSON.stringify(data ?? payload, null, 2)}</pre>
    </ResultCard>
  );
}

