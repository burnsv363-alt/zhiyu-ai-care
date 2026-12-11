const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

export const API_BASE = BASE;

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** 类型守卫：判断 e 是否为 ApiError 实例。 */
export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

/** 判断是否为 401 未授权错误（会话失效或未登录）。 */
export function isUnauthorized(e: unknown): boolean {
  return isApiError(e) && e.status === 401;
}

async function req<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await fetch(BASE + path, {
    method,
    credentials: "include",
    cache: "no-store",
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const data = (await res.json().catch(() => ({}))) as T & { error?: string };
  if (!res.ok) throw new ApiError(data.error ?? "请求失败 " + res.status, res.status);
  return data;
}

export interface Account {
  id: string;
  username: string;
  role: "caregiver" | "admin";
  display_name: string;
  status?: string;
  must_change_password?: number;
  created_at?: string;
}

export interface PersonProfile {
  gender?: string | null;
  birth_year?: number | null;
  care_level?: string | null;
  mobility?: string | null;
  diet_texture?: string | null;
  allergies?: string | null;
  communication?: string | null;
  emergency_name?: string | null;
  emergency_phone?: string | null;
  admitted_on?: string | null;
  history?: string[];
  dysphagia?: string | null;
  diet_taboo?: string | null;
}

export interface Person extends PersonProfile {
  id: string;
  name: string;
  preferred_name: string | null;
  bed_no: string | null;
  note: string | null;
  status: string;
  created_at: string;
  history: string[];
}

export interface PersonContact {
  id: string;
  name: string;
  relation: string;
  phone: string;
  is_primary: boolean;
  note: string;
  created_at: string;
}

export type TraceRow = {
  id: string; created_at: string; actor: string; role: string | null; person_id: string | null;
  question: string; q_len: number | null; domain: string; mode: string;
  answered: number; refused_reason: string | null; hits_n: number; top_score: number | null;
  hit_ids: string[]; model_used: number; net_used: number; ref_used: number;
  history_n: number; latency_ms: number | null; fallback: string | null;
};

export type TracesPage = {
  traces: TraceRow[]; page: number; page_size: number; total: number; pages: number;
  by_mode: Record<string, { n: number; model: number; net: number; answered: number; latency: number }>;
  overall: {
    n: number; latency: number; model_rate: number; answer_rate: number;
    kb_hit_rate: number; fallback_rate: number;
  };
};

export interface AuditPage {
  audit: AuditRow[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
}

export interface KbPersonal {
  person_id: string;
  profile: Record<string, string>;
  tips: Array<{ content: string; conditions: string; exclusions: string; confirmed_at: string }>;
  cases: Array<{ expression: string; intent_category: string; intent_detail: string; action: string; outcome: string; confirmed_at: string }>;
  recent: Array<{ ts: string; kind: string; action: string; followup: string | null }>;
  counts: { tips: number; cases: number; recent: number };
}

export interface AuditRow {
  id: string;
  actor: string;
  role: string;
  action: string;
  target: string;
  target_raw?: string;
  target_label?: string;
  before: string | null;
  after: string | null;
  before_label?: string | null;
  after_label?: string | null;
  ts: string;
}

export interface Tip {
  tip_id: string;
  person_id: string;
  content: string;
  source: string;
  source_feedback_id: string | null;
  conditions: string;
  exclusions: string;
  status: "pending" | "confirmed" | "paused" | "retired";
  created_by: string;
  created_at: string;
  updated_at: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface TipVersion {
  id: string;
  tip_id: string;
  status: string;
  conditions: string;
  exclusions: string;
  note: string;
  actor: string;
  created_at: string;
}

export interface MatchCandidate {
  tip_id: string;
  content: string;
  source: string;
  conditions: string;
  exclusions: string;
  status: string;
  score?: number;
  exclusion_flags?: string[];
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  reason?: string;
}

export interface MatchResult {
  state: "ranked" | "safety_hold";
  escalate: boolean;
  message: string;
  candidates: MatchCandidate[];
  unavailable: MatchCandidate[];
  questions: string[];
}

export interface AssistSession {
  session_id: string;
  person_id: string;
  state: "probing" | "suggested" | "safety_hold";
  escalate: boolean;
  model_called: boolean;
  message: string;
  suggestions: Array<{ tip_id: string; text: string; basis: string; conditions: string; exclusions: string; stop_when: string }>;
  used_sources: Array<{ tip_id: string; source: string; reviewed_by: string | null; reviewed_at: string | null }>;
  questions: string[];
  model?: { status: string; used: boolean; called: boolean };
  model_assistance?: {
    observation_quotes: string[];
    questions: string[];
    principles: Array<{ id: string; text: string; kind: string }>;
    options: Array<{ tip_id: string; wording: string; quoted_source_text: string; kind: string }>;
    notice: string;
  };
}

export interface ModelStatus {
  status: string;
  available: boolean;
  provider: string | null;
  scope: string;
  note: string;
  consent_required: boolean;
  consent_note: string;
  simulated_allowed?: boolean;
}

export type ConsentKind = "text" | "voice" | "case";

export interface VoiceGate {
  allowed: boolean;
  reasons: string[];
}

export interface ConsentRow {
  id: string;
  status: string;
  kind?: ConsentKind;
  notice_version?: string | null;
  notice_version_id?: string | null;
  recorded_by: string;
  recorded_at: string;
  note: string | null;
  proxy_signed?: number;
  guardian_name?: string | null;
  guardian_relation?: string | null;
  guardian_signed_at?: string | null;
  ethics_review_id?: string | null;
}

export interface ConsentView {
  person_id: string;
  kind?: ConsentKind;
  current: ConsentRow | { status: string };
  history: ConsentRow[];
  kinds?: Record<ConsentKind, string>;
  voice_gate?: VoiceGate;
}

export interface EthicsReview {
  id: string;
  scope: string;
  organization: string;
  conclusion: "approved" | "rejected" | "pending";
  doc_no: string | null;
  reviewed_at: string | null;
  simulated: number;
  note: string | null;
  recorded_by: string;
  recorded_at: string;
}

export interface CaseExport {
  items: Array<{ expression: string; category: string }>;
  note: string;
}

export interface QaMeta {
  llm_available: boolean;
  llm_status: string;
  net_enabled: boolean;
  embed_available: boolean;
  simulated_allowed?: boolean;
  whitelist: string[];
  disclaimer: string;
}

export interface QaAnswer {
  answered: boolean;
  mode: "kb_offline" | "kb_online" | "net_offline" | "net_online" | "doc_offline" | "doc_online"
    | "model_fallback" | "refused";
  domain: "sensitive" | "general";
  answer: string;
  sources: Array<{ id: string; title: string; url?: string }>;
  disclaimer: boolean;
  net_mark: boolean;
  net_urls: string[];
  professional_note: string | null;
  refused_reason: string | null;
  /** 带了 person_id 时后端附上的这位老人的历史做法（本地拼装，未上云）。 */
  personal?: {
    name: string;
    tips: Array<{ content: string; conditions: string | null; exclusions: string | null }>;
    cases: Array<{ expression: string; action: string; outcome: string | null }>;
  } | null;
}

export interface KbDocument {
  id: string;
  title: string;
  filename: string;
  format: string;
  source_type: string;
  license_note: string;
  simulated: number;
  status: "draft" | "confirmed" | "retired" | "rejected";
  chunk_n: number;
  uploaded_by: string;
  uploaded_at: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  category: string;
  review_note: string;
}

export interface ConsentOverviewRow {
  person_id: string;
  name: string;
  preferred_name: string | null;
  bed_no: string | null;
  kinds: Record<ConsentKind, string>;
  notice_version: string | null;
  proxy_signed: number;
  voice_allowed: boolean;
}

export interface UsageStats {
  window_days: number;
  generated_at: string;
  note: string;
  min_rate_n: number;
  definitions: Record<string, string>;
  days_with_data: number;
  totals: {
    confidence_missing: number;
    sessions: number; structured_records: number; feedback: number; feedback_rate: number | null;
    intent_corrections: number; correction_rate: number | null; action_evals: number;
    satisfied_rate: number | null; low_confidence: number; low_confidence_rate: number | null;
    safety_hold: number; cold_start: number; cold_start_rate: number | null;
    ranked: number; ranked_hit: number; ranked_hit_rate: number | null;
    cases_created: number; cases_confirmed_of_created: number; confirm_conversion: number | null;
  };
  by_day: Array<{ day: string; sessions: number; feedback: number; low_confidence: number; safety_hold: number }>;
  by_category: Array<{ category_id: string; label: string; sessions: number; corrections: number }>;
  by_person: Array<{ person_id: string; name: string; sessions: number; feedback_sessions: number; feedback_rate: number | null }>;
  library: { confirmed: number; draft: number; retired: number; zero_weight_confirmed: number };
  week_target: { target_n: number; sessions_in_window: number; met: boolean | null };
}

export interface Notice {
  id: string;
  version: string;
  text: string;
  recipient: string;
  created_by: string;
  created_at: string;
}

export interface ModelCall {
  id: string;
  session_id: string | null;
  person_id: string;
  consent_id: string | null;
  origin: string | null;
  model: string | null;
  status: string;
  latency_ms: number | null;
  created_at: string;
}

export interface FeedbackRow {
  id: string;
  session_id: string | null;
  person_id: string;
  attempted_action: string;
  observed_text: string;
  label: string;
  confirmed_by: string;
  confirmed_at: string;
}

export interface VoiceStatus {
  available: boolean;
  engine?: string;
  model?: string;
  vad?: string;
  tts_available?: boolean;
  tts_engine?: string;
  tts_model?: string;
  tts_reason?: string;
  reason?: string;
  fallback_note?: string;
  note: string;
}

export interface FamilyVoice {
  id: string;
  person_id: string;
  relation_label: string;
  speaker_name: string;
  ref_text: string;
  consent_status: "given" | "withdrawn";
  consented_by: string;
  consented_at: string;
  note: string;
  has_audio: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface VoiceTranscript {
  ok: boolean;
  text?: string;
  provider?: string;
  latency_ms?: number;
  error?: string;
  note?: string;
  confidence?: number;
  low_confidence?: boolean;
  speech_ratio?: number;
  confidence_available?: boolean;
  segments?: Array<{ start_ms: number; end_ms: number; text: string; avg_logprob: number; no_speech_prob: number }>;
  /** 护理词表纠错命中（from→to）；空则说明识别原文未改动。 */
  corrections?: Array<{ from: string; to: string }>;
  /** 命中的护理高频词，用于观察热词覆盖。 */
  hotwords?: string[];
  /** 是否可用大模型方言顺句兜底。 */
  llm_available?: boolean;
  /** 大模型方言谐音顺句建议（绝不自动覆盖 text，须人工点击采用）。 */
  llm_suggestion?: string;
  llm_reason?: string;
  llm_model?: string;
  llm_latency_ms?: number;
}

export interface VoicePolishResult {
  ok: boolean;
  available: boolean;
  suggested?: string;
  changed?: boolean;
  reason?: string;
  model?: string;
  latency_ms?: number;
  error?: string;
}

export interface ChatBasis {
  type: string;
  text: string;
}

/** /api/chat/ask 的回答：reply 是同事口吻的结论，actions 是今天能做的动作，basis 是这次真实用到的材料。 */
export interface ChatAnswer {
  reply: string;
  actions: string[];
  question: string;
  risk: "L1" | "L2";
  basis: ChatBasis[];
  source: string;
  elapsed_ms: number;
  kb_hit: number;
  case_hit: number;
}

export interface VoiceMeta {
  confidence: number | null;
  low_confidence: boolean;
  confidence_available?: boolean;
  /** 护理词表纠错命中（from→to，to 为空表示删掉幻觉字）。 */
  corrections?: Array<{ from: string; to: string }>;
  hotwords?: string[];
}

export interface IntentCategory {
  category_id: string;
  label: string;
  description: string;
}

export interface CaseRow {
  case_id: string;
  person_id: string;
  expression: string;
  intent_category: string;
  category_label: string;
  intent_detail: string;
  action: string;
  outcome: string;
  weight_real: number;
  status: "draft" | "confirmed" | "retired";
  source_interaction_id: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface IntentCandidate extends IntentCategory {
  score: number;
  cases: CaseRow[];
}

export interface CaseAction {
  case_id: string;
  action: string;
  intent_category: string;
  expression: string;
  outcome: string;
  weight_real: number;
}

export interface IntentMatch {
  state: "cold_start" | "ranked" | "low_confidence" | "safety_hold";
  escalate: boolean;
  message: string;
  confidence: number | null;
  low_confidence: boolean;
  intent_candidates: IntentCandidate[];
  action_candidates: { tips: MatchCandidate[]; case_actions: CaseAction[] };
  unavailable: MatchCandidate[];
  questions: string[];
}

export interface IntentSuggestion {
  kind: "tip" | "case";
  tip_id?: string;
  case_id?: string;
  text: string;
  basis: string;
  conditions: string;
  exclusions: string;
  stop_when: string;
  outcome?: string;
  weight_real?: number;
  confirmed_by?: string | null;
}

export interface IntentSession {
  session_id: string;
  person_id: string;
  transcript: string;
  confidence: number | null;
  low_confidence: boolean;
  category_id: string;
  intent_detail: string;
  state: "cold_start" | "ranked" | "low_confidence" | "suggested" | "safety_hold";
  escalate: boolean;
  message: string;
  suggestions: IntentSuggestion[];
  used_sources: Array<{ kind: string; tip_id?: string; case_id?: string; reviewed_by: string | null }>;
}

export interface CaseFeedbackResult {
  feedback_id: string;
  kind: "intent_correction" | "action_eval";
  event_id: string;
  status: string;
  case_id: string | null;
  draft_case_id: string | null;
  weight_changes: Array<{ case_id: string; before: number; after: number }>;
  draft_case?: CaseRow;
  confirmed_case?: CaseRow;
}

export interface EventItem {
  id: string;
  person_id: string;
  ts: string;
  kind: string;
  action: string;
  disposition: string | null;
  followup: string | null;
  status: string;
  corrects_id: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
  intent_id: string | null;
  case_id: string | null;
  confidence: number | null;
  category: string;
  alert: number;
  alert_words: string[];
  followup_due: string | null;
  followup_escalated: number;
}

export interface DraftCard {
  draft_id: string;
  person_id: string;
  kind: string;
  category: string;
  action: string;
  raw_text: string;
  source: string;
  confidence?: number | null;
  readback: { needed: boolean; verbs: string[]; question: string };
  risk: string[];
}

export interface TakeoverView {
  person: Person;
  verified_tips: Array<Tip & { stop_when: string }>;
  top_cases: CaseRow[];
  events: EventItem[];
  open_followups: HandoverView["open_followups"];
  closed_followups: HandoverView["closed_followups"];
  policy: string;
}

export interface PracticeLog {
  items: Array<{
    session_id: string; person_id: string; person_name: string; observation: string;
    state: string; created_at: string;
    feedbacks: Array<{ label: string; observed_text: string; confirmed_at: string }>;
  }>;
  note: string;
}

export interface HandoverView {
  person_id: string;
  events: EventItem[];
  open_followups: Array<{ event_id: string; action: string; followup: string; ts: string; confirmed_by: string; claimed_by: string | null; claimed_at: string | null; alert: number; alert_words: string[]; followup_due: string | null; followup_escalated: number }>;
  closed_followups: Array<{ event_id: string; followup: string; closed_at: string; closed_by: string; note: string | null }>;
  policy: string;
}

export async function apiHealth() {
  // 服务端渲染时不能 fetch 相对路径：回退到本机 API（浏览器端仍走同源 /api 反代）。
  const base = BASE || (typeof window === "undefined" ? (process.env.API_PROXY_TARGET || "http://127.0.0.1:8000") : "");
  try {
    const res = await fetch(base + "/health", { cache: "no-store" });
    if (!res.ok) return { ok: false as const, status: res.status };
    return { ok: true as const, ...(await res.json()) };
  } catch {
    return { ok: false as const, status: 0 };
  }
}

export const api = {
  chatAsk: (body: { person_id: string; text: string; context?: string }) =>
    req<ChatAnswer>("/api/chat/ask", "POST", body),

  login: (username: string, password: string) =>
    req<{ account: Account; jwt_alg?: string; jwt_ttl_sec?: number }>("/api/auth/login", "POST", { username, password }),
  register: (body: { username: string; display_name: string; password: string }) =>
    req<{ ok: boolean; account: { username: string; display_name: string; role: string }; next: string }>(
      "/api/auth/register", "POST", body),
  lockStatus: (username: string) =>
    req<{ locked: boolean; retry_after_sec: number; failures_left: number; max_failures: number }>(
      `/api/auth/lock-status?username=${encodeURIComponent(username)}`, "GET"),
  logout: () => req<{ ok: boolean }>("/api/auth/logout", "POST"),
  me: () => req<{ account: Account }>("/api/auth/me", "GET"),
  changePassword: (current_password: string, new_password: string) =>
    req<{ ok: boolean }>("/api/auth/password", "POST", { current_password, new_password }),
  persons: () => req<{ persons: Person[] }>("/api/persons", "GET"),
  createPerson: (body: { name: string; preferred_name?: string; bed_no?: string; note?: string } & PersonProfile) =>
    req<{ person: Person }>("/api/persons", "POST", body),
  patchPerson: (id: string, body: { name?: string; preferred_name?: string | null; bed_no?: string | null; note?: string | null } & PersonProfile) =>
    req<{ person: Person }>("/api/persons/" + id, "PATCH", body),
  contacts: (personId: string) =>
    req<{ contacts: PersonContact[] }>(`/api/persons/${personId}/contacts`, "GET"),
  createContact: (personId: string, body: { name: string; relation?: string; phone?: string; is_primary?: boolean; note?: string }) =>
    req<{ contacts: PersonContact[] }>(`/api/persons/${personId}/contacts`, "POST", body),
  removeContact: (personId: string, contactId: string) =>
    req<{ contacts: PersonContact[] }>(`/api/persons/${personId}/contacts/${contactId}`, "DELETE"),
  accounts: () => req<{ accounts: Account[] }>("/api/admin/accounts", "GET"),
  createAccount: (body: { username: string; display_name: string; role: string; password: string }) =>
    req<{ account: Account }>("/api/admin/accounts", "POST", body),
  disableAccount: (id: string) => req<{ ok: boolean }>(`/api/admin/accounts/${id}/disable`, "POST"),
  enableAccount: (id: string) => req<{ ok: boolean }>(`/api/admin/accounts/${id}/enable`, "POST"),
  resetPassword: (id: string, new_password: string) =>
    req<{ ok: boolean }>(`/api/admin/accounts/${id}/reset-password`, "POST", { new_password }),
  audit: (params: { page?: number; page_size?: number; q?: string; action?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    if (params.q) qs.set("q", params.q);
    if (params.action) qs.set("action", params.action);
    const tail = qs.toString();
    return req<AuditPage>(`/api/admin/audit${tail ? "?" + tail : ""}`, "GET");
  },
  tips: (personId: string) => req<{ person_id: string; items: Tip[]; note: string }>(`/api/persons/${personId}/tips`, "GET"),
  createTip: (body: { person_id: string; content: string; source: string; conditions?: string; exclusions?: string; source_feedback_id?: string }) =>
    req<{ tip: Tip }>("/api/tips", "POST", body),
  reviewTip: (tipId: string, body: { status: "confirmed" | "paused"; reviewed: boolean; source_updated_at: string; conditions: string; exclusions: string; restore?: boolean; note?: string }) =>
    req<{ tip_id: string; status: string; version_id: string }>(`/api/tips/${tipId}/review`, "POST", body),
  tipsPending: () => req<{ items: Array<Tip & { person_name: string }>; count: number }>("/api/admin/tips-pending", "GET"),
  tipVersions: (tipId: string) => req<{ tip_id: string; versions: TipVersion[] }>(`/api/tips/${tipId}/versions`, "GET"),
  match: (body: { person_id: string; observation: string; guess?: string; context?: string }) =>
    req<MatchResult>("/api/assist/match", "POST", body),
  assistSession: (body: { person_id: string; observation: string; guess?: string; context?: string; selected_tip_ids: string[]; use_model?: boolean; idempotency_key: string }) =>
    req<AssistSession>("/api/assist/sessions", "POST", body),
  assistFeedback: (body: { person_id: string; session_id?: string; attempted_action: string; observed_text: string; label: string; confirmed: boolean; idempotency_key: string }) =>
    req<{ feedback_id: string; status: string; experience_updated: boolean }>("/api/assist/feedback", "POST", body),
  feedbacks: (personId: string) => req<{ person_id: string; feedbacks: FeedbackRow[]; note: string }>(`/api/assist/persons/${personId}/feedbacks`, "GET"),
  events: (personId: string) => req<{ person_id: string; date: string; events: EventItem[]; drafts: Array<DraftCard & { draft_id: string }> }>(`/api/persons/${personId}/events`, "GET"),
  eventDraft: (body: { person_id: string; action: string; kind?: string; category?: string; source?: string; asr_text?: string; confidence?: number | null; followup_due?: string; followup_escalated?: boolean }) =>
    req<{ draft_id: string; card: DraftCard }>("/api/events/draft", "POST", body),
  eventConfirm: (body: { draft_id: string; readback_ok?: boolean; edits?: { action?: string }; followup?: string }) =>
    req<{ event_id: string; action: string; confirmed_by: string; confirmed_at: string; risk: string[] }>("/api/events/confirm", "POST", body),
  eventRevise: (eventId: string, body: { action: string; kind?: string; category?: string; followup?: string }) =>
    req<{ old_event_id: string; event_id: string; before: string; after: string; corrected_by: string }>(`/api/events/${eventId}/revise`, "POST", body),
  consentOverview: () => req<{ overview: ConsentOverviewRow[]; note: string }>("/api/admin/consent-overview", "GET"),
  handover: (personId: string) => req<HandoverView>(`/api/persons/${personId}/handover`, "GET"),
  followupClose: (eventId: string, note?: string) =>
    req<{ followup_id: string; closed_by: string; closed_at: string; followup: string }>(`/api/followups/${eventId}/close`, "POST", { note }),
  handoverClaim: (eventId: string) =>
    req<{ claim_id: string; claimed_by: string; claimed_at: string }>("/api/handover/claim", "POST", { event_id: eventId }),
  modelStatus: () => req<ModelStatus>("/api/assist/model-status", "GET"),
  consent: (personId: string, kind: ConsentKind = "text") =>
    req<ConsentView>(`/api/persons/${personId}/consent?kind=${kind}`, "GET"),
  setConsent: (personId: string, body: {
    status: "given" | "withdrawn"; kind?: ConsentKind; notice_version_id?: string; note?: string;
    proxy_signed?: boolean; guardian_name?: string; guardian_relation?: string;
    guardian_signed_at?: string; ethics_review_id?: string;
  }) => req<{ consent_id: string; status: string; kind: ConsentKind }>(`/api/persons/${personId}/consent`, "POST", body),
  ethicsReviews: () => req<{ reviews: EthicsReview[] }>("/api/admin/ethics-reviews", "GET"),
  createEthics: (body: {
    scope: string; organization: string; conclusion: "approved" | "rejected" | "pending";
    doc_no?: string; reviewed_at?: string; simulated?: boolean; note?: string;
  }) => req<{ review_id: string; conclusion: string; simulated: boolean }>("/api/admin/ethics-reviews", "POST", body),
  caseExport: (personId: string) => req<CaseExport>(`/api/persons/${personId}/cases/export`, "GET"),
  notices: () => req<{ notices: Notice[]; recipient: string }>("/api/notices", "GET"),
  createNotice: (body: { version: string; text: string }) =>
    req<{ notice_id: string; version: string }>("/api/notices", "POST", body),
  usageStats: (days = 7) => req<UsageStats>(`/api/admin/usage-stats?days=${days}`, "GET"),
  traces: (page = 1, pageSize = 15, mode?: string) =>
    req<TracesPage>(`/api/admin/traces?page=${page}&page_size=${pageSize}${mode ? `&mode=${mode}` : ""}`, "GET"),
  modelSwitch: (enabled: boolean) => req<{ enabled: boolean }>("/api/admin/model-switch", "POST", { enabled }),
  modelCalls: () => req<{ calls: ModelCall[] }>("/api/admin/model-calls", "GET"),
  takeover: (personId: string) => req<TakeoverView>(`/api/persons/${personId}/takeover`, "GET"),
  voiceStatus: () => req<VoiceStatus>("/api/voice/status", "GET"),
  voiceTranscribe: async (blob: Blob): Promise<VoiceTranscript> => {
    const fd = new FormData();
    fd.append("audio", blob, "recording.wav");
    const res = await fetch(BASE + "/api/voice/transcribe", {
      method: "POST", credentials: "include", cache: "no-store", body: fd,
    });
    const data = (await res.json().catch(() => ({}))) as VoiceTranscript & { error?: string };
    if (!res.ok) throw new ApiError(data.error ?? "识别请求失败 " + res.status, res.status);
    return data;
  },
  elderGate: (personId: string) =>
    req<VoiceGate & { person_id: string }>(`/api/voice/elder-gate?person_id=${personId}`, "GET"),
  elderTranscribe: async (personId: string, blob: Blob): Promise<VoiceTranscript> => {
    const fd = new FormData();
    fd.append("person_id", personId);
    fd.append("audio", blob, "recording.wav");
    const res = await fetch(BASE + "/api/voice/elder-transcribe", {
      method: "POST", credentials: "include", cache: "no-store", body: fd,
    });
    const data = (await res.json().catch(() => ({}))) as VoiceTranscript & { error?: string };
    if (!res.ok) throw new ApiError(data.error ?? "识别请求失败 " + res.status, res.status);
    return data;
  },
  voicePolish: (text: string, hotwords?: string[]) =>
    req<VoicePolishResult>("/api/voice/polish", "POST", { text, hotwords }),
  familyVoices: (personId: string) =>
    req<{ person_id: string; voices: FamilyVoice[] }>(`/api/voice/family/${personId}`, "GET"),
  uploadFamilyVoice: async (personId: string, fd: FormData): Promise<{ ok: boolean; voice: FamilyVoice }> => {
    const res = await fetch(BASE + `/api/voice/family/${personId}`, {
      method: "POST", credentials: "include", cache: "no-store", body: fd,
    });
    const data = (await res.json().catch(() => ({}))) as { ok?: boolean; voice?: FamilyVoice; error?: string };
    if (!res.ok || !data.voice) throw new ApiError(data.error ?? "登记亲情音色失败 " + res.status, res.status);
    return { ok: true, voice: data.voice };
  },
  withdrawFamilyVoice: (personId: string, voiceId: string) =>
    req<{ ok: boolean; voice_id: string; consent_status: "withdrawn" }>(
      `/api/voice/family/${personId}/${voiceId}/withdraw`,
      "POST",
    ),
  voiceSpeak: async (body: { person_id: string; text: string; voice_id?: string }): Promise<{ blob: Blob; label: string }> => {
    const res = await fetch(BASE + "/api/voice/speak", {
      method: "POST",
      credentials: "include",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const data = (await res.json().catch(() => ({}))) as { error?: string };
      throw new ApiError(data.error ?? "亲情音色播报失败 " + res.status, res.status);
    }
    const rawLabel = res.headers.get("X-Family-Voice-Label") ?? "";
    let label = "";
    try {
      label = rawLabel ? decodeURIComponent(rawLabel) : "";
    } catch {
      label = rawLabel;
    }
    return { blob: await res.blob(), label };
  },
  qaMeta: () => req<QaMeta>("/api/qa/meta", "GET"),
  qaAsk: (question: string, history?: Array<{ question: string; answer: string }>, personId?: string | null,
          reference?: string | null) =>
    req<QaAnswer>("/api/qa/ask", "POST", {
      question, history: history ?? [], person_id: personId ?? null, reference: reference ?? null,
    }),
  /** 护理员临时上传：服务端解析 PDF/Word/Markdown 成文字，只给这一问当参考，不落库。 */
  qaDoc: async (file: File): Promise<{ name: string; format: string; chunks: number; chars: number; text: string }> => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(BASE + "/api/qa/doc", { method: "POST", credentials: "include", cache: "no-store", body: fd });
    const data = (await res.json().catch(() => ({}))) as
      { name: string; format: string; chunks: number; chars: number; text: string; error?: string };
    if (!res.ok) throw new ApiError(data.error ?? "解析失败 " + res.status, res.status);
    return data;
  },
  kbDocument: (docId: string) =>
    req<{ document: KbDocument; chunks: Array<{ id: string; title: string; content: string; domain: string }> }>(
      `/api/admin/kb/documents/${docId}`, "GET"),
  kbMeta: (docId: string, body: { title?: string; category?: string }) =>
    req<{ document_id: string; title: string; category: string }>(
      `/api/admin/kb/documents/${docId}/meta`, "POST", body),
  kbDocuments: (scope?: "nursing" | "system") =>
    req<{ documents: KbDocument[] }>(`/api/admin/kb/documents${scope ? "?scope=" + scope : ""}`, "GET"),
  kbPersonal: (personId: string) => req<KbPersonal>(`/api/admin/kb/personal/${personId}`, "GET"),
  kbReview: (docId: string, body: { status: "confirmed" | "retired" | "rejected"; reviewed?: boolean; review_note?: string }) =>
    req<{ document_id: string; status: string }>(`/api/admin/kb/documents/${docId}/review`, "POST", body),
  kbUpload: async (fd: FormData): Promise<{ document_id: string; format: string; chunks: number; status: string }> => {
    const res = await fetch(BASE + "/api/admin/kb/documents", {
      method: "POST", credentials: "include", cache: "no-store", body: fd,
    });
    const data = (await res.json().catch(() => ({}))) as { document_id: string; format: string; chunks: number; status: string; error?: string };
    if (!res.ok) throw new ApiError(data.error ?? "上传失败 " + res.status, res.status);
    return data;
  },
  intentCategories: () => req<{ categories: IntentCategory[] }>("/api/intent/categories", "GET"),
  intentCases: (personId: string) => req<{ person_id: string; items: CaseRow[]; note: string }>(`/api/intent/persons/${personId}/cases`, "GET"),
  intentMatch: (body: { person_id: string; transcript: string; confidence?: number | null; low_confidence?: boolean; context?: string }) =>
    req<IntentMatch>("/api/intent/match", "POST", body),
  intentSession: (body: { person_id: string; transcript: string; confidence?: number | null; low_confidence?: boolean; context?: string; category_id: string; intent_detail?: string; selected_tip_ids: string[]; selected_case_ids: string[]; idempotency_key: string }) =>
    req<IntentSession>("/api/intent/sessions", "POST", body),
  intentFeedback: (body: { person_id: string; session_id: string; kind: "intent_correction" | "action_eval"; guessed_category?: string; actual_category?: string; intent_detail?: string; action?: string; satisfied?: boolean; observed_text: string; case_id?: string; readback_ok?: boolean; confirmed: boolean; idempotency_key: string }) =>
    req<CaseFeedbackResult>("/api/intent/feedback", "POST", body),
  intentConfirmCase: (caseId: string, body: { confirmed: boolean; source_updated_at: string; expression?: string; intent_detail?: string; action?: string; outcome?: string; retire?: boolean; note?: string }) =>
    req<{ case_id: string; status: string; case?: CaseRow }>(`/api/intent/cases/${caseId}/confirm`, "POST", body),
};

/** 练习沙箱面：与主闭环同契约、隔离库；模型层在服务端硬关。 */
export const sandboxApi = {
  persons: () => req<{ persons: Person[]; notice: string }>("/api/sandbox/persons", "GET"),
  tips: (personId: string) => req<{ person_id: string; items: Tip[]; note: string }>(`/api/sandbox/persons/${personId}/tips`, "GET"),
  feedbacks: (personId: string) => req<{ person_id: string; feedbacks: FeedbackRow[]; note: string }>(`/api/sandbox/assist/persons/${personId}/feedbacks`, "GET"),
  match: (body: { person_id: string; observation: string; guess?: string; context?: string }) =>
    req<MatchResult>("/api/sandbox/assist/match", "POST", body),
  assistSession: (body: { person_id: string; observation: string; guess?: string; context?: string; selected_tip_ids: string[]; use_model?: boolean; idempotency_key: string }) =>
    req<AssistSession>("/api/sandbox/assist/sessions", "POST", body),
  assistFeedback: (body: { person_id: string; session_id?: string; attempted_action: string; observed_text: string; label: string; confirmed: boolean; idempotency_key: string }) =>
    req<{ feedback_id: string; status: string; experience_updated: boolean }>("/api/sandbox/assist/feedback", "POST", body),
  events: (personId: string) => req<{ person_id: string; date: string; events: EventItem[]; drafts: Array<DraftCard & { draft_id: string }> }>(`/api/sandbox/persons/${personId}/events`, "GET"),
  handover: (personId: string) => req<HandoverView>(`/api/sandbox/persons/${personId}/handover`, "GET"),
  eventDraft: (body: { person_id: string; action: string; kind?: string; category?: string; source?: string; asr_text?: string }) =>
    req<{ draft_id: string; card: DraftCard }>("/api/sandbox/events/draft", "POST", body),
  eventConfirm: (body: { draft_id: string; readback_ok?: boolean; edits?: { action?: string }; followup?: string }) =>
    req<{ event_id: string; action: string; confirmed_by: string; confirmed_at: string; risk: string[] }>("/api/sandbox/events/confirm", "POST", body),
  eventRevise: (eventId: string, body: { action: string; kind?: string; category?: string; followup?: string }) =>
    req<{ old_event_id: string; event_id: string; before: string; after: string; corrected_by: string }>(`/api/sandbox/events/${eventId}/revise`, "POST", body),
  handoverClaim: (eventId: string) =>
    req<{ claim_id: string; claimed_by: string; claimed_at: string }>("/api/sandbox/handover/claim", "POST", { event_id: eventId }),
  followupClose: (eventId: string, note?: string) =>
    req<{ followup_id: string; closed_by: string; closed_at: string; followup: string }>(`/api/sandbox/followups/${eventId}/close`, "POST", { note }),
  takeover: (personId: string) => req<TakeoverView>(`/api/sandbox/persons/${personId}/takeover`, "GET"),
  practiceLog: () => req<PracticeLog>("/api/sandbox/practice-log", "GET"),
  intentCategories: () => req<{ categories: IntentCategory[] }>("/api/sandbox/intent/categories", "GET"),
  intentCases: (personId: string) => req<{ person_id: string; items: CaseRow[]; note: string }>(`/api/sandbox/intent/persons/${personId}/cases`, "GET"),
  intentMatch: (body: { person_id: string; transcript: string; confidence?: number | null; low_confidence?: boolean; context?: string }) =>
    req<IntentMatch>("/api/sandbox/intent/match", "POST", body),
  intentSession: (body: { person_id: string; transcript: string; confidence?: number | null; low_confidence?: boolean; context?: string; category_id: string; intent_detail?: string; selected_tip_ids: string[]; selected_case_ids: string[]; idempotency_key: string }) =>
    req<IntentSession>("/api/sandbox/intent/sessions", "POST", body),
  intentFeedback: (body: { person_id: string; session_id: string; kind: "intent_correction" | "action_eval"; guessed_category?: string; actual_category?: string; intent_detail?: string; action?: string; satisfied?: boolean; observed_text: string; case_id?: string; readback_ok?: boolean; confirmed: boolean; idempotency_key: string }) =>
    req<CaseFeedbackResult>("/api/sandbox/intent/feedback", "POST", body),
  intentConfirmCase: (caseId: string, body: { confirmed: boolean; source_updated_at: string; expression?: string; intent_detail?: string; action?: string; outcome?: string; retire?: boolean; note?: string }) =>
    req<{ case_id: string; status: string; case?: CaseRow }>(`/api/sandbox/intent/cases/${caseId}/confirm`, "POST", body),
};

export function errText(e: unknown): string {
  return e instanceof Error ? e.message : "操作未完成，请重试";
}