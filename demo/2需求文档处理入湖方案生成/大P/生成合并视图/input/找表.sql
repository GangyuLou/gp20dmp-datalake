with _Input_ as (
    select distinct
        lower(a.source_table_name) as source_table_name
    from (
        select explode(split('${v_source_table_list}','\\\|')) as source_table_name -- 参数格式：name1\|name2\|...\|nameN
    ) a
)
select
    a.project_name
    , a.explode_table_name
    , a.union_table_name
from (
    select /*+ mapjoin(b) */
        a.project_name
        , a.name as explode_table_name
        , case when regexp_extract(a.name,'^([^_]+)_.*$',1) in ('ob','td','dm','pg','ch','mg','gs') then regexp_extract(a.name,'^([^_]+)_.*$',1)||'_all_all_'||b.source_table_name
            when regexp_extract(a.name,'^([^_]+)_.*$',1) not in ('ob','td','dm','pg','ch','mg','gs') and a.name rlike '^(.*)_ms_'||b.source_table_name then 'all_ms_'||b.source_table_name
            else 'all_all_'||b.source_table_name end as union_table_name
    from
        ods_mc_meta.m_table a
    join _Input_ b on
        a.name rlike '(?i)'||b.source_table_name||'$'
    where
        a.ds = max_pt('ods_mc_meta.m_table')
        and a.project_name rlike '^ods_(${v_system_list})(_sit){0,1}$' -- 参数格式：name1\|name2\|...\|nameN
        and a.`type` = 'TABLE'
        and a.pangu_file_num is not null
) a
where
    not exists (
        select  1
        from
            ods_mc_meta.m_table
        where
            project_name = a.project_name
            and name = a.union_table_name
            and `type` = 'TABLE'
            and ds = max_pt('ods_mc_meta.m_table')
    )
order by
    a.project_name
    , a.union_table_name
    , a.explode_table_name
;
