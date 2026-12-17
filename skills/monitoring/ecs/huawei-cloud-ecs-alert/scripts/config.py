#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared configuration helpers for the huawei-cloud-ecs-alert scripts.

Credentials are configured once with `hcloud configure init`, which stores them
encrypted in ``~/.hcloud/config.json`` — the only credential source hcloud
reads. This module therefore never reads, exports or prints AK/SK: it only
checks whether hcloud is installed and configured, and resolves the region.

Usage:
    from config import get_region, hcloud_available, credentials_configured

    python3 config.py --check        # machine-checkable status, no secrets printed
"""

import os
import shutil
import subprocess
import sys

DEFAULT_REGION = "cn-north-4"


def get_region():
    """Region for --cli-region: HW_REGION_NAME > HUAWEI_CLOUD_REGION > default."""
    return (
        os.getenv("HW_REGION_NAME")
        or os.getenv("HUAWEI_CLOUD_REGION")
        or DEFAULT_REGION
    )


def hcloud_available():
    """True when the hcloud (KooCLI) executable is on PATH."""
    return shutil.which("hcloud") is not None


def credentials_configured(timeout=15):
    """True when `hcloud configure list` exits 0.

    Only the exit code is inspected: the command's output is discarded so that
    no credential material can reach stdout/stderr of this process.
    """
    if not hcloud_available():
        return False
    try:
        result = subprocess.run(
            ["hcloud", "configure", "list"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def require_credentials():
    """Exit with guidance when hcloud or its configuration is missing."""
    if not hcloud_available():
        print("[FAIL] hcloud CLI not found on PATH.", file=sys.stderr)
        print("Install KooCLI >= 7.2.2 (references/cli-installation-guide.md).", file=sys.stderr)
        sys.exit(1)
    if not credentials_configured():
        print("[FAIL] hcloud has no usable configuration.", file=sys.stderr)
        print("Run 'hcloud configure init' once (credentials go to ~/.hcloud/config.json).", file=sys.stderr)
        sys.exit(1)


def main():
    if "--check" in sys.argv:
        status = {
            "hcloud_installed": hcloud_available(),
            "credentials_configured": credentials_configured(),
            "region": get_region(),
        }
        print(f"hcloud_installed={str(status['hcloud_installed']).lower()}")
        print(f"credentials_configured={str(status['credentials_configured']).lower()}")
        print(f"region={status['region']}")
        return 0 if status["hcloud_installed"] and status["credentials_configured"] else 1

    print("Huawei Cloud ECS alert configuration helper")
    print(f"  hcloud installed: {'yes' if hcloud_available() else 'no'}")
    print(f"  credentials configured: {'yes' if credentials_configured() else 'no'}")
    print(f"  region: {get_region()}")
    print("  AK/SK are never read, stored or printed by this module - use 'hcloud configure init'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())