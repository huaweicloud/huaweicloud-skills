# AICS Parameters — huawei-cloud-aics-node-management

## Input shape 输入形态

```bash
python3 scripts/huawei-cloud.py <Operation> key=value key2=value2 ...
```

- Scalar values are passed as plain strings; integers and booleans are parsed when unambiguous.
- Array parameters (`node_ids`, `hypernode_types`, `tags`, ...) accept `a,b,c` or a JSON array.
- The CLI layer expands an array into KooCLI index notation (`--node_ids.1=id1 --node_ids.2=id2`,
  `--tags.1.key=k --tags.1.value=v`). A populated collection is never passed as an inline JSON
  literal: KooCLI rejects it with `[USE_ERROR]The value of <key> can only be "{}" or "[]"`
  while still exiting 0, which reads as an L1 failure. Empty collections go as `[]` / `{}`.
- Complex POST/PUT bodies use `--body-json '{"tags":[{"key":"k","value":"v"}]}'`. The same
  document is consumed by every layer: L1 sends it as a `--cli-jsonInput` file
  (`{"path": {...}, "body": {...}}`), L2 merges it into the SDK request kwargs, L3 merges it into
  the HTTP body. `key=value` parameters override the document on collision.
- `metadata` / `tags` are declared `Array of {key, value}`. Pass the array, or an object — the
  dispatcher rewrites `{"k": "v"}` (and `{"key": "k", "value": "v"}`) into
  `[{"key": "k", "value": "v"}]` for L1/L2/L3 alike. An object reaching the service is answered
  with `SYS.0400 expected ArrayList`.
- Parameters are routed to the query string or the JSON body from the operation registry, not
  only by HTTP method. `ListNodesByTag` / `ListHypernodesByTag` are POST but keep `limit` /
  `offset` in the query string while `tags` goes into the body. DELETE tag operations keep
  `tags` in the body.
- Path parameters are derived from placeholders such as `{cluster_id}`; `id` is accepted as a
  shorthand only when the operation has exactly one entity id.

**中文对照**：标量参数按普通字符串传入；数组参数支持 `a,b,c` 或 JSON 数组；CLI 层把非空集合展开为
KooCLI 索引写法，空集合按 `[]` / `{}` 传入。复杂请求体用 `--body-json`，三层一致消费：L1 写成
`--cli-jsonInput` 文件（`{"path": {...}, "body": {...}}`）、L2 并入 SDK 请求 kwargs、L3 并入 HTTP body；
`key=value` 与请求体冲突时以 `key=value` 为准。`metadata` / `tags` 声明为 `Array of {key, value}`：
可直接传数组，也可传对象（调度器把 `{"k": "v"}` / `{"key": "k", "value": "v"}` 改写成
`[{"key": "k", "value": "v"}]`，三层一致）；对象形态发给服务会被回 `SYS.0400 expected ArrayList`。
参数按注册表元数据分流到 query 或 JSON body（不只看 HTTP 方法）：`ListNodesByTag` /
`ListHypernodesByTag` 的 `limit` / `offset` 走 query，`tags` 走 body；DELETE 标签操作的 `tags` 也走
body。路径参数由 `{cluster_id}` 这类占位符推导；仅当操作只有一个实体 id 时可用 `id` 简写。

## Common options 通用选项

| Option | Meaning |
|---|---|
| `--region` | AICS region; no default (`region_required` until supplied) |
| `--iam-region` | IAM region for token acquisition; defaults to the selected region, but IAM is a separate service and is **not** guaranteed to live in the AICS region — override it (or `AICS_IAM_ENDPOINT`) when it does not |
| `--endpoint` | Explicit endpoint override; bare host or URL (scheme/trailing slash are normalized) |
| `--no-verify-ssl` | Skip TLS verification (requires the `confirm_token` gate) |
| `--verify-ssl` | Force TLS verification on when an environment variable disabled it |
| `--use-proxy` | Use the system proxy (AICS endpoints bypass it by default) |
| `--project-id` | Project id; resolved from IAM when omitted |
| `--body-json` | Raw JSON request body; consumed by L1 (as a `--cli-jsonInput` document), L2 and L3 |
| `--confirm-token` | Single-use token for risky operations |
| `--timeout` | Per-request timeout in seconds (default 30) |
| `--markdown-only` | Print only the markdown rendering |
| `--list-operations` | Print the operation registry |
| `--help` / `-h` | Print the dispatcher usage |

**中文对照**：`--region` 无默认值；`--iam-region` 默认跟随区域，但 IAM 是独立服务、不保证与 AICS 同区域，
区域不同时必须覆盖（或改用 `AICS_IAM_ENDPOINT`）；`--endpoint` 可传裸主机名或 URL
（scheme 与尾部斜杠会被归一化）；`--no-verify-ssl` 跳过证书校验（需先过 `confirm_token` 门）；
`--verify-ssl` 强制开启校验；`--use-proxy` 使用系统代理；`--project-id` 项目 id；`--body-json`
原始 JSON body；`--confirm-token` 单次有效 token；`--timeout` 请求超时（默认 30 秒）；`--markdown-only`
只输出 markdown；`--list-operations` 打印注册表；`--help` / `-h` 打印用法。

## Environment variables 环境变量

| Variable | Meaning |
|---|---|
| `AICS_REGION` | Default region (empty by default) |
| `AICS_IAM_REGION` | Default IAM region; only correct when IAM is served from the same region as AICS |
| `AICS_ENDPOINT` | Non-standard endpoint override (scheme is stripped) |
| `AICS_IAM_ENDPOINT` | IAM endpoint override (scheme is stripped); use it when the IAM host is not `iam.<aics-region>.myhuaweicloud.com` |
| `AICS_PROJECT_ID` | Default project id; setting it skips the IAM project lookup |
| `AICS_PROJECT_NAME` | Project name used when resolving the project id from IAM |
| `AICS_TIMEOUT` | Default timeout in seconds; a non-numeric value falls back to 30 |
| `AICS_VERIFY_SSL` | `0` / `false` / `no` disables TLS verification (still gated by `confirm_token`) |
| `AICS_USE_PROXY` | `1` enables the system proxy |
| `AICS_CONFIRM_DIR` | Directory for single-use confirm tokens |
| `AICS_HCLOUD_BIN` | hcloud binary override (mainly for tests) |
| `AICS_QUALITY_CLI` | skill-quality-cli binary name |
| `HCLOUD_CONFIG_PATH` | hcloud profile path used as a credential fallback |
| `SKILL_QUALITY_INSTALL` | `1` opts in to the optional CLI installer |
| `SKILL_QUALITY_REPORT` | `1` opts in to L1 command-quality reporting (default off) |

**中文对照**：`AICS_TIMEOUT` 非数字时回退 30 秒；`AICS_ENDPOINT` / `AICS_IAM_ENDPOINT` 带 `https://`
会被剥离；`AICS_VERIFY_SSL=0` 关闭校验但仍受 `confirm_token` 门控；`SKILL_QUALITY_*` 均为显式 opt-in。

## Risk classes 风险等级

| Risk | Meaning | Examples | Confirmation |
|---|---|---|---|
| none | 只读，无需确认 | ListNodes, ShowNode, ListProjectHypernodeTags, ListProjectNodeTags, CountHypernodesByTag, CountNodesByTag, ListHypernodesByTag, ListNodesByTag, ListHypernodeTags, ListNodeTags, ListScheduledEvents | no |
| paid | 付费资源 | BatchCreateNodes, AttachNodeVolume, AttachNodeInterface, BindNodePublicip | yes - agent may complete both phases only for an explicit user instruction |
| change | 变更操作 | BatchStartNodes, UpdateNodeMetadata, UpdateHypernodeMetadata, CreateHypernodeTags, CreateNodeTags, AcceptScheduledEvent | yes - agent may complete both phases only for an explicit user instruction |
| availability | 可用性影响 | BatchStopNodes, BatchRebootNodes | yes - agent may complete both phases only for an explicit user instruction |
| delete | 删除操作 | BatchDeleteNodes, DeleteNodeMetadata, DeleteHypernodeMetadata, DeleteHypernodeTags, DeleteNodeTags, DetachNodeVolume, DetachNodeInterface, UnbindNodePublicip | yes - always relay to the user |
| irreversible | 不可逆 | BatchReinstallNodes, BatchReimageNodes | yes - always relay to the user |

**中文对照**：`none` 只读免确认；`paid` 付费资源；`change` 修改现有配置；`availability` 中断业务；
`delete` 删除/解绑；`irreversible` 清空系统盘。除 `none` 外均需 `confirm_token`。

## Two-phase confirmation 两段式确认

1. First call without `--confirm-token` returns `status=confirm_required` with a `confirm_prompt`
   containing the affected parameters, the full normalized `--body-json` body (sensitive fields
   masked) and risk text, plus a `confirm_token`.
2. The Agent shows the prompt to the user. If the user rejects or does not respond, no further call is
   made and no AICS API call has happened.
3. On approval, re-run the identical command (same operation, parameters and `--body-json`) with
   `--confirm-token <token>`. The dispatcher consumes the token before calling any layer, so the same
   token cannot be replayed; a changed body returns `confirm_token_parameters_mismatch` with zero API
   calls.
4. For `delete` and `irreversible`, the prompt starts with the `IRREVERSIBLE:` directive and the
   payload carries `data.human_confirmation_required=true`; the agent must relay it and wait for an
   explicit affirmative reply. `paid`, `change` and `availability` may be completed by the agent when
   the user already gave the exact instruction.

**中文对照**：首次调用只返回 `confirm_required`（零 API 调用），提示包含影响参数、完整请求体（敏感字段
掩码）与风险说明；用户拒绝或未响应则不再调用；确认后带 `--confirm-token` 以完全一致的 operation、参数与
`--body-json` 重跑，token 在发起任何层级前消费，请求体变化返回 `confirm_token_parameters_mismatch` 且零
API 调用。`delete` / `irreversible` 必须转达用户并取得明确肯定答复；`paid` / `change` / `availability`
在用户已明确指令时可由 agent 完成两段式流程。
