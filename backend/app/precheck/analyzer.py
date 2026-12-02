"""模板条款正文责任预检分析器。

两类“空缺”严格分开：

1. 尚待填写的变量（``kind=fill`` 且值为空/正文仍保留 ``{{key}}`` 标记）
   → ``missing_value``（缺值·关键变量待补），报告 verdict=``MISSING``，禁止登记；
2. 合同正文中*明确约定的空缺*（已填文本命中“另行约定/不作约定/补充协议”等缺口措辞）
   → ``clause_explicit_gap``（条款风险·责任约定空缺），需法务复核，不属于缺值。

另外，说明栏的 ``recommended_max`` 只是填写提示；当提交正文把同一变量写成
明确数字且超过该上限时，产出 ``clause_over_cap``（条款风险），并同时引用
说明栏原文与正文原句，来源一律锁定在草稿绑定的那个模板版本快照上。
"""
from __future__ import annotations

import re
from typing import Any

from .repository import now_iso, new_id
from .security import sha256_text, sha256_canonical

VERDICT_PASS = "PASS"
VERDICT_CLAUSE_RISK = "CLAUSE_RISK"
VERDICT_MISSING = "MISSING"

DECISION_ALLOW = "ALLOW"
DECISION_RISK_REVIEW = "RISK_REVIEW"
DECISION_BLOCK_MISSING = "BLOCK_MISSING"

CATEGORY_MISSING = "missing_value"
CATEGORY_OVER_CAP = "clause_over_cap"
CATEGORY_EXPLIC_GAP = "clause_explicit_gap"


def render_body(body_template: str, values: dict[str, Any]) -> str:
    """用结构化变量值渲染正文；未提供的变量保留 ``{{key}}`` 标记，便于标出待补。"""
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        if key in values and values[key] is not None and str(values[key]).strip() != "":
            return str(values[key]).strip()
        return match.group(0)

    return re.sub(r"\{\{\s*([^{}]+?)\s*\}\}", _replace, body_template)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"[\n。；;]", text)
    return [p.strip() for p in parts if p.strip()]


def find_sentence(text: str, keyword: str) -> str:
    """返回包含关键词的原句（优先最短的命中片段），用于报告原文摘录。"""
    sentences = _split_sentences(text)
    hits = [s for s in sentences if keyword in s]
    if hits:
        return min(hits, key=len)
    # 退化：按行查找
    for line in text.splitlines():
        if keyword in line:
            return line.strip()
    return text.strip()[:120]


def parse_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group(0)) if match else None


def _clause_of(version: dict[str, Any], clause_id: str) -> dict[str, Any]:
    for clause in version.get("clauses", []):
        if clause.get("clause_id") == clause_id:
            return clause
    return {"clause_id": clause_id, "title": clause_id, "text": ""}


def analyze(
    *,
    draft: dict[str, Any],
    version: dict[str, Any],
    report_id: str | None = None,
) -> dict[str, Any]:
    """对一份草稿的提交正文执行预检，返回完整可复核报告（不含回执印章）。"""
    body = draft["submitted_body"]
    values = draft.get("values", {})
    body_hash = draft["body_hash"] or sha256_text(body)
    version_id = version["version_id"]

    guidance_by_key = {g["key"]: g for g in version.get("guidance", [])}
    findings: list[dict[str, Any]] = []
    placeholder_analysis: list[dict[str, Any]] = []
    cap_checks: list[dict[str, Any]] = []

    for rule in version.get("placeholders", []):
        key = rule["key"]
        label = rule.get("label", key)
        clause = _clause_of(version, rule.get("clause_id", ""))
        raw_value = values.get(key)
        has_value = raw_value is not None and str(raw_value).strip() != ""
        marker_left = re.search(r"\{\{\s*" + re.escape(key) + r"\s*\}\}", body) is not None

        # ---- 占位规则状态分类 -------------------------------------------------
        if not has_value or marker_left:
            state = "unresolved"
        elif rule.get("kind") == "gap" or _matches_gap_patterns(
            str(raw_value), rule.get("gap_patterns", [])
        ):
            state = "explicit_gap"
        elif rule.get("value_type") == "number" or parse_number(raw_value) is not None:
            state = "resolved_numeric"
        else:
            state = "resolved_text"

        placeholder_analysis.append(
            {
                "key": key,
                "label": label,
                "clause_id": clause.get("clause_id"),
                "clause_title": clause.get("title"),
                "rule_kind": rule.get("kind", "fill"),
                "required": bool(rule.get("required", True)),
                "value_type": rule.get("value_type", "text"),
                "submitted_value": raw_value,
                "state": state,
            }
        )

        # ---- 缺值：同一条下未填写的关键变量，标明待补 -------------------------
        if state == "unresolved" and rule.get("required", True):
            excerpt = find_sentence(body, "{{" + key + "}}")
            findings.append(
                {
                    "finding_id": f"F-MISS-{key}",
                    "category": CATEGORY_MISSING,
                    "category_label": "缺值·关键变量待补",
                    "severity": "待补",
                    "blocker": True,
                    "clause_id": clause.get("clause_id"),
                    "clause_title": clause.get("title"),
                    "variable_key": key,
                    "message": (
                        f"「{clause.get('title')}」下关键变量「{label}」（{key}）"
                        "尚未填写，正文仍保留占位标记；该变量须标明待补，"
                        "缺少关键值不得视为预检通过，不能据此办理合同登记。"
                    ),
                    "evidence": {
                        "body_excerpt": excerpt,
                        "unresolved_marker": "{{" + key + "}}",
                        "source_template_version_id": version_id,
                        "source_content_hash": version["content_hash"],
                    },
                    "action_hint": "退回起草人补全该关键变量后重新发起预检。",
                }
            )
            continue

        # ---- 明确约定的空缺：条款风险，而非缺值 -------------------------------
        if state == "explicit_gap":
            matched = _matched_patterns(str(raw_value), rule.get("gap_patterns", []))
            excerpt = find_sentence(body, str(raw_value).strip()[:8] or key)
            findings.append(
                {
                    "finding_id": f"F-GAP-{key}",
                    "category": CATEGORY_EXPLIC_GAP,
                    "category_label": "条款风险·合同明确约定的空缺",
                    "severity": "高风险",
                    "blocker": False,
                    "clause_id": clause.get("clause_id"),
                    "clause_title": clause.get("title"),
                    "variable_key": key,
                    "message": (
                        f"正文对「{label}」作出了明确的空缺约定（命中缺口表述："
                        f"{'、'.join(matched) or '另行约定'}）。这是合同里*明确约定的空缺*，"
                        "不是尚待填写的占位变量；该责任条款存在范围/上限约定不清风险，"
                        "须由法务回查条款本身并复核。"
                    ),
                    "evidence": {
                        "body_excerpt": excerpt,
                        "submitted_value": raw_value,
                        "matched_patterns": matched,
                        "source_template_version_id": version_id,
                        "source_content_hash": version["content_hash"],
                    },
                    "action_hint": "法务复核该明确空缺是否可接受，必要时要求补充协议或改写条款。",
                }
            )

        # ---- 说明栏推荐上限 vs 正文实际变量 -----------------------------------
        guidance = guidance_by_key.get(rule.get("guidance_key", key), guidance_by_key.get(key))
        if guidance and guidance.get("recommended_max") is not None and state in (
            "resolved_numeric",
            "resolved_text",
        ):
            actual = parse_number(raw_value)
            if actual is None:
                actual = parse_number(find_sentence(body, key))
            maximum = float(guidance["recommended_max"])
            unit = guidance.get("unit") or rule.get("unit") or ""
            check = {
                "key": key,
                "label": label,
                "actual": actual,
                "guidance_recommended_max": maximum,
                "unit": unit,
                "result": "within_cap" if (actual is not None and actual <= maximum) else "over_cap",
                "guidance_nature": guidance.get("nature", "填写提示"),
                "guidance_source_text": guidance.get("source_text", ""),
            }
            cap_checks.append(check)
            if actual is not None and actual > maximum:
                body_excerpt = find_sentence(body, key)
                findings.append(
                    {
                        "finding_id": f"F-CAP-{key}",
                        "category": CATEGORY_OVER_CAP,
                        "category_label": "条款风险·正文期限超出说明栏推荐上限",
                        "severity": "中风险",
                        "blocker": False,
                        "clause_id": clause.get("clause_id"),
                        "clause_title": clause.get("title"),
                        "variable_key": key,
                        "message": (
                            f"说明栏「{guidance.get('location', '模板说明栏')}」给出的{key}推荐上限为 "
                            f"{maximum:g}{unit}，该期限仅是填写提示；但提交正文已明确约定{key}为 "
                            f"{actual:g}{unit}，超出推荐上限 {actual - maximum:g}{unit}，"
                            "提示条款风险，须法务复核或退回调整。"
                        ),
                        "evidence": {
                            "body_excerpt": body_excerpt,
                            "body_value": actual,
                            "body_unit": unit,
                            "guidance_max": maximum,
                            "guidance_unit": unit,
                            "guidance_excerpt": guidance.get("source_text", ""),
                            "guidance_nature": guidance.get("nature", "填写提示"),
                            "source_template_version_id": version_id,
                            "source_content_hash": version["content_hash"],
                        },
                        "action_hint": (
                            f"法务核对正文第{clause.get('clause_id', '')}条实际变量；"
                            f"可要求起草人将{key}调整至 {maximum:g}{unit} 以内，"
                            "或由负责人正式修订模板说明/版本后再登记。"
                        ),
                    }
                )

    # ---- 汇总与裁决 ----------------------------------------------------------
    missing = [f for f in findings if f["category"] == CATEGORY_MISSING]
    clause_risks = [f for f in findings if f["category"] != CATEGORY_MISSING]
    if missing:
        verdict, decision = VERDICT_MISSING, DECISION_BLOCK_MISSING
        reason = (
            f"存在 {len(missing)} 个同一条下未填写的关键变量（待补）；"
            "缺少关键值不能视为预检通过，合同登记闸门关闭。"
        )
    elif clause_risks:
        verdict, decision = VERDICT_CLAUSE_RISK, DECISION_RISK_REVIEW
        kinds = sorted({f["category_label"] for f in clause_risks})
        reason = (
            f"关键变量已填齐，但正文存在 {len(clause_risks)} 项条款风险"
            f"（{'；'.join(kinds)}）；报告已锁定模板版本与提交正文，须法务复核确认后才可登记。"
        )
    else:
        verdict, decision = VERDICT_PASS, DECISION_ALLOW
        reason = "关键变量齐全，正文未发现超推荐上限或明确空缺等责任条款风险，预检通过，可凭回执登记。"

    report = {
        "report_id": report_id or new_id("RPT"),
        "generated_at": now_iso(),
        "schema": "template-instance-risk-report/v1",
        "draft_ref": {
            "draft_id": draft["draft_id"],
            "draft_no": draft.get("draft_no", ""),
            "title": draft.get("title", ""),
            "filled_by": draft.get("filled_by", ""),
            "party": draft.get("party", ""),
        },
        "template_ref": {
            "template_code": version["template_code"],
            "template_name": version["template_name"],
            "template_version_id": version_id,
            "version": version["version"],
            "owner": version.get("owner", ""),
            "released_at": version.get("released_at", ""),
            "content_hash": version["content_hash"],
            "source_basis": "draft_bound_immutable_template_version_snapshot",
            "note": "本报告只引用草稿实际绑定并创建的模板版本；不读取、不混用模板族其他版本的同名变量说明。",
        },
        "submitted_body": {
            "hash": body_hash,
            "text": body,
            "source_basis": "post_submission_body",
        },
        "guidance_snapshot": version.get("guidance", []),
        "cap_checks": cap_checks,
        "placeholder_analysis": placeholder_analysis,
        "findings": findings,
        "issue_summary": {
            "missing_key_values": len(missing),
            "clause_risks": len(clause_risks),
            "over_cap": sum(1 for f in findings if f["category"] == CATEGORY_OVER_CAP),
            "explicit_gap": sum(
                1 for f in findings if f["category"] == CATEGORY_EXPLIC_GAP
            ),
        },
        "missing_key_variables": [
            {
                "clause_id": f["clause_id"],
                "clause_title": f["clause_title"],
                "key": f["variable_key"],
                "label": next(
                    (p["label"] for p in placeholder_analysis if p["key"] == f["variable_key"]),
                    f["variable_key"],
                ),
            }
            for f in missing
        ],
        "verdict": verdict,
        "verdict_label": {
            VERDICT_PASS: "预检通过",
            VERDICT_CLAUSE_RISK: "存在条款风险（需法务复核）",
            VERDICT_MISSING: "关键值待补（预检不通过）",
        }[verdict],
        "registration_decision": decision,
        "decision_reason": reason,
    }
    report["report_hash"] = sha256_canonical({k: v for k, v in report.items() if k != "report_hash"})
    return report


def _matches_gap_patterns(value: str, patterns: list[str]) -> bool:
    return bool(value) and any(p in value for p in patterns)


def _matched_patterns(value: str, patterns: list[str]) -> list[str]:
    return [p for p in patterns if p in value]
