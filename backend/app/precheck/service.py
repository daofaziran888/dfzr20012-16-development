"""模板实例责任预检应用服务：编排草稿、分析、回执证据与登记闸门。"""
from __future__ import annotations

import json
from typing import Any

from app.precheck.analyzer import (
    DECISION_BLOCK_MISSING,
    DECISION_RISK_REVIEW,
    analyze,
    render_body,
)
from app.precheck.repository import (
    PrecheckRepository,
    new_id,
    now_iso,
    precheck_repo,
    version_content_hash,
)
from app.precheck.security import sha256_canonical, sha256_text, seal_payload, verify_seal
from app.store import store


class PrecheckError(ValueError):
    """业务前置条件不满足（路由层映射为 404/409 等）。"""


class PrecheckService:
    def __init__(self, repo: PrecheckRepository | None = None) -> None:
        self.repo = repo or precheck_repo

    # --------------------------------------------------------- template versions
    def list_versions(self, template_code: str | None = None) -> list[dict[str, Any]]:
        return self.repo.list_versions(template_code)

    def get_version(self, version_id: str) -> dict[str, Any]:
        version = self.repo.get_version(version_id)
        if version is None:
            raise PrecheckError(f"模板版本不存在：{version_id}")
        version["content_events"] = self.repo.list_content_events(version_id)
        return version

    def correct_guidance(
        self,
        *,
        template_code: str,
        corrections: dict[str, dict[str, Any]],
        actor: str = "模板负责人",
        note: str | None = None,
        new_version: str | None = None,
    ) -> dict[str, Any]:
        """负责人更正模板说明栏上限：基于最新版本克隆出*新的不可变版本*。

        旧版本的说明、正文与哈希保持不变；同名变量在新版本中仍是同一个 key，
        但说明栏数值/来源文本更新，供新草稿绑定。
        """
        versions = self.repo.list_versions(template_code)
        if not versions:
            raise PrecheckError(f"模板族不存在：{template_code}")
        latest = versions[-1]
        target_version = new_version or _bump_version(latest["version"])

        guidance = json.loads(json.dumps(latest["guidance"], ensure_ascii=False))
        for entry in guidance:
            change = corrections.get(entry["key"])
            if not change:
                continue
            if "recommended_max" in change and change["recommended_max"] is not None:
                entry["recommended_max"] = float(change["recommended_max"])
            for text_field in ("nature", "source_text", "label"):
                if change.get(text_field):
                    entry[text_field] = change[text_field]
            if change.get("source_text") is None and "recommended_max" in change:
                # 自动重写说明栏原文，保证报告引用的来源文本与新上限一致。
                unit = entry.get("unit", "")
                entry["source_text"] = (
                    f"【模板说明栏·填写提示】{entry['key']}：推荐上限 "
                    f"{entry['recommended_max']:g} {unit}（更正后；仅供起草填写参考；"
                    f"合同正文以第1条「{entry['key']}」变量的实际约定为准）。"
                )

        cloned = {
            **latest,
            "version_id": f"{template_code}::{target_version}",
            "version": target_version,
            "guidance": guidance,
            "owner": actor or latest.get("owner", ""),
            "released_at": now_iso(),
            "correction_note": note or f"负责人更正说明栏：{json.dumps(corrections, ensure_ascii=False)}",
            "readable": True,
            "created_at": None,
        }
        cloned.pop("content_hash", None)
        cloned["content_hash"] = version_content_hash(cloned)
        saved = self.repo.insert_version(cloned)
        self._sync_catalog_row(saved)
        return saved

    def set_content_readable(
        self, version_id: str, readable: bool, reason: str | None = None, actor: str = "演练控制"
    ) -> dict[str, Any]:
        saved = self.repo.set_content_readable(version_id, readable, reason or "", actor)
        if saved is None:
            raise PrecheckError(f"模板版本不存在：{version_id}")
        return saved

    def _sync_catalog_row(self, version: dict[str, Any]) -> None:
        """把模板族在通用「模板管理」模块的目录行同步到最新版本（仅目录展示）。"""
        with store.edit("template"):
            rows = store.rows("template")
            catalog_id = 4
            row = next((r for r in rows if int(r.get("id", 0)) == catalog_id), None)
            if row is None:
                row = {
                    "id": catalog_id,
                    "status": "已确认",
                    "pending": False,
                    "abnormal": False,
                    "登记编号": "TEMP-PCAP",
                    "模板名称": version["template_name"],
                    "合同类型": "责任限制",
                    "负责人": version.get("owner", ""),
                }
                rows.append(row)
            row.update(
                {
                    "模板名称": version["template_name"],
                    "版本号": version["version"],
                    "生效版本": version["version"],
                    "更新日期": now_iso()[:10],
                    "负责人": version.get("owner", ""),
                    "备注说明": (
                        f"含责任预检条款正文；当前版本 {version['version']}，"
                        f"说明栏赔偿期限推荐上限见预检子系统（{version['version_id']}）。"
                    ),
                    "_precheck_template_code": version["template_code"],
                    "_precheck_latest_version_id": version["version_id"],
                }
            )

    # -------------------------------------------------------------------- drafts
    def create_draft(self, payload: dict[str, Any]) -> dict[str, Any]:
        version_id = payload.get("template_version_id")
        version = self.repo.get_version(version_id)
        if version is None:
            raise PrecheckError(f"绑定的模板版本不存在：{version_id}")

        draft_id = payload.get("draft_id") or new_id("DRF")
        if self.repo.get_draft(draft_id) is not None:
            raise PrecheckError(f"草稿编号已存在：{draft_id}")

        values = payload.get("values") or {}
        submitted_body = payload.get("submitted_body")
        if not submitted_body or not str(submitted_body).strip():
            submitted_body = render_body(version["body_template"], values)
        submitted_body = str(submitted_body)

        draft = {
            "draft_id": draft_id,
            "draft_no": payload.get("draft_no") or self.repo.next_draft_no(),
            "title": payload.get("title", "").strip() or "未命名模板实例草稿",
            "filled_by": payload.get("filled_by", ""),
            "party": payload.get("party", ""),
            "amount": payload.get("amount", ""),
            "template_version_id": version_id,
            "values": values,
            "submitted_body": submitted_body,
            "body_hash": sha256_text(submitted_body),
            "status": "填写中",
        }
        return self.repo.insert_draft(draft)

    def list_drafts(self) -> list[dict[str, Any]]:
        return self.repo.list_drafts()

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        draft = self.repo.get_draft(draft_id)
        if draft is None:
            raise PrecheckError(f"合同草稿不存在：{draft_id}")
        return draft

    # ----------------------------------------------------------------- precheck
    def run_precheck(self, draft_id: str, actor: str = "法务-责任预检") -> dict[str, Any]:
        """执行预检并落库报告+密封回执。响应中断不影响回执持久性。"""
        draft = self.get_draft(draft_id)
        version = self.repo.get_version(draft["template_version_id"])
        if version is None:
            # 版本行缺失属于证据链断裂：保留正文并给出待核原因，而不是静默通过。
            self.repo.update_draft_state(
                draft_id, status="登记受阻", hold_reason="绑定的模板版本原文记录缺失，无法预检核对。"
            )
            raise PrecheckError("绑定的模板版本原文缺失，无法执行预检")

        report = analyze(draft=draft, version=version)
        report["precheck_actor"] = actor

        receipt_id = new_id("RCP")
        report["receipt_id"] = receipt_id
        report["report_hash"] = sha256_canonical(
            {k: v for k, v in report.items() if k not in ("report_hash",)}
        )
        issued_at = now_iso()

        # 回执自包含模板快照：模板原文不可读时，仍可凭快照+哈希+印章复核。
        template_snapshot = {
            "version_id": version["version_id"],
            "template_code": version["template_code"],
            "template_name": version["template_name"],
            "version": version["version"],
            "owner": version.get("owner", ""),
            "released_at": version.get("released_at", ""),
            "guidance": version["guidance"],
            "clauses": version["clauses"],
            "placeholders": version["placeholders"],
            "body_template": version["body_template"],
            "content_hash": version["content_hash"],
        }
        signed_payload = {
            "receipt_id": receipt_id,
            "report_id": report["report_id"],
            "draft_id": draft["draft_id"],
            "template_version_id": version["version_id"],
            "template_content_hash": version["content_hash"],
            "submitted_body_hash": draft["body_hash"],
            "report_hash": report["report_hash"],
            "verdict": report["verdict"],
            "decision": report["registration_decision"],
            "issued_at": issued_at,
        }
        seal = seal_payload(signed_payload)

        receipt = {
            "receipt_id": receipt_id,
            "report_id": report["report_id"],
            "draft_id": draft["draft_id"],
            "template_version_id": version["version_id"],
            "template_content_hash": version["content_hash"],
            "submitted_body_hash": draft["body_hash"],
            "verdict": report["verdict"],
            "decision": report["registration_decision"],
            "report": report,
            "report_hash": report["report_hash"],
            "template_snapshot": template_snapshot,
            "seal": seal,
            "issued_at": issued_at,
        }
        saved_receipt = self.repo.insert_receipt(receipt)
        self.repo.update_draft_state(
            draft_id, status="已预检", last_receipt_id=receipt_id, hold_reason=None
        )
        return saved_receipt

    def get_receipt(self, receipt_id: str) -> dict[str, Any]:
        receipt = self.repo.get_receipt(receipt_id)
        if receipt is None:
            raise PrecheckError(f"预检回执不存在：{receipt_id}")
        return receipt

    def receipts_for_draft(self, draft_id: str) -> list[dict[str, Any]]:
        self.get_draft(draft_id)
        return self.repo.list_receipts_for_draft(draft_id)

    def get_report(self, report_id: str) -> dict[str, Any]:
        report = self.repo.get_report(report_id)
        if report is None:
            raise PrecheckError(f"风险报告不存在：{report_id}")
        return report

    # ------------------------------------------------------------- evidence gate
    def verify_evidence(self, receipt: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any]:
        """复核回执证据链。模板原文不可读时只依赖密封快照；可读时额外与现行版本交叉核对。"""
        checks: dict[str, bool] = {}
        reasons: list[str] = []

        report = receipt.get("report") or {}
        stored_report_hash = receipt.get("report_hash", "")
        # 落库时 report_hash 是对“除 report_hash 外的完整报告”（含 receipt_id）取的规范哈希。
        report_without_hash = {k: v for k, v in report.items() if k != "report_hash"}
        checks["report_hash_match"] = sha256_canonical(report_without_hash) == stored_report_hash
        if not checks["report_hash_match"]:
            reasons.append("报告快照哈希不一致（报告可能被改动）")

        signed_payload = {
            "receipt_id": receipt["receipt_id"],
            "report_id": receipt["report_id"],
            "draft_id": receipt["draft_id"],
            "template_version_id": receipt["template_version_id"],
            "template_content_hash": receipt["template_content_hash"],
            "submitted_body_hash": receipt["submitted_body_hash"],
            "report_hash": receipt["report_hash"],
            "verdict": receipt["verdict"],
            "decision": receipt["decision"],
            "issued_at": receipt["issued_at"],
        }
        checks["seal_valid"] = verify_seal(signed_payload, receipt.get("seal"))
        if not checks["seal_valid"]:
            reasons.append("回执 HMAC 印章校验失败（证据无法核实）")

        snapshot = receipt.get("template_snapshot") or {}
        snapshot_hash = version_content_hash(snapshot) if snapshot else ""
        checks["template_snapshot_hash_match"] = snapshot_hash == receipt.get(
            "template_content_hash"
        )
        if not checks["template_snapshot_hash_match"]:
            reasons.append("回执内模板版本快照哈希与登记的模板内容哈希不一致")

        checks["body_hash_match"] = sha256_text(draft.get("submitted_body", "")) == receipt.get(
            "submitted_body_hash"
        )
        if not checks["body_hash_match"]:
            reasons.append("草稿当前提交正文与预检时的正文哈希不一致（正文已变更，须重新预检）")

        checks["draft_binding_match"] = receipt.get("draft_id") == draft["draft_id"]
        checks["version_binding_match"] = (
            receipt.get("template_version_id") == draft["template_version_id"]
        )
        if not checks["draft_binding_match"]:
            reasons.append("回执与草稿编号不匹配")
        if not checks["version_binding_match"]:
            reasons.append("回执模板版本与草稿绑定版本不一致（不得混用两版责任条款）")

        # 与（可能恢复可读的）模板原文交叉核对。
        live = self.repo.get_version(receipt["template_version_id"])
        if live is None:
            crosscheck = "template_row_missing"
        elif not live["readable"]:
            crosscheck = "skipped_unreadable"
        elif live["content_hash"] == receipt.get("template_content_hash"):
            crosscheck = "match"
        else:
            crosscheck = "mismatch"
        checks["live_crosscheck"] = crosscheck in ("match", "skipped_unreadable")
        if crosscheck == "mismatch":
            reasons.append("恢复后的模板原文哈希与旧版预检快照不一致")
        elif crosscheck == "template_row_missing":
            reasons.append("模板版本记录缺失，无法与原文交叉核对")

        core_ok = all(
            checks[name]
            for name in (
                "report_hash_match",
                "seal_valid",
                "template_snapshot_hash_match",
                "body_hash_match",
                "draft_binding_match",
                "version_binding_match",
            )
        )
        evidence_ok = core_ok and checks["live_crosscheck"]

        if crosscheck == "skipped_unreadable":
            basis = "sealed_old_precheck_evidence_snapshot"
            summary = (
                "模板原文暂时不可读：凭回执内密封的旧版预检证据（快照+哈希+印章）复核，"
                + ("证据可复核、可复用，可办原草稿。" if evidence_ok
                   else "证据无法核实，须保留已填正文并挂待核原因。")
            )
        elif crosscheck == "match":
            basis = "sealed_evidence_plus_live_crosscheck"
            summary = "模板原文已恢复可读，旧版快照与原文哈希交叉一致；证据有效。"
        else:
            basis = "sealed_evidence_with_crosscheck_failure"
            summary = "模板原文交叉核对失败，证据无法核实。"

        return {
            "evidence_ok": evidence_ok,
            "reusable": evidence_ok,
            "basis": basis,
            "crosscheck": crosscheck,
            "checks": checks,
            "reasons": reasons,
            "summary": summary,
        }

    # ------------------------------------------------------------ registration
    def register_from_draft(
        self,
        draft_id: str,
        *,
        receipt_id: str | None = None,
        idempotency_key: str | None = None,
        registrant: str = "张法务",
        legal_review: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        draft = self.get_draft(draft_id)
        receipt = self._resolve_receipt(draft, receipt_id)
        key = idempotency_key or f"SUB-{draft['draft_id']}-{receipt['receipt_id']}"
        request_snapshot = {
            "receipt_id": receipt["receipt_id"],
            "idempotency_key": key,
            "registrant": registrant,
            "legal_review": legal_review,
        }

        # 幂等重发：同一提交键直接返回已登记合同，绝不重复登记。
        existing = self.repo.find_registration_by_key(key)
        if existing is not None:
            contract = store.find("contract", existing["contract_id"]) if existing.get("contract_id") else None
            self.repo.insert_attempt(
                {
                    "idempotency_key": key,
                    "draft_id": draft_id,
                    "receipt_id": receipt["receipt_id"],
                    "outcome": "replayed",
                    "gate": "IDEMPOTENT_REPLAY",
                    "reason": "同一提交重发，返回已登记合同，未重复创建。",
                    "evidence_basis": existing.get("evidence_basis"),
                    "contract_id": existing.get("contract_id"),
                    "request": request_snapshot,
                }
            )
            return {
                "ok": True,
                "replay": True,
                "gate": "IDEMPOTENT_REPLAY",
                "message": "同一提交已受理过，本次为重发回放，仅登记一份合同。",
                "contract": contract,
                "registration": existing,
                "report": receipt["report"],
                "evidence": None,
            }

        evidence = self.verify_evidence(receipt, draft)

        def _attempt(outcome: str, gate: str, reason: str, *, contract_id: int | None = None) -> None:
            self.repo.insert_attempt(
                {
                    "idempotency_key": key,
                    "draft_id": draft_id,
                    "receipt_id": receipt["receipt_id"],
                    "outcome": outcome,
                    "gate": gate,
                    "reason": reason,
                    "evidence_basis": evidence["basis"],
                    "contract_id": contract_id,
                    "request": request_snapshot,
                }
            )

        # 证据不可核实：保留已填正文与待核原因，不登记。
        if not evidence["evidence_ok"]:
            reason = "；".join(evidence["reasons"]) or "旧版预检证据无法核实"
            self.repo.update_draft_state(
                draft_id, status="登记受阻", hold_reason=f"待核原因：{reason}"
            )
            _attempt("evidence_unverifiable", "EVIDENCE_UNVERIFIABLE", reason)
            return {
                "ok": False,
                "replay": False,
                "gate": "EVIDENCE_UNVERIFIABLE",
                "message": (
                    "模板原文不可读且旧版预检证据无法核实；已保留草稿已填正文并记录待核原因，"
                    "请等待证据/原文恢复后再提交。"
                ),
                "draft": draft,
                "hold_reason": f"待核原因：{reason}",
                "evidence": evidence,
                "report": receipt["report"],
            }

        verdict = receipt["verdict"]
        report = receipt["report"]

        # 缺值硬闸门：缺少关键值永远不能当作已通过预检。
        if verdict == "MISSING" or receipt["decision"] == DECISION_BLOCK_MISSING:
            missing = report.get("missing_key_variables", [])
            labels = "、".join(
                f"{m.get('clause_title')}·{m.get('label')}" for m in missing
            ) or "关键变量"
            reason = f"预检报告结论为「关键值待补」：{labels}；缺值不得办理登记。"
            self.repo.update_draft_state(draft_id, status="登记受阻", hold_reason=reason)
            _attempt("blocked_missing", "BLOCK_MISSING", reason)
            return {
                "ok": False,
                "replay": False,
                "gate": "BLOCK_MISSING",
                "message": reason,
                "draft": draft,
                "evidence": evidence,
                "report": report,
            }

        # 条款风险闸门：须法务复核确认（可留痕）后才登记为待确认合同。
        if verdict == "CLAUSE_RISK" or receipt["decision"] == DECISION_RISK_REVIEW:
            review_ok = (
                legal_review
                and str(legal_review.get("decision", "")).lower() in ("accept_risk", "accepted", "确认接受风险")
                and legal_review.get("reviewer")
            )
            if not review_ok:
                cats = {}
                for f in report.get("findings", []):
                    cats[f["category_label"]] = cats.get(f["category_label"], 0) + 1
                reason = (
                    "报告存在条款风险（" + "；".join(f"{k}×{v}" for k, v in cats.items())
                    + "），须法务回查条款风险并提交复核确认后才能登记。"
                )
                self.repo.update_draft_state(
                    draft_id, status="待法务复核", hold_reason=reason
                )
                _attempt("risk_hold", "RISK_REVIEW", reason)
                return {
                    "ok": False,
                    "replay": False,
                    "gate": "RISK_REVIEW",
                    "message": reason,
                    "draft": draft,
                    "evidence": evidence,
                    "report": report,
                }

        # PASS（或法务已确认接受条款风险）→ 写入既有合同登记模块。
        accepted_risk = verdict == "CLAUSE_RISK"
        contract_status = "待确认" if accepted_risk else "已确认"
        contract = self._create_contract_row(
            draft=draft,
            receipt=receipt,
            report=report,
            idempotency_key=key,
            registrant=registrant,
            legal_review=legal_review if accepted_risk else None,
            status=contract_status,
            abnormal=accepted_risk,
            evidence_basis=evidence["basis"],
        )

        registration = self.repo.insert_registration(
            {
                "registration_id": new_id("REG"),
                "idempotency_key": key,
                "draft_id": draft_id,
                "receipt_id": receipt["receipt_id"],
                "contract_id": contract["id"],
                "outcome": "registered",
                "evidence_basis": evidence["basis"],
                "evidence_verified": True,
                "legal_review": legal_review if accepted_risk else None,
                "message": "凭模板实例风险报告与可复核回执登记合同。",
            }
        )
        self.repo.update_draft_state(draft_id, status="登记已受理", hold_reason=None)
        _attempt(
            "registered",
            "REGISTERED",
            f"合同已登记（contract#{contract['id']}），证据依据：{evidence['basis']}。",
            contract_id=contract["id"],
        )
        return {
            "ok": True,
            "replay": False,
            "gate": "REGISTERED",
            "message": (
                "预检通过且证据有效，已依据模板实例风险报告登记合同。"
                if not accepted_risk
                else "法务已确认接受条款风险，合同登记为待确认并附风险报告。"
            ),
            "contract": contract,
            "registration": registration,
            "evidence": evidence,
            "report": report,
        }

    def _resolve_receipt(self, draft: dict[str, Any], receipt_id: str | None) -> dict[str, Any]:
        if receipt_id:
            receipt = self.repo.get_receipt(receipt_id)
            if receipt is None:
                raise PrecheckError(f"预检回执不存在：{receipt_id}")
            if receipt["draft_id"] != draft["draft_id"]:
                raise PrecheckError("回执不属于该草稿，禁止跨草稿混用证据")
            return receipt
        if draft.get("last_receipt_id"):
            receipt = self.repo.get_receipt(draft["last_receipt_id"])
            if receipt:
                return receipt
        receipts = self.repo.list_receipts_for_draft(draft["draft_id"])
        if not receipts:
            raise PrecheckError("该草稿尚未生成预检回执，不能办理登记")
        return receipts[-1]

    def _create_contract_row(
        self,
        *,
        draft: dict[str, Any],
        receipt: dict[str, Any],
        report: dict[str, Any],
        idempotency_key: str,
        registrant: str,
        legal_review: dict[str, Any] | None,
        status: str,
        abnormal: bool,
        evidence_basis: str,
    ) -> dict[str, Any]:
        # 延迟导入，避免服务包初始化循环。
        from app.services.contract import ContractService

        version_ref = report["template_ref"]
        values = {
            "合同名称": draft["title"],
            "签约主体": draft.get("party") or "（草稿未填写签约主体）",
            "合同金额": draft.get("amount") or "",
            "签署日期": now_iso()[:10],
            "负责人": registrant,
            "生效版本": version_ref["version"],
            "基于模板": "4",
            "备注说明": (
                f"基于模板 {version_ref['template_name']} {version_ref['version']} "
                f"（{version_ref['template_version_id']}）的实例草稿 {draft['draft_id']} 登记；"
                f"预检结论：{report['verdict_label']}。"
            ),
            "_precheck": {
                "来源草稿": draft["draft_id"],
                "填写人": draft.get("filled_by", ""),
                "预检报告编号": report["report_id"],
                "预检回执号": receipt["receipt_id"],
                "模板版本ID": version_ref["template_version_id"],
                "模板版本": version_ref["version"],
                "模板内容哈希": version_ref["content_hash"],
                "提交正文哈希": report["submitted_body"]["hash"],
                "登记幂等键": idempotency_key,
                "风险结论": report["verdict"],
                "条款风险数": report["issue_summary"]["clause_risks"],
                "缺值数": report["issue_summary"]["missing_key_values"],
                "证据依据": evidence_basis,
                "法务复核": legal_review or {},
            },
        }
        return ContractService().create_prechecked_contract(
            values=values, status=status, abnormal=abnormal
        )

    def list_registrations(self) -> list[dict[str, Any]]:
        return self.repo.list_registrations()

    def list_attempts(self, draft_id: str | None = None) -> list[dict[str, Any]]:
        return self.repo.list_attempts(draft_id)


def _bump_version(version: str) -> str:
    import re

    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", version.strip())
    if not m:
        return f"{version}-r2"
    major, minor = int(m.group(1)), int(m.group(2))
    return f"v{major}.{minor + 1}"


precheck_service = PrecheckService()
