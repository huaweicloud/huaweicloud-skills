#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L2 fallback for the AICS skills: huaweicloudsdkaics SDK.

The module is intentionally defensive: the SDK package may not be installed, the
operation may be served by a different API version, or the generated client may
expose a different request shape. Any of these cases raises FallbackError so the
caller can continue to the L3 bare-API layer without retrying.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import sys
from typing import Any, Dict, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
# Shared with the entry script so L1/L2/L3 merge ``--body-json`` and shape ``metadata`` /
# ``tags`` identically instead of three near-copies drifting apart.
import aics_request  # noqa: E402


class FallbackError(Exception):
    def __init__(self, message: str, code: str = "sdk_failed") -> None:
        super().__init__(message)
        self.code = code


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


HCLOUD_CONFIG_PATH = os.environ.get("HCLOUD_CONFIG_PATH") or os.path.join(
    os.path.expanduser("~"), ".hcloud", "config.json")


def _hcloud_profile() -> Dict[str, str]:
    """Read the active hcloud profile as a credential fallback (same rule as the dispatcher).

    Environment variables win; a missing or malformed file yields empty values so the caller
    keeps raising ``sdk_credentials_missing``. Nothing read here is printed or logged.
    """
    result = {"ak": "", "sk": "", "token": ""}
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

    if field("mode").upper() not in ("", "AKSK"):
        return result
    result["ak"] = field("accessKeyId")
    result["sk"] = field("secretAccessKey")
    result["token"] = field("securityToken")
    return result


def _ak_sk() -> Tuple[str, str, str]:
    env_ak = (os.environ.get("HUAWEICLOUD_SDK_AK") or os.environ.get("HUAWEI_ACCESS_KEY")
              or os.environ.get("HW_ACCESS_KEY") or os.environ.get("HUAWEI_AK") or os.environ.get("HW_AK") or "")
    env_sk = (os.environ.get("HUAWEICLOUD_SDK_SK") or os.environ.get("HUAWEI_SECRET_KEY")
              or os.environ.get("HW_SECRET_KEY") or os.environ.get("HUAWEI_SK") or os.environ.get("HW_SK") or "")
    env_token = (os.environ.get("HUAWEICLOUD_SDK_SECURITY_TOKEN") or os.environ.get("HUAWEICLOUD_SECURITY_TOKEN")
                 or os.environ.get("HUAWEI_SECURITY_TOKEN") or os.environ.get("HW_SECURITY_TOKEN") or "")
    if env_ak or env_sk:
        ak, sk, token = env_ak, env_sk, env_token
    else:
        profile = _hcloud_profile()
        ak, sk, token = profile["ak"], profile["sk"], profile["token"]
    if not ak or not sk:
        raise FallbackError("AK/SK not found for SDK fallback", "sdk_credentials_missing")
    return ak, sk, token


def _module() -> Any:
    errors = []
    for name in ("huaweicloudsdkaics.v2", "huaweicloudsdkaics.v1", "huaweicloudsdkaics"):
        try:
            return importlib.import_module(name)
        except Exception as exc:  # package missing or generated import failure
            errors.append("%s: %s" % (name, exc))
    raise FallbackError("huaweicloudsdkaics is not importable (%s)" % "; ".join(errors[:2]), "sdk_not_installed")


def _pick_client_cls(module: Any) -> Any:
    """Return the synchronous AICS client class.

    ``dir()`` is alphabetical and yields ``AicsAsyncClient`` before ``AicsClient``; the
    async client only exposes ``*_async`` methods, so selecting it makes every L2 call
    fail with ``sdk_method_missing`` and silently degrade to L3. Prefer ``AicsClient``
    explicitly and never accept a class whose name contains ``Async``.
    """
    preferred = getattr(module, "AicsClient", None)
    if preferred is not None and hasattr(preferred, "new_builder"):
        return preferred
    for attr in dir(module):
        if attr == "Client" or not attr.endswith("Client") or "Async" in attr:
            continue
        candidate = getattr(module, attr)
        if hasattr(candidate, "new_builder"):
            return candidate
    return None


def _host(value: str) -> str:
    text = str(value or "").strip()
    if "://" in text:
        from urllib.parse import urlsplit
        text = urlsplit(text).netloc or text.split("://", 1)[1]
    return text.split("/", 1)[0].strip()


def _client(module: Any, region: str, endpoint: str, verify: bool = True,
            project_id: str = "", security_token: str = "", timeout: int = 30) -> Any:
    try:
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkcore.http.http_config import HttpConfig
    except Exception as exc:
        raise FallbackError("huaweicloudsdkcore not available: %s" % exc, "sdk_core_missing")
    ak, sk, env_token = _ak_sk()
    security_token = security_token or env_token
    client_cls = _pick_client_cls(module)
    if client_cls is None:
        raise FallbackError("no synchronous AICS client class found in SDK module", "sdk_client_missing")
    config = HttpConfig.get_default_config()
    try:
        # Honour the caller's TLS decision instead of always disabling verification:
        # L1/L3 both default to verify-on and require a confirm_token to opt out.
        config.ignore_ssl_verification = not verify
        # Apply the caller's --timeout; the SDK default (60,120) ignored it before.
        config.timeout = timeout
        config.retry_times = 0
    except Exception:
        pass
    credentials = BasicCredentials(ak, sk)
    if project_id:
        credentials = credentials.with_project_id(project_id)
    if security_token:
        credentials = credentials.with_security_token(security_token)
    builder = client_cls.new_builder().with_http_config(config).with_credentials(credentials)
    try:
        return builder.with_endpoint("https://%s" % _host(endpoint)).build()
    except Exception:
        try:
            return builder.with_region(region).build()
        except Exception as exc:
            raise FallbackError("failed to build AICS client: %s" % exc, "sdk_client_build_failed")


def _payload(obj: Any) -> Any:
    if obj is None:
        return {}
    for method in ("to_json_object", "to_dict"):
        fn = getattr(obj, method, None)
        if callable(fn):
            try:
                return fn()
            except Exception:
                continue
    if isinstance(obj, (dict, list)):
        return obj
    return json.loads(str(obj))


def call(operation: str, params: Dict[str, Any], region: str, endpoint: str,
         project_id: str = "", timeout: int = 30, verify: bool = True,
         body_json: str = "") -> Dict[str, Any]:
    # Every AICS request is scoped to a project; without one the SDK request would carry no
    # project and the service answers 404 instead of a usable error.
    if not project_id:
        raise FallbackError(
            "project_id is required for %s: set AICS_PROJECT_ID or pass --project-id <project_id>, "
            "or set AICS_IAM_ENDPOINT=<real IAM host> so the bare-API layer resolves it from IAM"
            % operation, "project_id_missing")
    module = _module()
    client = _client(module, region, endpoint, verify, project_id, timeout=timeout)
    request_cls = getattr(module, operation + "Request", None)
    if request_cls is None:
        raise FallbackError("SDK request class %sRequest not found" % operation, "sdk_request_missing")
    kwargs = {k: v for k, v in params.items() if k not in ("confirm_token", "project_id")}
    if body_json:
        # The request class takes the body fields as keyword arguments, so the JSON document is
        # merged in exactly like L1/L3 do it (``aics_request`` owns precedence and the
        # metadata/tags array shape). Dropping it here made a complex body silently degrade to
        # the key=value subset.
        try:
            body = aics_request.load_body(body_json)
        except ValueError as exc:
            raise FallbackError("invalid --body-json: %s" % exc, "invalid_body_json")
        kwargs = aics_request.merge_body(body, kwargs)
    try:
        request = request_cls(**kwargs)
    except TypeError:
        request = request_cls()
        for key, value in kwargs.items():
            if hasattr(request, key):
                setattr(request, key, value)
    method = getattr(client, _snake(operation), None)
    if not callable(method):
        raise FallbackError("SDK client method %s not found" % _snake(operation), "sdk_method_missing")
    try:
        response = method(request)
    except Exception as exc:
        raise FallbackError("SDK call failed: %s" % exc, "sdk_call_failed")
    return _payload(response)