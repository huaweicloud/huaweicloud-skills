#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Update Alarm Rule Notification Configuration (CES UpdateAlarmNotifications)
# Function: bind (add) or unbind (remove) the SMN notification of an existing alarm rule
#
# Usage:
#   ./scripts/update_alarm_notifications.sh --action add --alarm-id alxxxx --smn-topic-urn urn:smn:xxx
#   ./scripts/update_alarm_notifications.sh --action remove --alarm-id alxxxx
#
# Exit codes: 0 success / 1 runtime failure (hcloud) / 2 usage error

set -e

# ============================================================================
# Shared helpers: region default, hcloud error surfacing, argument validation
# ============================================================================
source "$(dirname "${BASH_SOURCE[0]}")/_env_compat.sh"
# ============================================================================

SCRIPT_NAME="$(basename "$0")"
ACTION=""
ALARM_ID=""
SMN_TOPIC_URN=""
REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"

usage() {
    echo "Usage: $SCRIPT_NAME [options]"
    echo ""
    echo "Options:"
    echo "  --action, -a ACTION    Action: add, remove (required)"
    echo "  --alarm-id ID          Alarm rule ID (required)"
    echo "  --smn-topic-urn URN    SMN topic URN (required for add)"
    echo "  --region, -r REGION    Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h             Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME --action add --alarm-id al0000000000000000000 --smn-topic-urn urn:smn:cn-north-4:xxx:ECS_ALARM"
    echo "  ./scripts/$SCRIPT_NAME --action remove --alarm-id al0000000000000000000"
}

_normalize_args "$@"
set -- "${_NORMALIZED_ARGS[@]}"

while [ $# -gt 0 ]; do
    case $1 in
        --action|-a)
            require_value "$1" "${2:-}"
            ACTION="$2"
            shift 2
            ;;
        --alarm-id)
            require_value "$1" "${2:-}"
            ALARM_ID="$2"
            shift 2
            ;;
        --smn-topic-urn)
            require_value "$1" "${2:-}"
            SMN_TOPIC_URN="$2"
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

if [ -z "$ALARM_ID" ]; then
    echo "Error: --alarm-id is required" >&2
    echo "Run '$0 --help' for usage." >&2
    exit 2
fi

if [ -z "$ACTION" ]; then
    echo "Error: --action is required (add or remove)" >&2
    echo "Run '$0 --help' for usage." >&2
    exit 2
fi

if ! command -v hcloud >/dev/null 2>&1; then
    echo "Error: hcloud command not found." >&2
    echo "  Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md." >&2
    exit 1
fi

# Report an API-level error carried in a zero-exit JSON body
check_api_error() {
    local payload="$1"
    if [ -z "$payload" ]; then
        return 0
    fi
    if ! printf '%s' "$payload" | python3 -c '
import json
import sys

raw = sys.stdin.read()
try:
    data = json.loads(raw)
except json.JSONDecodeError:
    sys.exit(0)
if isinstance(data, dict) and (data.get("error_code") or data.get("error_msg")):
    code = data.get("error_code") or ""
    msg = data.get("error_msg") or ""
    print("  API error: " + str(code) + " " + str(msg), file=sys.stderr)
    sys.exit(3)
'; then
        echo "Error: the API reported an error (see above)." >&2
        exit 1
    fi
    return 0
}

case "$ACTION" in
    add)
        if [ -z "$SMN_TOPIC_URN" ]; then
            echo "Error: add requires --smn-topic-urn" >&2
            echo "Run '$0 --help' for usage." >&2
            exit 2
        fi

        echo "Adding notification to alarm..." >&2
        echo "  Alarm ID: $ALARM_ID" >&2
        echo "  SMN Topic URN: $SMN_TOPIC_URN" >&2
        echo "  Region: $REGION" >&2
        echo "" >&2

        if ! RESULT=$(hcloud_run "CES UpdateAlarmNotifications" hcloud CES UpdateAlarmNotifications \
                --cli-region="$REGION" \
                --alarm_id="$ALARM_ID" \
                --notification_enabled=true \
                --notification_begin_time="00:00" \
                --notification_end_time="23:59" \
                --alarm_notifications.1.notification_list.1="$SMN_TOPIC_URN" \
                --alarm_notifications.1.type="notification" \
                --ok_notifications.1.notification_list.1="$SMN_TOPIC_URN" \
                --ok_notifications.1.type="notification"); then
            echo "Error: failed to add the notification (see the hcloud error above)." >&2
            exit 1
        fi

        check_api_error "$RESULT"
        echo "Notification added successfully" >&2
        ;;
    remove)
        echo "Removing notification from alarm..." >&2
        echo "  Alarm ID: $ALARM_ID" >&2
        echo "  Region: $REGION" >&2
        echo "" >&2

        if ! RESULT=$(hcloud_run "CES UpdateAlarmNotifications" hcloud CES UpdateAlarmNotifications \
                --cli-region="$REGION" \
                --alarm_id="$ALARM_ID" \
                --notification_enabled=false); then
            echo "Error: failed to remove the notification (see the hcloud error above)." >&2
            exit 1
        fi

        check_api_error "$RESULT"
        echo "Notification removed successfully" >&2
        ;;
    *)
        echo "Error: unknown action '$ACTION' (valid actions: add, remove)" >&2
        exit 2
        ;;
esac

echo "Operation complete" >&2