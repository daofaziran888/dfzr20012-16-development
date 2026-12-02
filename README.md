# 合同风险条款审查台

法务、业务人员和签约方在审查台中对合同条款进行文本比对、风险提示和条款修正，系统基于本地规则匹配识别常见条款陷阱并提供替换建议。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `contract` | 合同 | 合同名称、签约主体、合同金额 |
| 条款扫描 | `clause_scanner` | 扫描报告 | 被扫合同、扫描范围、扫描结果 |
| 风险记录 | `risk_entry` | 风险条目 | 风险类型、涉及条款、严重程度 |
| 修正建议 | `replacement` | 建议条目 | 原文摘录、风险说明、修正方案 |
| 审查规则 | `rule_set` | 规则 | 规则名称、适用情形、触发条件 |
| 模板管理 | `template` | 模板 | 模板名称、合同类型、版本号 |
| 版本比对 | `compare` | 比对记录 | 基准版本、对比版本、差异数量 |
| 审批流程 | `approval` | 审批节点 | 审批人、审批意见、审批时间 |
| 签章管理 | `stamp` | 签章记录 | 签章类型、用章时间、用章人员 |
| 签约方信息 | `party_info` | 签约方 | 主体名称、统一代码、法定代表人 |
| 归档记录 | `archive` | 归档 | 归档分类、保存位置、保管期限 |
| 到期提醒 | `expiry` | 提醒记录 | 关联合同、到期性质、提醒日期 |
| 条款冲突 | `conflict` | 冲突记录 | 冲突条款、冲突根源、协商方案 |
| 补充协议 | `amendment` | 补充协议 | 原始合同、补充内容、签署日期 |
| 争议案件 | `dispute` | 案件 | 案由、涉案合同、标的金额 |
| 风险统计 | `statistics` | 统计报告 | 统计周期、合同总数、风险合同数 |
| 外聘意见 | `external_opinion` | 意见书 | 律所名称、出具日期、法律意见 |
| 案例库 | `knowledge` | 案例 | 案例名称、案由分类、裁判结果 |

## 模板实例责任预检（模板管理增强）

模板管理新增对**模板条款正文**的责任预检，补齐“基于模板登记合同”前的责任闸门。
代码集中在 `backend/app/precheck/`，接口前缀 `/api/template-precheck`，
前端入口为侧边栏「模板责任预检」（`frontend/src/views/TemplatePrecheckView.vue`）。

### 核心概念

- **模板版本不可变快照**：同一模板族（如 `TPL-LIAB-CAP 赔偿责任期限与上限标准模板`）
  每更正一次说明就发布一个新版本（`v1.0` 说明栏推荐上限 30 天 → `v2.0` 更正为 60 天）。
  旧版本的说明、条款正文、占位规则与 `content_hash` 永不改变；草稿绑定创建时的具体版本。
- **两个期限分开建模**：
  - 模板**说明栏** `guidance[].recommended_max`（30/60 天）只是**填写提示/推荐上限**，
    报告原样引用说明栏文本并标注其性质；
  - 条款**正文**里的 `{{赔偿期限}}` 是**实际合同变量**，起草人填写后进入“提交后的正文”，
    报告对正文哈希留证。正文明确数值超过说明栏上限时产出 `clause_over_cap` 条款风险。
- **占位规则三态分析**，把两类“空”分开：
  - `unresolved`：必填变量未填、正文仍留 `{{key}}` → `missing_value`（**缺值·关键变量待补**），
    报告裁决 `MISSING`，登记闸门 `BLOCK_MISSING` 硬拒绝；
  - `explicit_gap`：已填文本命中“另行约定/不作约定/补充协议”等缺口措辞 →
    `clause_explicit_gap`（**合同明确约定的空缺·条款风险**，高风险），须法务复核；
  - `resolved_numeric/resolved_text`：正常填写；数值变量同时与说明栏上限做 `cap_checks`。
- **可复核报告与密封回执**：预检事务内生成风险报告（`RPT-*`）与回执（`RCP-*`），
  回执内嵌完整模板快照、报告哈希与 HMAC-SHA256 印章。响应中断不影响落库，
  法务可经 `GET /api/template-precheck/drafts/{draft_id}/receipts` 从原草稿找回。
- **证据核验与登记闸门**（`POST /drafts/{id}/register`）：
  依次校验报告哈希、回执印章、模板快照哈希、提交正文哈希、草稿/版本绑定；
  模板原文不可读时只凭密封旧证据办理（`sealed_old_precheck_evidence_snapshot`）；
  原文恢复后额外与现行版本哈希交叉核对（`match`）。证据不可核实则不登记，
  保留已填正文并写入 `hold_reason`（待核原因）与 `pc_register_attempts` 审计。
- **幂等提交**：登记以 `idempotency_key` 唯一约束；同一提交（同一键）重发只回放已登记合同，
  绝不重复建合同。每次尝试（registered/replayed/blocked_missing/risk_hold/evidence_unverifiable）
  都落审计表，法务可回查究竟是条款风险、缺值还是证据问题。
- 闸门登记成功后在既有 `contract` 模块写入合同行，平铺 `预检报告编号/预检回执号/模板版本ID/
  登记幂等键/风险结论` 等证据字段（PASS→`已确认`；法务确认接受条款风险→`待确认`+异常标记）。

### 主要接口

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/template-precheck/versions` | 列出模板版本（含说明栏提示、占位规则、可读状态、哈希） |
| `POST /api/template-precheck/template-families/{code}/correct-guidance` | 负责人更正说明上限，克隆发布新不可变版本 |
| `POST /api/template-precheck/content-availability` | 演练/运维：把某版本原文置为不可读或恢复 |
| `GET/POST /api/template-precheck/drafts` | 原草稿列表 / 按绑定版本与变量值创建草稿（服务端渲染提交正文） |
| `POST /api/template-precheck/drafts/{id}/precheck` | 执行预检并落库报告+回执；`interrupt_after_receipt=true` 时回执提交后返回 503 模拟响应截断 |
| `GET /api/template-precheck/drafts/{id}/receipts` | 从原草稿找回全部回执（中断恢复） |
| `GET /api/template-precheck/receipts/{id}` / `GET /reports/{id}` | 回执/完整风险报告回查 |
| `POST /api/template-precheck/drafts/{id}/register` | 证据核验 + 报告闸门 + 幂等登记（可带 `legal_review`） |
| `GET /api/template-precheck/registrations` / `/register-attempts` | 登记记录与尝试审计 |

### 自动化测试与情景演练

```bash
# 全量后端测试（含 11 个预检专项用例：双期限来源、25 天通过、中断恢复、
# v1/v2 不串源、45 天新旧对照、缺值硬闸、明确空缺分类、篡改证据挂起、幂等重放）
make test

# 端到端演练：自动起 8011 端口后端与独立演练库，复现任务书完整情节，
# 45 项断言全部通过后在 scenario-output/ 产出：
#   DRILL-REPORT.md（人读核对报告）
#   template-instance-risk-reports.json（关键报告/证据摘要）
#   drill-transcript.json（全量 HTTP 请求/响应转录）
#   server.log
make drill
```

演练情节与任务书一一对应：甲在 v1（说明上限 30 天）下填 25 天 → 预检后截断回执 →
从草稿找回 → 负责人更正上限至 60 天发布 v2（v1 哈希不变）→ 另建缺值草稿（被拒）、
v1/v2 草稿各填 45 天（分别报“超 30 风险且引用 v1 原文”与“45≤60 通过且引用 v2 原文”）、
明确空缺草稿（条款风险）→ v1 原文置不可读 → D1 凭密封旧证据登记合同 #4 →
篡改 D6 回执证据被判定无法核实并保留正文/待核原因 → 恢复 v1 → 同一提交重发回放同一合同，
核对合同模块中该幂等键/回执仅 1 份合同，审计轨迹为 1 次 registered + 1 次 replayed。

回执 HMAC 印章密钥由环境变量 `PRECHECK_SEAL_SECRET` 决定（未设置时使用本地演练默认值，
`scripts/run_drill.sh` 会显式注入演练密钥）；生产部署应通过环境变量覆盖。
预检数据与通用模块同在 `WORKBENCH_DB` 指向的 SQLite 库中（新增 `pc_*` 表）。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
