import sys
sys.path.append('../common_utils')
import my_odps
from   logger import logger

import xlsxwriter
import tempfile
import os


def generate_plan(v_table_req_list,v_ver,v_wps_et_path):
    v_req_analyze_result_list = []
    v_req_explorer_result_list = []
    v_req_index = 2
    v_in_content = ''
    v_column = 'lower(system_abbr_name||source_table_name)'
    v_sql_template = '''
SELECT
    a.project_name
    , a.table_name
    , a.latest_partition
    , a.row_nums
    , a.source_row_nums
    , a.source_database_type
    , a.source_database_name
    , a.source_schema_name
    , a.source_table_name
    , a.pk_columns
    , a.view_name
    , a.node_name
    , a.finish_time
    , a.col_list
    , a.system_name
    , a.system_belong
    , a.average_physical_gb 
FROM (
    SELECT
        a.lake_project_name_estimated AS project_name
        , a.lake_table_name_estimated AS table_name
        , a.lake_latest_partition_name AS latest_partition
        , a.lake_latest_row_num AS row_nums
        , a.source_table_row_num AS source_row_nums
        , a.source_database_type
        , a.source_database_name
        , a.source_schema_name
        , a.source_table_name
        , substring(a.source_column_pk_list,2) AS pk_columns
        , a.lake_view_name AS view_name
        , a.lake_task_name AS node_name
        , a.lake_task_latest_finish_time AS finish_time
        , a.source_column_full_list AS col_list
        , a.system_name
        , b.system_belong
        , a.average_physical_gb
        , row_number() OVER(
                PARTITION BY
                    a.lake_project_name_estimated
                    , a.lake_table_name_estimated
                ORDER BY
                    a.dt DESC) as rn
    FROM (
        SELECT  *
        FROM    cdm_gp_prod.dws_datalake_metadata_info a
        WHERE
            a.dt >= to_char(date_sub(now(),7),'yyyyMMdd')
            AND lower(system_abbr_name||source_table_name) in ({v_in_content})
    ) a LEFT JOIN ods_gp16cims.v_mg_cmdb_org_1023_t_instance_ci_applicationsystem b ON
        lower(a.system_abbr_name) = lower(b.ename_short)
        AND b.ds = max_pt('ods_gp16cims.mg_cmdb_org_1023_t_instance_ci_applicationsystem')
) a
WHERE
    a.rn = 1
ORDER BY
    a.source_table_name
    , a.project_name
    , a.source_database_type
    , a.source_database_name
;'''

    v_log_content = '生成待渲染的需求分解结果列表'
    v_debug_req_no = ""
    v_debug_source_table_name = ""
    v_debug_method = ""
    v_debug_environment = -1
    try:
        for v_table_req in v_table_req_list:
            v_debug_req_no = v_table_req.req_no
            v_debug_source_table_name = v_table_req.source_table_name.replace(' ','')
            v_debug_method = v_table_req.method
            v_debug_environment = v_table_req.environment
            if (v_table_req.environment not in (1,3)) or ('离线' not in v_table_req.method):
                print("「DEBUG」：" + v_table_req.req_no + " / " + v_table_req.source_table_name + " / " + str(v_table_req.environment) + " / " + v_table_req.method)
                continue

            v_req_analyze_result_list.append([v_table_req.req_no
                ,v_table_req.system_abbr_name
                ,v_table_req.system_abbr_name
                ,v_table_req.source_database_type
                ,v_table_req.source_database_name
                ,v_table_req.source_schema_name
                ,v_table_req.source_table_name.replace(' ','')
                ,v_table_req.time_column_name.replace(' ','')
                ,''
                ,f'=N{v_req_index}'
                # ,f'=IF(ISERROR(VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,1,FALSE)),"否","是")'
                ,f'=IF(ISERROR(VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,1,FALSE)),"否","是")'
                ,f'=IF(OR(S{v_req_index}=0,S{v_req_index}=" "),"否","是")'
                ,f'=IF(OR(R{v_req_index}=" ",R{v_req_index}=0),"否","是")'
                # ,f'=VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,11,FALSE)'
                # ,f'=IFERROR(VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,6,FALSE)," ")'
                # ,f'=IFERROR(VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,5,FALSE)," ")'
                # ,f'=IFERROR(VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,3,FALSE)," ")'
                # ,f'=IF(ISNA(VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,12,FALSE))," ",VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,12,FALSE))'
                # ,f'=IF(ISERROR(VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,4,FALSE))," ",VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,4,FALSE))'
                # ,f'=VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$N$65534,13,FALSE)'
                # ,f'=TEXT(VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$N$65534,14,FALSE),"yyyy-MM-dd HH:mm:ss")'
                # ,f'=VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$Q$65534,16,FALSE)'
                # ,f'=VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$Q$65534,17,FALSE)'
                ,f'=VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,11,FALSE)'
                ,f'=IFERROR(VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,6,FALSE)," ")'
                ,f'=IFERROR(VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,5,FALSE)," ")'
                ,f'=IFERROR(VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,3,FALSE)," ")'
                ,f'=IF(ISNA(VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,12,FALSE))," ",VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,12,FALSE))'
                ,f'=IF(ISERROR(VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,4,FALSE))," ",VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$L$65534,4,FALSE))'
                ,f'=VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$N$65534,13,FALSE)'
                ,f'=TEXT(VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$N$65534,14,FALSE),"yyyy-MM-dd HH:mm:ss")'
                ,f'=VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$Q$65534,16,FALSE)'
                ,f'=VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$Q$65534,17,FALSE)'
                ,''
                ,'0'
                ,v_table_req.remark
                # ,f'=VLOOKUP(LOWER(C{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$R$65534,18,FALSE)'
                ,f'=VLOOKUP(LOWER(C{v_req_index}&D{v_req_index}&E{v_req_index}&F{v_req_index}&G{v_req_index}),探查数据!$A$1:$R$65534,18,FALSE)'
                ,f'''=IFERROR("('"&LOWER(B{v_req_index})&"','"&LOWER(C{v_req_index})&"','"&LOWER(D{v_req_index})&"','"&LOWER(E{v_req_index})&"','"&LOWER(F{v_req_index})&"','"&LOWER(G{v_req_index})&"','"&LOWER(Q{v_req_index})&"','"&IF(OR(IFERROR(FIND("增量DI",X{v_req_index}),0)>0,IFERROR(FIND("小时DI",X{v_req_index}),0)>0),LOWER(H{v_req_index}),"")&"','"&I{v_req_index}&"','"&J{v_req_index}&"','"&X{v_req_index}&"','"&IF(Y{v_req_index}="","0",Y{v_req_index})&"',"&IF(O{v_req_index}=" ",0,O{v_req_index})&",'"&Z{v_req_index}&"',"&AA{v_req_index}&")"&IF(G{v_req_index+1}=""," as temp(system_name,system_name_fixed,database_type,database_name,schema_name,table_name,table_name_in_lake,time_column,time_format,logical_primary_key,plan,cront,data_rows,notice,average_physical_gb);",IF(MOD(ROW()-1,200)=0," as temp(system_name,system_name_fixed,database_type,database_name,schema_name,table_name,table_name_in_lake,time_column,time_format,logical_primary_key,plan,cront,data_rows,notice,average_physical_gb); "&$AC$1,",")),"")'''
                ,''
                ])
            v_in_content = "'" + v_table_req.system_abbr_name + v_table_req.source_table_name.replace(' ','') + "'" if v_in_content == '' else v_in_content + ",'" + v_table_req.system_abbr_name + v_table_req.source_table_name.replace(' ','') + "'"
            v_in_content = v_in_content.lower()
            v_req_index = v_req_index + 1
        logger(0,v_log_content,'成功')
    except Exception as e:
        print(v_debug_req_no, v_debug_source_table_name, v_debug_method, v_debug_environment)
        print(f"发生错误: {e}")
        logger(1,v_log_content,'失败')

    v_log_content = '生成第1轮数据探查结果'
    v_project_name = ""
    v_table_name = ""
    try:
        v_odps = my_odps.my_odps()
        v_explorer_result_index = 2
        v_sql = v_sql_template.replace('{v_in_content}',v_in_content).replace('{v_column}',v_column)
        # print(v_sql)
        with v_odps.o.execute_sql(v_sql).open_reader(tunnel=True,limit=False) as v_reader:
            for v_record in v_reader:
                v_project_name = v_record.project_name
                v_table_name = v_record.table_name
                v_latest_partition = v_record.latest_partition
                v_row_nums = v_record.row_nums
                v_source_row_nums = v_record.source_row_nums
                v_source_database_type = v_record.source_database_type
                v_source_database_name = v_record.source_database_name
                v_source_schema_name = v_record.source_schema_name
                v_source_table_name = v_record.source_table_name
                v_pk_columns = v_record.pk_columns
                v_view_name = v_record.view_name
                v_node_name = v_record.node_name
                v_finish_time = v_record.finish_time
                v_col_list = v_record.col_list
                v_system_name = v_record.system_name
                v_system_belong = v_record.system_belong
                v_average_physical_gb = v_record.average_physical_gb

                v_req_explorer_result_list.append((f'=LOWER(SUBSTITUTE(B{v_explorer_result_index},"ods_","")&G{v_explorer_result_index}&H{v_explorer_result_index}&I{v_explorer_result_index}&J{v_explorer_result_index})',v_project_name,v_table_name,v_latest_partition,v_row_nums,v_source_row_nums,v_source_database_type,v_source_database_name,v_source_schema_name,v_source_table_name,v_pk_columns,v_view_name,v_node_name,v_finish_time,v_col_list,v_system_name,v_system_belong,v_average_physical_gb))
                v_explorer_result_index = v_explorer_result_index + 1
        logger(0,v_log_content,'成功')
    except Exception as e:
        logger(1,v_log_content,'失败')
        print(v_project_name, v_table_name)
        print(f"发生错误: {e}")

    v_log_content = '生成第2轮数据探查结果'
    try:
        v_column = 'lower(source_table_name)'
        v_in_content = ''
        for v_table_req in v_table_req_list:
            v_in_content = "'" + v_table_req.source_table_name.replace(' ','') + "'" if v_in_content == '' else v_in_content + ",'" + v_table_req.source_table_name.replace(' ','') + "'"
        
        if v_in_content != '':
            v_sql = v_sql_template.replace('{v_in_content}',v_in_content).replace('{v_column}',v_column)
            with v_odps.o.execute_sql(v_sql).open_reader(tunnel=True,limit=False) as v_reader:
                for v_record in v_reader:
                    v_project_name = v_record.project_name
                    v_table_name = v_record.table_name
                    v_latest_partition = v_record.latest_partition
                    v_row_nums = v_record.row_nums
                    v_source_row_nums = v_record.source_row_nums
                    v_source_database_type = v_record.source_database_type
                    v_source_database_name = v_record.source_database_name
                    v_source_schema_name = v_record.source_schema_name
                    v_source_table_name = v_record.source_table_name
                    v_pk_columns = v_record.pk_columns
                    v_view_name = v_record.view_name
                    v_node_name = v_record.node_name
                    v_finish_time = v_record.finish_time
                    v_col_list = v_record.col_list
                    v_system_name = v_record.system_name
                    v_system_belong = v_record.system_belong
                    v_average_physical_gb = v_record.average_physical_gb
                    v_req_explorer_result_list.append((f'=LOWER(SUBSTITUTE(B{v_explorer_result_index},"ods_","")&G{v_explorer_result_index}&H{v_explorer_result_index}&I{v_explorer_result_index}&J{v_explorer_result_index})',v_project_name,v_table_name,v_latest_partition,v_row_nums,v_source_row_nums,v_source_database_type,v_source_database_name,v_source_schema_name,v_source_table_name,v_pk_columns,v_view_name,v_node_name,v_finish_time,v_col_list,v_system_name,v_system_belong,v_average_physical_gb))
                    v_explorer_result_index = v_explorer_result_index + 1
        logger(0,v_log_content,'成功')
    except:
        logger(1,v_log_content,'失败')

    v_log_content = '生成入湖方案xlsx文件'
    try:
        v_xlsx_path = f'./output/!方案设计_{v_ver}.xlsx'
        if os.path.exists(v_xlsx_path):
            os.remove(v_xlsx_path)
        tempfile.tempdir = './temp'

        v_workbook = xlsxwriter.Workbook(v_xlsx_path,options={"constant_memory":True})

        v_uneditable_title_format = v_workbook.add_format({
            "font_name":"Consolas","font_size":10,"bold":True,"font_color":"000000","bg_color":"F8F8F8"})
        v_editable_title_format = v_workbook.add_format({
            "font_name":"Consolas","font_size":10,"bold":True,"font_color":"000000","bg_color":"FFFF00"})
        v_calculatable_title_format = v_workbook.add_format({
            "font_name":"Consolas","font_size":10,"bold":True,"font_color":"000000","bg_color":"FFBB77"})
        v_uneditable_body_format = v_workbook.add_format({
            "font_name":"Consolas","font_size":9,"bold":False,"font_color":"000000","bg_color":"FFFFFF"})
        v_editable_body_format = v_workbook.add_format({
            "font_name":"Consolas","font_size":9,"bold":False,"font_color":"000000","bg_color":"FFFFB9"})
        v_calculatable_body_format = v_workbook.add_format({
            "font_name":"Consolas","font_size":9,"bold":False,"font_color":"000000","bg_color":"FFEEDD"})
        v_yes_condition_format = v_workbook.add_format({"font_color":"006100","bg_color":"C6EFCE"})
        v_no_condition_format = v_workbook.add_format({"font_color":"9C0006","bg_color":"FFC7CE"})
        v_empty_condition_format = v_workbook.add_format({"bg_color":"FFFF00"})
        v_over100m_condition_format = v_workbook.add_format({"font_color":"00FF00"})

        v_worksheet = v_workbook.add_worksheet('需求分析结果')
        v_req_analyze_result = (
            ['需求号','系统名','修正系统名','数据库类型','数据库','schema','源表名','时间戳','时间戳格式','业务主键','上游是否存在','是否已入湖','是否有视图','物理主键','源数据量','湖内数据量','湖内表名预估','湖内视图名','当前最大分区','任务节点','上次完成时间','源系统名称','源端子公司',r'初步方案(建表\建视图\日DI\月DI\增量DI\全量DI\小时DI\重抽\报告)','定时','备注','预估容量(GB)'
                ,'="truncate table ods_mc_meta.t_inlake_analysis_results_0018673;"&$AC$1'
                ,'="insert into ods_mc_meta.t_inlake_analysis_results_0018673 select * from values"'
            ])
        v_row_no = 0
        for v_col_no in range(0,len(v_req_analyze_result)):
            if v_col_no <= 8:
                v_cell_format = v_uneditable_title_format
            elif v_col_no <= 22:
                v_cell_format = v_calculatable_title_format
            elif v_col_no == 22:
                v_cell_format = v_editable_title_format
            else:
                v_cell_format = v_uneditable_title_format
            v_worksheet.write(v_row_no,v_col_no,v_req_analyze_result[v_col_no],v_cell_format)
        v_row_no = 1
        for v_req_analyze_result in v_req_analyze_result_list:
            for v_col_no in range(0,len(v_req_analyze_result)):
                if v_col_no <= 8:
                    v_cell_format = v_uneditable_body_format
                elif v_col_no <= 22:
                    v_cell_format = v_calculatable_body_format
                elif v_col_no == 23:
                    v_cell_format = v_editable_body_format
                else:
                    v_cell_format = v_uneditable_body_format
                v_worksheet.write(v_row_no,v_col_no,v_req_analyze_result[v_col_no],v_cell_format)
            v_row_no = v_row_no+1

        v_worksheet.conditional_format(f'K2:M{v_row_no}',{"type":"text","criteria":"containing","value":"是","format":v_yes_condition_format})
        v_worksheet.conditional_format(f'K2:M{v_row_no}',{"type":"text","criteria":"containing","value":"否","format":v_no_condition_format})
        v_worksheet.conditional_format(f'A1:G{v_row_no}',{"type":"formula","criteria":"=len(A1)=0","format":v_empty_condition_format})
        v_worksheet.conditional_format(f'O2:O{v_row_no}',{"type":"cell","criteria":">","value":100000000,"format":v_over100m_condition_format})

        v_worksheet = v_workbook.add_worksheet('探查数据')

        v_req_explorer_result = ['','project_name','table_name','latest_partition','row_nums','source_row_nums','source_database_type','source_database_name','source_schema_name','source_table_name','pk_columns','view_name','node_name','finish_time','col_list','system_ch_name','system_belong','average_physical_gb']
        v_row_no = 0
        for v_col_no in range(0,len(v_req_explorer_result)):
            v_worksheet.write(v_row_no,v_col_no,v_req_explorer_result[v_col_no],v_uneditable_title_format)
        v_row_no = 1
        for v_req_explorer_result in v_req_explorer_result_list:
            for v_col_no in range(0,len(v_req_explorer_result)):
                if v_col_no == 9:
                    v_cell_format = v_calculatable_body_format
                else:
                    v_cell_format = v_uneditable_body_format
                v_worksheet.write(v_row_no,v_col_no,v_req_explorer_result[v_col_no],v_cell_format)
            v_row_no = v_row_no+1

        v_workbook.close()
        logger(0,v_log_content,f'成功。{v_xlsx_path}')
    except:
        logger(1,v_log_content,'失败')