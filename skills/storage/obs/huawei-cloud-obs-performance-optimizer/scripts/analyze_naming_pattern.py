#!/usr/bin/env python3
"""Analyze OBS object naming patterns to detect sequential prefixes.

Usage:
    python3 analyze_naming_pattern.py --bucket-name <bucket> [--region cn-north-4]
        [--sample-size 5000] [--recommend-prefix]
"""

import argparse
import hashlib
import math
import os
import re
import sys
from collections import Counter

from huaweicloudsdkobs.v1.obs_credentials import ObsCredentials
from huaweicloudsdkobs.v1 import ObsClient, ListObjectsRequest


TIMESTAMP_PATTERNS = [
    re.compile(r'^\d{8}$'),        # YYYYMMDD
    re.compile(r'^\d{10}$'),       # YYYYMMDDHH
    re.compile(r'^\d{12}$'),       # YYYYMMDDHHmm
    re.compile(r'^\d{14}$'),       # YYYYMMDDHHmmss
    re.compile(r'^\d{4}-\d{2}-\d{2}$'),  # YYYY-MM-DD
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
        print("Set HW_ACCESS_KEY and HW_SECRET_KEY, or HUAWEICLOUD_SDK_AK and HUAWEICLOUD_SDK_SK.",
              file=sys.stderr)
        sys.exit(1)
    return ak, sk


def create_obs_client(region):
    """Create OBS client."""
    ak, sk = get_credentials()
    credentials = ObsCredentials(ak, sk)
    # Support custom endpoint via env var (e.g. internal HCSO endpoints)
    endpoint = os.environ.get('OBS_ENDPOINT') or f'https://obs.{region}.myhuaweicloud.com'
    client = ObsClient.new_builder() \
        .with_credentials(credentials) \
        .with_endpoint(endpoint) \
        .build()
    return client


def sample_object_keys(client, bucket_name, sample_size):
    """Sample object keys from a bucket via paginated listObjects.

    Cursor advancement is verified each page: if the server reports
    is_truncated but provides no usable next_marker, fall back to the
    last key of the current page. The loop also terminates when the
    cursor does not advance or a page contains only already-seen keys,
    preventing infinite re-appending of the first page.
    """
    keys = []
    seen = set()
    marker = None
    while len(keys) < sample_size:
        request = ListObjectsRequest(
            bucket_name=bucket_name,
            max_keys=min(1000, sample_size - len(keys)),
            marker=marker
        )
        response = client.list_objects(request)
        if not response or not response.contents:
            break
        new_keys = 0
        for obj in response.contents:
            if obj.key not in seen:
                seen.add(obj.key)
                keys.append(obj.key)
                new_keys += 1
                if len(keys) >= sample_size:
                    break
        if not response.is_truncated:
            break
        # Advance cursor: prefer server-provided marker, fall back to
        # the last key returned in this page.
        next_marker = getattr(response, 'next_marker', None) or (
            response.contents[-1].key if response.contents else None)
        if not next_marker or next_marker == marker or new_keys == 0:
            # Cursor not advancing or page fully deduplicated: stop to
            # avoid re-appending the same page indefinitely.
            break
        marker = next_marker
    return keys


def extract_prefix(key):
    """Extract the first path segment from an object key."""
    parts = key.split('/', 1)
    return parts[0] if len(parts) > 1 else key[:8]


def is_timestamp(prefix):
    """Check if a prefix matches a timestamp pattern."""
    return any(p.match(prefix) for p in TIMESTAMP_PATTERNS)


def is_monotonic(prefixes):
    """Check if prefixes are monotonically increasing."""
    if len(prefixes) < 10:
        return False
    increasing = sum(1 for i in range(1, len(prefixes)) if prefixes[i] > prefixes[i - 1])
    return increasing / len(prefixes) > 0.9


def shannon_entropy(items):
    """Calculate Shannon entropy of a list of items."""
    if not items:
        return 0.0
    counts = Counter(items)
    total = len(items)
    entropy = 0.0
    for count in counts.values():
        p = count / total
        entropy -= p * math.log2(p)
    return entropy


def analyze_naming_pattern(keys):
    """Analyze naming patterns in object keys."""
    prefixes = [extract_prefix(k) for k in keys]
    distinct_prefixes = len(set(prefixes))
    entropy = shannon_entropy(prefixes)

    # Timestamp detection
    timestamp_count = sum(1 for p in prefixes if is_timestamp(p))
    timestamp_ratio = timestamp_count / len(prefixes) if prefixes else 0

    # Monotonic detection
    monotonic = is_monotonic(prefixes)

    # Risk assessment
    if entropy < 2.0:
        risk_level = "Critical"
    elif entropy < 3.0:
        risk_level = "High"
    elif entropy < 5.0:
        risk_level = "Medium"
    else:
        risk_level = "Low"

    sequential_detected = timestamp_ratio > 0.5 or monotonic or entropy < 3.0

    return {
        'total_sampled': len(keys),
        'distinct_prefixes': distinct_prefixes,
        'entropy_bits': round(entropy, 2),
        'timestamp_ratio': round(timestamp_ratio, 2),
        'is_monotonic': monotonic,
        'sequential_detected': sequential_detected,
        'risk_level': risk_level,
        'top_prefixes': Counter(prefixes).most_common(10),
    }


def generate_hash_prefix(original_key):
    """Generate a 3-digit hex hash prefix."""
    hash_hex = hashlib.md5(original_key.encode('utf-8')).hexdigest()
    return hash_hex[:3]


def recommend_prefix(keys):
    """Generate random prefix recommendations for sampled keys."""
    recommendations = []
    for key in keys[:20]:  # Show first 20 as examples
        prefix = generate_hash_prefix(key)
        parts = key.split('/', 1)
        if len(parts) > 1:
            new_key = f"{prefix}-{parts[0]}/{parts[1]}"
        else:
            new_key = f"{prefix}-{key}"
        recommendations.append({
            'original_key': key,
            'hash_prefix': prefix,
            'recommended_key': new_key,
        })
    return recommendations


def main():
    parser = argparse.ArgumentParser(
        description='Analyze OBS object naming patterns for sequential prefix detection.'
    )
    parser.add_argument('--bucket-name', required=True, help='Target OBS bucket name')
    parser.add_argument('--region', default='cn-north-4', help='Huawei Cloud region (default: cn-north-4)')
    parser.add_argument('--sample-size', type=int, default=5000,
                        help='Number of objects to sample (default: 5000)')
    parser.add_argument('--recommend-prefix', action='store_true',
                        help='Generate random prefix recommendations')
    args = parser.parse_args()

    print(f"{'=' * 60}")
    print(f"OBS Naming Pattern Analysis")
    print(f"{'=' * 60}")
    print(f"Bucket: {args.bucket_name}")
    print(f"Region: {args.region}")
    print(f"Sample Size: {args.sample_size}")
    print()

    client = create_obs_client(args.region)
    print("Sampling objects...")
    keys = sample_object_keys(client, args.bucket_name, args.sample_size)

    if not keys:
        print("WARNING: No objects found in bucket.")
        return

    print(f"Sampled {len(keys)} objects.")
    print()

    result = analyze_naming_pattern(keys)

    print(f"{'─' * 60}")
    print("ANALYSIS RESULTS")
    print(f"{'─' * 60}")
    print(f"Total objects sampled:  {result['total_sampled']}")
    print(f"Distinct prefixes:      {result['distinct_prefixes']}")
    print(f"Shannon entropy:        {result['entropy_bits']} bits")
    print(f"Timestamp prefix ratio: {result['timestamp_ratio']}")
    print(f"Monotonic ordering:     {'Yes' if result['is_monotonic'] else 'No'}")
    print()
    print(f"Sequential prefix detected: {'YES ⚠️' if result['sequential_detected'] else 'No'}")
    print(f"Risk level: {result['risk_level']}")
    print()

    print("Top 10 prefixes:")
    for prefix, count in result['top_prefixes']:
        print(f"  {prefix:40s} {count:6d} objects")
    print()

    if result['sequential_detected']:
        print("⚠️  WARNING: Sequential prefix pattern detected!")
        print("   This can cause hot partitions and performance degradation.")
        print("   Recommendation: Use random hash prefixes to distribute load.")
        print()

    if args.recommend_prefix or result['sequential_detected']:
        print(f"{'─' * 60}")
        print("RANDOM PREFIX RECOMMENDATIONS")
        print(f"{'─' * 60}")
        recs = recommend_prefix(keys)
        for rec in recs:
            print(f"  Original:  {rec['original_key']}")
            print(f"  Prefix:    {rec['hash_prefix']}")
            print(f"  New key:   {rec['recommended_key']}")
            print()
        print("Algorithm: hashlib.md5(original_key).hexdigest()[:3]")
        print("This produces 3-digit hex prefixes (4096 possible values)")
        print("for even distribution across OBS partitions.")
        print()
        print("NOTE: Object renaming/migration is NOT auto-executed.")
        print("      This is a recommendation only. Manual execution required.")


if __name__ == '__main__':
    main()