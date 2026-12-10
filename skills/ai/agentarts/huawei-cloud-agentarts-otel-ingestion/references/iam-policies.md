# IAM 最小权限策略

> 本文档属于 huawei-cloud-agentarts-otel-ingestion Skill，供 AI 助手按需加载。

## 权限总览

本 Skill 完成「凭证获取 → 接入 → 验证 → 基础分析」闭环所需的最小权限：

| 服务 | Action | 对应 KooCLI 命令 | 类型 | 用途 |
| --- | --- | --- | --- | --- |
| AgentArts | CreateOpsAgentObservation | `hcloud AgentArts CreateOpsAgentObservation` | 写 | 创建智能体实体（经用户确认后执行） |
| AgentArts | ListOpsAgentObservation | `hcloud AgentArts ListOpsAgentObservation` | 只读 | 查询智能体实体与账号级共享凭证 |
| AgentArts | ListOpsTrace | `hcloud AgentArts ListOpsTrace` | 只读 | 查询 Trace 列表（验证与基础分析） |
| AgentArts | ShowOpsTrace | `hcloud AgentArts ShowOpsTrace` | 只读 | 查询单条调用链详情 |
| AgentArts | ListOpsSession | `hcloud AgentArts ListOpsSession` | 只读 | 查询会话列表 |
| AgentArts | ShowOpsSession | `hcloud AgentArts ShowOpsSession` | 只读 | 查询单个会话详情 |
| IAM | keystone:domains:list | `hcloud IAM KeystoneListAuthDomains` | 只读 | 获取账号 domain ID |
| IAM | keystone:projects:list | `hcloud IAM KeystoneListProjects` | 只读 | 获取项目 ID |

可选追加（接入后分析指标用）：

| 服务 | Action | 类型 | 用途 |
| --- | --- | --- | --- |
| AOM | aom:metric:get | 只读 | 查询 AOM 指标 |
| AOM | aom:promInstance:get | 只读 | 查询 Prometheus 实例信息 |

> AOM 的 Action 按华为云细粒度策略命名惯例给出，**以实际服务授权名为准**。

## 自定义策略 JSON

### 核心策略（AgentArts + IAM）

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "agentarts:CreateOpsAgentObservation",
        "agentarts:ListOpsAgentObservation",
        "agentarts:ListOpsTrace",
        "agentarts:ShowOpsTrace",
        "agentarts:ListOpsSession",
        "agentarts:ShowOpsSession"
      ],
      "Resource": ["*"]
    },
    {
      "Effect": "Allow",
      "Action": [
        "keystone:domains:list",
        "keystone:projects:list"
      ],
      "Resource": ["*"]
    }
  ]
}
```

说明：

- `CreateOpsAgentObservation` 为写操作（创建智能体实体），仅在用户确认实体名称与类型后调用；其余 5 项均为只读查询。
- AgentArts 观测实体为账号级资源（凭证账号级共享），不支持资源级细粒度授权，`Resource` 需使用 `*`，最小权限边界由 `Action` 列表限定。
- Action 名以服务实际授权名为准，可经以下命令核对：

```bash
hcloud IAM GetAuthorizationSchemaV5 --cli-region=cn-southwest-2 --service_code=agentarts
```

### 可选追加（AOM 只读）

无接入后指标分析需求可不授予；需要时在上述策略的 `Statement` 数组末尾追加以下片段：

```json
{
  "Effect": "Allow",
  "Action": [
    "aom:metric:get",
    "aom:promInstance:get"
  ],
  "Resource": ["*"]
}
```

## 创建自定义策略步骤

1. 登录华为云控制台，进入 **统一身份认证服务**（IAM）控制台。
2. 左侧导航选择 **权限管理**，单击 **创建自定义策略**。
3. 填写策略名称（如 `AgentArtsObsIntegrationLeastPrivilege`）与描述。
4. 策略配置方式选择 **JSON** 视图，粘贴上文策略内容后提交创建。
5. 在 **权限管理 > 授权**（或目标 **用户组** 详情页）中，将该策略授予执行接入的用户或用户组，授权范围选择账号级或接入区域对应项目。

## AK/SK 安全说明

- AK/SK 仅经**环境变量**或 **KooCLI 配置**（`hcloud configure set` 交互输入）传入，**禁止写入文档、代码、配置模板或代码仓库**。
- 本 Skill 全部示例使用 `<your-xxx>` 占位符，不得出现任何真实凭证样式的字符串。
- 建议使用仅具备本文最小权限的子账号 AK/SK 执行接入，避免使用主账号 AK/SK。
- AK/SK 疑似泄露时，立即在控制台禁用并轮换。
