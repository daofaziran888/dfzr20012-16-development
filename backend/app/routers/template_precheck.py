"""模板实例责任预检接口：版本、草稿、预检回执、证据核验与闸门登记。

路由前缀 ``/api/template-precheck`` 必须先于通用资源路由注册，
否则 ``/api/template-precheck/drafts`` 会被 ``/api/{module}/{entry_id}`` 抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.precheck.service import PrecheckError, precheck_service

router = APIRouter(prefix="/api/template-precheck", tags=["模板实例责任预检"])


class DraftCreatePayload(BaseModel):
    draft_id: str | None = None
    draft_no: str | None = None
    title: str
    filled_by: str | None = ""
    party: str | None = ""
    amount: float | str | None = None
    template_version_id: str
    values: dict[str, Any] = Field(default_factory=dict)
    submitted_body: str | None = None


class PrecheckPayload(BaseModel):
    actor: str | None = "法务-责任预检"
    # 演练注入：回执落库后让响应在返回途中“中断”（服务端提交后返回 503）。
    interrupt_after_receipt: bool = False


class RegisterPayload(BaseModel):
    receipt_id: str | None = None
    idempotency_key: str | None = None
    registrant: str | None = "张法务"
    legal_review: dict[str, Any] | None = None


class GuidanceCorrectionPayload(BaseModel):
    corrections: dict[str, dict[str, Any]]
    actor: str | None = "陈负责人"
    note: str | None = None
    new_version: str | None = None


class ContentAvailabilityPayload(BaseModel):
    template_version_id: str
    readable: bool
    reason: str | None = None
    actor: str | None = "演练控制"


@router.get("")
def subsystem_info() -> dict[str, Any]:
    return {
        "ok": True,
        "module": "template-instance-precheck",
        "description": "模板条款正文责任预检：区分待填占位与明确约定空缺，产出可复核风险报告与密封回执，凭报告闸门登记合同。",
        "endpoints": [
            "GET /api/template-precheck/versions",
            "POST /api/template-precheck/template-families/{code}/correct-guidance",
            "POST /api/template-precheck/content-availability",
            "GET/POST /api/template-precheck/drafts",
            "POST /api/template-precheck/drafts/{draft_id}/precheck",
            "GET /api/template-precheck/drafts/{draft_id}/receipts",
            "GET /api/template-precheck/receipts/{receipt_id}",
            "GET /api/template-precheck/reports/{report_id}",
            "POST /api/template-precheck/drafts/{draft_id}/register",
            "GET /api/template-precheck/registrations",
            "GET /api/template-precheck/register-attempts",
        ],
    }


@router.get("/versions")
def list_versions(template_code: str | None = None) -> dict[str, Any]:
    versions = precheck_service.list_versions(template_code)
    return {"ok": True, "items": versions, "total": len(versions)}


@router.get("/versions/{version_id:path}")
def get_version(version_id: str) -> dict[str, Any]:
    try:
        return {"ok": True, "item": precheck_service.get_version(version_id)}
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/template-families/{template_code}/correct-guidance")
def correct_guidance(template_code: str, payload: GuidanceCorrectionPayload) -> dict[str, Any]:
    try:
        version = precheck_service.correct_guidance(
            template_code=template_code,
            corrections=payload.corrections,
            actor=payload.actor or "模板负责人",
            note=payload.note,
            new_version=payload.new_version,
        )
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "message": f"模板说明已更正并发布新版本 {version['version']}（旧版本保持不变）", "item": version}


@router.post("/content-availability")
def set_content_availability(payload: ContentAvailabilityPayload) -> dict[str, Any]:
    try:
        version = precheck_service.set_content_readable(
            payload.template_version_id,
            payload.readable,
            reason=payload.reason,
            actor=payload.actor or "演练控制",
        )
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "ok": True,
        "message": "模板原文已恢复可读" if payload.readable else "模板原文已标记为暂时不可读（仅可凭密封旧证据办理）",
        "item": version,
    }


@router.get("/drafts")
def list_drafts() -> dict[str, Any]:
    drafts = precheck_service.list_drafts()
    return {"ok": True, "items": drafts, "total": len(drafts)}


@router.post("/drafts")
def create_draft(payload: DraftCreatePayload) -> dict[str, Any]:
    try:
        draft = precheck_service.create_draft(payload.model_dump())
    except PrecheckError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "message": f"合同实例草稿 {draft['draft_id']} 已创建，正文已按绑定模板版本生成", "item": draft}


@router.get("/drafts/{draft_id}")
def get_draft(draft_id: str) -> dict[str, Any]:
    try:
        return {"ok": True, "item": precheck_service.get_draft(draft_id)}
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/drafts/{draft_id}/precheck")
def run_precheck(draft_id: str, payload: PrecheckPayload) -> dict[str, Any]:
    try:
        receipt = precheck_service.run_precheck(draft_id, actor=payload.actor or "法务-责任预检")
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if payload.interrupt_after_receipt:
        # 回执与报告已经在服务层提交落库；此处模拟“回执生成后响应中断”。
        # 客户端应转而通过 GET /drafts/{id}/receipts 从原草稿找回回执继续办理。
        raise HTTPException(
            status_code=503,
            detail={
                "code": "RESPONSE_INTERRUPTED_AFTER_RECEIPT",
                "message": "预检回执已生成并持久化，但报告响应在返回途中中断；请从原草稿找回回执。",
                "draft_id": draft_id,
                "receipt_id": receipt["receipt_id"],
            },
        )
    return {"ok": True, "message": "模板实例责任预检完成，风险报告与回执已生成", "receipt": receipt}


@router.get("/drafts/{draft_id}/receipts")
def receipts_for_draft(draft_id: str) -> dict[str, Any]:
    try:
        receipts = precheck_service.receipts_for_draft(draft_id)
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "items": receipts, "total": len(receipts)}


@router.get("/receipts/{receipt_id}")
def get_receipt(receipt_id: str) -> dict[str, Any]:
    try:
        return {"ok": True, "item": precheck_service.get_receipt(receipt_id)}
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/reports/{report_id}")
def get_report(report_id: str) -> dict[str, Any]:
    try:
        return {"ok": True, "item": precheck_service.get_report(report_id)}
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/drafts/{draft_id}/register")
def register_draft(draft_id: str, payload: RegisterPayload) -> dict[str, Any]:
    try:
        result = precheck_service.register_from_draft(
            draft_id,
            receipt_id=payload.receipt_id,
            idempotency_key=payload.idempotency_key,
            registrant=payload.registrant or "张法务",
            legal_review=payload.legal_review,
        )
    except PrecheckError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    # 业务闸门结论（缺值/条款风险/证据待核/幂等回放）放在响应体中，ok 明确表示是否登记成功。
    return result


@router.get("/registrations")
def list_registrations() -> dict[str, Any]:
    items = precheck_service.list_registrations()
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/register-attempts")
def list_attempts(draft_id: str | None = None) -> dict[str, Any]:
    items = precheck_service.list_attempts(draft_id)
    return {"ok": True, "items": items, "total": len(items)}
