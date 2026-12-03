# IAM 最小权限（V2 推理服务管理）

原则：最小权限。以下 Action 名称以华为云 IAM 策略 Action 列表为准（控制台"新建自定义策略"按服务筛选）。主账号或已具备 ModelArts FullAccess 可跳过精细授权；子用户建议按最小集授予。

| 场景 | 服务 | 典型 Action |
|---|---|---|
| 只读查询（list/show/events/flavors） | ModelArts | `modelarts:service:get`、`modelarts:service:list`、`modelarts:pool:list`、`modelarts:workspace:list` |
| 创建 / 更新 / 启停 / 扩缩容 | ModelArts | `modelarts:service:create`、`modelarts:service:update` |
| 删除 | ModelArts | `modelarts:service:delete` |
| 标签 / API Key / 内网接入 | ModelArts | 对应 `modelarts:service:*` 子权限（按 IAM 控制台实际 Action 授予） |
| LTS 日志查询 | LTS | `lts:groups:list`、`lts:streams:list`、`lts:logs:list`（或 `lts:*:get`） |
| BSS 询价（可选） | BSS | `bss:bill:view`、`bss:discount:view`（询价接口所需，按实际） |

## 自定义策略 JSON 示例（推理管理最小集）

```json
{
  "Version": "1.1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "modelarts:service:create",
        "modelarts:service:get",
        "modelarts:service:list",
        "modelarts:service:update",
        "modelarts:service:delete",
        "modelarts:pool:list",
        "modelarts:workspace:list",
        "lts:groups:list",
        "lts:streams:list",
        "lts:logs:list"
      ],
      "Resource": "*"
    }
  ]
}
```

## 鉴权方式（二选一）
- **AK/SK 签名**：DevSpace 自动注入 `HW_ACCESS_KEY/HW_SECRET_KEY/HW_SECURITY_TOKEN`，`infer_api.py` 用 SDK core `Signer` 做 SDK-HMAC-SHA256 签名。
- **IAM Token**：环境变量 `IAM_TOKEN`（推荐）/ `--token-file`(600) / 交互 getpass；请求头 `Authorization: Bearer <token>`。可用 `get-token` 子命令以账号名/用户名/密码换取（project scope）。

> 凭据红线：绝不 echo/读取/打印 AK/SK 或 token；绝不命令行明文传密钥；含 token 的临时文件写 `/tmp`。
