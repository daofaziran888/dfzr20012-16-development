"""演练与示例用的模板族种子数据。

核心设计：同一个「赔偿期限」概念在模板里出现两次——
- ``guidance``（模板说明栏）：``recommended_max=30`` 天，性质是*填写提示/推荐上限*；
- ``clauses``（条款正文）：``{{赔偿期限}}`` 是*实际合同变量*，由起草人填写并进入提交正文。

负责人更正说明上限时会生成**新的不可变版本 v2.0（60 天）**，旧版 v1.0（30 天）
内容与哈希保持不变；旧实例的报告永远引用它创建时绑定的版本，不会被新模板同名说明污染。
"""
from __future__ import annotations

from typing import Any

TEMPLATE_CODE = "TPL-LIAB-CAP"
TEMPLATE_NAME = "赔偿责任期限与上限标准模板"
TEMPLATE_OWNER = "陈负责人"

# 说明栏：仅为填写提示。source_text 是说明栏原文，报告会原样引用并标注其性质。
GUIDANCE_V1: list[dict[str, Any]] = [
    {
        "key": "赔偿期限",
        "label": "赔偿期限",
        "location": "模板说明栏",
        "recommended_max": 30,
        "unit": "天",
        "nature": "填写提示：说明栏期限是推荐上限，不是合同条款；正文以实际填写并提交的变量值为准。",
        "source_text": (
            "【模板说明栏·填写提示】赔偿期限：推荐上限 30 天（仅供起草填写参考；"
            "合同正文以第1条「赔偿期限」变量的实际约定为准，正文已明确且超过本上限的须提示风险）。"
        ),
    },
    {
        "key": "赔偿上限金额",
        "label": "赔偿上限金额",
        "location": "模板说明栏",
        "required": True,
        "unit": "元",
        "nature": "关键变量提示：第1条赔偿上限金额必须填写具体数额，同一条下不得留空。",
        "source_text": (
            "【模板说明栏·填写提示】赔偿上限金额：按项目实际风险情况填写具体金额（关键变量，"
            "与赔偿期限同属第1条责任限制，未填写须标明待补）。"
        ),
    },
]

# 条款正文：实际合同条款，含占位变量。
CLAUSES_V1: list[dict[str, Any]] = [
    {
        "clause_id": "C1",
        "title": "第1条 赔偿责任与上限",
        "text": (
            "第1条 赔偿责任与上限\n"
            "1.1 除故意或重大过失外，任何一方就本合同项下违约行为向另一方承担赔偿责任的，"
            "赔偿期限按 {{赔偿期限}} 天计算，自违约行为发生之日起算。\n"
            "1.2 赔偿上限金额为人民币 {{赔偿上限金额}} 元；超过该上限的赔偿请求，"
            "另一方有权依据本条予以限制。\n"
            "1.3 赔偿范围包括因违约造成的直接损失及合理维权费用；赔偿范围的具体口径为：{{赔偿范围}}。"
        ),
    },
    {
        "clause_id": "C2",
        "title": "第2条 提示与效力",
        "text": (
            "第2条 提示与效力\n"
            "2.1 本模板说明栏中的期限、金额仅为填写提示，不构成合同条款；"
            "合同权利义务以本正文提交后的实际约定为准。\n"
            "2.2 本模板条款经负责人审核发布；基于本模板登记合同前，须通过模板实例责任预检。"
        ),
    },
]

# 占位规则：区分「尚待填写的变量」与「合同中明确约定的空缺」。
# kind=fill 的槽位若提交值命中 gap_patterns（如“另行约定”），说明当事人在正文中
# 明确留下了约定空缺，归为条款风险；若槽位仍为空/保留 {{标记}}，则归为缺值待补。
PLACEHOLDERS_V1: list[dict[str, Any]] = [
    {
        "key": "赔偿期限",
        "label": "赔偿期限（正文实际合同变量）",
        "kind": "fill",
        "required": True,
        "value_type": "number",
        "unit": "天",
        "clause_id": "C1",
        "guidance_key": "赔偿期限",
    },
    {
        "key": "赔偿上限金额",
        "label": "赔偿上限金额",
        "kind": "fill",
        "required": True,
        "value_type": "number",
        "unit": "元",
        "clause_id": "C1",
        "guidance_key": "赔偿上限金额",
    },
    {
        "key": "赔偿范围",
        "label": "赔偿范围口径",
        "kind": "fill",
        "required": True,
        "value_type": "text",
        "clause_id": "C1",
        "gap_patterns": [
            "另行约定",
            "另行签订",
            "另行书面",
            "明确约定",
            "明确空缺",
            "不作约定",
            "不予约定",
            "暂不约定",
            "待补充协议",
            "双方另行",
        ],
    },
]

BODY_TEMPLATE_V1 = "\n\n".join(clause["text"] for clause in CLAUSES_V1)

SEED_VERSION_V1: dict[str, Any] = {
    "version_id": f"{TEMPLATE_CODE}::v1.0",
    "template_code": TEMPLATE_CODE,
    "template_name": TEMPLATE_NAME,
    "version": "v1.0",
    "owner": TEMPLATE_OWNER,
    "released_at": "2026-10-15T09:00:00+08:00",
    "guidance": GUIDANCE_V1,
    "clauses": CLAUSES_V1,
    "placeholders": PLACEHOLDERS_V1,
    "body_template": BODY_TEMPLATE_V1,
    "correction_note": "旧版：说明栏赔偿期限推荐上限为 30 天。",
    "readable": True,
}
