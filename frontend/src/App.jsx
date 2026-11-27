
import { useState } from 'react'

function App() {
  const [message, setMessage] = useState('')
  const [messages, setMessages] = useState([])
  const [conversationId, setConversationId] = useState(null)
  const [loading, setLoading] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(true)

  const sendMessage = async (text = message) => {
    const userMessage = text.trim()

    if (!userMessage || loading) return

    setMessages(prev => [
      ...prev,
      { role: 'user', content: userMessage }
    ])

    setMessage('')
    setLoading(true)

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          message: userMessage,
          conversation_id: conversationId
        })
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => null)
        throw new Error(errorData?.detail || 'API request failed')
      }

      const data = await response.json()

      setConversationId(data.conversation_id)

      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: data.ai_response
        }
      ])

    } catch (error) {
      console.error('Chat Error:', error)

      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: 'Unable to connect. Please check your backend, MySQL and Ollama server.'
        }
      ])

    } finally {
      setLoading(false)
    }
  }

  const newChat = () => {
    setMessages([])
    setConversationId(null)
    setMessage('')
  }

  const suggestions = [
    ['✏️', 'Write something', 'Write a professional email'],
    ['💡', 'Explore ideas', 'Give me creative project ideas'],
    ['💻', 'Code', 'Explain Python programming'],
    ['📚', 'Learn', 'Teach me artificial intelligence']
  ]

  return (
    <div className="flex h-screen overflow-hidden bg-[#212121] text-white">

      {/* LEFT SIDEBAR */}
      {sidebarOpen && (
        <aside className="flex w-[260px] shrink-0 flex-col bg-[#171717] p-3">

          <div className="mb-5 flex items-center justify-between px-2 py-2">
            <div className="text-xl font-bold tracking-tight">
              MyChatGPT
            </div>

            <button
              onClick={() => setSidebarOpen(false)}
              className="rounded-lg p-2 text-gray-400 hover:bg-[#303030]"
              title="Close sidebar"
            >
              ◀
            </button>
          </div>

          <button
            onClick={newChat}
            className="mb-2 flex items-center gap-3 rounded-lg px-3 py-3 text-sm hover:bg-[#303030]"
          >
            <span className="text-xl">＋</span>
            New chat
          </button>

          <button
            className="mb-5 flex items-center gap-3 rounded-lg px-3 py-3 text-sm text-gray-300 hover:bg-[#303030]"
          >
            <span>⌕</span>
            Search chats
          </button>

          <p className="mb-3 px-3 text-xs font-semibold text-gray-500">
            Your chats
          </p>

          <div className="flex-1 overflow-y-auto">
            {conversationId && (
              <button className="w-full truncate rounded-lg bg-[#303030] px-3 py-3 text-left text-sm">
                Current conversation
              </button>
            )}
          </div>

          <div className="border-t border-white/10 pt-3">
            <button className="flex w-full items-center gap-3 rounded-lg p-3 text-left hover:bg-[#303030]">
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-violet-600 font-bold">
                U
              </div>

              <div>
                <p className="text-sm font-medium">My Account</p>
                <p className="text-xs text-gray-500">Local AI User</p>
              </div>
            </button>
          </div>

        </aside>
      )}

      {/* MAIN CONTENT */}
      <main className="flex min-w-0 flex-1 flex-col">

        {/* TOP HEADER */}
        <header className="flex h-14 shrink-0 items-center justify-between px-4">

          <div className="flex items-center gap-3">
            {!sidebarOpen && (
              <button
                onClick={() => setSidebarOpen(true)}
                className="rounded-lg p-2 hover:bg-[#303030]"
              >
                ☰
              </button>
            )}

            <button className="rounded-lg px-2 py-2 text-lg font-semibold hover:bg-[#303030]">
              MyChatGPT <span className="text-gray-500">⌄</span>
            </button>
          </div>

          <button className="rounded-full border border-white/20 px-4 py-2 text-xs hover:bg-[#303030]">
            ✦ Upgrade
          </button>

        </header>

        {/* CHAT AREA */}
        <section className="flex flex-1 flex-col overflow-y-auto">

          {messages.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center px-4 pb-10">

              <h1 className="mb-9 text-center text-3xl font-semibold tracking-tight md:text-4xl">
                What can I help with?
              </h1>

              <div className="grid w-full max-w-2xl grid-cols-2 gap-3">

                {suggestions.map(([icon, title, prompt]) => (
                  <button
                    key={title}
                    onClick={() => sendMessage(prompt)}
                    className="rounded-2xl border border-white/10 bg-[#292929] p-4 text-left transition hover:bg-[#333333]"
                  >
                    <span className="mb-3 block text-xl">{icon}</span>
                    <span className="block text-sm font-medium">{title}</span>
                    <span className="mt-1 block text-xs text-gray-400">
                      {prompt}
                    </span>
                  </button>
                ))}

              </div>
            </div>
          ) : (
            <div className="mx-auto w-full max-w-3xl flex-1 space-y-8 px-4 py-8">

              {messages.map((msg, index) => (
                <div key={index} className="flex gap-4">

                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#424242] text-sm">
                    {msg.role === 'user' ? 'U' : '✦'}
                  </div>

                  <div className="min-w-0 flex-1 pt-1">
                    <p className="mb-2 text-sm font-semibold">
                      {msg.role === 'user' ? 'You' : 'MyChatGPT'}
                    </p>

                    <div className="whitespace-pre-wrap text-sm leading-7 text-gray-200">
                      {msg.content}
                    </div>
                  </div>

                </div>
              ))}

              {loading && (
                <p className="pl-12 text-sm text-gray-400">
                  MyChatGPT is thinking...
                </p>
              )}

            </div>
          )}

        </section>

        {/* BOTTOM MESSAGE BOX */}
        <footer className="w-full px-4 pb-4 pt-2">

          <div className="mx-auto max-w-3xl">

            <div className="rounded-3xl border border-white/15 bg-[#303030] p-3 shadow-lg">

              <textarea
                value={message}
                onChange={e => setMessage(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    sendMessage()
                  }
                }}
                placeholder="Message MyChatGPT"
                rows={2}
                className="max-h-40 w-full resize-y bg-transparent px-3 py-2 text-sm outline-none placeholder:text-gray-400"
              />

              <div className="flex items-center justify-between px-2 pt-2">

                <div className="flex gap-2">
                  <button className="rounded-full px-3 py-2 text-sm text-gray-300 hover:bg-[#444]">
                    ＋
                  </button>

                  <button className="rounded-full px-3 py-2 text-sm text-gray-300 hover:bg-[#444]">
                    🌐 Search
                  </button>
                </div>

                <button
                  onClick={() => sendMessage()}
                  disabled={loading || !message.trim()}
                  className="flex h-9 w-9 items-center justify-center rounded-full bg-white text-lg font-bold text-black hover:bg-gray-200 disabled:opacity-40"
                >
                  ↑
                </button>

              </div>

            </div>

            <p className="mt-3 text-center text-[11px] text-gray-500">
              MyChatGPT uses local AI. Always verify important information.
            </p>

          </div>

        </footer>

      </main>
    </div>
  )
}

export default App

