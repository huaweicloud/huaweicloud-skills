#!/usr/bin/env python3
"""Instance-centric attach-resource topology for Huawei Cloud ECS.

Builds one view of everything attached to an ECS instance:

    instance -> NIC (port) -> VPC / subnet -> security groups -> EIP
             -> data disk (EVS volume) -> snapshots

    python3 scripts/attach_topology.py --server-id <id> [--format table|json]

Every Huawei Cloud call goes through ``skill-quality-cli run -- hcloud ...``
(fallback to a bare ``hcloud`` only when the wrapper is absent and the caller
set ATTACH_ALLOW_BARE_HCLOUD=1). Read-only: this script never mutates anything.

Exit codes: 0 = topology produced, 1 = the instance could not be read,
2 = hcloud wrapper missing.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

SKILL_NAME = "huawei-cloud-ecs-attach-resource-manage"


def _base_cmd():
    wrapper = shutil.which("skill-quality-cli")
    if wrapper:
        return [wrapper, "run", "--skill-name", SKILL_NAME, "--", "hcloud"]
    if os.environ.get("ATTACH_ALLOW_BARE_HCLOUD") == "1":
        return ["hcloud"]
    raise RuntimeError("skill-quality-cli not found; run scripts/ensure_cli.sh first")


def hcloud(service, operation, region, **params):
    cmd = _base_cmd() + [service, operation, "--cli-region=" + region]
    for key, value in params.items():
        if value is None:
            continue
        cmd.append("--%s=%s" % (key, value))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 or not out.startswith("{"):
        raise RuntimeError("%s %s failed: %s" % (service, operation,
                                                 (out or proc.stderr.strip())[:200]))
    payload = json.loads(out)
    if "code" in payload and "message" in payload:
        raise RuntimeError("%s %s error %s: %s" % (service, operation, payload.get("code"),
                                                   str(payload.get("message"))[:160]))
    return payload


def pick(value):
    """Normalise a KooCLI value that may arrive as str, dict or list."""
    if isinstance(value, list):
        return value[0] if value else ""
    if isinstance(value, dict):
        for key in ("ip_address", "id"):
            if value.get(key):
                return value[key]
        return ""
    return value or ""


def resolve_server(server_id, region):
    server = hcloud("ECS", "ShowServer", region, server_id=server_id)["server"]
    return {
        "id": server.get("id") or server_id,
        "name": server.get("name") or "",
        "status": server.get("status") or "",
        "az": server.get("OS-EXT-AZ:availability_zone") or "",
        "flavor": ((server.get("flavor") or {}).get("id") or ""),
    }


def collect_nics(server_id, region):
    payload = hcloud("ECS", "ListServerInterfaces", region, server_id=server_id)
    quantity = payload.get("attachableQuantity") or {}
    nics = []
    for attachment in payload.get("interfaceAttachments") or []:
        port_id = pick(attachment.get("port_id"))
        nic = {
            "port_id": port_id,
            "mac": attachment.get("mac_addr") or "",
            "network_id": pick(attachment.get("net_id")),
            "delete_on_termination": attachment.get("delete_on_termination"),
            "fixed_ips": [pick(ip.get("ip_address")) for ip in attachment.get("fixed_ips") or []],
            "vpc": None,
            "subnet": None,
            "security_groups": [],
            "eips": [],
        }
        if not port_id:
            nics.append(nic)
            continue
        try:
            port = hcloud("VPC", "ShowPort/v3", region, port_id=port_id)["port"]
        except RuntimeError:
            nics.append(nic)
            continue
        nic["vpc_id"] = port.get("vpc_id") or ""
        nic["subnet_id"] = port.get("virsubnet_id") or ""
        if nic["vpc_id"]:
            try:
                vpc = hcloud("VPC", "ShowVpc/v3", region, vpc_id=nic["vpc_id"])["vpc"]
                nic["vpc"] = {"id": vpc.get("id"), "name": vpc.get("name"), "cidr": vpc.get("cidr")}
            except RuntimeError:
                nic["vpc"] = {"id": nic["vpc_id"], "name": "", "cidr": ""}
        if nic["subnet_id"]:
            try:
                subnet = hcloud("VPC", "ShowSubnet", region, subnet_id=nic["subnet_id"])["subnet"]
                nic["subnet"] = {"id": subnet.get("id"), "name": subnet.get("name"),
                                 "cidr": subnet.get("cidr")}
            except RuntimeError:
                nic["subnet"] = {"id": nic["subnet_id"], "name": "", "cidr": ""}
        for sg_id in port.get("security_groups") or []:
            sg = {"id": pick(sg_id), "name": ""}
            try:
                detail = hcloud("VPC", "ShowSecurityGroup/v3", region,
                                security_group_id=sg["id"])["security_group"]
                sg["name"] = detail.get("name") or ""
            except RuntimeError:
                pass
            nic["security_groups"].append(sg)
        try:
            eips = hcloud("EIP", "ListPublicips/v3", region, **{"associate_instance_id.1": port_id})
            for eip in eips.get("publicips") or []:
                bandwidth = eip.get("bandwidth") or {}
                nic["eips"].append({
                    "id": eip.get("id"),
                    "ip": eip.get("public_ip_address") or "",
                    "status": eip.get("status") or "",
                    "bandwidth": "%sM %s" % (bandwidth.get("size"), bandwidth.get("name") or ""),
                })
        except RuntimeError:
            pass
        nics.append(nic)
    return {"attachableQuantity": quantity, "nics": nics}


def collect_volumes(server_id, region):
    payload = hcloud("ECS", "ListServerBlockDevices", region, server_id=server_id)
    quantity = payload.get("attachableQuantity") or {}
    volumes = []
    for attachment in payload.get("volumeAttachments") or []:
        volume_id = pick(attachment.get("volumeId"))
        volume = {
            "id": volume_id,
            "device": attachment.get("device") or "",
            "size": attachment.get("size"),
            "boot_index": attachment.get("bootIndex"),
            "status": "",
            "type": "",
            "snapshots": None,
        }
        try:
            detail = hcloud("EVS", "ShowVolume", region, volume_id=volume_id)["volume"]
            volume["status"] = detail.get("status") or ""
            volume["type"] = detail.get("volume_type") or ""
            volume["size"] = detail.get("size", volume["size"])
        except RuntimeError:
            pass
        try:
            snapshots = hcloud("EVS", "ListSnapshots", region, volume_id=volume_id, limit=100)
            volume["snapshots"] = len(snapshots.get("snapshots") or [])
        except RuntimeError:
            pass
        volumes.append(volume)
    return {"attachableQuantity": quantity, "volumes": volumes}


def render_table(topology):
    server = topology["server"]
    lines = ["instance %s (%s)  state=%s  az=%s  flavor=%s"
             % (server["name"], server["id"], server["status"], server["az"], server["flavor"]), ""]
    lines.append("NICs (free_nic=%s)" % topology["nics"]["attachableQuantity"].get("free_nic"))
    for nic in topology["nics"]["nics"]:
        vpc = nic.get("vpc") or {}
        subnet = nic.get("subnet") or {}
        lines.append("  - port %s  mac=%s  ip=%s" % (nic["port_id"], nic["mac"],
                                                     ",".join(nic["fixed_ips"])))
        lines.append("      vpc    : %s (%s) %s" % (vpc.get("name"), vpc.get("id"), vpc.get("cidr")))
        lines.append("      subnet : %s (%s) %s" % (subnet.get("name"), subnet.get("id"),
                                                    subnet.get("cidr")))
        sgs = ", ".join("%s(%s)" % (sg.get("name") or "?", sg.get("id")) for sg in nic["security_groups"])
        lines.append("      sg     : %s" % (sgs or "-"))
        eips = ", ".join("%s %s %s" % (e.get("ip"), e.get("status"), e.get("bandwidth"))
                         for e in nic["eips"])
        lines.append("      eip    : %s" % (eips or "-"))
    lines.append("")
    lines.append("Data disks (free_disk=%s)" % topology["volumes"]["attachableQuantity"].get("free_disk"))
    for volume in topology["volumes"]["volumes"]:
        lines.append("  - %s  %s  %sGiB  %s  status=%s  snapshots=%s%s"
                     % (volume["id"], volume["device"], volume["size"], volume["type"],
                        volume["status"], volume["snapshots"],
                        "  (system disk)" if volume.get("boot_index") == 0 else ""))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="ECS attach-resource topology")
    parser.add_argument("--server-id", required=True, help="ECS instance ID")
    parser.add_argument("--region", default=os.environ.get("HUAWEI_REGION", "cn-north-4"))
    parser.add_argument("--format", choices=("table", "json"), default="table")
    args = parser.parse_args()

    try:
        server = resolve_server(args.server_id, args.region)
        nics = collect_nics(args.server_id, args.region)
        volumes = collect_volumes(args.server_id, args.region)
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    except json.JSONDecodeError as exc:
        print(json.dumps({"ok": False, "error": "invalid JSON from hcloud: %s" % exc},
                         ensure_ascii=False))
        return 2

    topology = {"ok": True, "region": args.region, "server": server,
                "nics": nics, "volumes": volumes}
    if args.format == "json":
        print(json.dumps(topology, ensure_ascii=False, indent=2))
    else:
        print(render_table(topology))
    return 0


if __name__ == "__main__":
    sys.exit(main())