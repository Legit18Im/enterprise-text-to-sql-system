import api from "./client";

export interface CsvColumn {
  name: string;
  type: string;
  nullable: boolean;
}

export interface CsvUploadResponse {
  csv_table_id: number;
  table_name: string;
  original_filename: string;
  row_count: number;
  column_count: number;
  columns: CsvColumn[];
}

export interface CsvTableListItem {
  id: number;
  table_name: string;
  original_filename: string;
  row_count: number;
  column_count: number;
  created_at: string;
}

export interface CsvQueryResponse {
  natural_query: string;
  generated_sql: string | null;
  data: Record<string, unknown>[];
  row_count: number;
  status: string;
  error: string | null;
  intent_type: string | null;
  intent_confidence: number | null;
  attempts_used: number;
  column_names: string[];
  truncated: boolean;
  summary: string;
  from_cache: boolean;
}

export async function uploadCsv(file: File): Promise<CsvUploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await api.post<CsvUploadResponse>("/csv/upload", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return res.data;
}

export async function getCsvTables(): Promise<CsvTableListItem[]> {
  const res = await api.get<CsvTableListItem[]>("/csv/tables");
  return res.data;
}

export async function deleteCsvTable(id: number): Promise<void> {
  await api.delete(`/csv/tables/${id}`);
}

export async function runCsvQuery(
  query: string,
  csvTableId: number,
  maxRows = 100
): Promise<CsvQueryResponse> {
  const res = await api.post<CsvQueryResponse>("/csv/query", {
    query,
    csv_table_id: csvTableId,
    max_rows: maxRows,
  });
  return res.data;
}
