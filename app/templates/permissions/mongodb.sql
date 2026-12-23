// 数据库: {db}  schema: {schema}  owner: {owner}
use {db};
db.createUser({{
  user: "{account}",
  pwd: "<口令由台账/管理员填写且固定不变>",
  roles: [{{ role: "read", db: "{db}" }}]
}});
