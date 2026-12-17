#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Query SMN Topics and Subscriptions
#
# Usage:
#   ./scripts/list_subscriptions.sh                 # topics + subscriptions
#   ./scripts/list_subscriptions.sh --topics
#   ./scripts/list_subscriptions.sh --subscriptions
#
# Exit codes: 0 success / 1 runtime failure (hcloud or response parsing) / 2 usage error

set -e

# ============================================================================
# Shared helpers: region default, hcloud error surfacing, argument validation
# ============================================================================
source "$(dirname "${BASH_SOURCE[0]}")/_env_compat.sh"
# ============================================================================

SCRIPT_NAME="$(basename "$0")"
MODE="both"
REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"

usage() {
    echo "Usage: $SCRIPT_NAME [options]"
    echo ""
    echo "Options:"
    echo "  --topics, -t          List SMN topics only"
    echo "  --subscriptions, -s   List SMN subscriptions only"
    echo "  --region, -r REGION   Huawei Cloud region for --cli-region (default: cn-north-4)"
    echo "  --help, -h            Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./scripts/$SCRIPT_NAME"
    echo "  ./scripts/$SCRIPT_NAME --topics"
}

_normalize_args "$@"
set -- "${_NORMALIZED_ARGS[@]}"

while [ $# -gt 0 ]; do
    case $1 in
        --topics|-t)
            MODE="topics"
            shift
            ;;
        --subscriptions|-s)
            MODE="subscriptions"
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

if ! command -v hcloud >/dev/null 2>&1; then
    echo "Error: hcloud command not found." >&2
    echo "  Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md." >&2
    exit 1
fi

list_topics() {
    echo "Querying SMN topics..." >&2
    echo "  Region: $REGION" >&2
    echo "" >&2

    local result
    if ! result=$(hcloud_run "SMN ListTopics" hcloud SMN ListTopics --cli-region="$REGION" --limit=100); then
        echo "Error: failed to query SMN topics (see the hcloud error above)." >&2
        exit 1
    fi

    if [ -z "$result" ]; then
        echo "Error: empty response for SMN ListTopics (region $REGION)." >&2
        exit 1
    fi

    local tf
    tf="$(mktemp "${TMPDIR:-/tmp}/topics-XXXXXX")"
    printf '%s' "$result" > "$tf"
    python3 - "$tf" <<'PY'
import json
import sys

raw = open(sys.argv[1], encoding="utf-8").read()
try:
    data = json.loads(raw)
except json.JSONDecodeError as exc:
    print(f"Error: cannot parse the topic response as JSON: {exc}", file=sys.stderr)
    print(f"  Response: {raw[:300]}", file=sys.stderr)
    sys.exit(1)

topics = data.get("topics", []) if isinstance(data, dict) else []
print("================================================================================")
print("SMN Topic List")
print("================================================================================")
print("")
if not topics:
    print("No SMN topics found")
    sys.exit(0)

print(f"Found {len(topics)} topic(s)")
print("")
print(f'{"Topic Name":<35} {"Topic URN":<80}')
print("-" * 115)
for topic in topics:
    print(f'{str(topic.get("name", "N/A"))[:32]:<35} {str(topic.get("topic_urn", "N/A")):<80}')
print("")
PY
    rm -f "$tf"
}

list_subscriptions() {
    echo "Querying SMN subscriptions..." >&2
    echo "  Region: $REGION" >&2
    echo "" >&2

    local result
    if ! result=$(hcloud_run "SMN ListSubscriptions" hcloud SMN ListSubscriptions --cli-region="$REGION" --limit=100); then
        echo "Error: failed to query SMN subscriptions (see the hcloud error above)." >&2
        exit 1
    fi

    if [ -z "$result" ]; then
        echo "Error: empty response for SMN ListSubscriptions (region $REGION)." >&2
        exit 1
    fi

    local tf
    tf="$(mktemp "${TMPDIR:-/tmp}/subs-XXXXXX")"
    printf '%s' "$result" > "$tf"
    python3 - "$tf" <<'PY'
import json
import sys

raw = open(sys.argv[1], encoding="utf-8").read()
try:
    data = json.loads(raw)
except json.JSONDecodeError as exc:
    print(f"Error: cannot parse the subscription response as JSON: {exc}", file=sys.stderr)
    print(f"  Response: {raw[:300]}", file=sys.stderr)
    sys.exit(1)

subscriptions = data.get("subscriptions", []) if isinstance(data, dict) else []
print("================================================================================")
print("SMN Subscription List")
print("================================================================================")
print("")
if not subscriptions:
    print("No SMN subscriptions found")
    sys.exit(0)

print(f"Found {len(subscriptions)} subscription(s)")
print("")
print(f'{"Protocol":<12} {"Endpoint":<35} {"Topic Name":<30} {"Status":<10}')
print("-" * 90)
for sub in subscriptions:
    protocol = str(sub.get("protocol", "N/A"))
    endpoint = str(sub.get("endpoint", "N/A"))[:32]
    topic_name = str(sub.get("topic_name", "N/A"))[:27]
    status_str = "Confirmed" if sub.get("status") == 1 else "Pending"
    print(f"{protocol:<12} {endpoint:<35} {topic_name:<30} {status_str:<10}")
print("")
print("Note: status 1 = Confirmed, 0 = Pending confirmation")
PY
    rm -f "$tf"
}

case "$MODE" in
    topics)
        list_topics
        ;;
    subscriptions)
        list_subscriptions
        ;;
    both)
        list_topics
        echo ""
        list_subscriptions
        ;;
esac

echo "Query complete" >&2