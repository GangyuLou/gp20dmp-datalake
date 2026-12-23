WITH Table_Info AS (
    SELECT
        a.project_name
        , a.name
        , a.partition_spec
        , a.`type`
        , regexp_replace(a.table_comment,'\\s','+') AS table_comment
        , a.create_time
        , a.logical_file_size
        , a.record_num
        , row_number() OVER (
                PARTITION BY
                    a.project_name
                    , a.name
                    , a.`type`
                ORDER BY
                    (CASE WHEN a.partition_spec NOT RLIKE '^(ds|dt|pt|statistics_date|ods_ds_)=\\d{4}' THEN 'ds=19700101' ELSE a.partition_spec END) DESC
            ) AS rn
    FROM
        ods_mc_meta.m_table a
    WHERE
        a.ds = max_pt('ods_mc_meta.m_table')
        AND a.`type` IN ('TABLE','PARTITION')
        AND a.project_name RLIKE '(?i)(${v_project_express})'
        AND a.name RLIKE '(?i)(${v_table_express})'
), View_Info AS (
    SELECT 
        a.project_name
        , a.name
    FROM
        ods_mc_meta.m_table a
    WHERE
        a.ds = max_pt('ods_mc_meta.m_table')
        AND a.project_name RLIKE '(?i)(${v_project_express})'
        AND a.name RLIKE '(?i)(${v_table_express})'
        AND a.`type` = 'VIEW'
    GROUP BY
        a.project_name
        , a.name
)
SELECT
    a.project_name
    , a.name AS table_name
    , coalesce(concat_ws('',collect_set(a.table_comment)),'����') AS table_comment
    , CASE WHEN b.name IS NOT NULL THEN 'Yes' ELSE 'No' END AS has_view
    , sum(CASE WHEN a.partition_spec IS NOT NULL THEN 1 ELSE 0 END) AS partition_num
    , sum(CASE WHEN a.`type` = 'PARTITION' THEN a.record_num ELSE 0 END) AS record_num
    , sum(CASE WHEN a.`type` = 'PARTITION' AND a.rn = 1 THEN a.record_num ELSE 0 END) AS latest_partition_record_num
    , sum(CASE WHEN a.`type` = 'PARTITION' THEN a.logical_file_size ELSE 0 END) AS logical_file_size
    , sum(CASE WHEN a.`type` = 'PARTITION' AND a.rn = 1 THEN a.logical_file_size ELSE 0 END) AS latest_partition_logical_file_size
    , from_unixtime(sum(CASE WHEN a.`type` = 'TABLE' then a.create_time ELSE 0 END),'yyyy-MM-dd HH:mm:ss') AS create_time
    , from_unixtime(sum(CASE WHEN a.`type` = 'PARTITION' AND a.rn = 1 then a.create_time ELSE 0 END),'yyyy-MM-dd HH:mm:ss') AS latest_partition_create_time
FROM
    Table_Info a
LEFT JOIN View_Info b ON
    a.project_name = b.project_name
    AND 'v_'||a.name = b.name
GROUP BY
    a.project_name
    , a.name
    , CASE WHEN b.name IS NOT NULL THEN 'Yes' ELSE 'No' END
;