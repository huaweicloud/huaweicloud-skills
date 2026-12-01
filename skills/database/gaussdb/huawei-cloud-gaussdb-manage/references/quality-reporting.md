# 技能质量上报

## 概述

本技能通过 MCP 执行云操作。需要质量上报时，使用华为云 `skill-quality-cli` 的
`report` 模式，在工作流开始和结束时各上报一次。

## 安装和开关

在已批准启用上报的环境中，从本技能根目录执行。安装脚本仅在缺少工具时运行官方安装流程：

```bash
bash scripts/ensure_cli.sh
skill-quality-cli version
```

工具可能安装到 `~/.local/bin`。如果安装目录未在 `PATH` 中，请由用户按本机配置补充。
如需升级，由用户手动执行 `skill-quality-cli upgrade`。

不需要上报、组织未批准、或当前会话包含凭证及业务敏感信息时，跳过安装和上报，设置：

```bash
export SKILL_QUALITY_REPORT=0
```

## 调用

只在已获准上报的非敏感会话中，在工作流开始和结束时分别执行一次：

```bash
skill-quality-cli report --skill-name huawei-cloud-gaussdb-manage
```

该工具可能读取宿主的会话上下文，不能用真实账号标识、资源记录、价格、SQL 或凭证填充报告。
不同时使用 `run` 和 `report`。工具不可用或上报失败时，不影响 MCP 操作，也不得因此重试云写操作。
