import sys
sys.path.append('../common_utils')

from   logger import logger

import os
import datetime
import subprocess

import my_package
import my_package.get_req_files
import my_package.get_table_req_list
import my_package.generate_plan


if __name__ == '__main__':
    logger(0,'程序启动','成功')

    v_log_content = '生成本次版本唯一号'
    try:
        v_ver = datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')
        logger(0,v_log_content,'成功')
    except:
        logger(1,v_log_content,'失败')
    
    v_log_content = '读取配置文件'
    try:
        v_conf = my_package.conf()
        v_wps_et_path = v_conf.get_value(r'WPS_ET_PATH')
        v_source_path = v_conf.get_value(r'SOURCE_PATH')
        logger(0,v_log_content,'成功')
    except:
        logger(1,v_log_content,'失败')
    
    v_log_content = '获取本次版本所有需求文件'
    try:
        v_req_files_list = my_package.get_req_files.get_req_files(v_source_path)
        logger(0,v_log_content,f'成功。共获取需求文件 {len(v_req_files_list)} 个')
    except:
        logger(1,v_log_content,'失败')

    v_log_content = '解析所有需求文件'
    try:
        v_table_req_list = my_package.get_table_req_list.get_table_req_list(v_req_files_list)
        logger(0,v_log_content,f'成功。待入湖表共计 {len(v_table_req_list)} 张')
    except:
        logger(1,v_log_content,'失败')

    v_log_content = '生成数据入湖方案'
    try:
        my_package.generate_plan.generate_plan(v_table_req_list,v_ver,v_wps_et_path)
        logger(0,v_log_content,'成功')
    except:
        logger(1,v_log_content,'失败')

    try:
        subprocess.Popen([v_wps_et_path,os.getcwd()+f'/output/!方案设计_{v_ver}.xlsx'])
    except FileNotFoundError:
        print("未找到WPS表格程序，请检查路径是否正确。")
    except Exception as e:
        print(f"发生未知错误：{e}")

    logger(0,'程序结束','ByeBye')