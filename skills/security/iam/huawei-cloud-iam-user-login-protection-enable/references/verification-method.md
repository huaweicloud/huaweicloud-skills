# Verification Method — IAM Login Protection

## 1. Result Verification (SKILL-executable)

After `UpdateLoginProtect`, verify the change with two read-only calls.

### 1.1 Show the selected user's record

```bash
hcloud IAM ShowUserLoginProtect --cli-region=cn-north-4 --user_id=<USER_ID> --cli-output=json \
  --cli-query="login_protect.{enabled:enabled,verification_method:verification_method,user_id:user_id}"
```

Expected after enabling:

```json
{
  "login_protect": {
    "enabled": true,
    "verification_method": "<METHOD>",
    "user_id": "<USER_ID>"
  }
}
```

### 1.2 Verify in the list

```bash
hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json
```

Find the selected `user_id` in `login_protects[]`. Confirm:

- the user is present;
- `enabled=true`;
- `verification_method` equals the selected method.

### 1.3 Success criteria

The change is successful only when **all** of the following are true:

- `ShowUserLoginProtect` returns `enabled=true`;
- `verification_method` equals the selected method;
- the user appears in `ListUserLoginProtects` with the same values.

Judge success by the response JSON, not the process exit code. API business errors return exit code 0 and print error JSON on stdout.

### 1.4 Error mapping

| Result | Meaning | Action |
|---|---|---|
| `enabled=true` + method match | Success | Present the result |
| `enabled=false` or method mismatch | Change not applied | Report failure; do not claim success |
| `IAM.0004` before the change | Never configured | Expected; proceed |
| `IAM.0004` after the change | Change not applied / record missing | Report failure |
| `IAM.0002` | User not found or no permission | Stop and report |
| `IAM.0073` | Invalid `verification_method` | Stop and report |
| HTTP 404 `error.{code,message,title}` | User not found during update | Stop and report |
| `USE_ERROR` | CLI-side parameter error | Fix the command; do not send again blindly |

If stdout contains a localized diagnostic table after the JSON, parse only the first JSON object/array.

## 2. Business Verification (manual / user-driven)

The SKILL cannot execute these checks via hcloud. Present them to the user and record user-reported results truthfully; do not claim they were executed.

| Verification item | Method | Expected result |
|---|---|---|
| Console login | The target IAM user signs in to the management console with username + password | A verification code is requested; sign-in succeeds after passing it |
| Programmatic access | The target user's AK/SK accesses cloud services through API/SDK | Programmatic access is unaffected |
| Existing sessions | Inspect the user's existing console sessions | Existing sessions are unaffected |
| Token acquisition | With API login protection off, obtain an IAM user token with the password | Token acquisition succeeds |
| Token acquisition (API login protection on) | With API login protection on, obtain a token with the password | Fails; password + virtual MFA is required |

### 2.1 Method-specific expectations

- `console_vmfa`: console login requires a virtual MFA/security key; password-based token acquisition still works.
- `vmfa`: console login requires virtual MFA; password-based token acquisition may fail; use password+TOTP.
- `sms`: console login requires an SMS code; programmatic access is unaffected.
- `email`: console login requires an email code; programmatic access is unaffected.

### 2.2 What the SKILL can and cannot verify

| Item | SKILL can verify? |
|---|---|
| Login-protection record (`enabled`, `verification_method`) | Yes, via `ShowUserLoginProtect` / `ListUserLoginProtects` |
| User list membership | Yes, via `ListUserLoginProtects` |
| Console login actually prompts for a second factor | No — manual |
| Existing console session survives | No — manual |
| Programmatic AK/SK access is unaffected | No — requires the user's AK/SK; optional/manual |
| Password-based token acquisition | No — requires the user's password; manual |
| API login protection state | No — console-only; not exposed by the API |

## 3. Recording Results

- Record the raw `ShowUserLoginProtect` and `ListUserLoginProtects` outputs (redacted) in the conversation/report.
- For business verification, record the user's reported outcome and the verification method.
- If a metric or result is unavailable, write "no data"; do not fabricate.
- Do not record passwords, tokens, full phone numbers, or full email addresses.

## 4. Failure Handling

- If result verification fails, stop. Do not try another user or a different method without a new user decision.
- If the API returns an error, show the error code/message and stop.
- A repeated identical update is idempotent; a failed update is not a reason to retry blindly.
- If the user reports a business verification failure, record it and suggest checking the binding and console login method.
