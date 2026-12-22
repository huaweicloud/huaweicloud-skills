# 命令示例（infer_api.py）

> 通用前置：`--region`（或 `--endpoint`）、`--project-id`；鉴权自动（有 AK/SK 用签名，否则读 `IAM_TOKEN`）。

## 发现接口
```bash
python3 infer_api.py list-ops                      # 全部 56 个接口，按 HTTP 方法分组
python3 infer_api.py show-op create_infer_service  # 某接口的 method/path/参数/body 字段
```

## 服务 Service
```bash
# 列表 / 详情
python3 infer_api.py --region R --project-id PID --workspace-id WS call list_infer_services --query limit=20
python3 infer_api.py --region R --project-id PID call show_infer_service --service-id SID

# 创建（body 顶层含 workspace_id）
python3 infer_api.py --region R --project-id PID --workspace-id WS call create_infer_service --body-file body.json

# 启停
python3 infer_api.py --region R --project-id PID call start_infer_service --service-id SID
python3 infer_api.py --region R --project-id PID call stop_infer_service  --service-id SID

# 删除（批量，单删传一个 id）
python3 infer_api.py --region R --project-id PID call batch_delete_infer_services --body-json '{"service_ids":["SID"]}'
```

## 部署单元 / 扩缩容 / 版本
```bash
python3 infer_api.py --region R --project-id PID call list_infer_deployments --service-id SID
python3 infer_api.py --region R --project-id PID call show_infer_deployment --service-id SID --deployment-id DID
# 扩缩容：PUT，body {count}
python3 infer_api.py --region R --project-id PID call update_infer_deployment_scale \
    --service-id SID --deployment-name DNAME --body-json '{"count":2}'
# 版本灰度/切换
python3 infer_api.py --region R --project-id PID call switch_infer_deployment_version \
    --service-id SID --deployment-id DID --version VER
```

## 事件 / 规格 / 标签 / API Key
```bash
python3 infer_api.py --region R --project-id PID service-events SID --limit 20
# list_infer_cluster_flavors: query 支持 flavor_type / type / limit / offset；type 取值范围仅 MANAGED
python3 infer_api.py --region R --project-id PID call list_infer_cluster_flavors --query type=MANAGED --query limit=50
python3 infer_api.py --region R --project-id PID call list_infer_service_tags --query limit=50
python3 infer_api.py --region R --project-id PID call list_infer_api_keys --query limit=50
```

## 运行日志（LTS / V2 `/log` WebSocket，service-log 自动路由）
```bash
# 自动：已开启 LTS 走 LTS，否则走 /log WebSocket
python3 infer_api.py --region R --project-id PID service-log SID
# 强制 LTS（可按关键字/时间窗）
python3 infer_api.py --region R --project-id PID service-log SID --source lts --minutes 15 --keyword ERROR
# 强制 WebSocket（持续跟随 / 指定真实 pod）
python3 infer_api.py --region R --project-id PID service-log SID --source ws --follow
python3 infer_api.py --region R --project-id PID service-log SID --source ws --pod-name POD
```

## 预演（不联网、无需 token）
```bash
python3 infer_api.py --dryrun --region R --project-id PID call create_infer_service --body-file body.json
```

## IAM Token（无 AK/SK 时）
```bash
python3 infer_api.py get-token --domain-name 主账号名 --user-name 子用户名 \
    --project-name PROJECT_NAME --region R --output ~/.iam_token
python3 infer_api.py --auth bearer --token-file ~/.iam_token --region R --project-id PID call list_infer_services
```

## 模型预热（资源池维度）
```bash
# 列出某资源池的预热任务
python3 infer_api.py --region R --project-id PID call list_ckpt_warm_up_tasks --pool-name POOL

# 创建预热任务（body 含 task_name/model_path 等）
python3 infer_api.py --region R --project-id PID call create_ckpt_warm_up_task \
    --pool-name POOL --body-file warmup-body.json

# 查看预热任务详情
python3 infer_api.py --region R --project-id PID call show_ckpt_warm_up_task \
    --pool-name POOL --ckpt-warm-up-task-name TASK

# 修改预热任务（PATCH，partial body）
python3 infer_api.py --region R --project-id PID call update_ckpt_warm_up_task \
    --pool-name POOL --ckpt-warm-up-task-name TASK --body-json '{"status":"RUNNING"}'

# 删除预热任务
python3 infer_api.py --region R --project-id PID call delete_ckpt_warm_up_task \
    --pool-name POOL --ckpt-warm-up-task-name TASK
```
