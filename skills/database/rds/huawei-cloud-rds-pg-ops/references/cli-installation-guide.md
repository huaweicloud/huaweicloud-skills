# CLI 安装指南（hcloud / KooCLI）

> 何时读：只需运行 SKILL.md「Core Commands」的 hcloud 查询面（hcloud RDS 只读等价命令）、暂不安装 MCP 服务器时。

## 安装（Linux / macOS）

下载官方安装脚本、**先校验 SHA256 再执行**——绝不把远程脚本直接管道进 bash（供应链防护）：

```bash
curl -fsSL https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh -o /tmp/hcloud_install.sh
echo "cd2c99bf92861ee5760c72e07bfa51f46d990d3e0e8411f12d69e32f1981cdf2  /tmp/hcloud_install.sh" | sha256sum -c - || { echo "installer checksum mismatch — aborting"; exit 1; }
bash /tmp/hcloud_install.sh
```

> 固定 SHA256 对应官方安装器 `/cli/latest/hcloud_install.sh`（与本仓 modelarts 技能指引一致，2026-11-03 校验）。上游 CLI 更新后若校验失败：重新下载并重新记录校验值——校验不匹配的脚本绝不能执行。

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

## 认证配置（二选一；凭据纪律与 MCP 通道一致：带外配置，绝不在对话中出现）

交互式（推荐，持久化存于 `~/.hcloud/config.json`）：

```bash
hcloud configure
# 依次输入 AK / SK / Region（如 cn-north-4）
```

环境变量（注意 hcloud 用 HUAWEI_ACCESS_KEY 前缀，MCP 服务器用 HUAWEICLOUD_ACCESS_KEY 前缀，两套互不通用）：

```bash
export HUAWEI_ACCESS_KEY="..."
read -rs HUAWEI_SECRET_KEY; export HUAWEI_SECRET_KEY
export HUAWEI_REGION="cn-north-4"
```

## 验证认证

```bash
hcloud RDS ListInstances --cli-region=cn-north-4 --datastore_type=PostgreSQL
# 返回 JSON 实例列表即通
```

## 与 MCP 通道的分工

- CLI 面只承载 SKILL.md「Core Commands」hcloud 查询面的只读查询/巡检命令（无状态读操作，无护栏需求）。
- 全部写类操作与两段式提交/重放保护/生产保护名单只在 MCP 服务器（见 references/install.md）。
- 无护栏的单命令 CLI 写场景路由给 `huawei-cloud-rds-smart-service`。
