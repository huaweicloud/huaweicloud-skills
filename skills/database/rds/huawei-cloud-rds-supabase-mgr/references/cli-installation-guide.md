# CLI 安装指南（hcloud / KooCLI）

> 何时读：MCP 工具报 `MCP_CLI_MISSING` / `MCP_CLI_BLOCKED` / `MCP_CLI_TIMEOUT` / `MCP_CLI_ERROR`（KooCLI 缺失或隐私协议未接受）时；或按 [MCP 服务器安装指南](mcp-installation-guide.md) 准备运行环境时。KooCLI 是管理面 MCP 服务端的内嵌执行通道（安全组、EIP、OBS、SCM 证书、实例目录与网络发现、创建流程），不是 Agent 直接使用的查询面。

## 安装（Linux / macOS）

下载官方安装脚本、**先校验 SHA256 再执行**——绝不把远程脚本直接管道进 bash（供应链防护）：

```bash
curl -fsSL https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh -o /tmp/hcloud_install.sh
echo "cd2c99bf92861ee5760c72e07bfa51f46d990d3e0e8411f12d69e32f1981cdf2  /tmp/hcloud_install.sh" | sha256sum -c - || { echo "installer checksum mismatch — aborting"; exit 1; }
bash /tmp/hcloud_install.sh
```

> 固定 SHA256 对应官方安装器 `/cli/latest/hcloud_install.sh`（2026-11-03 核对）。该地址内容随上游更新而变化——**校验不匹配时一律不得执行，无例外**。如需更新校验值，新值必须经**独立官方渠道**核对（KooCLI 官方文档或支持渠道发布的安装器校验值）后才能替换本行的固定值；不得用"重新下载同一地址再记录新值"的方式更新——同源再下载无法证明完整性。

默认安装路径 `/usr/local/hcloud/`，软链到 `/usr/local/bin/hcloud`。

## 安装（Windows）

```powershell
winget install HuaweiCloud.KooCLI
```

或从官方发布页下载安装包：<https://support.huaweicloud.com/qs-hcli/hcli_02_003.html>。

## 验证安装

```bash
hcloud version
```

## 首次运行隐私协议

hcloud 首次运行需同意隐私声明；未接受时服务端 KooCLI 通道报 `MCP_CLI_BLOCKED`，相关工具全部拒绝执行：

```bash
# 首次运行需同意隐私声明
printf "y\n" | hcloud version
```

## 认证配置（带外完成，本文件不做凭据录入引导）

凭据纪律：AK/SK 一律由操作员在自有终端**带外**配置；本 skill 与对话中不收集、不回显、不演示凭据录入（规范硬规则：同样禁止 `hcloud configure set` 明文传参）。

- **主通道（推荐）**：`HUAWEICLOUD_ACCESS_KEY` / `HUAWEICLOUD_SECRET_KEY` 在**用户级** shell 环境配置、经宿主进程继承注入（分层规则见 [MCP 服务器安装指南](mcp-installation-guide.md) 第 1 节）；`HUAWEICLOUD_REGION` 为项目级注册配置。凭据齐备时服务端逐命令注入 KooCLI 通道，**无需 hcloud profile**。
- **回落通道（可选）**：仅当上述环境变量缺失时，服务端回落本机 hcloud profile——操作员按 KooCLI 官方文档（support.huaweicloud.com/cli/index.html）自行完成 `hcloud configure init` 带外配置；本 skill 不引导该过程、不提供录入示例。
- **存在性检查（只读、不回显密钥）**：

```bash
hcloud configure list
```

- 前缀注意：hcloud profile 侧用 `HUAWEI_ACCESS_KEY` 前缀、MCP 服务端用 `HUAWEICLOUD_ACCESS_KEY` 前缀，两套互不通用。

## 验证认证

```bash
hcloud VPC ListSecurityGroups/v3 --cli-region=cn-north-4 --limit=1
# 返回 JSON 安全组列表即通
```

本命令即服务端 KooCLI 通道的实际用途（VPC v3 安全组查询），通过即证明二进制、隐私协议、凭据与区域全部就绪。

## KooCLI 协同（服务端内嵌通道）

- **调用方**：本 skill 中 hcloud 由 MCP 服务端进程调用（安全组、EIP、OBS、SCM 证书、实例目录与网络发现、创建流程），Agent 不直接执行 hcloud 命令。唯一例外：创建完成后对既有安全组单独放行 `0.0.0.0/0`——规则工具按设计拒收全 0 网段，需用户明确确认时才以 KooCLI 原生命令执行。
- **二进制定位**：`HCLOUD_BIN` 环境变量 → 固定安装目录 → PATH，每次调用重新定位。
- **凭据注入**：`HUAWEICLOUD_ACCESS_KEY` / `HUAWEICLOUD_SECRET_KEY`（可带 `HUAWEICLOUD_SECURITY_TOKEN`）齐备时逐命令注入；否则回落本机 hcloud profile——profile 由操作员预先经 `hcloud configure init` 带外完成配置（见上文"认证配置"节）。
- **区域与项目**：区域取 `HUAWEICLOUD_REGION`；子项目账号须在 profile 配置 `--cli-project-id`。
- **错误透传**：VPC 后端 error_code / error_msg / request_id 原样透传到工具错误信封，排障按后端错误码定位。
- 注意：hcloud profile 认证用 `HUAWEI_ACCESS_KEY` 前缀、MCP 服务端用 `HUAWEICLOUD_ACCESS_KEY` 前缀，两套互不通用。
