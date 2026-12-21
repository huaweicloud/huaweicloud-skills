#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CTS audit-record query for OBS (F4) + LTS log search (F8).

F4: huaweicloudsdkcts v3 ListTraces — service_type=OBS, trace_type=system
    (management events) or data (data events: GetObject, PutObject...).
    REST path verified from SDK source: GET /v3/{project_id}/traces
F8: huaweicloudsdklts v2 ListLogs with QueryLtsLogParams body.
    REST path verified from SDK source:
    POST /v2/{project_id}/groups/{log_group_id}/streams/{log_stream_id}/content/query
    F8 depends on an existing LTS log group/stream (F7 pipeline).

Credentials are read ONLY from environment variables (HW_ACCESS_KEY/HW_SECRET_KEY
or HUAWEICLOUD_SDK_AK/HUAWEICLOUD_SDK_SK). Never hardcode AK/SK.

Usage:
  python3 obs_cts_lts_query.py traces --bucket {bucket} [--region {region}]
      [--trace-type system|data] [--minutes 1440] [--limit 20]
  python3 obs_cts_lts_query.py lts-search --group-id {id} --stream-id {id}
      [--region {region}] [--keywords ERROR] [--minutes 60] [--limit 50]

Region resolution order: --region argument > HUAWEI_REGION env > HW_REGION env
> built-in default (cn-north-7, intranet HCSO). Set HUAWEI_REGION (e.g.
cn-north-4) in public-cloud environments.

Exit-code semantics for lts-search:
  - Dependency-precondition errors (LTS.0201 log group/stream does not exist,
    F7 pipeline not configured) print the full error JSON + hint to stdout and
    exit 0 (informational exit — the missing dependency is an environment
    limitation, not a script failure).
  - Real execution errors (missing credentials, network failure, malformed
    request) still exit non-zero (2 for credential/SDK errors, 1 otherwise).
"""
import argparse
import datetime
import json
import os
import re
import sys
import time

try:
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcts.v3 import CtsClient, ListTracesRequest
    from huaweicloudsdklts.v2 import LtsClient, ListLogsRequest, QueryLtsLogParams
except ImportError as e:
    print(f"[FATAL] Huawei Cloud SDK missing: {e}. pip install huaweicloudsdkcore huaweicloudsdkcts huaweicloudsdklts", file=sys.stderr)
    sys.exit(2)


def get_credentials(project_id=None):
    ak = os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEICLOUD_SDK_AK")
    sk = os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEICLOUD_SDK_SK")
    if not ak or not sk:
        print("[FATAL] Missing credentials: set HW_ACCESS_KEY / HW_SECRET_KEY env vars", file=sys.stderr)
        sys.exit(2)
    pid = project_id or os.environ.get("HW_PROJECT_ID") or os.environ.get("HUAWEICLOUD_SDK_PROJECT_ID")
    return BasicCredentials(ak, sk, pid) if pid else BasicCredentials(ak, sk)


def default_region() -> str:
    """Environment-aware region default: HUAWEI_REGION -> HW_REGION -> cn-north-7."""
    return (os.environ.get("HUAWEI_REGION") or os.environ.get("HW_REGION")
            or "cn-north-7")


def lookup_project_id(region: str, suffix: str = "myhuaweicloud.com") -> str:
    """Resolve the project id for a region via IAM Keystone (cached in HW_PROJECT_ID)."""
    cached = os.environ.get("HW_PROJECT_ID")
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


def epoch_ms(minutes_ago: int) -> int:
    """CTS v3 from/to must be epoch milliseconds (per error CTS.0303)."""
    return int((datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes_ago)).timestamp() * 1000)


def cmd_traces(args):
    suffix = getattr(args, "endpoint_suffix", None) or "myhuaweicloud.com"
    endpoint = f"https://cts.{args.region}.{suffix}"
    pid = lookup_project_id(args.region, suffix)
    client = (CtsClient.new_builder()
              .with_credentials(get_credentials(pid))
              .with_endpoint(endpoint)
              .build())
    # This SDK version has no fluent with_* setters; use constructor args.
    req = ListTracesRequest(
        _from=epoch_ms(args.minutes),
        to=epoch_ms(0),
        service_type="OBS",
        trace_type=args.trace_type,
        resource_name=args.bucket,
        limit=args.limit,
    )
    try:
        resp = client.list_traces(req)
        traces = []
        for t in (resp.traces or []):
            traces.append({
                "time": t.time,
                "trace_name": t.trace_name,
                "resource_type": t.resource_type,
                "resource_name": t.resource_name,
                "trace_rating": t.trace_rating,
                "trace_type": t.trace_type,
                "request_id": t.request_id,
                "code": t.code,
                "source_ip": t.source_ip,
            })
        print(json.dumps({"bucket": args.bucket, "trace_type": args.trace_type,
                          "count": len(traces), "traces": traces}, indent=2, ensure_ascii=False))
        return 0
    except Exception as e:
        print(json.dumps({"error": str(e)}, indent=2), file=sys.stderr)
        return 1


def cmd_lts_search(args):
    suffix = getattr(args, "endpoint_suffix", None) or "myhuaweicloud.com"
    endpoint = f"https://lts.{args.region}.{suffix}"
    pid = lookup_project_id(args.region, suffix)
    client = (LtsClient.new_builder()
              .with_credentials(get_credentials(pid))
              .with_endpoint(endpoint)
              .build())
    now = int(time.time() * 1000)
    body = QueryLtsLogParams(
        start_time=str(now - args.minutes * 60 * 1000),
        end_time=str(now),
        keywords=args.keywords or "",
        limit=args.limit,
        is_desc=True,
        search_type="forwards",
    )
    req = ListLogsRequest(
        log_group_id=args.group_id,
        log_stream_id=args.stream_id,
        body=body,
    )
    try:
        resp = client.list_logs(req)
        logs = []
        for l in (resp.logs or []):
            logs.append({"content": l.content, "timestamp": getattr(l, "collect_time", None)})
        print(json.dumps({"group_id": args.group_id, "stream_id": args.stream_id,
                          "count": len(logs), "logs": logs[:args.limit]}, indent=2, ensure_ascii=False))
        return 0
    except Exception as e:
        msg = str(e)
        # F8 依赖前置条件缺失(LTS.0201 log group/stream 不存在、F7 管道未配置)属预期内
        # 依赖错误: 输出完整错误 + hint 后 exit 0(信息性退出, 不判失败)。
        # 真正的执行异常(凭据缺失、网络错误、参数错误)仍 exit 非零。
        if _is_lts_dependency_error(msg):
            print(json.dumps({
                "error": msg,
                "hint": ("F8 depends on an existing LTS log group/stream (F7 pipeline: OBS->EG->FunctionGraph->LTS). "
                         "If the group/stream does not exist, complete F7 configuration first. "
                         "Recorded as an environment limitation, not a script failure."),
                "dependency_error": True,
            }, indent=2))
            return 0
        print(json.dumps({"error": msg}, indent=2), file=sys.stderr)
        return 1


def _is_lts_dependency_error(msg: str) -> bool:
    """True when the LTS failure is an expected dependency-precondition error.

    Covers LTS.0201 (log group/stream does not exist) and related
    group/stream-not-found responses. Credential/network/parameter errors
    (e.g. missing AK/SK, timeout, malformed request) return False.
    """
    if not msg:
        return False
    codes = re.findall(r"LTS\.(\d+)", msg)
    if any(c in ("0201", "0202") for c in codes):
        return True
    low = msg.lower()
    if "log group" in low and ("not exist" in low or "not found" in low):
        return True
    if "log stream" in low and ("not exist" in low or "not found" in low):
        return True
    return False


def main():
    ap = argparse.ArgumentParser(description="CTS traces for OBS (F4) / LTS log search (F8)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("traces", help="query CTS audit records for OBS (F4)")
    p1.add_argument("--bucket", required=True)
    p1.add_argument("--region", default=default_region(),
                    help="region; default: HUAWEI_REGION env > HW_REGION env > cn-north-7")
    p1.add_argument("--trace-type", default="system", choices=["system", "data"])
    p1.add_argument("--minutes", type=int, default=1440)
    p1.add_argument("--limit", type=int, default=20)
    p1.add_argument("--endpoint-suffix", default="myhuaweicloud.com",
                    help="endpoint domain suffix (intranet HCSO may need ulanqab.huawei.com)")
    p2 = sub.add_parser("lts-search", help="search LTS logs (F8, requires F7 pipeline)")
    p2.add_argument("--group-id", required=True)
    p2.add_argument("--stream-id", required=True)
    p2.add_argument("--region", default=default_region(),
                    help="region; default: HUAWEI_REGION env > HW_REGION env > cn-north-7")
    p2.add_argument("--keywords", default=None)
    p2.add_argument("--minutes", type=int, default=60)
    p2.add_argument("--limit", type=int, default=50)
    p2.add_argument("--endpoint-suffix", default="myhuaweicloud.com",
                    help="endpoint domain suffix (intranet HCSO may need ulanqab.huawei.com)")
    args = ap.parse_args()
    sys.exit(cmd_traces(args) if args.cmd == "traces" else cmd_lts_search(args))


if __name__ == "__main__":
    main()
