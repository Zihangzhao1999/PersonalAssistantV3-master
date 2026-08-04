// Frontend API helpers for the Output UI and its authenticated preference flows.

export type RiskPayload = {
  total_risks: number;
  high_risk_count: number;
  medium_risk_count: number;
  low_risk_count: number;
  by_type: Record<string, number>;
  heatmap_rows: Array<{ risk_type: string; high: number; medium: number; low: number; max_score: number }>;
  risks: Array<Record<string, any>>;
};

export type TaskPayload = {
  tasks: AutoTodoTask[];
  reminder_summary: ReminderSummary;
};

export type ReminderSummary = {
  overdue: number;
  due_soon: number;
  high_priority: number;
  none: number;
  requires_attention: number;
};

export type AutoTodoTask = {
  task_id: string;
  title: string;
  description?: string;
  sender?: string;
  assignee: string;
  due_date: string;
  priority: string;
  status: "in_progress" | "completed";
  classification: "important_customer_requirement" | "important_meeting" | string;
  asana_task_gid: string;
  permalink_url: string;
  gmail_message_id: string;
  gmail_thread_id?: string;
  due_status: string;
  reminder_required: boolean;
  reminder_reason: string;
};

export type BriefingPayload = {
  briefings: Array<Record<string, any>>;
};

export type DraftPayload = {
  drafts: Array<Record<string, any>>;
};

export type MailReplyDraft = {
  draft_id: string;
  gmail_message_id: string;
  gmail_thread_id: string;
  sender_name: string;
  sender_email: string;
  original_subject: string;
  subject: string;
  body: string;
  source_excerpt: string;
  source_details?: string;
  status: "pending_review" | "edited" | "send_failed" | "sent" | string;
  edited_by_user: boolean;
  generated_at: string;
  updated_at: string;
  sent_at?: string;
  last_error?: string | null;
  sender_in_memory?: boolean;
  memory_contact_id?: string | null;
};

export type MailReplyPayload = {
  drafts: MailReplyDraft[];
};

export type DocDraft = {
  id: string;
  email_ref: {
    message_id: string;
    sender: string;
    subject: string;
    timestamp: string;
    thread_id?: string;
  };
  matched_docs: Array<{
    file_id: string;
    file_name: string;
    web_view_link: string;
    relevance_score: number;
  }>;
  generated_content: string;
  created_at: string;
  status: "pending" | "confirmed" | "rejected";
  drive_result?: {
    drive_file_id: string;
    drive_file_link: string;
  };
};

export type DocDraftPayload = {
  drafts: DocDraft[];
};

export type ExecutiveGroupSummary = {
  id: string;
  name: string;
  description: string;
  group_type: "domain" | "manual" | "custom" | string;
  domain: string;
  createdAt: string;
  updatedAt: string;
  member_count: number;
  suppressed_member_count: number;
  members: Executive[];
};

export type Executive = {
  id: string;
  name: string;
  email: string;
  title: string;
  company: string;
  domain: string;
  source: string;
  sourceMessageId: string;
  gmailMessageId: string;
  confidence: number;
  createdAt: string;
  updatedAt: string;
  lastSeenAt: string;
  notes: string;
  groups: Array<{
    id: string;
    name: string;
    group_type: string;
    domain: string;
    added_by: string;
  }>;
};

export type ExecutivePayload = {
  executives: Executive[];
};

export type ExecutiveGroupPayload = {
  groups: ExecutiveGroupSummary[];
};

export type ExecutiveSyncResult = {
  scanned: number;
  extracted: number;
  created: number;
  updated: number;
  skipped: number;
  groups_created: number;
  members_added: number;
  errors: string[];
};

export type ExecutiveSummary = {
  id: string;
  executiveId: string;
  name: string;
  email: string;
  summary: string;
  sourceTypes: string[];
  model: string;
  generatedAt: string;
  nextRefreshAt: string;
};

export type ExecutiveSummaryPayload = {
  summaries: ExecutiveSummary[];
  generated: number;
  reused: number;
};

export type NotificationPayload = {
  notifications: Array<Record<string, any>>;
};

export type KnowledgeAnswerPayload = {
  answer_id: string;
  question: string;
  answer: string;
  confidence: number;
  sources: Array<Record<string, any>>;
  follow_up_questions: string[];
};

export type AuthPayload = {
  token: string;
  user: Record<string, any>;
};

export type PreferencePayload = {
  preference: Record<string, any>;
};

export type HealthPayload = {
  status: string;
  service?: string;
};

export type DesktopSetupFieldStatus = {
  key: string;
  label: string;
  module: string;
  required: boolean;
  secret: boolean;
  kind: "text" | "password" | "boolean" | "number" | "textarea" | "select" | string;
  options?: Array<{
    label: string;
    value: string;
  }>;
  source: "environment" | "local_config" | "default" | "missing" | string;
  configured: boolean;
  value: string;
};

export type DesktopSetupModuleStatus = {
  configured: boolean;
  missing: string[];
};

export type DesktopSetupStatusPayload = {
  secrets_dir: string;
  env_file: string;
  google_credentials_configured: boolean;
  google_token_configured: boolean;
  setup_complete: boolean;
  fields: Record<string, DesktopSetupFieldStatus>;
  modules: Record<string, DesktopSetupModuleStatus>;
  refresh_result?: DesktopSetupRefreshResult;
};

export type DesktopSetupRefreshStep = {
  status: "completed" | "failed" | string;
  returncode?: number;
  logs?: Record<string, string>;
};

export type DesktopSetupRefreshResult = {
  status: "completed" | "failed" | string;
  input?: DesktopSetupRefreshStep | null;
  perception?: DesktopSetupRefreshStep | null;
  message?: string;
  logs?: Record<string, string>;
};

export type DesktopSetupSchemaPayload = Omit<DesktopSetupStatusPayload, "fields"> & {
  fields: DesktopSetupFieldStatus[];
  google_scopes: string[];
};

export type DesktopGoogleOAuthStartPayload = {
  authorization_url: string;
  state: string;
};

export type ApiRequestErrorKind = "http" | "network";

function resolveApiBase() {
  const configured = (import.meta as any).env?.VITE_API_BASE_URL;
  if (configured) {
    return configured;
  }
  return "http://127.0.0.1:8002";
}

const API_BASE = resolveApiBase();
const TOKEN_STORAGE_KEY = "agent-analysis-output-token";

export class ApiRequestError extends Error {
  readonly path: string;
  readonly kind: ApiRequestErrorKind;
  readonly status?: number;

  constructor(path: string, message: string, kind: ApiRequestErrorKind, status?: number) {
    super(message);
    this.name = "ApiRequestError";
    this.path = path;
    this.kind = kind;
    this.status = status;
  }
}

function getStoredToken() {
  // Token persistence stays local to the browser because auth is optional in default runs.
  if (typeof window === "undefined") {
    return "";
  }
  return window.localStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

function buildHeaders(extraHeaders: HeadersInit = {}) {
  // Protected endpoints automatically receive the stored bearer token when one exists.
  const token = getStoredToken();
  return {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...extraHeaders
  };
}

async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  // All output-layer frontend calls go through one JSON helper so auth and error handling stay consistent.
  const { headers, ...rest } = options;
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...rest,
      headers: buildHeaders(headers || {})
    });
    if (!response.ok) {
      const detail = await response.text();
      const suffix = detail ? ` ${detail.slice(0, 180)}` : "";
      throw new ApiRequestError(
        path,
        `Request failed with status ${response.status}.${suffix}`.trim(),
        "http",
        response.status,
      );
    }
    return response.json();
  } catch (error) {
    if (error instanceof ApiRequestError) {
      throw error;
    }
    const message =
      error instanceof Error && error.message
        ? `Unable to reach ${path}. ${error.message}`
        : `Unable to reach ${path}.`;
    throw new ApiRequestError(path, message, "network");
  }
}

export function formatApiError(error: unknown, fallback = "The backend service is unavailable.") {
  if (error instanceof ApiRequestError) {
    if (error.kind === "network") {
      return `${fallback} Check that the Output API is running.`;
    }
    if (error.status) {
      return `${fallback} Request returned status ${error.status}.`;
    }
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export function getRisks() {
  return requestJson<RiskPayload>("/api/risks");
}

export function getTasks(includeCompleted = false) {
  const suffix = includeCompleted ? "?include_completed=true" : "";
  return requestJson<TaskPayload>(`/api/tasks${suffix}`);
}

export function getBriefings() {
  return requestJson<BriefingPayload>("/api/briefings");
}

export function getDrafts() {
  return requestJson<DraftPayload>("/api/email-drafts");
}

export function getMailReplies() {
  return requestJson<MailReplyPayload>("/api/mail-replies");
}

export function getNotifications() {
  return requestJson<NotificationPayload>("/api/notifications");
}

export function searchKnowledge(query: string) {
  return requestJson<any>(`/api/search?q=${encodeURIComponent(query)}`);
}

export function askKnowledge(question: string) {
  // Knowledge Q&A is the primary search experience; structured search is only a fallback.
  return requestJson<KnowledgeAnswerPayload>("/api/ask", {
    method: "POST",
    body: JSON.stringify({ question })
  });
}

export function approveDraft(draftId: string) {
  return requestJson<any>("/api/email-drafts/approve", {
    method: "POST",
    body: JSON.stringify({ draft_id: draftId })
  });
}

export function sendDraft(draftId: string) {
  return requestJson<any>("/api/email-drafts/send", {
    method: "POST",
    body: JSON.stringify({ draft_id: draftId })
  });
}

export function retryDraft(draftId: string) {
  return requestJson<any>("/api/email-drafts/retry", {
    method: "POST",
    body: JSON.stringify({ draft_id: draftId })
  });
}

export function saveMailReply(draftId: string, subject: string, body: string) {
  return requestJson<any>("/api/mail-replies/save", {
    method: "POST",
    body: JSON.stringify({ draft_id: draftId, subject, body })
  });
}

export function sendMailReply(draftId: string) {
  return requestJson<any>("/api/mail-replies/send", {
    method: "POST",
    body: JSON.stringify({ draft_id: draftId })
  });
}

export function deleteMailReply(draftId: string) {
  return requestJson<any>("/api/mail-replies/delete", {
    method: "POST",
    body: JSON.stringify({ draft_id: draftId })
  });
}

export function saveMailReplySenderToMemory(draftId: string) {
  return requestJson<any>("/api/mail-replies/to-memory", {
    method: "POST",
    body: JSON.stringify({ draft_id: draftId })
  });
}

export function getDocDrafts() {
  return requestJson<DocDraftPayload>("/api/doc-drafts");
}

export function confirmDocDraft(draftId: string, driveResult: { drive_file_id: string; drive_file_link: string }) {
  return requestJson<DocDraft>(`/api/doc-drafts/${draftId}/confirm`, {
    method: "POST",
    body: JSON.stringify({ drive_result: driveResult }),
  });
}

export function rejectDocDraft(draftId: string) {
  return requestJson<{ status: string; id: string }>(`/api/doc-drafts/${draftId}/reject`, {
    method: "POST",
  });
}

export function syncExecutivesFromGmail(maxResults?: number) {
  return requestJson<ExecutiveSyncResult>("/api/executives/sync-gmail", {
    method: "POST",
    body: JSON.stringify(maxResults ? { max_results: maxResults } : {})
  });
}

export function getExecutives(params: { search?: string; groupId?: string } = {}) {
  const query = new URLSearchParams();
  if (params.search) {
    query.set("search", params.search);
  }
  if (params.groupId) {
    query.set("group_id", params.groupId);
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return requestJson<ExecutivePayload>(`/api/executives${suffix}`);
}

export function getExecutiveSummaries() {
  return requestJson<ExecutiveSummaryPayload>("/api/executive-summaries");
}

export function deleteExecutiveSummary(summaryId: string) {
  return requestJson<{ status: string }>(`/api/executive-summaries/${summaryId}`, {
    method: "DELETE"
  });
}

export function updateExecutive(executiveId: string, payload: Partial<Pick<Executive, "name" | "email" | "title" | "company" | "domain" | "notes">>) {
  return requestJson<{ executive: Executive }>(`/api/executives/${executiveId}`, {
    method: "PATCH",
    body: JSON.stringify(payload)
  });
}

export function hideExecutive(executiveId: string) {
  return requestJson<{ status: string }>(`/api/executives/${executiveId}`, {
    method: "DELETE"
  });
}

export function getExecutiveGroups() {
  return requestJson<ExecutiveGroupPayload>("/api/executive-groups");
}

export function createExecutiveGroup(name: string, description = "") {
  return requestJson<{ group: ExecutiveGroupSummary }>("/api/executive-groups", {
    method: "POST",
    body: JSON.stringify({ name, description })
  });
}

export function updateExecutiveGroup(groupId: string, payload: { name?: string; description?: string }) {
  return requestJson<{ group: ExecutiveGroupSummary }>(`/api/executive-groups/${groupId}`, {
    method: "PATCH",
    body: JSON.stringify(payload)
  });
}

export function deleteExecutiveGroup(groupId: string) {
  return requestJson<{ status: string }>(`/api/executive-groups/${groupId}`, {
    method: "DELETE"
  });
}

export function addExecutiveToGroup(groupId: string, executiveId: string) {
  return requestJson<{ group: ExecutiveGroupSummary; member_added: boolean }>(`/api/executive-groups/${groupId}/members`, {
    method: "POST",
    body: JSON.stringify({ executive_id: executiveId })
  });
}

export function removeExecutiveFromGroup(groupId: string, executiveId: string) {
  return requestJson<{ status: string }>(`/api/executive-groups/${groupId}/members/${executiveId}`, {
    method: "DELETE"
  });
}

export function saveFeedback(payload: Record<string, any>) {
  return requestJson<any>("/api/feedback", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function getFeedback() {
  return requestJson<any>("/api/feedback");
}

export function login(userId: string, password: string, email?: string) {
  return requestJson<AuthPayload>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ user_id: userId, password, email })
  });
}

export function getCurrentUser() {
  return requestJson<{ user: Record<string, any> }>("/api/auth/me");
}

export function getPreferences() {
  return requestJson<PreferencePayload>("/api/preferences");
}

export function getOutputHealth() {
  return requestJson<HealthPayload>("/health");
}

export function getDesktopSetupStatus() {
  return requestJson<DesktopSetupStatusPayload>("/api/desktop-setup/status");
}

export function getDesktopSetupSchema() {
  return requestJson<DesktopSetupSchemaPayload>("/api/desktop-setup/schema");
}

export function saveDesktopSetupConfig(payload: Record<string, any>) {
  return requestJson<DesktopSetupStatusPayload>("/api/desktop-setup/config", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function saveDesktopGoogleCredentials(credentialsJson: string) {
  return requestJson<DesktopSetupStatusPayload>("/api/desktop-setup/google-credentials", {
    method: "POST",
    body: JSON.stringify({ credentials_json: credentialsJson })
  });
}

export function startDesktopGoogleOAuth() {
  return requestJson<DesktopGoogleOAuthStartPayload>("/api/desktop-setup/google-oauth/start", {
    method: "POST",
    body: JSON.stringify({})
  });
}

export function savePreferences(preference: Record<string, any>) {
  return requestJson<PreferencePayload>("/api/preferences", {
    method: "POST",
    body: JSON.stringify(preference)
  });
}

export function persistAuthToken(token: string) {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
}

export function clearAuthToken() {
  if (typeof window !== "undefined") {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function hasStoredAuthToken() {
  return Boolean(getStoredToken());
}
