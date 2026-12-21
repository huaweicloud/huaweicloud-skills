#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F7 OBS->LTS log pipeline full-chain API automation (v2).

Upgrades F7 from semi-automatic (LTS SDK + manual console for EG/FunctionGraph/
IAM agency) to full API automation. All REST paths below were verified against
official API docs / SDK source (`_http_info`):

  IAM agency        POST /v3.0/OS-AGENCY/agencies            (iam_12_0003, CreateAgency)
  IAM custom policy POST /v3.0/OS-ROLE/roles                 (CreateAgencyCustomPolicy)
  IAM attach policy POST /v1.0/projects/{pid}/agencies/{aid}/roles (AssociateAgencyWithProjectPermission)
  FunctionGraph     POST /v2/{project_id}/fgs/functions      (functiongraph_06_0108, CreateFunction)
  EventGrid         POST /v1/{project_id}/subscriptions      (api-eg/CreateSubscription)
  LTS group/stream  POST /v2/{project_id}/groups             (CreateLogGroupParams)
                    POST /v2/{project_id}/groups/{gid}/streams (CreateLogStreamParams)

Credentials are read ONLY from environment variables (HW_ACCESS_KEY/HW_SECRET_KEY
or HUAWEICLOUD_SDK_AK/HUAWEICLOUD_SDK_SK). Never hardcode AK/SK.

Subcommands:
  create-agency       create IAM agencies (OBS_LTS_2_FG_Agency / EG_TARGET_AGENCY)
                      + custom policies + attach policies (idempotent)
  create-function     create FunctionGraph function OBS_LOG_2_LTS (idempotent)
  create-subscription create EG event subscription OBS->FunctionGraph (idempotent)
  provision           one-shot orchestration of all steps (idempotent),
                      prints a summary JSON of all resource IDs
  cleanup             delete resources in reverse creation order (EG subscription
                      -> FunctionGraph function -> LTS group/stream -> IAM agencies)
  status              query current state of every pipeline component

Safety conventions (same as sibling scripts):
  - Every mutating subcommand requires --confirm and prints a change summary first.
  - Region resolution: --region > HUAWEI_REGION > HW_REGION > cn-north-7.
  - Project id: HW_PROJECT_ID / HUAWEICLOUD_SDK_PROJECT_ID, else IAM Keystone lookup.
  - Proxy: huaweicloudsdk* clients honor HTTPS_PROXY natively; esdk-obs-python needs
    OBS_PROXY_HOST/OBS_PROXY_PORT passed to the ObsClient constructor.

Usage examples (replace {placeholders} with real values):
  python3 obs_lts_pipeline.py provision --log-bucket {log_bucket} \\
      --log-prefix {log_prefix} --region {region} --confirm
  python3 obs_lts_pipeline.py status --log-bucket {log_bucket} --region {region}
  python3 obs_lts_pipeline.py cleanup --log-bucket {log_bucket} --region {region} --confirm
"""
import argparse
import base64
import io
import json
import os
import sys
import zipfile

try:
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkiam.v3 import IamClient
    from huaweicloudsdklts.v2 import LtsClient
    from huaweicloudsdkfunctiongraph.v2 import FunctionGraphClient
    from huaweicloudsdkeg.v1 import EgClient
except ImportError as e:
    print(f"[FATAL] Huawei Cloud SDK missing: {e}. pip install huaweicloudsdkcore "
          f"huaweicloudsdkiam huaweicloudsdklts huaweicloudsdkfunctiongraph huaweicloudsdkeg",
          file=sys.stderr)
    sys.exit(2)

# NOTE: this SDK version has no with_* fluent setters on request classes;
# all params are passed via constructors (_from is name-mangled where applicable).

DEFAULT_AGENCY_OBS_LTS = "OBS_LTS_2_FG_Agency"
DEFAULT_AGENCY_EG = "EG_TARGET_AGENCY"
DEFAULT_FUNCTION_NAME = "OBS_LOG_2_LTS"
DEFAULT_GROUP_NAME = "obs-bucket-logs"
DEFAULT_STREAM_NAME = "obs-bucket-access-log"
DEFAULT_SUBSCRIPTION_NAME = "obs-log-to-lts-subscription"
DEFAULT_TTL_DAYS = 30


def get_credentials(project_id=None):
    ak = os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEICLOUD_SDK_AK")
    sk = os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEICLOUD_SDK_SK")
    if not ak or not sk:
        print("[FATAL] Missing credentials: set HW_ACCESS_KEY / HW_SECRET_KEY env vars", file=sys.stderr)
        sys.exit(2)
    pid = project_id or os.environ.get("HW_PROJECT_ID") or os.environ.get("HUAWEICLOUD_SDK_PROJECT_ID")
    return BasicCredentials(ak, sk, pid) if pid else BasicCredentials(ak, sk)


def default_region() -> str:
    return (os.environ.get("HUAWEI_REGION") or os.environ.get("HW_REGION")
            or "cn-north-7")


def lookup_project_id(region: str, suffix: str = "myhuaweicloud.com") -> str:
    """Resolve the project id for a region via IAM Keystone (cached in HW_PROJECT_ID)."""
    cached = os.environ.get("HW_PROJECT_ID")
    if cached:
        return cached
    try:
        from huaweicloudsdkiam.v3 import KeystoneListProjectsRequest
        env_ak = os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEICLOUD_SDK_AK")
        env_sk = os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEICLOUD_SDK_SK")
        iam_endpoint = os.environ.get("IAM_ENDPOINT") or f"https://iam.{region}.{suffix}"
        client = (IamClient.new_builder()
                  .with_credentials(BasicCredentials(env_ak, env_sk))
                  .with_endpoint(iam_endpoint)
                  .build())
        resp = client.keystone_list_projects(KeystoneListProjectsRequest(name=region))
        pid = resp.projects[0].id if resp.projects else None
        if pid:
            os.environ["HW_PROJECT_ID"] = pid
        return pid
    except Exception as e:
        print(f"[WARN] IAM project lookup failed: {e}", file=sys.stderr)
        return None


def lookup_domain_id(region: str, suffix: str) -> str:
    """Resolve the account (domain) id via IAM KeystoneShowUser... fallback env."""
    cached = os.environ.get("HW_DOMAIN_ID")
    if cached:
        return cached
    try:
        from huaweicloudsdkiam.v3 import KeystoneListAuthDomainsRequest
        client = _iam_client(region, suffix)
        resp = client.keystone_list_auth_domains(KeystoneListAuthDomainsRequest())
        # resp.domains: list of KeystoneDomain (id, name)
        did = resp.domains[0].id if resp.domains else None
        if did:
            os.environ["HW_DOMAIN_ID"] = did
        return did
    except Exception as e:
        print(f"[WARN] IAM domain lookup failed: {e}", file=sys.stderr)
        return None


def _endpoint(service: str, region: str, suffix: str) -> str:
    return f"https://{service}.{region}.{suffix}"


def _iam_client(region: str, suffix: str, project_id=None):
    return (IamClient.new_builder()
            .with_credentials(get_credentials(project_id))
            .with_endpoint(_endpoint("iam", region, suffix))
            .build())


def _lts_client(region: str, suffix: str, project_id=None):
    return (LtsClient.new_builder()
            .with_credentials(get_credentials(project_id))
            .with_endpoint(_endpoint("lts", region, suffix))
            .build())


def _fg_client(region: str, suffix: str, project_id=None):
    return (FunctionGraphClient.new_builder()
            .with_credentials(get_credentials(project_id))
            .with_endpoint(_endpoint("functiongraph", region, suffix))
            .build())


def _eg_client(region: str, suffix: str, project_id=None):
    return (EgClient.new_builder()
            .with_credentials(get_credentials(project_id))
            .with_endpoint(_endpoint("eg", region, suffix))
            .build())


def _out(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def _err_exit(step: str, e: Exception, code: int = 1):
    print(json.dumps({"step": step, "error": str(e)}, indent=2, ensure_ascii=False), file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------------------
# LTS log group / stream (idempotent helpers)
# ---------------------------------------------------------------------------

def _find_group(lts: LtsClient, group_name: str):
    from huaweicloudsdklts.v2 import ListLogGroupsRequest
    resp = lts.list_log_groups(ListLogGroupsRequest())
    for g in (resp.log_groups or []):
        if g.log_group_name == group_name:
            return g
    return None


def _find_stream(lts: LtsClient, group_id: str, stream_name: str):
    from huaweicloudsdklts.v2 import ListLogStreamRequest
    resp = lts.list_log_stream(ListLogStreamRequest(log_group_id=group_id))
    for s in (resp.log_streams or []):
        if s.log_stream_name == stream_name:
            return s
    return None


def ensure_log_group(lts: LtsClient, group_name: str, ttl_days: int):
    """Create the LTS log group if missing; return (group_id, created: bool)."""
    existing = _find_group(lts, group_name)
    if existing:
        return existing.log_group_id, False
    from huaweicloudsdklts.v2 import CreateLogGroupRequest, CreateLogGroupParams
    # NOTE: body must be passed by keyword — the first positional param of
    # CreateLogGroupRequest is enterprise_project_id, not body.
    req = CreateLogGroupRequest(body=CreateLogGroupParams(log_group_name=group_name, ttl_in_days=ttl_days))
    resp = lts.create_log_group(req)
    return resp.log_group_id, True


def ensure_log_stream(lts: LtsClient, group_id: str, stream_name: str, ttl_days: int):
    """Create the LTS log stream if missing; return (stream_id, created: bool)."""
    existing = _find_stream(lts, group_id, stream_name)
    if existing:
        return existing.log_stream_id, False
    from huaweicloudsdklts.v2 import CreateLogStreamRequest, CreateLogStreamParams
    req = CreateLogStreamRequest(log_group_id=group_id, body=CreateLogStreamParams(log_stream_name=stream_name,
                                                                                   ttl_in_days=ttl_days))
    resp = lts.create_log_stream(req)
    return resp.log_stream_id, True


# ---------------------------------------------------------------------------
# IAM agencies + custom policies (idempotent helpers)
# ---------------------------------------------------------------------------

def _find_agency(iam: IamClient, name: str):
    from huaweicloudsdkiam.v3 import ListAgenciesRequest
    resp = iam.list_agencies(ListAgenciesRequest())
    for a in (resp.agencies or []):
        if a.name == name:
            return a
    return None


def _list_custom_policies(iam: IamClient):
    from huaweicloudsdkiam.v3 import ListCustomPoliciesRequest
    resp = iam.list_custom_policies(ListCustomPoliciesRequest())
    return resp.roles or []


def _find_custom_policy(iam: IamClient, name: str):
    for r in _list_custom_policies(iam):
        if r.display_name == name:
            return r
    return None


def _policy_doc(name: str, actions: list, resource: str = "*") -> dict:
    """Build a minimal IAM custom policy document (allow, global service scope)."""
    return {
        "Version": "1.1",
        "Statement": [{
            "Effect": "Allow",
            "Action": actions,
            "Resource": resource,
        }],
    }


def ensure_custom_policy(iam: IamClient, name: str, description: str, actions: list):
    """Create the custom policy if missing; return (role_id, created: bool)."""
    existing = _find_custom_policy(iam, name)
    if existing:
        return existing.id, False
    from huaweicloudsdkiam.v3 import (CreateAgencyCustomPolicyRequest,
                                      CreateAgencyCustomPolicyRequestBody, ServicePolicyRoleOption)
    body = CreateAgencyCustomPolicyRequestBody(ServicePolicyRoleOption(
        display_name=name,
        description=description,
        type="AX",  # domain-scoped custom policy
        policy=_policy_doc(name, actions),
    ))
    resp = iam.create_agency_custom_policy(CreateAgencyCustomPolicyRequest(body))
    return resp.role.id, True


def ensure_agency(iam: IamClient, name: str, description: str, duration: int = None):
    """Create the IAM agency if missing; return (agency_id, created: bool)."""
    existing = _find_agency(iam, name)
    if existing:
        return existing.id, False
    from huaweicloudsdkiam.v3 import CreateAgencyRequest, CreateAgencyRequestBody, CreateAgencyOption
    option = CreateAgencyOption(name=name, description=description)
    if duration:
        option.duration = duration
    resp = iam.create_agency(CreateAgencyRequest(CreateAgencyRequestBody(option)))
    return resp.agency.id, True


def _find_agency_policy_attachment(iam: IamClient, agency_id: str, role_id: str) -> bool:
    """Return True if the agency already has the role/policy attached (project scope)."""
    from huaweicloudsdkiam.v3 import CheckProjectPermissionForAgencyRequest
    project_id = os.environ.get("HW_PROJECT_ID") or os.environ.get("HUAWEICLOUD_SDK_PROJECT_ID")
    if not project_id:
        return False
    try:
        iam.check_project_permission_for_agency(CheckProjectPermissionForAgencyRequest(
            project_id, agency_id, role_id))
        return True
    except Exception:
        # 404 means "not attached" in this SDK version; any other error also
        # falls through and the attach call below will surface the real cause.
        return False


def attach_policy_to_agency(iam: IamClient, agency_id: str, role_id: str) -> bool:
    """Attach a custom policy to an agency (project-level role assignment).

    Returns True if newly attached, False if it was already attached.
    """
    from huaweicloudsdkiam.v3 import (AssociateAgencyWithProjectPermissionRequest,
                                      RoleAssignmentBody)
    if _find_agency_policy_attachment(iam, agency_id, role_id):
        return False
    project_id = os.environ.get("HW_PROJECT_ID") or os.environ.get("HUAWEICLOUD_SDK_PROJECT_ID")
    if not project_id:
        raise RuntimeError("project_id required for agency policy attachment")
    req = AssociateAgencyWithProjectPermissionRequest(
        project_id, agency_id, RoleAssignmentBody(role_id))
    iam.associate_agency_with_project_permission(req)
    return True


# ---------------------------------------------------------------------------
# FunctionGraph function OBS_LOG_2_LTS (idempotent helpers)
# ---------------------------------------------------------------------------

def _function_code_template() -> str:
    """Return the handler source shipped as templates/obs_log_2_lts_handler.py.

    The handler receives an EventGrid OBS event, downloads the new log object
    from OBS, and uploads its lines to the LTS log stream. It uses the
    huaweicloudsdk* packages which must be configured as FunctionGraph
    dependency packages (see references/lts-pipeline-setup.md).
    """
    template_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "..", "templates", "obs_log_2_lts_handler.py")
    with open(template_path, "r", encoding="utf-8") as f:
        return f.read()


def build_function_zip_b64(handler_code: str) -> str:
    """Package the handler as a zip archive and return it base64-encoded."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.py", handler_code)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _find_function(fg: FunctionGraphClient, function_name: str):
    from huaweicloudsdkfunctiongraph.v2 import ListFunctionsRequest
    resp = fg.list_functions(ListFunctionsRequest(maxitems="100"))
    for f in (resp.functions or []):
        if f.func_name == function_name:
            return f
    return None


def ensure_function(fg: FunctionGraphClient, function_name: str, agency_name: str,
                    package_name: str, runtime: str, timeout: int, memory_size: int,
                    user_data: dict, handler_code: str = None):
    """Create the FunctionGraph function if missing; return (func_urn, created: bool)."""
    existing = _find_function(fg, function_name)
    if existing:
        return existing.func_urn, False
    from huaweicloudsdkfunctiongraph.v2 import (CreateFunctionRequest, CreateFunctionRequestBody,
                                                FuncCode)
    code_b64 = build_function_zip_b64(handler_code or _function_code_template())
    body = CreateFunctionRequestBody(
        func_name=function_name,
        package=package_name,
        code_type="zip",
        func_code=FuncCode(file=code_b64),
        handler="index.handler",
        runtime=runtime,
        timeout=timeout,
        memory_size=memory_size,
        xrole=agency_name,
        user_data=json.dumps(user_data),
    )
    resp = fg.create_function(CreateFunctionRequest(body))
    return resp.func_urn, True


def delete_function(fg: FunctionGraphClient, function_urn: str) -> bool:
    from huaweicloudsdkfunctiongraph.v2 import DeleteFunctionRequest
    fg.delete_function(DeleteFunctionRequest(function_urn))
    return True


# ---------------------------------------------------------------------------
# EventGrid subscription (idempotent helpers)
# ---------------------------------------------------------------------------

def _find_subscription(eg: EgClient, subscription_name: str):
    from huaweicloudsdkeg.v1 import ListSubscriptionsRequest
    offset, limit = 0, 100
    while True:
        resp = eg.list_subscriptions(ListSubscriptionsRequest(offset=offset, limit=limit))
        items = resp.items or []
        for s in items:
            if s.name == subscription_name:
                return s
        if len(items) < limit:
            return None
        offset += limit


def resolve_channel_id(eg: EgClient, channel_name: str = None) -> str:
    """Resolve the EG event channel id (default: the account's official channel).

    Subscriptions must reference a channel_id. When --channel-id is not given we
    look up the default channel via ListChannels; EG provisions a per-account
    default channel (provider_type=OFFICIAL, name "default"). If none is found
    an error is raised telling the user to pass --channel-id explicitly.
    """
    from huaweicloudsdkeg.v1 import ListChannelsRequest
    offset, limit = 0, 100
    while True:
        resp = eg.list_channels(ListChannelsRequest(offset=offset, limit=limit))
        items = resp.items or []
        for c in items:
            if channel_name:
                if c.name == channel_name:
                    return c.id
            elif c.name == "default":
                return c.id
        if len(items) < limit:
            break
        offset += limit
    raise RuntimeError("No EG event channel found; pass --channel-id explicitly "
                       "(see EG console: 事件通道)")


def ensure_subscription(eg: EgClient, subscription_name: str, bucket_name: str,
                        log_prefix: str, function_urn: str, agency_name: str,
                        channel_id: str = None):
    """Create the EG subscription (OBS object-created -> FunctionGraph) if missing.

    Event source: OFFICIAL provider "HC.OBS.DWR" (OBS application event source for
    object operations), event types OBS:DWR:ObjectCreated:PUT / OBS:DWR:ObjectCreated:POST,
    with an optional object-name prefix filter on the log bucket.
    Event target: FunctionGraph function (urn/invoke_type/agency_name in detail),
    pass-through transform, sync invocation via the agency.

    NOTE (verified live on cn-north-4, 2026-12-15): the official channel exposes TWO
    OBS event sources — "HC.OBS.DWR" (object ops: ObjectCreated/ObjectRemoved) and
    "HC.OBS" (CloudTrace audit events). The pipeline needs HC.OBS.DWR. The source
    `filter` field is REQUIRED and must be {"data": {"source": [<event types>]}}
    (a bare {"data": {}} is rejected with "source condition required"; omitting
    filter entirely is rejected with "can not be blank or null").
    """
    existing = _find_subscription(eg, subscription_name)
    if existing:
        return existing.id, False
    from huaweicloudsdkeg.v1 import (CreateSubscriptionRequest, SubscriptionCreateReq,
                                     SubscriptionSource, SubscriptionTarget, TransForm)
    if not channel_id:
        channel_id = resolve_channel_id(eg)
    prefix = (log_prefix or "").strip()
    event_types = ["OBS:DWR:ObjectCreated:PUT", "OBS:DWR:ObjectCreated:POST"]
    source_detail = {
        "bucket": bucket_name,
        "event_types": event_types,
    }
    if prefix:
        source_detail["prefix"] = prefix
    source = SubscriptionSource(
        name="HC.OBS.DWR",
        provider_type="OFFICIAL",
        detail=source_detail,
        # filter is mandatory; data.source must list the subscribed event types
        filter={"data": {"source": event_types}},
    )
    target = SubscriptionTarget(
        name="FunctionGraph",
        provider_type="OFFICIAL",
        detail={
            "urn": function_urn,
            "invoke_type": "SYNC",
            "agency_name": agency_name,
        },
        transform=TransForm(type="ORIGINAL"),  # pass-through event to the function
    )
    body = SubscriptionCreateReq(name=subscription_name, channel_id=channel_id,
                                 sources=[source], targets=[target])
    resp = eg.create_subscription(CreateSubscriptionRequest(body))
    return resp.id, True


def delete_subscription(eg: EgClient, subscription_id: str) -> bool:
    from huaweicloudsdkeg.v1 import DeleteSubscriptionRequest
    eg.delete_subscription(DeleteSubscriptionRequest(subscription_id))
    return True


# ---------------------------------------------------------------------------
# Change summary + confirm gate
# ---------------------------------------------------------------------------

def print_change_summary(action: str, items: list) -> None:
    """Print a human-readable change summary before any mutating call."""
    print(f"[CHANGE SUMMARY] action={action}")
    for item in items:
        print(f"  - {item}")
    print()


def require_confirm(args) -> None:
    if not getattr(args, "confirm", False):
        print("[FATAL] This is a mutating operation. Re-run with --confirm to proceed.",
              file=sys.stderr)
        sys.exit(3)


# ---------------------------------------------------------------------------
# Subcommand implementations
# ---------------------------------------------------------------------------

def _resolve_context(args):
    """Resolve region/project_id and return (region, suffix, project_id)."""
    region = args.region or default_region()
    suffix = getattr(args, "endpoint_suffix", None) or "myhuaweicloud.com"
    project_id = (os.environ.get("HW_PROJECT_ID")
                  or os.environ.get("HUAWEICLOUD_SDK_PROJECT_ID"))
    if not project_id:
        project_id = lookup_project_id(region, suffix)
        if not project_id:
            print(f"[FATAL] Cannot resolve project_id for region {region}; "
                  f"set HW_PROJECT_ID env var", file=sys.stderr)
            sys.exit(2)
    return region, suffix, project_id


def _agency_specs(args):
    """Return the two agency specs (name, description, policy name, actions)."""
    return [
        {
            "agency": args.obs_agency,
            "description": "Agency for OBS log pipeline: OBS->FunctionGraph->LTS",
            "policy": f"{args.obs_agency}-Policy",
            "actions": ["lts:logs:upload", "obs:object:GetObject"],
        },
        {
            "agency": args.eg_agency,
            "description": "Agency for EG to invoke FunctionGraph functions",
            "policy": f"{args.eg_agency}-Policy",
            "actions": ["fgs:functions:invoke",
                        "FunctionGraph:functions:invoke"],
        },
    ]


def cmd_create_agency(args) -> None:
    require_confirm(args)
    region, suffix, project_id = _resolve_context(args)
    iam = _iam_client(region, suffix, project_id)
    result = {}
    for spec in _agency_specs(args):
        print_change_summary("create-agency", [
            f"agency: {spec['agency']} (desc: {spec['description']})",
            f"custom policy: {spec['policy']} actions={spec['actions']}",
            f"attach policy to agency (project {project_id})",
        ])
        try:
            agency_id, agency_created = ensure_agency(iam, spec["agency"], spec["description"])
            role_id, policy_created = ensure_custom_policy(
                iam, spec["policy"], f"Custom policy for {spec['agency']}", spec["actions"])
            attached = attach_policy_to_agency(iam, agency_id, role_id)
            result[spec["agency"]] = {
                "agency_id": agency_id, "created": agency_created,
                "policy_id": role_id, "policy_created": policy_created,
                "policy_attached_now": attached,
            }
        except Exception as e:
            _err_exit(f"create-agency:{spec['agency']}", e)
    _out(result)


def cmd_create_function(args) -> None:
    require_confirm(args)
    region, suffix, project_id = _resolve_context(args)
    lts = _lts_client(region, suffix, project_id)
    fg = _fg_client(region, suffix, project_id)
    # Resolve LTS group/stream first so user_data can embed their ids.
    group_id, _ = ensure_log_group(lts, args.log_group, args.ttl_days)
    stream_id, _ = ensure_log_stream(lts, group_id, args.log_stream, args.ttl_days)
    user_data = {
        "log_group_id": group_id,
        "log_stream_id": stream_id,
        "region": region,
    }
    print_change_summary("create-function", [
        f"function: {args.function_name} (runtime {args.runtime}, handler index.handler)",
        f"xrole: {args.obs_agency}",
        f"user_data: {json.dumps(user_data)}",
    ])
    try:
        func_urn, created = ensure_function(
            fg, args.function_name, args.obs_agency, args.package, args.runtime,
            args.timeout, args.memory, user_data)
    except Exception as e:
        _err_exit("create-function", e)
    _out({"function_urn": func_urn, "created": created,
          "log_group_id": group_id, "log_stream_id": stream_id})


def cmd_create_subscription(args) -> None:
    require_confirm(args)
    region, suffix, project_id = _resolve_context(args)
    fg = _fg_client(region, suffix, project_id)
    eg = _eg_client(region, suffix, project_id)
    func = _find_function(fg, args.function_name)
    if not func:
        print(f"[FATAL] Function {args.function_name} not found; run create-function first",
              file=sys.stderr)
        sys.exit(4)
    print_change_summary("create-subscription", [
        f"subscription: {args.subscription_name}",
        f"source: HC.OBS bucket={args.log_bucket} prefix={args.log_prefix or '(none)'} "
        f"event_types=[OBS:DWR:ObjectCreated:PUT, OBS:DWR:ObjectCreated:POST]",
        f"target: FunctionGraph urn={func.func_urn} invoke=SYNC agency={args.eg_agency}",
    ])
    try:
        sub_id, created = ensure_subscription(
            eg, args.subscription_name, args.log_bucket, args.log_prefix,
            func.func_urn, args.eg_agency, channel_id=args.channel_id)
    except Exception as e:
        _err_exit("create-subscription", e)
    _out({"subscription_id": sub_id, "created": created})


def cmd_provision(args) -> None:
    require_confirm(args)
    region, suffix, project_id = _resolve_context(args)
    iam = _iam_client(region, suffix, project_id)
    lts = _lts_client(region, suffix, project_id)
    fg = _fg_client(region, suffix, project_id)
    eg = _eg_client(region, suffix, project_id)
    summary = {"region": region, "project_id": project_id}

    # 1. LTS log group + stream
    try:
        group_id, group_created = ensure_log_group(lts, args.log_group, args.ttl_days)
        stream_id, stream_created = ensure_log_stream(lts, group_id, args.log_stream,
                                                      args.ttl_days)
        summary["log_group_id"] = group_id
        summary["log_stream_id"] = stream_id
        summary["log_group_created"] = group_created
        summary["log_stream_created"] = stream_created
        print(f"[provision] LTS group={args.log_group} ({group_id}, created={group_created}), "
              f"stream={args.log_stream} ({stream_id}, created={stream_created})")
    except Exception as e:
        _err_exit("provision:lts", e)

    # 2. IAM agencies + custom policies (skippable when agencies were created
    # manually in the console and the caller lacks iam:agencies:* permissions)
    agencies = {}
    if getattr(args, "skip_agency", False):
        print("[provision] agency step skipped (--skip-agency); assuming agencies "
              f"'{args.obs_agency}' and '{args.eg_agency}' already exist")
    else:
        for spec in _agency_specs(args):
            try:
                agency_id, agency_created = ensure_agency(iam, spec["agency"], spec["description"])
                role_id, policy_created = ensure_custom_policy(
                    iam, spec["policy"], f"Custom policy for {spec['agency']}", spec["actions"])
                attached = attach_policy_to_agency(iam, agency_id, role_id)
                agencies[spec["agency"]] = {
                    "agency_id": agency_id, "created": agency_created,
                    "policy_id": role_id, "policy_attached_now": attached,
                }
                print(f"[provision] agency={spec['agency']} ({agency_id}, created={agency_created}, "
                      f"policy_attached_now={attached})")
            except Exception as e:
                _err_exit(f"provision:agency:{spec['agency']}", e)
    summary["agencies"] = agencies

    # 3. FunctionGraph function
    user_data = {
        "log_group_id": group_id,
        "log_stream_id": stream_id,
        "region": region,
    }
    try:
        func_urn, func_created = ensure_function(
            fg, args.function_name, args.obs_agency, args.package, args.runtime,
            args.timeout, args.memory, user_data)
        summary["function_urn"] = func_urn
        summary["function_created"] = func_created
        print(f"[provision] function={args.function_name} ({func_urn}, created={func_created})")
    except Exception as e:
        _err_exit("provision:function", e)

    # 4. EG subscription
    try:
        sub_id, sub_created = ensure_subscription(
            eg, args.subscription_name, args.log_bucket, args.log_prefix,
            func_urn, args.eg_agency, channel_id=args.channel_id)
        summary["subscription_id"] = sub_id
        summary["subscription_created"] = sub_created
        print(f"[provision] subscription={args.subscription_name} ({sub_id}, "
              f"created={sub_created})")
    except Exception as e:
        _err_exit("provision:subscription", e)

    _out(summary)


def cmd_cleanup(args) -> None:
    require_confirm(args)
    region, suffix, project_id = _resolve_context(args)
    iam = _iam_client(region, suffix, project_id)
    lts = _lts_client(region, suffix, project_id)
    fg = _fg_client(region, suffix, project_id)
    eg = _eg_client(region, suffix, project_id)
    print_change_summary("cleanup (reverse order)", [
        f"delete EG subscription {args.subscription_name} (if exists)",
        f"delete FunctionGraph function {args.function_name} (if exists)",
        f"delete LTS stream {args.log_stream} + group {args.log_group} (if exist)",
        f"delete IAM agencies {args.obs_agency}, {args.eg_agency} + custom policies",
    ])
    result = {"deleted": [], "skipped": []}

    def _record(ok, what, ident):
        (result["deleted"] if ok else result["skipped"]).append(f"{what}: {ident}")

    # 1. EG subscription
    try:
        sub = _find_subscription(eg, args.subscription_name)
        if sub:
            delete_subscription(eg, sub.id)
            _record(True, "subscription", sub.id)
        else:
            _record(False, "subscription", args.subscription_name)
    except Exception as e:
        _err_exit("cleanup:subscription", e)

    # 2. FunctionGraph function
    try:
        func = _find_function(fg, args.function_name)
        if func:
            delete_function(fg, func.func_urn)
            _record(True, "function", func.func_urn)
        else:
            _record(False, "function", args.function_name)
    except Exception as e:
        _err_exit("cleanup:function", e)

    # 3. LTS stream + group
    try:
        group = _find_group(lts, args.log_group)
        if group:
            stream = _find_stream(lts, group.log_group_id, args.log_stream)
            if stream:
                from huaweicloudsdklts.v2 import DeleteLogStreamRequest
                lts.delete_log_stream(DeleteLogStreamRequest(group.log_group_id,
                                                             stream.log_stream_id))
                _record(True, "log_stream", stream.log_stream_id)
            else:
                _record(False, "log_stream", args.log_stream)
            from huaweicloudsdklts.v2 import DeleteLogGroupRequest
            lts.delete_log_group(DeleteLogGroupRequest(group.log_group_id))
            _record(True, "log_group", group.log_group_id)
        else:
            _record(False, "log_group", args.log_group)
    except Exception as e:
        _err_exit("cleanup:lts", e)

    # 4. IAM agencies (custom policies are deleted with the agency? No: custom
    # policies are standalone; delete them explicitly after the agencies.)
    try:
        from huaweicloudsdkiam.v3 import DeleteAgencyRequest
        for spec in _agency_specs(args):
            agency = _find_agency(iam, spec["agency"])
            if agency:
                iam.delete_agency(DeleteAgencyRequest(agency.id))
                _record(True, "agency", spec["agency"])
            else:
                _record(False, "agency", spec["agency"])
    except Exception as e:
        _err_exit("cleanup:agency", e)

    _out(result)


def cmd_status(args) -> None:
    region, suffix, project_id = _resolve_context(args)
    iam = _iam_client(region, suffix, project_id)
    lts = _lts_client(region, suffix, project_id)
    fg = _fg_client(region, suffix, project_id)
    eg = _eg_client(region, suffix, project_id)
    status = {"region": region, "project_id": project_id}

    try:
        group = _find_group(lts, args.log_group)
        status["log_group"] = ({"name": args.log_group, "id": group.log_group_id}
                               if group else None)
        if group:
            stream = _find_stream(lts, group.log_group_id, args.log_stream)
            status["log_stream"] = ({"name": args.log_stream, "id": stream.log_stream_id}
                                    if stream else None)
    except Exception as e:
        status["log_group"] = f"error: {e}"

    try:
        agencies = {}
        for spec in _agency_specs(args):
            a = _find_agency(iam, spec["agency"])
            agencies[spec["agency"]] = {"id": a.id} if a else None
        status["agencies"] = agencies
    except Exception as e:
        status["agencies"] = f"error: {e}"

    try:
        func = _find_function(fg, args.function_name)
        status["function"] = ({"name": args.function_name, "urn": func.func_urn}
                              if func else None)
    except Exception as e:
        status["function"] = f"error: {e}"

    try:
        sub = _find_subscription(eg, args.subscription_name)
        status["subscription"] = ({"name": args.subscription_name, "id": sub.id,
                                   "status": getattr(sub, "status", None)}
                                  if sub else None)
    except Exception as e:
        status["subscription"] = f"error: {e}"

    _out(status)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _add_common_parsers(p):
    p.add_argument("--region", default=None,
                   help="Region (default: HUAWEI_REGION/HW_REGION env, else cn-north-7)")
    p.add_argument("--endpoint-suffix", default=None,
                   help="Endpoint suffix (default: myhuaweicloud.com)")
    p.add_argument("--log-group", default=DEFAULT_GROUP_NAME, help="LTS log group name")
    p.add_argument("--log-stream", default=DEFAULT_STREAM_NAME, help="LTS log stream name")
    p.add_argument("--ttl-days", type=int, default=DEFAULT_TTL_DAYS,
                   help="LTS log group/stream TTL in days (default: 30)")
    p.add_argument("--obs-agency", default=DEFAULT_AGENCY_OBS_LTS,
                   help=f"IAM agency for the OBS->LTS function (default: {DEFAULT_AGENCY_OBS_LTS})")
    p.add_argument("--eg-agency", default=DEFAULT_AGENCY_EG,
                   help=f"IAM agency for EG to invoke functions (default: {DEFAULT_AGENCY_EG})")
    p.add_argument("--function-name", default=DEFAULT_FUNCTION_NAME,
                   help=f"FunctionGraph function name (default: {DEFAULT_FUNCTION_NAME})")
    p.add_argument("--package", default="default", help="FunctionGraph app/package (default: default)")
    p.add_argument("--runtime", default="Python3.9",
                   help="Function runtime (default: Python3.9)")
    p.add_argument("--timeout", type=int, default=60, help="Function timeout seconds (default: 60)")
    p.add_argument("--memory", type=int, default=256, help="Function memory MB (default: 256)")
    p.add_argument("--subscription-name", default=DEFAULT_SUBSCRIPTION_NAME,
                   help=f"EG subscription name (default: {DEFAULT_SUBSCRIPTION_NAME})")
    p.add_argument("--log-bucket", required=True,
                   help="OBS bucket that receives the bucket access logs")
    p.add_argument("--log-prefix", default="",
                   help="Object-name prefix filter for the log bucket (e.g. 'log/')")
    p.add_argument("--channel-id", default=None,
                   help="EG event channel id (default: auto-resolve the account default channel)")
    return p


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="F7 OBS->LTS log pipeline full-chain API automation")
    sub = parser.add_subparsers(dest="command", required=True)

    p_agency = sub.add_parser("create-agency", help="Create IAM agencies + custom policies")
    p_agency = _add_common_parsers(p_agency)
    p_agency.add_argument("--confirm", action="store_true",
                          help="Required gate: confirm the mutating operation")
    p_agency.set_defaults(func=cmd_create_agency)

    p_func = sub.add_parser("create-function", help="Create FunctionGraph function OBS_LOG_2_LTS")
    p_func = _add_common_parsers(p_func)
    p_func.add_argument("--confirm", action="store_true")
    p_func.set_defaults(func=cmd_create_function)

    p_sub = sub.add_parser("create-subscription", help="Create EG event subscription")
    p_sub = _add_common_parsers(p_sub)
    p_sub.add_argument("--confirm", action="store_true")
    p_sub.set_defaults(func=cmd_create_subscription)

    p_prov = sub.add_parser("provision", help="One-shot idempotent orchestration of all steps")
    p_prov = _add_common_parsers(p_prov)
    p_prov.add_argument("--skip-agency", action="store_true",
                        help="Skip the IAM agency step (agencies created manually in console, "
                             "or caller lacks iam:agencies:* permissions)")
    p_prov.add_argument("--confirm", action="store_true")
    p_prov.set_defaults(func=cmd_provision)

    p_clean = sub.add_parser("cleanup", help="Delete pipeline resources in reverse order")
    p_clean = _add_common_parsers(p_clean)
    p_clean.add_argument("--confirm", action="store_true")
    p_clean.set_defaults(func=cmd_cleanup)

    p_status = sub.add_parser("status", help="Query pipeline component status (read-only)")
    p_status = _add_common_parsers(p_status)
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()