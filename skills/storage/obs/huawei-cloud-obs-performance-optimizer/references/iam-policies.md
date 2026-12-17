# IAM Policies — OBS Performance Optimizer

## Least-Privilege Policy

This skill requires read-only access to OBS buckets and CES metrics. The following
IAM policy grants the minimum permissions needed.

### OBS Permissions

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "obs:bucket:ListBucket",
        "obs:bucket:GetBucketMetadata",
        "obs:bucket:ListAllMyBuckets"
      ],
      "Resource": [
        "obs:*:*:bucket:{bucket_name}"
      ]
    }
  ]
}
```

### CES Permissions

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ces:metricData:list",
        "ces:metrics:list"
      ],
      "Resource": [
        "*"
      ]
    }
  ]
}
```

### Combined Policy (OBS + CES)

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "obs:bucket:ListBucket",
        "obs:bucket:GetBucketMetadata",
        "obs:bucket:ListAllMyBuckets",
        "ces:metricData:list",
        "ces:metrics:list"
      ],
      "Resource": [
        "obs:*:*:bucket:{bucket_name}",
        "*"
      ]
    }
  ]
}
```

## System Policy Alternatives

If custom policies are not preferred, the following system policies can be used
(less restrictive):

| System Policy | Scope | Notes |
|---------------|-------|-------|
| `OBS ReadOnlyAccess` | All OBS read operations | Broader than needed |
| `CES ReadOnlyAccess` | All CES read operations | Broader than needed |

## Notes

- Replace `{bucket_name}` with the actual bucket name to scope permissions.
- The `obs:bucket:ListBucket` permission is required for `listObjects` calls.
- The `ces:metricData:list` permission is required for `showMetricData` calls.
- No write permissions are needed since this skill is analysis-only.