#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Environment check - validate the hcloud CLI, credentials and API reachability
#
# Checks:
#   1. Python 3
#   2. hcloud CLI installed and version >= 7.2.2
#   3. Credentials configured (hcloud configure init) — availability only, no credential is printed
#   4. CES / SMN API reachability with the configured credentials
#
# Usage:
#   ./scripts/check_env.sh
#
# Exit codes: 0 all checks passed / 1 a required check failed / 2 usage error

set -e

# ============================================================================
# Shared helpers: region default, hcloud error surfacing, argument validation
# ============================================================================
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/_env_compat.sh"
# ============================================================================

SCRIPT_NAME="$(basename "$0")"
SKILL_DIR="$(dirname "$SCRIPT_DIR")"

usage() {
    echo "Usage: $SCRIPT_NAME"
    echo ""
    echo "check_env.sh - validate the hcloud CLI, credentials and API access"
    echo ""
    echo "Options:"
    echo "  --help, -h  Show this help message"
    echo ""
    echo "Checks performed:"
    echo "  1. Python 3"
    echo "  2. hcloud CLI installed, version >= 7.2.2"
    echo "  3. Credentials configured through 'hcloud configure init'"
    echo "  4. CES and SMN API reachability"
}

_normalize_args "$@"
set -- "${_NORMALIZED_ARGS[@]}"

while [ $# -gt 0 ]; do
    case $1 in
        --help|-h)
            usage
            exit 0
            ;;
        *)
            reject_unknown "$1"
            ;;
    esac
done

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

print_step()    { printf "${BLUE}>>> %s${NC}\n" "$1"; }
print_success() { printf "${GREEN}[OK] %s${NC}\n" "$1"; }
print_warning() { printf "${YELLOW}[WARN] %s${NC}\n" "$1"; }
print_error()   { printf "${RED}[FAIL] %s${NC}\n" "$1"; }

echo "=========================================="
echo "huawei-cloud-ecs-alert Environment Check"
echo "=========================================="
echo ""

EXIT_CODE=0

# Step 1: Python
print_step "Step 1/4: Check the Python environment"
if command -v python3 >/dev/null 2>&1; then
    print_success "Python installed: $(python3 --version 2>&1 | awk '{print $2}')"
else
    print_error "python3 not installed"
    echo "Install Python 3.8+ and retry."
    exit 1
fi
echo ""

# Step 2: hcloud CLI
print_step "Step 2/4: Check the hcloud CLI"
if command -v hcloud >/dev/null 2>&1; then
    HCLOUD_VERSION=$(hcloud version 2>&1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)
    REQUIRED_VERSION="7.2.2"
    if [ -n "$HCLOUD_VERSION" ]; then
        if [ "$(printf '%s\n%s\n' "$REQUIRED_VERSION" "$HCLOUD_VERSION" | sort -V | head -n1)" = "$REQUIRED_VERSION" ]; then
            print_success "hcloud CLI installed: $HCLOUD_VERSION (>= $REQUIRED_VERSION)"
        else
            print_error "hcloud CLI too old: $HCLOUD_VERSION (requires >= $REQUIRED_VERSION)"
            echo "Upgrade: re-run the official install script (references/cli-installation-guide.md)."
            EXIT_CODE=1
        fi
    else
        print_warning "could not parse the hcloud version output"
    fi
else
    print_error "hcloud CLI not installed"
    echo "Install KooCLI >= 7.2.2 — see references/cli-installation-guide.md."
    exit 1
fi
echo ""

# Step 3: credentials (availability only — config.py never prints credential values)
print_step "Step 3/4: Check the credential configuration"
if CRED_STATUS=$(python3 "$SCRIPT_DIR/config.py" --check 2>/dev/null); then
    print_success "hcloud configuration detected (credentials stored in ~/.hcloud/config.json)"
else
    print_error "no usable hcloud configuration"
    echo ""
    echo "Configure it once with:"
    echo "  hcloud configure init"
    echo ""
    echo "$CRED_STATUS" | sed 's/^/  /'
    exit 1
fi

REGION="${HUAWEI_CLOUD_REGION:-cn-north-4}"
print_success "Region: $REGION (override with --cli-region on individual commands)"
echo ""

# Step 4: API reachability
print_step "Step 4/4: Check API reachability"
if ! CES_RESULT=$(hcloud_run "CES ListAlarms" hcloud CES ListAlarms --cli-region="$REGION" --limit=1); then
    print_warning "CES API check failed (network or permission issue)"
    echo "  Continuing with the remaining checks..."
    EXIT_CODE=1
else
    print_success "CES API reachable"
fi

if ! SMN_RESULT=$(hcloud_run "SMN ListTopics" hcloud SMN ListTopics --cli-region="$REGION" --limit=1); then
    print_warning "SMN API check failed (network or permission issue)"
    EXIT_CODE=1
else
    print_success "SMN API reachable"
fi

echo ""
echo "=========================================="
if [ "$EXIT_CODE" -eq 0 ]; then
    echo "[OK] Environment check complete"
else
    echo "[WARN] Environment check finished with failures"
fi
echo "=========================================="
echo ""
echo "Next steps:"
echo "  - Create alert rules: ./scripts/create_alert_rules.sh --template web --ecs-ids <ecs-id>"
echo "  - List ECS:           ./scripts/list_ecs.sh"
echo "  - List alarms:        ./scripts/list_alarms.sh"
echo ""

exit "$EXIT_CODE"