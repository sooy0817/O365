import PayloadRenderer from "../../renderers/PayloadRenderer";

const LABELS = {
  me: "나",
  assistant: "Assistant",
};

export default function MessageBubble({ message, onSelectClarification }) {
  const isUser = message.role === "user";
  const showMeta = message.showMeta !== false;

  return (
    <div className={`messageBubble ${isUser ? "user" : "assistant"}`}>
      {showMeta && (
        <div className="messageMeta">
          {isUser ? LABELS.me : LABELS.assistant}
        </div>
      )}

      {isUser ? (
        <div className="content">{message.content}</div>
      ) : typeof message.content === "string" ? (
        <div className="content">{message.content}</div>
      ) : (
        <PayloadRenderer
          response={message.content}
          onSelectClarification={onSelectClarification}
        />
      )}
    </div>
  );
}
