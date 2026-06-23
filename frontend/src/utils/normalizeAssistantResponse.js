export function normalizeAssistantResponse(data) {
  let raw = data.reply ?? data;

  if (typeof raw === "string") {
    try {
      raw = JSON.parse(raw);
    } catch {
      return {
        type: "text",
        message: raw,
        data: {},
      };
    }
  }

  if (raw?.payload) return raw.payload;
  if (raw?.reply?.payload) return raw.reply.payload;

  return raw;
}

