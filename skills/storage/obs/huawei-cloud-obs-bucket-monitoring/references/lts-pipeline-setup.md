# LTS Pipeline Setup Guide (F7 — full API automation)

Architecture (from best practice obs_05_2400):

```text
OBS bucket --(event notification)--> EventGrid (EG) --(trigger)--> FunctionGraph
FunctionGraph (OBS_LOG_2_LTS) --(reads log object, transforms)--> LTS log group/stream
LTS struct template (Nginx log_format) --> structured query / dashboards
```

All steps below are automated by `scripts/obs_lts_pipeline.py` (SDK/API full
chain). The console flow is kept as a fallback at the end of this document.

## Part 1 — API / SDK reference (all links verified)

| Operation | SDK | REST path | Official API doc |
|-----------|-----|-----------|------------------|
| Create LTS log group | `huaweicloudsdklts.v2.CreateLogGroup` (`CreateLogGroupParams`, `ttl_in_days`) | `POST /v2/{project_id}/groups` | LTS API 参考 |
| Create LTS log stream | `huaweicloudsdklts.v2.CreateLogStream` (`CreateLogStreamParams`) | `POST /v2/{project_id}/groups/{log_group_id}/streams` | LTS API 参考 |
| Create struct template | `huaweicloudsdklts.v2.CreateStructTemplate` | `POST /v2/{project_id}/lts/struct/template` | LTS API 参考 |
| Upload logs (function runtime) | direct REST (signed) | `POST /v2/{project_id}/lts/groups/{gid}/streams/{sid}/tenant/contents` | lts_04_0216 (上报日志) |
| Create IAM agency | `huaweicloudsdkiam.v3.CreateAgency` | `POST /v3.0/OS-AGENCY/agencies` | iam_12_0003 |
| Create custom policy | `huaweicloudsdkiam.v3.CreateAgencyCustomPolicy` | `POST /v3.0/OS-ROLE/roles` | iam_01_0499 (自定义策略) |
| Attach policy to agency | `huaweicloudsdkiam.v3.AssociateAgencyWithProjectPermission` | `POST /v1.0/projects/{pid}/agencies/{aid}/roles` | iam_12_0005 (委托授权) |
| Create FunctionGraph function | `huaweicloudsdkfunctiongraph.v2.CreateFunction` | `POST /v2/{project_id}/fgs/functions` | functiongraph_06_0108 |
| Create EG subscription | `huaweicloudsdkeg.v1.CreateSubscription` | `POST /v1/{project_id}/subscriptions` | api-eg/CreateSubscription |

## Part 2 — One-shot provisioning (recommended)

`scripts/obs_lts_pipeline.py provision` orchestrates, idempotently and in
order: LTS group/stream → IAM agencies + custom policies → FunctionGraph
function → EG subscription. Every mutating subcommand requires `--confirm`
and prints a change summary first. Each step first queries whether the
resource already exists and skips creation if so (printing the existing ID).

```bash
# Full pipeline (all steps, idempotent)
python3 scripts/obs_lts_pipeline.py provision \
    --region {region} --log-bucket {log_bucket} --log-prefix {log_prefix} --confirm

# The final output is a summary JSON:
# { "region": ..., "project_id": ..., "log_group_id": ..., "log_stream_id": ...,
#   "agencies": { "OBS_LTS_2_FG_Agency": {...}, "EG_TARGET_AGENCY": {...} },
#   "function_urn": ..., "subscription_id": ... }
```

Per-step subcommands (same flags; each prints its own resource ID):

```bash
# 1. IAM agencies + custom policies + attach (OBS_LTS_2_FG_Agency with
#    lts:logs:upload + obs:object:GetObject; EG_TARGET_AGENCY with FG invoke)
python3 scripts/obs_lts_pipeline.py create-agency --region {region} --log-bucket {log_bucket} --confirm

# 2. FunctionGraph function OBS_LOG_2_LTS (zip code from templates/obs_log_2_lts_handler.py,
#    xrole=OBS_LTS_2_FG_Agency, user_data embeds log_group_id/log_stream_id/region)
python3 scripts/obs_lts_pipeline.py create-function --region {region} --log-bucket {log_bucket} --confirm

# 3. EG event subscription (source: HC.OBS bucket + prefix filter,
#    event types OBS:DWR:ObjectCreated:PUT/POST; target: the function, SYNC invoke,
#    agency EG_TARGET_AGENCY)
python3 scripts/obs_lts_pipeline.py create-subscription --region {region} --log-bucket {log_bucket} --log-prefix {log_prefix} --confirm

# Read-only status of every component
python3 scripts/obs_lts_pipeline.py status --region {region} --log-bucket {log_bucket}

# Reverse-order teardown: EG subscription -> function -> LTS stream/group -> agencies
python3 scripts/obs_lts_pipeline.py cleanup --region {region} --log-bucket {log_bucket} --confirm
```

> **EG source `detail` keys** (`bucket` / `prefix` / `event_types`) follow the
> console best practice (eg-bp-017~023) and the CreateSubscription API example.
> They are not exhaustively documented for the OBS application event source;
> verify on first run against a live region and adjust if the API rejects them.

> **Credentials**: env vars only (`HW_ACCESS_KEY`/`HW_SECRET_KEY` or
> `HUAWEICLOUD_SDK_AK`/`HUAWEICLOUD_SDK_SK`); region via `--region` /
> `HUAWEI_REGION`; project_id via `HW_PROJECT_ID` (auto IAM lookup otherwise).
> Proxy: the huaweicloudsdk* clients honor `HTTPS_PROXY` natively.

## Part 2.5 — Struct-template creation (verified working example)

The struct template maps the OBS bucket-log line (Nginx-like) to LTS
structured fields. There is **no console-free shortcut**: the LTS
`CreateStructTemplate` API is strict about its parameters, and the exact
working combination (validated live on public cloud cn-north-4,
2026-12-15) is documented below. Deviations produce LTS error codes
`SVCSTG.ALS.200339` / `SVCSTG.ALS.200338` (see the error table).

### Verified parameter combination (all of these are REQUIRED together)

1. `LtsStructTemplateInfo` must carry the **top-level `log_format` field**,
   and its value must be identical to the `log_format` inside
   `rule.param`. Omitting the top-level `log_format` → LTS error
   `SVCSTG.ALS.200339` ("log_format is error").
2. `rule` must be `TemplateRule(type="nginx", param=<JSON string>)` —
   `param` is a **JSON-encoded string** (not a dict) containing
   `keyObject` / `regex` / `fieldNames` / `log_format`.
3. `content` (the demo log line) must **strictly match** `log_format`,
   including whitespace — note the **double space** between
   `$remote_addr` and `$request_method` in the format string below; the
   `content` example line must reproduce it exactly. A mismatch → LTS
   error `SVCSTG.ALS.200338` ("content not match").
4. `demo_fields` entries must cover the fields referenced by
   `fieldNames`, each with a `content` sample consistent with the
   `content` line.

### Error-code reference

| LTS error code | Meaning | Root cause |
|----------------|---------|------------|
| `SVCSTG.ALS.200339` | log_format is error | top-level `log_format` missing on `LtsStructTemplateInfo`, or inconsistent with `rule.param` |
| `SVCSTG.ALS.200338` | content not match | `content` example line does not strictly match `log_format` (e.g. missing the double space between `$remote_addr` and `$request_method`) |

### Complete working example (huaweicloudsdklts v2)

```python
import json
from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdklts.v2 import (LtsClient, CreateStructTemplateRequest,
                                  LtsStructTemplateInfo, DemoField, TemplateRule)

PROJECT_ID = "..."   # from HW_PROJECT_ID or IAM lookup
REGION = "cn-north-4"
LOG_GROUP_ID = "..."    # from create_log_group
LOG_STREAM_ID = "..."   # from create_log_stream

client = (LtsClient.new_builder()
          .with_credentials(BasicCredentials(ak, sk, PROJECT_ID))
          .with_endpoint(f"https://lts.{REGION}.myhuaweicloud.com")
          .build())

# nginx-type rule.param MUST be a JSON string containing
# keyObject + regex + fieldNames + log_format (all four keys).
nginx_param = json.dumps({
    "keyObject": {
        "http_host": "host", "remote_addr": "", "request_method": "",
        "request_uri": "", "time_local": "",
    },
    "regex": r"(\d+/\S+/\d+:\d+:\d+:\d+)\s+\S+\s+(\S*)\s+(\S*)\s+(\S*)\s+\"([^\"]*).*",
    "fieldNames": "time_local,remote_addr,request_method,http_host,request_uri",
    # NOTE the DOUBLE SPACE between $remote_addr and $request_method —
    # the content line below must match it exactly.
    "log_format": "log_format upstreaminfo '$time_local $remote_addr  $request_method $http_host \"$request_uri\"';",
})

body = LtsStructTemplateInfo(
    project_id=PROJECT_ID,
    log_group_id=LOG_GROUP_ID,
    log_stream_id=LOG_STREAM_ID,
    parse_type="nginx",
    # content MUST strictly match log_format above (double space included)
    content='15/Dec/2026:10:00:00 +0000 119.8.242.63  GET obs.example.com "/log/obj1"',
    demo_fields=[
        DemoField(field_name="time_local", content="15/Dec/2026:10:00:00 +0000", type="string", is_analysis=True),
        DemoField(field_name="remote_addr", content="119.8.242.63", type="string", is_analysis=True),
        DemoField(field_name="request_method", content="GET", type="string", is_analysis=True),
        DemoField(field_name="http_host", content="obs.example.com", type="string", is_analysis=True),
        DemoField(field_name="request_uri", content="/log/obj1", type="string", is_analysis=True),
    ],
    tag_fields=[],
    rule=TemplateRule(type="nginx", param=nginx_param),
    # top-level log_format is REQUIRED and must equal rule.param's log_format
    log_format=json.loads(nginx_param)["log_format"],
)

resp = client.create_struct_template(CreateStructTemplateRequest(body=body))
print(resp.to_dict())
```

### SDK-version note

On older `huaweicloudsdklts` / `huaweicloudsdkcore` versions the request
and model classes have **no `with_*` fluent setters** — pass all
parameters via the constructor as shown above (this example is written
for those versions and also works on newer ones).

> **Idempotency note**: `list_log_streams` raises an `LTS.0208`
> ("log stream does not exist") exception for a non-existent stream
> instead of returning an empty list — idempotent create logic must
> catch that error code and treat it as "not found".

## Part 3 — Function runtime dependency packages (IMPORTANT)

The FunctionGraph function code (`templates/obs_log_2_lts_handler.py`) imports:

- `huaweicloudsdkcore` — AK/SK signing of the LTS log-upload request
  (`POST /v2/{project_id}/lts/groups/{gid}/streams/{sid}/tenant/contents`,
  doc lts_04_0216). The pinned `huaweicloudsdklts` v2 has **no** client method
  for log upload, hence the direct signed REST call.
- `huaweicloudsdkobs` — OBS object download (`ObsClient.getObject`).

These packages are **not** preinstalled in the FunctionGraph Python runtime.
After `create-function`, configure dependency packages in the FunctionGraph
console (函数 → 依赖包管理): upload zips of `huaweicloudsdkcore` and
`huaweicloudsdkobs` (plus their transitive deps: requests, urllib3, six,
dateutil, jmespath, pycryptodome) or reference the public dependency packages
if the region provides them. Alternatively rewrite the handler with the
standard library only (urllib + manual OBS/LTS signing) to avoid dependencies.

The function runs under the IAM agency `OBS_LTS_2_FG_Agency` (xrole); its
temporary AK/SK/security-token are obtained from the FunctionGraph `context`
object (`context.getAccessKey()` / `getSecretKey()` / `getSecurityKey()`).

## Part 4 — Verification

1. Generate a few requests against the monitored bucket (list/get/put).
2. Wait for OBS to deliver the log object (minutes-level latency), then for
   EG → FunctionGraph → LTS propagation.
3. Run F8 search:

```bash
python3 scripts/obs_cts_lts_query.py lts-search --group-id {log_group_id} --stream-id {log_stream_id} --minutes 30
```

4. If logs appear, the pipeline is healthy; if not, check in order:
   bucket logging enabled (F2) → log objects exist (list the log prefix) →
   EG subscription delivered events (EG console 事件追踪) → FunctionGraph
   execution logs → LTS stream receives data.

## Rollback / cleanup

```bash
python3 scripts/obs_lts_pipeline.py cleanup --region {region} --log-bucket {log_bucket} --confirm
```

Deletes in reverse creation order: EG subscription → FunctionGraph function →
LTS log stream + log group → IAM agencies. Custom policies are standalone IAM
objects; delete them separately in the IAM console if no longer used.

## Appendix — Console fallback (if the API path is unavailable)

If the account lacks API permissions (e.g. `iam:agencies:createPolicy`), the
console flow remains valid:

1. **IAM agencies** (console → IAM → 委托): create `OBS_LTS_2_FG_Agency`
   (`lts:logs:upload`, `obs:object:GetObject`) and `EG_TARGET_AGENCY`
   (FunctionGraph invoke permission).
2. **FunctionGraph function** (console → FunctionGraph → 创建函数):
   `OBS_LOG_2_LTS`, Python 3.x runtime, code from
   `templates/obs_log_2_lts_handler.py`, xrole `OBS_LTS_2_FG_AGENCY`,
   user_data with `log_group_id`/`log_stream_id`/`region`, plus the
   dependency packages from Part 3.
3. **EG event subscription** (OBS console → bucket → 事件通知, or EG console):
   event source = the log bucket's object-created events under the log
   prefix; target = the function, via `EG_TARGET_AGENCY`.