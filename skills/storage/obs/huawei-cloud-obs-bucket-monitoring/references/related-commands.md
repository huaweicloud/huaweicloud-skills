# Related Commands & API Mapping

Quick reference: feature → script → SDK call → verified REST path.

| # | Feature | Script / command | SDK call | REST path (verified source) |
|---|---------|------------------|----------|------------------------------|
| F1 | Bucket CES metrics | `python3 scripts/obs_ces_metrics.py metrics --bucket {b}` | `huaweicloudsdkces.v1 ShowMetricData` | `GET /V1.0/{project_id}/metric-data` (ces v1 client `_http_info`; note uppercase `V1.0`) |
| F1' | Batch metrics | `huaweicloudsdkces.v2 BatchListSpecifiedMetricData` | — | `POST /v2/{project_id}/batch-query-metric-data` |
| F2 | Log config query | `python3 scripts/obs_bucket_logging.py get --bucket {b}` | `esdk-obs-python ObsClient.getBucketLogging` | `GET /?logging` (api-obs obs_04_0032) |
| F3 | Log config set | `python3 scripts/obs_bucket_logging.py set ... --confirm` | `esdk-obs-python ObsClient.setBucketLogging` | `PUT /?logging` |
| F4 | CTS traces | `python3 scripts/obs_cts_lts_query.py traces --bucket {b}` | `huaweicloudsdkcts.v3 ListTraces` | `GET /v3/{project_id}/traces` |
| F5 | Alarm rules | `python3 scripts/obs_ces_metrics.py alarms` | `huaweicloudsdkces.v2 ListAlarmRules` | `GET /v2/{project_id}/alarms` |
| F6 | Remote-IP analysis | `python3 scripts/obs_bucket_log_analyzer.py analyze ...` | `esdk-obs-python listObjects + getObject` + local parse | OBS object APIs |
| F7 | LTS pipeline provisioning (full-chain) | `python3 scripts/obs_lts_pipeline.py provision ... --confirm` (subcommands: `create-agency` / `create-function` / `create-subscription` / `status` / `cleanup`) | `huaweicloudsdkiam.v3 CreateAgency / CreateAgencyCustomPolicy / AssociateAgencyWithProjectPermission`; `huaweicloudsdklts.v2 CreateLogGroup / CreateLogStream`; `huaweicloudsdkfunctiongraph.v2 CreateFunction`; `huaweicloudsdkeg.v1 CreateSubscription` | `POST /v3.0/OS-AGENCY/agencies`, `POST /v3.0/OS-ROLE/roles`, `POST /v2/{project_id}/groups`, `POST /v2/{project_id}/groups/{gid}/streams`, `POST /v2/{project_id}/fgs/functions`, `POST /v1/{project_id}/subscriptions` |
| F8 | LTS search | `python3 scripts/obs_cts_lts_query.py lts-search ...` | `huaweicloudsdklts.v2 ListLogs` (body: `QueryLtsLogParams`) | `POST /v2/{project_id}/groups/{gid}/streams/{sid}/content/query` |

## Key parameters

- **F1**: `namespace=SYS.OBS`, `dim.0=bucket_name,{bucket}`, metrics
  `request_count / download_bytes / upload_bytes / request_count_4xx / request_count_5xx`
  (official CES SYS.OBS metric names; the legacy `4xx_count` / `5xx_count` do not
  exist and return `ces.0013`),
  `filter=average|max|min|sum`, `period` in seconds.
- **F4**: `service_type=OBS`, `trace_type=system|data`, `resource_name={bucket}`.
- **F5**: filter `namespace=SYS.OBS`.
- **F8**: body attrs `start_time`, `end_time` (ms), `keywords`, `limit`,
  `is_desc`, `search_type`.

## hcloud CLI equivalents (optional, when hcloud is installed)

```bash
# All wrapped with the quality CLI per the Mandatory rule:
skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud CES ShowMetricData --cli-region={region} --namespace=SYS.OBS --metric_name=request_count --dim.0=bucket_name,{bucket}
skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud CES ListAlarmRules --cli-region={region} --namespace=SYS.OBS
skill-quality-cli run --skill-name huawei-cloud-obs-bucket-monitoring -- hcloud CTS ListTraces --cli-region={region} --service_type=OBS --trace_type=system
```

## Official documentation

- Bucket logging user manual: obs_03_0329 (config, log naming, agency `obs:object:PutObject`)
- OBS logging API: obs_04_0032 (`GET/PUT /?logging`)
- CTS audit of OBS: obs_03_0020
- Security best practice (CTS + logging + CES): obs_05_2100
- Malicious access protection (Remote IP monitoring): obs_05_2321
- LTS parse bucket logs (OBS→EG→FunctionGraph→LTS): obs_05_2400
- CES product description: CES 概述
