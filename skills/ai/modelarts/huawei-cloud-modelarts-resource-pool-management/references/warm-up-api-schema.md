# 模型预热 & 镜像预热 API Schema

> **模型预热（ckpt-warm-up-task）**：hcloud CLI 未暴露 → 由 `scripts/pool_warmup_api.py`（raw REST，数据驱动 `scripts/warmup_catalog.json`）调用。
> **镜像预热**：**直接用 hcloud CLI 原生 `PatchNodeConfig`**（PATCH node-config），无需 raw REST。
> 鉴权：模型预热走 AK/SK 签名（`HW_ACCESS_KEY`/`HW_SECRET_KEY`）或 IAM Token（`IAM_TOKEN` / `--token-file`）；镜像预热走 hcloud 已配置的 profile。
> **所有写操作执行前须 `--dryrun`/确认；预热任务删除不可逆。**

## 接口总览

| 类别 | 操作 | 方式 | 方法 | 路径 |
|---|---|---|---|---|
| 模型预热 | `create_ckpt_warm_up_task` | raw REST | POST | `/v2/{project_id}/pools/{pool_name}/ckpt-warm-up-task` |
| 模型预热 | `list_ckpt_warm_up_tasks` | raw REST | GET | `.../ckpt-warm-up-task` |
| 模型预热 | `show_ckpt_warm_up_task` | raw REST | GET | `.../ckpt-warm-up-task/{ckpt_warm_up_task_name}` |
| 模型预热 | `update_ckpt_warm_up_task` | raw REST (merge-patch) | PATCH | `.../ckpt-warm-up-task/{ckpt_warm_up_task_name}` |
| 模型预热 | `delete_ckpt_warm_up_task` | raw REST | DELETE | `.../ckpt-warm-up-task/{ckpt_warm_up_task_name}` |
| 镜像预热 | `PatchNodeConfig` | **hcloud CLI** | PATCH | `/v2/{project_id}/pools/{pool_name}/node-config` |

---

## 一、模型预热（ckpt-warm-up-task，raw REST）

### 创建请求体 (CreateCkptWarmUpTaskRequest)

```json
{
  "metadata": {
    "labels": {
      "os.modelarts/name": "my-warmup-task"
    }
  },
  "spec": {
    "provider": "MEM",
    "maxCacheSize": "1",
    "obsUrl": "obs://bucket/path/model",
    "replicas": 1,
    "extendParams": {
      "userId": "1021",
      "userGroupId": "1022"
    }
  }
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `metadata.labels["os.modelarts/name"]` | string | ✅ | 模型预热任务名称 |
| `spec.provider` | string | ✅ | 存储提供者，枚举 `MEM`（内存） |
| `spec.maxCacheSize` | string | ✅ | 最大空间占用大小（GB） |
| `spec.obsUrl` | string | ✅ | 模型文件 OBS 源 Url |
| `spec.replicas` | integer | ✅ | 期望预热节点数 |
| `spec.extendParams.userId` | string | ❌ | 下载模型文件所属 linux 用户 ID（≤65535） |
| `spec.extendParams.userGroupId` | string | ❌ | 下载模型文件所属 linux 用户组 ID（≤65535） |

### 修改请求体 (PatchCkptWarmUpTaskRequest)

> **Content-Type 必须用 `application/merge-patch+json`**（`warmup_catalog.json` 已声明，脚本自动处理）。

```json
{ "spec": { "replicas": 3 } }
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `spec.replicas` | integer | ❌ | 期望预热节点数 |

### 响应体 (CkptWarmUpTaskVO)

```json
{
  "kind": "CkptWarmUpTask",
  "apiVersion": "v1",
  "metadata": {
    "name": "ckpt-warm-up-task-xxx",
    "creationTimestamp": "2025-07-23T04:04:38Z",
    "labels": { "os.modelarts/name": "xxx" }
  },
  "spec": {
    "provider": "MEM", "maxCacheSize": "1", "obsUrl": "obs://xxx", "replicas": 1,
    "extendParams": { "userId": "1021", "userGroupId": "1022" }
  },
  "status": {
    "phase": "Running", "message": "", "accDir": "/tmp/ckpt-warm-up-task-xxx",
    "replicas": 1, "readyReplicas": 1, "endTimestamp": "2025-07-23T04:05:00Z"
  }
}
```

`status.phase` 枚举：`Running`（预热中）/ `Deleting`（删除中）/ `Abnormal`（异常）。

### 列表响应 (CkptWarmUpTaskListVO)

```json
{ "kind": "CkptWarmUpTaskList", "apiVersion": "v1", "items": [ /* CkptWarmUpTaskVO[] */ ] }
```

---

## 二、镜像预热（hcloud 原生 `PatchNodeConfig`）

> 直接使用 hcloud CLI 原生操作 `hcloud ModelArts PatchNodeConfig`；后端即 `PatchPoolNodeConfig`（PATCH `/v2/{project_id}/pools/{pool_name}/node-config`）。
> **限定 Dedicate（专属）资源池**：非专属池返回 `403 Forbidden`（`Non-Dedicate pool do not support modify node config`）。
> **细粒度鉴权**：请求含 `spec.configs.image_warm_up` 时，后端额外校验 `CreateWarmupTask` 权限（`workspace.CreateWarmupTask`）。
> hcloud 内部按 PATCH / merge-patch 提交。

参数以前缀 `--spec.configs.image_warm_up.N.*`（N 从 1 开始）传入，各字段：

| 字段 (`image_warm_up.N.*`) | 类型 | 必填 | 说明 |
|---|---|---|---|
| `name` | string | ✅ | 任务名，4–32 位小写字母/数字/连字符，字母开头，字母或数字结尾，同请求内不可重复 |
| `type` | string | ✅ | 镜像来源类型，枚举 `SWR` |
| `image` | string | ✅ | 待预热镜像地址（如 `swr.xxx.com/namespace/repository:v1.0`），同请求内不可重复 |
| `id` | string | ❌ | 任务 ID；不填自动生成 `image-warm-up-task-<uuid>`；**删除已有任务时必填** |
| `creationTimestamp` | string | ❌ | 创建时间（RFC3339），不填系统补当前时间 |

> 同一 `spec.configs` 还支持：`cpu_manager.mode`(`static|none`)、`drop_cache.mode`(`enable|disable`)、`transparent_hugepage.mode`(`always|madvise|never`)。
> 删除镜像预热任务：传入带 `id` 的条目（以 `id` 定位），或整体覆盖 `image_warm_up` 列表。

---

## 三、命令行示例

### 模型预热（raw REST，`scripts/pool_warmup_api.py`）

```bash
cd scripts
python3 pool_warmup_api.py list-ops
python3 pool_warmup_api.py show-op create_ckpt_warm_up_task
python3 pool_warmup_api.py --region cn-north-4 --project-id <PID> call list_ckpt_warm_up_tasks --pool-name <POOL>
python3 pool_warmup_api.py --project-id <PID> call create_ckpt_warm_up_task --pool-name <POOL> --body-file body.json
python3 pool_warmup_api.py --project-id <PID> call show_ckpt_warm_up_task --pool-name <POOL> --ckpt-warm-up-task-name <TASK>
python3 pool_warmup_api.py --project-id <PID> call update_ckpt_warm_up_task --pool-name <POOL> --ckpt-warm-up-task-name <TASK> --body-json '{"spec":{"replicas":3}}'
python3 pool_warmup_api.py --project-id <PID> call delete_ckpt_warm_up_task --pool-name <POOL> --ckpt-warm-up-task-name <TASK>
```

### 镜像预热（hcloud 原生 `PatchNodeConfig`）

```bash
hcloud ModelArts PatchNodeConfig --cli-region={region} --pool_name=<POOL> \
  --spec.configs.image_warm_up.1.name=imgwarmup-001 \
  --spec.configs.image_warm_up.1.type=SWR \
  --spec.configs.image_warm_up.1.image=swr.cn-north-4.myhuaweicloud.com/ns/repo:v1.0
```

> ⚠️ 镜像预热仅 **Dedicate（专属）池**；请求含 `image_warm_up` 时需 `CreateWarmupTask` 权限。
