-- 数据库: {db}  schema: {schema}  owner: {owner}
GRANT CONNECT ON DATABASE TO USER {account};
GRANT SELECT ON TABLE {schema}.* TO USER {account};
