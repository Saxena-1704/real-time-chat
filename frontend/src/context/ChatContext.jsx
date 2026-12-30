import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "../hooks/useAuth";
import { getUsers } from "../services/usersApi";
import {
  addConversationMember,
  createDirectConversation,
  createGroupConversation,
  getConversation,
  getConversations,
  leaveConversation,
  removeConversationMember,
} from "../services/conversationsApi";
import { getDirectOtherUserId } from "../utils/conversationUtils";
import { ChatContext } from "./chat-context";

function upsertConversation(list, conversation) {
  const next = list.filter((item) => item.id !== conversation.id);
  next.unshift(conversation);
  return next.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime() || b.id - a.id);
}

export function ChatProvider({ children }) {
  const { user } = useAuth();
  const [users, setUsers] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [conversationDetails, setConversationDetails] = useState({});
  const [usersLoading, setUsersLoading] = useState(false);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [usersError, setUsersError] = useState("");
  const [conversationsError, setConversationsError] = useState("");
  const [openingUserId, setOpeningUserId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [membershipBusyKey, setMembershipBusyKey] = useState("");
  const detailsRef = useRef({});

  useEffect(() => {
    detailsRef.current = conversationDetails;
  }, [conversationDetails]);

  const loadUsers = useCallback(async () => {
    setUsersLoading(true);
    setUsersError("");
    try {
      const data = await getUsers();
      setUsers(Array.isArray(data) ? data : []);
    } catch (error) {
      setUsersError(error?.message || "Unable to load people.");
    } finally {
      setUsersLoading(false);
    }
  }, []);

  const loadConversations = useCallback(async () => {
    setConversationsLoading(true);
    setConversationsError("");
    try {
      const data = await getConversations();
      const list = Array.isArray(data) ? data : [];
      setConversations(list);
      return list;
    } catch (error) {
      setConversationsError(error?.message || "Unable to load conversations.");
      return [];
    } finally {
      setConversationsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!user) return;
    const timer = setTimeout(() => {
      void loadUsers();
      void loadConversations();
    }, 0);
    return () => clearTimeout(timer);
  }, [user, loadUsers, loadConversations]);

  const ensureConversationDetails = useCallback(async (conversationId) => {
    if (!conversationId) return null;
    const existing = detailsRef.current[conversationId];
    if (existing) return existing;
    const detail = await getConversation(conversationId);
    setConversationDetails((prev) => ({ ...prev, [conversationId]: detail }));
    setConversations((prev) =>
      prev.some((item) => item.id === detail.id)
        ? prev.map((item) =>
            item.id === detail.id ? { ...item, ...detail, member_count: detail.members?.length ?? item.member_count } : item,
          )
        : prev,
    );
    return detail;
  }, []);

  useEffect(() => {
    if (!user || conversations.length === 0) return;
    const missing = conversations.filter(
      (conversation) => conversation.type === "direct" && !detailsRef.current[conversation.id],
    );
    if (missing.length === 0) return;

    let cancelled = false;
    (async () => {
      const results = await Promise.allSettled(missing.map((conversation) => getConversation(conversation.id)));
      if (cancelled) return;
      setConversationDetails((prev) => {
        const next = { ...prev };
        results.forEach((result) => {
          if (result.status === "fulfilled" && result.value?.id) {
            next[result.value.id] = result.value;
          }
        });
        return next;
      });
    })();

    return () => {
      cancelled = true;
    };
  }, [user, conversations]);

  const openDirectConversation = useCallback(
    async (otherUserId) => {
      if (!otherUserId || openingUserId) return null;
      setActionError("");

      const localMatch = conversations.find((conversation) => {
        if (conversation.type !== "direct") return false;
        const detail = detailsRef.current[conversation.id];
        return getDirectOtherUserId(detail || conversation, user?.id) === otherUserId;
      });
      if (localMatch) {
        return { conversation: localMatch, created: false };
      }

      setOpeningUserId(otherUserId);
      try {
        const detail = await createDirectConversation(otherUserId);
        setConversationDetails((prev) => ({ ...prev, [detail.id]: detail }));
        const summary = {
          id: detail.id,
          name: detail.name,
          type: detail.type,
          created_by: detail.created_by,
          direct_key: detail.direct_key,
          created_at: detail.created_at,
          member_count: detail.members?.length ?? 2,
        };
        setConversations((prev) => upsertConversation(prev, summary));
        return { conversation: summary, created: true };
      } catch (error) {
        setActionError(error?.message || "Unable to open that conversation.");
        return null;
      } finally {
        setOpeningUserId(null);
      }
    },
    [conversations, openingUserId, user?.id],
  );

  const startGroupConversation = useCallback(
    async ({ name, memberIds }) => {
      if (creatingGroup) return null;
      setCreatingGroup(true);
      setActionError("");
      try {
        const detail = await createGroupConversation(name, memberIds);
        setConversationDetails((prev) => ({ ...prev, [detail.id]: detail }));
        const summary = {
          id: detail.id,
          name: detail.name,
          type: detail.type,
          created_by: detail.created_by,
          direct_key: detail.direct_key,
          created_at: detail.created_at,
          member_count: detail.members?.length ?? 1,
        };
        setConversations((prev) => upsertConversation(prev, summary));
        return detail;
      } catch (error) {
        setActionError(error?.message || "Unable to create the group.");
        return null;
      } finally {
        setCreatingGroup(false);
      }
    },
    [creatingGroup],
  );

  const refreshConversationDetails = useCallback(async (conversationId) => {
    if (!conversationId) return null;
    const detail = await getConversation(conversationId);
    setConversationDetails((prev) => ({ ...prev, [conversationId]: detail }));
    setConversations((prev) =>
      prev.map((item) =>
        item.id === detail.id ? { ...item, ...detail, member_count: detail.members?.length ?? item.member_count } : item,
      ),
    );
    return detail;
  }, []);

  const addMemberToConversation = useCallback(async (conversationId, userId) => {
    const key = `add:${conversationId}:${userId}`;
    if (membershipBusyKey) return null;
    setMembershipBusyKey(key);
    setActionError("");
    try {
      await addConversationMember(conversationId, userId);
      return await refreshConversationDetails(conversationId);
    } catch (error) {
      setActionError(error?.message || "Unable to add that member.");
      return null;
    } finally {
      setMembershipBusyKey("");
    }
  }, [membershipBusyKey, refreshConversationDetails]);

  const removeMemberFromConversation = useCallback(async (conversationId, userId) => {
    const key = `remove:${conversationId}:${userId}`;
    if (membershipBusyKey) return null;
    setMembershipBusyKey(key);
    setActionError("");
    try {
      await removeConversationMember(conversationId, userId);
      return await refreshConversationDetails(conversationId);
    } catch (error) {
      setActionError(error?.message || "Unable to remove that member.");
      return null;
    } finally {
      setMembershipBusyKey("");
    }
  }, [membershipBusyKey, refreshConversationDetails]);

  const leaveCurrentConversation = useCallback(async (conversationId) => {
    const key = `leave:${conversationId}`;
    if (membershipBusyKey) return false;
    setMembershipBusyKey(key);
    setActionError("");
    try {
      await leaveConversation(conversationId);
      setConversationDetails((prev) => {
        const next = { ...prev };
        delete next[conversationId];
        return next;
      });
      setConversations((prev) => prev.filter((item) => item.id !== conversationId));
      return true;
    } catch (error) {
      setActionError(error?.message || "Unable to leave this conversation.");
      return false;
    } finally {
      setMembershipBusyKey("");
    }
  }, [membershipBusyKey]);

  const value = useMemo(
    () => ({
      users,
      conversations,
      conversationDetails,
      usersLoading,
      conversationsLoading,
      usersError,
      conversationsError,
      actionError,
      openingUserId,
      creatingGroup,
      membershipBusyKey,
      loadUsers,
      loadConversations,
      ensureConversationDetails,
      refreshConversationDetails,
      openDirectConversation,
      startGroupConversation,
      addMemberToConversation,
      removeMemberFromConversation,
      leaveCurrentConversation,
      setActionError,
    }),
    [
      users,
      conversations,
      conversationDetails,
      usersLoading,
      conversationsLoading,
      usersError,
      conversationsError,
      actionError,
      openingUserId,
      creatingGroup,
      membershipBusyKey,
      loadUsers,
      loadConversations,
      ensureConversationDetails,
      refreshConversationDetails,
      openDirectConversation,
      startGroupConversation,
      addMemberToConversation,
      removeMemberFromConversation,
      leaveCurrentConversation,
    ],
  );

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}
