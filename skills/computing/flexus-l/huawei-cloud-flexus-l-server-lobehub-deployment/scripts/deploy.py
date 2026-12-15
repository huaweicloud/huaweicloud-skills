#!/usr/bin/env python3
# coding: utf-8
"""
Huawei Cloud Flexus L Instance One-Click LobeHub Deployment Module

Supports two deployment modes:
  1. new-instance: Create a new Flexus L instance (Ubuntu 24.04) → deploy LobeHub (90% resources, dedicated)
  2. existing-server: Deploy LobeHub on an existing server via COC (60% resources, co-resident)
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.lib import (
    L_INSTANCE_FLAVORS,
    L_INSTANCE_UBUNTU_IMAGE,
    create_flexus_l_instance,
    list_flexus_l_instances,
    deploy_lobehub_via_coc,
    poll_lobehub_deploy_status,
    coc_create_script,
    coc_execute_script,
)
from scripts.sg_rule import do_set_security_group_rule
from scripts.utils import (
    print_region_list,
    prompt_for_input,
    REGION_IDS,
    get_region_id_by_name,
    REGIONS,
    print_l_flavor_list,
)

VALID_PERIOD_TYPES = ["month", "year"]
VALID_DEPLOY_MODES = ["new-instance", "existing-server"]
VALID_RESOURCE_MODES = ["shared", "dedicated"]


def _preflight_check_setup_sha256():
    """Pre-flight check: validate LOBEHUB_SETUP_SHA256 format if set.

    setup.sh 只在云实例上下载一次（由 lobehub.sh 的 run_official_setup() 执行）：
      1. 实例上下载 setup.sh
      2. 计算 SHA256
      3. 如果用户设了 LOBEHUB_SETUP_SHA256，比对是否一致（防版本漂移）
      4. 如果没设，直接采用本次下载的值，打印出来供下次固定

    本函数只做格式校验，不下载任何文件。
    """
    sha256 = os.environ.get("LOBEHUB_SETUP_SHA256", "").strip()

    if not sha256:
        print("[INFO] LOBEHUB_SETUP_SHA256 未设置，实例上下载后将自动计算并采用")
        return

    # 校验格式：64 位十六进制
    if len(sha256) != 64 or not all(c in "0123456789abcdefABCDEF" for c in sha256):
        print("\n" + "=" * 60)
        print("  [FAIL] LOBEHUB_SETUP_SHA256 格式错误")
        print("=" * 60)
        print(f"  期望: 64 位十六进制字符串 (如 a1b2c3...)")
        print(f"  实际: {sha256[:80]}{'...' if len(sha256) > 80 else ''}")
        print("=" * 60)
        raise ValueError(f"LOBEHUB_SETUP_SHA256 必须为 64 位 hex，当前 {len(sha256)} 字符")

    print(f"[OK] LOBEHUB_SETUP_SHA256 校验通过 ({sha256[:12]}...{sha256[-8:]})")


def _print_resource_allocation(resource_mode):
    """Print detailed resource allocation description for the given mode."""
    if resource_mode == "dedicated":
        print("\n" + "=" * 62)
        print("  资源分配说明 — dedicated（专属模式，LobeHub 占 90%）")
        print("=" * 62)
        print("  LobeHub Service  : 30% CPU / 内存")
        print("  LobeHub Sandbox  : 60% CPU / 内存")
        print("  系统保留           : 10%（OS + Docker Daemon，无其他共驻服务）")
        print("-" * 62)
        print("  适用场景：服务器由 LobeHub 独占，不运行其他业务服务")
        print("  参数理由：新购实例无存量负载，可将绝大部分资源分配给")
        print("            LobeHub 应用和沙箱，仅保留最低系统开销")
        print("=" * 62)
    else:
        print("\n" + "=" * 62)
        print("  资源分配说明 — shared（共驻模式，LobeHub 占 60%）")
        print("=" * 62)
        print("  LobeHub Service  : 20% CPU / 内存")
        print("  LobeHub Sandbox  : 40% CPU / 内存")
        print("  系统保留           : 40%（OS + Docker Daemon + 其他共驻服务）")
        print("-" * 62)
        print("  适用场景：服务器上还运行其他服务（数据库、Web 站点等）")
        print("  参数理由：需为已有业务预留充足资源，避免 LobeHub")
        print("            抢占导致其他服务 OOM 或响应变慢")
        print("=" * 62)


def _detect_os_via_coc(resource_id, region_id, ak, sk, security_token):
    """
    Detect the OS distribution of a Flexus L instance via COC.
    Executes `cat /etc/os-release` remotely and parses ID / VERSION_ID.

    Returns: dict {ok, os_id, version_id, raw, error}
    """
    script_content = "#!/bin/bash\ncat /etc/os-release\n"

    create_result = coc_create_script(
        name=f"OS-Detect-{int(time.time())}",
        script_type="SHELL",
        content=script_content,
        description="Detect OS distribution via /etc/os-release",
        risk_level="LOW",
        ak=ak,
        sk=sk,
        security_token=security_token,
    )
    if not create_result.get("ok"):
        return {"ok": False, "error": create_result.get("error"), "raw": ""}

    script_uuid = create_result.get("result", {}).get("script_uuid")
    if not script_uuid:
        return {"ok": False, "error": {"message": "No script_uuid"}, "raw": ""}

    target_instances = [{
        "resource_id": resource_id,
        "region_id": region_id,
        "provider": "HCSS",
        "type": "L-INSTANCE",
    }]

    exec_result = coc_execute_script(
        script_uuid=script_uuid,
        execute_user="root",
        timeout=60,
        success_rate=100.0,
        target_instances=target_instances,
        rotation_strategy="CONTINUE",
        wait_for_complete=True,
        ak=ak,
        sk=sk,
        security_token=security_token,
    )

    if not exec_result.get("ok"):
        return {"ok": False, "error": exec_result.get("error"), "raw": ""}

    output = exec_result.get("result", {}).get("output", "")
    os_id = ""
    version_id = ""
    for line in output.splitlines():
        if line.startswith("ID="):
            os_id = line.split("=", 1)[1].strip().strip('"').strip("'")
        elif line.startswith("VERSION_ID="):
            version_id = line.split("=", 1)[1].strip().strip('"').strip("'")

    return {
        "ok": True,
        "os_id": os_id,
        "version_id": version_id,
        "raw": output,
        "error": None,
    }


# OS compatibility disclaimer text (Path B only, non-Ubuntu 24.04)
OS_DISCLAIMER = """⚠️ OS 兼容性免责声明

部署脚本 lobehub.sh 默认适配 Ubuntu 24.04，在此环境下经过完整测试。
检测到目标服务器 OS: {os_id} {version_id}

若非 Ubuntu 24.04，部署可能因以下差异失败：
- CentOS/RHEL/AlmaLinux/Rocky：SELinux=enforcing 可能拦截 docker.sock 挂载和卷写入；firewalld 可能拦截 3210 端口
- Alpine：BusyBox 的 grep 不支持 -P（Perl 正则），可能导致 OS 检测失败
- openSUSE/SLES：无 zypper 安装分支，走 fallback 可能失败
- Arch/Manjaro：pacman 数据库未刷新可能导致安装失败
- 最小化镜像：可能缺 curl/gpg 等预装工具
- OpenRC 系统（Alpine/Gentoo）：docker 启动命令不兼容

建议迁移到 Ubuntu 24.04 后再部署以获得最佳兼容性。"""


def _get_arg(args, name, default=None):
    """Read an attribute from args safely."""
    return args[name] if isinstance(args, dict) else getattr(args, name, default)


def do_deploy_lobehub(args):
    """
    Deploy LobeHub on Huawei Cloud.

    Two modes supported:
      - new-instance: Buy a new Flexus L instance, deploy LobeHub with 90% resources (dedicated)
      - existing-server: Deploy LobeHub on an existing server with 60% resources (co-resident)
    """
    print("=" * 60)
    print("        LobeHub One-Click Deployment")
    print("=" * 60)

    # 1. Credentials
    ak = _get_arg(args, 'ak', None) or os.environ.get('HW_ACCESS_KEY')
    sk = _get_arg(args, 'sk', None) or os.environ.get('HW_SECRET_KEY')
    security_token = _get_arg(args, 'security_token', None) or os.environ.get('HW_SECURITY_TOKEN', None)

    if not ak or not sk:
        raise ValueError(
            "Huawei Cloud credentials not found. "
            "Please set environment variables: HW_ACCESS_KEY, HW_SECRET_KEY"
        )

    # 1.5 Pre-flight: verify LOBEHUB_SETUP_SHA256 before creating any resources
    _preflight_check_setup_sha256()

    non_interactive = bool(_get_arg(args, 'non_interactive', False))

    # 2. Deployment mode selection
    deploy_mode = _get_arg(args, 'deploy_mode', None)
    if not deploy_mode:
        if non_interactive:
            deploy_mode = "new-instance"
        else:
            print("\n请选择部署方式:")
            print("  1. 购买新的 L 实例来部署 LobeHub（专属部署，分配 90% 资源）")
            print("  2. 在已有的服务器上部署 LobeHub（共驻部署，分配 60% 资源）")
            print()
            mode_choice = prompt_for_input(
                "请选择部署方式", required=True, default="1", choices=["1", "2"]
            )
            deploy_mode = "new-instance" if mode_choice == "1" else "existing-server"

    if deploy_mode not in VALID_DEPLOY_MODES:
        raise ValueError(f"Invalid deploy_mode: {deploy_mode}. Valid: {VALID_DEPLOY_MODES}")

    if deploy_mode == "new-instance":
        resource_mode = "dedicated"
        print(f"\n[Mode] 购买新 L 实例部署（专属模式，LobeHub 占 90% 资源）")
        _print_resource_allocation("dedicated")
        _deploy_new_instance(args, ak, sk, security_token, non_interactive, resource_mode)
    else:
        resource_mode = _get_arg(args, 'resource_mode', None)
        if resource_mode is None:
            if non_interactive:
                resource_mode = "shared"
            else:
                print("\n请在以下两种资源分配模式中选择：")
                _print_resource_allocation("shared")
                print()
                _print_resource_allocation("dedicated")
                print()
                resource_mode = prompt_for_input(
                    "请输入选择的模式 (shared/dedicated)",
                    required=True,
                    default="shared",
                    choices=VALID_RESOURCE_MODES,
                )
        if resource_mode not in VALID_RESOURCE_MODES:
            raise ValueError(f"Invalid resource_mode: {resource_mode}")
        pct = 90 if resource_mode == "dedicated" else 60
        print(f"\n[Mode] 在已有服务器上部署（{resource_mode} 模式，LobeHub 占 {pct}% 资源）")
        _deploy_existing_server(args, ak, sk, security_token, non_interactive, resource_mode)


def _deploy_new_instance(args, ak, sk, security_token, non_interactive, resource_mode):
    """Mode 1: Buy a new Flexus L instance and deploy LobeHub with 90% resources."""

    # 1. Instance name (required, user decides; default shown with timestamp)
    instance_name = _get_arg(args, 'name', None)
    if not instance_name:
        if non_interactive:
            print("[ERROR] --name is required in non-interactive mode. Please specify the instance name.")
            return
        from datetime import datetime
        default_name = f"lobehub-{datetime.now().strftime('%Y%m%d%H%M')}"
        instance_name = prompt_for_input(
            f"Instance name (press Enter to use default: {default_name}, or type your own)",
            required=False, default=default_name
        )

    # 2. Region
    region = _get_arg(args, 'region', None)
    if not region:
        print_region_list()
        user_input = prompt_for_input("Target region", required=True)
        region = get_region_id_by_name(user_input)
        while region not in REGION_IDS:
            print(f"Error: '{region}' is not a valid region.")
            print_region_list()
            user_input = prompt_for_input("Please re-enter target region", required=True)
            region = get_region_id_by_name(user_input)

    region_name = REGIONS.get(region, region)

    # 3. Plan spec (flavor)
    plan_spec = _get_arg(args, 'plan_spec', None)
    if not plan_spec:
        print("\nAvailable Flexus L instance flavors (Ubuntu 24.04):")
        print_l_flavor_list()
        plan_spec = prompt_for_input(
            "Flavor code", required=True, choices=list(L_INSTANCE_FLAVORS.keys())
        )
    if plan_spec not in L_INSTANCE_FLAVORS:
        raise ValueError(f"Invalid plan_spec: {plan_spec}")

    # 4. Period config
    period_type = _get_arg(args, 'period_type', None)
    if not period_type:
        period_type = prompt_for_input(
            "Period type", required=True, default="month", choices=VALID_PERIOD_TYPES
        )

    period_num_raw = _get_arg(args, 'period_num', None)
    if not period_num_raw:
        period_num_raw = prompt_for_input(
            "Period number", required=True, default="1"
        )
    period_num = int(period_num_raw)

    is_auto_renew = _get_arg(args, 'is_auto_renew', None)
    if is_auto_renew is None and not non_interactive:
        is_auto_renew_str = prompt_for_input(
            "Auto renew? (y/n)", required=False, default="n", choices=["y", "n"]
        )
        is_auto_renew = is_auto_renew_str.lower() == "y"
    else:
        is_auto_renew = bool(is_auto_renew) if is_auto_renew is not None else False

    is_auto_pay = _get_arg(args, 'is_auto_pay', None)
    if is_auto_pay is None:
        is_auto_pay = True  # default auto-pay for prePaid

    # 5. Summary & confirmation
    print("\n" + "=" * 60)
    print("Flexus L Deployment Configuration:")
    print(f"  Instance Name : {instance_name or 'Auto-generated'}")
    print(f"  Region        : {region} ({region_name})")
    print(f"  Image         : Ubuntu 24.04")
    print(f"  Flavor        : {plan_spec}")
    print(f"  Specs         : {L_INSTANCE_FLAVORS[plan_spec]}")
    print(f"  Billing       : prePaid ({period_type} x {period_num})")
    print(f"  Auto Renew   : {is_auto_renew}")
    print(f"  Auto Pay     : {is_auto_pay}")
    print(f"  Resource Mode: dedicated (LobeHub 90%)")
    print("=" * 60)

    print("\n** Cost Notice **: Flexus L instances are subscription-based. "
          "Deployment will incur costs. Please ensure your account has sufficient balance.")

    if not non_interactive:
        confirm = prompt_for_input(
            "Confirm deployment?", required=False, default="y", choices=["y", "n"]
        )
        if confirm.lower() != "y":
            print("\nDeployment cancelled")
            return

    # 6. Execute deployment
    print("\nCreating Flexus L instance...")
    result = create_flexus_l_instance(
        instance_name=instance_name,
        region=region,
        ak=ak,
        sk=sk,
        security_token=security_token,
        plan_spec=plan_spec,
        image_name=L_INSTANCE_UBUNTU_IMAGE["image_name"],
        image_version=L_INSTANCE_UBUNTU_IMAGE["image_version"],
        period_type=period_type,
        period_num=period_num,
        is_auto_renew=is_auto_renew,
        is_auto_pay=is_auto_pay,
    )

    if not result.get("ok"):
        print(f"\n[FAIL] Deployment failed")
        if result.get("error"):
            print(f"  Error Code: {result['error'].get('code')}")
            print(f"  Error Message: {result['error'].get('message')}")
        return

    print(f"\n[OK] {result['text']}")
    r = result.get("result", {})
    order_id = r.get("order_id", "")
    instance_ids = r.get("instance_ids", [])
    print(f"  Order ID    : {order_id or 'Unknown'}")
    print(f"  Instance IDs: {instance_ids if instance_ids else 'Pending (async job)'}")

    if not instance_ids:
        print("\n[INFO] Instance ID not yet available. To deploy LobeHub,")
        print("       please wait for the instance to be created and re-run with instance ID.")
        return

    instance_id = instance_ids[0]

    # 6.5 Poll instance status until ACTIVE before COC dispatch
    print(f"\n[INFO] Waiting for instance {instance_id} to become ACTIVE...")
    max_poll = 30
    polled = 0
    while polled < max_poll:
        lst = list_flexus_l_instances(region=region, ak=ak, sk=sk, security_token=security_token)
        if lst.get("ok"):
            insts = lst.get("result", {}).get("instances", [])
            inst = next((i for i in insts if i.get("id") == instance_id or i.get("instance_id") == instance_id), None)
            if inst:
                status = (inst.get("status") or inst.get("instance_status", "")).upper()
                print(f"  Instance status: {status} ({polled * 10}s elapsed)")
                if status == "ACTIVE":
                    print("[OK] Instance is ACTIVE, proceeding with COC deployment.")
                    break
                if status in ("FAILED", "ERROR", "DELETED"):
                    print(f"[ERROR] Instance entered terminal state: {status}")
                    return
        else:
            print(f"  [WARN] Status query failed: {lst.get('text', 'unknown')}")
        polled += 1
        time.sleep(10)
    if polled >= max_poll:
        print(f"[WARN] Instance not ACTIVE after {max_poll * 10}s. Proceeding anyway (COC may fail).")

    # 7. Post-deployment: deploy LobeHub via COC (Path A defaults to True)
    deploy_lobehub_flag = _get_arg(args, 'deploy_lobehub', None)
    if deploy_lobehub_flag is None:
        if non_interactive:
            # Path A 非交互模式默认继续部署 LobeHub
            deploy_lobehub_flag = True
        else:
            dl = prompt_for_input(
                "Deploy LobeHub via COC script delivery now?",
                required=False, default="y", choices=["y", "n"]
            )
            deploy_lobehub_flag = dl.lower() == "y"

    if deploy_lobehub_flag:
        deploy_result = _do_deploy_lobehub_coc(instance_id, region, resource_mode, ak, sk, security_token)
        port_opened = _do_open_security_group_port(region, ak, sk, security_token, remote_ip=getattr(args, 'remote_ip', None), non_interactive=non_interactive)
        public_ip = _get_instance_public_ip(instance_id, region, ak, sk, security_token)
        if not deploy_result.get("ok"):
            print("\n" + "=" * 60)
            print("  DEPLOYMENT DID NOT COMPLETE")
            print("=" * 60)
            print(f"  Instance  : {instance_id} (region {region})")
            print(f"  Status    : {deploy_result.get('status')}")
            print(f"  Reason    : {deploy_result.get('message')}")
            print("\n  The instance is running and billing. Inspect the remote log with:")
            print("    tail -n 200 /tmp/lobehub_deploy.log")
            print("  Then re-run deployment on the same instance:")
            print(f"    python scripts/caller.py deploy-lobehub --region {region} --resource-id {instance_id}")
            print("=" * 60)
        _print_deployment_result(instance_id, region, public_ip, port_opened=port_opened)


def _deploy_existing_server(args, ak, sk, security_token, non_interactive, resource_mode):
    """Mode 2: Deploy LobeHub on an existing server with 60% resources (co-resident)."""

    # 1. Region
    region = _get_arg(args, 'region', None)
    if not region:
        print_region_list()
        user_input = prompt_for_input("Target region", required=True)
        region = get_region_id_by_name(user_input)
        while region not in REGION_IDS:
            print(f"Error: '{region}' is not a valid region.")
            print_region_list()
            user_input = prompt_for_input("Please re-enter target region", required=True)
            region = get_region_id_by_name(user_input)

    # 2. Resource ID (instance ID)
    resource_id = _get_arg(args, 'resource_id', None)
    if not resource_id:
        # Optionally list instances to help user pick
        list_now = prompt_for_input(
            "List existing Flexus L instances to find the ID?", required=False,
            default="y", choices=["y", "n"]
        )
        if list_now.lower() == "y":
            list_result = list_flexus_l_instances(region, ak, sk, security_token)
            if list_result.get("ok"):
                instances = list_result.get("result", {}).get("instances", [])
                if instances:
                    print(f"\n{'Instance ID':<40} {'Name':<25} {'Status':<15}")
                    print("-" * 80)
                    for inst in instances:
                        inst_id = inst.get("instance_id") or inst.get("resource_id") or inst.get("id", "N/A")
                        name = inst.get("instance_name") or inst.get("name", "N/A")
                        status = inst.get("status") or inst.get("instance_status", "N/A")
                        print(f"{str(inst_id):<40} {str(name):<25} {str(status):<15}")
                else:
                    print("  No instances found in this region.")
            else:
                print(f"[WARN] Could not list instances: {list_result.get('error', {}).get('message', '')}")

        resource_id = prompt_for_input("Flexus L instance resource ID", required=True)

    # 3. OS compatibility check (Path B only)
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

    # 4. Summary
    pct = 90 if resource_mode == "dedicated" else 60
    print("\n" + "=" * 60)
    print("LobeHub Deployment on Existing Server:")
    print(f"  Region       : {region}")
    print(f"  Instance ID  : {resource_id}")
    print(f"  Resource Mode: {resource_mode} (LobeHub {pct}%)")
    if os_ok:
        print(f"  OS           : {os_id} {version_id}")
    print("=" * 60)

    if not non_interactive:
        confirm = prompt_for_input(
            "Confirm deployment?", required=False, default="y", choices=["y", "n"]
        )
        if confirm.lower() != "y":
            print("\nDeployment cancelled")
            return

    # 4. Deploy LobeHub via COC
    deploy_result = _do_deploy_lobehub_coc(resource_id, region, resource_mode, ak, sk, security_token)

    # 5. Open security group port for LobeHub Web UI
    port_opened = _do_open_security_group_port(region, ak, sk, security_token, remote_ip=getattr(args, 'remote_ip', None), non_interactive=non_interactive)

    # 6. Get public IP and print access information
    public_ip = _get_instance_public_ip(resource_id, region, ak, sk, security_token)
    if not deploy_result.get("ok"):
        print("\n" + "=" * 60)
        print("  DEPLOYMENT DID NOT COMPLETE")
        print("=" * 60)
        print(f"  Instance  : {resource_id} (region {region})")
        print(f"  Status    : {deploy_result.get('status')}")
        print(f"  Reason    : {deploy_result.get('message')}")
        print("\n  Inspect the remote log with:")
        print("    tail -n 200 /tmp/lobehub_deploy.log")
        print("  Then re-run deployment on the same instance:")
        print(f"    python scripts/caller.py deploy-lobehub --region {region} --resource-id {resource_id}")
        print("=" * 60)
    _print_deployment_result(resource_id, region, public_ip, port_opened=port_opened)


def _do_open_security_group_port(region, ak, sk, security_token, remote_ip=None, non_interactive=False):
    """Open security group inbound port 3210 for LobeHub Web UI access.

    Asks user for confirmation and CIDR before opening. Does NOT default to 0.0.0.0/0.
    Returns True if port was opened, False if skipped.
    """
    if not remote_ip:
        if non_interactive:
            print("\n[SKIP] Security group port not opened: --remote-ip not specified in non-interactive mode.")
            print("       Please manually open port 3210 in the security group rules with your desired CIDR.")
            return False
        # Interactive: ask user for confirmation
        print("\n" + "=" * 60)
        print("  Security Group Port Opening Confirmation")
        print("=" * 60)
        print("  LobeHub Web UI needs port 3210 opened for external access.")
        print("  WARNING: Do NOT use 0.0.0.0/0 in production — restrict to your IP range.")
        confirm = prompt_for_input(
            "Open port 3210 now? (y/n)",
            required=False, default="y", choices=["y", "n"]
        )
        if confirm.lower() != "y":
            print("[SKIP] Security group port not opened. Please open manually after deployment.")
            return False
        remote_ip = prompt_for_input(
            "Enter source CIDR (e.g. 203.0.113.0/24, or 0.0.0.0/0 for all):",
            required=True
        )

    print(f"\nOpening security group port 3210 for CIDR: {remote_ip}...")
    try:
        do_set_security_group_rule(
            ak=ak,
            sk=sk,
            region=region,
            security_token=security_token,
            port="3210",
            remote_ip=remote_ip,
        )
        return True
    except Exception as e:
        print(f"[WARN] Failed to open security group port: {str(e)}")
        print("       Please manually open port 3210 in the security group rules.")
        return False


def _get_instance_public_ip(resource_id, region, ak, sk, security_token):
    """Get the public IP of a Flexus L instance via COC script execution.

    Executes a remote script on the instance that returns the public IP
    using curl ifconfig.me / ipinfo.io / hostname -I as fallback chain.

    Returns:
        Public IP string, or None if retrieval failed.
    """
    print("\nRetrieving instance public IP via COC...")
    try:
        import time as _time
        script_content = (
            "#!/bin/bash\n"
            "curl -sf --connect-timeout 5 https://ifconfig.me 2>/dev/null "
            "|| curl -sf --connect-timeout 5 https://ipinfo.io/ip 2>/dev/null "
            '|| hostname -I | awk "{print $1}"'
        )

        create_result = coc_create_script(
            name=f"GetIP-{int(_time.time())}",
            script_type="SHELL",
            content=script_content,
            description="Get public IP address",
            risk_level="LOW",
            ak=ak,
            sk=sk,
            security_token=security_token,
        )
        if not create_result.get("ok"):
            print(f"[WARN] Failed to create IP retrieval script: {create_result.get('error', {}).get('message', '')}")
            return None

        script_uuid = create_result.get("result", {}).get("script_uuid")
        if not script_uuid:
            print("[WARN] No script_uuid returned for IP retrieval script")
            return None

        target_instances = [{
            "resource_id": resource_id,
            "region_id": region,
            "provider": "HCSS",
            "type": "L-INSTANCE",
        }]

        exec_result = coc_execute_script(
            script_uuid=script_uuid,
            execute_user="root",
            timeout=60,
            success_rate=100.0,
            target_instances=target_instances,
            rotation_strategy="CONTINUE",
            wait_for_complete=True,
            ak=ak,
            sk=sk,
            security_token=security_token,
        )

        if not exec_result.get("ok"):
            print(f"[WARN] Failed to execute IP retrieval script: {exec_result.get('error', {}).get('message', '')}")
            return None

        public_ip = exec_result.get("result", {}).get("output", "").strip()
        if public_ip:
            print(f"[OK] Instance public IP: {public_ip}")
            return public_ip
        else:
            print("[WARN] IP retrieval script returned empty output")
            return None

    except Exception as e:
        print(f"[WARN] Failed to retrieve public IP: {str(e)}")
        return None


def _print_deployment_result(resource_id, region, public_ip, port=3210, port_opened=True):
    """Print the final deployment summary with access URL."""
    print("\n" + "=" * 60)
    print("        Deployment Complete - Access Information")
    print("=" * 60)
    print(f"  Instance ID : {resource_id}")
    print(f"  Region      : {region}")
    if public_ip:
        print(f"  Public IP   : {public_ip}")
        if port_opened:
            print(f"  LobeHub   : http://{public_ip}:{port}")
            print(f"\n  >>> Open your browser and visit: http://{public_ip}:{port} <<<")
        else:
            print(f"  LobeHub   : http://{public_ip}:{port} (PORT NOT OPENED)")
            print(f"\n  [WARNING] Security group port {port} was not opened.")
            print(f"  Please manually open port {port} in the security group rules to access LobeHub.")
    else:
        print(f"  Public IP   : Unknown (retrieve from Huawei Cloud console)")
        print(f"  LobeHub   : http://<PUBLIC_IP>:{port}")
        print(f"\n  >>> Please check the instance public IP in Huawei Cloud console <<<")
    print("=" * 60)


def _do_deploy_lobehub_coc(resource_id, region, resource_mode, ak, sk, security_token,
                           poll_interval=30, poll_timeout=2400):
    """Deploy LobeHub via COC, then wait for the background deployment to finish.

    The COC launcher only writes the script and starts it with nohup — it returns
    SUCCESS within seconds. That says nothing about whether LobeHub is up.
    Returning here without polling made callers print "Deployment Complete" while
    Docker was still installing. This function blocks until the remote deployment
    reports SUCCESS or FAILED.

    Returns:
        dict: {"ok": bool, "status": str, "output": str, "message": str}
    """
    print("\nDeploying LobeHub via COC script execution...")
    print(f"  Resource mode: {resource_mode} ({'90%' if resource_mode == 'dedicated' else '60%'})")
    print("  This will install Docker, configure mirrors, and deploy LobeHub.")
    print("  The process may take 10-30 minutes depending on network speed.")

    coc_result = deploy_lobehub_via_coc(
        resource_id=resource_id,
        region_id=region,
        resource_mode=resource_mode,
        ak=ak,
        sk=sk,
        security_token=security_token,
    )

    if not coc_result.get("ok"):
        print(f"\n[FAIL] LobeHub COC dispatch failed")
        msg = ""
        if coc_result.get("error"):
            msg = coc_result["error"].get("message", "")
            print(f"  Error: {msg}")
        elif coc_result.get("text"):
            msg = coc_result["text"]
            print(f"  {msg}")
        return {"ok": False, "status": "DISPATCH_FAILED", "output": "", "message": msg}

    print(f"\n[OK] {coc_result['text']}")
    output = coc_result.get("result", {}).get("output", "")
    if output:
        print("\nLauncher output (last 500 chars):")
        print(output[-500:] if len(output) > 500 else output)

    # ---- Poll until the background deployment actually completes ----
    print("\n" + "-" * 60)
    print("  Waiting for LobeHub deployment to finish on the instance...")
    print(f"  Polling every {poll_interval}s, timeout {poll_timeout}s "
          f"({poll_timeout // 60} min).")
    print("  This is the real deployment: Docker install + image pull + startup.")
    print("-" * 60)

    start = time.time()
    last_status = "UNKNOWN"
    last_tail = ""
    consecutive_errors = 0

    while time.time() - start < poll_timeout:
        elapsed = int(time.time() - start)
        poll = poll_lobehub_deploy_status(
            resource_id=resource_id,
            region_id=region,
            ak=ak,
            sk=sk,
            security_token=security_token,
        )

        if not poll.get("ok"):
            consecutive_errors += 1
            err = (poll.get("error") or {}).get("message", poll.get("text", "unknown"))
            print(f"  [{elapsed:>4}s] poll failed ({consecutive_errors}/5): {err}")
            if consecutive_errors >= 5:
                print("\n[FAIL] Polling failed 5 times in a row; aborting wait.")
                return {
                    "ok": False,
                    "status": "POLL_ERROR",
                    "output": "",
                    "message": f"Repeated polling failures: {err}",
                }
            time.sleep(poll_interval)
            continue

        consecutive_errors = 0
        res = poll.get("result", {})
        status = res.get("status", "UNKNOWN")
        http_code = res.get("http_code", "")
        is_running = res.get("is_running", False)
        tail = res.get("output", "")

        if status != last_status or is_running:
            print(f"  [{elapsed:>4}s] status={status} "
                  f"deploy_process={'running' if is_running else 'exited'} "
                  f"http={http_code or 'n/a'}")
        last_status = status
        last_tail = tail

        if status == "SUCCESS":
            print("\n[OK] Deployment finished: port 3210 is serving and the deploy process exited.")
            return {"ok": True, "status": status, "output": tail, "message": "Deployment succeeded"}

        if status == "FAILED":
            print("\n[FAIL] Deploy process exited but port 3210 is not responding.")
            print("\n--- Remote deploy log (tail) ---")
            print(tail[-3000:] if tail else "(no log output)")
            print("--- end of log ---")
            return {
                "ok": False,
                "status": status,
                "output": tail,
                "message": "Deploy process exited but port 3210 is not serving",
            }

        time.sleep(poll_interval)

    print(f"\n[FAIL] Timed out after {poll_timeout}s waiting for deployment to finish.")
    print(f"  Last observed status: {last_status}")
    print("\n--- Remote deploy log (tail) ---")
    print(last_tail[-3000:] if last_tail else "(no log output)")
    print("--- end of log ---")
    return {
        "ok": False,
        "status": "TIMEOUT",
        "output": last_tail,
        "message": f"Deployment did not finish within {poll_timeout}s (last status: {last_status})",
    }


# Backward-compatible aliases
do_deploy_flexus_x = do_deploy_lobehub
do_deploy_flexusagent = do_deploy_lobehub
