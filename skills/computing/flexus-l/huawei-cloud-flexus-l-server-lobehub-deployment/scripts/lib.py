#!/usr/bin/env python3
# Copyright (c) Huawei Technologies CO., LTD. 2022-2025. All rights reserved.
# coding=utf-8
"""
Huawei Cloud Flexus L Instance LobeHub Deployment - Core Module
Includes:
1. L Instance creation functionality
2. COC script management (create script, execute script)
3. Security group rule management
4. LobeHub deployment via COC script execution
"""

import json
import os
import requests
import uuid
import time
from datetime import datetime
from urllib.parse import urlparse
from typing import Any, Optional, List, Dict


class Credentials:
    def __init__(self, ak, sk, security_token=None):
        self.ak = ak
        self.sk = sk
        self.security_token = security_token


def get_project_id_by_region(region: str, ak: str, sk: str, security_token: str = None) -> Optional[str]:
    """
    Get Project ID for specified region using AK/SK

    Parameters:
        region: Target region, e.g. cn-north-4, cn-southwest-2
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials (required)

    Returns:
        Project ID string, returns None on failure
    """
    if not ak or not sk:
        print("Error: Credentials not configured")
        return None

    iam_endpoint = f"https://iam.{region}.myhuaweicloud.com/v3/projects"

    try:
        from huaweicloudsdkcore.signer.signer import Signer
        from huaweicloudsdkcore.sdk_request import SdkRequest

        credentials = Credentials(ak, sk, security_token)
        signer = Signer(credentials)

        request = SdkRequest()
        request.method = "GET"
        request.schema = "https"
        request.host = f"iam.{region}.myhuaweicloud.com"
        request.resource_path = "/v3/projects"
        request.body = ""
        request.header_params = {
            "Content-Type": "application/json",
            "Client-Request-Id": str(uuid.uuid4())
        }

        if security_token:
            request.header_params["X-Security-Token"] = security_token

        request.query_params = []

        signed_request = signer.sign(request)

        headers = {}
        for key, value in signed_request.header_params.items():
            if isinstance(value, bytes):
                headers[key] = value.decode('iso-8859-1')
            else:
                headers[key] = str(value)

        print(f"Getting Project ID - Request URL: {iam_endpoint}")

        resp = requests.get(iam_endpoint, headers=headers, timeout=30)

        if resp.status_code == 200:
            data = resp.json()
            projects = data.get('projects', [])
            if projects:
                for project in projects:
                    project_name = project.get('name', '')
                    if project_name == region:
                        return project.get('id')
                return projects[0].get('id')
            else:
                print("Error: Project not found")
                return None
        else:
            print(f"Failed to get Project ID - Status code: {resp.status_code}, Response: {resp.text}")
            return None

    except ImportError as e:
        print(f"SDK import failed: {str(e)}")
        return None
    except Exception as e:
        print(f"Error getting Project ID: {str(e)}")
        return None


def get_coc_client(ak: str, sk: str, security_token: str = None):
    """
    Create and return COC client

    Parameters:
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials (required)

    Returns:
        CocClient instance
    """
    from huaweicloudsdkcore.auth.credentials import GlobalCredentials
    from huaweicloudsdkcoc.v1.region.coc_region import CocRegion
    from huaweicloudsdkcoc.v1 import CocClient

    if not ak or not sk:
        raise ValueError("COC credentials not configured. Set HW_ACCESS_KEY and HW_SECRET_KEY environment variables")

    region = os.environ.get("HUAWEICLOUD_REGION", "cn-north-4")

    if not security_token:
        credentials = GlobalCredentials(ak, sk)
    else:
        credentials = GlobalCredentials(ak, sk).with_security_token(security_token)
    
    client = CocClient.new_builder() \
        .with_credentials(credentials) \
        .with_region(CocRegion.value_of(region)) \
        .build()

    return client


def get_flexus_x_client(ak: str, sk: str, region: str, security_token: str = None, project_id: str = None):
    """
    Create and return an ECS SDK client for Flexus-X deployment

    Parameters:
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        region: Region ID, e.g. cn-north-4
        security_token: Security token for temporary credentials (optional)
        project_id: Project ID (optional, auto-derived from region if omitted)

    Returns:
        EcsClient instance
    """
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkecs.v2 import EcsClient
    from huaweicloudsdkecs.v2.region.ecs_region import EcsRegion

    if not ak or not sk:
        raise ValueError("Flexus-X credentials not configured. Set HW_ACCESS_KEY and HW_SECRET_KEY environment variables")

    credentials = BasicCredentials(ak, sk, project_id=project_id) if project_id else BasicCredentials(ak, sk)
    if security_token:
        credentials = credentials.with_security_token(security_token)

    client = (
        EcsClient.new_builder()
        .with_credentials(credentials)
        .with_region(EcsRegion.value_of(region))
        .build()
    )
    return client


def get_vpc_client(ak: str, sk: str, region: str, security_token: str = None, project_id: str = None):
    """
    Create and return VPC client

    Parameters:
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        region: Region ID, e.g. cn-north-4
        security_token: Security token for temporary credentials (optional)
        project_id: Project ID (optional)

    Returns:
        VpcClient instance
    """
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkvpc.v2 import VpcClient
    from huaweicloudsdkvpc.v2.region.vpc_region import VpcRegion

    if not ak or not sk:
        raise ValueError("VPC credentials not configured. Set HW_ACCESS_KEY and HW_SECRET_KEY environment variables")

    credentials = BasicCredentials(ak, sk, project_id=project_id) if project_id else BasicCredentials(ak, sk)
    if security_token:
        credentials = credentials.with_security_token(security_token)

    client = (
        VpcClient.new_builder()
        .with_credentials(credentials)
        .with_region(VpcRegion.value_of(region))
        .build()
    )
    return client


def create_vpc_and_subnet(
        ak: str,
        sk: str,
        region: str,
        vpc_name: str = None,
        subnet_name: str = None,
        vpc_cidr: str = "192.168.0.0/16",
        subnet_cidr: str = "192.168.0.0/24",
        gateway_ip: str = "192.168.0.1",
        security_token: str = None,
) -> dict:
    """
    Create a new VPC and a subnet within it for Flexus-X deployment

    Parameters:
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        region: Region ID
        vpc_name: VPC name (optional, auto-generated if not provided)
        subnet_name: Subnet name (optional, auto-generated if not provided)
        vpc_cidr: VPC CIDR, default 192.168.0.0/16
        subnet_cidr: Subnet CIDR, default 192.168.0.0/24 (must be within vpc_cidr)
        gateway_ip: Subnet gateway IP, default 192.168.0.1
        security_token: Security token for temporary credentials (optional)

    Returns:
        dict: {ok, text, result: {vpc_id, subnet_id}, error}
    """
    if not vpc_name:
        vpc_name = f"vpc-flexus-x-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    if not subnet_name:
        subnet_name = f"subnet-flexus-x-{datetime.now().strftime('%Y%m%d%H%M%S')}"

    try:
        from huaweicloudsdkvpc.v2 import (
            CreateVpcRequest,
            CreateVpcRequestBody,
            CreateVpcOption,
            CreateSubnetRequest,
            CreateSubnetRequestBody,
            CreateSubnetOption,
        )
    except ImportError as e:
        return _error("SDK_ERROR", f"Please install huaweicloudsdkvpc: {str(e)}")

    try:
        client = get_vpc_client(ak, sk, region, security_token)
    except ValueError as e:
        return _error("CONFIG_ERROR", str(e))

    try:
        # 1. Create VPC
        vpc_req = CreateVpcRequest()
        vpc_req.body = CreateVpcRequestBody(
            vpc=CreateVpcOption(name=vpc_name, cidr=vpc_cidr)
        )
        vpc_resp = client.create_vpc(vpc_req)
        vpc_id = vpc_resp.vpc.id if hasattr(vpc_resp, "vpc") else None
        if not vpc_id:
            return _error("VPC_ERROR", "VPC creation returned no VPC id")
        print(f"[OK] VPC created: {vpc_name} ({vpc_id})")

        # 2. Create subnet in the VPC
        subnet_req = CreateSubnetRequest()
        subnet_req.body = CreateSubnetRequestBody(
            vpc_id=vpc_id,
            subnet=CreateSubnetOption(
                name=subnet_name,
                cidr=subnet_cidr,
                gateway_ip=gateway_ip,
            ),
        )
        subnet_resp = client.create_subnet(subnet_req)
        subnet_id = subnet_resp.subnet.id if hasattr(subnet_resp, "subnet") else None
        if not subnet_id:
            return _error("SUBNET_ERROR", "Subnet creation returned no subnet id")
        print(f"[OK] Subnet created: {subnet_name} ({subnet_id})")

        return {
            "ok": True,
            "text": f"VPC and subnet created: {vpc_name}/{subnet_name}",
            "result": {"vpc_id": vpc_id, "subnet_id": subnet_id},
            "error": None,
        }
    except Exception as e:
        return _error("UNKNOWN_ERROR", f"Failed to create VPC/subnet: {str(e)}")


def create_security_group(
        ak: str,
        sk: str,
        region: str,
        sg_name: str = None,
        security_token: str = None,
) -> dict:
    """
    Create a new security group for Flexus-X deployment

    Parameters:
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        region: Region ID
        sg_name: Security group name (optional, auto-generated if not provided)
        security_token: Security token for temporary credentials (optional)

    Returns:
        dict: {ok, text, result: {security_group_id}, error}
    """
    if not sg_name:
        sg_name = f"sg-flexus-x-{datetime.now().strftime('%Y%m%d%H%M%S')}"

    try:
        from huaweicloudsdkvpc.v2 import (
            CreateSecurityGroupRequest,
            CreateSecurityGroupRequestBody,
            CreateSecurityGroupOption,
        )
    except ImportError as e:
        return _error("SDK_ERROR", f"Please install huaweicloudsdkvpc: {str(e)}")

    try:
        client = get_vpc_client(ak, sk, region, security_token)
    except ValueError as e:
        return _error("CONFIG_ERROR", str(e))

    try:
        req = CreateSecurityGroupRequest()
        req.body = CreateSecurityGroupRequestBody(
            security_group=CreateSecurityGroupOption(name=sg_name)
        )
        resp = client.create_security_group(req)
        sg_id = resp.security_group.id if hasattr(resp, "security_group") else None
        if not sg_id:
            return _error("SG_ERROR", "Security group creation returned no id")
        print(f"[OK] Security group created: {sg_name} ({sg_id})")
        return {
            "ok": True,
            "text": f"Security group created: {sg_name}",
            "result": {"security_group_id": sg_id},
            "error": None,
        }
    except Exception as e:
        return _error("UNKNOWN_ERROR", f"Failed to create security group: {str(e)}")


# =============================================================================
# Flexus L Instance (HCSS API) - for two-mode deployment
# =============================================================================

# Supported Flexus L instance flavors (Ubuntu 24.04 system image)
L_INSTANCE_FLAVORS = {
    "hf.medium.1.linux":  "2U4G  | 系统盘70GB  | 带宽5Mbps & 流量包1000GB",
    "hf.medium.2.linux":  "2U4G  | 系统盘80GB  | 带宽6Mbps & 流量包1200GB",
    "hf.medium.3.linux":  "2U4G  | 系统盘100GB | 带宽8Mbps & 流量包1200GB",
    "hf.large.1.linux":   "2U4G  | 系统盘120GB | 带宽10Mbps & 流量包2000GB",
    "hf.xlarge.1.linux":  "4U8G  | 系统盘180GB | 带宽6Mbps & 流量包1200GB",
    "hf.xlarge.3.linux":  "4U16G | 系统盘180GB | 带宽10Mbps & 流量包2000GB",
}

# Ubuntu 24.04 system image reference for Flexus L instances
L_INSTANCE_UBUNTU_IMAGE = {"image_name": "Ubuntu", "image_version": "24.04"}


def _sign_hcss_request(
        method: str,
        host: str,
        resource_path: str,
        body: str,
        ak: str,
        sk: str,
        security_token: str = None,
        query_params=None,
):
    """
    Sign and send an HCSS / ECS API request using AK/SK (sigv4).

    Returns the raw requests.Response object.
    """
    from huaweicloudsdkcore.signer.signer import Signer
    from huaweicloudsdkcore.sdk_request import SdkRequest

    credentials = Credentials(ak, sk, security_token)
    signer = Signer(credentials)

    request = SdkRequest()
    request.method = method
    request.schema = "https"
    request.host = host
    request.resource_path = resource_path
    request.body = body
    request.header_params = {
        "Content-Type": "application/json",
        "Client-Request-Id": str(uuid.uuid4()),
    }
    if security_token:
        request.header_params["X-Security-Token"] = security_token

    request.query_params = query_params or []

    signed_request = signer.sign(request)

    headers = {}
    for key, value in signed_request.header_params.items():
        if isinstance(value, bytes):
            headers[key] = value.decode('iso-8859-1')
        else:
            headers[key] = str(value)

    # Build the final URL with query string
    url = f"https://{host}{resource_path}"
    if query_params:
        qs = "&".join([f"{k}={v}" for k, v in query_params])
        url = f"{url}?{qs}"

    return requests.request(method, url, headers=headers, data=body, verify=True, timeout=60)


def create_flexus_l_instance(
        instance_name: str = None,
        region: str = None,
        ak: str = None,
        sk: str = None,
        security_token: str = None,
        plan_spec: str = None,
        image_name: str = "Ubuntu",
        image_version: str = "24.04",
        period_type: str = "month",
        period_num: int = 1,
        purchase_quantity: int = 1,
        is_auto_renew: bool = False,
        is_auto_pay: bool = True,
        description: str = "",
) -> dict:
    """
    Create a Flexus L instance via HCSS API (POST /v1/light-instances).

    Flexus L instances are subscription-only (prePaid) and bundle
    system disk + EIP bandwidth + traffic package in the plan_spec.
    Network (VPC/subnet/SG) is auto-provisioned — no need to create
    them separately.

    API Reference:
        https://support.huaweicloud.com/api-flexusl/create_instance_0001.html

    Parameters:
        instance_name: Instance name (optional, auto-generated if not provided)
        region: Target region, required (cn-north-4, cn-east-3, cn-south-1, cn-southwest-2)
        ak: Huawei Cloud AK, required
        sk: Huawei Cloud SK, required
        security_token: Security token for temporary credentials (optional for permanent AK/SK)
        plan_spec: Flavor code, e.g. "hf.medium.1.linux" (see L_INSTANCE_FLAVORS)
        image_name: System image name, default "Ubuntu"
        image_version: System image version, default "24.04"
        period_type: Subscription period type ("month" or "year"), default month
        period_num: Subscription period number, default 1
        purchase_quantity: Number of instances, default 1
        is_auto_renew: Auto renew, default False
        is_auto_pay: Auto pay, default True
        description: Instance description, optional

    Returns:
        dict: {ok, text, result: {order_id, instance_ids}, error}
    """
    if not ak or not sk:
        return _error("CONFIG_ERROR", "Credentials not found. Set HW_ACCESS_KEY and HW_SECRET_KEY environment variables")

    missing = []
    if not region:
        missing.append("region")
    if not plan_spec:
        missing.append("plan_spec")
    if missing:
        return _error("PARAM_ERROR", f"Missing required parameters: {', '.join(missing)}")

    if plan_spec not in L_INSTANCE_FLAVORS:
        return _error("PARAM_ERROR", f"Invalid plan_spec: {plan_spec}. Valid: {list(L_INSTANCE_FLAVORS.keys())}")

    if period_type not in ("month", "year"):
        return _error("PARAM_ERROR", f"Invalid period_type: {period_type}, must be 'month' or 'year'")

    if not instance_name:
        instance_name = f"flexus-l-{datetime.now().strftime('%Y%m%d%H%M%S')}"

    host = f"hcss.{region}.myhuaweicloud.com"
    resource_path = "/v1/light-instances"

    body = json.dumps({
        "instance_name": instance_name,
        "description": description,
        "plan_spec": plan_spec,
        "image_ref": {
            "image_name": image_name,
            "image_version": image_version,
        },
        "region": region,
        "charging_mode": "prePaid",
        "period_type": period_type,
        "period_num": int(period_num),
        "purchase_quantity": int(purchase_quantity),
        "is_auto_renew": is_auto_renew,
        "is_auto_pay": is_auto_pay,
    })

    try:
        resp = _sign_hcss_request(
            "POST", host, resource_path, body, ak, sk, security_token
        )

        if resp.status_code == 202:
            data = resp.json()
            order_id = data.get("order_id", "")
            instance_ids = data.get("instance_ids", [])
            return {
                "ok": True,
                "text": f"Flexus L instance creation submitted, Order ID: {order_id or 'Unknown'}",
                "result": {
                    "order_id": order_id,
                    "instance_ids": instance_ids,
                },
                "error": None,
            }
        else:
            err_msg = resp.text
            try:
                err_data = resp.json()
                err_msg = err_data.get("error_msg") or err_data.get("message") or resp.text
            except Exception:
                pass
            return {
                "ok": False,
                "text": f"Create Flexus L instance failed (HTTP {resp.status_code})",
                "result": None,
                "error": {"code": str(resp.status_code), "message": err_msg},
            }
    except Exception as e:
        return _error("UNKNOWN_ERROR", f"Error creating Flexus L instance: {str(e)}")


def list_flexus_l_instances(
        region: str = None,
        ak: str = None,
        sk: str = None,
        security_token: str = None,
) -> dict:
    """
    Query created Flexus L instances via ListAllResources API.

    Returns instance details including the underlying cloud server (ECS) ID.
    The HCSS ListAllResources endpoint accepts
    type=hcss.l-instance to filter L instances.

    Parameters:
        region: Target region
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials

    Returns:
        dict: {ok, text, result: {instances: [...]}, error}
    """
    if not ak or not sk:
        return _error("CONFIG_ERROR", "Credentials not found. Set HW_ACCESS_KEY and HW_SECRET_KEY environment variables")
    if not region:
        return _error("PARAM_ERROR", "region is required")

    host = f"hcss.{region}.myhuaweicloud.com"
    resource_path = "/v1/light-instances"

    query_params = [["region_id", region], ["type", "hcss.l-instance"], ["limit", "100"]]

    try:
        resp = _sign_hcss_request(
            "GET", host, resource_path, "", ak, sk, security_token, query_params=query_params
        )

        if resp.status_code == 200:
            data = resp.json()
            instances = data.get("instances", data.get("resources", []))
            return {
                "ok": True,
                "text": f"Found {len(instances)} Flexus L instance(s)",
                "result": {"instances": instances},
                "error": None,
            }
        else:
            return {
                "ok": False,
                "text": f"List Flexus L instances failed (HTTP {resp.status_code})",
                "result": None,
                "error": {"code": str(resp.status_code), "message": resp.text},
            }
    except Exception as e:
        return _error("UNKNOWN_ERROR", f"Error listing Flexus L instances: {str(e)}")


def deploy_lobehub_via_coc(
        resource_id: str,
        region_id: str,
        script_content: str = None,
        timeout: int = 1700,
        execute_user: str = "root",
        resource_mode: str = "shared",
        ak: str = None,
        sk: str = None,
        security_token: str = None,
) -> dict:
    """
    Deploy LobeHub on a Flexus L instance via COC script execution.

    Creates a COC script from the lobehub.sh content and executes it on the
    target L instance. The script installs Docker, configures mirrors, detects
    host resources, and deploys LobeHub via Docker Compose.

    Parameters:
        resource_id: L instance resource ID
        region_id: L instance region
        script_content: Content of lobehub.sh (if None, read from local file)
        timeout: Execution timeout in seconds, default 1700
        execute_user: Execution user, default root
        resource_mode: Resource allocation mode ("shared"=existing logic or "dedicated"=90%)
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials

    Returns:
        dict: {ok, text, result, error}
    """
    import time

    if resource_mode not in ("shared", "dedicated"):
        return _error("PARAM_ERROR", f"Invalid resource_mode: {resource_mode}. Must be 'shared' or 'dedicated'")

    if not script_content:
        # Read lobehub.sh from the scripts directory
        script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        lobehub_sh_path = os.path.join(script_dir, "scripts", "lobehub.sh")
        if not os.path.exists(lobehub_sh_path):
            return _error("FILE_ERROR", f"lobehub.sh not found at {lobehub_sh_path}")
        with open(lobehub_sh_path, "r", encoding="utf-8") as f:
            script_content = f.read()

    if not script_content:
        return _error("INPUT_ERROR", "script_content is empty")

    # Inject resource mode env var at the top of the script (after shebang)
    # so lobehub.sh picks up the correct allocation ratio
    if resource_mode == "dedicated":
        env_prefix = "# Resource mode injected by COC deployment\nexport LOBEHUB_RESOURCE_MODE=dedicated\n"
    else:
        env_prefix = "# Resource mode injected by COC deployment\nexport LOBEHUB_RESOURCE_MODE=shared\n"
    # Inject LOBEHUB_SETUP_SHA256 (optional pin for setup script verification; unset → lobehub.sh adopts current download)
    setup_sha256 = os.environ.get("LOBEHUB_SETUP_SHA256")
    if setup_sha256:
        env_prefix += f"export LOBEHUB_SETUP_SHA256={setup_sha256}\n"
    # Inject LOBEHUB_DEPLOY_MODE (optional: 1=port mode, 2=local mode)
    deploy_mode = os.environ.get("LOBEHUB_DEPLOY_MODE")
    if deploy_mode:
        env_prefix += f"export LOBEHUB_DEPLOY_MODE={deploy_mode}\n"
    # Inject LOBEHUB_SETUP_URL (optional: custom URL for setup.sh download)
    setup_url = os.environ.get("LOBEHUB_SETUP_URL")
    if setup_url:
        env_prefix += f"export LOBEHUB_SETUP_URL={setup_url}\n"
    # Inject LOBEHUB_SOURCE_URL (optional: custom SOURCE_URL for setup.sh internal downloads)
    source_url = os.environ.get("LOBEHUB_SOURCE_URL")
    if source_url:
        env_prefix += f"export LOBEHUB_SOURCE_URL={source_url}\n"
    # Strip any comment lines before the shebang (e.g., "# AI生成")
    # The shebang MUST be the first line for the kernel to recognize it
    lines = script_content.split("\n")
    shebang_idx = -1
    for i, line in enumerate(lines):
        if line.startswith("#!"):
            shebang_idx = i
            break
    if shebang_idx > 0:
        lines = lines[shebang_idx:]
    elif shebang_idx < 0:
        lines.insert(0, "#!/bin/bash")
    lines.insert(1, env_prefix)
    script_content = "\n".join(lines)

    # ---- Background launcher pattern to avoid COC 1800s timeout ----
    # Instead of running the full script synchronously (which may exceed COC's
    # 1800-second hard limit), we base64-encode the script and send a tiny
    # launcher that writes it to a temp file and runs it with nohup in the
    # background.  The launcher returns in seconds; deployment progress can
    # then be polled via poll_lobehub_deploy_status().
    import base64

    script_b64 = base64.b64encode(script_content.encode("utf-8")).decode("ascii")

    launcher_script = (
        "#!/bin/bash\n"
        "# LobeHub Background Deployment Launcher (auto-generated)\n"
        f"echo '{script_b64}' | base64 -d > /tmp/lobehub_deploy.sh\n"
        "chmod +x /tmp/lobehub_deploy.sh\n"
        "nohup /tmp/lobehub_deploy.sh > /tmp/lobehub_deploy.log 2>&1 &\n"
        "DEPLOY_PID=$!\n"
        'echo "DEPLOY_PID=${DEPLOY_PID}"\n'
        'echo "DEPLOY_LOG=/tmp/lobehub_deploy.log"\n'
        'echo "Deployment started in background"\n'
    )

    # Create COC script (launcher only — tiny, completes in seconds)
    create_result = coc_create_script(
        name=f"LobeHub-Launcher-{int(time.time())}",
        script_type="SHELL",
        content=launcher_script,
        description=f"Launch LobeHub deployment in background (resource_mode={resource_mode})",
        risk_level="MEDIUM",
        ak=ak,
        sk=sk,
        security_token=security_token,
    )

    if not create_result.get("ok"):
        return create_result

    script_uuid = create_result.get("result", {}).get("script_uuid")
    if not script_uuid:
        return _error("COC_ERROR", "Failed to get script_uuid from COC")

    # Execute launcher on L instance (short timeout — launcher returns immediately)
    target_instances = [{
        "resource_id": resource_id,
        "region_id": region_id,
        "provider": "HCSS",
        "type": "L-INSTANCE",
    }]

    execute_result = coc_execute_script(
        script_uuid=script_uuid,
        execute_user=execute_user,
        timeout=60,
        success_rate=100.0,
        target_instances=target_instances,
        rotation_strategy="CONTINUE",
        wait_for_complete=True,
        ak=ak,
        sk=sk,
        security_token=security_token,
    )

    # Augment result with log path for downstream polling
    if execute_result.get("ok"):
        execute_result.setdefault("result", {})
        execute_result["result"]["deploy_log"] = "/tmp/lobehub_deploy.log"
        execute_result["result"]["deploy_script"] = "/tmp/lobehub_deploy.sh"

    return execute_result


def poll_lobehub_deploy_status(
        resource_id: str,
        region_id: str,
        ak: str = None,
        sk: str = None,
        security_token: str = None,
        log_tail_lines: int = 30,
) -> dict:
    """
    Poll LobeHub background deployment status on a Flexus L instance via COC.

    Checks /tmp/lobehub_deploy.log and Docker container status to determine
    whether the background deployment started by deploy_lobehub_via_coc has
    completed, is still running, or has failed.

    Parameters:
        resource_id: L instance resource ID
        region_id: L instance region
        ak / sk / security_token: Huawei Cloud credentials
        log_tail_lines: Number of log lines to return (default 30)

    Returns:
        dict: {ok, text, result: {status, is_running, port_ready, output}, error}
    """
    import time

    poll_script = (
        "#!/bin/bash\n"
        "echo '=== LOG TAIL ==='\n"
        f"tail -n {log_tail_lines} /tmp/lobehub_deploy.log 2>/dev/null || echo '(log not found)'\n"
        "echo '=== DEPLOY PROCESS ==='\n"
        "if pgrep -f lobehub_deploy.sh >/dev/null 2>&1; then echo 'RUNNING'; else echo 'NOT_RUNNING'; fi\n"
        "echo '=== DOCKER PS ==='\n"
        "docker ps --format '{{.Names}} {{.Status}}' 2>/dev/null || echo '(docker not available)'\n"
        "echo '=== PORT 3210 ==='\n"
        "PORT_CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://localhost:3210 2>/dev/null || true)\n"
        "echo \"CODE=${PORT_CODE:-000}\"\n"
        "echo '=== LOG END MARKER ==='\n"
        "if grep -q '部署完成\\|deployment.*complete\\|DEPLOY_SUCCESS' /tmp/lobehub_deploy.log 2>/dev/null; then\n"
        "  echo 'MARKER=1'\n"
        "else\n"
        "  echo 'MARKER=0'\n"
        "fi\n"
        "echo '=== POLL END ==='\n"
    )

    create_result = coc_create_script(
        name=f"LobeHub-Poll-{int(time.time())}",
        script_type="SHELL",
        content=poll_script,
        description="Poll LobeHub deployment status",
        risk_level="LOW",
        ak=ak,
        sk=sk,
        security_token=security_token,
    )

    if not create_result.get("ok"):
        return create_result

    script_uuid = create_result.get("result", {}).get("script_uuid")
    if not script_uuid:
        return _error("COC_ERROR", "Failed to get script_uuid from COC")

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
        return exec_result

    output = exec_result.get("result", {}).get("output", "")

    # Parse structured markers emitted by poll_script.
    # Substring matching on the raw log caused false positives: any "200" in the
    # log (elapsed seconds, image size, an IP like 192.168.200.x) was treated as
    # a ready port. Only the explicit CODE= / MARKER= lines are trusted now.
    def _section(name):
        """Return the body of a '=== NAME ===' section, or '' when absent."""
        marker = f"=== {name} ==="
        if marker not in output:
            return ""
        body = output.split(marker, 1)[1]
        nxt = body.find("=== ")
        return (body[:nxt] if nxt != -1 else body).strip()

    proc_section = _section("DEPLOY PROCESS")
    port_section = _section("PORT 3210")
    marker_section = _section("LOG END MARKER")

    is_running = "RUNNING" in proc_section and "NOT_RUNNING" not in proc_section
    is_not_running = "NOT_RUNNING" in proc_section

    # Extract CODE=<http status>; treat 2xx/3xx as serving
    http_code = ""
    for line in port_section.splitlines():
        line = line.strip()
        if line.startswith("CODE="):
            http_code = line.split("=", 1)[1].strip()
            break
    port_ready = http_code[:1] in ("2", "3") and len(http_code) == 3

    has_success_marker = "MARKER=1" in marker_section

    # Determine overall status.
    # Success requires the deploy process to have exited AND a positive signal
    # (port serving, or an explicit completion marker in the log).
    if is_not_running and (port_ready or has_success_marker):
        status = "SUCCESS"
    elif is_not_running and not port_ready:
        status = "FAILED"
    elif is_running:
        status = "RUNNING"
    else:
        status = "UNKNOWN"

    return {
        "ok": True,
        "text": f"LobeHub deployment status: {status}",
        "result": {
            "status": status,
            "is_running": is_running,
            "port_ready": port_ready,
            "http_code": http_code,
            "has_success_marker": has_success_marker,
            "output": output,
        },
        "error": None,
    }


def create_flexus_x_instance(
        instance_name: str = None,
        region: str = None,
        ak: str = None,
        sk: str = None,
        security_token: str = None,
        image_id: str = None,
        flavor: str = None,
        vpc_id: str = None,
        subnet_id: str = None,
        security_group_id: str = None,
        disk_size: int = 40,
        disk_type: str = "SSD",
        billing_mode: str = "postPaid",
        period_type: str = "month",
        period_num: int = 1,
        is_auto_renew: bool = True,
        is_auto_pay: bool = True,
        eip_bandwidth: int = 5,
        eip_type: str = "5_bgp",
) -> dict:
    """
    Create Huawei Cloud Flexus-X instance (via ECS API; supports postPaid and prePaid billing modes)

    Note: Flexus-X instances are created through the ECS API. The flavor field accepts
    Flexus-X specs, which are a subset of ECS flavors.

    API Reference (ECS):
        - PostPaid: https://support.huaweicloud.com/api-ecs/ecs_02_0102.html (POST /v1/{project_id}/cloudservers)
        - PrePaid:  https://support.huaweicloud.com/api-ecs/ecs_02_0101.html

    Parameters:
        instance_name: Instance name (optional, auto-generated if not provided)
        region: Target region, required
        ak: Huawei Cloud AK, required
        sk: Huawei Cloud SK, required
        security_token: Security token for temporary credentials (optional for permanent AK/SK)
        image_id: Image ID (OS image), required
        flavor: Instance flavor (Flexus-X spec, a subset of ECS flavors), e.g. s6.large.2, required
        vpc_id: VPC ID, required
        subnet_id: Subnet ID (NIC), required
        security_group_id: Security group ID, required
        disk_size: Root system disk size in GB, default 40
        disk_type: Root system disk type (SSD/GPSSD/SATA), default SSD
        billing_mode: Billing mode, "postPaid" (pay-per-use) or "prePaid" (monthly), default postPaid
        period_type: Subscription period type for prePaid ("month" or "year"), default month
        period_num: Subscription period number for prePaid, default 1
        is_auto_renew: Auto renew for prePaid, default True
        is_auto_pay: Auto pay for prePaid, default True
        eip_bandwidth: Public EIP bandwidth in Mbps, 0 means no public IP, default 5
        eip_type: EIP type, default 5_bgp (BGP)

    Returns:
        dict: Result dictionary with ok, text, result, error fields
    """
    if not ak or not sk:
        return {
            "ok": False,
            "text": "Authentication credentials not configured",
            "result": None,
            "error": {
                "code": "CONFIG_ERROR",
                "message": "Credentials not found. Set HW_ACCESS_KEY, HW_SECRET_KEY and HW_SECURITY_TOKEN environment variables",
            },
        }

    # Validate required Flexus-X parameters
    missing = []
    if not region:
        missing.append("region")
    if not image_id:
        missing.append("image_id")
    if not flavor:
        missing.append("flavor")
    if not vpc_id:
        missing.append("vpc_id")
    if not subnet_id:
        missing.append("subnet_id")
    if not security_group_id:
        missing.append("security_group_id")
    if missing:
        return {
            "ok": False,
            "text": f"Missing required parameters: {', '.join(missing)}",
            "result": None,
            "error": {
                "code": "PARAM_ERROR",
                "message": f"Missing required parameters: {', '.join(missing)}",
            },
        }

    if billing_mode not in ("postPaid", "prePaid"):
        return {
            "ok": False,
            "text": f"Invalid billing_mode: {billing_mode}",
            "result": None,
            "error": {
                "code": "PARAM_ERROR",
                "message": "billing_mode must be 'postPaid' or 'prePaid'",
            },
        }

    project_id = get_project_id_by_region(region, ak, sk, security_token)
    if not project_id:
        return {
            "ok": False,
            "text": "Failed to get Project ID",
            "result": None,
            "error": {
                "code": "PROJECT_ID_ERROR",
                "message": f"Unable to get Project ID for region {region}, please verify credentials",
            },
        }

    if not instance_name:
        instance_name = f"flexus-x-{datetime.now().strftime('%Y%m%d%H%M%S')}"

    try:
        client = get_flexus_x_client(ak, sk, region, security_token, project_id)
    except ValueError as e:
        return _error("CONFIG_ERROR", str(e))
    except ImportError as e:
        return _error("SDK_ERROR", f"Please install huaweicloudsdkecs: {str(e)}")

    try:
        if billing_mode == "postPaid":
            return _create_postpaid_flexus_x(
                client, instance_name, image_id, flavor, vpc_id, subnet_id,
                security_group_id, disk_size, disk_type,
                eip_bandwidth, eip_type,
            )
        else:
            return _create_prepaid_flexus_x(
                client, instance_name, image_id, flavor, vpc_id, subnet_id,
                security_group_id, disk_size, disk_type,
                eip_bandwidth, eip_type, period_type, period_num,
                is_auto_renew, is_auto_pay,
            )
    except Exception as e:
        return _error("UNKNOWN_ERROR", f"Error creating Flexus-X instance: {str(e)}")


def _create_postpaid_flexus_x(
        client, instance_name, image_id, flavor, vpc_id, subnet_id,
        security_group_id, disk_size, disk_type,
        eip_bandwidth, eip_type,
) -> dict:
    """Create a post-paid (pay-per-use) Flexus-X instance (via ECS API)."""
    from huaweicloudsdkecs.v2 import CreatePostPaidServersRequest, CreatePostPaidServersRequestBody
    from huaweicloudsdkecs.v2.model import (
        PostPaidServer,
        PostPaidServerRootVolume,
        PostPaidServerNic,
        PostPaidServerSecurityGroup,
        PostPaidServerPublicip,
        PostPaidServerEip,
        PostPaidServerEipBandwidth,
    )

    server_kwargs = dict(
        image_ref=image_id,
        flavor_ref=flavor,
        name=instance_name,
        vpcid=vpc_id,
        nics=[PostPaidServerNic(subnet_id=subnet_id)],
        root_volume=PostPaidServerRootVolume(volumetype=disk_type, size=int(disk_size)),
        security_groups=[PostPaidServerSecurityGroup(id=security_group_id)],
    )

    if eip_bandwidth and eip_bandwidth > 0:
        server_kwargs["publicip"] = PostPaidServerPublicip(
            eip=PostPaidServerEip(
                iptype=eip_type,
                bandwidth=PostPaidServerEipBandwidth(
                    size=int(eip_bandwidth),
                    sharetype="PER",
                    chargemode="traffic",
                ),
            )
        )

    server = PostPaidServer(**server_kwargs)
    request = CreatePostPaidServersRequest()
    request.body = CreatePostPaidServersRequestBody(server=server)

    print(f"Creating post-paid Flexus-X instance: {instance_name} ({flavor})")
    response = client.create_post_paid_servers(request)

    server_ids = []
    job_id = ""
    if hasattr(response, "server_ids"):
        server_ids = list(response.server_ids or [])
    if hasattr(response, "job_id"):
        job_id = response.job_id or ""

    return {
        "ok": True,
        "text": f"Flexus-X (postPaid) creation submitted, Job ID: {job_id or 'Unknown'}",
        "result": {
            "order_id": job_id,
            "instance_ids": server_ids,
            "job_id": job_id,
            "billing_mode": "postPaid",
        },
        "error": None,
    }


def _create_prepaid_flexus_x(
        client, instance_name, image_id, flavor, vpc_id, subnet_id,
        security_group_id, disk_size, disk_type,
        eip_bandwidth, eip_type, period_type, period_num,
        is_auto_renew, is_auto_pay,
) -> dict:
    """Create a pre-paid (monthly/yearly subscription) Flexus-X instance (via ECS API)."""
    from huaweicloudsdkecs.v2 import CreateServersRequest, CreateServersRequestBody
    from huaweicloudsdkecs.v2.model import (
        PrePaidServer,
        PrePaidServerRootVolume,
        PrePaidServerNic,
        PrePaidServerSecurityGroup,
        PrePaidServerPublicip,
        PrePaidServerEip,
        PrePaidServerEipBandwidth,
        PrePaidServerExtendParam,
    )

    server_kwargs = dict(
        image_ref=image_id,
        flavor_ref=flavor,
        name=instance_name,
        vpcid=vpc_id,
        nics=[PrePaidServerNic(subnet_id=subnet_id)],
        root_volume=PrePaidServerRootVolume(volumetype=disk_type, size=int(disk_size)),
        security_groups=[PrePaidServerSecurityGroup(id=security_group_id)],
        extendparam=PrePaidServerExtendParam(
            charging_mode="prePaid",
            period_type=period_type,
            period_num=int(period_num),
            is_auto_renew=is_auto_renew,
            is_auto_pay=is_auto_pay,
        ),
    )

    if eip_bandwidth and eip_bandwidth > 0:
        server_kwargs["publicip"] = PrePaidServerPublicip(
            eip=PrePaidServerEip(
                iptype=eip_type,
                bandwidth=PrePaidServerEipBandwidth(
                    size=int(eip_bandwidth),
                    sharetype="PER",
                    chargemode="traffic",
                ),
            )
        )

    server = PrePaidServer(**server_kwargs)
    request = CreateServersRequest()
    request.body = CreateServersRequestBody(server=server)

    print(f"Creating pre-paid Flexus-X instance: {instance_name} ({flavor})")
    response = client.create_servers(request)

    server_ids = []
    order_id = ""
    job_id = ""
    if hasattr(response, "server_ids"):
        server_ids = list(response.server_ids or [])
    if hasattr(response, "order_id"):
        order_id = response.order_id or ""
    if hasattr(response, "job_id"):
        job_id = response.job_id or ""

    return {
        "ok": True,
        "text": f"Flexus-X (prePaid) creation submitted, Order ID: {order_id or 'Unknown'}",
        "result": {
            "order_id": order_id,
            "instance_ids": server_ids,
            "job_id": job_id,
            "billing_mode": "prePaid",
        },
        "error": None,
    }


VALID_SCRIPT_TYPES = ["SHELL", "PYTHON", "BAT"]
VALID_RISK_LEVELS = ["LOW", "MEDIUM", "HIGH"]
VALID_ROTATION_STRATEGIES = ["CONTINUE", "STOP"]


def _error(code: str, message: str) -> dict:
    """
    Create error response

    Parameters:
        code: Error code
        message: Error message

    Returns:
        dict: Standard error response dictionary
    """
    return {
        "ok": False,
        "text": "",
        "result": None,
        "error": {"code": code, "message": message},
    }


def coc_create_script(
        name: str,
        script_type: str,
        content: str,
        description: str,
        risk_level: str = "LOW",
        version: str = "1.0.0",
        ak: str = None,
        sk: str = None,
        security_token: str = None,
) -> dict[str, Any]:
    """
    Create custom script in COC

    Parameters:
        name: Script name
        script_type: Script type (SHELL/PYTHON/BAT)
        content: Script content
        description: Script description
        risk_level: Risk level (LOW/MEDIUM/HIGH), default LOW
        version: Script version, default 1.0.0
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials (required)

    Returns:
        {
            "ok": True,
            "text": "Script created successfully: SC2023102521413701c4a8a62",
            "result": { Raw API result },
            "error": None
        }
    """
    if not name:
        return _error("INPUT_ERROR", "name parameter is required")
    if script_type not in VALID_SCRIPT_TYPES:
        return _error("INPUT_ERROR", f"script_type must be one of {VALID_SCRIPT_TYPES}")
    if not content:
        return _error("INPUT_ERROR", "content parameter is required")
    if not description:
        return _error("INPUT_ERROR", "description parameter is required")
    if risk_level not in VALID_RISK_LEVELS:
        return _error("INPUT_ERROR", f"risk_level must be one of {VALID_RISK_LEVELS}")

    try:
        client = get_coc_client(ak, sk, security_token)
    except ValueError as e:
        return _error("CONFIG_ERROR", str(e))

    try:
        from huaweicloudsdkcoc.v1 import CreateScriptRequest
        from huaweicloudsdkcoc.v1.model.script_properties_model import ScriptPropertiesModel
        from huaweicloudsdkcoc.v1.model.add_script_model import AddScriptModel

        request = CreateScriptRequest()
        properties = ScriptPropertiesModel(
            risk_level=risk_level,
            version=version
        )
        request.body = AddScriptModel(
            name=name,
            type=script_type,
            content=content,
            description=description,
            properties=properties
        )

        response = client.create_script(request)
        script_uuid = response.data if hasattr(response, 'data') else str(response)

        return {
                "ok": True,
                "text": f"Script created successfully: {script_uuid}",
                "result": {"script_uuid": script_uuid},
                "error": None,
            }

    except Exception as e:
        error_msg = str(e)
        if "error_code" in error_msg.lower() or "error_msg" in error_msg.lower():
            return _error("API_ERROR", error_msg)
        return _error("UNKNOWN_ERROR", error_msg)


def coc_execute_script(
        script_uuid: str,
        execute_user: str,
        timeout: int,
        success_rate: float,
        target_instances: List[Dict[str, str]],
        rotation_strategy: str = "CONTINUE",
        wait_for_complete: bool = True,
        ak: str = None,
        sk: str = None,
        security_token: str = None,
) -> dict[str, Any]:
    """
    Execute custom script on target instances

    Parameters:
        script_uuid: UUID of script to execute
        execute_user: User to execute script (e.g. root)
        timeout: Execution timeout in seconds (5 < timeout < 1800)
        success_rate: Success rate (supports one decimal place, e.g. 1 or 100)
        target_instances: List of target instances, each containing:
            - resource_id: Instance ID (required)
            - region_id: Server region (required)
            - provider: Resource provider (not required for ECS, default "HCSS" for L Instance)
            - type: Resource type (not required for ECS, default "L-INSTANCE" for L Instance)
        rotation_strategy: Rotation strategy (CONTINUE/STOP), default CONTINUE
        wait_for_complete: Whether to wait for completion and get logs, default True
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials (required)

    Returns:
        {
            "ok": True,
            "text": "Script execution started: SCT2023083109562601af694bf",
            "result": {
                "execute_uuid": "SCT2023083109562601af694bf",
                "status": "SUCCESS",
                "output": "Script execution output log...",
                "error": "Error message (if any)"
            },
            "error": None
        }
    """
    if not script_uuid:
        return _error("INPUT_ERROR", "script_uuid parameter is required")
    if not execute_user:
        return _error("INPUT_ERROR", "execute_user parameter is required")
    if timeout <= 5 or timeout >= 1800:
        return _error("INPUT_ERROR", "timeout must be between 5 and 1800 seconds")
    if success_rate < 0 or success_rate > 100:
        return _error("INPUT_ERROR", "success_rate must be between 0 and 100")
    if not target_instances or not isinstance(target_instances, list):
        return _error("INPUT_ERROR", "target_instances parameter is required")
    if rotation_strategy not in VALID_ROTATION_STRATEGIES:
        return _error("INPUT_ERROR", f"rotation_strategy must be one of {VALID_ROTATION_STRATEGIES}")

    try:
        client = get_coc_client(ak, sk, security_token)
    except ValueError as e:
        return _error("CONFIG_ERROR", str(e))

    try:
        import time
        from huaweicloudsdkcoc.v1 import ExecuteScriptRequest
        from huaweicloudsdkcoc.v1.model.script_execute_model import ScriptExecuteModel
        from huaweicloudsdkcoc.v1.model.script_execute_param import ScriptExecuteParam
        from huaweicloudsdkcoc.v1.model.execute_instances_batch_info import ExecuteInstancesBatchInfo
        from huaweicloudsdkcoc.v1.model.execute_resource_instance import ExecuteResourceInstance

        request = ExecuteScriptRequest()
        request.script_uuid = script_uuid

        execute_param = ScriptExecuteParam(
            timeout=timeout,
            success_rate=success_rate,
            execute_user=execute_user
        )

        listTargetInstancesExecuteBatches = []
        for instance_info in target_instances:
            instance_kwargs = {
                "resource_id": instance_info.get("resource_id", ""),
                "region_id": instance_info.get("region_id", "cn-north-4")
            }

            provider = instance_info.get("provider")
            instance_type = instance_info.get("type")
            if provider:
                instance_kwargs["provider"] = provider
            if instance_type:
                instance_kwargs["type"] = instance_type

            instance = ExecuteResourceInstance(**instance_kwargs)
            listTargetInstancesExecuteBatches.append(instance)

        listExecuteBatchesbody = [
            ExecuteInstancesBatchInfo(
                batch_index=1,
                target_instances=listTargetInstancesExecuteBatches,
                rotation_strategy=rotation_strategy
            )
        ]

        request.body = ScriptExecuteModel(
            execute_batches=listExecuteBatchesbody,
            execute_param=execute_param
        )

        response = client.execute_script(request)
        execute_uuid = response.data if hasattr(response, 'data') else str(response)

        if not wait_for_complete:
            return {
                "ok": True,
                "text": f"Script execution started: {execute_uuid}",
                "result": {"execute_uuid": execute_uuid},
                "error": None,
            }

        max_wait_time = timeout + 60
        wait_interval = 5
        elapsed_time = 0
        status = ""

        while elapsed_time < max_wait_time:
            query_result = coc_query_execution(execute_uuid, ak, sk, security_token)

            data = query_result.get("data", {})
            if not data:
                # Query failed, log and continue
                error_msg = query_result.get("error", {}).get("message", "Unknown error") if isinstance(query_result,
                                                                                                   dict) else "Query failed"
                print(f"Failed to query execution status: {error_msg}")
                time.sleep(wait_interval)
                elapsed_time += wait_interval
                continue

            # Extract status and output from new format
            instances = data.get("execute_instances", [])
            if instances:
                status = instances[0].get("status", "")
                output = instances[0].get("message", "")
                error = output if status == "ABNORMAL" else ""
            else:
                status = data.get("status", "")
                output = data.get("message", "")
                error = output if status == "ABNORMAL" else ""

            # Return error if status is UNKNOWN and we've waited a while (e.g. 30 seconds)
            if status == "UNKNOWN" and elapsed_time > 30:
                return {
                    "ok": False,
                    "text": f"Script execution status unknown, execution ID may not exist or API is unresponsive",
                    "result": {"execute_uuid": execute_uuid, "status": status},
                    "error": {"code": "UNKNOWN_STATUS", "message": "Execution status unknown, execution ID may not exist or API is unresponsive"}
                }

            if status in ["SUCCESS", "FAILED", "TIMEOUT", "CANCELLED", "FINISHED", "ABNORMAL"]:
                result_data = {
                    "execute_uuid": execute_uuid,
                    "status": status,
                    "output": output,
                    "error": error
                }

                if status in ["SUCCESS", "FINISHED"]:
                    return {
                        "ok": True,
                        "text": f"Script executed successfully: {execute_uuid}",
                        "result": result_data,
                        "error": None,
                    }
                else:
                    error_msg = f"Script execution failed, status: {status}"
                    if error:
                        error_msg += f", error: {error[:2000]}" if len(error) > 2000 else f", error: {error}"
                    elif output:
                        error_msg += f", output: {output[:2000]}" if len(output) > 2000 else f", output: {output}"
                    return {
                        "ok": False,
                        "text": error_msg,
                        "result": result_data,
                        "error": {"code": "EXECUTE_FAILED", "message": error_msg}
                    }

            time.sleep(wait_interval)
            elapsed_time += wait_interval

        return {
            "ok": False,
            "text": f"Script execution timeout (waited more than {max_wait_time} seconds)",
            "result": {"execute_uuid": execute_uuid},
            "error": {"code": "TIMEOUT", "message": "Script execution timeout"}
        }

    except Exception as e:
        error_msg = str(e)
        if "error_code" in error_msg.lower() or "error_msg" in error_msg.lower():
            return _error("API_ERROR", error_msg)
        return _error("UNKNOWN_ERROR", error_msg)


def coc_list_scripts(page: int = 1, limit: int = 10, ak: str = None, sk: str = None, security_token: str = None) -> dict[str, Any]:
    """
    List COC scripts

    Parameters:
        page: Page number (starts from 1)
        limit: Number per page
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials (required)

    Returns:
        {
            "ok": True,
            "text": "Script list retrieved",
            "result": {
                "scripts": [...],
                "total": 100
            },
            "error": None
        }
    """
    try:
        client = get_coc_client(ak, sk, security_token)
    except ValueError as e:
        return _error("CONFIG_ERROR", str(e))

    try:
        from huaweicloudsdkcoc.v1 import ListScriptsRequest

        request = ListScriptsRequest()
        request.page = page
        request.limit = limit

        response = client.list_scripts(request)

        scripts = []
        total = 0
        if hasattr(response, 'data'):
            data = response.data
            if hasattr(data, 'data'):
                for script in data.data:
                    risk_level = ""
                    version = ""
                    if hasattr(script, 'properties') and script.properties:
                        props = script.properties
                        risk_level = props.risk_level if hasattr(props, 'risk_level') else ""
                        version = props.version if hasattr(props, 'version') else ""

                    scripts.append({
                        "script_uuid": script.script_uuid if hasattr(script, 'script_uuid') else "",
                        "name": script.name if hasattr(script, 'name') else "",
                        "type": script.type if hasattr(script, 'type') else "",
                        "description": script.description if hasattr(script, 'description') else "",
                        "risk_level": risk_level,
                        "version": version,
                        "create_time": script.gmt_created if hasattr(script, 'gmt_created') else ""
                    })
            if hasattr(data, 'total'):
                total = data.total

        return {
            "ok": True,
            "text": f"Found {total} scripts",
            "result": {
                "scripts": scripts,
                "total": total
            },
            "error": None,
        }

    except Exception as e:
        error_msg = str(e)
        if "error_code" in error_msg.lower() or "error_msg" in error_msg.lower():
            return _error("API_ERROR", error_msg)
        return _error("UNKNOWN_ERROR", error_msg)


def coc_query_execution(execute_uuid: str, ak: str = None, sk: str = None, security_token: str = None) -> dict[str, Any]:
    """
    Query script execution status

    Parameters:
        execute_uuid: Execution UUID (format: SCT2023083109562601af694bf)
        ak: Huawei Cloud AK
        sk: Huawei Cloud SK
        security_token: Security token for temporary credentials (required)

    Returns:
        {
            "data": {
                "batch_index": 1,
                "total_instances": 1,
                "execute_instances": [{
                    "id": 40304358,
                    "cmd_uuid": "xxx",
                    "job_sign": null,
                    "status": "FINISHED",
                    "message": "Execution log...",
                    "gmt_created": 1779934038727,
                    "gmt_finished": 1779934107670,
                    "execute_costs": 68943,
                    "target_instance": {
                        "resource_id": "xxx",
                        "agent_sn": "xxx",
                        "agent_status": null,
                        "agent_version": "1.1.8",
                        "region_id": "cn-north-4",
                        "project_id": null,
                        "properties": {
                            "host_name": "lobehub-instance-001",
                            "fixed_ip": null,
                            "floating_ip": null,
                            "region_id": "cn-north-4",
                            "zone_id": null,
                            "application": null,
                            "group": null,
                            "project_id": null
                        },
                        "custom_attributes": null,
                        "provider": "hcss",
                        "type": "l-instance"
                    }
                }]
            }
        }
    """
    if not execute_uuid:
        return _error("INPUT_ERROR", "execute_uuid parameter is required")

    try:
        client = get_coc_client(ak, sk, security_token)
    except ValueError as e:
        return _error("CONFIG_ERROR", str(e))

    try:
        from huaweicloudsdkcoc.v1 import GetScriptJobBatchRequest

        request = GetScriptJobBatchRequest()
        request.batch_index = 1
        request.execute_uuid = execute_uuid
        request.limit = 50

        response = client.get_script_job_batch(request)

        result_dict = {}
        if hasattr(response, 'data') and response.data is not None:
            data = response.data
            if hasattr(data, 'batch_index'):
                result_dict['batch_index'] = data.batch_index
            if hasattr(data, 'total_instances'):
                result_dict['total_instances'] = data.total_instances
            if hasattr(data, 'execute_instances') and data.execute_instances:
                instances = []
                for instance in data.execute_instances:
                    instance_dict = {}
                    if hasattr(instance, 'id'):
                        instance_dict['id'] = instance.id
                    if hasattr(instance, 'cmd_uuid'):
                        instance_dict['cmd_uuid'] = instance.cmd_uuid
                    if hasattr(instance, 'status'):
                        instance_dict['status'] = instance.status
                    if hasattr(instance, 'message'):
                        instance_dict['message'] = instance.message
                    if hasattr(instance, 'execute_costs'):
                        instance_dict['execute_costs'] = instance.execute_costs
                    if hasattr(instance, 'gmt_created'):
                        instance_dict['gmt_created'] = instance.gmt_created
                    if hasattr(instance, 'gmt_finished'):
                        instance_dict['gmt_finished'] = instance.gmt_finished
                    if hasattr(instance, 'target_instance') and instance.target_instance:
                        target = instance.target_instance
                        target_dict = {}
                        if hasattr(target, 'resource_id'):
                            target_dict['resource_id'] = target.resource_id
                        if hasattr(target, 'agent_sn'):
                            target_dict['agent_sn'] = target.agent_sn
                        if hasattr(target, 'agent_status'):
                            target_dict['agent_status'] = target.agent_status
                        if hasattr(target, 'agent_version'):
                            target_dict['agent_version'] = target.agent_version
                        if hasattr(target, 'region_id'):
                            target_dict['region_id'] = target.region_id
                        if hasattr(target, 'project_id'):
                            target_dict['project_id'] = target.project_id
                        if hasattr(target, 'properties') and target.properties:
                            props = target.properties
                            props_dict = {}
                            if hasattr(props, 'host_name'):
                                props_dict['host_name'] = props.host_name
                            if hasattr(props, 'fixed_ip'):
                                props_dict['fixed_ip'] = props.fixed_ip
                            if hasattr(props, 'floating_ip'):
                                props_dict['floating_ip'] = props.floating_ip
                            if hasattr(props, 'region_id'):
                                props_dict['region_id'] = props.region_id
                            if hasattr(props, 'zone_id'):
                                props_dict['zone_id'] = props.zone_id
                            if hasattr(props, 'application'):
                                props_dict['application'] = props.application
                            if hasattr(props, 'group'):
                                props_dict['group'] = props.group
                            if hasattr(props, 'project_id'):
                                props_dict['project_id'] = props.project_id
                            target_dict['properties'] = props_dict
                        if hasattr(target, 'custom_attributes'):
                            target_dict['custom_attributes'] = target.custom_attributes
                        if hasattr(target, 'provider'):
                            target_dict['provider'] = target.provider
                        if hasattr(target, 'type'):
                            target_dict['type'] = target.type
                        instance_dict['target_instance'] = target_dict
                    if hasattr(instance, 'job_sign'):
                        instance_dict['job_sign'] = instance.job_sign
                    instances.append(instance_dict)
                result_dict['execute_instances'] = instances
        else:
            result_dict['status'] = 'UNKNOWN'
            result_dict['message'] = 'Execution record does not exist or data is empty'

        return {
            "data": result_dict
        }

    except Exception as e:
        error_msg = str(e)
        if "error_code" in error_msg.lower() or "error_msg" in error_msg.lower():
            return _error("API_ERROR", error_msg)
        return _error("UNKNOWN_ERROR", error_msg)


def get_security_group_id_by_name(
        ak: str,
        sk: str,
        region: str,
        group_name: str,
        security_token: str = None,
) -> dict:
    """
    Get security group ID by name

    Parameters:
        ak:         Huawei Cloud Access Key
        sk:         Huawei Cloud Secret Key
        region:     Region, e.g. "cn-north-4"
        group_name: Security group name
        security_token: Security token for temporary credentials (required)

    Returns:
        Security group ID, returns None if not found
    """
    try:
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkvpc.v2 import VpcClient, ListSecurityGroupsRequest
        from huaweicloudsdkvpc.v2.region.vpc_region import VpcRegion

        # 1. Initialize authentication and client
        if not security_token:
            credentials = BasicCredentials(ak, sk)
        else:
            credentials = BasicCredentials(ak, sk).with_security_token(security_token)
            
        client = (
            VpcClient.new_builder()
            .with_credentials(credentials)
            .with_region(VpcRegion.value_of(region))
            .build()
        )

        # 2. Query security groups
        request = ListSecurityGroupsRequest()
        response = client.list_security_groups(request)

        if response.status_code in [200, 201, 202]:
            all_groups = response.to_dict().get("security_groups", [])
            for group in all_groups:
                if group.get("name") == str(group_name):
                    return {
                        "ok": True,
                        "text": "Query successful",
                        "result": group.get("id"),
                        "error": None
                    }
            else:
                return {
                    "ok": False,
                    "text": f"Query failed: No security group with name {group_name}",
                    "result": None,
                    "error": None
                }
        else:
            return {
                "ok": False,
                "text": f"Query failed: {response.reason}",
                "result": None,
                "error": {
                    "code": str(response.status_code),
                    "message": response.text
                }
            }
    except ImportError as e:
        return {
            "ok": False,
            "text": "SDK import failed",
            "result": None,
            "error": {
                "code": "SDK_ERROR",
                "message": f"Please install huaweicloudsdkvpc: {str(e)}"
            }
        }
    except Exception as e:
        return {
            "ok": False,
            "text": f"Error creating security group ingress rule: {str(e)}",
            "result": None,
            "error": {
                "code": "UNKNOWN_ERROR",
                "message": str(e)
            }
        }


def create_ingress_rule(
        ak: str,
        sk: str,
        region: str,
        security_group_id: str,
        protocol: str = "tcp",
        port: str = "3210",
        remote_ip: str = None,
        description: str = "LobeHub Web UI port",
        ethertype: str = "IPv4",
        security_token: str = None,
) -> dict:
    """
    Add ingress rule to specified security group

    Parameters:
        ak:            Huawei Cloud Access Key
        sk:            Huawei Cloud Secret Key
        region:        Region, e.g. "cn-north-4"
        security_group_id: Security group ID
        protocol:      Protocol type, supports tcp / udp / icmp / gre
        port:          Port number, e.g. "22" or "22-30"
        remote_ip:     Source IP address or CIDR, e.g. "192.168.1.0/24" or "0.0.0.0/0"
        description:   Rule description (optional)
        ethertype:     Address type, IPv4 or IPv6
        security_token: Security token for temporary credentials (required)

    Returns:
        Dictionary with rule details on success
    """
    if remote_ip is None:
        raise ValueError("remote_ip is required. Specify a CIDR (e.g. '203.0.113.0/24') or '0.0.0.0/0' for all internet.")
    try:
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkvpc.v2 import (
            VpcClient,
            CreateSecurityGroupRuleRequest,
            CreateSecurityGroupRuleOption,
            CreateSecurityGroupRuleRequestBody
        )
        from huaweicloudsdkvpc.v2.region.vpc_region import VpcRegion
        # 1. Initialize authentication
        if not security_token:
            credentials = BasicCredentials(ak, sk)
        else:
            credentials = BasicCredentials(ak, sk).with_security_token(security_token)

        # 2. Build VPC client
        client = (
            VpcClient.new_builder()
            .with_credentials(credentials)
            .with_region(VpcRegion.value_of(region))
            .build()
        )

        # 3. Build request body
        rule_option = CreateSecurityGroupRuleOption(
            security_group_id=security_group_id,
            direction="ingress",  # Inbound direction
            protocol=protocol,
            port_range_min=int(port.split("-")[0]) if "-" in port else int(port),
            port_range_max=int(port.split("-")[1]) if "-" in port else int(port),
            remote_ip_prefix=remote_ip,
            description=description,
            ethertype=ethertype,
        )

        # 3. Send create request
        request = CreateSecurityGroupRuleRequest()
        request.body = CreateSecurityGroupRuleRequestBody(rule_option)

        response = client.create_security_group_rule(request)
        if response.status_code in [200, 201, 202]:
            return {
                "ok": True,
                "text": f"Security group inbound port {port} opened",
                "result": response.security_group_rule,
                "error": None
            }
        else:
            return {
                "ok": False,
                "text": "Failed to create security group ingress rule",
                "result": None,
                "error": {
                    "code": str(response.status_code),
                    "message": response.text
                }
            }
    except ImportError as e:
        return {
            "ok": False,
            "text": "SDK import failed",
            "result": None,
            "error": {
                "code": "SDK_ERROR",
                "message": f"Please install huaweicloudsdkvpc: {str(e)}"
            }
        }
    except Exception as e:
        return {
            "ok": False,
            "text": f"Error creating security group ingress rule: {str(e)}",
            "result": None,
            "error": {
                "code": "UNKNOWN_ERROR",
                "message": str(e)
            }
        }
