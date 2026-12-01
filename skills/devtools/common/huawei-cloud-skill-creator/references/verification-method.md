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
# Validate skill structure from the repo root or the skill dir
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/validate-skill.sh" -s "$SKILL_DIR"   # -s takes the skill dir to validate

# Verify required files exist (SKILL.md mandatory; references recommended)
for f in SKILL.md; do
  test -f "$f" && echo "✅ $f" || echo "❌ $f"
done
# Recommended references (not mandatory)
for f in references/iam-policies.md references/cli-installation-guide.md; do
  test -f "$f" && echo "✅ $f (recommended)" || echo "⚠️ $f missing (recommended)"
done
```

### Phase 4 Verification

```bash
# Run test cases
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/test-cli-commands.sh" -s "$SKILL_DIR" -e cli   # CLI priority → SDK fallback → API fallback
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/test-cli-commands.sh" -s "$SKILL_DIR" -e sdk   # SDK mode (SDK import probe + SDK fallback)
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/test-cli-commands.sh" -s "$SKILL_DIR" -e api   # API mode (curl, requires AK/SK)
```

**Test evidence is retained as a JSON summary, never as test source.** Test cases and per-case
results live in `templates/test-vars.json` (`{"test_cases": [...]}`) plus the phase-4/5 summaries.
Do **not** create `tests/`, `test/`, `test_*.py` or `*_test.py`: they are not part of the delivered
package, must not be committed, and Phase 6 removes them (`cleaned_test_artifacts`).
`validate-skill.sh` reports any test tree as WARN.

A delivered package carries no `templates/test-vars.json`: running the commands above against such
a package prints an INFO degrade notice, records the missing case as SKIP, and exits 0 (not FATAL).
Re-run Phase 4 to regenerate the cases when real execution is needed.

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

# Delivered package must not contain a test tree (run inside the skill directory; empty output = compliant)
find . \( -type d \( -name tests -o -name test \) -o -type f \( -name 'test_*.py' -o -name '*_test.py' \) \)

# Pre-commit / pre-PR staged check: no transient test artifact may be staged (empty output = clean)
git diff --cached --name-only --diff-filter=ACMR | grep -E '(^|/)templates/test-var\.json$|(^|/)templates/test-vars\.json$|(^|/)(tests?)(/|$)'
# Any hit → git rm --cached -- <path>, then re-run this check before committing/opening the PR.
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
