-- 数据库: {db}  schema: {schema}  owner: {owner}
ALTER ROLE {account} SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE {db} TO {account};
GRANT USAGE ON SCHEMA {schema} TO {account};
GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {account};
ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT SELECT ON TABLES TO {account};
