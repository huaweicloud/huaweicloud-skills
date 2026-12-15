# IAM Permission Policy Reference

This document describes the Huawei Cloud IAM permission policies required to use the Flexus L instance LobeHub deployment skill.

## Permission Requirements

### 1. Flexus L Instance (HCSS) Permissions

```json
{
    "Version": "1.1",
    "Statement": [
        {
            "Action": [
                "hcss:instance:create",
                "hcss:instance:list",
                "hcss:instance:get",
                "hcss:instance:delete"
            ],
            "Effect": "Allow",
            "Resource": "*"
        }
    ]
}
```

### 2. COC (Cloud Operations Center) Permissions

Required for delivering and executing the LobeHub deployment script on the L instance:

```json
{
    "Version": "1.1",
    "Statement": [
        {
            "Action": [
                "coc:script:create",
                "coc:script:execute",
                "coc:script:query",
                "coc:script:delete"
            ],
            "Effect": "Allow",
            "Resource": "*"
        }
    ]
}
```

### 3. IAM Permissions (Project ID Acquisition)

```json
{
    "Version": "1.1",
    "Statement": [
        {
            "Action": [
                "iam:project:list",
                "iam:project:get"
            ],
            "Effect": "Allow",
            "Resource": "*"
        }
    ]
}
```

### 4. VPC Permissions (Security Group Rules — Optional)

Only needed if opening port 3210 via the `sg_rule.py` script:

```json
{
    "Version": "1.1",
    "Statement": [
        {
            "Action": [
                "vpc:securityGroups:get",
                "vpc:securityGroupRules:create"
            ],
            "Effect": "Allow",
            "Resource": "*"
        }
    ]
}
```

## Recommended Policy Combination

Combine the above permissions into a single complete custom policy:

```json
{
    "Version": "1.1",
    "Statement": [
        {
            "Action": [
                "hcss:instance:create",
                "hcss:instance:list",
                "hcss:instance:get",
                "hcss:instance:delete",
                "coc:script:create",
                "coc:script:execute",
                "coc:script:query",
                "coc:script:delete",
                "iam:project:list",
                "iam:project:get",
                "vpc:securityGroups:get",
                "vpc:securityGroupRules:create"
            ],
            "Effect": "Allow",
            "Resource": "*"
        }
    ]
}
```

## Permission Configuration Steps

1. Log in to the Huawei Cloud console.
2. Go to "IAM" -> "Users" -> Select the target user.
3. Click "Permissions" -> "Grant Permissions".
4. Select "Custom Policy" -> "Create Custom Policy".
5. Paste the policy content above and save.
6. Grant the policy to the target user.

## Notes

- It is recommended to follow the principle of least privilege and only grant necessary permissions.
- Regularly review and update permission policies.
- Ensure AK/SK are stored securely and avoid hardcoding when using them.
- For temporary credentials (security tokens), ensure the token has not expired before running the deployment.
- The COC service must be enabled in the target region for LobeHub script delivery to work.
