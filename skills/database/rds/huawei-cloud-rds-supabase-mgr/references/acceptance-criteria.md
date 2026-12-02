# 验收标准（acceptance-criteria.md）

> 何时读：技能包发版、合入 PR 前的最终验收；评审者核对 MCP 型技能质量门槛时。

## 1. 概述

本清单针对 **MCP 型技能**（Agent 经 MCP 协议调用工具服务器 `mcp-huaweicloud-rds-supabase-mgr`，非 KooCLI/CLI 型）的验收标准。逐项核对，全部通过才可发版。

## 2. 结构验收

- [ ] SKILL.md 与 references 四件套齐全：cli-installation-guide.md、iam-policies.md、verification-method.md、acceptance-criteria.md；另具备 mcp-installation-guide.md、local-requests.md、tool-catalog.md、11 个场景 playbook（creation-new / creation-existing / creation-arrangement / public-access / obs-storage / auth-login / access-info-keys / routine-changes / orders / deletion / residual-cleanup）与 acceptance-cases.md
- [ ] 目录位于 `skills/database/rds/huawei-cloud-rds-supabase-mgr/`，包目录名 = frontmatter `name`
- [ ] Frontmatter 通过 `yaml.safe_load`；description ≤ 1024 字符；tags ≤ 5
- [ ] SKILL.md < 500 行、英文正文
- [ ] 技能包文件数 ≤ 40，全部扩展名在白名单内
- [ ] 对 references 的引用为相对路径、一级深度（`references/<file>.md`，不越出技能包目录），且逐文件指明「何时读」

## 3. 内容验收

- [ ] 正文章节按规范 11 节顺序（概述/安全硬约束/前置条件/工作流/核心命令/参数确认/输出格式/验证方法/最佳实践/参考文档/注意事项）
- [ ] description 遵循四原则：祈使句、意图优先、明确边界（含「不适用于」）、触发词中英文覆盖
- [ ] 概述含架构文字说明 + 典型用例
- [ ] 写操作场景体现核心设计模式：两段式（confirm=false 预览 → 用户明确同意 → confirm=true + plan_id）、防跳步（user-only 未确认即停）、只读起步、双输出（JSON 信封 + 人类可读摘要）

## 4. 安全验收（MUST，一票否决）

- [ ] 全包 grep 无 AK/SK/密码明文；凭证一律环境变量带外配置
- [ ] 项目级注册与项目文件不含凭据——凭据一律用户级环境注入（分层规则见 [MCP 服务器安装指南](mcp-installation-guide.md) 第 1 节；动态安装默认项目级注册到会话项目）
- [ ] 文档/示例中不出现「用户在对话中输入 AK/SK」的指引
- [ ] 敏感字段（应用密码/数据库密码/存储 AK/SK/SMTP 密码/GitHub client secret）一律 `request_ref` 别名，明文不入对话、不入审计
- [ ] Key 值只经 `deliver_supabase_api_key` 落受保护本地文件（独占创建 0600、每别名一个新文件），永不进对话
- [ ] 写操作全部两段式（confirm=false 预览 → 用户明确同意 → confirm=true + plan_id）
- [ ] 计费类决策 user-only：EIP 计费方式与带宽大小、订单支付——不代选、不默认
- [ ] unknown 结果防重放（查任务与本地执行记录，禁止盲目重试）
- [ ] 0.0.0.0/0：规则工具拒收（入/出方向均拒）；创建 `public_access_cidr=open` 与事后放行均须用户明确确认；事后放行是唯一 Agent 侧 KooCLI 例外

## 5. MCP 工程侧验收（配套服务器）

- [ ] 58 工具逐一带 `@guard(risk=...)` 声明（READ/WRITE/DANGEROUS）
- [ ] 只读模式 `HUAWEICLOUD_MCP_READ_ONLY` 生效（true 时拦截全部 WRITE/DANGEROUS 工具）
- [ ] 输出脱敏不可关
- [ ] 审计 JSONL 完整（含被拦截调用）
- [ ] 两段式计划与本地执行记录持久化（`HUAWEICLOUD_MCP_RDS_SUPABASE_MGR_STATE_FILE` 指向的 SQLite，跨重启保持同一记录）
- [ ] 风险分级以运行时 `tools/list` 声明为准（服务端 README 工具表若有出入，以运行时为准）

## 6. 验收执行顺序

1. 结构验收（机械检查：yaml 解析、行数、文件数、扩展名、grep 扫描）
2. 内容验收（人工对照章节与模式）
3. 安全验收（一票否决项）
4. MCP 工程侧验收 + verification-method.md 三级验证全链跑通

## 7. ✅/❌ 正误对比

- ✅ 验收记录附证据（命令输出、测试报告编号、审计日志样例）
- ❌ 「工具都注册了就算过」——注册 ≠ 两段式/脱敏/防重放行为正确
- ❌ 用生产实例做破坏性验收（应使用专用测试实例或仅 READ 工具）
