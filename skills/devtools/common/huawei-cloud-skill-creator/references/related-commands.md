# Related Commands — Huawei Cloud Skill Creator v2

## CLI Commands

```bash
# Validate a skill (any skill dir may be passed to -s)
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/validate-skill.sh" -s "$SKILL_DIR"   # -s takes the skill dir to validate

# Test a skill's commands
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/test-cli-commands.sh" -s "$SKILL_DIR" -e cli   # CLI priority → SDK fallback → API fallback
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/test-cli-commands.sh" -s "$SKILL_DIR" -e sdk   # SDK mode (SDK import probe + SDK fallback)
d="$(find . -maxdepth 6 -type d -name huawei-cloud-skill-creator -print -quit)"; SKILL_DIR="$(cd "${d:-.}" && pwd)"; bash "$SKILL_DIR/scripts/test-cli-commands.sh" -s "$SKILL_DIR" -e api   # API mode (curl, requires AK/SK)

# A delivered package has no templates/test-vars.json: the test script degrades gracefully
# (INFO notice + SKIP record + exit 0, not FATAL). Re-run Phase 4 to regenerate cases.
# Before committing / opening the PR, reject staged test artifacts:
git diff --cached --name-only --diff-filter=ACMR | grep -E '(^|/)templates/test-var\.json$|(^|/)templates/test-vars\.json$|(^|/)(tests?)(/|$)'
```

## SDK Methods

```python
# Check SDK availability
from huaweicloudsdkbss.v2 import BssClient
```

## Dataflow Diagram

Phase 3 writes the Mermaid dataflow content directly to `references/dataflow-diagram.md`; no separate generation script is required.

## Phase Summary Helpers

```bash
# Check all phase summaries
for i in 1 2 3 4 5 6; do
  if [ -f "phase-${i}-summary.json" ]; then
    echo "✅ Phase $i: $(cat phase-${i}-summary.json | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('summary',''))" 2>/dev/null)"
  else
    echo "❌ Phase $i: not completed"
  fi
done
```

## hcloud CLI Service Check

```bash
# Check if a service is supported (template; replace {service_name} before running)
# hcloud --help | grep -i "{service_name}"

# List all available services
python3 -c "
import json, os
with open(os.path.expanduser('~/.hcloud/metaRepo/services_en.json')) as f:
    data = json.load(f)
for item in data.get('items', []):
    s = item.get('Service', {})
    print(f\"{s.get('Text',''):20} {s.get('Description','')}\")
"
```
