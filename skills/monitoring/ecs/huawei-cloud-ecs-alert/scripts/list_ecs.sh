#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Query ECS Instance List
# Function: query and list ECS instances, filter by name, output table / json / ids
#
# Usage:
#   ./scripts/list_ecs.sh                       # all instances, table output
#   ./scripts/list_ecs.sh --name web            # filter by name
#   ./scripts/list_ecs.sh --format json         # raw JSON
#   ./scripts/list_ecs.sh --format ids          # instance IDs only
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

usage() {
    echo "Usage: $SCRIPT_NAME [options]"
    echo ""
    echo "Options:"
    echo "  --name, -n NAME      Filter ECS by name (substring match)"
    echo "  --format, -f FORMAT  Output format: table (default), json, ids"
    echo "  --region, -r REGION  Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h           Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME"
    echo "  ./scripts/$SCRIPT_NAME --name web"
    echo "  ./scripts/$SCRIPT_NAME --format json > ecs.json"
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
    echo "Querying ECS instances..." >&2
    echo "  Region: $REGION" >&2
    if [ -n "$NAME_FILTER" ]; then
        echo "  Filter: name contains '$NAME_FILTER'" >&2
    fi
    echo "" >&2

    local result
    if [ -n "$NAME_FILTER" ]; then
        if ! result=$(hcloud_run "ECS ListServersDetails" hcloud ECS ListServersDetails \
                --cli-region="$REGION" --limit=100 --name="$NAME_FILTER"); then
            echo "Error: failed to query ECS instances (see the hcloud error above)." >&2
            exit 1
        fi
    else
        if ! result=$(hcloud_run "ECS ListServersDetails" hcloud ECS ListServersDetails \
                --cli-region="$REGION" --limit=100); then
            echo "Error: failed to query ECS instances (see the hcloud error above)." >&2
            exit 1
        fi
    fi

    if [ -z "$result" ]; then
        echo "Error: hcloud returned an empty response for ECS ListServersDetails." >&2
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
    tf="$(mktemp "${TMPDIR:-/tmp}/ecs-XXXXXX")"
    printf '%s' "$result" > "$tf"
    python3 - "$OUTPUT_FORMAT" "$tf" <<'PY'
import json
import sys

fmt = sys.argv[1]
raw = open(sys.argv[2], encoding="utf-8").read()
try:
    data = json.loads(raw)
except json.JSONDecodeError as exc:
    print(f"Error: cannot parse the ECS response as JSON: {exc}", file=sys.stderr)
    print(f"  Response: {raw[:300]}", file=sys.stderr)
    sys.exit(1)

servers = data.get("servers", []) if isinstance(data, dict) else []
if fmt == "ids":
    for server in servers:
        server_id = server.get("id")
        if server_id:
            print(server_id)
    sys.exit(0)

print("================================================================================")
print("ECS Instance List")
print("================================================================================")
print("")
if not servers:
    print("No ECS instances found")
    sys.exit(0)

print(f"Found {len(servers)} ECS instance(s)")
print("")
print(f'{"ID":<40} {"Name":<25} {"Status":<12} {"Flavor":<20} {"IP Address":<18}')
print("-" * 115)
for server in servers:
    server_id = str(server.get("id", "N/A"))[:36]
    name = str(server.get("name", "N/A"))[:22]
    status = str(server.get("status", "N/A"))
    flavor = str((server.get("flavor") or {}).get("name", "N/A"))[:17]
    ip = "N/A"
    for _, addr_list in (server.get("addresses") or {}).items():
        if addr_list:
            ip = str(addr_list[0].get("addr", "N/A"))[:15]
            break
    print(f"{server_id:<40} {name:<25} {status:<12} {flavor:<20} {ip:<18}")
print("")
print("Query complete")
PY
    rm -f "$tf"
}

main