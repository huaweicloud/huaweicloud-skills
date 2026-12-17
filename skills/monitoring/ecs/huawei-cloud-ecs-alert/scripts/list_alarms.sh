#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Query CES Alarm Rule List
# Function: query and list alarm rules (CES ListAlarmRules), filter by name, output table / json / ids
#
# Usage:
#   ./scripts/list_alarms.sh                    # all alarm rules
#   ./scripts/list_alarms.sh --name ECS         # filter by name
#   ./scripts/list_alarms.sh --format json      # raw JSON
#   ./scripts/list_alarms.sh --format ids       # alarm IDs only
#
# Exit codes: 0 success / 1 runtime failure (hcloud or response parsing) / 2 usage error

set -e

# ============================================================================
# Shared helpers: region default, hcloud error surfacing, argument validation
# ============================================================================
source "$(dirname "${BASH_SOURCE[0]}")/_env_compat.sh"
# ============================================================================

SCRIPT_NAME="$(basename "$0")"
NAME_FILTER=""
OUTPUT_FORMAT="table"
REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"
PAGE_SIZE=100

usage() {
    echo "Usage: $SCRIPT_NAME [options]"
    echo ""
    echo "Options:"
    echo "  --name, -n NAME      Filter alarms by name (substring match)"
    echo "  --format, -f FORMAT  Output format: table (default), json, ids"
    echo "  --region, -r REGION  Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h           Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME"
    echo "  ./scripts/$SCRIPT_NAME --name ECS --format json > alarms.json"
}

_normalize_args "$@"
set -- "${_NORMALIZED_ARGS[@]}"

while [ $# -gt 0 ]; do
    case $1 in
        --name|-n)
            require_value "$1" "${2:-}"
            NAME_FILTER="$2"
            shift 2
            ;;
        --format|-f)
            require_value "$1" "${2:-}"
            OUTPUT_FORMAT="$2"
            shift 2
            ;;
        --region|-r)
            require_value "$1" "${2:-}"
            REGION="$2"
            shift 2
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            reject_unknown "$1"
            ;;
    esac
done

case "$OUTPUT_FORMAT" in
    table|json|ids) ;;
    *)
        echo "Error: unsupported --format value '$OUTPUT_FORMAT' (expected: table, json, ids)" >&2
        exit 2
        ;;
esac

if ! command -v hcloud >/dev/null 2>&1; then
    echo "Error: hcloud command not found." >&2
    echo "  Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md." >&2
    exit 1
fi

main() {
    echo "Querying alarm rules..." >&2
    echo "  Region: $REGION" >&2
    if [ -n "$NAME_FILTER" ]; then
        echo "  Filter: name contains '$NAME_FILTER'" >&2
    fi
    echo "" >&2

    local result
    if [ -n "$NAME_FILTER" ]; then
        if ! result=$(hcloud_run "CES ListAlarmRules" hcloud CES ListAlarmRules \
                --cli-region="$REGION" --limit="$PAGE_SIZE" --name="$NAME_FILTER"); then
            echo "Error: failed to query alarm rules (see the hcloud error above)." >&2
            exit 1
        fi
    else
        if ! result=$(hcloud_run "CES ListAlarmRules" hcloud CES ListAlarmRules \
                --cli-region="$REGION" --limit="$PAGE_SIZE"); then
            echo "Error: failed to query alarm rules (see the hcloud error above)." >&2
            exit 1
        fi
    fi

    if [ -z "$result" ]; then
        echo "Error: hcloud returned an empty response for CES ListAlarmRules." >&2
        echo "  Check the region ($REGION) and the credentials ('hcloud configure list')." >&2
        exit 1
    fi

    if [ "$OUTPUT_FORMAT" = "json" ]; then
        if ! printf '%s' "$result" | python3 -c 'import json,sys; json.load(sys.stdin)' 2>/dev/null; then
            echo "Error: hcloud response is not valid JSON." >&2
            printf '  Response: %s\n' "$(printf '%s' "$result" | head -c 300)" >&2
            exit 1
        fi
        printf '%s\n' "$result"
        return 0
    fi

    local tf
    tf="$(mktemp "${TMPDIR:-/tmp}/alarms-XXXXXX")"
    printf '%s' "$result" > "$tf"
    python3 - "$OUTPUT_FORMAT" "$tf" <<'PY'
import json
import sys

fmt = sys.argv[1]
raw = open(sys.argv[2], encoding="utf-8").read()
try:
    data = json.loads(raw)
except json.JSONDecodeError as exc:
    print(f"Error: cannot parse the alarm response as JSON: {exc}", file=sys.stderr)
    print(f"  Response: {raw[:300]}", file=sys.stderr)
    sys.exit(1)

alarms = data.get("alarms", []) if isinstance(data, dict) else []
if fmt == "ids":
    for alarm in alarms:
        alarm_id = alarm.get("alarm_id")
        if alarm_id:
            print(alarm_id)
    sys.exit(0)

print("================================================================================")
print("CES Alarm Rule List")
print("================================================================================")
print("")
if not alarms:
    print("No alarm rules found")
    sys.exit(0)

print(f"Found {len(alarms)} alarm rule(s)")
print("")
print(f'{"ID":<40} {"Name":<35} {"Metric":<20} {"Level":<6} {"Status":<10}')
print("-" * 115)
for alarm in alarms:
    alarm_id = str(alarm.get("alarm_id", "N/A"))
    if len(alarm_id) > 36:
        alarm_id = alarm_id[:33] + "..."
    # ListAlarmRules (v2) response fields: name / enabled / policies[].metric_name / policies[].level
    name = str(alarm.get("name", "N/A"))[:30]
    policies = alarm.get("policies") or []
    metric = str(policies[0].get("metric_name", "N/A")) if policies else "N/A"
    level = str(policies[0].get("level", "N/A")) if policies else "N/A"
    status_str = "Enabled" if alarm.get("enabled") else "Disabled"
    print(f"{alarm_id:<40} {name:<35} {metric:<20} {level:<6} {status_str:<10}")
print("")
print("Query complete")
PY
    rm -f "$tf"
}

main