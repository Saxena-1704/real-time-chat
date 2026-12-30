export function getConversationTitle(conversation, currentUserId) {
  if (!conversation) return "Conversation";
  if (conversation.type === "group") return conversation.name || "Group chat";
  const other = (conversation.members || []).find((member) => member.user_id !== currentUserId);
  return other?.username || "Direct chat";
}

export function getConversationPreview(conversation) {
  if (!conversation) return "";
  if (conversation.type === "group") {
    const count = conversation.member_count ?? conversation.members?.length ?? 0;
    return `${count} member${count === 1 ? "" : "s"}`;
  }
  return "Direct message";
}

export function getDirectOtherUserId(conversation, currentUserId) {
  if (!conversation || conversation.type !== "direct") return null;
  const members = conversation.members || [];
  const other = members.find((member) => member.user_id !== currentUserId);
  if (other) return other.user_id;

  if (typeof conversation.direct_key === "string" && currentUserId) {
    const ids = conversation.direct_key
      .split(":")
      .map((value) => Number(value))
      .filter((value) => Number.isInteger(value));
    const otherId = ids.find((id) => id !== currentUserId);
    return otherId ?? null;
  }
  return null;
}
