import { FormEvent, useEffect, useState, useRef } from "react";
import Layout from "@/components/Layout";
import ResultsTable from "@/components/ResultsTable";
import SqlDisplay from "@/components/SqlDisplay";
import CacheIndicator from "@/components/CacheIndicator";
import { getDbConfigs, runQuery, type DbConfig, type QueryResponse } from "@/api/query";

interface Message {
  id: string;
  role: "user" | "assistant";
  content?: string;
  queryResponse?: QueryResponse;
  loading?: boolean;
  error?: string;
  maxRowsUsed?: number;
}

export default function Dashboard() {
  const [dbConfigs, setDbConfigs] = useState<DbConfig[]>([]);
  const [selectedDb, setSelectedDb] = useState<number | "">("");
  const [query, setQuery] = useState("");
  const [maxRows, setMaxRows] = useState(100);
  const [messages, setMessages] = useState<Message[]>([]);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getDbConfigs()
      .then((configs) => {
        const active = configs.filter((c) => c.is_active);
        setDbConfigs(active);
        if (active.length > 0) setSelectedDb(active[0].id);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleSubmit(e?: FormEvent) {
    if (e) e.preventDefault();
    if (!selectedDb || !query.trim()) return;

    const userQuery = query.trim();
    setQuery("");

    const userMsgId = Date.now().toString();
    const assistantMsgId = (Date.now() + 1).toString();

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: userQuery },
      { id: assistantMsgId, role: "assistant", loading: true }
    ]);

    try {
      const data = await runQuery(userQuery, selectedDb as number, maxRows);
      
      setMessages((prev) =>
        prev.map((msg) => {
          if (msg.id === assistantMsgId) {
            if (data.status === "clarification_needed") {
              return { ...msg, loading: false, error: data.clarification_message ?? "Please clarify your query." };
            } else if (data.status !== "success") {
              return { ...msg, loading: false, error: data.error ?? "Query failed." };
            } else {
              return { ...msg, loading: false, queryResponse: data, maxRowsUsed: maxRows };
            }
          }
          return msg;
        })
      );
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data
          ?.detail;
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === assistantMsgId
            ? { ...msg, loading: false, error: detail ?? "An unexpected error occurred. Check your connection." }
            : msg
        )
      );
    }
  }

  const handleHistoryClick = (id: string) => {
    const el = document.getElementById(`msg-${id}`);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  const userMessages = messages.filter((m) => m.role === "user");

  return (
    <Layout>
      <div className="flex flex-col md:flex-row h-[calc(100vh-8.5rem)] gap-4 animate-fade-in">
        
        {/* Sidebar */}
        <div className="hidden md:flex flex-col w-64 shrink-0 rounded-xl border border-white/[0.08] bg-surface-900/50 overflow-hidden">
          <div className="p-4 border-b border-white/[0.08]">
            <h2 className="text-sm font-semibold text-gray-300 flex items-center gap-2">
              <HistoryIcon />
              Query History
            </h2>
          </div>
          <div className="flex-1 overflow-y-auto p-2 space-y-1">
            {userMessages.length === 0 ? (
              <p className="p-4 text-xs text-gray-500 text-center">No queries yet</p>
            ) : (
              userMessages.map((msg) => (
                <button
                  key={msg.id}
                  onClick={() => handleHistoryClick(msg.id)}
                  className="w-full text-left truncate px-3 py-2 rounded-lg text-xs text-gray-400 hover:bg-white/[0.04] hover:text-gray-200 transition-colors"
                  title={msg.content}
                >
                  {msg.content}
                </button>
              ))
            )}
          </div>
        </div>

        {/* Main Chat Area */}
        <div className="flex-1 flex flex-col rounded-xl border border-white/[0.08] bg-surface-900/50 overflow-hidden relative shadow-2xl">
          
          {/* Header config */}
          <div className="p-3 border-b border-white/[0.08] bg-surface-950/80 flex flex-wrap gap-4 items-center justify-between z-10 backdrop-blur-md">
            <div className="flex items-center gap-3">
              <select
                className="input appearance-none py-1.5 pl-3 pr-8 text-xs bg-white/[0.02]"
                value={selectedDb}
                onChange={(e) => setSelectedDb(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">Select database…</option>
                {dbConfigs.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.db_type})
                  </option>
                ))}
              </select>
              
              <div className="flex items-center gap-2">
                <label className="text-xs text-gray-500">Max rows</label>
                <input
                  type="number"
                  className="input py-1.5 px-2 w-20 text-xs bg-white/[0.02]"
                  min={1}
                  max={5000}
                  value={maxRows}
                  onChange={(e) => setMaxRows(Number(e.target.value))}
                />
              </div>
            </div>
            
            <button
              onClick={() => setMessages([])}
              className="btn-ghost text-xs py-1.5 px-3"
              disabled={messages.length === 0}
            >
              Clear chat
            </button>
          </div>

          {/* Messages */}
          <div className="flex-1 overflow-y-auto p-4 space-y-6">
            {messages.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center">
                <div className="mb-4 h-16 w-16 rounded-2xl bg-gradient-to-br from-brand-600/20 to-brand-800/10 border border-brand-500/20 flex items-center justify-center">
                  <svg className="h-8 w-8 text-brand-400/60" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
                  </svg>
                </div>
                <h3 className="text-sm font-semibold text-gray-300">How can I help you?</h3>
                <p className="mt-1 text-xs text-gray-500 max-w-sm mx-auto">
                  Ask me questions about your data in plain English. For example:
                </p>
                <div className="mt-4 flex flex-col gap-2 w-full max-w-md mx-auto">
                  {["Show total sales by region for last quarter", "List top 10 customers by revenue", "Count orders placed this month"].map((ex) => (
                    <button
                      key={ex}
                      onClick={() => setQuery(ex)}
                      className="text-left px-4 py-2 rounded-lg border border-white/[0.05] bg-white/[0.02] text-xs text-gray-400 hover:bg-white/[0.06] hover:text-gray-200 transition-all"
                    >
                      "{ex}"
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <ChatMessage key={msg.id} msg={msg} />
              ))
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Input Area */}
          <div className="p-4 bg-surface-950/80 border-t border-white/[0.08] backdrop-blur-md">
            <form onSubmit={handleSubmit} className="relative max-w-4xl mx-auto flex items-end gap-2">
              <div className="relative flex-1 bg-surface-800 rounded-xl border border-white/[0.1] focus-within:border-brand-500/50 focus-within:ring-1 focus-within:ring-brand-500/50 transition-all shadow-sm overflow-hidden">
                <textarea
                  rows={Math.min(5, Math.max(1, query.split('\n').length))}
                  className="w-full bg-transparent border-0 resize-none py-3 pl-4 pr-12 text-sm text-gray-200 placeholder:text-gray-500 focus:ring-0 focus:outline-none"
                  placeholder="Ask a question about your data..."
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSubmit();
                    }
                  }}
                />
              </div>
              <button
                type="submit"
                disabled={!query.trim() || !selectedDb}
                className="h-[46px] w-[46px] flex items-center justify-center shrink-0 rounded-xl bg-brand-600 text-white shadow-md hover:bg-brand-500 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                title="Send query (Enter)"
              >
                <SendIcon />
              </button>
            </form>
            <div className="mt-2 text-center">
              <p className="text-[10px] text-gray-600">
                Press <kbd className="rounded bg-white/[0.08] px-1 font-mono">Enter</kbd> to send, <kbd className="rounded bg-white/[0.08] px-1 font-mono">Shift + Enter</kbd> for new line
              </p>
            </div>
          </div>
          
        </div>
      </div>
    </Layout>
  );
}

function ChatMessage({ msg }: { msg: Message }) {
  if (msg.role === "user") {
    return (
      <div id={`msg-${msg.id}`} className="flex justify-end animate-fade-in w-full">
        <div className="max-w-[85%] sm:max-w-[75%] rounded-2xl rounded-tr-sm bg-brand-600 px-4 py-2.5 text-sm text-white shadow-sm">
          {msg.content}
        </div>
      </div>
    );
  }

  return (
    <div id={`msg-${msg.id}`} className="flex justify-start animate-fade-in w-full">
      <div className="w-full max-w-[100%] xl:max-w-[90%] rounded-2xl rounded-tl-sm bg-surface-800/80 border border-white/[0.05] p-5 shadow-sm space-y-4 text-gray-200 text-sm overflow-hidden">
        {msg.loading && (
          <div className="flex items-center gap-3 text-brand-400 py-2">
            <Spinner /> 
            <span className="animate-pulse">Analyzing query and generating SQL...</span>
          </div>
        )}
        
        {msg.error && (
          <div className="flex items-start gap-3 rounded-xl border border-red-500/20 bg-red-500/10 px-4 py-3.5 text-sm text-red-300">
            <ErrorIcon />
            <div>
              <p className="font-medium text-red-200">Query failed</p>
              <p className="mt-0.5 text-red-400">{msg.error}</p>
            </div>
          </div>
        )}
        
        {msg.queryResponse && (
          <QueryResult result={msg.queryResponse} maxRows={msg.maxRowsUsed ?? 100} />
        )}
      </div>
    </div>
  );
}

function QueryResult({ result, maxRows }: { result: QueryResponse; maxRows: number }) {
  const intentBadgeClass: Record<string, string> = {
    aggregation: "badge-purple",
    filter:      "badge-blue",
    join:        "badge-teal",
    comparison:  "badge-orange",
    time_series: "badge-pink",
    lookup:      "badge-gray",
  };

  return (
    <div className="space-y-4 w-full overflow-hidden">
      {/* Meta row */}
      <div className="flex flex-wrap items-center gap-2.5">
        <CacheIndicator fromCache={result.from_cache} />

        {result.intent_type && (
          <span className={intentBadgeClass[result.intent_type] ?? "badge-gray"}>
            {result.intent_type}
            {result.intent_confidence !== null &&
              ` · ${result.intent_confidence}%`}
          </span>
        )}

        <span className="badge badge-gray">
          <RowsIcon />
          {result.row_count} row{result.row_count !== 1 ? "s" : ""}
        </span>

        {result.execution_time_ms && (
          <span className="badge badge-gray">
            <TimeIcon />
            {result.execution_time_ms} ms
          </span>
        )}

        {result.attempts_used > 1 && (
          <span className="badge badge-amber">
            {result.attempts_used} attempts
          </span>
        )}
      </div>

      {/* Summary */}
      {result.summary && (
        <div className="flex items-start gap-3 rounded-xl border border-brand-500/15 bg-brand-500/5 px-4 py-3 text-sm text-gray-300">
          <SummaryIcon />
          <p className="leading-relaxed">{result.summary}</p>
        </div>
      )}

      {/* SQL display */}
      <SqlDisplay sql={result.generated_sql} attempts={result.attempts_used} />

      {/* Data table */}
      <div className="mt-4 border border-white/[0.08] rounded-xl overflow-hidden">
        <ResultsTable
          columns={result.column_names}
          rows={result.data}
          truncated={result.truncated}
          maxRows={maxRows}
        />
      </div>
    </div>
  );
}

// Icons
function Spinner() {
  return (
    <svg className="h-4 w-4 animate-spin shrink-0" fill="none" viewBox="0 0 24 24">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
    </svg>
  );
}

function ErrorIcon() {
  return (
    <svg className="mt-0.5 h-4 w-4 shrink-0 text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
    </svg>
  );
}

function RowsIcon() {
  return (
    <svg className="h-3.5 w-3.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 10h16M4 14h16M4 18h16" />
    </svg>
  );
}

function TimeIcon() {
  return (
    <svg className="h-3.5 w-3.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
    </svg>
  );
}

function SummaryIcon() {
  return (
    <svg className="mt-0.5 h-4 w-4 shrink-0 text-brand-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
    </svg>
  );
}

function SendIcon() {
  return (
    <svg className="h-4 w-4 translate-x-[-1px] translate-y-[1px]" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8" />
    </svg>
  );
}

function HistoryIcon() {
  return (
    <svg className="h-4 w-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
    </svg>
  );
}
