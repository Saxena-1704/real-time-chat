import { get } from "./http";

export function getMessages(conversationId, { limit = 50, cursor } = {}) {
  const params = new URLSearchParams();
  if (limit) params.set("limit", String(limit));
  if (cursor !== undefined && cursor !== null) params.set("cursor", String(cursor));
  const query = params.toString();
  return get(`/conversations/${conversationId}/messages${query ? `?${query}` : ""}`);
}
