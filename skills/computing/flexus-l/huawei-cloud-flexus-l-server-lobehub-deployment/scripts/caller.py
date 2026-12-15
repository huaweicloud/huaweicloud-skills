#!/usr/bin/env python3
# coding: utf-8
"""
Huawei Cloud Flexus L Instance One-Click LobeHub Deployment CLI Tool - Main Entry
"""

import argparse
import sys
import os


def _str2bool(v):
    """Parse string to bool, avoiding the classic argparse type=bool trap."""
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    if v.lower() in ('yes', 'true', 't', 'y', '1'):
        return True
    if v.lower() in ('no', 'false', 'f', 'n', '0'):
        return False
    raise argparse.ArgumentTypeError(f'Boolean value expected, got {v}')

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.utils import REGION_IDS, print_l_flavor_list, L_INSTANCE_FLAVORS, prompt_for_input
from scripts.deploy import (
    do_deploy_lobehub,
    _detect_os_via_coc,
    _do_deploy_lobehub_coc,
    _preflight_check_setup_sha256,
    OS_DISCLAIMER,
)
from scripts.lib import (
    list_flexus_l_instances,
)

CONSOLE_URL = "https://console.huaweicloud.com/smb/?/resource/list"


def show_main_menu():
    """Display main menu for user to select operation type"""
    print("=" * 60)
    print("     Flexus L Instance LobeHub Deployment Tool")
    print("=" * 60)
    print("Please select the operation you want to perform:")
    print("")
    print("  1. Deploy LobeHub (buy a new L instance, 90% resources dedicated)")
    print("  2. Deploy LobeHub on an existing server (60% resources, co-resident)")
    print("  3. Deploy LobeHub on an existing Flexus L instance (via COC, custom)")
    print("  4. List existing Flexus L instances")
    print("  5. View LobeHub Web UI access instructions")
    print("  0. Exit")
    print("")
    print("=" * 60)

    while True:
        try:
            choice = input("Please enter your choice (0-5): ")
            choice = int(choice)
            if choice in [0, 1, 2, 3, 4, 5]:
                return choice
            else:
                print("Invalid input. Please enter a number between 0 and 5")
        except ValueError:
            print("Invalid input. Please enter a number")


def show_webui_info():
    """Display Web UI access instructions"""
    print("=" * 60)
    print("          LobeHub Web UI Access Instructions")
    print("=" * 60)
    print("")
    print("Access URL: http://<Instance Public IP>:3210")
    print("")
    print("=" * 60)


def do_deploy_lobehub_existing(args):
    """Deploy LobeHub on an existing Flexus L instance via COC (custom resource_mode)"""
    print("=" * 60)
    print("        Deploy LobeHub on Existing Instance")
    print("=" * 60)

    ak = getattr(args, 'ak', None) or os.environ.get('HW_ACCESS_KEY')
    sk = getattr(args, 'sk', None) or os.environ.get('HW_SECRET_KEY')
    security_token = getattr(args, 'security_token', None) or os.environ.get('HW_SECURITY_TOKEN', None)

    if not ak or not sk:
        raise ValueError(
            "Huawei Cloud credentials not found. "
            "Please set environment variables: HW_ACCESS_KEY, HW_SECRET_KEY"
        )

    # Pre-flight: verify LOBEHUB_SETUP_SHA256 before deploying
    _preflight_check_setup_sha256()

    region = getattr(args, 'region', None)
    if not region:
        region = prompt_for_input("Region ID (e.g. cn-north-4)", required=True)

    resource_id = getattr(args, 'resource_id', None)
    if not resource_id:
        resource_id = prompt_for_input("Flexus L instance resource ID", required=True)

    # Resource mode: shared (60%) or dedicated (90%)
    resource_mode = getattr(args, 'resource_mode', None)
    if not resource_mode:
        print("\nResource allocation mode:")
        print("  shared    - LobeHub 占 60% 资源（共驻部署）")
        print("  dedicated - LobeHub 占 90% 资源（专属部署）")
        resource_mode = prompt_for_input(
            "Resource mode", required=True, default="shared", choices=["shared", "dedicated"]
        )

    # OS compatibility check (Path B)
    non_interactive = bool(getattr(args, 'non_interactive', False))
    print("\n[Step] Detecting OS on target instance via COC...")
    os_info = _detect_os_via_coc(resource_id, region, ak, sk, security_token)
    os_ok = os_info.get("ok")
    os_id = os_info.get("os_id", "") if os_ok else ""
    version_id = os_info.get("version_id", "") if os_ok else ""
    is_ubuntu_2404 = (os_id == "ubuntu" and version_id == "24.04")

    if not os_ok:
        print(f"[WARN] OS detection failed: {os_info.get('error', {}).get('message', '')}")
        print("[WARN] Cannot verify OS compatibility. Deployment may fail if not Ubuntu 24.04.")
        if not non_interactive:
            proceed = prompt_for_input(
                "Continue deployment without OS check?", required=False,
                default="n", choices=["y", "n"]
            )
            if proceed.lower() != "y":
                print("\nDeployment cancelled")
                return
    elif not is_ubuntu_2404:
        print(OS_DISCLAIMER.format(os_id=os_id, version_id=version_id))
        if not non_interactive:
            proceed = prompt_for_input(
                "\nContinue deployment on non-Ubuntu 24.04 system?",
                required=False, default="n", choices=["y", "n"]
            )
            if proceed.lower() != "y":
                print("\nDeployment cancelled. Recommend migrating to Ubuntu 24.04.")
                return
        else:
            print("[INFO] Non-interactive mode: proceeding with known OS compatibility risk.")
    else:
        print(f"[OK] OS verified: Ubuntu 24.04 (fully supported)")

    print(f"\nDeploying LobeHub on instance {resource_id} (region {region})...")
    print(f"  Resource mode: {resource_mode} ({'90%' if resource_mode == 'dedicated' else '60%'})")
    print("  This will install Docker, configure mirrors, and deploy LobeHub.")
    print("  The process may take 10-30 minutes depending on network speed.")

    result = _do_deploy_lobehub_coc(
        resource_id, region, resource_mode, ak, sk, security_token,
        poll_interval=getattr(args, 'poll_interval', None) or 30,
        poll_timeout=getattr(args, 'poll_timeout', None) or 2400,
    )
    if not result.get("ok"):
        print("\n" + "=" * 60)
        print("  DEPLOYMENT DID NOT COMPLETE")
        print("=" * 60)
        print(f"  Instance : {resource_id} (region {region})")
        print(f"  Status   : {result.get('status')}")
        print(f"  Reason   : {result.get('message')}")
        print("\n  Inspect the remote log with:")
        print("    tail -n 200 /tmp/lobehub_deploy.log")
        print("  Then re-run:")
        print(f"    python scripts/caller.py deploy-lobehub --region {region} --resource-id {resource_id}")
        print("=" * 60)
        sys.exit(1)


def do_list_instances(args):
    """List existing Flexus L instances"""
    print("=" * 60)
    print("        List Flexus L Instances")
    print("=" * 60)

    ak = getattr(args, 'ak', None) or os.environ.get('HW_ACCESS_KEY')
    sk = getattr(args, 'sk', None) or os.environ.get('HW_SECRET_KEY')
    security_token = getattr(args, 'security_token', None) or os.environ.get('HW_SECURITY_TOKEN', None)

    if not ak or not sk:
        raise ValueError(
            "Huawei Cloud credentials not found. "
            "Please set environment variables: HW_ACCESS_KEY, HW_SECRET_KEY"
        )

    region = getattr(args, 'region', None)
    if not region:
        region = prompt_for_input("Region ID (e.g. cn-north-4)", required=True)

    result = list_flexus_l_instances(region, ak, sk, security_token)
    if result.get("ok"):
        print(f"\n[OK] {result['text']}")
        instances = result.get("result", {}).get("instances", [])
        if instances:
            print(f"\n{'Instance ID':<40} {'Name':<25} {'Status':<15}")
            print("-" * 80)
            for inst in instances:
                inst_id = inst.get("instance_id") or inst.get("resource_id") or inst.get("id", "N/A")
                name = inst.get("instance_name") or inst.get("name", "N/A")
                status = inst.get("status") or inst.get("instance_status", "N/A")
                print(f"{str(inst_id):<40} {str(name):<25} {str(status):<15}")
        else:
            print("  No instances found.")
    else:
        print(f"\n[FAIL] Query failed")
        if result.get("error"):
            print(f"  Error: {result['error'].get('message')}")


def main():
    parser = argparse.ArgumentParser(
        description="One-Click Deployment of LobeHub on a Flexus L instance (Ubuntu 24.04) to Huawei Cloud",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode (shows menu with 6 options)
  python scripts/caller.py

  # Deploy on a NEW L instance (90% resources, dedicated)
  python scripts/caller.py deploy --deploy-mode new-instance --name my-lobehub \\
      --region cn-north-4 --plan-spec hf.medium.1.linux --period-type month --period-num 1 \\
      --deploy-lobehub --non-interactive

  # Deploy on an EXISTING server (60% resources, co-resident)
  python scripts/caller.py deploy --deploy-mode existing-server \\
      --region cn-north-4 --resource-id <instance_id> --non-interactive

  # Deploy LobeHub on an existing instance via COC (custom resource_mode)
  python scripts/caller.py deploy-lobehub --region cn-north-4 --resource-id <id>

  # List existing Flexus L instances
  python scripts/caller.py list --region cn-north-4
        """,
    )

    subparsers = parser.add_subparsers(dest='command', help='Available commands')

    deploy_parser = subparsers.add_parser('deploy', help='Deploy LobeHub (new instance or existing server)')
    deploy_parser.add_argument('--deploy-mode', choices=['new-instance', 'existing-server'], default=None,
                               help='Deployment mode: new-instance (buy L instance, 90%%) or existing-server (60%%)')
    deploy_parser.add_argument('--name', help='Instance name (required, user must provide)')
    deploy_parser.add_argument('--region', choices=REGION_IDS, help='Region ID')
    deploy_parser.add_argument('--plan-spec', choices=list(L_INSTANCE_FLAVORS.keys()),
                               help='Flavor code, e.g. hf.medium.1.linux (new-instance mode)')
    deploy_parser.add_argument('--resource-id', help='Flexus L instance resource ID (existing-server mode)')
    deploy_parser.add_argument('--resource-mode', choices=['shared', 'dedicated'], default=None,
                               help='Resource mode (existing-server only): shared=60%% co-resident, dedicated=90%% exclusive. Default: shared')
    deploy_parser.add_argument('--period-type', choices=['month', 'year'], default=None,
                               help='Subscription period type (default month, new-instance mode)')
    deploy_parser.add_argument('--period-num', type=int, default=None,
                               help='Subscription period number (default 1, new-instance mode)')
    deploy_parser.add_argument('--is-auto-renew', type=_str2bool, default=None, help='Auto renew (true/false)')
    deploy_parser.add_argument('--is-auto-pay', type=_str2bool, default=None, help='Auto pay (true/false)')
    deploy_parser.add_argument('--deploy-lobehub', default=None, action='store_const', const=True,
                               help='Force deploy LobeHub via COC after creation (Path A defaults to True; pass this flag to force-enable')
    deploy_parser.add_argument('--non-interactive', action='store_true', help='Non-interactive mode')
    deploy_parser.add_argument('--remote-ip', default=None, help='Source CIDR for security group rule (e.g. 203.0.113.0/24). If omitted, prompts interactively.')

    lobehub_parser = subparsers.add_parser('deploy-lobehub',
                                           help='Deploy LobeHub on an existing Flexus L instance via COC')
    lobehub_parser.add_argument('--region', choices=REGION_IDS, help='Region ID')
    lobehub_parser.add_argument('--resource-id', help='Flexus L instance resource ID')
    lobehub_parser.add_argument('--resource-mode', choices=['shared', 'dedicated'], default=None,
                                help='Resource mode: shared (60%%) or dedicated (90%%)')
    lobehub_parser.add_argument('--poll-interval', type=int, default=30,
                                help='Seconds between deployment status polls (default 30)')
    lobehub_parser.add_argument('--poll-timeout', type=int, default=2400,
                                help='Max seconds to wait for deployment to finish (default 2400 = 40 min)')
    lobehub_parser.add_argument('--non-interactive', action='store_true', help='Non-interactive mode')
    lobehub_parser.add_argument('--remote-ip', default=None, help='Source CIDR for security group rule (e.g. 203.0.113.0/24). If omitted, prompts interactively.')

    list_parser = subparsers.add_parser('list', help='List existing Flexus L instances')
    list_parser.add_argument('--region', choices=REGION_IDS, help='Region ID')

    args = parser.parse_args()

    try:
        if args.command == 'deploy':
            do_deploy_lobehub(args)
        elif args.command == 'deploy-lobehub':
            do_deploy_lobehub_existing(args)
        elif args.command == 'list':
            do_list_instances(args)
        else:
            choice = show_main_menu()
            if choice == 0:
                print("Exiting program")
                sys.exit(0)
            elif choice == 1:
                args = argparse.Namespace(deploy_mode='new-instance')
                do_deploy_lobehub(args)
            elif choice == 2:
                args = argparse.Namespace(deploy_mode='existing-server')
                do_deploy_lobehub(args)
            elif choice == 3:
                args = argparse.Namespace(command='deploy-lobehub')
                do_deploy_lobehub_existing(args)
            elif choice == 4:
                args = argparse.Namespace(command='list')
                do_list_instances(args)
            elif choice == 5:
                show_webui_info()
    except ValueError as e:
        print(f"\n[ERROR] {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\nUser interrupted operation")
        sys.exit(0)


if __name__ == '__main__':
    main()
