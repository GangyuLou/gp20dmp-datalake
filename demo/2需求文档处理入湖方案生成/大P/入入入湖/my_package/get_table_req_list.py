import sys
sys.path.append('../common_utils')

from   logger import logger
import my_package.table_req
import pandas


def get_table_req_list(req_files_list):
    v_table_req_list = []
    for v_req_no,v_req_file in req_files_list:
        try:
            v_df = pandas.read_excel(v_req_file)
        except:
            print('Errrrrrrror: 读取文件失败：',v_req_file)
            continue
        v_row_num = v_df.shape[0]
        if v_row_num >= 1:
            v_col_num = v_df.shape[1]
            v_header_columns_list = list(v_df.columns)
            for v_row_index,v_row in v_df.iterrows():
                v_column_index = 0
                v_table_req = my_package.table_req.table_req()
                while v_column_index < v_col_num:
                    try:
                        v_column_index = v_column_index+1
                        v_column_content = '' if str(v_row[v_column_index-1]) == 'nan' else str(v_row[v_column_index-1]).lower()
                        v_header_column_content = '' if str(v_header_columns_list[v_column_index-1]) == 'nan' else str(v_header_columns_list[v_column_index-1])
                        if v_column_content == '示例':
                            continue
                        if 'CIMS源系统中文名' in v_header_column_content:
                            v_table_req.set_system_name(v_column_content)
                        elif 'CIMS英文简称' in v_header_column_content:
                            v_table_req.set_system_abbr_name(v_column_content)
                        elif '入湖环境' in v_header_column_content:
                            v_environment = -1
                            if '生产测试' in v_column_content:
                                v_environment = 3
                            elif '生产' in v_column_content:
                                v_environment = 1
                            elif '测试' in v_column_content:
                                v_environment = 1
                            v_table_req.set_environment(v_environment)
                        elif '数据库类型' in v_header_column_content:
                            v_database_type = ''
                            if v_column_content == 'ob-oracle':
                                v_database_type = 'oceanbase'
                            elif v_column_content == 'ob':
                                v_database_type = 'oceanbase'
                            elif v_column_content == 'ob-mysql':
                                v_database_type = 'ob_mysql'
                            elif v_column_content == 'tdsql-pg版':
                                v_database_type = 'tdsql'
                            elif v_column_content == 'tdsql-mysql版':
                                v_database_type = 'tdsql_ms' 
                            elif v_column_content == 'postgresql':
                                v_database_type = 'pg'
                            else:
                                v_database_type = v_column_content
                            v_table_req.set_source_database_type(v_database_type.lower())
                        elif '生产database' in v_header_column_content:
                            v_table_req.set_source_database_name(v_column_content)
                        elif '生产schema' in v_header_column_content:
                            v_table_req.set_source_schema_name(v_column_content)
                        elif '源表名' in v_header_column_content:
                            v_table_req.set_source_table_name(v_column_content)
                        elif '物理主键' in v_header_column_content:
                            v_table_req.set_logical_primary_key_column_name(v_column_content)
                        elif '时间戳字段' in v_header_column_content or '增量条件' in v_header_column_content:
                            v_table_req.set_time_column_name(v_column_content)
                        elif '生产主库ip:port' in v_header_column_content:
                            v_table_req.set_main_address_prod(v_column_content)
                        elif '生产备库或副本ip:port' in v_header_column_content:
                            v_table_req.set_slave_address_prod(v_column_content)
                        elif '测试database或OB集群:OB租户名' in v_header_column_content:
                            v_table_req.set_address_sit(v_column_content)
                        elif '测试schema（Mysql、MongoDB不填）' in v_header_column_content:
                            v_table_req.set_source_schema_name_sit(v_column_content)
                        elif '测试库ip:port' in v_header_column_content:
                            v_table_req.set_address_sit(v_column_content)
                        elif '需求提出人' in v_header_column_content:
                            v_table_req.set_req_submitter(v_column_content)
                        elif '备注' in v_header_column_content:
                            v_table_req.set_remark(str(v_column_content).replace("'"," "))
                        elif '入湖方式' in v_header_column_content:
                            v_table_req.set_method(v_column_content)
                        v_table_req.set_req_no(v_req_no)
                    except Exception as e:
                        print('Errrrrrrror: ',v_req_no,v_row_index,v_column_index,v_column_content)
                        print(e)
                if v_table_req.source_table_name != '' and (v_table_req.environment == 1 or v_table_req.environment == 3):
                    v_table_req_list.append(v_table_req)
                    logger(0,v_table_req.req_no+' '+v_table_req.system_abbr_name+' '+v_table_req.source_table_name,'即将入湖')

    v_table_req_list.sort(key=lambda x:(x.req_no,x.system_abbr_name,x.source_table_name))
    return v_table_req_list