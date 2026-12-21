#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CES metric query for OBS buckets (F1) + CES alarm rule listing (F5).

Queries the SYS.OBS namespace metrics (request_count, download_bytes,
upload_bytes, request_count_4xx, request_count_5xx) for a given bucket
dimension, and lists CES alarm rules filtered by namespace=SYS.OBS.
Metric names follow the official OBS monitoring-metric list (usermanual-obs
obs_03_0010); the legacy names 4xx_count / 5xx_count do NOT exist in SYS.OBS
(CES returns ces.0013). A single unavailable metric is skipped with a WARN
instead of failing the whole query.

Mode: SDK (huaweicloudsdkces v1 ShowMetricData / v2 ListAlarmRules).
REST fallback (verified from SDK source _http_info):
  - GET /V1.0/{project_id}/metric-data          (ces v1, uppercase V)
  - GET /v2/{project_id}/alarms                 (ces v2)

Project scope: CES APIs are project-scoped. The project_id is resolved from
the HW_PROJECT_ID env var (or HUAWEICLOUD_SDK_PROJECT_ID), falling back to an
automatic IAM Keystone lookup (IAM_ENDPOINT env var overrides the IAM domain,
default https://iam.{region}.myhuaweicloud.com). Without project_id the v1 API
returns ces.0047 (URI incorrect, HTTP 400) — this is a code/config issue, not
an environment limitation.

Known environment limitation: intranet HCSO CES may expose the v1 API only
behind an APIGW that returns 404 APIGW.0101. The script reports this verbatim
as an environment limitation; it does NOT guess alternative endpoints.

Credentials are read ONLY from environment variables (HW_ACCESS_KEY/HW_SECRET_KEY
or HUAWEICLOUD_SDK_AK/HUAWEICLOUD_SDK_SK). Never hardcode AK/SK.

Usage:
  python3 obs_ces_metrics.py metrics --bucket {bucket} [--region {region}]
      [--metric request_count] [--period 300] [--filter average] [--minutes 60]
  python3 obs_ces_metrics.py alarms [--region {region}]

Region resolution order: --region argument > HUAWEI_REGION env > HW_REGION env
> built-in default (cn-north-7, intranet HCSO). Set HUAWEI_REGION (e.g.
cn-north-4) in public-cloud environments.
"""
import argparse
import json
import os
import sys
import time

try:
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.http.http_config import HttpConfig
    from huaweicloudsdkces.v1 import CesClient, ShowMetricDataRequest
    from huaweicloudsdkces.v2 import CesClient as CesClientV2, ListAlarmRulesRequest
except ImportError as e:
    print(f"[FATAL] Huawei Cloud SDK missing: {e}. pip install huaweicloudsdkcore huaweicloudsdkces", file=sys.stderr)
    sys.exit(2)

# Metric names verified against the official OBS monitoring-metric list
# (usermanual-obs obs_03_0010, namespace SYS.OBS). The legacy names
# 4xx_count / 5xx_count do NOT exist in SYS.OBS (CES returns ces.0013);
# the correct error-request metrics are request_count_4xx / request_count_5xx.
DEFAULT_METRICS = ["request_count", "download_bytes", "upload_bytes",
                   "request_count_4xx", "request_count_5xx"]


def default_region() -> str:
    """Environment-aware region default: HUAWEI_REGION -> HW_REGION -> cn-north-7."""
    return (os.environ.get("HUAWEI_REGION") or os.environ.get("HW_REGION")
            or "cn-north-7")


def get_credentials(project_id=None):
    ak = os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEICLOUD_SDK_AK")
    sk = os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEICLOUD_SDK_SK")
    if not ak or not sk:
        print("[FATAL] Missing credentials: set HW_ACCESS_KEY / HW_SECRET_KEY env vars", file=sys.stderr)
        sys.exit(2)
    pid = project_id or os.environ.get("HW_PROJECT_ID") or os.environ.get("HUAWEICLOUD_SDK_PROJECT_ID")
    return BasicCredentials(ak, sk, pid) if pid else BasicCredentials(ak, sk)


def lookup_project_id(region: str, suffix: str = "myhuaweicloud.com") -> str:
    """Resolve the project id for a region via IAM Keystone (cached in HW_PROJECT_ID)."""
    cached = os.environ.get("HW_PROJECT_ID") or os.environ.get("HUAWEICLOUD_SDK_PROJECT_ID")
    if cached:
        return cached
    try:
        from huaweicloudsdkiam.v3 import IamClient, KeystoneListProjectsRequest
        env_ak = os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEICLOUD_SDK_AK")
        env_sk = os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEICLOUD_SDK_SK")
        iam_endpoint = os.environ.get("IAM_ENDPOINT") or f"https://iam.{region}.{suffix}"
        b = (IamClient.new_builder()
             .with_credentials(BasicCredentials(env_ak, env_sk))
             .with_endpoint(iam_endpoint)
             .build())
        resp = b.keystone_list_projects(KeystoneListProjectsRequest(name=region))
        pid = resp.projects[0].id if resp.projects else None
        if pid:
            os.environ["HW_PROJECT_ID"] = pid
        return pid
    except Exception as e:
        print(f"[WARN] IAM project lookup failed: {e}", file=sys.stderr)
        return None


def require_project_id(region: str, suffix: str) -> str:
    """CES APIs are project-scoped: without project_id the v1 API returns
    ces.0047 (URI incorrect, HTTP 400). Fail loudly instead of continuing."""
    pid = lookup_project_id(region, suffix)
    if not pid:
        print("[FATAL] Could not resolve project_id (CES requires it; the API returns "
              "ces.0047 without it). Set the HW_PROJECT_ID env var explicitly.", file=sys.stderr)
        sys.exit(2)
    return pid


def build_client(region: str, pid: str, suffix: str = "myhuaweicloud.com", insecure: bool = False):
    endpoint = f"https://ces.{region}.{suffix}"
    cfg = None
    if insecure:
        # Intranet HCSO endpoints may present certificates whose SAN does not
        # match the regional hostname; --insecure skips verification (opt-in).
        cfg = HttpConfig.get_default_config()
        cfg.ignore_ssl_verification = True
    b1 = CesClient.new_builder().with_credentials(get_credentials(pid)).with_endpoint(endpoint)
    b2 = CesClientV2.new_builder().with_credentials(get_credentials(pid)).with_endpoint(endpoint)
    if cfg is not None:
        b1 = b1.with_http_config(cfg)
        b2 = b2.with_http_config(cfg)
    return b1.build(), b2.build()


def cmd_metrics(args):
    suffix = getattr(args, "endpoint_suffix", None) or "myhuaweicloud.com"
    pid = require_project_id(args.region, suffix)
    client, _ = build_client(args.region, pid, suffix, getattr(args, "insecure", False))
    now = int(time.time() * 1000)
    frm = now - args.minutes * 60 * 1000
    metrics = [args.metric] if args.metric else DEFAULT_METRICS
    out = {"bucket": args.bucket, "region": args.region, "window_minutes": args.minutes,
           "datapoints": {}, "errors": {}}
    for metric in metrics:
        # This SDK version's request classes have no with_* fluent setters;
        # all params are passed via the constructor (attribute "_from" is name-mangled).
        req = ShowMetricDataRequest(
            _from=frm,
            to=now,
            filter=args.filter,
            period=args.period,
            namespace="SYS.OBS",
            metric_name=metric,
            dim_0=f"bucket_name,{args.bucket}",
        )
        try:
            resp = client.show_metric_data(req)
            pts = [{"timestamp": p.timestamp, "value": p.average if p.average is not None else (p.max or p.min or p.sum)}
                   for p in (resp.datapoints or [])]
            out["datapoints"][metric] = pts
        except Exception as e:
            msg = str(e)
            if "ces.0013" in msg:
                # Metric not available in this environment (e.g. some HCSO
                # deployments expose a different metric set). Skip it with a
                # WARN instead of failing the whole query.
                print(f"[WARN] metric '{metric}' unavailable (ces.0013); skipping it", file=sys.stderr)
                out["errors"][metric] = msg
                continue
            out["errors"][metric] = msg
            if "ces.0047" in msg:
                out["errors"]["_hint"] = ("ces.0047 (URI incorrect) usually means the request lacks a "
                                          "project_id. Verify HW_PROJECT_ID is set (or resolvable via IAM) "
                                          "and that the region/endpoint are correct.")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if not out["errors"] else 1


def cmd_alarms(args):
    suffix = getattr(args, "endpoint_suffix", None) or "myhuaweicloud.com"
    pid = require_project_id(args.region, suffix)
    _, client2 = build_client(args.region, pid, suffix, getattr(args, "insecure", False))
    req = ListAlarmRulesRequest(namespace="SYS.OBS", limit=args.limit)
    try:
        resp = client2.list_alarm_rules(req)
        # ListAlarmRulesResponse exposes the rule list as "alarms" (not alarm_rules).
        # Each element is a ListAlarmRespBodyAlarms; metric_name/level live in
        # policies[0] (PolicyResp), not on the rule object itself.
        alarms = []
        for a in (getattr(resp, "alarms", None) or []):
            policy = (getattr(a, "policies", None) or [None])[0]
            alarms.append({
                "name": a.name,
                "alarm_id": a.alarm_id,
                "namespace": a.namespace,
                "metric_name": getattr(policy, "metric_name", None),
                "alarm_level": getattr(policy, "level", None),
                "enabled": getattr(a, "enabled", None),
            })
        print(json.dumps({"region": args.region, "sys_obs_alarm_rules": alarms}, indent=2, ensure_ascii=False))
        return 0
    except Exception as e:
        print(json.dumps({"error": str(e)}, indent=2), file=sys.stderr)
        return 1


def main():
    ap = argparse.ArgumentParser(description="OBS CES metrics (F1) and alarm rules (F5)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("metrics", help="query SYS.OBS bucket metrics")
    p1.add_argument("--bucket", required=True)
    p1.add_argument("--region", default=default_region(),
                    help="region (default: env HUAWEI_REGION, then HW_REGION, then cn-north-7)")
    p1.add_argument("--metric", default=None, help="single metric name; default = all 5")
    p1.add_argument("--period", type=int, default=300)
    p1.add_argument("--filter", default="average", choices=["average", "max", "min", "sum"])
    p1.add_argument("--minutes", type=int, default=60)
    p1.add_argument("--endpoint-suffix", default="myhuaweicloud.com",
                    help="endpoint domain suffix (intranet HCSO may need ulanqab.huawei.com)")
    p2 = sub.add_parser("alarms", help="list CES alarm rules for namespace SYS.OBS")
    p2.add_argument("--region", default=default_region(),
                    help="region (default: env HUAWEI_REGION, then HW_REGION, then cn-north-7)")
    p2.add_argument("--limit", type=int, default=100)
    p2.add_argument("--endpoint-suffix", default="myhuaweicloud.com",
                    help="endpoint domain suffix (intranet HCSO may need ulanqab.huawei.com)")
    ap.add_argument("--insecure", action="store_true",
                    help="skip TLS certificate verification (intranet endpoints with mismatched SAN)")
    args = ap.parse_args()
    sys.exit(cmd_metrics(args) if args.cmd == "metrics" else cmd_alarms(args))


if __name__ == "__main__":
    main()
