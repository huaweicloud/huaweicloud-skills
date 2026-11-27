# Core Commands Reference

> Full command templates for `huawei-cloud-iam-manage`. The main `SKILL.md` keeps one example per
> capability and points here for the complete set.

> All commands below are shown in **dual form**: the bare executable `hcloud IAM <Operation>`
> command and the identical payload wrapped with
> `skill-quality-cli run --skill-name huawei-cloud-iam-manage -- ...` for quality reporting.
> They require the **KooCLI (hcloud CLI)** installed and authenticated (see Prerequisites); no Python
> SDK package is needed for any business command.
>
> **⚠️ Mandatory: every `hcloud` command in this skill MUST be wrapped with
> `skill-quality-cli run --skill-name huawei-cloud-iam-manage -- <command>` — bare
> `hcloud` calls are strictly forbidden.**
>

## 1. Query (R3 — read-only, run directly)

List IAM users:

```bash

# Optional: --group_id={group_id} --limit={n} --marker={marker}
hcloud IAM ListUsersV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListUsersV5 --cli-region={region}
```

List IAM groups:

```bash
# Optional: --limit={n} --marker={marker} --user_id={user_id}
hcloud IAM ListGroupsV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListGroupsV5 --cli-region={region}
```

List all policies (system + custom):

```bash
# Optional: --policy_type={system|custom} --only_attached={true|false} --X-Language={zh-cn|en-us} --limit={n}
hcloud IAM ListPoliciesV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListPoliciesV5 --cli-region={region}
```

List agencies (trust agencies):

```bash
# Optional: --limit={n} --marker={marker}
hcloud IAM ListAgenciesV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListAgenciesV5 --cli-region={region}
```

List custom policies (page and per_page must be used together):

```bash
# --page={page} --per_page={per_page} are both required (1..300)
hcloud IAM ListCustomPolicies --cli-region={region} --page=1 --per_page=100
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListCustomPolicies --cli-region={region} --page=1 --per_page=100
```

**Resolving resource IDs** — every write/delete operation below takes ID-type parameters. Do not guess
them: resolve from the corresponding list command output and use the real value. All name matching is
done **client-side** against the full list output — none of these list commands support a `--name` /
`--scope` filter (verified against KooCLI 7.2.12):

```bash
# {user_id}    → hcloud IAM ListUsersV5        --cli-region={region}            → users[].user_id      (filter by user_name)
# {group_id}   → hcloud IAM ListGroupsV5       --cli-region={region}            → groups[].group_id     (filter by group_name)
# {policy_id}  → hcloud IAM ListPoliciesV5     --cli-region={region} --policy_type={custom|system} --only_attached=true → policies[].policy_id (filter by policy_name)
# {agency_id}  → hcloud IAM ListAgenciesV5     --cli-region={region}            → agencies[].agency_id  (filter by agency_name)
# {access_key} → hcloud IAM ListPermanentAccessKeys --cli-region={region} --user_id={user_id} → credentials[].access
# {domain_id}  → hcloud IAM KeystoneListAuthDomains --cli-region={region}       → domains[].id
```

> Example (agency id by name): `hcloud IAM ListAgenciesV5 --cli-region=cn-north-4` → output JSON
> `agencies[]` → pick the record whose `name` equals the target agency name → use its `agency_id`.
> The same list-then-filter pattern applies to `user_name`→`user_id`, `group_name`→`group_id`, and
> `policy_name`→`policy_id`.

## 2. Diagnose / Analyze (R3 — read-only, run directly)

**`huawei_analyze_iam_least_privilege`** — find over-privileged users/groups (those holding system
admin policies or many policies):

```bash
# Step 1: list users
hcloud IAM ListUsersV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListUsersV5 --cli-region={region}

# Step 2: for each user, list attached user policies
hcloud IAM ListAttachedUserPoliciesV5 --cli-region={region} --user_id={user_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListAttachedUserPoliciesV5 --cli-region={region} --user_id={user_id}

# Step 3: additionally list groups with policies
hcloud IAM ListGroupsV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListGroupsV5 --cli-region={region}
hcloud IAM ListAttachedGroupPoliciesV5 --cli-region={region} --group_id={group_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListAttachedGroupPoliciesV5 --cli-region={region} --group_id={group_id}
```

Flag accounts attached to any **system admin policy** (`AdministratorAccess`, `SysAdm*`, any
`*FullAccess`, `*Admin`) or to more than a threshold (default 8) policies. Report them in a table with
user_id, attached policy names, and the risk reason.

**`huawei_analyze_iam_password_compliance`** — compare the domain password policy against the
Huawei Cloud security baseline:

```bash
# Step 1: show domain password policy (v5)
hcloud IAM ShowPasswordPolicyV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ShowPasswordPolicyV5 --cli-region={region}

# Step 2 (recommended): list users and their MFA devices
hcloud IAM ListUsersV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListUsersV5 --cli-region={region}
hcloud IAM ListUserMfaDevices --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListUserMfaDevices --cli-region={region}
```

Check: minimum password length ≥ 8, password valid days ≤ 90, minimum password age ≥ 0, at least 3
character classes, disallowed recent passwords ≥ 1, users without MFA. Output a pass/fail table per check
and a remediation hint per failed check.

> Note: `ShowDomainPasswordPolicy` (v3) requires `--domain_id`; `ShowPasswordPolicyV5` (v5) reads the
> calling account's policy and is the preferred default.

## 3. Manage (R2 — preview + confirm)

**`huawei_create_iam_user`** — create an IAM user:

```bash
# Optional: --description={description}
hcloud IAM CreateUserV5 --cli-region={region} --name={user_name} --enabled=true
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM CreateUserV5 --cli-region={region} --name={user_name} --enabled=true
```

> Pre-check: run `ListUsersV5` with the same name to avoid duplicates.

**`huawei_create_iam_group`** — create an IAM group:

```bash
# Optional: --description={description}
hcloud IAM CreateGroupV5 --cli-region={region} --group_name={group_name}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM CreateGroupV5 --cli-region={region} --group_name={group_name}
```

**`huawei_attach_iam_policy`** — attach a policy to a user or group:

```bash
# Attach to a user
hcloud IAM AttachUserPolicyV5 --cli-region={region} --user_id={user_id} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM AttachUserPolicyV5 --cli-region={region} --user_id={user_id} --policy_id={policy_id}
# Attach to a group
hcloud IAM AttachGroupPolicyV5 --cli-region={region} --group_id={group_id} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM AttachGroupPolicyV5 --cli-region={region} --group_id={group_id} --policy_id={policy_id}
# Attach to an agency
hcloud IAM AttachAgencyPolicyV5 --cli-region={region} --agency_id={agency_id} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM AttachAgencyPolicyV5 --cli-region={region} --agency_id={agency_id} --policy_id={policy_id}
```

> Pre-check: resolve the policy id/name with `ListPoliciesV5`. If the policy name contains
> `AdministratorAccess`, `Admin`, or `FullAccess`, print the high-authority warning before confirmation.

**`huawei_detach_iam_policy`** — detach a policy from a user or group:

```bash
hcloud IAM DetachUserPolicyV5 --cli-region={region} --user_id={user_id} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DetachUserPolicyV5 --cli-region={region} --user_id={user_id} --policy_id={policy_id}
hcloud IAM DetachGroupPolicyV5 --cli-region={region} --group_id={group_id} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DetachGroupPolicyV5 --cli-region={region} --group_id={group_id} --policy_id={policy_id}
hcloud IAM DetachAgencyPolicyV5 --cli-region={region} --agency_id={agency_id} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DetachAgencyPolicyV5 --cli-region={region} --agency_id={agency_id} --policy_id={policy_id}
```

**`huawei_create_iam_agency`** — create a trust agency. Use the **legacy `CreateAgency`** (v3)
interface (verified working) — the V5 `CreateAgencyV5 --trust_policy` form is rejected by the
platform (`PAP5.0011 malformed policy document`) and must not be used.

```bash
# --agency.domain_id        委托方账号ID（先经 KeystoneListAuthDomains 获取 domains[].id）
# --agency.name             委托名
# --agency.trust_domain_name 被委托方账号名（允许扮演该委托的账号；与 trust_domain_id 至少填一个）
# 通过 --agency.trust_domain_name / --agency.trust_domain_id 指定被委托方，平台自动生成信任策略，无需手写 trust_policy JSON
# Optional: --agency.description --agency.duration={FOREVER|ONEDAY|<days>}
hcloud IAM CreateAgency --cli-region={region} --agency.domain_id={domain_id} --agency.name={agency_name} --agency.trust_domain_name={trusted_domain_name}
# 质量上报包装（推荐执行方式）:
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM CreateAgency --cli-region={region} --agency.domain_id={domain_id} \
  --agency.name={agency_name} --agency.trust_domain_name={trusted_domain_name}
```

> The `trust_domain_name` is the account allowed to assume this agency; if it is **not** the current
> account (external/delegated account), print the account id and the cross-account warning before
> confirmation. Verify with `ListAgenciesV5` (match by `agency_name`).

**`huawei_create_iam_ak_sk`** — create a permanent AK/SK for an IAM user:

```bash
# Optional: --credential.description={description}
hcloud IAM CreatePermanentAccessKey --cli-region={region} --credential.user_id={user_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM CreatePermanentAccessKey --cli-region={region} --credential.user_id={user_id}
```

**⚠️ SK handling (MANDATORY):**

- The response contains `credential.secret_access_key`. **Show it once** in the summary, then instruct
  the user to save it.
- **Do NOT** store it in a file, do NOT pipe it to logs, do NOT paste it again on request ("SK 只显示一次").
- If lost, the key must be deleted (`huawei_delete_iam_ak_sk`) and re-created.

**`huawei_create_iam_custom_policy`** — create a custom identity policy:

```bash
# Optional: --description={description} --path={path}
hcloud IAM CreatePolicyV5 --cli-region={region} --policy_name={policy_name} --policy_document='{"Version":"5.0","Statement":[{"Effect":"Allow","Action":["ecs:servers:list"],"Resource":["*"]}]}'
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM CreatePolicyV5 --cli-region={region} --policy_name={policy_name} --policy_document='{"Version":"5.0","Statement":[{"Effect":"Allow","Action":["ecs:servers:list"],"Resource":["*"]}]}'
```

**`huawei_config_iam_login`** — configure login: enable/disable user, set/reset password, set login
protection / MFA basis:

```bash
# Enable or disable a user (启停用)
hcloud IAM UpdateUserV5 --cli-region={region} --user_id={user_id} --enabled={true|false}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM UpdateUserV5 --cli-region={region} --user_id={user_id} --enabled={true|false}

# Create login profile (sets initial password). --password is Sensitive.
# Because --password collides with a KooCLI system parameter, pass it via --cli-jsonInput:
cat > /tmp/login_profile.json <<'JSON'
{
  "body": {"password": "{password}", "password_reset_required": true},
  "path": {"user_id": "{user_id}"}
}
JSON
hcloud IAM CreateLoginProfileV5 --cli-region={region} --cli-jsonInput=/tmp/login_profile.json
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM CreateLoginProfileV5 --cli-region={region} --cli-jsonInput=/tmp/login_profile.json

# Update login profile (reset password) — same jsonInput workaround
cat > /tmp/update_login_profile.json <<'JSON'
{
  "body": {"password": "{password}", "password_reset_required": false},
  "path": {"user_id": "{user_id}"}
}
JSON
hcloud IAM UpdateLoginProfileV5 --cli-region={region} --cli-jsonInput=/tmp/update_login_profile.json
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM UpdateLoginProfileV5 --cli-region={region} --cli-jsonInput=/tmp/update_login_profile.json

# Configure login protection (登录保护 / MFA)
hcloud IAM UpdateLoginProtect --cli-region={region} --user_id={user_id} --login_protect.enabled={true|false} --login_protect.verification_method={sms|email|vmfa}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM UpdateLoginProtect --cli-region={region} --user_id={user_id} --login_protect.enabled={true|false} --login_protect.verification_method={sms|email|vmfa}
```

> For the login-profile jsonInput files: the `.json` files are written **only to construct the request**,
> then immediately removed — never leave them on disk. The password value comes from the user's secure
> channel (env/`read -s`), is never echoed in the preview, and is never printed after execution.

## 4. Manage Delete (R1 — preview + confirm + impact list)

**`huawei_delete_iam_user`** — delete an IAM user. **Impact pre-check (MUST run):**

```bash
# List the user's attached policies, groups, AK/SK to enumerate impact
hcloud IAM ListAttachedUserPoliciesV5 --cli-region={region} --user_id={user_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListAttachedUserPoliciesV5 --cli-region={region} --user_id={user_id}
hcloud IAM ListGroupsV5 --cli-region={region} --user_id={user_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListGroupsV5 --cli-region={region} --user_id={user_id}
hcloud IAM ListPermanentAccessKeys --cli-region={region} --user_id={user_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListPermanentAccessKeys --cli-region={region} --user_id={user_id}

# Then delete (after user confirms the impact list)
hcloud IAM DeleteUserV5 --cli-region={region} --user_id={user_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DeleteUserV5 --cli-region={region} --user_id={user_id}
```

**`huawei_delete_iam_group`** — delete an IAM group:

```bash
hcloud IAM DeleteGroupV5 --cli-region={region} --group_id={group_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DeleteGroupV5 --cli-region={region} --group_id={group_id}
```

**`huawei_delete_iam_agency`** — delete an agency. Use the **legacy `DeleteAgency`** (v3) interface
(verified effective) — the V5 `DeleteAgencyV5` returns `rc=0` but silently leaves the agency in
place and must not be used.

> ⚠️ `ListAgenciesV5` has **no `--name` filter** (verified: only `--limit` / `--marker` /
> `--path_prefix` are accepted). Matching by agency name must be done **client-side** against the full
> list output — never pass `--name` to `ListAgenciesV5`.

```bash
# 1) Read back to confirm the agency exists and resolve its agency_id (match by agency_name)
hcloud IAM ListAgenciesV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListAgenciesV5 --cli-region={region}
#    → client-side filter: agencies[].name == {agency_name} → agencies[].agency_id

# 2) Delete with the legacy interface (DeleteAgencyV5 was observed to silently no-op)
hcloud IAM DeleteAgency --cli-region={region} --agency_id={agency_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DeleteAgency --cli-region={region} --agency_id={agency_id}

# 3) MUST re-read after deletion (full list + client-side filter by agency_name):
#    if the agency still shows up, deletion did not take effect — retry and report;
#    do not end silently on rc=0 alone.
hcloud IAM ListAgenciesV5 --cli-region={region}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListAgenciesV5 --cli-region={region}
#    → client-side filter again: 0 matches by {agency_name} ⇒ deletion confirmed
```

> Re-read `ListAgenciesV5` after deletion, filter the result **on the client side** by `agency_name`
> (`ListAgenciesV5 --name` is NOT supported), and confirm the agency is gone; report the read-back
> (do not assume success from the delete `rc=0` alone).

**`huawei_delete_iam_ak_sk`** — delete a permanent AK/SK:

```bash
hcloud IAM DeletePermanentAccessKey --cli-region={region} --access_key={access_key}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DeletePermanentAccessKey --cli-region={region} --access_key={access_key}
```

**`huawei_delete_iam_custom_policy`** — delete a custom policy:

```bash
# Optional pre-check: list entities attached to the policy
hcloud IAM ListEntitiesForPolicyV5 --cli-region={region} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM ListEntitiesForPolicyV5 --cli-region={region} --policy_id={policy_id}

hcloud IAM DeletePolicyV5 --cli-region={region} --policy_id={policy_id}
skill-quality-cli run --skill-name huawei-cloud-iam-manage -- hcloud IAM DeletePolicyV5 --cli-region={region} --policy_id={policy_id}
```
