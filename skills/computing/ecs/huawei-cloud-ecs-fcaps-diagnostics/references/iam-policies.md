# IAM Policies — huawei-cloud-ecs-fcaps-diagnostics

本技能按 FCAPS 维度做只读诊断，覆盖 ECS / VPC / EVS / IMS / CES / ELB / NAT / LTS / CTS / EPS / IAM / BSS / SMN。
**不包含任何写操作**。以下权限按"能完成诊断、不给多余授权"的原则给出。

## 系统策略（推荐）

| 系统策略 | 覆盖服务 | 用途 |
|----------|----------|------|
| `ECS ReadOnlyAccess` | ECS | 实例、规格、配额、任务、磁盘挂载关系 |
| `VPC ReadOnlyAccess` | VPC / EIP | 网络、子网、安全组、路由、EIP |
| `EVS ReadOnlyAccess` | EVS | 云硬盘、快照 |
| `IMS ReadOnlyAccess` | IMS | 镜像 |
| `CES ReadOnlyAccess` | CES | 告警规则、监控数据、看板 |
| `ELB ReadOnlyAccess` | ELB | 负载均衡、监听器、后端 |
| `NAT ReadOnlyAccess` | NAT | NAT 网关、SNAT / DNAT 规则 |
| `LTS ReadOnlyAccess` | LTS | 日志组、日志流、日志查询 |
| `CTS ReadOnlyAccess` | CTS | 操作审计事件 |
| `EPS ReadOnlyAccess` | EPS | 企业项目 |
| `IAM ReadOnlyAccess` | IAM | 项目、账号、终端节点 |
| `BSS ReadOnlyAccess` | BSS | 余额、账单 |
| `SMN ReadOnlyAccess` | SMN | 通知主题与订阅 |

> 不需要任何 `* FullAccess` 或写权限。诊断遇权限不足时，按实际报错补齐
> **对应服务的只读策略**，不扩大到 FullAccess。

## 自定义最小权限策略

```json
{
  "Version": "1.1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:cloudServers:list",
        "ecs:cloudServers:get",
        "ecs:cloudServerFlavors:list",
        "ecs:cloudServerQuotas:get",
        "ecs:serverVolumes:list",
        "ecs:jobs:get",
        "vpc:vpcs:list",
        "vpc:vpcs:get",
        "vpc:subnets:list",
        "vpc:subnets:get",
        "vpc:securityGroups:list",
        "vpc:securityGroups:get",
        "vpc:securityGroupRules:list",
        "vpc:publicIps:list",
        "vpc:routers:list",
        "vpc:routeTables:list",
        "vpc:peerings:list",
        "evs:volumes:list",
        "evs:volumes:get",
        "evs:snapshots:list",
        "ims:images:list",
        "ims:images:get",
        "ces:alarms:list",
        "ces:metricData:list",
        "elb:loadbalancers:list",
        "elb:listeners:list",
        "elb:pools:list",
        "elb:members:list",
        "nat:natGateways:list",
        "nat:snatRules:list",
        "nat:dnatRules:list",
        "lts:groups:list",
        "lts:topics:list",
        "cts:tracker:list",
        "cts:trace:list",
        "eps:enterpriseProjects:list",
        "eps:enterpriseProjects:get",
        "iam:projects:list",
        "iam:domains:get",
        "bss:balance:view",
        "smn:topic:list",
        "smn:subscription:list"
      ]
    }
  ]
}
```

> action 名称以华为云 [IAM 权限列表](https://support.huaweicloud.com/usermanual-iam/iam_08_0001.html)
> 为准；使用前建议用策略模拟器校验一次。

## 403 处理流程

1. 先确认其余只读查询是否正常，排除凭据或 region 错误。
2. 从报错中提取被拒绝的 action 或服务名。
3. 对照上表补齐**该服务的只读策略**。
4. 不扩大授权范围，不申请 FullAccess。
5. 无法补权限时，说明受阻的检查项及其对结论的影响。

## 按命令契约核对

技能的 `references/commands/common/hcloud.md` 已内嵌 IAM / EPS / CTS 等身份与审计查询契约。
权限补齐后，可用以下命令确认凭据生效（在授权通道执行，不在本技能内执行）：

```bash
hcloud IAM KeystoneListAuthProjects/v3 --cli-region=cn-north-4
hcloud EPS ListEnterpriseProject/v1 --cli-region=cn-north-4
hcloud CTS ListTraces/v3 --cli-region=cn-north-4 --trace_type=system
```
