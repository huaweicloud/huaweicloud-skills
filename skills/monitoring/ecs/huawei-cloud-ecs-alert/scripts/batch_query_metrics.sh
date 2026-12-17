#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Batch Query Monitoring Metrics
# Function: query CES data for one or more ECS instances (CPU / memory / disk / network)
#
# Usage:
#   ./scripts/batch_query_metrics.sh --ecs-ids ecs-001 --metric cpu_util --period 1h
#   ./scripts/batch_query_metrics.sh --ecs-ids ecs-001,ecs-002 --metric cpu_util --period 24h --format csv
#   ./scripts/batch_query_metrics.sh --ecs-ids ecs-001 --metric mem_usedPercent --format json > metrics.json
#
# Exit codes: 0 success / 1 runtime failure (hcloud or response parsing) / 2 usage error

set -e

# ============================================================================
# Shared helpers: region default, hcloud error surfacing, argument validation
# ============================================================================
source "$(dirname "${BASH_SOURCE[0]}")/_env_compat.sh"
# ============================================================================

SCRIPT_NAME="$(basename "$0")"
ECS_IDS=""
METRIC=""
PERIOD="1h"
OUTPUT_FORMAT="table"
REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"

usage() {
    echo "Usage: $SCRIPT_NAME [options]"
    echo ""
    echo "Options:"
    echo "  --ecs-ids, -i IDS     Comma-separated ECS instance IDs (required)"
    echo "  --metric, -m METRIC   Metric name (required)"
    echo "  --period, -p PERIOD   Time window: 1h, 24h, 7d, 30d (default: 1h)"
    echo "  --format, -f FORMAT   Output format: table (default), json, csv"
    echo "  --region, -r REGION   Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h            Show this help message"
    echo ""
    echo "Common metrics:"
    echo "  cpu_util         CPU utilization (%)            namespace SYS.ECS"
    echo "  disk_util_inband Disk in-band utilization (%)    namespace SYS.ECS"
    echo "  net_bitRecv      Inbound traffic (Kbit/s)        namespace SYS.ECS"
    echo "  net_bitSent      Outbound traffic (Kbit/s)       namespace SYS.ECS"
    echo "  mem_usedPercent  Memory usage (%)                namespace AGT.ECS (Agent required)"
    echo "  disk_usedPercent Disk usage (%)                  namespace AGT.ECS (Agent required)"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME --ecs-ids ecs-001 --metric cpu_util --period 1h"
    echo "  ./scripts/$SCRIPT_NAME --ecs-ids ecs-001,ecs-002 --metric cpu_util --format json > metrics.json"
}

_normalize_args "$@"
set -- "${_NORMALIZED_ARGS[@]}"

while [ $# -gt 0 ]; do
    case $1 in
        --ecs-ids|-i)
            require_value "$1" "${2:-}"
            ECS_IDS="$2"
            shift 2
            ;;
        --metric|-m)
            require_value "$1" "${2:-}"
            METRIC="$2"
            shift 2
            ;;
        --period|-p)
            require_value "$1" "${2:-}"
            PERIOD="$2"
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

if [ -z "$ECS_IDS" ]; then
    echo "Error: --ecs-ids is required (comma-separated instance IDs)" >&2
    echo "Run '$0 --help' for usage." >&2
    exit 2
fi

if [ -z "$METRIC" ]; then
    echo "Error: --metric is required" >&2
    echo "Run '$0 --help' for usage." >&2
    exit 2
fi

case "$OUTPUT_FORMAT" in
    table|json|csv) ;;
    *)
        echo "Error: unsupported --format value '$OUTPUT_FORMAT' (expected: table, json, csv)" >&2
        exit 2
        ;;
esac

case "$PERIOD" in
    1h|24h|7d|30d) ;;
    *)
        echo "Error: unsupported --period value '$PERIOD' (expected: 1h, 24h, 7d, 30d)" >&2
        exit 2
        ;;
esac

if ! command -v hcloud >/dev/null 2>&1; then
    echo "Error: hcloud command not found." >&2
    echo "  Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md." >&2
    exit 1
fi

# Seconds to subtract from "now" for the requested window
period_seconds() {
    case "$1" in
        1h)  echo 3600 ;;
        24h) echo 86400 ;;
        7d)  echo 604800 ;;
        30d) echo 2592000 ;;
        *)   echo 3600 ;;
    esac
}

# CES ShowMetricData requires epoch MILLISECONDS
query_metric() {
    local ecs_id="$1"
    local metric="$2"
    local from_ms="$3"
    local to_ms="$4"
    local region="$5"
    local namespace="SYS.ECS"

    case "$metric" in
        mem_*|disk_usedPercent) namespace="AGT.ECS" ;;
    esac

    hcloud_run "CES ShowMetricData" hcloud CES ShowMetricData \
        --cli-region="$region" \
        --namespace="$namespace" \
        --metric_name="$metric" \
        --dim.0="instance_id,$ecs_id" \
        --period=300 \
        --filter=average \
        --from="$from_ms" \
        --to="$to_ms"
}

main() {
    echo "Batch querying monitoring data..." >&2
    echo "  Region: $REGION" >&2
    echo "  Metric: $METRIC" >&2
    echo "  Time range: $PERIOD" >&2
    echo "" >&2

    local now_s from_s to_ms from_ms
    now_s=$(date +%s)
    from_s=$((now_s - $(period_seconds "$PERIOD")))
    to_ms=$((now_s * 1000))
    from_ms=$((from_s * 1000))

    IFS=',' read -ra IDS <<< "$ECS_IDS"

    local -a ORDER=()
    local -A RESULTS=()
    local -a FAILED=()
    local ecs_id data

    for ecs_id in "${IDS[@]}"; do
        ecs_id="$(printf '%s' "$ecs_id" | tr -d '[:space:]')"
        [ -n "$ecs_id" ] || continue
        echo "Querying ECS: $ecs_id" >&2
        ORDER+=("$ecs_id")
        if data=$(query_metric "$ecs_id" "$METRIC" "$from_ms" "$to_ms" "$REGION"); then
            if [ -z "$data" ]; then
                echo "  Warning: empty response for $ecs_id" >&2
                FAILED+=("$ecs_id")
                data="{}"
            fi
            RESULTS["$ecs_id"]="$data"
        else
            echo "  Error: metric query failed for $ecs_id (see the hcloud error above)" >&2
            FAILED+=("$ecs_id")
        fi
    done

    if [ "${#ORDER[@]}" -eq 0 ]; then
        echo "Error: --ecs-ids did not contain any instance ID" >&2
        exit 2
    fi

    echo "" >&2

    case "$OUTPUT_FORMAT" in
        json)
            local first=true
            echo "{"
            for ecs_id in "${ORDER[@]}"; do
                [ "$first" = true ] || echo ","
                first=false
                printf '  "%s": %s' "$ecs_id" "${RESULTS[$ecs_id]:-{\}}"
            done
            echo ""
            echo "}"
            ;;
        csv)
            echo "ecs_id,timestamp,value"
            for ecs_id in "${ORDER[@]}"; do
                local tf
                tf="$(mktemp "${TMPDIR:-/tmp}/metrics-XXXXXX")"
                printf '%s' "${RESULTS[$ecs_id]:-{\}}" > "$tf"
                python3 - "$ecs_id" "$tf" <<'PY'
import json
import sys

ecs_id = sys.argv[1]
raw = open(sys.argv[2], encoding="utf-8").read()
try:
    data = json.loads(raw)
except json.JSONDecodeError:
    sys.exit(0)
for dp in data.get("datapoints", []) or []:
    print(f"{ecs_id},{dp.get('timestamp', '')},{dp.get('average', '')}")
PY
                rm -f "$tf"
            done
            ;;
        table)
            echo "================================================================================"
            echo "Monitoring Data Query Results"
            echo "================================================================================"
            echo ""
            for ecs_id in "${ORDER[@]}"; do
                echo "ECS: $ecs_id"
                local tf
                tf="$(mktemp "${TMPDIR:-/tmp}/metrics-XXXXXX")"
                printf '%s' "${RESULTS[$ecs_id]:-{\}}" > "$tf"
                python3 - "$tf" <<'PY'
import json
import sys

raw = open(sys.argv[1], encoding="utf-8").read()
try:
    data = json.loads(raw)
except json.JSONDecodeError:
    print("  Error: the response is not valid JSON")
    sys.exit(0)

points = data.get("datapoints", []) or []
if not points:
    print("  No data available (no data in the window, metric not collected, or wrong instance ID)")
else:
    values = [dp.get("average") for dp in points if dp.get("average") is not None]
    print(f"  Data points: {len(points)}")
    if values:
        print(f"  Average: {sum(values) / len(values):.2f}")
        print(f"  Maximum: {max(values):.2f}")
        print(f"  Minimum: {min(values):.2f}")
    else:
        print("  Average / Max / Min: n/a")
PY
                rm -f "$tf"
                echo ""
            done
            ;;
    esac

    if [ "${#FAILED[@]}" -gt 0 ]; then
        echo "Error: ${#FAILED[@]} of ${#ORDER[@]} ECS query(ies) failed: ${FAILED[*]}" >&2
        exit 1
    fi

    echo "Query complete" >&2
}

main