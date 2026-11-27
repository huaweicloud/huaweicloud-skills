#!/usr/bin/env python3
"""Prepare the environment for the IAM user provisioning path of huawei-cloud-iam-manage.

Steps: verify credential variables (values never printed) -> check Python version -> install
requirements -> verify SDK imports -> validate credentials with a read-only ListUsersV5 call.

A virtual environment is created under the user cache directory (``~/.cache/huawei-cloud-iam-manage/venv``
on POSIX, ``%LOCALAPPDATA%`` on Windows, override with ``HW_VENV_DIR``) and the script then runs again
with that interpreter's ``python3``, so PEP 668 managed system interpreters never need modification and
the skill directory keeps a clean file count. No hcloud/KooCLI is used or installed.
"""

import argparse
import importlib
import importlib.util
import os
import subprocess
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402

MIN_PYTHON = (3, 7)
REEXEC_MARKER = "HW_SKILL_VENV_REEXEC"
REQUIRED_ENV = config.ACCESS_KEY_VARS + config.SECRET_KEY_VARS
ENV_GROUPS = (
    ("access key", config.ACCESS_KEY_VARS),
    ("secret key", config.SECRET_KEY_VARS),
)
OPTIONAL_ENV = (config.REGION_VARS + config.SECURITY_TOKEN_VARS)
SDK_MODULES = ("huaweicloudsdkcore", "huaweicloudsdkiam")
PIP_MIRRORS = (
    "https://repo.huaweicloud.com/repository/pypi/simple",
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple",
)

UPGRADE = False


def info(msg):
    print("  {}".format(msg))


def ok(msg):
    print("  OK: {}".format(msg))


def fail(msg):
    print("  FAIL: {}".format(msg))


def get_project_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_venv_root():
    """The skill virtual environment directory (user cache, outside the skill tree)."""
    return config.venv_root()


def _venv_python(venv_root=None):
    """Interpreter path inside the venv root; the venv itself lives at ``venv_root``."""
    root = venv_root if venv_root else get_venv_root()
    if os.name == "nt":
        return os.path.join(root, "Scripts", "python.exe")
    return os.path.join(root, "bin", "python3")


def run_cmd(cmd, timeout=None):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return result.returncode, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "command timed out ({}s)".format(timeout)
    except FileNotFoundError:
        return -1, "", "command not found: {}".format(cmd[0])
    except Exception as exc:  # noqa: BLE001
        return -1, "", str(exc)


def _is_in_venv():
    """True when already running under a venv or when this process is the re-executed child."""
    if os.environ.get(REEXEC_MARKER) == "1":
        return True
    return sys.prefix != sys.base_prefix


def _reexec_in_venv(venv_python):
    """Run this script again with the venv interpreter, streaming the child's output."""
    info("re-executing with {}".format(venv_python))
    child_env = dict(os.environ)
    child_env[REEXEC_MARKER] = "1"
    try:
        completed = subprocess.run([venv_python, os.path.abspath(__file__)] + sys.argv[1:],
                                   env=child_env)
    except OSError as exc:
        fail("failed to re-execute with {}: {}".format(venv_python, exc))
        return 1
    return completed.returncode


def ensure_venv_and_reexec():
    """Create the cache venv (``config.venv_root()``) and re-run this script inside it.

    Returns ``None`` when the current interpreter is already a venv one (the caller continues
    in-process), otherwise the child process exit code. The interpreter is verified to exist after
    creation so a broken bootstrap fails loudly instead of crashing later.
    """
    if _is_in_venv():
        return None
    venv_root = get_venv_root()
    venv_python = _venv_python(venv_root)
    if not os.path.isfile(venv_python):
        info("creating virtual environment: {}".format(venv_root))
        rc, _, err = run_cmd([sys.executable, "-m", "venv", venv_root], timeout=120)
        if rc != 0:
            fail("failed to create virtual environment: {}".format(err))
            info("run manually: python3 -m venv \"{}\" && \"{}/bin/pip\" install -r requirements.txt"
                 .format(venv_root, venv_root))
            return None
        if not os.path.isfile(venv_python):
            fail("virtual environment created but interpreter missing: {}".format(venv_python))
            info("remove {} and re-run this script".format(venv_root))
            return None
        ok("virtual environment created")
    return _reexec_in_venv(venv_python)


def check_env_vars():
    print("\n[1/5] checking credential variables")
    missing = []
    for label, names in ENV_GROUPS:
        if not any(os.getenv(name) for name in names):
            missing.append("{} ({})".format(label, " or ".join(names)))
    for name in REQUIRED_ENV:
        print("  {}: {}".format(name, "set" if os.getenv(name) else "missing"))
    for name in OPTIONAL_ENV:
        print("  {}: {}".format(name, "set" if os.getenv(name) else "not set"))
    if missing:
        info("required variables missing: {}".format(", ".join(missing)))
        return False
    ok("credential variables present (values not printed)")
    return True


def check_python():
    print("\n[2/5] checking Python version")
    version = sys.version_info[:2]
    info("current Python: {}.{}".format(version[0], version[1]))
    if version >= MIN_PYTHON:
        ok("Python {}.{} >= {}.{}".format(version[0], version[1], *MIN_PYTHON))
        return True
    fail("Python {}.{} < {}.{}".format(version[0], version[1], *MIN_PYTHON))
    info("install Python 3.7+: winget/apt/yum/dnf/brew, then re-run")
    return False


def _module_installed(module):
    """Whether ``module`` is importable in the current interpreter (no import side effects)."""
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def _dependencies_installed():
    return all(_module_installed(module) for module in SDK_MODULES)


def _find_mirror():
    for url in PIP_MIRRORS:
        try:
            request = urllib.request.Request(url, method="HEAD")
            with urllib.request.urlopen(request, timeout=5) as response:
                if response.status == 200:
                    info("using mirror: {}".format(url))
                    return url
        except Exception:  # noqa: BLE001
            continue
    info("no mirror reachable, using official PyPI")
    return None


def install_dependencies():
    print("\n[3/5] installing Python dependencies")
    requirements = os.path.join(get_project_root(), "requirements.txt")
    if not os.path.exists(requirements):
        fail("requirements.txt not found: {}".format(requirements))
        return False

    if not UPGRADE and _dependencies_installed():
        info("core dependencies already installed (use --upgrade to force reinstall)")
        return True

    command = [sys.executable, "-m", "pip", "install", "-r", requirements]
    if UPGRADE:
        command.append("--upgrade")

    mirror = _find_mirror()
    if mirror:
        host = mirror.split("//")[1].split("/")[0]
        rc, _, err = run_cmd(command + ["-i", mirror, "--trusted-host", host,
                                        "--timeout", "30", "--retries", "2"], timeout=300)
        if rc == 0:
            ok("dependencies installed")
            return True
        info("mirror install failed, retrying official PyPI: {}".format(err[-200:]))

    rc, _, err = run_cmd(command + ["--timeout", "30", "--retries", "2"], timeout=300)
    if rc == 0:
        ok("dependencies installed (official PyPI)")
        return True
    fail("dependency install failed: {}".format(err[-300:]))
    return False


def check_sdk():
    print("\n[4/5] verifying SDK imports")
    all_ok = True
    for module in SDK_MODULES:
        try:
            importlib.import_module(module)
            print("  {}".format(module))
        except ImportError:
            print("  {} not importable".format(module))
            all_ok = False
    if all_ok:
        ok("SDK imports succeeded")
    else:
        info("run: pip install -r requirements.txt")
    return all_ok


def check_credentials():
    print("\n[5/5] validating credentials (read-only ListUsersV5)")
    try:
        import config
        from huaweicloudsdkiam.v5.model import ListUsersV5Request

        credentials = config.load_credentials()
        client = config.build_client(credentials, config.build_http_config())
        response = client.list_users_v5(ListUsersV5Request(limit=1))
        try:
            users = response.users
        except AttributeError:
            users = None
        count = len(users) if users else 0
        print("  credentials valid; ListUsersV5 returned {} record(s)".format(count))
        if credentials.is_temporary:
            info("temporary AK/SK in use (HW_SECURITY_TOKEN provided)")
        return True
    except Exception as exc:  # noqa: BLE001
        fail("IAM API call failed: {}".format(exc))
        info("check AK/SK validity/expiry, the security token (temporary credentials), and network")
        return False


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Environment preparation for IAM user provisioning")
    parser.add_argument("--upgrade", action="store_true", help="force reinstall dependencies")
    return parser.parse_args(argv)


def main(argv=None):
    global UPGRADE
    args = parse_args(argv)
    UPGRADE = args.upgrade

    print("=" * 51)
    print("  Huawei Cloud IAM user provisioning - environment check")
    print("=" * 51)

    reexec_code = ensure_venv_and_reexec()
    if reexec_code is not None:
        return reexec_code

    results = [check_env_vars(), check_python()]
    if all(results):
        results.append(install_dependencies())
        results.append(check_sdk() if all(results) else False)
        results.append(check_credentials() if all(results) else False)
    else:
        print("\n[3/5] installing Python dependencies\n  skipped")
        print("\n[4/5] verifying SDK imports\n  skipped")
        print("\n[5/5] validating credentials (read-only ListUsersV5)\n  skipped")

    print()
    print("=" * 51)
    if all(results):
        print("  environment ready - all checks passed (including a live API call)")
        print("=" * 51)
        return 0
    print("  environment NOT ready - fix the failures above and re-run")
    print("=" * 51)
    return 1


if __name__ == "__main__":
    sys.exit(main())