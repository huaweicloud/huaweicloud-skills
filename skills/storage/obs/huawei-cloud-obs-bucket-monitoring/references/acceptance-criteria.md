# Acceptance Criteria

## Skill package

- [ ] `SKILL.md` exists at the skill root, ≤ 500 lines, valid YAML frontmatter (name, description, tags ≤ 5, no version field)
- [ ] Directory contains `references/`, `scripts/`, `templates/`
- [ ] `scripts/ensure_cli.sh` present (quality-CLI integration)
- [ ] All files have allowlisted extensions; total ≤ 30 files; total size ≤ 40 MB
- [ ] No hardcoded AK/SK anywhere (grep clean)
- [ ] No fabricated API paths — every REST path traced to SDK `_http_info` or official docs

## Feature acceptance

| # | Feature | Acceptance criterion |
|---|---------|---------------------|
| F1 | CES metrics | Script returns datapoints for 5 SYS.OBS metrics; `ces.0047` means missing project_id (fixed via `HW_PROJECT_ID` / IAM lookup), not an environment limitation; 404 `APIGW.0101` on intranet recorded as environment limitation |
| F2 | Log config query | Returns `logging_enabled` + target bucket/prefix for any existing bucket |
| F3 | Log config set | Refuses without `--confirm`; with confirmation, sets config verifiable via F2 |
| F4 | CTS traces | Returns OBS system/data traces for the time window |
| F5 | Alarm rules | Returns SYS.OBS alarm rules list (empty list acceptable) |
| F6 | Remote-IP analysis | Downloads log objects, reports top IPs with counts/error rates; tolerates unparsable lines |
| F7 | LTS provisioning | LTS group/stream/template created via SDK; manual EG/FunctionGraph steps clearly documented |
| F8 | LTS search | Returns logs when the F7 pipeline exists; clear dependency error otherwise |

## Behavioral acceptance

- [ ] Mutating operations (F3, F7 LTS creation) prompt for user confirmation
- [ ] ⚠️ partial-automation features state their execution boundary and prerequisites in SKILL.md
- [ ] Environment limitations are reported honestly (CES v1 intranet APIGW.0101, public-endpoint unreachability) without endpoint guessing; `ces.0047` is treated as a missing-project_id config error, not a limitation
- [ ] Credentials only from env vars; never echoed or logged

## Test evidence

- [ ] `templates/test-vars.json` covers all testable features
- [ ] Test report records PASS items and environment-limitation items separately
- [ ] Temporary test resources (buckets) are created and deleted in the test report
