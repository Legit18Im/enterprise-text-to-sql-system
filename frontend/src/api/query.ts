import api from "./client";

export interface QueryResponse {
  query_id: number | null;
  natural_query: string;
  generated_sql: string | null;
  schema_context_used: string | null;
  data: Record<string, unknown>[];
  row_count: number;
  status: string;
  error: string | null;
  execution_time_ms: number | null;
  created_at: string | null;
  intent_type: string | null;
  intent_confidence: number | null;
  attempts_used: number;
  clarification_message: string | null;
  column_names: string[];
  truncated: boolean;
  summary: string;
  from_cache: boolean;
}

export interface DbConfig {
  id: number;
  name: string;
  db_type: string;
  host: string;
  database: string;
  is_active: boolean;
}

export async function runQuery(
  query: string,
  dbConfigId: number,
  maxRows = 100
): Promise<QueryResponse> {
  const res = await api.post<QueryResponse>("/query/", {
    query,
    db_config_id: dbConfigId,
    max_rows: maxRows,
  });
  return res.data;
}

export async function getDbConfigs(): Promise<DbConfig[]> {
  const res = await api.get<DbConfig[]>("/db/configs");
  return res.data;
}
