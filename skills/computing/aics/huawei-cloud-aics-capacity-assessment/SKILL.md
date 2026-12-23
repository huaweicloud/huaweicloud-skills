---
name: huawei-cloud-aics-capacity-assessment
description: |
  Read-only capacity, flavor, feature, image and software selection for AICS.
  Triggers include: AICS 容量评估, 区域有没有货, 什么规格, 可售查询, 选型, capacity evaluation, capacity assessment, availability query, list node types, list hypernode types, list images, list software.
  Unified chain: hcloud CLI -> huaweicloudsdkaics SDK -> bare AICS API. Output contract: status / data / error / source / markdown.
tags: [huawei-cloud, aics, intelligent-computing, capacity]
---

# AICS Capacity Assessment (selection) AICS 容量评估（选型）

## Overview 概述

Read-only capacity, flavor, feature, image and software selection for AICS. The skill covers the 12 operations of the AICS external API published in the official channels.
This skill is read-only: it never creates, updates or deletes any AICS resource.

**中文对照**：本 Skill 面向华为云 AICS（超节点服务）的**容量评估（选型）**场景，覆盖 AICS 对外发布的外部接口中的 12 个 operation（容量测算 3 个、规格查询 4 个、特性配置 1 个、镜像 3 个、软件 1 个）。本 Skill 只负责查询与选型测算，不涉及开通、变更与运维动作；实体生命周期由开通类 Skill 负责，节点与属性操作由运维类 Skill 负责。本 Skill 为只读能力：不会创建、更新或删除任何 AICS 资源。操作集合以 AICS 对外发布的外部接口为准，不包含内部接口。

## Safety and Confirmation 安全与确认

All business operations in this skill are read-only and are not confirmation-gated. The single-use
`confirm_token` gate applies only to an explicit TLS-verification skip (`--no-verify-ssl`), which the
user must accept. When that gate is used, a call without a valid token returns
`status=confirm_required` with `confirm_prompt` and makes zero AICS API calls; reusing, mismatching or
expiring a token is rejected with no API call.
All operations write their result to the unified output contract. Credentials come from environment
variables first (`HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` / `HUAWEICLOUD_SECURITY_TOKEN`); only when
they are unset does the dispatcher fall back to the active profile in `~/.hcloud/config.json`
(`current` -> `profiles[]`, fields `accessKeyId` / `secretAccessKey` / `securityToken` / `projectId`).
Environment variables always win so CI can override a local profile, and a missing or malformed
profile file is ignored silently (the call then keeps returning `credentials_missing`). No credential
value is ever printed, logged or persisted.

**中文对照**：本 Skill 的 12 个 operation 全部为只读操作（risk=none），不创建、不修改、不删除任何 AICS 资源，因此业务上不需要二次确认；调度器仍内置单次有效 `confirm_token` 机制作为统一契约的一部分。 统一输出契约为 `status / data / error / source / markdown`；凭证优先取环境变量，未设置时兜底读取活动 hcloud profile（`~/.hcloud/config.json` 的 `current` -> `profiles[]` 中的 `accessKeyId` / `secretAccessKey` / `securityToken` / `projectId`），环境变量始终优先；文件缺失或解析失败时静默跳过并维持 `credentials_missing`，任何情况下不打印、不落盘、不写入日志。

### Confirmation boundary 确认边界

| Risk class 风险级别 | Examples 示例 | Agent behaviour Agent 行为 |
|---|---|---|
| `none` | `ListCapacityEvaluation`, `ListHyperGroupCapacityEvaluation`, `ListClusterCapacityEvaluation`, `ListNodeTypes`, `ShowNodeType`, `ListHypernodeTypes` | No confirmation. 免确认，直接执行。 |
| `paid` / `change` / `availability` / `delete` / `irreversible` | none in this skill / 本 Skill 无此类操作 | Not applicable. If a `confirm_required` ever appears for a read-only operation, the risk classification is broken: report it instead of bypassing the token. 不适用；只读操作若出现确认门说明分级异常，应上报而不是绕过。 |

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
  `cn-north-4`, `cn-east-4`). Without it the dispatcher returns `status=region_required` with the
  candidates and makes no API call, so the agent asks the user. The endpoint is derived as
  `aics.<region>.myhuaweicloud.com`; `AICS_IAM_REGION` follows the chosen region unless overridden.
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
- 区域不设静默默认值：用 `--region` 或 `AICS_REGION` 指定（公网商用候选 `cn-north-4` / `cn-east-4`）。未提供时调度器返回 `status=region_required` 并列出候选、不发起任何 API 调用，由 agent 转问用户。端点统一由所选区域推导 `aics.<region>.myhuaweicloud.com`；`AICS_IAM_REGION` 默认跟随所选区域。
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
   options to the user and remember the choice for the session. Never run with a silent default.
1. Parse the natural-language intent in the Agent layer and choose one PascalCase operation from the
   table below.
2. Build parameters as `key=value` pairs (arrays use comma separated values). A complex body goes
   in `--body-json '<json>'`: the same document is handed to L1, L2 and L3 (L1 writes it to a
   `--cli-jsonInput` file so nested objects/arrays survive), and a `metadata` / `tags` object is
   rewritten into the `[{"key", "value"}]` array the API declares.
3. This skill is read-only, so no business operation needs confirmation. If a prompt does appear
   (TLS-skip gate or a misclassified operation), complete it only on the user's explicit instruction;
   a prompt carrying `IRREVERSIBLE:` or `data.human_confirmation_required=true` is always relayed.
4. Re-run the same command with `--confirm-token <token>`. The token is consumed before any API call.
5. The dispatcher walks L1 CLI, then L2 SDK, then L3 bare API once each; the successful layer is
   reported in `source`. No automatic retry is performed, and a failure is final: the raw error is
   returned once, the same request is never re-submitted, and no other operation is called to
   "confirm" it. A new call happens only when the user explicitly asks for one.
6. Render the returned markdown for the user; keep the JSON `data` for downstream Agent steps.

**中文对照**：

0. 先收集本次会话参数：区域（未设置 `--region` / `AICS_REGION` 时直接询问用户）、凭证（缺 AK/SK 时引导用户带外配置 `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` / `HUAWEICLOUD_SECURITY_TOKEN` 后继续）、端点（由区域推导；用户覆盖 `AICS_ENDPOINT` 时向用户复述确认一次）。缺区域时返回 `status=region_required` 且 `data.options` 列出候选，把候选展示给用户并记住本次选择，绝不带着静默默认值往下跑。
1. 在 Agent 层完成自然语言意图识别，从下方表格中选定一个 PascalCase operation。
2. 参数按 `key=value` 组织（数组用逗号分隔）。复杂请求体用 `--body-json '<json>'`：同一份请求体一致下发 L1/L2/L3（L1 写成 `--cli-jsonInput` 文件，嵌套对象/数组不会丢），`metadata` / `tags` 的 dict 会被改写成 API 声明的 `[{"key","value"}]` 数组。
3. 本 Skill 为只读，业务操作无需确认。若出现确认门（跳过证书校验门或分级异常），仅在用户明确指令下完成；带 `IRREVERSIBLE:` 或 `data.human_confirmation_required=true` 的提示一律转达用户。
4. 带 `--confirm-token <token>` 重跑同一条命令；token 在发起任何 API 调用之前被消费。
5. 调度器按 L1 CLI → L2 SDK → L3 裸 API 各尝试一次，成功层级写入 `source`；不做自动重试。失败即终态：任一层失败或三级全部失败时直接返回原始错误，绝不重复提交同一请求、不以「复核 / 再确认」为名再发一次、也不改调其它 operation 顶替；只有用户明确要求时才重新发起调用。
6. 把返回的 markdown 渲染给用户，JSON `data` 留给后续 Agent 步骤使用。

## Core Commands 核心命令

```bash
# List this skill's operations and risk levels
python3 scripts/huawei-cloud.py --list-operations
# Query purchasable flavors in an availability zone (exactly one flavor kind is required)
python3 scripts/huawei-cloud.py ListCapacityEvaluation availability_zone_id=cn-north-4a node_types=aics.a5-e-all.8.server --region cn-north-4
# Query remaining capacity of node types in a cluster
python3 scripts/huawei-cloud.py ListClusterCapacityEvaluation cluster_id=<cluster-id> node_types=aics.a5-e-all.8.server --region cn-north-4
# List node flavors
python3 scripts/huawei-cloud.py ListNodeTypes --region cn-north-4
# Show a node flavor
python3 scripts/huawei-cloud.py ShowNodeType node_type_id=<node-type-id> --region cn-north-4

# Concrete KooCLI form (ListNodeTypes)
hcloud AICS ListNodeTypes --cli-region=cn-north-4 --cli-endpoint=aics.cn-north-4.myhuaweicloud.com
```

**中文对照**：
- 输出 12 个 operation 及其风险等级（均为 none）：`huawei-cloud.py --list-operations`。
- 查询可用区可售规格：`huawei-cloud.py ListCapacityEvaluation availability_zone_id=cn-north-4a node_types=aics.a5-e-all.8.server --region cn-north-4`（`node_types` 与 `hypernode_types` 必须二选一）。
- 查询集群内节点规格的剩余容量：`huawei-cloud.py ListClusterCapacityEvaluation cluster_id=<cluster-id> node_types=aics.a5-e-all.8.server --region cn-north-4`。
- 列出节点规格：`huawei-cloud.py ListNodeTypes --region cn-north-4`。
- 查询节点规格详情：`huawei-cloud.py ShowNodeType node_type_id=<node-type-id> --region cn-north-4`。
- 示例中的 `<...>` 是占位符，执行前替换为真实 id；所有命令都在 skill 目录下执行。
- 质量上报（可选，默认关闭）：默认不包装命令、不上报。如需启用，先用 `SKILL_QUALITY_INSTALL=1 bash scripts/ensure_cli.sh` 显式安装，再设 `SKILL_QUALITY_REPORT=1`；主链路不依赖它。

## Operation Reference 操作参考

| Operation | HTTP | Path | Risk | Key parameters |
|---|---|---|---|---|
| `ListCapacityEvaluation` | GET | `/v2/{project_id}/capacity-evaluation` | none | availability_zone_id (required), node_types / hypernode_types (exactly one required), marker, limit (max 10, default 10) |
| `ListHyperGroupCapacityEvaluation` | GET | `/v2/{project_id}/hyper-group-capacity-evaluation` | none | hyper_group_id (required), hypernode_types (required), marker, limit (max 10, default 10) |
| `ListClusterCapacityEvaluation` | GET | `/v2/{project_id}/cluster-capacity-evaluation` | none | cluster_id (required), node_types / hypernode_types (exactly one required), marker, limit (max 10, default 10) |
| `ListNodeTypes` | GET | `/v2/{project_id}/node-types` | none | status, arch, generation, marker, limit |
| `ShowNodeType` | GET | `/v2/{project_id}/node-types/{node_type_id}` | none | node_type_id (required) |
| `ListHypernodeTypes` | GET | `/v2/{project_id}/hypernode-types` | none | family, status, arch, generation, hypernode_form, marker, limit |
| `ShowHypernodeType` | GET | `/v2/{project_id}/hypernode-types/{hypernode_type_id}` | none | hypernode_type_id (required) |
| `ListFeatureConfigs` | GET | `/v2/{project_id}/feature-configs` | none |  |
| `ListImages` | GET | `/v2/{project_id}/images` | none | limit, marker, image_ids, name, arch, hypernode_type_id, node_type_id, status |
| `ListImageHypernodeTypeFamilies` | GET | `/v2/{project_id}/images/{image_id}/hypernode-type-families` | none | image_id (required), limit, marker |
| `ListImageNodeTypes` | GET | `/v2/{project_id}/images/{image_id}/node-types` | none | image_id (required), limit, marker |
| `ListSoftware` | GET | `/v2/{project_id}/software` | none | limit, marker, software_type, family, status, version |

The operation set follows the AICS external API published in the official channels. Do not add
operations outside that published set (including internal statistics/quota operations) to this skill.

**中文对照**（operation 与中文说明）：

| Operation | 中文说明 |
|---|---|
| `ListCapacityEvaluation` | 查询可用区内节点/超节点规格是否有货 |
| `ListHyperGroupCapacityEvaluation` | 查询超节点组内各超节点规格的剩余容量 |
| `ListClusterCapacityEvaluation` | 查询集群内各节点规格的剩余容量 |
| `ListNodeTypes` | 列出当前账号可见的节点规格 |
| `ShowNodeType` | 查询节点规格详情 |
| `ListHypernodeTypes` | 列出当前账号可见的超节点规格 |
| `ShowHypernodeType` | 查询超节点规格详情 |
| `ListFeatureConfigs` | 列出 AICS 可选特性配置 |
| `ListImages` | 列出 AICS 支持的 OS 镜像 |
| `ListImageHypernodeTypeFamilies` | 列出镜像兼容的超节点规格族 |
| `ListImageNodeTypes` | 列出镜像兼容的节点规格 |
| `ListSoftware` | 列出 AICS 节点可用的软件包 |

## Output Contract 输出契约

```json
{
  "status": "success | error | confirm_required | region_required",
  "data": {},
  "error": {"error_code": "", "error_msg": "", "request_id": ""},
  "source": "cli | sdk | api | none",
  "markdown": "",
  "operation": "ListCapacityEvaluation"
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
  `node_health`, `operations`, `scheduled_events`, `capacity_evaluations`,
  `cluster_capacity_evaluations`, `hyper_group_capacity_evaluations`, `configs`, ...) plus
  `page_info.next_marker` / `page_info.current_count`; there is no generic `items` / `total` /
  `events` envelope. Namespaced event lists are returned under `scheduled_events`. The feature
  configuration list is returned under `configs`. The image compatibility endpoints return string
  arrays under `node_type_ids` / `hypernode_type_families`.

**中文对照**：

- `status` 取值 `success` / `error` / `confirm_required` / `region_required`，分别表示成功、失败、待确认、待选择区域。
- `region_required` 时 `data.options` 给出公网商用候选、`source=none` 且零 API 调用；agent 需先询问用户再带 `--region` 重跑。
- `data` 保留底层原始 JSON，供 Agent 二次解析；`markdown` 是按操作类型渲染的表格或诊断文本。
- `source` 标识最终成功的层级：`cli`（hcloud）/ `sdk`（huaweicloudsdkaics）/ `api`（裸 AICS 端点）/ `none`（未发起调用）。
- `error` 固定包含 `error_code`、`error_msg`、`request_id`；三级全部失败时另有 `error.layers` 记录每层尝试与原始错误。
- L1 失败判定基于输出错误标记（`USE_ERROR`、`error_code`、`APIGW.`、`获取项目ID失败`、`检测到旧版本加密`），不只看退出码。
- List 类响应使用资源专属键（`nodes`、`clusters`、`hyper_groups`、`hypernodes`、`node_health`、
  `operations`、`scheduled_events`、`capacity_evaluations`、`cluster_capacity_evaluations`、
  `hyper_group_capacity_evaluations`、`configs` 等）加
  `page_info.next_marker` / `page_info.current_count`，没有通用 `items` / `total` / `events` 信封；
  计划事件列表的键是 `scheduled_events`；特性配置列表的键是 `configs`；镜像兼容接口返回字符串数组 `node_type_ids` / `hypernode_type_families`。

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
| `--no-verify-ssl` | No | Skip TLS verification; gated by `--confirm-token` and states the MITM risk. |
| `--use-proxy` | No | Use the system proxy; AICS endpoints bypass it by default. |

**中文对照**：

- `<Operation>`：必填，PascalCase 操作名，取值见操作参考表。
- `key=value`：可选，所选 operation 的查询/请求体/路径参数。
- `--region` / `--iam-region` / `--endpoint` / `--project-id`：区域无默认值（未提供返回 `region_required`）；IAM 区域默认跟随所选区域；端点默认由区域推导 `aics.<region>.myhuaweicloud.com`；项目 id 缺省由 IAM 解析。
- `--no-verify-ssl`：跳过证书校验，但必须先通过 `--confirm-token` 确认门（提示写明中间人风险）；`--use-proxy`：改用系统代理，默认绕过。
- `--body-json`：复杂 POST/PUT/DELETE 请求体；L1/L2/L3 三层都消费（L1 经 `--cli-jsonInput` 下发），`metadata` / `tags` 的 dict 自动改写为 `[{"key","value"}]` 数组。
- `--confirm-token`：风险操作必填，首次确认调用返回的单次有效 token。
- `--markdown-only`：只输出渲染后的 markdown；`--timeout`：请求超时（默认 30 秒）；`--verify-ssl`：强制开启证书校验；`--help` / `-h`：打印用法。

## KooCLI Command Format KooCLI 命令格式

```bash
hcloud AICS <Operation> --cli-region=<region> --cli-endpoint=aics.<region>.myhuaweicloud.com ...
```

`--cli-endpoint` may be omitted when the chosen region already resolves the commercial endpoint.
Add `--cli-skip-secure-verify=true` only after the user accepted the TLS-skip risk in the
two-phase confirmation gate (typically for a self-signed non-standard `AICS_ENDPOINT`); the
dispatcher never adds it on its own. KooCLI then asks its own consent prompt, which is localized
(English `Continue? (y/N)` or Chinese `...是否跳过?(y/N):`). The first run keeps stdin closed and the
`y` is supplied only when the output proves that this single prompt is the whole question — both
languages are recognised, and any other prompt stays unanswered (a layer failure, never a blind `y`).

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

区域可推导出商用端点时 `--cli-endpoint` 可以省略。仅当用户在确认门里明确接受跳过证书校验的风险（典型场景为非标准 `AICS_ENDPOINT`）时，才追加 `--cli-skip-secure-verify=true`；调度器默认不加。KooCLI 会再问一次自己的确认提示，且提示随 CLI 语言本地化（英文 `Continue? (y/N)` 或中文 `...是否跳过?(y/N):`）：首次运行保持 stdin 关闭，仅当输出证明「唯一问题就是这一个提示」时才回 `y`，中英文两种形态都识别；其它任何提示都不代答（按层级失败处理，绝不盲回 `y`）。域名统一为 `aics.<region>.myhuaweicloud.com`，不得再使用测试域名作为默认值或示例。**带请求体的操作**改用 `--cli-jsonInput` 文件（`{"path": {"project_id": ...}, "body": {...}}`）：点号写法表达不了嵌套对象/数组，KooCLI 会在必填校验阶段直接拒绝；文件 0600 创建、调用后立即删除，project id 必须写在 `path` 里（否则报 `project_id_missing` 并由 L3 从 IAM 解析），query 参数仍留在命令行。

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
- `project_id_missing` (recorded under `error.layers.sdk`): the SDK layer refuses to send the literal
  `{project_id}` as a path segment. Set `AICS_PROJECT_ID` or `--project-id <project_id>`, or set
  `AICS_IAM_ENDPOINT` so the bare-API layer resolves the project from IAM. Every AICS path is
  `/v2/{project_id}/...`, so a missing id used to come back as a misleading 404.
- IAM host does not resolve (NXDOMAIN / transport error on `iam.<region>.myhuaweicloud.com`): IAM is not
  guaranteed to sit in the AICS region. Set `AICS_IAM_ENDPOINT=<real IAM host>`, or `AICS_IAM_REGION` /
  `--iam-region`; the raised error names the IAM host it tried.
- HTTP 404 on L3: verify the endpoint and the API path against the environment's AICS API reference
  before changing the request.
- `missing_required_path_parameter` (exit code 2, `source=none`): the operation's path placeholder
  (e.g. `{node_type_id}`) was not supplied; no layer is attempted and no traceback is printed. Pass the
  parameter as `key=value`.
- `invalid_body_json` / `invalid_path_parameter` (exit code 2, `source=none`): the caller's input is
  malformed and is rejected before the confirmation gate, so a risky operation never spends a round of
  confirmation on an invalid body.
- `SYS.0400 expected ArrayList` from the service: `metadata` / `tags` reached it as an object. They are
  declared `Array of {key, value}`; pass `[{"key": "k", "value": "v"}]`, or an object (the dispatcher
  rewrites `{"k": "v"}` into that array at every layer).
- L3 504 / tunnel failure behind a corporate proxy: AICS endpoints bypass the system proxy by default;
  set `NO_PROXY` or use `--use-proxy` only when the proxy really can reach the endpoint.
- `confirm_token_*` errors: request a new confirmation; tokens are single use and bound to the exact
  operation, parameter set and TLS mode.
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
- `project_id_missing`（记录在 `error.layers.sdk`）：SDK 层拒绝把字面 `{project_id}` 当作路径段发出。设置 `AICS_PROJECT_ID` 或 `--project-id <project_id>`，或设置 `AICS_IAM_ENDPOINT` 由裸 API 层从 IAM 解析项目 ID。AICS 路径都是 `/v2/{project_id}/...`，缺 project id 过去只会换回一个误导性的 404。
- IAM 主机无法解析（`iam.<region>.myhuaweicloud.com` 报 NXDOMAIN / 传输错误）：IAM 不保证与 AICS 同区域。设置 `AICS_IAM_ENDPOINT=<真实 IAM 主机>`，或 `AICS_IAM_REGION` / `--iam-region`；抛出的错误里会写明实际尝试的 IAM 主机。
- L3 返回 HTTP 404：先对照环境 AICS API 参考核对端点与路径，再改请求。
- `missing_required_path_parameter`（退出码 2、`source=none`）：operation 的路径占位（如 `{node_type_id}`）未提供；不尝试任何层级、不打印 traceback，按 `key=value` 补参数即可。
- `invalid_body_json` / `invalid_path_parameter`（退出码 2、`source=none`）：调用方输入非法，在确认门之前即拒绝，风险操作不会为非法 body 浪费一轮确认。
- `SYS.0400 expected ArrayList`：`metadata` / `tags` 以对象形态发出。API 声明为 `Array of {key, value}`：传 `[{"key": "k", "value": "v"}]`，或直接传对象（调度器在三层都会把 `{"k": "v"}` 改写成该数组）。
- 企业代理下 L3 504 / tunnel 失败：AICS 端点默认绕过系统代理；仅在代理确实可达端点时用 `NO_PROXY` 或 `--use-proxy`。
- `confirm_token_*` 类错误：重新发起确认；token 单次有效且绑定 operation、参数集合与 TLS 模式。
- 失败即终态：三级全部失败时直接返回原始错误，不再发出第二次请求——不重复提交同一调用、不在 Skill 内换参数自动重试、也不改调其它 operation「复核」；只有用户明确要求时才重新发起调用。
- Windows/TTY 彩色输出：解析 JSON 前先剥离 KooCLI 的 ANSI 转义，彩色隐私提示不会再让有效 CLI 响应误判为降级。

## Edge Cases 边界情况

| Scenario 场景 | Handling 处理 |
|---|---|
| 失败后重试 / Retry after failure | 不允许：任一层失败或三级全部失败即返回原始错误，不重复提交同一请求、不换参数自动重试、也不改调其它 operation 复核；重跑只能由用户明确发起。 |
| 区域无货 / No capacity in the zone | `ListCapacityEvaluation` 返回空 `capacity_evaluations` 或容量为 0 属正常查询结果，不代表失败；按返回值如实告知用户，不要换区域硬猜。 |
| 规格 id 缺失 / Missing flavor id | 调用 `ShowNodeType` / `ShowHypernodeType` 未给 id 时返回 `missing_required_path_parameter`（退出码 2、`source=none`），先用 `ListNodeTypes` / `ListHypernodeTypes` 取 id。 |
| KooCLI 元数据过旧 / Stale KooCLI metadata | `Unsupported service: AICS` 时自动降级 L2/L3，`source` 字段标明实际成功层级，不视为失败。 |
| 自签名证书 / Self-signed endpoint | 默认校验证书；跳过需经 `confirm_token` 确认门接受中间人风险（典型场景为自签名非标准 `AICS_ENDPOINT`，公网端点同样受门控）。 |
| 凭证缺失 / Missing credentials | 返回 `credentials_missing` 并非零退出；先确认环境变量，再看本机 hcloud profile 是否可用；绝不在对话中索要明文。 |
| 只读操作返回 confirm_required | 只读 operation 仅在用户请求跳过证书校验时进入确认门；不带 `--no-verify-ssl` 却出现 `confirm_required` 说明风险分级异常，应上报而不是绕过 token。 |

## Best Practices 最佳实践

- **失败不重试（失败即终态）** — 任一层失败或三级全部失败时直接返回原始错误：不重复提交同一请求、不换参数自动重试、也不改调其它 operation 复核；只有用户明确要求时才重新发起调用。
- **先 `ListCapacityEvaluation` 再下结论** — 先用容量评估接口拿到可售情况，再用规格/镜像/软件接口补齐规格细节，避免把「查不到」当成「没有货」。
- **用 `--list-operations` 自检** — 任何改动后先跑一次 `--list-operations`，确认 operation 数量仍为 12 且风险等级未漂移。
- **只读场景直接调用 L1** — 有 KooCLI 元数据时直接走 L1（最快），不要在只读场景手工强制降级。
- **占位符一律替换** — 示例里的 `<cluster-id>` 等占位符必须替换为真实值，否则会以 `missing_required_path_parameter` 退出。
- **不要新增对外发布接口之外的接口** — operation 集合以 AICS 对外发布的外部接口为准，statistics/quota 等接口不属于本 Skill。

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
bash "$VALIDATOR" -s skills/computing/aics/huawei-cloud-aics-capacity-assessment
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
| `name` | 与目录名 `huawei-cloud-aics-capacity-assessment` 完全一致 |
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
cd skills/computing/aics/huawei-cloud-aics-capacity-assessment
python3 scripts/huawei-cloud.py --list-operations          # registry
python3 scripts/huawei-cloud.py ShowNodeType node_type_id=<node-type-id> --region cn-north-4   # L1
AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ShowNodeType node_type_id=<node-type-id> --region cn-north-4  # L2 or L3
AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ShowNodeType node_type_id=<node-type-id> --region cn-north-4 --project-id <id>  # L3
```

**中文对照**：`--list-operations` 的数量必须等于 12。L1 失败只看输出标记；L2 在 SDK 可用时进入，
L3 在 SDK 缺失或失败时进入，`source` 标注实际层级。每层只尝试一次，失败即终态。

### 3. 测试用例清单 / Test Cases

| ID | 场景 | 命令 | 期望 | 类型 |
|---|---|---|---|---|
| TC-01 | operation registry | `python3 scripts/huawei-cloud.py --list-operations` | rc=0, data.count=12 | functional |
| TC-02 | capacity evaluation list | `python3 scripts/huawei-cloud.py ListCapacityEvaluation availability_zone_id=cn-north-4a node_types=aics.a5-e-all.8.server limit=1 --region cn-north-4` | unified contract returned | functional |
| TC-03 | no region returns region_required | `python3 scripts/huawei-cloud.py ListNodeTypes limit=1` | status=region_required, data.options lists cn-north-4 / cn-east-4, source=none, zero API calls | functional |
| TC-04 | TLS skip goes through the confirm gate | `python3 scripts/huawei-cloud.py ListNodeTypes limit=1 --region cn-north-4 --no-verify-ssl` | status=confirm_required, data.insecure_tls=true, api_calls=0 | functional |
| TC-05 | malformed --body-json fails before the confirm gate | `python3 scripts/huawei-cloud.py ListNodeTypes --region cn-north-4 --body-json not-json; test $? -eq 2` | rc=2, error_code=invalid_body_json, source=none | negative |
| TC-06 | missing path parameter (ShowNodeType) | `python3 scripts/huawei-cloud.py ShowNodeType; test $? -eq 2` | rc=2, error_code=missing_required_path_parameter, source=none | negative |
| TC-07 | missing path parameter (ShowHypernodeType) | `python3 scripts/huawei-cloud.py ShowHypernodeType; test $? -eq 2` | rc=2, error_code=missing_required_path_parameter, source=none | negative |
| TC-08 | missing path parameter (ListImageNodeTypes) | `python3 scripts/huawei-cloud.py ListImageNodeTypes; test $? -eq 2` | rc=2, error_code=missing_required_path_parameter, source=none | negative |
| TC-09 | missing path parameter (ListImageHypernodeTypeFamilies) | `python3 scripts/huawei-cloud.py ListImageHypernodeTypeFamilies; test $? -eq 2` | rc=2, error_code=missing_required_path_parameter, source=none | negative |
| TC-10 | --markdown-only on the error path | `python3 scripts/huawei-cloud.py ShowNodeType --markdown-only | head -1 | grep -q "^###"` | first line is a markdown heading; rc=0 | functional |
| TC-11 | --markdown-only applies to --list-operations | `python3 scripts/huawei-cloud.py --list-operations --markdown-only | head -1 | grep -q "^#"` | first line is markdown (### Operations) | functional |
| TC-12 | ANSI-coloured CLI output still parses | `python3 -c "import importlib.util;spec=importlib.util.spec_from_file_location('h','scripts/huawei-cloud.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);assert m._extract_json(chr(27)+'[1;93m[prompt]'+chr(27)+'[0m
{\"a\":1}')=={'a':1}"` | ANSI escape stripped; JSON body parsed | functional |
| TC-13 | forced L1 fallback | `AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListCapacityEvaluation limit=1 --region cn-north-4` | source is sdk or api | fallback |
| TC-14 | no profile still returns credentials_missing | `env -u HUAWEICLOUD_SDK_AK -u HUAWEICLOUD_SDK_SK HCLOUD_CONFIG_PATH=/nonexistent/config.json python3 scripts/huawei-cloud.py ListCapacityEvaluation limit=1 --region cn-north-4` | status=error, error_code=credentials_missing, source=none | negative |
| TC-15 | missing project id is reported, not sent as `{project_id}` | `env -u AICS_PROJECT_ID HCLOUD_CONFIG_PATH=/nonexistent/config.json AICS_HCLOUD_BIN=/nonexistent/hcloud python3 scripts/huawei-cloud.py ListCapacityEvaluation limit=1 --region cn-north-4 --timeout 3` | error.layers sdk = project_id_missing; no literal `{project_id}` request | negative |
| TC-16 | list key `configs` is rendered | `python3 -c "import importlib.util as u; s=u.spec_from_file_location('hc','scripts/huawei-cloud.py'); m=u.module_from_spec(s); s.loader.exec_module(m); print(m._list_items({'configs':[{'name':'a'}]}))"` | prints `[{'name': 'a'}]` | functional |

**中文对照**：`negative` / `confirm-gate` / `edge` 用例只验证错误处理与门控，不作为功能正例。
`templates/test-vars.json` 与本节使用同一份 TC 编号与命令。

### 4. 验证流程 / Verification Flow

1. 规范合规 — 仓库根目录跑 `validate-skill.sh`。
2. 静态操作数 — `--list-operations` 数量 = 12，与其它 AICS Skill 操作集无交集。
3. 三级功能测试 — CLI / SDK / 裸 API，确认 `source` 随层级变化。
4. 异常分支 — 缺参、缺区域、非法 body、确认门、token 重放各跑一次。
5. 证据留档 — 命令、时间与 `source` 写入验证记录，交 QA 复核。

### 5. 验证清单 / Verification Checklist

- [ ] `validate-skill.sh` FAIL=0。
- [ ] `name` 与目录一致、`description` 含中英文触发词、无 `version` 字段。
- [ ] 九个章节齐全。
- [ ] `SKILL.md` ≤ 500 行、整包 ≤ 40 MB、文件数 ≤ 30。
- [ ] `--list-operations` 数量 = 12。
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
