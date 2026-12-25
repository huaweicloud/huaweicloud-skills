# IAM 最小权限策略

本文件支撑 SKILL.md 步骤 4.5(方式 A API 自动部署)的 IAM 权限与 token 获取。原则:**最小权限**(least privilege)——只授部署流程实际用到的权限,不授超出范围的宽泛权限。

## 一、部署流程涉及的云服务与最小权限

| 云服务 | 操作 | 所需 IAM Action(最小权限) | 对应 SKILL.md 步骤 |
|--------|------|---------------------------|---------------------|
| IAM | 获取 token(用户名/密码登录) | 无需额外权限(登录即鉴权) | 4.3 token 获取 |
| IAM | 校验 token 可见项目 | 无需额外权限(`GET /v3/auth/projects`) | 4.3 可选校验 |
| ModelArts | 查工作空间 | `modelarts:workspace:list`(或 `modelarts:*:list`) | 4.5(环境确认) |
| ModelArts | 查资源池 | `modelarts:pool:list` | 4.5(环境确认) |
| ModelArts | 创建在线服务(CreateInferService) | `modelarts:service:create` | 4.3 |
| ModelArts | 查询服务列表/详情 | `modelarts:service:get` | 步骤 5 |
| ModelArts | 删除/停止/扩缩容服务 | `modelarts:service:delete`、`modelarts:service:update` | 4.5 / 失败清理 |
| SWR | 拉取/推送镜像 | `swr:repo:list`、`swr:repo:create`、`swr:image:push`、`swr:image:pull` | 步骤 2 |
| OBS | 上传部署产物到 code 目录 | `obs:object:PutObject`、`obs:bucket:ListBucket`(针对目标桶) | 3.4 |
| OBS | 读取权重(服务挂载读取,平台委托) | 委托 `agency` 方式(`group_configs[].secret_type: "agency"`),由 ModelArts 委托代读,用户无需另配 OBS 权限 | 4.3 secret_type |

> **说明**: 具体 Action 名称以华为云 IAM 策略 Action 列表为准(控制台"新建自定义策略"中按服务筛选)。若用户账号是**主账号**或已有"ModelArts FullAccess + OBS Buckets Viewer + SWR FullAccess"类预置策略,可跳过精细授权;子用户(推荐)则按上表最小授权。

## 二、自定义策略 JSON 示例(ModelArts 推理部署最小集)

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
        "modelarts:service:delete",
        "modelarts:service:update",
        "modelarts:pool:list",
        "modelarts:workspace:list"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "swr:repo:list",
        "swr:image:pull"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "obs:object:PutObject",
        "obs:bucket:ListBucket"
      ],
      "Resource": [
        "obs:::bucket:你的桶名",
        "obs:::object:你的桶名/*"
      ]
    }
  ]
}
```

> **注意**: OBS 桶名需替换为实际桶;若用户只想上传到特定前缀(如 `code/`),可将 object Resource 进一步收窄为 `obs:::object:你的桶名/code/*`。SWR 若只需拉取已有镜像,仅 `swr:image:pull` 即可;需代下载上传(分支 B-2)才需 push/create。
