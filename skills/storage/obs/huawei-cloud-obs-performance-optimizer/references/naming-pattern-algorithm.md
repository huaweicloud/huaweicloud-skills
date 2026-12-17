# Naming Pattern Detection Algorithm

## Overview

OBS manages partitions by the UTF-8 encoding range of object keys. Sequential prefixes
(such as timestamps, alphabetical ordering, or numeric IDs) cause large numbers of objects
to concentrate in specific partitions, creating hot spots with limited request rates and
increased latency.

This document describes the algorithm used to detect sequential prefix patterns and
generate random prefix recommendations.

## Detection Algorithm

### Step 1: Sampling

Objects are sampled via paginated `listObjects` calls:

```
max_keys = 1000  # per page
pages = ceil(sample_size / max_keys)
```

For each page, the `key` field of each `Contents` object is collected.

### Step 2: Prefix Extraction

For each object key, extract the first path segment (the prefix before the first `/`):

```python
def extract_prefix(key):
    parts = key.split('/', 1)
    return parts[0] if len(parts) > 1 else key
```

If the key has no `/`, use the first N characters (default: 8) as the prefix.

### Step 3: Sequential Pattern Detection

Three types of sequential patterns are detected:

#### 3a: Timestamp Pattern

Detects prefixes that match date/time formats:

```python
import re

TIMESTAMP_PATTERNS = [
    r'\d{8}',       # YYYYMMDD
    r'\d{10}',      # YYYYMMDDHH
    r'\d{12}',      # YYYYMMDDHHmm
    r'\d{14}',      # YYYYMMDDHHmmss
    r'\d{4}-\d{2}-\d{2}',  # YYYY-MM-DD
]
```

If >50% of sampled prefixes match a timestamp pattern → **sequential prefix detected**.

#### 3b: Monotonic Sequence Pattern

Checks if prefixes are monotonically increasing or decreasing:

```python
def is_monotonic(prefixes):
    if len(prefixes) < 10:
        return False
    increasing = sum(1 for i in range(1, len(prefixes))
                     if prefixes[i] > prefixes[i-1])
    return increasing / len(prefixes) > 0.9
```

If >90% of consecutive prefix pairs are monotonically ordered → **sequential prefix detected**.

#### 3c: Low Entropy Pattern

Calculates Shannon entropy of the prefix distribution:

```python
import math
from collections import Counter

def shannon_entropy(prefixes):
    if not prefixes:
        return 0.0
    counts = Counter(prefixes)
    total = len(prefixes)
    entropy = 0.0
    for count in counts.values():
        p = count / total
        entropy -= p * math.log2(p)
    return entropy
```

If entropy < 3.0 bits (fewer than ~8 distinct prefixes for 5000 objects) → **sequential prefix detected**.

### Step 4: Risk Assessment

| Entropy (bits) | Distinct Prefixes | Risk Level | Recommendation |
|----------------|-------------------|------------|----------------|
| < 2.0 | < 4 | Critical | Immediate optimization required |
| 2.0 - 3.0 | 4 - 8 | High | Strongly recommend optimization |
| 3.0 - 5.0 | 8 - 32 | Medium | Consider optimization |
| > 5.0 | > 32 | Low | No optimization needed |

## Random Prefix Recommendation

### Algorithm

Generate a 3-digit hexadecimal hash prefix for each object key:

```python
import hashlib

def generate_hash_prefix(original_key):
    hash_hex = hashlib.md5(original_key.encode('utf-8')).hexdigest()
    return hash_hex[:3]  # 3-digit hex prefix (4096 possible values)
```

### Transformation

```
Original:  yourbucket/logs/20260101-01.log
Hash:      md5("logs/20260101-01.log") = "6ac3b2f1..."
New key:   yourbucket/6ac-logs/20260101-01.log
```

### Distribution

With 3-digit hex prefixes (4096 values), objects are evenly distributed across
OBS partitions, eliminating hot spots and enabling horizontal scaling.

## References

- [OBS Performance Optimization](https://support.huaweicloud.com/intl/zh-cn/bestpractice-obs/obs_05_1100.html)
- [OBS Naming Security](https://support.huaweicloud.com/intl/zh-cn/bestpractice-obs/obs_05_2321.html)