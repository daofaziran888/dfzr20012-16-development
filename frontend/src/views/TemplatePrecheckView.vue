<template>
  <section class="page pc-page" data-testid="template-precheck-page">
    <header class="page-head">
      <div>
        <h2>模板实例责任预检</h2>
        <p class="page-desc">
          区分模板说明栏的<b>推荐上限（填写提示）</b>与条款正文里的<b>实际合同变量</b>；
          区分「尚待填写的关键变量（缺值待补）」与「合同明确约定的空缺（条款风险）」。
          预检报告与密封回执锁定实际模板版本和提交正文，登记合同必须凭报告闸门与可复核证据。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="pc-reload" type="button" :disabled="loading" @click="loadAll">
          {{ loading ? '加载中…' : '刷新全部' }}
        </button>
      </div>
    </header>

    <p v-if="notice" class="pc-notice" :class="`pc-notice-${notice.kind}`" data-testid="pc-notice">
      {{ notice.text }}
    </p>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">模板版本</span><strong class="stat-value">{{ versions.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">实例草稿</span><strong class="stat-value">{{ drafts.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">预检通过</span><strong class="stat-value pc-ok">{{ verdictCounts.PASS }}</strong></article>
      <article class="stat-card"><span class="stat-label">条款风险</span><strong class="stat-value pc-warn">{{ verdictCounts.CLAUSE_RISK }}</strong></article>
      <article class="stat-card"><span class="stat-label">关键值待补</span><strong class="stat-value pc-err">{{ verdictCounts.MISSING }}</strong></article>
      <article class="stat-card"><span class="stat-label">闸门登记合同</span><strong class="stat-value">{{ registrations.length }}</strong></article>
    </div>

    <!-- ============ A. 模板版本与说明栏上限 ============ -->
    <section class="pc-card" data-testid="pc-versions">
      <h3>模板版本（不可变快照 · 说明栏提示 vs 正文变量）</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>模板版本</th><th>负责人/发布</th><th>说明栏推荐上限（提示）</th>
              <th>正文占位变量</th><th>原文状态</th><th>内容哈希</th><th>演练控制</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="v in versions" :key="v.version_id" :data-testid="`pc-version-${v.version}`">
              <td>
                <div class="pc-strong">{{ v.template_name }}</div>
                <div class="pc-mono">{{ v.version_id }}</div>
                <div class="pc-muted">{{ v.correction_note || '—' }}</div>
              </td>
              <td>{{ v.owner }}<br /><span class="pc-muted">{{ v.released_at?.slice(0, 16).replace('T', ' ') }}</span></td>
              <td>
                <span v-for="g in capGuidance(v)" :key="g.key" class="pc-chip pc-chip-hint">
                  {{ g.label }}：推荐 {{ g.recommended_max }}{{ g.unit }}
                </span>
                <span v-if="!capGuidance(v).length" class="pc-muted">无参数上限</span>
              </td>
              <td>
                <span v-for="p in v.placeholders" :key="p.key" class="pc-chip" :class="p.kind === 'gap' ? 'pc-chip-gap' : ''">
                  {{ p.key }}<em v-if="p.required">*</em>
                </span>
              </td>
              <td>
                <span class="pc-badge" :class="v.readable ? 'pc-badge-ok' : 'pc-badge-err'">
                  {{ v.readable ? '原文可读' : '原文不可读' }}
                </span>
              </td>
              <td class="pc-mono pc-hash">{{ shortHash(v.content_hash) }}</td>
              <td class="row-actions">
                <button v-if="v.readable" class="link" type="button"
                  :data-testid="`pc-hide-${v.version}`"
                  @click="toggleReadable(v, false)">标记不可读</button>
                <button v-else class="link" type="button"
                  :data-testid="`pc-restore-${v.version}`"
                  @click="toggleReadable(v, true)">恢复可读</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <form class="pc-inline-form" data-testid="pc-correct-form" @submit.prevent="submitCorrection">
        <strong>负责人更正说明上限：</strong>
        <label>模板族
          <input v-model="corr.code" data-testid="pc-corr-code" />
        </label>
        <label>变量
          <input v-model="corr.key" data-testid="pc-corr-key" />
        </label>
        <label>新推荐上限
          <input v-model.number="corr.max" type="number" min="0" data-testid="pc-corr-max" />
        </label>
        <label>新版本号
          <input v-model="corr.version" data-testid="pc-corr-version" placeholder="v2.0" />
        </label>
        <label class="pc-grow">更正说明
          <input v-model="corr.note" data-testid="pc-corr-note" placeholder="例如：更正赔偿期限推荐上限 30→60" />
        </label>
        <button class="btn primary" type="submit" :disabled="busy.correction">
          {{ busy.correction ? '提交中…' : '更正并发布新版本' }}
        </button>
      </form>
    </section>

    <!-- ============ B. 新建实例草稿 ============ -->
    <section class="pc-card" data-testid="pc-create-draft">
      <h3>基于模板版本创建合同实例草稿（填写正文变量）</h3>
      <form class="pc-form-grid" @submit.prevent="submitDraft">
        <label>草稿编号（留空自动）
          <input v-model="draftForm.draft_id" data-testid="pc-draft-id" placeholder="如 DRF-JIA-25" />
        </label>
        <label>合同/草稿名称*
          <input v-model="draftForm.title" required data-testid="pc-draft-title" />
        </label>
        <label>填写人
          <input v-model="draftForm.filled_by" data-testid="pc-draft-filledby" placeholder="如 甲" />
        </label>
        <label>签约主体
          <input v-model="draftForm.party" data-testid="pc-draft-party" />
        </label>
        <label>合同金额
          <input v-model="draftForm.amount" type="number" data-testid="pc-draft-amount" />
        </label>
        <label>绑定模板版本*（决定引用哪一版条款）
          <select v-model="draftForm.template_version_id" required data-testid="pc-draft-version" @change="syncDraftValues">
            <option value="" disabled>请选择模板版本</option>
            <option v-for="v in versions" :key="v.version_id" :value="v.version_id">
              {{ v.version }} · {{ v.template_name }}（说明上限 {{ capSummary(v) }}；{{ v.readable ? '可读' : '不可读' }}）
            </option>
          </select>
        </label>
        <div v-for="p in createPlaceholders" :key="p.key" class="pc-value-field">
          <label>
            {{ p.label }}
            <span class="pc-muted">[{{ p.key }}{{ p.unit ? ' / ' + p.unit : '' }}]{{ p.required ? ' *关键' : '' }}</span>
          </label>
          <input v-model="draftForm.values[p.key]" :data-testid="`pc-value-${p.key}`"
            :placeholder="p.value_type === 'number' ? `填写数字（${p.unit || ''}）` : '填写正文内容；若明确约定空缺可写“另行约定…”'" />
        </div>
        <div class="pc-form-actions">
          <button class="btn primary" type="submit" :disabled="busy.createDraft">
            {{ busy.createDraft ? '创建中…' : '创建草稿并生成提交正文' }}
          </button>
        </div>
      </form>
    </section>

    <!-- ============ C. 草稿列表 + 预检/登记 ============ -->
    <section class="pc-card" data-testid="pc-drafts">
      <h3>原草稿、预检回执与登记办理</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>草稿</th><th>填写人</th><th>绑定版本</th><th>状态/结论</th>
              <th>正文哈希</th><th>待核/受阻原因</th><th>办理动作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in drafts" :key="d.draft_id" :data-testid="`pc-draft-row-${d.draft_id}`">
              <td>
                <div class="pc-strong">{{ d.title }}</div>
                <div class="pc-mono">{{ d.draft_id }} · {{ d.party || '—' }}</div>
              </td>
              <td>{{ d.filled_by || '—' }}</td>
              <td class="pc-mono">{{ d.template_version_id }}</td>
              <td>
                <span class="pc-badge" :class="verdictBadgeClass(latestVerdict(d.draft_id))">
                  {{ d.status }}<template v-if="latestVerdict(d.draft_id)"> / {{ verdictLabel(latestVerdict(d.draft_id)) }}</template>
                </span>
              </td>
              <td class="pc-mono pc-hash">{{ shortHash(d.body_hash) }}</td>
              <td class="pc-hold">{{ d.hold_reason || '—' }}</td>
              <td class="row-actions pc-action-col">
                <button class="link" type="button" :data-testid="`pc-precheck-${d.draft_id}`"
                  :disabled="busy[`pre-${d.draft_id}`]" @click="runPrecheck(d, false)">责任预检</button>
                <button class="link" type="button" :data-testid="`pc-interrupt-${d.draft_id}`"
                  :disabled="busy[`pre-${d.draft_id}`]" @click="runPrecheck(d, true)">预检+截断回执</button>
                <button class="link" type="button" :data-testid="`pc-recover-${d.draft_id}`"
                  @click="recoverReceipts(d)">找回回执</button>
                <button class="link" type="button" :data-testid="`pc-register-${d.draft_id}`"
                  @click="openRegister(d)">提交登记</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ============ D. 报告/回执详情 ============ -->
    <section v-if="activeReceipt" class="pc-card" data-testid="pc-report">
      <div class="pc-report-head">
        <h3>模板实例风险报告 <span class="pc-mono">{{ activeReceipt.report.report_id }}</span></h3>
        <span class="pc-badge" :class="verdictBadgeClass(activeReceipt.verdict)">
          {{ activeReceipt.report.verdict_label }}（{{ activeReceipt.verdict }}）
        </span>
      </div>
      <p class="pc-reason">{{ activeReceipt.report.decision_reason }}</p>
      <div class="pc-meta-grid">
        <div><span>回执号</span><code>{{ activeReceipt.receipt_id }}</code></div>
        <div><span>登记决策</span><code>{{ activeReceipt.decision }}</code></div>
        <div><span>模板版本</span><code>{{ activeReceipt.report.template_ref.template_version_id }}</code></div>
        <div><span>模板哈希</span><code>{{ shortHash(activeReceipt.template_content_hash) }}</code></div>
        <div><span>正文哈希</span><code>{{ shortHash(activeReceipt.submitted_body_hash) }}</code></div>
        <div><span>回执印章</span><code>{{ activeReceipt.seal.slice(0, 34) }}…</code></div>
      </div>

      <h4>期限上限核对（说明栏仅为填写提示）</h4>
      <table class="data-table pc-inner-table">
        <thead><tr><th>变量</th><th>正文实际值</th><th>说明栏推荐上限</th><th>单位</th><th>结论</th><th>说明栏原文来源</th></tr></thead>
        <tbody>
          <tr v-for="c in activeReceipt.report.cap_checks" :key="c.key">
            <td>{{ c.label }}（{{ c.key }}）</td>
            <td class="pc-strong">{{ c.actual ?? '—' }}</td>
            <td>{{ c.guidance_recommended_max }}</td>
            <td>{{ c.unit }}</td>
            <td><span class="pc-badge" :class="c.result === 'over_cap' ? 'pc-badge-err' : 'pc-badge-ok'">
              {{ c.result === 'over_cap' ? '超出上限·风险' : '在上限内' }}</span></td>
            <td class="pc-source">{{ c.guidance_source_text }}</td>
          </tr>
          <tr v-if="!activeReceipt.report.cap_checks.length"><td colspan="6" class="empty-state">无参数上限类变量</td></tr>
        </tbody>
      </table>

      <h4>风险与待补条目（{{ activeReceipt.report.findings.length }}）</h4>
      <div v-for="f in activeReceipt.report.findings" :key="f.finding_id" class="pc-finding"
        :class="f.category === 'missing_value' ? 'pc-finding-missing' : 'pc-finding-risk'">
        <div class="pc-finding-head">
          <span class="pc-badge" :class="f.category === 'missing_value' ? 'pc-badge-err' : 'pc-badge-warn'">{{ f.category_label }}</span>
          <span class="pc-muted">{{ f.severity }} · {{ f.clause_title }} · 变量 {{ f.variable_key }}</span>
        </div>
        <p>{{ f.message }}</p>
        <div class="pc-evidence">
          <div v-if="f.evidence.body_excerpt"><b>提交正文原句：</b>{{ f.evidence.body_excerpt }}</div>
          <div v-if="f.evidence.guidance_excerpt"><b>说明栏原文（提示）：</b>{{ f.evidence.guidance_excerpt }}</div>
          <div><b>来源模板版本：</b><code>{{ f.evidence.source_template_version_id }}</code>
            <code class="pc-hash">{{ shortHash(f.evidence.source_content_hash) }}</code></div>
          <div v-if="f.action_hint" class="pc-muted">处置建议：{{ f.action_hint }}</div>
        </div>
      </div>
      <p v-if="!activeReceipt.report.findings.length" class="pc-ok-text">未发现缺值或条款风险，预检通过。</p>

      <h4>占位规则分析（待填 vs 明确空缺）</h4>
      <div class="table-scroll">
        <table class="data-table pc-inner-table">
          <thead><tr><th>变量</th><th>规则类型</th><th>是否必填</th><th>提交状态</th><th>提交值/判定</th></tr></thead>
          <tbody>
            <tr v-for="p in activeReceipt.report.placeholder_analysis" :key="p.key">
              <td>{{ p.label }} <span class="pc-mono">({{ p.key }})</span></td>
              <td>{{ p.rule_kind }}</td>
              <td>{{ p.required ? '关键' : '可选' }}</td>
              <td>
                <span class="pc-badge" :class="stateBadgeClass(p.state)">{{ stateLabel(p.state) }}</span>
              </td>
              <td class="pc-source">{{ formatValue(p.submitted_value) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <details class="pc-body-details">
        <summary>查看提交后正文全文（哈希 {{ shortHash(activeReceipt.submitted_body_hash) }}）</summary>
        <pre class="pc-body-text">{{ activeReceipt.report.submitted_body.text }}</pre>
      </details>

      <div v-if="lastRegister" class="pc-register-result" :class="lastRegister.ok ? 'pc-result-ok' : 'pc-result-block'">
        <h4>登记办理结果：{{ lastRegister.gate }}（{{ lastRegister.ok ? '成功' : '未登记' }}）</h4>
        <p>{{ lastRegister.message }}</p>
        <div v-if="lastRegister.evidence" class="pc-evidence">
          <div><b>证据依据：</b>{{ lastRegister.evidence.basis }} ｜ 交叉核对：{{ lastRegister.evidence.crosscheck }}</div>
          <div><b>证据结论：</b>{{ lastRegister.evidence.summary }}</div>
          <div v-for="(ok, name) in lastRegister.evidence.checks" :key="name" class="pc-check-line">
            <span :class="ok ? 'pc-ok-text' : 'pc-err-text'">{{ ok ? '✓' : '✗' }}</span> {{ name }}
          </div>
          <div v-for="r in lastRegister.evidence.reasons" :key="r" class="pc-err-text">待核原因：{{ r }}</div>
        </div>
        <div v-if="lastRegister.contract" class="pc-evidence">
          已登记合同 #{{ lastRegister.contract.id }}：{{ lastRegister.contract['合同名称'] }}
          （状态 {{ lastRegister.contract.status }}，登记编号 {{ lastRegister.contract['登记编号'] || '—' }}）
        </div>
      </div>
    </section>

    <!-- ============ E. 登记审计 ============ -->
    <section class="pc-card" data-testid="pc-audit">
      <h3>合同登记与证据审计（法务回查：条款风险还是缺值/证据问题）</h3>
      <h4>闸门登记记录</h4>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>登记号</th><th>幂等键</th><th>草稿</th><th>回执</th><th>合同</th><th>结果</th><th>证据依据</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="r in registrations" :key="r.registration_id">
              <td class="pc-mono">{{ r.registration_id }}</td>
              <td class="pc-mono">{{ r.idempotency_key }}</td>
              <td class="pc-mono">{{ r.draft_id }}</td>
              <td class="pc-mono">{{ r.receipt_id }}</td>
              <td>#{{ r.contract_id }}</td>
              <td><span class="pc-badge pc-badge-ok">{{ r.outcome }}</span></td>
              <td class="pc-source">{{ r.evidence_basis }}</td>
              <td class="pc-muted">{{ r.created_at?.slice(0, 19).replace('T', ' ') }}</td>
            </tr>
            <tr v-if="!registrations.length"><td colspan="8" class="empty-state">尚无闸门登记记录</td></tr>
          </tbody>
        </table>
      </div>
      <h4>登记尝试轨迹（含被拦截/回放/证据待核）</h4>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>时间</th><th>草稿</th><th>幂等键</th><th>结论</th><th>闸门</th><th>原因</th></tr></thead>
          <tbody>
            <tr v-for="a in attempts" :key="a.attempt_id">
              <td class="pc-muted">{{ a.created_at?.slice(0, 19).replace('T', ' ') }}</td>
              <td class="pc-mono">{{ a.draft_id }}</td>
              <td class="pc-mono">{{ a.idempotency_key || '—' }}</td>
              <td><span class="pc-badge" :class="attemptBadgeClass(a.outcome)">{{ a.outcome }}</span></td>
              <td class="pc-mono">{{ a.gate }}</td>
              <td class="pc-source">{{ a.reason }}</td>
            </tr>
            <tr v-if="!attempts.length"><td colspan="6" class="empty-state">尚无登记尝试</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ============ 登记弹窗 ============ -->
    <div v-if="registerTarget" class="modal-backdrop" data-testid="pc-register-modal" @click.self="registerTarget = null">
      <form class="modal pc-modal" @submit.prevent="confirmRegister">
        <h3>从原草稿提交登记 · {{ registerTarget.draft_id }}</h3>
        <p class="pc-muted">草稿：{{ registerTarget.title }} ｜ 绑定版本 {{ registerTarget.template_version_id }}</p>
        <div v-if="registerReport" class="pc-register-gate">
          最新预检结论：
          <span class="pc-badge" :class="verdictBadgeClass(registerReport.verdict)">{{ registerReport.verdict_label }}</span>
          <div class="pc-reason">{{ registerReport.decision_reason }}</div>
        </div>
        <label class="create-field"><span>幂等提交键（同一提交重发必须复用，保证只登记一份合同）</span>
          <input v-model="regForm.key" required data-testid="pc-reg-key" />
        </label>
        <label class="create-field"><span>登记办理人（法务）</span>
          <input v-model="regForm.registrant" data-testid="pc-reg-registrant" />
        </label>
        <template v-if="registerReport?.verdict === 'CLAUSE_RISK'">
          <label class="pc-check-field">
            <input type="checkbox" v-model="regForm.acceptRisk" data-testid="pc-reg-accept" />
            法务已回查条款风险并确认接受（合同将登记为「待确认」并附风险报告）
          </label>
          <label class="create-field"><span>法务复核人</span>
            <input v-model="regForm.reviewer" data-testid="pc-reg-reviewer" />
          </label>
          <label class="create-field"><span>复核意见</span>
            <input v-model="regForm.note" data-testid="pc-reg-note" />
          </label>
        </template>
        <p v-if="registerReport?.verdict === 'MISSING'" class="pc-err-text">
          该草稿存在未填写关键变量，闸门为 BLOCK_MISSING，任何提交都不会登记；请补全后重新预检。
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="registerTarget = null">取消</button>
          <button class="btn primary" type="submit" :disabled="busy.register" data-testid="pc-reg-confirm">
            {{ busy.register ? '核验登记中…' : '核验证据并提交登记' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  precheckApi,
  type DraftInfo,
  type Receipt,
  type RegisterResult,
  type VersionInfo,
} from '@/api/precheck'

const loading = ref(false)
const busy = ref<Record<string, boolean>>({})
const notice = ref<{ kind: 'ok' | 'err' | 'warn'; text: string } | null>(null)

const versions = ref<VersionInfo[]>([])
const drafts = ref<DraftInfo[]>([])
const receiptsByDraft = ref<Record<string, Receipt[]>>({})
const registrations = ref<AnyRecord[]>([])
const attempts = ref<AnyRecord[]>([])
const activeReceipt = ref<Receipt | null>(null)
const lastRegister = ref<RegisterResult | null>(null)

const corr = ref({ code: 'TPL-LIAB-CAP', key: '赔偿期限', max: 60, version: 'v2.0', note: '负责人更正赔偿期限推荐上限 30→60' })
const draftForm = ref<{
  draft_id: string
  title: string
  filled_by: string
  party: string
  amount: string
  template_version_id: string
  values: Record<string, string>
}>({
  draft_id: '', title: '', filled_by: '甲', party: '', amount: '',
  template_version_id: '', values: {},
})
const registerTarget = ref<DraftInfo | null>(null)
const regForm = ref({ key: '', registrant: '张法务', acceptRisk: false, reviewer: '张法务', note: '' })

type AnyRecord = Record<string, any>

const createVersion = computed<VersionInfo | null>(
  () => versions.value.find((v) => v.version_id === draftForm.value.template_version_id) ?? null,
)
const createPlaceholders = computed(() => createVersion.value?.placeholders ?? [])

const verdictCounts = computed(() => {
  const counts = { PASS: 0, CLAUSE_RISK: 0, MISSING: 0 }
  for (const list of Object.values(receiptsByDraft.value)) {
    const latest = list[list.length - 1]
    if (latest && latest.verdict in counts) counts[latest.verdict as keyof typeof counts] += 1
  }
  return counts
})

const registerReport = computed(() => {
  if (!registerTarget.value) return null
  const list = receiptsByDraft.value[registerTarget.value.draft_id] ?? []
  return list.length ? list[list.length - 1].report : null
})

function setNotice(kind: 'ok' | 'err' | 'warn', text: string) {
  notice.value = { kind, text }
}

function shortHash(h?: string | null): string {
  if (!h) return '—'
  return h.replace('sha256:', '').slice(0, 12)
}

function capGuidance(v: VersionInfo) {
  return v.guidance.filter((g) => typeof g.recommended_max === 'number')
}

function capSummary(v: VersionInfo): string {
  const caps = capGuidance(v).map((g) => `${g.key}≤${g.recommended_max}${g.unit ?? ''}`)
  return caps.join('，') || '无'
}

function latestReceipt(draftId: string): Receipt | null {
  const list = receiptsByDraft.value[draftId] ?? []
  return list.length ? list[list.length - 1] : null
}

function latestVerdict(draftId: string): string {
  return latestReceipt(draftId)?.verdict ?? ''
}

function verdictLabel(v?: string): string {
  return { PASS: '预检通过', CLAUSE_RISK: '条款风险', MISSING: '关键值待补' }[v ?? ''] ?? v ?? ''
}

function verdictBadgeClass(v?: string): string {
  if (v === 'PASS') return 'pc-badge-ok'
  if (v === 'MISSING') return 'pc-badge-err'
  if (v === 'CLAUSE_RISK') return 'pc-badge-warn'
  return 'pc-badge-muted'
}

function stateLabel(state: string): string {
  return {
    unresolved: '未填写·待补',
    explicit_gap: '明确约定空缺·条款风险',
    resolved_numeric: '已填数值',
    resolved_text: '已填文本',
  }[state] ?? state
}

function stateBadgeClass(state: string): string {
  if (state === 'unresolved') return 'pc-badge-err'
  if (state === 'explicit_gap') return 'pc-badge-warn'
  return 'pc-badge-ok'
}

function attemptBadgeClass(outcome: string): string {
  if (outcome === 'registered' || outcome === 'replayed') return 'pc-badge-ok'
  if (outcome === 'evidence_unverifiable') return 'pc-badge-err'
  return 'pc-badge-warn'
}

function formatValue(v: unknown): string {
  if (v === null || v === undefined || v === '') return '（空）'
  return String(v)
}

async function loadReceiptsFor(draftId: string) {
  const res = await precheckApi.receiptsForDraft(draftId)
  if (res.body.ok) receiptsByDraft.value[draftId] = res.body.items
}

async function loadAll() {
  loading.value = true
  notice.value = null
  try {
    const [vRes, dRes, rRes, aRes] = await Promise.all([
      precheckApi.versions(),
      precheckApi.listDrafts(),
      precheckApi.registrations(),
      precheckApi.attempts(),
    ])
    versions.value = vRes.body.items ?? []
    drafts.value = dRes.body.items ?? []
    registrations.value = rRes.body.items ?? []
    attempts.value = aRes.body.items ?? []
    await Promise.all(drafts.value.map((d) => loadReceiptsFor(d.draft_id).catch(() => undefined)))
    if (!draftForm.value.template_version_id && versions.value.length) {
      draftForm.value.template_version_id = versions.value[0].version_id
      syncDraftValues()
    }
  } catch (error) {
    setNotice('err', error instanceof Error ? error.message : '数据加载失败')
  } finally {
    loading.value = false
  }
}

function syncDraftValues() {
  const values: Record<string, string> = {}
  for (const p of createPlaceholders.value) values[p.key] = draftForm.value.values[p.key] ?? ''
  draftForm.value.values = values
}

async function toggleReadable(v: VersionInfo, readable: boolean) {
  busy.value.correction = true
  try {
    const res = await precheckApi.setAvailability(
      v.version_id,
      readable,
      readable ? '界面操作：恢复模板原文可读' : '界面操作：模板原文暂时不可读（故障演练）',
    )
    if (res.body.ok) {
      setNotice('ok', res.body.message)
      await loadAll()
    } else {
      setNotice('err', String(res.body))
    }
  } catch (error) {
    setNotice('err', error instanceof Error ? error.message : '状态切换失败')
  } finally {
    busy.value.correction = false
  }
}

async function submitCorrection() {
  busy.value.correction = true
  try {
    const res = await precheckApi.correctGuidance(corr.value.code, {
      corrections: { [corr.value.key]: { recommended_max: corr.value.max } },
      actor: '陈负责人',
      note: corr.value.note,
      new_version: corr.value.version || undefined,
    })
    if (res.body.ok) {
      setNotice('ok', `${res.body.message}；旧版本保持不变，新草稿请选择新版本。`)
      await loadAll()
    } else {
      setNotice('err', typeof res.body.detail === 'string' ? res.body.detail : JSON.stringify(res.body.detail))
    }
  } catch (error) {
    setNotice('err', error instanceof Error ? error.message : '更正失败')
  } finally {
    busy.value.correction = false
  }
}

async function submitDraft() {
  busy.value.createDraft = true
  try {
    const values: Record<string, string | number> = {}
    for (const [k, val] of Object.entries(draftForm.value.values)) {
      if (val !== '' && createVersion.value?.placeholders.find((p) => p.key === k)?.value_type === 'number') {
        const n = Number(val)
        values[k] = Number.isFinite(n) ? n : val
      } else {
        values[k] = val
      }
    }
    const payload: AnyRecord = {
      title: draftForm.value.title,
      filled_by: draftForm.value.filled_by,
      party: draftForm.value.party,
      amount: draftForm.value.amount === '' ? undefined : Number(draftForm.value.amount),
      template_version_id: draftForm.value.template_version_id,
      values,
    }
    if (draftForm.value.draft_id.trim()) payload.draft_id = draftForm.value.draft_id.trim()
    const res = await precheckApi.createDraft(payload)
    if (res.body.ok) {
      setNotice('ok', `草稿 ${res.body.item.draft_id} 已创建，正文已按绑定版本渲染。`)
      draftForm.value.title = ''
      draftForm.value.draft_id = ''
      draftForm.value.values = {}
      await loadAll()
    } else {
      setNotice('err', typeof res.body.detail === 'string' ? res.body.detail : JSON.stringify(res.body.detail))
    }
  } catch (error) {
    setNotice('err', error instanceof Error ? error.message : '草稿创建失败')
  } finally {
    busy.value.createDraft = false
  }
}

async function runPrecheck(d: DraftInfo, interrupt: boolean) {
  busy.value[`pre-${d.draft_id}`] = true
  lastRegister.value = null
  try {
    const res = await precheckApi.precheck(d.draft_id, interrupt)
    if (res.status === 503) {
      const detail = (res.body as AnyRecord)?.detail
      setNotice('warn',
        `预检回执已生成但响应被截断（${detail?.receipt_id ?? '回执已落库'}）；已自动从原草稿找回报告，可继续登记。`)
      await loadReceiptsFor(d.draft_id)
      activeReceipt.value = latestReceipt(d.draft_id)
      await loadAll()
      return
    }
    if (res.body?.ok && res.body.receipt) {
      activeReceipt.value = res.body.receipt as Receipt
      setNotice('ok', `预检完成：${activeReceipt.value.report.verdict_label}`)
      await loadReceiptsFor(d.draft_id)
      await loadAll()
    } else {
      setNotice('err', JSON.stringify(res.body))
    }
  } catch (error) {
    setNotice('err', error instanceof Error ? error.message : '预检请求失败')
  } finally {
    busy.value[`pre-${d.draft_id}`] = false
  }
}

async function recoverReceipts(d: DraftInfo) {
  try {
    await loadReceiptsFor(d.draft_id)
    const r = latestReceipt(d.draft_id)
    if (r) {
      activeReceipt.value = r
      setNotice('ok', `已从原草稿 ${d.draft_id} 找回回执 ${r.receipt_id}。`)
    } else {
      setNotice('warn', `草稿 ${d.draft_id} 还没有预检回执，请先执行责任预检。`)
    }
  } catch (error) {
    setNotice('err', error instanceof Error ? error.message : '回执找回失败')
  }
}

function openRegister(d: DraftInfo) {
  registerTarget.value = d
  const latest = latestReceipt(d.draft_id)
  regForm.value = {
    key: `UI-REG-${d.draft_id}-1`,
    registrant: '张法务',
    acceptRisk: false,
    reviewer: '张法务',
    note: '',
  }
  if (latest) activeReceipt.value = latest
}

async function confirmRegister() {
  const d = registerTarget.value
  if (!d) return
  busy.value.register = true
  try {
    const latest = latestReceipt(d.draft_id)
    const legalReview = registerReport.value?.verdict === 'CLAUSE_RISK' && regForm.value.acceptRisk
      ? { reviewer: regForm.value.reviewer, decision: 'accept_risk', note: regForm.value.note }
      : undefined
    const res = await precheckApi.register(d.draft_id, {
      receipt_id: latest?.receipt_id ?? undefined,
      idempotency_key: regForm.value.key,
      registrant: regForm.value.registrant,
      legal_review: legalReview,
    })
    lastRegister.value = res.body as RegisterResult
    if (res.body.ok) {
      setNotice('ok', res.body.message)
      registerTarget.value = null
    } else {
      setNotice('warn', `登记未放行（${res.body.gate}）：${res.body.message}`)
    }
    if (res.body.report) activeReceipt.value = { ...(activeReceipt.value as Receipt), report: res.body.report } as Receipt
    await loadAll()
  } catch (error) {
    setNotice('err', error instanceof Error ? error.message : '登记请求失败')
  } finally {
    busy.value.register = false
  }
}

onMounted(loadAll)
</script>

<style scoped>
.pc-card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px 18px;
  margin: 16px 0;
}
.pc-card h3 { margin: 0 0 12px; font-size: 17px; }
.pc-card h4 { margin: 18px 0 8px; font-size: 14px; color: #344e40; }
.pc-strong { font-weight: 700; }
.pc-mono { font-family: 'IBM Plex Mono', ui-monospace, monospace; font-size: 12px; color: #475569; }
.pc-muted { color: var(--muted); font-size: 12px; }
.pc-hash { max-width: 9em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: inline-block; }
.pc-notice { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin: 10px 0; border: 1px solid transparent; }
.pc-notice-ok { background: #eaf6ec; border-color: #b7dfc0; color: #1d6b35; }
.pc-notice-err { background: #fdeceb; border-color: #f3c2bd; color: #b42318; }
.pc-notice-warn { background: #fdf4e3; border-color: #f0d9a8; color: #9a6700; }
.pc-ok { color: #1d6b35; }
.pc-warn { color: #9a6700; }
.pc-err { color: #b42318; }
.pc-ok-text { color: #1d6b35; font-size: 13px; }
.pc-err-text { color: #b42318; font-size: 13px; }
.pc-chip {
  display: inline-block; margin: 2px 4px 2px 0; padding: 2px 8px; border-radius: 999px;
  background: #eef3f0; border: 1px solid var(--border); font-size: 12px; color: #344e40;
}
.pc-chip em { color: #b42318; font-style: normal; }
.pc-chip-hint { background: #eef4ff; border-color: #c7d8f7; color: #1f4fa8; }
.pc-chip-gap { background: #fdf4e3; border-color: #f0d9a8; color: #9a6700; }
.pc-badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.pc-badge-ok { background: #eaf6ec; color: #1d6b35; border: 1px solid #b7dfc0; }
.pc-badge-err { background: #fdeceb; color: #b42318; border: 1px solid #f3c2bd; }
.pc-badge-warn { background: #fdf4e3; color: #9a6700; border: 1px solid #f0d9a8; }
.pc-badge-muted { background: #eef2f0; color: #50665e; border: 1px solid var(--border); }
.pc-inline-form {
  display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-top: 14px;
  padding: 12px; background: #f7faf8; border: 1px dashed var(--border); border-radius: 10px;
}
.pc-inline-form label, .pc-form-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.pc-inline-form input, .pc-form-grid input, .pc-form-grid select {
  padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 13px; min-width: 120px;
}
.pc-grow { flex: 1; min-width: 220px; }
.pc-form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.pc-form-actions { grid-column: 1 / -1; }
.pc-value-field { background: #f7faf8; border: 1px solid var(--border); border-radius: 8px; padding: 10px; }
.pc-action-col { max-width: 260px; }
.pc-hold { max-width: 220px; font-size: 12px; color: #9a6700; }
.pc-report-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.pc-reason { font-size: 13px; background: #f7faf8; border-left: 3px solid #708c70; padding: 8px 12px; border-radius: 4px; }
.pc-meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 6px 16px; margin: 12px 0; font-size: 12px; }
.pc-meta-grid span { color: var(--muted); margin-right: 8px; }
.pc-meta-grid code { word-break: break-all; }
.pc-inner-table { margin-bottom: 8px; }
.pc-source { font-size: 12px; color: #475569; min-width: 260px; }
.pc-finding { border-radius: 8px; padding: 10px 12px; margin: 10px 0; border: 1px solid; }
.pc-finding-missing { background: #fdeceb; border-color: #f3c2bd; }
.pc-finding-risk { background: #fdf4e3; border-color: #f0d9a8; }
.pc-finding-head { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.pc-finding p { margin: 8px 0; font-size: 13px; line-height: 1.6; }
.pc-evidence { background: rgb(255 255 255 / 70%); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; font-size: 12px; line-height: 1.7; }
.pc-evidence code { margin: 0 6px; }
.pc-check-line { font-family: ui-monospace, monospace; }
.pc-body-details { margin-top: 12px; }
.pc-body-text {
  white-space: pre-wrap; word-break: break-word; background: #1e293b; color: #e2e8f0;
  border-radius: 8px; padding: 14px; font-size: 12px; line-height: 1.7; max-height: 320px; overflow: auto;
}
.pc-register-result { margin-top: 16px; border-radius: 10px; padding: 12px 14px; border: 1px solid; }
.pc-result-ok { background: #eaf6ec; border-color: #b7dfc0; }
.pc-result-block { background: #fdeceb; border-color: #f3c2bd; }
.pc-modal { width: min(620px, 100%); }
.pc-register-gate { background: #f7faf8; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin: 10px 0; font-size: 13px; }
.pc-check-field { display: flex; gap: 8px; align-items: flex-start; font-size: 13px; margin: 10px 0; }
.pc-check-field input { margin-top: 3px; }
</style>
