const PLACEHOLDER = "영업 데이터, 일정, To Do에 대해 물어보세요";

export default function Composer({
  message,
  loading,
  onMessageChange,
  onKeyDown,
  onSend,
}) {
  return (
    <footer className="composer">
      <div className="composerSurface">
        <textarea
          value={message}
          onChange={(event) => onMessageChange(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder={PLACEHOLDER}
          rows={2}
        />
        <button onClick={onSend} disabled={loading} type="button" aria-label="전송">
          ↑
        </button>
      </div>
    </footer>
  );
}
