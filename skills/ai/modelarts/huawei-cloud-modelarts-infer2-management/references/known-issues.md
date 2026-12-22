# 已知问题与错误码（真机验证）

本 skill 在 cn-north-4 / cn-southwest-2 真机验证中遇到的问题，按"现象 → 原因 → 处理"记录。

## 1. 创建/更新：`400 ModelArts.8179`
- 现象：创建在线服务报 `Resource pool does not exist or the x-infer service is disabled`。
- 原因：POST/PUT 请求的 `workspace_id` 没放在 **body 顶层**（放到了请求头或 URL 参数）。
- 处理：`workspace_id` 与 `name`/`type` 同级放 body 顶层。GET 查询则相反：需 `X-Workspace-Id` 头 + `?workspaceId=&workspace_id=` 双参数。

## 2. 创建：`400 ModelArts.6400 auth type / upgrade_config`
- 现象：`runtime_config.service_invoke.auth_type must be one of {TOKEN, API_KEY, NONE}`；`group_configs[0].advanced_config.upgrade_config must not be null`。
- 处理：`service_invoke.auth_type` 必填（如 `NONE`）；`advanced_config.upgrade_config` 必填（如 `{"type":"ROLLING","rolling_update":{"max_surge":"1%","max_unavailable":"1%"}}`）。

## 3. 创建：`400 Invalid image id`
- 现象：`field: 'group_configs[0].unit_configs[0].image.id', cause: 'Invalid image id'`。
- 原因：从已有服务 `show` 抄来的 `image.id` 是服务内部镜像记录 id，新建不可复用。
- 处理：SWR 源镜像**不带 `image.id`**，只给 `{"source":"SWR","swr_path":"<swr...>","category":"..."}`。

## 4. 创建：`400 ModelArts.6404 Flavor not found`
- 现象：flavor id 不被接受。
- 处理：flavor 从 `list_infer_cluster_flavors?type=MANAGED`（公共池）或 `show_infer_service_cluster`（专属池）取 `id`，按 `ascend.npu` 选卡数；不要用节点规格（ECS 物理机 flavor）。

## 5. 服务一直 CrashLoop：`ExitCode 1`，`home/ma-user/model/config.json not found`
- 现象：容器反复重启（Pod 事件 `BackOffStart` / `exited with ExitCode: 1`），日志显示 `home/ma-user/model/config.json not found`，`home/ma-user` 下只有 `code` 没有 `model`。
- 原因：只挂载了代码目录，**没有把模型权重挂到容器期望的 `home/ma-user/model/`**；或用了不带推理入口的通用开发镜像。
- 处理：用能起推理服务的镜像 + 正确启动命令 + 模型挂载（OBS 权重挂到 `home/ma-user/model/` 或脚本中的 `MODEL_PATH`）。重型 LLM 部署参考 `huawei-cloud-modelarts-vllm-ascend-model-deploy`。

## 6. 实例/Pod 状态与真实不符
- 现象：容器已 `Application startup complete`，但 `list_infer_deployment_instances` 报 `PENDING/ABNORMAL`、`running_pod_count=0`；且返回的 `pod_name` 不是真实 k8s pod 名。
- 处理：不要用该接口判断"是否真的在服务"；判活以 LTS 日志/推理端点为准。**列 instances/pods 的 `name` 用「部署ID」**（不是部署显示名 group-0）。

## 7. 运行日志：复数 `/logs` 404，真实为单数 `/log`（WebSocket）；LTS 保留
- 现象：`GET /v2/{project_id}/services/{id}/logs`（复数）→ `404 APIGW.0101`（不存在）。
- 处理：运行日志真实接口是 **`/log`（单数）WebSocket**（AK/SK 握手，含部署中）。`service-log` 自动路由：服务已开启 LTS（`lts_strategy`/`log_configs STDOUT ON`）→ 走 LTS（hcloud `LTS ListLogs`）；未开启 → 走 `/log` WebSocket。`--source auto|lts|ws` 可强制。

## 8. 扩缩容字段/方法
- 正确：`update_infer_deployment_scale` 是 **PUT**，body `{"count": N}`（**不是 `replicas`**），路径变量 `deployment_name`。

## 9. 删除服务无单条接口
- 用 `batch_delete_infer_services`（`POST /services/delete`，body `{"service_ids":[...]}`；单删传一个 id）。

## 10. 鉴权 401
- `401 decrypt token fail`：token 被截断/含非法字符 → 完整重新获取（正则提取、走 600 文件）。
- `400 ModelArts.6400 getProject() is null`：用了 domain scope 或 project_name 错误 → 改 project scope + 正确 PROJECT_NAME。


## 11. 运行日志 LTS 有入库延迟，部署早期查询为空
- 现象：新建/刚启动的服务已开启 LTS，但 `hcloud LTS ListLogs` 早期几分钟返回空（日志尚未入库），用 LTS 取日志"看起来没日志"。
- 处理：LTS 入库有延迟，**部署早期优先用 V2 `/log` WebSocket 实时跟随**（`service-log --follow --auto-retry` 的 auto 会先探测 LTS，空则自动回退 WS；或显式 `--source ws`）。服务稳定运行后再用 LTS 查询/增量轮询。
