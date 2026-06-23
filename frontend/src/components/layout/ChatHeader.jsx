export default function ChatHeader({ linkCode }) {
  return (
    <header className="chatHeader">
      <div>
        <h2>금융AI팀 Assistant</h2>
        <p>목록, 일정, To Do, 문서 분석을 채팅으로 처리합니다.</p>
      </div>
      <span className="status">{linkCode ? "인증됨" : "로그인 필요"}</span>
    </header>
  );
}

