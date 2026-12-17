#!/usr/bin/env python3
"""Analyze OBS request QPS distribution using CES metrics.

Usage:
    python3 analyze_qps_distribution.py --bucket-name <bucket> [--region cn-north-4]
        [--time-range 24] [--detect-hotspot]
"""

import argparse
import os
import sys
import time
from collections import Counter

from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkcore.http.http_config import HttpConfig
from huaweicloudsdkces.v1 import CesClient, ShowMetricDataRequest
from huaweicloudsdkces.v1.region.ces_region import CesRegion
from huaweicloudsdkobs.v1.obs_credentials import ObsCredentials
from huaweicloudsdkobs.v1 import ObsClient, ListObjectsRequest


CES_NAMESPACE = 'SYS.OBS'
CES_METRICS = [
    'get_request_count',
    'put_request_count',
    'head_request_count',
    'delete_request_count',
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


def create_ces_client(region):
    """Create CES client."""
    ak, sk = get_credentials()
    # Support custom IAM endpoint and project ID via env vars (e.g. internal HCSO endpoints)
    iam_endpoint = os.environ.get('IAM_ENDPOINT')
    project_id = os.environ.get('HW_PROJECT_ID')
    if project_id:
        credentials = BasicCredentials(ak, sk, project_id=project_id)
    else:
        credentials = BasicCredentials(ak, sk)
    if iam_endpoint:
        credentials = credentials.with_iam_endpoint(iam_endpoint)
    region_map = {
        'cn-north-4': CesRegion.CN_NORTH_4,
        'cn-north-1': CesRegion.CN_NORTH_1,
        'cn-east-3': CesRegion.CN_EAST_3,
        'cn-south-1': CesRegion.CN_SOUTH_1,
    }
    ces_region = region_map.get(region, CesRegion.CN_NORTH_4)
    config = HttpConfig.get_default_config()
    if os.environ.get('OBS_SKIP_SSL_VERIFY'):
        config.ignore_ssl_verification = True
    builder = CesClient.new_builder() \
        .with_http_config(config) \
        .with_credentials(credentials) \
        .with_region(ces_region)
    # Support custom CES endpoint via env var
    ces_endpoint = os.environ.get('CES_ENDPOINT')
    if ces_endpoint:
        builder = builder.with_endpoint(ces_endpoint)
    client = builder.build()
    return client


def create_obs_client(region):
    """Create OBS client."""
    ak, sk = get_credentials()
    credentials = ObsCredentials(ak, sk)
    # Support custom endpoint via env var (e.g. internal HCSO endpoints)
    endpoint = os.environ.get('OBS_ENDPOINT') or f'https://obs.{region}.myhuaweicloud.com'
    config = HttpConfig.get_default_config()
    if os.environ.get('OBS_SKIP_SSL_VERIFY'):
        config.ignore_ssl_verification = True
    client = ObsClient.new_builder() \
        .with_http_config(config) \
        .with_credentials(credentials) \
        .with_endpoint(endpoint) \
        .build()
    return client


def query_ces_metrics(ces_client, bucket_name, metric_name, from_ts, to_ts):
    """Query CES metric data for a specific metric."""
    request = ShowMetricDataRequest(
        namespace=CES_NAMESPACE,
        metric_name=metric_name,
        dim_0=f'bucket_name,{bucket_name}',
        filter='average',
        period=3600,  # 1 hour granularity
        _from=from_ts,
        to=to_ts,
    )
    try:
        response = ces_client.show_metric_data(request)
        return response
    except Exception as e:
        print(f"  WARNING: Failed to query {metric_name}: {e}", file=sys.stderr)
        return None


def analyze_qps(ces_client, bucket_name, time_range_hours):
    """Analyze QPS distribution from CES metrics."""
    to_ts = int(time.time() * 1000)
    from_ts = to_ts - time_range_hours * 3600 * 1000

    results = {}
    for metric_name in CES_METRICS:
        response = query_ces_metrics(ces_client, bucket_name, metric_name, from_ts, to_ts)
        if response and response.datapoints:
            datapoints = response.datapoints
            avg_values = [dp.average or 0 for dp in datapoints]
            max_values = [dp.max or 0 for dp in datapoints]
            min_values = [dp.min or 0 for dp in datapoints]
            results[metric_name] = {
                'count': len(datapoints),
                'avg': round(sum(avg_values) / len(avg_values), 2) if avg_values else 0,
                'max': round(max(max_values), 2) if max_values else 0,
                'min': round(min(min_values), 2) if min_values else 0,
                'total': round(sum(avg_values), 2),
            }
        else:
            results[metric_name] = {'count': 0, 'avg': 0, 'max': 0, 'min': 0, 'total': 0}

    return results


def detect_hotspot(obs_client, ces_client, bucket_name, time_range_hours):
    """Detect hot partitions by cross-analyzing CES metrics and prefix distribution."""
    # Sample object keys (with cursor-advancement guard and dedup to
    # prevent re-appending the same page when next_marker is missing)
    keys = []
    seen = set()
    marker = None
    while len(keys) < 5000:
        request = ListObjectsRequest(
            bucket_name=bucket_name,
            max_keys=1000,
            marker=marker
        )
        response = obs_client.list_objects(request)
        if not response or not response.contents:
            break
        new_keys = 0
        for obj in response.contents:
            if obj.key in seen:
                continue
            seen.add(obj.key)
            keys.append(obj.key)
            new_keys += 1
        if not response.is_truncated:
            break
        next_marker = getattr(response, 'next_marker', None) or (
            response.contents[-1].key if response.contents else None)
        if not next_marker or next_marker == marker or new_keys == 0:
            break
        marker = next_marker

    if not keys:
        return {'detected': False, 'reason': 'No objects found'}

    # Compute prefix distribution
    prefixes = [k.split('/')[0] if '/' in k else k[:8] for k in keys]
    prefix_counts = Counter(prefixes)
    distinct = len(prefix_counts)

    # Query total request count
    to_ts = int(time.time() * 1000)
    from_ts = to_ts - time_range_hours * 3600 * 1000
    total_requests = 0
    for metric in CES_METRICS:
        resp = query_ces_metrics(ces_client, bucket_name, metric, from_ts, to_ts)
        if resp and resp.datapoints:
            total_requests += sum(dp.average or 0 for dp in resp.datapoints)

    # Entropy
    import math
    total = len(prefixes)
    entropy = 0.0
    for count in prefix_counts.values():
        p = count / total
        entropy -= p * math.log2(p) if p > 0 else 0

    detected = total_requests > 1000 and entropy < 3.0 and distinct < 8

    return {
        'detected': detected,
        'total_requests': round(total_requests, 2),
        'distinct_prefixes': distinct,
        'entropy_bits': round(entropy, 2),
        'top_prefixes': prefix_counts.most_common(5),
    }


def main():
    parser = argparse.ArgumentParser(
        description='Analyze OBS request QPS distribution using CES metrics.'
    )
    parser.add_argument('--bucket-name', required=True, help='Target OBS bucket name')
    parser.add_argument('--region', default='cn-north-4', help='Huawei Cloud region (default: cn-north-4)')
    parser.add_argument('--time-range', type=int, default=24,
                        help='CES metric query range in hours (default: 24)')
    parser.add_argument('--detect-hotspot', action='store_true',
                        help='Enable hot partition detection')
    args = parser.parse_args()

    print(f"{'=' * 60}")
    print(f"OBS QPS Distribution Analysis")
    print(f"{'=' * 60}")
    print(f"Bucket: {args.bucket_name}")
    print(f"Region: {args.region}")
    print(f"Time Range: {args.time_range} hours")
    print()

    ces_client = create_ces_client(args.region)

    print("Querying CES metrics...")
    results = analyze_qps(ces_client, args.bucket_name, args.time_range)

    print(f"{'─' * 60}")
    print("QPS DISTRIBUTION RESULTS")
    print(f"{'─' * 60}")
    for metric, data in results.items():
        print(f"\n  {metric}:")
        print(f"    Datapoints:  {data['count']}")
        print(f"    Average:     {data['avg']}")
        print(f"    Max:         {data['max']}")
        print(f"    Min:         {data['min']}")
        print(f"    Total:       {data['total']}")
    print()

    if args.detect_hotspot:
        print(f"{'─' * 60}")
        print("HOT PARTITION DETECTION")
        print(f"{'─' * 60}")
        obs_client = create_obs_client(args.region)
        hotspot = detect_hotspot(obs_client, ces_client, args.bucket_name, args.time_range)

        if hotspot['detected']:
            print("⚠️  HOT PARTITION DETECTED!")
            print(f"   Total requests: {hotspot['total_requests']}")
            print(f"   Distinct prefixes: {hotspot['distinct_prefixes']}")
            print(f"   Entropy: {hotspot['entropy_bits']} bits")
            print()
            print("   Top prefixes:")
            for prefix, count in hotspot['top_prefixes']:
                print(f"     {prefix:40s} {count:6d} objects")
            print()
            print("   Recommendation: Use random hash prefixes to distribute load.")
        else:
            print("No hot partition detected.")
            if 'reason' in hotspot:
                print(f"  Reason: {hotspot['reason']}")
            else:
                print(f"  Total requests: {hotspot['total_requests']}")
                print(f"  Distinct prefixes: {hotspot['distinct_prefixes']}")
                print(f"  Entropy: {hotspot['entropy_bits']} bits")
        print()


if __name__ == '__main__':
    main()