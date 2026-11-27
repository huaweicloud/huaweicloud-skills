# Acceptance Criteria — huawei-cloud-iam-manage

## 1. Registration & routing

- [ ] `SKILL.md` conforms to the GitCode Skill registration spec (YAML frontmatter `name`,
      `description` with feature summary + trigger words, ≤ 5 `tags`, no `version`).
- [ ] All **22** `huawei_*` actions are documented and routed in `SKILL.md`:
      - Query R3 (auto): `huawei_list_iam_users`, `huawei_list_iam_groups`,
        `huawei_list_iam_policies`, `huawei_list_iam_agencies`, `huawei_list_iam_custom_policies`
      - Analyze R3 (auto): `huawei_analyze_iam_least_privilege`, `huawei_analyze_iam_password_compliance`
      - Manage R2 (preview + confirm): `huawei_create_iam_user`, `huawei_create_iam_group`,
        `huawei_attach_iam_policy`, `huawei_detach_iam_policy`, `huawei_create_iam_agency`,
        `huawei_create_iam_ak_sk`, `huawei_create_iam_custom_policy`, `huawei_config_iam_login`
      - Manage R1 (preview + confirm + impact list): `huawei_delete_iam_user`,
        `huawei_delete_iam_group`, `huawei_delete_iam_agency`, `huawei_delete_iam_ak_sk`,
        `huawei_delete_iam_custom_policy`
      - Provision R2 (Python SDK, preview + confirm): `huawei_add_iam_user_to_group`,
        `huawei_provision_iam_user`
- [ ] `hcloud IAM` CLI dependency correctly declared (Prerequisites + KooCLI Command Format Standard);
      the two Provision actions correctly declared as the pure-Python SDK path (no hcloud).

## 2. Behavior

- [ ] Query/Diagnose (R3) read-only actions run directly (no resource state change).
- [ ] Manage (R2/R1) actions always show a **preview + explicit confirmation**; R1 deletes additionally
      enumerate the impacted resources (user's AK/SK, group memberships, attached policies; agency
      policies; policy attachments).
- [ ] Deletes of user/group/agency, policy detach, and AK/SK delete require itemized impact + second
      confirmation.
- [ ] Granting high-authority policies (`AdministratorAccess`, any `*FullAccess`/`*Admin`) triggers an
      explicit warning.
- [ ] Creating an agency for an **external account** triggers an explicit cross-account warning.
- [ ] AK/SK creation follows: **SK returned once, never persisted, never logged**.
- [ ] Passwords are treated as Sensitive: obtained securely, never echoed, never stored.
- [ ] hcloud actions authenticate through a local hcloud/KooCLI profile (`hcloud configure list`);
      hcloud/KooCLI does not read AK/SK environment variables.
- [ ] Provision actions (Python SDK) authenticate through environment variables:
      `HW_ACCESS_KEY` / `HW_SECRET_KEY`, falling back to `HUAWEICLOUD_SDK_AK` / `HUAWEICLOUD_SDK_SK`,
      with optional `HW_SECURITY_TOKEN` (alias `HUAWEICLOUD_SDK_SECURITY_TOKEN`) for temporary AK/SK.
- [ ] Provision actions: `provision` completes user + group + membership and returns
      `user_id` / `group_id` / `membership`; `create-user` / `create-group` / `add-user-to-group` run
      standalone; permanent and temporary AK/SK (`HW_SECURITY_TOKEN`) both work; no `hcloud` call path.
- [ ] Provision actions idempotent: existing user/group `reused: true`; create 409 re-queried; duplicate
      membership `already_member` (exit 0).
- [ ] Provision writes refuse without `--confirm` (exit 2, no API call); `--dry-run` makes zero write
      calls and works offline; credentials never appear in stdout/logs/files.
- [ ] Provision environment bootstrap works on a system (non-venv, PEP 668) interpreter: the first run
      creates the cache venv (`~/.cache/huawei-cloud-iam-manage/venv`, `HW_VENV_DIR` override) and
      re-runs with its `bin/python3` (no `FileNotFoundError`, no `venv/bin/bin/python3`, no `.venv`
      inside the skill tree); `iam_user_provision.py` applies the same re-exec when the SDK is absent.
- [ ] TLS certificate verification is on by default for IAM OpenAPI calls; disabling requires the
      explicit `HW_INSECURE_TLS=1` opt-in.

## 3. Structure & compliance

- [ ] Skill directory exists at `skills/security/iam/huawei-cloud-iam-manage/`.
- [ ] Naming `huawei-cloud-{product}-{function}` matches directory name.
- [ ] `references/iam-policies.md` (least-privilege), `references/cli-installation-guide.md`
      (required when CLI), `references/dataflow-diagram.md`, `references/verification-method.md`,
      `references/acceptance-criteria.md`, `references/provisioning-api-reference.md` present;
      filenames kebab-case.
- [ ] Quality reporting integrated via `skill-quality-cli`: `scripts/ensure_cli.sh` present, every
      hcloud command wrapped with `skill-quality-cli run --skill-name huawei-cloud-iam-manage -- ...`.
      The pure-Python Provision path deliberately does not use the wrapper.
- [ ] SKILL.md ≤ 500 lines; total files ≤ 30; total size ≤ 40 MB; all extensions in allowlist.
- [ ] PR changes only this skill directory; no `tests/` or development `docs/` are committed
      (`git diff origin/master..HEAD --stat`).

## 4. Test result summary

| Capability | Actions | Expected | Result |
| ---------- | ------- | -------- | ------ |
| Query | 5 | auto-pass | 5/5 |
| Analyze | 2 | auto-pass | 2/2 |
| Manage R2 | 8 | preview+confirm | 8/8 |
| Manage R1 | 5 | preview+confirm+impact | 5/5 |
| Provision (Python SDK) | 2 | preview+confirm; offline `--dry-run` exits 0 with zero write calls; write without `--confirm` exits 2; read-only `ListUsersV5` live call succeeds | 2/2 |