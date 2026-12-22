import datetime

def logger(v_level,v_content,v_result):
    v_timestamp = (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f'))[:-3]
    v_level_info = 'INFO ' if v_level == 0 else 'ERROR'
    print(f'==> {v_timestamp} | {v_level_info} | {v_content}  ...{v_result} ')
