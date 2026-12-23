CREATE USER IF NOT EXISTS '{account}'@'%' IDENTIFIED BY '<口令由台账/管理员填写且固定不变>';
GRANT SELECT, SHOW VIEW ON `{db}`.* TO '{account}'@'%';
FLUSH PRIVILEGES;
