# skill.md — DataWorks 批量入湖 Web 化（合并流水线 · 开发期省 token · 运行期内网）

## 0. 边界（先读，避免做错）

- 目标：把三个 Windows 独立程序 + 一段人工 SQL 中间步骤合并为 Linux 上的单体 Web 服务。用户上传需求文档后，一个任务自动跑完，不再人工搬运中间文档。
- 原链路（`demo/` 即原程序，改造逐函数对照）：
  1. `demo/1 需求工作/HuR`：遍历需求 Excel（文件名正则 `(?i)^([a-z0-9]+\-\d{6}\-\d{3})_Fr[^\-]+\.xls[x]{0,1}$`），清洗空行空列与空白，校验 CIMS英文简称 / 生产database / 入湖环境 / 入湖方式，推断工单负责人。
  2. `demo/2 .../大P/入入入湖`：`get_req_files` 收集文件 → `get_table_req_list` + `table_req` 解析需求行 → `generate_plan` 两轮只读查询 ODPS → 写 `output/!方案设计_{ver}.xlsx`（`需求分析结果` + `探查数据` 两 sheet，含 VLOOKUP 公式）；人工在 xlsx 补 `初步方案` 并落库 `ods_mc_meta.t_inlake_analysis_results_0018673`（原靠 xlsx 末两列 SQL 模板拼接，属手工环节）。
  3. 中间步骤（保留为契约）：在 DBeaver 用 ODPS 连接执行 `./doc/tablesCfg生成脚本.md`（= `入湖/docs/生成table_cfg(NEW).sql`，把 `FROM ods_mc_meta.? Res` 的 `?` 换成 `t_inlake_analysis_results_0018673`），取 `_conf_` 列多行结果存 `./tables.cfg`。
  4. `demo/3 入湖包生成/入湖`：`tasks.py` 读 `tables.cfg`（去重 + 整行字符串排序）→ `TableCreator` 建表 DDL、`ViewCreator` 建视图 DDL、`TaskCreator` DI / ODPS_SQL / 全量流程 XML、`FileCreator` 打 zip、`工单话术` / `待办提醒` / `DocxCreator` 变更材料。
  5. 周边能力（本次升级为正式模块，见 5.8–5.11）：
     - 合并视图：`大P/生成合并视图/生成合并视图.py`、`测试环境生成合并视图.py`、`input/找表.sql`、输出 `ods_{project}_{ver}.zip`（含 `BUSINESS_View_Merge/workflow.xml`）；
     - 周重抽节点：`大P/周重抽节点生成/周重抽节点生成.py`、`input/table_list.txt`、输出 `ods_{project}_{ver}.zip`（每个表一个 `BUSINESS_周重抽_{table}/workflow.xml`）；
     - 入湖探查：`入湖/docs/入湖探查4.0.py`、`入湖探查程序建表.txt`、`4 附/大数据表探查.sql`、`4 附/元数据探查.sql`；
     - 开通准备：只读账号权限（`中台-数据库权限申请整理.zip` 中 ADB/ClickHouse/DB2/DM/MongoDB/MySQL/OB-MySQL/OB-Oracle/Oracle/PostgreSQL/TDSQL-MySQL/TDSQL-PG/SQLServer 各库模板）、云门户网络策略（`20261204_申请网络策略--I26120402949.txt/.xlsx`）、数据中台环境申请单/项目空间（`20261204_数据中台环境需求申请单--I26120402889.txt/.xlsx`）、新增数据源清单（`创建数据源和元数据示例.txt`）、以及 `4 附/入湖准备表.zip`（`dwd_datalake_metadata_columns.sql`、`dws_datalake_metadata_info.sql`）。
- 合并后：`plan` 的结构化行替代 xlsx 公式与人工落库；`tables_cfg` 阶段用等价只读 SQL（Python）确定性生成 `tables.cfg`，同时允许上传 DBeaver 导出的 `tables.cfg` 覆盖；周边能力（合并视图/周重抽/探查/开通申请单）作为同一 Web 服务的其他任务类型与产物，不再依赖人工跑脚本与手写申请单。
- 运行期：公司内网，纯本地 Python。不调用 DeepSeek/OpenAI/任何外部 LLM、不调外部 API；唯一外部依赖是内网 ODPS **只读**元数据查询（pyodps，`options.sql.settings = {'odps.sql.hive.compatible':'true','odps.sql.submit.mode':'script'}`；endpoint `http://30.38.7.139/odps/api`、tunnel `http://30.38.7.139/tunnel`、project `cdm_gp20dmp_pub`；DBeaver JDBC 串见 `demo/4 附/DBeaver配置.txt`，accessId/accessKey 只从环境变量读取，不硬编码）。不写 ODPS、不提交建表/建视图/建任务、不调 DataWorks API、不代提交工单/审批、不自动建账号/数据源；周边能力只产出 zip / SQL / 申请单草稿。
- 开发期：可用 DeepSeek V4 Flash 辅助写代码。非紧急的大段生成/重构尽量安排在闲时窗口；交互式小修即时处理。目标仍是减少总 token，闲时规则不进入程序逻辑。
- 禁止生成：LLM client、prompt 模板、token 计费、峰谷调度、缓存命中统计、运行期模型调用代码。

## 1. 技术栈固定（不讨论选型）

Python 3.11 + FastAPI + Jinja2 + pydantic + SQLite + openpyxl + xlsxwriter + python-docx + pyodps + zipfile + pytest。
单进程；任务用 `concurrent.futures.ThreadPoolExecutor` 后台执行。
不用 Redis、Celery、APScheduler、前端框架；不引入 pandas；运行期不写 VLOOKUP 公式，Excel 直接写计算好的值。

## 2. 合并后的流水线与状态机

一个 Web 服务承载多类任务（`task_type`），主链路 `ingest` 内部八个幂等阶段：

```text
received
  → parse       需求 Excel 清洗 + 表头解析（HuR.process_excel / 大P.get_table_req_list）
  → validate    系统英文简称/project 存在性、生产database 白名单、入湖环境/入湖方式（HuR 校验）
  → provision   开通检查：缺项目空间/只读账号/网络策略/数据源 → 生成申请单草稿并挂起待回填工单号
  → enrich      两轮只读 ODPS 元数据查询（大P.generate_plan 的元数据 SQL）
  → plan        规则引擎生成方案设计行（需求分析结果 27 有效列）；定时/备注/预估容量
  → confirm     needs_input 修复 + 人工补录（初步方案、定时、备注、预估容量、工单号）
  → tables_cfg  生成 tables.cfg（等价 生成table_cfg(NEW).sql）或接收 DBeaver 上传的 tables.cfg
  → package     建表与视图.sql + DataWorks 节点 zip + 工单话术 + 待办提醒 + docx + manifest
  → ready
异常：needs_input / failed
```

- 任务类型（共用同一套存储、状态机、后台线程、needs_input 队列与下载机制）：
  - `ingest`：主链路（上面的 parse → … → package）；
  - `provision`：仅做开通准备（parse → provision → 回填工单号 → ready）；
  - `view_merge`：合并视图 zip（见 5.9，输入合并视图模板 xlsx 或 `找表.sql` 参数）；
  - `weekly_reextract`：周重抽节点 zip（见 5.10，输入 `table_list.txt`）；
  - `explore`：探查 SQL 生成（见 5.11，可选，只产出 SQL）。
- needs_input 不是失败，是异常确认队列：只列有问题的行和字段，用户在 Web 补完可继续，不重传文档、不改中间 xlsx。
- 每个阶段幂等；同一需求文档按内容 hash 复用解析/校验结果；元数据按查询键缓存快照（记录查询时间）。
- 方案设计 xlsx 只是人的视图；下游契约是结构化行 `PlanRow`（需求分析结果 列）与 `TableCfgRow`（tables.cfg 18 段）。
- 任务状态：received → parsed → validated → provisioning → enriched → planned → confirmed → tables_cfg_ready → packaged → ready；异常 needs_input / failed。

## 3. 数据来源三分法

| 来源 | 字段 |
| --- | --- |
| 需求文档解析（parse） | 需求号（文件名 `^([a-z0-9]+-\d{6}-\d{3})_Fr` 第 1 组）；CIMS源系统中文名、CIMS英文简称、入湖环境、入湖方式、数据库类型、生产database或OB集群:OB租户名、生产schema、源表名、物理主键、时间戳字段/增量条件、生产主库ip:port、生产备库或副本ip:port、测试database或OB集群:OB租户名、测试schema（Mysql、MongoDB不填）、测试库ip:port、需求提出人、备注 |
| 元数据只读读取（enrich） | `dws_datalake_metadata_info`：上游是否存在、是否已入湖（任务节点/视图非空）、是否有视图、物理主键 `pk_columns`、源数据量 `source_table_row_num`、湖内数据量 `lake_latest_row_num`、湖内表名预估 `lake_table_name_estimated`、湖内视图名 `lake_view_name`、当前最大分区 `lake_latest_partition_name`、任务节点 `lake_task_name`、上次完成时间 `lake_task_latest_finish_time`、源系统名称 `system_name`、源端子公司 `system_belong`、`average_physical_gb`（预估容量基数）；`dim_datalake_metadata_dtl_df`：表注释、列名/类型/注释、源表行数；CIMS 视图：应用系统中文名 `appsystem_name` |
| 提交时或异常确认补录（confirm） | 需求号缺失；入湖环境/入湖方式为空或非法；数据库类型映射不到；系统英文简称在 ODPS 无 `ods_{abbr}` / `ods_{abbr}_secret_prod`；生产database 不在元数据白名单；两轮元数据都查不到；初步方案规则零命中/多命中；初步方案/定时/备注/预估容量的人工修订（含 tables.cfg 覆盖）；开通工单号回填（`perm_ticket`/`net_ticket`/`proj_ticket`）与 `datasource_ready` |
| 开通准备推导（provision） | 项目空间是否已存在（`exist_project('ods_{abbr}')` / `ods_{abbr}_secret_prod`）；只读账号权限语句（按 database_type）；网络策略条目（生产主库/备库与测试库 ip:port）；环境申请单（DataWorks+MaxCompute 项目空间）；数据源清单（`ods_db_metadata` 与 `ods_{abbr}` 各一）；工单号回填后写入数据源清单备注（见 5.8） |

- 生产/测试双环境：元数据只看生产；测试字段（测试database/测试schema/测试库ip:port）保留在需求记录中，不混入方案列。
- 方案设计末两列（`truncate table ...`、`insert into ... values`）是原程序给人工落库用的 SQL 模板残留：Web 版不生成、不进入契约。
- 需求列按“表头包含关键字”匹配，不按列号（关键字见 5.1）。
- 开通准备产物（只读账号权限、网络策略、环境申请单、数据源清单）不进入方案契约，只作为申请单草稿（见 5.8）。
- 原程序 → Web 模块对照：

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
  models.py               # RequirementRow, EnrichedRow, PlanRow, TableCfgRow, Task
  storage.py              # SQLite + 文件路径管理
  routes.py               # 上传、查询、plan.xlsx、confirm、tables_cfg、download
  pipeline.py             # parse → validate → enrich → plan → confirm → tables_cfg → package 编排
  services/
    parse.py              # parse(files) -> list[RequirementRow]
    validate.py           # validate(rows) -> (rows, errors)
    provisioning.py       # check_ready(rows) + build_apply_docs(rows) -> 申请单草稿（5.8）
    enrich.py             # enrich(rows) -> list[EnrichedRow]
    plan.py               # plan(rows, mappings) -> list[PlanRow]
    tables_cfg.py         # build_tables_cfg(plan_rows) / parse_tables_cfg(path) -> list[TableCfgRow]
    package.py            # package(cfg_rows, out_dir) -> Path
    view_merge.py         # view_merge(template/params) -> list[zip]（5.9）
    weekly_reextract.py   # weekly_reextract(table_list) -> list[zip]（5.10）
    explore_sql.py        # explore_sql(params) -> SQL 文本（5.11）
  metadata/
    provider.py           # pyodps 只读查询（exist_project / dws_datalake_metadata_info / dim_datalake_metadata_dtl_df / m_table / get_table）
    cache.py              # 按查询键缓存快照，记录查询时间
    datasource.py         # 数据源命名与 db 类型推导（getDatasourceName / 元数据项目数据源名）
  builders/
    table_ddl.py          # ↔ TableCreator
    view_ddl.py           # ↔ ViewCreator
    odps_task.py          # ↔ TaskCreator（DI / ODPS_SQL / 全量流程 / 合并视图 / 周重抽 XML）
    zip_builder.py        # ↔ FileCreator
    docx_builder.py       # ↔ DocxCreator
    notice.py             # 工单话术 / 待办提醒
    apply_docs.py         # 只读账号权限 / 网络策略 / 环境申请单 / 数据源清单（txt·xlsx·sql·md）
  templates/              # 固定模板：需求文档/权限 SQL/申请单/合并视图/周重抽，运行期不让模型改写
  tests/
data/{task_id}/input|plan|confirm|apply|tables_cfg|out
```

任务表：id, task_type, status, doc_hash, tables_cfg_sha256, tickets(perm/net/proj), artifacts, errors, created_at, updated_at。
元数据查询键：
- collect_database 白名单：`dim_datalake_metadata_dtl_df` 近 2 天 distinct(system_name, source_database_name)；
- 探查：轮 1 `lower(system_abbr_name || source_table_name)`，轮 2（补漏）`lower(source_table_name)`，`dt >= date_sub(now(),7)`。
元数据部分失败：行级标记错误，不整体失败；其余行继续，最终进入 needs_input 差异确认。

## 5. 各阶段的确定性实现（运行期零 LLM）

### 5.1 parse

- 输入：上传的 `.xlsx/.xls`（多文件或 zip 解包）。文件名必须匹配 `(?i)^([a-z0-9]+\-\d{6}\-\d{3})_Fr[^\-]+\.xls[x]{0,1}$`，不匹配跳过并记 row_errors；**需求号 = 第 1 捕获组**（`get_req_files`）。
- 读法：openpyxl `load_workbook(data_only=True)` 取第一个 sheet；失败按原逻辑回退（修 XML 再读 / read_only 重建）。`.xls` 老格式不可读 → needs_input。
- 清洗：字符串 `re.sub(r'\s+','',val)`；跳过含 `示例` 或 `集团2020版数据中台` 的行；丢弃全空行/全空列；空/`nan` 归一 `''`。
- 表头关键字 → 字段（包含即命中，单元格值 `str(v).lower()`）：

  | 表头包含 | 字段 | 归一规则 |
  | --- | --- | --- |
  | `CIMS源系统中文名` | system_name | 原文 |
  | `CIMS英文简称` | system_abbr_name | 小写 |
  | `入湖环境` | environment | 含`生产测试`→3；含`生产`→1；含`测试`→2 |
  | `入湖方式` | method | 小写原文（判 `离线`/`实时`） |
  | `数据库类型` | source_database_type | `ob-oracle`/`ob`→`oceanbase`；`ob-mysql`→`ob_mysql`；`tdsql-pg版`→`tdsql`；`tdsql-mysql版`→`tdsql_ms`；`postgresql`→`pg`；其余原值小写 |
  | `生产database` | source_database_name | 原值 |
  | `生产schema` | source_schema_name | 原值 |
  | `源表名` | source_table_name | 原值（方案/查询时去空格） |
  | `物理主键` | logical_primary_key_column_name | 原值 |
  | `时间戳字段` 或 `增量条件` | time_column_name | 原值（去空格） |
  | `生产主库ip:port` | main_address_prod | 原值 |
  | `生产备库或副本ip:port` | slave_address_prod | 原值 |
  | `测试database或OB集群:OB租户名` | address_sit | 原值 |
  | `测试schema（Mysql、MongoDB不填）` | source_schema_name_sit | 原值 |
  | `测试库ip:port` | address_sit | 原值 |
  | `需求提出人` | req_submitter | 原值 |
  | `备注` | remark | `'`→空格 |

- 排序：`(req_no, system_abbr_name, source_table_name)`。
- 进入方案的过滤（与原程序一致）：`source_table_name != ''` 且 `'离线' in method` 且 `environment in (1,3)`；其余进 skipped 明细（带原因）。
- 必填/异常：需求号缺失、system_abbr_name 空、数据库类型映射不到、源表名空 → row_errors / needs_input。
- 输出 `list[RequirementRow]`；解析失败抛 ParseError。

### 5.2 validate（HuR 规则）

- system_abbr_name：ODPS project 存在 `ods_{abbr}` 或 `ods_{abbr}_secret_prod`（pyodps `exist_project`，abbr 小写，结果按 abbr 缓存，任务内不重复查）；不存在 → 标黄等价操作 = needs_input 并给出候选。
- source_database_name：在 `collect_database()` 白名单（`dim_datalake_metadata_dtl_df`，`statistics_date >= date_sub(now(),2)`，distinct system_name/source_database_name）中匹配：system_name 相等（忽略大小写）且 source_database_name 是单元格值子串 → 回填小写 canonical；否则 needs_input。
- environment / method：位或累计；整任务为 0（无入湖环境/方式信息）→ needs_input。
- project 不存在或数据源/网络未通时，不直接 failed：进入 `provision`（5.8）生成环境申请单与数据源清单，等待工单回填。
- 原程序的负责人推断（只用于工单话术/通知，不进契约）：env=2→`钱涌`，env=3→`钱涌|石啟`；method=2→把 `钱涌` 换成 `贺朝辉`；method=3→追加 `贺朝辉`。

### 5.3 enrich（大P 元数据查询）

- 只读 SQL 基线（`generate_plan.py`）：
  - 主表 `cdm_gp_prod.dws_datalake_metadata_info`，`dt >= to_char(date_sub(now(),7),'yyyyMMdd')`，按 `(lake_project_name_estimated, lake_table_name_estimated)` 取 `row_number()` 最新（dt desc，`rn=1`）。
  - 轮 1：`lower(system_abbr_name || source_table_name) in (...)`；轮 2 补漏：`lower(source_table_name) in (...)`（只对轮 1 未命中行）。
  - 左连 `ods_gp16cims.v_mg_cmdb_org_1023_t_instance_ci_applicationsystem`（`ds = max_pt(...)`、`lower(ename_short)=lower(system_abbr_name)`）取 `system_belong`。
  - 字段映射：`lake_project_name_estimated`→湖内项目、`lake_table_name_estimated`→湖内表名预估、`lake_latest_partition_name`→当前最大分区、`lake_latest_row_num`→湖内数据量、`source_table_row_num`→源数据量、`source_database_type/name`、`source_schema_name`、`source_table_name`、`substring(source_column_pk_list,2)`→物理主键、`lake_view_name`→湖内视图名、`lake_task_name`→任务节点、`lake_task_latest_finish_time`→上次完成时间、`source_column_full_list`→列清单、`system_name`→源系统名称、`system_belong`→源端子公司、`average_physical_gb`。
- 派生列（原 xlsx 公式改为直接算值）：上游是否存在=命中探查；是否已入湖=任务节点非空/非 0；是否有视图=湖内视图名非空；业务主键=物理主键。
- 预估容量(GB) = `average_physical_gb × lifecycle`（月DI→12；源行数 >= 1e9 → 7；否则 32），lifecycle 同 5.6 建表规则。
- 缓存键：`database_type|database_name|schema_name|table_name`（lower）→ 探查记录 + 查询时间；单行失败标 row_errors 不整体失败；元数据两轮均查不到 → needs_input（禁止伪装成“上游不存在”）。
- 脱敏：连接信息只保留结构化字段；Web 不明文展示密码；产物用数据源名（见 5.6）而非 ip/账号。

### 5.4 plan（方案设计）

- `PlanRow` 列顺序 = `需求分析结果` 27 个有效列 + （不生成的）2 列 SQL 残留：
  `需求号, 系统名, 修正系统名, 数据库类型, 数据库, schema, 源表名, 时间戳, 时间戳格式, 业务主键, 上游是否存在, 是否已入湖, 是否有视图, 物理主键, 源数据量, 湖内数据量, 湖内表名预估, 湖内视图名, 当前最大分区, 任务节点, 上次完成时间, 源系统名称, 源端子公司, 初步方案(建表/建视图/日DI/月DI/增量DI/全量DI/小时DI/重抽/报告), 定时, 备注, 预估容量(GB)`。
  （原程序“系统名/修正系统名”同源=`system_abbr_name`；湖内项目校正由 `dim_ods_changjiang_main_project` 在 tables_cfg 阶段做。）
- 定时（cront）：原程序写死 `0`，最终 crontab 由 `TableInfo.getCrontabExpress` 用“小时”生成；Web 版存 `cront` 小时（0–23），缺省 0。
- 初步方案（规则引擎 + 映射表，纯函数；中文逗号连接、子串命中，与 tables.cfg `plan` 段一致）：建表=未入湖/无湖内表；建视图=有入湖且无视图；日DI/月DI/增量DI/小时DI/全量DI 按 `入湖方式` + 时间戳/增量条件 + 定时 判定；小时DI = 小时增量写入 `__hf_increment` + 每天合并到 `__hf`；重抽/报告由显式配置或备注规则触发。`报告` 与 `全量DI` 流程在原 `tasks.py` 中被注释（`pass`），Web 版默认关闭。
- 规则零命中/多命中 → needs_input。
- 方案 xlsx（`GET /tasks/{id}/plan.xlsx`）：两 sheet
  - `需求分析结果`：上面 27 列（不写 2 列残留，不写 VLOOKUP）；
  - `探查数据`：首列空列、`project_name, table_name, latest_partition, row_nums, source_row_nums, source_database_type, source_database_name, source_schema_name, source_table_name, pk_columns, view_name, node_name, finish_time, col_list, system_ch_name, system_belong, average_physical_gb`。

### 5.5 tables_cfg（原 DBeaver 中间步骤）

- **契约**：`tables.cfg` 每行一条表配置，18 段 `#` 分隔（`split('#')` 得索引 0–17）：
  `0 system_info # 1 database_type # 2 database_name # 3 schema_name # 4 table_name # 5 table_comment # 6 column_names # 7 column_types # 8 column_comments # 9 source_table_num_rows # 10 time_column # 11 time_format # 12 logical_pk # 13 cront # 14 plan # 15 notice # 16 average_physical_gb # 17 system_chinese_name`
  - 0 段：`system` 或 `system!fixed_system`（`!` 后为湖内 ODPS project 后缀；`@` 为历史 dev 标记；`getSystemName` 取 `!` 前，`getFixedSystemName` 取 `!` 后并去 `@`）。
  - 6/7/8 段用 `!` 分隔列（按 `source_field_ordid` 排序）；7 段取值 `t`=TIMESTAMP、`i`=BIGINT、空=STRING。
  - 14 段：`建表/建视图/日DI/月DI/增量DI/全量DI/小时DI/重抽/报告` 子集，中文逗号连接（代码用子串 `in` 判定）；15 段=待办提醒文本；16 段=float；17 段=源系统中文名（去换行）。
  - 清洗规则（SQL 侧完成，解析侧仍需去 `\r`）：注释去 `\s`、`#`、`'`、`0x00–0x32`，超 1000 字截断加 `...`；列过滤 `source_field_name NOT RLIKE '[\$\.\-]'` 且 `source_field_ordid >= 0`。
- **来源 A（人工/兼容）**：用户把 `docs/tablesCfg生成脚本.md` 的脚本在 DBeaver 执行（连接见 `demo/4 附/DBeaver配置.txt`、`DBeaver配置.jpg`），把 `FROM ods_mc_meta.? Res` 的 `?` 换成 `t_inlake_analysis_results_0018673`，复制 `_conf_` 列多行文本存 `tables.cfg`（UTF-8、LF），通过 `POST /tasks/{id}/tables_cfg` 上传覆盖。
- **来源 B（自动，等价 Python 实现）**：按 `生成table_cfg(NEW).sql` 计算：
  - 分析结果行（`system_name/system_name_fixed/database_type/database_name/schema_name/table_name/time_column/time_format/logical_primary_key/plan/cront/data_rows/notice/average_physical_gb`）× `ods_mc_meta.dim_datalake_metadata_dtl_df`（`statistics_date >= now-2`，按 system_name/type/db/schema/table + 类型等价组 `oceanbase|ob_mysql`、`tdsql|tdsql_ms`、`pg|postgresql` 关联，取 `statistics_date` 最新一条）→ 列清单/类型/注释/表注释/源行数；
  - `system_info` = `coalesce(regexp_extract(main_project_name,'^ods_(.*)$',1), system_name)`，若 `system_name_fixed = system_name` 不带 `!`，否则追加 `!{同上}`；`main_project_name` 来自 `ods_mc_meta.dim_ods_changjiang_main_project`（`system_name_fixed = b.system_name`）；
  - 第 17 段 `appsystem_name` = CIMS 视图 `coalesce(appsystem_name,'')`；
  - 行序：`row_number() OVER(ORDER BY system_name, database_type, database_name, schema_name, table_name)`，最终 `_conf_` = 各行以 `\n` 连接。
- 解析实现：读文件 → 去重 → 整行字符串 `sort()`（与原程序一致，保产物可比）→ `TableCfgRow`；段数≠18 → needs_input/failed，不做静默补全。

### 5.6 package（入湖包生成，纯函数）

- 目录（沿用原程序，`ver = %Y%m%d%H%M%S`，`projectName = %Y%m%d_%H_%M_%S`）：
  `output/{projectName}/{projectName[:8]}-入湖-[]/建表与视图_{ver}.sql`、`.../zip/ods_{fixedSystem}__{ymdHis}.zip`、`.../需求文档/`、`.../!入湖-[].docx`（可选）；同级 `工单话术_{ver}.txt`、`待办提醒_{ver}.txt`、`manifest.json`（新增：ver、tables_cfg_sha256、files[path,sha256]、warnings）。
- 湖内表名（小写）：oracle/db2→`{db}_{schema}_{table}`；mysql→`{db}_ms_{table}`；dm→`dm_{db}_{schema}_{table}`；tdsql→`td_{db}_{schema}_{table}`；td_mysql→`td_{db}_ms_{table}`；oceanbase/ob_mysql/ob→`ob_{db}_{schema}_{table}`；pg/postgresql→`pg_{db}_{schema}_{table}`；mongo→`mg_{db}_{schema}_{table}`；gaussdb→`gs_{db}_{schema}_{table}`；其它→空（needs_input）。
- 数据库类型别名（TableInfo 口径）：`ob-oracle→oceanbase`、`ob-mysql/oceanbase-mysql→ob_mysql`、`tdsql-pg版→tdsql`、`tdsql-mysql版/tdsql_ms→td_mysql`。
- 建表 DDL（TableCreator）：`drop table if exists ...;` + `create table if not exists ods_{fixedSystem}.{lakeTable}({cols}) comment '{comment}' partitioned by({part} string comment '分区字段yyyyMMdd') stored as aliorc lifecycle {n};`
  - 列：`` `col` {TYPE} comment '{comment}' ``；t→TIMESTAMP、i→BIGINT、其它→STRING；列名 `$`→`_`，`(`/`)`→中文括号；
  - 分区列：列含 `ds` → `ods_ds_`，否则 `ds`；
  - 表名：`小时DI`→`__hf`；`增量DI`/`小时DI` 再生成 `{lakeTable}_increment`（注释加`（增量表）`）；
  - lifecycle：`月DI`→400；源行数 >= 1,000,000,000→7；否则 32；
  - `system_info` 含 `@` 的 `_dev` 表已停用（2026-01 决定），Web 版不生成。
- 建视图 DDL（ViewCreator）：`create or replace view ods_{system}.v_{lakeTable}(cols,{part} comment '分区键yyyyMMdd') comment '{comment}' as select * from ods_{system}.{lakeTable};`；`systemName != fixedSystemName` 时追加 `ods_{systemName}` 同签名视图；`小时DI` 的 lakeTable 带 `__hf`。
- DI 节点（TaskCreator.getDiStr；触发 `日DI|月DI|增量DI|小时DI`，`全量DI` 走全量流程）：
  - 节点名 `maxcompute_di_{lakeTable}`，type=`DI`，folder=`业务流程/{flowName}/数据集成`；`flowName = oneclickOdps_{datasourceName}_to_odps_first`；
  - crontab：`00 {dd} {hour} * * ?`（dd=运行日日号，hour=`cront` 两位补零）；`小时DI` 固定 `00 00 00-22/1 * * ?` 且 lakeTable 用 `__hf_increment`；`增量DI` 加 `_increment`；
  - stepType：oceanbase/ob_mysql→`apsaradb_for_oceanbase`、dm→`DM`、td_mysql→`mysql`、tdsql/pg/postgresql/gaussdb→`postgresql`、其它小写；datasource：oracle→`ods_{db}`、mysql→`{db}_ms`、oceanbase/ob_mysql→`ob_{db}`、tdsql→`td_{db}`、td_mysql→`td_{schema}`、dm→`dm_{db}`、db2→`db2_{db}`、clickhouse→`ch_{db}`、pg/postgresql→`pg_{db}`、gaussdb→`gs_{db}`、其它→`_{db}`；非 mysql 类 table 带 `{schema}.` 前缀；
  - 增量 where（仅 `小时DI|增量DI` 且 `time_column` 非空）：按 databaseType 生成（oracle/oceanbase、mysql/ob_mysql/tdsql_ms、tdsql/pg/gaussdb、clickhouse、db2、dm 各模板；`timeColumnFormat` 为空/含 `'`/纯格式串三分支），`${bizdate}`；Reader 列按源库加 `"`/`` ` ``（getSourceColumnNameStr），Writer 列 `getColumnNameStr`（`id` 不加引号，其它双引号）；
  - Writer：stepType `odps`、datasource `odps_first`、partition `{part}=${bizdate}`、truncate true、`table={lakeTable}`；参数 `d_2=$[yyyymmdd-2] bizdate=$bizdate`；Inputs/Outputs `ods_{fixedSystem}_root` / `ods_{fixedSystem}.maxcompute_di_{lakeTable}`；控件 id 用 uuid4。
- ODPS_SQL 合并节点（getOdpssqlStr；触发 `增量DI|小时DI`）：名 `odpssql_merge_{lakeTable}`（小时DI 带 `__hf`），folder `业务流程/{flowName}_merge/MaxCompute`；SQL：`alter table ... drop if exists partition({part}='${bizdate}')` + `insert into ... partition(...)`；有 `time_column` 时 `row_number() over(partition by {pk} order by {time_column} desc)` 合并 `{lakeTable}` 的 `${d_2}` 分区与 `{lakeTable}_increment` 的 `${bizdate}` 分区；`nvl/isnull/ifnull` 统一 `coalesce`；`pk` 为空或 `0` 回退全列；Input 指向 `maxcompute_di_{lakeTable}_increment`。
- 全量流程（getAllFlowStr，**默认关闭**）：`CONTROLLER_TRAVERSE` + 主键 hash 分片循环（`loopTimes = 源行数 // 5_000_000`，oracle `10_000_000`，0→63，1..126 截断），各库 hash 模板（ora_hash / crc32(concat) / mod(md5) / DBMS_UTILITY.GET_HASH_VALUE / dm_hash）；cron `00 00 00 ? * 6`；仅 `全量DI` 追加尾部 `odpssql_merge_*` 虚拟节点。
- 报告查询（getReportQueryStr，**默认关闭**）：`select ... from values(...) a left join (... v_{lakeTable} ...) b`，每 100 条用 `;`，否则 ` union all `。
- 工单话术：`请实施数据入湖。本次涉及{系统中文名、连接}等 {系统数} 个系统，共计 {表数} 张表。预计稳定运行一个月后，占用容量 {GB:.1f} GB。`（<1.0 写 `小于 1.0 GB`）；表数 = `建表/视图/DI` 任一命中的行数；容量 = 建表行的预估容量之和。
- 待办提醒：`ods_{fixedSystem}.{lakeTable}\t{notice}`（notice 非空才写）。
- zip（FileCreator）：按 `(fixedSystemName, flowName)` 分组，切换时新建目录 `ods_{fixedSystem}__{ymdHis}`，写 `project.xml`（owner=5254033026945094004）与 `src/workflows/BUSINESS_{flowName}/workflow.xml`（DI 节点 + 合并 SQL 节点同 workflow，name=`{flowName}` / `{flowName}_merge`）；zip 内路径 POSIX `/`、LF、UTF-8。
- docx（DocxCreator，可选）：`{ver8}-入湖变更方案[]`，版本表 / 需求描述 / 各表入湖方案 / 3.1 建表与视图 / 3.2 DI 节点 / 3.3 补数据节点表（补数项目名称、补数节点名称、下游节点、业务开始日、业务结束日、开始时间、结束时间、是否并行、并行数）。

### 5.7 与原程序的兼容点与已知缺陷

- `入湖环境`：原 `get_table_req_list` 把“测试”也置 1（缺陷）；Web 归一为 1/2/3，进入方案仍按 `environment in (1,3)` 且 `'离线' in method`。
- `数据库类型`：parse 产出 `tdsql_ms`，TableInfo 再映射成 `td_mysql`；Web 内部统一 `td_mysql`，tables_cfg 解析兼容 `tdsql_ms` / `tdsql-mysql版`。
- `crontab` 的分/日号取“运行日”与“次日”日号（原用 `time.localtime()`）；Web 必须用任务运行日期，保证同日重复运行产物一致。
- 引号转义：`getColumnNameStr` / `getSourceColumnNameStr` 原字符串带反斜杠转义；Web 用显式 `json.dumps` 或同规则转义，确保 XML 内字节一致。
- `TableInfo.getColumnType` 取样：7 段 `t/i/''`；列名 `id` 以外加引号、`$`→`_`。
- `.xls` 老格式 openpyxl 读不了 → needs_input。
- 原程序 `tasks.py` 里 `全量DI` 流程、`报告` 查询、`_dev` 表、`rollback` 脚本均已注释停用：Web 默认关闭，不擅自打开。

### 5.8 provision（开通准备：只读账号 / 网络策略 / 项目空间 / 数据源）

- 触发：`task_type=provision`（仅开通），或 `ingest` 流程 validate 之后。**只读检查 + 生成草稿**：不写 ODPS、不代提交工单、不自动建账号/数据源/项目空间。
- 就绪检查：
  - 项目空间：`exist_project('ods_{abbr}')` 或 `exist_project('ods_{abbr}_secret_prod')`（abbr 取 CIMS英文简称小写）；缺失 → 生成环境申请单。
  - 账号/网络/数据源：ODPS 无法只读验证 → 以需求行字段完整性判定（`生产主库ip:port`、`生产备库或副本ip:port`、`生产database或OB集群:OB租户名`、`生产schema`、`生产建表user`、`源端联系人`、`需求提出人`）；缺失 → needs_input。
  - 已有项目空间仍需人工确认数据源是否已建：`confirm` 提交 `datasource_ready=true` 视为已就绪。
- 产出目录 `data/{task_id}/apply/`（命名沿用 demo 风格，`{req_no}`=需求号，`{ver}`=任务运行时间；每个文本/表格草稿内含“工单号：待回填”占位）：
  1. **只读账号**：`创建只读账号({数据库类型标签})--{req_no}.txt` + `权限分配_{db_type}.sql`
     - 文本模板：`因数据湖需接入「{system_name}」，请您协助提交变更，申请数据库权限，期望{期望日期}前完成。` + 主机列表（每个 ip:port 一行）+ `database={db}` / `schema={schema}` / `owner={建表user}` + `分配权限脚本请参考附件` + `以上，感谢！`。
     - 账号默认 `jtsjzt2020`（可配置）；**口令只写占位符**（`<口令由台账/管理员填写且固定不变>`），不写任何真值。
     - 权限语句按 database_type 从 `demo/2 .../中台-数据库权限申请整理.zip` 模板取：`MySQL.sql`、`TDSQL-MySQL.sql`（额外提示 DBbridge IP `29.23.113.107` 加白：分布式加 CN+DN、集中式加 DN）、`TDSQL-PG.sql`（`default_transaction_read_only = on` + `CONNECT` + `usage` + `select on all tables in schema` + `replication` + `alter default privileges`）、`PostgreSQL.sql`、`Oracle.sql`（含 `LOGMINING`、开归档/补充日志、切 redo）、`OB-Oracle.sql`（业务租户 + ROOT/SYS 租户两段）、`OB-MySQL.txt`、`ClickHouse.sql`、`DB2.sql`、`DM.sql`、`MongoDB.sql`、`ADB数据账号权限申请.txt`、`待确认-sqlserver.txt`；模板变量 `{account}/{db}/{schema}/{owner}` 由需求行填充。
  2. **网络策略**：`申请网络策略--{req_no}.txt` + `访问策略申请--{req_no}.xlsx`
     - 文本模板：`因数据湖需接入「{system_name}」的{数据库类型标签}数据库，请您协助在云门户下发网络策略，变更内容详见附件。`
     - sheet `访问策略申请` 表头：`应用系统名称（必填）, 动作（必填）, 源地址（必填）, 目的地址（必填）, 目的端口（必填）, 端口服务说明（必填）, 方向（必填）, 协议（必填）, 时效（必填）, 会话超时时间(选填), 备注`。
     - 行值：应用系统名称=`集团2020版数据中台`；动作=`新增`；源地址=`21.118.0.0/16`；目的地址/端口=把 `生产主库ip:port`、`生产备库或副本ip:port`、`测试库ip:port` 逐个拆分 IP 与端口；端口服务说明=`数据入湖`；方向=`单向`；协议=`TCP`；时效=`永久`；备注=工单号（回填后）。
  3. **环境申请单/项目空间**：`数据中台环境需求申请单--{req_no}.txt` + `数据中台环境需求申请单--{req_no}.xlsx`
     - 文本模板：`因数据湖需接入「{system_name}」，申请创建1个MaxCompute和1个Dataworks空间（复用入湖原先的quota组，不额外占用计算资源），期望项目空间在{期望日期}前建出，绑定资源组可择期进行。` + 项目名 `ods_{abbr}`。
     - sheet `Dataworks&MC`：命名规则 `数据层[_子公司简称]_CIMS源系统英文简称_环境分类[_Internal]`；绑定一级资源组 `noprimary_daily_schedule, oneclick_prod_datax_schedule, unimportant_merge_schedule, unimportant_noprimary_schedule`；二级资源组 `oneclick_prod_datax_sync, noprimary_daily_datax_sync`；申请行：`序号=1, dataworks project=ods_{abbr}, 数据层=ods, 源系统名称={system_name}, 环境分类=生产环境, 管理员(授权)=gp20dmp_prod, 所属系统=集团2020版数据中台, 系统所属机构={system_belong 或 集团}, 模式=简单模式, 备注=数据入湖，请允许周期调度, 计算资源=绑定datalake_ods_normal, 存储资源=1T, odps计算单元CU名称=datalake_ods_normal, odps任务云账号名称=ods_{abbr}, odps引擎名称=ods_{abbr}`。
  4. **新增数据源清单**：`创建数据源清单--{req_no}.md`
     - 两个项目空间各建一个：`ods_db_metadata`（元数据项目）与 `ods_{abbr}`（湖内项目）；
     - 湖内数据源名 = 5.6 的 `getDatasourceName`（oracle→`ods_{db}`、mysql→`{db}_ms`、oceanbase/ob_mysql→`ob_{db}`、tdsql→`td_{db}`、td_mysql→`td_{schema}`、dm→`dm_{db}`、db2→`db2_{db}`、clickhouse→`ch_{db}`、pg→`pg_{db}`、gaussdb→`gs_{db}`）；元数据项目用 `{prefix}_{abbr}_{db}`（OB 用 `{prefix}__{abbr}__{cluster}__{db}`，cluster 取租户名 `#` 后段；示例：`td_cp20itgms_itgms`、`td_itgms`、`ob__pt17autoqe__ob165_property_arm_cloudb__vela_rule`、`ob_vela_rule`）；
     - 每项列：数据源名、JDBC URL（按库类型拼 `jdbc:<type>://{ip}:{port}/{db}`）、账号（默认 `jtsjzt2020`，口令占位）、备注 `数据库权限申请{perm_ticket}，网络策略申请{net_ticket}，项目空间申请{proj_ticket}`；
     - 附步骤：一 在 `ods_db_metadata` 创建数据源 → 二 部署元数据接入任务 → 三 在 `ods_{abbr}` 创建数据源；并提示 OB-MySQL 需申请特权、OB 可先试默认口令，失败联系数据库组。
- 工单号回填：`POST /tasks/{id}/confirm` 接收 `perm_ticket`、`net_ticket`、`proj_ticket`、`datasource_ready`，写入任务表并重新生成数据源清单备注与各申请单“工单号”占位；`ingest` 在开通未回填前进入 `needs_input`（人工可显式跳过，但需在 `manifest.json.warnings` 记录）。
- 数据库类型标签：`ob-oracle/ob/oceanbase→OB-Oracle`、`ob-mysql→OB-MySQL`、`tdsql/tdsql-pg版→TDSQL-PG`、`tdsql-mysql版/tdsql_ms→TDSQL-MySQL`、`mysql→MySQL`、`pg/postgresql→PostgreSQL`、`oracle→Oracle`、`db2→DB2`、`dm→DM`、`clickhouse→ClickHouse`、`gaussdb→GaussDB`、`mongo→MongoDB`、`adb→ADB`、`sqlserver→SQLServer`。

### 5.9 合并视图（view_merge）

- 输入二选一：
  - 合并视图模板 xlsx（首 sheet 列：`project_name`、`exploded_table_name`、`table_name`（目标 union 表名））；
  - 或 `找表.sql` 参数（`v_source_table_list` 以 `|` 分隔、`v_system_list` 以 `|` 分隔）由服务只读查询 `ods_mc_meta.m_table` 生成同样三列：`ds=max_pt`、`type='TABLE'`、`pangu_file_num` 非空、表名 `rlike` 以源表名结尾、`project_name rlike '^ods_({systems})(_sit){0,1}$'`、排除已存在同名 union 表；union 表名规则：`a.name` 前缀属 `ob/td/dm/pg/ch/mg/gs` → `{prefix}_all_all_{src}`；非前缀且 `a.name rlike '^(.*)_ms_{src}'` → `all_ms_{src}`；否则 `all_all_{src}`。
- 排序 `(project_name, union_table_name, exploded_table_name)`，按 `(project_name, union_table_name)` 分组；每张 `exploded_table` 只读 `get_table(table, project)` 取 `comment` 与 `table_schema.columns`。
- 每组生成：
  - 合并列取交集（`merge`：同名列保留，comment 取较长）；union 表 comment 去重后以 `+` 连接。
  - `odpssql_merge_{union}` 节点（ODPS_SQL，cron `00 00 00 * * ?`，folder `业务流程/view_merge/folderMaxCompute`，endEffectDate `253370736000000`，Parameter `bizdate=$bizdate`）：`create or replace view {project}.v_{union}(cols with comment) as select cols from t1 union select ...;` + `drop table if exists ...; create table if not exists {project}.{union}(cols with type, 不含 ds) comment '...' partitioned by (ds string comment 'yyyyMMdd') stored as aliorc lifecycle 7; insert overwrite table ... partition(ds='${bizdate}') select null,...;`。
  - `start_{union}` 节点（VIRTUAL，folder `业务流程/view_merge/folderGeneral`）：
    - 非 `_sit`：只读查 `adm_gp20dmp_prod.dws_fct_datalake_table_task_relation_df`（`ds=max_pt(...)`、`is_end_node=1`、`node_type=0`、`start_effect_date<now()`、`end_effect_date>now()`、`project_name={project}`、`table_name in (...)`），把 `node_project_name.node_name` 作为多个 Inputs 并在 Code 写 `--@extra_input=...`；
    - `_sit` 项目：不生成 `start_` 节点，merge 节点 Input 直接用 `{project}_root`。
- 输出：`output/{ver}/`，每个项目一个 `{project}_{ver}.zip`：`project.xml`（name=`{project}`、owner `5254033026945094004`）+ `src/workflows/BUSINESS_View_Merge/workflow.xml`（Workflow name=`view_merge`、version=`V3`、scheduled=`true`）；zip 内 POSIX 路径。
- 与 demo 输出结构一致：`ods_pt18nauto_{ver}.zip`（生产，有 `start_` 节点）与 `ods_pt07aut_sit_{ver}.zip`（`_sit` 无 `start_` 节点）。

### 5.10 周重抽节点（weekly_reextract）

- 输入 `table_list.txt`：每行 `{project}.{lake_table} {src_schema}.{src_table} {datasource}`；`#` 开头跳过；不匹配 `^[^\.]+\.[^\.]+ [^\.]+\.[^\.]+ [^\.]+$` → 行级错误（needs_input）。
- 按 `(project, lake_table)` 排序；每张表生成 `BUSINESS_周重抽_{lake_table}/workflow.xml`（Workflow name=`周重抽_{lake_table}`、version=`V3`）。
- 每表 3 个节点（cron 均 `00 00 17 ? * 6`，`周重抽ok` 为 `00 00 17 * * ?`）：
  1. `mc_di_{lake_table}__week`（DI，folder `业务流程/周重抽_{lake_table}/folderDi`，Input `{project}_root`，Output `{project}.mc_di_{lake_table}__week`）：列取只读 ODPS 表 schema（排除 `ds`，列名大写并加 `\"`）；stepType 由数据源名推导（`_ms`→mysql、`ods_`→oracle、`ob_`→apsaradb_for_oceanbase、`dm_`→DM、`td_`/`pg_`/`gs_`→postgresql，否则空）；Reader 表 `{src_schema}.{src_table}`、Writer `odps_first` 表 `{lake_table}`、partition `ds=${d2}`、truncate true、envType 0；Parameter `bizdate=$bizdate d2=${yyyymmdd-1}`。
  2. `pymerge_{lake_table}__week`（PYODPS3，folder `业务流程/周重抽_{lake_table}/folderMaxCompute`，Code `##@resource_reference{"pymerge_common__week.py"}` + `import sys, os; sys.path.append(os.path.dirname(os.path.abspath('pymerge_common__week.py'))); from pymerge_common__week import pymerge; pymerge(args['project_name'], args['table_name'])`，Parameter `project_name={project} table_name={lake_table}`，Input 前一节点，Output `{project}.pymerge_{lake_table}__week`）。
  3. `周重抽ok_{lake_table}`（VIRTUAL，folder `业务流程/周重抽_{lake_table}/folderGeneral`，Input 前一节点，Output `{project}.周重抽ok_{lake_table}`）。
- 输出：`output/{ver}/{project}_{ver}.zip`（`project.xml` + 每个表一个 `BUSINESS_周重抽_{table}/workflow.xml`）。

### 5.11 入湖探查 SQL（explore，可选）

- 依据 `docs/入湖探查程序建表.txt`、`docs/入湖探查4.0.py`、`4 附/大数据表探查.sql`、`4 附/元数据探查.sql`。
- Web 只生成 SQL 文本（不执行、不写 ODPS）：
  - 建 `ods_mc_meta.lake_cfg_tables_to_in/project_info/table_info/partition_info/view_info/task_info/source_table_info/source_info/explorer_result`（分区 `dt={ver}`）；
  - 写 `lake_cfg_tables_to_in` → 两轮补漏（轮 1 按 `system_name+table_name`，轮 2 按 `table_name` 兜底）→ 生成各 `lake_cfg_*` → 最终 `select ...` 产出 `result_text`；
  - 参数：待入湖表清单（`system#table` 逗号分隔）、`ver`（版本 `dt`）。
- 另生成参数化版本的 `元数据探查.sql`（`v_system_list`、`v_table_list`）与 `大数据表探查.sql`（`v_project_express`、`v_table_express`）。

## 6. Web 层

- `POST /tasks`：上传并创建任务；query/form 带 `task_type`（`ingest` | `provision` | `view_merge` | `weekly_reextract` | `explore`），流式落盘 `data/{task_id}/input`，落库后立即返回 task_id；后台线程执行对应流水线。
  - `ingest`/`provision`：上传需求 Excel（多文件或 zip）；
  - `view_merge`：上传合并视图模板 xlsx 或填写 `找表.sql` 参数；
  - `weekly_reextract`：上传 `table_list.txt`；
  - `explore`：上传/填写待入湖表清单与 `ver`。
- `GET /tasks/{id}`：状态、needs_input 行/字段清单、错误、产物列表。
- `GET /tasks/{id}/plan.xlsx`：下载方案设计（等价 `!方案设计_{ver}.xlsx`，两 sheet、无公式、列序同原程序）。
- `GET /tasks/{id}/apply/{name}`：下载开通申请单草稿（只读账号 txt/权限 sql、网络策略 txt/xlsx、环境申请单 txt/xlsx、数据源清单 md）。
- `POST /tasks/{id}/confirm`：提交异常确认补录（初步方案、定时、备注、预估容量、异常行修复）及开通回填（`perm_ticket`/`net_ticket`/`proj_ticket`/`datasource_ready`），继续流水线。
- `POST /tasks/{id}/tables_cfg`：生成 tables.cfg（来源 B）；或 multipart 上传 DBeaver 导出的 tables.cfg 覆盖（来源 A）。
- `GET /tasks/{id}/tables.cfg`：下载 tables.cfg（人工核对用）。
- `POST /tasks/{id}/package`：触发 package（生成 zip 与文本产物）。
- `GET /tasks/{id}/download`：下载最终产物（`ingest`：整包含 建表与视图.sql、zip/、工单话术、待办提醒、docx、manifest；`provision`：申请单 zip；`view_merge`/`weekly_reextract`：对应项目 zip），FileResponse。
- 不提供“同步等待长任务”的接口；不在路由中跑长任务；异常确认页只显示有问题的行和字段，不要求重填整表。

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

阶段 0：骨架
config.py、models.py、storage.py（任务表状态机含 tables_cfg_ready）。

阶段 1：parse
services/parse.py：openpyxl 读第一个 sheet、文件名正则、表头关键字映射、去空白/空行空列、过滤与需求号、doc_hash 复用。

阶段 2：validate
services/validate.py + metadata/provider.py：pyodps `exist_project`（ods_{abbr} / ods_{abbr}_secret_prod）、collect_database 白名单回填小写、入湖环境/方式校验、缓存。

阶段 2.5：provision
services/provisioning.py + builders/apply_docs.py + metadata/datasource.py：开通就绪检查；生成只读账号权限 SQL（按库类型模板）、网络策略 txt/xlsx、环境申请单 txt/xlsx、数据源清单 md；工单号回填。

阶段 3：enrich
metadata/provider.py、metadata/cache.py、services/enrich.py：`dws_datalake_metadata_info` 两轮只读查询 + CIMS 视图 system_belong；派生列与预估容量；行级错误。

阶段 4：plan
services/plan.py：规则引擎 + 映射表生成 PlanRow（27 列）；方案 xlsx 导出（需求分析结果 + 探查数据，无公式）。

阶段 5：confirm
routes 补录接口 + 状态推进：needs_input 队列显示、初步方案/定时/备注/预估容量修订、开通工单号回填。

阶段 6：tables_cfg
services/tables_cfg.py：`生成table_cfg(NEW).sql` 的 Python 等价（dim_datalake_metadata_dtl_df 列清单/类型/注释、main_project_name 校正 system_info、CIMS appsystem_name）；tables.cfg 18 段解析与上传覆盖。

阶段 7：package
builders/table_ddl.py、view_ddl.py、odps_task.py（DI + ODPS_SQL + 默认关闭的全量流程）、zip_builder.py、docx_builder.py、notice.py、services/package.py：产物目录、工单话术、待办提醒、manifest。

阶段 7.5：周边任务
services/view_merge.py（模板/找表参数 → 合并视图 zip，含 `_sit` 分支）；services/weekly_reextract.py（table_list → 周重抽 zip）；services/explore_sql.py（探查 SQL 生成）。

阶段 8：Web
routes.py：任务类型分派、上传、查询、plan.xlsx、apply 下载、confirm（含工单号）、tables_cfg、package、download；后台线程执行。

阶段 9：测试
关键用例：文件名正则与 skip、表头映射与清洗、validate 白名单回填/不存在、provision 申请单字段与权限 SQL、enrich 两轮命中与缺失 needs_input、plan 规则零命中/多命中、环境过滤、tables_cfg 18 段往返一致、建表/视图/DI/ODPS_SQL 与 demo 样本 golden 一致、合并视图（生产/_sit）与周重抽 zip 结构一致、zip 与 POSIX/LF、同 doc_hash 复用、全量/报告/_dev 默认关闭。

## 9. 验收清单

□ grep -R "openai\|deepseek\|requests\|httpx" app/ 无外部模型/API 调用（pyodps 只读查询除外）。
□ 上传需求 Excel 后自动跑完 parse → validate → enrich → plan → confirm → tables_cfg → package。
□ 异常进入 needs_input，Web 补录后继续，不重传文档、不改中间文档。
□ 元数据只读；按查询键缓存快照；单行失败不拖垮整体。
□ 方案设计 xlsx 两 sheet 列序与原程序一致，且不含 VLOOKUP 公式、不含两列 SQL 残留。
□ tables.cfg 每行 18 段 `#` 分隔、列 `!` 分隔、索引 0–17 与 TableInfo 完全对齐；可上传 DBeaver 导出文件覆盖。
□ 建表/视图/DI/ODPS_SQL/zip XML 与 demo 样本 golden 一致（含 flowName、节点名、cron、folder、参数）。
□ 输出目录/文件名保持 `{ver8}-入湖-[]/建表与视图_{ver}.sql`、`zip/ods_{fixedSystem}__{ts}.zip`、`工单话术_{ver}.txt`、`待办提醒_{ver}.txt`；zip 内路径 POSIX、换行 LF、UTF-8。
□ 全量流程、报告查询、`_dev` 表默认关闭。
□ 开通检查：缺项目空间/账号/网络策略/数据源时生成 4 类申请单草稿并进入 needs_input；工单号回填后写入数据源清单备注。
□ 申请单草稿不含真实口令（仅占位符）；权限 SQL 按 database_type 从模板生成。
□ `view_merge` 产物与 demo 一致：`{project}_{ver}.zip` 含 `project.xml` + `BUSINESS_View_Merge/workflow.xml`，`_sit` 不生成 `start_` 节点且 Input 用 `{project}_root`。
□ `weekly_reextract` 产物与 demo 一致：`{project}_{ver}.zip` 含 `BUSINESS_周重抽_{table}/workflow.xml`，3 个节点、cron `00 00 17 ? * 6`（`周重抽ok` 为 `* * ?`）、参数 `bizdate=$bizdate d2=${yyyymmdd-1}`。
□ `explore` 只输出 SQL 文本，不执行写操作。
□ 所有路径用 pathlib.Path，读写显式 encoding="utf-8"；ODPS 凭据只从环境变量读。
□ 同内容文档重复提交复用分析结果；同日重复运行 crontab/产物确定。
□ 后台线程执行任务，不阻塞 FastAPI 路由；Web 不明文展示密码，产物用数据源名。
□ 无 LLM client、prompt、token 计费、峰谷调度代码。
□ pytest 通过。

## 10. 红线

- 运行期任何外部模型/外部 API 调用（内网 ODPS 只读元数据查询除外）。
- 对 ODPS / DataWorks 做任何写操作（建表、建视图、写分析结果表、创建/修改节点）。
- 在路由中同步跑长任务。
- 让用户手工编辑中间文档来驱动下一步（允许上传 DBeaver 导出的 tables.cfg 覆盖，但不强制）。
- 把元数据缺失伪装成全自动；查不到必须进入 needs_input。
- Windows 路径拼接、依赖系统默认编码；zip 用 `\` 或 CRLF。
- 擅自打开默认关闭的全量流程、报告查询、`_dev` 表。
- 把 accessId/accessKey 硬编码进代码或文档；在申请单/产物中写入真实口令或密码（只留占位符）。
- 代提交工单/审批、自动建账号/网络策略/项目空间/数据源。
- 合并视图/周重抽/探查执行 ODPS 写操作（只生成 zip / SQL 交付物）。
- 跳过开通检查直接出包（缺环境/数据源必须提示并生成申请单）。
- 让编码助手整仓输出、重复贴代码、写长篇解释。
- 把 SQL 模板残留列当成正式字段。