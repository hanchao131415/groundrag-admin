# API 设计规范

## RESTful API 设计原则
- 使用名词复数形式表示资源：GET /api/v1/users
- HTTP 方法语义：GET 查询、POST 创建、PUT 更新、DELETE 删除
- 统一响应格式：{ code, msg, data }
- 分页参数：page（从 1 开始）、page_size（默认 20，最大 100）

## 认证与授权
- 使用 JWT Bearer Token 认证
- Authorization 头格式：Bearer {token}
- Token 过期时间可配置，默认 60 分钟
- API 权限通过角色-API 关联表控制

## 错误码规范
- 200：成功
- 400：参数校验失败
- 401：未认证
- 403：无权限
- 404：资源不存在
- 409：资源冲突（如重复创建）
- 500：服务器内部错误
- 503：服务不可用
