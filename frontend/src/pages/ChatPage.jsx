import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  LoaderCircle,
  MessageCircle,
  RefreshCw,
  SendHorizontal,
  Shield,
  UserMinus,
  UserPlus,
  Users,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import { useChat } from "../hooks/useChat";
import { getConversationTitle } from "../utils/conversationUtils";
import { getMessages } from "../services/messagesApi";
import { buildConversationWsUrl, getWsTicket } from "../services/wsApi";
import { formatMessageTime } from "../utils/formatDate";
import { cn } from "../utils/cn";

function initials(name = "") {
  return name
    .split(" ")
    .filter(Boolean)
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase() || "U";
}

const MAX_MESSAGE_LENGTH = 4000;
const MAX_RECONNECT_DELAY_MS = 15000;
const BASE_RECONNECT_DELAY_MS = 1000;

function mergeMessages(existing, incoming) {
  const map = new Map();
  [...existing, ...incoming].forEach((message) => {
    if (message && typeof message.id === "number") {
      map.set(message.id, message);
    }
  });
  return Array.from(map.values()).sort((a, b) => a.id - b.id);
}

function maxMessageId(messages) {
  return messages.reduce((max, message) => (message.id > max ? message.id : max), 0);
}

function statusLabel(status) {
  switch (status) {
    case "connected":
      return "Connected";
    case "connecting":
      return "Connecting...";
    case "reconnecting":
      return "Reconnecting...";
    case "syncing":
      return "Syncing messages...";
    case "offline":
      return "Offline";
    case "auth_required":
      return "Authentication required";
    case "failed":
      return "Connection failed";
    default:
      return "Disconnected";
  }
}

function statusTone(status) {
  switch (status) {
    case "connected":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "connecting":
    case "reconnecting":
    case "syncing":
      return "bg-amber-50 text-amber-700 border-amber-200";
    case "offline":
    case "failed":
    case "auth_required":
      return "bg-rose-50 text-rose-700 border-rose-200";
    default:
      return "bg-slate-50 text-slate-600 border-slate-200";
  }
}

function isPermanentClose(event) {
  const code = event?.code;
  const reason = String(event?.reason || "").toLowerCase();
  if (code === 1008) return true; // policy/auth/membership/too many connections
  if (code === 1009) return true; // message too large / protocol misuse
  if (code === 1001 && reason.includes("conversation deleted")) return true;
  if (reason.includes("unauthorized")) return true;
  if (reason.includes("membership revoked")) return true;
  if (reason.includes("too many connections")) return true;
  return false;
}

function isAuthFailure(eventOrError) {
  const status = eventOrError?.status;
  const reason = String(eventOrError?.reason || eventOrError?.message || "").toLowerCase();
  return status === 401 || reason.includes("unauthorized") || reason.includes("authentication");
}

function computeBackoffDelay(attempt) {
  const exp = Math.min(MAX_RECONNECT_DELAY_MS, BASE_RECONNECT_DELAY_MS * 2 ** Math.max(0, attempt));
  const jitter = 0.7 + Math.random() * 0.6; // 0.7x - 1.3x
  return Math.round(exp * jitter);
}

export default function ChatPage() {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const {
    users,
    conversations,
    conversationDetails,
    ensureConversationDetails,
    refreshConversationDetails,
    addMemberToConversation,
    removeMemberFromConversation,
    leaveCurrentConversation,
    membershipBusyKey,
    actionError,
  } = useChat();

  const [detailError, setDetailError] = useState("");
  const [detailLoadingFor, setDetailLoadingFor] = useState(null);
  const [messagesState, setMessagesState] = useState({ conversationId: null, items: [], nextCursor: null });
  const [messagesLoadingFor, setMessagesLoadingFor] = useState(null);
  const [messagesError, setMessagesError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [draft, setDraft] = useState("");
  const [composerNotice, setComposerNotice] = useState("");
  const [showDetails, setShowDetails] = useState(false);
  const [memberToAdd, setMemberToAdd] = useState("");
  const [connectionStatus, setConnectionStatus] = useState("idle");
  const [connectionNote, setConnectionNote] = useState("");
  const [sendState, setSendState] = useState("idle"); // idle | sending | sent | failed | uncertain
  const [sendError, setSendError] = useState("");
  const [hasPendingSend, setHasPendingSend] = useState(false);

  const socketRef = useRef(null);
  const lastKnownIdRef = useRef(0);
  const pendingQueueRef = useRef([]);
  const syncingRef = useRef(false);
  const pendingSendRef = useRef(null); // { content, lastKnownIdAtSend }
  const sentNoticeTimerRef = useRef(null);
  const reconnectTimerRef = useRef(null);
  const reconnectAttemptRef = useRef(0);
  const connectFnRef = useRef(null);

  const conversation = conversationId
    ? conversationDetails[conversationId] || conversations.find((item) => String(item.id) === String(conversationId)) || null
    : null;

  useEffect(() => {
    let active = true;
    if (!conversationId || conversationDetails[conversationId]) return undefined;
    queueMicrotask(() => {
      if (active) setDetailLoadingFor(conversationId);
    });
    (async () => {
      setDetailError("");
      try {
        await ensureConversationDetails(conversationId);
      } catch (error) {
        if (active) setDetailError(error?.message || "Unable to load this conversation.");
      } finally {
        if (active) setDetailLoadingFor((current) => (current === conversationId ? null : current));
      }
    })();
    return () => {
      active = false;
    };
  }, [conversationId, conversationDetails, ensureConversationDetails]);

  useEffect(() => {
    let active = true;
    if (!conversationId) return undefined;
    queueMicrotask(() => {
      if (active) {
        setMessagesLoadingFor(conversationId);
        setMessagesError("");
      }
    });
    (async () => {
      try {
        const data = await getMessages(conversationId, { limit: 50 });
        if (!active) return;
        const items = Array.isArray(data?.messages) ? data.messages : [];
        setMessagesState({
          conversationId,
          items,
          nextCursor: data?.next_cursor ?? null,
        });
        lastKnownIdRef.current = Math.max(lastKnownIdRef.current, maxMessageId(items));
      } catch (error) {
        if (active) {
          setMessagesState({ conversationId, items: [], nextCursor: null });
          setMessagesError(error?.message || "Unable to load messages.");
        }
      } finally {
        if (active) setMessagesLoadingFor((current) => (current === conversationId ? null : current));
      }
    })();
    return () => {
      active = false;
    };
  }, [conversationId]);

  // Real-time WebSocket connection for the selected conversation.
  useEffect(() => {
    if (!conversationId || !user) return undefined;

    let disposed = false;
    let manualClose = false;
    let hasConnectedOnce = false;
    let socket = null;
    let connectInFlight = false;
    reconnectAttemptRef.current = 0;
    syncingRef.current = false;
    pendingQueueRef.current = [];
    pendingSendRef.current = null;
    queueMicrotask(() => {
      if (disposed) return;
      setHasPendingSend(false);
      setConnectionStatus("connecting");
      setConnectionNote("");
      setSendState("idle");
      setSendError("");
    });

    const clearReconnectTimer = () => {
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
    };

    const clearSentNoticeTimer = () => {
      if (sentNoticeTimerRef.current) {
        clearTimeout(sentNoticeTimerRef.current);
        sentNoticeTimerRef.current = null;
      }
    };

    const safeSetStatus = (status, note = "") => {
      if (disposed) return;
      setConnectionStatus(status);
      setConnectionNote(note);
    };

    const markSendSent = () => {
      if (disposed) return;
      pendingSendRef.current = null;
      setHasPendingSend(false);
      setDraft("");
      setSendState("sent");
      setSendError("");
      clearSentNoticeTimer();
      sentNoticeTimerRef.current = setTimeout(() => {
        if (!disposed) setSendState((current) => (current === "sent" ? "idle" : current));
      }, 1200);
    };

    const maybeResolvePendingFromMessages = (messages) => {
      const pending = pendingSendRef.current;
      if (!pending || !Array.isArray(messages) || messages.length === 0) return;
      // Single-pending-slot correlation: one in-flight send at a time per conversation.
      // The next canonical own message with id > lastKnownIdAtSend is treated as confirmation.
      // Content is not used as a unique identifier.
      const confirmed = messages.some(
        (message) => message?.sender_id === user.id && typeof message.id === "number" && message.id > pending.lastKnownIdAtSend,
      );
      if (confirmed) markSendSent();
    };

    const mergeIncoming = (messages) => {
      if (disposed || !Array.isArray(messages) || messages.length === 0) return;
      setMessagesState((prev) => {
        if (prev.conversationId !== conversationId) return prev;
        const merged = mergeMessages(prev.items, messages);
        lastKnownIdRef.current = Math.max(lastKnownIdRef.current, maxMessageId(merged));
        return { ...prev, items: merged };
      });
      maybeResolvePendingFromMessages(messages);
    };

    const syncMissedMessages = async (activeSocket) => {
      syncingRef.current = true;
      safeSetStatus("syncing");
      try {
        let cursor = lastKnownIdRef.current || null;
        for (let i = 0; i < 200; i += 1) {
          const data = await getMessages(conversationId, { limit: 50, cursor: cursor ?? undefined });
          if (disposed || socketRef.current !== activeSocket) return;
          const page = Array.isArray(data?.messages) ? data.messages : [];
          if (page.length > 0) {
            mergeIncoming(page);
            cursor = page[page.length - 1].id;
          }
          const next = data?.next_cursor ?? null;
          if (next == null) break;
          cursor = next;
        }

        const queued = pendingQueueRef.current.splice(0, pendingQueueRef.current.length);
        if (queued.length > 0) mergeIncoming(queued);
        if (!disposed && socketRef.current === activeSocket) safeSetStatus("connected");
      } catch (error) {
        if (!disposed && socketRef.current === activeSocket) {
          if (isAuthFailure(error) || error?.status === 401) {
            safeSetStatus("auth_required", error?.message || "Authentication required.");
          } else {
            safeSetStatus("failed", error?.message || "Unable to sync messages.");
          }
        }
      } finally {
        if (socketRef.current === activeSocket) syncingRef.current = false;
      }
    };

    const handleCanonicalMessage = (message) => {
      if (!message || typeof message.id !== "number") return;
      if (syncingRef.current) {
        pendingQueueRef.current.push(message);
        return;
      }
      mergeIncoming([message]);
    };

    const scheduleReconnect = (reason) => {
      if (disposed || manualClose) return;
      if (typeof navigator !== "undefined" && navigator.onLine === false) {
        safeSetStatus("offline", "You are offline. Reconnecting when network returns.");
        return;
      }
      const attempt = reconnectAttemptRef.current;
      const delay = computeBackoffDelay(attempt);
      reconnectAttemptRef.current = attempt + 1;
      safeSetStatus("reconnecting", reason || `Reconnecting in ${Math.ceil(delay / 1000)}s...`);
      clearReconnectTimer();
      reconnectTimerRef.current = setTimeout(() => {
        reconnectTimerRef.current = null;
        void connect();
      }, delay);
    };

    const connect = async () => {
      if (disposed || manualClose || connectInFlight) return;
      if (socketRef.current && (socketRef.current.readyState === WebSocket.OPEN || socketRef.current.readyState === WebSocket.CONNECTING)) {
        return;
      }
      connectInFlight = true;
      safeSetStatus(hasConnectedOnce ? "reconnecting" : "connecting");
      try {
        if (typeof navigator !== "undefined" && navigator.onLine === false) {
          safeSetStatus("offline", "You are offline. Reconnecting when network returns.");
          connectInFlight = false;
          return;
        }

        // Fresh ticket for every connection/reconnection attempt.
        const ticketData = await getWsTicket();
        if (disposed || manualClose) return;
        const ticket = ticketData?.ticket;
        if (!ticket) throw new Error("Missing WebSocket ticket.");

        const url = buildConversationWsUrl(conversationId, ticket);
        socket = new WebSocket(url);
        socketRef.current = socket;

        socket.onmessage = (event) => {
          if (disposed || socketRef.current !== socket) return;
          let payload;
          try {
            payload = JSON.parse(event.data);
          } catch {
            return;
          }
          if (!payload || typeof payload.type !== "string") return;

          if (payload.type === "connected") {
            hasConnectedOnce = true;
            reconnectAttemptRef.current = 0;
            void syncMissedMessages(socket);
            return;
          }

          if (payload.type === "message") {
            handleCanonicalMessage(payload.message);
            return;
          }

          if (payload.type === "error") {
            const detail = typeof payload.detail === "string" ? payload.detail : "WebSocket error.";
            // Recoverable server-side message errors do not necessarily close the socket.
            if (pendingSendRef.current) {
              setSendState("failed");
              setSendError(detail);
              pendingSendRef.current = null; // draft preserved; no auto-resend
              setHasPendingSend(false);
            } else {
              setComposerNotice(detail);
            }
          }
        };

        socket.onclose = (event) => {
          if (socketRef.current === socket) socketRef.current = null;
          if (disposed || manualClose) return;

          if (pendingSendRef.current) {
            setSendState("uncertain");
            setSendError("Connection closed before server confirmation. The message may or may not have been delivered.");
            pendingSendRef.current = null; // draft preserved
            setHasPendingSend(false);
          }

          if (isPermanentClose(event) || isAuthFailure(event)) {
            const reason = event?.reason || "Connection closed.";
            safeSetStatus(isAuthFailure(event) ? "auth_required" : "failed", reason);
            return;
          }

          const reason = event?.reason || "Connection lost.";
          scheduleReconnect(reason);
        };

        socket.onerror = () => {
          // onclose handles reconnect/state.
        };
      } catch (error) {
        if (disposed || manualClose) return;
        if (isAuthFailure(error) || error?.status === 401) {
          safeSetStatus("auth_required", error?.message || "Authentication required.");
          return;
        }
        scheduleReconnect(error?.message || "Unable to connect.");
      } finally {
        connectInFlight = false;
      }
    };

    connectFnRef.current = () => {
      if (disposed) return;
      clearReconnectTimer();
      reconnectAttemptRef.current = 0;
      const current = socketRef.current;
      socketRef.current = null;
      if (current && (current.readyState === WebSocket.OPEN || current.readyState === WebSocket.CONNECTING)) {
        // Detach handlers so this intentional close cannot trigger reconnect/state updates.
        current.onopen = null;
        current.onmessage = null;
        current.onerror = null;
        current.onclose = null;
        try {
          current.close(1000, "Manual reconnect");
        } catch {
          // ignore
        }
      }
      void connect();
    };

    const handleOnline = () => {
      if (disposed) return;
      if (!socketRef.current || socketRef.current.readyState === WebSocket.CLOSED) {
        clearReconnectTimer();
        reconnectAttemptRef.current = 0;
        void connect();
      }
    };

    const handleOffline = () => {
      if (disposed) return;
      clearReconnectTimer();
      safeSetStatus("offline", "You are offline. Reconnecting when network returns.");
    };

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);

    void connect();

    return () => {
      disposed = true;
      manualClose = true;
      connectFnRef.current = null;
      clearReconnectTimer();
      clearSentNoticeTimer();
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      syncingRef.current = false;
      pendingQueueRef.current = [];
      const current = socketRef.current;
      socketRef.current = null;
      const toClose = current || socket;
      if (toClose && (toClose.readyState === WebSocket.OPEN || toClose.readyState === WebSocket.CONNECTING)) {
        try {
          toClose.close(1000, "Conversation changed");
        } catch {
          // ignore
        }
      }
    };
  }, [conversationId, user]);

  const loadingDetail = detailLoadingFor === conversationId && !conversationDetails[conversationId];
  const messagesLoading = messagesLoadingFor === conversationId;
  const messages = messagesState.conversationId === conversationId ? messagesState.items : [];
  const nextCursor = messagesState.conversationId === conversationId ? messagesState.nextCursor : null;
  const title = getConversationTitle(conversation, user?.id);
  const members = useMemo(() => conversation?.members || [], [conversation]);
  const myMembership = members.find((member) => member.user_id === user?.id);
  const isGroup = conversation?.type === "group";
  const isAdmin = isGroup && myMembership?.role === "admin";
  const availableUsers = useMemo(() => {
    const memberIds = new Set(members.map((member) => member.user_id));
    return users.filter((candidate) => !memberIds.has(candidate.id));
  }, [members, users]);

  async function handleLoadMore() {
    if (!conversationId || nextCursor == null || loadingMore) return;
    setLoadingMore(true);
    setMessagesError("");
    try {
      const data = await getMessages(conversationId, { limit: 50, cursor: nextCursor });
      const page = Array.isArray(data?.messages) ? data.messages : [];
      setMessagesState((prev) => {
        if (prev.conversationId !== conversationId) return prev;
        const merged = mergeMessages(prev.items, page);
        lastKnownIdRef.current = Math.max(lastKnownIdRef.current, maxMessageId(merged));
        return { ...prev, items: merged, nextCursor: data?.next_cursor ?? null };
      });
    } catch (error) {
      setMessagesError(error?.message || "Unable to load more messages.");
    } finally {
      setLoadingMore(false);
    }
  }

  function handleDraftChange(value) {
    setDraft(value);
    if (composerNotice) setComposerNotice("");
    if (sendState === "failed" || sendState === "uncertain") {
      setSendState("idle");
      setSendError("");
    }
  }

  function handleComposerSubmit(event) {
    event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed) {
      setComposerNotice("Message cannot be empty.");
      return;
    }
    if (trimmed.length > MAX_MESSAGE_LENGTH) {
      setComposerNotice(`Message is too long (${trimmed.length}/${MAX_MESSAGE_LENGTH}).`);
      return;
    }

    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN || connectionStatus !== "connected") {
      setSendState("failed");
      setSendError("Connection is not ready. Wait for reconnection before sending.");
      return;
    }
    if (sendState === "sending" || pendingSendRef.current) {
      setComposerNotice("A message is already awaiting server confirmation.");
      return;
    }

    setComposerNotice("");
    setSendError("");
    setSendState("sending");
    pendingSendRef.current = { content: trimmed, lastKnownIdAtSend: lastKnownIdRef.current };
    setHasPendingSend(true);

    try {
      socket.send(JSON.stringify({ type: "message", content: trimmed }));
      // Wait for canonical server broadcast to clear sending state and draft.
    } catch (error) {
      pendingSendRef.current = null;
      setHasPendingSend(false);
      setSendState("uncertain");
      setSendError(error?.message || "Unable to confirm message delivery.");
      // draft preserved
    }
  }

  async function handleAddMember() {
    if (!conversationId || !memberToAdd) return;
    const result = await addMemberToConversation(Number(conversationId), Number(memberToAdd));
    if (result) setMemberToAdd("");
  }

  async function handleRemoveMember(member) {
    if (!conversationId) return;
    const confirmed = window.confirm(`Remove ${member.username} from this group?`);
    if (!confirmed) return;
    await removeMemberFromConversation(Number(conversationId), member.user_id);
  }

  async function handleLeaveGroup() {
    if (!conversationId) return;
    const confirmed = window.confirm("Leave this group? You will lose access to its messages.");
    if (!confirmed) return;
    const ok = await leaveCurrentConversation(Number(conversationId));
    if (ok) {
      navigate("/conversations", { replace: true });
    }
  }

  async function handleRefreshDetails() {
    if (!conversationId) return;
    setDetailError("");
    try {
      await refreshConversationDetails(Number(conversationId));
    } catch (error) {
      setDetailError(error?.message || "Unable to refresh conversation details.");
    }
  }

  function handleManualReconnect() {
    if (connectionStatus === "auth_required") return;
    if (typeof connectFnRef.current === "function") connectFnRef.current();
  }

  if (!conversationId) {
    return (
      <div className="flex min-h-0 flex-1 items-center justify-center p-6 md:p-10">
        <div className="max-w-xl text-center">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-3xl bg-brand-soft text-brand">
            <MessageCircle size={28} />
          </div>
          <h1 className="mt-6 text-3xl font-semibold tracking-tight text-ink">Choose a conversation</h1>
          <p className="mt-3 text-sm leading-7 text-muted md:text-base">
            Select someone from the People list to start a direct chat, open an existing conversation, or create a group.
          </p>
        </div>
      </div>
    );
  }

  const detailsPanel = isGroup ? (
    <aside className={cn("shrink-0 border-line bg-white", showDetails ? "flex w-full flex-col border-t xl:w-[340px] xl:border-l xl:border-t-0" : "hidden")}>
      <div className="flex shrink-0 items-center justify-between border-b border-line px-5 py-4">
        <div>
          <p className="text-sm font-semibold text-ink">Group details</p>
          <p className="mt-1 text-xs text-muted">Manage members and permissions.</p>
        </div>
        <button type="button" onClick={() => setShowDetails(false)} className="rounded-lg p-2 text-muted hover:bg-surface-muted hover:text-ink" aria-label="Close details">
          <X size={16} />
        </button>
      </div>
      <div className="scrollbar-thin min-h-0 max-h-[50vh] overflow-y-auto p-5 xl:max-h-none xl:flex-1">
        {actionError ? <div className="mb-4 rounded-2xl border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-700">{actionError}</div> : null}
        <div className="rounded-2xl border border-line bg-surface-muted/40 p-4">
          <p className="text-sm font-semibold text-ink">{conversation?.name || "Group"}</p>
          <p className="mt-1 text-xs text-muted">{members.length} member{members.length === 1 ? "" : "s"}</p>
          <button type="button" onClick={handleRefreshDetails} className="mt-3 text-xs font-medium text-brand hover:text-brand-dark">Refresh details</button>
        </div>

        <div className="mt-6">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Members</p>
          <div className="mt-3 space-y-2">
            {members.map((member) => {
              const busy = membershipBusyKey === `remove:${conversationId}:${member.user_id}`;
              const canRemove = isAdmin && member.user_id !== user?.id;
              return (
                <div key={`${member.user_id}-${member.role}`} className="flex items-center gap-3 rounded-2xl border border-line px-3 py-3">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold text-slate-700">
                    {initials(member.username)}
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-ink">{member.username}</p>
                    <p className="flex items-center gap-1 text-xs text-muted">
                      {member.role === "admin" ? <Shield size={12} /> : null}
                      {member.role}
                      {member.user_id === user?.id ? " (you)" : ""}
                    </p>
                  </div>
                  {canRemove ? (
                    <button
                      type="button"
                      onClick={() => handleRemoveMember(member)}
                      disabled={Boolean(membershipBusyKey)}
                      className="rounded-lg p-2 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:cursor-not-allowed disabled:opacity-60"
                      aria-label={`Remove ${member.username}`}
                      title="Remove member"
                    >
                      {busy ? <LoaderCircle size={16} className="animate-spin" /> : <UserMinus size={16} />}
                    </button>
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>

        {isAdmin ? (
          <div className="mt-6">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Add member</p>
            <div className="mt-3 space-y-3">
              <select
                value={memberToAdd}
                onChange={(event) => setMemberToAdd(event.target.value)}
                className="w-full rounded-xl border border-line bg-white px-3 py-2.5 text-sm text-ink outline-none focus:border-indigo-200 focus:ring-4 focus:ring-indigo-50"
              >
                <option value="">Select a person</option>
                {availableUsers.map((person) => (
                  <option key={person.id} value={person.id}>{person.username}</option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleAddMember}
                disabled={!memberToAdd || Boolean(membershipBusyKey)}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-brand px-4 py-2.5 text-sm font-medium text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
              >
                {membershipBusyKey.startsWith(`add:${conversationId}:`) ? <LoaderCircle size={16} className="animate-spin" /> : <UserPlus size={16} />}
                Add to group
              </button>
              {availableUsers.length === 0 ? <p className="text-xs text-muted">No other users available to add.</p> : null}
            </div>
          </div>
        ) : (
          <p className="mt-6 text-xs text-muted">Only group admins can add or remove members.</p>
        )}

        <div className="mt-8 border-t border-line pt-5">
          <button
            type="button"
            onClick={handleLeaveGroup}
            disabled={Boolean(membershipBusyKey)}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm font-medium text-rose-700 transition hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {membershipBusyKey === `leave:${conversationId}` ? <LoaderCircle size={16} className="animate-spin" /> : null}
            Leave group
          </button>
          <p className="mt-2 text-xs text-muted">If you are the last admin with other members, the backend will block leaving.</p>
        </div>
      </div>
    </aside>
  ) : null;

  const canSend = connectionStatus === "connected" && sendState !== "sending" && !hasPendingSend;
  const showReconnect = ["failed", "offline", "reconnecting", "disconnected"].includes(connectionStatus);

  return (
    <main className="flex min-h-0 flex-1 flex-col overflow-hidden bg-canvas/60 xl:flex-row">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line bg-white/85 px-4 py-4 backdrop-blur md:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <Link
              to="/conversations"
              className="inline-flex rounded-xl p-2 text-muted transition hover:bg-surface-muted hover:text-ink lg:hidden"
              aria-label="Back to conversations"
            >
              <ArrowLeft size={18} />
            </Link>
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-slate-100 text-sm font-semibold text-slate-700">
              {initials(title)}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="truncate text-base font-semibold tracking-tight text-ink">{title}</h1>
                {conversation?.type ? (
                  <span className="hidden rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500 sm:inline-flex">
                    {conversation.type === "group" ? "Group" : "Direct"}
                  </span>
                ) : null}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-muted">
                <span>{isGroup ? `${conversation?.member_count ?? members.length} members` : "Direct conversation"}</span>
                <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5", statusTone(connectionStatus))}>
                  {connectionStatus === "connected" ? <Wifi size={11} /> : <WifiOff size={11} />}
                  {statusLabel(connectionStatus)}
                </span>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {showReconnect ? (
              <button
                type="button"
                onClick={handleManualReconnect}
                className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-3 py-2 text-sm font-medium text-muted transition hover:bg-surface-muted hover:text-ink"
              >
                <RefreshCw size={15} />
                Reconnect
              </button>
            ) : null}
            {isGroup ? (
              <button
                type="button"
                onClick={() => setShowDetails((value) => !value)}
                className={cn(
                  "inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-sm font-medium transition",
                  showDetails ? "border-indigo-200 bg-indigo-50 text-brand" : "border-line bg-white text-muted hover:bg-surface-muted hover:text-ink",
                )}
              >
                <Users size={16} />
                <span className="hidden sm:inline">Group details</span>
              </button>
            ) : null}
          </div>
        </div>

        <div className="flex min-h-0 flex-1 flex-col px-4 py-6 md:px-8">
          <div className="mx-auto flex min-h-0 w-full max-w-4xl flex-1 flex-col gap-4">
            {connectionNote ? (
              <div className={cn("shrink-0 rounded-2xl border px-4 py-3 text-sm", ["failed", "offline", "auth_required"].includes(connectionStatus) ? "border-rose-200 bg-rose-50 text-rose-700" : "border-amber-200 bg-amber-50 text-amber-800")}>
                {connectionNote}
              </div>
            ) : null}

            {loadingDetail && !conversation ? (
              <div className="rounded-[28px] border border-line bg-white p-8 shadow-card">
                <div className="h-5 w-40 animate-pulse rounded bg-slate-100" />
                <div className="mt-4 h-4 w-full max-w-md animate-pulse rounded bg-slate-100" />
              </div>
            ) : null}
            {detailError ? <div className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{detailError}</div> : null}

            <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-[28px] border border-line bg-white shadow-card">
              <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line px-5 py-4">
                <div>
                  <p className="text-sm font-semibold text-ink">Messages</p>
                  <p className="mt-1 text-xs text-muted">Messages are delivered in real time and confirmed by the server.</p>
                </div>
                {nextCursor != null ? (
                  <button
                    type="button"
                    onClick={handleLoadMore}
                    disabled={loadingMore}
                    className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-3 py-2 text-xs font-medium text-muted transition hover:bg-surface-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {loadingMore ? <LoaderCircle size={14} className="animate-spin" /> : null}
                    {loadingMore ? "Loading..." : "Load more"}
                  </button>
                ) : null}
              </div>

              <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-5 py-5">
                {messagesError ? (
                  <div className="mb-4 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
                    <p>{messagesError}</p>
                    <button
                      type="button"
                      onClick={() => {
                        setMessagesError("");
                        setMessagesLoadingFor(conversationId);
                        getMessages(conversationId, { limit: 50 })
                          .then((data) => {
                            const items = Array.isArray(data?.messages) ? data.messages : [];
                            setMessagesState({
                              conversationId,
                              items,
                              nextCursor: data?.next_cursor ?? null,
                            });
                            lastKnownIdRef.current = Math.max(lastKnownIdRef.current, maxMessageId(items));
                          })
                          .catch((error) => setMessagesError(error?.message || "Unable to load messages."))
                          .finally(() => setMessagesLoadingFor((current) => (current === conversationId ? null : current)));
                      }}
                      className="mt-2 font-semibold underline"
                    >
                      Try again
                    </button>
                  </div>
                ) : null}

                {messagesLoading ? (
                  <div className="space-y-3">
                    {[0, 1, 2].map((item) => (
                      <div key={item} className={cn("flex", item % 2 === 0 ? "justify-start" : "justify-end")}>
                        <div className="h-16 w-full max-w-[70%] animate-pulse rounded-2xl bg-slate-100" />
                      </div>
                    ))}
                  </div>
                ) : messages.length === 0 ? (
                  <div className="rounded-2xl border border-dashed border-line bg-surface-muted/50 px-5 py-10 text-center">
                    <p className="text-sm font-medium text-ink">No messages yet</p>
                    <p className="mt-2 text-sm text-muted">Send the first message when the connection is ready.</p>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {messages.map((message) => {
                      const mine = message.sender_id === user?.id;
                      return (
                        <div key={message.id} className={cn("flex", mine ? "justify-end" : "justify-start")}>
                          <div className={cn("max-w-[85%] rounded-2xl px-4 py-3 shadow-sm sm:max-w-[75%]", mine ? "bg-brand text-white" : "bg-surface-muted text-ink")}>
                            {!mine ? <p className="mb-1 text-[11px] font-semibold text-slate-500">{message.sender?.username || "Unknown"}</p> : null}
                            <p className="whitespace-pre-wrap break-words text-sm leading-6">{message.content}</p>
                            <p className={cn("mt-2 text-[11px]", mine ? "text-indigo-100" : "text-slate-400")}>{formatMessageTime(message.created_at)}</p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        <div className="shrink-0 border-t border-line bg-white/90 px-4 py-4 md:px-6">
          <form onSubmit={handleComposerSubmit} className="mx-auto w-full max-w-4xl">
            {composerNotice ? (
              <div className="mb-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{composerNotice}</div>
            ) : null}
            {sendError ? (
              <div className={cn("mb-3 rounded-2xl border px-4 py-3 text-sm", sendState === "uncertain" ? "border-amber-200 bg-amber-50 text-amber-800" : "border-rose-200 bg-rose-50 text-rose-700")}>
                <p className="font-medium">{sendState === "uncertain" ? "Delivery uncertain" : "Message not sent"}</p>
                <p className="mt-1">
                  {sendError}{" "}
                  {sendState === "uncertain"
                    ? "Do not resend automatically. Check the conversation history before trying again."
                    : "Your draft is preserved."}
                </p>
              </div>
            ) : null}
            <div className="rounded-[24px] border border-line bg-white p-2 shadow-sm">
              <textarea
                value={draft}
                onChange={(event) => handleDraftChange(event.target.value)}
                rows={3}
                maxLength={MAX_MESSAGE_LENGTH + 1}
                placeholder={connectionStatus === "connected" ? "Write a message..." : "Waiting for connection..."}
                className="block w-full resize-none rounded-2xl px-3 py-3 text-sm text-ink outline-none placeholder:text-slate-400"
              />
              <div className="flex items-center justify-between gap-3 px-2 pb-1 pt-2">
                <div className="flex items-center gap-3">
                  <p className={cn("text-xs", draft.trim().length > MAX_MESSAGE_LENGTH ? "text-rose-600" : "text-slate-400")}>
                    {draft.trim().length}/{MAX_MESSAGE_LENGTH}
                  </p>
                  {sendState === "sending" ? <p className="text-xs font-medium text-amber-700">Sending...</p> : null}
                  {sendState === "sent" ? <p className="text-xs font-medium text-emerald-700">Sent</p> : null}
                  {sendState === "failed" ? <p className="text-xs font-medium text-rose-700">Failed</p> : null}
                  {sendState === "uncertain" ? <p className="text-xs font-medium text-amber-700">Delivery uncertain</p> : null}
                </div>
                <button
                  type="submit"
                  disabled={!canSend}
                  className="inline-flex items-center gap-2 rounded-xl bg-brand px-4 py-2.5 text-sm font-medium text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {sendState === "sending" ? <LoaderCircle size={16} className="animate-spin" /> : <SendHorizontal size={16} />}
                  {sendState === "sending" ? "Sending" : "Send"}
                </button>
              </div>
            </div>
            <p className="mt-2 text-xs text-muted">
              {connectionStatus === "connected"
                ? "Connected. Messages are sent over WebSocket and appear after server confirmation."
                : "Sending is disabled until the real-time connection is ready."}
            </p>
          </form>
        </div>
      </div>

      {detailsPanel}
    </main>
  );
}
