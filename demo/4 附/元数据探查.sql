WITH Metadata AS (
    SELECT
        a.system_name
        , a.source_database_type
        , a.source_database_name
        , a.source_schema_name
        , a.source_table_name
        , a.source_table_comments
        , a.source_field_name
        , a.source_field_type
        , a.source_field_comment
        , a.source_table_num_rows
        , a.source_field_ordid
        , row_number() OVER (
                PARTITION BY
                    a.system_name
                    , a.source_database_type
                    , a.source_database_name
                    , a.source_schema_name
                    , a.source_table_name
                    , a.source_field_name
                ORDER BY
                    a.statistics_date DESC
            ) AS rn
    FROM 
        ods_mc_meta.dim_datalake_metadata_dtl_df a
    WHERE
        a.statistics_date >= to_char(date_sub(now(),3),'yyyyMMdd')
        AND a.system_name RLIKE '(?i)(${v_system_list})'
        AND a.source_table_name RLIKE '(?i)(${v_table_list})'
)
SELECT DISTINCT
    a.system_name
    , a.source_database_type
    , a.source_database_name
    , a.source_schema_name
    , a.source_table_name
    , a.source_table_comments
    , a.source_table_num_rows
FROM
    Metadata a
WHERE
    a.rn = 1
;