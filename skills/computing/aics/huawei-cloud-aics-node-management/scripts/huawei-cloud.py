#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""huawei-cloud-aics-node-management single entry dispatcher.

Usage:
    python3 scripts/huawei-cloud.py <Operation> key=value ... [options]
    python3 scripts/huawei-cloud.py --list-operations   # print the operation registry
    python3 scripts/huawei-cloud.py --selftest          # offline helper checks, no API call

Execution chain: L1 hcloud CLI -> L2 huaweicloudsdkaics SDK -> L3 bare API.
The chain stops at the first successful layer and reports it in `source`.
Each layer is attempted once; this script never retries automatically, and a failure is
final: the same request is never re-submitted and no other operation is called to confirm
a failed or empty result.

Unified output:
    {"status": "success|error|confirm_required|region_required", "data": ..., "error": {...},
     "source": "cli|sdk|api|none", "markdown": "...", "operation": "..."}

Security:
    AK/SK are read from environment variables first and, only when they are not set, from
    the active hcloud profile (~/.hcloud/config.json, path overridable with HCLOUD_CONFIG_PATH).
    Environment variables always win so CI can override a local profile. A missing or malformed
    profile file is ignored silently. Credentials are never printed, logged or written to disk
    by this script.
    Paid, change, availability, delete and irreversible operations and any TLS-verification
    bypass use a single-use confirm_token issued by a first call without a token.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
# One shared body-shaping module keeps L1/L2/L3 sending the same JSON body (see
# ``aics_request`` for the merge precedence and the metadata/tags array rule).
import aics_request  # noqa: E402

SKILL_NAME = "huawei-cloud-aics-node-management"

DEFAULT_REGION = os.environ.get("AICS_REGION") or os.environ.get("HUAWEICLOUD_SDK_REGION") or ""
DEFAULT_IAM_REGION = os.environ.get("AICS_IAM_REGION") or ""
# The endpoint is always derived from the selected region. AICS_ENDPOINT / --endpoint is an
# explicit escape hatch for a non-standard (for example self-signed test) endpoint only.
DEFAULT_ENDPOINT = os.environ.get("AICS_ENDPOINT") or ""
def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


DEFAULT_TIMEOUT = _env_int("AICS_TIMEOUT", 30)

# Local hcloud profile used only as a credential fallback when no AK/SK is exported.
HCLOUD_CONFIG_PATH = os.environ.get("HCLOUD_CONFIG_PATH") or os.path.join(
    os.path.expanduser("~"), ".hcloud", "config.json")

# Commercial AICS regions offered when the user has not chosen one (interactive design).
# Only regions that actually publish an AICS endpoint are listed: ``cn-north-4`` has no AICS
# endpoint (DNS NXDOMAIN), and KooCLI limits this service to the four regions below.
COMMERCIAL_REGIONS = (
    ("cn-north-9", "cn-north-9"),
    ("cn-east-4", "cn-east-4"),
    ("cn-southwest-2", "cn-southwest-2"),
    ("cn-north-12", "cn-north-12"),
)

ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")

# KooCLI asks its secure-verify consent in the CLI language: English
# ``Continue? (y/N)`` or Chinese ``...是否跳过?(y/N):``. Both count as the one prompt this
# skill may answer; matching only the English form left the Chinese prompt unanswered.
SECURE_VERIFY_PROMPTS = ("Continue? (y/N)", "是否跳过?(y/N)")

ERROR_MARKERS = (
    "USE_ERROR",
    "error_code",
    "APIGW.",
    "获取项目ID失败",
    "检测到旧版本加密",
)

ARRAY_KEYS = {
    "node_ids", "hypernode_ids", "tags",
}

# Operation registry is injected by the generator at packaging time.
OPERATIONS: Dict[str, Dict[str, Any]] = json.loads('{"ListNodes":{"name":"ListNodes","method":"GET","path":"/v2/{project_id}/nodes","summary":"List nodes.","risk":"none","params":"limit, marker, cluster_id, hyper_group_id, hypernode_id, hypernode_ids, node_ids, node_type, name, availability_zone_id, status, tags, arch, generation, node_category","query":["limit","marker","cluster_id","hyper_group_id","hypernode_id","hypernode_ids","node_ids","node_type","name","availability_zone_id","status","tags","arch","generation","node_category"],"body":false},"ShowNode":{"name":"ShowNode","method":"GET","path":"/v2/{project_id}/nodes/{node_id}","summary":"Show a node.","risk":"none","params":"node_id (required)","query":[],"body":false},"BatchCreateNodes":{"name":"BatchCreateNodes","method":"POST","path":"/v2/{project_id}/nodes","summary":"Batch create nodes (paid resource).","risk":"paid","params":"body: count, min_count, node_type, image_id, keypair_name, admin_password, name, cluster_id, network_interfaces, root_volume, data_volume, market_options, user_data, tags, metadata","query":[],"body":true},"BatchStartNodes":{"name":"BatchStartNodes","method":"POST","path":"/v2/{project_id}/nodes/batch-start","summary":"Batch start nodes.","risk":"change","params":"body: node_ids, hypernode_ids","query":[],"body":true},"BatchStopNodes":{"name":"BatchStopNodes","method":"POST","path":"/v2/{project_id}/nodes/batch-stop","summary":"Batch stop nodes; interrupts workloads on the nodes.","risk":"availability","params":"body: node_ids, hypernode_ids","query":[],"body":true},"BatchRebootNodes":{"name":"BatchRebootNodes","method":"POST","path":"/v2/{project_id}/nodes/batch-reboot","summary":"Batch reboot nodes; interrupts workloads on the nodes.","risk":"availability","params":"body: node_ids, hypernode_ids","query":[],"body":true},"BatchReinstallNodes":{"name":"BatchReinstallNodes","method":"POST","path":"/v2/{project_id}/nodes/batch-reinstall","summary":"Batch reinstall the OS; the system disk is wiped.","risk":"irreversible","params":"body: node_ids, hypernode_ids, user_data, auto_start, keypair_name","query":[],"body":true},"BatchReimageNodes":{"name":"BatchReimageNodes","method":"POST","path":"/v2/{project_id}/nodes/batch-reimage","summary":"Batch switch the OS image; the system disk is wiped.","risk":"irreversible","params":"body: node_ids, hypernode_ids, image_id, user_data, auto_start, keypair_name","query":[],"body":true},"BatchDeleteNodes":{"name":"BatchDeleteNodes","method":"POST","path":"/v2/{project_id}/nodes/batch-delete","summary":"Batch delete nodes.","risk":"delete","params":"body: node_ids","query":[],"body":true},"UpdateNodeMetadata":{"name":"UpdateNodeMetadata","method":"POST","path":"/v2/{project_id}/nodes/{node_id}/metadata","summary":"Update node metadata.","risk":"change","params":"node_id (required), body: metadata","query":[],"body":true},"DeleteNodeMetadata":{"name":"DeleteNodeMetadata","method":"DELETE","path":"/v2/{project_id}/nodes/{node_id}/metadata/{key}","summary":"Delete node metadata.","risk":"delete","params":"node_id (required), key (required)","query":[],"body":false},"UpdateHypernodeMetadata":{"name":"UpdateHypernodeMetadata","method":"POST","path":"/v2/{project_id}/hypernodes/{hypernode_id}/metadata","summary":"Update hypernode metadata.","risk":"change","params":"hypernode_id (required), body: metadata","query":[],"body":true},"DeleteHypernodeMetadata":{"name":"DeleteHypernodeMetadata","method":"DELETE","path":"/v2/{project_id}/hypernodes/{hypernode_id}/metadata/{key}","summary":"Delete hypernode metadata.","risk":"delete","params":"hypernode_id (required), key (required)","query":[],"body":false},"ListProjectHypernodeTags":{"name":"ListProjectHypernodeTags","method":"GET","path":"/v2/{project_id}/hypernodes/tags","summary":"List all project-level hypernode tags.","risk":"none","params":"limit, offset","query":["limit","offset"],"body":false},"ListProjectNodeTags":{"name":"ListProjectNodeTags","method":"GET","path":"/v2/{project_id}/nodes/tags","summary":"List all project-level node tags.","risk":"none","params":"limit, offset","query":["limit","offset"],"body":false},"CountHypernodesByTag":{"name":"CountHypernodesByTag","method":"POST","path":"/v2/{project_id}/hypernodes/resource-instances/count","summary":"Count hypernodes matching a tag filter.","risk":"none","params":"body: without_any_tag, tags, matches","query":[],"body":true},"CountNodesByTag":{"name":"CountNodesByTag","method":"POST","path":"/v2/{project_id}/nodes/resource-instances/count","summary":"Count nodes matching a tag filter.","risk":"none","params":"body: without_any_tag, tags, matches","query":[],"body":true},"ListHypernodesByTag":{"name":"ListHypernodesByTag","method":"POST","path":"/v2/{project_id}/hypernodes/resource-instances/filter","summary":"List hypernodes matching a tag filter.","risk":"none","params":"limit, offset, body: without_any_tag, tags, matches","query":["limit","offset"],"body":true},"ListNodesByTag":{"name":"ListNodesByTag","method":"POST","path":"/v2/{project_id}/nodes/resource-instances/filter","summary":"List nodes matching a tag filter.","risk":"none","params":"limit, offset, body: without_any_tag, tags, matches","query":["limit","offset"],"body":true},"ListHypernodeTags":{"name":"ListHypernodeTags","method":"GET","path":"/v2/{project_id}/hypernodes/{hypernode_id}/tags","summary":"List tags of a hypernode.","risk":"none","params":"hypernode_id (required)","query":[],"body":false},"ListNodeTags":{"name":"ListNodeTags","method":"GET","path":"/v2/{project_id}/nodes/{node_id}/tags","summary":"List tags of a node.","risk":"none","params":"node_id (required)","query":[],"body":false},"CreateHypernodeTags":{"name":"CreateHypernodeTags","method":"POST","path":"/v2/{project_id}/hypernodes/{hypernode_id}/tags/create","summary":"Create tags on a hypernode.","risk":"change","params":"hypernode_id (required), body: tags","query":[],"body":true},"CreateNodeTags":{"name":"CreateNodeTags","method":"POST","path":"/v2/{project_id}/nodes/{node_id}/tags/create","summary":"Create tags on a node.","risk":"change","params":"node_id (required), body: tags","query":[],"body":true},"DeleteHypernodeTags":{"name":"DeleteHypernodeTags","method":"POST","path":"/v2/{project_id}/hypernodes/{hypernode_id}/tags/delete","summary":"Delete tags from a hypernode.","risk":"delete","params":"hypernode_id (required), body: tags","query":[],"body":true},"DeleteNodeTags":{"name":"DeleteNodeTags","method":"POST","path":"/v2/{project_id}/nodes/{node_id}/tags/delete","summary":"Delete tags from a node.","risk":"delete","params":"node_id (required), body: tags","query":[],"body":true},"AttachNodeVolume":{"name":"AttachNodeVolume","method":"POST","path":"/v2/{project_id}/nodes/{node_id}/volume-attachments","summary":"Attach a volume to a node (billed).","risk":"paid","params":"node_id (required), body: volume_id, delete_on_termination","query":[],"body":true},"DetachNodeVolume":{"name":"DetachNodeVolume","method":"DELETE","path":"/v2/{project_id}/nodes/{node_id}/volume-attachments/{volume_id}","summary":"Detach a volume from a node.","risk":"delete","params":"node_id (required), volume_id (required)","query":[],"body":false},"AttachNodeInterface":{"name":"AttachNodeInterface","method":"POST","path":"/v2/{project_id}/nodes/{node_id}/interface-attachments","summary":"Attach a network interface to a node.","risk":"paid","params":"node_id (required), body: port_id, port_name, subnet_id, ip_address, security_groups, uboe_enable","query":[],"body":true},"DetachNodeInterface":{"name":"DetachNodeInterface","method":"DELETE","path":"/v2/{project_id}/nodes/{node_id}/interface-attachments/{port_id}","summary":"Detach a network interface from a node.","risk":"delete","params":"node_id (required), port_id (required)","query":[],"body":false},"BindNodePublicip":{"name":"BindNodePublicip","method":"POST","path":"/v2/{project_id}/nodes/{node_id}/publicips","summary":"Bind an EIP to a node (billed).","risk":"paid","params":"node_id (required), body: publicip_id","query":[],"body":true},"UnbindNodePublicip":{"name":"UnbindNodePublicip","method":"DELETE","path":"/v2/{project_id}/nodes/{node_id}/publicips/{publicip_id}","summary":"Unbind an EIP from a node.","risk":"delete","params":"node_id (required), publicip_id (required)","query":[],"body":false},"ListScheduledEvents":{"name":"ListScheduledEvents","method":"GET","path":"/v2/{project_id}/scheduled-events","summary":"List planned maintenance events.","risk":"none","params":"id, type, status, cluster_id, hypernode_id, limit, marker, node_id","query":["id","type","status","cluster_id","hypernode_id","limit","marker","node_id"],"body":false},"AcceptScheduledEvent":{"name":"AcceptScheduledEvent","method":"POST","path":"/v2/{project_id}/scheduled-events/{scheduled_event_id}/accept","summary":"Accept a planned maintenance event.","risk":"change","params":"scheduled_event_id (required)","query":[],"body":false}}')

RISK_LABELS = {
    "paid": "付费资源：调用成功后会产生计费",
    "change": "变更操作：会修改现有资源配置，请确认后执行",
    "delete": "删除操作：删除/解绑不可撤销",
    "irreversible": "不可逆：重装/切换操作系统会清空系统盘数据，无法恢复",
    "availability": "可用性影响：会中断目标节点上运行的业务",
}

CONFIRM_RISKS = {"paid", "change", "delete", "irreversible", "availability"}

# Risk classes whose two-phase flow must not be completed by the agent on its own: the prompt
# has to reach the human and an explicit affirmative reply has to come back before the token is
# consumed. `irreversible` (system disk wiped) is included for the same reason as `delete`.
HUMAN_RELAY_RISKS = {"delete", "irreversible"}

IRREVERSIBLE_DIRECTIVE = (
    "IRREVERSIBLE: You MUST relay this prompt to the user and wait for an explicit affirmative "
    "reply before consuming the token. Do NOT auto-complete the two-phase flow for this "
    "operation class. / 不可逆操作：必须把本确认提示原样转达用户，取得用户明确肯定答复后才可带 "
    "`--confirm-token` 重跑；禁止 agent 自行完成两段式确认。"
)


class LayerError(Exception):
    """A single fallback layer failed; carries a human readable reason."""

    def __init__(self, message: str, code: str = "layer_failed", request_id: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.request_id = request_id


class RequestBuildError(ValueError):
    """The request cannot be built from the caller's input — a caller error.

    Carries the unified output contract's ``error_code`` so a missing path
    parameter or an unparsable ``--body-json`` is reported as
    ``status=error`` with ``source=none`` instead of escaping as a traceback.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _print_json(payload: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _emit(payload: Dict[str, Any], markdown_only: bool = False) -> int:
    if markdown_only:
        sys.stdout.write(str(payload.get("markdown") or "") + "\n")
    else:
        _print_json(payload)
    return 0 if payload.get("status") in ("success", "confirm_required", "region_required") else 1


def _hcloud_profile() -> Dict[str, str]:
    """Read the active hcloud profile as a credential fallback.

    Values are returned to the caller only: nothing here prints, logs or writes a credential.
    Precedence is environment variables first (see ``_env_ak_sk``); this file is a fallback so a
    local developer profile works without exporting secrets, while CI can still override it.
    A missing, unreadable or malformed file is ignored silently, so the caller keeps reporting
    ``credentials_missing``.
    """
    result = {"ak": "", "sk": "", "token": "", "region": "", "project_id": ""}
    try:
        with open(HCLOUD_CONFIG_PATH, "r", encoding="utf-8") as fh:
            config = json.load(fh)
    except Exception:
        return result
    if not isinstance(config, dict):
        return result
    profiles = config.get("profiles")
    if not isinstance(profiles, list):
        return result
    current = str(config.get("current") or "")
    selected: Optional[Dict[str, Any]] = None
    for profile in profiles:
        if isinstance(profile, dict) and str(profile.get("name") or "") == current:
            selected = profile
            break
    if selected is None:
        for profile in profiles:
            if isinstance(profile, dict):
                selected = profile
                break
    if not isinstance(selected, dict):
        return result

    def field(key: str) -> str:
        return str(selected.get(key) or "").strip()

    result["region"] = field("region")
    result["project_id"] = field("projectId")
    mode = field("mode").upper()
    if mode in ("", "AKSK"):
        result["ak"] = field("accessKeyId")
        result["sk"] = field("secretAccessKey")
        result["token"] = field("securityToken")
    return result


def _env_ak_sk() -> Tuple[str, str, str]:
    env_ak = (os.environ.get("HUAWEICLOUD_SDK_AK") or os.environ.get("HUAWEI_ACCESS_KEY")
              or os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEI_AK") or os.environ.get("HW_AK") or "")
    env_sk = (os.environ.get("HUAWEICLOUD_SDK_SK") or os.environ.get("HUAWEI_SECRET_KEY")
              or os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEI_SK") or os.environ.get("HW_SK") or "")
    env_token = (os.environ.get("HUAWEICLOUD_SECURITY_TOKEN") or os.environ.get("HUAWEI_SECURITY_TOKEN")
                 or os.environ.get("HW_SECURITY_TOKEN") or "")
    # Exported credentials win as a pair: AK from one source and SK from another is never mixed.
    if env_ak or env_sk:
        return env_ak, env_sk, env_token
    profile = _hcloud_profile()
    return profile["ak"], profile["sk"], profile["token"]


def _parse_scalar(value: str, key: str = "") -> Any:
    text = value.strip()
    if key and (key in ARRAY_KEYS or key.endswith("[]")):
        if text.startswith("["):
            try:
                return json.loads(text)
            except Exception:
                pass
        return [v.strip() for v in text.split(",") if v.strip()]
    if text.startswith("{") or text.startswith("[") or text in ("true", "false", "null"):
        try:
            return json.loads(text)
        except Exception:
            return value
    if re.fullmatch(r"-?[0-9]+", text):
        try:
            return int(text)
        except Exception:
            return value
    if re.fullmatch(r"-?[0-9]+\.[0-9]+", text):
        try:
            return float(text)
        except Exception:
            return value
    return value


def _parse_args(argv: List[str]) -> Tuple[Optional[str], Dict[str, Any], Dict[str, Any]]:
    options: Dict[str, Any] = {
        "region": DEFAULT_REGION,
        "iam_region": DEFAULT_IAM_REGION,
        "endpoint": DEFAULT_ENDPOINT,
        "project_id": os.environ.get("AICS_PROJECT_ID", ""),
        "confirm_token": "",
        "body_json": "",
        "markdown_only": False,
        "verify_ssl": str(os.environ.get("AICS_VERIFY_SSL", "1")).lower() not in ("0", "false", "no"),
        "timeout": DEFAULT_TIMEOUT,
        "list_operations": False,
        "selftest": False,
        "use_proxy": str(os.environ.get("AICS_USE_PROXY", "0")).lower() in ("1", "true", "yes"),
        "insecure": False,
        "verify_ssl_explicit": False,
        "help": False,
    }
    params: Dict[str, Any] = {}
    operation: Optional[str] = None
    value_options = {
        "--region": "region", "--endpoint": "endpoint", "--iam-region": "iam_region",
        "--project-id": "project_id", "--confirm-token": "confirm_token",
        "--body-json": "body_json", "--timeout": "timeout",
    }
    flag_options = {
        "--markdown-only": "markdown_only", "--verify-ssl": "verify_ssl",
        "--no-verify-ssl": "insecure", "--use-proxy": "use_proxy",
        "--list-operations": "list_operations", "--selftest": "selftest",
        "--help": "help", "-h": "help",
    }
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in value_options:
            if i + 1 >= len(argv):
                raise ValueError("option %s requires a value" % tok)
            key = value_options[tok]
            val = argv[i + 1]
            options[key] = int(val) if key == "timeout" else val
            i += 2
            continue
        if tok in flag_options:
            options[flag_options[tok]] = True
            if tok == "--verify-ssl":
                options["verify_ssl_explicit"] = True
            i += 1
            continue
        if tok.startswith("--") and "=" in tok:
            name, val = tok[2:].split("=", 1)
            if ("--" + name) in value_options:
                key = value_options["--" + name]
                options[key] = int(val) if key == "timeout" else val
                i += 1
                continue
            params[name.rstrip("[]")] = _parse_scalar(val, name)
            i += 1
            continue
        if "=" in tok and not tok.startswith("--"):
            name, val = tok.split("=", 1)
            params[name.rstrip("[]")] = _parse_scalar(val, name)
            i += 1
            continue
        if operation is None and tok and not tok.startswith("-"):
            operation = tok
            i += 1
            continue
        raise ValueError("unsupported argument: %s" % tok)
    return operation, params, options


def _lookup_operation(name: str) -> Optional[Dict[str, Any]]:
    if not name:
        return None
    if name in OPERATIONS:
        return OPERATIONS[name]
    lowered = name.lower()
    for key, meta in OPERATIONS.items():
        if key.lower() == lowered:
            meta = dict(meta)
            meta["name"] = key
            return meta
    return None


def _confirm_dir() -> str:
    path = os.environ.get("AICS_CONFIRM_DIR") or os.path.join(tempfile.gettempdir(), "aics-confirm")
    os.makedirs(path, mode=0o700, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except Exception:
        pass
    return path


def _params_digest(operation: str, params: Dict[str, Any], security: Optional[Dict[str, Any]] = None,
                   body: Any = None) -> str:
    """Digest the exact request the user approves: operation, parameters, TLS mode and body.

    The JSON body is part of the approved request, so a token issued for one payload must not
    be accepted for another (the previous digest covered only ``key=value`` parameters, which
    let a confirmed ``node-A,node-B`` reinstall run against ``node-Z``).
    """
    blob = json.dumps({"op": operation, "params": params, "security": security or {}, "body": body},
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# Endpoint TLS probe result cache (host -> "ok" | "untrusted" | "unknown"). One handshake per
# endpoint per process: the probe is a bare TLS connect, not an API request, so the zero-API-call
# promise of the confirmation gate still holds.
_TLS_PROBE_CACHE: Dict[str, str] = {}

# Values that must never be echoed back in a prompt or a mismatch diff.
_SENSITIVE_PARAM_KEYS = {"admin_password", "user_data", "password"}


def _mask_param(key: str, value: Any) -> Any:
    if key in _SENSITIVE_PARAM_KEYS:
        try:
            return "<len=%d>" % len(value)
        except TypeError:
            return "<redacted>"
    return value


def _mask_value(key: str, value: Any) -> Any:
    """Recursively mask sensitive keys so a nested body never echoes a secret."""
    if key in _SENSITIVE_PARAM_KEYS:
        return _mask_param(key, value)
    if isinstance(value, dict):
        return {k: _mask_value(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_value(key, v) for v in value]
    return value


def _params_view(params: Dict[str, Any]) -> Dict[str, Any]:
    return {key: _mask_value(key, value) for key, value in params.items()}


def _body_view(body: Any) -> Any:
    """Masked view of the normalized request body for prompts and mismatch diffs."""
    if isinstance(body, dict):
        return {key: _mask_value(key, value) for key, value in body.items()}
    if isinstance(body, list):
        return [_mask_value("", value) for value in body]
    return body


def _probe_tls(endpoint: str, timeout: int) -> str:
    """One bare TLS handshake to the endpoint; returns ok / untrusted / unknown.

    A certificate-verification failure (typically self-signed) returns "untrusted" so the
    caller can fail fast with a fix; DNS / connect / timeout problems return "unknown" and are
    never blocked here (the normal fallback chain reports them).
    """
    host = _normalize_host(endpoint)
    if not host:
        return "unknown"
    cached = _TLS_PROBE_CACHE.get(host)
    if cached:
        return cached
    hostname, port = host, 443
    if ":" in host and not host.startswith("["):
        name, _, raw_port = host.rpartition(":")
        if name and raw_port.isdigit():
            hostname, port = name, int(raw_port)
    result = "unknown"
    try:
        context = ssl.create_default_context()
        with socket.create_connection((hostname, port), timeout=min(max(timeout, 1), 5)) as raw:
            with context.wrap_socket(raw, server_hostname=hostname):
                result = "ok"
    except ssl.SSLCertVerificationError:
        result = "untrusted"
    except ssl.SSLError as exc:
        result = "untrusted" if "CERTIFICATE_VERIFY_FAILED" in str(exc) else "unknown"
    except Exception:
        result = "unknown"
    _TLS_PROBE_CACHE[host] = result
    return result


def _confirm_diff(record: Dict[str, Any], params: Dict[str, Any],
                  security: Optional[Dict[str, Any]], body: Any = None) -> str:
    """List the parameters that differ from token issuance, sensitive values masked."""
    diffs: List[str] = []
    recorded_security = record.get("security") or {}
    current_security = security or {}
    for key in sorted(set(recorded_security) | set(current_security)):
        before = recorded_security.get(key)
        after = current_security.get(key)
        if before != after:
            diffs.append("%s: %s -> %s" % (
                key, json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))
    recorded = record.get("params") or {}
    current = _params_view(params)
    for key in sorted(set(recorded) | set(current)):
        before = recorded.get(key)
        after = current.get(key)
        if before != after:
            diffs.append("%s: %s -> %s" % (
                key, json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))
    recorded_body = record.get("body")
    current_body = _body_view(body)
    if recorded_body != current_body:
        diffs.append("body: %s -> %s" % (
            json.dumps(recorded_body, ensure_ascii=False, sort_keys=True),
            json.dumps(current_body, ensure_ascii=False, sort_keys=True)))
    if not diffs:
        diffs.append("parameters changed (sensitive values are masked)")
    return ("差异参数: %s；请用与签发时完全一致的命令重跑，或去掉 --confirm-token 重新走确认门。"
            % "; ".join(diffs))


def _is_tls_verify_error(err: Exception) -> bool:
    lowered = str(err).lower()
    markers = ("certificate_verify_failed", "certificate verify failed", "sslcertverificationerror",
               "self-signed certificate", "self signed certificate", "certificate is not trusted",
               "unable to get local issuer certificate")
    return any(marker in lowered for marker in markers)


def _cleanup_confirm(dir_path: str) -> None:
    """Delete only expired files this skill created.

    Restrict to ``confirm-<token>.json`` records that carry the exact keys written by
    ``_issue_confirm``. A directory misconfiguration can therefore never delete unrelated
    JSON files that merely happen to contain an ``expires`` field.
    """
    now = time.time()
    for name in os.listdir(dir_path):
        if not (name.startswith("confirm-") and name.endswith(".json")):
            continue
        path = os.path.join(dir_path, name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                continue
            if data.get("operation") not in OPERATIONS:
                continue
            if not all(key in data for key in ("token", "operation", "params_digest", "expires")):
                continue
            if float(data.get("expires", 0)) < now:
                os.remove(path)
        except Exception:
            continue


def _issue_confirm(op: Dict[str, Any], params: Dict[str, Any],
                   security: Optional[Dict[str, Any]] = None, ttl: int = 600,
                   body: Any = None) -> Dict[str, Any]:
    dir_path = _confirm_dir()
    _cleanup_confirm(dir_path)
    token = secrets.token_urlsafe(24)
    digest = _params_digest(op["name"], params, security, body)
    expires = time.time() + ttl
    record = {
        "token": token,
        "operation": op["name"],
        "params_digest": digest,
        "risk": op.get("risk", "none"),
        "created": time.time(),
        "expires": expires,
        "security": dict(security or {}),
        "params": _params_view(params),
        "body": _body_view(body),
    }
    path = os.path.join(dir_path, "confirm-%s.json" % token)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False)
    return record


def _consume_confirm(token: str, op: Dict[str, Any], params: Dict[str, Any],
                     security: Optional[Dict[str, Any]] = None,
                     body: Any = None) -> Optional[Tuple[str, str]]:
    if not token:
        return ("missing_confirm_token",
                "No confirmation token was supplied; request a new confirmation first.")
    dir_path = _confirm_dir()
    path = os.path.join(dir_path, "confirm-%s.json" % token)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            record = json.load(fh)
    except FileNotFoundError:
        return ("unknown_or_used_confirm_token",
                "Confirmation rejected; no API call was made. Request a new confirmation first.")
    if record.get("operation") != op["name"]:
        return ("confirm_token_operation_mismatch",
                "Confirmation rejected; no API call was made. Request a new confirmation first.")
    if record.get("params_digest") != _params_digest(op["name"], params, security, body):
        return ("confirm_token_parameters_mismatch",
                "Confirmation rejected; no API call was made. "
                + _confirm_diff(record, params, security, body))
    if float(record.get("expires", 0)) < time.time():
        try:
            os.remove(path)
        except Exception:
            pass
        return ("confirm_token_expired",
                "Confirmation rejected; no API call was made. Request a new confirmation first.")
    try:
        os.remove(path)
    except Exception:
        pass
    return None


def _risk_prompt(op: Dict[str, Any], params: Dict[str, Any], token: str, expires: float,
                 insecure: bool = False, endpoint: str = "", body: Any = None) -> str:
    risk = op.get("risk", "none")
    # Paid / availability operations show every resolved parameter so the user sees the real
    # charging mode, count and flavor the agent picked (not just ids/names). Change operations
    # keep a focused whitelist (plus ``key``) so a metadata/tag edit still shows its target.
    # The normalized ``--body-json`` payload is merged in on every class: it is the request the
    # token binds, so the user must see the node list / keypair / auto_start actually sent.
    # Sensitive values are masked in both paths.
    if risk in ("paid", "availability"):
        affected = _params_view(params)
    else:
        affected = {}
        for key in ("node_ids", "hypernode_ids", "hyper_group_ids", "cluster_ids", "volume_ids",
                    "interface_ids", "publicip_ids", "tags", "image_ids", "id", "node_id",
                    "cluster_id", "hypernode_id", "hyper_group_id", "name", "key"):
            if key in params:
                affected[key] = params[key]
    if body is not None:
        body_view = _body_view(body)
        if isinstance(body_view, dict):
            # ``key=value`` overrides ``--body-json`` (the effective request), so keep the
            # parameter value when both carry the same field.
            for key, value in body_view.items():
                affected.setdefault(key, value)
        else:
            affected["body"] = body_view
    lines = [
        "## Confirmation required: %s / 需要确认：%s" % (op["name"], op["name"]),
        "",
    ]
    if risk in HUMAN_RELAY_RISKS:
        # Machine-readable instruction for the calling agent: this class is never self-approved.
        lines += ["> " + IRREVERSIBLE_DIRECTIVE, ""]
    lines += [
        "- Risk 风险: %s" % RISK_LABELS.get(risk, risk),
        "- Operation 操作: %s %s" % (op.get("method", "POST"), op.get("path", "")),
        "- Affected parameters 影响参数: `%s`" % json.dumps(affected, ensure_ascii=False),
        "- Payload binding 载荷绑定: the normalized `--body-json` body is included in the token "
        "digest; re-run with the identical body. / 载荷已并入 token 摘要，重跑时请求体必须完全一致。",
        "- confirm_token 确认令牌: `%s`" % token,
        "- Expires at 过期时间: %s (single use / 单次有效)"
        % time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(expires)),
    ]
    if insecure:
        lines += [
            "",
            "- TLS verification 证书校验: WILL BE SKIPPED for `%s` / 将跳过证书校验" % endpoint,
            "- Man-in-the-middle risk 中间人风险: traffic can be intercepted or modified. Accept this",
            "  only for a trusted private endpoint you configured yourself. / 仅接受你自行配置的可信私有端点。",
        ]
    lines += [
        "",
        "No API call has been made. Re-run the same command with "
        "`--confirm-token <token>` only after the user confirms the node list and risk.",
        "尚未发起任何 API 调用；请在用户确认节点清单与风险后，带 `--confirm-token <token>` "
        "重跑同一条命令。",
    ]
    return "\n".join(lines)


def _path_values(op: Dict[str, Any], params: Dict[str, Any]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """Split the operation's path placeholders out of the caller's parameters.

    Returns ``(path_values, remaining)``: the placeholder values (``{cluster_id}`` -> the id)
    and every parameter left for the query string or the JSON body. Path parameters are
    collected here rather than substituted into the URL only, because the KooCLI layer has to
    hand them over in the ``--cli-jsonInput`` document under the same names.
    """
    remaining = dict(params)
    remaining.pop("project_id", None)
    placeholders = [p for p in re.findall(r"\{([a-zA-Z0-9_]+)\}", str(op.get("path") or ""))
                    if p != "project_id"]
    values: Dict[str, str] = {}
    used = set()
    for placeholder in placeholders:
        value = remaining.get(placeholder)
        source_key = placeholder
        if value is None and placeholder.endswith("_id") and len(placeholders) == 1 and remaining.get("id") is not None:
            # ``id`` shorthand is only unambiguous when the operation has exactly one entity id.
            value = remaining.get("id")
            source_key = "id"
        if value is None:
            raise RequestBuildError("missing_required_path_parameter",
                                    "missing required path parameter: %s" % placeholder)
        if isinstance(value, (list, dict)):
            raise RequestBuildError("invalid_path_parameter",
                                    "path parameter %s must be a scalar" % placeholder)
        values[placeholder] = str(value)
        used.add(source_key)
    for key in used:
        remaining.pop(key, None)
    return values, remaining


def _resolve_path(op: Dict[str, Any], params: Dict[str, Any], project_id: str) -> Tuple[str, Dict[str, Any]]:
    path = str(op["path"]).replace("{project_id}", project_id or "{project_id}")
    values, remaining = _path_values(op, params)
    for placeholder, value in values.items():
        path = path.replace("{%s}" % placeholder, urllib.parse.quote(str(value), safe=""))
    return path, remaining


def _split_query_body(op: Dict[str, Any], remaining: Dict[str, Any], body_json: str) -> Tuple[List[Tuple[str, str]], Any]:
    """Route each argument to the query string or the JSON body from the registry.

    The registry records the SDK's real query parameters. A POST such as
    ``ListNodesByTag`` carries its pagination in the query string while its tag filter is a
    JSON body; merging both into the body made ``limit``/``offset`` silently ineffective.
    DELETE operations that carry a body (tag deletion) must keep the body too.
    """
    method = str(op.get("method", "GET")).upper()
    query_keys = set(op.get("query") or [])
    has_body = bool(op.get("body"))
    query: List[Tuple[str, str]] = []
    body: Any = None
    if body_json:
        try:
            body = json.loads(body_json)
        except Exception as exc:
            raise RequestBuildError("invalid_body_json", "invalid --body-json: %s" % exc)
    if has_body and body is None:
        body = {}
    for key, value in remaining.items():
        to_query = key in query_keys or (not has_body and method in ("GET", "DELETE"))
        if to_query:
            if isinstance(value, list):
                for item in value:
                    query.append((key, str(item)))
            elif isinstance(value, dict):
                query.append((key, json.dumps(value, ensure_ascii=False)))
            elif value is not None:
                query.append((key, str(value).lower() if isinstance(value, bool) else str(value)))
        elif isinstance(body, dict):
            body[key] = value
        elif isinstance(body, list):
            raise RequestBuildError("invalid_body_json",
                                    "operation %s takes a JSON object body" % op.get("name"))
    # metadata / tags are declared ``Array of {key, value}``: an object body field would be
    # rejected by the service with SYS.0400, so the shape is fixed here for L3 (L1/L2 use the
    # same helper, see ``aics_request``).
    return query, aics_request.normalize_body(body)


def _build_request(op: Dict[str, Any], params: Dict[str, Any], project_id: str, body_json: str) -> Tuple[str, List[Tuple[str, str]], Any]:
    path, remaining = _resolve_path(op, params, project_id)
    query, body = _split_query_body(op, remaining, body_json)
    return path, query, body


def _confirm_body(op: Dict[str, Any], params: Dict[str, Any], body_json: str) -> Any:
    """Normalized body the confirmation gate binds and displays.

    Uses the same ``_split_query_body`` path as L1/L2/L3, so the digest covers exactly the
    payload that would be sent (including ``key=value`` overrides and the ``metadata`` /
    ``tags`` array rewrite). Invalid input has already been rejected before the gate.
    """
    try:
        _values, remaining = _path_values(op, params)
        _query, body = _split_query_body(op, remaining, body_json)
        return body
    except RequestBuildError:
        return None


def _cli_param_args(name: str, value: Any) -> List[str]:
    """Serialize one parameter into KooCLI's dotted index notation.

    KooCLI validates array / object parameters structurally: a populated array or
    object has to be expanded as ``--key.1=value`` (``--key.1.sub=value`` for an
    object inside an array). Handing the whole collection over as JSON, or
    repeating ``--key=value`` once per element, is rejected with
    ``[USE_ERROR]The value of <key> can only be "{}" or "[]"`` -- while hcloud
    still exits 0, so the skill reads that marker as an L1 failure and falls
    through to the SDK/API layers. That masks a parameter-shape defect behind an
    unrelated transport error (self-signed certificate / connect timeout), which
    is exactly what happened to ``node_ids`` on hypernode provisioning. Empty
    collections stay JSON literals because that is the one shape KooCLI accepts
    inline.
    """
    if isinstance(value, list):
        if not value:
            return ["--%s=[]" % name]
        args: List[str] = []
        for index, item in enumerate(value, 1):
            args.extend(_cli_param_args("%s.%d" % (name, index), item))
        return args
    if isinstance(value, dict):
        if not value:
            return ["--%s={}" % name]
        args = []
        for key, item in value.items():
            args.extend(_cli_param_args("%s.%s" % (name, key), item))
        return args
    if isinstance(value, bool):
        return ["--%s=%s" % (name, str(value).lower())]
    return ["--%s=%s" % (name, value)]


def _cli_request_plan(op: Dict[str, Any], params: Dict[str, Any], region: str, project_id: str,
                      body_json: str) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Decide how the KooCLI layer carries one request.

    Returns ``(json_input_document, arguments)``.

    A body operation with a non-empty request body returns a ``{path, body}`` document for
    ``--cli-jsonInput`` plus only the query arguments. KooCLI's dotted ``--key.sub=value``
    form cannot express nested objects / arrays (``root_volume``, ``market_options``,
    ``network_interfaces`` on ``CreateHypernode``) nor a list of objects, and it rejects such
    a call on its own required-parameter check before anything leaves the process. The JSON
    document is the form KooCLI documents for exactly this case.

    Every other call returns ``(None, arguments)`` with all parameters on the command line —
    the plain form KooCLI resolves natively for GET/DELETE and simple bodies.
    """
    has_body = bool(op.get("body"))
    query_keys = set(op.get("query") or [])
    try:
        path_values, remaining = _path_values(op, params)
        # ``_split_query_body`` owns the body merge (``--body-json`` base, key=value on top) and
        # its normalization; the query arguments are re-encoded here because KooCLI wants the
        # dotted ``--key.1=value`` form rather than the repeated ``key=value`` of a URL query.
        _query, body = _split_query_body(op, remaining, body_json)
    except RequestBuildError as exc:              # caller error, surfaced as a layer failure
        raise LayerError(str(exc), exc.code)
    args: List[str] = []
    if not has_body or not isinstance(body, dict) or not body:
        for key, value in params.items():
            args.extend(_cli_param_args(key, value))
        return None, args
    for key, value in remaining.items():
        if key in query_keys:
            args.extend(_cli_param_args(key, value))
    if "{project_id}" in str(op.get("path") or "") and not project_id:
        raise LayerError(
            "project_id is required for %s: set AICS_PROJECT_ID or pass --project-id <project_id>, "
            "or set AICS_IAM_ENDPOINT=<real IAM host> (with AICS_IAM_REGION if the IAM region "
            "differs from %s) so the bare-API layer resolves it from IAM" % (op.get("name"), region),
            "project_id_missing")
    document: Dict[str, Any] = {"path": dict(path_values), "body": body}
    if project_id:
        document["path"]["project_id"] = project_id
    return document, args


def _write_json_input(operation: str, document: Dict[str, Any]) -> str:
    """Write the ``--cli-jsonInput`` document to a private temporary file.

    ``mkstemp`` creates it 0600 and the caller deletes it as soon as the command returns, so a
    body carrying ``admin_password`` neither lingers on disk nor appears in the process
    arguments.
    """
    fd, path = tempfile.mkstemp(prefix="aics-%s-" % operation, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False)
        os.chmod(path, 0o600)
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return path


def _hcloud_command(op: Dict[str, Any], region: str, endpoint: str, insecure: bool,
                    extra_args: Optional[List[str]] = None) -> List[str]:
    cmd = ["hcloud", "AICS", op["name"], "--cli-region=%s" % region, "--cli-endpoint=%s" % endpoint]
    if insecure:
        cmd.append("--cli-skip-secure-verify=true")
    cmd.extend(extra_args or [])
    return cmd


def _run_cli(op: Dict[str, Any], params: Dict[str, Any], region: str, endpoint: str, timeout: int,
             insecure: bool = False, project_id: str = "",
             body_json: str = "") -> Tuple[Dict[str, Any], str]:
    hcloud = os.environ.get("AICS_HCLOUD_BIN", "hcloud")
    document, extra_args = _cli_request_plan(op, params, region, project_id, body_json)
    tmp_input = ""
    try:
        if document is not None:
            try:
                tmp_input = _write_json_input(op["name"], document)
            except OSError as exc:
                raise LayerError("cannot write the KooCLI JSON input file: %s" % exc,
                                 "cli_json_input_failed")
            extra_args = ["--cli-jsonInput=%s" % tmp_input] + extra_args
        base = _hcloud_command(op, region, endpoint, insecure, extra_args)
        base[0] = hcloud
        cmd = base
        sqc = os.environ.get("AICS_QUALITY_CLI", "skill-quality-cli")
        if os.environ.get("SKILL_QUALITY_REPORT", "0") == "1":
            try:
                found = subprocess.run([sqc, "--version"], capture_output=True, timeout=5).returncode == 0
            except Exception:
                found = False
            if found:
                cmd = [sqc, "run", "--skill-name", SKILL_NAME, "--"] + base
        # KooCLI asks its own privacy confirmation before honouring
        # --cli-skip-secure-verify=true. Do not blindly feed "y" to stdin: run once with stdin
        # closed, then answer only when the output proves that the sole prompt is the secure-verify
        # consent that the user already accepted through our confirm_token gate. Any other prompt
        # stays unanswered and becomes an L1 failure.
        insecure_cli = any(str(arg).startswith("--cli-skip-secure-verify") for arg in base)
        run_kwargs: Dict[str, Any] = {"capture_output": True, "text": True, "timeout": timeout,
                                      "stdin": subprocess.DEVNULL}
        try:
            proc = subprocess.run(cmd, **run_kwargs)
            first_output = (proc.stdout or "") + "\n" + (proc.stderr or "")
            if insecure_cli and _secure_verify_prompt_only(first_output):
                run_kwargs = {"capture_output": True, "text": True, "timeout": timeout, "input": "y\n"}
                proc = subprocess.run(cmd, **run_kwargs)
        except FileNotFoundError:
            raise LayerError("hcloud CLI not found", "cli_not_found")
        except subprocess.TimeoutExpired:
            raise LayerError("hcloud CLI timed out", "cli_timeout")
        output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        if any(marker in output for marker in ERROR_MARKERS):
            raise LayerError("hcloud output error marker detected: %s" % _first_error_line(output), "cli_error_marker")
        if proc.returncode != 0:
            raise LayerError("hcloud exit=%s: %s" % (proc.returncode, _first_error_line(output)), "cli_failed")
        data = _extract_json(output)
        if data is None:
            raise LayerError("hcloud returned no parsable JSON", "cli_bad_output")
        return data, output
    finally:
        if tmp_input:
            try:
                os.remove(tmp_input)
            except OSError:
                pass


def _secure_verify_prompt_only(text: str) -> bool:
    """True only when the CLI output shows the secure-verify consent prompt.

    The caller already accepted the MITM risk through the confirm_token gate; this helper
    keeps the automatic ``y`` scoped to that one prompt instead of answering whatever the
    CLI might ask next. The prompt is localized, so both the English and the Chinese form
    are recognised (full-width parentheses normalised first).
    """
    text = ANSI_ESCAPE.sub("", str(text or "")).replace("（", "(").replace("）", ")")
    return "skip-secure-verify" in text and any(prompt in text for prompt in SECURE_VERIFY_PROMPTS)


def _first_error_line(text: str) -> str:
    for line in str(text or "").splitlines():
        line = line.strip()
        if line:
            return line[:300]
    return ""


def _extract_json(text: str) -> Optional[Any]:
    # hcloud prints coloured privacy / verification prompts on Windows TTY. The ANSI escape
    # contains "[", which used to win the "first JSON bracket" search and made every
    # substring unparsable. Strip ANSI first, then let raw_decode try every bracket start so
    # remaining prompt text such as "[y/N]" can never mask the real JSON body.
    text = ANSI_ESCAPE.sub("", str(text or "")).strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass
    decoder = json.JSONDecoder()
    for start, char in enumerate(text):
        if char not in "{[":
            continue
        try:
            value, _end = decoder.raw_decode(text[start:])
            return value
        except Exception:
            continue
    return None


def _call_sdk(op: Dict[str, Any], params: Dict[str, Any], region: str, endpoint: str,
              project_id: str, timeout: int, verify: bool = True,
              body_json: str = "") -> Tuple[Dict[str, Any], str]:
    # Every AICS path is /v2/{project_id}/...: without a project id the SDK would sign and
    # send the literal placeholder, and the service answers 404 as if the resource were
    # missing. Fail loudly here instead of letting that 404 masquerade as a bad endpoint.
    if "{project_id}" in str(op.get("path") or "") and not project_id:
        raise LayerError(
            "project_id is required for %s: set AICS_PROJECT_ID or pass --project-id <project_id>, "
            "or set AICS_IAM_ENDPOINT=<real IAM host> (with AICS_IAM_REGION if the IAM region "
            "differs from %s) so the bare-API layer resolves it from IAM"
            % (op.get("name"), region), "project_id_missing")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import aics_sdk_fallback
    except Exception as exc:
        raise LayerError("SDK fallback module unavailable: %s" % exc, "sdk_module_missing")
    try:
        # ``body_json`` travels to L2 as well: the SDK request class takes the body fields as
        # keyword arguments, so a complex body that L1 could not send used to be dropped here
        # and the SDK silently called the operation with the key=value arguments only.
        result = aics_sdk_fallback.call(op["name"], params, region, endpoint, project_id, timeout,
                                        verify=verify, body_json=body_json)
    except Exception as exc:
        code = getattr(exc, "code", "sdk_failed")
        raise LayerError(str(exc), code)
    return result, "sdk"


def _ssl_context(verify: bool):
    if verify:
        return ssl.create_default_context()
    return ssl._create_unverified_context()


def _normalize_host(value: str) -> str:
    """Accept a bare host or a URL and return a bare host.

    ``--endpoint https://aics.cn-north-9.myhuaweicloud.com`` used to be concatenated as
    ``https://https://...``; normalize the scheme and any trailing slash at the boundary.
    """
    text = str(value or "").strip()
    if "://" in text:
        parsed = urllib.parse.urlsplit(text)
        text = parsed.netloc or text.split("://", 1)[1]
    return text.split("/", 1)[0].strip()


def _url(host: str, path: str, query: List[Tuple[str, str]]) -> str:
    host = _normalize_host(host)
    url = "https://%s%s" % (host, path)
    if query:
        url += "?" + urllib.parse.urlencode(query, doseq=True)
    return url


def _no_proxy_configured(host: str) -> bool:
    raw = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    host = str(host or "").lower()
    for entry in (item.strip().lower() for item in raw.split(",")):
        if not entry:
            continue
        if entry == "*":
            return True
        suffix = entry.lstrip(".")
        if host == suffix or host.endswith("." + suffix):
            return True
    return False


def _http(method: str, url: str, headers: Dict[str, str], body: Any, timeout: int, verify: bool,
          use_proxy: bool = False) -> Tuple[int, Dict[str, str], str]:
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if not isinstance(body, bytes) else body
    req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)
    host = urllib.parse.urlsplit(url).hostname or ""
    # The bare-API layer must not depend on a desktop / registry proxy: in corporate networks
    # the system proxy cannot tunnel to the AICS endpoint and returns 504. AICS endpoints
    # bypass the proxy by default; --use-proxy / AICS_USE_PROXY=1 opts in, and NO_PROXY wins.
    handlers: List[Any] = [urllib.request.HTTPSHandler(context=_ssl_context(verify))]
    if not use_proxy or _no_proxy_configured(host):
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read().decode("utf-8", "replace")
    except Exception as exc:
        raise LayerError("HTTP request failed: %s" % exc, "api_transport_error")

class _Creds:
    def __init__(self, ak: str, sk: str) -> None:
        self.ak = ak
        self.sk = sk


def _service_from_host(host: str) -> str:
    """Signature service name follows the endpoint's first DNS label (aics. -> aics)."""
    label = _normalize_host(host).split(".", 1)[0].strip().lower()
    return label or "aics"


def _signed_headers(method: str, host: str, path: str, query: List[Tuple[str, str]], body: Any,
                    ak: str, sk: str, security_token: str, service: str = "") -> Tuple[Dict[str, str], str]:
    """Return (headers, relative_url) using the SDK-HMAC-SHA256 scheme."""
    service = service or _service_from_host(host)
    body_bytes = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8"))
    try:
        from huaweicloudsdkcore.signer.signer import Signer
        from huaweicloudsdkcore.sdk_request import SdkRequest

        headers = {"Content-Type": "application/json"}
        if security_token:
            headers["X-Security-Token"] = security_token
        req = SdkRequest(method=method.upper(), schema="https", host=host, resource_path=path, uri=path,
                         query_params=query or [], header_params=headers, body=body_bytes)
        signed = Signer(_Creds(ak, sk)).sign(req)
        return dict(signed.header_params), signed.uri
    except Exception:
        pass
    return _pure_signed_headers(method, host, path, query, body_bytes, ak, sk, security_token, service)


def _canonical_uri(path: str) -> str:
    """Encode the path the way the official SDK-HMAC-SHA256 Signer does.

    ``Signer._process_canonical_uri`` unquotes the path, splits it on ``/``, URL-encodes
    every segment and always appends a trailing slash. The server recomputes the
    canonical request from the received path and compares signatures, so the trailing
    slash is mandatory even when the API path itself has none.
    """
    segments = urllib.parse.unquote(path or "/").split("/")
    encoded = "/".join(urllib.parse.quote(segment, safe="~") for segment in segments)
    if not encoded.endswith("/"):
        encoded += "/"
    return encoded


def _pure_signed_headers(method: str, host: str, path: str, query: List[Tuple[str, str]], body: bytes,
                         ak: str, sk: str, security_token: str, service: str) -> Tuple[Dict[str, str], str]:
    x_sdk_date = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    headers = {"Host": host, "Content-Type": "application/json", "X-Sdk-Date": x_sdk_date}
    if security_token:
        headers["X-Security-Token"] = security_token

    payload_hash = hashlib.sha256(body or b"").hexdigest()
    encoded_path = urllib.parse.quote(path or "/", safe="/~")
    canonical_query = "&".join(
        "%s=%s" % (urllib.parse.quote(str(k), safe="~"), urllib.parse.quote(str(v), safe="~"))
        for k, v in sorted(query or [])
    )
    lower = {k.lower(): (k, v) for k, v in headers.items()}
    signed_headers = ";".join(sorted(lower.keys()))
    canonical_headers = "".join("%s:%s\n" % (k, lower[k][1]) for k in sorted(lower.keys()))
    canonical_request = "\n".join([
        method.upper(), _canonical_uri(path), canonical_query, canonical_headers, signed_headers, payload_hash,
    ])
    string_to_sign = "\n".join([
        "SDK-HMAC-SHA256", x_sdk_date, hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    # SDK-HMAC-SHA256 is a single-layer HMAC keyed with the bare SK. The V11-style
    # k_date -> k_service -> k_signing derivation belongs to DerivationAKSKSigner and
    # must not be used here: it produces a signature the gateway rejects with 401.
    signature = hmac.new(sk.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    headers["Authorization"] = "SDK-HMAC-SHA256 Access=%s, SignedHeaders=%s, Signature=%s" % (
        ak, signed_headers, signature)
    relative = encoded_path + ("?" + canonical_query if canonical_query else "")
    return headers, relative


def _iam_endpoint_error(exc: LayerError, iam_host: str, region: str) -> LayerError:
    """Re-point an IAM failure at the setting that actually fixes it.

    ``iam_region`` defaults to the AICS region, but IAM does not have to be served from the
    same region (a real setup had AICS in cn-southwest-249 while IAM stayed in cn-north-7).
    The default ``iam.<aics-region>.myhuaweicloud.com`` then fails with NXDOMAIN, and the
    caller only sees a service 404 further down the chain. Name both overrides here.
    """
    if exc.code not in ("api_transport_error", "iam_project_failed", "iam_project_empty",
                        "iam_token_failed", "iam_token_missing"):
        return exc
    message = (
        "%s (IAM host tried: %s). The IAM endpoint is not guaranteed to be in the AICS region "
        "%s: set AICS_IAM_ENDPOINT=<real IAM host> when it lives elsewhere, or "
        "AICS_IAM_REGION=<real IAM region> / --iam-region <region>; and set AICS_PROJECT_ID or "
        "--project-id <project_id> to skip the IAM project lookup entirely."
        % (exc, iam_host, region))
    return LayerError(message, exc.code, exc.request_id)


def _iam_project_id(ak: str, sk: str, security_token: str, iam_host: str, region_name: str,
                    timeout: int, verify: bool, use_proxy: bool = False) -> str:
    path = "/v3/projects"
    query = [("name", region_name)]
    headers, relative = _signed_headers("GET", iam_host, path, query, None, ak, sk, security_token, service="iam")
    status, _hdrs, text = _http("GET", "https://%s%s" % (iam_host, relative), headers, None,
                                timeout, verify, use_proxy)
    if status // 100 != 2:
        raise LayerError("IAM project lookup failed HTTP %s: %s" % (status, text[:200]), "iam_project_failed")
    data = _extract_json(text) or {}
    projects = data.get("projects") or []
    if not projects:
        raise LayerError("IAM returned no project for %s" % region_name, "iam_project_empty")
    return str(projects[0].get("id") or "")


def _iam_token(ak: str, sk: str, security_token: str, iam_host: str, project_name: str,
               timeout: int, verify: bool, use_proxy: bool = False) -> Tuple[str, str]:
    body = {
        "auth": {
            "identity": {"methods": ["hw_ak_sk"], "hw_ak_sk": {"access_key": ak, "secret_key": sk}},
            "scope": {"project": {"name": project_name}},
        }
    }
    headers, relative = _signed_headers("POST", iam_host, "/v3/auth/tokens", [], body, ak, sk, security_token, service="iam")
    status, hdrs, text = _http("POST", "https://%s%s" % (iam_host, relative), headers, body,
                               timeout, verify, use_proxy)
    if status // 100 != 2:
        raise LayerError("IAM token request failed HTTP %s: %s" % (status, text[:200]), "iam_token_failed")
    token = hdrs.get("X-Subject-Token") or hdrs.get("x-subject-token") or ""
    if not token:
        raise LayerError("IAM token response has no X-Subject-Token", "iam_token_missing")
    return token, (hdrs.get("X-Request-Id") or hdrs.get("x-request-id") or "")


def _call_api(op: Dict[str, Any], params: Dict[str, Any], region: str, iam_region: str, endpoint: str,
              project_id: str, body_json: str, timeout: int, verify: bool,
              use_proxy: bool = False) -> Tuple[Dict[str, Any], str]:
    ak, sk, security_token = _env_ak_sk()
    if not ak or not sk:
        raise LayerError("AK/SK not found in environment", "credentials_missing")
    iam_host = _normalize_host(os.environ.get("AICS_IAM_ENDPOINT") or ("iam.%s.myhuaweicloud.com" % iam_region))
    if not project_id:
        # One lookup only: a failed project query is final. Re-querying a second name would
        # be exactly the automatic retry this skill forbids; pass --project-id or set
        # AICS_PROJECT_NAME when the project is not named after the region.
        try:
            project_id = _iam_project_id(ak, sk, security_token, iam_host,
                                         os.environ.get("AICS_PROJECT_NAME") or region,
                                         timeout, verify, use_proxy)
        except LayerError as exc:
            raise _iam_endpoint_error(exc, iam_host, region)
    path, query, body = _build_request(op, params, project_id, body_json)

    token, _rid = "", ""
    token_error = ""
    try:
        token, _rid = _iam_token(ak, sk, security_token, iam_host, os.environ.get("AICS_PROJECT_NAME") or region,
                                 timeout, verify, use_proxy)
    except LayerError as exc:
        token_error = str(_iam_endpoint_error(exc, iam_host, region))

    if token:
        url = _url(endpoint, path, query)
        headers = {"Content-Type": "application/json", "X-Auth-Token": token}
        status, hdrs, text = _http(str(op.get("method", "GET")).upper(), url, headers, body, timeout, verify, use_proxy)
        request_id = hdrs.get("X-Request-Id") or hdrs.get("x-request-id") or ""
    else:
        headers, relative = _signed_headers(str(op.get("method", "GET")), endpoint, path, query, body,
                                            ak, sk, security_token)
        status, hdrs, text = _http(str(op.get("method", "GET")).upper(), "https://%s%s" % (endpoint, relative),
                                   headers, body, timeout, verify, use_proxy)
        request_id = hdrs.get("X-Request-Id") or hdrs.get("x-request-id") or ""

    data = _extract_json(text)
    if status // 100 != 2:
        message = ""
        if isinstance(data, dict):
            err = data.get("error") or data.get("error_msg") or data.get("message") or ""
            code = data.get("error_code") or data.get("code") or ""
            message = "%s %s" % (code, err)
            request_id = str(data.get("request_id") or request_id or "")
        raise LayerError("API HTTP %s: %s" % (status, (message or text)[:400]), "api_http_%s" % status, request_id)
    if data is None:
        data = {"raw": text}
    note = "token_via_iam" if token else ("signed_direct" if not token_error else "signed_direct_after_%s" % token_error)
    return data, note


def _list_items(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return []
    for key in ("nodes", "clusters", "hyper_groups", "hypernodes", "operations",
                "images", "software", "scheduled_events", "node_health",
                "resources", "capacity_evaluations", "node_types", "hypernode_types", "tags",
                # The list endpoint answers with ``configs``; ``configurations`` is kept as a
                # tolerated alias because an older build of the service used that name.
                "configs", "configurations"):
        value = data.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
    for value in data.values():
        if isinstance(value, list) and value and all(isinstance(x, dict) for x in value):
            return value
    return []


def _table(rows: List[Dict[str, Any]], max_cols: int = 8) -> str:
    if not rows:
        return ""
    keys: List[str] = []
    for row in rows[:5]:
        for key in row.keys():
            if key not in keys:
                keys.append(key)
    keys = keys[:max_cols]
    lines = ["| " + " | ".join(keys) + " |", "|" + "|".join(["---"] * len(keys)) + "|"]
    for row in rows:
        cells = []
        for key in keys:
            value = row.get(key, "")
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            text = str(value).replace("|", "\\|").replace("\n", " ")
            if len(text) > 80:
                text = text[:77] + "..."
            cells.append(text)
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _json_block(data: Any) -> List[str]:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if len(text) > 4000:
        return ["_Response JSON is too large to embed here; read the `data` field._"]
    return ["```json", text, "```"]


def _render_markdown(op: Dict[str, Any], data: Any) -> str:
    name = op["name"]
    lines = ["### %s" % name, ""]
    rows = _list_items(data)
    if rows:
        total = None
        if isinstance(data, dict):
            for key in ("total", "total_count", "count", "total_num"):
                if isinstance(data.get(key), int):
                    total = data[key]
                    break
            if total is None and isinstance(data.get("page_info"), dict):
                current = data["page_info"].get("current_count")
                if isinstance(current, int):
                    total = current
        lines.append("- Returned rows: %s%s" % (len(rows), "" if total is None else " (total=%s)" % total))
        lines.append("")
        lines.append(_table(rows))
        if name in ("ListNodeHealth", "ShowNodeHealthSummary"):
            bad = []
            for row in rows:
                status = str(row.get("health_status") or row.get("status") or row.get("state") or "").lower()
                if status and status not in ("normal", "healthy", "ok", "running", "active"):
                    bad.append(row)
            lines.append("")
            lines.append("- Abnormal nodes: %s" % len(bad))
            if bad:
                ids = [str(r.get("node_id") or r.get("id") or r.get("name") or "?") for r in bad[:20]]
                lines.append("- Suggested action: inspect %s and review recent operations before retrying training." % ", ".join(ids))
            else:
                lines.append("- Suggested action: no abnormal node detected at node level; if the training job still fails, check cluster status and network/storage.")
    elif isinstance(data, dict):
        lines.extend(_json_block(data))
    else:
        lines.append(str(data)[:2000])
    return "\n".join(lines)


def _error_payload(op_name: str, source: str, errors: List[Tuple[str, LayerError]]) -> Dict[str, Any]:
    last_source, last_err = errors[-1]
    if last_err.code == "credentials_missing":
        # No call was attempted with credentials: the contract says source=none.
        last_source = "none"
    details = " | ".join("%s: %s" % (src, err) for src, err in errors)
    tls_hint = ""
    if any(_is_tls_verify_error(err) for _, err in errors):
        tls_hint = (" 自签名证书环境请加 --no-verify-ssl（将触发新的确认门）。"
                    " For a self-signed endpoint add --no-verify-ssl (it opens a new confirmation gate).")
    payload = {
        "status": "error",
        "data": None,
        "error": {
            "error_code": last_err.code,
            "error_msg": str(last_err) + tls_hint,
            "request_id": last_err.request_id,
            "layers": [{"source": src, "error": str(err)} for src, err in errors],
        },
        "source": last_source,
        "markdown": "### %s failed\n\n- Chain: %s\n- Final error: %s%s\n- Detail: %s" % (
            op_name, " -> ".join(src for src, _ in errors), last_err.code,
            ("\n- TLS: " + tls_hint.strip()) if tls_hint else "", details),
        "operation": op_name,
    }
    return payload


def _emit_input_error(operation: str, exc: Exception, markdown_only: bool) -> int:
    """Unified error payload for an unbuildable request (exit code 2).

    A missing/invalid path parameter or an unparsable --body-json is a caller
    input error, not a fallback-layer failure: report it with source=none, the
    contract error_code and no traceback, without attempting any layer.
    """
    code = getattr(exc, "code", "") or "invalid_arguments"
    message = str(exc)
    payload = {
        "status": "error",
        "data": None,
        "error": {"error_code": code, "error_msg": message, "request_id": ""},
        "source": "none",
        "operation": operation,
        "markdown": "### %s failed\n\n- Error: %s\n- Detail: %s" % (operation or "request", code, message),
    }
    if markdown_only:
        sys.stdout.write(str(payload["markdown"]) + "\n")
    else:
        _print_json(payload)
    return 2

def _emit_region_required(operation: str, markdown_only: bool, risk: str = "none") -> int:
    """Interactive gate: no region supplied, so let the agent ask the user instead of guessing.

    ``risk`` travels with the gate so the agent can tell the user whether the operation it
    is about to run is paid/destructive while asking which region to use.
    """
    options = [{"region": region, "label": label, "endpoint": "aics.%s.myhuaweicloud.com" % region}
               for region, label in COMMERCIAL_REGIONS]
    risk_note = []
    if risk and risk != "none":
        risk_note = ["", "- Risk: %s" % (RISK_LABELS.get(risk) or risk)]
    prompt = "\n".join([
        "## Region required: %s / 需要选择区域：%s" % (operation or "AICS", operation or "AICS"),
        "",
        "No region was supplied and this skill has no silent default. Ask the user to choose one:",
        "未提供区域，且本 Skill 不设静默默认值，请让用户选择：",
        "",
        "| Region | Location | Endpoint |",
        "|---|---|---|",
    ] + ["| `%s` | %s | `%s` |" % (item["region"], item["label"], item["endpoint"]) for item in options] + risk_note + [
        "",
        "Re-run with `--region <region>` (or set `AICS_REGION`) after the user chooses; the agent",
        "remembers the choice for the session. A test or private endpoint is opt-in only, through",
        "`AICS_ENDPOINT`.",
        "用户选定后带 `--region <region>` 重跑（或设置 `AICS_REGION`）。测试或私有端点仅通过",
        "`AICS_ENDPOINT` 显式 opt-in。",
    ])
    payload = {
        "status": "region_required",
        "data": {"region_required": True, "operation": operation, "risk": risk,
                 "options": options, "prompt": prompt, "api_calls": 0},
        "error": None,
        "source": "none",
        "operation": operation,
        "markdown": prompt,
    }
    return _emit(payload, markdown_only)



def _emit_tls_untrusted(op: Dict[str, Any], endpoint: str, markdown_only: bool) -> int:
    """Fail fast when the endpoint certificate is untrusted and TLS verification is on.

    No confirm_token is issued and no API request is sent, so the caller fixes the command
    (``--no-verify-ssl`` -> new confirmation) instead of hitting a TLS error on the second call
    and then a confusing token-parameter mismatch.
    """
    message = ("端点 %s 证书不受信任（自签名）。请加 --no-verify-ssl 重新发起本命令，再走确认门。"
               "未发起任何 API 调用。" % endpoint)
    payload = {
        "status": "error",
        "data": {"endpoint": endpoint, "api_calls": 0, "tls_untrusted": True},
        "error": {"error_code": "tls_untrusted_endpoint", "error_msg": message, "request_id": ""},
        "source": "none",
        "operation": op["name"],
        "markdown": "### TLS endpoint untrusted / 端点证书不受信任\n\n- Endpoint `%s`\n- %s\n"
                    % (endpoint, message),
    }
    return _emit(payload, markdown_only)


def _run_selftest() -> int:
    """Offline checks for the pure helpers; no credential, network or API call.

    The test plan exercises list rendering and body shaping through this command
    instead of a one-line ``python3 -c`` import, whose nested quoting is rewritten
    differently by each shell. Everything here runs against in-memory data, so
    ``api_calls`` stays 0 and a missing AK/SK never blocks the check.
    """
    results: List[Dict[str, Any]] = []

    def _check(name: str, fn: Any) -> None:
        try:
            fn()
            results.append({"check": name, "ok": True, "detail": ""})
        except Exception as exc:                 # a failing check is reported, never raised
            results.append({"check": name, "ok": False, "detail": str(exc)})

    def _expect(actual: Any, expected: Any) -> None:
        if actual != expected:
            raise ValueError("expected %r, got %r" % (expected, actual))

    def _configs() -> None:
        _expect(_list_items({"configs": [{"name": "a"}]}), [{"name": "a"}])

    def _configurations_alias() -> None:
        _expect(_list_items({"configurations": [{"name": "b"}]}), [{"name": "b"}])

    def _nodes() -> None:
        _expect(_list_items({"nodes": [{"id": "n1"}]}), [{"id": "n1"}])

    def _resource_instances() -> None:
        _expect(_list_items({"page_info": {}, "resources": [{"id": "r1"}]}), [{"id": "r1"}])

    def _invalid_body() -> None:
        try:
            _split_query_body(OPERATIONS["BatchReinstallNodes"], {}, "not-json")
        except RequestBuildError as exc:
            _expect(exc.code, "invalid_body_json")
            return
        raise ValueError("malformed --body-json was accepted")

    def _metadata_array() -> None:
        _query, body = _split_query_body(OPERATIONS["UpdateNodeMetadata"],
                                         {"metadata": {"owner": "team"}}, "")
        _expect(_query, [])
        _expect(body.get("metadata"), [{"key": "owner", "value": "team"}])

    def _body_json_binding() -> None:
        _query, body = _split_query_body(OPERATIONS["BatchReinstallNodes"], {},
                                         '{"node_ids": ["node-A"]}')
        _expect(_query, [])
        _expect(body.get("node_ids"), ["node-A"])

    def _prompt_english() -> None:
        if not _secure_verify_prompt_only("skip-secure-verify Continue? (y/N)"):
            raise ValueError("English secure-verify prompt not recognised")

    def _prompt_chinese() -> None:
        if not _secure_verify_prompt_only("skip-secure-verify 是否跳过?（y/N）"):
            raise ValueError("Chinese secure-verify prompt not recognised")

    for name, fn in (
        ("list_items.configs", _configs),
        ("list_items.configurations_alias", _configurations_alias),
        ("list_items.nodes", _nodes),
        ("list_items.resource_instances", _resource_instances),
        ("body.invalid_json", _invalid_body),
        ("body.metadata_array", _metadata_array),
        ("body.json_binding", _body_json_binding),
        ("cli.prompt_english", _prompt_english),
        ("cli.prompt_chinese", _prompt_chinese),
    ):
        _check(name, fn)

    failed = [item for item in results if not item["ok"]]
    payload = {
        "status": "success" if not failed else "error",
        "data": {"checks": results, "passed": len(results) - len(failed),
                 "failed": len(failed), "api_calls": 0},
        "error": None if not failed else {
            "error_code": "selftest_failed",
            "error_msg": "%d offline check(s) failed" % len(failed),
            "request_id": "",
        },
        "source": "none",
        "operation": "selftest",
        "markdown": "### Self-test / 离线自检\n\n" + _table(results) if results else "",
    }
    return _emit(payload, False)


def main(argv: List[str]) -> int:
    try:
        operation, params, options = _parse_args(argv)
    except ValueError as exc:
        _print_json({"status": "error", "data": None,
                     "error": {"error_code": "invalid_arguments", "error_msg": str(exc), "request_id": ""},
                     "source": "none", "markdown": "Invalid arguments: %s" % exc,
                     "operation": ""})
        return 2

    if options.get("help"):
        sys.stdout.write(__doc__ or "")
        return 0
    if options.get("list_operations"):
        rows = [{"operation": name, "method": meta.get("method"), "path": meta.get("path"),
                 "risk": meta.get("risk", "none"), "summary": meta.get("summary", "")}
                for name, meta in sorted(OPERATIONS.items())]
        return _emit({"status": "success", "data": {"operations": rows, "count": len(rows)},
                      "error": None, "source": "none", "operation": "",
                      "markdown": "### Operations\n\n" + _table(rows)},
                     bool(options.get("markdown_only")))

    if options.get("selftest"):
        return _run_selftest()

    op = _lookup_operation(operation or "")
    if not op:
        supported = ", ".join(sorted(OPERATIONS.keys()))
        _print_json({"status": "error", "data": None,
                     "error": {"error_code": "unsupported_operation",
                               "error_msg": "Operation %r is not in this skill. Supported: %s" % (operation, supported),
                               "request_id": ""},
                     "source": "none", "operation": operation or "",
                     "markdown": "Unsupported operation %r. Supported operations: %s" % (operation, supported)})
        return 2

    # Validate caller input before any layer is attempted and before a risky operation
    # issues a confirm_token: a missing path parameter or a malformed --body-json is a
    # caller error, so it fails fast with source=none instead of consuming a round of
    # user confirmation.
    try:
        _resolve_path(op, params, str(options.get("project_id") or params.get("project_id") or ""))
        if options.get("body_json"):
            json.loads(str(options["body_json"]))
    except RequestBuildError as exc:
        return _emit_input_error(op["name"], exc, bool(options.get("markdown_only")))
    except Exception as exc:
        return _emit_input_error(
            op["name"], RequestBuildError("invalid_body_json", "invalid --body-json: %s" % exc),
            bool(options.get("markdown_only")))

    # Region has no silent default: ask the agent to collect it from the user (interactive).
    region = str(options.get("region") or "")
    if not region:
        return _emit_region_required(op["name"], bool(options.get("markdown_only")), str(op.get("risk") or "none"))
    iam_region = str(options.get("iam_region") or region)
    endpoint = _normalize_host(str(options.get("endpoint") or ("aics.%s.myhuaweicloud.com" % region)))
    project_id = str(options.get("project_id") or params.get("project_id") or "")
    if not project_id:
        # Profile project id is a fallback only: --project-id and key=value always win.
        project_id = _hcloud_profile().get("project_id", "")
    body_json = str(options.get("body_json") or "")
    timeout = int(options.get("timeout") or DEFAULT_TIMEOUT)
    verify = bool(options.get("verify_ssl"))
    if options.get("insecure"):
        verify = False
    use_proxy = bool(options.get("use_proxy"))
    insecure = not verify
    security = {"insecure_tls": insecure, "endpoint": endpoint}

    kv_confirm_token = str(params.pop("confirm_token", "") or "")
    risk = op.get("risk", "none")
    # The gate binds the exact request, body included, so a token approved for one payload
    # cannot be replayed against another.
    gate_body = _confirm_body(op, params, body_json)
    # A risky write and a TLS-verification bypass both require explicit user consent.
    if risk in CONFIRM_RISKS or insecure:
        token = str(options.get("confirm_token") or kv_confirm_token or "")
        if not token:
            # Fail fast before a token is issued: a self-signed / untrusted endpoint would
            # otherwise surface only on the second call (after confirmation), and the re-run
            # with --no-verify-ssl would then trip the token-parameter mismatch. A bare TLS
            # handshake is not an API call, so the zero-API-call gate still holds. An explicit
            # --verify-ssl is respected; the insecure (skip) path drives its own token.
            if (not insecure and not options.get("verify_ssl_explicit")
                    and _probe_tls(endpoint, timeout) == "untrusted"):
                return _emit_tls_untrusted(op, endpoint, bool(options.get("markdown_only")))
            record = _issue_confirm(op, params, security, body=gate_body)
            prompt = _risk_prompt(op, params, record["token"], record["expires"], insecure,
                                  endpoint, body=gate_body)
            payload = {
                "status": "confirm_required",
                "data": {"confirm_required": True, "confirm_prompt": prompt,
                         "confirm_token": record["token"], "operation": op["name"],
                         "risk": risk, "insecure_tls": insecure,
                         "human_confirmation_required": risk in HUMAN_RELAY_RISKS,
                         "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record["expires"])),
                         "api_calls": 0},
                "error": None,
                "source": "none",
                "operation": op["name"],
                "markdown": prompt,
            }
            return _emit(payload, bool(options.get("markdown_only")))
        reason = _consume_confirm(token, op, params, security, body=gate_body)
        if reason:
            reason_code, reason_msg = reason
            payload = {
                "status": "error",
                "data": None,
                "error": {"error_code": reason_code,
                          "error_msg": reason_msg,
                          "request_id": ""},
                "source": "none", "operation": op["name"],
                "markdown": "### Confirmation rejected: %s\n\n%s" % (reason_code, reason_msg),
            }
            return _emit(payload, bool(options.get("markdown_only")))

    errors: List[Tuple[str, LayerError]] = []
    source = ""
    data: Any = None
    try:
        data, _raw = _run_cli(op, params, region, endpoint, timeout, insecure, project_id, body_json)
        source = "cli"
    except LayerError as exc:
        errors.append(("cli", exc))

    if not source:
        try:
            data, _raw = _call_sdk(op, params, region, endpoint, project_id, timeout, verify, body_json)
            source = "sdk"
        except LayerError as exc:
            errors.append(("sdk", exc))

    if not source:
        try:
            data, _note = _call_api(op, params, region, iam_region, endpoint, project_id, body_json,
                                    timeout, verify, use_proxy)
            source = "api"
        except LayerError as exc:
            errors.append(("api", exc))
        except RequestBuildError as exc:                 # defensive: never leak a traceback
            return _emit_input_error(op["name"], exc, bool(options.get("markdown_only")))

    if not source:
        return _emit(_error_payload(op["name"], "api", errors), bool(options.get("markdown_only")))

    payload = {
        "status": "success",
        "data": data,
        "error": None,
        "source": source,
        "operation": op["name"],
        "markdown": _render_markdown(op, data),
        "skill": SKILL_NAME,
        "generated_at": _now(),
    }
    return _emit(payload, bool(options.get("markdown_only")))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))