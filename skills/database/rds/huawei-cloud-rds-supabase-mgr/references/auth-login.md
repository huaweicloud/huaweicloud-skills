# 场景六：认证、登录与增强

> 何时读：路由表命中"登录/认证/SMTP/GitHub OAuth"意图时读本手册。字段级契约（顶层八选一、值不得为空、省略=不变、关闭只传开关）见 [本地请求与字段契约](local-requests.md)。

**触发**：用户要开/关用户注册与匿名访问，配置邮箱登录（SMTP）、GitHub OAuth 登录或确认邮件模板。`update_supabase_auth_flags`/`update_supabase_auth_config` 为 WRITE 级、`show_supabase_auth_config` 为 READ 级，风险以运行时声明为准（[工具全表](tool-catalog.md)）。

## 操作表

| 步骤 | 工具 | 关键参数 | 校验点 |
|---|---|---|---|
| 1. 基线 | `show_supabase_auth_config` | application_id | 空串=未配置；作为更新对照基准 |
| 2. 开关 | `update_supabase_auth_flags` | enable_account_sign_up / enable_anonymous_users | 只改传入的开关；先评估匿名暴露面 |
| 3. 邮箱登录 | `update_supabase_auth_config` | 请求文件别名（smtp_config 等） | SMTP 密码只入文件；端口常见 465/587；确认邮件模板是唯一可自定义模板 |
| 4. GitHub 登录 | `update_supabase_auth_config` | 请求文件别名（github_oauth_provider） | Client ID 非秘密可对话收；Client Secret 只入文件；回调地址与 GitHub App 一致；`https` 回调前提是应用已开 SSL（证书获取三路径见场景一第 1 步④） |
| 5. 回查 | `show_supabase_auth_config` | application_id | 配置生效；空串仍未配置 |

## 注册与匿名开关

`update_supabase_auth_flags`（enable_account_sign_up / enable_anonymous_users）：只改传入的开关，省略=不变；动手前先评估匿名访问的暴露面。

## 邮箱登录（SMTP）

- 对话里只收非秘密项：SMTP 服务器/端口/用户名、发件人邮箱与名称、注册即确认还是发确认邮件、确认邮件主题与链接；端口常见 465/587。
- **SMTP 密码（QQ/163 等为授权码）是秘密**：只写本地请求文件 → `update_supabase_auth_config` 预览 → 确认 → 查任务 → 回查；smtp_config 子字段契约（端口 1-65535、发送频率非负整数等）见 [本地请求与字段契约](local-requests.md)。
- 关闭邮箱登录只传 `{"enable_email_sign_up": false}`，不带其他字段。
- 确认邮件模板是唯一可自定义模板：当前仅支持 `mailer_confirmation`（subject 和/或 url，至少一项）；查询侧能看到六种模板，但只有确认邮件模板可改——引导时不要承诺改其他五种。

## GitHub OAuth 登录

- 指导用户先在 GitHub 开发者设置建 OAuth App 取 Client ID（非秘密，对话可收）；**Client Secret 是秘密**，只写本地请求文件。
- 回调地址按应用访问地址拼装（如 `https://<EIP>:8443/callback`）且须与 GitHub App 内配置一致——`https` 回调的前提是应用已开 SSL，证书获取三路径见场景一第 1 步④（[从零创建](creation-new.md)），详述见[公网开通](public-access.md)。
- 关闭 GitHub 登录只传 `{"enable_github": false}`——禁用可能连带清空该方式配置。
- 同两段式提交：预览 → 确认 → 查任务 → 回查。

## 字段与关闭语义

`update_supabase_auth_config` 顶层八选一或多选，全部可选但**值不得为空**；省略=不变，没有"传空值清空"；关闭某个登录方式只传关闭开关，不带其他字段。秘密字段（smtp_pwd、oauth_client_secret）只经请求文件别名引用，预览自动脱敏。

## 验证分级

- **任务层**：`show_operation_job_status` 跟踪至终态；
- **配置层**：`show_supabase_auth_config` 回查生效（空串仍未配置）；
- **业务层**：真实发送一封测试邮件、实际执行一次 GitHub 登录流程才算业务验证。
- **保存成功（任务+回查）不等于业务可用**——报告保存结果及未做的连接验证，不宣称 SMTP/GitHub 登录一定可用，未验证项如实标注；分级验证体系见[验证方法](verification-method.md)。
