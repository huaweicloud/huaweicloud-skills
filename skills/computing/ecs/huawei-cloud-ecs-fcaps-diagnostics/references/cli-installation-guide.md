# CLI Installation Guide — huawei-cloud-ecs-fcaps-diagnostics

本技能是**只读诊断知识库**，不直接执行 hcloud 命令，也不包含可执行脚本。
`references/commands/` 下的命令条目是**事实查询契约**，供 Agent 按需读取后，
在用户授权的通道（本地 shell、SSH、WinRM、kubectl）中执行。

本页仅在用户需要安装或验证 KooCLI 时作为参考。

## 边界说明

| 请求 | 去向 |
|------|------|
| ECS / VPC / EVS / CES 等只读查询 | 本技能的 `references/commands/` 契约，由 Agent 在授权通道执行 |
| ECS 创建 / 启停 / 删除 / 变更 | `huawei-cloud-ecs-manage` |
| VPC / 子网 / 安全组写操作 | `huawei-cloud-vpc-manage`（仓内未收录时走控制台） |
| EVS 磁盘创建 / 挂卸 | `huawei-cloud-evs-manage`（未收录时走控制台） |
| CCE 工作负载 / 命名空间 / 事件 | kubectl 类 `container/cce/` 技能 |
| 告警规则创建 / 修改 | `huawei-cloud-ces-manage`（未收录时走控制台） |

本技能**不替代**上述写操作技能，只提供诊断所需的只读查询契约。

## KooCLI 安装

| 平台 | 安装方式 |
|------|----------|
| Linux / macOS | 下载官方安装脚本后执行：先 `curl -sSL https://cn-north-4-hdn-koocli.obs.cn-north-4.myhuaweicloud.com/cli/latest/hcloud_install.sh -o ./hcloud_install.sh`，再 `bash ./hcloud_install.sh` |
| Windows | 官网下载 `KooCLI-windows-amd64.zip`，解压后将 `hcloud.exe` 加入 PATH |

## 版本与凭证验证

```bash
# 注意是 hcloud version，不是 hcloud --version
hcloud version

# 检查 profile 是否存在（只读，不回显密钥）
hcloud configure list
```

首次运行需同意隐私声明：`printf "y\n" | hcloud version`

## 认证方式

| 方式 | 环境变量 |
|------|----------|
| AK/SK 环境变量 | `HUAWEI_ACCESS_KEY` / `HUAWEI_SECRET_KEY` |
| SDK 命名 | `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` |
| 区域 | `HUAWEICLOUD_REGION`（默认 `cn-north-4`） |
| 本地 profile | `hcloud configure init`（用户自行执行，技能不代为写入） |

**禁止**：在对话、命令、脚本中明文输入 AK/SK；读取磁盘凭证文件。

## 相关参考

- `references/iam-policies.md` — 各服务只读权限清单
- `references/verification-method.md` — 技能验证方法
