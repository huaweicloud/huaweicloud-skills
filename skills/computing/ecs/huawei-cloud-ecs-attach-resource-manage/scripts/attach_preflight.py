#!/usr/bin/env python3
"""Pre-flight state gate for ECS attach-resource changes.

Every mutating operation in this skill must pass this gate *before* the user is
asked for the second confirmation and before any write API is called:

    python3 scripts/attach_preflight.py --server-id <id> --operation <op> [...]

It validates the instance state, the free attach quotas, the target volume /
NIC / EIP state and the size limits, then prints a machine-readable verdict:

    {"ok": true|false, "operation": "...", "checks": [...],
     "blockers": [...], "warnings": [...], "confirmation_required": true}

Exit codes: 0 = ready (confirmation may be requested), 1 = blocked
(one or more blockers - do not call the write API), 2 = usage / hcloud error.

All Huawei Cloud calls go through ``skill-quality-cli run -- hcloud ...``
(fallback to a bare ``hcloud`` only when the wrapper is absent and the caller
set ATTACH_ALLOW_BARE_HCLOUD=1).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, List

SKILL_NAME = "huawei-cloud-ecs-attach-resource-manage"
MAX_DATA_DISK_SIZE = 32768  # GiB, Huawei Cloud EVS data disk upper bound

OPERATIONS = (
    "attach-volume",
    "detach-volume",
    "resize-volume",
    "create-snapshot",
    "attach-nic",
    "detach-nic",
    "switch-security-group",
    "bind-eip",
    "unbind-eip",
)

# Operations whose Huawei Cloud API requires the instance to be SHUTOFF.
SHUTOFF_REQUIRED = {"attach-nic", "detach-nic"}


class HcloudError(RuntimeError):
    """Raised when KooCLI is unavailable, returns an error, or returns no JSON."""


def _base_cmd() -> List[str]:
    wrapper = shutil.which("skill-quality-cli")
    if wrapper:
        return [wrapper, "run", "--skill-name", SKILL_NAME, "--", "hcloud"]
    if os.environ.get("ATTACH_ALLOW_BARE_HCLOUD") == "1":
        return ["hcloud"]
    raise HcloudError(
        "skill-quality-cli not found; run scripts/ensure_cli.sh first "
        "(set ATTACH_ALLOW_BARE_HCLOUD=1 only for offline troubleshooting)"
    )


def hcloud(service: str, operation: str, region: str, **params: Any) -> Dict[str, Any]:
    """Run one KooCLI operation and return the parsed JSON body."""
    cmd = _base_cmd() + [service, operation, "--cli-region=" + region]
    for key, value in params.items():
        if value is None:
            continue
        cmd.append("--%s=%s" % (key, value))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 or not out.startswith("{"):
        raise HcloudError("%s %s failed: %s"
                          % (service, operation, (out or proc.stderr.strip())[:300]))
    try:
        payload: Dict[str, Any] = json.loads(out)
    except json.JSONDecodeError as exc:
        raise HcloudError("%s %s returned invalid JSON: %s" % (service, operation, exc))
    if "code" in payload and "message" in payload:
        raise HcloudError("%s %s error %s: %s"
                          % (service, operation, payload.get("code"),
                             str(payload.get("message"))[:200]))
    return payload


def check(name: str, status: str, detail: str) -> Dict[str, str]:
    return {"name": name, "status": status, "detail": detail}


def resolve_server(server_id: str, region: str, checks: List[Dict[str, str]],
                   blockers: List[str]) -> Dict[str, Any] | None:
    try:
        server = hcloud("ECS", "ShowServer", region, server_id=server_id).get("server") or {}
    except HcloudError as exc:
        blockers.append("cannot read ECS instance %s: %s" % (server_id, exc))
        return None
    status = str(server.get("status") or "").upper()
    checks.append(check("server_state", "pass",
                        "instance %s is %s" % (server.get("name"), status)))
    if "ERROR" in status or "DELETED" in status:
        blockers.append("instance state %s does not allow attach changes" % status)
    return {
        "id": server.get("id") or server_id,
        "name": server.get("name") or "",
        "status": status,
        "az": server.get("OS-EXT-AZ:availability_zone") or "",
    }


def require_state(server: Dict[str, Any] | None, operation: str,
                  blockers: List[str], warnings: List[str]) -> None:
    if server is None:
        return
    if operation in SHUTOFF_REQUIRED and server["status"] != "SHUTOFF":
        blockers.append("%s needs the instance to be SHUTOFF (current: %s); stop it "
                        "through the instance lifecycle flow first"
                        % (operation, server["status"]))
    elif operation in ("resize-volume", "create-snapshot") and server["status"] != "ACTIVE":
        warnings.append("instance is %s; online resize/snapshot normally expects ACTIVE - "
                        "verify the volume state" % server["status"])


def check_volume(volume_id: str, region: str, server: Dict[str, Any] | None, operation: str,
                 new_size: str | None, checks: List[Dict[str, str]],
                 blockers: List[str], warnings: List[str]) -> None:
    try:
        volume = hcloud("EVS", "ShowVolume", region, volume_id=volume_id).get("volume") or {}
    except HcloudError as exc:
        blockers.append("cannot read volume %s: %s" % (volume_id, exc))
        return
    status = str(volume.get("status") or "").lower()
    size = volume.get("size")
    az = volume.get("availability_zone") or ""
    checks.append(check("volume_state", "pass",
                        "volume %s status=%s size=%sGiB az=%s"
                        % (volume.get("id") or volume_id, status, size, az)))
    attached_to = [str(a.get("server_id") or a.get("serverId") or "")
                   for a in (volume.get("attachments") or [])]

    if operation == "attach-volume":
        if status != "available":
            blockers.append("volume status is %s; attaching requires available" % status)
        if az and server and server["az"] and az != server["az"]:
            blockers.append("volume AZ %s differs from instance AZ %s" % (az, server["az"]))
    elif operation == "detach-volume":
        if server and attached_to and server["id"] not in attached_to:
            blockers.append("volume %s is not attached to instance %s"
                            % (volume_id, server["id"]))
        if status not in ("in-use", "attaching"):
            warnings.append("volume status is %s; detaching normally expects in-use" % status)
    elif operation == "resize-volume":
        if status not in ("in-use", "available"):
            blockers.append("volume status is %s; resize requires in-use (online) or available"
                            % status)
        if new_size is None:
            blockers.append("--new-size is required for resize-volume")
        else:
            try:
                target = int(new_size)
            except (TypeError, ValueError):
                blockers.append("--new-size must be an integer (GiB)")
            else:
                if size is not None and target <= int(size):
                    blockers.append("target size %sGiB must be greater than current %sGiB"
                                    % (target, size))
                if target > MAX_DATA_DISK_SIZE:
                    blockers.append("target size %sGiB exceeds the data disk limit %sGiB"
                                    % (target, MAX_DATA_DISK_SIZE))
    elif operation == "create-snapshot":
        if status not in ("in-use", "available"):
            warnings.append("volume status is %s; snapshot creation may fail (force=false)"
                            % status)


def check_boot_disk(server_id: str, volume_id: str, region: str,
                    checks: List[Dict[str, str]], blockers: List[str]) -> None:
    """Refuse to detach the boot disk (``bootIndex == 0`` in ListServerBlockDevices).

    The instance cannot boot once its system disk is detached, so the volume must be
    proven to be a data disk before the write API is allowed. When the block-device
    list cannot be read the check fails closed, like every other pre-flight lookup.
    """
    try:
        payload = hcloud("ECS", "ListServerBlockDevices", region, server_id=server_id)
    except HcloudError as exc:
        blockers.append("cannot verify whether volume %s is the boot disk of instance %s: %s"
                        % (volume_id, server_id, exc))
        return
    attachments = payload.get("volumeAttachments") or []
    target: Dict[str, Any] | None = None
    for item in attachments:
        attached_volume = str(item.get("volumeId") or item.get("volume_id") or "")
        if attached_volume and attached_volume == str(volume_id):
            target = item
            break
    if target is None:
        checks.append(check("boot_disk_guard", "fail",
                            "volume %s is not listed among the block devices of instance %s"
                            % (volume_id, server_id)))
        blockers.append("cannot confirm volume %s is a data disk: it is not listed in "
                        "ListServerBlockDevices for instance %s"
                        % (volume_id, server_id))
        return
    boot_index = target.get("bootIndex", target.get("boot_index"))
    device = str(target.get("device") or "")
    is_boot = str(boot_index).strip() == "0" or device in ("/dev/vda", "vda")
    checks.append(check("boot_disk_guard", "fail" if is_boot else "pass",
                        "volume %s bootIndex=%s device=%s"
                        % (volume_id, boot_index, device or "<unknown>")))
    if is_boot:
        blockers.append("refusing to detach the boot disk %s of instance %s "
                        "(bootIndex=%s device=%s); only data disks (bootIndex != 0) "
                        "may be detached"
                        % (volume_id, server_id, boot_index, device or "<unknown>"))


def check_volume_quota(server_id: str, region: str, checks: List[Dict[str, str]],
                       blockers: List[str]) -> None:
    try:
        payload = hcloud("ECS", "ListServerBlockDevices", region, server_id=server_id)
    except HcloudError as exc:
        blockers.append("cannot read block-device quota: %s" % exc)
        return
    quantity = payload.get("attachableQuantity") or {}
    free = quantity.get("free_blk")
    checks.append(check("volume_quota", "pass" if isinstance(free, int) and free > 0 else "fail",
                        "free block devices: %s (free_disk=%s, free_scsi=%s)"
                        % (free, quantity.get("free_disk"), quantity.get("free_scsi"))))
    if not isinstance(free, int) or free <= 0:
        blockers.append("no free block-device slot on the instance")


def check_nic_quota(server_id: str, region: str, checks: List[Dict[str, str]],
                    blockers: List[str]) -> List[Any]:
    try:
        payload = hcloud("ECS", "ListServerInterfaces", region, server_id=server_id)
    except HcloudError as exc:
        blockers.append("cannot read NIC attachments: %s" % exc)
        return []
    quantity = payload.get("attachableQuantity") or {}
    attachments = payload.get("interfaceAttachments") or []
    free = quantity.get("free_nic")
    checks.append(check("nic_quota", "pass" if isinstance(free, int) and free > 0 else "fail",
                        "free NICs: %s; attached NICs: %d" % (free, len(attachments))))
    if not isinstance(free, int) or free <= 0:
        blockers.append("no free NIC slot on the instance")
    return attachments


def check_port(server_id: str, port_id: str, region: str, operation: str,
               attachments: List[Any], checks: List[Dict[str, str]],
               blockers: List[str], warnings: List[str]) -> None:
    try:
        port = hcloud("VPC", "ShowPort/v3", region, port_id=port_id).get("port") or {}
    except HcloudError as exc:
        blockers.append("cannot read port %s: %s" % (port_id, exc))
        return
    sg_ids = [str(x) for x in (port.get("security_groups") or [])]
    checks.append(check("port_state", "pass",
                        "port %s status=%s security_groups=%s"
                        % (port.get("id") or port_id, port.get("status"), ",".join(sg_ids))))
    if operation == "detach-nic" and attachments and len(attachments) <= 1:
        blockers.append("refusing to detach the only remaining NIC of instance %s" % server_id)
    if operation == "switch-security-group" and not sg_ids:
        warnings.append("port reports no security group; the switch will attach the target group only")


def check_eip(eip_id: str, port_id: str | None, region: str, operation: str,
              checks: List[Dict[str, str]], blockers: List[str],
              warnings: List[str]) -> None:
    try:
        publicips = hcloud("EIP", "ListPublicips/v3", region, **{"id.1": eip_id}).get("publicips") or []
    except HcloudError as exc:
        blockers.append("cannot read EIP %s: %s" % (eip_id, exc))
        return
    if not publicips:
        blockers.append("EIP %s not found in this region" % eip_id)
        return
    eip = publicips[0]
    bound_to = eip.get("associate_instance_id")
    checks.append(check("eip_state", "pass",
                        "EIP %s status=%s bind_type=%s bound_to=%s"
                        % (eip.get("id") or eip_id, eip.get("status"),
                           eip.get("associate_instance_type"), bound_to)))
    if operation == "bind-eip":
        if bound_to and str(bound_to) != str(port_id):
            blockers.append("EIP %s is already bound to %s; unbind it first" % (eip_id, bound_to))
    elif operation == "unbind-eip":
        if not bound_to:
            blockers.append("EIP %s is not bound to any instance" % eip_id)
        elif port_id and str(bound_to) != str(port_id):
            warnings.append("EIP %s is bound to %s, not to the given port %s"
                            % (eip_id, bound_to, port_id))


def main() -> int:
    parser = argparse.ArgumentParser(description="ECS attach-resource pre-flight gate")
    parser.add_argument("--server-id", required=True, help="ECS instance ID")
    parser.add_argument("--operation", required=True, choices=OPERATIONS)
    parser.add_argument("--region", default=os.environ.get("HUAWEI_REGION", "cn-north-4"))
    parser.add_argument("--volume-id", help="EVS volume ID (volume operations)")
    parser.add_argument("--new-size", help="target size in GiB (resize-volume)")
    parser.add_argument("--port-id", help="NIC port ID (NIC / security-group / EIP operations)")
    parser.add_argument("--eip-id", help="EIP ID (bind-eip / unbind-eip)")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON only")
    args = parser.parse_args()

    checks: List[Dict[str, str]] = []
    blockers: List[str] = []
    warnings: List[str] = []

    try:
        server = resolve_server(args.server_id, args.region, checks, blockers)
        require_state(server, args.operation, blockers, warnings)

        if args.operation in ("attach-volume", "detach-volume", "resize-volume", "create-snapshot"):
            if not args.volume_id:
                blockers.append("--volume-id is required for %s" % args.operation)
            else:
                check_volume(args.volume_id, args.region, server, args.operation,
                             args.new_size, checks, blockers, warnings)
            if args.operation == "attach-volume":
                check_volume_quota(args.server_id, args.region, checks, blockers)
            elif args.operation == "detach-volume" and args.volume_id:
                check_boot_disk(args.server_id, args.volume_id, args.region,
                                checks, blockers)

        if args.operation in ("attach-nic", "detach-nic", "switch-security-group"):
            attachments = check_nic_quota(args.server_id, args.region, checks, blockers)
            if args.operation == "attach-nic":
                if not (args.port_id or os.environ.get("ATTACH_NIC_SUBNET_ID")):
                    warnings.append("no --port-id/ATTACH_NIC_SUBNET_ID given; resolve the subnet "
                                    "from the network topology before execution")
            elif not args.port_id:
                blockers.append("--port-id is required for %s" % args.operation)
            else:
                check_port(args.server_id, args.port_id, args.region, args.operation,
                           attachments, checks, blockers, warnings)

        if args.operation in ("bind-eip", "unbind-eip"):
            if not args.eip_id:
                blockers.append("--eip-id is required for %s" % args.operation)
            else:
                check_eip(args.eip_id, args.port_id, args.region, args.operation,
                          checks, blockers, warnings)
            if args.operation == "bind-eip" and not args.port_id:
                blockers.append("--port-id is required to bind an EIP to a NIC")
    except HcloudError as exc:
        if args.json:
            print(json.dumps({"ok": False, "operation": args.operation,
                              "checks": checks, "blockers": [str(exc)], "warnings": warnings},
                             ensure_ascii=False))
        else:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2

    result = {
        "ok": not blockers,
        "operation": args.operation,
        "region": args.region,
        "server": server,
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
        "confirmation_required": True,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("operation : %s" % result["operation"])
        if server:
            print("instance  : %s (%s) %s" % (server["name"], server["id"], server["status"]))
        for item in checks:
            print("  [%s] %-13s %s" % (item["status"], item["name"], item["detail"]))
        for item in warnings:
            print("  [warn] %s" % item)
        for item in blockers:
            print("  [block] %s" % item)
        print("verdict   : %s" % ("READY (ask for explicit confirmation)"
                                  if result["ok"] else "BLOCKED (fix the blockers first)"))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())