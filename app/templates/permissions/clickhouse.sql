-- 数据库: {db}  schema: {schema}  owner: {owner}
CREATE USER IF NOT EXISTS {account} IDENTIFIED WITH sha256_password BY '<口令由台账/管理员填写且固定不变>';
GRANT SELECT ON {db}.* TO {account};
