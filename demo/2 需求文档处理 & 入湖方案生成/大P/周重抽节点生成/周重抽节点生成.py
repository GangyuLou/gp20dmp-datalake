# coding=utf-8

import sys
sys.path.append('../common_utils')

import my_odps
import my_zip
import re

import uuid
import time
import os
import shutil


def get_columns(v_odps,v_project_name,v_table_name):
    if v_odps.o.exist_table(v_table_name,project=v_project_name) == False:
        return None
    v_odps_table = v_odps.o.get_table(v_table_name,project=v_project_name)
    v_odps_tab_columns =  v_odps_table.schema.columns
    return v_odps_tab_columns


def get_workflow_content(v_odps,v_item):
    v_project_name = v_item[0]
    v_table_name = v_item[1]
    v_source_schema_name = v_item[2]
    v_source_table_name = v_item[3]
    v_database_source_name = v_item[4]
    v_odps_columns = get_columns(v_odps,v_project_name,v_table_name)
    v_column_str = ''

    for v_column in v_odps_columns:
        if v_column.name != 'ds':
          v_column_str = r'\"'+v_column.name+r'\"' if v_column_str == '' else v_column_str+','+r'\"'+v_column.name+r'\"'
    
    v_database_type = ''
    if v_database_source_name.endswith('_ms'):
        v_database_type = 'mysql'
    elif v_database_source_name.startswith('ods_'):
        v_database_type = 'oracle'
    elif v_database_source_name.startswith('ob_'):
        v_database_type = 'apsaradb_for_oceanbase'
    elif v_database_source_name.startswith('dm_'):
        v_database_type = "DM"
    elif v_database_source_name.startswith('td_'):
        v_database_type = "postgresql"
    elif v_database_source_name.startswith('pg_'):
        v_database_type = "postgresql"
    elif v_database_source_name.startswith('gs_'):
        v_database_type = "postgresql"

    v_workflow_content = f'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<Workflow dmObjectType="WORKFLOW" dmObjectUuid="{uuid.uuid4()}" name="周重抽_{v_table_name}" scheduled="true" uniqueKey="{uuid.uuid4()}" version="V3">
  <Nodes>
    <Node dmObjectType="NODE" dmObjectUuid="{uuid.uuid4()}" name="mc_di_{v_table_name}__week" type="DI" cronExpress="00 00 17 ? * 6" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253402185600000" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" diResourceGroup="d5f2fa03a1ba435b9a534ef4c3617868" diResourceGroupName="oneclick_prod_datax_sync" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/周重抽_{v_table_name}/folderDi" isRoot="false" taskRerunTime="10" taskRerunInterval="600000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uuid.uuid4()}">
      <root>false</root>
      <Code><![CDATA[{{\&quot;extend\&quot;:{{\&quot;mode\&quot;:\&quot;wizard\&quot;,\&quot;resourceGroup\&quot;:\&quot;d5f2fa03a1ba435b9a534ef4c3617868\&quot;}},\&quot;transform\&quot;:false,\&quot;type\&quot;:\&quot;job\&quot;,\&quot;version\&quot;:\&quot;2.0\&quot;,\&quot;steps\&quot;:[{{\&quot;stepType\&quot;:\&quot;{v_database_type}\&quot;,\&quot;copies\&quot;:1,\&quot;parameter\&quot;:{{\&quot;envType\&quot;:0,\&quot;datasource\&quot;:\&quot;{v_database_source_name}\&quot;,\&quot;column\&quot;:[{v_column_str.upper()}],\&quot;where\&quot;:\&quot;\&quot;,\&quot;splitPk\&quot;:\&quot;\&quot;,\&quot;table\&quot;:\&quot;{v_source_schema_name}.{v_source_table_name}\&quot;}},\&quot;name\&quot;:\&quot;Reader\&quot;,\&quot;gui\&quot;:{{\&quot;x\&quot;:100,\&quot;y\&quot;:100}},\&quot;category\&quot;:\&quot;reader\&quot;}},{{\&quot;stepType\&quot;:\&quot;odps\&quot;,\&quot;copies\&quot;:1,\&quot;parameter\&quot;:{{\&quot;partition\&quot;:\&quot;ds=${{d2}}\&quot;,\&quot;truncate\&quot;:true,\&quot;envType\&quot;:0,\&quot;datasource\&quot;:\&quot;odps_first\&quot;,\&quot;column\&quot;:[{v_column_str}],\&quot;emptyAsNull\&quot;:false,\&quot;table\&quot;:\&quot;{v_table_name}\&quot;}},\&quot;name\&quot;:\&quot;Writer\&quot;,\&quot;gui\&quot;:{{\&quot;x\&quot;:100,\&quot;y\&quot;:200}},\&quot;category\&quot;:\&quot;writer\&quot;}},{{\&quot;copies\&quot;:1,\&quot;parameter\&quot;:{{\&quot;nodes\&quot;:[],\&quot;edges\&quot;:[],\&quot;groups\&quot;:[],\&quot;version\&quot;:\&quot;2.0\&quot;}},\&quot;name\&quot;:\&quot;Processor\&quot;,\&quot;gui\&quot;:{{\&quot;x\&quot;:100,\&quot;y\&quot;:300}},\&quot;category\&quot;:\&quot;processor\&quot;}}],\&quot;order\&quot;:{{\&quot;hops\&quot;:[{{\&quot;from\&quot;:\&quot;Reader\&quot;,\&quot;gui\&quot;:{{\&quot;sourceAnchor\&quot;:1,\&quot;targetAnchor\&quot;:0}},\&quot;to\&quot;:\&quot;Writer\&quot;}}]}},\&quot;setting\&quot;:{{\&quot;errorLimit\&quot;:{{\&quot;record\&quot;:\&quot;\&quot;}},\&quot;locale\&quot;:\&quot;zh_CN\&quot;,\&quot;speed\&quot;:{{\&quot;throttle\&quot;:false,\&quot;concurrent\&quot;:2}}}}}}]]></Code>
      <Parameter><![CDATA[bizdate=$bizdate d2=${{yyyymmdd-1}}]]></Parameter>
      <Inputs>
        <Input dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_project_name}_root" parseType="1" uniqueKey="{uuid.uuid4()}"/>
      </Inputs>
      <Outputs>
        <Output dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_project_name}.mc_di_{v_table_name}__week" parseType="1" uniqueKey="{uuid.uuid4()}"/>
      </Outputs>
    </Node>
    <Node dmObjectType="NODE" dmObjectUuid="{uuid.uuid4()}" name="pymerge_{v_table_name}__week" type="PYODPS3" cronExpress="00 00 17 ? * 6" startEffectDate="-28800000" isAutoParse="1" endEffectDate="253402185600000" resourceGroup="dd0d225d17644e1d943d9585b5bd6f4c" resourceGroupName="oneclick_prod_datax_schedule" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/周重抽_{v_table_name}/folderMaxCompute" isRoot="false" connection="odps_first" taskRerunTime="10" taskRerunInterval="600000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uuid.uuid4()}">
      <root>false</root>
      <Code><![CDATA[##@resource_reference{{\"pymerge_common__week.py\"}}
import sys
import os

sys.path.append(os.path.dirname(os.path.abspath('pymerge_common__week.py')))

from pymerge_common__week import pymerge


if __name__ == '__main__':
    pymerge(args['project_name'],args['table_name'])]]></Code>
      <Parameter><![CDATA[project_name={v_project_name} table_name={v_table_name}]]></Parameter>
      <Inputs>
        <Input dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_project_name}.mc_di_{v_table_name}__week" parseType="1" uniqueKey="{uuid.uuid4()}"/>
      </Inputs>
      <Outputs>
        <Output dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_project_name}.pymerge_{v_table_name}__week" parseType="1" uniqueKey="{uuid.uuid4()}"/>
      </Outputs>
    </Node>
    <Node dmObjectType="NODE" dmObjectUuid="{uuid.uuid4()}" name="周重抽ok_{v_table_name}" type="VIRTUAL" cronExpress="00 00 17 * * ?" startEffectDate="-28800000" isAutoParse="0" endEffectDate="253402185600000" resourceGroup="sys_default" resourceGroupName="Default Group" startRightNow="false" rerunMode="ALL_ALLOWED" pauseSchedule="false" useType="SCHEDULED" folder="业务流程/周重抽_{v_table_name}/folderGeneral" isRoot="false" taskRerunTime="10" taskRerunInterval="600000" dependentType="0" cycleType="0" extraConfig="{{&quot;ignoreBranchConditionSkip&quot;:false}}" uniqueKey="{uuid.uuid4()}">
      <root>false</root>
      <Inputs>
        <Input dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_project_name}.pymerge_{v_table_name}__week" parseType="1" uniqueKey="{uuid.uuid4()}"/>
      </Inputs>
      <Outputs>
        <Output dmObjectType="NODE_IO" dmObjectUuid="{uuid.uuid4()}" data="{v_project_name}.周重抽ok_{v_table_name}" parseType="1" uniqueKey="{uuid.uuid4()}"/>
      </Outputs>
    </Node>
  </Nodes>
</Workflow>'''

    return v_workflow_content


def generate_zip(v_project_name,v_ver):
    v_project_xml = f'<Project dmObjectType="PROJECT" dmObjectUuid="{uuid.uuid4()}" name="{v_project_name}" owner="5254033026945094004" uniqueKey="{uuid.uuid4()}"/>'
    with open(f'./output/{v_project_name}_{v_ver}/project.xml','w',encoding='utf-8') as v_file:
        v_file.write(v_project_xml)
    my_zip.makeZip(f'./output/{v_project_name}_{v_ver}',f'./output/{v_project_name}_{v_ver}.zip')
    shutil.rmtree(f'./output/{v_project_name}_{v_ver}')


if __name__ == '__main__':
    v_ver = time.strftime('%Y%m%d%H%M%S',time.localtime())
    v_odps = my_odps.my_odps()

    v_item_list = []
    with open('./input/table_list.txt') as v_input_file:
        v_lines = v_input_file.readlines()
        v_line_pattern = r'^[^\.]+\.[^\.]+ [^\.]+\.[^\.]+ [^\.]+$'
        for v_line in v_lines:
            v_line = v_line.replace('\r','').replace('\n','')
            if v_line.strip().startswith('#'):
                continue
            v_result = re.match(v_line_pattern,v_line)
            if v_result == None:
                print(f'{v_line} 缺失信息项。')
                continue
            v_project_name = v_line.split(r' ')[0].split('.')[0]
            v_table_name = v_line.split(r' ')[0].split('.')[1]
            v_source_schema_name = v_line.split(r' ')[1].split('.')[0]
            v_source_table_name = v_line.split(r' ')[1].split('.')[1]
            v_database_source_name = v_line.split(r' ')[2]
            v_item_list.append((v_project_name,v_table_name,v_source_schema_name,v_source_table_name,v_database_source_name))

    v_item_list.sort(key=lambda x:(x[0],x[1]))

    v_project_name = ''
    v_last_project_name = ''
    for v_item in v_item_list:
        v_project_name = v_item[0]
        if (v_last_project_name != v_project_name and v_last_project_name != ''):
            generate_zip(v_last_project_name,v_ver)

        v_workflow_content = get_workflow_content(v_odps,v_item)
        v_workflow_path = f'./output/{v_item[0]}_{v_ver}/src/workflows/BUSINESS_周重抽_{v_item[1]}'
        os.makedirs(v_workflow_path,exist_ok=True)
        with open(f'{v_workflow_path}/workflow.xml','w',encoding='utf-8') as v_file:
            v_file.write(v_workflow_content)
        v_last_project_name = v_project_name
    
    generate_zip(v_last_project_name,v_ver)
