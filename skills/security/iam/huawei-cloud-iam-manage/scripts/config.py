"""Credential and client construction for the IAM v5 provisioning skill.

Credentials are held in memory only. ``Credentials`` never renders secret values in its repr/str so
that an accidental print or log line cannot leak the AK/SK/security token.
"""

import os
from dataclasses import dataclass
from urllib.parse import urlparse

DEFAULT_REGION = "cn-north-4"

ACCESS_KEY_VARS = ("HW_ACCESS_KEY", "HUAWEICLOUD_SDK_AK")
SECRET_KEY_VARS = ("HW_SECRET_KEY", "HUAWEICLOUD_SDK_SK")
SECURITY_TOKEN_VARS = ("HW_SECURITY_TOKEN", "HUAWEICLOUD_SDK_SECURITY_TOKEN")
REGION_VARS = ("HW_REGION_NAME", "HUAWEICLOUD_SDK_REGION")
INSECURE_TLS_VARS = ("HW_INSECURE_TLS", "HUAWEICLOUD_SDK_INSECURE_TLS")
VENV_DIR_VARS = ("HW_VENV_DIR", "HUAWEICLOUD_SDK_VENV_DIR")
CACHE_DIR_NAME = "huawei-cloud-iam-manage"
_TRUTHY = ("1", "true", "yes", "on")


def venv_root(environ=None):
    """Directory of the skill virtual environment, kept outside the skill tree.

    Defaults to ``$XDG_CACHE_HOME/huawei-cloud-iam-manage/venv`` (``~/.cache/...`` on POSIX,
    ``%LOCALAPPDATA%`` on Windows) so the skill directory keeps a clean file count. Override with
    ``HW_VENV_DIR`` / ``HUAWEICLOUD_SDK_VENV_DIR``.
    """
    environ = os.environ if environ is None else environ
    for name in VENV_DIR_VARS:
        override = environ.get(name, "")
        if override:
            return os.path.abspath(os.path.expanduser(override))
    if os.name == "nt":
        base = environ.get("LOCALAPPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Local"
        )
    else:
        base = environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, CACHE_DIR_NAME, "venv")


def venv_python(environ=None):
    """Interpreter path inside ``venv_root()`` (``bin/python3`` or ``Scripts/python.exe``)."""
    root = venv_root(environ)
    if os.name == "nt":
        return os.path.join(root, "Scripts", "python.exe")
    return os.path.join(root, "bin", "python3")


class CredentialError(RuntimeError):
    """Raised when required credentials are missing. Never contains credential values."""


@dataclass(frozen=True)
class Credentials:
    ak: str
    sk: str
    region: str = DEFAULT_REGION
    security_token: str = ""

    @property
    def is_temporary(self):
        return bool(self.security_token)

    def __repr__(self):
        return (
            "Credentials(ak=<redacted>, sk=<redacted>, region={!r}, "
            "security_token={})".format(
                self.region, "<set>" if self.security_token else "<unset>"
            )
        )

    __str__ = __repr__


def _first_env(environ, names, default=""):
    for name in names:
        value = environ.get(name, "")
        if value:
            return value
    return default


def load_credentials(environ=None):
    """Load credentials from environment variables without ever exposing their values.

    Accepts ``HW_*`` names first, then the ``HUAWEICLOUD_SDK_*`` aliases. Raises
    ``CredentialError`` listing the accepted variable names (not values) when AK/SK are absent.
    """
    environ = os.environ if environ is None else environ

    ak = _first_env(environ, ACCESS_KEY_VARS)
    sk = _first_env(environ, SECRET_KEY_VARS)
    region = _first_env(environ, REGION_VARS, DEFAULT_REGION)
    security_token = _first_env(environ, SECURITY_TOKEN_VARS)

    if not ak or not sk:
        raise CredentialError(
            "Missing credentials: set HW_ACCESS_KEY / HW_SECRET_KEY "
            "(or HUAWEICLOUD_SDK_AK / HUAWEICLOUD_SDK_SK); "
            "temporary AK/SK also require HW_SECURITY_TOKEN."
        )

    return Credentials(ak=ak, sk=sk, region=region, security_token=security_token)


def _get_proxy_url(environ=None):
    environ = os.environ if environ is None else environ
    proxy_url = environ.get("HTTPS_PROXY", "")
    if proxy_url:
        return proxy_url
    return environ.get("HTTP_PROXY", "")


def _insecure_tls_enabled(environ=None):
    """TLS verification is on by default; it is disabled only on an explicit opt-in variable."""
    environ = os.environ if environ is None else environ
    for name in INSECURE_TLS_VARS:
        value = environ.get(name, "")
        if value and value.strip().lower() in _TRUTHY:
            return True
    return False


def build_http_config(environ=None):
    """Build the SDK HTTP config with the same proxy conventions as huawei-cloud-iam-query."""
    from huaweicloudsdkcore.http.http_config import HttpConfig

    http_config = HttpConfig.get_default_config()
    http_config.ignore_ssl_verification = _insecure_tls_enabled(environ)
    if http_config.ignore_ssl_verification:
        import urllib3

        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    http_config.timeout = (30, 60)
    http_config.retry_times = 3

    proxy_url = _get_proxy_url(environ)
    if proxy_url:
        parsed = urlparse(proxy_url)
        http_config.proxy_protocol = parsed.scheme or "http"
        http_config.proxy_host = parsed.hostname or ""
        http_config.proxy_port = parsed.port or 8080
        http_config.proxy_user = parsed.username or ""
        http_config.proxy_password = parsed.password or ""

    return http_config


def build_global_credentials(credentials):
    """Wrap AK/SK in GlobalCredentials and attach the security token for temporary credentials."""
    from huaweicloudsdkcore.auth.credentials import GlobalCredentials

    global_credentials = GlobalCredentials(credentials.ak, credentials.sk)
    if credentials.security_token:
        global_credentials = global_credentials.with_security_token(credentials.security_token)
    return global_credentials


def build_client(credentials, http_config=None):
    """Build a signed IAM v5 client (GlobalCredentials + optional security token)."""
    from huaweicloudsdkiam.v5 import IamClient
    from huaweicloudsdkiam.v5.region.iam_region import IamRegion

    global_credentials = build_global_credentials(credentials)

    builder = IamClient.new_builder()
    if http_config is not None:
        builder = builder.with_http_config(http_config)
    return (
        builder.with_credentials(global_credentials)
        .with_region(IamRegion.value_of(credentials.region))
        .build()
    )
