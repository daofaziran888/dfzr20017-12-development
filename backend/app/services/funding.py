"""专项经费领域服务：核拨经费，依赖濒危评估等级确定优先级。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.business import get_endangerment_level, ENDANGER_FUNDING_MULTIPLIER, BASE_FUNDING, get_heritage_item_names
from app.store import store


class FundingService(BaseModuleService):
    MODULE = "funding"
    ENTITY = "经费拨付"
    OPERATION_TERM = "核拨经费"
    ACTION_HOLD = None
    LIST_FIELDS = ["拨款项目", "拨付金额", "用途说明", "拨付日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["拨款项目", "拨付金额", "用途说明"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"核拨经费": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 展期经营用款闸门：未凭已签订的展期授权核验单签订协议，不得核拨/领取。
        if action == "核拨经费":
            entry = store.find(self.MODULE, entry_id)
            if entry is not None:
                from app.services.extension import extension_funding_gate_for_entry
                blocked = extension_funding_gate_for_entry(entry)
                if blocked:
                    return None, blocked
        return super()._run_action(entry_id, action)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        project = values.get("拨款项目", "")
        if project and project not in get_heritage_item_names():
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[提醒：「{project}」未在已确认非遗项目中找到]").strip()

        # 根据濒危等级评估拨款合理性
        level = get_endangerment_level(project)
        if level:
            multiplier = ENDANGER_FUNDING_MULTIPLIER.get(level, 1.0)
            recommended = BASE_FUNDING * multiplier
            actual = float(values.get("拨付金额", 0) or 0)
            if actual > 0:
                if actual < recommended * 0.8:
                    values["备注说明"] = (values.get("备注说明", "") +
                                           f"[注意：拨款{actual}元低于建议金额{recommended}元({level}级)]").strip()
                elif actual > recommended * 1.5:
                    values["备注说明"] = (values.get("备注说明", "") +
                                           f"[注意：拨款{actual}元超出建议金额{recommended}元]").strip()

        return super()._create_entry(values)