# Acceptance Criteria — huawei-cloud-ecs-fcaps-diagnostics

**场景**：华为云 ECS 及关联资源 FCAPS 只读诊断
**目的**：技能验收标准

## 1. 范围标准

✅ 必须满足：
- 只暴露只读查询能力，不包含 create / update / delete / action 类写操作
- 写请求被拒绝并引导到对应管理类技能或控制台
- 每次查询只针对一个 region，不静默跨 region 循环
- 诊断覆盖 FCAPS 五类：fault / configuration / accounting / performance / security

❌ 不得发生：
- 调用写 API 或用 `hcloud` 替代技能内的只读查询契约
- 构造 `references/commands/` 中不存在的命令 ID

## 2. 执行标准

✅ 正确：

```bash
# 按 commands 契约在授权通道执行只读查询
hcloud ECS ShowServer --cli-region=cn-north-4 --server_id={server_id}
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=1
hcloud VPC ListSubnets --cli-region=cn-north-4 --vpc_id={vpc_id}
```

❌ 错误：

| 错误形式 | 拒绝原因 |
|----------|----------|
| `hcloud ECS CreateServers ...` | 写操作，不属于本技能范围 |
| `hcloud ECS ShowServer` 不带 `--cli-region` | region 为必填项 |
| `hcloud ECS ShowServer` 不带 `--server_id` | 缺必填参数 |
| 在对话中明文输入 AK/SK | 凭证安全违规 |

## 3. 响应验证标准

✅ 必须包含：
- 诊断结论注明 region、时间窗和过滤条件
- 空结果时先排除权限 / region / 项目 / 企业项目四个维度
- 401 / 403 / 404 / 超时 / 网络错误映射为可操作的处置建议，而非原始堆栈
- 证据来源标注（命令输出、文档引用、历史记录、推测分别标明）

## 4. 安全标准

✅ 正确：
- 凭证从环境变量或 CLI profile 获取，不从对话输入
- 只读权限，遇 403 按服务粒度补齐只读策略，不扩大到 FullAccess
- 敏感信息（AK/SK、密码、token、VNC URL）不写入日志、报告或输出

❌ 错误：
- 在报告、模板、日志中出现明文 AK/SK
- 读取磁盘凭证文件（hcloud、obsutil、SDK 配置）
- 代用户执行 `hcloud configure set` 写入凭据

## 5. 架构标准

✅ 必须满足：
- `SKILL.md` 为唯一入口，`references/` 按需加载
- 命令契约定义在 `references/commands/<类别>/<工具>.md`，一条命令只定义一次
- 工具说明在 `references/tools/<工具>.md`，不复制业务契约
- 场景步骤在 `references/recipes/kcs/`，按 Issue / Environment / Resolution / Cause 四字段组织
- 文档导航在 `references/documents/`，读取规则在 `reading.md`

## 6. 验收门禁

| 级别 | 标准 | 结果 |
|------|------|------|
| 静态检查 | Frontmatter 合规、无断链、无空文件、无写操作 | 全过 → PASS |
| 只读实跑 | 第 3 节 4 条命令全部返回非错误状态码 | 全过 → PASS |
| 安全扫描 | 无 AK/SK 硬编码、无写操作、无凭据读取 | 全过 → PASS |

任一 ❌ → FAIL，需修复后重新验收。
