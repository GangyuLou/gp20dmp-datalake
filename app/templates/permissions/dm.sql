-- 数据库: {db}  schema: {schema}  owner: {owner}
CREATE USER {account} IDENTIFIED BY "<口令由台账/管理员填写且固定不变>";
GRANT CREATE SESSION TO {account};
GRANT SELECT ANY TABLE TO {account};
GRANT SELECT ANY DICTIONARY TO {account};
