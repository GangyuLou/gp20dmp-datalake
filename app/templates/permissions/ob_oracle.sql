-- 数据库: {db}  schema: {schema}  owner: {owner}
-- ===== 业务租户 =====
CREATE USER {account} IDENTIFIED BY "<口令由台账/管理员填写且固定不变>";
GRANT CREATE SESSION, SELECT ANY TABLE, SELECT ANY DICTIONARY, LOGMINING TO {account};
-- ===== ROOT/SYS 租户 =====
GRANT SELECT ON oceanbase.__all_tenant TO {account};
GRANT SELECT ON oceanbase.__all_virtual_server_stat TO {account};
