# IAM Policies (Least Privilege)

Policies below follow the IAM 5.0 identity-policy format (`"Version": "5.0"`).
Action names use the standard `service:resource_type:action` naming verified
against the Huawei Cloud permission documentation. Attach to the user/agency
that runs this skill.

## Read-only monitoring policy (F1, F2, F4, F5, F6, F8)

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ces:metrics:get",
        "ces:alarms:list",
        "cts:traces:list",
        "lts:groups:get",
        "lts:streams:get",
        "lts:logs:list",
        "obs:bucket:ListBucket",
        "obs:bucket:GetBucketLogging",
        "obs:object:GetObject"
      ],
      "Resource": "*"
    }
  ]
}
```

## Bucket-logging configuration (F3, add to the above)

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "obs:bucket:PutBucketLogging"
      ],
      "Resource": ["obs:*:*:bucket:{bucket-name}"]
    }
  ]
}
```

## LTS pipeline provisioning — LTS resources (F7, add as needed)

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "lts:groups:create",
        "lts:groups:delete",
        "lts:streams:create",
        "lts:streams:delete",
        "lts:structTemplate:create"
      ],
      "Resource": "*"
    }
  ]
}
```

## LTS pipeline provisioning — full-chain API automation (F7, `obs_lts_pipeline.py`)

Required **in addition to** the LTS block above, for the respective subcommands:

```json
{
  "Version": "5.0",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "iam:agencies:create",
        "iam:agencies:delete",
        "iam:agencies:list",
        "iam:roles:create",
        "iam:roles:list",
        "iam:permissions:grantToAgency",
        "iam:permissions:listForAgency",
        "iam:permissions:checkForAgency"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "fgs:functions:create",
        "fgs:functions:delete",
        "fgs:functions:list"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "eg:subscriptions:create",
        "eg:subscriptions:delete",
        "eg:subscriptions:list",
        "eg:channels:list"
      ],
      "Resource": "*"
    }
  ]
}
```

> **Action-name verification status (2026-12):** the `lts:*` and `obs:*` action
> names were verified against the official 《权限及授权项说明》. The
> `iam:agencies:*` / `iam:roles:*` / `iam:permissions:*` action names follow
> the IAM permission reference (iam_12_0003 family) but the exact
> `grantToAgency` / `listForAgency` / `checkForAgency` suffixes **need
> verification** against the IAM authorization schema before production use.
> The `fgs:functions:*` and `eg:subscriptions:*` / `eg:channels:*` action
> names follow the FunctionGraph / EventGrid permission reference naming
> convention but **need verification** as well. Verify via:
> `hcloud IAM GetAuthorizationSchemaV5 --cli-region={region} --service_code={obs|iam|fgs|eg}`
> or the official 《权限及授权项说明》 for each service. Never invent action
> names in production policies.

## Agencies required by the OBS logging / LTS pipeline

| Agency | Granted permissions | Used by |
|--------|--------------------|---------|
| OBS log delivery agency | `obs:object:PutObject` on the target (log) bucket | OBS service delivering access logs (F3, per obs_03_0329) |
| `OBS_LTS_2_FG_Agency` | `lts:logs:upload`, `obs:object:GetObject` (+ KMS/VPC perms if applicable) | FunctionGraph function `OBS_LOG_2_LTS` (F7, per obs_05_2400) |
| `EG_TARGET_AGENCY` | FunctionGraph invoke permission for the EG target | EventGrid subscription (F7) |

> Since the F7 full-chain automation (`scripts/obs_lts_pipeline.py
> create-agency`), these agencies are created via the IAM API
> (`POST /v3.0/OS-AGENCY/agencies` + custom policy
> `POST /v3.0/OS-ROLE/roles` + `AttachAgencyPolicy`-equivalent grant) instead
> of the console. The custom policies attached to them are defined inline in
> the script (`OBS_LTS_2_FG_Policy`, `EG_TARGET_AGENCY_Policy`).

> **Verification rule**: before relying on any Action name in a production
> policy, verify it via the IAM authorization schema
> (`hcloud IAM GetAuthorizationSchemaV5 --cli-region={region} --service_code=obs`)
> or the official 《权限及授权项说明》. Never invent action names.

> **Version note**: use `"Version": "5.0"` for IAM 5.0 identity policies
> (modern standard). `"1.1"` is only for legacy IAM v3 template compatibility.
