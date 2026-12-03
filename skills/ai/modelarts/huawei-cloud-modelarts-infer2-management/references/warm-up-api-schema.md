# 模型预热 API Schema（从 Swagger 2.0 定义提取）

> 5 个接口均以 `X-Auth-Token`（Bearer）鉴权，资源池维度（`pool_name`）。
> SDK 尚未收录（`x-support-sdk: N`），body 定义来自官方 Swagger YAML。

## 接口总览

| 操作 | 方法 | 路径 | body | Content-Type |
|---|---|---|---|---|
| 创建预热任务 | POST | `/v2/{project_id}/pools/{pool_name}/ckpt-warm-up-task` | CreateCkptWarmUpTaskRequest | application/json |
| 查询预热列表 | GET | 同上 | — | — |
| 修改预热任务 | PATCH | `.../{ckpt_warm_up_task_name}` | PatchCkptWarmUpTaskRequest | **application/merge-patch+json** |
| 删除预热任务 | DELETE | `.../{ckpt_warm_up_task_name}` | — | — |
| 查询预热详情 | GET | `.../{ckpt_warm_up_task_name}` | — | — |

## 创建请求体 (CreateCkptWarmUpTaskRequest)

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

## 修改请求体 (PatchCkptWarmUpTaskRequest)

> **Content-Type 必须用 `application/merge-patch+json`**（脚本已自动处理）。

```json
{
  "spec": {
    "replicas": 3
  }
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `spec.replicas` | integer | ❌ | 期望预热节点数 |

## 响应体 (CkptWarmUpTaskVO)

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
    "provider": "MEM",
    "maxCacheSize": "1",
    "obsUrl": "obs://xxx",
    "replicas": 1,
    "extendParams": { "userId": "1021", "userGroupId": "1022" }
  },
  "status": {
    "phase": "Running",
    "message": "",
    "accDir": "/tmp/ckpt-warm-up-task-xxx",
    "replicas": 1,
    "readyReplicas": 1,
    "endTimestamp": "2025-07-23T04:05:00Z"
  }
}
```

### status.phase 枚举

| 值 | 含义 |
|---|---|
| `Running` | 运行中（预热中） |
| `Deleting` | 删除中 |
| `Abnormal` | 异常 |

## 列表响应 (CkptWarmUpTaskListVO)

```json
{
  "kind": "CkptWarmUpTaskList",
  "apiVersion": "v1",
  "items": [ /* CkptWarmUpTaskVO[] */ ]
}
```
