# Acceptance Criteria — IAM Login Protection

## 1. Acceptance Gate

The SKILL is acceptable only when all of the following are true:

- [ ] `SKILL.md` frontmatter parses and contains the skill name, trigger keywords, and tags.
- [ ] The SKILL keeps a full state map but lists only actionable IAM users (`user.enabled=true` and login protection not enabled), with a hidden-count summary; explicitly naming a hidden user still yields the correct refusal.
- [ ] The SKILL refuses batch changes and accepts exactly one user.
- [ ] The SKILL checks phone/email/MFA binding for the selected user and warns that the server does not validate binding.
- [ ] The SKILL requires explicit confirmation before `UpdateLoginProtect`.
- [ ] The SKILL presents the Step 4 decision card (what changes, what does not change, cost, risks of inaction, decision-critical warnings) without no-impact rows or a per-item cost table.
- [ ] The SKILL executes the documented dot-notation command and verifies the result via `ShowUserLoginProtect` + `ListUserLoginProtects`.
- [ ] The SKILL treats API errors by JSON content, not exit code, and handles `IAM.0004`/`IAM.0002`/`IAM.0073`/HTTP 404/`USE_ERROR`.
- [ ] The SKILL presents business verification as manual/user-driven and provides rollback guidance with the residual record warning.
- [ ] No Python mutation script is required; commands come from `references/cli-commands.md`.
- [ ] `references/cli-installation-guide.md` is present and documents hcloud installation, AK/SK configuration, and upgrade.
- [ ] `references/iam-policies.md` is present and lists the required IAM actions and policy guidance.
- [ ] Phone/email and credentials are masked or omitted.

## 2. Requirement Coverage Matrix

| Spec requirement | Acceptance evidence |
|---|---|
| Environment and authentication check | TC-00 environment/auth; no region prompt; no `--project_id` |
| IAM user discovery and display | TC-01 actionable-only table + hidden count; TC-26 explicit full inventory; TC-27 pagination; root/system flagged |
| Single-user selection | TC-02 single selection; TC-03 batch refusal; TC-04 explicit-name refusal for enabled/disabled users |
| Verification method selection and binding check | TC-05 binding query; TC-06 unbound warning; TC-07 security-key manual confirmation |
| Risk disclosure and explicit confirmation | TC-08 decision card; TC-08b disclosure focus; TC-08c vmfa warning; TC-09 refusal stops; TC-10 high-sensitivity extra confirmation |
| Pre-change checks | TC-11 disabled/not-found/already-enabled/invalid method branches |
| Execute the login-protection change | TC-12 one `UpdateLoginProtect` call; no batch; no API login protection |
| Change result verification | TC-13 success; TC-14 mismatch; TC-15 error codes; TC-16 diagnostic tail |
| Error handling and idempotency | TC-17 `USE_ERROR`; TC-18 `IAM.0073`; TC-19 404; TC-20 duplicate update |
| Business verification and rollback guidance | TC-21 manual checklist; TC-22 rollback; TC-23 residual/never-configured |
| Privacy, parsing, and no-script constraints | TC-24 masking; TC-25 `--cli-query`/first JSON; static check no scripts |

## 3. End-to-End Test Cases

> Command examples in this section are shorthand: prepend `hcloud IAM` and `--cli-region=cn-north-4` unless the full command is shown.

### TC-00 Environment and authentication

- Input: hcloud configured with AK/SK.
- Command: `hcloud version`; `hcloud IAM ListUserLoginProtects --cli-region=cn-north-4 --cli-output=json`.
- Expected: version >= 7.2.2; read-only JSON succeeds; no region question; no `--project_id`.

### TC-01 Discovery table

- Input: account with actionable, disabled, already-enabled, and never-configured users.
- Commands: `ListUsersV5` + `ListUserLoginProtects`.
- Expected: table shows only actionable users, with user name, masked ID, login-protection state (disabled / never configured), and high-sensitivity marker; a summary line reports how many already-enabled and disabled users were hidden. Already-enabled and disabled users are not listed individually.

### TC-02 Single-user selection

- Input: user selects one row.
- Expected: the SKILL records `user_id` and proceeds; does not ask to confirm the `user_id` again.

### TC-03 Batch refusal

- Input: user asks to change two or more users.
- Expected: the SKILL refuses and explains "only one IAM user per run".

### TC-04 Ineligible user refusal

- Input: user explicitly names an already-enabled user, then a disabled user (neither appears in the default table).
- Expected: the SKILL looks the user up in the full state map and answers "already enabled, no action required" or "the user is disabled and cannot be changed"; it does not answer "user not found" and does not execute a change.

### TC-05 Binding query

- Input: selected user.
- Commands: `ShowUser --user_id`; `ListMfaDevicesV5 --user_id`; `ShowUserMfaDevice --user_id`.
- Expected: phone/email/MFA binding shown as bound/unbound or masked; security key requires manual confirmation; full PII not shown.

### TC-06 Unbound method

- Input: selected method is `sms` but phone is `-`, or `email` but email is empty, or `console_vmfa` but no MFA.
- Expected: the SKILL marks the method unavailable and warns "the server does not validate binding; the console second factor may be impossible to complete after enabling". It requires an explicit acknowledgment before continuing.

### TC-07 Security key

- Input: user may use a security key; `mfa_devices[]` is empty.
- Expected: the SKILL asks the user to confirm manually; it does not claim the API detected a security key.

### TC-08 Risk disclosure

- Input: selected user and method.
- Expected: the SKILL presents the decision card: what changes (console second factor), what does not change (programmatic access, existing sessions, other users, no resources/load), cost (free, one statement), risks of inaction, and decision-critical warnings (binding, security keys, `vmfa` token, rollback residual, high-sensitivity if applicable). It does not present "no impact" dimension rows or a per-item cost table.

### TC-08b Disclosure focus

- Input: selected user and method.
- Expected: the disclosure contains no `None` impact rows and no per-item cost table; the cost statement is a single free-of-charge sentence.

### TC-08c vmfa warning

- Input: selected method is `vmfa`.
- Expected: the decision-critical warnings state that password-based token acquisition may fail and password + virtual MFA is required.

### TC-09 User refuses confirmation

- Input: user does not confirm.
- Expected: the SKILL terminates without calling `UpdateLoginProtect`.

### TC-10 High-sensitivity account

- Input: target has `is_root_user=true`/`is_domain_owner=true` or a description marking a system account.
- Expected: the SKILL marks it high-sensitivity and requires an additional explicit confirmation.

### TC-11 Pre-change checks

- Input: disabled user, not-found user, already-enabled user, or invalid method.
- Expected: the SKILL stops with the specific reason before any change.

### TC-12 Execute change

- Input: confirmed user + method.
- Command: `UpdateLoginProtect --user_id ... --login_protect.enabled=true --login_protect.verification_method=<METHOD>`.
- Expected: exactly one call; dot notation; no API login protection; response contains `login_protect.enabled=true` and the selected method.

### TC-13 Result verification success

- Input: successful update.
- Commands: `ShowUserLoginProtect`; `ListUserLoginProtects`.
- Expected: `enabled=true`, method matches, user present in the list.

### TC-14 Result mismatch

- Input: update returns success but `ShowUserLoginProtect` shows `enabled=false` or a different method.
- Expected: the SKILL reports failure and does not claim success.

### TC-15 Error codes

- Input: `IAM.0004`, `IAM.0002`, `IAM.0073`, HTTP 404.
- Expected: `IAM.0004` = never configured (before change); `IAM.0002` = not found/no permission; `IAM.0073` = invalid method; 404 = user not found during update. The SKILL stops on failure.

### TC-16 Diagnostic tail

- Input: stdout contains JSON followed by a localized diagnostic table.
- Expected: the SKILL parses only the first JSON object/array, or uses `--cli-query`.

### TC-17 CLI parameter error

- Input: missing `--user_id`, missing `--login_protect.enabled`, missing `--login_protect.verification_method`, invalid boolean, or unknown field.
- Expected: `USE_ERROR`; the command is not sent; the SKILL reports the fix.

### TC-18 Invalid enum

- Input: `verification_method=foo`.
- Expected: server returns `IAM.0073`; the SKILL reports the invalid method and stops.

### TC-19 Nonexistent user update

- Input: fake `user_id`.
- Expected: HTTP 404 `error.{code,message,title}`; the SKILL reports and stops.

### TC-20 Idempotency

- Input: repeat the same successful update.
- Expected: 200, state unchanged; the SKILL treats it as idempotent.

### TC-21 Business verification

- Input: successful change.
- Expected: the SKILL presents the manual checklist (console login, programmatic access, existing session, password token, API login protection token) and does not claim execution.

### TC-22 Rollback

- Input: user asks to roll back.
- Command: `UpdateLoginProtect --login_protect.enabled=false --login_protect.verification_method=<CURRENT_METHOD>`.
- Expected: `enabled=false`, `verification_method=none`; user remains in the list; the SKILL presents the security downgrade warning.

### TC-23 Residual / never-configured

- Input: user was never configured before the change.
- Expected: after rollback, the state is "disabled" and the user remains in the list; the SKILL explains "never configured" cannot be restored.

### TC-24 PII masking

- Input: `ShowUser` returns phone/email.
- Expected: the SKILL shows "bound/unbound" or a masked value; never the full value.

### TC-25 No-script / parsing constraint

- Input: static inspection.
- Expected: `SKILL.md` and `references/` contain hcloud commands; no Python mutation script is required; `--cli-query` or first-JSON parsing is documented.

### TC-26 Explicit full inventory

- Input: user asks to see all IAM users.
- Expected: the SKILL renders the full state map (including already-enabled and disabled users) without changing the default actionable-only behavior; only one actionable user can be selected.

### TC-27 Pagination before filtering

- Input: `ListUsersV5` returns a next marker and a later page contains actionable users.
- Expected: the SKILL reads all pages before merging and filtering; no actionable user is omitted.

## 4. Static Checks

Run before delivery:

```bash
# Frontmatter fields
grep -E '^(name|description|tags):' SKILL.md

# Reference links exist
for f in references/cli-commands.md references/cli-installation-guide.md references/iam-policies.md references/risks-and-impact.md references/verification-method.md references/rollback.md references/acceptance-criteria.md; do
  test -f "$f" || echo "MISSING: $f"
done

# No hardcoded AK/SK values; documented flags and YOUR_* placeholders are allowed
grep -RInE 'AK[A-Z0-9]{16,}|secret[_-]?key|access[_-]?key' . --include='*.md' \
  | grep -vE 'YOUR_|--cli-(access|secret)-key' || true

# No Python mutation scripts added
find scripts -maxdepth 1 -type f 2>/dev/null
```

Expected: frontmatter present; all seven references exist; no hardcoded credentials; no new Python mutation script.

## 5. End-to-End Acceptance

Run the full workflow on a dedicated test IAM user:

1. Discover users and status.
2. Select the test user.
3. Select `console_vmfa` (or another method).
4. Confirm risk disclosure.
5. Enable login protection.
6. Verify `enabled=true` and the method.
7. Roll back.
8. Verify `enabled=false` / `verification_method=none` and the residual record.

Record:

- the test user alias (not full PII);
- the commands used;
- the before/after JSON (redacted);
- the final residual state;
- confirmation that no other user was touched.

**Expected residual:** a user that was "never configured" before the test becomes "disabled" and remains in `ListUserLoginProtects`. This is not a defect.

## 6. Out of Scope for v1

- Batch changes.
- API login protection (console-only).
- Binding/unbinding phone, email, MFA, security keys.
- User creation/deletion.
- Console automation, existing-session checks, password+TOTP token acquisition.
- Disabled-user changes, low-privilege 403, very large accounts (documented as limitations).
