from odps import ODPS
from odps import options


class my_odps:
    def __init__(self):
        self.o = ODPS(
            "VCDrGVVuBW4ux6r7"
            ,"H39efxtKHkzumw3TvZ1BYs7jn6vk99"
            ,"cdm_gp20dmp_pub"
            ,"http://30.38.7.139/odps/api")
        options.sql.settings = {'odps.sql.hive.compatible':'true','odps.sql.submit.mode':'script'}
        options.tunnel.endpoint = 'http://30.38.7.139/tunnel'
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