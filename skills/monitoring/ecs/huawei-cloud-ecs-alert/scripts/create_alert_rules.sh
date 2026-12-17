#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Create CES Alarm Rules (hcloud CLI, CreateAlarmRules v2 API)
# Function: create alarm rules for ECS instances from a preset template or custom metric/threshold
#
# Usage:
#   ./scripts/create_alert_rules.sh --template web --ecs-ids ecs-001,ecs-002
#   ./scripts/create_alert_rules.sh --metric cpu_util --threshold 80 --ecs-ids ecs-001
#   ./scripts/create_alert_rules.sh --template web --ecs-ids ecs-001 --smn-topic-urn urn:smn:cn-north-4:xxx:ECS_ALARM_NOTIFY
#   ./scripts/create_alert_rules.sh --template web --ecs-ids ecs-001 --dry-run
#
# Exit codes: 0 success / 1 runtime failure (hcloud) / 2 usage error

set -e

# ============================================================================
# Shared helpers: region default, hcloud error surfacing, argument validation
# ============================================================================
source "$(dirname "${BASH_SOURCE[0]}")/_env_compat.sh"
# ============================================================================

SCRIPT_NAME="$(basename "$0")"
TEMPLATE=""
ECS_IDS=""
METRIC=""
THRESHOLD=""
OPERATOR=">"
LEVEL=2
PERIOD=5
COUNT=3
SMN_TOPIC_URN=""
DRY_RUN=false
REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"

usage() {
    echo "Usage: $SCRIPT_NAME [options]"
    echo ""
    echo "Options:"
    echo "  --template, -t TEMPLATE    Preset template (web, database)"
    echo "  --ecs-ids, -i IDS          Comma-separated ECS instance IDs (required)"
    echo "  --metric, -m METRIC        Metric name (cpu_util, mem_usedPercent, ...)"
    echo "  --threshold VALUE          Alarm threshold (required without --template)"
    echo "  --operator, -o OPERATOR    Comparison operator: >, >=, <, <= (default: >)"
    echo "  --level, -l LEVEL          Alarm level 1-4 (default: 2)"
    echo "  --smn-topic-urn URN        SMN topic URN for alarm notifications"
    echo "  --dry-run                  Preview the rules without creating them"
    echo "  --region, -r REGION        Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h                 Show this help message"
    echo ""
    echo "Preset templates:"
    echo "  web        CPU > 70%, 5-minute period, 3 consecutive breaches"
    echo "  database   CPU > 80%, 5-minute period, 5 consecutive breaches"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME --template web --ecs-ids ecs-001,ecs-002"
    echo "  ./scripts/$SCRIPT_NAME --metric mem_usedPercent --threshold 85 --ecs-ids ecs-001"
}

_normalize_args "$@"
set -- "${_NORMALIZED_ARGS[@]}"

while [ $# -gt 0 ]; do
    case $1 in
        --template|-t)
            require_value "$1" "${2:-}"
            TEMPLATE="$2"
            shift 2
            ;;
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
        --threshold)
            require_value "$1" "${2:-}"
            THRESHOLD="$2"
            shift 2
            ;;
        --operator|-o)
            require_value "$1" "${2:-}"
            OPERATOR="$2"
            shift 2
            ;;
        --level|-l)
            require_value "$1" "${2:-}"
            LEVEL="$2"
            shift 2
            ;;
        --smn-topic-urn)
            require_value "$1" "${2:-}"
            SMN_TOPIC_URN="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=true
            shift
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

case "$OPERATOR" in
    ">"|">="|"<"|"<=") ;;
    *)
        echo "Error: unsupported --operator '$OPERATOR' (expected: >, >=, <, <=)" >&2
        exit 2
        ;;
esac

case "$LEVEL" in
    1|2|3|4) ;;
    *)
        echo "Error: unsupported --level '$LEVEL' (expected: 1, 2, 3, 4)" >&2
        exit 2
        ;;
esac

# Template configuration: metric,threshold,operator,level,period(min),count
declare -A TEMPLATES
TEMPLATES[web]="cpu_util,70,>,2,5,3"
TEMPLATES[database]="cpu_util,80,>,2,5,5"

if [ -n "$TEMPLATE" ]; then
    if [ -z "${TEMPLATES[$TEMPLATE]:-}" ]; then
        echo "Error: unknown template '$TEMPLATE' (available: web, database)" >&2
        exit 2
    fi
    IFS=',' read -r METRIC THRESHOLD OPERATOR LEVEL PERIOD COUNT <<< "${TEMPLATES[$TEMPLATE]}"
    echo "Using template: $TEMPLATE" >&2
    echo "  Metric: $METRIC" >&2
    echo "  Threshold: $THRESHOLD" >&2
    echo "  Operator: $OPERATOR" >&2
    echo "  Level: $LEVEL" >&2
    echo "  Period: $PERIOD min" >&2
    echo "  Count: $COUNT" >&2
else
    if [ -z "$METRIC" ] || [ -z "$THRESHOLD" ]; then
        echo "Error: without --template, both --metric and --threshold are required" >&2
        echo "Run '$0 --help' for usage." >&2
        exit 2
    fi
fi

if ! command -v hcloud >/dev/null 2>&1; then
    echo "Error: hcloud command not found." >&2
    echo "  Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md." >&2
    exit 1
fi

# Agent-collected metrics (mem_*, disk_usedPercent) live in AGT.ECS; host metrics in SYS.ECS
namespace_for_metric() {
    case "$1" in
        mem_*|disk_usedPercent) echo "AGT.ECS" ;;
        *) echo "SYS.ECS" ;;
    esac
}

main() {
    echo "Creating alarm rules..." >&2
    echo "  Region: $REGION" >&2
    echo "  Metric: $METRIC" >&2
    echo "  Threshold: $THRESHOLD $OPERATOR" >&2
    local -a IDS=()
    IFS=',' read -ra IDS <<< "$ECS_IDS"

    local _cleaned=0 _id
    for _id in "${IDS[@]}"; do
        [ -n "$(printf '%s' "$_id" | tr -d '[:space:]')" ] && _cleaned=$((_cleaned + 1))
    done
    if [ "$_cleaned" -eq 0 ]; then
        echo "Error: --ecs-ids did not contain any instance ID" >&2
        exit 2
    fi

    echo "  ECS count: $_cleaned" >&2
    echo "" >&2

    if [ "$DRY_RUN" = true ]; then
        echo "[DRY RUN] Would create the following alarms (nothing is sent to the API):" >&2
        local id
        for id in "${IDS[@]}"; do
            id="$(printf '%s' "$id" | tr -d '[:space:]')"
            [ -n "$id" ] || continue
            echo "  - ECS-${id:0:8}-${METRIC//_/-}: $METRIC $OPERATOR $THRESHOLD (level $LEVEL, namespace $(namespace_for_metric "$METRIC"))" >&2
        done
        exit 0
    fi

    local namespace
    namespace="$(namespace_for_metric "$METRIC")"

    local -a NOTIF_ARGS=()
    local NOTIF_ENABLED=false
    if [ -n "$SMN_TOPIC_URN" ]; then
        NOTIF_ENABLED=true
        NOTIF_ARGS=(
            "--ok_notifications.1.notification_list.1=$SMN_TOPIC_URN"
            "--ok_notifications.1.type=notification"
            "--alarm_notifications.1.notification_list.1=$SMN_TOPIC_URN"
            "--alarm_notifications.1.type=notification"
        )
    fi

    local -a FAILED=()
    local created=0
    local ecs_id alarm_name api_result

    for ecs_id in "${IDS[@]}"; do
        ecs_id="$(printf '%s' "$ecs_id" | tr -d '[:space:]')"
        [ -n "$ecs_id" ] || continue
        alarm_name="ECS-${ecs_id:0:8}-${METRIC//_/-}"

        echo "Creating alarm for ECS: $ecs_id" >&2
        echo "  Alarm name: $alarm_name" >&2
        echo "  Namespace: $namespace" >&2

        if api_result=$(hcloud_run "CES CreateAlarmRules" hcloud CES CreateAlarmRules \
            --cli-region="$REGION" \
            --name="$alarm_name" \
            --namespace="$namespace" \
            --type="MULTI_INSTANCE" \
            --enabled=true \
            --notification_enabled="$NOTIF_ENABLED" \
            --resources.1.1.name="instance_id" \
            --resources.1.1.value="$ecs_id" \
            --policies.1.metric_name="$METRIC" \
            --policies.1.namespace="$namespace" \
            --policies.1.comparison_operator="$OPERATOR" \
            --policies.1.value="$THRESHOLD" \
            --policies.1.period="$((PERIOD * 60))" \
            --policies.1.count="$COUNT" \
            --policies.1.unit="%" \
            --policies.1.filter="average" \
            --policies.1.level="$LEVEL" \
            "${NOTIF_ARGS[@]+"${NOTIF_ARGS[@]}"}"); then
            if [ -z "$api_result" ]; then
                echo "  Error: empty response from CreateAlarmRules" >&2
                FAILED+=("$ecs_id")
            else
                echo "  Alarm rule created" >&2
                created=$((created + 1))
                if [ -n "$SMN_TOPIC_URN" ]; then
                    local alarm_id
                    alarm_id=$(printf '%s' "$api_result" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("")
    sys.exit(0)
if isinstance(d, dict):
    print(d.get("alarm_id") or ((d.get("alarms") or [{}])[0].get("alarm_id") or ""))
else:
    print("")
' 2>/dev/null || true)
                    if [ -n "$alarm_id" ]; then
                        local check
                        if check=$(hcloud_run "CES ListAlarmRules" hcloud CES ListAlarmRules \
                                --cli-region="$REGION" --alarm_id="$alarm_id"); then
                            if printf '%s' "$check" | grep -q '"notification_enabled"[[:space:]]*:[[:space:]]*true'; then
                                echo "  SMN notification confirmed enabled" >&2
                            else
                                echo "  Warning: SMN notification could not be confirmed (notification_enabled may be false)." >&2
                                echo "    Verify the binding in the CES console." >&2
                            fi
                        fi
                    else
                        echo "  Warning: alarm_id missing from the response; verify the notification binding in the console." >&2
                    fi
                fi
            fi
        else
            echo "  Error: alarm creation failed for $ecs_id (see the hcloud error above)" >&2
            FAILED+=("$ecs_id")
        fi
        echo "" >&2
    done

    echo "Alarm creation complete: $created succeeded, ${#FAILED[@]} failed" >&2
    if [ "${#FAILED[@]}" -gt 0 ]; then
        echo "Error: failed ECS: ${FAILED[*]}" >&2
        exit 1
    fi
}

main