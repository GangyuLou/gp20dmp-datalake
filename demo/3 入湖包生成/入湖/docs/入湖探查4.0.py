from odps       import options
from odps       import ODPS
import sys
import time
import datetime

def f_execute_sql(p_o,p_sql):
    instance = None
    try:
        print("[验证脚本]:\n"+p_sql+"\n\n")
        instance = p_o.execute_sql(p_sql)
        # pass
    except:
        print("[执行脚本ERROR]:\n\n\n")
    if instance:
        print(instance.get_logview_address())

####
o                                                                                                                                                                                                                                                                                                                                                                       = ODPS("VCDrGVVuBW4ux6r7","H39efxtKHkzumw3TvZ1BYs7jn6vk99","adm_gp_datalab_pro_3",endpoint='http://service.cn-sh-cpic-d01.odps.ops.jtsjzt-prod.cpic.com/api')
options.sql.settings={'odps.sql.hive.compatible':'true','odps.sql.submit.mode':'script'}
ver = time.strftime("%Y%m%d%H%M%S",time.localtime())
v_result_list = []
v_resource_line = "gp15ebo2o#sls_potentialcustomer,gp15ebo2o#xt_policy_info,gp15ebo2o#wq_business_info,gp15ebo2o#resources_project_channel_config,gp15ebo2o#resources_project_config,pt19pciams#po_compensation_info"
v_table_info_list = list(set(v_resource_line.replace("\r","").replace("\n","").split(",")))
v_values_list = []
v_rlike_list = []
v_project_list = []
v_in_list = []
for v_table_info in v_table_info_list:
    v_values_list.append("('"+v_table_info.split("#")[0]+"','"+v_table_info.split("#")[1]+"')")
    v_rlike_list.append("ods_"+v_table_info.split("#")[0]+"![a-z0-9_]+"+v_table_info.split("#")[1])
    v_project_list.append("ods_"+v_table_info.split("#")[0])
    v_in_list.append("'"+v_table_info.split("#")[0]+v_table_info.split("#")[1]+"'")
v_values_list_str = ",".join(v_values_list)
v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_tables_to_in partition(dt='{ver}')
select  system_name
        ,table_name
from    values
{v_values_list_str}
as tmp(system_name,table_name)
;'''
f_execute_sql(o,v_sql)
v_rlike_list_str = "^("+"|".join(v_rlike_list)+")$"
v_project_list_str = "^("+"|".join(list(set(v_project_list)))+")$"
v_in_list_str = ",".join(v_in_list)
v_turn = 0
while v_turn <= 1:
    v_sql = rf'''select  count(1) table_num
from    ods_mc_meta.lake_cfg_tables_to_in
where   dt = '{ver}'
;'''
    v_table_num = 0
    with o.execute_sql(v_sql).open_reader(tunnel=True,limit=False) as v_reader:
        for v_record in v_reader:
            v_table_num = v_record.table_num
    if v_table_num == 0:
        break
    v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_project_info partition(dt='{ver}')
select  project_name
from    ods_mc_meta.m_project
'''
    if v_turn == 0:
        v_sql = v_sql+rf"where   lower(project_name) rlike lower('{v_project_list_str}')"
    else:
        v_sql = v_sql+r"where   lower(project_name) rlike '^ods_[a-z]{2,4}[\\d+]{2}[^_]+$'"
    v_sql = v_sql+r'''
        and ds >= to_char(date_sub(now(),2),'yyyyMMdd')
group by project_name
;'''
    f_execute_sql(o,v_sql)
    if v_turn != 0:
        v_sql = rf'''select  '('||concat_ws('|',collect_set(table_name))||')$' table_list
    ,concat_ws(',',collect_set('\''||table_name||'\'')) table_list1
from    ods_mc_meta.lake_cfg_tables_to_in
where   dt = '{ver}'
;'''
        with o.execute_sql(v_sql).open_reader(tunnel=True,limit=False) as v_reader:
            for v_record in v_reader:
                v_rlike_list_str = v_record.table_list
                v_in_list_str = v_record.table_list1
    v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_table_info partition(dt='{ver}')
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
'''
    if v_turn == 0:
        v_sql = v_sql+rf"where   lower(project_name)||'!'||lower(table_name) rlike '{v_rlike_list_str}';"
    else:
        v_sql = v_sql+rf"where   lower(table_name) rlike '{v_rlike_list_str}';"
    f_execute_sql(o,v_sql)
    v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_partition_info partition(dt='{ver}')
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
                        and Mt.partition_spec rlike '^ds=\\d{8}$'
                        and TableInfo.dt = '{ver}'
                group by Mt.project_name
                        , Mt.name
                        , Mt.partition_spec
        ) a
) a 
where   rn = 1
;'''
    f_execute_sql(o,v_sql)
    v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_view_info partition(dt='{ver}')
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
;'''
    f_execute_sql(o,v_sql)
    v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_task_info partition(dt='{ver}')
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
;'''
    f_execute_sql(o,v_sql)
    v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_source_table_info partition(dt='{ver}')
select  system_name
        ,project_name_in_lake
        ,table_name_in_lake
        ,source_database_type
        ,source_database_name
        ,source_schema_name
        ,source_table_name
from    ods_mc_meta.dim_datalake_metadata_dtl_df Ddmdd
where   statistics_date >= to_char(date_sub(now(),2),'yyyyMMdd')
'''
    if v_turn == 0:
        v_sql = v_sql+rf"        and lower(system_name)||lower(source_table_name) in ({v_in_list_str})"
    else:
        v_sql = v_sql+rf"        and lower(source_table_name) in ({v_in_list_str})"
    v_sql = v_sql+r'''
group by system_name
        ,project_name_in_lake
        ,table_name_in_lake
        ,source_database_type
        ,source_database_name
        ,source_schema_name
        ,source_table_name
;'''
    f_execute_sql(o,v_sql)
    v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_source_info partition(dt='{ver}')
select  /*+ mapjoin(TableInfo) */ Ddmdd.project_name_in_lake
        ,if(mp.project_name is not null,Ddmdd.table_name_in_lake,'No project!') table_name_in_lake
        ,lower(Ddmdd.source_database_type) as source_database_type
        ,lower(Ddmdd.source_database_name) as source_database_name
        ,Ddmdd.source_schema_name
        ,Ddmdd.source_table_name
        ,concat_ws('',collect_set(distinct (case when Ddmdd.source_field_ispk = '1' then concat(Ddmdd.source_field_name,'/') else '' end))) as pk_columns
        ,max(Ddmdd.source_table_num_rows) as source_table_num_rows
        ,concat_ws(',',collect_set(Ddmdd.source_field_name||' '||Ddmdd.source_field_type||' '||substring(regexp_replace(Ddmdd.source_field_comment,'[\\s\']',''),1,1000)||if(length(regexp_replace(Ddmdd.source_field_comment,'[\\s\']',''))>=1000,'...',''))) source_column_info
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
;'''
    f_execute_sql(o,v_sql)
    v_sql = rf'''select  concat_ws('\n',collect_set(a.project_name_in_lake||'\t'
||a.table_name_in_lake||'\t'
||coalesce(b.partition_spec,'')||'\t'
||coalesce(cast(b.record_num as string),'')||'\t'
||cast(a.source_table_num_rows as string)||'\t'
||a.source_database_type||'\t'
||a.source_database_name||'\t'
||a.source_schema_name||'\t'
||a.source_table_name||'\t'
||a.pk_columns||'\t'
||coalesce(c.view_name,'')||'\t'
||coalesce(d.node_name,'')||'\t'
||coalesce(d.finish_time,'')||'\t'
||coalesce(a.source_column_info,'')||'\t'
||a.appsystem_name||'\t'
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
;'''
    with o.execute_sql(v_sql).open_reader(tunnel=True,limit=False) as v_reader:
        for v_record in v_reader:
            v_result_list.append(v_record._text_)
    if v_turn != 0:
        v_sql = rf'''alter table ods_mc_meta.lake_cfg_project_info drop if exists partition(dt='{ver}');
alter table ods_mc_meta.lake_cfg_table_info drop if exists partition(dt='{ver}');
alter table exists ods_mc_meta.lake_cfg_partition_info drop if exists partition(dt='{ver}');
alter table exists ods_mc_meta.lake_cfg_view_info drop if exists partition(dt='{ver}');
alter table exists ods_mc_meta.lake_cfg_task_info drop if exists partition(dt='{ver}');
alter table exists ods_mc_meta.lake_cfg_source_table_info drop if exists partition(dt='{ver}');
alter table exists ods_mc_meta.lake_cfg_source_info drop if exists partition(dt='{ver}');'''
    else:
        v_sql = rf'''insert overwrite table ods_mc_meta.lake_cfg_tables_to_in partition(dt='{ver}')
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
;'''
    f_execute_sql(o,v_sql)
    v_turn = v_turn+1
v_sql = rf'''alter table ods_mc_meta.lake_cfg_explorer_result drop if exists partition(dt='{ver}');'''
f_execute_sql(o,v_sql)
for v_result in v_result_list:
    v_sql = rf'''insert into ods_mc_meta.lake_cfg_explorer_result partition(dt='{ver}')(record_time,result_text)
select  now(),'{v_result}'
;'''
    f_execute_sql(o,v_sql)
print()
print(f"select record_time,result_text from ods_mc_meta.lake_cfg_explorer_result where dt = '{ver}';")
print()