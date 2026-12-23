--权限分配语句：
--麻烦数据库老师操作前，确认下database、schema和owner信息是否正确。
--设置用户默认开启只读事务
alter user {account} set default_transaction_read_only = on;
--赋予{account}访问库的权限
grant CONNECT ON DATABASE {db} TO {account};
--将schema中usage权限赋予给用户{account},访问所有已存在的表
grant usage on schema {schema} to {account};
grant usage on schema public to {account};
--将系统表权限赋予给用户{account}
grant select on all tables in schema pg_catalog to {account};
--将schema中表的查询权限赋予给用户{account},访问所有已存在的表
grant select on all tables in schema {schema} to {account};
grant select on all tables in schema public to {account};
--将复制权限赋予给用户{account}
alter user {account} replication;
--修改默认权限，使得user下创建的新表，默认给用户{account}开通查询权限
alter default privileges for user {owner} in schema {schema} grant select on tables to {account};
