"""模板实例责任预检业务测试。

覆盖任务要求的关键规则：
- 说明栏推荐上限（提示）与正文实际变量分离；
- 待填占位（缺值待补）与合同明确约定空缺（条款风险）分类；
- 报告/回执锁定实际模板版本与提交正文，新旧版本同名变量不串源；
- 缺值禁止登记；条款风险须法务复核；
- 回执密封证据在模板原文不可读时可复用，证据被篡改/正文变更则挂待核原因；
- 幂等重发只登记一份合同；旧内容恢复后可交叉核对。
"""
from __future__ import annotations

import os

import pytest

os.environ["WORKBENCH_DB"] = "runtime/test_workbench.sqlite3"

pytestmark = pytest.mark.usefixtures("clean_db")

V1 = "TPL-LIAB-CAP::v1.0"
V2 = "TPL-LIAB-CAP::v2.0"


def _svc():
    from app.precheck.service import PrecheckService

    return PrecheckService()


def _full_values(term=25, amount=800000, scope="包括直接损失及合理维权费用"):
    return {"赔偿期限": term, "赔偿上限金额": amount, "赔偿范围": scope}


def _make_draft(svc, draft_id, version_id=V1, values=None, **extra):
    payload = {
        "draft_id": draft_id,
        "title": f"测试草稿-{draft_id}",
        "filled_by": "甲",
        "party": "测试签约公司",
        "amount": 5_000_000,
        "template_version_id": version_id,
        "values": values if values is not None else _full_values(),
    }
    payload.update(extra)
    return svc.create_draft(payload)


# --------------------------------------------------------------- 1. 双期限来源
def test_seed_old_template_separates_guidance_cap_and_body_variable():
    svc = _svc()
    v1 = svc.get_version(V1)
    cap = next(g for g in v1["guidance"] if g["key"] == "赔偿期限")
    assert cap["recommended_max"] == 30 and cap["unit"] == "天"
    assert "填写提示" in cap["nature"]
    assert "30" in cap["source_text"]
    body = v1["body_template"]
    assert "{{赔偿期限}}" in body and "{{赔偿上限金额}}" in body
    c1 = next(c for c in v1["clauses"] if c["clause_id"] == "C1")
    assert "赔偿期限按 {{赔偿期限}} 天计算" in c1["text"]
    # 说明栏原文与正文是两份不同文本
    assert cap["source_text"] not in body


# ------------------------------------------------- 2. 甲 25 天：通过+密封回执
def test_jia_25_days_under_cap30_passes_with_sealed_receipt():
    svc = _svc()
    _make_draft(svc, "DRF-JIA-25", values=_full_values(term=25))
    receipt = svc.run_precheck("DRF-JIA-25", actor="法务-张")
    report = receipt["report"]
    assert report["verdict"] == "PASS"
    assert report["registration_decision"] == "ALLOW"
    assert report["findings"] == []
    cap_check = next(c for c in report["cap_checks"] if c["key"] == "赔偿期限")
    assert (cap_check["actual"], cap_check["guidance_recommended_max"], cap_check["result"]) == (
        25.0,
        30.0,
        "within_cap",
    )
    # 报告引用实际创建的旧版模板与提交正文
    assert report["template_ref"]["template_version_id"] == V1
    assert report["template_ref"]["content_hash"] == svc.get_version(V1)["content_hash"]
    assert report["submitted_body"]["hash"] == receipt["submitted_body_hash"]
    assert "赔偿期限按 25 天计算" in report["submitted_body"]["text"]
    # 回执带印章且可自验
    evidence = svc.verify_evidence(receipt, svc.get_draft("DRF-JIA-25"))
    assert evidence["evidence_ok"] is True
    assert evidence["checks"]["seal_valid"] is True


# --------------------------------------------- 3. 中断后可从原草稿找回回执
def test_receipt_survives_interruption_and_is_recoverable_from_draft():
    svc = _svc()
    _make_draft(svc, "DRF-RECOVER", values=_full_values(term=25))
    receipt = svc.run_precheck("DRF-RECOVER")
    # 模拟“回执生成后响应中断”：客户端没拿到响应，只能按草稿找回
    recovered = svc.receipts_for_draft("DRF-RECOVER")
    assert len(recovered) == 1
    assert recovered[0]["receipt_id"] == receipt["receipt_id"]
    by_report = svc.get_report(receipt["report_id"])
    assert by_report["report_id"] == receipt["report_id"]
    assert by_report["draft_ref"]["draft_id"] == "DRF-RECOVER"
    draft = svc.get_draft("DRF-RECOVER")
    assert draft["last_receipt_id"] == receipt["receipt_id"]
    assert draft["submitted_body"]  # 已填正文仍在


# --------------------------------- 4. 负责人更正上限：产生 v2 且旧版不变
def test_owner_correction_creates_v2_cap60_and_keeps_v1_immutable():
    svc = _svc()
    v1_before = svc.get_version(V1)
    v2 = svc.correct_guidance(
        template_code="TPL-LIAB-CAP",
        corrections={"赔偿期限": {"recommended_max": 60}},
        actor="陈负责人",
        note="更正赔偿期限推荐上限 30→60",
        new_version="v2.0",
    )
    assert v2["version_id"] == V2
    cap2 = next(g for g in v2["guidance"] if g["key"] == "赔偿期限")
    assert cap2["recommended_max"] == 60
    # 同名变量仍在新模板正文
    assert "{{赔偿期限}}" in v2["body_template"]
    # 旧版哈希与说明保持 30 天不变
    v1_after = svc.get_version(V1)
    assert v1_after["content_hash"] == v1_before["content_hash"]
    cap1 = next(g for g in v1_after["guidance"] if g["key"] == "赔偿期限")
    assert cap1["recommended_max"] == 30
    assert v1_after["body_template"] == v1_before["body_template"]


# ----------------------------- 5. 旧模板不可读时凭密封旧证据登记 + 幂等重发
def test_register_with_sealed_evidence_when_old_template_unreadable_and_idempotent():
    from app.store import store

    svc = _svc()
    _make_draft(svc, "DRF-JIA", values=_full_values(term=25))
    receipt = svc.run_precheck("DRF-JIA")
    svc.set_content_readable(V1, False, reason="旧版模板原文暂时不可读", actor="演练")

    result = svc.register_from_draft("DRF-JIA", idempotency_key="REG-JIA-SAME-1", registrant="张法务")
    assert result["ok"] is True
    assert result["replay"] is False
    assert result["gate"] == "REGISTERED"
    assert result["evidence"]["crosscheck"] == "skipped_unreadable"
    assert result["evidence"]["basis"] == "sealed_old_precheck_evidence_snapshot"
    contract_id = result["contract"]["id"]
    assert result["contract"]["status"] == "已确认"
    assert result["contract"]["_precheck"]["预检回执号"] == receipt["receipt_id"]
    assert result["contract"]["_precheck"]["模板版本ID"] == V1

    # 同一提交重发（此时旧模板仍不可读）：回放同一合同
    replay = svc.register_from_draft("DRF-JIA", idempotency_key="REG-JIA-SAME-1")
    assert replay["ok"] is True and replay["replay"] is True
    assert replay["contract"]["id"] == contract_id

    # 旧内容恢复后再次重发同一提交：仍然只登记一份
    svc.set_content_readable(V1, True, reason="旧内容恢复", actor="演练")
    replay2 = svc.register_from_draft("DRF-JIA", idempotency_key="REG-JIA-SAME-1")
    assert replay2["replay"] is True
    assert replay2["contract"]["id"] == contract_id

    marked = [
        c for c in store.rows("contract")
        if c.get("登记幂等键") == "REG-JIA-SAME-1"
    ]
    assert len(marked) == 1
    regs = svc.list_registrations()
    assert sum(1 for r in regs if r["idempotency_key"] == "REG-JIA-SAME-1") == 1
    attempts = svc.list_attempts("DRF-JIA")
    outcomes = [a["outcome"] for a in attempts]
    assert outcomes.count("registered") == 1
    assert outcomes.count("replayed") == 2


# ----------------------------- 6. 证据被篡改：保留正文并挂待核原因，不登记
def test_tampered_evidence_holds_draft_with_pending_reason():
    svc = _svc()
    _make_draft(svc, "DRF-TAMP", values=_full_values(term=28))
    receipt = svc.run_precheck("DRF-TAMP")
    rid = receipt["receipt_id"]
    svc.set_content_readable(V1, False)

    def _mutate(report):
        report["verdict"] = "MISSING"
        report["decision"] = "BLOCK_MISSING"

    from app.precheck.repository import precheck_repo

    precheck_repo.tamper_receipt_report(rid, _mutate)

    result = svc.register_from_draft("DRF-TAMP", idempotency_key="REG-TAMP")
    assert result["ok"] is False
    assert result["gate"] == "EVIDENCE_UNVERIFIABLE"
    assert any("哈希不一致" in r for r in result["evidence"]["reasons"])
    draft = svc.get_draft("DRF-TAMP")
    assert "赔偿期限按 28 天计算" in draft["submitted_body"]  # 已填正文保留
    assert draft["hold_reason"] and "待核原因" in draft["hold_reason"]
    from app.store import store

    assert not [c for c in store.rows("contract") if c.get("登记幂等键") == "REG-TAMP"]


# --------------------------------- 7. 缺值待补：明确标明且禁止登记
def test_missing_key_variables_marked_pending_and_registration_blocked():
    svc = _svc()
    # 只填期限，赔偿上限金额与赔偿范围都空着；同一条 C1 下两个关键变量待补
    _make_draft(
        svc,
        "DRF-MISS",
        values={"赔偿期限": 20},
    )
    receipt = svc.run_precheck("DRF-MISS")
    report = receipt["report"]
    assert report["verdict"] == "MISSING"
    assert report["registration_decision"] == "BLOCK_MISSING"
    keys = {m["key"] for m in report["missing_key_variables"]}
    assert {"赔偿上限金额", "赔偿范围"} <= keys
    assert all(f["category"] == "missing_value" and f["blocker"] for f in report["findings"])
    # 报告中能定位到同一条条款
    assert all(f["clause_id"] == "C1" for f in report["findings"])

    result = svc.register_from_draft("DRF-MISS", idempotency_key="REG-MISS")
    assert result["ok"] is False
    assert result["gate"] == "BLOCK_MISSING"
    from app.store import store

    assert not [c for c in store.rows("contract") if c.get("登记幂等键") == "REG-MISS"]
    draft = svc.get_draft("DRF-MISS")
    assert draft["status"] == "登记受阻" and "待补" in (draft["hold_reason"] or "")


# ----------------------------- 8. 旧模板草稿填 45：超 30 提示风险且引用旧版来源
def test_old_template_draft_45_flags_over_cap_and_cites_v1_source():
    svc = _svc()
    svc.correct_guidance(
        template_code="TPL-LIAB-CAP",
        corrections={"赔偿期限": {"recommended_max": 60}},
        new_version="v2.0",
    )
    _make_draft(svc, "DRF-OLD45", V1, values=_full_values(term=45, amount=600000))
    receipt = svc.run_precheck("DRF-OLD45")
    report = receipt["report"]
    assert report["verdict"] == "CLAUSE_RISK"
    over = [f for f in report["findings"] if f["category"] == "clause_over_cap"]
    assert len(over) == 1
    f = over[0]
    assert f["evidence"]["body_value"] == 45
    assert f["evidence"]["guidance_max"] == 30
    assert f["evidence"]["source_template_version_id"] == V1
    assert f["evidence"]["source_content_hash"] == svc.get_version(V1)["content_hash"]
    assert "45" in f["evidence"]["body_excerpt"]
    assert "30" in f["evidence"]["guidance_excerpt"]
    # 不得引用新模板 v2 的 60 天说明
    assert V2 not in json_dumps(report)
    assert "推荐上限 60" not in json_dumps(report)
    # 缺值与条款风险分类计数清晰
    assert report["issue_summary"]["missing_key_values"] == 0
    assert report["issue_summary"]["over_cap"] == 1


# ----------------------------- 9. 新模板草稿填 45：对 60 不超，引用 v2 来源
def test_new_template_draft_45_within_cap60_and_cites_v2_source():
    svc = _svc()
    svc.correct_guidance(
        template_code="TPL-LIAB-CAP",
        corrections={"赔偿期限": {"recommended_max": 60}},
        new_version="v2.0",
    )
    _make_draft(svc, "DRF-NEW45", V2, values=_full_values(term=45, amount=600000))
    receipt = svc.run_precheck("DRF-NEW45")
    report = receipt["report"]
    assert report["verdict"] == "PASS"
    assert [f for f in report["findings"] if f["category"] == "clause_over_cap"] == []
    check = next(c for c in report["cap_checks"] if c["key"] == "赔偿期限")
    assert (check["actual"], check["guidance_recommended_max"], check["result"]) == (
        45.0,
        60.0,
        "within_cap",
    )
    assert report["template_ref"]["template_version_id"] == V2
    assert report["template_ref"]["content_hash"] == svc.get_version(V2)["content_hash"]
    assert "60" in check["guidance_source_text"]
    assert V1 not in json_dumps(report)


# ----------------------------- 10. 明确约定空缺 vs 待填占位 分类
def test_explicit_gap_is_clause_risk_not_missing_value():
    svc = _svc()
    gap_value = "双方明确约定：赔偿范围及损失计算方式暂不在本正文约定，由双方另行签订补充协议确定"
    _make_draft(svc, "DRF-GAP", values=_full_values(term=25, scope=gap_value))
    receipt = svc.run_precheck("DRF-GAP")
    report = receipt["report"]
    assert report["verdict"] == "CLAUSE_RISK"
    gap = [f for f in report["findings"] if f["category"] == "clause_explicit_gap"]
    assert len(gap) == 1 and gap[0]["severity"] == "高风险"
    assert report["missing_key_variables"] == []
    analysis = next(p for p in report["placeholder_analysis"] if p["key"] == "赔偿范围")
    assert analysis["state"] == "explicit_gap"
    # 未做法务复核不得登记
    blocked = svc.register_from_draft("DRF-GAP", idempotency_key="REG-GAP")
    assert blocked["ok"] is False and blocked["gate"] == "RISK_REVIEW"
    # 法务回查并确认接受风险后，可登记为待确认合同并附报告
    accepted = svc.register_from_draft(
        "DRF-GAP",
        idempotency_key="REG-GAP-REVIEW",
        legal_review={"reviewer": "张法务", "decision": "accept_risk", "note": "已知悉明确空缺，转补充协议"},
    )
    assert accepted["ok"] is True
    assert accepted["contract"]["status"] == "待确认"
    assert accepted["contract"]["abnormal"] is True
    assert accepted["contract"]["_precheck"]["风险结论"] == "CLAUSE_RISK"


# ----------------------------- 11. 跨草稿/跨版本证据不得混用
def test_cross_draft_receipt_rejected():
    svc = _svc()
    _make_draft(svc, "DRF-A", values=_full_values(term=25))
    _make_draft(svc, "DRF-B", values=_full_values(term=26))
    receipt_a = svc.run_precheck("DRF-A")
    with pytest.raises(Exception, match="不属于该草稿"):
        svc.register_from_draft("DRF-B", receipt_id=receipt_a["receipt_id"], idempotency_key="K-CROSS")


def json_dumps(obj) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False)
