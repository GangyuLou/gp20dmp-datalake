from my_odps import my_odps


my_odps = my_odps()


def collect_database():
    v_sql = '''
SELECT  DISTINCT
        system_name
        , source_database_name
FROM
        ods_mc_meta.dim_datalake_metadata_dtl_df a
WHERE
        a.statistics_date >= to_char(date_sub(now(),2),'yyyyMMdd')
;'''

    v_database_list = []

    with my_odps.o.execute_sql(v_sql).open_reader(tunnel=True,limit=False) as v_reader:
        for v_row in v_reader:
            v_database_list.append((v_row.system_name, v_row.source_database_name))

    return v_database_list
