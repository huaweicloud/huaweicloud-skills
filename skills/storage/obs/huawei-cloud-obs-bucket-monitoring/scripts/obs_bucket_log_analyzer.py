#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OBS bucket log Remote-IP distribution analyzer (F6).

Downloads bucket log objects (produced by OBS bucket access logging, F3) via
esdk-obs-python, parses each line against the documented OBS bucket log format,
and reports the Remote-IP access distribution with anomaly flags.

Log line format (from best practice obs_05_2400 / usermanual obs_03_0329):
  $BucketOwner $BucketName [$time_local] $RemoteIP $Requester $RequestID
  $Operation $Key "$Request-URI" $HTTPStatus $ErrorCode $BytesSent
  $ObjectSize $TotalTime $Turn-AroundTime "$Referer" "$User-Agent"
  $VersionID $STSLogUrn $StorageClass $TargetStorageClass "$DentryName"
  $IAMUserID $AccessKeyID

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
  python3 obs_bucket_log_analyzer.py analyze --bucket {bucket} --prefix {log_prefix}
      [--endpoint obs.cn-north-7.ulanqab.huawei.com] [--limit 100]
      [--top 20] [--status-filter 4xx,5xx] [--output report.json]
      [--proxy-host H --proxy-port P --proxy-user U --proxy-pass W]
"""
import argparse
import ipaddress
import json
import os
import re
import sys
import tempfile
import urllib.parse
from collections import Counter

try:
    from obs import ObsClient
except ImportError:
    print("[FATAL] esdk-obs-python is required: pip install esdk-obs-python", file=sys.stderr)
    sys.exit(2)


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

# Regex for the documented OBS bucket log format (Nginx-like).
LOG_PATTERN = re.compile(
    r'^(?P<bucket_owner>\S+)\s+(?P<bucket_name>\S+)\s+\[(?P<time_local>[^\]]+)\]\s+'
    r'(?P<remote_ip>\S+)\s+(?P<requester>\S+)\s+(?P<request_id>\S+)\s+'
    r'(?P<operation>\S+)\s+(?P<key>\S+)\s+"(?P<request_uri>[^"]*)"\s+'
    r'(?P<status>\d{3})\s+(?P<error_code>\S+)\s+(?P<bytes_sent>\S+)\s+'
    r'(?P<object_size>\S+)\s+(?P<total_time>\S+)\s+(?P<tat>\S+)\s+'
    r'"(?P<referer>[^"]*)"\s+"(?P<user_agent>[^"]*)"\s+'
    r'(?P<version_id>\S+)\s+(?P<sts_urn>\S+)\s+(?P<storage_class>\S+)\s+'
    r'(?P<target_class>\S+)\s+"(?P<dentry>[^"]*)"\s+(?P<iam_user>\S+)\s+(?P<ak>\S+)'
    r'(?:\s+(?P<trailing>.*))?$'
)

PRIVATE_NETS = None  # lazily built


def _is_private_ip(ip: str) -> bool:
    global PRIVATE_NETS
    if PRIVATE_NETS is None:
        PRIVATE_NETS = [
            ipaddress.ip_network(n) for n in (
                "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "fc00::/7",
            )
        ]
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in net for net in PRIVATE_NETS)


def parse_log_line(line: str):
    m = LOG_PATTERN.match(line.strip())
    return m.groupdict() if m else None


def analyze_file(path: str, status_filter=None):
    """Parse one log file; returns (records, unparsable_count)."""
    records, bad = [], 0
    wanted = set()
    if status_filter:
        for part in status_filter.split(","):
            p = part.strip().lower()
            if p == "4xx":
                wanted.update(range(400, 500))
            elif p == "5xx":
                wanted.update(range(500, 600))
            elif p.isdigit():
                wanted.add(int(p))
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = parse_log_line(line)
            if rec is None:
                bad += 1
                continue
            if wanted and int(rec["status"]) not in wanted:
                continue
            records.append(rec)
    return records, bad


def _add_common_args(ap):
    ap.add_argument("--bucket", required=True, help="bucket that STORES the logs (target bucket of bucket logging)")
    ap.add_argument("--prefix", required=True, help="log object key prefix (targetPrefix of bucket logging)")
    ap.add_argument("--endpoint", default=os.environ.get("OBS_ENDPOINT", "obs.cn-north-7.ulanqab.huawei.com"))
    ap.add_argument("--limit", type=int, default=100, help="max log objects to download (default 100)")
    ap.add_argument("--top", type=int, default=20, help="top N IPs to display (default 20)")
    ap.add_argument("--status-filter", default=None, help="e.g. 4xx,5xx or 403,404")
    ap.add_argument("--output", default=None, help="write JSON report to this file")
    add_proxy_args(ap)


def main():
    # Two invocation modes share one set of options:
    #   1. "analyze" subcommand — the form documented in SKILL.md.
    #   2. Legacy no-subcommand form — kept for backward compatibility.
    # They use separate parsers because a top-level required argument would
    # otherwise also be enforced when the subcommand form is used.
    ap = argparse.ArgumentParser(description="OBS bucket log Remote-IP analyzer (F6)")
    sub = ap.add_subparsers(dest="cmd")
    p1 = sub.add_parser("analyze", help="download bucket logs and analyze Remote-IP distribution")
    _add_common_args(p1)
    argv = sys.argv[1:]
    if argv and argv[0] == "analyze":
        args = p1.parse_args(argv[1:])
    else:
        legacy = argparse.ArgumentParser(
            description="OBS bucket log Remote-IP analyzer (F6)",
            epilog="Tip: the documented invocation is "
                   "'obs_bucket_log_analyzer.py analyze --bucket {log_bucket} --prefix {log_prefix}'.")
        _add_common_args(legacy)
        args = legacy.parse_args(argv)

    ak = os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEICLOUD_SDK_AK")
    sk = os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEICLOUD_SDK_SK")
    if not ak or not sk:
        print("[FATAL] Missing credentials: set HW_ACCESS_KEY / HW_SECRET_KEY env vars", file=sys.stderr)
        sys.exit(2)

    client = build_obs_client(args)

    # 1. list log objects under the prefix
    try:
        resp = client.listObjects(args.bucket, prefix=args.prefix, max_keys=args.limit)
    except Exception as e:
        print(f"[ERROR] listObjects failed to connect to endpoint "
              f"'{strip_scheme(args.endpoint)}': {e}\n"
              f"        Possible causes: wrong endpoint/region (check OBS_ENDPOINT env "
              f"or --endpoint), no network route to OBS, DNS failure or timeout. "
              f"This is a connectivity problem, not an auth problem.", file=sys.stderr)
        sys.exit(1)
    if resp.status >= 300:
        print(f"[ERROR] listObjects failed: HTTP {resp.status} {getattr(resp, 'errorMessage', '')}", file=sys.stderr)
        sys.exit(1)
    contents = getattr(resp.body, "contents", None) or []
    if isinstance(contents, dict):
        contents = [contents]
    keys = [c.key for c in contents]
    if not keys:
        print(f"[INFO] No log objects found under s3://{args.bucket}/{args.prefix} (bucket logging may not have produced logs yet)")
        report = {"bucket": args.bucket, "prefix": args.prefix, "objects": 0, "records": 0,
                  "unparsable": 0, "top_ips": [], "note": "no log objects found"}
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2, ensure_ascii=False)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return

    # 2. download & parse each object
    tmpdir = tempfile.mkdtemp(prefix="obs_logs_")
    all_records, total_bad = [], 0
    for key in keys:
        local = os.path.join(tmpdir, os.path.basename(key) or "log")
        r = client.getObject(args.bucket, key, downloadPath=local)
        if r.status >= 300:
            print(f"[WARN] download failed for {key}: HTTP {r.status}", file=sys.stderr)
            continue
        recs, bad = analyze_file(local, args.status_filter)
        all_records.extend(recs)
        total_bad += bad

    # 3. Remote IP distribution
    ip_counter = Counter(r["remote_ip"] for r in all_records)
    status_counter = Counter(r["status"] for r in all_records)
    op_counter = Counter(r["operation"] for r in all_records)
    total = len(all_records)
    top_ips = []
    for ip, cnt in ip_counter.most_common(args.top):
        err_hits = sum(1 for r in all_records if r["remote_ip"] == ip and int(r["status"]) >= 400)
        top_ips.append({
            "ip": ip,
            "requests": cnt,
            "share_pct": round(cnt * 100.0 / total, 2) if total else 0,
            "error_hits": err_hits,
            "error_rate_pct": round(err_hits * 100.0 / cnt, 2) if cnt else 0,
            "is_private": _is_private_ip(ip),
        })

    report = {
        "bucket": args.bucket,
        "prefix": args.prefix,
        "objects_scanned": len(keys),
        "records": total,
        "unparsable_lines": total_bad,
        "status_filter": args.status_filter,
        "status_distribution": dict(status_counter),
        "operation_distribution": dict(op_counter),
        "top_remote_ips": top_ips,
        "notes": [
            "Anomaly heuristics: error_rate_pct >= 50 with requests >= 10 suggests probing/abuse.",
            "is_private=true IPs are intranet sources; public IPs with high error rates deserve review.",
        ],
    }
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
