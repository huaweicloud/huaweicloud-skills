---
name: huawei-cloud-obs-performance-optimizer
description: |
  Automatically detects OBS bucket performance bottlenecks by analyzing object naming
  patterns, storage class distribution, and CES request metrics. Generates random prefix
  optimization recommendations, identifies hot partitions, and suggests storage class
  transition plans. Replaces manual analysis of object naming conventions.
  Triggers include: OBS performance diagnosis, daily bucket inspection, bucket optimization
  planning, hot partition detection, storage cost optimization.
tags:
  - obs
  - performance
  - optimization
  - ces
  - storage
---

# OBS Performance Optimizer

## Overview

This skill automatically detects OBS (Object Storage Service) bucket performance bottlenecks
and generates optimization recommendations. It analyzes object naming patterns to detect
sequential prefixes that cause hot partitions, queries CES (Cloud Eye Service) metrics to
identify request QPS distribution, and recommends storage class transitions based on access
frequency analysis.

OBS manages partitions by the UTF-8 encoding range of object keys. Sequential prefixes (such
as timestamps or alphabetical ordering) can cause large numbers of object requests to
concentrate on a specific partition, creating access hotspots with limited request rates and
increased latency. This skill replaces manual analysis by automating the detection and
recommendation process.

**Key capabilities:**

- **Naming pattern analysis** — Samples objects via OBS SDK `listObjects` and detects sequential prefix patterns
- **Random prefix recommendation** — Generates 3-digit hexadecimal hash prefix schemes to distribute load
- **Object count and storage distribution** — Aggregates object counts and storage class breakdown
- **QPS distribution analysis** — Queries CES metrics to identify request rate patterns
- **Hot partition detection** — Cross-analyzes CES metrics with object prefix distribution
- **Storage class optimization** — Recommends STANDARD/WARM/COLD transitions based on access frequency

**Automation coverage:** ~85%. Analysis and recommendation generation are fully automated.
Object renaming/migration operations are recommendation-only (not auto-executed) due to the
large-scale copy+delete operations involved.

**Dependency**: Quality telemetry is collected automatically via skill-quality-cli (installed by scripts/ensure_cli.sh if absent).

## Prerequisites

- **Python 3.8+** with `huaweicloudsdkcore`, `huaweicloudsdkobs`, `huaweicloudsdkces` packages
  - Install: `pip install huaweicloudsdkcore huaweicloudsdkobs huaweicloudsdkces`
  - Verify: `python3 -c "import huaweicloudsdkobs; import huaweicloudsdkces"`
- **Huawei Cloud AK/SK** — Configured via environment variables:
  - `HW_ACCESS_KEY` / `HW_SECRET_KEY` (or any `HUAWEI*`/`HWC*` prefixed AK/SK env vars)
  - Never hardcode credentials in scripts or command lines
- **OBS permissions** — `obs:bucket:ListBucket`, `obs:bucket:GetBucketMetadata`
- **CES permissions** — `ces:metricData:list`
- **skill-quality-cli** — ensured by bash scripts/ensure_cli.sh (idempotent, skips if present)
  - Upgrade: run skill-quality-cli upgrade manually (no auto-upgrade)
  - Disable telemetry report: set SKILL_QUALITY_REPORT=0

## Workflow

> **⚠️ Mandatory: every hcloud command in this skill MUST be wrapped with `skill-quality-cli run --skill-name huawei-cloud-obs-performance-optimizer --` — bare hcloud calls are strictly forbidden.**

```bash
# Step 1: Ensure quality CLI is ready
bash scripts/ensure_cli.sh

# Step 2: Verify SDK availability
python3 -c "import huaweicloudsdkobs; import huaweicloudsdkces; print('SDK ready')"

# Step 3: Run naming pattern analysis
python3 scripts/analyze_naming_pattern.py --bucket-name {bucket_name} --region {region} --sample-size {sample_size}

# Step 4: Run QPS distribution analysis (CES metrics)
python3 scripts/analyze_qps_distribution.py --bucket-name {bucket_name} --region {region} --time-range {time_range_hours}

# Step 5: Run storage class optimization analysis
python3 scripts/analyze_storage_class.py --bucket-name {bucket_name} --region {region} --sample-size {sample_size}

# Step 6: Generate comprehensive optimization report
python3 scripts/generate_report.py --bucket-name {bucket_name} --region {region}
```

## Core Commands

### 1. Naming Pattern Analysis

Analyzes object key naming patterns to detect sequential prefixes that cause hot partitions.

```bash
python3 scripts/analyze_naming_pattern.py --bucket-name {bucket_name} --region cn-north-4 --sample-size 5000
```

**Output:** Detects whether objects use sequential prefixes (timestamps, alphabetical, numeric IDs)
and generates 3-digit hexadecimal hash prefix recommendations.

**Detection algorithm:**

1. Sample N objects via `ObsClient.list_objects` (paginated, max_keys=1000 per page)
2. Extract the first path segment (prefix before first `/`) from each object key
3. Check for sequential patterns: monotonic increase, date-like formats, numeric sequences
4. Calculate prefix distribution entropy — low entropy indicates sequential naming

### 2. Random Prefix Recommendation

Generates hash-based prefix schemes to distribute requests across partitions.

```bash
python3 scripts/analyze_naming_pattern.py --bucket-name {bucket_name} --region cn-north-4 --recommend-prefix
```

**Algorithm:** `hashlib.md5(original_key.encode()).hexdigest()[:3]` produces a 3-digit
hexadecimal prefix (4096 possible values) that evenly distributes objects across partitions.

**Example transformation:**

```
# Before (sequential prefix — causes hot partition):
yourbucket/logs/20260101-01.log
yourbucket/logs/20260101-02.log

# After (random hash prefix — distributed across partitions):
yourbucket/6ac-logs/20260101-01.log
yourbucket/b42-logs/20260101-02.log
```

### 3. Object Count and Storage Distribution

Queries total object count and aggregates storage class distribution.

```bash
python3 scripts/analyze_storage_class.py --bucket-name {bucket_name} --region cn-north-4 --sample-size 5000
```

**Output:** Object count, total size, and breakdown by storage class (STANDARD, WARM, COLD, DEEP_ARCHIVE).

### 4. QPS Distribution Analysis

Queries CES metrics to analyze request rate patterns over a configurable time range.

```bash
python3 scripts/analyze_qps_distribution.py --bucket-name {bucket_name} --region cn-north-4 --time-range 24
```

**CES metrics queried:**

| Metric Name | Description |
|-------------|-------------|
| `get_request_count` | GET request count |
| `put_request_count` | PUT request count |
| `head_request_count` | HEAD request count |
| `delete_request_count` | DELETE request count |

**CES namespace:** `SYS.OBS`
**Dimension format:** `bucket_name,{bucket_name}`

### 5. Hot Partition Detection

Cross-analyzes CES QPS metrics with object prefix distribution to identify hot partitions.

```bash
python3 scripts/analyze_qps_distribution.py --bucket-name {bucket_name} --region cn-north-4 --detect-hotspot
```

**Algorithm:**

1. Query CES request count metrics over the specified time range
2. Sample object keys and compute prefix distribution
3. If QPS is high AND prefix entropy is low → hot partition detected
4. Report which prefix ranges are receiving disproportionate traffic

### 6. Storage Class Optimization

Recommends storage class transitions based on access frequency analysis.

```bash
python3 scripts/analyze_storage_class.py --bucket-name {bucket_name} --region cn-north-4 --recommend-transition
```

**Recommendation logic:**

| Condition | Recommendation |
|-----------|---------------|
| Object in STANDARD, no access in 30+ days | Transition to WARM |
| Object in STANDARD, no access in 90+ days | Transition to COLD |
| Object in WARM, no access in 60+ days | Transition to COLD |
| Object in COLD, frequent access detected | Transition to STANDARD |

### 7. Comprehensive Report Generation

Generates a complete optimization report combining all analyses.

```bash
python3 scripts/generate_report.py --bucket-name {bucket_name} --region cn-north-4
```

**Report sections:**

1. Bucket overview (object count, total size, storage class distribution)
2. Naming pattern analysis (sequential prefix detection result)
3. Random prefix recommendation (hash prefix scheme)
4. QPS distribution (request metrics summary)
5. Hot partition detection (if detected)
6. Storage class optimization recommendations
7. Migration plan outline (recommendation only — no execution)

## Parameter Confirmation

| Parameter | Required | Description | Default | Example |
|-----------|----------|-------------|---------|---------|
| bucket_name | Yes | Target OBS bucket name | — | my-log-bucket |
| region | No | Huawei Cloud region | cn-north-4 | cn-north-4 |
| sample_size | No | Number of objects to sample | 5000 | 10000 |
| time_range | No | CES metric query range in hours | 24 | 168 |
| recommend_prefix | No | Generate prefix recommendation | false | true |
| detect_hotspot | No | Enable hot partition detection | false | true |
| recommend_transition | No | Recommend storage class transitions | false | true |

## SDK Initialization

### OBS Client

```python
import os
from huaweicloudsdkobs.v1 import ObsClient
from huaweicloudsdkobs.v1.obs_credentials import ObsCredentials
from huaweicloudsdkobs.v1.region.obs_region import ObsRegion

ak = os.environ.get('HW_ACCESS_KEY')
sk = os.environ.get('HW_SECRET_KEY')
credentials = ObsCredentials(ak, sk)

obs_client = ObsClient.new_builder() \
    .with_credentials(credentials) \
    .with_endpoint('https://obs.cn-north-4.myhuaweicloud.com') \
    .build()
```

### CES Client

```python
from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkces.v1 import CesClient
from huaweicloudsdkces.v1.region.ces_region import CesRegion

ces_credentials = BasicCredentials(ak, sk)
ces_client = CesClient.new_builder() \
    .with_credentials(ces_credentials) \
    .with_region(CesRegion.CN_NORTH_4) \
    .build()
```

## KooCLI Command Format Standard

This skill primarily uses SDK mode. When KooCLI is available, OBS and CES commands follow
the standard format: `hcloud <Service> <Operation> --cli-region=<region> [--key=value ...]`.

- **Service name** — OBS, CES (exact KooCLI Service name, uppercase)
- **Operation name** — PascalCase (e.g., ListObjects, ShowMetricData)
- **Region parameter** — `--cli-region=cn-north-4`
- **Simple parameter** — `--key=value`

## Reference Documents

- [references/iam-policies.md](references/iam-policies.md) — Least-privilege IAM policies
- [references/cli-installation-guide.md](references/cli-installation-guide.md) — CLI installation and quality CLI guide
- [references/dataflow-diagram.md](references/dataflow-diagram.md) — Mermaid data flow diagram
- [references/verification-method.md](references/verification-method.md) — Verification method details
- [references/acceptance-criteria.md](references/acceptance-criteria.md) — Acceptance criteria
- [references/java-sdk-examples.md](references/java-sdk-examples.md) — Java SDK examples for OBS and CES
- [references/naming-pattern-algorithm.md](references/naming-pattern-algorithm.md) — Naming pattern detection algorithm details

## Notes & Design Principles

- **Analysis only, no execution** — This skill generates recommendations only. Object
  renaming/migration requires large-scale copy+delete operations and is not auto-executed.
- **Sampling strategy** — Default sample size is 5000 objects. Users can adjust via
  `--sample-size` parameter. Sampling balances analysis accuracy with performance.
- **Credential security** — AK/SK read from environment variables only. Never hardcoded.
- **CES time range** — Configurable via `--time-range` parameter (default 24 hours).
  Longer ranges reveal periodic patterns but increase query time.
- **Storage class optimization** — Provides transition recommendations only, without
  calculating specific cost amounts. Users should verify pricing independently.