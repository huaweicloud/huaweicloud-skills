# 数据流 / 时序图

## 请求主链路
```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent
    participant C as infer_api.py
    participant M as ModelArts V2 API (/v2/{project_id}/...)
    U->>A: 管理 V2 推理服务（列表/创建/扩缩容/启停/删除…）
    A->>C: list-ops / show-op 查接口定义
    A->>C: call <op> --path/--query/--body
    C->>C: 从 api_catalog.json 取 method/path/参数
    alt AK/SK 可用
        C->>C: SDK-HMAC-SHA256 签名（huaweicloudsdkcore）
    else 只有 IAM Token
        C->>C: Authorization: Bearer <token>
    end
    C->>M: HTTPS 请求（GET 自动加 workspace 双参数+头）
    M-->>C: JSON（服务/部署/规格/事件…）
    C-->>A: 结构化结果
    A-->>U: 展示（写操作先 --dryrun + 确认）
```

## 运行日志链路（LTS / V2 `/log` WebSocket 双通道，service-log 自动路由）

**LTS 分支（服务已开启 LTS 上报）**
```mermaid
flowchart LR
    P[容器 stdout/stderr] -->|服务开启 LTS 上报| L[LTS 日志组/流: Inf-<服务id>-...]
    L -->|hcloud LTS ListLogs| S[service-log（LTS 分支）]
    S --> A[Agent 展示日志]
```
**WebSocket 分支（未开启 LTS）**
```mermaid
flowchart LR
    P2[容器 stdout/stderr] -->|Pod 运行/部署中| G[modelarts.{region} /v2/.../services/{sid}/log]
    G -->|WebSocket 帧| S2[service-log（WS 分支）]
    S2 --> A2[Agent 展示日志]
    note2[AK/SK 握手；三级定位 部署/实例/真实 pod]
```

## 鉴权决策
```mermaid
flowchart TD
    Start{环境有 AK/SK?} -->|有 HW_ACCESS_KEY/SECRET| AKSK[AK/SK 签名通道]
    Start -->|无| T{IAM_TOKEN/--token-file?}
    T -->|有| Bearer[Bearer Token]
    T -->|无| GetToken[get-token 用账号密码换 token 或 交互输入]
```
