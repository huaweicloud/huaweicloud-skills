# 文档查询策略（supabase-docs.md）

> 何时读：实现平台功能前、核对组件行为时，或在平台升级前查阅变更记录时。

## 查询优先级（按顺序）

1. 本技能 references 文档与 PostgreSQL 官方文档：`https://www.postgresql.org/docs/current/`
2. 在 supabase.com 文档页 URL 后追加 `.md` 后缀，直接获取 Markdown 源文档（例如 `https://supabase.com/docs/guides/api.md`）。该方式对 PostgREST、GoTrue、Realtime、Storage 组件行为有效；其中 Dashboard 操作与云平台专属内容不适用于本平台，应忽略。
3. 网络搜索。

## 平台升级检查

涉及平台升级时，查阅 `https://supabase.com/changelog.md` 中 self-hosted 条目（Supabase 官方对 OSS 栈发布通道的命名，托管平台跟随该通道），重点关注网关与 PostgreSQL 大版本变更；升级前后使用 `select version()` 与 `pg_extension` 实测核对，组件版本以平台内实测为准。

## RLS 通用规则

行级安全通用语义查阅 PostgreSQL 官方文档：`https://www.postgresql.org/docs/current/ddl-rowsecurity.html`。RLS 身份谓词可直接采用 supabase.com 文档的 `auth.uid()` 写法；读取自定义授权 claims（如 `app_metadata`）时用 `request.jwt.claims`。本平台差异见 SKILL.md。

## 版权与出处

本技能派生自 supabase/agent-skills（`https://github.com/supabase/agent-skills`，基线 commit `c9be0e9`，MIT 许可证），已针对华为云 RDS 全托管 Supabase 平台适配，并按 MIT 许可证分发。
