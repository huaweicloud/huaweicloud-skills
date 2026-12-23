# Troubleshooting — huawei-cloud-aics-cluster-management

## Fallback chain 降级链

| Layer | Command | Failure signal | Next step |
|---|---|---|---|
| L1 CLI | `hcloud AICS <Operation> ...` (a body operation goes through `--cli-jsonInput`) | output contains `USE_ERROR`, `error_code`, `APIGW.`, `获取项目ID失败`, `检测到旧版本加密`, or the command is missing | L2 |
| L2 SDK | `huaweicloudsdkaics` client | package missing, request class/method missing, or call exception | L3 |
| L3 API | `https://<endpoint>/v2/<project_id>/<path>` | HTTP 4xx/5xx or transport error | return the raw error |

Each layer is tried exactly once. The `error.layers` array records every attempt. A failed request is
never re-submitted and no substitute operation is called.

## Common issues 常见问题

- **`region_required`** — pass `--region` or set `AICS_REGION`; the skill has no silent default. The
  listed samples are examples, not an allow-list: any commercial region the user names (including a
  newly launched site) is accepted and the endpoint is derived from it.
- **`invalid_region`** — the region code is malformed (spaces, CJK text, a bare word without a region
  suffix). It fails before any layer is attempted; use the `<area>-<direction>-<number>` form the user
  confirmed. A non-standard private endpoint stays on `AICS_ENDPOINT`.
- **`missing_required_path_parameter`** — pass the path id from the operation table
  (for health this means `cluster_id` for `ListNodeHealth` / `ShowNodeHealthSummary` and
  `operation_id` for `ShowOperation`).
- **`invalid_body_json`** — the request body or `--body-json` is malformed; it is rejected before the
  confirmation gate and before any API call.
- **`SYS.0400 expected ArrayList`** — `metadata` / `tags` were sent as an object. The API declares them
  `Array of {key, value}`: pass `[{"key": "k", "value": "v"}]`, or an object — every layer rewrites a
  `{"k": "v"}` / `{"key": "k", "value": "v"}` object into that array. If the error persists, check
  whether an extra key inside the object made it look like a nested value rather than one entry.
- **`credentials_missing`** — export `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK` (plus
  `HUAWEICLOUD_SECURITY_TOKEN` for temporary credentials) out of band. Environment variables win;
  otherwise the active profile in `~/.hcloud/config.json` is used. Never paste secrets into chat.
- **`Unsupported service: AICS`** — the local KooCLI metadata does not include AICS yet; the
  skill falls back to L2/L3 and `source` shows the layer that worked.
- **SSL error** — TLS verification is on by default. A non-standard endpoint may skip it only after
  the user accepts the MITM risk in the `confirm_token` gate (`--no-verify-ssl`).
- **`https://` inside `--endpoint`** — accepted; the scheme and trailing slash are normalized before
  the URL is built.
- **504 / tunnel failure** — AICS endpoints bypass the system proxy by default; `--use-proxy` opts in.
- **HTTP 404** — confirm the path in `references/aics-api-guide.md` against the environment's AICS
  API reference. Do not guess alternate paths at runtime. A 404 with a literal `{project_id}` segment
  means the project id was never supplied — see `project_id_missing` below.
- **`project_id_missing`** (in `error.layers.sdk`) — every AICS path is `/v2/{project_id}/...`. Set
  `AICS_PROJECT_ID` or `--project-id <project_id>`; alternatively set `AICS_IAM_ENDPOINT` so the
  bare-API layer resolves the project from IAM. The SDK layer refuses to send the placeholder.
- **IAM host does not resolve / times out** — the derived `iam.<region>.myhuaweicloud.com` follows the
  AICS region, but IAM may be served elsewhere. Set `AICS_IAM_ENDPOINT=<real IAM host>`, or
  `AICS_IAM_REGION` / `--iam-region`; the raised error names the IAM host it tried.
- **Token rejected** — tokens are single use, bound to the exact operation and parameter set, and
  expire after 10 minutes. Request a new confirmation.

**中文对照**：

- `region_required`：用 `--region` 或 `AICS_REGION` 指定区域，本 Skill 无静默默认值。
- `missing_required_path_parameter`：按操作表补路径 id（健康类 `ListNodeHealth` /
  `ShowNodeHealthSummary` 用 `cluster_id`，`ShowOperation` 用 `operation_id`）。
- `invalid_body_json`：body 或 `--body-json` 非法，在确认门与任何 API 调用之前即拒绝。
- `SYS.0400 expected ArrayList`：`metadata` / `tags` 以对象形态发出。API 声明为 `Array of {key, value}`，传 `[{"key": "k", "value": "v"}]` 或对象（三层都会把 `{"k": "v"}` / `{"key": "k", "value": "v"}` 改写成该数组）；仍报错时检查对象里是否混入了额外键，使其被当成嵌套值而非单条记录。
- `credentials_missing`：带外设置 AK/SK；环境变量优先，否则读取 `~/.hcloud/config.json`。
- `Unsupported service: AICS`：本机 KooCLI 元数据较旧，自动降级 L2/L3。
- SSL 错误：默认校验证书；非标准端点仅在用户于确认门接受风险后才可跳过。
- `--endpoint` 带 `https://`：合法，会在拼 URL 前归一化。
- 504 / tunnel：AICS 端点默认绕过系统代理，`--use-proxy` 可显式启用。
- HTTP 404：先对照 API 参考核对路径，不要在运行期猜路径；若 404 的路径里出现字面 `{project_id}`，说明项目 ID 根本没有提供，见下一条。
- `project_id_missing`（记录在 `error.layers.sdk`）：AICS 路径都是 `/v2/{project_id}/...`。设置 `AICS_PROJECT_ID` 或 `--project-id <project_id>`，或设置 `AICS_IAM_ENDPOINT` 由裸 API 层从 IAM 解析；SDK 层拒绝发送占位符。
- IAM 主机无法解析 / 超时：按 AICS 区域推导的 `iam.<region>.myhuaweicloud.com` 未必存在（IAM 可能在别的区域）。设置 `AICS_IAM_ENDPOINT=<真实 IAM 主机>`，或 `AICS_IAM_REGION` / `--iam-region`；抛出的错误会写明实际尝试的 IAM 主机。
- token 被拒：单次有效、绑定 operation 与参数、10 分钟过期，需重新确认。
