# 验收标准（acceptance-criteria.md）

> 何时读：本技能发版或合入 PR 前的最终验收；评审人员核对技能包质量门槛时。逐项核对，全部通过方可提交。

## 结构验收

- [ ] 技能包仅含 `SKILL.md` 与 `references/`（本技能无 scripts / templates / demo 需求），不包含 README / INSTALL / LICENSE 等规范未要求的文件
- [ ] `references/` 齐备：`mcp-installation-guide.md`、`supabase-docs.md`、`iam-policies.md`、`verification-method.md`、`acceptance-criteria.md`，且 SKILL.md 引用表逐项标注"何时读"
- [ ] `iam-policies.md` 仅列只读 Action 与最小权限策略 JSON，并明确声明"本技能不调用云管理面写 API"的边界
- [ ] Frontmatter：`name` 与目录名一致、通过 `yaml.safe_load`、description ≤ 1024 字符、tags ≤ 5、frontmatter 不含 version 字段
- [ ] SKILL.md 英文正文 < 500 行；references 引用一律相对路径，并逐文件指明"何时读"
- [ ] 全部文件扩展名在白名单内；文件数与体积远低于上限

## 内容验收

- [ ] 概述含架构文字说明（Kong / PostgREST / GoTrue / Storage / Realtime 分层）与典型用例 ≥ 3 个
- [ ] 平台约束完整：RLS 身份谓词使用 `auth.uid()`（自定义授权 claims 用 `request.jwt.claims`）、无 Edge Functions、无 `ALTER SYSTEM`、`public.migrations` 禁止读写、PostgreSQL 17 `security_invoker`、Kong 约 60 秒超时、`execute_sql` 整批单事务
- [ ] 症状路由表覆盖：42501、空结果、prepared statement 冲突、新表 403、慢查询、服务级错误
- [ ] schema 五步流程（预检 / 审查 / 部署 / 授权暴露 / 查询确认）与硬性限制完整保留
- [ ] 用户管理工具名与运行时注册表一致（`list_auth_users` 为复数，其余单数）

## 安全验收（一票否决）

- [ ] 全包无 AK/SK 或密钥明文；service_role 密钥边界（仅服务端可信环境、禁止 `NEXT_PUBLIC_` 前缀变量进入浏览器）在 SKILL.md 安全章节完整声明
- [ ] 安全清单逐条可执行：认证与会话、API 密钥、RLS 与特权代码、存储、供应链
- [ ] 不出现"用户在对话中输入 AK/SK"的指引；MCP 接入参数全部通过带外配置
