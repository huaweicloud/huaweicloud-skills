# 验证方法（Verification）

分"离线自检"与"真机验证"两部分。

## 一、离线自检（无需真实凭据）
```bash
cd scripts
python3 infer_api.py list-ops | grep -c '^  '        # 期望 56
python3 infer_api.py show-op update_infer_deployment_scale   # 确认 method=PUT, body {count}
python3 infer_api.py --dryrun --region cn-southwest-2 --project-id <PID> \
    call create_infer_service --body-file body.json  # 打印请求，不联网
```

## 二、真机验证（只读 + 受控写）
1. **鉴权**：DevSpace 走 AK/SK 签名，或 `export IAM_TOKEN=...` 走 Bearer。
2. **只读**：
   ```bash
   python3 infer_api.py --region <R> --project-id <PID> call list_infer_services --query limit=5
   python3 infer_api.py --region <R> --project-id <PID> call list_infer_cluster_flavors --query type=MANAGED --query limit=5
   python3 infer_api.py --region <R> --project-id <PID> call show_infer_service --service-id <SID>
   ```
3. **创建（可选，计费）**：先 `--dryrun` 复核；确认后 `create_infer_service`；`show_infer_service` 看状态 `DEPLOYING`。
4. **运行日志（双通道）**：`service-log <SID>` 自动路由——服务已开启 LTS（`lts_strategy`/`log_configs STDOUT ON`）走 LTS，否则走 V2 `/log` WebSocket。
5. **日志**：`service-log <SID>` 应输出真实日志（如 vLLM `Application startup complete`），部署中亦可（WebSocket）。
6. **清理**：`batch_delete_infer_services`（单删传一个 id）。

## 判定
- 只读接口 HTTP 200 且返回合理结构 → 鉴权/路径/解析通过；
- `service-log` 能出现真实日志 → 日志链路通过（LTS 或 /log WebSocket）；
- 任意写操作前均有 `--dryrun` + 用户确认。
