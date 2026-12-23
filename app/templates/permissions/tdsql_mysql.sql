-- 数据库: {db}  schema: {schema}  owner: {owner}
CREATE USER IF NOT EXISTS '{account}'@'%' IDENTIFIED BY '<口令由台账/管理员填写且固定不变>';
GRANT SELECT, SHOW VIEW ON `{db}`.* TO '{account}'@'%';
-- 提示：DBbridge IP 29.23.113.107 需加入白名单（分布式实例加 CN+DN，集中式实例加 DN）
FLUSH PRIVILEGES;
