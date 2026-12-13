import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, useSlug } from "../api/client";

export interface Capability {
  intent: string;
  title: string;
  examples: string[];
}

export interface AnswerRow {
  key: string;
  cells: (string | number | null)[];
  link: string | null;
}

export interface Metric {
  key: string;
  label: string;
  value: number | string | null;
  status: string;
  unit?: string;
  method?: string;
  action?: string | null;
  reason?: string;
  question?: string;
  severity?: "high" | "medium";
  evidence?: AnswerRow[];
}

export interface AssistantSummary {
  mode?: "personal" | "organization";
  as_of: string;
  metrics: Metric[];
}

export interface SavedAnalysis {
  id: string;
  title: string;
  saved_at: string;
  expires_at: string;
}

export interface Insight extends Metric {
  id: string;
  state: "active" | "acknowledged" | "snoozed" | "dismissed";
  detected_at: string;
  snoozed_until: string | null;
}

export interface AssistantAnswer {
  status: string;
  answer_id: string;
  answer_fa: string;
  request_id: string;
  as_of: string;
  context?: string;
  metrics?: Metric[];
  limitations?: string[];
  followups?: string[];
  capabilities?: Capability[];
  links?: { label: string; to: string }[];
  can_export?: boolean;
  parts?: { question: string; answer: AssistantAnswer }[];
  scope?: { team: boolean; all: boolean; people: number };
  range?: { from_text: string; to_text: string; field: string } | null;
  chart?: { label: string; count: number }[];
  chart_kind?: "line" | "bar";
  table?: {
    columns: { key: string; label: string }[];
    rows: AnswerRow[];
    total: number;
    page: number;
    pages: number;
  };
}

const assistantUrl = (slug: string) => `/api/workspaces/${encodeURIComponent(slug)}/assistant/`;

export function useAssistantCapabilities(enabled: boolean) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["crm-assistant-capabilities", slug],
    enabled: Boolean(slug) && enabled,
    retry: false,
    gcTime: 0,
    queryFn: async ({
      signal,
    }): Promise<{ capabilities: Capability[]; can_insights: boolean; mode?: "personal" | "organization" }> =>
      (await api.get(`${assistantUrl(slug)}capabilities/`, { signal })).data,
  });
}

export function useAssistantInsights() {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  const queryKey = ["crm-assistant-insights", slug];
  const query = useQuery({
    queryKey,
    enabled: Boolean(slug),
    retry: false,
    gcTime: 0,
    queryFn: async ({ signal }): Promise<{ insights: Insight[] }> =>
      (await api.get(`${assistantUrl(slug)}insights/`, { signal })).data,
  });
  const update = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "acknowledge" | "snooze" | "dismiss" | "reopen" }) =>
      api.patch(`${assistantUrl(slug)}insights/${encodeURIComponent(id)}/`, { action }),
    onSuccess: () => client.invalidateQueries({ queryKey }),
  });
  return { query, update };
}

export function useAssistantSummary(enabled: boolean) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["crm-assistant-summary", slug],
    enabled: Boolean(slug) && enabled,
    retry: false,
    gcTime: 0,
    queryFn: async ({ signal }): Promise<AssistantSummary> =>
      (await api.get(`${assistantUrl(slug)}summary/`, { signal })).data,
  });
}

export function useAssistantHistory(open: boolean) {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  const queryKey = ["crm-assistant-history", slug];
  const refresh = () => client.invalidateQueries({ queryKey });
  const list = useQuery({
    queryKey,
    enabled: Boolean(slug) && open,
    retry: false,
    gcTime: 0,
    queryFn: async ({ signal }): Promise<{ items: SavedAnalysis[] }> =>
      (await api.get(`${assistantUrl(slug)}conversations/`, { signal })).data,
  });
  const save = useMutation({
    mutationFn: (context: string) => api.post(`${assistantUrl(slug)}conversations/`, { context }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`${assistantUrl(slug)}conversations/${encodeURIComponent(id)}/`),
    onSuccess: refresh,
  });
  return { list, save, remove };
}

export async function restoreAnalysis(slug: string, id: string, signal: AbortSignal): Promise<AssistantAnswer> {
  return (await api.get(`${assistantUrl(slug)}conversations/${encodeURIComponent(id)}/`, { signal })).data;
}

export async function askAssistant(
  slug: string,
  input: { question?: string; context?: string; page?: number },
  signal: AbortSignal
): Promise<AssistantAnswer> {
  return (await api.post(`${assistantUrl(slug)}ask/`, input, { signal })).data;
}

export async function exportAssistant(slug: string, context: string, format: "csv" | "xlsx", signal: AbortSignal) {
  return (await api.post<Blob>(`${assistantUrl(slug)}export/`, { context, format }, { responseType: "blob", signal }))
    .data;
}
