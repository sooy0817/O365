const PLACEHOLDER =
  "\uC9C8\uBB38\uC774\uB098 \uC778\uC99D \uCF54\uB4DC\uB97C \uC785\uB825\uD558\uC138\uC694. \uC608: \uC774\uBC88 \uB2EC \uACC4\uC57D \uC608\uC815 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918";

export default function Composer({
  message,
  loading,
  onMessageChange,
  onKeyDown,
  onSend,
}) {
  return (
    <footer className="composer">
      <textarea
        value={message}
        onChange={(event) => onMessageChange(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder={PLACEHOLDER}
        rows={2}
      />
      <button onClick={onSend} disabled={loading} type="button">
        {"\uC804\uC1A1"}
      </button>
    </footer>
  );
}
