# skill.md — DataWorks 批量入湖 Web 服务（自动优先 · 少人工 · 易理解）

> 本文件是编码助手的唯一契约。**产物格式**继承 demo（下游 DataWorks/数据库只认这个）；**交互与流程**按“最好用”重做，不再照搬老程序的中间步骤。

## 0. 新方案总纲（先读，避免做错）

- 产品定义：用户上传需求文档 → 后台自动跑完整个流水线 → 直接拿到「交付包」。用户只在系统不能替你做决定的地方花时间：看一眼推定值、改想改的字段、下载。全程不需要跑 SQL、不需要改 Excel 中间文件、不需要按步骤点按钮。
- 七条产品原则（冲突时以此裁决）：
  1. **自动优先**：规则能确定的绝不问用户；上传完就可以离开。
  2. **推定可见**：能推定就推定继续，但每个推定值都必须带「推定」标记与依据，可一键改。
  3. **绝不无谓阻塞**：非关键信息（工单号、project 是否已存在、数据源是否已建、白名单模糊命中、入湖环境/方式为空等）不阻止出包；只有无法确定「入哪张表」的行才不进包，并在交付包里列明原因。
  4. **结果先到手**：任何时刻都尽量给可用产物；修正后点一次「应用并重新生成」即刷新。
  5. **一张表管所有**：全部需求行（不是只有异常行）放进同一张 Excel 风格总表，可看、可查、可改、可筛。
  6. **说人话**：页面不暴露内部英文状态与字段名；问题按「发生了什么 / 为什么 / 怎么办」呈现；每个自动判定可解释。
  7. **下游契约不动**：`tables.cfg` 18 段、建表/视图 DDL、DI/合并节点 XML、zip 结构、申请单与 docx 版式仍与 demo 对齐（golden 测试保留）。

- 与老程序的取舍（“扭转老程序干扰”）：

| 老程序/旧版做法 | 新方案 |
| --- | --- |
| 必须用 DBeaver 跑 SQL 导出 `tables.cfg` 才能生成包 | 可经反向代理直接只读查询 MaxCompute 取数生成（来源 1）；系统等价聚合次之（来源 2）；cfg 上传只是兜底（来源 3） |
| 方案 xlsx 人工补 `初步方案` 再落库 | 规则自动出方案；总表直接改，改完一键重新生成 |
| 提工单前就要填工单号；每次一律生成全套开通申请单 | 先解析需求再判断开通（多数数据源已具备 → 不发申请单）；工单号提单后才有，默认不写、可事后登记追加；不卡任何阶段 |
| 只列异常行让用户补 | 全量行一张总表，推定/未生成高亮、筛选、批量处理 |
| 上传后还要点「生成 tables.cfg / 打包」 | 上传即自动跑到底，交付物自动就绪 |
| 一堆下载链接 | 交付物中心：在线预览 + 一键复制 + 按操作顺序分组的「交付包」zip + `00_操作指引.md` |
| 文件名不合正则就跳过、`.xls` 卡住 | 尽量识别（文件名/内容兜底、需求号推定）；真处理不了给中文指引，不影响其他文件 |
| 页面冒英文状态/字段名 | 全中文状态、阶段与问题描述，附术语小抄 |
| 产物目录沿用老 `output/时间戳/...` | 统一 `out/deliver/` 交付目录；zip 内结构保持契约 |

### 0.1 边界（不可越线）

- 内网本地 Python；不调用任何外部 LLM / 外部 API。唯一外部依赖：内网 ODPS **只读**查询（元数据 + 5.5 配置 SQL；pyodps，`options.sql.settings = {'odps.sql.hive.compatible':'true','odps.sql.submit.mode':'script'}`；endpoint `http://30.38.7.139/odps/api`、tunnel `http://30.38.7.139/tunnel`、project `cdm_gp20dmp_pub`；accessId/accessKey 只从环境变量读取，不硬编码）。
- 不写 ODPS、不提交建表/建视图/建任务、不调 DataWorks API、不代提交工单/审批、不自动建账号/网络/项目/数据源；周边能力只产出 zip / SQL / 申请单草稿。
- `demo/` 只作契约与 golden 基准（只读），运行期不依赖。
- 允许的 ODPS 只读操作包括元数据查询与 5.5 的只读配置查询（`SELECT`/`WITH`/`SET`）；任何 `INSERT/CREATE/DROP/ALTER` 等写操作仍禁止（代码内置只读 SQL 守卫）。
- 禁止生成：LLM client、prompt 模板、token 计费、峰谷调度、缓存命中统计、运行期模型调用代码。
- 开发期可用 DeepSeek V4 Flash 辅助写代码；非紧急大段重构尽量安排闲时；闲时规则不进入程序逻辑。

### 0.2 用户共识原则（已明确，优先级高于本文件其它描述）

1. **开通判断必须在解析需求文档之后**：只有解析出需求行（系统 / 库 / 表 / 环境）才知道是否需要新建数据源、项目空间、开通网络策略与账号、新建元数据采集任务。因此**不提供“仅准备申请单”的独立入口/任务**（首页工具箱里也没有）。
2. **工单号是提工单之后才生成的**：用户先拿系统生成的工单内容/申请单去公司工单系统提单，工单系统才给出申请号；事前无法知道、也不能要求提前填写。生成内容默认**不写工单号**；用户提单后回来登记，系统只在文案末尾追加（可后补、可跳过、不阻塞）。
3. **多数数据源已经建好**：项目空间、数据源、网络策略、只读账号、元数据采集任务大多数已存在。系统先判断（存在 / 已被湖内元数据覆盖 → 已具备），**默认不生成任何申请单**；仅对确实缺失（如 project 不存在）或用户勾选「需要申请」的项生成对应材料。
4. **cfg 文档不是唯一输入**：既然服务能经反向代理只读访问 MaxCompute（pyodps），可以直接查询 MaxCompute 获取数据作为生成包的来源（来源 1，首选）；系统等价聚合为来源 2；上传 cfg 文档仅为来源 3（兜底）。三者归一为 `TableCfgRow`，不改下游契约。

## 1. 技术栈固定（不讨论选型）

Python 3.11 + FastAPI + Jinja2 + pydantic + SQLite + openpyxl + xlsxwriter + python-docx + pyodps + zipfile + pytest。
单进程；后台任务用 `concurrent.futures.ThreadPoolExecutor`。
前端 = Jinja2 模板 + 原生 HTML/CSS/JS（`app/static/app.css`、`app/static/app.js`）；不用前端框架 / CDN，不引入 Redis、Celery、APScheduler、pandas。Excel 写计算好的值，不写公式。

## 2. 流水线与状态机（自动优先，无人工门禁）

上传后自动跑完 7 个内部阶段，全程不等用户输入；阶段幂等、可断点续跑：

```text
queued
  → parse       读取需求文档（多文件 / zip 解包 / 全部有效行）
  → validate    校验 + 自动推定（需求号 / 环境 / 方式 / 白名单 / project 存在性）
  → enrich      只读查询湖内元数据（两轮 + 缓存）
  → provision   判断开通事项（项目 / 数据源 / 网络 / 账号 / 元数据采集）；多数已具备 → 不生成申请单；仅缺失或勾选项按需生成（依赖 enrich 的元数据覆盖情况）
  → plan        规则生成方案（初步方案 / 定时 / 备注 / 预估容量）+ 行状态
  → assemble    生成入湖配置（来源：MaxCompute 只读直查 / 系统等价聚合 / 上传 cfg；未匹配元数据的行不进包并说明）
  → package     生成交付包（申请单 + 建表与视图.sql + DataWorks zip + 工单文案 + 变更说明 + 操作指引 + 待处理清单）
  → done（对外状态：review 或 ready）
```

- `queued` 只在入队瞬间存在，对外同 `processing` 显示（处理中 0%）。
- **对外只暴露 4 个状态**：
  - `processing` 处理中（带当前阶段中文文案 + 百分比）；
  - `review` 已生成（产物全部可用，但有 n 项推定 / m 行未生成，待复核）；
  - `ready` 已生成（全部就绪）；
  - `failed` 处理失败（原因 + 重试按钮）。
- **行状态**（总表徽标）：`ok` 自动完成；`assumed` 系统推定（黄，必带依据）；`skipped` 未生成（红，带原因 + 建议）；`edited` 用户改过（蓝）。`review_count = assumed + skipped`。
- **没有 needs_input 门禁**：任何阶段都不因缺信息暂停。用户修改后点「应用并重新生成」（`POST /tasks/{id}/regenerate`），服务端按改动字段算最早受影响阶段并重跑其后阶段：
  - 改需求字段（需求号 / 简称 / 库类型 / 库 / schema / 表名 / 时间戳 / 环境 / 方式）→ `validate` 起；
  - 改方案字段（初步方案 / 定时 / 备注 / 预估容量）→ `assemble` 起（秒级，不查 ODPS）；
  - 传 `refresh_metadata=true` → 绕过元数据缓存，从 `enrich` 起；
  - 改工单号 / 切换开通项「需要申请」→ 只更新文本类申请单与文案（工单号提单后才有，可随时后补），不重打 zip。
- 任务类型：`ingest`（主链路）、`view_merge`、`weekly_reextract`、`explore`（工具箱）。共用存储、后台线程与下载机制；工具箱任务同样“提交即出结果”。**没有独立的“仅开通”任务/入口**（开通判断必须先解析需求文档，见 0.2 共识 1）。
- 元数据按查询键缓存快照（记录查询时间）；同内容需求文档按 doc_hash 复用解析结果；同日重复运行产物确定（确定性 UUID / crontab）。
- 下游契约（不可变）：`PlanRow`（方案设计 27 列）、`TableCfgRow`（tables.cfg 18 段）、交付 zip 内 XML。方案设计 xlsx 只是导出视图。
- 行级定位键 `override_key = lower(req_no|system_abbr_name|source_table_name)`；用户修正持久化在 `data/{task_id}/rows/overrides.json`（含 skip / unskip 与任务级工单信息），重算时优先生效。

## 3. 数据来源与自动推定

| 来源 | 内容 |
| --- | --- |
| 需求文档解析（parse） | 需求号（优先文件名 `^([a-z0-9]+-\d{6}-\d{3})_Fr` 第 1 组，缺失走推定）；CIMS源系统中文名、CIMS英文简称、入湖环境、入湖方式、数据库类型、生产database或OB集群:OB租户名、生产schema、源表名、物理主键、时间戳字段、增量条件、生产主库ip:port、生产备库或副本ip:port、测试database或OB集群:OB租户名、测试schema、测试库ip:port、需求提出人、源端联系人、生产建表user、备注 |
| 元数据只读读取（enrich） | `dws_datalake_metadata_info`：上游是否存在、是否已入湖、是否有视图、物理主键 `pk_columns`、源数据量、湖内数据量、湖内表名预估、湖内视图名、当前最大分区、任务节点、上次完成时间、源系统名称、源端子公司、`average_physical_gb`；`dim_datalake_metadata_dtl_df`：表注释、列名/类型/注释、源表行数；CIMS 视图：`appsystem_name` |
| 自动推定（assumed） | 见下表；推定值一律在页面可见（黄标 + 依据），可改 |
| 用户修正（override） | 总表任意可编辑字段；持久化 `rows/overrides.json`，重算时优先生效 |
| 开通事项判断（provision，先判断后按需生成） | 解析需求后按系统/库判断：`exist_project('ods_{abbr}')` / `ods_{abbr}_secret_prod` 是否存在；该库是否已被湖内元数据覆盖（命中任何记录 → 数据源/网络/账号/元数据采集视为已具备）。**多数已具备，不生成申请单**；仅缺失（project 不存在）或用户勾选「需要申请」时生成环境申请单 / 只读账号 / 网络策略 / 数据源清单（含部署元数据采集任务）。工单号只做事后登记追加 |

**自动推定清单（不阻塞；每项都打 `assumed` 并在总表显示依据）**：

| 情形 | 系统怎么做 | 状态 |
| --- | --- | --- |
| 文件名不合需求号正则 | 文件名内找 `[a-z0-9]+-\d{6}-\d{3}`；仍无 → `REQ-{yyyymmdd}-{两位序号}` | assumed |
| `.xls` 旧格式 | 该文件跳过并提示“请另存为 .xlsx 后重新上传”；不影响其他文件 | 文件级 skipped |
| 入湖环境为空 / 无法识别 | 按“生产”(1) | assumed |
| 入湖方式为空 / 无法识别 | 按“离线” | assumed |
| CIMS 英文简称为空 | 行不生成（无法确定湖内项目） | skipped |
| `ods_{abbr}` project 不存在 | 继续生成，只对这一项按需生成环境申请单（不连带账号/网络/数据源/采集） | assumed（开通提示） |
| 生产 database 白名单未命中 | 先忽略大小写 / 最长子串模糊匹配；仍无则采用小写原值 | assumed |
| 数据库类型识别不到 | 行不生成（无法确定湖内表命名规则） | skipped |
| 元数据两轮都查不到 | 总表里保留该行（按命名规则推湖内表名/视图名，展示推定方案），但不进入湖配置与交付包；同时把该库标「待确认」（用户可选择是否申请数据源/采集） | skipped（未生成） |
| 无显式 DI 关键词 | 有 `time_column` → 增量DI；否则 日DI | assumed |
| 多个 DI 关键词并存 | 优先级 小时DI > 月DI > 增量DI > 全量DI > 日DI | assumed |
| `average_physical_gb` 缺失 | 预估容量按 0 并提示 | assumed |
| 工单号未登记 | 不阻塞、不标推定；生成内容**不写工单号**（单号提工单后才有），提单后回来登记追加 | 不算行状态 |

- **推定不是造假**：`assumed` 必带依据；`skipped` 绝不产出半成品，只在总表与 `05_待处理清单.md` 列「原因 + 建议」。
- 需求列按“表头包含关键字”匹配，不按列号（关键字见 5.1）。
- 方案设计原程序末两列 SQL（`truncate` / `insert into ... values`）是人工落库残留：不生成、不进入契约。
- 开通材料不进入方案契约，只作为交付包里的申请单（见 5.8）。
- 原程序 → Web 模块对照（模块名保留以便维护，但流程语义按本文件新方案）：

| 原程序 | Web 模块 |
| --- | --- |
| `HuR/process_excel.py`、`collect_database.py`、`my_odps.py` | `services/parse.py`、`services/validate.py`、`metadata/provider.py` |
| `大P/入入入湖/get_req_files.py`、`get_table_req_list.py`、`table_req.py` | `services/parse.py`、`models.RequirementRow` |
| `大P/入入入湖/generate_plan.py` | `services/enrich.py`、`services/plan.py` |
| `入湖/docs/生成table_cfg(NEW).sql`（DBeaver） | `services/tables_cfg.py` |
| `入湖/my_package/TableCreator.py`、`ViewCreator.py`、`TaskCreator.py` | `builders/table_ddl.py`、`builders/view_ddl.py`、`builders/odps_task.py` |
| `入湖/my_package/FileCreator.py`、`DocxCreator.py`、`tasks.py` | `builders/zip_builder.py`、`builders/docx_builder.py`、`services/package.py` |
| `20261204_*.txt/.xlsx`、`中台-数据库权限申请整理.zip`、`创建数据源和元数据示例.txt`、`4 附/入湖准备表.zip`、`4 附/DBeaver配置.txt` | `services/provisioning.py`、`builders/apply_docs.py`、`metadata/datasource.py` |
| `大P/生成合并视图/*.py`、`input/找表.sql` | `services/view_merge.py`、`builders/odps_task.py` |
| `大P/周重抽节点生成/*.py`、`input/table_list.txt` | `services/weekly_reextract.py`、`builders/odps_task.py` |
| `入湖/docs/入湖探查4.0.py`、`入湖探查程序建表.txt`、`4 附/大数据表探查.sql`、`4 附/元数据探查.sql` | `services/explore_sql.py` |

## 4. 目录与接口契约

```text
app/
  main.py
  config.py               # 路径、常量、ODPS endpoint/project（凭据只读环境变量）
  models.py               # RequirementRow, EnrichedRow, PlanRow, TableCfgRow, RowState, Task
  storage.py              # SQLite + 文件路径 + overrides 读写
  routes.py               # 页面 + JSON API（见下）
  pipeline.py             # 自动流水线编排 + regenerate 受影响阶段判定
  services/
    parse.py              # 多文档读取，宽松需求号识别 + 推定
    validate.py           # 校验 + 自动推定（不阻断）
    provisioning.py       # 开通判断（先判断已具备/需申请；多数已具备不生成；仅缺失或勾选项生成）
    enrich.py             # 只读元数据两轮 + 缓存 + 未匹配行标记
    plan.py               # 规则生成方案 + 推定 / 多命中优先级
    tables_cfg.py         # 入湖配置：MaxCompute 只读直查 / 系统等价聚合 / cfg 解析；多来源归一 TableCfgRow
    package.py            # 交付包编排（跳过 skipped 行 + 待处理清单 + 操作指引）
    deliverables.py       # 交付物清单、预览、交付包 zip 生成
    rowview.py            # 总表行视图：合并行数据 + 状态/依据计算 + 列定义 + 可编辑字段归一
    view_merge.py         # view_merge(template/params) -> list[zip]（5.9）
    weekly_reextract.py   # weekly_reextract(table_list) -> list[zip]（5.10）
    explore_sql.py        # explore_sql(params) -> SQL 文本（5.11）
  metadata/
    provider.py           # pyodps 只读查询（exist_project / collect_database / query_metadata_info / query_metadata_dtl / query_main_project / query_appsystem_names / m_table / query_task_relations / get_table）+ run_readonly_sql（仅 SELECT/WITH/SET，供 5.5 直查 MaxCompute）
    cache.py              # 按查询键缓存快照，记录查询时间
    datasource.py         # 数据源命名与 db 类型推导（getDatasourceName / 元数据项目数据源名 / OB db#cluster 拆分 / JDBC URL / 账号）
  builders/
    table_ddl.py          # ↔ TableCreator
    view_ddl.py           # ↔ ViewCreator
    odps_task.py          # ↔ TaskCreator（DI / ODPS_SQL 合并 / 全量流程 / 报告查询 XML 模板）
    zip_builder.py        # ↔ FileCreator
    docx_builder.py       # ↔ DocxCreator
    notice.py             # 工单话术 / 待办提醒
    apply_docs.py         # 只读账号权限 / 网络策略 / 环境申请单 / 数据源清单（txt·xlsx·sql·md）
  templates/              # base.html / index.html / tasks.html / task.html + permissions/ + explore/ + project.xml
  static/                 # app.css / app.js（现代 UI，无外链）
  tests/                  # 含 test_golden_demo.py（加载 demo 模块逐字节比对）

data/{task_id}/
  input/                  # 上传原件
  plan/                   # 方案设计 xlsx（导出视图）
  apply/                  # 申请单草稿（中间产物，最终拷进交付包）
  rows/overrides.json     # 用户修正（字段 / skip / unskip）+ 工单号登记 + 开通项开关（needed）
  out/deliver/            # 交付包目录（下载时整体打 zip）
```

任务表：`id, task_type, status(processing|review|ready|failed), phase, phase_label, counts(ok/assumed/skipped/edited), tickets(perm/net/proj，均为提单后登记), provision_items(已具备/需申请), artifacts, errors, created_at, updated_at`。
元数据查询键：
- collect_database 白名单：`dim_datalake_metadata_dtl_df` 近 2 天 distinct(system_name, source_database_name)；
- 探查：轮 1 `lower(system_abbr_name || source_table_name)`，轮 2（补漏）`lower(source_table_name)`，`dt >= date_sub(now(),7)`。
元数据部分失败：行级标记，不整体失败；其余行继续。

### 4.1 HTTP 契约

页面：
- `GET /` 首页：上传区（主操作）+ 工具箱 + 最近任务；上传后跳转任务页。
- `GET /tasks` 任务列表：每行任务名、状态一句话、时间、操作。
- `GET /tasks/{id}` 任务页：总览 / 需求与方案 / 交付物 三个 tab。
- `GET /template.xlsx` 需求文档模板下载（标准表头样例，帮助用户少填错）。

JSON / 动作：
- `POST /tasks`：multipart 多文件（可 zip）；落盘后立即返回并后台开跑（表单请求 303 到任务页，`Accept: application/json` 返回 `{task_id}`）。多文件累积上传：同名同内容去重、同名异内容另存 `{stem}_{n}{suffix}`。
- `GET /tasks/{id}/status`：`{status, status_text, status_sentence, phase, phase_label, percent, counts, review_count, message, error, dirty, cfg_source, warnings, provision_items, tickets, deliverables_ready}`；前端仅在 `processing` 时每 1.5s 轮询。
- `GET /tasks/{id}/rows`：`{columns(中文标签/是否可编辑/选项/说明), rows, counts, row_labels}`，rows 含全部需求行 + 状态/依据/来源/元数据/方案字段；供总表渲染。
- `GET /tasks/{id}/row-preview?key=`：行详情抽屉用（建表语句 / 视图语句 / 节点名 / cron）。
- `PATCH /tasks/{id}/rows`：`{updates:[{key, field, value}], skip:[key], unskip:[key]}` → 存 overrides，返回 `{dirty:true, earliest_phase}`；**不自动重算**（等用户点应用）。
- `POST /tasks/{id}/regenerate`：`{refresh_metadata?: bool}` → 按最早受影响阶段重算并刷新交付物；返回后在任务页自动轮询到新结果。
- `POST /tasks/{id}/tickets`：`{perm_ticket, net_ticket, proj_ticket}`（**提工单后才拿到**，可选后补）→ 只在对应文本类申请单/清单末尾追加/更新工单号，不重打 zip、不重跑流水线。
- `PATCH /tasks/{id}/provision-items`：`{items:[{key, needed}]}`（key：`project` / `datasource` / `network` / `account` / `metadata_task`，形如 `{abbr}||project`、`{abbr}|{db}|{kind}`）→ 切换「已具备 / 需要申请」并自动从 provision 阶段重算；解析后系统先自动判断（多数已具备），只有 `needed=true` 的项才生成申请单。
- `GET /tasks/{id}/deliverables`：交付物树 `[{group, title, path, kind, size, previewable, url, preview_url, desc, zip_summary?}]`，按操作顺序分组；zip 带 `zip_summary{files, workflows[{name, nodes}], nodes}` 供展开显示文件树摘要。
- `GET /tasks/{id}/preview?path=`：文本 / SQL / Markdown 在线预览（UTF-8，安全截断）。
- `GET /tasks/{id}/download`：主交付包 zip（`交付包_{首个需求号}_{yyyymmddHHMM}.zip`，内含 `00_操作指引.md` + 分组目录 + manifest）。
- 兼容下载保留：`GET /tasks/{id}/plan.xlsx`、`GET /tasks/{id}/tables.cfg`、`GET /tasks/{id}/apply/{name}`、`GET /tasks/{id}/artifacts/{rel_path}`；未生成 → 404 JSON，浏览器直达（Accept 含 `text/html`）303 回任务页并带提示条。
- 高级 / 兜底：`POST /tasks/{id}/discard`（放弃总表全部人工修改，保留工单号与开通项，从 validate 重算）、`POST /tasks/{id}/tables_cfg`（上传手工 tables.cfg 覆盖，从 assemble 重算）、`POST /tasks/{id}/retry`（失败重试）、`POST /tasks/{id}/params`（工具任务修改参数并重新生成）、`DELETE /tasks/{id}`（删除任务与目录，表单/JSON 均可）。
- 长任务不在路由里同步跑；路由只做校验、落盘、入队，然后返回。

## 5. 各阶段的确定性实现（运行期零 LLM）

### 5.1 parse

- 输入：上传的 `.xlsx`（多文件或 zip 解包）。需求号优先取文件名正则 `^([a-z0-9]+\-\d{6}\-\d{3})_Fr` 第 1 组；不匹配时在文件名内找 `[a-z0-9]+-\d{6}-\d{3}`；仍无 → `REQ-{yyyymmdd}-{两位序号}` 并标 assumed。**不再因文件名不匹配跳过文件。**
- 读法：openpyxl `load_workbook(data_only=True)` 取第一个 sheet；失败按原逻辑回退（修 XML 再读 / read_only 重建）。`.xls` 老格式不可读 → 该文件 skipped，提示“请另存为 .xlsx 后重新上传”，其他文件照常处理。
- 清洗：字符串 `re.sub(r'\s+','',val)`；跳过含 `示例` 或 `集团2020版数据中台` 的行；丢弃全空行 / 全空列；空 / `nan` 归一 `''`。
- 表头关键字 → 字段（包含即命中，单元格值 `str(v).lower()`）：

  | 表头包含 | 字段 | 归一规则 |
  | --- | --- | --- |
  | `CIMS源系统中文名` | system_name | 原文 |
  | `CIMS英文简称` | system_abbr_name | 小写 |
  | `入湖环境` | environment | 含`生产测试`→3；含`生产`→1；含`测试`→2；空/其它→推定 1（assumed） |
  | `入湖方式` | method | 小写原文（判 `离线`/`实时`）；空/其它→推定 `离线`（assumed） |
  | `数据库类型` | source_database_type | `ob-oracle`/`ob`→`oceanbase`；`ob-mysql`→`ob_mysql`；`tdsql-pg版`→`tdsql`；`tdsql-mysql版`→`tdsql_ms`；`postgresql`→`pg`；其余原值小写 |
  | `生产database` | source_database_name | 原值 |
  | `生产schema` | source_schema_name | 原值 |
  | `源表名` | source_table_name | 原值（方案 / 查询时去空格） |
  | `物理主键` | logical_primary_key_column_name | 原值 |
  | `时间戳字段` | time_column_name | 原值（去空格） |
  | `增量条件` | increment_condition | 原值；`time_column_name` 为空时回填 |
  | `生产主库ip:port` | main_address_prod | 原值 |
  | `生产备库或副本ip:port` | slave_address_prod | 原值 |
  | `测试database或OB集群:OB租户名` | sit_database | 原值（OB 场景形如 `db#cluster`；不与测试库 ip:port 混列） |
  | `测试schema（Mysql、MongoDB不填）` | source_schema_name_sit | 原值 |
  | `测试库ip:port` | address_sit | 原值 |
  | `需求提出人` | req_submitter | 原值 |
  | `源端联系人` | source_contact | 原值 |
  | `生产建表user` / `建表user` | owner_user | 原值；`测试建表user` 不覆盖生产值 |
  | `备注` | remark | `'`→空格 |

- 表头行自动探测：前 20 行中命中 ≥2 个关键字（CIMS英文简称 / 源表名 / 入湖环境 / 入湖方式 / 数据库类型 / CIMS源系统中文名）的行作为表头；单字段仅首次命中（时间戳/增量例外）。
- 排序：`(req_no, system_abbr_name, source_table_name)`。
- 参与方案的条件（与原程序一致）：`source_table_name != ''` 且 `'离线' in method` 且 `environment in (1,3)`；不满足的行仍出现在总表，状态 skipped，原因写清（如“测试环境，不参与本次入湖方案”），用户改字段后可重新生成纳入。
- 无法生成的行（skipped，原因 + 建议）：CIMS 英文简称空、数据库类型识别不到、源表名空。
- 输出的每一行都带 `source_file / sheet / row_no / raw`（原始值），供行详情展示；解析失败抛 ParseError（带中文原因）。

### 5.2 validate（校验 + 自动推定，不阻断）

- system_abbr_name：ODPS project 存在 `ods_{abbr}` 或 `ods_{abbr}_secret_prod`（pyodps `exist_project`，abbr 小写，按 abbr 缓存，任务内不重复查）。
  - 存在 → 无标记；
  - **不存在 → 不阻断**：按目标 project 继续生成（湖内表名照常推），标 `assumed`（依据：未在 ODPS 发现项目空间，已生成环境申请单），对应行进入交付包。
- source_database_name：在 `collect_database()` 白名单（`dim_datalake_metadata_dtl_df`，`statistics_date >= date_sub(now(),2)`，distinct system_name/source_database_name）中匹配：以需求行 `system_abbr_name`（CIMS英文简称）与白名单 `system_name` 相等（忽略大小写；对齐 HuR 的 `validate_database_name(val, v_system_name)` 与 生成table_cfg 的 `lower(Ddmdd.system_name)=system_name_fixed`），且单元格值是白名单 `source_database_name` 的超串（子串命中）→ 回填最长匹配的小写 canonical。
  - 未命中 → 先忽略大小写 / 最长子串模糊匹配；仍无 → 采用小写原值继续，标 `assumed`（依据：不在近 2 天元数据白名单，按原值继续）。
- environment / method：parse 已做默认推定；validate 只确保有值（1/2/3 与 离线/实时）。
- 开通判断（5.8）在解析出需求行之后才做：先判断是否已具备（多数已具备，不生成任何申请单）；仅缺失项或用户勾选项生成对应材料。不作为阻塞条件。
- 原程序的负责人推断（只用于工单话术 / 通知，不进契约）：env=2→`钱涌`，env=3→`钱涌|石啟`；method=2→把 `钱涌` 换成 `贺朝辉`；method=3→追加 `贺朝辉`。

### 5.3 enrich（湖内元数据匹配）

- 只读 SQL 基线（`generate_plan.py`）：
  - 主表 `cdm_gp_prod.dws_datalake_metadata_info`，`dt >= to_char(date_sub(now(),7),'yyyyMMdd')`，按 `(lake_project_name_estimated, lake_table_name_estimated)` 取 `row_number()` 最新（dt desc，`rn=1`）。
  - 轮 1：`lower(system_abbr_name || source_table_name) in (...)`；轮 2 补漏：`lower(source_table_name) in (...)`（只对轮 1 未命中行）。
  - 左连 `ods_gp16cims.v_mg_cmdb_org_1023_t_instance_ci_applicationsystem`（`ds = max_pt(...)`、`lower(ename_short)=lower(system_abbr_name)`）取 `system_belong`。
  - 字段映射：`lake_project_name_estimated`→湖内项目、`lake_table_name_estimated`→湖内表名预估、`lake_latest_partition_name`→当前最大分区、`lake_latest_row_num`→湖内数据量、`source_table_row_num`→源数据量、`source_database_type/name`、`source_schema_name`、`source_table_name`、`substring(source_column_pk_list,2)`→物理主键、`lake_view_name`→湖内视图名、`lake_task_name`→任务节点、`lake_task_latest_finish_time`→上次完成时间、`source_column_full_list`→列清单、`system_name`→源系统名称、`system_belong`→源端子公司、`average_physical_gb`。
- 命中判定：需求组合键 = `lower(system_abbr_name + 类型组 + database_name + schema_name + source_table_name)`；探查记录组合键 = `lower(去 'ods_' 前缀(lake_project_name_estimated) + 类型组 + source_database_type + source_database_name + source_schema_name + source_table_name)`；类型组 `oceanbase/ob_mysql→ob`、`tdsql/td_mysql/tdsql_ms→tdsql`、`pg/postgresql→pg`，其余原值。轮 1 组合键命中；未命中回退 `类型组+db+schema+table`；轮 2 再用 table_name 唯一匹配兜底。
- **未命中不用阻塞**：该行仍留在总表，按 5.6 命名规则推湖内表名 / 视图名并给出推定方案，行状态 `skipped`（原因：未匹配到湖内元数据，无法确定列清单；建议：核对库/schema/表名 或 刷新元数据），不进入 tables.cfg 与交付包。
- 派生列（原 xlsx 公式改为直接算值）：上游是否存在=命中探查；是否已入湖=任务节点非空/非 0；是否有视图=湖内视图名非空/非 0；业务主键=物理主键；`lake_latest_partition_name`/`lake_task_name`/`lake_view_name` 的 `0`/空归一 `''`；行数类 Decimal→int/float。
- 预估容量(GB) = `average_physical_gb × lifecycle`（月DI→12；源行数 >= 1e9 → 7；否则 32），lifecycle 同 5.6 建表规则；`average_physical_gb` 缺失按 0 并标 `assumed`。
- 缓存键：`database_type|database_name|schema_name|table_name`（lower）→ 探查记录 + 查询时间；单行失败只标记该行（原因写清：查询失败 / 超时），不影响其他行。
- 脱敏：连接信息只保留结构化字段；Web 不明文展示密码；产物用数据源名（见 5.6）而非 ip/账号。

### 5.4 plan（方案设计）

- `PlanRow` 列顺序 = `需求分析结果` 27 个有效列 + （不生成的）2 列 SQL 残留：
  `需求号, 系统名, 修正系统名, 数据库类型, 数据库, schema, 源表名, 时间戳, 时间戳格式, 业务主键, 上游是否存在, 是否已入湖, 是否有视图, 物理主键, 源数据量, 湖内数据量, 湖内表名预估, 湖内视图名, 当前最大分区, 任务节点, 上次完成时间, 源系统名称, 源端子公司, 初步方案(建表\建视图\日DI\月DI\增量DI\全量DI\小时DI\重抽\报告), 定时, 备注, 预估容量(GB)`（xlsx 列头`初步方案`一段用原程序反斜杠原文）。
  （原程序“系统名 / 修正系统名”同源=`system_abbr_name`；湖内项目校正由 `dim_ods_changjiang_main_project` 在 tables_cfg 阶段做。）
- 定时（cront）：存 `cront` 小时（0–23），缺省 0；最终 crontab 由 `getCrontabExpress` 用运行日与小时生成。
- 初步方案（规则引擎 + 映射表，纯函数；中文逗号连接、子串命中，与 tables.cfg `plan` 段一致，输出按 `建表/建视图/日DI/月DI/增量DI/全量DI/小时DI/重抽/报告` 排序）：
  - 建表 = 未入湖（`in_lake=false`）或无 `lake_table_name_estimated`；建视图 = `has_view=false`（新表与缺视图表都生成，对齐 demo 样本 `建表，建视图，日DI`）；`source_table_name`、`time_column` 去空格。
  - DI 判定：显式关键词命中唯一项（`小时`→小时DI、`增量`→增量DI、`全量`→全量DI、备注含 `月DI/月调度/按月/月度/每月`→月DI）；无显式且 `time_column` 非空 → 增量DI；无显式且 `method` 含 `离线` → 日DI。
  - **多命中不阻塞**：按优先级 `小时DI > 月DI > 增量DI > 全量DI > 日DI` 取一个并标 `assumed`；**零命中不阻塞**：无时间戳时取日DI 并标 `assumed`。
  - 小时DI = 小时增量写入 `__hf_increment` + 每天合并到 `__hf`；`重抽` 由备注含 `重抽` 追加；`报告` 默认关闭（`ENABLE_REPORT`）。
  - `全量DI` 命中保留 token，但 `package` 默认不生成全量流程并写入 `manifest.warnings`（`ENABLE_FULL_DI` 关闭）。
- 用户的初步方案 / 定时 / 备注 / 预估容量改动优先生效（override），重算不覆盖用户值。
- 方案 xlsx（`GET /tasks/{id}/plan.xlsx`，导出视图）：两 sheet
  - `需求分析结果`：上面 27 列（不写 2 列残留，不写 VLOOKUP）；
  - `探查数据`：首列空列、`project_name, table_name, latest_partition, row_nums, source_row_nums, source_database_type, source_database_name, source_schema_name, source_table_name, pk_columns, view_name, node_name, finish_time, col_list, system_ch_name, system_belong, average_physical_gb`。

### 5.5 assemble（入湖配置生成；输入可来自 MaxCompute 直查、系统聚合或 cfg 上传）

- **契约**：`tables.cfg` 每行一条表配置，18 段 `#` 分隔（`split('#')` 得索引 0–17）：
  `0 system_info # 1 database_type # 2 database_name # 3 schema_name # 4 table_name # 5 table_comment # 6 column_names # 7 column_types # 8 column_comments # 9 source_table_num_rows # 10 time_column # 11 time_format # 12 logical_pk # 13 cront # 14 plan # 15 notice # 16 average_physical_gb # 17 system_chinese_name`
  - 0 段：`system` 或 `system!fixed_system`（`!` 后为湖内 ODPS project 后缀；`@` 为历史 dev 标记；`getSystemName` 取 `!` 前，`getFixedSystemName` 取 `!` 后并去 `@`）。
  - 6/7/8 段用 `!` 分隔列（对齐 SQL：按 `lpad(ordid,5,'0')!@!` 去重排序后去掉前缀）；7 段取值 `t`=TIMESTAMP、`i`=BIGINT、空=STRING，源字段类型 → `i`（含 `int`，优先）/ `t`（含 `date|time`）/ 空。
  - 14 段：`建表/建视图/日DI/月DI/增量DI/全量DI/小时DI/重抽/报告` 子集，中文逗号连接（代码用子串 `in` 判定）；15 段=待办提醒文本；16 段=float（承载方案列“预估容量(GB)”，即 5.3 的 avg×lifecycle）；17 段=源系统中文名（CIMS 视图按 `lower(system_name_fixed)=lower(ename_short)`，缺失回退 enrich 的 `appsystem_name`，最终空串）。
  - 清洗规则（对齐 SQL）：注释去 `\s`、`!`、`#`、`'`、`0x00–0x32`；长度 `>= 1000` 截断为前 1000 + `...`；列注释 join 后再把 `"`、`{`、`}` 替换为 `/`；列过滤 `source_field_name` 不含 `$ . -` 且 `source_field_ordid >= 0`。
- **输入来源（三选一，全部归一为 `TableCfgRow`；不导出 cfg 也能出包）**：
  - **来源 1（首选：直连 MaxCompute）**：服务可经反向代理只读访问 MaxCompute（pyodps），直接执行与 `生成table_cfg(NEW).sql` 等价的只读查询取结果行（`SELECT`/`WITH`/`SET` only + 只读 SQL 守卫，禁止写关键字），把结果解析为 `TableCfgRow`；执行失败/超时/结果异常 → 自动回退来源 2 并记 warning。
  - **来源 2（系统等价聚合，始终可用；结果须与来源 1 一致，不一致记 warning 并以本规则为准）**：
  - 分析结果行（`system_name/system_name_fixed/database_type/database_name/schema_name/table_name/time_column/time_format/logical_primary_key/plan/cront/data_rows/notice/average_physical_gb`）× `ods_mc_meta.dim_datalake_metadata_dtl_df`（`statistics_date >= now-2`，按 system_name/type/db/schema/table + 类型等价组 `oceanbase|ob_mysql`、`tdsql|tdsql_ms`、`pg|postgresql` 关联，取 `statistics_date` 最新一条）→ 列清单/类型/注释/表注释/源行数；
  - `system_info` = `coalesce(regexp_extract(main_project_name,'^ods_(.*)$',1), system_name)`，若 `system_name_fixed = system_name` 不带 `!`，否则追加 `!{同上}`；`main_project_name` 来自 `ods_mc_meta.dim_ods_changjiang_main_project`（`system_name_fixed = b.system_name`）；
  - 第 17 段 `appsystem_name` = CIMS 视图 `coalesce(appsystem_name,'')`；
  - 行序：`row_number() OVER(ORDER BY system_name, database_type, database_name, schema_name, table_name)`（Python 同键、区分大小写），最终 `_conf_` = 各行以 `\n` 连接；`system_name` 关联优先 `fixed_system_name`，回退 `system_name`/中文名。
  - 未匹配到列元数据的行（5.3 skipped）不进配置，并在 `05_待处理清单.md` 列原因；配置里只出现已就绪行。
- **来源 3（兜底，高级，默认隐藏）**：上传 cfg 文档——用户把 `docs/tablesCfg生成脚本.md` 的脚本在 DBeaver 执行（连接见 `demo/4 附/DBeaver配置.txt`），把 `FROM ods_mc_meta.? Res` 的 `?` 换成 `t_inlake_analysis_results_0018673`，复制 `_conf_` 列多行文本存 `tables.cfg`（UTF-8、LF），通过 `POST /tasks/{id}/tables_cfg` 上传覆盖；页面可查看本次使用的来源与 warning。
- **cfg 只是格式之一**：三种来源都产出同样的 18 段 `TableCfgRow`；不得把“必须上传 cfg 文档”作为出包前提。
- 解析实现：读文件 → 去重 → 整行字符串 `sort()`（与原程序一致，保产物可比）→ `TableCfgRow`；段数≠18 → 该行错误（中文说明），不做静默补全。
- 阶段名对外统一叫「入湖配置」；页面提供下载与预览。

### 5.6 package（入湖包生成 + 交付包目录）

- **交付目录（新方案，简化）**：`data/{task_id}/out/deliver/`（下载时整体打 zip）：

```text
00_操作指引.md                 # 人话步骤：先做什么、每份产物谁用（动态生成；无需开通时自动省略“提交申请单”步骤）
01_开通申请/                    # 仅当有「需申请」项才出现（多数任务没有此目录）；按系统：只读账号 txt + 权限 sql、网络策略 txt+xlsx、环境申请 txt+xlsx、数据源清单 md
02_建表与视图/建表与视图_{ver}.sql
03_DataWorks包/ods_{fixedSystem}__{ver}.zip
04_工单文案/工单话术_{ver}.txt、待办提醒_{ver}.txt、变更说明_{ver}.docx
05_待处理清单.md                # 仅当有 skipped 行：每行原因 + 建议
manifest.json                  # ver、tables_cfg_sha256、files[path,sha256]、counts(ok/assumed/skipped)、warnings
```

- `ver = %Y%m%d%H%M%S`（任务运行时间）；只打包 `ok/assumed/edited` 行；`skipped` 行不产出半成品，列入 `05_待处理清单.md`。
- 输入 = `TableCfgRow`（来源不限 5.5 的三种：MaxCompute 直查 / 系统聚合 / cfg 上传）+ 开通判断结果（5.8）；不依赖 cfg 文档存在。
- `00_操作指引.md` 必含：本次系统/表数量、需复核与未处理数量、按顺序的操作清单（若需申请：提交申请单 → 项目就绪后导入 DataWorks 包 → 执行建表与视图 SQL → 在 DataWorks 核对 DI 节点与补数待办 → 归档；无需申请时省略“提交申请单”），每步指向具体文件名；工单号不在生成内容里（提工单后才有）。
- 湖内表名（小写）：oracle/db2→`{db}_{schema}_{table}`；mysql→`{db}_ms_{table}`；dm→`dm_{db}_{schema}_{table}`；tdsql→`td_{db}_{schema}_{table}`；td_mysql→`td_{db}_ms_{table}`；oceanbase/ob_mysql/ob→`ob_{db}_{schema}_{table}`；pg/postgresql→`pg_{db}_{schema}_{table}`；mongo→`mg_{db}_{schema}_{table}`；gaussdb→`gs_{db}_{schema}_{table}`；其它→空（该行 skipped）。
- 数据库类型别名（TableInfo 口径）：`ob-oracle→oceanbase`、`ob-mysql/oceanbase-mysql→ob_mysql`、`tdsql-pg版→tdsql`、`tdsql-mysql版/tdsql_ms→td_mysql`。
- 建表 DDL（TableCreator，仅 `建表` in plan）：单行拼接 `drop table if exists ...;\n` + `create table if not exists ods_{fixedSystem}.{lakeTable}({cols}) comment '{comment}' partitioned by({part} string comment '分区字段yyyyMMdd') stored as aliorc lifecycle {n};\n`
  - 列串 `` `col` {TYPE} comment '{comment}' `` 逗号拼接（无换行）；t→TIMESTAMP、i→BIGINT、其它→STRING；整串做 `$`→`_`、`(`/`)`→中文括号（与 demo 一致作用于整串）；
  - 分区列：整串含 `` "`ds`" ``（大小写敏感）→ `ods_ds_`，否则 `ds`；
  - 表名：`小时DI`→`__hf`；`增量DI`/`小时DI` 再生成 `{lakeTable}_increment`（注释加 `（增量表）`）；
  - lifecycle：`月DI`→400；源行数 >= 1,000,000,000→7；否则 32；
  - 我们不生成任何 `ods_{fixed}_dev.*` 语句（含 demo 增量块里遗留的 `_dev` 分支）。
- 建视图 DDL（ViewCreator，仅 `视图` in plan，即 plan 含 `建视图`）：列签名 `` `col` comment '{comment}' `` 逗号拼接后追加 `,{part} comment '分区键yyyyMMdd'`（`part` 判定同上）；`create or replace view ods_{fixed}.v_{lake}({cols}) comment '{comment}' as select * from ods_{fixed}.{lake};\n`；`systemName != fixedSystemName` 时追加 `create or replace view ods_{systemName}.v_{lake}(...) comment '...' as select * from ods_{fixed}.{lake};`；`小时DI` 的 lake 带 `__hf`。
- DI 节点（TaskCreator.getDiStr；触发 `日DI|月DI|增量DI|小时DI`，`全量DI` 走全量流程）：
  - 节点名 `maxcompute_di_{lakeTable}`，type=`DI`，folder=`业务流程/{flowName}/数据集成`；`flowName = oneclickOdps_{datasourceName}_to_odps_first`；
  - crontab（`getCrontabExpress`）：`日DI/增量DI/小时DI/全量DI`→`00 {dd} {hour} * * ?`（dd=任务运行日日号，hour=`cront` 两位补零）；`月DI`→`00 {dd} {hour} {次日dd} * ?`；其它→`00 00 00 * * ?`；`小时DI` 在 getDiStr/getOdpssqlStr 覆盖为 `00 00 00-22/1 * * ?` 且 lakeTable 用 `__hf_increment`；`增量DI` 加 `_increment`；
  - stepType：oceanbase/ob_mysql→`apsaradb_for_oceanbase`、dm→`DM`、td_mysql→`mysql`、tdsql/pg/postgresql/gaussdb→`postgresql`、其它小写；datasource：oracle→`ods_{db}`、mysql→`{db}_ms`、oceanbase/ob_mysql→`ob_{db}`、tdsql→`td_{db}`、td_mysql→`td_{schema}`、dm→`dm_{db}`、db2→`db2_{db}`、clickhouse→`ch_{db}`、pg/postgresql→`pg_{db}`、gaussdb→`gs_{db}`、其它→`_{db}`；非 mysql 类 table 带 `{schema}.` 前缀；
  - 增量 where（仅 `小时DI|增量DI` 且 `time_column` 非空）：按 databaseType 生成（oracle/oceanbase、mysql/ob_mysql/tdsql_ms、tdsql/pg/gaussdb、clickhouse、db2、dm 各模板；`timeColumnFormat` 为空/含 `'`/纯格式串三分支），`${bizdate}`；Reader 列按源库加 `"`/`` ` ``（getSourceColumnNameStr），Writer 列 `getColumnNameStr`（`id` 不加引号，其它双引号）；
  - Writer：stepType `odps`、datasource `odps_first`、partition `{part}=${bizdate}`、truncate true、`table={lakeTable}`；参数 `d_2=$[yyyymmdd-2] bizdate=$bizdate`；Inputs/Outputs `ods_{fixedSystem}_root` / `ods_{fixedSystem}.maxcompute_di_{lakeTable}`；节点 XML 属性与 `<Code><![CDATA[{...}]]></Code>` JSON、`<root>false</root>`、`<Input>`/`<Output>` 的 `dmObjectType/dmObjectUuid/uniqueKey` 全部逐字对齐 demo `getDiStr`；`stepType==mysql`（mysql/td_mysql）Reader table 不带 schema 前缀；UUID 用确定性 `stable_uuid(f"{seed}#{n}")`（格式同 uuid4，种子含 fixed/flow/node/表/plan），保证同日重复运行字节一致。
- ODPS_SQL 合并节点（getOdpssqlStr；触发 `增量DI|小时DI`）：名 `odpssql_merge_{lakeTable}`（小时DI 带 `__hf`），独立 workflow 名 `{flowName}_merge`，folder `业务流程/{flowName}_merge/MaxCompute`，Parameter 同 DI（`d_2=$[yyyymmdd-2] bizdate=$bizdate`）；SQL 逐字用 demo 模板：`alter table ... drop if exists partition({part}='${bizdate}');` + `insert into ... partition(...)(\n        {cols}) select  {cols} from (...) where row_number = 1;`；有 `time_column` 时 `row_number() over(partition by {pk} order by {time_col} desc)` 合并 `{lakeTable}` 的 `${d_2}` 分区与 `{lakeTable}_increment` 的 `${bizdate}` 分区；`nvl(/isnull(/ifnull(` → `coalesce(` 只作用于排序用时间戳列；`pk` 为空或 `0` 回退全列（反引号列串）；无 `time_column` 时直接 `insert ... select ... from {lakeTable}_increment where {part}='${bizdate}';`；Input 指向 `ods_{fixed}.maxcompute_di_{lakeTable}_increment`。
- 全量流程（getAllFlowStr，**默认关闭**）：`CONTROLLER_TRAVERSE` + 主键 hash 分片循环（`loopTimes = 源行数 // 5_000_000`，oracle `10_000_000`，0→63，1..126 截断），各库 hash 模板（ora_hash / crc32(concat) / mod(md5) / DBMS_UTILITY.GET_HASH_VALUE / dm_hash）；节点模板（InnerNodes start/run/end + i__/merge__/drop__ 与尾部 `odpssql_merge_*` 虚拟节点）逐字对齐 demo，只把随机 `uid` 与 `randomList` 时间戳替换为确定性值；cron `00 00 00 ? * 6`（仅 `全量DI` in plan，否则 `00 00 00 * * ?`）。
- 报告查询（getReportQueryStr，**默认关闭**）：`select ... from values(...) a left join (... v_{lakeTable} ...) b`，每 100 条用 `;`，否则 ` union all `。
- 工单话术（`工单话术_{ver}.txt`，无尾换行）：`请实施数据入湖。本次涉及{系统中文名、}等 {系统数} 个系统，共计 {表数} 张表。预计稳定运行一个月后，占用容量 {GB:.1f} GB。`（总容量 >=1 写 `占用容量 {GB:.1f} GB。`，<1 写 `占用容量小于 1.0 GB。`）；表数 = `建表/视图/DI` 任一命中的行数；容量 = 建表行 tables.cfg 第 16 段之和；系统中文名去重、仅取有工作行且非空。
- 待办提醒（`待办提醒_{ver}.txt`，无尾换行）：`ods_{fixedSystem}.{baseLakeTable}\t{notice}`（`小时DI` 不加 `__hf`；notice 非空才写；`\n` 拼接）。
- DataWorks zip（FileCreator，对齐 demo）：每个 fixedSystem 一个 `ods_{fixedSystem}__{ver}.zip`，内含 `project.xml`（复制固定模板 `app/templates/project.xml`，owner=5254033026945094004）与按 flowName 首次出现顺序的 `src/workflows/BUSINESS_{flowName}/workflow.xml`（该 flow 全部 DI 节点以 `\n` 拼接，Workflow name=`{flowName}`）及 `src/workflows/BUSINESS_{flowName}_merge/workflow.xml`（全部合并 SQL 节点，name=`{flowName}_merge`）；Workflow 头 `<?xml version="1.0" encoding="UTF-8" standalone="no"?>` + `dmObjectType="WORKFLOW" dmObjectUuid/uniqueKey`；zip 内 POSIX `/`、LF、UTF-8，固定 1980 时间戳保证字节确定。
- 建表与视图 SQL：`"".join(建表 DDL) + "\n" + "".join(视图 DDL)`（每段以 `;\n` 结尾，无额外注释头，与原 `tasks.py` 一致）。
- docx（DocxCreator，可选，文件名 `变更说明_{ver}.docx`）：标题 `{ver8}-入湖变更方案[]`、版本表、一 需求描述、二 各表入湖方案、三 具体操作 3.1 建表与视图 / 3.2 DI 节点 / 3.3 ZIP 包导入后待办（表头 `补数项目名称, 补数节点名称, 补数下游节点, 业务开始日, 业务结束日, 业务开始时间, 业务结束时间, 是否并行, 并行数`；行取自 `增量DI/小时DI` 的 `[ods_{fixed}, drop__{lake}[__hf]]`）。

### 5.7 与 demo 的契约、golden 与有意差异

- 继承的是产物契约：tables.cfg 18 段、建表/视图 DDL、DI/ODPS_SQL/全量流程 XML、zip 结构、工单话术、待办提醒、docx、申请单版式。交互、入口、状态与人工步骤不继承。
- `入湖环境`：原 `get_table_req_list` 把“测试”也置 1（缺陷）；Web 归一为 1/2/3，进入方案仍按 `environment in (1,3)` 且 `'离线' in method`。
- `数据库类型`：parse 产出 `tdsql_ms`，TableInfo 再映射成 `td_mysql`；Web 内部统一 `td_mysql`，tables_cfg 解析兼容 `tdsql_ms` / `tdsql-mysql版`。
- `crontab` 的分/日号取“运行日”与“次日”日号（原用 `time.localtime()`）；Web 必须用任务运行日期，保证同日重复运行产物一致。
- 引号转义：`getColumnNameStr` / `getSourceColumnNameStr` 原字符串带反斜杠转义；Web 用显式 `json.dumps` 或同规则转义，确保 XML 内字节一致。
- `TableInfo.getColumnType` 取样：7 段 `t/i/''`；列名 `id` 以外加引号、`$`→`_`。
- `.xls` 老格式：openpyxl 读不了 → 文件级 skipped + 中文提示（不再进入人工队列阻塞）。
- 原程序 `tasks.py` 里 `全量DI` 流程、`报告` 查询、`_dev` 表、`rollback` 脚本均已注释停用：Web 默认关闭，不擅自打开。
- golden 对比（`app/tests/test_golden_demo.py`）：用 `demo/3 入湖包生成/入湖/tables.cfg` 两条样本（日DI / 小时DI）喂 `demo` 的 `TableInfo/TableCreator/ViewCreator/TaskCreator`，与本实现 `table_ddl/view_ddl/odps_task` 的输出在 UUID 与时间戳归一化后逐字节一致；`demo/2 .../大P/周重抽节点生成.py` 与 `测试环境生成合并视图.py` 的节点/workflow XML 同样对齐；`demo/4 附/元数据探查.sql`、`大数据表探查.sql` 直接复制到 `app/templates/explore/` 作为模板；`demo/1 .../HuR/files/*.xlsx`、`table_list.txt`、`合并视图模板.xlsx` 用于解析回归。

### 5.8 provision（开通事项：先判断是否已具备；多数已具备，不生成申请单）

- 触发：`ingest` 的 enrich（湖内元数据匹配）之后、**拿到需求行与元数据覆盖情况才判断**（只有解析需求文档才知道要不要新建数据源/项目空间/网络/账号/元数据采集任务）；**没有独立的“仅开通”任务或入口**。不写 ODPS、不代提交工单、不自动建账号/数据源/项目空间。
- 判断规则（先判断，后按需生成；默认「已具备」）：
  - 项目空间：`exist_project('ods_{abbr}')` 或 `ods_{abbr}_secret_prod` → 已具备；不存在 → 仅该项「需申请（环境申请单）」。
  - 数据源 / 网络策略 / 只读账号 / 元数据采集任务：以湖内元数据是否已覆盖该系统/库为准——`dws_datalake_metadata_info` 命中该表，或该库/系统在元数据中有任意记录 → 全部视为**已具备**，不生成任何申请单（大多数情况）。
  - 元数据查不到该库（无任何记录）→ 标「待确认」，默认不生成；用户在开通事项里勾选「需要申请」（`PATCH /tasks/{id}/provision-items`）后，才生成只读账号 + 网络策略 + 数据源清单（含部署元数据采集任务）。
  - 字段完整性（`生产主库ip:port`、`生产备库或副本ip:port`、`生产database或OB集群:OB租户名`、`生产schema`、`生产建表user`、`源端联系人`、`需求提出人`）只用于申请单填充与提示，不作为门禁。
  - 若所有项都已具备 → 不生成 `01_开通申请/` 目录，交付包与 `00_操作指引.md` 自动省略申请步骤。
- 产出目录 `data/{task_id}/apply/`（仅「需申请」项生成；最终拷入 `out/deliver/01_开通申请/`；`{req_no}`=需求号，`{ver}`=任务运行时间；**默认不写工单号**，提单登记后在对应文本末尾追加 `工单号：{xxx}`）：
  1. **只读账号**：`创建只读账号({数据库类型标签})--{req_no}.txt` + `权限分配_{db_type}.sql`
     - 文本模板（对齐 demo 样例）：`老师好！因数据湖需接入「{system_name}」（{ABBR}），请您协助提交变更，申请数据库权限，期望{期望日期}前完成。` + `一、数据库变更` + `申请在以下{数据库类型标签}数据库上创建只读账号{account}，口令：{口令占位符}。` + 主机列表（每个 ip:port 一行）+ `database={db}` / `schema={schema}` / `owner={建表user}` + `分配权限脚本请参考附件` + `以上，感谢！`（默认不含工单号；`perm_ticket` 登记后末尾追加 `工单号：{perm_ticket}`）。
     - 账号默认 `jtsjzt2020`（可配置）；**口令只写占位符**（`<口令由台账/管理员填写且固定不变>`），不写任何真值。
     - 权限语句按 database_type 从 `app/templates/permissions/` 模板生成（原模板来自 demo `中台-数据库权限申请整理.zip`）：`mysql.sql`、`tdsql_mysql.sql`（额外提示 DBbridge IP `29.23.113.107` 加白：分布式加 CN+DN、集中式加 DN）、`tdsql_pg.sql`（对齐 demo 样例：`default_transaction_read_only = on`、`CONNECT`、`usage on schema {schema}/public`、`select on all tables in schema pg_catalog/{schema}/public`、`replication`、`alter default privileges for user {owner} in schema {schema} grant select on tables`）、`postgresql.sql`、`oracle.sql`（含 `LOGMINING`、开归档/补充日志、切 redo）、`ob_oracle.sql`（业务租户 + ROOT/SYS 租户两段）、`ob_mysql.txt`（提示需申请特权）、`clickhouse.sql`、`db2.sql`、`dm.sql`、`mongodb.sql`、`adb.txt`、`sqlserver.txt`；模板变量 `{account}/{db}/{schema}/{owner}` 由需求行填充。
  2. **网络策略**：`申请网络策略--{req_no}.txt` + `访问策略申请--{req_no}.xlsx`
     - 文本模板（对齐 demo 样例）：`老师好！因数据湖需接入「{system_name}」（{ABBR}）的{数据库类型标签}数据库，请您协助在云门户下发网络策略，变更内容详见附件。` + `以上，感谢！`（默认不含工单号；`net_ticket` 登记后末尾追加 `工单号：{net_ticket}`）。
     - sheet `访问策略申请` 表头：`应用系统名称（必填）, 动作（必填）, 源地址（必填）, 目的地址（必填）, 目的端口（必填）, 端口服务说明（必填）, 方向（必填）, 协议（必填）, 时效（必填）, 会话超时时间(选填), 备注`。
     - 行值：应用系统名称=`集团2020版数据中台`；动作=`新增`；源地址=`21.118.0.0/16`；目的地址/端口=把 `生产主库ip:port`、`生产备库或副本ip:port`、`测试库ip:port` 逐个拆分 IP 与端口；端口服务说明=`数据入湖`；方向=`单向`；协议=`TCP`；时效=`永久`；备注=工单号（提单登记后才有，可空）。
  3. **环境申请单/项目空间**：`数据中台环境需求申请单--{req_no}.txt` + `数据中台环境需求申请单--{req_no}.xlsx`
     - 文本模板（对齐 demo 样例）：`老师好！因数据湖需接入「{system_name}」（{ABBR}），申请创建1个MaxCompute和1个Dataworks空间（复用入湖原先的quota组，不额外占用计算资源），期望项目空间在{期望日期}前建出，绑定资源组可择期进行。感谢！` + `项目名：ods_{abbr}`（默认不含工单号；`proj_ticket` 登记后末尾追加 `工单号：{proj_ticket}`）。
     - xlsx 版式：sheet `Dataworks&MC` 第 1 行 `命名规则 | 数据层[_子公司简称]_CIMS源系统英文简称_环境分类[_Internal]`；第 2 行资源组说明（一级 `noprimary_daily_schedule, oneclick_prod_datax_schedule, unimportant_merge_schedule, unimportant_noprimary_schedule`；二级 `oneclick_prod_datax_sync, noprimary_daily_datax_sync`）；第 3 行 15 列表头 `序号, dataworks project, 数据层, 源系统名称, 环境分类, 管理员(授权), 所属系统, 系统所属机构, 模式, 备注, 计算资源, 存储资源, odps计算单元CU名称, odps任务云账号名称, odps引擎名称`；第 4 行空；第 5 行起每个 abbr 一行：`序号=1, ods_{abbr}, ods, {system_name}, 生产环境, gp20dmp_prod, 集团2020版数据中台, {system_belong 或 集团}, 简单模式, 数据入湖，请允许周期调度, 绑定datalake_ods_normal, 1T, datalake_ods_normal, ods_{abbr}, ods_{abbr}`。
  4. **新增数据源清单**：`创建数据源清单--{req_no}.md`
     - 两个项目空间各建一个：`ods_db_metadata`（元数据项目）与 `ods_{abbr}`（湖内项目）；
     - 湖内数据源名 = 5.6 的 `getDatasourceName`（oracle→`ods_{db}`、mysql→`{db}_ms`、oceanbase/ob_mysql→`ob_{db}`、tdsql→`td_{db}`、td_mysql→`td_{schema}`、dm→`dm_{db}`、db2→`db2_{db}`、clickhouse→`ch_{db}`、pg→`pg_{db}`、gaussdb→`gs_{db}`）；元数据项目用 `{prefix}_{abbr}_{db}`（OB 用 `{prefix}__{abbr}__{cluster}__{db}`，cluster 取租户名 `#` 后段；示例：`td_cp20itgms_itgms`、`td_itgms`、`ob__pt17autoqe__ob165_property_arm_cloudb__vela_rule`、`ob_vela_rule`）；
     - md 结构：`## {system_name}（ods_{abbr}）` → `### 一 ods_db_metadata 创建数据源`（数据源名 / JDBC URL / 账号 / 口令占位 / 备注）→ `### 二 部署元数据接入任务` → `### 三 ods_{abbr} 创建数据源`（同上）；工单号登记后，每条备注追加 `数据库权限申请{perm_ticket}，网络策略申请{net_ticket}，项目空间申请{proj_ticket}`（未登记不写）；
     - JDBC URL：oracle `jdbc:oracle:thin:@//{ip}:{port}/{db}`、mysql `jdbc:mysql://`、oceanbase/ob_mysql `jdbc:oceanbase://`、tdsql `jdbc:postgresql://`、tdsql_ms/td_mysql `jdbc:mysql://`、pg/postgresql/gaussdb `jdbc:postgresql://`、dm/db2/clickhouse `jdbc:dm|db2|clickhouse://`；OB 账号=`{account}@{db}#{cluster}`（cluster 取 `#` 后段）；
     - 提示：OB-MySQL `请申请特权。如无法连通，请协助联系数据库组。`；OB-Oracle `请尝试默认口令。如无法连通，请协助联系数据库组。`；TDSQL 类提示 DBbridge IP 白名单。
- 工单号登记（事后）：工单号是用户向公司工单系统提单后才生成的，事前不可能知道。`POST /tasks/{id}/tickets` 接收 `perm_ticket`、`net_ticket`、`proj_ticket`（均选填），写入任务并只更新文本类申请单与清单（末尾追加/更新单号），不重打 zip、不重跑流水线；不登记也照常出包（内容里本来就没有工单号行）。
- 数据库类型标签：`ob-oracle/ob/oceanbase→OB-Oracle`、`ob-mysql→OB-MySQL`、`tdsql/tdsql-pg版→TDSQL-PG`、`tdsql-mysql版/tdsql_ms→TDSQL-MySQL`、`mysql→MySQL`、`pg/postgresql→PostgreSQL`、`oracle→Oracle`、`db2→DB2`、`dm→DM`、`clickhouse→ClickHouse`、`gaussdb→GaussDB`、`mongo→MongoDB`、`adb→ADB`、`sqlserver→SQLServer`。

### 5.9 合并视图（view_merge，工具箱）

- 输入二选一：
  - 合并视图模板 xlsx（首 sheet 列：`project_name`、`exploded_table_name`、`table_name`（目标 union 表名））；
  - 或 `找表.sql` 参数（`v_source_table_list` 以 `|` 分隔、`v_system_list` 以 `|` 分隔）由服务只读查询 `ods_mc_meta.m_table` 生成同样三列：`ds=max_pt`、`type='TABLE'`、`pangu_file_num` 非空、表名 `rlike` 以源表名结尾、`project_name rlike '^ods_({systems})(_sit){0,1}$'`、排除已存在同名 union 表；union 表名规则：`a.name` 前缀属 `ob/td/dm/pg/ch/mg/gs` → `{prefix}_all_all_{src}`；非前缀且 `a.name rlike '^(.*)_ms_{src}'` → `all_ms_{src}`；否则 `all_all_{src}`。
- 提交即自动生成并跳到任务页交付物（无需再点确认）；输入行不合法 → 行级中文原因，不影响其他行。
- 排序 `(project_name, union_table_name, exploded_table_name)`，按 `(project_name, union_table_name)` 分组；每张 `exploded_table` 只读 `get_table(table, project)` 取 `comment` 与 `table_schema.columns`。
- 每组生成：
  - 合并列取交集（同名列保留，comment 取较长）；union 表 comment 去重后以 `+` 连接。
  - `odpssql_merge_{union}` 节点（ODPS_SQL，cron `00 00 00 * * ?`，folder `业务流程/view_merge/folderMaxCompute`，endEffectDate `253370736000000`，Parameter `bizdate=$bizdate`），节点 XML 与 SQL 文本逐字对齐 demo `get_nodes`：`create or replace view {project}.v_{union}(\n    {cols with comment})\nas\nselect  {cols} from {project}.{t1}\nunion\n...;\n\ndrop table if exists ...;\ncreate table if not exists {project}.{union} (\n    {cols with type, 不含 ds})\ncomment '{union_comment}'\npartitioned by (ds string comment 'yyyyMMdd')\nstored as aliorc lifecycle 7;\n\ninsert  overwrite table ... partition(ds='${bizdate}')\nselect  {nulls, 不含 ds};\n`；`ds` 列只进 view 列清单与 union 选择列，不进建表列与 null 列表。
  - `start_{union}` 节点（VIRTUAL，folder `业务流程/view_merge/folderGeneral`）：
    - 非 `_sit`：只读查 `adm_gp20dmp_prod.dws_fct_datalake_table_task_relation_df`（`ds=max_pt(...)`、`is_end_node=1`、`node_type=0`、`start_effect_date<now()`、`end_effect_date>now()`、`project_name={project}`、`table_name in (...)`），把 `node_project_name.node_name` 作为多个 Inputs 并在 Code 写 `--@extra_input=...`；
    - `_sit` 项目：不生成 `start_` 节点，merge 节点 Input 直接用 `{project}_root`。
- 节点 XML / workflow 文本逐字对齐 demo：`<?xml version="1.0" encoding="UTF-8" standalone="no"?>` + `    <Workflow dmObjectType="WORKFLOW" ... name="view_merge" scheduled="true" ... version="V3">`；`<Nodes>` 内先输出该项目全部 `start_` 节点、再输出全部 `merge` 节点（各节点间 `\n`）；保留 demo 写法（`dmObjectUuid="'{uuid}'"`、`<root>false</root>`、CDATA、`</Workflow> ` 尾随空格）；UUID 确定性生成。
- 输出：`out/deliver/` 每个项目一个 `{project}_{ver}.zip`：`project.xml`（无 XML 头，`<Project dmObjectType="PROJECT" dmObjectUuid=... name="{project}" owner="5254033026945094004" uniqueKey=.../>`）+ `src/workflows/BUSINESS_View_Merge/workflow.xml`；zip 内 POSIX 路径。与 demo 结构一致：`ods_pt18nauto_{ver}.zip`（生产，有 `start_` 节点）与 `ods_pt07aut_sit_{ver}.zip`（`_sit` 无 `start_` 节点）。

### 5.10 周重抽节点（weekly_reextract，工具箱）

- 输入 `table_list.txt`：每行 `{project}.{lake_table} {src_schema}.{src_table} {datasource}`；`#` 开头跳过；不匹配 `^[^\.]+\.[^\.]+ [^\.]+\.[^\.]+ [^\.]+$` → 该行中文原因（可在页面修改文本后重新生成），不影响其他行。
- 提交即自动生成；页面提供原文本编辑（textarea）与“重新生成”。
- 按 `(project, lake_table)` 排序；每张表生成 `BUSINESS_周重抽_{lake_table}/workflow.xml`（Workflow name=`周重抽_{lake_table}`、version=`V3`）。
- 每表 3 个节点（cron 均 `00 00 17 ? * 6`，`周重抽ok` 为 `00 00 17 * * ?`）：
  1. `mc_di_{lake_table}__week`（DI，folder `业务流程/周重抽_{lake_table}/folderDi`，Input `{project}_root`，Output `{project}.mc_di_{lake_table}__week`）：列取只读 ODPS 表 schema（排除列名严格为 `ds`，列名写成 `\"COL\"`，Reader 列整体 `.upper()`、Writer 列原样）；stepType 由数据源名推导（结尾 `_ms`→mysql、`ods_`→oracle、`ob_`→apsaradb_for_oceanbase、`dm_`→DM、`td_`/`pg_`/`gs_`→postgresql，否则空）；Reader 表 `{src_schema}.{src_table}`、Writer `odps_first` 表 `{lake_table}`、partition `ds=${d2}`、truncate true、envType 0；Parameter `bizdate=$bizdate d2=${yyyymmdd-1}`；Code 为 CDATA 内 `\&quot;` 转义 JSON（对齐 demo 原文）。
  2. `pymerge_{lake_table}__week`（PYODPS3，folder `业务流程/周重抽_{lake_table}/folderMaxCompute`，Code 逐字对齐 demo：`##@resource_reference{"pymerge_common__week.py"}` + `import sys` / `import os` / 空行 / `sys.path.append(os.path.dirname(os.path.abspath('pymerge_common__week.py')))` / 空行 / `from pymerge_common__week import pymerge` / 空行两行 / `if __name__ == '__main__':` / `    pymerge(args['project_name'],args['table_name'])`，Parameter `project_name={project} table_name={lake_table}`，Input 前一节点，Output `{project}.pymerge_{lake_table}__week`）。
  3. `周重抽ok_{lake_table}`（VIRTUAL，folder `业务流程/周重抽_{lake_table}/folderGeneral`，Input 前一节点，Output `{project}.周重抽ok_{lake_table}`）。
  - 三个节点属性逐字对齐 demo（`endEffectDate="253402185600000"`、`resourceGroup/diResourceGroup`、`extraConfig`、`<root>false</root>` 等）；Workflow 头 `standalone="no"`、2 空格缩进；UUID 确定性生成。
- 输出：`out/deliver/{project}_{ver}.zip`（`project.xml` + 每个表一个 `BUSINESS_周重抽_{table}/workflow.xml`）。

### 5.11 入湖探查 SQL（explore，工具箱）

- 依据 `docs/入湖探查程序建表.txt`、`docs/入湖探查4.0.py`、`4 附/大数据表探查.sql`、`4 附/元数据探查.sql`。Web 只生成 SQL 文本（不执行、不写 ODPS）。
- 表单给默认值（`ver` 默认当天 `yyyyMMdd`，表清单 placeholder `sys#table,sys2#table2`），提交即出结果并可直接复制。
- 建表 DDL 直接采用 `入湖探查程序建表.txt` 的 9 张表结构：`ods_mc_meta.lake_cfg_tables_to_in/project_info/table_info/partition_info/view_info/task_info/source_table_info/source_info/explorer_result`（分区 `dt string`，`stored as aliorc lifecycle 3`）；
- 写 `lake_cfg_tables_to_in`（`from values(...)`）→ 两轮补漏（对齐 `入湖探查4.0.py`）：轮 1 `project_info` 按 `project_list rlike`、`table_info` 按 `lower(project_name)||'!'||lower(table_name) rlike`、`source_table_info` 按 `lower(system_name)||lower(source_table_name) in (...)`；轮 2 `project_info` 按 `^ods_[a-z]{2,4}[\d+]{2}[^_]+$`、`table_info` 仅 `lower(table_name) rlike`、`source_table_info` 按 `lower(source_table_name) in (...)`；每轮生成各 `lake_cfg_*` INSERT 与结果 `select concat_ws('\n',collect_set(...)) ... group by a.rn div 250`；轮 1 末尾回写 `lake_cfg_tables_to_in`（not exists 于 source_info）；
- 末尾 `alter table ... lake_cfg_explorer_result drop if exists partition(dt='{ver}')` 并给出 `select record_time, result_text ...`；
- 另生成 `元数据探查.sql`（`v_system_list`、`v_table_list`）与 `大数据表探查.sql`（`v_project_express`、`v_table_express`）：直接复制 `demo/4 附/` 原文件到 `app/templates/explore/`，保留 `${v_*}` 占位符原样输出。

## 6. Web 层（易用性契约）

### 6.1 信息架构与通用原则

- 三个页面：首页 `GET /`、任务列表 `GET /tasks`、任务页 `GET /tasks/{id}`（总览 / 需求与方案 / 交付物 三个 tab）。
- 纯原生 HTML/CSS/JS（`app/static/app.css`、`app/static/app.js`），无框架、无外链（系统字体栈，图标用内联 SVG/字符）。
- 默认只呈现「现在该做什么」和「结果是什么」；高级/兜底折叠；主操作唯一醒目；任何等待有中文进度；任何结果可预览、复制、下载。
- 术语小抄（可折叠）随页提供：入湖配置（tables.cfg）、入湖包、合并视图、周重抽、系统推定、未生成。

### 6.2 首页

- 顶部：产品名 + 一句话「上传需求文档，自动生成入湖方案、DataWorks 节点包与开通申请单」。
- 主上传区（页面最大的元素）：拖拽或点击选择，**支持一次多选、多次追加、× 移除**；提交按钮「开始分析」；提示：「支持多份 .xlsx 需求文档；文件名不合规也能识别（需求号尽量从文件名提取）」；旁边「下载需求模板」（`/template.xlsx`）。
- 工具箱（次区，卡片）：合并视图、周重抽节点、入湖探查 SQL；每卡 1 行说明 + 展开的内联表单（不跳新页）；提交后直接进任务页。**没有“仅开通申请单”入口**：需要开通什么必须先解析需求文档才能判断（见 0.2 共识 1）。
- 最近任务（最多 8 条）：任务名（首个需求号 / 文件名）、状态一句话、时间、查看 / 下载；更多 → `/tasks`。
- 空态：无任务时给「上传第一份需求文档试试」+ 模板下载。

### 6.3 任务页头部

- 标题：任务名（首个需求号 + 系统简称列表，过长省略）；副标题：创建时间、任务类型、上传文件数。
- 状态 pill + 一句话：
  - `processing`：`正在匹配湖内元数据 · 60%`；
  - `review`：`已生成，3 项系统推定、1 行未生成`；
  - `ready`：`已生成，全部就绪`；
  - `failed`：`处理失败：{一句话原因}`。
- 进度条（仅 processing）：细条 + 中文阶段名（读取需求文档 → 校验需求信息 → 匹配湖内元数据 → 判断开通事项 → 生成入湖方案 → 生成入湖配置 → 打包交付物）。
- 主操作：`下载交付包`（ready/review 可用；processing 时禁用并说明原因）、`刷新元数据`（次级）、更多菜单（`重试`、`删除任务`）。
- 失败态：错误卡（发生了什么 / 原因 / 建议）+ `重试` 按钮（`POST /retry`）。

### 6.4 Tab 总览

- 摘要卡片：系统数、需求表数、新建表、新建视图、DI 节点数、预估总容量 GB、待复核（推定）数、未生成行数。
- 「下一步建议」提示条（按优先级只显示最重要一条）：
  - 有 skipped → `有 m 行未生成，先处理它们`（点击切到总表并筛「未生成」）；
  - 有 assumed → `有 n 项为系统推定，建议快速复核`（点击筛「系统推定」）；
  - 全部就绪 → `可直接下载交付包；工单号提单后回来登记即可`。
  - 未配置 ODPS 凭据（`UnavailableProvider`）→ 总览顶部提示条明确提示「未配置 ODPS 只读凭据（环境变量 ODPS_ACCESS_ID / ODPS_ACCESS_KEY），无法匹配湖内元数据与判断开通事项；方案行标记未生成，可修改表信息后重试」，仍可下载解析结果。
- 高级卡（折叠）：显示本次入湖配置来源（MaxCompute 只读直查 / 系统聚合快照 / 上传覆盖）、`下载 tables.cfg`、以及兜底上传覆盖表单。
- 工单信息（折叠卡，**提工单后回来登记**）：`perm_ticket` / `net_ticket` / `proj_ticket` 输入 + 保存（`POST /tickets`）；说明文案「工单号是提完公司工单后才生成的，事前不用填；生成内容默认不含工单号，登记后会追加到对应文案末尾」；保存 toast「已追加工单号」。
- 开通事项（仅当存在「待确认 / 需申请」项时显示）：列出 项目空间 / 数据源 / 网络策略 / 只读账号 / 元数据采集任务 的状态（已具备 / 待确认 / 需申请）与「需要申请」开关（`PATCH /provision-items`）；说明「多数数据源已建好，已具备项不会生成申请单」。
- 术语小抄（折叠）。

### 6.5 Tab 需求与方案（全量总表）

- 顶部工具条：搜索框（需求号 / 系统 / 库 / 表 / 问题文案）；状态筛选 chips：`全部 N`、`需关注 M`（assumed + skipped）、`系统推定`、`未生成`、`已修改`、`自动完成`；按系统下拉；右侧：`导出方案 xlsx`（`/plan.xlsx`）、`放弃修改`（有 dirty 时出现）。
- 列（左侧冻结）：`#` 行号、状态徽标（hover 显示状态 + 依据 / 原因）；
  - 只读：来源文件（截断 + tooltip 完整名）、需求号、系统英文简称、数据库类型、数据库、schema、源表名、时间戳字段、湖内表名、湖内视图名、是否已入湖、源数据量、预估容量(GB)、定时、初步方案、备注、问题 / 依据；
  - 可编辑（白名单）：需求号、系统英文简称、数据库类型（下拉）、数据库、schema、源表名、时间戳字段、入湖环境（下拉：生产 / 测试 / 生产测试）、入湖方式（下拉：离线 / 实时）、初步方案（多选 popover：建表 / 建视图 / 日DI / 月DI / 增量DI / 小时DI / 重抽）、定时（0–23）、备注（多行）、预估容量（数字）；其余列只读。
  - 中文列名由 `FIELD_LABELS` 集中定义；列头 tooltip 一句话说明字段来源与规则。
- 表格交互（必须在原生 JS 实现）：
  - 拖拽框选（单元格 / 行号 / 列头）；`向下填充` 按钮与 Ctrl/⌘+D；聚焦单元格右下角填充柄向下拖拽；Enter / Shift+Enter 跳行；Esc 取消选择；列宽拖拽；滚动容器底部 `padding-bottom: 24px`（单行时横向滚动条不遮行）。
  - 双击 / Enter 进入编辑；编辑后自动保存（debounce 800ms → `PATCH /rows`）；顶部出现黄色条「已保存修改，点击『应用并重新生成』刷新交付物」+ 按钮（`POST /regenerate`）。
  - 行尾菜单：`跳过此行` / `恢复`、`查看详情`。
  - 行详情抽屉（右侧 480px，移动端全屏）四段：
    1. 来源：文件名 / sheet / 行号 + 原始单元格原文；
    2. 湖内元数据快照：湖内表 / 视图 / 任务 / 分区 / 行数 / 容量 / 查询时间；
    3. 自动判定依据：逐条规则（如「未填时间戳且入湖方式=离线 → 取日DI」）；
    4. 生成预览：建表语句、视图语句、节点名与 cron（只读代码块）。
  - 编辑即时校验（中文提示）：初步方案至少 1 项；定时 0–23 整数；预估容量 ≥ 0；需求号 / 表名非空。
  - 空态 / 全部就绪：显示「全部就绪，可直接下载交付包」。

### 6.6 Tab 交付物

- 按操作顺序分组：`00 操作指引`、`01 开通申请`（仅当有需申请项；多数任务没有）、`02 建表与视图`、`03 DataWorks 包`、`04 工单文案`、`05 待处理清单`（有 skipped 才有）。
- 文件行：
  - 文本 / SQL / Markdown：点击展开内联预览（等宽、可复制）+ `复制`、`下载`；
  - 二进制（zip / xlsx / docx）：大小 + `下载`；zip 展开显示文件树摘要（workflow 名、节点数、表数）；
- 主按钮 `下载交付包`（`GET /tasks/{id}/download`；提示含 `00_操作指引.md`）。
- processing：占位骨架「正在生成…」；failed：重试入口。

### 6.7 文案与状态字典（页面主文案不得直接出现内部英文）

- 阶段：`parse`→读取需求文档；`validate`→校验需求信息；`provision`→判断开通事项；`enrich`→匹配湖内元数据；`plan`→生成入湖方案；`assemble`→生成入湖配置；`package`→打包交付物。
- 任务状态：`processing`→处理中；`review`→已生成（有 n 项待复核）；`ready`→已生成；`failed`→处理失败。
- 行状态：`ok`→自动完成；`assumed`→系统推定；`skipped`→未生成；`edited`→已修改。
- 问题文案三段式：`{发生了什么}；原因：{...}；建议：{...}`。
- 术语对照：需求分析=从需求文档读到的表；湖内元数据=数据湖里已有的表/任务信息；入湖配置（tables.cfg）=生成建表/节点/工单的内部清单（可来自 MaxCompute 直查/系统聚合/上传）；交付包=最终给你的 zip；系统推定=系统按规则猜的值（可改）；未生成=缺关键信息，这行没进包；工单号=提工单后公司工单系统生成的申请号（事后登记，不预填）。
- 内部英文状态、字段名、目录名只允许出现在行详情、小抄与预览代码中。

### 6.8 轮询与体验细节

- `processing` 时每 1.5s 轮询 `/status`，离开 `processing` 即停止；页面刷新保持当前 tab（URL hash）。
- 保存修改 / 保存工单成功用 toast（2 秒消失）；删除需二次确认；按钮有 loading 态防重复提交；失败文案可复制。
- 宽度 < 900px：卡片堆叠、总表横向滚动、抽屉全屏。

## 7. 开发期省 token 规则（编码助手必须遵守）

每次只读 skill.md + 当前模块接口文件，不读全仓。

先输出 ≤5 行计划，再输出 unified diff；新文件 ≤120 行，超了拆分。

只输出改动文件，不重复已有代码；用路径和符号引用。

不写解释性注释、README、大段示例数据、多余测试；只保留接口 docstring 和关键断言。

修复时只贴报错 + 相关 10 行，不重贴全文件。

不讨论技术选型；不生成任何 LLM 调用、prompt、计费、峰谷调度代码。

每阶段验收后停止，不主动扩展功能。

模型输出只用于代码，不写入业务数据。

非紧急的大段生成/重构尽量安排在闲时窗口；运行期代码不包含任何闲时判断。

通用提示：

```text
读 skill.md 和 {接口文件}。实现 {文件} 的 {函数}。输入/输出见契约。
仅输出 unified diff，≤120 行；不解释；不新增依赖；不调用外部模型。
无法确定先问一个短问题。

```

## 8. 实现顺序

阶段 0：骨架与数据模型
config.py、models.py（RowState/行依据/覆盖）、storage.py（任务表含 status/phase/counts/tickets；`rows/overrides.json` 读写；任务目录 `input/plan/apply/rows/out/deliver`）。

阶段 1：parse（宽松识别）
services/parse.py：多文件 / zip 解包、文件名正则优先 + 需求号推定、表头关键字映射、清洗、行来源记录（文件/sheet/行号/原文）、不参与条件记 skipped。

阶段 2：validate（自动推定）
services/validate.py + metadata/provider.py：exist_project 缺失标 assumed 不阻断；白名单模糊匹配 + 原值兜底；服务不可用（UnavailableProvider）给出中文提示且不崩。

阶段 2.5：provision（先判断、按需生成）
services/provisioning.py + builders/apply_docs.py + metadata/datasource.py：在解析出需求行后按系统/库判断项目空间 / 数据源 / 网络策略 / 只读账号 / 元数据采集任务是否已具备（多数已具备 → 不生成任何申请单）；仅缺失项与用户勾选项生成对应材料；`provision-items` 开关；工单号只做事后登记追加，不预填、不作门禁。

阶段 3：enrich
metadata/provider.py、metadata/cache.py、services/enrich.py：两轮只读查询 + 匹配；未命中 / 单行失败标 skipped 与原因；派生列与预估容量。

阶段 4：plan
services/plan.py：规则引擎 + 推定优先级 + 多命中/零命中不阻断；用户 override 优先；方案 xlsx 导出。

阶段 5：assemble（入湖配置）
services/tables_cfg.py + metadata/provider.py：三来源——MaxCompute 只读直查（首选，只读 SQL 守卫，失败回退）/ 系统等价聚合（始终可用，结果对齐）/ 上传 cfg（兜底）；三者归一为 `TableCfgRow`；skipped 行排除并汇总原因。

阶段 6：package + 交付包
builders/table_ddl.py、view_ddl.py、odps_task.py、zip_builder.py、docx_builder.py、notice.py、services/package.py、services/deliverables.py：交付目录结构、`00_操作指引.md`、`05_待处理清单.md`、manifest（counts/warnings）、交付物清单与文本预览数据。

阶段 7：周边任务
services/view_merge.py、weekly_reextract.py、explore_sql.py（输入宽松 + 行级原因 + 默认参数）。

阶段 8：Web API
routes.py：页面 + `POST /tasks`、`GET /status`、`GET/PATCH /rows`、`POST /regenerate`、`POST /tickets`（事后登记）、`PATCH /provision-items`、`GET /deliverables`、`GET /preview`、`GET /download`、兼容下载、`POST /retry`、`POST /tables_cfg`、`DELETE /tasks/{id}`、`GET /template.xlsx`；后台线程执行；无独立 provision 任务入口。

阶段 9：Web 页面重做
static/app.css、static/app.js；base/index/tasks/task 模板：上传队列、任务页三 tab、摘要与下一步建议、全量总表（框选/填充/填充柄/列宽/筛选/自动保存/dirty 条）、行详情抽屉、交付物中心（预览/复制/下载）、工单信息折叠卡、术语小抄、轮询与 toast、中文状态与错误三段式。

阶段 10：测试
用例覆盖：宽松需求号/推定/不参与、validate 推定与不阻断、enrich 未命中 skipped、plan 多命中优先级/零命中、assemble 三来源与回退、开通判断（已具备不生成 / 缺失按需 / 勾选生成）、工单号事后追加、交付包结构与操作指引、status/rows/PATCH/regenerate/tickets/provision-items/discard/deliverables(含 zip_summary)/preview/download/retry/delete、多文件上传与同名防覆盖、未就绪 303、总表渲染回归、golden 逐字节（UUID/时间戳归一）、同日确定性。

## 9. 验收清单

□ 上传需求文档后**无需任何点击**即自动跑完并生成交付包；页面只要求用户复核/修正/下载。
□ 非关键信息缺失（工单号、project 不存在、白名单未命中、入湖环境/方式为空、多/零 DI 关键词）不阻塞出包，且对应行/字段有「系统推定」标记与依据。
□ 只有无法确定目标表的行才「未生成」，且总表与 `05_待处理清单.md` 均写明原因 + 建议；不影响其他行进包。
□ 全量需求行在「需求与方案」总表中可看/可筛/可改；预定字段可编辑并有中文校验；修改自动保存，点一次「应用并重新生成」刷新交付物。
□ 总表支持拖拽框选、向下填充（按钮 + Ctrl/⌘+D）、填充柄拖拽、Enter 跳行、列宽拖拽、状态筛选与搜索；单行时横向滚动条不遮挡。
□ 行详情抽屉含来源（文件/sheet/行号/原文）、元数据快照、判定依据、生成预览。
□ 交付物按操作顺序分组，文本可在线预览与复制，zip 有内容摘要；`下载交付包` 一键给出含 `00_操作指引.md` 与 `manifest.json` 的 zip。
□ 工单号无需预先填写（提单后才有）：生成内容默认不含工单号；提单后登记 `perm_ticket`/`net_ticket`/`proj_ticket` 只在对应文案末尾追加，不重打 zip、不重跑元数据。
□ 页面主文案无内部英文状态/字段名；任务状态、阶段、问题描述均为中文；问题按「发生了什么/原因/建议」呈现。
□ 页面无前端框架、无外链 CDN；`processing` 时轮询进度，非 processing 停止；失败有原因与重试；删除需确认。
□ `grep -R "openai\|deepseek\|requests\|httpx" app/` 无外部模型/API 调用（pyodps 只读查询除外）。
□ 元数据只读；按查询键缓存快照；`refresh_metadata` 才绕过缓存；单行失败不拖垮整体；不把未匹配伪装成“上游不存在”。
□ 方案设计 xlsx 两 sheet 列序与原程序一致，不含 VLOOKUP 公式、不含 2 列 SQL 残留；`plan.xlsx`/`tables.cfg` 可下载。
□ 入湖配置（tables.cfg）每行 18 段 `#` 分隔、列 `!` 分隔、索引 0–17 与 TableInfo 对齐；支持三来源（MaxCompute 只读直查首选 / 系统等价聚合 / 上传 cfg 兜底）且结果一致，不要求用户必须导出 cfg。
□ 建表/视图/DI/ODPS_SQL/zip XML 与 demo 样本 golden 一致（含 flowName、节点名、cron、folder、参数）；`test_golden_demo.py` UUID/时间戳归一后逐字节相等。
□ 输出保持下游契约：`02_建表与视图/建表与视图_{ver}.sql`、`03_DataWorks包/ods_{fixedSystem}__{ver}.zip`、`工单话术_{ver}.txt`、`待办提醒_{ver}.txt`、`变更说明_{ver}.docx`；zip 内 POSIX、LF、UTF-8。
□ 全量流程、报告查询、`_dev` 表默认关闭；命中 `全量DI` 只记 warnings。
□ 开通事项先判断后生成：多数已具备时**不生成** `01_开通申请/`；仅缺失（如 project 不存在）或用户勾选「需要申请」的项生成，且不含真实口令（仅占位符）；权限 SQL 按 database_type 从模板生成。
□ 无独立“仅开通”任务/入口；开通判断基于解析出的需求行（须先解析需求文档）。
□ `view_merge`/`weekly_reextract`/`explore` 提交即出结果；与 demo 结构一致（`_sit` 无 `start_` 节点、周重抽 3 节点与 cron、探查只输出 SQL）。
□ 多文件上传累积全部解析；同名同内容去重、同名异内容 `_2` 另存；`.xls`/坏文件只影响自身并给中文指引。
□ 所有路径用 pathlib.Path，读写显式 encoding="utf-8"；ODPS 凭据只从环境变量读；Web 不明文展示密码。
□ 后台线程执行任务，路由不阻塞；同日重复运行产物确定；同内容文档复用解析结果。
□ 无 LLM client、prompt、token 计费、峰谷调度代码。
□ pytest 全绿（含 golden、流水线、路由/API、周边服务、模板/总表回归）。

## 10. 红线

- 运行期任何外部模型/外部 API 调用（内网 ODPS 只读元数据查询除外）。
- 对 ODPS / DataWorks 做任何写操作（建表、建视图、写分析结果表、创建/修改节点）。
- 在路由中同步跑长任务。
- **把非关键信息设为流程门禁**：工单号、项目空间存在性、数据源就绪、白名单未命中、入湖环境/方式为空、DI 关键词多/零命中，一律不得阻塞出包（只能标推定/提示）。
- **要求用户手工执行 SQL、改 Excel 中间文件、上传 tables.cfg 才能得到结果**（DBeaver 仅折叠兜底）。
- 把元数据缺失伪装成全自动或“上游不存在”；查不到必须明确标「未生成」+ 原因；推定值不带标记也不允许。
- 产出未生成行的半成品包（skip 行不得进入建表 SQL / tables.cfg / zip / 话术统计）。
- 页面主文案直接暴露内部英文状态/字段名/目录（`needs_input`、`parse`、`skipped` 等只可在小抄/详情/代码中）。
- 让用户手工编辑中间文档来驱动下一步；让用户重传文档才能改一行。
- Windows 路径拼接、依赖系统默认编码；zip 用 `\` 或 CRLF。
- 擅自打开默认关闭的全量流程、报告查询、`_dev` 表。
- 把 accessId/accessKey 硬编码进代码或文档；在申请单/产物中写入真实口令或密码（只留占位符）。
- 代提交工单/审批、自动建账号/网络策略/项目空间/数据源。
- 合并视图/周重抽/探查执行 ODPS 写操作（只生成 zip / SQL 交付物）。
- 跳过开通判断直接出包，或不加判断就默认生成全套开通申请单（必须先解析需求、再判断；多数已具备不生成，仅缺失/勾选项生成）。
- 把工单号作为生成/下载/打包的前置条件，或在生成内容里预填工单号（工单号是提单后才有，只能事后登记追加）。
- 要求用户必须导出 `tables.cfg` 才能生成交付包（应优先直查 MaxCompute 或系统聚合；cfg 仅为兜底）。
- 引入前端框架 / 外部 CDN / 外部字体或图标库。
- 让编码助手整仓输出、重复贴代码、写长篇解释。
- 把 SQL 模板残留列当成正式字段。
