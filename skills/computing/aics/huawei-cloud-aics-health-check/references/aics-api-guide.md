# AICS API Guide — huawei-cloud-aics-health-check

Endpoint pattern: `https://aics.<region>.myhuaweicloud.com`. A test or private endpoint is opt-in only through `AICS_ENDPOINT`; a scheme prefix (`https://`) is accepted and normalized.
All paths are prefixed with `/v2/{project_id}` and require an AICS token or AK/SK signature.

## Operations 操作清单

| Operation | HTTP | Path | Risk | Key parameters |
|---|---|---|---|---|
| `ListNodeHealth` | GET | `/v2/{project_id}/node-health/{cluster_id}` | none | cluster_id (required), limit, marker, node_category, hypernode_id |
| `ShowNodeHealthSummary` | GET | `/v2/{project_id}/node-health/{cluster_id}/summary` | none | cluster_id (required) |
| `ListOperations` | GET | `/v2/{project_id}/operations` | none | batch_id, operation_ids, types, status, cluster_id, limit, marker, node_ids, hypernode_ids, resource_scope |
| `ShowOperation` | GET | `/v2/{project_id}/operations/{operation_id}` | none | operation_id (required) |

**中文对照**（operation 与中文说明）：

| Operation | 中文说明 |
|---|---|
| `ListNodeHealth` | 列出节点级健康状态 |
| `ShowNodeHealthSummary` | 查询集群的节点级健康汇总 |
| `ListOperations` | 列出历史操作记录 |
| `ShowOperation` | 查询单条历史操作记录 |

## Response envelope 响应结构

AICS list responses do **not** use a generic `items`/`total`/`events` envelope. Each list
operation returns a resource-specific array plus `page_info`:

| Operation family | List key | Pagination |
|---|---|---|
| clusters | `clusters` | `page_info.next_marker` / `page_info.current_count` |
| hyper groups | `hyper_groups` | `page_info.next_marker` / `page_info.current_count` |
| hypernodes | `hypernodes` | `page_info.next_marker` / `page_info.current_count` |
| nodes | `nodes` | `page_info.next_marker` / `page_info.current_count` |
| node health | `node_health` (singular) | `page_info.next_marker` / `page_info.current_count` |
| operations | `operations` | `page_info.next_marker` / `page_info.current_count` |
| scheduled events | `scheduled_events` | `page_info.next_marker` / `page_info.current_count` |
| capacity evaluation | `capacity_evaluations` | `page_info.next_marker` / `page_info.current_count` |
| node types / hypernode types | `node_types` / `hypernode_types` | `page_info.next_marker` / `page_info.current_count` |
| images / software | `images` / `software` | `page_info.next_marker` / `page_info.current_count` |
| project tags | `tags` + `total_count` | `limit` / `offset` |
| node health summary | `health_summary` | not paginated |

Show operations return the entity object directly (`cluster`, `hyper_group`, `hypernode`,
`node`, `operation`, ...). The dispatcher preserves the raw JSON in `data` and renders a
table or a JSON block in `markdown`.

**中文对照**：AICS 的 List 类响应不使用通用 `items` / `total` / `events` 信封，而是
「资源专属键 + `page_info`」：`clusters`、`hyper_groups`、`hypernodes`、`nodes`、
`node_health`（单数）、`operations`、`scheduled_events`、`capacity_evaluations`、
`node_types` / `hypernode_types`、`images` / `software`；项目级标签为 `tags` + `total_count`；
健康汇总为 `health_summary`。分页字段是 `page_info.next_marker` / `page_info.current_count`。
Show 类操作直接返回实体对象。调度器把原始 JSON 原样保留在 `data`。

## Path verification 路径核对

Paths are taken from the published `huaweicloudsdkaics` v2 client (the AICS external API published in the official channels).
If a path returns 404 in a specific environment, verify it against that environment's AICS API
reference and record the correction in this file instead of guessing a new path in the dispatcher.

**中文对照**：路径取自公开发布的 `huaweicloudsdkaics` v2 客户端（对外发布的外部接口）。若某环境返回 404，应先对照该环境的 AICS API 参考核对，并把订正记录写回本文件；不要在调度器里猜路径。

## Request body 请求体

Body fields such as `metadata` and `tags` are declared `Array of {key, value}`, and `CreateHypernode`
also takes nested objects and arrays (`root_volume`, `data_volume`, `market_options`,
`network_interfaces`). The dispatcher therefore sends any operation with a body to L1 as a
`--cli-jsonInput` document (`{"path": {...}, "body": {...}}`), not as dotted `--key.sub=value`
arguments — KooCLI's required-parameter check rejects the dotted form for these fields, while still
answering with a plain `USE_ERROR` that has nothing to do with the real defect. L2 merges the same
document into the SDK request kwargs and L3 merges it into the HTTP body, so a body that L1 cannot
express is no longer silently dropped on the way down the chain.

**中文对照**：`metadata` / `tags` 等字段声明为 `Array of {key, value}`，`CreateHypernode` 还带
`root_volume`、`data_volume`、`market_options`、`network_interfaces` 等嵌套对象/数组。因此带请求体的
operation 在 L1 一律走 `--cli-jsonInput` 文档（`{"path": {...}, "body": {...}}`），不用点号参数——
点号写法会被 KooCLI 的必填校验直接拒绝，且只回一个与真实原因无关的 `USE_ERROR`。同一份文档会并入
L2 的 SDK 请求 kwargs 与 L3 的 HTTP body，L1 表达不了的请求体不会再在降级途中被静默丢弃。
