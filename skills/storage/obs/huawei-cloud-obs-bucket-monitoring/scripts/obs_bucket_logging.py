#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OBS bucket access-logging configuration tool (F2 query / F3 configure).

Uses esdk-obs-python because huaweicloudsdkobs v1 ObsClient has NO bucket
logging methods (verified in Phase 2 via dir()). REST equivalents (documented
in api-obs obs_04_0032): GET /?logging and PUT /?logging.

F3 is a MUTATING operation: the script requires explicit --confirm to apply
a logging configuration.

OBS requires the log-delivery group to hold WRITE + READ_ACP on the target
(log) bucket BEFORE setBucketLogging succeeds (error otherwise: "You must
give the log-delivery group WRITE and READ_ACP permissions to the target
bucket"). The `grant-log-delivery` subcommand applies that prerequisite ACL.

Credentials are read ONLY from environment variables (HW_ACCESS_KEY/HW_SECRET_KEY
or HUAWEICLOUD_SDK_AK/HUAWEICLOUD_SDK_SK). Never hardcode AK/SK.

Proxy support (REQUIRED in Huawei office network / any proxy environment —
esdk-obs-python does NOT read HTTPS_PROXY by itself and would time out):
  Priority: CLI args > HTTPS_PROXY env var > direct connection.
  - CLI: --proxy-host H --proxy-port P --proxy-user U --proxy-pass W
    (the other --proxy-* args only take effect when --proxy-host is given)
  - Env: HTTPS_PROXY / https_proxy, e.g. http://user:pass@host:port or
    http://host:port (parsed with urllib.parse; hostname/port/username/
    password are extracted and passed to ObsClient as proxy_host/proxy_port/
    proxy_username/proxy_password).
  Proxy credentials are never echoed to stdout/stderr or logs.

Usage:
  python3 obs_bucket_logging.py get --bucket {bucket} [--endpoint ...]
  python3 obs_bucket_logging.py grant-log-delivery --bucket {log_bucket} --confirm
  python3 obs_bucket_logging.py set --bucket {bucket} --target-bucket {log_bucket}
      --target-prefix {prefix} [--agency {agency}] --confirm
"""
import argparse
import json
import os
import re
import sys
import urllib.parse

try:
    from obs import ObsClient, Logging, Grant, Grantee, Owner
    from obs.model import ACL
except ImportError:
    print("[FATAL] esdk-obs-python is required: pip install esdk-obs-python", file=sys.stderr)
    sys.exit(2)

LOG_DELIVERY_GROUP = "LogDelivery"  # exact group name required by esdk-obs-python
# (convertor.OBS_ALLOWED_GROUP = ['Everyone', 'AuthenticatedUsers', 'LogDelivery'];
#  any other value is silently mapped to None -> HTTP 400 "Invalid id")


def strip_scheme(endpoint: str) -> str:
    """Strip a leading http:// or https:// so we never build https://https://..."""
    return re.sub(r"^https?://", "", (endpoint or "").strip(), flags=re.I)


def resolve_proxy(args) -> dict:
    """Resolve proxy settings. Priority: CLI args > HTTPS_PROXY env > no proxy.

    Returns a dict suitable for ObsClient(**kwargs): proxy_host/proxy_port/
    proxy_username/proxy_password (only non-None keys are included).
    Never print/echo proxy credentials.
    """
    # 1. CLI args (only effective when --proxy-host is given)
    host = getattr(args, "proxy_host", None)
    if host:
        proxy = {"proxy_host": host}
        if getattr(args, "proxy_port", None):
            proxy["proxy_port"] = int(args.proxy_port)
        if getattr(args, "proxy_user", None):
            proxy["proxy_username"] = args.proxy_user
        if getattr(args, "proxy_pass", None):
            proxy["proxy_password"] = args.proxy_pass
        return proxy
    # 2. HTTPS_PROXY / https_proxy env var (standard format, parsed with urllib)
    raw = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if raw:
        p = urllib.parse.urlparse(raw if "://" in raw else "http://" + raw)
        if p.hostname:
            proxy = {"proxy_host": p.hostname}
            if p.port:
                proxy["proxy_port"] = p.port
            if p.username:
                proxy["proxy_username"] = urllib.parse.unquote(p.username)
            if p.password:
                proxy["proxy_password"] = urllib.parse.unquote(p.password)
            return proxy
    # 3. no proxy (direct connection)
    return {}


def add_proxy_args(ap) -> None:
    """Register --proxy-host/--proxy-port/--proxy-user/--proxy-pass on a parser."""
    ap.add_argument("--proxy-host", default=None,
                    help="proxy host (required for the other --proxy-* args to take effect)")
    ap.add_argument("--proxy-port", default=None, help="proxy port")
    ap.add_argument("--proxy-user", default=None, help="proxy username")
    ap.add_argument("--proxy-pass", default=None, help="proxy password (never echoed)")


def build_obs_client(args) -> ObsClient:
    ak = os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEICLOUD_SDK_AK")
    sk = os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEICLOUD_SDK_SK")
    if not ak or not sk:
        print("[FATAL] Missing credentials: set HW_ACCESS_KEY / HW_SECRET_KEY env vars", file=sys.stderr)
        sys.exit(2)
    return ObsClient(access_key_id=ak, secret_access_key=sk,
                     server="https://" + strip_scheme(args.endpoint),
                     **resolve_proxy(args))


def print_connection_error(op: str, endpoint: str, exc: Exception) -> None:
    """Readable message for connection-level failures (bad endpoint / DNS / timeout)."""
    print(f"[ERROR] {op} failed to connect to endpoint '{strip_scheme(endpoint)}': {exc}\n"
          f"        Possible causes:\n"
          f"        - wrong endpoint/region (check OBS_ENDPOINT env or --endpoint)\n"
          f"        - no network route to the OBS service from this host\n"
          f"        - DNS resolution failure or connection timeout\n"
          f"        - credentials are fine; this is a connectivity problem, not an auth problem.",
          file=sys.stderr)


def cmd_get(args):
    client = build_obs_client(args)
    try:
        resp = client.getBucketLogging(args.bucket)
    except Exception as e:
        print_connection_error("getBucketLogging", args.endpoint, e)
        sys.exit(1)
    if resp.status >= 300:
        print(f"[ERROR] getBucketLogging HTTP {resp.status}: {getattr(resp, 'errorMessage', '')}", file=sys.stderr)
        sys.exit(1)
    body = getattr(resp, "body", None)
    agency = getattr(body, "agency", None)
    tgt = getattr(body, "targetBucket", None)
    prefix = getattr(body, "targetPrefix", None)
    grants = getattr(body, "targetGrants", None)
    result = {
        "bucket": args.bucket,
        "logging_enabled": bool(tgt),
        "target_bucket": tgt,
        "target_prefix": prefix,
        "agency": agency,
        "grants": str(grants) if grants else None,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_grant_log_delivery(args):
    """Grant the OBS log-delivery group WRITE + READ_ACP on the target bucket.

    Required prerequisite for setBucketLogging (OBS returns HTTP 400 otherwise).
    MUTATING: requires --confirm.
    """
    if not args.confirm:
        print("[DENIED] grant-log-delivery is a MUTATING operation. Re-run with --confirm after the user has approved.",
              file=sys.stderr)
        sys.exit(3)
    client = build_obs_client(args)
    # read current ACL to preserve owner + existing grants
    try:
        resp = client.getBucketAcl(args.bucket)
    except Exception as e:
        print_connection_error("getBucketAcl", args.endpoint, e)
        sys.exit(1)
    if resp.status >= 300:
        print(f"[ERROR] getBucketAcl HTTP {resp.status}: {getattr(resp, 'errorMessage', '')}", file=sys.stderr)
        sys.exit(1)
    acl = resp.body  # obs.model.ACL (dict-like: owner + grants preserved)
    for perm in ("WRITE", "READ_ACP"):
        acl.add_grant(Grant(grantee=Grantee(group=LOG_DELIVERY_GROUP), permission=perm))
    resp = client.setBucketAcl(args.bucket, acl=acl)
    if resp.status >= 300:
        print(f"[ERROR] setBucketAcl HTTP {resp.status}: {getattr(resp, 'errorMessage', '')}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"bucket": args.bucket, "action": "grant-log-delivery",
                      "group": LOG_DELIVERY_GROUP,
                      "permissions": ["WRITE", "READ_ACP"], "status": "OK"}, indent=2))


def cmd_set(args):
    if not args.confirm:
        print("[DENIED] set is a MUTATING operation. Re-run with --confirm after the user has approved.",
              file=sys.stderr)
        sys.exit(3)
    client = build_obs_client(args)
    logging_conf = Logging(targetBucket=args.target_bucket,
                           targetPrefix=args.target_prefix,
                           agency=args.agency)
    try:
        resp = client.setBucketLogging(args.bucket, logstatus=logging_conf)
    except Exception as e:
        print_connection_error("setBucketLogging", args.endpoint, e)
        sys.exit(1)
    if resp.status >= 300:
        print(f"[ERROR] setBucketLogging HTTP {resp.status}: {getattr(resp, 'errorMessage', '')}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"bucket": args.bucket, "action": "setBucketLogging",
                      "target_bucket": args.target_bucket,
                      "target_prefix": args.target_prefix,
                      "agency": args.agency, "status": "OK"}, indent=2))


def main():
    ap = argparse.ArgumentParser(description="OBS bucket access-logging config (F2 get / F3 set)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pg = sub.add_parser("get", help="query bucket logging configuration (F2)")
    pg.add_argument("--bucket", required=True)
    pg.add_argument("--endpoint", default=os.environ.get("OBS_ENDPOINT", "obs.cn-north-7.ulanqab.huawei.com"))
    add_proxy_args(pg)
    pl = sub.add_parser("grant-log-delivery",
                        help="grant log-delivery group WRITE+READ_ACP on target bucket (F3 prerequisite, MUTATING)")
    pl.add_argument("--bucket", required=True, help="target (log) bucket to grant on")
    pl.add_argument("--endpoint", default=os.environ.get("OBS_ENDPOINT", "obs.cn-north-7.ulanqab.huawei.com"))
    pl.add_argument("--confirm", action="store_true", help="required for the mutating operation")
    add_proxy_args(pl)
    ps = sub.add_parser("set", help="configure bucket logging (F3, MUTATING)")
    ps.add_argument("--bucket", required=True)
    ps.add_argument("--target-bucket", required=True)
    ps.add_argument("--target-prefix", default="log/")
    ps.add_argument("--agency", default=None, help="IAM agency with obs:object:PutObject on target bucket")
    ps.add_argument("--endpoint", default=os.environ.get("OBS_ENDPOINT", "obs.cn-north-7.ulanqab.huawei.com"))
    ps.add_argument("--confirm", action="store_true", help="required for the mutating set operation")
    add_proxy_args(ps)
    args = ap.parse_args()
    if args.cmd == "get":
        cmd_get(args)
    elif args.cmd == "grant-log-delivery":
        cmd_grant_log_delivery(args)
    else:
        cmd_set(args)


if __name__ == "__main__":
    main()
