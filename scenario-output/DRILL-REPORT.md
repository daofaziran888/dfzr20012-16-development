# 模板实例责任预检 · 端到端演练报告

- 生成时间：2026-12-02T01:50:56.761347+00:00
- 检查结果：**45/45 通过**
- 演练情节：甲在旧模板（说明栏推荐上限 30 天）下填正文变量 25 天 → 预检报告+回执生成后响应截断 → 负责人更正说明上限至 60 天并发布 v2.0 → 旧版原文暂时不可读 → 凭可复核旧证据从原草稿登记 → 篡改证据分支挂起 → 旧内容恢复后同一提交重发，核对只登记一份合同 → 旧/新模板各填 45 天对照来源。

## 一、检查项明细

| # | 检查项 | 结果 | 证据/说明 |
| --- | --- | --- | --- |
| 1 | 后端健康检查 | ✅ | {'ok': True, 'app': '合同风险条款审查台', 'modules': 18} |
| 2 | 旧模板 v1.0 存在 | ✅ |  |
| 3 | v1 说明栏推荐上限=30天 | ✅ | 实际 30天 |
| 4 | v1 正文含同名变量 {{赔偿期限}} | ✅ |  |
| 5 | D1 草稿创建 | ✅ | DRF-JIA-25 |
| 6 | D1 提交正文含 25 天实际变量 | ✅ |  |
| 7 | 预检回执已落库但响应被截断 | ✅ | HTTP 503 / code=RESPONSE_INTERRUPTED_AFTER_RECEIPT |
| 8 | 从草稿找回回执（中断恢复） | ✅ |  |
| 9 | 找回的回执与中断提示一致 | ✅ | hint=RCP-EF3065D7875D recovered=RCP-EF3065D7875D |
| 10 | D1 报告结论 PASS（25≤30） | ✅ | verdict=PASS |
| 11 | D1 报告锁定 v1 版本与正文哈希 | ✅ |  |
| 12 | 按报告号回查报告成功 | ✅ |  |
| 13 | 按回执号复核回执成功 | ✅ |  |
| 14 | 更正发布 v2.0 | ✅ | TPL-LIAB-CAP::v2.0 |
| 15 | v2 说明栏上限=60天 | ✅ |  |
| 16 | 旧版 v1 说明仍为 30 天且内容哈希未变 | ✅ | hash unchanged=True |
| 17 | 新旧版本同名变量 key 均为 赔偿期限 | ✅ |  |
| 18 | D2 结论 MISSING（关键值待补） | ✅ | missing=['赔偿上限金额', '赔偿范围'] |
| 19 | D2 标明同一条 C1 下未填变量 | ✅ |  |
| 20 | D2 缺值登记被闸门拒绝 | ✅ | 预检报告结论为「关键值待补」：第1条 赔偿责任与上限·赔偿上限金额、第1条 赔偿责任与上限·赔偿范围口径；缺值不得办理登记。 |
| 21 | D3 结论 CLAUSE_RISK | ✅ |  |
| 22 | D3 提示正文45天超出说明上限30天 | ✅ | actual=45.0 |
| 23 | D3 风险来源引用旧版 v1 原文/哈希 | ✅ |  |
| 24 | D3 报告未被新模板 v2 的 60 天说明污染 | ✅ |  |
| 25 | D4 结论 PASS（45≤60） | ✅ |  |
| 26 | D4 报告引用新模板 v2 原文/哈希 | ✅ |  |
| 27 | D4 报告未混入旧版 v1 的 30 天说明 | ✅ |  |
| 28 | D5 识别为明确约定空缺（条款风险/高风险） | ✅ |  |
| 29 | D5 不算缺值（关键变量均有文本） | ✅ |  |
| 30 | D5 未经法务复核不得直接登记 | ✅ |  |
| 31 | D6 预检 PASS 并生成回执 | ✅ | RCP-5A0311F5AE0B |
| 32 | v1 已标记不可读 | ✅ |  |
| 33 | D1 凭密封旧证据登记成功（无需等待） | ✅ | 预检通过且证据有效，已依据模板实例风险报告登记合同。 |
| 34 | 证据核验：不可读时走密封快照且全部校验通过 | ✅ | 模板原文暂时不可读：凭回执内密封的旧版预检证据（快照+哈希+印章）复核，证据可复核、可复用，可办原草稿。 (10ms) |
| 35 | 登记已写入合同模块并关联报告/回执/版本 | ✅ | contract_id=4 |
| 36 | 演练：直接改写 D6 已落库报告快照 | ✅ | db=/workspace/backend/runtime/drill_precheck.sqlite3 |
| 37 | 篡改证据被判定无法核实，登记中止 | ✅ | 报告快照哈希不一致（报告可能被改动） |
| 38 | D6 已填正文保留且记录待核原因 | ✅ | 待核原因：报告快照哈希不一致（报告可能被改动） |
| 39 | v1 已恢复可读 | ✅ |  |
| 40 | 重发为幂等回放且指向同一份合同 | ✅ | first=4 replay=4 |
| 41 | 同一幂等键仅登记 1 份合同 | ✅ | count=1 |
| 42 | 同一回执仅关联 1 份合同 | ✅ | count=1 |
| 43 | 本次演练闸门登记的合同仅 D1 一份（D2/D5/D6 均被拦） | ✅ | drill contracts=[(4, 'DRILL-REG-JIA-25-SAME-1')] |
| 44 | 预检登记表中该键仅 1 条 registered | ✅ |  |
| 45 | D1 审计轨迹：1 次 registered + 1 次 replayed | ✅ | ['registered', 'replayed'] |

## 二、关键证据编号

- 甲 D1 草稿：`DRF-JIA-25`；回执：`RCP-EF3065D7875D`；报告：`RPT-17860F592BDA`
- 幂等提交键：`DRILL-REG-JIA-25-SAME-1`；首次登记合同：`#4`
- 旧版模板：`TPL-LIAB-CAP::v1.0`（说明上限 30 天，哈希 `sha256:771ad8147145d2f45cdad…`）
- 新版模板：`TPL-LIAB-CAP::v2.0`（说明上限 60 天，哈希 `sha256:71366f4b6b54842257d53…`）

## 三、45 天新旧模板对照（原文来源核对）

### 旧 v1 草稿 D3（45 天）
```json
{
  "receipt_id": "RCP-93B21F92274F",
  "report_id": "RPT-A0A5D58C9214",
  "verdict": "CLAUSE_RISK",
  "verdict_label": "存在条款风险（需法务复核）",
  "decision": "RISK_REVIEW",
  "template_version_id": "TPL-LIAB-CAP::v1.0",
  "template_content_hash": "sha256:771ad8147145d2f45cdad83b7d7a46043d9ef195095212c0b1eec43da5102656",
  "submitted_body_hash": "sha256:1e875655bdbb3644b525cea2dcdeacc9894970a7bab1aa95e743a388e48a4a81",
  "issue_summary": {
    "missing_key_values": 0,
    "clause_risks": 1,
    "over_cap": 1,
    "explicit_gap": 0
  },
  "findings": [
    {
      "category": "clause_over_cap",
      "category_label": "条款风险·正文期限超出说明栏推荐上限",
      "severity": "中风险",
      "clause": "第1条 赔偿责任与上限",
      "variable": "赔偿期限",
      "message": "说明栏「模板说明栏」给出的赔偿期限推荐上限为 30天，该期限仅是填写提示；但提交正文已明确约定赔偿期限为 45天，超出推荐上限 15天，提示条款风险，须法务复核或退回调整。",
      "evidence": {
        "body_excerpt": "1.1 除故意或重大过失外，任何一方就本合同项下违约行为向另一方承担赔偿责任的，赔偿期限按 45 天计算，自违约行为发生之日起算",
        "body_value": 45.0,
        "body_unit": "天",
        "guidance_max": 30.0,
        "guidance_unit": "天",
        "guidance_excerpt": "【模板说明栏·填写提示】赔偿期限：推荐上限 30 天（仅供起草填写参考；合同正文以第1条「赔偿期限」变量的实际约定为准，正文已明确且超过本上限的须提示风险）。",
        "guidance_nature": "填写提示：说明栏期限是推荐上限，不是合同条款；正文以实际填写并提交的变量值为准。",
        "source_template_version_id": "TPL-LIAB-CAP::v1.0",
        "source_content_hash": "sha256:771ad8147145d2f45cdad83b7d7a46043d9ef195095212c0b1eec43da5102656"
      }
    }
  ],
  "cap_checks": [
    {
      "key": "赔偿期限",
      "label": "赔偿期限（正文实际合同变量）",
      "actual": 45.0,
      "guidance_recommended_max": 30.0,
      "unit": "天",
      "result": "over_cap",
      "guidance_nature": "填写提示：说明栏期限是推荐上限，不是合同条款；正文以实际填写并提交的变量值为准。",
      "guidance_source_text": "【模板说明栏·填写提示】赔偿期限：推荐上限 30 天（仅供起草填写参考；合同正文以第1条「赔偿期限」变量的实际约定为准，正文已明确且超过本上限的须提示风险）。"
    }
  ],
  "missing_key_variables": [],
  "seal": "hmac-sha256:1f203e29dd1df2672eefd4ddf771bd581853f2f4ef8b5539c4b94cea81a4e93b",
  "issued_at": "2026-12-02T01:50:56+00:00"
}
```

### 新 v2 草稿 D4（45 天）
```json
{
  "receipt_id": "RCP-0B1D3BE782B0",
  "report_id": "RPT-542E586491F6",
  "verdict": "PASS",
  "verdict_label": "预检通过",
  "decision": "ALLOW",
  "template_version_id": "TPL-LIAB-CAP::v2.0",
  "template_content_hash": "sha256:71366f4b6b54842257d5314bfc7be5b3740f89a65f632e795403dd9e5278816c",
  "submitted_body_hash": "sha256:1e875655bdbb3644b525cea2dcdeacc9894970a7bab1aa95e743a388e48a4a81",
  "issue_summary": {
    "missing_key_values": 0,
    "clause_risks": 0,
    "over_cap": 0,
    "explicit_gap": 0
  },
  "findings": [],
  "cap_checks": [
    {
      "key": "赔偿期限",
      "label": "赔偿期限（正文实际合同变量）",
      "actual": 45.0,
      "guidance_recommended_max": 60.0,
      "unit": "天",
      "result": "within_cap",
      "guidance_nature": "填写提示：说明栏期限是推荐上限，不是合同条款；正文以实际填写并提交的变量值为准。",
      "guidance_source_text": "【模板说明栏·填写提示】赔偿期限：推荐上限 60 天（更正后；仅供起草填写参考；合同正文以第1条「赔偿期限」变量的实际约定为准）。"
    }
  ],
  "missing_key_variables": [],
  "seal": "hmac-sha256:938defe52d230f785c12df51a19ec9cf16b6a6fa282802eb5c0a4f68ff584e4f",
  "issued_at": "2026-12-02T01:50:56+00:00"
}
```

## 四、规则落点对照

| 任务要求 | 系统落点 |
| --- | --- |
| 区分尚待填的赔偿上限与合同明确约定的空缺 | 占位规则三态：unresolved→缺值待补；命中缺口措辞→clause_explicit_gap 条款风险；数值→cap 比对 |
| 说明栏期限仅填写提示，正文超上限提示风险 | `cap_checks` 与 `clause_over_cap` 同时引用说明栏原文（recommended_max）与正文原句（实际值） |
| 报告引用实际创建的模板版与提交后正文 | 报告 `template_ref` 锁定草稿绑定版本 id+content_hash；`submitted_body.hash` 锁定提交正文；回执内嵌模板快照并 HMAC 印章 |
| 不把新模板同名变量说明误当旧实例条款 | 预检只读取草稿绑定版本；D3 报告不含 v2/60，D4 报告不含 v1/30（自动断言） |
| 同一条未填关键变量标明待补 | `missing_key_variables` 带 clause_id/title/key，verdict=MISSING |
| 缺关键值不能当作通过预检办登记 | 登记闸门 BLOCK_MISSING 硬拒绝；D2 已验证 |
| 报告决定能否登记，法务回查条款风险还是缺值 | `/reports/{id}`、`/receipts/{id}`、`/register-attempts`；报告 issue_summary 分类计数；条款风险走 RISK_REVIEW+法务复核 |
| 回执后响应中断可从原草稿找回 | 回执事务内落库；`GET /drafts/{id}/receipts` 恢复；演练注入 503 后成功找回 |
| 原文不可读凭可复核旧证据办原草稿 | 登记时验印章+报告哈希+快照哈希+正文哈希+绑定；不可读走 sealed snapshot；D1 已登记 |
| 证据无法核实时保留正文及待核原因 | D6 篡改后 EVIDENCE_UNVERIFIABLE，草稿正文保留、hold_reason 记录待核原因 |
| 旧内容恢复后重发同一提交只登记一份 | 幂等键唯一约束+回放；D1 两次重放均返回同一合同，计数断言=1 |

## 五、传输记录

完整请求/响应转录见 `drill-transcript.json`（共 30 次调用）。
