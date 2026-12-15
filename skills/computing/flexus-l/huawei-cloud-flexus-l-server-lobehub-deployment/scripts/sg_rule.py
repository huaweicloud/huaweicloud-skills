#!/usr/bin/env python3
# coding: utf-8
"""
Huawei Cloud Flexus L Instance LobeHub Deployment - Security Group Rule Configuration Module
"""

import os
import sys
import time, argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.lib import create_ingress_rule, get_security_group_id_by_name


def do_set_security_group_rule(
        ak: str,
        sk: str,
        region: str,
        security_token: str = None,
        group_name: str = "sg-default-smb",
        security_group_id: str = None,
        port: str = "3210",
        remote_ip: str = None,
):
    """Configure security group inbound port for LobeHub Web UI

    If security_group_id is provided, open the specified port on that security group directly.
    Otherwise, fall back to looking up the security group by group_name (legacy
    behavior for Flexus L instances).

    remote_ip: Source CIDR to allow. If None, caller must handle prompting.
    """
    print("=" * 60)
    print(f"        Configure Security Group to Allow Port {port}")
    print("=" * 60)
    print(f"  Region: {region}")
    print(f"  Source CIDR: {remote_ip or '(not specified)'}")

    # If an explicit security group id is given, use it directly.
    if security_group_id:
        print(f"\nOpening port {port} on security group: {security_group_id}")
        resp_rule = create_ingress_rule(
            ak, sk, region, security_group_id, port=port, remote_ip=remote_ip, security_token=security_token
        )
        if resp_rule.get("ok"):
            print(f"\nPort {port} has been allowed")
            return {"ok": True}
        else:
            print(resp_rule.get("text"))
            if resp_rule.get("error"):
                print(resp_rule.get("error").get("message"))
            return {"ok": False, "error": resp_rule.get("error")}

    print("\nSetting up security group inbound rule...")
    for i in range(10):
        resp_id = get_security_group_id_by_name(ak, sk, region, group_name, security_token)
        if resp_id.get("result"):
            resp_rule = create_ingress_rule(ak, sk, region, resp_id.get("result"), port=port, remote_ip=remote_ip, security_token=security_token)
            if resp_rule.get("ok"):
                print(f"\nPort {port} has been allowed")
                return {"ok": True}
            else:
                print(resp_rule.get("text"))
                if resp_rule.get("error"):
                    print(resp_rule.get("error").get("message"))
                return {"ok": False, "error": resp_rule.get("error")}
        else:
            time.sleep(10)
    else:
        print("\nFailed to get security group ID by name")
        return {"ok": False, "error": {"message": "Failed to get security group ID by name"}}
