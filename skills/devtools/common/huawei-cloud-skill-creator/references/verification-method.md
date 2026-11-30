# Verification Method — Huawei Cloud Skill Creator v2

## Phase-by-Phase Verification

### Phase 1 Verification

```bash
# Verify phase-1-summary.json exists and contains confirmed requirements
test -f phase-1-summary.json && echo "✅ Phase 1 complete" || echo "❌ Phase 1 not done"
```

### Phase 2 Verification

```bash
# Verify CLI availability
hcloud ECS ListFlavors --cli-region=cn-north-4 --limit=1

# Verify SDK availability
python3 -c "from huaweicloudsdkbss.v2 import BssClient; print('SDK OK')"

# Verify phase-2-summary.json
test -f phase-2-summary.json && echo "✅ Phase 2 complete" || echo "❌ Phase 2 not done"
```

### Phase 3 Verification

```bash
# Validate generated skill structure
bash scripts/validate-skill.sh -s {skill-path}

# Verify required files exist (SKILL.md mandatory; references recommended)
for f in SKILL.md; do
  test -f "{skill-path}/$f" && echo "✅ $f" || echo "❌ $f"
done
# Recommended references (not mandatory)
for f in references/iam-policies.md references/cli-installation-guide.md; do
  test -f "{skill-path}/$f" && echo "✅ $f (recommended)" || echo "⚠️ $f missing (recommended)"
done
```

### Phase 4 Verification

```bash
# Run test cases
bash scripts/test-cli-commands.sh -s {skill-path} -e {cli|sdk|api}
```

**Test evidence is retained as a JSON summary, never as test source.** Test cases and per-case
results live in `templates/test-vars.json` (`{"test_cases": [...]}`) plus the phase-4/5 summaries.
Do **not** create `tests/`, `test/`, `test_*.py` or `*_test.py`: they are not part of the delivered
package, must not be committed, and Phase 6 removes them (`cleaned_test_artifacts`).
`validate-skill.sh` reports any test tree as WARN.

### Phase 5 Verification

```bash
# Resource lifecycle test
# Create → Verify → Query → Destroy → Confirm
```

### Phase 6 Verification

```bash
# Six-phase completeness check
for i in 1 2 3 4 5 6; do
  test -f "phase-${i}-summary.json" && echo "✅ Phase ${i}" || echo "❌ Phase ${i} MISSING"
done

# Delivered package must not contain a test tree (empty output = compliant)
find {skill-path} \( -type d \( -name tests -o -name test \) -o -type f \( -name 'test_*.py' -o -name '*_test.py' \) \)
```

## CLI→SDK→API Fallback

| Level | Method | Command |
| ------- | -------- | --------- |
| 1st | CLI | `hcloud {Service} {Operation} --cli-region={region}` |
| 2nd | SDK | `python3 -c "from huaweicloudsdk... import ..."` |
| 3rd | API | `curl -X {METHOD} {user-provided-endpoint}` |

## Environment Variables for AK/SK

Priority order:

1. `HUAWEI_ACCESS_KEY` / `HUAWEI_SECRET_KEY`
2. `HWC_AK` / `HWC_SK`
3. Prompt user for input
