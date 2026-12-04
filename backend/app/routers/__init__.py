"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

展期授权核验是跨知识产权/合作/经费的专项流程，拥有独立路由（含多组兼容别名），
必须在通用资源路由之前注册，避免 ``/api/{module}/{entry_id}`` 抢先匹配。
"""
from __future__ import annotations

from app.routers import resource, business, extension

# 供 main.py 按顺序注册的完整路由表：业务接口 -> 展期核验（主契约+别名）-> 通用资源。
ROUTER_LIST = [
    business.router,
    *extension.ALL_ROUTERS,
    resource.router,
]

# 保留旧的模块式引用：main 历史上按 [business, resource] 遍历 module.router。
ROUTERS = [business, extension, resource]
