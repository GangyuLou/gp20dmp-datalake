from odps import ODPS
from odps import options
from odps.errors import NoSuchObject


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

    def project_exists(self, project_name:str):
        return self.o.exist_project(project_name.lower())
