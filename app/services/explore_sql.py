"""入湖探查 SQL 生成（explore，可选）：只输出 SQL 文本，不执行、不写 ODPS。

对齐 demo：入湖探查4.0.py、入湖探查程序建表.txt、4 附/元数据探查.sql、4 附/大数据表探查.sql。
"""
from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field

from app import config


class ExploreError(RuntimeError):
    pass


class ExploreResult(BaseModel):
    files: list[str] = Field(default_factory=list)


CREATE_TABLES_SQL = """drop table if exists ods_mc_meta.lake_cfg_tables_to_in;
create table if not exists ods_mc_meta.lake_cfg_tables_to_in(
    system_name             string              comment '系统名称'
    ,table_name             string              comment '表名称'
) comment '入湖配置表-待接入需求中表信息'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_project_info;
create table if not exists ods_mc_meta.lake_cfg_project_info(
    project_name            string              comment '项目空间名称'
) comment '入湖配置表-待接入表所属项目空间信息'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_table_info;
create table if not exists ods_mc_meta.lake_cfg_table_info(
    project_name            string              comment '项目空间名称'
    ,table_name             string              comment '表名称'
) comment '入湖配置表-待接入表信息'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_partition_info;
create table if not exists ods_mc_meta.lake_cfg_partition_info(
    project_name            string              comment '项目空间名称'
    ,table_name             string              comment '表名称'
    ,partition_spec         string              comment '分区名称'
    ,record_num             bigint              comment '记录数'
) comment '入湖配置表-待接入表分区信息'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_view_info;
create table if not exists ods_mc_meta.lake_cfg_view_info(
    project_name            string              comment '项目空间名称'
    ,view_name              string              comment '视图名称'
) comment '入湖配置表-待接入表视图信息'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_task_info;
create table if not exists ods_mc_meta.lake_cfg_task_info(
    project_name            string              comment '表项目空间名称'
    ,table_name             string              comment '表名称'
    ,node_project_name      string              comment '任务项目空间名称'
    ,node_name              string              comment '任务类型或名称'
    ,finish_time            string              comment '完成时间'
) comment '入湖配置表-待接入表任务信息'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_source_table_info;
create table if not exists ods_mc_meta.lake_cfg_source_table_info(
    system_name             string              comment '系统简称'
    ,project_name_in_lake   string              comment '预估湖内项目空间名称'
    ,table_name_in_lake     string              comment '预估湖内表名称'
    ,source_database_type   string              comment '源库类型'
    ,source_database_name   string              comment '源库名称'
    ,source_schema_name     string              comment '源表Schema名称'
    ,source_table_name      string              comment '源表名称'
) comment '入湖配置表-待接入表元数据信息'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_source_info;
create table if not exists ods_mc_meta.lake_cfg_source_info(
    project_name_in_lake    string              comment '预估湖内项目空间名称'
    ,table_name_in_lake     string              comment '预估湖内表名称'
    ,source_database_type   string              comment '源库类型'
    ,source_database_name   string              comment '源库名称'
    ,source_schema_name     string              comment '源表Schema名称'
    ,source_table_name      string              comment '源表名称'
    ,pk_columns             string              comment '主键字段列表'
    ,source_table_num_rows  bigint              comment '源表记录数'
    ,source_column_info     string              comment '源表字段列表'
    ,appsystem_name         string              comment '源系统在CIMS登记的名称'
    ,system_belong          string              comment '源系统归属机构'
    ,rn                     bigint              comment '行号'
) comment '入湖配置表-待接入表元数据信息(更多）'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;

drop table if exists ods_mc_meta.lake_cfg_explorer_result;
create table if not exists ods_mc_meta.lake_cfg_explorer_result(
    record_time             timestamp           comment '探查时间'
    ,result_text            string              comment '探查结果文本'
) comment '入湖配置表-入湖探查结果表'
partitioned by(dt string comment '分区字段：版本号')
stored as aliorc lifecycle 3;
"""

RESULT_SELECT_SQL = """select  concat_ws('\\n',collect_set(a.project_name_in_lake||'\\t'
||a.table_name_in_lake||'\\t'
||coalesce(b.partition_spec,'')||'\\t'
||coalesce(cast(b.record_num as string),'')||'\\t'
||cast(a.source_table_num_rows as string)||'\\t'
||a.source_database_type||'\\t'
||a.source_database_name||'\\t'
||a.source_schema_name||'\\t'
||a.source_table_name||'\\t'
||a.pk_columns||'\\t'
||coalesce(c.view_name,'')||'\\t'
||coalesce(d.node_name,'')||'\\t'
||coalesce(d.finish_time,'')||'\\t'
||coalesce(a.source_column_info,'')||'\\t'
||a.appsystem_name||'\\t'
||a.system_belong)) _text_
from    ods_mc_meta.lake_cfg_source_info a
left join ods_mc_meta.lake_cfg_partition_info b
on      a.project_name_in_lake = b.project_name
        and a.table_name_in_lake = b.table_name
        and b.dt = '{ver}'
left join ods_mc_meta.lake_cfg_view_info c
on      a.project_name_in_lake = c.project_name
        and 'v_'||a.table_name_in_lake = c.view_name
        and c.dt = '{ver}'
left join ods_mc_meta.lake_cfg_task_info d
on      a.project_name_in_lake = d.project_name
        and a.table_name_in_lake = d.table_name
        and d.dt = '{ver}'
where   a.dt = '{ver}'
group by a.rn div 250
;"""


def parse_table_pairs(table_list: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for part in re.split(r"[,，;\s]+", table_list or ""):
        part = part.strip()
        if not part or "#" not in part:
            continue
        system, table = part.split("#", 1)
        if system.strip() and table.strip():
            pairs.append((system.strip(), table.strip()))
    return pairs


def _quote(text: str) -> str:
    return text.replace("'", "''")


def _turn_sql(ver: str, turn: int, rlike_str: str, project_str: str, in_str: str) -> list[str]:
    sqls: list[str] = []
    if turn == 0:
        project_filter = f"where   lower(project_name) rlike lower('{project_str}')"
    else:
        project_filter = r"where   lower(project_name) rlike '^ods_[a-z]{2,4}[\\d+]{2}[^_]+$'"
    sqls.append(
        f"""insert overwrite table ods_mc_meta.lake_cfg_project_info partition(dt='{ver}')
select  project_name
from    ods_mc_meta.m_project
{project_filter}
        and ds >= to_char(date_sub(now(),2),'yyyyMMdd')
group by project_name
;"""
    )
    table_filter = (
        f"where   lower(project_name)||'!'||lower(table_name) rlike '{rlike_str}';"
        if turn == 0
        else f"where   lower(table_name) rlike '{rlike_str}';"
    )
    sqls.append(
        f"""insert overwrite table ods_mc_meta.lake_cfg_table_info partition(dt='{ver}')
select  project_name
        ,table_name
from    (
        select  /*+ mapjoin(ProjectInfo) */ Mt.project_name
                ,Mt.name as table_name
        from    ods_mc_meta.m_table Mt
        join    ods_mc_meta.lake_cfg_project_info ProjectInfo
        on      Mt.project_name = ProjectInfo.project_name
        where   Mt.ds >= to_char(date_sub(now(),2),'yyyyMMdd')
                and Mt.type = 'TABLE'
                and ProjectInfo.dt = '{ver}'
        group by Mt.project_name
                ,Mt.name
)
{table_filter}"""
    )
    sqls.append(
        f"""insert overwrite table ods_mc_meta.lake_cfg_partition_info partition(dt='{ver}')
select  project_name
        ,table_name
        ,partition_spec
        ,record_num
from    (
        select  project_name
                ,table_name
                ,partition_spec
                ,record_num
                ,row_number() over(partition by project_name,table_name order by partition_spec desc) as rn
        from    (
                select  /*+ mapjoin(TableInfo) */ Mt.project_name
                        , Mt.name as table_name
                        , Mt.partition_spec
                        , max(Mt.record_num) as record_num
                from    ods_mc_meta.m_table Mt
                join    ods_mc_meta.lake_cfg_table_info TableInfo
                on      Mt.project_name = TableInfo.project_name
                        and Mt.name = TableInfo.table_name
                where   Mt.ds >= to_char(date_sub(now(),2),'yyyyMMdd')
                        and Mt.type = 'PARTITION'
                        and Mt.partition_spec rlike '^ds=\\\\d{{8}}$'
                        and TableInfo.dt = '{ver}'
                group by Mt.project_name
                        , Mt.name
                        , Mt.partition_spec
        ) a
) a
where   rn = 1
;"""
    )
    sqls.append(
        f"""insert overwrite table ods_mc_meta.lake_cfg_view_info partition(dt='{ver}')
select  /*+ mapjoin(TableInfo) */ Mt.project_name
        , Mt.name as view_name
from    ods_mc_meta.m_table Mt
join    ods_mc_meta.lake_cfg_table_info TableInfo
on      Mt.project_name = TableInfo.project_name
        and Mt.name = 'v_'||TableInfo.table_name
where   Mt.ds >= to_char(date_sub(now(),2),'yyyyMMdd')
        and Mt.type = 'VIEW'
        and TableInfo.dt = '{ver}'
group by Mt.project_name
        , Mt.name
;"""
    )
    sqls.append(
        f"""insert overwrite table ods_mc_meta.lake_cfg_task_info partition(dt='{ver}')
select  /*+ mapjoin(TableInfo) */ Dfdttrd.project_name
        ,Dfdttrd.table_name
        ,Dfdttrd.node_project_name
        ,concat_ws(';',collect_set(case when Dfdttrd.node_name rlike '__hf$' then '小时'
            when Dfdttrd.node_name rlike '^maxcompute_di_' then '全量T+1'
            when Dfdttrd.node_name rlike '^odpssql_merge_' and Pnd.prg_type = 10 then '合并T+1'
            when Dfdttrd.node_name rlike '^odpssql_merge_' and Pnd.prg_type <> 10 then '分段T+1'
            else Dfdttrd.node_name end)) node_name
        ,coalesce(to_char(max(Pti.finish_time),'yyyy-MM-dd HH:mi:ss'),'') as finish_time
from    adm_gp20dmp_prod.dws_fct_datalake_table_task_relation_df Dfdttrd
join    ods_mc_meta.lake_cfg_table_info TableInfo
on      (Dfdttrd.table_name = TableInfo.table_name or Dfdttrd.table_name = TableInfo.table_name||'__hf')
        and Dfdttrd.project_name = TableInfo.project_name
left join ods_mc_meta.phoenix_task_inst Pti
on      Dfdttrd.node_def_id = Pti.node_def_id
        and Pti.ds >= to_char(date_sub(now(),2),'yyyyMMdd')
        and datediff(now(),Pti.bizdate) <= 3
        and Pti.finish_time is not null
left join ods_mc_meta.phoenix_node_def Pnd
on      Dfdttrd.node_def_id = Pnd.node_def_id
        and Pnd.ds = to_char(date_sub(now(),1),'yyyyMMdd')
        and Pnd.project_env = 'PROD'
where   Dfdttrd.ds = to_char(date_sub(now(),1),'yyyyMMdd')
        and Dfdttrd.is_end_node = 1
        and Dfdttrd.node_type = 0
        and Dfdttrd.start_effect_date < now()
        and Dfdttrd.end_effect_date > now()
        and TableInfo.dt = '{ver}'
group by Dfdttrd.project_name
        ,Dfdttrd.table_name
        ,Dfdttrd.node_project_name
;"""
    )
    source_filter = (
        f"        and lower(system_name)||lower(source_table_name) in ({in_str})"
        if turn == 0
        else f"        and lower(source_table_name) in ({in_str})"
    )
    sqls.append(
        f"""insert overwrite table ods_mc_meta.lake_cfg_source_table_info partition(dt='{ver}')
select  system_name
        ,project_name_in_lake
        ,table_name_in_lake
        ,source_database_type
        ,source_database_name
        ,source_schema_name
        ,source_table_name
from    ods_mc_meta.dim_datalake_metadata_dtl_df Ddmdd
where   statistics_date >= to_char(date_sub(now(),2),'yyyyMMdd')
{source_filter}
group by system_name
        ,project_name_in_lake
        ,table_name_in_lake
        ,source_database_type
        ,source_database_name
        ,source_schema_name
        ,source_table_name
;"""
    )
    sqls.append(
        f"""insert overwrite table ods_mc_meta.lake_cfg_source_info partition(dt='{ver}')
select  /*+ mapjoin(TableInfo) */ Ddmdd.project_name_in_lake
        ,if(mp.project_name is not null,Ddmdd.table_name_in_lake,'No project!') table_name_in_lake
        ,lower(Ddmdd.source_database_type) as source_database_type
        ,lower(Ddmdd.source_database_name) as source_database_name
        ,Ddmdd.source_schema_name
        ,Ddmdd.source_table_name
        ,concat_ws('',collect_set(distinct (case when Ddmdd.source_field_ispk = '1' then concat(Ddmdd.source_field_name,'/') else '' end))) as pk_columns
        ,max(Ddmdd.source_table_num_rows) as source_table_num_rows
        ,concat_ws(',',collect_set(Ddmdd.source_field_name||' '||Ddmdd.source_field_type||' '||substring(regexp_replace(Ddmdd.source_field_comment,'[\\\\s\\']',''),1,1000)||if(length(regexp_replace(Ddmdd.source_field_comment,'[\\\\s\\']',''))>=1000,'...',''))) source_column_info
        ,coalesce(Tica.appsystem_name,'未知系统') appsystem_name
        ,coalesce(Tica.system_belong,'未知归属子公司') system_belong
        ,row_number() over() rn
from    ods_mc_meta.dim_datalake_metadata_dtl_df Ddmdd
join    ods_mc_meta.lake_cfg_source_table_info TableInfo
on      Ddmdd.project_name_in_lake = TableInfo.project_name_in_lake
        and Ddmdd.table_name_in_lake = TableInfo.table_name_in_lake
left join ods_mc_meta.m_project mp
on      Ddmdd.project_name_in_lake = mp.project_name
        and mp.ds = to_char(date_sub(now(),1),'yyyyMMdd')
left join ods_gp16cims.v_mg_cmdb_org_1023_t_instance_ci_applicationsystem Tica
on      lower(Ddmdd.system_name) = lower(Tica.ename_short)
        and Tica.ds = max_pt('ods_gp16cims.mg_cmdb_org_1023_t_instance_ci_applicationsystem')
where   Ddmdd.statistics_date >=  to_char(date_sub(now(),2),'yyyyMMdd')
        and TableInfo.dt = '{ver}'
group by Ddmdd.project_name_in_lake
        ,if(mp.project_name is not null,Ddmdd.table_name_in_lake,'No project!')
        ,lower(Ddmdd.source_database_type)
        ,lower(Ddmdd.source_database_name)
        ,Ddmdd.source_schema_name
        ,Ddmdd.source_table_name
        ,coalesce(Tica.appsystem_name,'未知系统')
        ,coalesce(Tica.system_belong,'未知归属子公司')
;"""
    )
    sqls.append(RESULT_SELECT_SQL.format(ver=ver))
    if turn == 0:
        sqls.append(
            f"""insert overwrite table ods_mc_meta.lake_cfg_tables_to_in partition(dt='{ver}')
select  system_name
        ,table_name
from    ods_mc_meta.lake_cfg_tables_to_in a
where   not exists (
            select  1
            from    ods_mc_meta.lake_cfg_source_info
            where   project_name_in_lake = 'ods_'||lower(a.system_name)
                    and lower(source_table_name) = a.table_name
                    and dt = '{ver}'
        ) and a.dt = '{ver}'
;"""
        )
    return sqls


def build_lake_explore_sql(pairs: list[tuple[str, str]], ver: str) -> str:
    if not pairs:
        raise ExploreError("待入湖表清单为空（格式：system#table，逗号分隔）")
    if not ver:
        raise ExploreError("ver 不能为空")
    values_list = []
    rlike_list = []
    project_list = []
    in_list = []
    for system, table in pairs:
        values_list.append(f"('{_quote(system)}','{_quote(table)}')")
        rlike_list.append(f"ods_{system}![a-z0-9_]+{table}")
        project_list.append(f"ods_{system}")
        in_list.append(f"'{system}{table}'")
    values_str = ",".join(values_list)
    rlike_str = "^(" + "|".join(rlike_list) + ")$"
    unique_projects = sorted(set(project_list))
    project_str = "^(" + "|".join(unique_projects) + ")$"
    in_str = ",".join(in_list)

    parts = [
        f"insert overwrite table ods_mc_meta.lake_cfg_tables_to_in partition(dt='{ver}')\n"
        "select  system_name\n"
        "        ,table_name\n"
        "from    values\n"
        f"{values_str}\n"
        "as tmp(system_name,table_name)\n"
        ";"
    ]
    parts.extend(_turn_sql(ver, 0, rlike_str, project_str, in_str))
    parts.extend(_turn_sql(ver, 1, rlike_str, project_str, in_str))
    parts.append(
        f"""alter table ods_mc_meta.lake_cfg_explorer_result drop if exists partition(dt='{ver}');"""
    )
    parts.append(
        f"""-- 将各批 _text_ 结果写入 explorer_result
-- insert into ods_mc_meta.lake_cfg_explorer_result partition(dt='{ver}')(record_time,result_text) select now(),'<上一步 _text_ 结果>';

select record_time, result_text
from    ods_mc_meta.lake_cfg_explorer_result
where   dt = '{ver}'
;"""
    )
    return (
        f"-- 入湖探查 {ver}（仅生成 SQL，不执行写操作）\n\n"
        + CREATE_TABLES_SQL
        + "\n"
        + "\n\n".join(parts)
        + "\n"
    )


def write_explore_sql(
    table_list: str,
    ver: str,
    out_dir: Path,
    system_list: str = "",
    project_express: str = "",
    table_express: str = "",
) -> ExploreResult:
    _ = (system_list, project_express, table_express)
    pairs = parse_table_pairs(table_list)
    if not pairs:
        raise ExploreError("待入湖表清单为空（格式：system#table，逗号分隔）")
    v = (ver or "").strip()
    if not v:
        raise ExploreError("ver 不能为空")
    out_dir.mkdir(parents=True, exist_ok=True)
    main_sql = build_lake_explore_sql(pairs, v)
    meta_tpl = (config.EXPLORE_TEMPLATES_DIR / "元数据探查.sql").read_text(encoding="utf-8")
    big_tpl = (config.EXPLORE_TEMPLATES_DIR / "大数据表探查.sql").read_text(encoding="utf-8")
    files = []
    for name, content in (
        (f"入湖探查_{v}.sql", main_sql),
        ("元数据探查.sql", meta_tpl),
        ("大数据表探查.sql", big_tpl),
    ):
        p = out_dir / name
        p.write_text(content.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
        files.append(str(p))
    return ExploreResult(files=files)
