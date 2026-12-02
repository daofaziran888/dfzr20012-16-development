#!/usr/bin/env python3
"""模板实例责任预检 · 端到端情景演练驱动（仅用标准库）。

按任务书复现完整情节：

1. 甲在「说明栏推荐上限 30 天」的旧模板 v1.0 下，于正文变量填 25 天；
2. 发起责任预检，报告与密封回执落库后*截断回执响应*（服务端演练注入 503）；
3. 法务从原草稿找回回执与报告；
4. 负责人把模板说明上限更正为 60 天 → 生成不可变新版本 v2.0，旧版 v1.0 不动；
5. 旧版模板原文被置为暂时不可读；
6. 从原草稿提交登记：核验能否复用有效旧证据（密封快照）→ 可复用，登记一份合同；
7. 用一份被篡改证据的草稿验证「证据无法核实时保留正文+待核原因」；
8. 旧内容恢复后重发*同一提交*（同一幂等键）→ 回放，核对只登记一份合同；
9. 另用旧 v1 / 新 v2 各自关联草稿填 45 天，核对风险提示与原文来源；
10. 另验缺值待补、明确约定空缺两类占位分析。

产出：drill-transcript.json（全量请求/响应）、template-instance-risk-reports.json
（关键报告与证据摘要）、DRILL-REPORT.md（人读核对报告）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

V1 = "TPL-LIAB-CAP::v1.0"
V2 = "TPL-LIAB-CAP::v2.0"
CODE = "TPL-LIAB-CAP"

D1 = "DRF-JIA-25"          # 甲：旧模板 25 天，主情节
D2 = "DRF-BUQU"            # 缺值待补
D3 = "DRF-OLD-45"          # 旧模板 45 天 → 超 30 风险
D4 = "DRF-NEW-45"          # 新模板 45 天 → 对 60 不超
D5 = "DRF-GAP"             # 明确约定空缺
D6 = "DRF-TAMPER"          # 证据篡改分支
KEY_JIA = "DRILL-REG-JIA-25-SAME-1"
KEY_TAMP = "DRILL-REG-TAMPER-1"


class Client:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.transcript: list[dict] = []
        self.seq = 0

    def call(self, method: str, path: str, body: dict | None = None, *, expect_error: bool = False):
        self.seq += 1
        seq = self.seq
        url = f"{self.base}{path}"
        data = None
        headers = {"Content-Type": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        entry: dict = {"seq": seq, "request": {"method": method, "path": path, "body": body}}
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                status = resp.status
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            status = exc.code
        except Exception as exc:  # 连接中断等
            entry["response"] = {"transport_error": repr(exc)}
            self.transcript.append(entry)
            if expect_error:
                return None, {"_transport_error": repr(exc)}
            raise
        try:
            parsed = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            parsed = raw
        entry["response"] = {"status": status, "body": parsed}
        self.transcript.append(entry)
        return status, parsed


class Checks:
    def __init__(self):
        self.rows: list[dict] = []

    def add(self, name: str, ok: bool, detail: str = ""):
        self.rows.append({"name": name, "ok": bool(ok), "detail": detail})
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))

    @property
    def all_passed(self) -> bool:
        return all(r["ok"] for r in self.rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8011")
    ap.add_argument("--db", default="/workspace/backend/runtime/drill_precheck.sqlite3")
    ap.add_argument("--output-dir", default="/workspace/scenario-output")
    args = ap.parse_args()

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cli = Client(args.base_url)
    checks = Checks()
    artifacts: dict = {"started_at": datetime.now(timezone.utc).isoformat(),
                       "steps": {}, "reports": {}}

    def step(key: str):
        print(f"\n===== {key} =====")

    # 0. 健康检查
    step("0. 服务健康检查")
    status, health = cli.call("GET", "/api/health")
    checks.add("后端健康检查", status == 200 and health.get("ok") is True, str(health)[:120])

    # 1. 旧模板 v1（说明栏上限 30）
    step("1. 确认旧模板 v1.0：说明栏推荐上限 30 天")
    status, resp = cli.call("GET", "/api/template-precheck/versions")
    versions = resp.get("items", []) if isinstance(resp, dict) else []
    v1 = next((v for v in versions if v["version_id"] == V1), None)
    checks.add("旧模板 v1.0 存在", v1 is not None)
    cap1 = next((g for g in (v1 or {}).get("guidance", []) if g["key"] == "赔偿期限"), {})
    checks.add("v1 说明栏推荐上限=30天", cap1.get("recommended_max") == 30,
                f"实际 {cap1.get('recommended_max')}{cap1.get('unit')}")
    v1_hash_before = (v1 or {}).get("content_hash", "")
    checks.add("v1 正文含同名变量 {{赔偿期限}}", "{{赔偿期限}}" in (v1 or {}).get("body_template", ""))
    artifacts["steps"]["v1_before"] = {"cap": cap1.get("recommended_max"), "content_hash": v1_hash_before}

    # 2. 甲创建草稿并填 25 天
    step("2. 甲在旧模板下创建草稿，正文赔偿期限填 25 天（上限 30）")
    status, resp = cli.call("POST", "/api/template-precheck/drafts", {
        "draft_id": D1,
        "title": "甲经办·软件开发赔偿责任合同（赔偿期限25天）",
        "filled_by": "甲",
        "party": "华北智造设备有限公司",
        "amount": 4_800_000,
        "template_version_id": V1,
        "values": {"赔偿期限": 25, "赔偿上限金额": 800_000,
                   "赔偿范围": "包括因违约造成的直接损失及合理维权费用"},
    })
    checks.add("D1 草稿创建", status == 200 and resp.get("ok"), resp.get("item", {}).get("draft_id", ""))
    body_d1 = resp["item"]["submitted_body"]
    checks.add("D1 提交正文含 25 天实际变量", "赔偿期限按 25 天计算" in body_d1)

    # 3. 预检出报告后截断回执响应
    step("3. D1 发起预检并注入回执后响应中断（HTTP 503）")
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D1}/precheck",
                            {"actor": "法务-张", "interrupt_after_receipt": True})
    interrupted = (
        status == 503
        and isinstance(resp, dict)
        and isinstance(resp.get("detail"), dict)
        and resp["detail"].get("code") == "RESPONSE_INTERRUPTED_AFTER_RECEIPT"
    )
    checks.add("预检回执已落库但响应被截断", interrupted,
               f"HTTP {status} / code={resp.get('detail', {}).get('code') if isinstance(resp, dict) else resp}")
    # 503 的 detail 里带了 receipt_id（服务端在抛异常前已知），但客户端“回执正文”没收到；
    # 按情节要求，法务从原草稿找回。
    receipt_hint = resp.get("detail", {}).get("receipt_id") if interrupted else None

    # 4. 从原草稿找回回执与报告
    step("4. 法务从原草稿 D1 找回预检回执与风险报告")
    status, resp = cli.call("GET", f"/api/template-precheck/drafts/{D1}/receipts")
    receipts = resp.get("items", [])
    checks.add("从草稿找回回执（中断恢复）", len(receipts) >= 1)
    rcp_jia = receipts[-1]
    rid_jia = rcp_jia["receipt_id"]
    rpt_jia = rcp_jia["report"]
    checks.add("找回的回执与中断提示一致", receipt_hint in (None, rid_jia),
               f"hint={receipt_hint} recovered={rid_jia}")
    checks.add("D1 报告结论 PASS（25≤30）", rpt_jia["verdict"] == "PASS",
               f"verdict={rpt_jia['verdict']}")
    checks.add("D1 报告锁定 v1 版本与正文哈希",
               rpt_jia["template_ref"]["template_version_id"] == V1
               and rpt_jia["submitted_body"]["hash"] == rcp_jia["submitted_body_hash"])
    status, resp = cli.call("GET", f"/api/template-precheck/reports/{rpt_jia['report_id']}")
    checks.add("按报告号回查报告成功", status == 200 and resp["item"]["report_id"] == rpt_jia["report_id"])
    status, resp = cli.call("GET", f"/api/template-precheck/receipts/{rid_jia}")
    checks.add("按回执号复核回执成功", status == 200 and resp["item"]["seal"].startswith("hmac-sha256:"))
    artifacts["reports"]["D1_JIA_25"] = _report_brief(rcp_jia)

    # 5. 负责人更正模板说明上限 30→60（生成 v2）
    step("5. 负责人更正模板说明栏上限至 60 天 → 发布新不可变版本 v2.0")
    status, resp = cli.call("POST", f"/api/template-precheck/template-families/{CODE}/correct-guidance", {
        "corrections": {"赔偿期限": {"recommended_max": 60}},
        "actor": "陈负责人",
        "note": "甲已开始填合同后，负责人将说明栏推荐赔偿期限上限由30天更正为60天",
        "new_version": "v2.0",
    })
    v2 = resp.get("item", {})
    checks.add("更正发布 v2.0", status == 200 and v2.get("version_id") == V2, v2.get("version_id", ""))
    cap2 = next((g for g in v2.get("guidance", []) if g["key"] == "赔偿期限"), {})
    checks.add("v2 说明栏上限=60天", cap2.get("recommended_max") == 60)
    status, resp = cli.call("GET", f"/api/template-precheck/versions/{V1}")
    v1_after = resp["item"]
    cap1_after = next(g for g in v1_after["guidance"] if g["key"] == "赔偿期限")
    checks.add("旧版 v1 说明仍为 30 天且内容哈希未变",
               cap1_after["recommended_max"] == 30 and v1_after["content_hash"] == v1_hash_before,
               f"hash unchanged={v1_after['content_hash'] == v1_hash_before}")
    checks.add("新旧版本同名变量 key 均为 赔偿期限",
               "{{赔偿期限}}" in v2.get("body_template", "") and "{{赔偿期限}}" in v1_after["body_template"])
    artifacts["steps"]["v2_after_correction"] = {"cap": cap2.get("recommended_max"),
                                                 "content_hash": v2.get("content_hash")}

    # 6. 缺值待补草稿 D2
    step("6. D2：同一条下关键变量未填写 → 标明待补且登记被拒")
    cli.call("POST", "/api/template-precheck/drafts", {
        "draft_id": D2, "title": "乙经办·赔偿上限金额未填草稿", "filled_by": "乙",
        "party": "测试乙方公司", "amount": 200000, "template_version_id": V1,
        "values": {"赔偿期限": 20},
    })
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D2}/precheck",
                            {"actor": "法务-张"})
    rpt_d2 = resp["receipt"]["report"]
    missing_keys = {m["key"] for m in rpt_d2["missing_key_variables"]}
    checks.add("D2 结论 MISSING（关键值待补）", rpt_d2["verdict"] == "MISSING",
                f"missing={sorted(missing_keys)}")
    checks.add("D2 标明同一条 C1 下未填变量",
               {"赔偿上限金额", "赔偿范围"} <= missing_keys
               and all(f["clause_id"] == "C1" for f in rpt_d2["findings"] if f["category"] == "missing_value"))
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D2}/register",
                            {"idempotency_key": "DRILL-REG-BUQU-1", "registrant": "张法务"})
    checks.add("D2 缺值登记被闸门拒绝", resp.get("ok") is False and resp.get("gate") == "BLOCK_MISSING",
                resp.get("message", "")[:80])
    artifacts["reports"]["D2_MISSING"] = _report_brief(resp) if "receipt" in resp else {"register_gate": resp.get("gate")}

    # 7. 旧模板草稿填 45
    step("7. D3：旧 v1 草稿填 45 天 → 超说明上限 30，条款风险，来源锁定 v1")
    cli.call("POST", "/api/template-precheck/drafts", {
        "draft_id": D3, "title": "旧模板关联草稿·赔偿期限45天", "filled_by": "甲",
        "party": "旧模板客户公司", "amount": 3000000, "template_version_id": V1,
        "values": {"赔偿期限": 45, "赔偿上限金额": 600000, "赔偿范围": "包括直接损失"},
    })
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D3}/precheck", {})
    rcp_d3 = resp["receipt"]
    rpt_d3 = rcp_d3["report"]
    over3 = [f for f in rpt_d3["findings"] if f["category"] == "clause_over_cap"]
    checks.add("D3 结论 CLAUSE_RISK", rpt_d3["verdict"] == "CLAUSE_RISK")
    checks.add("D3 提示正文45天超出说明上限30天",
               len(over3) == 1 and over3[0]["evidence"]["body_value"] == 45
               and over3[0]["evidence"]["guidance_max"] == 30,
               f"actual={over3[0]['evidence']['body_value'] if over3 else None}")
    checks.add("D3 风险来源引用旧版 v1 原文/哈希",
               over3[0]["evidence"]["source_template_version_id"] == V1
               and over3[0]["evidence"]["source_content_hash"] == v1_hash_before
               and "30" in over3[0]["evidence"]["guidance_excerpt"]
               and "45" in over3[0]["evidence"]["body_excerpt"])
    raw_d3 = json.dumps(rpt_d3, ensure_ascii=False)
    checks.add("D3 报告未被新模板 v2 的 60 天说明污染",
               V2 not in raw_d3 and "推荐上限 60" not in raw_d3)
    artifacts["reports"]["D3_OLD_45"] = _report_brief(rcp_d3)

    # 8. 新模板草稿填 45
    step("8. D4：新 v2 草稿填 45 天 → 对上限 60 不超，来源锁定 v2")
    cli.call("POST", "/api/template-precheck/drafts", {
        "draft_id": D4, "title": "新模板关联草稿·赔偿期限45天", "filled_by": "甲",
        "party": "新模板客户公司", "amount": 3000000, "template_version_id": V2,
        "values": {"赔偿期限": 45, "赔偿上限金额": 600000, "赔偿范围": "包括直接损失"},
    })
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D4}/precheck", {})
    rcp_d4 = resp["receipt"]
    rpt_d4 = rcp_d4["report"]
    cap4 = next(c for c in rpt_d4["cap_checks"] if c["key"] == "赔偿期限")
    checks.add("D4 结论 PASS（45≤60）", rpt_d4["verdict"] == "PASS"
               and cap4["result"] == "within_cap" and cap4["guidance_recommended_max"] == 60)
    checks.add("D4 报告引用新模板 v2 原文/哈希",
               rpt_d4["template_ref"]["template_version_id"] == V2
               and rpt_d4["template_ref"]["content_hash"] == v2.get("content_hash")
               and "60" in cap4["guidance_source_text"])
    raw_d4 = json.dumps(rpt_d4, ensure_ascii=False)
    checks.add("D4 报告未混入旧版 v1 的 30 天说明",
               V1 not in raw_d4 and "推荐上限 30" not in raw_d4)
    artifacts["reports"]["D4_NEW_45"] = _report_brief(rcp_d4)

    # 9. 明确约定空缺 D5
    step("9. D5：正文明确约定空缺（另行补充协议）→ 条款风险，区别于缺值")
    gap_text = "双方明确约定：赔偿范围及损失计算方式暂不在本正文约定，由双方另行签订补充协议确定"
    cli.call("POST", "/api/template-precheck/drafts", {
        "draft_id": D5, "title": "含明确约定空缺的草稿", "filled_by": "法务演练",
        "party": "空缺演示公司", "amount": 900000, "template_version_id": V1,
        "values": {"赔偿期限": 25, "赔偿上限金额": 800000, "赔偿范围": gap_text},
    })
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D5}/precheck", {})
    rpt_d5 = resp["receipt"]["report"]
    gap_finds = [f for f in rpt_d5["findings"] if f["category"] == "clause_explicit_gap"]
    checks.add("D5 识别为明确约定空缺（条款风险/高风险）",
               rpt_d5["verdict"] == "CLAUSE_RISK" and len(gap_finds) == 1
               and gap_finds[0]["severity"] == "高风险")
    checks.add("D5 不算缺值（关键变量均有文本）", rpt_d5["missing_key_variables"] == [])
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D5}/register",
                            {"idempotency_key": "DRILL-REG-GAP-1", "registrant": "张法务"})
    checks.add("D5 未经法务复核不得直接登记", resp.get("ok") is False and resp.get("gate") == "RISK_REVIEW")
    artifacts["reports"]["D5_EXPLICIT_GAP"] = _report_brief(resp["report"]) if "report" in resp else {}

    # 10. D6 证据篡改分支准备
    step("10. D6：完整 PASS 草稿与回执（随后篡改证据）")
    cli.call("POST", "/api/template-precheck/drafts", {
        "draft_id": D6, "title": "证据可核实性演练草稿", "filled_by": "丙",
        "party": "证据演练公司", "amount": 700000, "template_version_id": V1,
        "values": {"赔偿期限": 28, "赔偿上限金额": 500000, "赔偿范围": "包括直接损失"},
    })
    status, resp = cli.call("POST", f"/api/template-precheck/drafts/{D6}/precheck", {})
    rid_d6 = resp["receipt"]["receipt_id"]
    checks.add("D6 预检 PASS 并生成回执", resp["receipt"]["verdict"] == "PASS", rid_d6)

    # 11. 旧版模板原文暂时不可读
    step("11. 将旧版 v1 模板原文置为暂时不可读")
    status, resp = cli.call("POST", "/api/template-precheck/content-availability", {
        "template_version_id": V1, "readable": False,
        "reason": "旧版模板原文暂时不可读（演练故障）", "actor": "演练控制",
    })
    checks.add("v1 已标记不可读", status == 200 and resp["item"]["readable"] is False)

    # 12. 主情节：从原草稿提交登记 D1（凭有效旧证据复用）
    step("12. 旧原文不可读期间，从原草稿 D1 提交登记 → 核验证据可复用")
    t0 = time.time()
    status, reg1 = cli.call("POST", f"/api/template-precheck/drafts/{D1}/register", {
        "receipt_id": rid_jia, "idempotency_key": KEY_JIA, "registrant": "张法务",
    })
    elapsed = round((time.time() - t0) * 1000)
    ev1 = reg1.get("evidence") or {}
    checks.add("D1 凭密封旧证据登记成功（无需等待）",
               reg1.get("ok") is True and reg1.get("replay") is False and reg1.get("gate") == "REGISTERED",
               reg1.get("message", "")[:100])
    checks.add("证据核验：不可读时走密封快照且全部校验通过",
               ev1.get("evidence_ok") is True and ev1.get("reusable") is True
               and ev1.get("crosscheck") == "skipped_unreadable"
               and ev1.get("basis") == "sealed_old_precheck_evidence_snapshot",
               f"{ev1.get('summary','')[:100]} ({elapsed}ms)")
    cid_jia = (reg1.get("contract") or {}).get("id")
    checks.add("登记已写入合同模块并关联报告/回执/版本",
               cid_jia is not None
               and reg1["contract"].get("预检回执号") == rid_jia
               and reg1["contract"].get("模板版本ID") == V1
               and reg1["contract"].get("登记幂等键") == KEY_JIA,
               f"contract_id={cid_jia}")
    artifacts["steps"]["register_D1_first"] = {
        "contract_id": cid_jia, "receipt_id": rid_jia, "key": KEY_JIA,
        "evidence": ev1,
    }

    # 13. 篡改 D6 证据 → 无法核实 → 保留正文+待核原因
    step("13. 篡改 D6 回执报告快照（不重算哈希/印章）→ 提交登记应被挂起")
    tamper_ok = _tamper_receipt(args.db, rid_d6)
    checks.add("演练：直接改写 D6 已落库报告快照", tamper_ok, f"db={args.db}")
    status, reg6 = cli.call("POST", f"/api/template-precheck/drafts/{D6}/register", {
        "receipt_id": rid_d6, "idempotency_key": KEY_TAMP, "registrant": "张法务",
    })
    checks.add("篡改证据被判定无法核实，登记中止",
               reg6.get("ok") is False and reg6.get("gate") == "EVIDENCE_UNVERIFIABLE",
               "；".join((reg6.get("evidence") or {}).get("reasons", []))[:120])
    status, resp = cli.call("GET", f"/api/template-precheck/drafts/{D6}")
    d6_now = resp["item"]
    checks.add("D6 已填正文保留且记录待核原因",
               "赔偿期限按 28 天计算" in d6_now["submitted_body"]
               and bool(d6_now.get("hold_reason")) and "待核原因" in d6_now["hold_reason"],
               (d6_now.get("hold_reason") or "")[:100])
    artifacts["steps"]["tamper_D6"] = {"receipt_id": rid_d6, "gate": reg6.get("gate"),
                                       "hold_reason": d6_now.get("hold_reason")}

    # 14. 旧内容恢复
    step("14. 旧版模板内容恢复可读")
    status, resp = cli.call("POST", "/api/template-precheck/content-availability", {
        "template_version_id": V1, "readable": True,
        "reason": "旧内容恢复", "actor": "演练控制",
    })
    checks.add("v1 已恢复可读", status == 200 and resp["item"]["readable"] is True)

    # 15. 重发同一提交
    step("15. 旧内容恢复后重发 D1 同一提交（同 receipt + 同幂等键）")
    status, reg2 = cli.call("POST", f"/api/template-precheck/drafts/{D1}/register", {
        "receipt_id": rid_jia, "idempotency_key": KEY_JIA, "registrant": "张法务",
    })
    checks.add("重发为幂等回放且指向同一份合同",
               reg2.get("ok") is True and reg2.get("replay") is True
               and (reg2.get("contract") or {}).get("id") == cid_jia,
               f"first={cid_jia} replay={(reg2.get('contract') or {}).get('id')}")
    artifacts["steps"]["register_D1_replay"] = {
        "replay": reg2.get("replay"), "contract_id": (reg2.get("contract") or {}).get("id"),
    }

    # 16. 核对只登记一份合同
    step("16. 核对合同登记总数与幂等记录")
    status, contracts = cli.call("GET", "/api/contract?size=200")
    contract_items = contracts.get("items", [])
    same_key = [c for c in contract_items if c.get("登记幂等键") == KEY_JIA]
    same_receipt = [c for c in contract_items if c.get("预检回执号") == rid_jia]
    drill_gated = [c for c in contract_items if str(c.get("登记幂等键", "")).startswith("DRILL-REG-")]
    checks.add("同一幂等键仅登记 1 份合同", len(same_key) == 1, f"count={len(same_key)}")
    checks.add("同一回执仅关联 1 份合同", len(same_receipt) == 1, f"count={len(same_receipt)}")
    checks.add("本次演练闸门登记的合同仅 D1 一份（D2/D5/D6 均被拦）",
               len(drill_gated) == 1 and drill_gated[0]["id"] == cid_jia,
               f"drill contracts={[(c['id'], c.get('登记幂等键')) for c in drill_gated]}")
    status, regs = cli.call("GET", "/api/template-precheck/registrations")
    key_regs = [r for r in regs.get("items", []) if r["idempotency_key"] == KEY_JIA]
    checks.add("预检登记表中该键仅 1 条 registered",
               len(key_regs) == 1 and key_regs[0]["outcome"] == "registered")
    status, attempts = cli.call("GET", f"/api/template-precheck/register-attempts?draft_id={D1}")
    outcomes = [a["outcome"] for a in attempts.get("items", [])]
    checks.add("D1 审计轨迹：1 次 registered + 1 次 replayed",
               outcomes.count("registered") == 1 and outcomes.count("replayed") == 1,
               str(outcomes))
    artifacts["steps"]["contract_audit"] = {
        "contracts_same_key": len(same_key),
        "contracts_same_receipt": len(same_receipt),
        "drill_gated_contracts": [(c["id"], c.get("登记幂等键")) for c in drill_gated],
        "d1_attempt_outcomes": outcomes,
    }

    # 17. 汇总输出
    step("17. 写出可复核证据文件")
    artifacts["finished_at"] = datetime.now(timezone.utc).isoformat()
    artifacts["checks"] = checks.rows
    (out_dir / "drill-transcript.json").write_text(
        json.dumps(cli.transcript, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "template-instance-risk-reports.json").write_text(
        json.dumps(artifacts, ensure_ascii=False, indent=2), encoding="utf-8")
    md = _render_markdown(checks, artifacts, cli.transcript)
    (out_dir / "DRILL-REPORT.md").write_text(md, encoding="utf-8")
    print(f"\n证据目录：{out_dir}")
    print(f"检查项 {sum(1 for r in checks.rows if r['ok'])}/{len(checks.rows)} 通过")
    return 0 if checks.all_passed else 1


def _report_brief(receipt: dict) -> dict:
    rpt = receipt.get("report", receipt)
    return {
        "receipt_id": receipt.get("receipt_id"),
        "report_id": rpt.get("report_id"),
        "verdict": rpt.get("verdict"),
        "verdict_label": rpt.get("verdict_label"),
        "decision": rpt.get("registration_decision"),
        "template_version_id": (rpt.get("template_ref") or {}).get("template_version_id"),
        "template_content_hash": (rpt.get("template_ref") or {}).get("content_hash"),
        "submitted_body_hash": (rpt.get("submitted_body") or {}).get("hash"),
        "issue_summary": rpt.get("issue_summary"),
        "findings": [
            {
                "category": f.get("category"),
                "category_label": f.get("category_label"),
                "severity": f.get("severity"),
                "clause": f.get("clause_title"),
                "variable": f.get("variable_key"),
                "message": f.get("message"),
                "evidence": f.get("evidence"),
            }
            for f in rpt.get("findings", [])
        ],
        "cap_checks": rpt.get("cap_checks"),
        "missing_key_variables": rpt.get("missing_key_variables"),
        "seal": receipt.get("seal"),
        "issued_at": receipt.get("issued_at"),
    }


def _tamper_receipt(db_path: str, receipt_id: str) -> bool:
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        try:
            row = conn.execute(
                "SELECT report_json FROM pc_receipts WHERE receipt_id=?", (receipt_id,)
            ).fetchone()
            if not row:
                return False
            report = json.loads(row[0])
            report["verdict"] = "CLAUSE_RISK"
            report["decision"] = "RISK_REVIEW"
            report.setdefault("findings", []).append({
                "finding_id": "F-DRILL-TAMPER",
                "category": "clause_over_cap",
                "category_label": "演练篡改内容",
                "message": "这是演练中直接改写快照注入的内容，用于触发哈希校验失败。",
            })
            conn.execute("UPDATE pc_receipts SET report_json=? WHERE receipt_id=?",
                         (json.dumps(report, ensure_ascii=False), receipt_id))
            conn.commit()
            return True
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        print(f"篡改步骤失败：{exc!r}")
        return False


def _render_markdown(checks: Checks, artifacts: dict, transcript: list[dict]) -> str:
    lines = [
        "# 模板实例责任预检 · 端到端演练报告",
        "",
        f"- 生成时间：{artifacts['finished_at']}",
        f"- 检查结果：**{sum(1 for r in checks.rows if r['ok'])}/{len(checks.rows)} 通过**",
        "- 演练情节：甲在旧模板（说明栏推荐上限 30 天）下填正文变量 25 天 → 预检报告+回执生成后响应截断 → "
        "负责人更正说明上限至 60 天并发布 v2.0 → 旧版原文暂时不可读 → 凭可复核旧证据从原草稿登记 → "
        "篡改证据分支挂起 → 旧内容恢复后同一提交重发，核对只登记一份合同 → 旧/新模板各填 45 天对照来源。",
        "",
        "## 一、检查项明细",
        "",
        "| # | 检查项 | 结果 | 证据/说明 |",
        "| --- | --- | --- | --- |",
    ]
    for i, row in enumerate(checks.rows, 1):
        detail = str(row["detail"]).replace("|", "\\|").replace("\n", " ")[:180]
        lines.append(f"| {i} | {row['name']} | {'✅' if row['ok'] else '❌'} | {detail} |")

    lines += [
        "",
        "## 二、关键证据编号",
        "",
        f"- 甲 D1 草稿：`{D1}`；回执：`{artifacts['reports'].get('D1_JIA_25', {}).get('receipt_id')}`；"
        f"报告：`{artifacts['reports'].get('D1_JIA_25', {}).get('report_id')}`",
        f"- 幂等提交键：`{KEY_JIA}`；首次登记合同：`#{artifacts['steps'].get('register_D1_first', {}).get('contract_id')}`",
        f"- 旧版模板：`{V1}`（说明上限 30 天，哈希 `{artifacts['steps']['v1_before']['content_hash'][:28]}…`）",
        f"- 新版模板：`{V2}`（说明上限 60 天，哈希 `{artifacts['steps']['v2_after_correction']['content_hash'][:28]}…`）",
        "",
        "## 三、45 天新旧模板对照（原文来源核对）",
        "",
        "### 旧 v1 草稿 D3（45 天）",
        "```json",
        json.dumps(artifacts["reports"].get("D3_OLD_45", {}), ensure_ascii=False, indent=2)[:4000],
        "```",
        "",
        "### 新 v2 草稿 D4（45 天）",
        "```json",
        json.dumps(artifacts["reports"].get("D4_NEW_45", {}), ensure_ascii=False, indent=2)[:4000],
        "```",
        "",
        "## 四、规则落点对照",
        "",
        "| 任务要求 | 系统落点 |",
        "| --- | --- |",
        "| 区分尚待填的赔偿上限与合同明确约定的空缺 | 占位规则三态：unresolved→缺值待补；命中缺口措辞→clause_explicit_gap 条款风险；数值→cap 比对 |",
        "| 说明栏期限仅填写提示，正文超上限提示风险 | `cap_checks` 与 `clause_over_cap` 同时引用说明栏原文（recommended_max）与正文原句（实际值） |",
        "| 报告引用实际创建的模板版与提交后正文 | 报告 `template_ref` 锁定草稿绑定版本 id+content_hash；`submitted_body.hash` 锁定提交正文；回执内嵌模板快照并 HMAC 印章 |",
        "| 不把新模板同名变量说明误当旧实例条款 | 预检只读取草稿绑定版本；D3 报告不含 v2/60，D4 报告不含 v1/30（自动断言） |",
        "| 同一条未填关键变量标明待补 | `missing_key_variables` 带 clause_id/title/key，verdict=MISSING |",
        "| 缺关键值不能当作通过预检办登记 | 登记闸门 BLOCK_MISSING 硬拒绝；D2 已验证 |",
        "| 报告决定能否登记，法务回查条款风险还是缺值 | `/reports/{id}`、`/receipts/{id}`、`/register-attempts`；报告 issue_summary 分类计数；条款风险走 RISK_REVIEW+法务复核 |",
        "| 回执后响应中断可从原草稿找回 | 回执事务内落库；`GET /drafts/{id}/receipts` 恢复；演练注入 503 后成功找回 |",
        "| 原文不可读凭可复核旧证据办原草稿 | 登记时验印章+报告哈希+快照哈希+正文哈希+绑定；不可读走 sealed snapshot；D1 已登记 |",
        "| 证据无法核实时保留正文及待核原因 | D6 篡改后 EVIDENCE_UNVERIFIABLE，草稿正文保留、hold_reason 记录待核原因 |",
        "| 旧内容恢复后重发同一提交只登记一份 | 幂等键唯一约束+回放；D1 两次重放均返回同一合同，计数断言=1 |",
        "",
        f"## 五、传输记录",
        "",
        f"完整请求/响应转录见 `drill-transcript.json`（共 {len(transcript)} 次调用）。",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
