import PayloadRenderer from "../../renderers/PayloadRenderer";

export default function MessageList({ messages, loading, onSelectClarification }) {
  return (
    <section className="messages">
      {messages.map((message, index) => (
        <div
          key={index}
          className={`messageRow ${
            message.role === "user" ? "user" : "assistant"
          }`}
        >
          <div className="bubble">
            <div className="role">
              {message.role === "user" ? "나" : "O365 Assistant"}
            </div>

            {message.role === "assistant" ? (
              typeof message.content === "string" ? (
                <div className="content">{message.content}</div>
              ) : (
                <PayloadRenderer
                  response={message.content}
                  onSelectClarification={onSelectClarification}
                />
              )
            ) : (
              <div className="content">{message.content}</div>
            )}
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
  );
}
