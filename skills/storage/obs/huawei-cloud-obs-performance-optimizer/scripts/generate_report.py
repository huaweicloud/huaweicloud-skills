#!/usr/bin/env python3
"""Generate comprehensive OBS performance optimization report.

Usage:
    python3 generate_report.py --bucket-name <bucket> [--region cn-north-4]
        [--sample-size 5000] [--time-range 24]
"""

import argparse
import hashlib
import math
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone

from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkcore.http.http_config import HttpConfig
from huaweicloudsdkobs.v1 import ObsClient, ListObjectsRequest
from huaweicloudsdkobs.v1.obs_credentials import ObsCredentials
from huaweicloudsdkces.v1 import CesClient, ShowMetricDataRequest
from huaweicloudsdkces.v1.region.ces_region import CesRegion


CES_NAMESPACE = 'SYS.OBS'
CES_METRICS = [
    'get_request_count',
    'put_request_count',
    'head_request_count',
    'delete_request_count',
]
import re as _re

TIMESTAMP_PATTERNS = [
    _re.compile(r'^\d{8}$'),
    _re.compile(r'^\d{10}$'),
    _re.compile(r'^\d{12}$'),
    _re.compile(r'^\d{14}$'),
    _re.compile(r'^\d{4}-\d{2}-\d{2}$'),
]


# Explicit credential env var whitelist, in priority order.
# Only these keys are consulted — unrelated keys that merely contain
# "ACCESS_KEY"/"_AK" (e.g. OBS_AK of another product) are ignored.
AK_CANDIDATES = ['HW_ACCESS_KEY', 'HUAWEI_ACCESS_KEY', 'HUAWEICLOUD_SDK_AK', 'AKSK']
SK_CANDIDATES = ['HW_SECRET_KEY', 'HUAWEI_SECRET_KEY', 'HUAWEICLOUD_SDK_SK', 'AKSK_SECRET']


def get_credentials():
    """Read AK/SK from a fixed whitelist of environment variables."""
    ak = next((os.environ[k] for k in AK_CANDIDATES if os.environ.get(k)), None)
    sk = next((os.environ[k] for k in SK_CANDIDATES if os.environ.get(k)), None)
    if not ak or not sk:
        print("ERROR: No AK/SK found in environment variables.", file=sys.stderr)
        sys.exit(1)
    return ak, sk


def create_clients(region):
    ak, sk = get_credentials()
    obs_credentials = ObsCredentials(ak, sk)
    project_id = os.environ.get('HW_PROJECT_ID')
    if project_id:
        basic_credentials = BasicCredentials(ak, sk, project_id=project_id)
    else:
        basic_credentials = BasicCredentials(ak, sk)
    iam_endpoint = os.environ.get('IAM_ENDPOINT')
    if iam_endpoint:
        basic_credentials = basic_credentials.with_iam_endpoint(iam_endpoint)
    obs_endpoint = os.environ.get('OBS_ENDPOINT') or f'https://obs.{region}.myhuaweicloud.com'
    config = HttpConfig.get_default_config()
    if os.environ.get('OBS_SKIP_SSL_VERIFY'):
        config.ignore_ssl_verification = True
    obs_client = ObsClient.new_builder().with_http_config(config).with_credentials(obs_credentials).with_endpoint(obs_endpoint).build()
    region_map = {
        'cn-north-4': CesRegion.CN_NORTH_4,
        'cn-north-1': CesRegion.CN_NORTH_1,
        'cn-east-3': CesRegion.CN_EAST_3,
        'cn-south-1': CesRegion.CN_SOUTH_1,
    }
    ces_builder = CesClient.new_builder().with_http_config(config).with_credentials(basic_credentials).with_region(
        region_map.get(region, CesRegion.CN_NORTH_4))
    ces_endpoint = os.environ.get('CES_ENDPOINT')
    if ces_endpoint:
        ces_builder = ces_builder.with_endpoint(ces_endpoint)
    ces_client = ces_builder.build()
    return obs_client, ces_client


def sample_objects(client, bucket_name, sample_size):
    """Sample objects with metadata, with cursor-advancement guard and
    key deduplication to prevent re-appending the same page when the
    server reports is_truncated without a usable next_marker."""
    objects = []
    seen = set()
    marker = None
    while len(objects) < sample_size:
        request = ListObjectsRequest(bucket_name=bucket_name, max_keys=min(1000, sample_size - len(objects)), marker=marker)
        response = client.list_objects(request)
        if not response or not response.contents:
            break
        new_keys = 0
        for obj in response.contents:
            if obj.key in seen:
                continue
            seen.add(obj.key)
            objects.append({
                'key': obj.key,
                'size': int(obj.size) if obj.size else 0,
                'storage_class': obj.storage_class or 'STANDARD',
                'last_modified': obj.last_modified or '',
            })
            new_keys += 1
            if len(objects) >= sample_size:
                break
        if not response.is_truncated:
            break
        next_marker = getattr(response, 'next_marker', None) or (
            response.contents[-1].key if response.contents else None)
        if not next_marker or next_marker == marker or new_keys == 0:
            break
        marker = next_marker
    return objects


def analyze_naming(keys):
    prefixes = [k.split('/')[0] if '/' in k else k[:8] for k in keys]
    distinct = len(set(prefixes))
    counts = Counter(prefixes)
    total = len(prefixes)
    entropy = 0.0
    for c in counts.values():
        p = c / total
        entropy -= p * math.log2(p) if p > 0 else 0
    ts_count = sum(1 for p in prefixes if any(pat.match(p) for pat in TIMESTAMP_PATTERNS))
    ts_ratio = ts_count / total if total else 0
    monotonic = False
    if len(prefixes) >= 10:
        inc = sum(1 for i in range(1, len(prefixes)) if prefixes[i] > prefixes[i-1])
        monotonic = inc / len(prefixes) > 0.9
    sequential = ts_ratio > 0.5 or monotonic or entropy < 3.0
    if entropy < 2.0:
        risk = "Critical"
    elif entropy < 3.0:
        risk = "High"
    elif entropy < 5.0:
        risk = "Medium"
    else:
        risk = "Low"
    return {
        'distinct_prefixes': distinct, 'entropy': round(entropy, 2),
        'timestamp_ratio': round(ts_ratio, 2), 'monotonic': monotonic,
        'sequential': sequential, 'risk': risk, 'top_prefixes': counts.most_common(10),
    }


def query_ces(ces_client, bucket_name, time_range_hours):
    to_ts = int(time.time() * 1000)
    from_ts = to_ts - time_range_hours * 3600 * 1000
    results = {}
    for metric in CES_METRICS:
        try:
            req = ShowMetricDataRequest(
                namespace=CES_NAMESPACE, metric_name=metric,
                dim_0=f'bucket_name,{bucket_name}', filter='average',
                period=3600, _from=from_ts, to=to_ts,
            )
            resp = ces_client.show_metric_data(req)
            if resp and resp.datapoints:
                dps = resp.datapoints
                avgs = [dp.average or 0 for dp in dps]
                results[metric] = {
                    'count': len(dps),
                    'avg': round(sum(avgs) / len(avgs), 2) if avgs else 0,
                    'max': round(max(dp.max or 0 for dp in dps), 2),
                    'total': round(sum(avgs), 2),
                }
            else:
                results[metric] = {'count': 0, 'avg': 0, 'max': 0, 'total': 0}
        except Exception:
            results[metric] = {'count': 0, 'avg': 0, 'max': 0, 'total': 0}
    return results


def recommend_transitions(objects):
    now = datetime.now(timezone.utc)
    recs = []
    for obj in objects:
        if not obj['last_modified']:
            continue
        try:
            dt = datetime.fromisoformat(obj['last_modified'].replace('Z', '+00:00'))
        except (ValueError, AttributeError):
            continue
        days = (now - dt).days
        sc = obj['storage_class']
        rec = None
        if sc == 'STANDARD' and days >= 90:
            rec = 'COLD'
        elif sc == 'STANDARD' and days >= 30:
            rec = 'WARM'
        elif sc == 'WARM' and days >= 60:
            rec = 'COLD'
        if rec:
            recs.append({'key': obj['key'], 'from': sc, 'to': rec, 'days': days})
    return recs


def main():
    parser = argparse.ArgumentParser(description='Generate comprehensive OBS performance optimization report.')
    parser.add_argument('--bucket-name', required=True, help='Target OBS bucket name')
    parser.add_argument('--region', default='cn-north-4', help='Huawei Cloud region')
    parser.add_argument('--sample-size', type=int, default=5000, help='Sample size (default: 5000)')
    parser.add_argument('--time-range', type=int, default=24, help='CES time range in hours (default: 24)')
    args = parser.parse_args()

    print(f"{'=' * 70}")
    print(f"  OBS PERFORMANCE OPTIMIZATION REPORT")
    print(f"{'=' * 70}")
    print(f"  Bucket:      {args.bucket_name}")
    print(f"  Region:      {args.region}")
    print(f"  Sample Size: {args.sample_size}")
    print(f"  Time Range:  {args.time_range} hours")
    print(f"  Generated:   {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'=' * 70}")
    print()

    obs_client, ces_client = create_clients(args.region)

    # 1. Sample objects
    print("[1/7] Sampling objects...")
    objects = sample_objects(obs_client, args.bucket_name, args.sample_size)
    keys = [o['key'] for o in objects]
    print(f"      Sampled {len(keys)} objects.")
    print()

    # 2. Bucket overview
    print("[2/7] Bucket Overview")
    print(f"{'─' * 70}")
    total_size = sum(o['size'] for o in objects)
    class_counts = Counter(o['storage_class'] for o in objects)
    print(f"  Total objects sampled: {len(objects)}")
    print(f"  Total size:            {total_size / (1024*1024):.2f} MB")
    print(f"  Storage class distribution:")
    for sc, count in class_counts.most_common():
        pct = count / len(objects) * 100 if objects else 0
        print(f"    {sc:20s}  {count:6d} ({pct:.1f}%)")
    print()

    # 3. Naming pattern analysis
    print("[3/7] Naming Pattern Analysis")
    print(f"{'─' * 70}")
    naming = {}
    if keys:
        naming = analyze_naming(keys)
        print(f"  Distinct prefixes:      {naming['distinct_prefixes']}")
        print(f"  Shannon entropy:        {naming['entropy']} bits")
        print(f"  Timestamp prefix ratio: {naming['timestamp_ratio']}")
        print(f"  Monotonic ordering:     {'Yes' if naming['monotonic'] else 'No'}")
        print(f"  Sequential detected:    {'YES' if naming['sequential'] else 'No'}")
        print(f"  Risk level:             {naming['risk']}")
        print(f"  Top prefixes:")
        for p, c in naming['top_prefixes']:
            print(f"    {p:40s}  {c:6d}")
    print()

    # 4. Random prefix recommendation
    print("[4/7] Random Prefix Recommendation")
    print(f"{'─' * 70}")
    if keys and (naming.get('sequential') if keys else False):
        print("  ⚠️  Sequential prefix detected — random prefix recommended.")
        print("  Algorithm: hashlib.md5(key).hexdigest()[:3] (3-digit hex prefix)")
        print()
        print("  Example transformations:")
        for key in keys[:10]:
            h = hashlib.md5(key.encode('utf-8')).hexdigest()[:3]
            parts = key.split('/', 1)
            new_key = f"{h}-{parts[0]}/{parts[1]}" if len(parts) > 1 else f"{h}-{key}"
            print(f"    {key}")
            print(f"    → {new_key}")
            print()
    else:
        print("  No sequential prefix detected. No prefix optimization needed.")
    print()

    # 5. QPS distribution
    print("[5/7] QPS Distribution (CES Metrics)")
    print(f"{'─' * 70}")
    ces_results = query_ces(ces_client, args.bucket_name, args.time_range)
    for metric, data in ces_results.items():
        print(f"  {metric}:")
        print(f"    Datapoints: {data['count']}, Avg: {data['avg']}, Max: {data['max']}, Total: {data['total']}")
    print()

    # 6. Hot partition detection
    print("[6/7] Hot Partition Detection")
    print(f"{'─' * 70}")
    if keys:
        total_requests = sum(d['total'] for d in ces_results.values())
        hot = total_requests > 1000 and naming.get('entropy', 99) < 3.0 and naming.get('distinct_prefixes', 99) < 8
        if hot:
            print("  ⚠️  HOT PARTITION DETECTED!")
            print(f"  Total requests: {total_requests}")
            print(f"  Distinct prefixes: {naming['distinct_prefixes']}")
            print(f"  Entropy: {naming['entropy']} bits")
            print("  Recommendation: Use random hash prefixes to distribute load.")
        else:
            print("  No hot partition detected.")
            print(f"  Total requests: {total_requests}")
            print(f"  Distinct prefixes: {naming.get('distinct_prefixes', 'N/A')}")
            print(f"  Entropy: {naming.get('entropy', 'N/A')} bits")
    print()

    # 7. Storage class optimization
    print("[7/7] Storage Class Optimization")
    print(f"{'─' * 70}")
    recs = recommend_transitions(objects)
    if recs:
        transitions = Counter(f"{r['from']} → {r['to']}" for r in recs)
        print(f"  Found {len(recs)} objects with transition recommendations:")
        for t, c in transitions.most_common():
            print(f"    {t:30s}  {c:6d} objects")
        print()
        print("  Sample recommendations (first 10):")
        for r in recs[:10]:
            print(f"    {r['key']}")
            print(f"      {r['from']} → {r['to']} ({r['days']} days since modified)")
    else:
        print("  No transition recommendations. All objects in optimal storage classes.")
    print()

    # Summary
    print(f"{'=' * 70}")
    print("  SUMMARY")
    print(f"{'=' * 70}")
    print(f"  1. Naming pattern: {'⚠️ Sequential detected' if naming.get('sequential') else '✓ OK'}")
    print(f"  2. Risk level: {naming.get('risk', 'N/A')}")
    print(f"  3. Hot partition: {'⚠️ Detected' if (keys and hot) else '✓ None'}")
    print(f"  4. Storage transitions: {len(recs)} recommended")
    print()
    print("  NOTE: Object renaming/migration is NOT auto-executed.")
    print("        This report provides recommendations only.")
    print(f"{'=' * 70}")


if __name__ == '__main__':
    main()