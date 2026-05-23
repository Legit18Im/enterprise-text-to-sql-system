import { useState } from "react";

interface SqlDisplayProps {
  sql: string | null;
  attempts?: number;
}

export default function SqlDisplay({ sql, attempts }: SqlDisplayProps) {
  const [expanded, setExpanded] = useState(true);
  const [copied, setCopied] = useState(false);

  if (!sql) return null;

  async function handleCopy() {
    await navigator.clipboard.writeText(sql!);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <div className="card overflow-hidden">
      {/* Header */}
      <button
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-medium text-gray-400 hover:bg-white/[0.02] transition-colors"
      >
        <span className="flex items-center gap-2">
          <CodeIcon />
          <span className="text-gray-300 font-semibold text-xs uppercase tracking-wider">Generated SQL</span>
          {attempts !== undefined && attempts > 1 && (
            <span className="badge badge-amber">
              {attempts} attempt{attempts > 1 ? "s" : ""}
            </span>
          )}
        </span>
        <ChevronIcon open={expanded} />
      </button>

      {/* Code block */}
      {expanded && (
        <div className="relative border-t border-white/[0.08]">
          {/* Copy button */}
          <button
            onClick={handleCopy}
            className="absolute right-3 top-3 z-10 flex items-center gap-1.5 rounded-md border border-white/10 bg-white/5 px-2.5 py-1.5 text-xs text-gray-400 hover:bg-white/10 hover:text-gray-200 transition-all duration-150"
            title="Copy SQL"
          >
            {copied ? (
              <>
                <svg className="h-3 w-3 text-emerald-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                </svg>
                <span className="text-emerald-400">Copied!</span>
              </>
            ) : (
              <>
                <svg className="h-3 w-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                </svg>
                Copy
              </>
            )}
          </button>

          {/* SQL */}
          <div className="bg-[#0d1117] px-5 py-4 pt-12">
            <pre className="overflow-x-auto text-xs leading-relaxed text-green-300 whitespace-pre-wrap font-mono">
              {formatSql(sql)}
            </pre>
          </div>

          {/* Language badge */}
          <div className="flex items-center gap-2 border-t border-white/5 bg-[#0d1117]/80 px-5 py-2">
            <span className="h-2 w-2 rounded-full bg-green-500" />
            <span className="text-xs text-gray-600 font-mono">SQL</span>
          </div>
        </div>
      )}
    </div>
  );
}

/** Very light SQL keyword highlighting via capitalization (no deps needed) */
function formatSql(sql: string): string {
  const keywords = [
    "SELECT", "FROM", "WHERE", "JOIN", "LEFT JOIN", "RIGHT JOIN", "INNER JOIN",
    "OUTER JOIN", "GROUP BY", "ORDER BY", "HAVING", "LIMIT", "OFFSET",
    "INSERT INTO", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER",
    "AND", "OR", "NOT", "IN", "LIKE", "BETWEEN", "IS NULL", "IS NOT NULL",
    "COUNT", "SUM", "AVG", "MIN", "MAX", "DISTINCT", "AS", "ON",
    "UNION", "UNION ALL", "CASE", "WHEN", "THEN", "ELSE", "END",
  ];
  // Normalize capitalization of SQL keywords
  let result = sql;
  keywords.forEach((kw) => {
    result = result.replace(new RegExp(`\\b${kw}\\b`, "gi"), kw);
  });
  return result;
}

function CodeIcon() {
  return (
    <svg className="h-4 w-4 text-brand-400/70" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4" />
    </svg>
  );
}

function ChevronIcon({ open }: { open: boolean }) {
  return (
    <svg
      className={`h-4 w-4 text-gray-600 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
      fill="none"
      viewBox="0 0 24 24"
      stroke="currentColor"
    >
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
    </svg>
  );
}
