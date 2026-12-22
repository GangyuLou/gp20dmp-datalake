import sys
sys.path.append('../common_utils')

from   logger import logger

import os
import re


def get_req_files(path):
    v_req_files_list = []
    for v_root,v_dirs,v_files in os.walk(path):
        for v_file in v_files:
            v_pattern = r'(?i)^([a-z0-9]+\-\d{6}\-\d{3})_Fr[^\-]+\.xls[x]{0,1}$'
            v_result = re.match(v_pattern,v_file)
            if v_result == None:
                continue
            v_req_no = re.compile(v_pattern).search(v_file).group(1)
            v_req_files_list.append((v_req_no,os.path.join(v_root,v_file)))
            if len(v_file)%2 != 0:
                v_file = v_file + ' '
            logger(0,f'读取到{v_file}','成功')

    return v_req_files_list