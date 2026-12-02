"""合同登记领域服务：支持基于模板创建、与条款扫描和版本比对联动。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ContractService(BaseModuleService):
    MODULE = "contract"
    ENTITY = "合同"
    OPERATION_TERM = "登记合同"
    LIST_FIELDS = ["合同名称", "签约主体", "合同金额", "签署日期", "登记编号", "负责人", "生效版本", "备注说明", "基于模板"]
    REQUIRED_FIELDS = ["合同名称", "签约主体", "合同金额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记合同": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing

        # 如果指定了模板ID，从模板复制字段
        template_id = values.get("基于模板")
        if template_id:
            template_rows = store.rows("template")
            for tmpl in template_rows:
                if str(tmpl.get("id")) == str(template_id):
                    entry["模板名称"] = tmpl.get("模板名称", "")
                    entry["备注说明"] = f"基于模板「{tmpl.get('模板名称', '')}」创建"
                    break

        # 基于模板的合同标记为已确认
        if template_id:
            entry["status"] = "已确认"
            entry["pending"] = False

        return entry, []

    def create_from_template(self, template_id: int, contract_name: str, party: str, amount: float) -> dict[str, Any] | None:
        """从模板创建合同。"""
        from app.store import store

        tmpl = store.find("template", template_id)
        if tmpl is None:
            return None
        values = {
            "合同名称": contract_name,
            "签约主体": party,
            "合同金额": amount,
            "基于模板": str(template_id),
        }
        entry_result, missing = self.create_entry(values)
        if entry_result is None:
            return None
        return entry_result

    def create_prechecked_contract(
        self,
        *,
        values: dict[str, Any],
        status: str,
        abnormal: bool,
    ) -> dict[str, Any]:
        """凭模板实例风险报告与回执登记合同（预检子系统调用）。

        与通用 ``_create_entry`` 不同：状态由预检闸门决定（PASS→已确认；
        法务确认接受条款风险→待确认），并保留完整证据链字段 ``_precheck``。
        """
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            }
            for field in self.LIST_FIELDS:
                entry[field] = values.get(field, "")
            precheck = values.get("_precheck")
            if isinstance(precheck, dict):
                entry["_precheck"] = precheck
                # 把关键证据平铺到行上，便于通用列表与法务回查直接检索。
                entry["预检报告编号"] = precheck.get("预检报告编号", "")
                entry["预检回执号"] = precheck.get("预检回执号", "")
                entry["模板版本ID"] = precheck.get("模板版本ID", "")
                entry["登记幂等键"] = precheck.get("登记幂等键", "")
                entry["风险结论"] = precheck.get("风险结论", "")
            entry["status"] = status
            entry["pending"] = status not in ("已确认", self.STATUS_ORDER[-1])
            entry["abnormal"] = abnormal
            rows.append(entry)
            return entry

    # 与 compare 联动：返回当前合同的版本信息供比对
    def get_contract_versions(self) -> list[dict[str, Any]]:
        """返回所有已确认合同的版本列表，供版本比对模块使用。"""
        rows = store.rows(self.MODULE)
        return [
            {"id": row["id"], "name": row.get("合同名称", ""), "party": row.get("签约主体", ""),
             "version": row.get("生效版本", ""), "date": row.get("签署日期", "")}
            for row in rows if row.get("status") == "已确认"
        ]
