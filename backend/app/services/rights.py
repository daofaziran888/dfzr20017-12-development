"""知识产权领域服务：登记非遗知识产权，关联合作协议。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class RightsService(BaseModuleService):
    MODULE = "rights"
    ENTITY = "产权登记"
    OPERATION_TERM = "登记产权"
    ACTION_HOLD = None
    LIST_FIELDS = ["权利类型", "登记号", "权利人", "保护期限", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["权利类型", "登记号", "权利人"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记产权": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def query_extendable(self, **kwargs: Any) -> dict[str, Any]:
        """按约定日期、权利类型、权利人查询可展期的已核准产权登记。

        领域实现位于 app.services.extension，核验单流程也在那里。
        """
        from app.services.extension import extension_service
        return extension_service.search_extendable(**kwargs)

    def create_extension_sheet(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """由勾选的确切登记号生成展期授权核验单（快照固化）。"""
        from app.services.extension import extension_service
        return extension_service.create_sheet({"values": values})

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        right_holder = values.get("权利人", "")
        if right_holder:
            # 检查权利人是否有确认的合作协议
            cooperation = [r for r in store.rows("cooperation")
                           if r.get("合作方") == right_holder and r.get("status") == "已确认"]
            if not cooperation:
                values["备注说明"] = (values.get("备注说明", "") +
                                       f"[提醒：权利人「{right_holder}」未在已确认合作协议中找到]").strip()
        return super()._create_entry(values)