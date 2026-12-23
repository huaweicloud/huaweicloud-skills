---
name: huawei-cloud-aics-cluster-management
description: |
  Lifecycle CRUD of AICS hyper groups, clusters and hypernodes (entities only).
  Triggers include: 创建集群, 开通 AICS, 超节点组, 超节点, hyper group lifecycle, create cluster, list clusters, show cluster, delete cluster, create hypernode, provisioning, AICS cluster management.
  Unified chain: hcloud CLI -> huaweicloudsdkaics SDK -> bare AICS API. Output contract: status / data / error / source / markdown.
tags: [huawei-cloud, aics, intelligent-computing, cluster]
---

# AICS Cluster Management (provisioning) AICS 集群管理（开通）

## Overview 概述

Lifecycle CRUD of AICS hyper groups, clusters and hypernodes (entities only). The skill covers the 13 operations of the AICS external API published in the official channels.
This skill manages entities only. Tags, metadata, node batch operations, volumes, NICs, EIPs and planned events belong to the node operations skill.

**中文对照**：本 Skill 面向华为云 AICS（超节点服务）的**开通（实体生命周期）**场景，覆盖 AICS 对外发布的外部接口中的 13 个 operation（超节点组 4 个、集群 5 个、超节点 4 个，仅实体 CRUD）。按「实体 vs 属性」切分：本 Skill 只管超节点组 / 集群 / 超节点实体的创建、查询、更新、删除；标签、元数据、节点批量操作、卷/网卡/EIP 挂载与计划事件都归属运维类 Skill。变更类操作（付费 / 变更 / 删除 / 可用性影响 / 不可逆）一律走两段式 `confirm_token`，未确认时不发起任何 AICS API 调用。操作集合以 AICS 对外发布的外部接口为准。

## Safety and Confirmation 安全与确认

Create* operations are paid, Update* operations change existing resources, and Delete* operations are irreversible; all three classes use the two-phase confirm_token flow.

The dispatcher keeps a single-use `confirm_token` (bound to operation and parameters, 10-minute TTL).
A call without a valid token returns `status=confirm_required` together with `confirm_prompt` and
makes zero AICS API calls. Reusing, mismatching or expiring a token is rejected with no API call.
All operations write their result to the unified output contract. Credentials resolve from environment
variables first, then from the active hcloud profile (details in Prerequisites); no credential value
is ever printed, logged or persisted.

Skipping TLS verification is not a default: it is offered only for an explicitly configured
non-standard endpoint and uses the same single-use confirm_token gate, with the MITM risk in the prompt.

**中文对照**：本 Skill 的 13 个 operation 中，`Create*` 属于付费资源、`Update*` 属于变更类、`Delete*` 属于删除类，三者都必须走两段式 `confirm_token`：首次调用只返回 `confirm_required` + `confirm_prompt`（含实体清单与风险说明），不发起任何 AICS API 调用；用户确认后带 `--confirm-token` 重跑才真正执行。 统一输出契约为 `status / data / error / source / markdown`；凭证优先取环境变量，未设置时兜底读取活动 hcloud profile（`~/.hcloud/config.json` 的 `current` -> `profiles[]` 中的 `accessKeyId` / `secretAccessKey` / `securityToken` / `projectId`），环境变量始终优先；文件缺失或解析失败时静默跳过并维持 `credentials_missing`，任何情况下不打印、不落盘、不写入日志。
跳过证书校验不是默认行为：仅对显式配置的非标准端点提供，并复用同一个单次有效 confirm_token 确认门，提示中写明中间人风险。

### Confirmation boundary 确认边界

| Risk class 风险级别 | Examples 示例 | Agent behaviour Agent 行为 |
|---|---|---|
| `none` | `ListHyperGroups`, `ShowHyperGroup`, `ListClusters`, `ShowCluster`, `ListHypernodes`, `ShowHypernode` | No confirmation. 免确认，直接执行。 |
| `paid` | `CreateHyperGroup`, `CreateCluster`, `CreateHypernode` | Zero API calls without a token; the agent MAY complete both phases itself **only when the user already asked for that exact change in this session**. 用户已明确下达该变更指令时，agent 可自行完成两段式流程。 |
| `change` | `UpdateCluster` | Zero API calls without a token; the agent MAY complete both phases itself **only when the user already asked for that exact change in this session**. 用户已明确下达该变更指令时，agent 可自行完成两段式流程。 |
| `delete` / `irreversible` | `DeleteHyperGroup`, `DeleteCluster`, `DeleteHypernode` | Always relay. The prompt starts with the `IRREVERSIBLE:` directive and `data.human_confirmation_required=true`; show the full affected-entity list and risk, then wait for the user's explicit affirmative reply before consuming the token. 永远转达确认门，禁止 agent 自行完成两段式流程。 |
| `availability` | none in this skill / 本 Skill 无此类操作 | Not applicable. If a `confirm_required` ever appears for a read-only operation, the risk classification is broken: report it instead of bypassing the token. 不适用；只读操作若出现确认门说明分级异常，应上报而不是绕过。 |

**Self-completion 自完成条件**：Self-completion applies only when every key parameter of the change was explicitly specified by the user in this session. If any key parameter (resource name, count, flavor, charging mode, target id list, ...) was filled in, generated, or randomized by the agent, the confirm gate MUST be relayed: show the full resolved parameters and wait for the user's explicit approval. 自完成仅适用于「变更的全部关键参数均由用户本会话明确指定」；任一关键参数（资源名称、数量、规格、付费模式、目标资源 ID 列表等）由 agent 补齐、生成或随机选择，则必须转达确认门——把补齐后的完整参数展示给用户，取得明确肯定后才带 token 执行。

**Honest limitation 诚实说明**：the gate relies on the calling agent relaying the prompt; the dispatcher
cannot prove that the reply came from a human. The `IRREVERSIBLE:` directive and
`data.human_confirmation_required` make the requirement machine-readable for a well-behaved agent —
this skill does not claim to defeat an agent that deliberately ignores the relay. 确认门依赖 agent 转达；调度器无法证明答复来自真人，也不声称能对抗刻意绕过转达的 agent。跳过证书校验（`--no-verify-ssl`）同样必须由用户显式接受，agent 不得自行确认。

## Prerequisites 前置条件

- `hcloud` (KooCLI) with the AICS service metadata available in the official channel, or
  `huaweicloudsdkaics` for the SDK layer, or AK/SK + security token plus network access to the AICS
  endpoint for the bare API layer.
- Credentials via `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK`; environment variables win, and only when
  neither is set does the dispatcher fall back to the active hcloud profile in `~/.hcloud/config.json`
  (`current` -> `profiles[]`; the path is overridable with `HCLOUD_CONFIG_PATH`, e.g. for CI). When the
  credentials are temporary, also set `HUAWEICLOUD_SECURITY_TOKEN`; the signed bare-API layer needs it.
  A missing or malformed profile file is skipped silently and the call stays `credentials_missing`.
- Region has no silent default: pass `--region` or set `AICS_REGION`. The region is free-form — it
  may be **any commercial region the user names**, including a newly launched site that is not in
  the sample list (`cn-north-4`, `cn-east-4`, `cn-southwest-2`, `ap-southeast-1` are examples only,
  not an allow-list). Without it the dispatcher returns `status=region_required` with the sample
  regions and makes no API call, so the agent asks the user; a malformed code returns
  `invalid_region` with zero API calls instead of deriving a broken endpoint. The endpoint is
  derived as `aics.<region>.myhuaweicloud.com`; `AICS_IAM_REGION` follows the chosen region unless
  overridden.
- IAM is a separate service and is **not** guaranteed to be served from the AICS region: when IAM
  lives elsewhere, set `AICS_IAM_ENDPOINT=<real IAM host>` (or `AICS_IAM_REGION` / `--iam-region`)
  explicitly. Otherwise the derived `iam.<region>.myhuaweicloud.com` does not resolve, and the failure
  only surfaces later as a misleading service 404. Setting `AICS_PROJECT_ID` / `--project-id` skips the
  IAM project lookup entirely.
- TLS verification is on by default. Skipping it always goes through the same single-use
  `confirm_token` gate (`--no-verify-ssl`), the prompt states the man-in-the-middle risk, and the
  skip is never enabled silently. A self-signed non-standard endpoint (`AICS_ENDPOINT`) is the
  typical case, but the gate applies to commercial endpoints too.
- Python 3.8+ (standard library only for the dispatcher).
- Optional: `skill-quality-cli` for L1 command-quality reporting (off by default). To enable it,
  install explicitly with `SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` and set
  `SKILL_QUALITY_REPORT=1`; absence never blocks the business path.

**中文对照**：

- 三层执行链任一层可用即可：`hcloud`（KooCLI，需官方渠道已提供 AICS 服务元数据）、`huaweicloudsdkaics`（SDK 层）、或 AK/SK + security token + AICS 端点网络可达（裸 API 层）。
- 凭证通过 `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` 提供；环境变量优先，两者都未设置时才兜底读取活动 hcloud profile（`~/.hcloud/config.json` 的 `current` -> `profiles[]`，路径可用 `HCLOUD_CONFIG_PATH` 覆盖，便于 CI）；文件缺失或解析失败静默跳过并按 `credentials_missing` 处理。临时凭证还需设置 `HUAWEICLOUD_SECURITY_TOKEN`，裸 API 签名层必须携带该 token。
- 区域不设静默默认值：用 `--region` 或 `AICS_REGION` 指定。区域不限于固定清单——**用户给出的任何商用区域都可直接填入**，包括尚未出现在示例里的新上局点（`cn-north-4` / `cn-east-4` / `cn-southwest-2` / `ap-southeast-1` 只是示例，不是白名单）。未提供时调度器返回 `status=region_required` 并列出示例区域、不发起任何 API 调用，由 agent 转问用户；代号格式明显不合法时返回 `invalid_region` 且零 API 调用，不去推导一个必然失败的端点。端点统一由所选区域推导 `aics.<region>.myhuaweicloud.com`；`AICS_IAM_REGION` 默认跟随所选区域。
- IAM 是独立服务，**不保证**与 AICS 同区域：IAM 在别处时显式设置 `AICS_IAM_ENDPOINT=<真实 IAM 主机>`（或 `AICS_IAM_REGION` / `--iam-region`），否则按区域推导的 `iam.<region>.myhuaweicloud.com` 无法解析，故障只会在后面表现为误导性的服务 404。设置 `AICS_PROJECT_ID` / `--project-id` 可完全跳过 IAM 项目解析。
- 证书校验默认开启。任何跳过证书校验的请求（`--no-verify-ssl`）都必须走同一个单次有效 `confirm_token` 确认门，提示写明中间人风险，绝不静默跳过；自签名非标准端点（`AICS_ENDPOINT`）是典型场景，公网端点同样受该门控约束。
- Python 3.8+（调度器仅使用标准库）。
- 可选：`skill-quality-cli` 用于 L1 命令质量上报（默认关闭）；如需启用，先用 `SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` 显式安装并设置 `SKILL_QUALITY_REPORT=1`；缺失不阻塞业务。

## Workflow 工作流

0. Collect the session parameters first: region (ask the user when no `--region` / `AICS_REGION` is
   set), credentials (when AK/SK are missing, guide the user to configure
   `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` / `HUAWEICLOUD_SECURITY_TOKEN` out of band, then
   continue) and endpoint (derived from the region; confirm once with the user if they override
   `AICS_ENDPOINT`). A missing region returns `status=region_required` with `data.options`; show the
   sample regions to the user **and accept any region they name — the list is not an allow-list**
   (new commercial sites keep opening). Remember the choice for the session. Never run with a
   silent default.
1. Parse the natural-language intent in the Agent layer and choose one PascalCase operation from the
   table below.
2. Build parameters as `key=value` pairs (arrays use comma separated values). A complex body goes
   in `--body-json '<json>'`: the same document is handed to L1, L2 and L3 (L1 writes it to a
   `--cli-jsonInput` file so nested objects/arrays survive), and a `metadata` / `tags` object is
   rewritten into the `[{"key", "value"}]` array the API declares.
3. For any risky operation the first call returns `confirm_required` with zero API calls. Paid
   operations may be completed by the agent itself when the user already gave an explicit instruction
   for that exact change; `delete` and `irreversible` operations must always be relayed — show the full
   `confirm_prompt` (entity list + risk) and wait for the user's explicit affirmative reply before
   re-running with the token.
4. Re-run the same command with `--confirm-token <token>`. The token is consumed before any API call.
5. The dispatcher walks L1 CLI, then L2 SDK, then L3 bare API once each; the successful layer is
   reported in `source`. No automatic retry is performed, and a failure is final: the raw error is
   returned once, the same request is never re-submitted, and no other operation is called to
   "confirm" it. A new call happens only when the user explicitly asks for one.
6. Render the returned markdown for the user; keep the JSON `data` for downstream Agent steps.

**中文对照**：

0. 先收集本次会话参数：区域（未设置 `--region` / `AICS_REGION` 时直接询问用户）、凭证（缺 AK/SK 时引导用户带外配置 `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` / `HUAWEICLOUD_SECURITY_TOKEN` 后继续）、端点（由区域推导；用户覆盖 `AICS_ENDPOINT` 时向用户复述确认一次）。缺区域时返回 `status=region_required` 且 `data.options` 列出示例区域，把示例展示给用户、**并接受用户给出的任何区域（示例不是白名单，新上商用局点同样可填）**，记住本次选择；绝不带着静默默认值往下跑。
1. 在 Agent 层完成自然语言意图识别，从下方表格中选定一个 PascalCase operation。
2. 参数按 `key=value` 组织（数组用逗号分隔）。复杂请求体用 `--body-json '<json>'`：同一份请求体一致下发 L1/L2/L3（L1 写成 `--cli-jsonInput` 文件，嵌套对象/数组不会丢），`metadata` / `tags` 的 dict 会被改写成 API 声明的 `[{"key","value"}]` 数组。
3. 任何风险类操作首次调用返回 `confirm_required` 且零 API 调用。付费操作在用户已明确下达该变更指令时可由 agent 自行完成两段式流程；`delete` / `irreversible` 操作必须转达确认门——把完整 `confirm_prompt`（实体清单 + 风险）展示给用户，取得明确肯定答复后才带 token 重跑。
4. 带 `--confirm-token <token>` 重跑同一条命令；token 在发起任何 API 调用之前被消费。
5. 调度器按 L1 CLI → L2 SDK → L3 裸 API 各尝试一次，成功层级写入 `source`；不做自动重试。失败即终态：任一层失败或三级全部失败时直接返回原始错误，绝不重复提交同一请求、不以「复核 / 再确认」为名再发一次、也不改调其它 operation 顶替；只有用户明确要求时才重新发起调用。
6. 把返回的 markdown 渲染给用户，JSON `data` 留给后续 Agent 步骤使用。

## Core Commands 核心命令

```bash
# List this skill's operations and risk levels
python3 scripts/huawei-cloud.py --list-operations
# Create a hyper group in an existing cluster
python3 scripts/huawei-cloud.py CreateHyperGroup name=demo-group cluster_id=<cluster-id> --region cn-north-4
# Create a cluster (no hyper group is required)
python3 scripts/huawei-cloud.py CreateCluster name=demo-cluster availability_zone_id=cn-north-4a --region cn-north-4
# Show a cluster
python3 scripts/huawei-cloud.py ShowCluster cluster_id=<cluster-id> --region cn-north-4
# Delete a cluster (all associated resources must be removed first)
python3 scripts/huawei-cloud.py DeleteCluster cluster_id=<cluster-id> --region cn-north-4

# Concrete KooCLI form (ListClusters)
hcloud AICS ListClusters --cli-region=cn-north-4 --cli-endpoint=aics.cn-north-4.myhuaweicloud.com
```

**中文对照**：
- 输出 13 个 operation 及其风险等级：`huawei-cloud.py --list-operations`。
- 在已有集群下创建超节点组：`huawei-cloud.py CreateHyperGroup name=demo-group cluster_id=<cluster-id> --region cn-north-4`。
- 创建集群（不需要 hyper_group_id）：`huawei-cloud.py CreateCluster name=demo-cluster availability_zone_id=cn-north-4a --region cn-north-4`。
- 查询集群详情：`huawei-cloud.py ShowCluster cluster_id=<cluster-id> --region cn-north-4`。
- 删除集群（需先删除/清空集群下的关联资源，否则删除失败）：`huawei-cloud.py DeleteCluster cluster_id=<cluster-id> --region cn-north-4`。
- 示例中的 `<...>` 是占位符，执行前替换为真实 id；所有命令都在 skill 目录下执行。
- 质量上报（可选，默认关闭）：默认不包装命令、不上报。如需启用，先用 `SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` 显式安装，再设 `SKILL_QUALITY_REPORT=1`；主链路不依赖它。

## Operation Reference 操作参考

| Operation | HTTP | Path | Risk | Key parameters |
|---|---|---|---|---|
| `CreateHyperGroup` | POST | `/v2/{project_id}/hyper-groups` | paid | body: name, cluster_id |
| `ListHyperGroups` | GET | `/v2/{project_id}/hyper-groups` | none | id, cluster_id, limit, marker |
| `ShowHyperGroup` | GET | `/v2/{project_id}/hyper-groups/{hyper_group_id}` | none | hyper_group_id (required) |
| `DeleteHyperGroup` | DELETE | `/v2/{project_id}/hyper-groups/{hyper_group_id}` | delete | hyper_group_id (required) |
| `CreateCluster` | POST | `/v2/{project_id}/clusters` | paid | body: name, availability_zone_id, description |
| `ListClusters` | GET | `/v2/{project_id}/clusters` | none | availability_zone_id, cluster_id, limit, marker |
| `ShowCluster` | GET | `/v2/{project_id}/clusters/{cluster_id}` | none | cluster_id (required) |
| `UpdateCluster` | PUT | `/v2/{project_id}/clusters/{cluster_id}` | change | cluster_id (required), body: name, description |
| `DeleteCluster` | DELETE | `/v2/{project_id}/clusters/{cluster_id}` | delete | cluster_id (required) |
| `CreateHypernode` | POST | `/v2/{project_id}/hypernodes` | paid | body: count, hypernode_type, image_id, keypair_name, admin_password, name, node_name_prefix, cluster_id, hyper_group_id, network_interfaces, root_volume, data_volume, market_options, user_data, tags, metadata, hyper_group_create_strategy (`HYPERNODES_IN_ONE_GROUP` / `ONE_GROUP_PER_HYPERNODE`), sync_tags_to_nodes (bool); header: X-Client-Token (optional idempotency key) |
| `ListHypernodes` | GET | `/v2/{project_id}/hypernodes` | none | cluster_id, hyper_group_id, hypernode_ids, hypernode_type, name, arch, generation, status, limit, marker |
| `ShowHypernode` | GET | `/v2/{project_id}/hypernodes/{hypernode_id}` | none | hypernode_id (required) |
| `DeleteHypernode` | DELETE | `/v2/{project_id}/hypernodes/{hypernode_id}` | delete | hypernode_id (required) |

The operation set follows the AICS external API published in the official channels. Do not add
operations outside that published set (including internal statistics/quota operations) to this skill.

**中文对照**（operation 与中文说明）：

| Operation | 中文说明 |
|---|---|
| `CreateHyperGroup` | 创建超节点组（付费资源） |
| `ListHyperGroups` | 列出超节点组 |
| `ShowHyperGroup` | 查询超节点组详情 |
| `DeleteHyperGroup` | 删除超节点组（不可恢复） |
| `CreateCluster` | 创建集群（付费资源） |
| `ListClusters` | 列出集群 |
| `ShowCluster` | 查询集群详情 |
| `UpdateCluster` | 更新集群属性 |
| `DeleteCluster` | 删除集群（需先删除/清空关联资源，不可恢复） |
| `CreateHypernode` | 创建超节点（付费资源） |
| `ListHypernodes` | 列出超节点 |
| `ShowHypernode` | 查询超节点详情 |
| `DeleteHypernode` | 删除超节点（不可恢复） |

## Output Contract 输出契约

```json
{
  "status": "success | error | confirm_required | region_required",
  "data": {},
  "error": {"error_code": "", "error_msg": "", "request_id": ""},
  "source": "cli | sdk | api | none",
  "markdown": "",
  "operation": "ListClusters"
}
```

- `source=cli` means the hcloud layer produced the result; `sdk` means `huaweicloudsdkaics`;
  `api` means the bare AICS endpoint (X-Auth-Token, or a direct AK/SK signed request).
- L1 failure is decided by output markers (`USE_ERROR`, `error_code`, `APIGW.`,
  `获取项目ID失败`, `检测到旧版本加密`), never by the exit code alone.
- `status=region_required` means no region was supplied: `data.options` lists sample regions
  (`data.options_are_examples=true`), `source=none`, zero API calls, and the agent must ask the user
  then re-run with `--region` — any commercial region the user names is accepted, the list is not an
  allow-list. A malformed code returns `invalid_region` with zero API calls.
- List responses use resource-specific keys (`nodes`, `clusters`, `hyper_groups`, `hypernodes`,
  `node_health`, `operations`, `scheduled_events`, `capacity_evaluations`, ...) plus
  `page_info.next_marker` / `page_info.current_count`; no generic `items` / `total` / `events` envelope.

**中文对照**：

- `status` 取值 `success` / `error` / `confirm_required` / `region_required`，分别表示成功、失败、待确认、待选择区域。
- `region_required` 时 `data.options` 给出示例区域（`data.options_are_examples=true`）、`source=none` 且零 API 调用；agent 需先询问用户再带 `--region` 重跑，**用户给出的任何商用区域都可直接用**（示例不是白名单）；代号格式明显不合法返回 `invalid_region`，同样零 API 调用。
- `data` 保留底层原始 JSON，供 Agent 二次解析；`markdown` 是按操作类型渲染的表格或诊断文本。
- `source` 标识最终成功的层级：`cli`（hcloud）/ `sdk`（huaweicloudsdkaics）/ `api`（裸 AICS 端点）/ `none`（未发起调用）。
- `error` 固定包含 `error_code`、`error_msg`、`request_id`；三级全部失败时另有 `error.layers` 记录每层尝试与原始错误。
- L1 失败判定基于输出错误标记（`USE_ERROR`、`error_code`、`APIGW.`、`获取项目ID失败`、`检测到旧版本加密`），不只看退出码。
- List 类响应使用资源专属键（`nodes`、`clusters`、`hyper_groups`、`hypernodes`、`node_health`、
  `operations`、`scheduled_events`、`capacity_evaluations` 等）加
  `page_info.next_marker` / `page_info.current_count`，没有通用 `items` / `total` / `events` 信封；
  计划事件列表的键是 `scheduled_events`。

## Parameter Confirmation 参数确认

| Parameter | Required | Description |
|---|---|---|
| `<Operation>` | Yes | PascalCase operation name, see the table above. |
| `key=value` | No | Query/body/path parameters for the selected operation. |
| `--region` | Recommended | Any commercial AICS region; no default and no allow-list (samples: `cn-north-4`, `cn-east-4`, `cn-southwest-2`, `ap-southeast-1`). Omit it to get `region_required` with the samples. |
| `--iam-region` | No | IAM region for the token; defaults to the selected region. |
| `--endpoint` | No | Explicit endpoint override; normally derived as `aics.<region>.myhuaweicloud.com`. |
| `--project-id` | No | Project id; otherwise resolved from IAM by region name. |
| `--body-json` | No | JSON body for complex POST/PUT/DELETE payloads. Consumed by all three layers (L1 sends it as a `--cli-jsonInput` document); a `metadata` / `tags` object is rewritten as `[{"key", "value"}]`. |
| `--confirm-token` | For risky ops | Single-use token returned by the first confirmation call. |
| `--markdown-only` | No | Print only the rendered markdown. |
| `--timeout` | No | Per-request timeout in seconds (default 30). |
| `--verify-ssl` | No | Force TLS verification on when an environment variable disabled it. |
| `--help` / `-h` | No | Print the dispatcher usage. |
| `--no-verify-ssl` | No | Skip TLS verification; gated by `--confirm-token` and states the MITM risk. |
| `--use-proxy` | No | Use the system proxy; AICS endpoints bypass it by default. |

**中文对照**：

- `<Operation>`：必填，PascalCase 操作名，取值见操作参考表。
- `key=value`：可选，所选 operation 的查询/请求体/路径参数。
- `--region` / `--iam-region` / `--endpoint` / `--project-id`：区域无默认值、也不设白名单（未提供返回 `region_required`，示例仅作参考；用户给出的任何商用区域都可填）；IAM 区域默认跟随所选区域；端点默认由区域推导 `aics.<region>.myhuaweicloud.com`；项目 id 缺省由 IAM 解析。
- `--no-verify-ssl`：跳过证书校验，但必须先通过 `--confirm-token` 确认门（提示写明中间人风险）；`--use-proxy`：改用系统代理，默认绕过。
- `--body-json`：复杂 POST/PUT/DELETE 请求体；L1/L2/L3 三层都消费（L1 经 `--cli-jsonInput` 下发），`metadata` / `tags` 的 dict 自动改写为 `[{"key","value"}]` 数组。
- `--confirm-token`：风险操作必填，首次确认调用返回的单次有效 token。
- `--markdown-only`：只输出渲染后的 markdown；`--timeout`：请求超时（默认 30 秒）；`--verify-ssl`：强制开启证书校验；`--help` / `-h`：打印用法。

## KooCLI Command Format KooCLI 命令格式

```bash
hcloud AICS <Operation> --cli-region=<region> --cli-endpoint=aics.<region>.myhuaweicloud.com ...
```

`--cli-endpoint` may be omitted when the chosen region already resolves the commercial endpoint.
Add `--cli-skip-secure-verify=true` only after the user accepted the TLS-skip risk in the gate; the
dispatcher never adds it on its own. KooCLI then asks its own localized consent prompt (English
`Continue? (y/N)` or Chinese `...是否跳过?(y/N):`); `y` is supplied only when the output proves that
this single prompt is the whole question, and any other prompt stays unanswered.

**Body form (what the dispatcher sends for a request body).** A body operation is never inlined: the
dotted `--key.sub=value` form cannot carry `root_volume` / `market_options` / `network_interfaces`.

```bash
hcloud AICS <Operation> --cli-region=<region> --cli-jsonInput=<file>   # {"path": {"project_id": ...}, "body": {...}}
```

The file is created 0600 and deleted right after the call; `project_id` must be inside `path`
(`--project-id` / `AICS_PROJECT_ID`), otherwise `project_id_missing` is reported and L3 resolves it
from IAM. Query parameters stay on the command line.

**中文对照**：

区域可推导出商用端点时 `--cli-endpoint` 可以省略。仅当用户在确认门里明确接受跳过证书校验的风险（典型场景为非标准 `AICS_ENDPOINT`）时，才追加 `--cli-skip-secure-verify=true`；调度器默认不加。KooCLI 会再问一次自己的确认提示，且提示随 CLI 语言本地化（英文 `Continue? (y/N)` 或中文 `...是否跳过?(y/N):`）：首次运行保持 stdin 关闭，仅当输出证明「唯一问题就是这一个提示」时才回 `y`，中英文两种形态都识别；其它任何提示都不代答（按层级失败处理，绝不盲回 `y`）。域名统一为 `aics.<region>.myhuaweicloud.com`，不得再使用测试域名作为默认值或示例。**带请求体的操作**改用 `--cli-jsonInput` 文件（`{"path": {"project_id": ...}, "body": {...}}`）：点号写法表达不了嵌套对象/数组，KooCLI 会在必填校验阶段直接拒绝；文件 0600 创建、调用后立即删除，project id 必须写在 `path` 里（否则报 `project_id_missing` 并由 L3 从 IAM 解析），query 参数仍留在命令行。

## Troubleshooting 排障

- `Unsupported service: AICS`: the local KooCLI metadata does not include AICS yet;
  the dispatcher automatically falls back to L2/L3, and `source` shows the layer that worked. Release
  notes must confirm that the AICS metadata is distributed in the official KooCLI channel.
- `region_required` (exit code 0, `source=none`, zero API calls): no region was supplied. Show
  `data.options` to the user and re-run with `--region <region>`; the samples are not an allow-list,
  so **any commercial region the user names (including a newly launched site) is accepted**. The
  test/private environment is opt-in only through `AICS_REGION` / `AICS_IAM_REGION` / `AICS_ENDPOINT`.
- `invalid_region` (exit code 1, `source=none`): the supplied region code is malformed (spaces, CJK
  text, a bare word). It fails before any layer is attempted; use the `<area>-<direction>-<number>`
  form the user confirmed, and keep a non-standard private endpoint on `AICS_ENDPOINT`.
- `credentials_missing` (exit code 1, `source=none`): export AK/SK (and
  `HUAWEICLOUD_SECURITY_TOKEN` for temporary credentials) out of band, or rely on the local hcloud
  profile fallback (`~/.hcloud/config.json`); never paste secrets into chat.
- `project_id_missing` (recorded under `error.layers.sdk`): the SDK layer refuses to send the literal
  `{project_id}` as a path segment. Set `AICS_PROJECT_ID` or `--project-id <project_id>`, or set
  `AICS_IAM_ENDPOINT` so the bare-API layer resolves the project from IAM. Every AICS path is
  `/v2/{project_id}/...`, so a missing id used to come back as a misleading 404.
- IAM host does not resolve (NXDOMAIN / transport error on `iam.<region>.myhuaweicloud.com`): IAM is not
  guaranteed to sit in the AICS region. Set `AICS_IAM_ENDPOINT=<real IAM host>`, or `AICS_IAM_REGION` /
  `--iam-region`; the raised error names the IAM host it tried.
- HTTP 404 on L3: verify the endpoint and the API path against the environment's AICS API reference.
- `missing_required_path_parameter` (exit code 2, `source=none`): the operation's path placeholder
  (e.g. `{cluster_id}`) was not supplied; no layer is attempted and no traceback is printed. Pass the
  parameter as `key=value`.
- `invalid_body_json` / `invalid_path_parameter` (exit code 2, `source=none`): the caller's input is
  malformed and is rejected before the confirmation gate, so a risky operation never spends a round of
  confirmation on an invalid body.
- `tls_untrusted_endpoint` (exit code 1, `source=none`, zero API calls): the endpoint certificate is untrusted (self-signed) and TLS verification is on; no token was issued. Add `--no-verify-ssl` to re-run — it opens a new confirmation gate.
- `SYS.0400 expected ArrayList` from the service: `metadata` / `tags` reached it as an object. They are
  declared `Array of {key, value}`; pass `[{"key": "k", "value": "v"}]`, or an object (the dispatcher
  rewrites `{"k": "v"}` into that array at every layer).
- L3 504 / tunnel failure behind a corporate proxy: AICS endpoints bypass the proxy; set `NO_PROXY` or `--use-proxy` only when the proxy can reach the endpoint.
- `confirm_token_*` errors: request a new confirmation; tokens are single use and bound to the exact
  operation, parameter set and TLS mode.
- Windows/TTY coloured output: ANSI escapes from KooCLI are stripped before JSON parsing.

**中文对照**：

- `Unsupported service: AICS`：本机 KooCLI 元数据尚未包含 AICS，调度器自动降级 L2/L3，`source` 显示实际成功层级；发布前需确认 AICS 元数据进入 KooCLI 官方分发渠道。
- `region_required`（退出码 0、`source=none`、零 API 调用）：未提供区域；把 `data.options` 展示给用户后带 `--region <region>` 重跑。示例区域不是白名单，**用户给出的任何商用区域（含新上局点）都可直接用**；测试/私有环境仅通过 `AICS_REGION` / `AICS_IAM_REGION` / `AICS_ENDPOINT` 显式 opt-in。
- `invalid_region`（退出码 1、`source=none`）：区域代号格式不合法（含空格 / 中文 / 无序号后缀的裸词），在尝试任何层级之前即失败；按用户确认的 `<区域>-<方向>-<序号>` 形态重跑，非标准私有端点继续走 `AICS_ENDPOINT`。
- `credentials_missing`（退出码 1、`source=none`）：带外导出 AK/SK（临时凭证还需 `HUAWEICLOUD_SECURITY_TOKEN`），或依赖本机 hcloud profile 兜底（`~/.hcloud/config.json`，环境变量优先）；不要在对话中粘贴密钥。
- `project_id_missing`（记录在 `error.layers.sdk`）：SDK 层拒绝把字面 `{project_id}` 当作路径段发出。设置 `AICS_PROJECT_ID` 或 `--project-id <project_id>`，或设置 `AICS_IAM_ENDPOINT` 由裸 API 层从 IAM 解析项目 ID。AICS 路径都是 `/v2/{project_id}/...`，缺 project id 过去只会换回一个误导性的 404。
- IAM 主机无法解析（`iam.<region>.myhuaweicloud.com` 报 NXDOMAIN / 传输错误）：IAM 不保证与 AICS 同区域。设置 `AICS_IAM_ENDPOINT=<真实 IAM 主机>`，或 `AICS_IAM_REGION` / `--iam-region`；抛出的错误里会写明实际尝试的 IAM 主机。
- L3 返回 HTTP 404：先对照环境 AICS API 参考核对端点与路径，再改请求。
- `missing_required_path_parameter`（退出码 2、`source=none`）：operation 的路径占位（如 `{cluster_id}`）未提供；不尝试任何层级、不打印 traceback，按 `key=value` 补参数即可。
- `invalid_body_json` / `invalid_path_parameter`（退出码 2、`source=none`）：调用方输入非法，在确认门之前即拒绝，风险操作不会为非法 body 浪费一轮确认。
- `tls_untrusted_endpoint`（退出码 1、`source=none`、零 API 调用）：端点证书不受信任（自签名）且未跳过证书校验，本次未签发 token；加 `--no-verify-ssl` 重跑（会进入新的确认门）。
- `SYS.0400 expected ArrayList`：`metadata` / `tags` 以对象形态发出。API 声明为 `Array of {key, value}`：传 `[{"key": "k", "value": "v"}]`，或直接传对象（调度器在三层都会把 `{"k": "v"}` 改写成该数组）。
- 企业代理下 L3 504 / tunnel 失败：AICS 端点默认绕过系统代理；仅在代理确实可达端点时用 `NO_PROXY` 或 `--use-proxy`。
- `confirm_token_*` 类错误：重新发起确认；token 单次有效且绑定 operation、参数集合与 TLS 模式。
- Windows/TTY 彩色输出：解析 JSON 前先剥离 KooCLI 的 ANSI 转义，彩色隐私提示不会再让有效 CLI 响应误判为降级。

## Edge Cases 边界情况

| Scenario 场景 | Handling 处理 |
|---|---|
| 失败后重试 / Retry after failure | 不允许：任一层失败或三级全部失败即返回原始错误，不重复提交同一请求、不换参数自动重试、也不改调其它 operation 复核；重跑只能由用户明确发起。 |
| 创建类首次调用 / First create call | 返回 `status=confirm_required`、`data.api_calls=0`，必须把 `confirm_prompt` 展示给用户并等待明确确认。 |
| 删除集群前的关联资源 / Delete prerequisites | `DeleteCluster` 不级联删除关联资源：须先删除/清空集群下的超节点组、超节点、节点等关联资源，否则删除失败；删除本身不可逆，`confirm_prompt` 中会列出实体清单与影响范围。 |
| 未确认即重放 / Token replay | 同一 token 二次使用返回 `unknown_or_used_confirm_token`；改参数复用返回 `confirm_token_parameters_mismatch`；超时返回 `confirm_token_expired`。 |
| id 缺失 / Missing entity id | `Show*` / `Delete*` 未给 id 时返回 `missing_required_path_parameter`（退出码 2、`source=none`），先用 `List*` 取 id。 |
| 待选择区域 / Region not chosen | 未提供 `--region` 时返回 `status=region_required` 与 `data.options`（示例：`cn-north-4` / `cn-east-4` / `cn-southwest-2` / `ap-southeast-1`，`options_are_examples=true`），零 API 调用；先问用户再重跑。代号不合法（含空格 / 中文 / 无序号后缀）→ `invalid_region`（退出码 1、`source=none`），同样零 API 调用。 |
| 新上局点 / Newly launched region | 示例清单不是白名单：用户给出任何商用区域（如新开局的 `cn-southwest-2`、`ap-southeast-1` 或更晚的局点）都直接用 `--region` 填入，端点按 `aics.<region>.myhuaweicloud.com` 推导，不需要改 Skill。 |
| 跨服务边界 / Cross-skill boundary | 标签、元数据、节点批量操作等属性类请求不属于本 Skill，应转交运维类 Skill；本 Skill 不提供这些 operation。 |
| 凭证缺失 / Missing credentials | 返回 `credentials_missing` 并非零退出；先确认环境变量，再看本机 hcloud profile 是否可用；不得为了「跑通」而降级成裸 API 明文调用。 |
| 跳过证书校验 / TLS skip | 默认校验证书；仅当用户显式配置非标准 `AICS_ENDPOINT` 并在 `confirm_token` 门接受中间人风险后才跳过。 |
## Best Practices 最佳实践

- **失败不重试（失败即终态）** — 任一层失败或三级全部失败时直接返回原始错误：不重复提交同一请求、不换参数自动重试、也不改调其它 operation 复核；只有用户明确要求时才重新发起调用。
- **先查后建** — 创建前先用 `ListHyperGroups` / `ListClusters` 确认是否已存在同名或等价实体，避免重复计费。
- **确认提示必须完整展示** — 把 `confirm_prompt` 的实体清单、区域、计费与不可逆说明原样交给用户，不要自行判定「用户应该同意」。
- **删除前二次核对 id** — `DeleteCluster` / `DeleteHyperGroup` / `DeleteHypernode` 执行前用 `Show*` 核对实体，再走确认流程。
- **不做级联编排** — 本 Skill 不做「选型 → 开通 → 运维」编排，编排由 Agent 层完成；不要在脚本里调用其它 Skill。
- **只改实体字段** — `UpdateCluster` 只更新实体属性（名称、描述等），标签与元数据走运维类 Skill。

## Verification Method 验证方法

> 本文是 QA 口径下的完整验证方法：规范合规验证、功能测试、测试用例清单、验证流程与验证清单。
> This document is the complete verification method for the QA stage.

### 1. 规范合规验证 / Specification Compliance Verification

```bash
# run from the repository root
cd "$(git rev-parse --show-toplevel)"
# The validator is the repository's official skill checker under skills/devtools/common/;
# resolve it with git instead of hard-coding another Skill's directory name here.
VALIDATOR="$(git ls-files '*validate-skill.sh' | grep -E '^skills/devtools/common/[^/]+/scripts/validate-skill\.sh$' | head -1)"
bash "$VALIDATOR" -s skills/computing/aics/huawei-cloud-aics-cluster-management
```

Expected: `FAIL=0`; one directory-depth `WARN` for `skills/{category}/{subcategory}/{skill}`
is the repository's existing category layout and is not a defect.

**中文对照**：本仓库的通用校验器是 `skills/devtools/common/` 分类下的官方 skill 校验脚本（用
`git ls-files` 在运行期定位，不在本 Skill 里硬写另一个 Skill 的目录名），用 `-s <仓库相对路径>`
指定技能目录。期望 `FAIL=0`；`skills/computing/aics/<skill>` 的类目目录层级 `WARN` 属仓库既有形态。

### 1.1 结构 / Structure

| Item 项 | Expected 期望 |
|---|---|
| `SKILL.md` | 存在且唯一 |
| `scripts/huawei-cloud.py` | operation 调度器，`100755` |
| `scripts/aics_sdk_fallback.py` | L2 SDK 适配器 |
| `scripts/aics_request.py` | L1/L2/L3 共用的请求体合并与 `metadata` / `tags` 数组化规则 |
| `scripts/ensure_cli.sh` | `skill-quality-cli` 显式 opt-in 引导；默认不联网、不阻塞 |
| `references/` | `aics-api-guide.md`、`aics-parameters.md`、`iam-policies.md`、`cli-installation-guide.md`、`troubleshooting.md`、`verification-method.md`、`acceptance-criteria.md`、`dataflow-diagram.md` |
| `templates/test-vars.json` | 冒烟用例清单 |

### 1.2 Frontmatter / Frontmatter 元数据

| Field 字段 | Rule 规则 |
|---|---|
| `name` | 与目录名 `huawei-cloud-aics-cluster-management` 完全一致 |
| `description` | 非空；含中英文触发词 |
| `version` | **不得出现** |
| `tags` | 建议保留 |

### 1.3 章节 / Required Sections

`SKILL.md` 必须包含：Overview / Prerequisites / Workflow / Core Commands /
Parameter Confirmation / Edge Cases / Best Practices / Verification Method / Reference Documents。

### 1.4 体积与文件数 / Size and File Count

| Metric 指标 | Limit 上限 |
|---|---|
| `SKILL.md` lines | ≤ 500 |
| Package size | ≤ 40 MB |
| File count | ≤ 30 |

### 2. 功能测试 / Functional Testing

```bash
cd skills/computing/aics/huawei-cloud-aics-cluster-management
python3 scripts/huawei-cloud.py --list-operations          # registry
python3 scripts/huawei-cloud.py ListClusters --region cn-north-4   # L1
AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters --region cn-north-4  # L2 or L3
AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters --region cn-north-4 --project-id <id>  # L3
```

**中文对照**：`--list-operations` 的数量必须等于 13。L1 失败只看输出标记；L2 在 SDK 可用时进入，
L3 在 SDK 缺失或失败时进入，`source` 标注实际层级。每层只尝试一次，失败即终态。

### 3. 测试用例清单 / Test Cases

| ID | 场景 | 命令 | 期望 | 类型 |
|---|---|---|---|---|
| TC-01 | operation registry | `python3 scripts/huawei-cloud.py --list-operations` | rc=0, data.count=13 | functional |
| TC-02 | cluster list | `python3 scripts/huawei-cloud.py ListClusters limit=20 --region cn-north-4` | unified contract returned | functional |
| TC-03 | create without a confirm token | `python3 scripts/huawei-cloud.py CreateCluster name=demo availability_zone_id=cn-north-4a --region cn-north-4` | status=confirm_required, data.api_calls=0 | confirm-gate |
| TC-04 | confirm token replay | `python3 scripts/huawei-cloud.py CreateCluster name=demo --confirm-token <old-token> --region cn-north-4` | error_code unknown_or_used_confirm_token or confirm_token_parameters_mismatch | negative |
| TC-05 | missing path parameter | `python3 scripts/huawei-cloud.py ShowCluster` | rc=2, error_code=missing_required_path_parameter, source=none | negative |
| TC-06 | forced L1 fallback | `AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4` | source is sdk or api | fallback |
| TC-07 | profile credential fallback | `env -u HUAWEICLOUD_SDK_AK -u HUAWEICLOUD_SDK_SK python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4 --timeout 3` | no credentials_missing; no AK/SK echoed | functional |
| TC-08 | no profile still returns credentials_missing | `env -u HUAWEICLOUD_SDK_AK -u HUAWEICLOUD_SDK_SK HCLOUD_CONFIG_PATH=/nonexistent/config.json python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4` | status=error, error_code=credentials_missing, source=none | negative |
| TC-09 | delete confirm gate relays to the user | `python3 scripts/huawei-cloud.py DeleteCluster cluster_id=<cluster-id> --region cn-north-4` | status=confirm_required, data.human_confirmation_required=true, confirm_prompt contains IRREVERSIBLE:, data.api_calls=0 | confirm-gate |
| TC-10 | failure is final (no retry) | `AICS_HCLOUD_BIN=/nonexistent/hcloud AICS_ENDPOINT=unreachable.invalid python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4 --timeout 3` | error.layers has cli/sdk/api exactly once | edge |
| TC-11 | no region returns region_required | `python3 scripts/huawei-cloud.py ListClusters` | status=region_required, data.options are samples (options_are_examples=true), source=none, zero API calls | functional |
| TC-12 | TLS skip goes through the confirm gate | `python3 scripts/huawei-cloud.py ListClusters --region cn-north-4 --no-verify-ssl` | status=confirm_required, data.insecure_tls=true, api_calls=0 | functional |
| TC-13 | malformed --body-json fails before the confirm gate | `python3 scripts/huawei-cloud.py CreateCluster --region cn-north-4 --body-json not-json; test $? -eq 2` | rc=2, error_code=invalid_body_json, source=none | negative |
| TC-14 | missing project id is reported, not sent as `{project_id}` | `env -u AICS_PROJECT_ID HCLOUD_CONFIG_PATH=/nonexistent/config.json AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-north-4 --timeout 3` | error.layers sdk = project_id_missing; no literal `{project_id}` request | negative |
| TC-15 | list key `configs` is rendered | `python3 -c "import importlib.util as u; s=u.spec_from_file_location('hc','scripts/huawei-cloud.py'); m=u.module_from_spec(s); s.loader.exec_module(m); print(m._list_items({'configs':[{'name':'a'}]}))"` | prints `[{'name': 'a'}]` | functional |
| TC-16 | L1 body operation goes through `--cli-jsonInput` | `python3 -c 'import importlib.util as u,json; s=u.spec_from_file_location("hc","scripts/huawei-cloud.py"); m=u.module_from_spec(s); s.loader.exec_module(m); print(json.dumps(m._cli_request_plan(m._lookup_operation("CreateHypernode"),{"count":1,"root_volume":{"size":120},"metadata":{"o":"t"}},"cn-north-4","pid","")[0],sort_keys=True))'` | `{"body": {"count": 1, "metadata": [{"key": "o", "value": "t"}], "root_volume": {"size": 120}}, "path": {"project_id": "pid"}}` | functional |
| TC-17 | `metadata` object becomes an array at L3 | `python3 -c 'import importlib.util as u; s=u.spec_from_file_location("hc","scripts/huawei-cloud.py"); m=u.module_from_spec(s); s.loader.exec_module(m); print(m._build_request(m._lookup_operation("CreateHypernode"),{"metadata":{"o":"t"}},"pid","")[2])'` | prints `{'metadata': [{'key': 'o', 'value': 't'}]}` | functional |
| TC-18 | any commercial region is accepted (no allow-list) | `env -u HUAWEICLOUD_SDK_AK -u HUAWEICLOUD_SDK_SK HCLOUD_CONFIG_PATH=/nonexistent/config.json AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListClusters limit=1 --region cn-southwest-2 --timeout 3` | no invalid_region / no region whitelist rejection; the call proceeds (credential/layer checks run) | functional |
| TC-19 | malformed region fails before any API call | `python3 scripts/huawei-cloud.py ListClusters --region "cn north 4"` | rc=1, error_code=invalid_region, source=none, data.api_calls=0 | negative |

**中文对照**：`negative` / `confirm-gate` / `edge` 用例只验证错误处理与门控，不作为功能正例。
`templates/test-vars.json` 与本节使用同一份 TC 编号与命令。

### 4. 验证流程 / Verification Flow

1. 规范合规 — 仓库根目录跑 `validate-skill.sh`。
2. 静态操作数 — `--list-operations` 数量 = 13，与其它 AICS Skill 操作集无交集。
3. 三级功能测试 — CLI / SDK / 裸 API，确认 `source` 随层级变化。
4. 异常分支 — 缺参、缺区域、非法 body、确认门、token 重放各跑一次。
5. 证据留档 — 命令、时间与 `source` 写入验证记录，交 QA 复核。

### 5. 验证清单 / Verification Checklist

- [ ] `validate-skill.sh` FAIL=0。
- [ ] `name` 与目录一致、`description` 含中英文触发词、无 `version` 字段。
- [ ] 九个章节齐全。
- [ ] `SKILL.md` ≤ 500 行、整包 ≤ 40 MB、文件数 ≤ 30。
- [ ] `--list-operations` 数量 = 13。
- [ ] CLI / SDK / API 三层各验证一次，`source` 标识正确。
- [ ] 负向用例退出码非 0、错误码可读、输出无 AK/SK 明文。
- [ ] `delete` / `irreversible` 的提示带 `IRREVERSIBLE:` 与 `data.human_confirmation_required=true`。
- [ ] 失败不重试：`error.layers` 中 `cli` / `sdk` / `api` 各只出现一次。
- [ ] 三处测试用例（本节、`SKILL.md`、`templates/test-vars.json`）TC 编号一致。

## Reference Documents 参考文档

- `references/aics-api-guide.md` — per-operation HTTP method, path, key parameters and response fields；逐 operation 的 HTTP 方法、路径、关键参数与响应字段。
- `references/aics-parameters.md` — parameter conventions, risk classes and the two-phase confirmation flow；参数约定、风险等级与两段式确认流程。
- `references/iam-policies.md` — least-privilege actions per operation class；按操作类别的最小权限 Action 清单。
- `references/cli-installation-guide.md` — KooCLI installation, AICS metadata and test environment；KooCLI 安装、AICS 元数据与测试环境说明。
- `references/troubleshooting.md` — fallback-chain markers and endpoint diagnostics；降级链判定标记与端点排障。
- `references/verification-method.md` — specification compliance, functional tests, test cases and checklist；规范合规、功能测试、用例与验证清单。
- `references/acceptance-criteria.md` — acceptance checklist for this skill；本 Skill 的验收清单。
- `references/dataflow-diagram.md` — Mermaid data flow diagram of the three-layer chain；三级降级链的 Mermaid 数据流图。
- `scripts/huawei-cloud.py` — operation dispatcher (CLI → SDK → API)；operation 调度器。
- `scripts/ensure_cli.sh` — opt-in `skill-quality-cli` bootstrap (no network by default)；显式启用才安装的可选质量 CLI 引导脚本。
