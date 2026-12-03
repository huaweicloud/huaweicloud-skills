---
name: huawei-cloud-modelarts-infer2-management
description: |
  Manage Huawei Cloud ModelArts **infer 2.0 (新版在线推理服务 / V2 Online Inference Service)** through full-lifecycle operations. Covers all **61 V2 inference APIs across 10 domains**: service (create/list/show/update/batch-delete/start/stop), deployment units (create/list/show/update/delete/start/stop/cancel/scale, versions & gray switch, instances & pods), HPA autoscaling, HRA high-availability, service events, flavors & clusters, tags, API keys, intranet connections, and checkpoint warm-up (ckpt-warm-up-task). Uses **raw REST over /v2/{project_id}/...** because hcloud CLI does NOT expose these V2 APIs; auth via **AK/SK signature** (DevSpace auto) or **IAM Token**; service runtime logs via **LTS** (hcloud LTS ListLogs). All write/chargeable operations require user confirmation before execution.
  Triggers include: "ModelArts 推理服务管理", "在线服务 V2", "infer 2.0", "推理 2.0", "CreateInferService", "infer service", "部署单元", "deployment", "扩缩容", "scale", "服务启停", "版本灰度", "switch version", "HPA", "HRA", "服务事件", "标签", "API Key", "内网接入", "推理日志", "infer logs", "ModelArts inference service", "manage inference deployment", "scale inference service", "模型预热", "checkpoint warm-up", "ckpt warm-up", "warm-up task", "预热任务".
---

# Huawei Cloud ModelArts Inference 2.0 Service Management

> Full-lifecycle management for ModelArts **V2 online inference services** via raw REST `/v2/{project_id}/...` — 61 operations across 10 domains.

---

## Overview

This skill enables management of Huawei Cloud ModelArts **新版在线推理服务（infer 2.0 / V2）**: service CRUD, deployment units & versions, scale, HPA/HRA, events, flavors/clusters, tags, API keys, intranet connections, and checkpoint warm-up (resource-pool scoped).
 Because **hcloud CLI does not publish the V2 inference operations**, calls are made via a Python client (`scripts/infer_api.py`) that speaks the V2 REST API directly (data-driven from `scripts/api_catalog.json`). Service runtime logs are retrieved from **LTS** (service must enable LTS reporting).

> **⚠️ Scope boundary**: ONLY for ModelArts V2 online inference service / deployment / HPA / tags / API keys / intranet / checkpoint warm-up management. It does NOT create pools, notebooks, training jobs, or other services. For dedicated resource pools use `huawei-cloud-modelarts-resource-pool-management`; for Notebook use `huawei-cloud-modelarts-notebook-management`; for deploying a large LLM on Ascend NPU use `huawei-cloud-modelarts-vllm-ascend-model-deploy`.

### Architecture

```
User Request → Agent → scripts/infer_api.py → raw REST  POST/GET/PUT/DELETE /v2/{project_id}/...  → Huawei Cloud ModelArts
                                     │                    auth: AK/SK signature (SDK-HMAC-SHA256) or IAM Token (Bearer)
                                     └── scripts/auth.py (token: env IAM_TOKEN > --token-file > getpass)
日志：scripts/infer_api.py service-logs → hcloud LTS ListLogs（服务需已开启 LTS 上报）
```

## Known Capability Limitations (verified by real testing)

- **hcloud 无 V2 推理操作**：KooCLI 7.x 仅有 `PatchServiceV2`，其余 V2 接口必须走 raw REST。本 skill 用 `infer_api.py` 直接调 `/v2/{project_id}/...`。
- **运行日志 `/v2/.../logs` 未发布**：直接请求返回 `404 APIGW.0101`。**运行日志走 LTS**（见 `service-logs`）；console 的 WebSocket 日志需浏览器 Cookie，不作为本 skill 方案。
- **实例/Pod 状态接口可能滞后**：实测容器已 `Application startup complete`，但 `list_infer_deployment_instances` 仍报 `PENDING/ABNORMAL`、`running_pod_count=0`；且其 `pod_name` 可能不是真实 k8s pod 名。**列 instances/pods 的 `name` 必须用「部署ID」**。
- **创建服务字段强校验**（实测）：SWR 镜像源**不能带 `image.id`**（报 `Invalid image id`）；`runtime_config.service_invoke.auth_type` 必填（NONE/API_KEY/TOKEN）；`group_configs[].advanced_config.upgrade_config` 不能为空。
- **通用开发镜像不会"开箱即服务"**：如用 `atelier/pytorch_ascend` 等无推理入口的镜像、且未挂载模型到 `home/ma-user/model/`，容器会 `ExitCode 1`（`home/ma-user/model/config.json not found`）。需正确镜像 + 启动命令 + 模型挂载。

## Prerequisites

1. Python 3.8+，`pip install requests huaweicloudsdkcore`（AK/SK 签名需要 `huaweicloudsdkcore`；如用 IAM Token 则仅需 requests）。
2. KooCLI（`hcloud`）——LTS 日志查询需要；安装见 [references/cli-installation-guide.md](references/cli-installation-guide.md)。
3. 区域 / project_id；ModelArts 已开通。
4. IAM 权限 —— 见 [references/iam-policies.md](references/iam-policies.md)。

### Security & Credential Check (MANDATORY)

> **⚠️ 这是 agent 的安全边界，必须严格遵守。**

- 🚫 **禁止** echo / 读取 / 打印 AK/SK、IAM Token、密码（如 `cat ~/.hcloud/config.json`、`echo $HW_ACCESS_KEY` 一律禁止）。
- 🚫 **禁止** 在对话或命令行中让用户直接粘贴密钥；凭据只经环境变量或 600 权限文件提供。
- ✅ IAM Token 通过环境变量 `IAM_TOKEN`（推荐）> `--token-file`(须 600) > 交互式 getpass；**禁止**命令行明文传 token。
- ✅ DevSpace 环境自动注入 `HW_ACCESS_KEY/HW_SECRET_KEY/HW_SECURITY_TOKEN`，直接走 AK/SK 签名，无需 Token。
- ✅ 含 token 的临时脚本/JSON 一律写 `/tmp`，运行后可清理。

## Quick start

```bash
cd scripts
python3 infer_api.py list-ops                         # 列出 61 个 V2 接口
python3 infer_api.py show-op create_infer_service     # 看接口的 path/query/body 字段

# 查询（GET，需 workspace 双参数由 --workspace-id 自动加）
python3 infer_api.py --region cn-southwest-2 --project-id <PID> --workspace-id <WS> \
    call list_infer_services --query limit=20
python3 infer_api.py --region cn-southwest-2 --project-id <PID> call show_infer_service --service-id <SID>

# 创建（POST；workspace_id 放 body 顶层）
python3 infer_api.py --region cn-southwest-2 --project-id <PID> call create_infer_service --body-file body.json

# 扩缩容（PUT，body {count}，路径变量 deployment_name）
python3 infer_api.py --region cn-southwest-2 --project-id <PID> \
    call update_infer_deployment_scale --service-id <SID> --deployment-name <DN> --body-json '{"count":2}'

# 删除（无单删，批量）
python3 infer_api.py --region cn-southwest-2 --project-id <PID> \
    call batch_delete_infer_services --body-json '{"service_ids":["<SID>"]}'

# 运行日志（LTS，免 Cookie；需服务已开 LTS 上报）
python3 infer_api.py --region cn-southwest-2 --project-id <PID> service-logs <SID> --minutes 15
```

> 改动前先加 `--dryrun`：打印将发出的请求，不联网、无需 token。

## 工作流

典型端到端流程：

1. **鉴权准备**：DevSpace 自动注入 AK/SK → 签名通道；无 AK/SK 时用 `get-token` 换 IAM Token。
2. **查询现状**：`list-services` / `show-service` / `list_infer_cluster_flavors` 了解已有服务和可用规格。
3. **创建/更新服务**：先 `--dryrun` 复核请求 → 确认后 `create_infer_service` / `update_infer_service`（workspace_id 放 body 顶层）。
4. **管理部署单元**：`update_infer_deployment_scale` 扩缩容、`switch_infer_deployment_version` 版本灰度、`start/stop_infer_service` 启停。
5. **排障**：`service-events` 看部署事件 → `service-logs` 查 LTS 运行日志（需先开启 LTS 上报）。
6. **模型预热**（可选）：`create_ckpt_warm_up_task` 在资源池中预加载模型 → `show_ckpt_warm_up_task` 看预热状态 → 预热完成后部署服务可加速。
7. **清理**：`batch_delete_infer_services` 删除服务 / `delete_ckpt_warm_up_task` 删除预热任务（不可逆，需确认）。

> 每个写操作前均走 `--dryrun` + 用户确认（见「变更确认」章节）。

## 开启 LTS 日志上报（运行日志前提）

`update_infer_service` 传：
```json
{"id":"<SID>","lts_strategy":"AUTO_CREATE",
 "log_configs":[{"type":"STDOUT","status":"ON"},{"type":"EVENT","status":"ON"}]}
```
系统自动建日志流（`Inf-<服务id>-...`），`service-logs` 会从服务详情 `version.log_configs` 自动定位日志组/流并查询。

## Workspace rules（高频踩坑）

- **创建/更新服务（POST/PUT）**：`workspace_id` 放 **请求 body 顶层**；缺失常报 `400 ModelArts.8179`。
- **GET 查询类**：需 `X-Workspace-Id` 头 **且** URL 带 `?workspaceId={}&workspace_id={}` 双查询参数（传 `--workspace-id` 时脚本自动加）。

## 变更确认（写/计费/危险操作）

以下操作改变云上状态，执行前必须 `--dryrun` 展示请求并向用户确认：
- **删除**（batch_delete_infer_services / delete_infer_deployment(_version) / delete_infer_api_key / 内网删除 / 预热任务删除）——不可逆；
- **启停**（start/stop/cancel ...）；
- **扩缩容**（update_infer_deployment_scale）——直接影响 NPU 计费与容量；
- **更新**（update_infer_service / deployment / HPA / HRA）；
- **创建**（create_infer_service / deployment）——占用 NPU、产生费用，建议先 BSS 询价（见 references/pricing-inquiry.md）。

## References

- [references/api-paths.md](references/api-paths.md) —— 61 接口 method/path/参数/body 字段
- [references/warm-up-api-schema.md](references/warm-up-api-schema.md) —— 模型预热 5 接口的完整 body/response schema（从 Swagger 提取）
- [references/known-issues.md](references/known-issues.md) —— 真机踩坑与错误码
- [references/cli-command-examples.md](references/cli-command-examples.md) —— 命令示例
- [references/cli-installation-guide.md](references/cli-installation-guide.md) —— hcloud / 依赖安装
- [references/iam-policies.md](references/iam-policies.md) —— 最小权限
- [references/verification-method.md](references/verification-method.md) —— 验证方法
- [references/acceptance-criteria.md](references/acceptance-criteria.md) —— 验收标准
- [references/dataflow-diagram.md](references/dataflow-diagram.md) —— 数据流/时序
- [references/pricing-inquiry.md](references/pricing-inquiry.md) —— BSS 询价
