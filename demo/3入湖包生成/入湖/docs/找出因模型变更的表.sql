drop table if exists cdm_gp20dmp_pub.tmp_maybe_changed_tables_list
;

create table if not exists cdm_gp20dmp_pub.tmp_maybe_changed_tables_list
as
select  split_part(a.table_info,'#',1) project_name
        ,split_part(a.table_info,'#',2) table_name
from    (
        select  explode(split(tables_list,',')) table_info
        from    (
                select  '${v_table_list}' tables_list)
) a
;

select  a.project_name
        ,a.table_name
        ,a.col_list
        ,a.meta_col_list
        ,case when a.meta_col_list = a.col_list then '无需变更'
            when instr(a.meta_col_list,a.col_list) > 0 then '需加字段'
            else '需重建' end todo
from    (
        select  a.project_name
                ,a.table_name
                ,regexp_replace(concat_ws('',collect_set(a.col_list)),',ds$','') col_list
                ,concat_ws('',collect_set(a.meta_col_list)) meta_col_list
        from    (
                select  a.project_name project_name
                        ,a.table_name
                        ,regexp_replace(concat_ws(',',sort_array(collect_set(lpad(case when a.name = 'ds' then 9999 else a.seq end,5,'0')||'!@!'||a.name))),'\\d+!@!','') col_list
                        ,'' meta_col_list
                from    ods_mc_meta.m_column a
                join    cdm_gp20dmp_pub.tmp_maybe_changed_tables_list b
                on      a.project_name = 'ods_'||b.project_name
                        and a.table_name = b.table_name
                where   a.ds = max_pt('ods_mc_meta.m_column')
                group by a.project_name
                        ,a.table_name
                union all
                select  a.project_name_in_lake
                        ,a.table_name_in_lake
                        ,'' col_list
                        ,regexp_replace(concat_ws(',',sort_array(collect_set(lpad(a.source_field_ordid,5,'0')||'!@!'||lower(a.source_field_name)))),'\\d+!@!','') meta_col_list
                from    ods_mc_meta.dim_datalake_metadata_dtl_df a
                join    cdm_gp20dmp_pub.tmp_maybe_changed_tables_list b
                on      a.project_name_in_lake = 'ods_'||b.project_name
                        and a.table_name_in_lake = b.table_name
                where   a.statistics_date >= to_char(date_sub(now(),3),'yyyyMMdd')
                        and a.source_field_name not rlike '[\\$\\.]'
                group by a.project_name_in_lake
                        ,a.table_name_in_lake
        ) a
        group by a.project_name
                ,a.table_name
) a
order by a.project_name
        ,a.table_name
;

drop table if exists cdm_gp20dmp_pub.tmp_maybe_changed_tables_list
;
