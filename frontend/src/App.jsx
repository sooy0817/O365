import { useState } from "react";
import "./App.css";

const API_BASE_URL = "http://localhost:8000";

function App() {
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content:
        "안녕하세요. O365 Assistant입니다. 금융AI팀 목록 조회, 영업자료 분석, 일정/To Do 조회를 도와드릴 수 있어요.",
    },
  ]);
  const [loading, setLoading] = useState(false);

  const sendMessage = async () => {
    const trimmed = message.trim();
    if (!trimmed || loading) return;

    setMessages((prev) => [
      ...prev,
      { role: "user", content: trimmed },
    ]);
    setMessage("");
    setLoading(true);

    try {
      const response = await fetch(`${API_BASE_URL}/tab/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          user_id: "tab-test-user",
          message: trimmed,
        }),
      });

      const data = await response.json();

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.reply || "응답이 비어 있어요.",
        },
      ]);
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "요청 중 오류가 발생했어요. FastAPI 서버를 확인해 주세요.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const quickPrompts = [
    "금융AI팀 목록 보여줘",
    "금융AI팀 영업자료 분석해줘",
    "오늘 일정 알려줘",
    "오늘 To Do 알려줘",
  ];

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brandIcon">O</div>
          <div>
            <h1>O365 Assistant</h1>
            <p>Teams 업무 자동화</p>
          </div>
        </div>

        <div className="sectionTitle">빠른 실행</div>

        <div className="quickList">
          {quickPrompts.map((prompt) => (
            <button
              key={prompt}
              className="quickButton"
              onClick={() => setMessage(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>
      </aside>

      <main className="chat">
        <header className="chatHeader">
          <div>
            <h2>금융AI팀 Assistant</h2>
            <p>목록, 일정, To Do, 문서 분석을 채팅으로 처리합니다.</p>
          </div>
          <span className="status">연결됨</span>
        </header>

        <section className="messages">
          {messages.map((m, index) => (
            <div
              key={index}
              className={`messageRow ${m.role === "user" ? "user" : "assistant"}`}
            >
              <div className="bubble">
                <div className="role">
                  {m.role === "user" ? "나" : "O365 Assistant"}
                </div>
                <div className="content">{m.content}</div>
              </div>
            </div>
          ))}

          {loading && (
            <div className="messageRow assistant">
              <div className="bubble">
                <div className="role">O365 Assistant</div>
                <div className="content">분석 중...</div>
              </div>
            </div>
          )}
        </section>

        <footer className="composer">
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="예: 금융AI팀 영업자료 분석해줘"
            rows={2}
          />
          <button onClick={sendMessage} disabled={loading}>
            전송
          </button>
        </footer>
      </main>
    </div>
  );
}

export default App;