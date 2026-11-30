# CLI Commands — IAM Login Protection

All commands below are the authoritative command recipes for this SKILL, targeting hcloud KooCLI 7.2.2.

> CLI error and diagnostic text is localized by hcloud; this document quotes the English meaning.

## 1. Environment and Authentication

```bash
hcloud version

# Read-only smoke test; IAM is global and --cli-region is required
hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json
```

- Use `hcloud version`; `hcloud --version` is rejected with `USE_ERROR` in KooCLI 7.2.2.
- `--cli-region` is **required** even though IAM is a global service. `cn-north-4`, `cn-south-1`, and `cn-east-3` returned identical data.
- `--project_id` is **not** required.
- Authentication is AK/SK only. hcloud does not accept `X-Auth-Token`; `--cli-security-token` is for temporary AK/SK.
- If the smoke test fails with DNS/authentication/authorization errors, stop and report the prerequisite.

## 2. Discovery

### 2.1 List IAM users — `ListUsersV5`

```bash
# Keep the full JSON so page_info is preserved
hcloud IAM ListUsersV5 --cli-region=cn-north-4 --limit=200 --cli-output=json
```

If `--cli-query` is used, include `page_info` in the query so pagination is not lost; the exact query syntax is optional and can be skipped.

Response fields:

- `users[].user_id`
- `users[].user_name`
- `users[].enabled`
- `users[].is_root_user`
- `users[].description`
- `users[].created_at`, `users[].urn`, `users[].tags`
- `page_info.current_count`

Pagination:

- `--limit` accepts 1–200 (default 100). Use `--limit=200` for small/medium accounts.
- If the response includes a next marker, pass `--marker=<marker>` and repeat until all pages are read.
- `ListUsersV5` does **not** return phone, email, or MFA binding.

> `KeystoneListUsers` is an alternative user list (fields `id`, `name`, `enabled`, `description`, `access_mode`, `pwd_status`, `password_expires_at`, `links`), but it has no `is_root_user` and no pagination. This SKILL uses `ListUsersV5` for discovery.

### 2.2 List login protection records — `ListUserLoginProtects`

```bash
hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json \
  --cli-query="login_protects[].{user_id:user_id,enabled:enabled,verification_method:verification_method}"
```

Response fields:

- `login_protects[].user_id`
- `login_protects[].enabled` (boolean)
- `login_protects[].verification_method` (`none`, `sms`, `email`, `vmfa`, `console_vmfa`)

Behavior:

- The list contains **only users who have a login-protection record**.
- It **does include** users with `enabled=false`; their method is normally `none`.
- It **does not include** users who have never configured login protection.
- It **does return** `console_vmfa` when that method is set.
- There is no pagination parameter for this operation.

### 2.3 Merge and state-map rules

Merge `ListUsersV5.users[]` with `ListUserLoginProtects.login_protects[]` by `user_id` into a full state map. Read all `ListUsersV5` pages before merging; do not filter while paging.

| Condition | State |
|---|---|
| User in protect list, `login_protects[].enabled=true` | Login protection enabled |
| User in protect list, `login_protects[].enabled=false` | Login protection disabled; method is normally `none` |
| User absent from protect list | Never configured |

**The two `enabled` fields are different:**

- `ListUsersV5.users[].enabled` — whether the IAM user itself is enabled.
- `ListUserLoginProtects.login_protects[].enabled` — whether login protection is enabled.

**Actionable predicate:** render a user only when `user.enabled=true` AND the login-protection state is not `enabled=true`.

- Login protection already enabled → hide from the default table.
- IAM user disabled (`user.enabled=false`) → hide from the default table; it cannot be changed even if login protection is off.
- Add one summary line with the hidden counts (already enabled / disabled).
- If the user explicitly names a hidden user, look it up in the full state map: an already-enabled user gets "already enabled, no action required", a disabled user gets "the user is disabled and cannot be changed"; never answer "user not found".
- If the user explicitly asks for the full inventory, render the full state map.
- If `is_root_user=true` or the description marks an administrator/system account, mark "high sensitivity".
- Do not query phone/email/MFA for every user; do it after the user is selected.

## 3. Selected User Binding

### 3.1 User detail — `ShowUser` (v3.0 OS-USER)

```bash
hcloud IAM ShowUser --cli-region=cn-north-4 --user_id=<USER_ID> --cli-output=json \
  --cli-query="user.{phone:phone,email:email,areacode:areacode,is_domain_owner:is_domain_owner,xuser_type:xuser_type,access_mode:access_mode,enabled:enabled,description:description}"
```

Response fields:

- `user.phone`: a masked phone number when bound; `-` when not bound.
- `user.email`: a masked/real email when bound; empty when not bound.
- `user.areacode`
- `user.is_domain_owner`: `true` for the root/enterprise administrator.
- `user.xuser_type`, `user.xuser_id`
- `user.access_mode`
- `user.enabled`, `user.description`, `user.id`, `user.name`, etc.

Binding rules:

- `phone` is `-` or empty → **not bound**.
- `email` is empty → **not bound**.
- Do **not** use `KeystoneShowUser`, `ShowUserV5`, or `ListUsersV5` to check binding; they do not return phone/email.
- Mask phone/email in the conversation; never output full values.

### 3.2 MFA devices — `ListMfaDevicesV5`

```bash
hcloud IAM ListMfaDevicesV5 --cli-region=cn-north-4 --user_id=<USER_ID> --cli-output=json
```

Response fields (empty when no device is bound):

- `mfa_devices[]`
- `page_info.current_count`

Rules:

- Non-empty `mfa_devices[]` → **MFA bound**.
- Empty `mfa_devices[]` → no MFA device found. Security keys cannot be distinguished by this API; ask the user to confirm manually if a security key may be in use.
- `--limit` (1–200) and `--marker` are supported; `--user_id` is an optional query filter.

### 3.3 Per-user MFA — `ShowUserMfaDevice`

```bash
hcloud IAM ShowUserMfaDevice --cli-region=cn-north-4 --user_id=<USER_ID> --cli-output=json
```

- When no device is bound, the API returns `{"error_code":"IAM.0004","error_msg":"Could not find MFA device by userId: ..."}` with exit code 0.
- When a device is bound, it returns the device record (fields depend on the device type).
- Use it as a cross-check for `ListMfaDevicesV5`.

## 4. Change — `UpdateLoginProtect`

### 4.1 Enable login protection

```bash
hcloud IAM UpdateLoginProtect --cli-region=cn-north-4 --user_id=<USER_ID> \
  --login_protect.enabled=true \
  --login_protect.verification_method=<METHOD> \
  --cli-output=json
```

- `METHOD` must be one of `console_vmfa`, `vmfa`, `sms`, `email`.
- Use **dot notation** for the body. A JSON string such as `--login_protect='{"enabled":true,...}'` is rejected with `[USE_ERROR]` stating that the value of `login_protect` must be `"{}"` or `"[]"`.
- Boolean values accepted: `true`, `false`, `True`, `False`, `1`, `0`. `yes`/`no` are rejected.
- `--user_id` is a required path parameter.
- `--login_protect.enabled` and `--login_protect.verification_method` are required.
- Success response:

```json
{
  "login_protect": {
    "user_id": "...",
    "verification_method": "console_vmfa",
    "enabled": true
  }
}
```

- The change is immediately visible after a successful response.
- Repeating the same request is idempotent (200, unchanged).

### 4.2 Dry run

```bash
hcloud IAM UpdateLoginProtect --cli-region=cn-north-4 --user_id=<USER_ID> \
  --login_protect.enabled=true \
  --login_protect.verification_method=console_vmfa \
  --dryrun
```

- `--dryrun` prints the request (URL, headers, body) and does not send it.
- It still performs CLI-side parameter checks.
- Use it only as an optional pre-check; it is not required.

### 4.3 API login protection is not available

- `--login_protect.api_login_protect` and `--api_login_protect` are rejected as unknown parameters.
- The response has no API-login-protection field.
- The API login protection switch is console-only; this SKILL does not set it.

### 4.4 `--cli-jsonInput` (optional)

If a JSON file is preferred, the structure is grouped by `path` and `body`:

```json
{
  "path": { "user_id": "<USER_ID>" },
  "body": {
    "login_protect": {
      "enabled": true,
      "verification_method": "console_vmfa"
    }
  }
}
```

```bash
hcloud IAM UpdateLoginProtect --cli-region=cn-north-4 --cli-jsonInput=body.json --cli-output=json
```

The flat structure `{"user_id":..., "login_protect":...}` is rejected. Dot notation is simpler and is the recommended path.

## 5. Verification

### 5.1 Show one user's login protection

```bash
hcloud IAM ShowUserLoginProtect --cli-region=cn-north-4 --user_id=<USER_ID> --cli-output=json \
  --cli-query="login_protect.{enabled:enabled,verification_method:verification_method,user_id:user_id}"
```

Success: `enabled=true` and `verification_method` equals the selected method.

### 5.2 Verify in the list

```bash
hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json
```

Find the selected `user_id` in `login_protects[]`; confirm `enabled` and `verification_method`.

## 6. Errors and Parsing

### 6.1 Error mapping

| Scenario | Exit code | Shape | Meaning |
|---|---|---|---|
| Missing required param | CLI-side | `[USE_ERROR]` missing required parameter: ... | Command not sent; fix the command |
| Invalid boolean | CLI-side | `[USE_ERROR]` invalid value for a boolean parameter | Use `true`/`false` |
| Unknown field | CLI-side | `[USE_ERROR]` incorrect parameter: ... | Remove the field |
| Never configured | 0 | `{"error_code":"IAM.0004","error_msg":"Could not find login protect by userId: ..."}` | Expected before enabling |
| No MFA device | 0 | `{"error_code":"IAM.0004","error_msg":"Could not find MFA device by userId: ..."}` | No virtual MFA bound |
| User not found / no permission | 0 | `{"error_code":"IAM.0002","error_msg":"You are not authorized to perform the requested action."}` | Treat as not found/no permission |
| Invalid enum | 0 | `{"error_msg":"Invalid input for field 'login_protect.verification_method'...","error_code":"IAM.0073"}` | Method not accepted |
| Update user not found | 0 | `{"error":{"code":404,"message":"Could not find user: ...","title":"Not Found"}}` | Target does not exist |
| Success | 0 | `{"login_protect":{...}}` | Verify fields |

**Critical:** API business errors return exit code **0**. Never use the exit code to decide success or failure. Parse the JSON.

### 6.2 Diagnostic text after JSON

On some terminals, hcloud appends a localized diagnostic table after the JSON. The text may appear in Chinese; the shape is:

```text
<localized> failed to get the terminal width; using the default width...
<localized> request diagnostics:
+---+--------+--------+---...
```

Parse only the first JSON object/array. `--cli-query` usually produces clean JSON on success and is preferred.

### 6.3 `--cli-query` examples

```bash
# Login protection list
hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json \
  --cli-query="login_protects[].{user_id:user_id,enabled:enabled,verification_method:verification_method}"

# User list: prefer full JSON so page_info is preserved.
# If --cli-query is used, include page_info in the query.
hcloud IAM ListUsersV5 --cli-region=cn-north-4 --limit=200 --cli-output=json

# Single login protection record
hcloud IAM ShowUserLoginProtect --cli-region=cn-north-4 --user_id=<USER_ID> --cli-output=json \
  --cli-query="login_protect.{enabled:enabled,verification_method:verification_method,user_id:user_id}"
```

If `--cli-query` is rejected, remove it and parse the first JSON object/array from stdout.

## 7. Safety Notes

- One `user_id` per change; no batch, no loop over users.
- Do not change a user whose login protection is already `enabled=true`.
- Do not attempt API login protection.
- Do not create/delete users or bind/unbind MFA/phone/email.
- Do not expose full phone/email, AK/SK, or tokens.
- Stop on any failure; do not touch other users.
