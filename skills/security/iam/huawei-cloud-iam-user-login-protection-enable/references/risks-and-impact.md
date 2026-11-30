# Risks and Impact — IAM Login Protection

This document is the decision-card source for Step 4 of the SKILL. It covers what changes, what does not change, cost, risks of inaction, and decision-critical warnings.

## 1. Risks of Leaving Login Protection Disabled

| Risk | Level | Description |
|---|---|---|
| Account takeover | High | An attacker who obtains the IAM user's password can sign in to the console directly without a second factor and access cloud resources. |
| Sensitive operations without a second confirmation | High | Console sign-in lacks a second identity check, so a leaked password is enough to perform sensitive operations. |
| Compliance audit failure | Medium | Multi-factor authentication is a security best practice; leaving login protection off may fail a security compliance audit. |
| Malicious resource operations | High | After console sign-in, an attacker can delete or modify cloud resources, causing service interruption or data loss. |

## 2. Impact of Enabling Login Protection

| Dimension | Impact | Level |
|---|---|---|
| Console sign-in change | The next time the IAM user signs in to the management console, the selected second factor is required in addition to the username and password. | Low |

### 2.1 What does not change

- **Programmatic access:** the user's AK/SK access to cloud services through APIs/SDKs is unaffected.
- **Existing console sessions:** sessions established before the change are unaffected.
- **Other IAM users:** only the selected user is changed; the SKILL does not support batch changes.
- **Cloud resources:** no resources are created; compute and network load do not change.

## 3. Cost

The IAM login protection feature, IAM API calls, virtual MFA, and SMS/email verification codes are free of charge; the change creates no cloud resources.

## 4. Additional Risks and Required Warnings

### 4.1 The server does not validate binding

- The server accepts `sms`, `email`, `console_vmfa`, and `vmfa` even when the target user has **no phone, no email, and no MFA**.
- Consequence: the API will accept a method even when the user cannot complete the corresponding console challenge.
- Required warning: "The server does not validate binding. Confirm that the target user has bound the selected verification method; otherwise the console second factor may be impossible to complete after enabling."
- If the user still chooses an unbound method, require an explicit acknowledgment.

### 4.2 Security keys cannot be detected automatically

- `ListMfaDevicesV5` returns `mfa_devices[]`; `ShowUserMfaDevice` returns `IAM.0004` when no virtual MFA is bound.
- No API field distinguishes a security key (WebAuthn/FIDO) from a virtual MFA device.
- Required warning: "If the user uses a security key, confirm the binding manually; the API cannot detect security keys automatically."

### 4.3 `vmfa` may break password-based token acquisition

- With `vmfa`, the user must use password + virtual MFA to obtain an IAM user token; password-only token acquisition fails.
- The API login protection switch is console-only and is not set by this SKILL; `vmfa` may still affect password-based token acquisition.
- This behavior requires the user's password and TOTP, so the SKILL cannot verify it automatically.
- Required warning: "Selecting `vmfa` may enable API login protection and make password-based token acquisition fail; confirm that the business can accept password+TOTP."
- Recommendation: default to `console_vmfa`, which still allows password-based token acquisition.

### 4.4 Rollback leaves a permanent record

- Rollback (`enabled=false`) resets `verification_method` to `none`; the user remains in `ListUserLoginProtects` permanently.
- "Never configured" cannot be restored; the final state is "disabled".
- Required warning: "Rollback can only return the user to the disabled state and cannot restore never-configured; the user remains in the login-protection list permanently."

### 4.5 Root and system accounts are high-sensitivity

- The root/enterprise administrator has `is_domain_owner=true` and `is_root_user=true`.
- A system account can be identified by a description that marks it as a system account (for example, a localized "system account" label). No dedicated machine-readable flag is available.
- Required warning: enabling login protection on these accounts may affect administrative or system access.
- Require an additional explicit confirmation before changing them.

## 5. Risk Disclosure Checklist (Step 4)

Before executing `UpdateLoginProtect`, present the decision card with all of the following:

- [ ] What changes: console sign-in requires the selected second factor.
- [ ] What does not change: AK/SK programmatic access, existing console sessions, other IAM users, no cloud resources or load change.
- [ ] Cost: one free-of-charge statement.
- [ ] Risks of inaction: account takeover, sensitive operations without a second confirmation, compliance audit failure, malicious resource operations.
- [ ] Server-does-not-validate-binding warning.
- [ ] Security-key manual confirmation (if `console_vmfa`/`vmfa`).
- [ ] `vmfa` token warning (if selected).
- [ ] Rollback residual warning.
- [ ] High-sensitivity account warning (if applicable).
- [ ] Explicit confirmation question.
- [ ] No "no impact" dimension rows and no per-item cost table.

Do not execute the change until the user confirms.
