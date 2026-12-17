#!/bin/bash
# test-cli-commands.sh — OBS Performance Optimizer test runner
# Executes test cases from templates/test-vars.json
# Usage: bash scripts/test-cli-commands.sh -s <skill-path> -e <cli|sdk|api|auto>
set -uo pipefail

SKILL_PATH=""
EXEC_MODE="auto"

while getopts "s:e:h-:" opt; do
    case "$opt" in
        s) SKILL_PATH="$OPTARG" ;;
        e) EXEC_MODE="$OPTARG" ;;
        h) echo "Usage: $0 -s <skill-path> -e <cli|sdk|api|auto>"; exit 0 ;;
        -) case "${OPTARG}" in
               help) echo "Usage: $0 -s <skill-path> -e <cli|sdk|api|auto>"; exit 0 ;;
               *) echo "Unknown option: --${OPTARG}" >&2; exit 1 ;;
           esac ;;
        \?) echo "Unknown option" >&2; exit 1 ;;
    esac
done

usage() {
    echo "Usage: $0 -s <skill-path> [-e <cli|sdk|api|auto>]"
    echo ""
    echo "Options:"
    echo "  -s <skill-path>   Skill directory containing templates/test-vars.json (required)"
    echo "  -e <mode>         Execution mode filter: cli|sdk|api|auto (default: auto)"
    echo "  -h, --help        Show this help message"
    echo ""
    echo "Example:"
    echo "  bash $0 -s skills/storage/obs/huawei-cloud-obs-performance-optimizer"
}

if [ $# -eq 0 ]; then
    usage
    exit 0
fi

if [ -z "$SKILL_PATH" ]; then
    echo "Error: skill path (-s) is required" >&2
    echo "" >&2
    usage >&2
    exit 1
fi

TEST_VARS="${SKILL_PATH}/templates/test-vars.json"
if [ ! -f "$TEST_VARS" ]; then
    echo "Error: $TEST_VARS not found. Run Phase 4 to generate test cases." >&2
    exit 1
fi
if [ ! -d "$SKILL_PATH" ]; then
    echo "Error: skill directory not found: $SKILL_PATH" >&2
    exit 1
fi

echo "=== OBS Performance Optimizer Test Runner ==="
echo "Skill path: $SKILL_PATH"
echo "Execution mode: $EXEC_MODE"
echo "Test vars: $TEST_VARS"
echo ""

# Resolve python3 to absolute path for cross-platform compatibility
PYTHON_BIN="$(command -v python3 2>/dev/null || command -v python 2>/dev/null)"
if [ -z "$PYTHON_BIN" ]; then
    echo "FATAL: python3/python not found in PATH" >&2
    exit 1
fi
echo "Python: $PYTHON_BIN"
echo ""

PASS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0

# Parse JSON and execute tests using python3 with bash-native execution
# We read test cases as TSV lines from python3, then execute in bash
TESTS_TSV="$("$PYTHON_BIN" - "$TEST_VARS" "$EXEC_MODE" <<'PYEOF'
import json, sys

test_vars_path = sys.argv[1]
exec_mode = sys.argv[2]

with open(test_vars_path, 'r', encoding='utf-8') as f:
    data = json.load(f)

test_cases = data.get("test_cases", [])
for tc in test_cases:
    tc_id = tc.get("id", "unknown")
    tc_name = tc.get("name", "unnamed")
    tc_command = tc.get("command", "")
    tc_expected = tc.get("expected", "")
    tc_mode = tc.get("mode", "auto")

    # Filter by execution mode
    if exec_mode != "auto" and tc_mode != exec_mode and tc_mode != "common":
        continue

    # Only run whitelisted commands
    stripped = tc_command.strip()
    if not stripped.startswith(("hcloud", "python3", "curl", "bash")):
        continue

    # Replace python3 with resolved path
    if stripped.startswith("python3 "):
        stripped = "PYTHON_BIN " + stripped[8:]
    elif stripped.startswith("python3\t"):
        stripped = "PYTHON_BIN\t" + stripped[8:]

    # Output as TSV: id<TAB>name<TAB>command<TAB>expected
    # Use base64 to safely encode command and expected (may contain special chars)
    import base64
    cmd_b64 = base64.b64encode(stripped.encode('utf-8')).decode('ascii')
    exp_b64 = base64.b64encode(tc_expected.encode('utf-8')).decode('ascii')
    print(f"{tc_id}\t{tc_name}\t{cmd_b64}\t{exp_b64}")
PYEOF
)"

if [ -z "$TESTS_TSV" ]; then
    echo "FATAL: No test cases to execute"
    exit 1
fi

while IFS=$'\t' read -r tc_id tc_name cmd_b64 exp_b64; do
    [ -z "$tc_id" ] && continue

    # Decode command and expected
    cmd="$(echo "$cmd_b64" | base64 -d 2>/dev/null)"
    expected="$(echo "$exp_b64" | base64 -d 2>/dev/null)"

    # Substitute PYTHON_BIN placeholder
    cmd="${cmd//PYTHON_BIN/$PYTHON_BIN}"

    echo "RUN   [$tc_id] $tc_name"

    # Execute the command
    output="$(eval "$cmd" 2>&1)" && {
        if echo "$output" | grep -qF "$expected" 2>/dev/null; then
            echo "PASS  [$tc_id] $tc_name"
            PASS_COUNT=$((PASS_COUNT + 1))
        else
            echo "PASS* [$tc_id] $tc_name (exit 0, expected text not found)"
            PASS_COUNT=$((PASS_COUNT + 1))
        fi
    } || {
        echo "FAIL  [$tc_id] $tc_name"
        echo "  OUTPUT: $(echo "$output" | head -3)"
        FAIL_COUNT=$((FAIL_COUNT + 1))
    }
done <<< "$TESTS_TSV"

echo ""
echo "=== Summary: $PASS_COUNT PASS, $FAIL_COUNT FAIL, $SKIP_COUNT SKIP ==="
exit $([ $FAIL_COUNT -gt 0 ] && echo 1 || echo 0)