# AICS API Guide — huawei-cloud-aics-node-management

Endpoint pattern: `https://aics.<region>.myhuaweicloud.com`. A test or private endpoint is opt-in only through `AICS_ENDPOINT`; a scheme prefix (`https://`) is accepted and normalized.
All paths are prefixed with `/v2/{project_id}` and require an AICS token or AK/SK signature.

## Operations 操作清单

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

## Response envelope 响应结构

AICS list responses do **not** use a generic `items`/`total`/`events` envelope. Each list
operation returns a resource-specific array plus `page_info`; the tag-filter
`resource-instances` family is the exception: it returns top-level `total_count` + `resources`
(`filter`) or only `total_count` (`count`), paginated with `limit` / `offset`:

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
| resources by tag (filter, `/resource-instances/filter`) | `resources` + `total_count` | `limit` / `offset` |
| count by tag (`/resource-instances/count`) | `total_count` | not paginated |
| node health summary | `health_summary` | not paginated |

Show operations return the entity object directly (`cluster`, `hyper_group`, `hypernode`,
`node`, `operation`, ...). The dispatcher preserves the raw JSON in `data` and renders a
table or a JSON block in `markdown`.

**中文对照**：AICS 的 List 类响应不使用通用 `items` / `total` / `events` 信封，而是
「资源专属键 + `page_info`」：`clusters`、`hyper_groups`、`hypernodes`、`nodes`、
`node_health`（单数）、`operations`、`scheduled_events`、`capacity_evaluations`、
`node_types` / `hypernode_types`、`images` / `software`；项目级标签为 `tags` + `total_count`；
健康汇总为 `health_summary`。分页字段是 `page_info.next_marker` / `page_info.current_count`。
**标签过滤的 `resource-instances` 族是例外**：`filter` 返回顶层 `total_count` + `resources`，
`count` 只返回 `total_count`，分页用 `limit` / `offset`（不是 `page_info`）。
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
