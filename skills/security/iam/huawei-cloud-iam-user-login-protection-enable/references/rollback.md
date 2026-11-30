# Rollback — IAM Login Protection

## 1. When to Roll Back

Rollback (disable login protection) is appropriate when:

- the user cannot complete the configured second factor;
- the selected verification method breaks an expected login flow;
- the user explicitly asks to restore the previous "off" state.

Rollback is a security downgrade: the IAM user will no longer need a second factor for console login. Recommend re-enabling after the issue is resolved.

## 2. Rollback Command

```bash
hcloud IAM UpdateLoginProtect --cli-region=cn-north-4 --user_id=<USER_ID> \
  --login_protect.enabled=false \
  --login_protect.verification_method=<CURRENT_METHOD> \
  --cli-output=json
```

- `verification_method` is **required** even when disabling.
- Use the user's current method (or the method used in the change).
- Dot notation is required; do not pass a JSON string.
- `CURRENT_METHOD` can be `console_vmfa`, `vmfa`, `sms`, or `email`.

## 3. Response Semantics

The response will show:

```json
{
  "login_protect": {
    "user_id": "<USER_ID>",
    "verification_method": "none",
    "enabled": false
  }
}
```

- `enabled` becomes `false`.
- `verification_method` is reset to `none`.
- The user **remains** in `ListUserLoginProtects` permanently.
- The record cannot be deleted through the API.
- "Never configured" cannot be restored; the final state is "disabled".

## 4. Verify the Rollback

```bash
hcloud IAM ShowUserLoginProtect --cli-region=cn-north-4 --user_id=<USER_ID> --cli-output=json \
  --cli-query="login_protect.{enabled:enabled,verification_method:verification_method,user_id:user_id}"

hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json
```

Expected:

- `enabled=false`;
- `verification_method=none`;
- the user is still present in `ListUserLoginProtects`.

## 5. Residual and Limitations

| Item | Behavior |
|---|---|
| `enabled` | `false` after rollback |
| `verification_method` | `none` after rollback |
| List membership | User remains in the list permanently |
| Delete record | Not supported by the API |
| Restore "never configured" | Not possible |
| Console login | No second factor after rollback |
| Programmatic access | Unaffected |

**Important:** if the user was "never configured" before the change, enabling and then rolling back changes the state to "disabled" and leaves a record. This is expected and cannot be undone. Acceptance tests must not treat this residual as a defect.

## 6. Rollback Risk Disclosure

Present the following before executing a rollback:

- After login protection is disabled, the IAM user no longer needs a second factor to sign in to the management console, reducing account security.
- After rollback, `verification_method` becomes `none`, and the user remains in the login-protection list permanently.
- The "never configured" state cannot be restored.
- Roll back only temporarily in special situations, and re-enable login protection promptly after the issue is resolved.

This security-downgrade warning belongs to the rollback step. The enable-time disclosure references the rollback residual risk but does not repeat the downgrade warning.

## 7. What Not to Do

- Do not attempt to delete the user or the login-protection record.
- Do not change other users to compensate.
- Do not claim the rollback restored the original "never configured" state.
- Do not use a different user's `user_id`.
- Do not omit `verification_method`; the request requires it.
