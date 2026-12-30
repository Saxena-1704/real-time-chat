import { get, post, del } from "./http";

export function getConversations() {
  return get("/conversations");
}

export function getConversation(conversationId) {
  return get(`/conversations/${conversationId}`);
}

export function createDirectConversation(userId) {
  return post("/conversations/direct", { user_id: userId });
}

export function createGroupConversation(name, memberIds = []) {
  return post("/conversations/group", { name, member_ids: memberIds });
}

export function addConversationMember(conversationId, userId) {
  return post(`/conversations/${conversationId}/members`, { user_id: userId });
}

export function removeConversationMember(conversationId, userId) {
  return del(`/conversations/${conversationId}/members/${userId}`);
}

export function leaveConversation(conversationId) {
  return post(`/conversations/${conversationId}/leave`);
}
