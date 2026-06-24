import { useState } from "react";
import "./App.css";

import { createLoginSession, getAuthStatus } from "./api/authApi";
import { sendChatMessage } from "./api/chatApi";
import ChatHeader from "./components/layout/ChatHeader";
import Composer from "./components/layout/Composer";
import MessageList from "./components/layout/MessageList";
import Sidebar from "./components/layout/Sidebar";
import { normalizeAssistantResponse } from "./utils/normalizeAssistantResponse";

const QUICK_PROMPTS = [
  "금융AI팀 목록 보여줘",
  "금융AI팀 영업자료 분석해줘",
  "오늘 일정 알려줘",
  "오늘 To Do 알려줘",
];

function App() {
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content:
        "안녕하세요. O365 Assistant입니다. 먼저 Microsoft 로그인을 진행해 주세요.",
    },
  ]);
  const [loading, setLoading] = useState(false);
  const [linkCode, setLinkCode] = useState(() => {
    return localStorage.getItem("link_code") || "";
  });

  const startLogin = async () => {
    try {
      const data = await createLoginSession();

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: {
            type: "AUTH_REQUIRED",
            title: "Microsoft 365 로그인",
            message: `1. 아래 버튼으로 로그인하세요.\n2. 로그인 완료 후 아래 인증코드를 채팅창에 입력하세요.\n\n인증코드: ${data.link_code}`,
            data: {
              login_url: data.login_url,
              link_code: data.link_code,
            },
          },
        },
      ]);
    } catch (error) {
      console.error(error);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "로그인 링크 생성 중 오류가 발생했습니다.",
        },
      ]);
    }
  };

  const checkAuthCode = async (code) => {
    const data = await getAuthStatus(code);

    if (data.connected) {
      localStorage.setItem("link_code", code);
      setLinkCode(code);

      setMessages((prev) => [
        ...prev,
        { role: "user", content: code },
        {
          role: "assistant",
          content: `Microsoft 365 연결 완료: ${
            data.name || data.ms_email || "사용자"
          }`,
        },
      ]);
    } else {
      setMessages((prev) => [
        ...prev,
        { role: "user", content: code },
        {
          role: "assistant",
          content:
            "아직 Microsoft 365 연결이 완료되지 않았어요. 로그인 완료 후 인증코드를 다시 입력해 주세요.",
        },
      ]);
    }
  };

  const submitMessage = async (rawMessage) => {
    const trimmed = String(rawMessage ?? "").trim();
    if (!trimmed || loading) return;

    const looksLikeAuthCode = /^[A-Za-z0-9_-]{10,}$/.test(trimmed);

    if (looksLikeAuthCode) {
      await checkAuthCode(trimmed);
      return;
    }

    if (!linkCode) {
      setMessages((prev) => [
        ...prev,
        { role: "user", content: trimmed },
        {
          role: "assistant",
          content:
            "Microsoft 365 연결이 필요합니다. 왼쪽의 Microsoft 로그인 버튼을 먼저 눌러주세요.",
        },
      ]);
      return;
    }

    setMessages((prev) => [...prev, { role: "user", content: trimmed }]);
    setLoading(true);

    try {
      const data = await sendChatMessage(linkCode, trimmed);
      console.log("API RESPONSE:", data);

      const normalized = normalizeAssistantResponse(data);
      console.log("NORMALIZED:", normalized);

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: normalized,
        },
      ]);
    } catch (error) {
      console.error(error);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content:
            "요청 중 오류가 발생했어요. FastAPI 서버를 확인해 주세요.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const sendMessage = async () => {
    const currentMessage = message;
    setMessage("");
    await submitMessage(currentMessage);
  };

  const handleClarificationSelect = async (option) => {
    if (!option?.label || loading) return;
    await submitMessage(option.label);
  };

  const handleKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  };

  const logout = () => {
    localStorage.removeItem("link_code");
    setLinkCode("");
    setMessages((prev) => [
      ...prev,
      {
        role: "assistant",
        content: "저장된 인증코드를 삭제했습니다.",
      },
    ]);
  };

  return (
    <div className="app">
      <Sidebar
        linkCode={linkCode}
        onLogin={startLogin}
        onLogout={logout}
        quickPrompts={QUICK_PROMPTS}
        onSelectPrompt={setMessage}
      />

      <main className="chat">
        <ChatHeader linkCode={linkCode} />
        <MessageList
          messages={messages}
          loading={loading}
          onSelectClarification={handleClarificationSelect}
        />
        <Composer
          message={message}
          loading={loading}
          onMessageChange={setMessage}
          onKeyDown={handleKeyDown}
          onSend={sendMessage}
        />
      </main>
    </div>
  );
}

export default App;
