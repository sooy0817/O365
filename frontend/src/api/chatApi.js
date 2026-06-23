import { API_BASE_URL } from "../config/api";

export async function sendChatMessage(linkCode, message) {
  const response = await fetch(`${API_BASE_URL}/tab/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      link_code: linkCode,
      message,
    }),
  });

  return response.json();
}

