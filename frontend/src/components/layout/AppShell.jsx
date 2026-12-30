import { Outlet, useNavigate, useParams } from "react-router-dom";
import { LogOut, MessageCircle, Search, Users, X } from "lucide-react";
import { useState } from "react";
import { APP_NAME } from "../../utils/constants";
import { useAuth } from "../../hooks/useAuth";
import { useChat } from "../../hooks/useChat";
import { getConversationPreview, getConversationTitle } from "../../utils/conversationUtils";
import { formatConversationTime } from "../../utils/formatDate";
import { cn } from "../../utils/cn";

function initials(name = "") {
  return name
    .split(" ")
    .filter(Boolean)
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase() || "U";
}

function SidebarContent({ onOpenConversation }) {
  const { user, logout } = useAuth();
  const {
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
    loadUsers,
    loadConversations,
    openDirectConversation,
    startGroupConversation,
    setActionError,
  } = useChat();
  const { conversationId } = useParams();
  const [query, setQuery] = useState("");
  const [showGroupForm, setShowGroupForm] = useState(false);
  const [groupName, setGroupName] = useState("");
  const [selectedMemberIds, setSelectedMemberIds] = useState([]);
  const [groupError, setGroupError] = useState("");

  const filteredUsers = users.filter((person) =>
    person.username.toLowerCase().includes(query.trim().toLowerCase()),
  );
  const filteredConversations = conversations.filter((conversation) => {
    const detail = conversationDetails[conversation.id] || conversation;
    const title = getConversationTitle(detail, user?.id);
    return title.toLowerCase().includes(query.trim().toLowerCase());
  });

  async function handleStartChat(personId) {
    const result = await openDirectConversation(personId);
    if (result?.conversation?.id) onOpenConversation(result.conversation.id);
  }

  function toggleMember(id) {
    setSelectedMemberIds((prev) => (prev.includes(id) ? prev.filter((value) => value !== id) : [...prev, id]));
  }

  async function handleCreateGroup(event) {
    event.preventDefault();
    const name = groupName.trim();
    if (!name) {
      setGroupError("Group name is required.");
      return;
    }
    setGroupError("");
    const detail = await startGroupConversation({ name, memberIds: selectedMemberIds });
    if (detail?.id) {
      setGroupName("");
      setSelectedMemberIds([]);
      setShowGroupForm(false);
      onOpenConversation(detail.id);
    }
  }

  return (
    <>
      <div className="px-5 pt-5">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-semibold text-ink">Messages</p>
            <p className="mt-1 text-xs text-muted">Find people and start a conversation.</p>
          </div>
          <button
            type="button"
            onClick={() => {
              const first = filteredUsers[0];
              if (first) handleStartChat(first.id);
            }}
            disabled={filteredUsers.length === 0 || openingUserId !== null}
            className="inline-flex items-center gap-2 rounded-xl bg-brand px-3.5 py-2.5 text-sm font-medium text-white shadow-sm shadow-indigo-200 transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
          >
            New chat
          </button>
        </div>

        <label className="mt-4 flex items-center gap-3 rounded-2xl border border-line bg-surface-muted px-3.5 py-3 text-sm text-muted focus-within:border-indigo-200 focus-within:bg-white focus-within:ring-4 focus-within:ring-indigo-50">
          <Search size={16} className="shrink-0" />
          <input
            className="w-full bg-transparent text-sm text-ink outline-none placeholder:text-slate-400"
            placeholder="Search people or conversations"
            aria-label="Search people or conversations"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>

        {actionError ? (
          <div className="mt-3 flex items-start justify-between gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-700">
            <p>{actionError}</p>
            <button type="button" onClick={() => setActionError("")} className="rounded-md p-1 hover:bg-rose-100" aria-label="Dismiss error">
              <X size={14} />
            </button>
          </div>
        ) : null}
      </div>

      <div className="scrollbar-thin flex-1 overflow-y-auto px-3 py-4">
        <div className="px-2 pb-2">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">People</p>
            <button type="button" onClick={loadUsers} className="text-[11px] font-medium text-brand hover:text-brand-dark">
              Refresh
            </button>
          </div>
          <p className="mt-2 text-xs leading-5 text-muted">Start a direct conversation in one click.</p>
        </div>

        {usersLoading ? (
          <div className="space-y-2 px-2">
            {[0, 1, 2].map((item) => (
              <div key={item} className="h-14 animate-pulse rounded-2xl bg-slate-100" />
            ))}
          </div>
        ) : usersError ? (
          <div className="mx-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            <p>{usersError}</p>
            <button type="button" onClick={loadUsers} className="mt-2 font-semibold underline">Try again</button>
          </div>
        ) : filteredUsers.length === 0 ? (
          <div className="mx-2 rounded-2xl border border-dashed border-line bg-surface-muted/60 px-4 py-5 text-sm text-muted">
            {users.length === 0 ? "No other people have joined yet." : "No people match your search."}
          </div>
        ) : (
          <div className="space-y-1">
            {filteredUsers.map((person) => (
              <button
                key={person.id}
                type="button"
                onClick={() => handleStartChat(person.id)}
                disabled={openingUserId !== null}
                className="flex w-full items-center gap-3 rounded-2xl px-3 py-3 text-left transition hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-70"
              >
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-sm font-semibold text-brand">
                  {initials(person.username)}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-ink">{person.username}</p>
                  <p className="truncate text-xs text-muted">Start a direct message</p>
                </div>
                <span className="rounded-lg px-2.5 py-1.5 text-xs font-semibold text-brand">
                  {openingUserId === person.id ? "Opening..." : "Message"}
                </span>
              </button>
            ))}
          </div>
        )}

        <div className="mt-6 px-2 pb-2">
          <div className="flex items-center justify-between gap-3">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Groups</p>
            <button
              type="button"
              onClick={() => {
                setShowGroupForm((value) => !value);
                setGroupError("");
              }}
              className="text-[11px] font-medium text-brand hover:text-brand-dark"
            >
              {showGroupForm ? "Cancel" : "New group"}
            </button>
          </div>
          <p className="mt-2 text-xs leading-5 text-muted">Create a group and add members now or later.</p>
        </div>

        {showGroupForm ? (
          <form onSubmit={handleCreateGroup} className="mx-2 mb-4 rounded-2xl border border-line bg-surface-muted/50 p-4">
            <label className="block">
              <span className="text-xs font-medium text-slate-600">Group name</span>
              <input
                value={groupName}
                onChange={(event) => setGroupName(event.target.value)}
                maxLength={100}
                className="mt-2 w-full rounded-xl border border-line bg-white px-3 py-2.5 text-sm text-ink outline-none focus:border-indigo-200 focus:ring-4 focus:ring-indigo-50"
                placeholder="e.g. Study Group"
              />
            </label>
            <div className="mt-4">
              <p className="text-xs font-medium text-slate-600">Members (optional)</p>
              <div className="mt-2 max-h-40 space-y-1 overflow-y-auto rounded-xl border border-line bg-white p-2">
                {users.length === 0 ? (
                  <p className="px-2 py-2 text-xs text-muted">No other users to add right now.</p>
                ) : (
                  users.map((person) => (
                    <label key={person.id} className="flex items-center gap-2 rounded-lg px-2 py-2 text-sm text-ink hover:bg-surface-muted">
                      <input
                        type="checkbox"
                        checked={selectedMemberIds.includes(person.id)}
                        onChange={() => toggleMember(person.id)}
                        className="h-4 w-4 rounded border-slate-300 text-brand focus:ring-brand"
                      />
                      <span className="truncate">{person.username}</span>
                    </label>
                  ))
                )}
              </div>
            </div>
            {groupError ? <p className="mt-3 text-xs text-rose-600">{groupError}</p> : null}
            <button
              type="submit"
              disabled={creatingGroup}
              className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-brand px-4 py-2.5 text-sm font-medium text-white transition hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Users size={16} />
              {creatingGroup ? "Creating..." : "Create group"}
            </button>
          </form>
        ) : null}

        <div className="mt-2 px-2 pb-2">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-400">Chats</p>
            <button type="button" onClick={loadConversations} className="text-[11px] font-medium text-brand hover:text-brand-dark">
              Refresh
            </button>
          </div>
        </div>

        {conversationsLoading ? (
          <div className="space-y-2 px-2">
            {[0, 1, 2].map((item) => (
              <div key={item} className="h-16 animate-pulse rounded-2xl bg-slate-100" />
            ))}
          </div>
        ) : conversationsError ? (
          <div className="mx-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            <p>{conversationsError}</p>
            <button type="button" onClick={loadConversations} className="mt-2 font-semibold underline">Try again</button>
          </div>
        ) : filteredConversations.length === 0 ? (
          <div className="mx-2 rounded-2xl border border-dashed border-line bg-surface-muted/60 px-4 py-5 text-sm text-muted">
            {conversations.length === 0 ? "No conversations yet. Start a direct chat or create a group." : "No conversations match your search."}
          </div>
        ) : (
          <div className="space-y-1">
            {filteredConversations.map((conversation) => {
              const detail = conversationDetails[conversation.id] || conversation;
              const title = getConversationTitle(detail, user?.id);
              const preview = getConversationPreview(detail);
              const active = String(conversation.id) === String(conversationId);
              return (
                <button
                  key={conversation.id}
                  type="button"
                  onClick={() => onOpenConversation(conversation.id)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-2xl px-3 py-3 text-left transition",
                    active ? "bg-brand-soft" : "hover:bg-surface-muted",
                  )}
                >
                  <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-slate-100 text-sm font-semibold text-slate-700">
                    {initials(title)}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-3">
                      <p className="truncate text-sm font-semibold text-ink">{title}</p>
                      <span className="shrink-0 text-[11px] text-slate-400">{formatConversationTime(conversation.created_at)}</span>
                    </div>
                    <p className="mt-1 truncate text-xs text-muted">{preview}</p>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div className="border-t border-line p-4">
        <div className="flex items-center gap-3 rounded-2xl px-2 py-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-900 text-sm font-semibold text-white">
            {initials(user?.username)}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-ink">{user?.username || "Account"}</p>
            <p className="truncate text-xs text-muted">{user?.email || ""}</p>
          </div>
          <button
            type="button"
            onClick={() => logout()}
            className="rounded-xl p-2 text-muted transition hover:bg-surface-muted hover:text-ink"
            aria-label="Log out"
            title="Log out"
          >
            <LogOut size={18} />
          </button>
        </div>
      </div>
    </>
  );
}

export default function AppShell() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const { conversationId } = useParams();

  function handleOpenConversation(id) {
    navigate(`/conversations/${id}`);
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <div className="mx-auto flex min-h-screen max-w-[1680px]">
        <aside className="hidden w-[340px] shrink-0 border-r border-line bg-white/90 backdrop-blur xl:flex xl:flex-col">
          <div className="flex items-center justify-between border-b border-line px-6 py-5">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-brand text-white shadow-sm shadow-indigo-200">
                <MessageCircle size={20} />
              </div>
              <div>
                <p className="text-[15px] font-semibold tracking-tight text-ink">{APP_NAME}</p>
                <p className="text-xs text-muted">Focused conversations</p>
              </div>
            </div>
          </div>
          <SidebarContent onOpenConversation={handleOpenConversation} />
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center justify-between border-b border-line bg-white/80 px-4 py-4 backdrop-blur md:px-6 xl:hidden">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-brand text-white shadow-sm shadow-indigo-200">
                <MessageCircle size={20} />
              </div>
              <div>
                <p className="text-[15px] font-semibold tracking-tight text-ink">{APP_NAME}</p>
                <p className="text-xs text-muted">{user?.username ? `Signed in as ${user.username}` : "Messages"}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => logout()}
              className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-3 py-2 text-sm font-medium text-muted transition hover:bg-surface-muted hover:text-ink"
            >
              <LogOut size={16} />
              <span className="hidden sm:inline">Log out</span>
            </button>
          </header>

          <div className="flex min-h-0 flex-1">
            <div className={cn("min-h-0 w-full border-r border-line bg-white lg:w-[360px] xl:hidden", conversationId ? "hidden lg:block" : "block")}>
              <SidebarContent onOpenConversation={handleOpenConversation} />
            </div>
            <div className={cn("min-h-0 flex-1", !conversationId ? "hidden lg:flex" : "flex")}>
              <Outlet />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
