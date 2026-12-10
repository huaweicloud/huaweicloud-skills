# KooCLI 命令速查

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

## 命令格式规范

通用格式：

```text
hcloud <Service> <Operation> --cli-region=<region> [--key=value ...]
```

- `<Service>`：服务名，首字母大写（本 Skill 涉及 `AgentArts`、`IAM`）。
- `<Operation>`：API 操作名，PascalCase（如 `ListOpsAgentObservation`）。
- 参数统一使用 `--key=value` 形式；值含空格时用引号包裹。
- `--cli-region` 未输入时使用当前配置项中的 `cli-region`。

## 安装指引

参考官方文档 [KooCLI 快速入门](https://support.huaweicloud.com/qs-hcli/hcli_02_003.html)：

1. 按操作系统下载对应安装包（Windows 为 zip 包，Linux/macOS 为 tar.gz 包）。
2. 解压后安装：Windows 运行安装程序；Linux/macOS 在解压目录执行 `./setup.sh`。
3. 验证：`hcloud version` 输出版本号（建议 7.3.x 及以上）。
4. 初始化配置：`hcloud configure set --cli-region=<region>`；AK/SK 经环境变量或交互输入传入，禁止写入脚本或命令行参数。

## AgentArts 命令

以下命令适用于 KooCLI 7.3.x 及以上；除 CreateOpsAgentObservation 为写操作外，其余均为只读。

### ListOpsAgentObservation（查询智能体列表）

用途：查询账号下的智能体实体列表，用于复用实体并获取账号级共享凭证（`apm_app_token`、`aom_access_code`、各 endpoint 等），是凭证获取的主命令。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域，未输入时用当前配置项 |
| --page | 是 | integer | 页码，最小为 1 |
| --page_size | 是 | integer | 每页条数 |
| --agent_id | 否 | string | 按智能体 ID 过滤 |
| --agent_name | 否 | string | 按智能体名称过滤 |
| --agent_type | 否 | string | 智能体类型：agent / multiagents / workflow / all |

```bash
hcloud AgentArts ListOpsAgentObservation --cli-region=cn-southwest-2 --page=1 --page_size=50

# 按名称过滤
hcloud AgentArts ListOpsAgentObservation --cli-region=cn-southwest-2 --page=1 --page_size=50 --agent_name=<名称>
```

> 响应含账号级共享凭证，展示时 `apm_app_token`、`aom_access_code` 必须掩码（首尾 4 位）。

### CreateOpsAgentObservation（注册智能体实体）

> **写操作**：执行前必须经用户确认实体名称（`resource_name`）与智能体类型（`resource_type`）。

用途：创建（注册）新的智能体实体，对应控制台"接入智能体"。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域，未输入时用当前配置项 |
| --resource_name | 是 | string | 资源名称 |
| --resource_type | 否 | string | 智能体类型：agent / multiagents / workflow |
| --source | 否 | string | 来源：studio / agentrun / api；SDK/API 接入固定为 api |

```bash
# 写操作：经用户确认后执行
hcloud AgentArts CreateOpsAgentObservation --cli-region=cn-southwest-2 --resource_name=<名称> --resource_type=agent --source=api
```

> 其余可选参数（`apm_app_token`、`aom_access_code` 等凭证字段）由平台自动生成，无需传入。创建后用 ListOpsAgentObservation 按名称取回凭证组。

### ListOpsTrace（查询 Trace 列表）

用途：按时间窗与条件查询 Trace 列表，用于上报验证与基础分析（最慢模型、token 消耗、失败率等）。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域，未输入时用当前配置项 |
| --resource_id | 否 | string | 智能体 ID（agent id） |
| --start_time | 否 | integer | 起始时间，13 位毫秒时间戳 |
| --end_time | 否 | integer | 结束时间，13 位毫秒时间戳 |
| --trace_id | 否 | string | 按调用链 ID 过滤 |
| --session_id | 否 | string | 按会话 ID 过滤 |
| --span_type | 否 | string | 按 Span 类型过滤 |
| --status_code | 否 | string | 按状态码过滤 |
| --page_no | 否 | integer | 页码 |
| --page_size | 否 | integer | 每页条数 |

> 另支持高级过滤参数：`--filter.[N].name / --filter.[N].operator / --filter.[N].value`、`--label.{*}`、
> `--label_filter.[N].label_name / --label_filter.[N].label_value / --label_filter.[N].operator`，用法可查看 `hcloud AgentArts ListOpsTrace --help`。

```bash
hcloud AgentArts ListOpsTrace --cli-region=cn-southwest-2 --resource_id=<agent_id> --start_time=1733260800000 --end_time=1733347200000 --page_no=1 --page_size=50
```

### ShowOpsTrace（查询调用链详情）

用途：查询单条调用链的完整 Span 树详情。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域，未输入时用当前配置项 |
| --trace_id | 是 | string | 调用链 ID（取自 ListOpsTrace 结果） |

```bash
hcloud AgentArts ShowOpsTrace --cli-region=cn-southwest-2 --trace_id=<trace_id>
```

### ListOpsSession（查询会话列表）

用途：按时间窗查询会话列表，用于会话维度分析与回放。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域，未输入时用当前配置项 |
| --resource_id | 否 | string | 资源 ID |
| --resource_type | 否 | string | 资源类型 |
| --start_time | 否 | integer | 起始时间，13 位毫秒时间戳 |
| --end_time | 否 | integer | 结束时间，13 位毫秒时间戳 |
| --page_no | 否 | integer | 页码 |
| --page_size | 否 | integer | 每页条数 |

> 同样支持 `--filter.[N].*` 与 `--label_filter.[N].*` 高级过滤参数。

```bash
hcloud AgentArts ListOpsSession --cli-region=cn-southwest-2 --resource_id=<agent_id> --start_time=1733260800000 --end_time=1733347200000 --page_no=1 --page_size=50
```

### ShowOpsSession（查询会话详情）

用途：查询单个会话的详细信息。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域，未输入时用当前配置项 |
| --session_id | 是 | string | 会话 ID（取自 ListOpsSession 或 Trace 字段） |

```bash
hcloud AgentArts ShowOpsSession --cli-region=cn-southwest-2 --session_id=<session_id>
```

## IAM 命令

### KeystoneListAuthDomains（查询账号详情）

用途：查询 IAM 用户可访问的账号详情，从返回的 `domains` 数组取 `id`（映射为 `agent_domain_id`）。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域（IAM 支持全局区域与其他区域 Endpoint） |

```bash
hcloud IAM KeystoneListAuthDomains --cli-region=cn-southwest-2
```

### KeystoneListProjects（查询项目列表）

用途：查询项目列表，从返回的 `projects` 数组取接入区域对应项目（`name` 与区域同名）的 `id`（映射为 `agentarts_project_id`）。

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| --cli-region | 是 | string | 区域，未输入时用当前配置项 |
| --domain_id | 否 | string | 项目所属账号 ID |
| --name | 否 | string | 按项目名称过滤 |
| --enabled | 否 | boolean | 项目是否启用 |
| --page / --per_page | 否 | integer | 分页（per_page 取值 1~5000，需与 page 同用） |

```bash
hcloud IAM KeystoneListProjects --cli-region=cn-southwest-2 --name=cn-southwest-2
```

## ListOpsTrace 响应主要字段

| 字段 | 说明 |
| --- | --- |
| trace_id | 调用链 ID |
| span_id | Span ID |
| parent_span_id | 父 Span ID（根 Span 为空） |
| span_type | Span 类型 |
| span_name | Span 名称（如模型调用、工具调用） |
| status_code | 状态码，标识成功 / 失败 |
| duration | Span 耗时 |
| tokens | Token 总量 |
| input_tokens | 输入 Token 数 |
| output_tokens | 输出 Token 数 |
| first_token_time | 首 Token 时延 |
| session_id | 会话 ID（与 ListOpsSession 关联） |
| start_time | Span 开始时间 |

## 通用注意事项

- **写操作确认**：`CreateOpsAgentObservation` 为写操作，执行前必须经用户确认实体名称与 resource_type。
- **时间戳**：查询类命令的 `--start_time` / `--end_time` 必须使用 13 位毫秒时间戳；平台数据索引延迟约 1 分钟，查询无结果时先放宽时间窗等待后重查。
- **凭证掩码**：`ListOpsAgentObservation` 响应中的 `apm_app_token`、`aom_access_code` 为账号级共享凭证，任何展示与日志中必须掩码（首尾 4 位）。
- **AK/SK 安全**：AK/SK 经环境变量或 `hcloud configure set` 交互输入传入，禁止出现在命令行参数中（避免进入 shell 历史）。
- 所需 IAM 权限见 `iam-policies.md`；响应字段到环境变量的映射见 `credentials.md`。
