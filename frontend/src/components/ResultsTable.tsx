interface ResultsTableProps {
  columns: string[];
  rows: Record<string, unknown>[];
  truncated: boolean;
  maxRows: number;
}

export default function ResultsTable({
  columns,
  rows,
  truncated,
  maxRows,
}: ResultsTableProps) {
  if (rows.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-white/10 py-14 text-center">
        <svg className="mb-3 h-8 w-8 text-gray-700" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
        </svg>
        <p className="text-sm font-medium text-gray-600">No rows returned</p>
        <p className="mt-1 text-xs text-gray-700">The query executed successfully but returned an empty result set.</p>
      </div>
    );
  }

  return (
    <div className="card overflow-hidden">
      {/* Table header bar */}
      <div className="flex items-center justify-between border-b border-white/[0.08] px-4 py-3">
        <div className="flex items-center gap-2">
          <svg className="h-3.5 w-3.5 text-brand-400/70" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 10h18M3 14h18M10 3v18M14 3v18M5 3h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2z" />
          </svg>
          <span className="text-xs font-semibold uppercase tracking-wider text-gray-500">
            Results
          </span>
        </div>
        <span className="text-xs text-gray-700 font-mono">
          {rows.length} row{rows.length !== 1 ? "s" : ""} · {columns.length} col{columns.length !== 1 ? "s" : ""}
        </span>
      </div>

      {/* Scrollable table */}
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead>
            <tr className="border-b border-white/[0.08] bg-white/[0.02]">
              {columns.map((col, idx) => (
                <th
                  key={col}
                  className="whitespace-nowrap px-4 py-2.5 text-left text-xs font-semibold uppercase tracking-wider text-gray-500"
                >
                  <span className="flex items-center gap-1.5">
                    <span className="font-mono text-[10px] text-gray-700 bg-white/5 rounded px-1">
                      {idx + 1}
                    </span>
                    {col}
                  </span>
                </th>
              ))}
            </tr>
          </thead>

          <tbody>
            {rows.map((row, i) => (
              <tr
                key={i}
                className={`border-b border-white/5 transition-colors hover:bg-white/[0.025] ${
                  i % 2 === 0 ? "bg-transparent" : "bg-white/[0.015]"
                }`}
              >
                {columns.map((col) => {
                  const val = row[col];
                  const isNull = val === null || val === undefined;
                  const isNumber = !isNull && typeof val === "number";

                  return (
                    <td
                      key={col}
                      className={`max-w-xs truncate whitespace-nowrap px-4 py-2.5 font-mono text-xs ${
                        isNull
                          ? "text-gray-700 italic"
                          : isNumber
                          ? "text-sky-300"
                          : "text-gray-300"
                      }`}
                      title={String(val ?? "")}
                    >
                      {isNull ? "null" : String(val)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Truncation warning */}
      {truncated && (
        <div className="flex items-center gap-2 border-t border-white/[0.08] bg-amber-500/5 px-4 py-2.5">
          <svg className="h-3.5 w-3.5 shrink-0 text-amber-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
          </svg>
          <p className="text-xs text-amber-500/80">
            Showing first <span className="font-semibold text-amber-400">{maxRows}</span> rows — results were truncated. Increase the row limit or refine your query.
          </p>
        </div>
      )}
    </div>
  );
}
