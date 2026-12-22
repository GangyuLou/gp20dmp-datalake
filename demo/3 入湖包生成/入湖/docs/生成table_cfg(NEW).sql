WITH T_Detail AS (
	SELECT
        coalesce(regexp_extract(b.main_project_name,'^ods_(.*)$',1),Res.system_name)
			||if(Res.system_name_fixed = Res.system_name,'','!'||coalesce(regexp_extract(b.main_project_name,'^ods_(.*)$',1),Res.system_name)) AS system_info
		, c.database_type
		, c.database_name
		, c.schema_name
		, c.table_name
		, c.table_comments
		, c.field_name_list
		, c.field_type_list
		, c.field_comment_list
		, c.source_table_num_rows
		, Res.time_column
		, Res.time_format
		, Res.logical_primary_key
		, Res.cront
		, Res.plan
		, Res.notice
        , coalesce(Tica.appsystem_name,'') AS appsystem_name
        , Res.average_physical_gb
		, row_number() OVER(ORDER BY Res.system_name, Res.database_type, Res.database_name, Res.schema_name, Res.table_name) AS rn
	FROM
        ods_mc_meta.? Res 
	LEFT JOIN ods_mc_meta.dim_ods_changjiang_main_project b ON
        Res.system_name_fixed = b.system_name
	LEFT JOIN (
		SELECT
            system_name
            , database_type
            , database_name
            , schema_name
            , table_name
            , table_comments
            , field_name_list
            , field_type_list
            , regexp_replace(field_comment_list,'[\\"\{\}]','/') field_comment_list
            , source_table_num_rows
            , average_physical_gb
		FROM (	
            SELECT /*+ mapjoin(Res) */
        		Ddmdd.system_name AS system_name
        		, Res.database_type AS database_type
        		, Ddmdd.source_database_name AS database_name
        		, Ddmdd.source_schema_name AS schema_name
        		, Ddmdd.source_table_name AS table_name
        		, substring(regexp_replace(Ddmdd.source_table_comments,'[\\s!#\'\'\\x{00}-\\x{32}]',''),1,1000)||if(length(regexp_replace(Ddmdd.source_table_comments,'[\\s!#\'\'\\x{00}-\\x{32}]',''))>=1000,'...','') AS table_comments
        		, regexp_replace(concat_ws('!',sort_array(collect_set(lpad(Ddmdd.source_field_ordid,5,'0')||'!@!'||Ddmdd.source_field_name))),'\\d+!@!','') AS field_name_list
        		, regexp_replace(concat_ws('!',sort_array(collect_set(lpad(Ddmdd.source_field_ordid,5,'0')||'!@!'||CASE WHEN lower(Ddmdd.source_field_type) rlike 'int' THEN 'i' WHEN lower(Ddmdd.source_field_type) rlike 'date|time' THEN 't' ELSE '' END))),'\\d+!@!','') AS field_type_list
        		, regexp_replace(concat_ws('!',sort_array(collect_set(lpad(Ddmdd.source_field_ordid,5,'0')||'!@!'||substring(regexp_replace(Ddmdd.source_field_comment,'[\\s!#\'\'\\x{00}-\\x{32}]',''),1,1000)||if(length(regexp_replace(Ddmdd.source_field_comment,'[\\s!#\'\'\\x{00}-\\x{32}]',''))>=1000,'...','')))),'\\d+!@!','') AS field_comment_list
        		, Ddmdd.source_table_num_rows
        		, Res.average_physical_gb
        		, row_number() OVER(PARTITION BY Ddmdd.system_name,Res.database_type,Ddmdd.source_database_name,Ddmdd.source_schema_name,Ddmdd.source_table_name ORDER BY Ddmdd.statistics_date DESC) AS rn
            FROM
                ods_mc_meta.dim_datalake_metadata_dtl_df Ddmdd
            JOIN ods_mc_meta.t_inlake_analysis_results_0018673 Res ON
                lower(Ddmdd.system_name) = Res.system_name_fixed
        		AND (
        			lower(Ddmdd.source_database_type) = lower(Res.database_type)
        			OR lower(Ddmdd.source_database_type) IN ('oceanbase','ob_mysql') AND lower(Res.database_type) IN ('oceanbase','ob_mysql')
        			OR lower(Ddmdd.source_database_type) IN ('tdsql','tdsql_ms') AND lower(Res.database_type) IN ('tdsql','tdsql_ms')
        			OR lower(Ddmdd.source_database_type) IN ('pg','postgresql') AND lower(Res.database_type) IN ('pg','postgresql')
        		)
        		AND lower(Ddmdd.source_database_name) = Res.database_name
        		AND lower(Ddmdd.source_schema_name) = Res.schema_name
        		AND lower(Ddmdd.source_table_name) = Res.table_name
            WHERE
                (Ddmdd.statistics_date >= to_char(date_sub(now(),2),'yyyyMMdd'))
        		AND Ddmdd.source_field_name NOT RLIKE '[\\$\\.\\-]'
        		AND Ddmdd.source_field_ordid >= 0
            GROUP BY
                Ddmdd.system_name
        		, Res.database_type
        		, Ddmdd.source_database_name
        		, Ddmdd.source_schema_name
        		, Ddmdd.source_table_name
        		, substring(regexp_replace(Ddmdd.source_table_comments,'[\\s!#\'\'\\x{00}-\\x{32}]',''),1,1000)||if(length(regexp_replace(Ddmdd.source_table_comments,'[\\s!#\'\'\\x{00}-\\x{32}]',''))>=1000,'...','')
        		, Ddmdd.source_table_num_rows
        		, Ddmdd.statistics_date
        		, Res.average_physical_gb
            ) Res
    WHERE
        Res.rn = 1
    ) c ON
        Res.system_name_fixed = lower(c.system_name)
		AND Res.database_type = lower(c.database_type)
		AND Res.database_name = lower(c.database_name)
		AND Res.schema_name = lower(c.schema_name)
		AND Res.table_name = lower(c.table_name)
	LEFT JOIN (
        SELECT
            ename_short
            , appsystem_name
        FROM
            ods_gp16cims.v_mg_cmdb_org_1023_t_instance_ci_applicationsystem
        WHERE
            ds = max_pt('ods_gp16cims.mg_cmdb_org_1023_t_instance_ci_applicationsystem')
    ) Tica ON
        lower(Res.system_name_fixed) = lower(Tica.ename_short)
)
SELECT
    regexp_replace(concat_ws('\n',sort_array(collect_set(lpad(rn,4,'0')||'!@!'
	||system_info||'#'
	||database_type||'#'
	||database_name||'#'
	||schema_name||'#'
	||table_name||'#'
	||table_comments||'#'
	||field_name_list||'#'
	||field_type_list||'#'
	||field_comment_list||'#'
	||source_table_num_rows||'#'
	||time_column||'#'
	||time_format||'#'
	||logical_primary_key||'#'
	||cront||'#'
	||plan||'#'
	||notice||'#'
	||average_physical_gb||'#'
    ||appsystem_name))),'\\d+!@!','') AS _conf_
FROM
    T_Detail
;
    
