import { API_BASE_URL } from "../config/api";

export async function createLoginSession() {
  const response = await fetch(`${API_BASE_URL}/auth/start`);
  return response.json();
}

export async function getAuthStatus(code) {
  const response = await fetch(
    `${API_BASE_URL}/auth/status?link_code=${encodeURIComponent(code)}`
  );
  return response.json();
}

