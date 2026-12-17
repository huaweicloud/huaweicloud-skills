#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Manage SMN Subscriptions (notification recipients)
# Function: create / delete an SMN subscription bound to a topic
#
# Usage:
#   ./scripts/manage_notifications.sh --action create --protocol email --endpoint user@example.com --topic-urn urn:smn:xxx
#   ./scripts/manage_notifications.sh --action delete --subscription-urn urn:smn:xxx:subscription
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
PROTOCOL=""
ENDPOINT=""
TOPIC_URN=""
SUBSCRIPTION_URN=""
REMARK="ECS Alarm Notification"
REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"

usage() {
    echo "Usage: $SCRIPT_NAME [options]"
    echo ""
    echo "Options:"
    echo "  --action, -a ACTION        Action: create, delete (required)"
    echo "  --protocol, -p PROTOCOL    Protocol: email, sms, http, https (required for create)"
    echo "  --endpoint, -e ENDPOINT    Email address / phone number / URL (required for create)"
    echo "  --topic-urn URN            SMN topic URN (required for create)"
    echo "  --subscription-urn URN     SMN subscription URN (required for delete)"
    echo "  --remark TEXT              Subscription remark (optional)"
    echo "  --region, -r REGION        Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h                 Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME --action create --protocol email --endpoint user@example.com --topic-urn urn:smn:cn-north-4:xxx:ECS_ALARM"
    echo "  ./scripts/$SCRIPT_NAME --action delete --subscription-urn urn:smn:cn-north-4:xxx:ECS_ALARM:subscription-id"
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
        --protocol|-p)
            require_value "$1" "${2:-}"
            PROTOCOL="$2"
            shift 2
            ;;
        --endpoint|-e)
            require_value "$1" "${2:-}"
            ENDPOINT="$2"
            shift 2
            ;;
        --topic-urn)
            require_value "$1" "${2:-}"
            TOPIC_URN="$2"
            shift 2
            ;;
        --subscription-urn)
            require_value "$1" "${2:-}"
            SUBSCRIPTION_URN="$2"
            shift 2
            ;;
        --remark)
            require_value "$1" "${2:-}"
            REMARK="$2"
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

if [ -z "$ACTION" ]; then
    echo "Error: --action is required (create or delete)" >&2
    echo "Run '$0 --help' for usage." >&2
    exit 2
fi

if ! command -v hcloud >/dev/null 2>&1; then
    echo "Error: hcloud command not found." >&2
    echo "  Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md." >&2
    exit 1
fi

case "$ACTION" in
    create)
        if [ -z "$PROTOCOL" ] || [ -z "$ENDPOINT" ] || [ -z "$TOPIC_URN" ]; then
            echo "Error: create requires --protocol, --endpoint and --topic-urn" >&2
            echo "Run '$0 --help' for usage." >&2
            exit 2
        fi
        case "$PROTOCOL" in
            email|sms|http|https) ;;
            *)
                echo "Error: unsupported --protocol '$PROTOCOL' (expected: email, sms, http, https)" >&2
                exit 2
                ;;
        esac

        echo "Creating SMN subscription..." >&2
        echo "  Region: $REGION" >&2
        echo "  Protocol: $PROTOCOL" >&2
        echo "  Endpoint: $ENDPOINT" >&2
        echo "  Topic URN: $TOPIC_URN" >&2
        echo "  Remark: $REMARK" >&2
        echo "" >&2

        if ! RESULT=$(hcloud_run "SMN AddSubscription" hcloud SMN AddSubscription \
                --cli-region="$REGION" \
                --topic_urn="$TOPIC_URN" \
                --protocol="$PROTOCOL" \
                --endpoint="$ENDPOINT" \
                --remark="$REMARK"); then
            echo "Error: subscription creation failed (see the hcloud error above)." >&2
            exit 1
        fi

        SUBSCRIPTION_URN=$(printf '%s' "$RESULT" | python3 -c '
import json, re, sys
raw = sys.stdin.read()
try:
    data = json.loads(raw)
    urn = data.get("subscription_urn") if isinstance(data, dict) else None
    if urn:
        print(urn)
        sys.exit(0)
except Exception:
    pass
m = re.search(r"urn:smn:[^\"\s,}]+", raw)
print(m.group(0) if m else "")
')

        if [ -z "$SUBSCRIPTION_URN" ]; then
            echo "Error: the response did not contain a subscription URN." >&2
            echo "  Response: $(printf '%s' "$RESULT" | head -c 300)" >&2
            exit 1
        fi

        echo "Subscription created successfully" >&2
        echo "   Subscription URN: $SUBSCRIPTION_URN" >&2
        echo "" >&2
        if [ "$PROTOCOL" = "email" ]; then
            echo "IMPORTANT: check the mailbox $ENDPOINT and click the confirmation link." >&2
            echo "  The subscription only becomes active after confirmation." >&2
        fi
        ;;
    delete)
        if [ -z "$SUBSCRIPTION_URN" ]; then
            echo "Error: delete requires --subscription-urn" >&2
            echo "Run '$0 --help' for usage." >&2
            exit 2
        fi

        echo "Deleting SMN subscription..." >&2
        echo "  Subscription URN: $SUBSCRIPTION_URN" >&2
        echo "  Region: $REGION" >&2
        echo "" >&2

        if ! hcloud_run "SMN BatchDeleteSubscriptions" hcloud SMN BatchDeleteSubscriptions \
                --cli-region="$REGION" \
                --subscription_urns.1.subscription_urn="$SUBSCRIPTION_URN" >/dev/null; then
            echo "Error: subscription deletion failed (see the hcloud error above)." >&2
            exit 1
        fi
        echo "Subscription deleted successfully" >&2
        ;;
    *)
        echo "Error: unknown action '$ACTION' (valid actions: create, delete)" >&2
        exit 2
        ;;
esac

echo "Operation complete" >&2