# 非遗文化传承保护平台

非遗传承人、保护单位和专家协作管理非遗项目申报、传承人认定、技艺记录、文化活动组织和濒危等级评估，确保每项非遗技艺得到系统性记录与活态传承。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 非遗项目 | `heritage_item` | 项目档案 | 项目名称、所属类别、申报地区 |
| 传承人名录 | `inheritor` | 传承人 | 姓名、代表技艺、传承谱系 |
| 技艺实录 | `skill_record` | 记录影像 | 关联项目、记录日期、记录形式 |
| 传习所 | `workshop` | 传习场所 | 场所名称、依托单位、学员容量 |
| 授徒记录 | `training` | 授徒台账 | 师傅姓名、徒弟姓名、传授技艺 |
| 展演活动 | `exhibition` | 活动方案 | 活动名称、展演形式、举办时间 |
| 田野调查 | `survey` | 调查报告 | 调查地点、调查对象、发现内容 |
| 濒危评估 | `endangerment` | 评估档案 | 评估项目、濒危等级、评估依据 |
| 专项经费 | `funding` | 经费拨付 | 拨款项目、拨付金额、用途说明 |
| 专家评审 | `audit` | 评审意见 | 评审项目、评审专家、评审结论 |
| 文献档案 | `documentation` | 文献条目 | 文献标题、文献类型、索引编号 |
| 修复保护 | `restoration` | 修复记录 | 修复对象、病害描述、修复方案 |
| 文创开发 | `product_dev` | 产品档案 | 产品名称、融入技艺、设计稿号 |
| 民俗节庆 | `festival` | 节庆安排 | 节庆名称、举办地点、时间安排 |
| 数字档案 | `digital_archive` | 数字化 | 源文件、格式转换、分辨率 |
| 合作交流 | `cooperation` | 合作协议 | 合作方、合作内容、签署日期 |
| 知识产权 | `rights` | 产权登记 | 权利类型、登记号、权利人 |
| 年度报告 | `annual_report` | 年报档案 | 报告年度、完成事项、资金使用 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 展期授权核验（知识产权 → 合作交流 → 专项经费）

针对「按到期日和权利类型查询展期可用产权登记」的专项流程，新增
`app/services/extension.py` 领域服务与 `app/routers/extension.py` 路由，
前端在知识产权页内嵌 `ExtensionVerifyPanel.vue`、在合作交流页内嵌
`ExtensionSignPanel.vue`，由 `WorkbenchView.vue` 按模块挂载。

业务规则：

- `GET /api/extension/available?约定日期=&权利类型=&权利人=` 只返回
  `已确认`（已核准）且同时满足日期覆盖、权利类型、权利人的登记；
  `保护期限 >= 约定日期` 即覆盖，**当天到期计入**（标记 `当天到期`），
  早一天为 `前一天已到期`（进入 `boundary.previous_day_expired`，不入选）。
- `POST /api/extension/sheets` 用勾选的**确切登记号**生成展期授权核验单
  （集合 `extension_sheet`），核验单保存登记号与期限快照；再次搜索、撤回其他
  产权都不会改变核验单的授权对象。请求体兼容 `{values: {...}}` 与扁平结构，
  登记号支持数组或分隔字符串，可选 `idempotency_key` 防重复建单。
- `POST /api/extension/sheets/{id}/submit` 让两项备选授权同时进入办理；
  `POST /api/extension/sheets/{id}/adopt`（或签订时带 `登记号`/`用途`）
  确定本轮实际批准的是 `现场展售`（登记号尾号 02 类）还是 `线上分发`（03 类），
  `GET /api/extension/sheets/{id}/approval` 可查询该结论。
- `POST /api/extension/sheets/{id}/sign` 凭核验单签订合作协议：协议写入
  `cooperation` 并携带 `展期核验单号 / 采用登记号 / 授权用途 / 采用期限`；
  签订按核验单与核验单号双重幂等，提交中断后重查原单、重复提交都只返回
  同一份有效协议，不会另办展期。
- `POST /api/extension/sheets/{id}/prepare`：现场展售对应 `筹备展位`，
  线上分发对应 `准备上传`，用途与动作不匹配会拒绝。
- `POST /api/extension/sheets/{id}/claim-fund`（以及通用经费动作
  `POST /api/funding/{id}/actions {"action":"核拨经费"}` 的展期经营用款闸门）：
  协议未签订时一律拒绝领取用款；同一张核验单的用款领取幂等。

兼容别名路径：`/api/extension-check`、`/api/extension_check`、`/api/renewal`、
`/api/rights/extension/...`、`/api/rights/extension-query` 等，以及
`/api/extension_sheet` 通用资源风格路径和 `.../actions` 统一动作分派。
种子数据内置「苏绣冬日展期计划」的 02 现场展售 / 03 线上分发双授权、
当天到期与前一天到期边界登记、合作方批准框架协议和一项草稿经营用款。
验收测试见 `backend/tests/test_extension.py`（15 个端到端用例）。
