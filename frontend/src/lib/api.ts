const BASE = process.env.NEXT_PUBLIC_API_BASE || "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${text}`);
  }
  if (res.status === 204) return null as T;
  return (await res.json()) as T;
}

export type DocumentStatus =
  | "queued"
  | "extracting"
  | "ocr"
  | "indexing"
  | "done"
  | "failed"
  | "extracting_fields"
  | "chunking";

export interface DocumentOut {
  id: string;
  filename: string;
  mime: string;
  status: string;
  stage: string;
  doc_type?: string | null;
  page_count: number;
  low_conf_pages: number;
  error?: string | null;
  created_at: string;
}

export interface PageOut {
  page_no: number;
  text: string;
  source_method: string;
  confidence: number;
  low_confidence: boolean;
}

export interface ExtractedFieldOut {
  field_name: string;
  value: unknown;
  confidence: number;
}

export interface DocumentDetail extends DocumentOut {
  pages: PageOut[];
  fields: ExtractedFieldOut[];
}

export interface Citation {
  marker: string;
  chunk_id: string;
  doc_id: string;
  page_no: number;
  snippet: string;
  low_conf: boolean;
}

export interface MemoSection {
  name: string;
  text: string;
  citations: Citation[];
  applied_rules: string[];
  metrics: Record<string, unknown>;
}

export interface DraftVersionOut {
  id: string;
  version_no: number;
  content_md: string;
  sections: MemoSection[];
  applied_rules: { id: string; rule_type: string; instruction: string }[];
  metrics: Record<string, unknown>;
  generated_by: "agent" | "operator";
  created_at: string;
}

export interface DraftOut {
  id: string;
  draft_type: string;
  doc_ids: string[];
  title?: string | null;
  current_version: DraftVersionOut | null;
  created_at: string;
}

export interface EvidenceItem {
  chunk_id: string;
  doc_id: string;
  filename: string;
  page_no: number;
  section_path: string;
  text: string;
  source_method: string;
  low_conf: boolean;
  relevance: number;
}

export interface PlaybookRule {
  id: string;
  rule_type: string;
  pattern: string;
  instruction: string;
  scope: Record<string, unknown>;
  examples: unknown[];
  support_count: number;
  confidence: number;
  enabled: boolean;
  last_used_at: string | null;
  created_at: string;
}

export const api = {
  listDocuments: () => request<DocumentOut[]>("/documents"),
  getDocument: (id: string) => request<DocumentDetail>(`/documents/${id}`),
  deleteDocument: (id: string) =>
    fetch(`${BASE}/documents/${id}`, { method: "DELETE" }).then((r) => {
      if (!r.ok) throw new Error(`delete failed: ${r.status}`);
    }),
  uploadDocument: async (file: File): Promise<DocumentOut> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${BASE}/documents`, { method: "POST", body: form });
    if (!res.ok) throw new Error(`upload failed: ${res.status}`);
    return res.json();
  },
  rawDocumentUrl: (id: string) => `${BASE}/documents/${id}/raw`,
  documentStatusUrl: (id: string) => `${BASE}/documents/${id}/status`,

  listDrafts: () => request<DraftOut[]>("/drafts"),
  createDraft: (doc_ids: string[], title?: string) =>
    request<DraftOut>("/drafts", { method: "POST", body: JSON.stringify({ draft_type: "memo", doc_ids, title }) }),
  getDraft: (id: string) => request<DraftOut>(`/drafts/${id}`),
  editDraft: (id: string, content_md: string, sections?: MemoSection[]) =>
    request<DraftOut>(`/drafts/${id}`, { method: "PUT", body: JSON.stringify({ content_md, sections }) }),
  getEvidence: (id: string, q = "parties dates risks") =>
    request<{ items: EvidenceItem[] }>(`/drafts/${id}/evidence?q=${encodeURIComponent(q)}`),

  listRules: () => request<PlaybookRule[]>("/playbook"),
  toggleRule: (id: string, enabled: boolean) =>
    request<PlaybookRule>(`/playbook/${id}`, { method: "PATCH", body: JSON.stringify({ enabled }) }),

  metricsSummary: () => request<any>("/metrics/summary"),
  editDistanceSeries: () => request<{ series: any[] }>("/metrics/edit-distance"),
  evalRuns: () => request<any[]>("/metrics/runs"),
  triggerEval: () => request<{ status: string }>("/eval/run", { method: "POST" }),
};
