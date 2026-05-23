import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import Layout from "@/components/Layout";
import ResultsTable from "@/components/ResultsTable";
import SqlDisplay from "@/components/SqlDisplay";
import CacheIndicator from "@/components/CacheIndicator";
import {
  uploadCsv,
  getCsvTables,
  deleteCsvTable,
  runCsvQuery,
  type CsvTableListItem,
  type CsvQueryResponse,
} from "@/api/csv";

export default function CsvUpload() {
  const fileRef = useRef<HTMLInputElement>(null);
  const [tables, setTables] = useState<CsvTableListItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  const [selectedTable, setSelectedTable] = useState<number | "">("");
  const [query, setQuery] = useState("");
  const [maxRows, setMaxRows] = useState(100);
  const [queryLoading, setQueryLoading] = useState(false);
  const [queryError, setQueryError] = useState<string | null>(null);
  const [queryResult, setQueryResult] = useState<CsvQueryResponse | null>(null);

  useEffect(() => {
    loadTables();
  }, []);

  async function loadTables() {
    try {
      const data = await getCsvTables();
      setTables(data);
      if (data.length === 1) setSelectedTable(data[0].id);
    } catch {
      // silently ignore
    }
  }

  async function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploadError(null);
    setUploadSuccess(null);
    setUploading(true);

    try {
      const res = await uploadCsv(file);
      setUploadSuccess(
        `Uploaded "${res.original_filename}" — ${res.row_count.toLocaleString()} rows, ${res.column_count} columns.`
      );
      await loadTables();
      setSelectedTable(res.csv_table_id);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data
          ?.detail;
      setUploadError(detail ?? "Upload failed.");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleDelete(id: number) {
    try {
      await deleteCsvTable(id);
      setTables((prev) => prev.filter((t) => t.id !== id));
      if (selectedTable === id) {
        setSelectedTable("");
        setQueryResult(null);
      }
    } catch {
      // silently ignore
    }
  }

  async function handleQuery(e: FormEvent) {
    e.preventDefault();
    if (!selectedTable || !query.trim()) return;

    setQueryError(null);
    setQueryResult(null);
    setQueryLoading(true);

    try {
      const data = await runCsvQuery(query.trim(), selectedTable as number, maxRows);
      if (data.status !== "success") {
        setQueryError(data.error ?? "Query failed.");
      } else {
        setQueryResult(data);
      }
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data
          ?.detail;
      setQueryError(detail ?? "An unexpected error occurred.");
    } finally {
      setQueryLoading(false);
    }
  }

  return (
    <Layout>
      <div className="space-y-6 animate-fade-in">
        {/* Header */}
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">CSV Upload</h1>
          <p className="mt-1 text-sm text-gray-500">
            Upload a CSV file and query it with natural language.
          </p>
        </div>

        {/* Upload zone */}
        <div className="card px-6 py-5">
          <h2 className="mb-4 label">Upload new file</h2>

          <label
            htmlFor="csv-file"
            className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-12 transition-all duration-200 ${
              uploading
                ? "border-brand-500/50 bg-brand-500/5"
                : "border-white/10 hover:border-brand-500/40 hover:bg-brand-500/5"
            }`}
          >
            <div className="mb-3 h-12 w-12 rounded-xl bg-white/5 border border-white/10 flex items-center justify-center">
              <svg className={`h-6 w-6 ${uploading ? "text-brand-400 animate-pulse" : "text-gray-600"}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
              </svg>
            </div>
            <p className="text-sm font-medium text-gray-400">
              {uploading ? "Uploading…" : "Click to select a CSV file"}
            </p>
            <p className="mt-1 text-xs text-gray-700">CSV files only, up to 50 MB</p>
            <input
              id="csv-file"
              ref={fileRef}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              onChange={handleFileChange}
              disabled={uploading}
            />
          </label>

          {uploadError && (
            <div className="mt-3 flex items-center gap-2 text-sm text-red-400">
              <svg className="h-4 w-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              {uploadError}
            </div>
          )}
          {uploadSuccess && (
            <div className="mt-3 flex items-center gap-2 text-sm text-emerald-400">
              <svg className="h-4 w-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              {uploadSuccess}
            </div>
          )}
        </div>

        {/* Saved tables */}
        {tables.length > 0 && (
          <div className="card overflow-hidden">
            <div className="flex items-center gap-2 border-b border-white/[0.08] px-5 py-3">
              <svg className="h-3.5 w-3.5 text-brand-400/70" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" />
              </svg>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-gray-500">
                Your CSV tables ({tables.length})
              </h2>
            </div>
            <ul className="divide-y divide-white/5">
              {tables.map((t) => (
                <li
                  key={t.id}
                  className={`flex items-center gap-3 px-5 py-3.5 cursor-pointer transition-colors ${
                    selectedTable === t.id
                      ? "bg-brand-500/10"
                      : "hover:bg-white/[0.02]"
                  }`}
                  onClick={() => {
                    setSelectedTable(t.id);
                    setQueryResult(null);
                    setQueryError(null);
                  }}
                >
                  <span
                    className={`h-2 w-2 rounded-full flex-shrink-0 transition-colors ${
                      selectedTable === t.id ? "bg-brand-500" : "bg-gray-700"
                    }`}
                  />
                  <div className="flex-1 min-w-0">
                    <p className="truncate text-sm font-medium text-gray-300">
                      {t.original_filename}
                    </p>
                    <p className="text-xs text-gray-600 font-mono">
                      {t.row_count.toLocaleString()} rows · {t.column_count} cols ·{" "}
                      {new Date(t.created_at).toLocaleDateString()}
                    </p>
                  </div>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDelete(t.id);
                    }}
                    className="flex-shrink-0 text-xs text-red-500/60 hover:text-red-400 transition-colors px-2 py-1 rounded hover:bg-red-500/10"
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Query section */}
        {selectedTable !== "" && (
          <div className="card px-6 py-5">
            <h2 className="mb-4 label">Query selected CSV</h2>

            <form onSubmit={handleQuery} className="space-y-4">
              <div className="flex gap-4 items-end">
                <div>
                  <label className="label" htmlFor="csv-max-rows">
                    Max rows
                  </label>
                  <input
                    id="csv-max-rows"
                    type="number"
                    className="input w-28"
                    min={1}
                    max={5000}
                    value={maxRows}
                    onChange={(e) => setMaxRows(Number(e.target.value))}
                  />
                </div>
              </div>

              <div>
                <label className="label" htmlFor="csv-query">
                  Your question
                </label>
                <textarea
                  id="csv-query"
                  rows={3}
                  className="input resize-none"
                  placeholder="e.g. Show average value per category"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  required
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                      e.preventDefault();
                      e.currentTarget.form?.requestSubmit();
                    }
                  }}
                />
              </div>

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={queryLoading}
                  className="btn-primary"
                >
                  {queryLoading ? (
                    <>
                      <svg className="h-3.5 w-3.5 animate-spin" fill="none" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
                      </svg>
                      Generating…
                    </>
                  ) : (
                    "Run query"
                  )}
                </button>
              </div>
            </form>
          </div>
        )}

        {/* Query error */}
        {queryError && (
          <div className="animate-slide-up flex items-start gap-3 rounded-xl border border-red-500/20 bg-red-500/10 px-4 py-3.5 text-sm text-red-300">
            <svg className="mt-0.5 h-4 w-4 shrink-0 text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <div>
              <p className="font-medium text-red-200">Query failed</p>
              <p className="mt-0.5 text-red-400">{queryError}</p>
            </div>
          </div>
        )}

        {/* Query results */}
        {queryResult && (
          <div className="space-y-4 animate-slide-up">
            <div className="flex flex-wrap items-center gap-2.5">
              <CacheIndicator fromCache={queryResult.from_cache} />
              {queryResult.intent_type && (
                <span className="badge badge-gray">
                  {queryResult.intent_type}
                  {queryResult.intent_confidence !== null &&
                    ` · ${queryResult.intent_confidence}%`}
                </span>
              )}
              <span className="badge badge-gray">
                {queryResult.row_count} row{queryResult.row_count !== 1 ? "s" : ""}
              </span>
            </div>

            {queryResult.summary && (
              <div className="flex items-start gap-3 rounded-xl border border-brand-500/15 bg-brand-500/5 px-4 py-3 text-sm text-gray-300">
                <svg className="mt-0.5 h-4 w-4 shrink-0 text-brand-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                <p className="leading-relaxed">{queryResult.summary}</p>
              </div>
            )}

            <SqlDisplay
              sql={queryResult.generated_sql}
              attempts={queryResult.attempts_used}
            />

            <ResultsTable
              columns={queryResult.column_names}
              rows={queryResult.data}
              truncated={queryResult.truncated}
              maxRows={maxRows}
            />
          </div>
        )}
      </div>
    </Layout>
  );
}
