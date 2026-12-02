/** 模板实例责任预检接口封装：保留 HTTP 状态，便于处理“回执后响应中断(503)”与业务闸门。 */
import { request } from './client'

export type AnyRecord = Record<string, any>

export interface VersionInfo {
  version_id: string
  template_code: string
  template_name: string
  version: string
  owner: string
  released_at: string
  guidance: GuidanceEntry[]
  clauses: Clause[]
  placeholders: PlaceholderRule[]
  body_template: string
  content_hash: string
  readable: boolean
  correction_note?: string
  content_events?: AnyRecord[]
}

export interface GuidanceEntry {
  key: string
  label: string
  location?: string
  recommended_max?: number
  unit?: string
  nature?: string
  source_text?: string
  required?: boolean
}

export interface Clause {
  clause_id: string
  title: string
  text: string
}

export interface PlaceholderRule {
  key: string
  label: string
  kind: string
  required: boolean
  value_type?: string
  unit?: string
  clause_id?: string
  guidance_key?: string
  gap_patterns?: string[]
}

export interface DraftInfo {
  draft_id: string
  draft_no: string
  title: string
  filled_by: string
  party: string
  amount: string | number
  template_version_id: string
  values: Record<string, string | number>
  submitted_body: string
  body_hash: string
  status: string
  last_receipt_id: string | null
  hold_reason: string | null
  created_at: string
  updated_at: string
}

export interface Finding {
  finding_id: string
  category: string
  category_label: string
  severity: string
  blocker?: boolean
  clause_id?: string
  clause_title?: string
  variable_key?: string
  message: string
  evidence: AnyRecord
  action_hint?: string
}

export interface RiskReport {
  report_id: string
  receipt_id?: string
  generated_at: string
  draft_ref: AnyRecord
  template_ref: {
    template_code: string
    template_name: string
    template_version_id: string
    version: string
    owner: string
    content_hash: string
  }
  submitted_body: { hash: string; text: string }
  guidance_snapshot: GuidanceEntry[]
  cap_checks: AnyRecord[]
  placeholder_analysis: AnyRecord[]
  findings: Finding[]
  issue_summary: Record<string, number>
  missing_key_variables: AnyRecord[]
  verdict: 'PASS' | 'CLAUSE_RISK' | 'MISSING'
  verdict_label: string
  registration_decision: string
  decision_reason: string
}

export interface Receipt {
  receipt_id: string
  report_id: string
  draft_id: string
  template_version_id: string
  template_content_hash: string
  submitted_body_hash: string
  verdict: string
  decision: string
  report: RiskReport
  report_hash: string
  template_snapshot: AnyRecord
  seal: string
  interrupt_simulated: boolean
  issued_at: string
}

export interface EvidenceResult {
  evidence_ok: boolean
  reusable: boolean
  basis: string
  crosscheck: string
  checks: Record<string, boolean>
  reasons: string[]
  summary: string
}

export interface RegisterResult {
  ok: boolean
  replay?: boolean
  gate: string
  message: string
  contract?: AnyRecord | null
  registration?: AnyRecord | null
  evidence?: EvidenceResult | null
  report?: RiskReport
  draft?: DraftInfo
  hold_reason?: string
}

export interface HttpResult<T> {
  status: number
  body: T
}

async function call<T>(path: string, init?: RequestInit): Promise<HttpResult<T>> {
  const response = await request(path, init)
  let body: any = null
  const text = await response.text()
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = text
    }
  }
  return { status: response.status, body: body as T }
}

function postJson(path: string, payload: AnyRecord): Promise<HttpResult<AnyRecord>> {
  return call(path, { method: 'POST', body: JSON.stringify(payload) })
}

export const precheckApi = {
  versions: () => call<{ ok: boolean; items: VersionInfo[]; total: number }>('/api/template-precheck/versions'),
  getVersion: (id: string) =>
    call<{ ok: boolean; item: VersionInfo }>(`/api/template-precheck/versions/${encodeURIComponent(id)}`),
  correctGuidance: (code: string, payload: AnyRecord) =>
    postJson(`/api/template-precheck/template-families/${code}/correct-guidance`, payload),
  setAvailability: (templateVersionId: string, readable: boolean, reason: string, actor = '演练控制') =>
    postJson('/api/template-precheck/content-availability', {
      template_version_id: templateVersionId,
      readable,
      reason,
      actor,
    }),
  listDrafts: () => call<{ ok: boolean; items: DraftInfo[]; total: number }>('/api/template-precheck/drafts'),
  createDraft: (payload: AnyRecord) => postJson('/api/template-precheck/drafts', payload),
  precheck: (draftId: string, interrupt = false, actor = '法务-张') =>
    postJson(`/api/template-precheck/drafts/${encodeURIComponent(draftId)}/precheck`, {
      actor,
      interrupt_after_receipt: interrupt,
    }),
  receiptsForDraft: (draftId: string) =>
    call<{ ok: boolean; items: Receipt[]; total: number }>(
      `/api/template-precheck/drafts/${encodeURIComponent(draftId)}/receipts`,
    ),
  getReceipt: (receiptId: string) =>
    call<{ ok: boolean; item: Receipt }>(`/api/template-precheck/receipts/${encodeURIComponent(receiptId)}`),
  register: (draftId: string, payload: AnyRecord) =>
    postJson(`/api/template-precheck/drafts/${encodeURIComponent(draftId)}/register`, payload) as Promise<
      HttpResult<RegisterResult>
    >,
  registrations: () => call<{ ok: boolean; items: AnyRecord[]; total: number }>('/api/template-precheck/registrations'),
  attempts: (draftId?: string) =>
    call<{ ok: boolean; items: AnyRecord[]; total: number }>(
      `/api/template-precheck/register-attempts${draftId ? `?draft_id=${encodeURIComponent(draftId)}` : ''}`,
    ),
}
