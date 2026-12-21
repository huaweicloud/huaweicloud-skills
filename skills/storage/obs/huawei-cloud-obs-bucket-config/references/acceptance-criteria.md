# Acceptance Criteria — OBS Bucket Config Skill

## Functional

- [ ] All 10 supported configuration capabilities (storage class, quota, tagging, logging, encryption, CORS, notification, custom domain, replication, inventory) expose set/get(/delete) operations via `scripts/obs_bucket_config.py`.
- [ ] Read-only queries for ACL, bucket policy, and versioning status work (`get-acl`, `get-policy`, `get-versioning`).
- [ ] Every mutating operation (`set-*`, `delete-*`) refuses to run without `--yes` (exit 2).
- [ ] `set-acl`, `set-policy`, `set-versioning`, and all lifecycle operations are refused with exit 2 and a message pointing to the responsible skill/console.
- [ ] `set-logging` grants the `LogDelivery` group `WRITE` + `READ_ACP` on the target bucket before enabling logging.
- [ ] Credentials are read only from env vars or `--config` JSON; no AK/SK hardcoded anywhere in the skill.
- [ ] Endpoint is configurable (public cloud `obs.{region}.myhuaweicloud.com` and HCSO intranet endpoints both work).

## Non-Functional

- [ ] SKILL.md frontmatter parses as valid YAML (name, description with triggers, ≤5 tags, no version field).
- [ ] SKILL.md ≤ 500 lines; skill total files ≤ 30; total size ≤ 40 MB.
- [ ] All file extensions in the allowlist (.md, .py, .sh, .json).
- [ ] `scripts/ensure_cli.sh` present (quality-CLI integration).
- [ ] References use kebab-case filenames.

## Verification

- [ ] Test matrix in `references/verification-method.md` executed against a disposable test bucket; mutating cases pass with `--yes`, negative cases (N01–N06) exit 3 as designed.
- [ ] Test bucket and any temporary resources are cleaned up after testing.