#!/usr/bin/env python3
"""Analyze OBS bucket object count, storage distribution, and recommend storage class transitions.

Usage:
    python3 analyze_storage_class.py --bucket-name <bucket> [--region cn-north-4]
        [--sample-size 5000] [--recommend-transition]
"""

import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timezone

from huaweicloudsdkobs.v1.obs_credentials import ObsCredentials
from huaweicloudsdkobs.v1 import ObsClient, ListObjectsRequest


STORAGE_CLASS_NAMES = {
    'STANDARD': 'Standard',
    'WARM': 'Warm (Infrequent Access)',
    'COLD': 'Cold (Archive)',
    'DEEP_ARCHIVE': 'Deep Archive',
}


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


def sample_objects(client, bucket_name, sample_size):
    """Sample objects with metadata from a bucket.

    Cursor advancement is verified each page: if the server reports
    is_truncated but provides no usable next_marker, fall back to the
    last key of the current page. The loop also terminates when the
    cursor does not advance or a page contains only already-seen keys,
    preventing infinite re-appending of the first page.
    """
    objects = []
    seen = set()
    marker = None
    while len(objects) < sample_size:
        request = ListObjectsRequest(
            bucket_name=bucket_name,
            max_keys=min(1000, sample_size - len(objects)),
            marker=marker
        )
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
        # Advance cursor: prefer server-provided marker, fall back to
        # the last key returned in this page.
        next_marker = getattr(response, 'next_marker', None) or (
            response.contents[-1].key if response.contents else None)
        if not next_marker or next_marker == marker or new_keys == 0:
            # Cursor not advancing or page fully deduplicated: stop to
            # avoid re-appending the same page indefinitely.
            break
        marker = next_marker
    return objects


def analyze_storage_distribution(objects):
    """Analyze storage class distribution."""
    class_counts = Counter()
    class_sizes = Counter()
    for obj in objects:
        sc = obj['storage_class']
        class_counts[sc] += 1
        class_sizes[sc] += obj['size']

    total_size = sum(obj['size'] for obj in objects)
    return {
        'total_objects': len(objects),
        'total_size_bytes': total_size,
        'total_size_mb': round(total_size / (1024 * 1024), 2),
        'class_distribution': {
            sc: {
                'count': class_counts[sc],
                'size_bytes': class_sizes[sc],
                'size_mb': round(class_sizes[sc] / (1024 * 1024), 2),
                'percentage': round(class_counts[sc] / len(objects) * 100, 1) if objects else 0,
            }
            for sc in class_counts
        }
    }


def parse_last_modified(last_modified_str):
    """Parse OBS last_modified timestamp string."""
    if not last_modified_str:
        return None
    try:
        # OBS returns format like "2026-01-15T08:30:00.000Z"
        dt = datetime.fromisoformat(last_modified_str.replace('Z', '+00:00'))
        return dt
    except (ValueError, AttributeError):
        return None


def recommend_transitions(objects):
    """Recommend storage class transitions based on last_modified time."""
    now = datetime.now(timezone.utc)
    recommendations = []

    for obj in objects:
        last_mod = parse_last_modified(obj['last_modified'])
        if not last_mod:
            continue

        days_since_modified = (now - last_mod).days
        sc = obj['storage_class']
        recommendation = None

        if sc == 'STANDARD':
            if days_since_modified >= 90:
                recommendation = 'COLD'
                reason = f'No modification in {days_since_modified} days (>= 90 days)'
            elif days_since_modified >= 30:
                recommendation = 'WARM'
                reason = f'No modification in {days_since_modified} days (>= 30 days)'
        elif sc == 'WARM':
            if days_since_modified >= 60:
                recommendation = 'COLD'
                reason = f'No modification in {days_since_modified} days (>= 60 days)'
        elif sc == 'COLD':
            # Cold objects rarely need transition back; only if very recently created
            pass

        if recommendation:
            recommendations.append({
                'key': obj['key'],
                'current_class': sc,
                'recommended_class': recommendation,
                'days_since_modified': days_since_modified,
                'reason': reason,
            })

    return recommendations


def main():
    parser = argparse.ArgumentParser(
        description='Analyze OBS bucket storage distribution and recommend class transitions.'
    )
    parser.add_argument('--bucket-name', required=True, help='Target OBS bucket name')
    parser.add_argument('--region', default='cn-north-4', help='Huawei Cloud region (default: cn-north-4)')
    parser.add_argument('--sample-size', type=int, default=5000,
                        help='Number of objects to sample (default: 5000)')
    parser.add_argument('--recommend-transition', action='store_true',
                        help='Recommend storage class transitions')
    args = parser.parse_args()

    print(f"{'=' * 60}")
    print(f"OBS Storage Class Analysis")
    print(f"{'=' * 60}")
    print(f"Bucket: {args.bucket_name}")
    print(f"Region: {args.region}")
    print(f"Sample Size: {args.sample_size}")
    print()

    client = create_obs_client(args.region)
    print("Sampling objects...")
    objects = sample_objects(client, args.bucket_name, args.sample_size)

    if not objects:
        print("WARNING: No objects found in bucket.")
        return

    print(f"Sampled {len(objects)} objects.")
    print()

    dist = analyze_storage_distribution(objects)

    print(f"{'─' * 60}")
    print("STORAGE DISTRIBUTION RESULTS")
    print(f"{'─' * 60}")
    print(f"Total objects sampled: {dist['total_objects']}")
    print(f"Total size:            {dist['total_size_mb']} MB ({dist['total_size_bytes']} bytes)")
    print()
    print("Storage class breakdown:")
    for sc, info in dist['class_distribution'].items():
        display_name = STORAGE_CLASS_NAMES.get(sc, sc)
        print(f"  {display_name:30s}  {info['count']:6d} objects  "
              f"({info['percentage']}%)  {info['size_mb']} MB")
    print()

    if args.recommend_transition:
        print(f"{'─' * 60}")
        print("STORAGE CLASS TRANSITION RECOMMENDATIONS")
        print(f"{'─' * 60}")
        recs = recommend_transitions(objects)
        if recs:
            print(f"Found {len(recs)} objects with transition recommendations:")
            print()
            # Group by transition type
            transitions = Counter()
            for rec in recs:
                transition = f"{rec['current_class']} → {rec['recommended_class']}"
                transitions[transition] += 1

            print("Summary:")
            for transition, count in transitions.most_common():
                print(f"  {transition:30s}  {count:6d} objects")
            print()

            print("Sample recommendations (first 20):")
            for rec in recs[:20]:
                print(f"  Key: {rec['key']}")
                print(f"    {rec['current_class']} → {rec['recommended_class']}")
                print(f"    Reason: {rec['reason']}")
                print()
        else:
            print("No transition recommendations. All objects are in optimal storage classes.")
        print()
        print("NOTE: These are recommendations only. Actual transitions require manual execution.")
        print("      Consider minimum storage duration requirements before transitioning.")


if __name__ == '__main__':
    main()