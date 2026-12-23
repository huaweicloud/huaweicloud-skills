# Dataflow Diagram 数据流图 — huawei-cloud-aics-cluster-management

```mermaid
flowchart TD
    U[User intent 用户意图] --> A[Agent layer: intent → operation 意图识别]
    A --> P[python3 scripts/huawei-cloud.py Operation key=value]
    P --> V{Input validation 参数校验}
    V -- invalid --> E1[exit 2 / source=none<br/>missing_required_path_parameter / invalid_body_json]
    V -- ok --> R{Region supplied?}
    R -- no --> RG[status=region_required<br/>source=none / zero API calls<br/>options are samples, not an allow-list]
    R -- malformed --> IX[status=error<br/>invalid_region / zero API calls]
    R -- yes --> C{Risky op or TLS skip?}
    C -- no --> L1
    C -- yes --> G{confirm_token valid?}
    G -- no --> H[status=confirm_required<br/>zero API calls]
    G -- yes --> L1

    L1[L1: hcloud AICS Operation<br/>body ops → --cli-jsonInput file] --> M{Output markers? USE_ERROR / error_code / APIGW. / 获取项目ID失败 / 检测到旧版本加密}
    M -- clean --> OK[status=success / source=cli]
    M -- markers --> L2[L2: huaweicloudsdkaics]
    L2 -- ok --> OK2[status=success / source=sdk]
    L2 -- fail --> L3[L3: bare API X-Auth-Token]
    L3 -- ok --> OK3[status=success / source=api]
    L3 -- fail --> ERR[status=error<br/>error.layers + raw error]
    OK --> R2[Render markdown 渲染 + keep data]
    OK2 --> R2
    OK3 --> R2
```

## 层级判定 / Layer decision

| Layer 层 | Executor 执行器 | Failure signal 失败信号 |
|---|---|---|
| L1 | `hcloud AICS <Operation>`（带请求体时改 `--cli-jsonInput` 文档） | `USE_ERROR`、`error_code`、`APIGW.`、`获取项目ID失败`、`检测到旧版本加密`，或命令不存在 |
| L2 | `huaweicloudsdkaics` | 包未安装、请求类/方法缺失、调用异常 |
| L3 | `https://<endpoint>/v2/<project_id>/<path>` | HTTP 4xx/5xx 或传输错误 |

**中文对照**：一次调用只按 L1 → L2 → L3 各尝试一次；成功层级写入 `source`，三级全部失败时返回原始错误
并在 `error.layers` 记录每次尝试。缺区域返回 `region_required`（列出的只是示例区域，用户给出的任何商用
区域都可直接用，不做白名单限制）；代号格式不合法返回 `invalid_region`，同样零 API 调用；风险操作或跳过证书校验在两段式确认通过前
不进入任何层级。缺路径参数或非法 body 返回 `missing_required_path_parameter` / `invalid_body_json`。
