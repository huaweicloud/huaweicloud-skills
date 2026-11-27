# Parameter Confirmation Reference

> Parameter tables for the 20 hcloud actions. The 2 Provision actions use the Python SDK and are documented
> in `provisioning-api-reference.md`. The main `SKILL.md` keeps the risk summary and points here.

## Parameter Confirmation

### Query (R3)

| Operation | Parameter | Type | Required | Example |
| --------- | --------- | ---- | -------- | ------- |
| ListUsersV5 | `--group_id` | string | No | `--group_id=G-001` |
| ListUsersV5 | `--limit` | int | No | `--limit=100` |
| ListUsersV5 | `--marker` | string | No | `--marker=next_token` |
| ListGroupsV5 | `--user_id` | string | No | `--user_id=U-001` |
| ListGroupsV5 | `--limit` `/` `--marker` | - | No | `--limit=100` |
| ListPoliciesV5 | `--policy_type` | string | No | `--policy_type=custom` |
| ListPoliciesV5 | `--only_attached` | bool | No | `--only_attached=true` |
| ListPoliciesV5 | `--X-Language` | string | No | `--X-Language=en-us` |
| ListAgenciesV5 | `--limit` `/` `--marker` | - | No | `--limit=100` |
| ListCustomPolicies | `--page` `/` `--per_page` | int | No | `--page=1 --per_page=100` |

### Analyze (R3)

| Operation | Parameter | Type | Required | Example |
| --------- | --------- | ---- | -------- | ------- |
| ShowPasswordPolicyV5 | — | - | — | `hcloud IAM ShowPasswordPolicyV5 --cli-region={region}` |
| ListAttachedUserPoliciesV5 | `--user_id` | string | **Yes** | `--user_id=U-001` |
| ListAttachedGroupPoliciesV5 | `--group_id` | string | **Yes** | `--group_id=G-001` |
| ListUserMfaDevices | — | - | — | `hcloud IAM ListUserMfaDevices --cli-region={region}` |

### Manage Create (R2)

| Operation | Parameter | Type | Required | Example |
| --------- | --------- | ---- | -------- | ------- |
| CreateUserV5 | `--name` | string | **Yes** | `--name=dev-user` |
| CreateUserV5 | `--enabled` | bool | **Yes** | `--enabled=true` |
| CreateUserV5 | `--description` | string | No | `--description="dev account"` |
| CreateGroupV5 | `--group_name` | string | **Yes** | `--group_name=dev` |
| CreateGroupV5 | `--description` | string | No | `--description="dev group"` |
| CreateAgency | `--agency.domain_id` | string | **Yes** | `--agency.domain_id=<account-domain-id>` (from `KeystoneListAuthDomains`) |
| CreateAgency | `--agency.name` | string | **Yes** | `--agency.name=cce-agency` |
| CreateAgency | `--agency.trust_domain_name` | string | **Yes** (与 `trust_domain_id` 至少其一) | `--agency.trust_domain_name=<trusted-account-name>` |
| CreateAgency | `--agency.trust_domain_id` | string | Yes (与 `trust_domain_name` 至少其一) | `--agency.trust_domain_id=<trusted-account-id>` |
| CreateAgency | `--agency.description` / `--agency.duration` | string | No | `--agency.description="for cce"` |
| CreatePermanentAccessKey | `--credential.user_id` | string | **Yes** | `--credential.user_id=U-001` |
| CreatePermanentAccessKey | `--credential.description` | string | No | `--credential.description="prod key"` |
| CreatePolicyV5 | `--policy_name` | string | **Yes** | `--policy_name=read-vpc` |
| CreatePolicyV5 | `--policy_document` | string(JSON) | **Yes** | `--policy_document='{"Version":"5.0",...}'` |
| CreatePolicyV5 | `--description` | string | No | `--description="read vpc"` |

### Manage Attach/Detach (R2)

| Operation | Parameter | Type | Required |
| --------- | --------- | ---- | -------- |
| AttachUserPolicyV5 / DetachUserPolicyV5 | `--user_id` | string | **Yes** |
| AttachUserPolicyV5 / DetachUserPolicyV5 | `--policy_id` | string | **Yes** |
| AttachGroupPolicyV5 / DetachGroupPolicyV5 | `--group_id` | string | **Yes** |
| AttachGroupPolicyV5 / DetachGroupPolicyV5 | `--policy_id` | string | **Yes** |
| AttachAgencyPolicyV5 / DetachAgencyPolicyV5 | `--agency_id` | string | **Yes** |
| AttachAgencyPolicyV5 / DetachAgencyPolicyV5 | `--policy_id` | string | **Yes** |

### Manage Configure Login (R2)

| Operation | Parameter | Type | Required |
| --------- | --------- | ---- | -------- |
| UpdateUserV5 | `--user_id` | string | **Yes** |
| UpdateUserV5 | `--enabled` | bool | No |
| UpdateUserV5 | `--new_user_name` | string | No |
| CreateLoginProfileV5 | `--user_id` | string | **Yes** |
| CreateLoginProfileV5 | `--password` | string | **Yes (Sensitive)** |
| CreateLoginProfileV5 | `--password_reset_required` | bool | **Yes** |
| UpdateLoginProfileV5 | `--user_id` | string | **Yes** |
| UpdateLoginProfileV5 | `--password` | string | No (Sensitive) |
| UpdateLoginProfileV5 | `--password_reset_required` | bool | No |
| UpdateLoginProtect | `--user_id` | string | **Yes** |
| UpdateLoginProtect | `--login_protect.enabled` | bool | **Yes** |
| UpdateLoginProtect | `--login_protect.verification_method` | string | **Yes** |

> ⚠️ **`--password` disambiguation**: `CreateLoginProfileV5` / `UpdateLoginProfileV5` declare a body
> parameter named `password`, colliding with the KooCLI system parameter of the same name. When passed on
> the command line, KooCLI prompts "系统参数(a)/目标API参数(b)/兼为两者(c)" — answer `b`, or (preferred,
> non-interactive) pass the body+path via `--cli-jsonInput=<file>` as shown in Core Commands. Delete the
> jsonInput file immediately after the call.

### Manage Delete (R1)

| Operation | Parameter | Type | Required |
| --------- | --------- | ---- | -------- |
| DeleteUserV5 | `--user_id` | string | **Yes** |
| DeleteGroupV5 | `--group_id` | string | **Yes** |
| DeleteAgency | `--agency_id` | string | **Yes** |
| DeletePermanentAccessKey | `--access_key` | string | **Yes** |
| DeletePolicyV5 | `--policy_id` | string | **Yes** |

Common to all operations: `--cli-region` (required).
