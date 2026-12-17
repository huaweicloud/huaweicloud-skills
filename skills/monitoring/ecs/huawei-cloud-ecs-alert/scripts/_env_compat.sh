#!/usr/bin/env bash
# -*- coding: utf-8 -*-
#
# Shared helpers for the huawei-cloud-ecs-alert scripts.
#
# 1) Region default: HW_REGION_NAME > HUAWEI_CLOUD_REGION > cn-north-4.
#    Region is the only setting this layer touches. Credentials are configured
#    once with `hcloud configure init` (hcloud reads only ~/.hcloud/config.json and
#    ignores AK/SK environment variables), so no credential is exported here.
# 2) hcloud_run: run an hcloud command, surface its stderr, return its exit code.
# 3) require_value / reject_unknown / _normalize_args: shared argument validation.
#
# Usage: source "$(dirname "${BASH_SOURCE[0]}")/_env_compat.sh"

# Region configuration (region only — never a credential)
if [ -n "${HW_REGION_NAME:-}" ]; then
    export HUAWEI_CLOUD_REGION="$HW_REGION_NAME"
elif [ -z "${HUAWEI_CLOUD_REGION:-}" ]; then
    export HUAWEI_CLOUD_REGION="cn-north-4"
fi

# hcloud_run <label> <command...>
#   stdout: the command's stdout only (safe to capture with $(...))
#   stderr: on failure a readable [ERROR] line plus the original command stderr
#   returns: the command's exit code (0 only when the call really succeeded)
#
# KooCLI reports parameter/credential/region problems as "[USE_ERROR] ..." (or
# "[ERROR] ...") on **stdout** while still exiting 0. Treating that as success made
# the callers parse an error message as if it were a response, so the first output
# line is inspected as well.
hcloud_run() {
    local label="$1"
    shift
    local out_file err_file rc first

    out_file="$(mktemp "${TMPDIR:-/tmp}/hcloud-out.XXXXXX")" || {
        echo "[ERROR] cannot create a temporary file for hcloud stdout" >&2
        return 1
    }
    err_file="$(mktemp "${TMPDIR:-/tmp}/hcloud-err.XXXXXX")" || {
        echo "[ERROR] cannot create a temporary file for hcloud stderr" >&2
        rm -f "$out_file"
        return 1
    }

    if "$@" >"$out_file" 2>"$err_file"; then
        rc=0
    else
        rc=$?
    fi

    first="$(awk 'NF { print; exit }' "$out_file" 2>/dev/null || true)"
    case "$first" in
        \[USE_ERROR\]*|\[ERROR\]*|\[OPENAPI_ERROR\]*)
            [ "$rc" -eq 0 ] && rc=1
            ;;
    esac

    if [ "$rc" -ne 0 ]; then
        echo "[ERROR] hcloud $label failed (exit $rc)." >&2
        if [ -s "$err_file" ]; then
            sed 's/^/  /' "$err_file" >&2
        fi
        if [ -s "$out_file" ]; then
            sed 's/^/  /' "$out_file" >&2
        fi
        if [ ! -s "$err_file" ] && [ ! -s "$out_file" ]; then
            echo "  (hcloud printed no error detail)" >&2
        fi
        echo "  Hint: check 'hcloud configure list' (credentials) and the --cli-region value." >&2
        rm -f "$out_file" "$err_file"
        return "$rc"
    fi

    if [ -s "$err_file" ]; then
        sed 's/^/  /' "$err_file" >&2
    fi
    cat "$out_file"
    rm -f "$out_file" "$err_file"
    return 0
}

# require_value <option> <value>
require_value() {
    if [ -z "${2:-}" ]; then
        echo "Error: option $1 requires a value" >&2
        echo "Run '$0 --help' for usage." >&2
        exit 2
    fi
}

# reject_unknown <argument>
reject_unknown() {
    if [ -d "${1:-}" ]; then
        echo "Error: unexpected directory argument '$1'" >&2
        echo "  This script takes options only; a directory path is not a valid input." >&2
        echo "Run '$0 --help' for usage." >&2
        exit 2
    fi
    echo "Error: unknown option or argument '${1:-}'" >&2
    echo "Run '$0 --help' for usage." >&2
    exit 2
}

# _normalize_args <args...> → fills _NORMALIZED_ARGS, so `--opt=value` and
# `--opt value` are both accepted. Use as:
#   _normalize_args "$@"; set -- "${_NORMALIZED_ARGS[@]}"
_normalize_args() {
    _NORMALIZED_ARGS=()
    local a
    for a in "$@"; do
        case "$a" in
            --*=*)
                _NORMALIZED_ARGS+=("${a%%=*}" "${a#*=}")
                ;;
            *)
                _NORMALIZED_ARGS+=("$a")
                ;;
        esac
    done
}
