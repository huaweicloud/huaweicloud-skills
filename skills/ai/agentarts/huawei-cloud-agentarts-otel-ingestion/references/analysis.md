# 接入后基础分析

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

定位：接入完成（`references/verification.md` 三层验证全部通过）后，受理用户的轻量分析诉求——查询 trace / 会话并汇总输出（最慢模型、Token 消耗、失败率、会话回放、首 Token 时延等）。

复杂无数据、链路异常等深度诊断不属于本文档范围，转 `huawei-cloud-agentarts-obs-diagnosis` Skill 处理（见文末"边界"）。本 Skill 不做深度诊断。

## 查询命令配方

以下 KooCLI 命令形态适用于 AgentArts 观测接口。**所有时间戳必须为 13 位毫秒**，10 位秒级时间戳会导致查询无数据。数据上报到平台可查约有 1 分钟索引延迟，刚产生的数据分析不到属正常，勿过早下结论。

拉取时间窗内 trace 列表：

```bash
hcloud AgentArts ListOpsTrace --cli-region=<region> --resource_id=<agent_id> --start_time=<13位毫秒> --end_time=<13位毫秒> --page_size=20
```

trace 详情（span 树）：

```bash
hcloud AgentArts ShowOpsTrace --cli-region=<region> --trace_id=<trace_id>
```

会话列表与详情：

```bash
hcloud AgentArts ListOpsSession --cli-region=<region> --resource_id=<agent_id> --start_time=<13位毫秒> --end_time=<13位毫秒> --page_size=20
hcloud AgentArts ShowOpsSession --cli-region=<region> --session_id=<session_id>
```

取 13 位毫秒时间戳：

```powershell
# PowerShell
$now=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); $start=$now-3600000
```

```bash
# bash
date +%s%3N
```

说明：

- `--resource_id` 即接入时的 `agent_resource_id`（智能体实体资源 ID）。
- 时间窗按用户诉求换算，如"过去一小时"即 `now-3600000` 到 `now`。
- ListOpsTrace 返回 `span_list`；数据量超过 page_size 时按 `--page_no` 翻页取全量再聚合。
- 其余可选过滤参数（`--span_type`、`--status_code`、`--session_id`、`--trace_id` 等）见 `references/koocli-reference.md`。

## 响应字段说明

ListOpsTrace 返回 `span_list` 数组，每项主要字段：

| 字段 | 说明 |
| --- | --- |
| trace_id | 链路 ID |
| span_id / parent_span_id | Span ID 与父 Span ID（构建层级树） |
| span_type | Span 类型（AGENT/STEP/LLM/TOOL 等） |
| span_name | 名称（模型名/工具名/Agent 名） |
| status_code | STATUS_CODE_OK / STATUS_CODE_ERROR |
| status_message | 失败原因 |
| duration | 耗时（毫秒） |
| tokens / input_tokens / output_tokens | Token 用量 |
| cache_read_input_tokens / cache_hit_rate | 缓存命中 |
| first_token_time | 首 Token 时延（毫秒） |
| session_id | 会话 ID |
| start_time | 开始时间（13 位毫秒） |
| input / output | 输入/输出消息（JSON 字符串） |
| call_type | 调用类型 |

Token 用量、缓存命中、首 Token 时延等字段主要出现在 LLM 类 span 上，其他类型 span 可能为空，聚合时按 span_type 过滤后再统计。

## 常用分析场景

通用流程：按"查询命令配方"取时间窗内数据，对 `span_list` 做本地过滤与聚合（字段见上表），输出 Markdown 表格与一句结论。以下场景中的时间窗均按用户问法换算。

### 最慢模型

- 用户问法示例："过去一小时哪个模型最慢"。
- 查询/聚合方法：ListOpsTrace 取时间窗数据，过滤 `span_type=LLM`（用 `--span_type=LLM` 参数或本地过滤），按 `span_name` 聚合 `duration` 的均值与最大值，按平均耗时降序排序。
- 输出建议：Markdown 表（模型 | 平均耗时 | 最大耗时 | 调用次数）+ 一句结论（如"过去一小时 X 模型平均耗时最高"）。
- 控制台入口：AgentArts 控制台 → 观测与优化 → 观测 → 智能体列表 → 对应智能体 → **调用链分析** 页签。

### Token 消耗

- 用户问法示例："过去一天哪个模型 Token 消耗最多"。
- 查询/聚合方法：过滤 `span_type=LLM`，按 `span_name` 聚合 `input_tokens` / `output_tokens` 汇总求和，可结合 `cache_read_input_tokens` / `cache_hit_rate` 观察缓存命中情况。
- 输出建议：Markdown 表（模型 | input_tokens | output_tokens | tokens | 缓存命中率）+ Token 总量结论。
- 控制台入口：AgentArts 控制台 → 观测与优化 → 观测 → 智能体列表 → 对应智能体 → **调用链分析** 页签。

### 失败率

- 用户问法示例："今天调用失败多不多，都败在哪一步"。
- 查询/聚合方法：取时间窗内全量 span，统计 `status_code=STATUS_CODE_ERROR` 的数量与占比（失败集合可用 `--status_code=STATUS_CODE_ERROR` 直接拉取），列出失败 span 的 `span_name` 与 `status_message`。
- 输出建议：失败率（失败数 / 总数）+ 失败明细表（span_name | status_message | 次数）+ 一句结论。
- 控制台入口：AgentArts 控制台 → 观测与优化 → 观测 → 智能体列表 → 对应智能体 → **调用链分析** 页签。

### 会话回放

- 用户问法示例："帮我看看这个会话是怎么走的"。
- 查询/聚合方法：ListOpsSession 按时间窗定位目标会话并取 `session_id`，再按 `session_id` 过滤 trace（用 `--session_id=<session_id>` 参数或本地过滤），按 `start_time` 升序排列还原对话流。
- 输出建议：对话流时间线（时间 | span_type | span_name | input/output 摘要）；`input` / `output` 为 JSON 字符串，摘要展示关键内容即可，避免原文超长。
- 控制台入口：AgentArts 控制台 → 观测与优化 → 观测 → 智能体列表 → 对应智能体 → **会话分析** 页签。

### 首 Token 时延

- 用户问法示例："模型首 Token 时延怎么样"。
- 查询/聚合方法：过滤 `span_type=LLM`，按 `span_name` 聚合 `first_token_time` 的均值与最大值。
- 输出建议：Markdown 表（模型 | 平均首 Token 时延 | 最大首 Token 时延 | 调用次数）+ 一句结论。
- 控制台入口：AgentArts 控制台 → 观测与优化 → 观测 → 智能体列表 → 对应智能体 → **调用链分析** 页签。

## 边界

以下情形停止在本 Skill 内继续分析，转交 `huawei-cloud-agentarts-obs-diagnosis` Skill：

- 复杂无数据诊断（时间窗、区域、凭证、资源 ID 基础检查均无效）。
- 链路诊断（span 缺失、断链、层级异常等）。
- 多数据源排障（APM / AOM / LTS 数据链路问题）。

该 Skill 按三阶段系统性排查：**订阅元数据 → 数据链路 → 查询参数**。转交时附上已执行的分析命令与响应摘要，便于其快速定位。
