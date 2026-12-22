# 接口路径与方法（V2 推理服务，61 个）

> 所有路径前缀 `/v2/{project_id}`；鉴权：AK/SK 签名 或 IAM Token（X-Auth-Token/Bearer）。

| 操作 | HTTP | 路径 | 路径参数 | Query | Body 字段 |
|---|---|---|---|---|---|
| `batch_bind_infer_api_keys` | POST | `/services/{service_id}/api-keys/batch-bind` | service_id | — | key_ids |
| `batch_delete_infer_intranet_connections` | POST | `/intranet-connection/delete` | — | — | intranet_connection_ids |
| `batch_delete_infer_services` | POST | `/services/delete` | — | — | service_ids |
| `batch_unbind_infer_api_keys` | POST | `/services/{service_id}/api-keys/batch-unbind` | service_id | — | key_ids |
| `bind_infer_api_key` | POST | `/services/{service_id}/api-keys/{key_id}/bind` | service_id, key_id | — | — |
| `cancel_infer_deployment` | POST | `/services/{service_id}/deployments/{deployment_id}/interrupt` | service_id, deployment_id | — | — |
| `count_infer_services_by_tags` | POST | `/modelarts-service-v2/resource-instances/count` | — | workspace_id | matches, tags, without_any_tag |
| `create_infer_api_key` | POST | `/services/api-keys` | — | — | name, description, scope |
| `create_infer_deployment` | POST | `/services/{service_id}/deployments` | service_id | — | id, name, pool_id, count, system_log_dump_enable, unit_configs, weight, secret_type, secret_name, priority, high_avail_switch, schedule_strategy, version, version_id, description, framework, running_count, deploy_type, mirror_traffic_enable, mirror_traffic_weight, version_count, workload_type, update_at, model, advanced_config |
| `create_infer_deployment_hpa` | POST | `/services/{service_id}/deployments/{deployment_id}/hpa` | service_id, deployment_id | — | type, target_resource_id, target_resource_type, hpa_rules, workspace_id |
| `create_infer_hra` | POST | `/services/{service_id}/deployments/{deployment_id}/hra` | service_id, deployment_id | — | workspace_id, hra_rules, disable, min_replicas, max_replicas, scale_window |
| `create_infer_intranet_connection` | POST | `/intranet-connection` | — | — | service_id, scene, vpc_id, subnet_id, pool_id, type, dispatcher_group_id, custom_urls |
| `create_infer_service` | POST | `/services` | — | — | name, version, description, type, deploy_type, group_configs, runtime_config, upgrade_config, lts_strategy, log_configs, tags, workspace_id, schedule, custom_metrics_path, deploy_timeout_minutes, task_type, workload_type |
| `create_infer_service_tag` | POST | `/modelarts-service-v2/{resource_id}/tags/create` | resource_id | workspace_id | — |
| `create_infer_temp_api_key` | POST | `/services/api-keys/temp` | — | — | expire_time, workspace_id |
| `delete_infer_api_key` | DELETE | `/services/api-keys/{key_id}` | key_id | — | — |
| `delete_infer_deployment` | DELETE | `/services/{service_id}/deployments/{deployment_id}` | service_id, deployment_id | — | — |
| `delete_infer_deployment_hpa` | DELETE | `/services/{service_id}/deployments/{deployment_id}/hpa` | service_id, deployment_id | — | — |
| `delete_infer_deployment_instance` | DELETE | `/services/{id}/deployments/{deployment_name}/instances/{name}` | id, deployment_name, name | force, operation | — |
| `delete_infer_deployment_pod` | DELETE | `/services/{id}/deployments/{deployment_name}/instances/{instance_name}/pods/{name}` | id, deployment_name, instance_name, name | force | — |
| `delete_infer_deployment_version` | DELETE | `/services/{service_id}/deployments/{deployment_id}/versions/{version}` | service_id, version, deployment_id | — | — |
| `delete_infer_service_tag` | DELETE | `/modelarts-service-v2/{resource_id}/tags/delete` | resource_id | workspace_id | tags, resource_id |
| `list_infer_api_keys` | GET | `/services/api-keys` | — | scope, service_id, name, service_name, key_id, limit, offset, workspace_id, with_user_scope | — |
| `list_infer_cluster_flavors` | GET | `/services/flavors` | — | flavor_type, type, limit, offset | — |
| `list_infer_deployment_hpa_events` | GET | `/services/{service_id}/deployments/{deployment_id}/hpa/events` | service_id, deployment_id | limit, offset, sort_key, sort_dir | — |
| `list_infer_deployment_instances` | GET | `/services/{id}/deployments/{name}/instances` | id, name | status, limit, offset, instance_name | — |
| `list_infer_deployment_pod_events` | GET | `/services/{id}/deployments/{deployment_name}/instances/{instance_name}/pods/{name}/events` | id, deployment_name, instance_name, name | start_time, end_time | — |
| `list_infer_deployment_pods` | GET | `/services/{id}/deployments/{deployment_name}/instances/{name}/pods` | id, deployment_name, name | status, limit, offset, pod_name, pod_id, pod_node_ip, pod_node_name, pod_role_name | — |
| `list_infer_deployment_versions` | GET | `/services/{service_id}/deployments/{deployment_id}/versions` | service_id, deployment_id | sort_key, limit, offset | — |
| `list_infer_deployments` | GET | `/services/{service_id}/deployments` | service_id | sort_key, status, sort_dir, limit, offset, delete_after | — |
| `list_infer_intranet_connection_applications` | GET | `/intranet-connection/requests` | — | scene, status, id, service_id, service_name, vpc_id, vpc_name, pool_id, offset, limit, workspace_id, sort_dir, sort_key | — |
| `list_infer_intranet_connection_reviews` | GET | `/intranet-connection/reviews` | — | scene, id, applicant_domain_id, service_id, applicant_user_name, service_name, vpc_name, vpc_id, pool_id, sort_key, limit, offset, status, type | — |
| `list_infer_service_events` | GET | `/services/{service_id}/events` | service_id | event_type, start_time, end_time, event_info_key, limit, offset, sort_key, sort_dir | — |
| `list_infer_service_tags` | GET | `/modelarts-service-v2/tags` | — | workspace_id | — |
| `list_infer_services` | GET | `/services` | — | id, pool_id, pool_name, sort_key, status, name, auth_type, type, description, workspace_id, user_name, tags, asset_id, node_ip, sort_dir, limit, offset | — |
| `list_infer_services_by_tags` | POST | `/modelarts-service-v2/resource-instances/filter` | — | limit, offset, workspace_id | matches, tags, without_any_tag, limit, offset |
| `modify_infer_intranet_connections` | POST | `/intranet-connection/{id}/modify` | id | — | custom_urls |
| `show_infer_deployment` | GET | `/services/{service_id}/deployments/{deployment_id}` | service_id, deployment_id | — | — |
| `show_infer_deployment_hpa` | GET | `/services/{service_id}/deployments/{deployment_id}/hpa` | service_id, deployment_id | — | — |
| `show_infer_deployment_version` | GET | `/services/{service_id}/deployments/{deployment_id}/versions/{version}` | service_id, version, deployment_id | — | — |
| `show_infer_hra` | GET | `/services/{service_id}/deployments/{deployment_id}/hra` | service_id, deployment_id | — | — |
| `show_infer_service` | GET | `/services/{service_id}` | service_id | — | — |
| `show_infer_service_cluster` | GET | `/services/clusters/{id}` | id | — | — |
| `show_infer_service_tags` | GET | `/modelarts-service-v2/{resource_id}/tags` | resource_id | workspace_id | — |
| `start_infer_deployment` | POST | `/services/{service_id}/deployments/{deployment_id}/start` | service_id, deployment_id | — | — |
| `start_infer_service` | POST | `/services/{service_id}/start` | service_id | — | — |
| `stop_infer_deployment` | POST | `/services/{service_id}/deployments/{deployment_id}/stop` | service_id, deployment_id | — | — |
| `stop_infer_service` | POST | `/services/{service_id}/stop` | service_id | — | — |
| `switch_infer_deployment_version` | POST | `/services/{service_id}/deployments/{deployment_id}/versions/{version}/switch` | service_id, deployment_id, version | — | service_id, target_deployment_version, infer_name |
| `unbind_infer_api_key` | POST | `/services/{service_id}/api-keys/{key_id}/unbind` | service_id, key_id | — | — |
| `update_infer_deployment` | PUT | `/services/{service_id}/deployments/{deployment_id}` | service_id, deployment_id | — | id, name, pool_id, framework, count, deploy_type, system_log_dump_enable, unit_configs, weight, secret_type, secret_name, priority, high_avail_switch, description, advanced_config, model, mirror_traffic_enable, mirror_traffic_weight, status, deployment_task_limit, schedule_strategy |
| `update_infer_deployment_hpa` | PUT | `/services/{service_id}/deployments/{deployment_id}/hpa` | service_id, deployment_id | — | id, hpa_rules, workspace_id |
| `update_infer_deployment_scale` | PUT | `/services/{service_id}/deployments/{deployment_name}/scale` | service_id, deployment_name | — | count |
| `update_infer_hra` | PUT | `/services/{service_id}/deployments/{deployment_id}/hra` | service_id, deployment_id | — | workspace_id, hra_rules, disable, min_replicas, max_replicas, scale_window |
| `update_infer_intranet_connection` | PUT | `/intranet-connection/{id}` | id | — | action, reason |
| `update_infer_service` | PUT | `/services/{service_id}` | service_id | — | id, name, deploy_timeout_minutes, version, description, group_configs, runtime_config, upgrade_config, lts_strategy, log_configs, tags, workspace_id, schedule, custom_metrics_path, task_type |

## 模型预热（Checkpoint Warm-Up）— 资源池维度

| 接口名 | 方法 | 路径 | path_params | query_params | body |
|---|---|---|---|---|---|
| `create_ckpt_warm_up_task` | POST | `/pools/{pool_name}/ckpt-warm-up-task` | pool_name | — | metadata.labels, spec{provider, maxCacheSize, obsUrl, replicas, extendParams} |
| `list_ckpt_warm_up_tasks` | GET | `/pools/{pool_name}/ckpt-warm-up-task` | pool_name | — | — |
| `update_ckpt_warm_up_task` | PATCH | `/pools/{pool_name}/ckpt-warm-up-task/{ckpt_warm_up_task_name}` | pool_name, ckpt_warm_up_task_name | — | spec{replicas} — **Content-Type: application/merge-patch+json** |
| `delete_ckpt_warm_up_task` | DELETE | `/pools/{pool_name}/ckpt-warm-up-task/{ckpt_warm_up_task_name}` | pool_name, ckpt_warm_up_task_name | — | — |
| `show_ckpt_warm_up_task` | GET | `/pools/{pool_name}/ckpt-warm-up-task/{ckpt_warm_up_task_name}` | pool_name, ckpt_warm_up_task_name | — | — |

> 预热任务绑定到**资源池**（pool_name），不是服务维度。创建/修改 body 通过 `--body-json` / `--body-file` 传入。

## 易错点
- 规格查询 `list_infer_cluster_flavors` 支持 `type` 查询参数，取值范围仅 `MANAGED`（另支持 flavor_type / limit / offset）。
- 扩缩容 `update_infer_deployment_scale`：PUT，body `{"count":N}`，路径变量 `deployment_name`。
- 删除服务无单条，用 `batch_delete_infer_services`（`POST /services/delete`，body `{"service_ids":[...]}`）。
- 创建/更新服务 `workspace_id` 放 body 顶层；GET 查询需 `X-Workspace-Id` 头 + `?workspaceId=&workspace_id=` 双参数。
- 列表 instances/pods 的 `name` 用**部署ID**；运行日志 `service-log` 自动路由——已开启 LTS 走 LTS（hcloud LTS ListLogs），否则走 V2 `/log`（单数）WebSocket（AK/SK 握手，含部署中）。