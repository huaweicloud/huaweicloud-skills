# AICS API Guide — huawei-cloud-aics-capacity-assessment

Endpoint pattern: `https://aics.<region>.myhuaweicloud.com`. A test or private endpoint is opt-in only through `AICS_ENDPOINT`; a scheme prefix (`https://`) is accepted and normalized.
All paths are prefixed with `/v2/{project_id}` and require an AICS token or AK/SK signature.

## Operations 操作清单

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
| capacity evaluation (zone) | `capacity_evaluations` | `page_info.next_marker` / `page_info.current_count` |
| cluster capacity evaluation | `cluster_capacity_evaluations` | `page_info.next_marker` / `page_info.current_count` |
| hyper-group capacity evaluation | `hyper_group_capacity_evaluations` | `page_info.next_marker` / `page_info.current_count` |
| node types / hypernode types | `node_types` / `hypernode_types` | `page_info.next_marker` / `page_info.current_count` |
| feature configs | `configs` | `page_info.next_marker` / `page_info.current_count` |
| image node types | `node_type_ids` (string array) | `page_info.next_marker` / `page_info.current_count` |
| image hypernode type families | `hypernode_type_families` (string array) | `page_info.next_marker` / `page_info.current_count` |
| images / software | `images` / `software` | `page_info.next_marker` / `page_info.current_count` |
| project tags | `tags` + `total_count` | `limit` / `offset` |
| node health summary | `health_summary` | not paginated |

Show operations return the entity object directly (`cluster`, `hyper_group`, `hypernode`,
`node`, `operation`, ...). The dispatcher preserves the raw JSON in `data` and renders a
table or a JSON block in `markdown`.

**中文对照**：AICS 的 List 类响应不使用通用 `items` / `total` / `events` 信封，而是
「资源专属键 + `page_info`」：`clusters`、`hyper_groups`、`hypernodes`、`nodes`、
`node_health`（单数）、`operations`、`scheduled_events`、`capacity_evaluations`（可用区容量）、
`cluster_capacity_evaluations`（集群容量）、`hyper_group_capacity_evaluations`（超节点组容量）、
`node_types` / `hypernode_types`、`configs`（特性配置）、`node_type_ids` / `hypernode_type_families`（镜像兼容列表，字符串数组）、
`images` / `software`；项目级标签为 `tags` + `total_count`；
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
