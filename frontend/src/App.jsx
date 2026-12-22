
import MyChatGPTLogo from "./MyChatGPTLogo";

import { useState, useEffect, useRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import "highlight.js/styles/github-dark.css";

const API = "";

// FastAPI validation errors return detail as an array of objects;
// other errors return a string. Render either readably.
const formatApiError = (data, fallback) => {
  const detail = data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item) => item?.msg || "Invalid input").join("; ");
  }
  return fallback;
};

function App() {
  // Authentication
  const [accounts, setAccounts] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("mychat_accounts") || "[]");
    } catch {
      return [];
    }
  });

  const [token, setToken] = useState("");
  const [currentUser, setCurrentUser] = useState(null);
  const [authView, setAuthView] = useState("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState("");
  const [accountMenu, setAccountMenu] = useState(false);

  // Chat
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [loading, setLoading] = useState(false);

  // UI
  const [sidebarOpen, setSidebarOpen] = useState(
    () => typeof window === "undefined" || window.innerWidth >= 768
  );
  const [darkMode, setDarkMode] = useState(() => {
    try {
      return localStorage.getItem("mychat_theme") !== "light";
    } catch {
      return true;
    }
  });
  const [modelsData, setModelsData] = useState(null);
  const [selectedModelKey, setSelectedModelKey] = useState("");
  const [activeView, setActiveView] = useState("home");
  const [search, setSearch] = useState("");
  const [menuId, setMenuId] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState("");
  const [selectedImage, setSelectedImage] = useState(null);
  const [imagePreview, setImagePreview] = useState(null);
  const [attachmentOpen, setAttachmentOpen] = useState(false);

  const bottomRef = useRef(null);
  const imageInputRef = useRef(null);
  const cameraInputRef = useRef(null);
  const editInputRef = useRef(null);

  const theme = darkMode
    ? {
        page: "bg-[#212121] text-[#ececec]",
        sidebar: "bg-[#171717] border-white/10",
        hover: "hover:bg-[#303030]",
        selected: "bg-[#303030]",
        card: "bg-[#292929] border-white/10 hover:bg-[#333333]",
        input: "bg-[#303030] border-white/15",
        muted: "text-[#9b9b9b]",
        secondary: "text-[#d1d1d1]",
        header: "border-white/10",
        menu: "bg-[#262626] border-white/10",
        avatar: "bg-[#424242]",
      }
    : {
        page: "bg-white text-[#202123]",
        sidebar: "bg-[#f9f9f9] border-gray-200",
        hover: "hover:bg-gray-200",
        selected: "bg-gray-200",
        card: "bg-white border-gray-200 hover:bg-gray-100",
        input: "bg-white border-gray-300",
        muted: "text-gray-500",
        secondary: "text-gray-700",
        header: "border-gray-200",
        menu: "bg-white border-gray-200",
        avatar: "bg-gray-200",
      };

  // Authentication headers
  const authHeaders = () => ({
    Authorization: `Bearer ${token}`,
  });

  // Persist theme choice across refreshes
  useEffect(() => {
    try {
      localStorage.setItem("mychat_theme", darkMode ? "dark" : "light");
    } catch {
      /* storage unavailable */
    }
  }, [darkMode]);

  // Load configured AI providers/models and MCP status for this user
  useEffect(() => {
    if (!token || !currentUser) return;

    let cancelled = false;

    const loadModels = async () => {
      try {
        const response = await fetch(`${API}/api/models`, {
          headers: authHeaders(),
        });

        if (!response.ok) return;

        const data = await response.json();

        if (cancelled) return;

        setModelsData(data);

        const saved = localStorage.getItem(
          `mychat_model_${currentUser.id}`
        );
        if (saved) setSelectedModelKey(saved);
      } catch {
        /* selector simply stays on server default */
      }
    };

    loadModels();

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, currentUser?.id]);

  // Save account list
  const saveAccounts = (list) => {
    setAccounts(list);
    localStorage.setItem("mychat_accounts", JSON.stringify(list));
  };

  // Login existing account
  const login = async (email = authEmail, password = authPassword) => {
    setAuthLoading(true);
    setAuthError("");

    try {
      const response = await fetch(`${API}/api/login`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          email,
          password,
        }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(formatApiError(data, "Login failed"));
      }

      const account = {
        token: data.access_token,
        user: data.user,
      };

      const updated = [
        ...accounts.filter(
          (item) => item.user.id !== account.user.id
        ),
        account,
      ];

      saveAccounts(updated);
      setToken(account.token);
      setCurrentUser(account.user);
      setAuthPassword("");
      setAuthEmail("");
      setAuthName("");
      setMessages([]);
      setConversationId(null);
      setActiveView("home");
    } catch (error) {
      setAuthError(error.message);
    } finally {
      setAuthLoading(false);
    }
  };

  // Register new account
  const register = async (event) => {
    event.preventDefault();

    setAuthLoading(true);
    setAuthError("");

    try {
      const response = await fetch(`${API}/api/register`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          name: authName.trim(),
          email: authEmail.trim(),
          password: authPassword,
        }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(formatApiError(data, "Registration failed"));
      }

      await login(authEmail.trim(), authPassword);
    } catch (error) {
      setAuthError(error.message);
    } finally {
      setAuthLoading(false);
    }
  };

  // Switch account
  const switchAccount = (account) => {
    setToken(account.token);
    setCurrentUser(account.user);
    setMessages([]);
    setConversationId(null);
    setConversations([]);
    setActiveView("home");
    setAccountMenu(false);
    setMenuId(null);
  };

  // Logout current account
  const logout = () => {
    if (!currentUser) return;

    // Best effort: tell the server to clear the HttpOnly login cookie.
    if (token) {
      fetch(`${API}/api/logout`, {
        method: "POST",
        headers: authHeaders(),
      }).catch(() => {});
    }

    const updated = accounts.filter(
      (item) => item.user.id !== currentUser.id
    );

    saveAccounts(updated);
    setToken("");
    setCurrentUser(null);
    setMessages([]);
    setConversations([]);
    setConversationId(null);
    setActiveView("home");
    setAccountMenu(false);
    setAuthView("login");
  };

  // Logout all accounts
  const logoutAll = () => {
    if (token) {
      fetch(`${API}/api/logout`, {
        method: "POST",
        headers: authHeaders(),
      }).catch(() => {});
    }

    saveAccounts([]);
    setToken("");
    setCurrentUser(null);
    setMessages([]);
    setConversations([]);
    setConversationId(null);
    setAccountMenu(false);
    setAuthView("login");
  };

  // Restore last account
  useEffect(() => {
    if (!token && accounts.length > 0) {
      switchAccount(accounts[accounts.length - 1]);
    }
  }, []);

  // Verify current token
  useEffect(() => {
    if (!token) return;

    let cancelled = false;

    const verify = async () => {
      try {
        const response = await fetch(`${API}/api/me`, {
          headers: authHeaders(),
        });

        if (!response.ok) throw new Error("Session expired");

        const user = await response.json();

        if (!cancelled) {
          setCurrentUser(user);
        }
      } catch {
        if (!cancelled) {
          setToken("");
          setCurrentUser(null);
          setMessages([]);
          setConversations([]);
        }
      }
    };

    verify();

    return () => {
      cancelled = true;
    };
  }, [token]);

  // Load conversations
  const loadConversations = async () => {
    if (!token) return;

    try {
      const response = await fetch(`${API}/api/conversations`, {
        headers: authHeaders(),
      });

      if (!response.ok) throw new Error("Unable to load conversations");

      const data = await response.json();
      setConversations(data.conversations || []);
    } catch (error) {
      console.error("History error:", error);
    }
  };

  useEffect(() => {
    if (token && currentUser) {
      loadConversations();
    }
  }, [token, currentUser]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    if (editingId !== null) editInputRef.current?.focus();
  }, [editingId]);

  // New chat
  const newChat = () => {
    if (loading) return;

    setMessages([]);
    setConversationId(null);
    setMessage("");
    setSelectedImage(null);
    setImagePreview(null);
    setAttachmentOpen(false);
    setActiveView("home");
    setMenuId(null);
  };

  // Open chat
  const openConversation = async (id) => {
    if (loading) return;

    try {
      const response = await fetch(
        `${API}/api/conversations/${id}`,
        { headers: authHeaders() }
      );

      if (!response.ok) throw new Error("Could not open conversation");

      const data = await response.json();

      setConversationId(data.conversation_id);
      setMessages(data.messages || []);
      setMessage("");
      setSelectedImage(null);
      setImagePreview(null);
      setActiveView("home");
      setMenuId(null);

      if (window.innerWidth < 768) setSidebarOpen(false);
    } catch (error) {
      alert(error.message);
    }
  };

  // Delete chat
  const deleteConversation = async (id) => {
    if (!window.confirm("Delete this conversation permanently?")) return;

    try {
      const response = await fetch(`${API}/api/conversations/${id}`, {
        method: "DELETE",
        headers: authHeaders(),
      });

      if (!response.ok) throw new Error("Delete failed");

      if (conversationId === id) newChat();

      setMenuId(null);
      await loadConversations();
    } catch (error) {
      alert(error.message);
    }
  };

  // Rename chat
  const startRename = (chat) => {
    setEditingId(chat.id);
    setEditTitle(chat.title || "");
    setMenuId(null);
  };

  const saveRename = async (id) => {
    const title = editTitle.trim();

    if (!title) {
      alert("Title cannot be empty");
      return;
    }

    try {
      const response = await fetch(
        `${API}/api/conversations/${id}/title`,
        {
          method: "PATCH",
          headers: {
            ...authHeaders(),
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ title }),
        }
      );

      if (!response.ok) throw new Error("Rename failed");

      setEditingId(null);
      await loadConversations();
    } catch (error) {
      alert(error.message);
    }
  };

  // Image select
  const handleImageSelect = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;

    const allowed = ["image/jpeg", "image/png", "image/webp"];

    if (!allowed.includes(file.type)) {
      alert("Choose JPG, PNG or WEBP image");
      event.target.value = "";
      return;
    }

    if (file.size > 5 * 1024 * 1024) {
      alert("Image must be less than 5 MB");
      event.target.value = "";
      return;
    }

    setSelectedImage(file);

    const reader = new FileReader();
    reader.onload = () => setImagePreview(reader.result);
    reader.readAsDataURL(file);

    setAttachmentOpen(false);
    event.target.value = "";
  };

  // Flatten configured providers/models for the selector. Selected key
  // format is "<provider>:<model>" (model ids may themselves contain ":").
  const availableModels = (modelsData?.providers || [])
    .filter((p) => p.available)
    .flatMap((p) =>
      (p.models || []).map((m) => ({
        provider: p.id,
        providerLabel: p.label,
        id: m.id,
        supports_tools: m.supports_tools,
        supports_vision: m.supports_vision,
      }))
    );

  const selectedModelEntry = availableModels.find(
    (m) => `${m.provider}:${m.id}` === selectedModelKey
  );
  const selectedProvider = selectedModelEntry?.provider || null;
  const selectedModel = selectedModelEntry?.id || null;

  const handleModelChange = (key) => {
    setSelectedModelKey(key);
    if (!currentUser) return;
    try {
      if (key) {
        localStorage.setItem(`mychat_model_${currentUser.id}`, key);
      } else {
        localStorage.removeItem(`mychat_model_${currentUser.id}`);
      }
    } catch {
      /* storage unavailable */
    }
  };

  // Send chat message
  const sendMessage = async (text = message) => {
    const userText = text.trim();

    if ((!userText && !selectedImage) || loading || !token) return;

    const imageFile = selectedImage;
    const preview = imagePreview;
    const finalText = userText || "Describe this image.";

    setMessages((prev) => [
      ...prev,
      {
        role: "user",
        content: finalText,
        image: preview,
      },
    ]);

    setMessage("");
    setSelectedImage(null);
    setImagePreview(null);
    setLoading(true);
    setAttachmentOpen(false);

    try {
      let response;

      if (imageFile) {
        const formData = new FormData();

        formData.append("message", finalText);
        formData.append("image", imageFile);

        if (conversationId !== null) {
          formData.append("conversation_id", conversationId);
        }

        if (selectedProvider) formData.append("provider", selectedProvider);
        if (selectedModel) formData.append("model", selectedModel);

        response = await fetch(`${API}/api/chat/image`, {
          method: "POST",
          headers: authHeaders(),
          body: formData,
        });
      } else {
        response = await fetch(`${API}/api/chat`, {
          method: "POST",
          headers: {
            ...authHeaders(),
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            message: userText,
            conversation_id: conversationId,
            ...(selectedProvider ? { provider: selectedProvider } : {}),
            ...(selectedModel ? { model: selectedModel } : {}),
          }),
        });
      }

      if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(formatApiError(error, "AI request failed"));
      }

      const data = await response.json();

      setConversationId(data.conversation_id);

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.ai_response,
          provider: data.provider,
          model: data.model,
          sources: data.sources || [],
          tool_activity: data.tool_activity || [],
          file_id: data.file_id || null,
        },
      ]);

      await loadConversations();
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Error: ${error.message}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const copyMessage = async (content) => {
    try {
      await navigator.clipboard.writeText(content);
    } catch {
      alert("Could not copy text");
    }
  };

  const filteredConversations = conversations.filter((chat) =>
    (chat.title || "").toLowerCase().includes(search.toLowerCase())
  );

  const suggestions = [
    ["✍️", "Write something", "Write a professional email"],
    ["💡", "Explore ideas", "Give me creative project ideas"],
    ["💻", "Code", "Explain Python programming"],
    ["📚", "Learn", "Teach me artificial intelligence"],
  ];

  // Authentication screen
  if (!token || !currentUser) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#171717] px-4 text-white">
        <div className="w-full max-w-md rounded-3xl border border-white/10 bg-[#212121] p-8 shadow-2xl">
          <div className="mb-6 flex justify-center">
            <MyChatGPTLogo size={65} />
          </div>

          <h1 className="mb-2 text-center text-2xl font-semibold">
            {authView === "login" ? "Welcome back" : "Create your account"}
          </h1>

          <p className="mb-7 text-center text-sm text-gray-400">
            Continue to MyChatGPT
          </p>

          <form
            onSubmit={
              authView === "login"
                ? (event) => {
                    event.preventDefault();
                    login();
                  }
                : register
            }
            className="space-y-4"
          >
            {authView === "register" && (
              <input
                required
                minLength={2}
                maxLength={100}
                value={authName}
                onChange={(e) => setAuthName(e.target.value)}
                placeholder="Full name"
                className="w-full rounded-xl border border-white/10 bg-[#303030] px-4 py-3 outline-none focus:border-violet-500"
              />
            )}

            <input
              required
              type="email"
              value={authEmail}
              onChange={(e) => setAuthEmail(e.target.value)}
              placeholder="Email address"
              className="w-full rounded-xl border border-white/10 bg-[#303030] px-4 py-3 outline-none focus:border-violet-500"
            />

            <input
              required
              minLength={8}
              maxLength={72}
              type="password"
              value={authPassword}
              onChange={(e) => setAuthPassword(e.target.value)}
              placeholder="Password"
              className="w-full rounded-xl border border-white/10 bg-[#303030] px-4 py-3 outline-none focus:border-violet-500"
            />

            {authError && (
              <p className="rounded-lg bg-red-500/10 p-3 text-sm text-red-400">
                {authError}
              </p>
            )}

            <button
              type="submit"
              disabled={authLoading}
              className="w-full rounded-xl bg-violet-600 py-3 font-semibold text-white hover:bg-violet-700 disabled:opacity-50"
            >
              {authLoading
                ? "Please wait..."
                : authView === "login"
                ? "Login"
                : "Create Account"}
            </button>
          </form>

          <p className="mt-6 text-center text-sm text-gray-400">
            {authView === "login"
              ? "Don't have an account?"
              : "Already have an account?"}

            <button
              onClick={() => {
                setAuthView(
                  authView === "login" ? "register" : "login"
                );
                setAuthError("");
              }}
              className="ml-2 font-semibold text-violet-400"
            >
              {authView === "login" ? "Register" : "Login"}
            </button>
          </p>

          {accounts.length > 0 && (
            <div className="mt-7 border-t border-white/10 pt-5">
              <p className="mb-3 text-sm text-gray-400">
                Saved accounts on this device
              </p>

              {accounts.map((account) => (
                <button
                  key={account.user.id}
                  onClick={() => switchAccount(account)}
                  className="mb-2 flex w-full items-center gap-3 rounded-xl bg-[#303030] p-3 text-left hover:bg-[#383838]"
                >
                  <span className="flex h-9 w-9 items-center justify-center rounded-full bg-violet-600 font-bold">
                    {account.user.name?.charAt(0).toUpperCase() || "U"}
                  </span>

                  <span>
                    <span className="block text-sm">
                      {account.user.name}
                    </span>
                    <span className="block text-xs text-gray-400">
                      {account.user.email}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className={`flex h-screen overflow-hidden ${theme.page}`}>
      <input
        ref={imageInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        hidden
        onChange={handleImageSelect}
      />

      <input
        ref={cameraInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={handleImageSelect}
      />

      {sidebarOpen && (
        <button
          aria-label="Close sidebar"
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-black/50 md:hidden"
        />
      )}

      {sidebarOpen && (
        <aside className={`fixed inset-y-0 left-0 z-40 flex w-[270px] shrink-0 flex-col border-r p-3 md:relative md:z-auto ${theme.sidebar}`}>
          <div className="flex items-center justify-between px-2 py-3">
            <MyChatGPTLogo size={45} />
            <button
              onClick={() => setSidebarOpen(false)}
              className={`rounded-lg p-2 ${theme.hover}`}
              title="Close sidebar"
            >
              ◀
            </button>
          </div>

          <button
            onClick={newChat}
            disabled={loading}
            className={`mb-3 flex items-center gap-3 rounded-xl border px-3 py-3 text-sm ${theme.header} ${theme.hover}`}
          >
            <span className="text-xl">＋</span>
            New chat
          </button>

          <button
            onClick={() => setActiveView("history")}
            className={`mb-2 flex items-center gap-3 rounded-lg px-3 py-3 text-sm ${theme.hover}`}
          >
            ◷ Chat History
          </button>

          <button
            onClick={() => setActiveView("settings")}
            className={`mb-4 flex items-center gap-3 rounded-lg px-3 py-3 text-sm ${theme.hover}`}
          >
            ⚙ Settings
          </button>

          <div className={`mb-3 border-t ${theme.header}`} />

          <p className={`mb-2 px-2 text-xs font-semibold ${theme.muted}`}>
            YOUR CHATS
          </p>

          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search chats..."
            className={`mb-3 w-full rounded-lg border px-3 py-2 text-sm outline-none ${theme.input}`}
          />

          <div className="min-h-0 flex-1 space-y-1 overflow-y-auto">
            {filteredConversations.map((chat) => (
              <div
                key={chat.id}
                className={`group relative flex items-center rounded-lg ${
                  conversationId === chat.id ? theme.selected : theme.hover
                }`}
              >
                {editingId === chat.id ? (
                  <div className="flex min-w-0 flex-1 gap-1 p-2">
                    <input
                      ref={editInputRef}
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") saveRename(chat.id);
                        if (e.key === "Escape") setEditingId(null);
                      }}
                      className={`min-w-0 flex-1 rounded border px-2 py-1 text-xs ${theme.input}`}
                    />
                    <button onClick={() => saveRename(chat.id)}>✓</button>
                    <button onClick={() => setEditingId(null)}>×</button>
                  </div>
                ) : (
                  <>
                    <button
                      onClick={() => openConversation(chat.id)}
                      className="min-w-0 flex-1 truncate px-3 py-3 text-left text-sm"
                    >
                      ▤ {chat.title || "New conversation"}
                    </button>

                    <button
                      onClick={() => setMenuId(menuId === chat.id ? null : chat.id)}
                      className={`mr-1 rounded-md px-2 py-1 ${theme.hover}`}
                    >
                      ⋯
                    </button>

                    {menuId === chat.id && (
                      <div className={`absolute right-1 top-10 z-50 w-36 rounded-xl border p-1 shadow-xl ${theme.menu}`}>
                        <button
                          onClick={() => startRename(chat)}
                          className={`w-full rounded-lg px-3 py-2 text-left text-sm ${theme.hover}`}
                        >
                          ✎ Rename
                        </button>

                        <button
                          onClick={() => deleteConversation(chat.id)}
                          className="w-full rounded-lg px-3 py-2 text-left text-sm text-red-500 hover:bg-red-500/10"
                        >
                          🗑 Delete
                        </button>
                      </div>
                    )}
                  </>
                )}
              </div>
            ))}

            {filteredConversations.length === 0 && (
              <p className={`px-3 py-4 text-xs ${theme.muted}`}>
                {search ? "No matching chats" : "No conversations yet"}
              </p>
            )}
          </div>

          <div className={`relative mt-3 border-t pt-3 ${theme.header}`}>
            <button
              onClick={() => setAccountMenu(!accountMenu)}
              className={`flex w-full items-center gap-3 rounded-lg p-2 text-left ${theme.hover}`}
            >
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-violet-600 font-bold text-white">
                {currentUser.name?.charAt(0).toUpperCase() || "U"}
              </div>

              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">
                  {currentUser.name}
                </p>
                <p className={`truncate text-xs ${theme.muted}`}>
                  {currentUser.email}
                </p>
              </div>
              ⋯
            </button>

            {accountMenu && (
              <div className={`absolute bottom-14 left-0 z-50 w-full rounded-xl border p-2 shadow-xl ${theme.menu}`}>
                <p className={`px-3 py-2 text-xs ${theme.muted}`}>
                  Switch account
                </p>

                {accounts
                  .filter((item) => item.user.id !== currentUser.id)
                  .map((account) => (
                    <button
                      key={account.user.id}
                      onClick={() => switchAccount(account)}
                      className={`w-full rounded-lg px-3 py-2 text-left text-sm ${theme.hover}`}
                    >
                      {account.user.name}
                      <span className={`block text-xs ${theme.muted}`}>
                        {account.user.email}
                      </span>
                    </button>
                  ))}

                <button
                  onClick={() => {
                    setAccountMenu(false);
                    setAuthView("login");
                    logout();
                  }}
                  className={`w-full rounded-lg px-3 py-2 text-left text-sm ${theme.hover}`}
                >
                  ＋ Add another account
                </button>

                <button
                  onClick={logout}
                  className="w-full rounded-lg px-3 py-2 text-left text-sm text-red-500 hover:bg-red-500/10"
                >
                  Logout
                </button>

                <button
                  onClick={logoutAll}
                  className="w-full rounded-lg px-3 py-2 text-left text-sm text-red-500 hover:bg-red-500/10"
                >
                  Logout all accounts
                </button>
              </div>
            )}
          </div>
        </aside>
      )}

      <main className="flex min-w-0 flex-1 flex-col">
        <header className={`flex h-14 shrink-0 items-center justify-between border-b px-4 ${theme.header}`}>
          <div className="flex items-center gap-3">
            {!sidebarOpen && (
              <button
                onClick={() => setSidebarOpen(true)}
                className={`rounded-lg p-2 ${theme.hover}`}
              >
                ☰
              </button>
            )}
            <h2 className="font-semibold">MyChatGPT</h2>
            <span className={`hidden text-xs sm:inline ${theme.muted}`}>
              Local AI Assistant
            </span>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={selectedModelKey}
              onChange={(e) => handleModelChange(e.target.value)}
              disabled={loading || availableModels.length === 0}
              title="AI model (only configured providers are listed)"
              className={`max-w-[170px] rounded-full border px-3 py-2 text-xs outline-none sm:max-w-[240px] ${theme.input}`}
            >
              <option value="">
                {availableModels.length === 0
                  ? "No AI configured"
                  : "Auto (server default)"}
              </option>
              {availableModels.map((m) => (
                <option
                  key={`${m.provider}:${m.id}`}
                  value={`${m.provider}:${m.id}`}
                >
                  {m.providerLabel} — {m.id}
                </option>
              ))}
            </select>

            <button
              onClick={() => setDarkMode(!darkMode)}
              className={`rounded-full border px-3 py-2 text-xs ${theme.header} ${theme.hover}`}
            >
              {darkMode ? "☀️ Light Mode" : "🌙 Dark Mode"}
            </button>
          </div>
        </header>

        {activeView === "home" && (
          <>
            <section className="flex min-h-0 flex-1 flex-col overflow-y-auto">
              {messages.length === 0 ? (
                <div className="flex flex-1 flex-col items-center justify-center px-4 py-10">
                  <div className="mb-5">
                    <MyChatGPTLogo size={64} />
                  </div>

                  <h1 className="mb-3 text-center text-3xl font-semibold md:text-4xl">
                    What can I help with?
                  </h1>

                  <p className={`mb-8 text-sm ${theme.muted}`}>
                    Your personal AI assistant
                  </p>

                  <div className="grid w-full max-w-2xl grid-cols-1 gap-3 sm:grid-cols-2">
                    {suggestions.map(([icon, title, prompt]) => (
                      <button
                        key={title}
                        onClick={() => sendMessage(prompt)}
                        className={`rounded-2xl border p-4 text-left transition ${theme.card}`}
                      >
                        <span className="mb-3 block text-xl">{icon}</span>
                        <span className="block text-sm font-medium">{title}</span>
                        <span className={`mt-1 block text-xs ${theme.muted}`}>
                          {prompt}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="mx-auto w-full max-w-3xl flex-1 space-y-8 px-4 py-8">
                  {messages.map((msg, index) => (
                    <div key={msg.id ?? index} className="flex gap-4">
                      <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${msg.role === "user" ? "bg-violet-600 text-white" : theme.avatar}`}>
                        {msg.role === "user" ? "U" : <MyChatGPTLogo size={28} />}
                      </div>

                      <div className="min-w-0 flex-1 pt-1">
                        <p className="mb-2 text-sm font-semibold">
                          {msg.role === "user" ? "You" : "MyChatGPT"}
                        </p>

                        {msg.image && (
                          <img
                            src={msg.image}
                            alt="Uploaded"
                            className="mb-3 max-h-72 rounded-xl object-contain"
                          />
                        )}

                        {msg.file_id && !msg.image && (
                          <img
                            src={`${API}/api/files/${msg.file_id}`}
                            alt="Uploaded"
                            className="mb-3 max-h-72 rounded-xl object-contain"
                          />
                        )}

                        {msg.role === "assistant" ? (
                          <>
                            <div className={`markdown-content break-words text-sm leading-7 ${theme.secondary}`}>
                              <ReactMarkdown
                                remarkPlugins={[remarkGfm]}
                                rehypePlugins={[rehypeHighlight]}
                                components={{
                                  a: ({ href, children }) =>
                                    href && /^https?:\/\//i.test(href) ? (
                                      <a
                                        href={href}
                                        target="_blank"
                                        rel="noreferrer noopener"
                                        className="text-violet-400 underline"
                                      >
                                        {children}
                                      </a>
                                    ) : (
                                      <span>{children}</span>
                                    ),
                                }}
                              >
                                {msg.content || ""}
                              </ReactMarkdown>
                            </div>

                            <button
                              onClick={() => copyMessage(msg.content || "")}
                              className={`mt-3 rounded-lg px-2 py-1 text-xs ${theme.hover}`}
                            >
                              ▢ Copy
                            </button>

                            {(msg.provider || msg.model) && (
                              <span className={`ml-2 text-[11px] ${theme.muted}`}>
                                {msg.provider}
                                {msg.model ? ` · ${msg.model}` : ""}
                              </span>
                            )}

                            {msg.tool_activity?.length > 0 && (
                              <div className="mt-3 flex flex-wrap gap-2">
                                {msg.tool_activity.map((tool, i) => (
                                  <span
                                    key={i}
                                    className={`rounded-full border px-2 py-1 text-[11px] ${theme.header} ${theme.muted}`}
                                    title={
                                      tool.error ||
                                      tool.result_preview ||
                                      ""
                                    }
                                  >
                                    🔧 {tool.name} · {tool.status}
                                  </span>
                                ))}
                              </div>
                            )}

                            {msg.sources?.length > 0 && (
                              <div className="mt-4">
                                <p className={`mb-2 text-xs font-semibold ${theme.muted}`}>
                                  Sources
                                </p>
                                <ul className="space-y-1">
                                  {msg.sources
                                    .filter((s) =>
                                      /^https?:\/\//i.test(s.url || "")
                                    )
                                    .map((source, i) => (
                                      <li key={i} className="truncate text-xs">
                                        <a
                                          href={source.url}
                                          target="_blank"
                                          rel="noreferrer noopener"
                                          className="text-violet-400 underline"
                                        >
                                          {source.title || source.url}
                                        </a>
                                        <span className={theme.muted}>
                                          {" "}
                                          — {source.url}
                                        </span>
                                      </li>
                                    ))}
                                </ul>
                              </div>
                            )}
                          </>
                        ) : (
                          <div className={`whitespace-pre-wrap break-words text-sm leading-7 ${theme.secondary}`}>
                            {msg.content}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}

                  {loading && (
                    <p className={`animate-pulse pl-12 text-sm ${theme.muted}`}>
                      MyChatGPT is thinking...
                    </p>
                  )}

                  <div ref={bottomRef} />
                </div>
              )}
            </section>

            <footer className="w-full shrink-0 px-4 pb-4 pt-2">
              <div className="mx-auto max-w-3xl">
                <div className={`rounded-3xl border p-3 shadow-lg ${theme.input}`}>
                  {imagePreview && (
                    <div className="relative mb-3 inline-block">
                      <img
                        src={imagePreview}
                        alt="Preview"
                        className="h-24 w-24 rounded-xl object-cover"
                      />
                      <button
                        onClick={() => {
                          setSelectedImage(null);
                          setImagePreview(null);
                        }}
                        className="absolute -right-2 -top-2 rounded-full bg-black px-2 text-white"
                      >
                        ×
                      </button>
                    </div>
                  )}

                  <textarea
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        sendMessage();
                      }
                    }}
                    placeholder="Message MyChatGPT"
                    rows={2}
                    disabled={loading}
                    className="max-h-40 w-full resize-y bg-transparent px-3 py-2 text-sm outline-none placeholder:text-gray-400"
                  />

                  <div className="flex items-center justify-between px-2 pt-2">
                    <div className="relative">
                      <button
                        onClick={() => setAttachmentOpen(!attachmentOpen)}
                        className={`rounded-full px-3 py-2 text-xl ${theme.hover}`}
                      >
                        ＋
                      </button>

                      {attachmentOpen && (
                        <div className={`absolute bottom-14 left-0 z-50 w-52 rounded-xl border p-2 shadow-xl ${theme.menu}`}>
                          <button
                            onClick={() => imageInputRef.current?.click()}
                            className={`w-full rounded-lg px-3 py-3 text-left text-sm ${theme.hover}`}
                          >
                            🖼️ Upload Photo
                          </button>

                          <button
                            onClick={() => cameraInputRef.current?.click()}
                            className={`w-full rounded-lg px-3 py-3 text-left text-sm ${theme.hover}`}
                          >
                            📷 Take a Photo
                          </button>

                          <p className={`px-3 py-2 text-xs ${theme.muted}`}>
                            JPG, PNG, WEBP · Max 5 MB
                          </p>
                        </div>
                      )}
                    </div>

                    <button
                      onClick={() => sendMessage()}
                      disabled={loading || (!message.trim() && !selectedImage)}
                      className="flex h-9 w-9 items-center justify-center rounded-full bg-white text-lg font-bold text-black disabled:opacity-40"
                    >
                      ↑
                    </button>
                  </div>
                </div>

                <p className={`mt-3 text-center text-[11px] ${theme.muted}`}>
                  MyChatGPT can make mistakes. Verify important information.
                </p>
              </div>
            </footer>
          </>
        )}

        {activeView === "history" && (
          <section className="flex-1 overflow-y-auto px-4 py-8">
            <div className="mx-auto max-w-3xl">
              <h1 className="mb-2 text-2xl font-semibold">Chat History</h1>
              <p className={`mb-6 text-sm ${theme.muted}`}>
                Your saved conversations
              </p>

              {conversations.map((chat) => (
                <div key={chat.id} className={`mb-2 flex items-center gap-3 rounded-xl border p-4 ${theme.card}`}>
                  <button
                    onClick={() => openConversation(chat.id)}
                    className="min-w-0 flex-1 truncate text-left text-sm"
                  >
                    ▤ {chat.title || "New conversation"}
                    <span className={`mt-1 block text-xs ${theme.muted}`}>
                      {chat.updated_at ? new Date(chat.updated_at).toLocaleString() : ""}
                    </span>
                  </button>

                  <button
                    onClick={() => startRename(chat)}
                    className={`rounded-lg px-2 py-1 text-sm ${theme.hover}`}
                  >
                    ✎
                  </button>

                  <button
                    onClick={() => deleteConversation(chat.id)}
                    className="rounded-lg px-2 py-1 text-sm text-red-500"
                  >
                    🗑
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}

        {activeView === "settings" && (
          <section className="flex-1 overflow-y-auto px-4 py-8">
            <div className="mx-auto max-w-2xl">
              <h1 className="mb-2 text-2xl font-semibold">Settings</h1>

              <div className={`mb-4 rounded-2xl border p-5 ${theme.card}`}>
                <h3 className="font-semibold">Appearance</h3>
                <p className={`mt-2 text-sm ${theme.muted}`}>
                  Switch between dark and light mode.
                </p>
                <button
                  onClick={() => setDarkMode(!darkMode)}
                  className="mt-3 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white"
                >
                  {darkMode ? "Switch to Light Mode" : "Switch to Dark Mode"}
                </button>
              </div>

              <div className={`mb-4 rounded-2xl border p-5 ${theme.card}`}>
                <h3 className="font-semibold">AI Model</h3>
                <p className={`mt-2 text-sm ${theme.muted}`}>
                  Selected:{" "}
                  {selectedModelEntry
                    ? `${selectedModelEntry.providerLabel} — ${selectedModelEntry.id}`
                    : "Server default"}
                </p>
                <div className="mt-3 space-y-1 text-sm">
                  {(modelsData?.providers || []).map((p) => (
                    <p key={p.id} className={theme.muted}>
                      {p.label}:{" "}
                      {p.available
                        ? (p.models || []).map((m) => m.id).join(", ") ||
                          "configured"
                        : "not configured"}
                    </p>
                  ))}
                  {modelsData === null && (
                    <p className={theme.muted}>Loading providers…</p>
                  )}
                </div>
                <p className={`mt-3 text-sm ${theme.muted}`}>
                  MCP tools:{" "}
                  {modelsData?.mcp?.available
                    ? (modelsData.mcp.tools || []).join(", ") || "none"
                    : "unavailable"}
                </p>
              </div>

              <div className={`rounded-2xl border p-5 ${theme.card}`}>
                <h3 className="font-semibold">Account</h3>
                <p className={`mt-2 text-sm ${theme.muted}`}>
                  {currentUser.name} · {currentUser.email}
                </p>
                <button
                  onClick={logout}
                  className="mt-3 rounded-lg bg-red-600 px-4 py-2 text-sm text-white"
                >
                  Logout
                </button>
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;


