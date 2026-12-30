import { post } from "./http";

export function getWsTicket() {
  return post("/auth/ws-ticket");
}

export function buildConversationWsUrl(conversationId, ticket) {
  const explicit = (import.meta.env.VITE_WS_BASE_URL || "").trim().replace(/\/$/, "");
  const params = new URLSearchParams({ ticket });
  if (explicit) {
    return `${explicit}/ws/conversations/${conversationId}?${params.toString()}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/conversations/${conversationId}?${params.toString()}`;
}
