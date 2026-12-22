class conf:
    def __init__(self):
        self.args = {}
        with open(r'./conf/config','r') as v_config_file:
            v_lines = v_config_file.readlines()
            for v_line in v_lines:
                if v_line.startswith('#'):
                    continue
                else:
                    v_key = v_line.split('=')[0]
                    v_value = v_line.split('=')[1].replace('\r','').replace('\n','')
                    self.args[v_key] = v_value

    def get_value(self,key):
        return self.args[key]

    def set_value(self,key,value):
        self.args[key] = value
