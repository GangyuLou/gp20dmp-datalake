class table_req:
    def __init__(self):
        self.req_no = ''
        self.system_name = ''
        self.system_abbr_name = ''
        self.environment = -1 # 1-仅接入生产；2-仅接入测试；3-生产测试都接入
        self.method = ''
        self.source_database_type = ''
        self.source_database_name = ''
        self.source_schema_name = ''
        self.source_table_name = ''
        self.logical_primary_key_column_name = ''
        self.time_column_name = ''
        self.main_address_prod = ''
        self.slave_address_prod = ''
        self.source_database_name_sit = ''
        self.source_schema_name_sit = ''
        self.address_sit = ''
        self.req_submitter = ''
        self.remark = ''

    def get_req_no(self):
        return self.req_no

    def get_system_name(self):
        return self.system_name

    def get_system_abbr_name(self):
        return self.system_abbr_name

    def get_environment(self):
        return self.environment

    def get_method(self):
        return self.method

    def get_source_database_type(self):
        return self.source_database_type

    def get_source_database_name(self):
        return self.source_database_name

    def get_source_schema_name(self):
        return self.source_schema_name

    def get_source_table_name(self):
        return self.source_table_name

    def get_logical_primary_key_column_name(self):
        return self.logical_primary_key_column_name

    def get_time_column_name(self):
        return self.time_column_name

    def get_main_address_prod(self):
        return self.main_address_prod

    def get_slave_address_prod(self):
        return self.slave_address_prod

    def get_source_database_name_sit(self):
        return self.source_database_name_sit

    def get_source_schema_name_sit(self):
        return self.source_schema_name_sit

    def get_address_sit(self):
        return self.address_sit

    def get_req_submitter(self):
        return self.req_submitter

    def get_remark(self):
        return self.remark

    def set_req_no(self,req_no):
        self.req_no = req_no

    def set_system_name(self,system_name):
        self.system_name = system_name

    def set_system_abbr_name(self,system_abbr_name):
        self.system_abbr_name = system_abbr_name

    def set_environment(self,environment):
        self.environment = environment

    def set_method(self,method):
        self.method = method

    def set_source_database_type(self,source_database_type):
        self.source_database_type = source_database_type

    def set_source_database_name(self,source_database_name):
        self.source_database_name = source_database_name

    def set_source_schema_name(self,source_schema_name):
        self.source_schema_name = source_schema_name

    def set_source_table_name(self,source_table_name):
        self.source_table_name = source_table_name

    def set_logical_primary_key_column_name(self,logical_primary_key_column_name):
        self.logical_primary_key_column_name = logical_primary_key_column_name

    def set_time_column_name(self,time_column_name):
        self.time_column_name = time_column_name

    def set_main_address_prod(self,main_address_prod):
        self.main_address_prod = main_address_prod

    def set_slave_address_prod(self,slave_address_prod):
        self.slave_address_prod = slave_address_prod

    def set_source_database_name_sit(self,source_database_name_sit):
        self.source_database_name_sit = source_database_name_sit

    def set_source_schema_name_sit(self,source_schema_name_sit):
        self.source_schema_name_sit = source_schema_name_sit

    def set_address_sit(self,address_sit):
        self.address_sit = address_sit

    def set_req_submitter(self,req_submitter):
        self.req_submitter = req_submitter
        
    def set_remark(self,remark):
        self.remark = remark

    def display(self):
        print(self.req_no + '\t'
            + self.system_abbr_name + '\t'
            + self.system_abbr_name + '\t'
            + self.source_database_type + '\t'
            + self.source_database_name + '\t'
            + self.source_schema_name + '\t'
            + self.source_table_name + '\t'
            + self.time_column_name + '\t'
            + self.remark)