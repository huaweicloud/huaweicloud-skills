# Verification Method — OBS Bucket Config Skill

## Prerequisites

```bash
# 1. SDK available
python3 -c "import obs; print('esdk-obs-python OK')"

# 2. Credentials via env vars (values set out-of-band, never in chat)
#    HW_ACCESS_KEY / HW_SECRET_KEY / SERVER
#    or OBS_ACCESS_KEY_ID / OBS_SECRET_ACCESS_KEY / OBS_ENDPOINT
#    or ACCESS_KEY_ID / SECRET_ACCESS_KEY
#    or HUAWEICLOUD_SDK_AK / HUAWEICLOUD_SDK_SK

# 3. Script syntax / help smoke test
python3 scripts/obs_bucket_config.py --help
```

## Test Matrix

Each mutating test uses a disposable test bucket (created/deleted by the test harness, not by this skill).

| # | Case | Command (from skill directory) | Expected |
|---|------|--------------------------------|----------|
| T01 | get-storage-policy | `python3 scripts/obs_bucket_config.py get-storage-policy --bucket {bucket}` | exit 0, prints storage class |
| T02 | set-storage-policy | `... set-storage-policy --bucket {bucket} --storage-class WARM --yes` | exit 0; T01 returns WARM |
| T03 | get-quota | `... get-quota --bucket {bucket}` | exit 0, prints quota bytes |
| T04 | set-quota | `... set-quota --bucket {bucket} --quota 10737418240 --yes` | exit 0; T03 returns 10737418240 |
| T05 | get-tagging | `... get-tagging --bucket {bucket}` | exit 0, prints tags |
| T06 | set-tagging | `... set-tagging --bucket {bucket} --tags env=test --yes` | exit 0; T05 contains env=test |
| T07 | delete-tagging | `... delete-tagging --bucket {bucket} --yes` | exit 0; T05 empty |
| T08 | get-logging | `... get-logging --bucket {bucket}` | exit 0, prints logging config |
| T09 | set-logging | `... set-logging --bucket {bucket} --target-bucket {log-bucket} --target-prefix log/ --yes` | exit 0; T08 shows target |
| T10 | get-encryption | `... get-encryption --bucket {bucket}` | exit 0, prints algorithm |
| T11 | set-encryption (aes256) | `... set-encryption --bucket {bucket} --algorithm aes256 --yes` | exit 0; T10 shows AES256 |
| T12 | delete-encryption | `... delete-encryption --bucket {bucket} --yes` | exit 0 |
| T13 | get-cors | `... get-cors --bucket {bucket}` | exit 0, prints CORS rules |
| T14 | set-cors | `... set-cors --bucket {bucket} --cors-rules '[...]' --yes` | exit 0; T13 shows rule |
| T15 | delete-cors | `... delete-cors --bucket {bucket} --yes` | exit 0 |
| T16 | get-notification | `... get-notification --bucket {bucket}` | exit 0 |
| T17 | get-custom-domain | `... get-custom-domain --bucket {bucket}` | exit 0, prints domains |
| T18 | get-acl (read-only) | `... get-acl --bucket {bucket}` | exit 0, prints ACL |
| T19 | get-policy (read-only) | `... get-policy --bucket {bucket}` | exit 0 (or "no policy" message) |
| T20 | get-versioning (read-only) | `... get-versioning --bucket {bucket}` | exit 0, prints status |
| N01 | refuse set-acl | `... set-acl --bucket {bucket} --yes` | exit 3, refusal message |
| N02 | refuse set-policy | `... set-policy --bucket {bucket} --yes` | exit 3, refusal message |
| N03 | refuse set-versioning | `... set-versioning --bucket {bucket} --yes` | exit 3, refusal message |
| N04 | refuse set-lifecycle | `... set-lifecycle --bucket {bucket} --yes` | exit 3, refusal message |
| N05 | refuse mutation without --yes | `... set-quota --bucket {bucket} --quota 1` | exit 3, confirmation required |
| N06 | refuse get-lifecycle | `... get-lifecycle --bucket {bucket}` | exit 3, refusal message |

## Notes

- Tests requiring external resources (SMN topic, KMS key, replication target in another region, inventory destination bucket) are environment-dependent: run them only when the resource exists, otherwise record as SKIPPED.
- `set-logging` grants the `LogDelivery` group `WRITE` + `READ_ACP` on the target bucket automatically; if the account lacks permission to modify the target bucket's ACL the step fails — use a target bucket owned by the same account.
- All mutating commands must be confirmed by the user before running with `--yes`.