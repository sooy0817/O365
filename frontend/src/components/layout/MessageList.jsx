import PayloadRenderer from "../../renderers/PayloadRenderer";

const LABELS = {
  me: "\uB098",
  loading: "\uBD84\uC11D \uC911\uC785\uB2C8\uB2E4...",
};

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
              {message.role === "user" ? LABELS.me : "O365 Assistant"}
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
            <div className="content">{LABELS.loading}</div>
          </div>
        </div>
      )}
    </section>
  );
}
