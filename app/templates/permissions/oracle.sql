-- 数据库: {db}  schema: {schema}  owner: {owner}
CREATE USER {account} IDENTIFIED BY "<口令由台账/管理员填写且固定不变>";
GRANT CREATE SESSION TO {account};
GRANT SELECT ANY TABLE TO {account};
GRANT SELECT ANY DICTIONARY TO {account};
GRANT LOGMINING TO {account};
-- 需开启归档日志、补充日志：ALTER DATABASE ADD SUPPLEMENTAL LOG DATA; 并确认 redo 日志切换
ALTER USER {account} QUOTA UNLIMITED ON USERS;
