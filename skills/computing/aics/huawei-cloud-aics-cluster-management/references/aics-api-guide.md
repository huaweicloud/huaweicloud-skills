# AICS API Guide — huawei-cloud-aics-cluster-management

Endpoint pattern: `https://aics.<region>.myhuaweicloud.com`. A test or private endpoint is opt-in only through `AICS_ENDPOINT`; a scheme prefix (`https://`) is accepted and normalized.
All paths are prefixed with `/v2/{project_id}` and require an AICS token or AK/SK signature.

## Operations 操作清单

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

Paths are taken from the published `huaweicloudsdkaics` v2 client (the AICS external API published
in the official channels).
If a path returns 404 in a specific environment, verify it against that environment's AICS API
reference and record the correction in this file instead of guessing a new path in the dispatcher.

**中文对照**：路径取自公开发布的 `huaweicloudsdkaics` v2 客户端（即官方渠道发布的 AICS 对外接口）。若某环境返回 404，应先对照该环境的 AICS API 参考核对，并把订正记录写回本文件；不要在调度器里猜路径。

## Request body 请求体

Body fields such as `metadata` and `tags` are declared `Array of {key, value}`, and `CreateHypernode`
also takes nested objects and arrays (`root_volume`, `data_volume`, `market_options`,
`network_interfaces`). `CreateHypernode` additionally accepts the optional
`hyper_group_create_strategy` (`HYPERNODES_IN_ONE_GROUP` or `ONE_GROUP_PER_HYPERNODE`) and
`sync_tags_to_nodes` (bool) body fields, plus the optional `X-Client-Token` request header for
idempotent retries. The dispatcher therefore sends any operation with a body to L1 as a
`--cli-jsonInput` document (`{"path": {...}, "body": {...}}`), not as dotted `--key.sub=value`
arguments — KooCLI's required-parameter check rejects the dotted form for these fields, while still
answering with a plain `USE_ERROR` that has nothing to do with the real defect. L2 merges the same
document into the SDK request kwargs and L3 merges it into the HTTP body, so a body that L1 cannot
express is no longer silently dropped on the way down the chain.

**中文对照**：`metadata` / `tags` 等字段声明为 `Array of {key, value}`，`CreateHypernode` 还带
`root_volume`、`data_volume`、`market_options`、`network_interfaces` 等嵌套对象/数组。`CreateHypernode`
另有两个可选请求体字段：`hyper_group_create_strategy`（`HYPERNODES_IN_ONE_GROUP` 或
`ONE_GROUP_PER_HYPERNODE`）与 `sync_tags_to_nodes`（布尔），并支持可选的 `X-Client-Token` 请求头用于
幂等重试。因此带请求体的 operation 在 L1 一律走 `--cli-jsonInput` 文档（`{"path": {...}, "body": {...}}`），不用点号参数——
点号写法会被 KooCLI 的必填校验直接拒绝，且只回一个与真实原因无关的 `USE_ERROR`。同一份文档会并入
L2 的 SDK 请求 kwargs 与 L3 的 HTTP body，L1 表达不了的请求体不会再在降级途中被静默丢弃。
