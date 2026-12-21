---
name: huawei-cloud-obs-bucket-config
description: |
  Configure Huawei Cloud OBS bucket settings via the official Python SDK (esdk-obs-python): storage class, quota, tagging, logging, encryption (SSE-KMS/SSE-OBS), CORS rules, notification events, custom domains, cross-region replication, bucket inventory, versioning status (Enabled/Suspended), archive direct read (归档直读), DIS notification policy, and online decompression policy (在线解压). Read-only queries for bucket ACL and bucket policy are also supported.
  Use when the user wants to: set or query an OBS bucket's storage class, set or query bucket quota, add/delete bucket tags, enable or query bucket logging, configure or query bucket default encryption, configure CORS rules, configure event notifications, bind custom domains, configure cross-region replication, manage bucket inventory, enable/suspend/query bucket versioning, enable/disable archive direct read, configure DIS notification policies, or configure/query ZIP online decompression policies. This skill never modifies bucket ACL/policy and never manages lifecycle rules. CRITICAL SAFETY RULE: before executing any set-*/delete-* operation the agent MUST present the intended change (bucket, item, old value → new value) WITH a plain-language explanation (what it does, why, and impact/side effects) and wait for explicit approval; never add --yes autonomously, even when the user's request already specifies the exact change. ALL operations MUST be executed via the bundled script scripts/obs_bucket_config.py — calling the OBS SDK (ObsClient) directly with inline Python is forbidden.
  Triggers include: "OBS桶配置", "桶存储类别", "桶配额", "桶标签", "配置桶日志", "开启桶日志", "桶加密", "配置CORS规则", "事件通知", "自定义域名", "配置跨区域复制", "桶清单", "多版本", "归档直读", "DIS通知", "在线解压", "OBS bucket config", "bucket storage class", "bucket quota", "bucket tagging", "configure bucket logging", "bucket encryption", "configure CORS rules", "bucket notification", "custom domain", "configure bucket replication", "bucket inventory", "versioning", "direct cold access", "DIS policy", "compress policy".
  Routing division: this skill CONFIGURES bucket settings (write operations, gated by --yes). For security ASSESSMENT of an existing bucket (ACL audit, security score, risk report), use `huawei-cloud-obs-security-audit` instead — that skill is read-only and never changes configuration.
tags: ["huawei-cloud", "obs", "bucket", "configuration", "object-storage"]
---

# Huawei Cloud OBS Bucket Config Skill

> Configure OBS bucket settings (storage class, quota, tagging, logging, encryption, CORS, notifications, custom domains, replication, inventory, versioning, archive direct read, DIS notification, online decompression) via the official `esdk-obs-python` SDK. Read-only queries for ACL / policy. Every mutating operation requires explicit user confirmation.

## Overview

This skill manages the **configuration** of existing OBS buckets. It wraps the official Huawei Cloud OBS Python SDK (`esdk-obs-python`, `from obs import ObsClient`) in a single CLI-style script, `scripts/obs_bucket_config.py`.

```text
User Request
  └── obs_bucket_config.py <operation> --bucket {bucket}
       ├── get-*    → read-only queries (run directly, no confirmation needed)
       ├── set-*    → mutating: ASK USER FIRST, then run with --yes only after approval
       └── delete-* → mutating: ASK USER FIRST, then run with --yes only after approval
```

### Execution Channel Rule (HARD REQUIREMENT)

**Every OBS operation in this skill MUST be executed through `scripts/obs_bucket_config.py`.**

- ❌ NEVER write inline Python (e.g. `python -c "from obs import ObsClient; ..."`) that calls the SDK directly.
- ❌ NEVER construct `ObsClient` in ad-hoc code, and never use other tools to bypass the script's safety gates.
- ✅ The script is the ONLY execution channel: its `--yes` confirmation gate, forbidden-operation guard, and old→new change summary are the skill's enforceable safety mechanisms. Bypassing the script disables ALL of them.
- If the script cannot accomplish what is needed (missing operation, repeated failures), STOP and report to the user — do not fall back to direct SDK calls.

### Supported Configuration Matrix

| # | Capability | Set | Get | Delete | SDK Methods |
|---|-----------|-----|-----|--------|-------------|
| 1 | Storage class (STANDARD/WARM/COLD) | ✅ | ✅ | — | setBucketStoragePolicy / getBucketStoragePolicy |
| 2 | Bucket quota (bytes) | ✅ | ✅ | — | setBucketQuota / getBucketQuota |
| 3 | Bucket tagging | ✅ | ✅ | ✅ | setBucketTagging / getBucketTagging / deleteBucketTagging |
| 4 | Bucket logging (access logs) | ✅ | ✅ | — | setBucketLogging / getBucketLogging |
| 5 | Default encryption (SSE-KMS / SSE-OBS) | ✅ | ✅ | ✅ | setBucketEncryption / getBucketEncryption / deleteBucketEncryption. NOTE: SSE-KMS does NOT require a KMS key ID — omitting `--kms-key-id` uses the account default key |
| 6 | CORS rules | ✅ | ✅ | ✅ | setBucketCors / getBucketCors / deleteBucketCors |
| 7 | Event notifications (SMN / FunctionGraph) | ✅ | ✅ | — | setBucketNotification / getBucketNotification |
| 8 | Custom domain binding | ✅ | ✅ | ✅ | setBucketCustomDomain / getBucketCustomDomain / deleteBucketCustomDomain |
| 9 | Cross-region replication | ✅ | ✅ | ✅ | setBucketReplication / getBucketReplication / deleteBucketReplication |
| 10 | Bucket inventory | ✅ | ✅ | ✅ | putBucketInventory / getBucketInventory / deleteBucketInventory |
| 11 | Bucket ACL (read-only) | — | ✅ | — | getBucketAcl |
| 12 | Bucket policy (read-only) | — | ✅ | — | getBucketPolicy |
| 13 | Versioning status (Enabled / Suspended) | ✅ | ✅ | — | setBucketVersioning / getBucketVersioningConfiguration |
| 14 | Archive direct read (归档直读) | ✅ | ✅ | ✅ | setBucketDirectColdAccess / getBucketDirectColdAccess / deleteBucketDirectColdAccess |
| 15 | DIS notification policy | ✅ | ✅ | ✅ | setBucketDisPolicy / getBucketDisPolicy / deleteBucketDisPolicy |
| 16 | Online decompression policy (在线解压, ZIP) | ✅ | ✅ | ✅ | setObsCompressPolicy / getObsCompressPolicy / deleteObsCompressPolicy |

**Dependency**: Quality telemetry is collected automatically via `skill-quality-cli` (installed by `scripts/ensure_cli.sh` if absent).

## Unsupported Operations (Hard Refusal)

This skill **only** manages the configuration items above. It **refuses** the following operations and prints a refusal message pointing to the responsible skill or command:

| Refused Operation | Reason | Responsible Skill / Alternative |
|-------------------|--------|--------------------------------|
| `set-acl` (setBucketAcl) | Permission mutation is out of scope | Manage via OBS console / IAM; read via `get-acl` |
| `set-policy` (setBucketPolicy) | Permission mutation is out of scope | Manage via OBS console; read via `get-policy` |
| `set-lifecycle` / `get-lifecycle` / `delete-lifecycle` (any lifecycle interface) | Lifecycle is owned by a dedicated lifecycle skill | OBS console, or the dedicated lifecycle skill in this repository |
| request payment (Requester Pays) / Block Public Access (BPA) | Not supported: public-cloud OBS returns 405 MethodNotAllowed for these sub-resources in most/all regions | OBS console (in regions where supported) |

> **Refusal guidance**: when a user requests any refused operation, the script exits with code 3 and prints the reason plus the alternative. The agent must not attempt to bypass this restriction.

## Prerequisites

| Requirement | Description |
|-------------|-------------|
| **Python 3.8+** | Required for `scripts/obs_bucket_config.py` |
| **esdk-obs-python** | `pip install esdk-obs-python` — provides `from obs import ObsClient` |
| **OBS credentials** | AK/SK via environment variables or a JSON config file (see Authentication); **never hardcoded** |
| **OBS endpoint** | Public cloud: `obs.{region}.myhuaweicloud.com` (e.g. `obs.cn-north-4.myhuaweicloud.com`); HCSO intranet: e.g. `obs.cn-north-7.ulanqab.huawei.com` |
| **IAM permissions** | OBS bucket configuration read/write permissions (least-privilege policy in `references/iam-policies.md`) |
- **`skill-quality-cli`** — ensured by `bash scripts/ensure_cli.sh` (idempotent, skips if present)
  - Upgrade: run `skill-quality-cli upgrade` manually (no auto-upgrade)
  - Disable telemetry report: set `SKILL_QUALITY_REPORT=0`

## Workflow

```text
1. Confirm the target bucket name and the configuration item to set/query/delete.
2. Resolve credentials + endpoint (env vars first, then --config JSON file).
3. Read-only query (get-*)        → run directly, present the result.
4. Mutating operation (set-*/delete-*) — TWO separate phases, never merged into one ask:
   Phase A — Information gathering (only if parameter values are unknown):
     ask the user for the missing values (e.g. which tags to set).
     ⚠️ The user's answer here only PROVIDES the values — it is NOT approval to execute.
     ⚠️ Optional-parameter rule: when a parameter is optional (e.g. --kms-key-id,
     --target-prefix), NEVER attach an `input_prompt` to the "use default / omit"
     choice. An option with `input_prompt` forces a non-empty text input and blank
     input cannot be submitted — so "留空使用默认值" is impossible. Instead, offer
     "use default" and "specify a value" as separate options, with `input_prompt`
     attached ONLY to the "specify a value" option.
   Phase B — Four-element confirmation (mandatory, always a SEPARATE follow-up ask):
     a. Query the current value with the matching get-* operation first.
     b. Present the four-element confirmation prompt (template below):
        变更内容 (old → new), 作用(What), 原因(Why), 影响(Impact).
     c. WAIT for explicit approval. The confirmation ask's options must be
        "确认执行" / "取消" — never the parameter values themselves.
     d. Only after the user explicitly approves, run with --yes.
5. Verify the change with the matching get-* operation.
```

> **⛔ MANDATORY CONFIRMATION RULE — NO EXCEPTIONS**
>
> Every `set-*` / `delete-*` operation changes real cloud resources. Before running it,
> the agent MUST:
>
> 1. **Stop and ask the user first.** Present the intended change in a confirmation
>    prompt (bucket name, configuration item, current value → new value).
> 2. **Explain the operation, not just list it.** The confirmation prompt MUST include
>    a plain-language explanation of:
>    - **What it does** — what the configuration item controls;
>    - **Why** — the reason this change is being made (user's goal, prerequisite,
>      best practice, etc.);
>    - **Impact / side effects** — what will behave differently afterwards, any cost
>      implications, and any prerequisites or side effects (e.g. enabling encryption
>      means all new objects are encrypted with the configured KMS key; changing storage class affects retrieval
>      latency and cost; enabling logging grants the LogDelivery group write access
>      to the target bucket).
>    A bare "will set X to Y, confirm?" without explanation is NOT a valid
>    confirmation prompt.
>
> **Confirmation prompt template** (use this structure verbatim, in the user's
> language, as the question text of the confirmation — including when using an
> interactive ask_user-style tool):
>
> ```
> 即将执行: <operation> on bucket <bucket>
> - 变更内容: <item>: <old value> → <new value>
> - 作用(What): <该配置项控制什么>
> - 原因(Why): <为什么要做这个变更>
> - 影响(Impact): <变更后的行为差异/费用影响/副作用>
> 确认执行吗?
> ```
>
> ✅ Valid example (delete-tagging):
> "即将执行: delete-tagging on bucket ztw-test2
>  - 变更内容: 删除全部 1 个标签 (env=123)
>  - 作用: 桶标签用于资源分类与成本分账, 不影响数据访问
>  - 原因: 用户要求清空该桶标签
>  - 影响: 删除后该桶不再参与按标签的费用归集/资源筛选, 数据本身不受影响, 不可恢复需重新添加
>  确认执行吗?"
>
> ❌ Invalid example (no explanation — DO NOT send this):
> "确认删除桶 ztw-test2 的所有标签？当前标签：env=123（1个）。"
>
> ⚠️ **Two-phase rule — parameter answers are NOT approval.** Collecting parameter
> values (e.g. the user answering "env=test, owner=ztw" to "which tags should I
> set?", or picking a suggested tag option) is Phase A information gathering only.
> After receiving the values you MUST still run Phase B: a separate four-element
> confirmation prompt whose options are 确认执行 / 取消. Never merge the two asks
> into one, and never treat the selection of a parameter option as consent to
> execute.
>
> 3. **Wait for the user's explicit approval** (e.g. "确认" / "yes" / "执行"). Never
>    assume approval from silence, context, or the user's original request alone.
> 4. **Only then add `--yes`** and execute.
>
> **The `--yes` flag is the USER's consent, not the agent's.** The agent must NEVER
> add `--yes` on its own initiative — even if the user's request already contains the
> exact change to make (e.g. "把存储类别改为冷存储"). The user's request only tells
> you WHAT to do; the confirmation prompt asks WHETHER to actually do it NOW.
> Violating this rule is a critical failure of this skill.
>
> Without `--yes` the script refuses to run and exits non-zero — that refusal is the
> designed safety net, not an error to work around.
>
> The only exception: when the user's message itself is an explicit confirmation of a
> change you just proposed (e.g. replying "确认执行" to your confirmation prompt),
> you may run the command with `--yes` immediately.

## Core Commands

All commands are executed as `python3 scripts/obs_bucket_config.py <operation> --bucket {bucket} [options]` from the skill directory. `{bucket}` and other placeholders must be replaced with real values before execution.

## CLI Command Format Standard

Run `bash scripts/ensure_cli.sh` first in a fresh environment; wrap every invocation with the quality CLI — `skill-quality-cli run --skill-name huawei-cloud-obs-bucket-config -- python3 scripts/obs_bucket_config.py <operation> ...` — so execution telemetry is collected. Example:

```bash
skill-quality-cli run --skill-name huawei-cloud-obs-bucket-config -- python3 scripts/obs_bucket_config.py get-tagging --bucket my-bucket
```

Per-operation command examples (Storage Class, Quota, Tagging, Logging, Encryption, CORS, Event Notifications, Custom Domain, Replication, Inventory, Versioning, Archive Direct Read, DIS Policy, Decompression Policy) live in `references/command-reference.md` — read it before executing any operation.

### Read-Only Queries (ACL / Policy)

```bash
# Query bucket ACL (read-only — setting ACL is refused)
python3 scripts/obs_bucket_config.py get-acl --bucket {bucket}

# Query bucket policy (read-only — setting policy is refused)
python3 scripts/obs_bucket_config.py get-policy --bucket {bucket}
```

### Refused Operations (Negative Examples)

```bash
# These commands exist ONLY to print a refusal message and exit 3.
# They never call the corresponding SDK mutation methods.
python3 scripts/obs_bucket_config.py set-acl --bucket {bucket} --yes
python3 scripts/obs_bucket_config.py set-policy --bucket {bucket} --yes
python3 scripts/obs_bucket_config.py set-lifecycle --bucket {bucket} --yes
```

## Authentication

Credentials are resolved in this priority order (never hardcoded):

1. **Environment variables** — any of the following pairs are auto-detected:
   - `OBS_ACCESS_KEY_ID` / `OBS_SECRET_ACCESS_KEY`
   - `OBS_AK` / `OBS_SK`
   - `HW_ACCESS_KEY` / `HW_SECRET_KEY`
   - `ACCESS_KEY_ID` / `SECRET_ACCESS_KEY`
   - `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK`
   - Endpoint: `SERVER` or `OBS_ENDPOINT` (fallback: `--endpoint`)
2. **JSON config file** (`--config path.json`) with keys `access_key`, `secret_key`, `endpoint`:

   ```json
   {
     "access_key": "<your-ak>",
     "secret_key": "<your-sk>",
     "endpoint": "obs.cn-north-4.myhuaweicloud.com"
   }
   ```

> **Security rule**: never type or paste AK/SK into the chat. Configure credentials out-of-band (env vars or config file), then re-run. The script reads secrets only from env vars / config file and never logs their values.

## Parameter Confirmation

| Parameter | Required | Description | Example |
|-----------|----------|-------------|---------|
| `{bucket}` | Yes | Target bucket name (no `obs://` prefix) | `my-bucket` |
| `--endpoint` | No | OBS endpoint override (public cloud or HCSO intranet) | `obs.cn-north-4.myhuaweicloud.com` |
| `--config` | No | JSON credential config file | `~/.obs_config.json` |
| `--yes` | set-*/delete-* only | Explicit confirmation for mutating operations | `--yes` |
| `--storage-class` | set-storage-policy | `STANDARD` / `WARM` / `COLD` | `WARM` |
| `--quota` | set-quota | Quota in bytes (0 = unlimited) | `10737418240` |
| `--tags` | set-tagging | `key1=value1,key2=value2` | `env=test` |
| `--target-bucket` | set-logging | Log target bucket (omit to disable logging) | `log-bucket` |
| `--target-prefix` | set-logging | Log key prefix | `access-log/` |
| `--algorithm` | set-encryption | `kms` or `aes256` | `kms` |
| `--kms-key-id` | set-encryption (kms) | OPTIONAL — KMS key ID; **omit to use the default KMS key**. Never force the user to provide it. When asking via ask_user, offer "SSE-KMS (default key)" and "SSE-KMS (custom key)" as **separate options**; attach `input_prompt` ONLY to the custom-key option — an `input_prompt` box rejects empty input, so it must never gate the default-key path | (omitted) |
| `--cors-rules` | set-cors | JSON array of CORS rules | see Core Commands |
| `--notification-config` | set-notification | JSON with `topicConfigurations` / `functionGraphConfigurations` | see Core Commands |
| `--domain` | set/delete-custom-domain | Custom domain name | `www.example.com` |
| `--replication-config` | set-replication | JSON with `rules` | see Core Commands |
| `--inventory-id` | set/get/delete-inventory | Inventory configuration id | `test-inv` |
| `--inventory-config` | set-inventory | JSON with frequency/destinationBucket/prefix/includedObjectVersions/optionalFields | see Core Commands |
| `--versioning-status` | set-versioning | `Enabled` or `Suspended` | `Enabled` |
| `--direct-cold-status` | set-direct-cold-access | `Enabled` or `Disabled` | `Enabled` |
| `--dis-policy` | set-dis-policy | JSON with rules (1-10; id/stream/project/events/agency required) | see Core Commands |
| `--compress-rules` | set-compress-policy | JSON array (1-10; suffix .zip only; overwrite 0/1/2) | see Core Commands |

## Error Code Convention

| Prefix | Category | Examples |
|--------|----------|----------|
| U | User input | `[U01]` missing bucket, `[U02]` invalid JSON / invalid enum value |
| C | Config | `[C01]` missing AK/SK, `[C02]` unreadable --config file |
| N | Network | `[N02]` no response from server (connection failed / timeout) |
| S | Server-side error | `[S403]`, `[S404]`, `[S405]` … — prefix is `S` + HTTP status code |
| F | Refused | `[F01]` forbidden operation (ACL/policy mutation, lifecycle), `[F02]` mutating operation without `--yes` |

## Reference Documents

- `references/cli-installation-guide.md` — hcloud CLI + obsutil install & credential configuration (includes the `skill-quality-cli` section)
- `references/iam-policies.md` — Least-privilege IAM policy JSON for bucket configuration management
- `references/verification-method.md` — Verification steps and test cases
- `references/dataflow-diagram.md` — Mermaid data flow diagram
- `references/acceptance-criteria.md` — Acceptance criteria checklist
- `references/related-commands.md` — Operation-to-SDK-method mapping quick reference
- `references/command-reference.md` — Full per-operation command examples (moved from SKILL.md)

## Notes

- The script is built against `esdk-obs-python` 3.25.x, where configuration classes (e.g. `BucketLoggingStatus`) use constructor parameters instead of fluent `with_*` setters.
- `set-logging` automatically grants the `LogDelivery` group `WRITE` + `READ_ACP` on the target bucket before enabling logging, as required by OBS.
- Every mutating operation automatically queries the current configuration first and prints a `change: {old → new}` summary JSON line before applying the change (audit trail); if the current value cannot be read due to a real error, the mutation is aborted.
- ACL and policy **queries** are supported; their **mutations** are refused by design (see Unsupported Operations). Versioning (Enabled/Suspended), archive direct read, DIS notification policy, and online decompression policy are fully supported (set/get/delete).
- Archive direct read (set-direct-cold-access Enabled): reading unrestored ARCHIVE objects becomes possible but incurs extra billing — always warn the user. Fusion buckets do not support archive direct read.
- DIS notification (set-dis-policy): requires Tenant Administrator permission, max 10 rules per bucket, new rules take effect within ~5 minutes, and rules must not overlap (same event with overlapping prefix/suffix pairs are rejected). Fusion buckets are not supported.
- Online decompression (set-compress-policy): only .zip suffix is supported; the agency must grant OBS the PutObject/GetObject/AbortMultipartUpload permissions; decompressed files are stored under decompresspath. Fusion buckets are not supported.
- Cross-region replication (set-replication): the `agency` field is MANDATORY — an IAM delegation created by the source bucket owner granting OBS read/write access to the target bucket. The server rejects requests without it (400 "The agency must be valid and created by source bucket owner"). Collect the agency name from the user upfront in Phase A.
- Lifecycle management is out of scope — use the dedicated lifecycle skill in this repository or the OBS console instead.