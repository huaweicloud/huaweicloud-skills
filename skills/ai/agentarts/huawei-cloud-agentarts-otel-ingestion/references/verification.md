# 数据上报验证

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

接入配置完成后，按三层递进完成上报验证闭环，全部通过才算接入完成：

| 层级 | 验证内容 | 依赖 |
| --- | --- | --- |
| 第一层 | 连通性冒烟：发送最小化请求触发一条链路 | 不依赖业务重启 |
| 第二层 | 本地证据：探针/插件初始化与导出的日志标志 | 业务以插桩方式运行 |
| 第三层 | 平台回查：KooCLI `ListOpsTrace` 确认数据入库 | 已产生冒烟或业务流量 |

三层依次通过的含义：第一层证明 endpoint / token / 智能体 ID 三要素匹配；第二层证明探针已在业务进程内正常工作；第三层证明数据成功落到 AgentArts 平台。

## 验证要点

- **归属键是 `gen_ai.resource.id`**：接入时必须保证该属性为本智能体的 `agent_resource_id`。
- **Python 探针服务名**：设置 `agentarts_agentops_apm_component_name=<agent_resource_id>`，使服务名为 `AgentArts.<agent_resource_id>.default`，便于在 APM 控制台按服务名检索。
- **不要修改平台插件**：标准接入步骤不包含修改插件文件；若观测页无数据，优先升级到接入中心的最新探针版本。

## 第一层：连通性冒烟

用 Skill 自带的冒烟脚本发送一条最小化链路，不依赖业务重启，快速证明上报链路正确。

前提：以下 3 个变量已设置（可先运行 `python scripts/check_env.py` 校验变量完整性）：

- `agentarts_agentops_apm_exporter_endpoint`：APM OTLP gRPC 上报端点
- `agentarts_agentops_apm_token`：APM 接入 Token
- `agent_resource_id`：智能体实体资源 ID

执行：

```bash
python scripts/smoke_report.py
```

脚本发送一条最小化 trace 并输出 trace_id。约 1 分钟后（索引延迟），可在控制台 **调用链分析** 中按 trace_id 查到该 trace。

判读：

- **SUCCESS**：查到该 trace_id，说明 endpoint / token / 智能体 ID 三要素匹配且网络可达，上报链路打通。
- 查不到：先勿改动配置，按"失败排查四查"逐项检查（常见原因：未等索引延迟、时间窗未覆盖上报时刻、`--cli-region` 与接入区域不一致）。

> 冒烟通过仅证明上报链路正确；业务进程内探针是否正常工作，还需第二层验证。

## 第二层：本地验证标志速查表

业务以插桩方式启动后，按下表核对各接入路径的本地成功标志：

| 接入路径 | 本地成功标志 | 日志/证据位置 |
| --- | --- | --- |
| LangChain/LangGraph | 应用启动日志含 opentelemetry/instrument 关键字、无探针初始化报错 | 应用 stdout |
| AgentScope | 同上（探针在 `Agent.__init__` 自动注入 HuaweiTracingMiddleware） | 应用 stdout |
| OpenJiuwen / JiuwenSwarm | `[agentarts-instrumentation-inject] ... injection armed`、`... injection applied to openjiuwen.extensions.observability.setup`、`... injection applied to openjiuwen.agent_teams.observability.setup` | 应用 stdout；JiuwenSwarm 另见 `~/.jiuwenswarm/logs/` |
| LlamaIndex | `APM (Traces) export SUCCESS`、`AOM (Metrics) export SUCCESS` | `~/.llama-index-metrics/data/logs/plugin-YYYY-MM-DD.log` |
| CrewAI | `OTEL_PROBE \| crewai patcher applied successfully`、`APM (Traces) export SUCCESS` | 应用 stdout |
| Pi | 采集器持续运行并消费 JSONL 事件文件 | PI_JSONL_DIR 目录文件被消费、采集器 stdout |
| OpenClaw | `[huawei-otel] APM OTLP traces — exporting to <apm-endpoint>`、`[huawei-otel] APM=on, AOM=on, content_capture=on`、`[huawei-otel] registered 9 hooks: ...` | Linux/macOS: `/tmp/openclaw/openclaw-YYYY-MM-DD.log`；Windows: `%TEMP%\openclaw\openclaw-YYYY-MM-DD.log`；或 `openclaw logs --follow` |
| OpenCode | OpenCode Metrics 插件加载成功（opencode.json plugin 配置追加且路径正确） | `~/.opencode-metrics/config.json` 与插件加载日志 |
| Hermes | `[hermes-plugin] provider ready`、`[hermes-plugin] registered 13 hooks` | hermes 启动终端输出/日志 |
| DeepSeek Harness | `[agentarts-dsh] plugin loaded successfully`；对话后 `[agentarts-dsh] APM (Traces) exporting {"spanCount":N,...}` 与 `APM (Traces) export SUCCESS` | Windows: `%USERPROFILE%\.dsh\plugins\agentarts-instrumentation-dsh\data\logs\plugin-YYYY-MM-DD.log`；Linux/macOS: `~/.dsh/plugins/agentarts-instrumentation-dsh/data/logs/` |
| 通用 OTel/API | 导出器无报错（export result code=0） | 应用日志 |

各接入路径的详细步骤与更多日志标志见对应的 `references/integration-*.md`。

## 第三层：平台回查

本地证据正常后，用 KooCLI 在平台侧确认数据已入库。**时间戳必须为 13 位毫秒**，10 位秒级时间戳会导致查询无数据。

```bash
# 以当前时间向前 1 小时为窗口
hcloud AgentArts ListOpsTrace --cli-region=<region> --resource_id=<agent_id> --start_time=<13位毫秒> --end_time=<13位毫秒> --page_size=20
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

判读：

- 索引延迟约 1 分钟，刚上报的数据查不到属正常，放宽时间窗稍后重查，勿过早下结论。
- 响应 `total>0` 或 `span_list` 非空，即上报成功，三层验证闭环完成。
- 需核对单条链路时，按 trace_id 精查（trace_id 取自冒烟脚本输出或 ListOpsTrace 结果）：

```bash
hcloud AgentArts ShowOpsTrace --cli-region=<region> --trace_id=<trace_id>
```

## 失败排查四查

平台侧无数据时，按以下顺序逐项排查：

1. **变量完整性**：运行 `python scripts/check_env.py` 校验变量组；重点确认 `agentarts_agentops_otel_agent_apm_enable` 与 `agentarts_agentops_otel_agent_aom_enable` 已显式设为 `true`——两者默认 `false`，缺省即整条上报链路未启用。
2. **开关与连通性**：`curl <apm-endpoint>` 验证上报端点网络可达；确认 `OTEL_EXPORTER_OTLP_PROTOCOL=grpc`（仅支持 gRPC）。
3. **时间窗**：查询时间戳必须 13 位毫秒，窗口须覆盖上报时刻，并预留约 1 分钟索引延迟。
4. **本地证据**：对照"本地验证标志速查表"核对日志标志，区分问题出在本地探针还是平台侧。
5. **探针归属与导出细节**：本地日志正常、无导出报错但平台查不到时，另查两项：
   - **服务名（便于 APM 定位）**：Python 探针（huaweicloud_opentelemetry_instrumentation）通过 `agentarts_agentops_apm_app_name/component_name/env_name` 组合出 service.name（默认 `AgentArts.default.default`）。
     建议设置 `agentarts_agentops_apm_component_name=<agent_resource_id>`，使服务名成为 `AgentArts.<agent_resource_id>.default`，便于在 APM 控制台按服务名检索。
   - **导出报错识别**：日志出现 `Metadata key 'Authentication' is invalid: INTERNAL: Illegal header key` 或 `Failed to export traces ... StatusCode.INTERNAL` 时，为探针鉴权头大小写问题（gRPC 要求 metadata key 全小写），请升级到接入中心的最新探针版本。

## 转交诊断 Skill

以上四查均执行且无异常，平台侧仍无数据时，停止在本 Skill 内继续排查，引导用户使用 `huawei-cloud-agentarts-obs-diagnosis` Skill 做深度诊断。该 Skill 按三阶段系统性排查：**订阅元数据 → 数据链路（APM/AOM/LTS）→ 查询参数**。

本 Skill 不重复实现诊断逻辑。转交时附上已完成的三层验证结论（冒烟结果、本地日志标志、平台查询命令与响应摘要），便于诊断 Skill 快速定位。
