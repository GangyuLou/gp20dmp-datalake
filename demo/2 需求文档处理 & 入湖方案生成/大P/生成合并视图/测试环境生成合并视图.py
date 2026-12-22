import sys
import pandas
import uuid
import time
import os
import zipfile
import shutil


class Table:
    def __init__(
        self,project_name,exploded_table_name,union_table_name,table_comment=None,column_info=None
    ):
        self.project_name = project_name.lower()
        self.exploded_table_name = exploded_table_name.lower()
        self.union_table_name = union_table_name.lower()


from odps import ODPS
from odps import options

class my_odps:
    def __init__(self):
        self.o = ODPS(
            "qYy2wyGYpAtGMiDD"
            ,"qibxFsyN9VVhnHJqWDHnW0faZOxFjX"
            ,"ods_mc_meta"
            ,"http://29.118.24.52/api")
        options.sql.settings = {'odps.sql.hive.compatible':'true','odps.sql.submit.mode':'script'}
        options.tunnel.endpoint = 'http://29.118.24.139/'
        self.options = options
    
    def f_execute_sql(self,p_sql):
        instance = None
        result = '[SUCCESS]'
        try:
            print("[验证脚本]:\n"+p_sql+"\n\n")
            instance = self.o.execute_sql(p_sql)
        except:
            result = '[ERROR]'
        if instance:
            print(result,instance.get_logview_address())
        else:
            print(result)


def merge(list1,list2):
    v_new_list = []
    for item1 in list1:
        for item2 in list2:
            if item1.name == item2.name:
                if len(item1.comment) < len(item2.comment):
                    item1.comment = item2.comment
                v_new_list.append(item1)
                break
    return v_new_list


def makeZip(dirName,zipfileName): 
    """ 
    压缩文件夹 
    :param v_dirname: 目标文件夹路径 
    :param v_zipfilename: 压缩后的zip文件路径 
    :return: 
    """ 
    filelist = [] 
    if os.path.isfile(dirName): 
        filelist.append(dirName) 
    else: 
        for root, dirs, files in os.walk(dirName): 
            for name in files: 
                filelist.append(os.path.join(root,name)) 
    zf = zipfile.ZipFile(zipfileName,"w",zipfile.zlib.DEFLATED) 
    for tar in filelist: 
        arcname = tar[len(dirName):] 
        zf.write(tar,arcname) 
    zf.close()


def get_nodes(
    v_union_columns,v_table_list,v_union_table_comment,v_last_project_name,v_last_union_table_name
    ):
    v_column_str = ''
    v_column_with_type_str = ''
    v_column_with_comm_str = ''
    v_column_null_str = ''
    for v_column in v_union_columns:
        if v_column_str == '':
            v_column_str = v_column.name
            v_column_with_comm_str = v_column.name + " comment '" + v_column.comment + "'"
            if v_column.name != 'ds':
                v_column_with_type_str = v_column.name + " " + str(v_column.type) + " comment '" + v_column.comment + "'"
                v_column_null_str = 'null'
        else:
            v_column_str = v_column_str + ',' + v_column.name
            v_column_with_comm_str = v_column_with_comm_str + ',' + v_column.name + " comment '" + v_column.comment + "'"
            if v_column.name != 'ds':
                v_column_with_type_str = v_column_with_type_str + ',' + v_column.name + " " + str(v_column.type) + " comment '" + v_column.comment + "'"
                v_column_null_str = v_column_null_str + ',null'

    v_merge_script = f'''create or replace view {v_last_project_name}.v_{v_last_union_table_name}(
    {v_column_with_comm_str})
as'''
    v_table_name_in = ''
    for v_table_name in v_table_list:
        if v_table_name_in == '':
            v_table_name_in = "'" + v_table_name + "'"
            v_merge_script = v_merge_script + f'''
select  {v_column_str} from {v_last_project_name}.{v_table_name}
'''
        else:
            v_table_name_in = v_table_name_in + ",'" + v_table_name + "'"
            v_merge_script = v_merge_script + f'''union
select  {v_column_str} from {v_last_project_name}.{v_table_name}
'''
    v_merge_script = v_merge_script + f''';

drop table if exists {v_last_project_name}.{v_last_union_table_name};
create table if not exists {v_last_project_name}.{v_last_union_table_name} (
    {v_column_with_type_str})
comment '{v_union_table_comment}'
partitioned by (ds string comment 'yyyyMMdd')
stored as aliorc lifecycle 7;

insert  overwrite table {v_last_project_name}.{v_last_union_table_name} partition(ds='${{bizdate}}')
select  {v_column_null_str};
'''
    v_src_node_name = ""
    if v_last_project_name.endswith('_sit'):
        v_src_node_name = f"{v_last_project_name}_root"
    else:
        v_src_node_name = f"{v_last_project_name}.start_{v_last_union_table_name}"

    v_merge_node_content = f'''        <Node dmObjectType="NODE" dmObjectUuid="{uuid.uuid4()}" name="odpssql_merge_{v_last_union_table_name}" type="ODPS_SQL" cronExpress="00 00 00 * * ?" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253370736000000" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/view_merge/folderMaxCompute" isRoot="false" connection="odps_first" taskRerunTime="3" taskRerunInterval="120000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uuid.uuid4()}">
            <root>false</root>
            <Code><![CDATA[{v_merge_script}]]></Code>
            <Parameter><![CDATA[bizdate=$bizdate]]></Parameter>
            <Inputs>
                <Input dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_src_node_name}" parseType="1" uniqueKey="{uuid.uuid4()}"/>
            </Inputs>
            <Outputs>
                <Output dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_last_project_name}.odpssql_merge_{v_last_union_table_name}" parseType="1" uniqueKey="{uuid.uuid4()}"/>
            </Outputs>
        </Node>
'''
    v_virual_node_content = ''
    if v_last_project_name.endswith('_sit'):
        pass
    else:
        v_sql = f'''
select  a.node_project_name
        ,a.node_name
        ,uuid() as _uuid
from    adm_gp20dmp_prod.dws_fct_datalake_table_task_relation_df a
where   a.ds = max_pt('adm_gp20dmp_prod.dws_fct_datalake_table_task_relation_df')
        and a.is_end_node = 1
        and a.node_type = 0
        and a.start_effect_date < now()
        and a.end_effect_date > now()
        and a.project_name = '{v_last_project_name}'
        and a.table_name in ({v_table_name_in})
'''
        v_inputs_str = ''
        v_extra_str = ''
        with v_odps.o.execute_sql(v_sql).open_reader(tunnel=True,limit=False) as v_reader:
            for v_record in v_reader:
                v_input_str = f'            <Input dmObjectType="NODE_IO" dmObjectUuid="{v_record._uuid}" data="{v_record.node_project_name}.{v_record.node_name}" parseType="0" uniqueKey="{v_record._uuid}"/>'
                if v_inputs_str == '':
                    v_inputs_str = v_input_str
                    v_extra_str = f'--@extra_input={v_record.node_project_name}.{v_record.node_name}'
                else:
                    v_inputs_str = v_inputs_str + '\n' + v_input_str
                    v_extra_str = v_extra_str + '\n' + f'--@extra_input={v_record.node_project_name}.{v_record.node_name}'

        v_virual_node_content = f'''        <Node dmObjectType="NODE" dmObjectUuid="'{uuid.uuid4()}'" name="start_{v_last_union_table_name}" type="VIRTUAL" cronExpress="00 00 00 * * ?" startEffectDate="-28800000" isAutoParse="1" endEffectDate="253370736000000" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/view_merge/folderGeneral" isRoot="false" taskRerunTime="0" taskRerunInterval="0" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uuid.uuid4()}">
            <root>false</root>
            <Code><![CDATA[{v_extra_str}]]></Code>
            <Inputs>
{v_inputs_str}
            </Inputs>
            <Outputs>
                <Output dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_last_project_name}.start_{v_last_union_table_name}" parseType="1" uniqueKey="{uuid.uuid4()}"/>
            </Outputs>
        </Node>
'''
    return v_virual_node_content,v_merge_node_content


def generate_zip(
    v_root_name,v_last_project_name,v_virual_nodes,v_merge_nodes
    ):
    v_workflow_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
    <Workflow dmObjectType="WORKFLOW" dmObjectUuid="{uuid.uuid4()}" name="view_merge" scheduled="true" uniqueKey="{uuid.uuid4()}" version="V3">
    <Nodes>
{v_virual_nodes}
{v_merge_nodes}
    </Nodes>
</Workflow> 
'''
    v_project_xml = f'<Project dmObjectType="PROJECT" dmObjectUuid="{uuid.uuid4()}" name="{v_last_project_name}" owner="5254033026945094004" uniqueKey="{uuid.uuid4()}"/>'
    v_zip_name = v_last_project_name + '_' + v_root_name
    os.makedirs('./output/'+v_root_name+'/'+v_zip_name+'/src/workflows/BUSINESS_View_Merge',exist_ok=True)
    with open('./output/'+v_root_name+'/'+v_zip_name+'/project.xml','w',encoding='utf-8') as v_file:
        v_file.write(v_project_xml)
    with open('./output/'+v_root_name+'/'+v_zip_name+'/src/workflows/BUSINESS_View_Merge/workflow.xml','w',encoding='utf-8') as v_file:
        v_file.write(v_workflow_xml)
    v_file.close()
    makeZip('./output/'+v_root_name+'/'+v_zip_name,'./output/'+v_root_name+'/'+v_zip_name+'.zip')
    shutil.rmtree('./output/'+v_root_name+'/'+v_zip_name)


if __name__ == '__main__':
    # v_odps = my_odps.my_odps()
    v_odps = my_odps()
    v_df = pandas.read_excel('./input/合并视图模板.xlsx')
    v_exploded_table_list = []
    v_result_list = []
    v_root_name = time.strftime('%Y%m%d%H%M%S',time.localtime())

    for v_index,v_row in v_df.iterrows():
        v_exploded_table = Table(v_row['project_name'],v_row['exploded_table_name'],v_row['table_name'])
        v_exploded_table_list.append(v_exploded_table)
        v_table_num = v_index

    v_exploded_table_list.sort(key=lambda x:(x.project_name,x.union_table_name,x.exploded_table_name))
    
    v_union_table_comment = ''
    v_union_columns = []
    v_table_list = []
    v_last_project_name = ''
    v_last_union_table_name = ''

    for v_exploded_table in v_exploded_table_list:
        v_project_name = v_exploded_table.project_name
        v_union_table_name = v_exploded_table.union_table_name

        if (((v_project_name != v_last_project_name or v_union_table_name != v_last_union_table_name)
            and v_last_project_name != ''
            and v_last_union_table_name != '')):
            if (v_last_project_name == ''):
                v_last_project_name = v_project_name

            v_nodes = get_nodes(
                v_union_columns,v_table_list,v_union_table_comment,v_last_project_name,v_last_union_table_name
                )

            v_virual_node_content = ''
            v_merge_node_content = ''
            v_union_table_node = (v_last_project_name,v_nodes[0],v_nodes[1])
            v_result_list.append(v_union_table_node)
            v_union_table_comment = ''
            v_union_columns = []
            v_table_list = []

        v_table_name = v_exploded_table.exploded_table_name
        v_table_list.append(v_table_name)
        v_odps_table = v_odps.o.get_table(v_table_name,project=v_project_name)
        if (v_odps_table.comment not in v_union_table_comment):
            if v_union_table_comment == '':
                v_union_table_comment = v_odps_table.comment
            else:
                v_union_table_comment = v_union_table_comment + '+' + v_odps_table.comment

        v_odps_columns = v_odps_table.table_schema.columns
        if (v_union_columns == []):
            v_union_columns = v_odps_columns
        else:
            v_union_columns = merge(v_union_columns,v_odps_columns)
        
        v_last_project_name = v_project_name
        v_last_union_table_name = v_union_table_name

    v_nodes = get_nodes(
        v_union_columns,v_table_list,v_union_table_comment,v_last_project_name,v_last_union_table_name
        )

    v_union_table_node = (v_last_project_name,v_nodes[0],v_nodes[1])
    v_result_list.append(v_union_table_node)

    v_last_project_name = ''
    v_virual_nodes = ''
    v_merge_nodes = ''
    for v_result in v_result_list:
        v_project_name = v_result[0]
        v_virual_node_conent = v_result[1]
        v_merge_node_conent = v_result[2]
        if ((v_last_project_name != v_project_name and v_last_project_name != '')):
            if (v_last_project_name == ''):
                v_last_project_name = v_project_name
            generate_zip(v_root_name,v_last_project_name,v_virual_nodes,v_merge_nodes)
            v_virual_nodes = ''
            v_merge_nodes = ''

        v_virual_nodes = v_virual_node_conent if v_virual_nodes == '' else v_virual_nodes + '\n' + v_virual_node_conent
        v_merge_nodes = v_merge_node_conent if v_merge_nodes == '' else v_merge_nodes + '\n' + v_merge_node_conent
        v_last_project_name = v_project_name
    
    generate_zip(v_root_name,v_last_project_name,v_virual_nodes,v_merge_nodes)