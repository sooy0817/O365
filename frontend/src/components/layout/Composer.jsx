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
        placeholder="예: 인증코드 입력 또는 오늘 일정 알려줘"
        rows={2}
      />
      <button onClick={onSend} disabled={loading}>
        전송
      </button>
    </footer>
  );
}

