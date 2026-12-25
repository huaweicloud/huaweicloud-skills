# Verification Method — huawei-cloud-ecs-fcaps-diagnostics

如何验证 `huawei-cloud-ecs-fcaps-diagnostics`：先做无需凭据的静态检查，
再做只读实跑。本技能只包含只读查询契约，以下所有实跑步骤均为只读。

## 1. 静态验证（无需凭据、无需网络）

| 检查项 | 方法 | 期望 |
|--------|------|------|
| Frontmatter | 确认 `SKILL.md` 以 `---` 开头结尾，含 `name`、`description` | 字段齐全，`name` 与目录名一致 |
| 相对链接 | 逐个核对 `SKILL.md` 与 `references/` 内的相对路径 | 全部可解析，无断链 |
| 空文件 | 检查 `references/` 下所有文件 | 无 0 字节文件 |
| 文件名 | 检查新增文件名 | kebab-case |
| 写操作 | 全文检索 `hcloud` 调用 | 无 Create / Update / Delete / Action 类写操作 |

相对链接核对示例：

```bash
grep -rhoE '\]\(([^)]+\.md)\)' skills/computing/ecs/huawei-cloud-ecs-fcaps-diagnostics \
  | sed 's/^](//; s/)$//' | sort -u
```

## 2. 环境自检（需要 KooCLI）

```bash
hcloud version
hcloud configure list
```

期望：`hcloud version` 输出版本号；`hcloud configure list` 至少有一个可用 profile。
无 profile 时提示用户自行 `hcloud configure init`，本技能不写入凭据。

## 3. 只读实跑验证

按依赖顺序逐级验证，前一步失败则不继续：

```bash
# 1) 区域与凭据是否生效
hcloud ECS ListServersDetails --cli-region=cn-north-4 --limit=1

# 2) 单实例详情
hcloud ECS ShowServer --cli-region=cn-north-4 --server_id={server_id}

# 3) 网络面
hcloud VPC ListSubnets --cli-region=cn-north-4 --vpc_id={vpc_id}

# 4) 审计与日志
hcloud CTS ListTraces/v3 --cli-region=cn-north-4 --trace_type=system
hcloud LTS ListLogGroup --cli-region=cn-north-4
```

每一步记录：调用时间、命令、关键响应字段、状态码。

## 4. 失败行为

| 现象 | 判定 | 处理 |
|------|------|------|
| `command not found` | 未安装 KooCLI | 指向 `references/cli-installation-guide.md`，停止实跑 |
| `401` / 凭据无效 | 认证失败 | 提示用户自行重新配置凭据 |
| `403` / `not authorized` | 权限不足 | 按 `references/iam-policies.md` 补齐只读策略 |
| `APIGW.0301` | 鉴权失败 | 同 403 处理 |
| 连接超时 | region 或网络通道异常 | 核对 `--cli-region` 与出口网络 |
| 空结果 | 范围或权限问题 | 先查权限与 region，再判断资源是否确实不存在 |

## 5. 结果判读

- 只读查询返回空集时，先排除 region、项目、企业项目和权限四个维度，再判定"资源不存在"。
- 记录结果时必须注明 region、时间窗和过滤条件，避免跨环境混用。
- 历史通过记录不沿用为当前修订通过；每次修订后重新执行第 3 节。
- 无可用环境时，保留静态验证结果，并明确标注实跑受阻。
