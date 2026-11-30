# IAM Authentication and Policies — Login Protection

## 1. Overview

This SKILL authenticates through Huawei Cloud IAM credentials and calls the IAM APIs
with the `hcloud` CLI. IAM is a **global** service, so the same login-protection data is
returned from every region, and the operation applies to exactly one IAM user.

This document covers authentication methods, the exact IAM actions the SKILL needs,
system versus least-privilege custom policies, region/project behavior, and
authorization errors. For environment setup and the prerequisite checklist see
[CLI Installation Guide](cli-installation-guide.md).

## 2. Authentication Methods

### 2.1 AK/SK (recommended)

Configure a permanent Access Key ID / Secret Access Key pair with the hcloud profile:

```bash
hcloud configure set \
  --cli-access-key=YOUR_AK \
  --cli-secret-key=YOUR_SK \
  --cli-region=cn-north-4
```

- The permissions in Section 3 are carried by the AK/SK identity.
- hcloud does **not** support passing an `X-Auth-Token` directly; do not try to
  construct or pass a token manually.

### 2.2 Temporary AK/SK

For a temporary AK/SK pair, pass the security token with every command:

```bash
hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 \
  --cli-security-token=<TOKEN> --cli-output=json
```

Temporary credentials expire. A 401 after the workflow has been running usually means
the token expired; re-obtain the credentials and restart Step 0. Do not retry blindly.

## 3. Required Permissions

The identity must be able to read users and login-protection records, update login
protection, and check MFA binding. The actions below are the IAM authorization actions
that correspond to the API calls used by this SKILL.

| Action | Access level | API used by this SKILL | Purpose |
|---|---|---|---|
| `iam:users:list` | List | `ListUsersV5` | List IAM users (`user_id`, `user_name`, `enabled`, `is_root_user`, `description`) |
| `iam:users:get` | Read | `ShowUser` (v3.0 OS-USER) | Read phone/email binding and `is_domain_owner` for the selected user |
| `iam:users:listLoginProtectSettings` | List | `ListUserLoginProtects` | List login-protection records |
| `iam:users:getLoginProtectSetting` | Read | `ShowUserLoginProtect` | Read one user's login-protection record |
| `iam:users:updateLoginProtectSetting` | Write | `UpdateLoginProtect` | Enable or disable login protection |
| `iam:users:listVirtualMFADevices` | List | `ListMfaDevicesV5` | Check whether a virtual MFA device is bound |
| `iam:users:getVirtualMFADevice` | Read | `ShowUserMfaDevice` | Cross-check the user's MFA device |

Only `iam:users:updateLoginProtectSetting` is a mutation. The SKILL never needs
user create/delete, password reset, or MFA/phone/email bind/unbind actions.

## 4. System Policy

The simplest way to grant the required permissions is to attach the predefined
**`Security Administrator`** policy (or an equivalent system policy) to the identity or
its user group. This policy is broader than the SKILL needs, but it is the documented
prerequisite in `SKILL.md` and the least error-prone option.

## 5. Least-Privilege Custom Policy

If the account requires least privilege, create a custom policy that grants only the
seven actions in Section 3. The policy syntax depends on the policy model in use; the
action list is the same for legacy policies and identity policies.

Legacy policy example:

```json
{
  "Version": "1.1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "iam:users:list",
        "iam:users:get",
        "iam:users:listLoginProtectSettings",
        "iam:users:getLoginProtectSetting",
        "iam:users:updateLoginProtectSetting",
        "iam:users:listVirtualMFADevices",
        "iam:users:getVirtualMFADevice"
      ]
    }
  ]
}
```

For identity policies (v5), use the same actions and add the resource scope required by
the policy model. Verify the resulting policy against the official
"Permissions Policies and Supported Actions" page for IAM before applying it.

## 6. Region and Project Behavior

- `--cli-region` is **required** by hcloud. Omitting it fails with `[USE_ERROR]`.
- IAM is **global**: `cn-north-4`, `cn-south-1`, and `cn-east-3` return identical
  login-protection data.
- Use `cn-north-4` by default and **do not ask the user to choose a region**. If the
  user explicitly provides another region, use it.
- `--project_id` is **not required** for the IAM operations used by this SKILL. Do not
  ask for it and do not add it to the commands.
- `--cli-endpoint` is optional. A bare host (`iam.myhuaweicloud.com`) works, while a
  `https://...` URL can cause a DNS error. The SKILL does not need to set it.

## 7. Authorization Errors

| Symptom | Meaning | Action |
|---|---|---|
| 401 / authentication error | AK/SK not configured, invalid, or expired | Reconfigure or re-obtain credentials; stop |
| 403 / not authorized on a read call | Missing `iam:users:list`, `iam:users:get`, or `iam:users:*LoginProtect*` read action | Grant the read actions; stop |
| 403 / not authorized on `UpdateLoginProtect` | Missing `iam:users:updateLoginProtectSetting` | Grant the write action or use a `Security Administrator` identity; stop |
| `IAM.0002` | User not found **or** no permission | Stop and report; do not guess which one applies |
| DNS error / `no such host` | Endpoint or network problem | Check network and endpoint; do not retry blindly |

The SKILL must stop before any change when the identity lacks write permission. Never
report an authorization failure as a successful change.

## 8. Security Notes

- Do not hardcode AK/SK in `SKILL.md`, references, scripts, or reports.
- Use the hcloud profile or environment variables; rotate AK/SK periodically.
- Never print or store AK/SK, security tokens, or passwords.
- Mask or omit account IDs, user IDs, phone numbers, and emails in user-facing output.
- Do not create/delete users or bind/unbind MFA, phone, or email as part of this SKILL.
