---
name: huawei-cloud-aics-node-management
description: |
  Node entities, batch operations, metadata, resource tags, attached resources and planned events.
  Triggers include: 批量开关机, 批量重启, 重装 OS, 切换 OS, 节点元数据, 资源标签, 挂载卷, 网卡, 弹性公网IP, 计划事件, batch node operations, batch start, batch stop, batch reboot, reinstall nodes, reimage nodes, node tags, attach volume, bind EIP.
  Unified chain: hcloud CLI -> huaweicloudsdkaics SDK -> bare AICS API. Output contract: status / data / error / source / markdown.
tags: [huawei-cloud, aics, intelligent-computing, node]
---

# AICS Node Management (operations) AICS 节点管理（运维）

## Overview 概述

Node entities, batch operations, metadata, resource tags, attached resources and planned events. The skill covers the 33 operations of the AICS external API published in the official channels.
This skill owns node-level operations and resource attributes (tags/metadata). Entity lifecycle of hyper groups, clusters and hypernodes belongs to the provisioning skill.

**中文对照**：本 Skill 面向华为云 AICS（超节点服务）的**节点运维**场景，覆盖 AICS 对外发布的外部接口中的 33 个 operation（节点实体 2 个、批量操作 7 个、元数据 4 个、资源标签 12 个、挂载物 6 个、计划事件 2 个）。本 Skill 负责节点实体与批量操作、元数据、资源标签、挂载物（卷/网卡/EIP）与计划事件；「实体 vs 属性」切分下，标签与元数据统一归本 Skill，集群 / 超节点组 / 超节点实体 CRUD 归开通类 Skill。变更类操作（付费 / 变更 / 删除 / 可用性影响 / 不可逆）一律走两段式 `confirm_token`，未确认时不发起任何 AICS API 调用。操作集合以 AICS 对外发布的外部接口为准。

## Safety and Confirmation 安全与确认

BatchReinstallNodes and BatchReimageNodes are irreversible (system disk wiped). Paid, change, delete, availability and irreversible classes all use the two-phase confirm_token flow; without a token zero API calls are made.

The dispatcher keeps a single-use `confirm_token` (bound to operation, parameters, the normalized
`--body-json` request body and the TLS mode, 10-minute TTL). A call without a valid token returns
`status=confirm_required` together with `confirm_prompt` and makes zero AICS API calls. The prompt
shows the full affected parameters and request body (sensitive fields masked). Reusing, mismatching
(including a changed body) or expiring a token is rejected with no API call.
All operations write their result to the unified output contract. Credentials come from environment
variables first (`HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` / `HUAWEICLOUD_SECURITY_TOKEN`); only when
they are unset does the dispatcher fall back to the active profile in `~/.hcloud/config.json`
(`current` -> `profiles[]`, fields `accessKeyId` / `secretAccessKey` / `securityToken` / `projectId`).
Environment variables always win so CI can override a local profile, and a missing or malformed
profile file is ignored silently (the call then keeps returning `credentials_missing`). No credential
value is ever printed, logged or persisted.

Skipping TLS verification is not a default: it is offered only for an explicitly configured
non-standard endpoint and uses the same single-use confirm_token gate, with the MITM risk in the prompt.

**中文对照**：本 Skill 的 33 个 operation 覆盖付费（`BatchCreateNodes` / `AttachNodeVolume` / `BindNodePublicip` 等）、变更（`BatchStartNodes` / `UpdateNodeMetadata` / `UpdateHypernodeMetadata` / `CreateNodeTags` 等）、删除、可用性影响（`BatchStopNodes` / `BatchRebootNodes`）与不可逆（`BatchReinstallNodes` / `BatchReimageNodes` 会清空系统盘）五类风险，全部走两段式 `confirm_token`；无 token 时零 API 调用，token 单次有效，绑定 operation、参数、归一化后的 `--body-json` 请求体与 TLS 模式；确认提示展示全量影响参数与请求体（敏感字段掩码）。 统一输出契约为 `status / data / error / source / markdown`；凭证优先取环境变量，未设置时兜底读取活动 hcloud profile（`~/.hcloud/config.json` 的 `current` -> `profiles[]` 中的 `accessKeyId` / `secretAccessKey` / `securityToken` / `projectId`），环境变量始终优先；文件缺失或解析失败时静默跳过并维持 `credentials_missing`，任何情况下不打印、不落盘、不写入日志。
跳过证书校验不是默认行为：仅对显式配置的非标准端点提供，并复用同一个单次有效 confirm_token 确认门，提示中写明中间人风险。

### Confirmation boundary 确认边界

| Risk class 风险级别 | Examples 示例 | Agent behaviour Agent 行为 |
|---|---|---|
| `none` | `ListNodes`, `ShowNode`, `ListProjectHypernodeTags`, `ListProjectNodeTags`, `CountHypernodesByTag`, `CountNodesByTag` | No confirmation. 免确认，直接执行。 |
| `paid` | `BatchCreateNodes`, `AttachNodeVolume`, `AttachNodeInterface`, `BindNodePublicip` | Zero API calls without a token; the agent MAY complete both phases itself **only when the user already asked for that exact change in this session**. 用户已明确下达该变更指令时，agent 可自行完成两段式流程。 |
| `change` | `BatchStartNodes`, `UpdateNodeMetadata`, `UpdateHypernodeMetadata`, `CreateHypernodeTags`, `CreateNodeTags`, `AcceptScheduledEvent` | Zero API calls without a token; the agent MAY complete both phases itself **only when the user already asked for that exact change in this session**. 用户已明确下达该变更指令时，agent 可自行完成两段式流程。 |
| `availability` | `BatchStopNodes`, `BatchRebootNodes` | Zero API calls without a token; the agent MAY complete both phases itself **only when the user already asked for that exact change in this session**. 用户已明确下达该变更指令时，agent 可自行完成两段式流程。 |
| `delete` / `irreversible` | `BatchDeleteNodes`, `DeleteNodeMetadata`, `DeleteHypernodeMetadata`, `DeleteHypernodeTags`, `DeleteNodeTags`, `DetachNodeVolume`, `DetachNodeInterface`, `UnbindNodePublicip`, `BatchReinstallNodes`, `BatchReimageNodes` | Always relay. The prompt starts with the `IRREVERSIBLE:` directive and `data.human_confirmation_required=true`; show the full affected-entity list and risk, then wait for the user's explicit affirmative reply before consuming the token. 永远转达确认门，禁止 agent 自行完成两段式流程。 |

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
- Region has no silent default: pass `--region` or set `AICS_REGION` (commercial candidates
  `cn-north-9`, `cn-east-4`, `cn-southwest-2`, `cn-north-12` — the regions that actually publish an
  AICS endpoint; `cn-north-4` has none). Without it the dispatcher returns `status=region_required` with the
  candidates and makes no API call, so the agent asks the user. The endpoint is derived as
  `aics.<region>.myhuaweicloud.com`; `AICS_IAM_REGION` follows the chosen region unless overridden, but IAM
  is a separate service — set `AICS_IAM_ENDPOINT` / `AICS_PROJECT_ID` elsewhere (see `references/troubleshooting.md`).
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
- 区域不设静默默认值：用 `--region` 或 `AICS_REGION` 指定（公网商用候选 `cn-north-9` / `cn-east-4` / `cn-southwest-2` / `cn-north-12`；`cn-north-4` 无 AICS 端点）。未提供时调度器返回 `status=region_required` 并列出候选、不发起任何 API 调用，由 agent 转问用户。端点统一由所选区域推导 `aics.<region>.myhuaweicloud.com`；`AICS_IAM_REGION` 默认跟随所选区域。IAM 是独立服务、不保证与 AICS 同区域：IAM 在别处时设 `AICS_IAM_ENDPOINT`，或设 `AICS_PROJECT_ID` 跳过 IAM 项目解析（详见 `references/troubleshooting.md`）。
- 证书校验默认开启。任何跳过证书校验的请求（`--no-verify-ssl`）都必须走同一个单次有效 `confirm_token` 确认门，提示写明中间人风险，绝不静默跳过；自签名非标准端点（`AICS_ENDPOINT`）是典型场景，公网端点同样受该门控约束。
- Python 3.8+（调度器仅使用标准库）。
- 可选：`skill-quality-cli` 用于 L1 命令质量上报（默认关闭）；如需启用，先用 `SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` 显式安装并设置 `SKILL_QUALITY_REPORT=1`；缺失不阻塞业务。

## Workflow 工作流

0. Collect the session parameters first: region (ask the user when no `--region` / `AICS_REGION` is
   set), credentials (when AK/SK are missing, guide the user to configure
   `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` / `HUAWEICLOUD_SECURITY_TOKEN` out of band, then
   continue) and endpoint (derived from the region; confirm once with the user if they override
   `AICS_ENDPOINT`). A missing region returns `status=region_required` with `data.options`; show the
   options to the user and remember the choice for the session. Never run with a silent default.
1. Parse the natural-language intent in the Agent layer and choose one PascalCase operation from the
   table below.
2. Build parameters as `key=value` pairs (arrays use comma separated values). A complex body goes
   in `--body-json '<json>'`: the same document is handed to L1, L2 and L3 (L1 writes it to a
   `--cli-jsonInput` file so nested objects/arrays survive), and a `metadata` / `tags` object is
   rewritten into the `[{"key", "value"}]` array the API declares.
3. For any risky operation the first call returns `confirm_required` with zero API calls. Paid and
   availability operations may be completed by the agent itself when the user already gave an explicit
   instruction for that exact change; `delete` and `irreversible` operations must always be relayed —
   show the full `confirm_prompt` (resource list + request body + risk) and wait for the user's explicit
   affirmative reply before re-running with the token.
4. Re-run the same command with `--confirm-token <token>`, keeping the operation, parameters and
   `--body-json` identical to what the user approved. The token is consumed before any API call; a
   changed body is rejected with `confirm_token_parameters_mismatch` and zero API calls.
5. The dispatcher walks L1 CLI, then L2 SDK, then L3 bare API once each; the successful layer is
   reported in `source`. No automatic retry is performed, and a failure is final: the raw error is
   returned once, the same request is never re-submitted, and no other operation is called to
   "confirm" it. A new call happens only when the user explicitly asks for one.
6. Render the returned markdown for the user; keep the JSON `data` for downstream Agent steps.

**中文对照**：

0. 先收集本次会话参数：区域（未设置 `--region` / `AICS_REGION` 时直接询问用户）、凭证（缺 AK/SK 时引导用户带外配置 `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` / `HUAWEICLOUD_SECURITY_TOKEN` 后继续）、端点（由区域推导；用户覆盖 `AICS_ENDPOINT` 时向用户复述确认一次）。缺区域时返回 `status=region_required` 且 `data.options` 列出候选，把候选展示给用户并记住本次选择，绝不带着静默默认值往下跑。
1. 在 Agent 层完成自然语言意图识别，从下方表格中选定一个 PascalCase operation。
2. 参数按 `key=value` 组织（数组用逗号分隔）。复杂请求体用 `--body-json '<json>'`：同一份请求体一致下发 L1/L2/L3（L1 写成 `--cli-jsonInput` 文件，嵌套对象/数组不会丢），`metadata` / `tags` 的 dict 会被改写成 API 声明的 `[{"key","value"}]` 数组。
3. 任何风险类操作首次调用返回 `confirm_required` 且零 API 调用。付费 / 可用性影响操作在用户已明确下达该变更指令时可由 agent 自行完成两段式流程；`delete` / `irreversible` 操作必须转达确认门——把完整 `confirm_prompt`（资源清单 + 请求体 + 风险）展示给用户，取得明确肯定答复后才带 token 重跑。
4. 带 `--confirm-token <token>` 重跑同一条命令，operation、参数与 `--body-json` 必须与用户批准时完全一致；token 在发起任何 API 调用之前被消费，请求体变化会被 `confirm_token_parameters_mismatch` 拒绝且零 API 调用。
5. 调度器按 L1 CLI → L2 SDK → L3 裸 API 各尝试一次，成功层级写入 `source`；不做自动重试。失败即终态：任一层失败或三级全部失败时直接返回原始错误，绝不重复提交同一请求、不以「复核 / 再确认」为名再发一次、也不改调其它 operation 顶替；只有用户明确要求时才重新发起调用。
6. 把返回的 markdown 渲染给用户，JSON `data` 留给后续 Agent 步骤使用。

## Core Commands 核心命令

```bash
# List this skill's operations and risk levels
python3 scripts/huawei-cloud.py --list-operations
# List nodes in a cluster
python3 scripts/huawei-cloud.py ListNodes cluster_id=<cluster-id> limit=20 --region cn-north-9
# Batch stop nodes (availability impact; replace the placeholders with real ids from ListNodes)
python3 scripts/huawei-cloud.py BatchStopNodes node_ids=<node-id-1>,<node-id-2> --region cn-north-9
# Reinstall the OS (irreversible)
python3 scripts/huawei-cloud.py BatchReinstallNodes node_ids=<node-id-1>,<node-id-2> keypair_name=<keypair-name> auto_start=true --region cn-north-9
# List tags of a node (use a real id from ListNodes; <node-id> is a placeholder)
python3 scripts/huawei-cloud.py ListNodeTags node_id=<node-id> --region cn-north-9
# Offline self-test (list rendering / body shaping; no API call)
python3 scripts/huawei-cloud.py --selftest

# Concrete KooCLI form (ListNodes)
hcloud AICS ListNodes --cli-region=cn-north-9 --cli-endpoint=aics.cn-north-9.myhuaweicloud.com
```

**中文对照**：
- 输出 33 个 operation 及其风险等级：`huawei-cloud.py --list-operations`。
- 列出集群内节点：`huawei-cloud.py ListNodes cluster_id=<cluster-id> limit=20 --region cn-north-9`。
- 批量关机（中断业务）：`huawei-cloud.py BatchStopNodes node_ids=<node-id-1>,<node-id-2> --region cn-north-9`（先用 `ListNodes` 取真实节点 id）。
- 批量重装 OS（不可逆）：`huawei-cloud.py BatchReinstallNodes node_ids=<node-id-1>,<node-id-2> keypair_name=<keypair-name> auto_start=true --region cn-north-9`。
- 列出节点标签：`huawei-cloud.py ListNodeTags node_id=<node-id> --region cn-north-9`；`<node-id>` 为占位符，先用 `ListNodes` 取真实节点 id。
- 离线自检：`huawei-cloud.py --selftest`，校验列表渲染与请求体整形，不发起任何 API 调用。
- 示例中的 `<...>` 是占位符，执行前替换为真实 id；所有命令都在 skill 目录下执行。
- 质量上报（可选，默认关闭）：默认不包装命令、不上报。如需启用，先用 `SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` 显式安装，再设 `SKILL_QUALITY_REPORT=1`；主链路不依赖它。

## Operation Reference 操作参考

| Operation | HTTP | Path | Risk | Key parameters |
|---|---|---|---|---|
| `ListNodes` | GET | `/v2/{project_id}/nodes` | none | limit, marker, cluster_id, hyper_group_id, hypernode_id, hypernode_ids, node_ids, node_type, name, availability_zone_id, status, tags, arch, generation, node_category |
| `ShowNode` | GET | `/v2/{project_id}/nodes/{node_id}` | none | node_id (required) |
| `BatchCreateNodes` | POST | `/v2/{project_id}/nodes` | paid | body: count, min_count, node_type, image_id, keypair_name, admin_password, name, cluster_id, network_interfaces, root_volume, data_volume, market_options, user_data, tags, metadata |
| `BatchStartNodes` | POST | `/v2/{project_id}/nodes/batch-start` | change | body: node_ids, hypernode_ids |
| `BatchStopNodes` | POST | `/v2/{project_id}/nodes/batch-stop` | availability | body: node_ids, hypernode_ids |
| `BatchRebootNodes` | POST | `/v2/{project_id}/nodes/batch-reboot` | availability | body: node_ids, hypernode_ids |
| `BatchReinstallNodes` | POST | `/v2/{project_id}/nodes/batch-reinstall` | irreversible | body: node_ids, hypernode_ids, user_data, auto_start, keypair_name |
| `BatchReimageNodes` | POST | `/v2/{project_id}/nodes/batch-reimage` | irreversible | body: node_ids, hypernode_ids, image_id, user_data, auto_start, keypair_name |
| `BatchDeleteNodes` | POST | `/v2/{project_id}/nodes/batch-delete` | delete | body: node_ids |
| `UpdateNodeMetadata` | POST | `/v2/{project_id}/nodes/{node_id}/metadata` | change | node_id (required), body: metadata |
| `DeleteNodeMetadata` | DELETE | `/v2/{project_id}/nodes/{node_id}/metadata/{key}` | delete | node_id (required), key (required) |
| `UpdateHypernodeMetadata` | POST | `/v2/{project_id}/hypernodes/{hypernode_id}/metadata` | change | hypernode_id (required), body: metadata |
| `DeleteHypernodeMetadata` | DELETE | `/v2/{project_id}/hypernodes/{hypernode_id}/metadata/{key}` | delete | hypernode_id (required), key (required) |
| `ListProjectHypernodeTags` | GET | `/v2/{project_id}/hypernodes/tags` | none | limit, offset |
| `ListProjectNodeTags` | GET | `/v2/{project_id}/nodes/tags` | none | limit, offset |
| `CountHypernodesByTag` | POST | `/v2/{project_id}/hypernodes/resource-instances/count` | none | body: without_any_tag, tags, matches |
| `CountNodesByTag` | POST | `/v2/{project_id}/nodes/resource-instances/count` | none | body: without_any_tag, tags, matches |
| `ListHypernodesByTag` | POST | `/v2/{project_id}/hypernodes/resource-instances/filter` | none | limit, offset, body: without_any_tag, tags, matches |
| `ListNodesByTag` | POST | `/v2/{project_id}/nodes/resource-instances/filter` | none | limit, offset, body: without_any_tag, tags, matches |
| `ListHypernodeTags` | GET | `/v2/{project_id}/hypernodes/{hypernode_id}/tags` | none | hypernode_id (required) |
| `ListNodeTags` | GET | `/v2/{project_id}/nodes/{node_id}/tags` | none | node_id (required) |
| `CreateHypernodeTags` | POST | `/v2/{project_id}/hypernodes/{hypernode_id}/tags/create` | change | hypernode_id (required), body: tags |
| `CreateNodeTags` | POST | `/v2/{project_id}/nodes/{node_id}/tags/create` | change | node_id (required), body: tags |
| `DeleteHypernodeTags` | POST | `/v2/{project_id}/hypernodes/{hypernode_id}/tags/delete` | delete | hypernode_id (required), body: tags |
| `DeleteNodeTags` | POST | `/v2/{project_id}/nodes/{node_id}/tags/delete` | delete | node_id (required), body: tags |
| `AttachNodeVolume` | POST | `/v2/{project_id}/nodes/{node_id}/volume-attachments` | paid | node_id (required), body: volume_id, delete_on_termination |
| `DetachNodeVolume` | DELETE | `/v2/{project_id}/nodes/{node_id}/volume-attachments/{volume_id}` | delete | node_id (required), volume_id (required) |
| `AttachNodeInterface` | POST | `/v2/{project_id}/nodes/{node_id}/interface-attachments` | paid | node_id (required), body: port_id, port_name, subnet_id, ip_address, security_groups, uboe_enable |
| `DetachNodeInterface` | DELETE | `/v2/{project_id}/nodes/{node_id}/interface-attachments/{port_id}` | delete | node_id (required), port_id (required) |
| `BindNodePublicip` | POST | `/v2/{project_id}/nodes/{node_id}/publicips` | paid | node_id (required), body: publicip_id |
| `UnbindNodePublicip` | DELETE | `/v2/{project_id}/nodes/{node_id}/publicips/{publicip_id}` | delete | node_id (required), publicip_id (required) |
| `ListScheduledEvents` | GET | `/v2/{project_id}/scheduled-events` | none | id, type, status, cluster_id, hypernode_id, limit, marker, node_id |
| `AcceptScheduledEvent` | POST | `/v2/{project_id}/scheduled-events/{scheduled_event_id}/accept` | change | scheduled_event_id (required) |

The operation set follows the AICS external API published in the official channels. Do not add
operations outside that published set (including internal statistics/quota operations) to this skill.

**中文对照**（operation 与中文说明）：

| Operation | 中文说明 |
|---|---|
| `ListNodes` | 列出节点 |
| `ShowNode` | 查询节点详情 |
| `BatchCreateNodes` | 批量创建节点（付费资源） |
| `BatchStartNodes` | 批量开机 |
| `BatchStopNodes` | 批量关机（中断节点上的业务） |
| `BatchRebootNodes` | 批量重启（中断节点上的业务） |
| `BatchReinstallNodes` | 批量重装 OS（系统盘被清空，不可逆） |
| `BatchReimageNodes` | 批量切换 OS 镜像（系统盘被清空，不可逆） |
| `BatchDeleteNodes` | 批量删除节点（不可恢复） |
| `UpdateNodeMetadata` | 更新节点元数据 |
| `DeleteNodeMetadata` | 删除节点元数据 |
| `UpdateHypernodeMetadata` | 更新超节点元数据 |
| `DeleteHypernodeMetadata` | 删除超节点元数据 |
| `ListProjectHypernodeTags` | 列出项目级超节点标签 |
| `ListProjectNodeTags` | 列出项目级节点标签 |
| `CountHypernodesByTag` | 按标签过滤统计超节点数量 |
| `CountNodesByTag` | 按标签过滤统计节点数量 |
| `ListHypernodesByTag` | 按标签过滤列出超节点 |
| `ListNodesByTag` | 按标签过滤列出节点 |
| `ListHypernodeTags` | 列出单个超节点的标签 |
| `ListNodeTags` | 列出单个节点的标签 |
| `CreateHypernodeTags` | 为超节点创建标签（资源属性变更） |
| `CreateNodeTags` | 为节点创建标签（资源属性变更） |
| `DeleteHypernodeTags` | 删除超节点标签 |
| `DeleteNodeTags` | 删除节点标签 |
| `AttachNodeVolume` | 为节点挂载卷（按量计费） |
| `DetachNodeVolume` | 卸载节点卷 |
| `AttachNodeInterface` | 为节点挂载网卡 |
| `DetachNodeInterface` | 卸载节点网卡 |
| `BindNodePublicip` | 为节点绑定弹性公网 IP（计费） |
| `UnbindNodePublicip` | 解绑节点弹性公网 IP |
| `ListScheduledEvents` | 列出计划（运维）事件 |
| `AcceptScheduledEvent` | 接受计划运维事件 |

## Output Contract 输出契约

```json
{
  "status": "success | error | confirm_required | region_required",
  "data": {},
  "error": {"error_code": "", "error_msg": "", "request_id": ""},
  "source": "cli | sdk | api | none",
  "markdown": "",
  "operation": "ListNodes"
}
```

- `source=cli` means the hcloud layer produced the result; `sdk` means `huaweicloudsdkaics`;
  `api` means the bare AICS endpoint (X-Auth-Token, or a direct AK/SK signed request).
- L1 failure is decided by output markers (`USE_ERROR`, `error_code`, `APIGW.`,
  `获取项目ID失败`, `检测到旧版本加密`), never by the exit code alone.
- `status=region_required` means no region was supplied: `data.options` lists the commercial
  candidates, `source=none`, zero API calls, and the agent must ask the user then re-run with
  `--region`.
- On total failure, `error.layers` records each attempted layer and the last raw error is returned.
- List responses use resource-specific keys (`nodes`, `clusters`, `hyper_groups`, `hypernodes`,
  `node_health`, `operations`, `scheduled_events`, `capacity_evaluations`, ...) plus
  `page_info.next_marker` / `page_info.current_count`; there is no generic `items` / `total` /
  `events` envelope. Namespaced event lists are returned under `scheduled_events`. The tag-filter
  `resource-instances` family is the exception: it returns top-level `total_count` + `resources`
  (`filter`) or only `total_count` (`count`), paginated with `limit` / `offset`.

**中文对照**：

- `status` 取值 `success` / `error` / `confirm_required` / `region_required`，分别表示成功、失败、待确认、待选择区域。
- `region_required` 时 `data.options` 给出公网商用候选、`source=none` 且零 API 调用；agent 需先询问用户再带 `--region` 重跑。
- `data` 保留底层原始 JSON，供 Agent 二次解析；`markdown` 是按操作类型渲染的表格或诊断文本。
- `source` 标识最终成功的层级：`cli`（hcloud）/ `sdk`（huaweicloudsdkaics）/ `api`（裸 AICS 端点）/ `none`（未发起调用）。
- `error` 固定包含 `error_code`、`error_msg`、`request_id`；三级全部失败时另有 `error.layers` 记录每层尝试与原始错误。
- L1 失败判定基于输出错误标记（`USE_ERROR`、`error_code`、`APIGW.`、`获取项目ID失败`、`检测到旧版本加密`），不只看退出码。
- List 类响应使用资源专属键（`nodes`、`clusters`、`hyper_groups`、`hypernodes`、`node_health`、
  `operations`、`scheduled_events`、`capacity_evaluations` 等）加
  `page_info.next_marker` / `page_info.current_count`，没有通用 `items` / `total` / `events` 信封；
  计划事件列表的键是 `scheduled_events`。**标签过滤的 `resource-instances` 族是例外**：`filter` 返回顶层
  `total_count` + `resources`，`count` 只返回 `total_count`，分页用 `limit` / `offset`。

## Parameter Confirmation 参数确认

| Parameter | Required | Description |
|---|---|---|
| `<Operation>` | Yes | PascalCase operation name, see the table above. |
| `key=value` | No | Query/body/path parameters for the selected operation. |
| `--region` | Recommended | AICS region; no default. Omit it to get `region_required` with the candidates. |
| `--iam-region` | No | IAM region for the token; defaults to the selected region. |
| `--endpoint` | No | Explicit endpoint override; normally derived as `aics.<region>.myhuaweicloud.com`. |
| `--project-id` | No | Project id; otherwise resolved from IAM by region name. |
| `--body-json` | No | JSON body for complex POST/PUT/DELETE payloads. Consumed by all three layers (L1 sends it as a `--cli-jsonInput` document); a `metadata` / `tags` object is rewritten as `[{"key", "value"}]`. |
| `--confirm-token` | For risky ops | Single-use token returned by the first confirmation call. |
| `--markdown-only` | No | Print only the rendered markdown. |
| `--timeout` | No | Per-request timeout in seconds (default 30). |
| `--verify-ssl` | No | Force TLS verification on when an environment variable disabled it. |
| `--help` / `-h` | No | Print the dispatcher usage. |
| `--selftest` | No | Run offline helper checks (list rendering / body shaping); no API call. |
| `--no-verify-ssl` | No | Skip TLS verification; gated by `--confirm-token` and states the MITM risk. |
| `--use-proxy` | No | Use the system proxy; AICS endpoints bypass it by default. |

**中文对照**：

- `<Operation>`：必填，PascalCase 操作名，取值见操作参考表。
- `key=value`：可选，所选 operation 的查询/请求体/路径参数。
- `--region` / `--iam-region` / `--endpoint` / `--project-id`：区域无默认值（未提供返回 `region_required`）；IAM 区域默认跟随所选区域；端点默认由区域推导 `aics.<region>.myhuaweicloud.com`；项目 id 缺省由 IAM 解析。
- `--no-verify-ssl`：跳过证书校验，但必须先通过 `--confirm-token` 确认门（提示写明中间人风险）；`--use-proxy`：改用系统代理，默认绕过。
- `--body-json`：复杂 POST/PUT/DELETE 请求体；L1/L2/L3 三层都消费（L1 经 `--cli-jsonInput` 下发），`metadata` / `tags` 的 dict 自动改写为 `[{"key","value"}]` 数组。
- `--confirm-token`：风险操作必填，首次确认调用返回的单次有效 token。
- `--markdown-only`：只输出渲染后的 markdown；`--timeout`：请求超时（默认 30 秒）；`--verify-ssl`：强制开启证书校验；`--help` / `-h`：打印用法；`--selftest`：运行离线自检（列表渲染 / 请求体整形，零 API 调用）。

## KooCLI Command Format KooCLI 命令格式

```bash
hcloud AICS <Operation> --cli-region=<region> --cli-endpoint=aics.<region>.myhuaweicloud.com ...
```

`--cli-endpoint` may be omitted when the chosen region already resolves the commercial endpoint.
Add `--cli-skip-secure-verify=true` only after the user accepted the TLS-skip risk in the
two-phase confirmation gate (typically for a self-signed non-standard `AICS_ENDPOINT`); the
dispatcher never adds it on its own. KooCLI's own consent prompt is localized (`Continue? (y/N)`
or `...是否跳过?(y/N):`); both are recognised and any other prompt stays unanswered.

**Body form (what the dispatcher sends for a request body).** A body operation is never inlined: the
dotted `--key.sub=value` form cannot carry nested objects / arrays, and KooCLI rejects such a call on
its own required-parameter check.

```bash
hcloud AICS <Operation> --cli-region=<region> --cli-jsonInput=<file>   # {"path": {"project_id": ...}, "body": {...}}
```

The file is created 0600 and deleted right after the call; `project_id` must be inside `path`
(`--project-id` / `AICS_PROJECT_ID`), otherwise `project_id_missing` is reported and L3 resolves it
from IAM. Query parameters stay on the command line.

**中文对照**：

区域可推导出商用端点时 `--cli-endpoint` 可以省略。仅当用户在确认门里明确接受跳过证书校验的风险（典型场景为非标准 `AICS_ENDPOINT`）时，才追加 `--cli-skip-secure-verify=true`；调度器默认不加。KooCLI 再问的确认提示随 CLI 语言本地化（`Continue? (y/N)` 或 `...是否跳过?(y/N):`），两种形态都识别，其它提示不代答。域名统一为 `aics.<region>.myhuaweicloud.com`，不得再使用测试域名作为默认值或示例。**带请求体的操作**改用 `--cli-jsonInput` 文件（`{"path": {"project_id": ...}, "body": {...}}`）：点号写法表达不了嵌套对象/数组，KooCLI 会在必填校验阶段直接拒绝；文件 0600 创建、调用后立即删除，project id 必须写在 `path` 里（否则报 `project_id_missing` 并由 L3 从 IAM 解析），query 参数仍留在命令行。

## Troubleshooting 排障

- `Unsupported service: AICS`: the local KooCLI metadata does not include AICS yet;
  the dispatcher automatically falls back to L2/L3, and `source` shows the layer that worked. Release
  notes must confirm that the AICS metadata is distributed in the official KooCLI channel.
- `region_required` (exit code 0, `source=none`, zero API calls): no region was supplied. Show
  `data.options` to the user and re-run with `--region <region>`; the test/private environment is
  opt-in only through `AICS_REGION` / `AICS_IAM_REGION` / `AICS_ENDPOINT`.
- `credentials_missing` (exit code 1, `source=none`): export AK/SK (and
  `HUAWEICLOUD_SECURITY_TOKEN` for temporary credentials) out of band, or rely on the local hcloud
  profile fallback (`~/.hcloud/config.json`); never paste secrets into chat.
- HTTP 404 on L3: verify the endpoint and the API path against the environment's AICS API reference
  before changing the request.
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
- L3 504 / tunnel failure behind a corporate proxy: AICS endpoints bypass the system proxy by default;
  set `NO_PROXY` or use `--use-proxy` only when the proxy really can reach the endpoint.
- `confirm_token_*` errors: request a new confirmation; tokens are single use and bound to the exact
  operation, parameter set, normalized `--body-json` request body and TLS mode. A changed body is
  reported as `confirm_token_parameters_mismatch` (the diff lists the changed fields, secrets masked).
- Failure is final: once every layer has failed the raw error is returned and no second request
  goes out — do not re-submit the same call, do not retry with tweaked parameters
  inside the skill, and do not call another operation to "confirm" the result. A new
  call only follows an explicit user request.
- Windows/TTY coloured output: ANSI escape sequences from KooCLI are stripped before JSON parsing, so a
  coloured privacy prompt can never turn a valid CLI response into a false fallback.

**中文对照**：

- `Unsupported service: AICS`：本机 KooCLI 元数据尚未包含 AICS，调度器自动降级 L2/L3，`source` 显示实际成功层级；发布前需确认 AICS 元数据进入 KooCLI 官方分发渠道。
- `region_required`（退出码 0、`source=none`、零 API 调用）：未提供区域；把 `data.options` 展示给用户后带 `--region <region>` 重跑，测试/私有环境仅通过 `AICS_REGION` / `AICS_IAM_REGION` / `AICS_ENDPOINT` 显式 opt-in。
- `credentials_missing`（退出码 1、`source=none`）：带外导出 AK/SK（临时凭证还需 `HUAWEICLOUD_SECURITY_TOKEN`），或依赖本机 hcloud profile 兜底（`~/.hcloud/config.json`，环境变量优先）；不要在对话中粘贴密钥。
- L3 返回 HTTP 404：先对照环境 AICS API 参考核对端点与路径，再改请求。
- `missing_required_path_parameter`（退出码 2、`source=none`）：operation 的路径占位（如 `{cluster_id}`）未提供；不尝试任何层级、不打印 traceback，按 `key=value` 补参数即可。
- `invalid_body_json` / `invalid_path_parameter`（退出码 2、`source=none`）：调用方输入非法，在确认门之前即拒绝，风险操作不会为非法 body 浪费一轮确认。
- `tls_untrusted_endpoint`（退出码 1、`source=none`、零 API 调用）：端点证书不受信任（自签名）且未跳过证书校验，本次未签发 token；加 `--no-verify-ssl` 重跑（会进入新的确认门）。
- `SYS.0400 expected ArrayList`：`metadata` / `tags` 以对象形态发出。API 声明为 `Array of {key, value}`：传 `[{"key": "k", "value": "v"}]`，或直接传对象（调度器在三层都会把 `{"k": "v"}` 改写成该数组）。
- 企业代理下 L3 504 / tunnel 失败：AICS 端点默认绕过系统代理；仅在代理确实可达端点时用 `NO_PROXY` 或 `--use-proxy`。
- `confirm_token_*` 类错误：重新发起确认；token 单次有效且绑定 operation、参数集合、归一化后的 `--body-json` 请求体与 TLS 模式。请求体变化会返回 `confirm_token_parameters_mismatch`（差异列表列出变化字段，敏感值掩码）。
- 失败即终态：三级全部失败时直接返回原始错误，不再发出第二次请求——不重复提交同一调用、不在 Skill 内换参数自动重试、也不改调其它 operation「复核」；只有用户明确要求时才重新发起调用。
- Windows/TTY 彩色输出：解析 JSON 前先剥离 KooCLI 的 ANSI 转义，彩色隐私提示不会再让有效 CLI 响应误判为降级。

## Edge Cases 边界情况

| Scenario 场景 | Handling 处理 |
|---|---|
| 失败后重试 / Retry after failure | 不允许：任一层失败或三级全部失败即返回原始错误，不重复提交同一请求、不换参数自动重试、也不改调其它 operation 复核；重跑只能由用户明确发起。 |
| 批量重装/切换 OS / Reinstall or reimage | 不可逆且清空系统盘：无 token 时零 API 调用；`confirm_prompt` 必须包含节点清单、完整请求体（`--body-json` 全量，敏感字段掩码）与风险说明；token 绑定该请求体，换载荷重跑返回 `confirm_token_parameters_mismatch`；拒绝或超时不发起任何调用。 |
| 批量关机/重启影响业务 / Stop or reboot | 属可用性影响类，必须确认；确认提示里说明会中断节点上的训练/推理任务。 |
| 混合批量请求 / Mixed batch | 一次批量请求应只包含同一集群、同一规格的节点，混批由服务端拒绝；失败时按原始错误返回，不自动重试。 |
| 空节点列表 / Empty node list | `node_ids` 为空时首次调用仍返回 `confirm_required`（`api_calls=0`，不发起调用）；调用方不得把确认提示当成成功，确认后空清单由服务端拒绝。缺路径参数（如 `ShowNode` 无 `node_id`）才是 `missing_required_path_parameter`（退出码 2）。 |
| id 缺失 / Missing entity id | `ShowNode` / `ListNodeTags` 等未给 id 时返回 `missing_required_path_parameter`，先用 `ListNodes` 取 id。 |
| 标签与元数据归属 / Attribute ownership | 标签、元数据统一归本 Skill；不要在开通类 Skill 里新增同类 operation。 |
| 待选择区域 / Region not chosen | 未提供 `--region` 时返回 `status=region_required` 与 `data.options`（`cn-north-9` / `cn-east-4` / `cn-southwest-2` / `cn-north-12`），零 API 调用；先问用户再重跑。 |
| 凭证缺失 / Missing credentials | 返回 `credentials_missing` 并非零退出；先确认环境变量，再看本机 hcloud profile 是否可用。 |
| 跳过证书校验 / TLS skip | 默认校验证书；仅当用户显式配置非标准 `AICS_ENDPOINT` 并在 `confirm_token` 门接受中间人风险后才跳过。 |
## Best Practices 最佳实践

- **失败不重试（失败即终态）** — 任一层失败或三级全部失败时直接返回原始错误：不重复提交同一请求、不换参数自动重试、也不改调其它 operation 复核；只有用户明确要求时才重新发起调用。
- **高危操作先小批量验证** — `BatchReinstallNodes` / `BatchReimageNodes` 先用单个节点验证镜像 id 与流程，再对整批执行。
- **确认提示保留原始风险文本** — 把节点清单、镜像 id、系统盘清空说明完整交给用户，不省略「不可逆」字样。
- **批量操作前先 `ListNodes`** — 确认目标节点状态（运行中/已停止）与所属集群，避免对错误节点执行批量动作。
- **标签操作用精确匹配** — 按标签过滤与批量操作时先 `ListNodesByTag` 复核命中集合，再执行变更。
- **计划事件及时处理** — `ListScheduledEvents` 定期巡检，`AcceptScheduledEvent` 需用户确认后再执行。

## Verification Method 验证方法

> 本 Skill 的完整验证方法（规范合规验证、功能测试、测试用例清单、验证流程与验证清单）见 `references/verification-method.md`。
> The complete QA verification method (compliance verification, functional tests, test cases, flow and checklist) lives in `references/verification-method.md`.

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
