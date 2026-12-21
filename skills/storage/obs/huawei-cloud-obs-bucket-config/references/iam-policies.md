# IAM Policies — OBS Bucket Config Skill

Least-privilege IAM policy for `huawei-cloud-obs-bucket-config`.

> **Note**: OBS (S3-compatible) IAM actions use the `obs:bucket:*` namespace. The policy below grants only the bucket-configuration actions this skill needs. Verify the exact action names against your environment's IAM documentation (`权限及授权项说明`) before applying.

## Policy for full configuration management (set + get + delete)

```json
{
  "Version": "1.1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "obs:bucket:GetBucketStorage",
        "obs:bucket:PutBucketStorage",
        "obs:bucket:GetBucketQuota",
        "obs:bucket:PutBucketQuota",
        "obs:bucket:GetBucketTagging",
        "obs:bucket:PutBucketTagging",
        "obs:bucket:DeleteBucketTagging",
        "obs:bucket:GetBucketLogging",
        "obs:bucket:PutBucketLogging",
        "obs:bucket:GetBucketEncryption",
        "obs:bucket:PutBucketEncryption",
        "obs:bucket:DeleteBucketEncryption",
        "obs:bucket:GetBucketCORS",
        "obs:bucket:PutBucketCORS",
        "obs:bucket:DeleteBucketCORS",
        "obs:bucket:GetBucketNotification",
        "obs:bucket:PutBucketNotification",
        "obs:bucket:GetBucketCustomDomainConfiguration",
        "obs:bucket:PutBucketCustomDomainConfiguration",
        "obs:bucket:DeleteBucketCustomDomainConfiguration",
        "obs:bucket:GetReplicationConfiguration",
        "obs:bucket:PutReplicationConfiguration",
        "obs:bucket:DeleteReplicationConfiguration",
        "obs:bucket:GetInventoryConfiguration",
        "obs:bucket:PutInventoryConfiguration",
        "obs:bucket:DeleteInventoryConfiguration",
        "obs:bucket:ListInventoryConfigurations",
        "obs:bucket:GetBucketAcl",
        "obs:bucket:GetBucketPolicy",
        "obs:bucket:GetBucketVersioning"
      ],
      "Resource": ["OBS:*:*:bucket:*"]
    }
  ]
}
```

## Read-only policy (queries only)

```json
{
  "Version": "1.1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "obs:bucket:GetBucketStorage",
        "obs:bucket:GetBucketQuota",
        "obs:bucket:GetBucketTagging",
        "obs:bucket:GetBucketLogging",
        "obs:bucket:GetBucketEncryption",
        "obs:bucket:GetBucketCORS",
        "obs:bucket:GetBucketNotification",
        "obs:bucket:GetBucketCustomDomainConfiguration",
        "obs:bucket:GetReplicationConfiguration",
        "obs:bucket:GetInventoryConfiguration",
        "obs:bucket:ListInventoryConfigurations",
        "obs:bucket:GetBucketAcl",
        "obs:bucket:GetBucketPolicy",
        "obs:bucket:GetBucketVersioning"
      ],
      "Resource": ["OBS:*:*:bucket:*"]
    }
  ]
}
```

## Notes

- `Version: "1.1"` is used because OBS actions belong to the legacy S3-compatible action namespace; do not use `"5.0"` identity-policy syntax for these resource-level actions without official confirmation.
- Scope `Resource` to specific bucket ARNs (e.g. `OBS:*:*:bucket:my-bucket`) for tighter least privilege in production.
- The skill never calls `obs:bucket:PutBucketAcl`, `obs:bucket:PutBucketPolicy`, `obs:bucket:PutBucketVersioning`, or any lifecycle action — those are deliberately excluded from the policy above.