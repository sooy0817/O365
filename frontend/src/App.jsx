import { useState } from "react";
import "./App.css";

import { createLoginSession, getAuthStatus } from "./api/authApi";
import { sendChatMessage } from "./api/chatApi";
import ChatHeader from "./components/layout/ChatHeader";
import Composer from "./components/layout/Composer";
import MessageList from "./components/layout/MessageList";
import Sidebar from "./components/layout/Sidebar";
import { normalizeAssistantResponse } from "./utils/normalizeAssistantResponse";

const TEXT = {
  welcome:
    "\uC548\uB155\uD558\uC138\uC694. O365 Assistant\uC785\uB2C8\uB2E4. \uBA3C\uC800 Microsoft \uB85C\uADF8\uC778\uC744 \uC9C4\uD589\uD574 \uC8FC\uC138\uC694.",
  loginTitle: "Microsoft 365 \uB85C\uADF8\uC778",
  loginMessage: (linkCode) =>
    `1. \uC544\uB798 \uBC84\uD2BC\uC73C\uB85C \uB85C\uADF8\uC778\uD574 \uC8FC\uC138\uC694.\n2. \uB85C\uADF8\uC778 \uC644\uB8CC \uD6C4 \uC544\uB798 \uC778\uC99D \uCF54\uB4DC\uB97C \uCC44\uD305\uCC3D\uC5D0 \uC785\uB825\uD574 \uC8FC\uC138\uC694.\n\n\uC778\uC99D \uCF54\uB4DC: ${linkCode}`,
  loginLinkError:
    "\uB85C\uADF8\uC778 \uB9C1\uD06C \uC0DD\uC131 \uC911 \uC624\uB958\uAC00 \uBC1C\uC0DD\uD588\uC2B5\uB2C8\uB2E4.",
  connected: (name) =>
    `Microsoft 365 \uC5F0\uACB0 \uC644\uB8CC: ${name || "\uC0AC\uC6A9\uC790"}`,
  notConnected:
    "\uC544\uC9C1 Microsoft 365 \uC5F0\uACB0\uC774 \uC644\uB8CC\uB418\uC9C0 \uC54A\uC558\uC5B4\uC694. \uB85C\uADF8\uC778 \uC644\uB8CC \uD6C4 \uC778\uC99D \uCF54\uB4DC\uB97C \uB2E4\uC2DC \uC785\uB825\uD574 \uC8FC\uC138\uC694.",
  loginRequired:
    "Microsoft 365 \uC5F0\uACB0\uC774 \uD544\uC694\uD569\uB2C8\uB2E4. \uC67C\uCABD \uC704 \uB85C\uADF8\uC778 \uBC84\uD2BC\uC744 \uBA3C\uC800 \uB20C\uB7EC \uC8FC\uC138\uC694.",
  requestError:
    "\uC694\uCCAD \uC911 \uC624\uB958\uAC00 \uBC1C\uC0DD\uD588\uC5B4\uC694. FastAPI \uC11C\uBC84 \uC0C1\uD0DC\uB97C \uD55C \uBC88 \uD655\uC778\uD574 \uC8FC\uC138\uC694.",
  logoutDone:
    "\uC800\uC7A5\uB41C \uC778\uC99D \uCF54\uB4DC\uB97C \uD574\uC81C\uD588\uC2B5\uB2C8\uB2E4.",
};

const QUICK_PROMPT_GROUPS = [
  {
    title: "\uC601\uC5C5 \uD604\uD669",
    prompts: [
      "\uC804\uCCB4 \uC601\uC5C5 \uD604\uD669 \uC694\uC57D\uD574\uC918",
      "\uC774\uBC88 \uB2EC \uACC4\uC57D \uC608\uC815 \uC0AC\uC5C5 \uD604\uD669 \uC694\uC57D\uD574\uC918",
      "\uC218\uD589\uC911\uC778 \uC0AC\uC5C5 \uD604\uD669 \uC694\uC57D\uD574\uC918",
      "\uACC4\uC57D\uC0C1\uD0DC\uAC00 \uC9C4\uD589\uC911\uC778 \uC0AC\uC5C5\uB9CC \uBCF4\uC5EC\uC918",
      "\uC0AC\uC5C5\uAE08\uC561\uC774 1\uC5B5 \uC774\uC0C1\uC778 \uC0AC\uC5C5 \uD604\uD669 \uC694\uC57D\uD574\uC918",
    ],
  },
  {
    title: "\uC601\uC5C5 \uC77C\uC815\u00B7\uB9C8\uAC10",
    prompts: [
      "3\uC77C \uB0B4\uB85C \uC785\uCC30 \uB9C8\uAC10\uC778 \uC0AC\uC5C5 \uC54C\uB824\uC918",
      "\uC774\uBC88 \uC8FC \uC81C\uC548\uC11C \uC81C\uCD9C \uC608\uC815 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uC774\uBC88 \uB2EC \uACC4\uC57D \uC608\uC815 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uB2E4\uC74C \uC8FC \uC120\uAE08 \uC608\uC815\uC778 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uC774\uBC88 \uB2EC \uD504\uB85C\uC81D\uD2B8 \uC885\uB8CC \uC608\uC815 \uC0AC\uC5C5 \uC54C\uB824\uC918",
    ],
  },
  {
    title: "\uC218\uAE08\u00B7\uB9E4\uCD9C",
    prompts: [
      "\uC774\uBC88 \uB2EC \uC608\uC0C1 \uC218\uAE08\uC561 \uC54C\uB824\uC918",
      "\uD604\uC7AC \uC218\uAE08 \uC5F0\uCCB4 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uC120\uAE08 \uBABB \uBC1B\uC740 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uC794\uAE08 \uBABB \uBC1B\uC740 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uC0AC\uC5C5\uAE08\uC561 5\uCC9C\uB9CC \uC774\uC0C1\uC774\uBA74\uC11C \uC218\uAE08\uC0C1\uD0DC\uAC00 \uC5F0\uCCB4\uC778 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
    ],
  },
  {
    title: "\uB2F4\uB2F9\uC790\u00B7\uBD80\uC11C",
    prompts: [
      "\uBC15\uB300\uB9AC \uB2F4\uB2F9 \uC0AC\uC5C5\uB9CC \uBCF4\uC5EC\uC918",
      "\uC601\uC5C51\uD300 \uC0AC\uC5C5 \uD604\uD669 \uC694\uC57D\uD574\uC918",
      "\uC601\uC5C52\uD300 \uC0AC\uC5C5\uB9CC \uBCF4\uC5EC\uC918",
      "\uC6B0\uC120\uC21C\uC704\uAC00 \uB192\uC74C\uC778 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
    ],
  },
  {
    title: "\uC870\uD569 \uC870\uAC74",
    prompts: [
      "\uBC15\uB300\uB9AC \uB2F4\uB2F9 \uC0AC\uC5C5 \uC911 \uC774\uBC88 \uB2EC \uACC4\uC57D \uC608\uC815 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uC9C4\uD589\uC911\uC778 \uC0AC\uC5C5 \uC911 \uC0AC\uC5C5\uAE08\uC561 1\uC5B5 \uC774\uC0C1\uC778 \uAC74 \uBCF4\uC5EC\uC918",
      "\uC785\uCC30 \uB9C8\uAC10\uC774 \uC774\uBC88 \uB2EC\uC774\uBA74\uC11C \uC6B0\uC120\uC21C\uC704\uAC00 \uB192\uC74C\uC778 \uC0AC\uC5C5 \uBCF4\uC5EC\uC918",
      "\uC601\uC5C51\uD300 \uC0AC\uC5C5 \uC911 \uD504\uB85C\uC81D\uD2B8 \uC885\uB8CC\uAC00 \uC774\uBC88 \uB2EC\uC778 \uAC74 \uBCF4\uC5EC\uC918",
    ],
  },
  {
    title: "\uBAA9\uB85D",
    prompts: [
      "Teams \uBAA9\uB85D \uBCF4\uC5EC\uC918",
      "\uC0AC\uC774\uD2B8 Lists \uBAA9\uB85D \uBCF4\uC5EC\uC918",
      "\uBAA9\uB85D \uD56D\uBAA9 \uBCF4\uC5EC\uC918",
    ],
  },
  {
    title: "\uC77C\uC815",
    prompts: [
      "\uC624\uB298 \uC77C\uC815 \uC54C\uB824\uC918",
      "\uC774\uBC88 \uC8FC \uC77C\uC815 \uC54C\uB824\uC918",
    ],
  },
  {
    title: "To Do",
    prompts: ["\uC624\uB298 To Do \uC54C\uB824\uC918"],
  },
];

function App() {
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content: TEXT.welcome,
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
            title: TEXT.loginTitle,
            message: TEXT.loginMessage(data.link_code),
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
          content: TEXT.loginLinkError,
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
          content: TEXT.connected(data.name || data.ms_email),
        },
      ]);
    } else {
      setMessages((prev) => [
        ...prev,
        { role: "user", content: code },
        {
          role: "assistant",
          content: TEXT.notConnected,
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
          content: TEXT.loginRequired,
        },
      ]);
      return;
    }

    setMessages((prev) => [...prev, { role: "user", content: trimmed }]);
    setLoading(true);

    try {
      const data = await sendChatMessage(linkCode, trimmed);
      const normalized = normalizeAssistantResponse(data);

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
          content: TEXT.requestError,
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

  const handleQuickPrompt = async (prompt) => {
    await submitMessage(prompt);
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
        content: TEXT.logoutDone,
      },
    ]);
  };

  return (
    <div className="appShell">
      <div className="app">
        <Sidebar
          linkCode={linkCode}
          onLogin={startLogin}
          onLogout={logout}
          quickPromptGroups={QUICK_PROMPT_GROUPS}
          onSelectPrompt={handleQuickPrompt}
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
    </div>
  );
}

export default App;
