#!/usr/bin/env python3
"""Provision Huawei Cloud IAM users and user-group membership via the IAM v5 OpenAPI.

Pure Python SDK calls (AK/SK, optional temporary security token). No hcloud/KooCLI path exists here.

Sub-commands: provision, create-user, create-group, add-user-to-group, list-users, list-groups.
Global switches (per sub-command): --dry-run, --confirm, --json.

Exit codes: 0 success, 1 API/runtime error, 2 validation or missing --confirm.
"""

import argparse
import importlib.util
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402

FORBIDDEN_DESCRIPTION_CHARS = set('@#%&<>\\$^*')
WRITE_COMMANDS = ("provision", "create-user", "create-group", "add-user-to-group")
MAX_USER_NAME = 64
MAX_GROUP_NAME = 128
MAX_DESCRIPTION = 255
DEFAULT_PAGE_LIMIT = 100
MAX_PAGE_LIMIT = 1000
SDK_MODULES = ("huaweicloudsdkcore", "huaweicloudsdkiam")
REEXEC_MARKER = "HW_SKILL_VENV_REEXEC"


class ValidationError(ValueError):
    """Local argument validation failure. Raised before any API call."""


class ApiError(RuntimeError):
    """An IAM API call failed. Carries status/code/request_id, never credential values."""

    def __init__(self, message, status=None, code=None, request_id=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.request_id = request_id


class ProvisionError(ApiError):
    """A multi-step provision failed after some steps succeeded."""

    def __init__(self, result, message, status=None, code=None, request_id=None):
        super().__init__(message, status=status, code=code, request_id=request_id)
        self.result = result


def validate_user_name(name):
    if not isinstance(name, str) or not name:
        raise ValidationError("user name is required")
    if len(name) > MAX_USER_NAME:
        raise ValidationError("user name must be at most {} characters".format(MAX_USER_NAME))
    if name[0].isdigit():
        raise ValidationError("user name must not start with a digit")
    return name


def validate_group_name(name):
    if not isinstance(name, str) or not name:
        raise ValidationError("group name is required")
    if len(name) > MAX_GROUP_NAME:
        raise ValidationError("group name must be at most {} characters".format(MAX_GROUP_NAME))
    return name


def validate_description(description):
    if description is None:
        return None
    if len(description) > MAX_DESCRIPTION:
        raise ValidationError("description must be at most {} characters".format(MAX_DESCRIPTION))
    invalid = sorted(set(description) & FORBIDDEN_DESCRIPTION_CHARS)
    if invalid:
        raise ValidationError(
            "description contains forbidden characters: {}".format(" ".join(invalid))
        )
    return description


def _exception_status(exc):
    try:
        status_code = exc.status_code
    except AttributeError:
        status_code = None
    if isinstance(status_code, int):
        return status_code
    try:
        status = exc.status
    except AttributeError:
        status = None
    return status if isinstance(status, int) else None


def _exception_code(exc):
    try:
        error_code = exc.error_code
    except AttributeError:
        error_code = None
    if isinstance(error_code, str) and error_code:
        return error_code
    try:
        code = exc.code
    except AttributeError:
        code = None
    return code if isinstance(code, str) and code else None


def _exception_request_id(exc):
    value = getattr(exc, "request_id", None)
    return value if isinstance(value, str) and value else None


def to_api_error(exc):
    if isinstance(exc, ApiError):
        return exc
    status = _exception_status(exc)
    code = _exception_code(exc)
    request_id = _exception_request_id(exc)
    message = getattr(exc, "error_msg", None) or str(exc)
    rendered = "IAM API error status={} code={} request_id={} message={}".format(
        status, code, request_id, message
    )
    return ApiError(rendered, status=status, code=code, request_id=request_id)


def _is_conflict(exc):
    return _exception_status(exc) == 409


def _user_to_dict(user):
    return {
        "user_id": getattr(user, "user_id", None),
        "user_name": getattr(user, "user_name", None),
        "enabled": getattr(user, "enabled", None),
    }


def _group_to_dict(group):
    return {
        "group_id": getattr(group, "group_id", None),
        "group_name": getattr(group, "group_name", None),
    }


def _users_of(response):
    try:
        return response.users
    except AttributeError:
        return None


def _groups_of(response):
    try:
        return response.groups
    except AttributeError:
        return None


class IamUserManager:
    """Thin, testable wrapper over the IAM v5 client."""

    def __init__(self, client, page_limit=DEFAULT_PAGE_LIMIT):
        self.client = client
        self.page_limit = page_limit

    def _paginate(self, request_factory, list_method, page_reader, extract_item):
        items = []
        marker = None
        while True:
            request = request_factory(self.page_limit, marker)
            try:
                response = list_method(request)
            except Exception as exc:  # noqa: BLE001 - classified into ApiError
                raise to_api_error(exc) from exc
            page_items = list(page_reader(response) or [])
            for item in page_items:
                items.append(extract_item(item))
            page_info = getattr(response, "page_info", None)
            marker = getattr(page_info, "next_marker", None) if page_info else None
            if not marker or not page_items:
                break
            if len(items) >= MAX_PAGE_LIMIT:
                break
        return items

    def list_users(self):
        from huaweicloudsdkiam.v5.model import ListUsersV5Request

        def request_factory(limit, marker):
            return ListUsersV5Request(limit=limit, marker=marker)

        return self._paginate(request_factory, self.client.list_users_v5, _users_of, _user_to_dict)

    def list_groups(self):
        from huaweicloudsdkiam.v5.model import ListGroupsV5Request

        def request_factory(limit, marker):
            return ListGroupsV5Request(limit=limit, marker=marker)

        return self._paginate(request_factory, self.client.list_groups_v5, _groups_of, _group_to_dict)

    def resolve_user(self, user_name):
        for user in self.list_users():
            if user["user_name"] == user_name:
                return user["user_id"]
        return None

    def resolve_group(self, group_name):
        for group in self.list_groups():
            if group["group_name"] == group_name:
                return group["group_id"]
        return None

    def create_user(self, name, description=None, enabled=True):
        from huaweicloudsdkiam.v5.model import CreateUserReqBody, CreateUserV5Request

        request = CreateUserV5Request(
            body=CreateUserReqBody(name=name, description=description, enabled=enabled)
        )
        try:
            response = self.client.create_user_v5(request)
        except Exception as exc:  # noqa: BLE001 - classified below
            if not _is_conflict(exc):
                raise to_api_error(exc) from exc
            existing_id = self.resolve_user(name)
            if not existing_id:
                raise to_api_error(exc) from exc
            return {
                "user_id": existing_id,
                "user_name": name,
                "reused": True,
                "created": False,
            }

        user = getattr(response, "user", None)
        return {
            "user_id": getattr(user, "user_id", None),
            "user_name": getattr(user, "user_name", None) or name,
            "reused": False,
            "created": True,
        }

    def create_group(self, group_name, description=None):
        from huaweicloudsdkiam.v5.model import CreateGroupReqBody, CreateGroupV5Request

        request = CreateGroupV5Request(
            body=CreateGroupReqBody(group_name=group_name, description=description)
        )
        try:
            response = self.client.create_group_v5(request)
        except Exception as exc:  # noqa: BLE001 - classified below
            if not _is_conflict(exc):
                raise to_api_error(exc) from exc
            existing_id = self.resolve_group(group_name)
            if not existing_id:
                raise to_api_error(exc) from exc
            return {
                "group_id": existing_id,
                "group_name": group_name,
                "reused": True,
                "created": False,
            }

        group = getattr(response, "group", None)
        return {
            "group_id": getattr(group, "group_id", None),
            "group_name": getattr(group, "group_name", None) or group_name,
            "reused": False,
            "created": True,
        }

    def add_user_to_group(self, user_id, group_id):
        from huaweicloudsdkiam.v5.model import AddUserToGroupReqBody, AddUserToGroupV5Request

        request = AddUserToGroupV5Request(
            group_id=group_id, body=AddUserToGroupReqBody(user_id=user_id)
        )
        try:
            self.client.add_user_to_group_v5(request)
        except Exception as exc:  # noqa: BLE001 - classified below
            if not _is_conflict(exc):
                raise to_api_error(exc) from exc
            return {
                "status": "already_member",
                "user_id": user_id,
                "group_id": group_id,
            }

        return {"status": "added", "user_id": user_id, "group_id": group_id}

    def provision(self, user_name, group_name, description=None,
                  group_description=None, enabled=True):
        steps = []
        user = None
        group = None

        try:
            existing_user_id = self.resolve_user(user_name)
            if existing_user_id:
                user = {
                    "user_id": existing_user_id,
                    "user_name": user_name,
                    "reused": True,
                    "created": False,
                }
            else:
                user = self.create_user(user_name, description=description, enabled=enabled)
            steps.append("user")

            existing_group_id = self.resolve_group(group_name)
            if existing_group_id:
                group = {
                    "group_id": existing_group_id,
                    "group_name": group_name,
                    "reused": True,
                    "created": False,
                }
            else:
                group = self.create_group(group_name, description=group_description)
            steps.append("group")

            if not user.get("user_id") or not group.get("group_id"):
                raise ApiError("IAM API returned an empty user_id or group_id")

            membership = self.add_user_to_group(user["user_id"], group["group_id"])
            steps.append("membership")
        except ApiError as exc:
            result = {
                "ok": False,
                "action": "provision",
                "dry_run": False,
                "steps": steps,
                "user": user,
                "group": group,
                "error": str(exc),
                "error_code": getattr(exc, "code", None),
                "request_id": getattr(exc, "request_id", None),
            }
            raise ProvisionError(
                result,
                str(exc),
                status=getattr(exc, "status", None),
                code=getattr(exc, "code", None),
                request_id=getattr(exc, "request_id", None),
            ) from exc

        return {
            "ok": True,
            "action": "provision",
            "dry_run": False,
            "steps": steps,
            "user": user,
            "group": group,
            "membership": membership,
        }


def build_plan(args):
    """Validate arguments and return the plan. Used by --dry-run and the confirmation gate."""
    command = args.command
    plan = {"action": command, "dry_run": bool(args.dry_run)}

    if command == "provision":
        plan["user"] = {
            "user_name": validate_user_name(args.user_name),
            "description": validate_description(args.description),
            "enabled": not args.disabled,
        }
        plan["group"] = {
            "group_name": validate_group_name(args.group_name),
            "description": validate_description(args.group_description),
        }
        plan["steps"] = ["user", "group", "membership"]
    elif command == "create-user":
        plan["user"] = {
            "user_name": validate_user_name(args.name),
            "description": validate_description(args.description),
            "enabled": not args.disabled,
        }
        plan["steps"] = ["user"]
    elif command == "create-group":
        plan["group"] = {
            "group_name": validate_group_name(args.group_name),
            "description": validate_description(args.description),
        }
        plan["steps"] = ["group"]
    elif command == "add-user-to-group":
        if not args.user_id and not args.user_name:
            raise ValidationError("either --user-id or --user-name is required")
        if not args.group_id and not args.group_name:
            raise ValidationError("either --group-id or --group-name is required")
        if args.user_name:
            validate_user_name(args.user_name)
        if args.group_name:
            validate_group_name(args.group_name)
        plan["membership"] = {
            "user_id": args.user_id,
            "user_name": args.user_name,
            "group_id": args.group_id,
            "group_name": args.group_name,
        }
        plan["steps"] = ["membership"]
    elif command in ("list-users", "list-groups"):
        if args.limit < 1 or args.limit > MAX_PAGE_LIMIT:
            raise ValidationError(
                "limit must be between 1 and {}".format(MAX_PAGE_LIMIT)
            )
        plan["limit"] = args.limit
    else:
        raise ValidationError("unknown command: {}".format(command))

    return plan


def _render_text(result):
    lines = []
    if result.get("action"):
        lines.append("action: {}".format(result["action"]))
    lines.append("ok: {}".format(str(result.get("ok", False)).lower()))
    if result.get("dry_run") or result.get("requires_confirm"):
        plan = result.get("plan", {})
        if "user" in plan:
            lines.append("plan.user_name: {}".format(plan["user"].get("user_name")))
            if plan["user"].get("description"):
                lines.append("plan.user_description: {}".format(plan["user"]["description"]))
            lines.append("plan.user_enabled: {}".format(
                str(plan["user"].get("enabled")).lower()
            ))
        if "group" in plan:
            lines.append("plan.group_name: {}".format(plan["group"].get("group_name")))
            if plan["group"].get("description"):
                lines.append("plan.group_description: {}".format(plan["group"]["description"]))
        if "membership" in plan:
            membership = plan["membership"]
            lines.append(
                "plan.membership: user={} group={}".format(
                    membership.get("user_id") or membership.get("user_name"),
                    membership.get("group_id") or membership.get("group_name"),
                )
            )
        if "steps" in plan:
            lines.append("plan.steps: {}".format(" -> ".join(plan["steps"])))
        if result.get("requires_confirm"):
            lines.append("refused: write operation requires --confirm")
        return "\n".join(lines)

    if "users" in result:
        lines.append("total: {}".format(len(result["users"])))
        for user in result["users"]:
            lines.append(
                "user: id={} name={} enabled={}".format(
                    user.get("user_id"), user.get("user_name"), user.get("enabled")
                )
            )
    elif "groups" in result:
        lines.append("total: {}".format(len(result["groups"])))
        for group in result["groups"]:
            lines.append(
                "group: id={} name={}".format(group.get("group_id"), group.get("group_name"))
            )
    else:
        user = result.get("user")
        if user:
            lines.append(
                "user: id={} name={} reused={} created={}".format(
                    user.get("user_id"), user.get("user_name"),
                    str(user.get("reused")).lower(), str(user.get("created")).lower(),
                )
            )
        group = result.get("group")
        if group:
            lines.append(
                "group: id={} name={} reused={} created={}".format(
                    group.get("group_id"), group.get("group_name"),
                    str(group.get("reused")).lower(), str(group.get("created")).lower(),
                )
            )
        membership = result.get("membership")
        if membership:
            lines.append(
                "membership: status={} user_id={} group_id={}".format(
                    membership.get("status"), membership.get("user_id"), membership.get("group_id")
                )
            )
        if result.get("steps"):
            lines.append("steps: {}".format(" -> ".join(result["steps"])))

    if result.get("error"):
        lines.append("error: {}".format(result["error"]))
    return "\n".join(lines)


def _emit(result, as_json):
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        print(_render_text(result))


def _build_manager(args, client_factory, environ):
    credentials = config.load_credentials(environ)
    if client_factory is not None:
        # Injected factories keep the single-argument contract used by offline tests.
        return IamUserManager(client_factory(credentials))
    # Real calls must honour proxy / TLS / timeout / retry settings from config.py.
    http_config = config.build_http_config(environ)
    return IamUserManager(config.build_client(credentials, http_config))


def _run_write(args, client_factory, environ):
    manager = _build_manager(args, client_factory, environ)

    if args.command == "provision":
        return manager.provision(
            args.user_name,
            args.group_name,
            description=args.description,
            group_description=args.group_description,
            enabled=not args.disabled,
        )

    if args.command == "create-user":
        user = manager.create_user(args.name, description=args.description,
                                   enabled=not args.disabled)
        return {"ok": True, "action": "create-user", "dry_run": False,
                "steps": ["user"], "user": user}

    if args.command == "create-group":
        group = manager.create_group(args.group_name, description=args.description)
        return {"ok": True, "action": "create-group", "dry_run": False,
                "steps": ["group"], "group": group}

    user_id = args.user_id
    if not user_id:
        user_id = manager.resolve_user(args.user_name)
        if not user_id:
            raise ApiError("user not found: {}".format(args.user_name))
    group_id = args.group_id
    if not group_id:
        group_id = manager.resolve_group(args.group_name)
        if not group_id:
            raise ApiError("group not found: {}".format(args.group_name))
    membership = manager.add_user_to_group(user_id, group_id)
    return {"ok": True, "action": "add-user-to-group", "dry_run": False,
            "steps": ["membership"], "membership": membership}


def _run_list(args, client_factory, environ):
    manager = _build_manager(args, client_factory, environ)
    if args.command == "list-users":
        users = manager.list_users()
        if args.name:
            users = [u for u in users if u.get("user_name") == args.name]
        return {"ok": True, "action": "list-users", "users": users[: args.limit],
                "total": len(users)}
    groups = manager.list_groups()
    if args.name:
        groups = [g for g in groups if g.get("group_name") == args.name]
    return {"ok": True, "action": "list-groups", "groups": groups[: args.limit],
            "total": len(groups)}


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dry-run", action="store_true",
                        help="validate and print the plan only; no API call")
    common.add_argument("--confirm", action="store_true",
                        help="required for every write sub-command")
    common.add_argument("--json", action="store_true", help="emit JSON")

    parser = argparse.ArgumentParser(
        description="Provision Huawei Cloud IAM users and group membership (IAM v5, pure Python SDK)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    provision = sub.add_parser("provision", parents=[common],
                               help="create user + group + membership in one command")
    provision.add_argument("--user-name", required=True)
    provision.add_argument("--group-name", required=True)
    provision.add_argument("--description", default=None, help="user description")
    provision.add_argument("--group-description", default=None, help="group description")
    provision.add_argument("--disabled", action="store_true", help="create the user disabled")

    create_user = sub.add_parser("create-user", parents=[common], help="create an IAM user")
    create_user.add_argument("--name", required=True)
    create_user.add_argument("--description", default=None)
    create_user.add_argument("--disabled", action="store_true")

    create_group = sub.add_parser("create-group", parents=[common], help="create an IAM group")
    create_group.add_argument("--group-name", required=True)
    create_group.add_argument("--description", default=None)

    add_user = sub.add_parser("add-user-to-group", parents=[common],
                              help="add a user to a group")
    add_user.add_argument("--user-id", default=None)
    add_user.add_argument("--user-name", default=None)
    add_user.add_argument("--group-id", default=None)
    add_user.add_argument("--group-name", default=None)

    list_users = sub.add_parser("list-users", parents=[common],
                                help="list IAM users (read-only)")
    list_users.add_argument("--limit", type=int, default=DEFAULT_PAGE_LIMIT)
    list_users.add_argument("--name", default=None, help="filter by exact user name")

    list_groups = sub.add_parser("list-groups", parents=[common],
                                 help="list IAM groups (read-only)")
    list_groups.add_argument("--limit", type=int, default=DEFAULT_PAGE_LIMIT)
    list_groups.add_argument("--name", default=None, help="filter by exact group name")

    return parser


def _venv_root():
    """Skill virtual environment directory (user cache, created by ``ensure_env.py``)."""
    return config.venv_root()


def _venv_python():
    return config.venv_python()


def _sdk_installed():
    try:
        return all(importlib.util.find_spec(module) is not None for module in SDK_MODULES)
    except (ImportError, ValueError, AttributeError):
        return False


def _reexec_in_venv_if_needed(argv, client_factory):
    """Run again under the skill venv when the system interpreter lacks the SDK.

    Requirements are installed into the cache venv (``config.venv_root()``) by ``ensure_env.py``;
    calling this script with the system ``python3`` would otherwise fail on the SDK import. Returns the
    child exit code when a re-exec happened, or ``None`` to continue in the current interpreter
    (injected client factory, already inside a venv or re-executed child, SDK present, or no venv yet).
    """
    if (client_factory is not None or os.environ.get(REEXEC_MARKER) == "1"
            or sys.prefix != sys.base_prefix or _sdk_installed()):
        return None
    venv_python = _venv_python()
    if not os.path.isfile(venv_python):
        print("SKILL venv not found at {} - run: python3 scripts/ensure_env.py".format(venv_python),
              file=sys.stderr)
        return None
    child_env = dict(os.environ)
    child_env[REEXEC_MARKER] = "1"
    try:
        completed = subprocess.run([venv_python, os.path.abspath(__file__)] + list(argv),
                                   env=child_env)
    except OSError as exc:
        print("failed to re-execute with {}: {}".format(venv_python, exc), file=sys.stderr)
        return 1
    return completed.returncode


def main(argv=None, client_factory=None, environ=None):
    argv = list(sys.argv[1:]) if argv is None else list(argv)
    reexec_code = _reexec_in_venv_if_needed(argv, client_factory)
    if reexec_code is not None:
        return reexec_code

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        plan = build_plan(args)
    except ValidationError as exc:
        _emit({"ok": False, "action": args.command, "error": str(exc)}, args.json)
        return 2

    if args.dry_run:
        result = {"ok": True, "action": args.command, "dry_run": True, "plan": plan}
        _emit(result, args.json)
        return 0

    if args.command in WRITE_COMMANDS and not args.confirm:
        result = {
            "ok": False,
            "action": args.command,
            "dry_run": False,
            "requires_confirm": True,
            "plan": plan,
            "error": "write operation requires --confirm",
        }
        _emit(result, args.json)
        return 2

    try:
        if args.command in WRITE_COMMANDS:
            result = _run_write(args, client_factory, environ)
        else:
            result = _run_list(args, client_factory, environ)
    except ProvisionError as exc:
        _emit(exc.result, args.json)
        return 1
    except (ApiError, config.CredentialError) as exc:
        _emit({"ok": False, "action": args.command, "dry_run": False, "error": str(exc)},
              args.json)
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI must not dump a traceback
        _emit({"ok": False, "action": args.command, "dry_run": False,
               "error": "unexpected error: {}".format(exc)}, args.json)
        return 1

    _emit(result, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
