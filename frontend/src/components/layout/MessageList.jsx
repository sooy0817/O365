import LoadingMessage from "./LoadingMessage";
import MessageBubble from "./MessageBubble";

export default function MessageList({
  messages,
  loading,
  onSelectClarification,
}) {
  return (
    <section className="messages">
      {messages.map((message, index) => (
        (() => {
          const previous = messages[index - 1];
          const showMeta = index === 0 || previous?.role !== message.role;

          return (
        <div
          key={index}
          className={`messageRow ${
            message.role === "user" ? "user" : "assistant"
          }`}
        >
          <MessageBubble
            message={{ ...message, showMeta }}
            onSelectClarification={onSelectClarification}
          />
        </div>
          );
        })()
      ))}

      {loading && (
        <div className="messageRow assistant">
          <div className="messageBubble assistant">
            <div className="messageMeta">Assistant</div>
            <LoadingMessage />
          </div>
        </div>
      )}
    </section>
  );
}
