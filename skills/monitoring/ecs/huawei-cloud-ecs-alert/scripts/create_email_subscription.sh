#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# SMN Email Subscription Creation
# Creates an email subscription for an SMN topic using the credentials stored by `hcloud configure init`
# (no AK/SK on the command line, no manual credential entry).
#
# Usage:
#   ./scripts/create_email_subscription.sh --email user@example.com --topic-urn urn:smn:cn-north-4:xxx:ECS_ALARM
#   ./scripts/create_email_subscription.sh                      # interactive: prompts for the email, needs --topic-urn
#
# Exit codes: 0 success / 1 runtime failure (hcloud) / 2 usage error

set -e

# ============================================================================
# Shared helpers: region default, hcloud error surfacing, argument validation
# ============================================================================
source "$(dirname "${BASH_SOURCE[0]}")/_env_compat.sh"
# ============================================================================

SCRIPT_NAME="$(basename "$0")"
ENDPOINT=""
TOPIC_URN=""
REMARK="ECS CPU Alarm Notification"
REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"

usage() {
    echo "Usage: $SCRIPT_NAME --topic-urn URN [--email EMAIL] [options]"
    echo ""
    echo "Options:"
    echo "  --email, -e EMAIL        Email address to receive alarms (prompted when omitted)"
    echo "  --topic-urn URN          SMN topic URN (required; format urn:smn:<region>:<project>:<name>)"
    echo "  --remark TEXT            Subscription remark (default: ECS CPU Alarm Notification)"
    echo "  --region, -r REGION      Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h               Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME --email user@example.com --topic-urn urn:smn:cn-north-4:xxx:ECS_ALARM"
    echo "  ./scripts/$SCRIPT_NAME --topic-urn urn:smn:cn-north-4:xxx:ECS_ALARM     # prompts for the email"
}

_normalize_args "$@"
set -- "${_NORMALIZED_ARGS[@]}"

while [ $# -gt 0 ]; do
    case $1 in
        --email|-e)
            require_value "$1" "${2:-}"
            ENDPOINT="$2"
            shift 2
            ;;
        --topic-urn)
            require_value "$1" "${2:-}"
            TOPIC_URN="$2"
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

if [ -z "$TOPIC_URN" ]; then
    echo "Error: --topic-urn is required (there is no safe default topic)." >&2
    echo "  List the available topics with: hcloud SMN ListTopics --cli-region=$REGION" >&2
    echo "Run '$0 --help' for usage." >&2
    exit 2
fi

# No --email: prompt interactively, or fail fast in a non-interactive shell
if [ -z "$ENDPOINT" ]; then
    if [ ! -t 0 ]; then
        echo "Error: --email is required when stdin is not a terminal." >&2
        echo "Usage: $0 --email user@example.com --topic-urn $TOPIC_URN" >&2
        exit 2
    fi
    echo "=========================================="
    echo "SMN Email Subscription Creation"
    echo "=========================================="
    echo ""
    read -r -p "Please enter the email address to receive alarms: " ENDPOINT
    if [ -z "$ENDPOINT" ]; then
        echo "Error: the email address cannot be empty" >&2
        exit 2
    fi
    echo ""
fi

if ! command -v hcloud >/dev/null 2>&1; then
    echo "Error: hcloud command not found." >&2
    echo "  Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md." >&2
    exit 1
fi

echo "Checking hcloud configuration..."
if ! hcloud configure list >/dev/null 2>&1; then
    echo "Error: no hcloud credentials configured." >&2
    echo "  Run 'hcloud configure init' first (credentials are stored encrypted in ~/.hcloud/config.json)." >&2
    exit 1
fi
echo "hcloud configuration OK"
echo ""

echo "Creating email subscription..."
echo "  Region: $REGION"
echo "  Topic URN: $TOPIC_URN"
echo "  Email: $ENDPOINT"

if ! RESULT=$(hcloud_run "SMN AddSubscription" hcloud SMN AddSubscription \
        --cli-region="$REGION" \
        --topic_urn="$TOPIC_URN" \
        --protocol=email \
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

echo ""
echo "Subscription created successfully"
echo "   Subscription URN: $SUBSCRIPTION_URN"
echo ""
echo "IMPORTANT: check the mailbox $ENDPOINT and click the confirmation link."
echo "  The subscription only becomes active after confirmation."
echo ""
echo "=========================================="
echo "Complete"
echo "=========================================="