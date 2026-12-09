#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调用 ModelArts 新版推理 API 部署/管理在线服务。

核心接口 CreateInferService: POST /v2/{project_id}/services,请求体为顶层平铺结构。
配套: ListServices/ShowService/UpdateInferDeploymentScale(不提供 delete/stop 命令——资源释放由用户决定)。

请求体关键字段:
  - secret_type: "agency"(OBS 委托认证); weight: 100(必填)
  - health: failure_threshold=300/initial_delay=300/period=60
  - request_timeout: 300(平台默认 30s 会掐断慢速推理)
  - workspace_id: POST 创建请求放请求 body 顶层字段(非请求头/URL 查询参数,缺失报 8179);
                  GET 查询接口带头 X-Workspace-Id + URL 双查询参数

token: IAM_TOKEN 环境变量(推荐) > --token-file(权限 600) > 交互式输入
"""

import argparse
import json
import os
import re
import stat
import sys

try:
    import getpass
except ImportError:  # 非标准库,理论上始终存在;防御性兜底
    getpass = None

API_PREFIX = "/v2/{project_id}/services"

# A5(snt9e/950 系列)特殊字段默认值: 骨架路径与 raw-json 路径共用,
# 避免两处硬编码漂移(缺 advanced_config 等报平台 6500 内部错误)。
A5_GROUP_FIELDS = {
    "workload_type": "LWS",
    "async_scheduling": True,
    "priority": 1,
    "framework": "COMMON",
    "system_log_dump_enable": False,
    "deploy_type": "MULTI",
    "advanced_config": {
        "protocol": "HTTP",
        "port": 8080,
        "ports": [],
        "network_isolation_enable": False,
        "deploy_timeout_minutes": 300,
        "dynamic_routing_enable": False,
        "mooncake_enable": False,
        "custom_metrics_path": "",
        "upgrade_config": {
            "type": "ROLLING",
            "rolling_update": {"max_surge": "25%", "max_unavailable": "25%"},
        },
        "service_secret": {"secret_volumes": [], "secret_enable": False},
    },
}

A5_UNIT_FIELDS = {
    "termination_grace": {"termination_grace_period_seconds": 1},
    "npu_reset_enable": False,
    "cpu_affinity": False,
    "codes": [],
    "models": [],
    "dumps": [],
    "secret_type": "dew",
}

A5_PROBE_NAMES = {
    "liveness_health": "survival_probe",
    "readiness_health": "ready_probe",
    "startup_health": "start_probe",
}

# 标准角色名 → 专用启动/探针脚本映射(single 形式统一用 start_vllm.sh/health_check.sh,
# 多单元形态按标准单元名映射专用脚本;角色由 cmd 指向的脚本文件名区分,无需注入 VLLM_ROLE)
ROLE_START_SCRIPT = {
    "master": "start_vllm_master.sh",
    "worker": "start_vllm_worker.sh",
    "routeserver": "start_vllm_routeserver.sh",
    "prefill": "start_vllm_prefill.sh",
    "decode": "start_vllm_decode.sh",
}
ROLE_HEALTH_SCRIPT = {k: v.replace("start_vllm", "health_check") for k, v in ROLE_START_SCRIPT.items()}


def unit_scripts(role_name, n_roles):
    """按单元名返回 (启动脚本, 探针脚本) 文件名。

    single 形式(--role 数量=1)统一用 start_vllm.sh/health_check.sh;
    多单元形态(multi_node=master/worker,pd=routeserver/prefill/decode)按标准单元名
    映射专用脚本 start_vllm_<role>.sh/health_check_<role>.sh;
    非标准单元名回退统一脚本并提示(可经 --role-extra-json 覆盖该单元 cmd)。
    """
    if n_roles == 1:
        return "start_vllm.sh", "health_check.sh"
    start = ROLE_START_SCRIPT.get(role_name, "start_vllm.sh")
    health = ROLE_HEALTH_SCRIPT.get(role_name, "health_check.sh")
    if start == "start_vllm.sh":
        print(f"[提示] 单元名 '{role_name}' 非标准角色名(master/worker/routeserver/prefill/decode),"
              f"cmd 回退统一脚本 start_vllm.sh;标准形态请用标准单元名,"
              f"或经 --role-extra-json 覆盖该单元 cmd")
    return start, health


def apply_a5_group_fields(group, force_secret_type=False):
    """为 group 补 A5 特殊字段(不改动已有值,setdefault 语义)。

    force_secret_type=True 时强制覆盖 secret_type 为 dew(骨架路径 group 初始为
    agency,须覆盖;raw-json 路径用户已给值时保持 setdefault 不覆盖)。
    """
    for key, value in A5_GROUP_FIELDS.items():
        if key not in group:
            group[key] = value
    if force_secret_type:
        group["secret_type"] = "dew"
    else:
        group.setdefault("secret_type", "dew")
    adv = group.setdefault("advanced_config", {})
    for key, value in A5_GROUP_FIELDS["advanced_config"].items():
        adv.setdefault(key, value)
    return group


def apply_a5_unit_fields(unit):
    """为 unit 补 A5 特殊字段(不改动已有值,setdefault 语义)。"""
    for key, value in A5_UNIT_FIELDS.items():
        if key not in unit:
            unit[key] = value
    for probe_name, probe_value in A5_PROBE_NAMES.items():
        if isinstance(unit.get(probe_name), dict):
            unit[probe_name].setdefault("name", probe_value)
    return unit


def parse_role(spec):
    """解析 'name=role-1,replicas=1' 形式的角色参数为 dict。"""
    role = {}
    for kv in spec.split(","):
        if "=" not in kv:
            sys.exit(f"[错误] 非法角色参数: {spec}(应为 name=xxx,replicas=N)")
        key, _, value = kv.partition("=")
        key = key.strip()
        value = value.strip()
        if key == "replicas":
            try:
                role[key] = int(value)
            except ValueError:
                sys.exit(f"[错误] 角色 replicas 必须是整数: {value}")
        else:
            role[key] = value
    return role


def build_request_body(args):
    """构建 CreateInferService 请求体(顶层平铺结构)。

单部署单元: 所有 role 收集到 group_configs[0].unit_configs[]。
3 种部署形式: single(1 unit master)/multi_node(2 unit master+worker)/pd(3 unit routeserver+prefill+decode)。
各单元 cmd/probe 按单元名指向专用脚本(标准角色名 → start_vllm_<role>.sh/health_check_<role>.sh;单 role → start_vllm.sh)。
--raw-json 优先级最高,直接放行平铺 JSON。
"""
    roles = []
    for spec in args.role:
        role = parse_role(spec)
        # 自动注入健康检查失败次数 300(规避 vLLM 首启误杀重启循环)
        probe = role.setdefault("probe", {})
        probe.setdefault("failure_threshold", 300)
        roles.append(role)

    # 芯片型号: a2/a3 走 A2/A3 已验证的请求体骨架;A5(snt9e)补充 A5 特殊字段
    chip_model = getattr(args, "chip_model", "a2")
    is_a5 = chip_model == "a5"

    body = {
        "name": args.service_name,
        "type": "REAL_TIME",
        "deploy_type": "MULTI",
        "workspace_id": args.workspace_id,
        "deploy_timeout_minutes": 300,
        "group_configs": [],
        "runtime_config": {
            "service_invoke": {"auth_type": "NONE", "port": 8080, "protocol": "HTTP"},
            "service_limit": {
                "request_timeout": 300,
                "request_size_limit": 20,
                "rate_limit": {"num": 200, "unit": "SECONDS"},
            },
        },
    }

    if is_a5:
        # A5 特殊字段: 顶层 tags/schedule/log_configs(控制台 A5 请求体实测)
        body["tags"] = []
        body["schedule"] = []
        body["log_configs"] = [
            {"status": "OFF", "type": "STDOUT"},
            {"status": "OFF", "type": "EVENT"},
            {"status": "OFF", "type": "FILE", "files": []},
        ]
        # A5 特殊字段: runtime_config.service_invoke/service_limit 扩展
        body["runtime_config"]["service_invoke"].update({
            "direct_channel_enable": False,
            "internet_access_enable": True,
            "intranet_approval_enable": True,
        })
        body["runtime_config"]["service_limit"]["ip_white_list"] = []
        body["runtime_config"]["service_limit"]["ip_black_list"] = []

    # 角色附加字段(JSON 字符串,键为单元名或索引)
    extra = {}
    if args.role_extra_json:
        try:
            extra = json.loads(args.role_extra_json)
        except json.JSONDecodeError as e:
            sys.exit(f"[错误] --role-extra-json 不是合法 JSON: {e}")

    # 所有 role(推理单元)收集到单一 group_configs[0].unit_configs[]
    # (单部署单元;PD 分离 = 3 个单元 routeserver/prefill/decode,多机部署 = 2 个单元 master/worker,单机 = 1 个单元 master)
    group_replicas = getattr(args, "group_replicas", 1) or 1
    unit_replicas = getattr(args, "unit_replicas", 1) or 1
    unit_configs = []
    for i, role in enumerate(roles):
        role_name = role.get("name", f"role-{i + 1}")
        replicas = role.get("replicas", 1)
        probe = role.pop("probe", {})
        failure_threshold = probe.get("failure_threshold", 300)
        start_script, health_script = unit_scripts(role_name, len(roles))
        probe_cmd = f"bash /home/ma-user/code/{health_script} {{}}"
        unit = {
            "name": role_name,
            "count": replicas,
            "group_count": unit_replicas,
            "role": "COMMON",
            "cmd": f"bash /home/ma-user/code/{start_script}",
            "image": {"source": "SWR", "swr_path": ""},
            "liveness_health": {
                "check_method": "EXEC",
                "cmd": probe_cmd.format("liveness"),
                "failure_threshold": failure_threshold,
                "initial_delay_seconds": 300,
                "period_seconds": 60,
                "protocol": "HTTP",
                "timeout_seconds": 60,
            },
            "readiness_health": {
                "check_method": "EXEC",
                "cmd": probe_cmd.format("readiness"),
                "failure_threshold": failure_threshold,
                "initial_delay_seconds": 300,
                "period_seconds": 60,
                "protocol": "HTTP",
                "timeout_seconds": 60,
            },
            "startup_health": {
                "check_method": "EXEC",
                "cmd": probe_cmd.format("startup"),
                "failure_threshold": failure_threshold,
                "initial_delay_seconds": 300,
                "period_seconds": 60,
                "protocol": "HTTP",
                "timeout_seconds": 60,
            },
            "recovery": "Instance",
            "termination_grace": {"termination_grace_period_seconds": 1},
        }
        # code 目录挂载(骨架可选参数;host_cache=true 本地加速,所有芯片统一开启)
        code_obs_path = getattr(args, "code_obs_path", "")
        if code_obs_path:
            unit["files"] = [
                {"address": code_obs_path, "mount_path": "/home/ma-user/code/",
                 "source": "OBS", "type": "FILE", "read_only": True, "host_cache": True}
            ]
        if is_a5:
            # A5 特殊字段(unit 级,共享常量 apply_a5_unit_fields)
            apply_a5_unit_fields(unit)
        # 应用 --role-extra-json 附加字段(键为单元名或索引)
        if role_name in extra:
            unit.update(extra[role_name])
        elif str(i) in extra:
            unit.update(extra[str(i)])
        # PD 分离 routeserver 单元: --routeserver-custom-spec 注入 custom_spec(card=0,替代 flavor)
        # routeserver 不消耗 NPU 卡,专属池无 0 卡预置 flavor,必须用 custom_spec;公共池不支持自定义规格,
        # routeserver 改用预置 CPU 规格 flavor 经 --role-extra-json '{"routeserver":{"flavor":"..."}}' 注入;
        # recovery/termination_grace 与其他单元一致(骨架默认 Instance + 1s)
        routeserver_custom_spec = getattr(args, "routeserver_custom_spec", "")
        if role_name == "routeserver" and routeserver_custom_spec:
            try:
                unit["custom_spec"] = json.loads(routeserver_custom_spec)
            except json.JSONDecodeError as e:
                sys.exit(f"[错误] --routeserver-custom-spec 不是合法 JSON: {e}")
            unit.pop("flavor", None)
        # PD 分离 routeserver 单元: --routeserver-image 注入 RouteServer 镜像(routeserver 单元与 vllm 单元分属不同镜像)
        routeserver_image = getattr(args, "routeserver_image", "")
        if role_name == "routeserver" and routeserver_image and not (unit.get("image") or {}).get("swr_path"):
            unit["image"] = {"source": "SWR", "swr_path": routeserver_image}
        unit_configs.append(unit)

    group = {
        "name": "group-0",
        "weight": 100,
        "count": group_replicas,
        "secret_type": "agency",
        "schedule_strategy": "HIGH_AVAILABILITY",
        "async_scheduling": True,
        "unit_configs": unit_configs,
    }
    # 资源池与权重挂载(骨架可选参数;host_cache=true 本地加速,所有芯片统一开启)
    pool_id = getattr(args, "pool_id", "")
    model_obs_path = getattr(args, "model_obs_path", "")
    if pool_id:
        group["pool_id"] = pool_id
    if model_obs_path:
        group["model"] = {
            "address": model_obs_path,
            "mount_path": "/home/ma-user/model/",
            "source": "OBS",
            "type": "MODEL",
            "read_only": True,
            "host_cache": True,
        }
    if is_a5:
        # A5 特殊字段(group 级,共享常量 apply_a5_group_fields;骨架初始 secret_type=agency,须覆盖为 dew)
        apply_a5_group_fields(group, force_secret_type=True)
    body["group_configs"].append(group)

    # 完整请求体覆盖(最高优先级,用户可从 API Explorer 直接粘贴)
    if args.raw_json:
        try:
            raw = json.loads(args.raw_json)
        except json.JSONDecodeError as e:
            sys.exit(f"[错误] --raw-json 不是合法 JSON: {e}")
        if "service" not in raw:
            # 新版 CreateInferService API 要求**顶层平铺结构**
            # (name/type/group_configs[]/runtime_config 直接放顶层,无 service 包裹)。
            # 平铺 JSON 直接放行,仅缺 name 时用骨架 name 填充默认,不报错退出。
            raw.setdefault("name", body["name"])
            raw.setdefault("workspace_id", args.workspace_id)
            # raw-json 覆盖时按 chip-model 补齐缺失字段(不破坏已有内容):
            # A5 场景自动补 A5 特殊字段,避免缺 advanced_config 等报平台 6500 内部错误;
            # model/files 挂载统一补 host_cache=true(本地加速,所有芯片开启)。
            if is_a5:
                raw.setdefault("tags", [])
                raw.setdefault("schedule", [])
                raw.setdefault("log_configs", [
                    {"status": "OFF", "type": "STDOUT"},
                    {"status": "OFF", "type": "EVENT"},
                    {"status": "OFF", "type": "FILE", "files": []},
                ])
                if "runtime_config" not in raw:
                    raw["runtime_config"] = body["runtime_config"]
                si = raw["runtime_config"].setdefault("service_invoke", body["runtime_config"]["service_invoke"])
                si.setdefault("auth_type", "NONE")
                si.setdefault("protocol", "HTTP")
                si.setdefault("direct_channel_enable", False)
                si.setdefault("internet_access_enable", True)
                si.setdefault("intranet_approval_enable", True)
                sl = raw["runtime_config"].setdefault("service_limit", body["runtime_config"]["service_limit"])
                sl.setdefault("request_timeout", 300)
                sl.setdefault("request_size_limit", 20)
                sl.setdefault("rate_limit", {"num": 200, "unit": "SECONDS"})
                sl.setdefault("ip_white_list", [])
                sl.setdefault("ip_black_list", [])
            for g in raw.get("group_configs", []):
                if not isinstance(g, dict):
                    continue
                if is_a5:
                    apply_a5_group_fields(g)
                if isinstance(g.get("model"), dict):
                    g["model"].setdefault("host_cache", True)
                for uc in g.get("unit_configs", []):
                    if not isinstance(uc, dict):
                        continue
                    uc.setdefault("group_count", uc.get("count", 1))
                    if is_a5:
                        apply_a5_unit_fields(uc)
                    for f in uc.get("files", []):
                        if isinstance(f, dict):
                            f.setdefault("host_cache", True)
            return raw
        # 兼容旧版 service.deployment.roles[] 嵌套结构: 转为顶层平铺结构返回
        raw_service = raw["service"]
        raw_service.setdefault("name", body["name"])
        deployment = raw_service.get("deployment", {})
        legacy_roles = deployment.get("roles", [])
        raw_flat = {"name": raw_service["name"], "type": "REAL_TIME", "workspace_id": args.workspace_id,
                    "deploy_timeout_minutes": 300, "group_configs": [], "runtime_config": {
                        "service_invoke": {"auth_type": "NONE", "port": 8080, "protocol": "HTTP"},
                        "service_limit": {
                            "request_timeout": 300, "request_size_limit": 20,
                            "rate_limit": {"num": 200, "unit": "SECONDS"},
                        },
                    }}
        for i, r in enumerate(legacy_roles):
            replicas = r.pop("replicas", 1)
            probe = r.pop("probe", {})
            legacy_role_name = r.pop("name", f"role-{i + 1}")
            start_script, health_script = unit_scripts(legacy_role_name, len(legacy_roles))
            unit = {
                "name": legacy_role_name,
                "count": replicas,
                "group_count": replicas,
                "role": "COMMON",
                "cmd": f"bash /home/ma-user/code/{start_script}",
            }
            for attr in ("image", "envs", "files", "liveness_health", "readiness_health", "startup_health", "recovery"):
                if attr in r:
                    unit[attr] = r.pop(attr)
            if not any(k in unit for k in ("liveness_health", "readiness_health", "startup_health")):
                ft = probe.get("failure_threshold", 300)
                unit["liveness_health"] = {"check_method": "EXEC", "cmd": f"bash /home/ma-user/code/{health_script} liveness", "failure_threshold": ft, "initial_delay_seconds": 300, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60}
                unit["readiness_health"] = {"check_method": "EXEC", "cmd": f"bash /home/ma-user/code/{health_script} readiness", "failure_threshold": ft, "initial_delay_seconds": 300, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60}
                unit["startup_health"] = {"check_method": "EXEC", "cmd": f"bash /home/ma-user/code/{health_script} startup", "failure_threshold": ft, "initial_delay_seconds": 300, "period_seconds": 60, "protocol": "HTTP", "timeout_seconds": 60}
            raw_flat["group_configs"].append({
                "name": f"group-{i}",
                "weight": 100,
                "count": 1,
                "secret_type": "agency",
                "schedule_strategy": "HIGH_AVAILABILITY",
                "unit_configs": [unit],
            })
        return raw_flat
    return body


def api_url(endpoint, project_id, suffix=""):
    return f"{endpoint}{API_PREFIX.format(project_id=project_id)}{suffix}"


def append_workspace_query(url, workspace_id):
    """为 GET 接口拼接双 workspace 查询参数。

    ModelArts 各 GET 接口的 `X-Workspace-Id` 头不起过滤作用,微服务参数命名未统一
    (驼峰 `workspaceId` / 下划线 `workspace_id`),需同时拼接两个参数。

    例外: 工作空间列表接口 `GET /v1/{project_id}/workspaces` 不携带此参数。
    """
    if not workspace_id:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}workspaceId={workspace_id}&workspace_id={workspace_id}"


def request_with_auth(method, url, token, body=None, workspace_id=None):
    try:
        import requests
    except ImportError:
        sys.exit("[错误] 缺少 requests,执行: pip install requests")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if workspace_id:
        # 所有环境需要 workspace 头;GET 接口需同时拼接 URL 双查询参数(见 append_workspace_query)
        headers["X-Workspace-Id"] = workspace_id
    # 敏感凭据脱敏: 日志只打印 method + URL(不含 token),禁止打印 headers/Authorization
    print(f"[请求] {method} {url}")
    try:
        if method in ("POST", "PUT", "PATCH"):
            resp = requests.request(method, url, headers=headers, json=body, timeout=120, verify=False)
        else:
            resp = requests.request(method, url, headers=headers, timeout=120, verify=False)
    except requests.exceptions.RequestException as e:
        # 异常 message 可能含 URL 但不含 Authorization 头(requests 不把 header 写进 message)
        # 但保险起见,显式剔除可能的 Authorization/X-Auth-Token 子串后再打印
        err_msg = str(e)
        for secret in ("Authorization", "X-Auth-Token", "X-Subject-Token", "Bearer "):
            err_msg = err_msg.replace(secret, "***")
        sys.exit(f"[错误] 请求失败: {err_msg}")
    print(f"[响应] HTTP {resp.status_code}")
    if resp.status_code >= 300:
        # resp.text 是平台返回的错误体,不含客户端 token;但保险起见剔除可能的 token 子串
        err_body = resp.text or ""
        for secret in ("Authorization", "X-Auth-Token", "X-Subject-Token", "Bearer "):
            err_body = err_body.replace(secret, "***")
        sys.exit(f"[错误] HTTP {resp.status_code}: {err_body}")
    if not resp.text:
        return None
    try:
        return resp.json()
    except ValueError:
        return resp.text


def load_token(args):
    """按安全优先级获取 IAM Token,禁止命令行明文传参。

    命令行参数会通过 ps /proc/<pid>/cmdline 与 Shell 历史暴露给同机
    其他用户或恶意进程,因此 IAM Token 只能通过以下途径提供:
      1. 环境变量 IAM_TOKEN(推荐,不进进程 argv)
      2. --token-file <文件>(文件仅含 token,须为仅本人可读权限,拒绝 0o644 等)
      3. 交互式输入(getpass,终端不回显,不可管道/脚本化)
    """
    token = os.environ.get("IAM_TOKEN", "").strip()
    if token:
        return token

    if args.token_file:
        path = args.token_file
        try:
            mode = stat.S_IMODE(os.stat(path).st_mode)
        except OSError as e:
            sys.exit(f"[错误] 无法读取 token 文件 {path}: {e}")
        # 组/其他用户可读(含 0o644/0o600 以外的宽松权限)即拒绝,提示收紧权限
        if mode & (stat.S_IRGRP | stat.S_IROTH):
            sys.exit(f"[错误] token 文件 {path} 权限过宽(0o{mode:o}),其他用户可读。"
                     f"请执行: chmod 600 {path}")
        try:
            with open(path, encoding="utf-8") as f:
                token = f.read().strip()
        except OSError as e:
            sys.exit(f"[错误] 无法读取 token 文件 {path}: {e}")
        if not token:
            sys.exit(f"[错误] token 文件 {path} 内容为空")
        return token

    if getpass is None:
        sys.exit("[错误] 未提供 token: 请设置环境变量 IAM_TOKEN 或 --token-file")
    try:
        token = getpass.getpass("IAM Token(输入不回显): ").strip()
    except (EOFError, KeyboardInterrupt):
        sys.exit("\n[错误] 未提供 token")
    if not token:
        sys.exit("[错误] 未提供 token: 请设置环境变量 IAM_TOKEN 或 --token-file")
    return token


def validate_request_body(body):
    """创建前静态校验请求体关键结构,缺失时本地报错,不发请求。

    覆盖实测踩坑: 旧骨架 instance_groups 包裹(报 group_configs[0].unit_configs
    must not be null)、service_invoke 缺 auth_type/protocol(报 ModelArts.6400)、
    deploy_timeout_minutes 缺失、探针 failure_threshold 非 300(触发重启循环)。
    """
    problems = []
    if not isinstance(body, dict):
        sys.exit(f"[错误] 请求体不是 JSON 对象: {type(body)}")
    # 顶层平铺: group_configs[] + runtime_config 直接放顶层(旧骨架 service.deployment.roles[] 已转平铺)
    if not body.get("group_configs"):
        problems.append("group_configs 缺失或为空")
    if "runtime_config" not in body:
        problems.append("runtime_config 缺失")
    if not body.get("workspace_id"):
        problems.append("workspace_id 缺失(须放请求 body 顶层,非请求头/URL 查询参数)")
    # A5 识别: group_configs[0] 含 advanced_config(workload_type=LWS)为 A5 特征。
    # A5 的 deploy_timeout_minutes/port 在 group_configs[].advanced_config,不在顶层/runtime_config。
    gc0 = (body.get("group_configs") or [{}])[0] if isinstance((body.get("group_configs") or [{}])[0], dict) else {}
    is_a5_body = bool((gc0 or {}).get("advanced_config"))
    if is_a5_body:
        # 部署超时统一 300 分钟:A5 在 advanced_config.deploy_timeout_minutes(平台默认 20~60 分钟不足)
        adv = gc0.get("advanced_config") or {}
        if adv.get("deploy_timeout_minutes") != 300:
            problems.append("group_configs[0].advanced_config.deploy_timeout_minutes 缺失或非 300")
    else:
        # 部署超时统一 300 分钟(平台默认 20~60 分钟不足,大模型首启超时 FAILED)
        if body.get("deploy_timeout_minutes") != 300:
            problems.append("deploy_timeout_minutes 缺失或非 300")
    # 每个 group 的 unit_configs 直接挂在 group_configs 下(非 instance_groups 包裹)
    for i, g in enumerate(body.get("group_configs", [])):
        if not isinstance(g, dict):
            problems.append(f"group_configs[{i}] 不是对象")
            continue
        if "instance_groups" in g and not g.get("unit_configs"):
            problems.append(f"group_configs[{i}] 用了 instance_groups 包裹(应为顶层平铺 unit_configs)")
        # 权重挂载(host_cache=true 本地加速,所有芯片统一开启)
        if isinstance(g.get("model"), dict) and g["model"].get("host_cache") is not True:
            problems.append(f"group_configs[{i}].model.host_cache 未开启(应为 true 本地加速,所有芯片必开)")
        ucs = g.get("unit_configs")
        if not ucs:
            problems.append(f"group_configs[{i}].unit_configs 缺失或为空")
            continue
        # 公共/专属按 pool_id 有无推导: 无 pool_id 即公共池,不支持自定义规格(custom_spec)
        pool_present = bool(g.get("pool_id"))
        for j, uc in enumerate(ucs):
            if not isinstance(uc, dict):
                problems.append(f"group_configs[{i}].unit_configs[{j}] 不是对象")
                continue
            if "instance_groups" in uc:
                problems.append(f"unit_configs[{j}] 不应包含 instance_groups")
            if "group_count" not in uc:
                problems.append(f"unit_configs[{j}].group_count 缺失(单元副本数,通用必填)")
            elif not isinstance(uc.get("group_count"), int) or uc.get("group_count") < 1:
                problems.append(f"unit_configs[{j}].group_count 须为 >=1 的整数")
            if "count" not in uc:
                problems.append(f"unit_configs[{j}].count 缺失(单元部署实例数,通用必填)")
            elif not isinstance(uc.get("count"), int) or uc.get("count") < 1:
                problems.append(f"unit_configs[{j}].count 须为 >=1 的整数")
            if not uc.get("flavor") and not uc.get("custom_spec"):
                problems.append(f"unit_configs[{j}].flavor 缺失(专属池 routeserver 单元可用 custom_spec 替代;公共池全部单元(含 routeserver)均须用预置规格 flavor)")
            if not pool_present and uc.get("custom_spec"):
                problems.append(
                    f"unit_configs[{j}].custom_spec 公共资源池不支持自定义规格(请求体无 pool_id 即按公共池处理): "
                    f"公共池须用预置规格 flavor(PD routeserver 用 CPU 规格 vcpus≥4/16GB);若本意为专属池请补 --pool-id"
                )
            if not (uc.get("image") or {}).get("swr_path"):
                problems.append(f"unit_configs[{j}].image.swr_path 缺失")
            if (uc.get("name") or "").lower() == "routeserver" and not (uc.get("image") or {}).get("swr_path"):
                problems.append(f"unit_configs[{j}] 为 PD routeserver 单元,须使用 RouteServer 镜像地址(--routeserver-image 或 --role-extra-json routeserver.image)")
            if not uc.get("cmd"):
                problems.append(f"unit_configs[{j}].cmd 缺失")
            for probe_name in ("startup_health", "liveness_health", "readiness_health"):
                probe = uc.get(probe_name)
                if not probe:
                    problems.append(f"unit_configs[{j}].{probe_name} 缺失")
                elif probe.get("failure_threshold", 300) != 300:
                    problems.append(f"unit_configs[{j}].{probe_name}.failure_threshold != 300")
            # code 目录挂载(host_cache=true 本地加速,所有芯片统一开启)
            for k, f in enumerate(uc.get("files", [])):
                if isinstance(f, dict) and f.get("host_cache") is not True:
                    problems.append(f"unit_configs[{j}].files[{k}].host_cache 未开启(应为 true 本地加速,所有芯片必开)")
        # 核心规范(强制): 第一推理单元(unit_configs[0])不能是 worker/decode
        # ModelArts 所有请求都发送到 group 0(unit_configs[0]),worker/decode 不具备接受请求功能
        if ucs:
            first_unit_name = (ucs[0].get("name") or "").lower()
            if first_unit_name in ("worker", "decode"):
                problems.append(
                    f"unit_configs[0].name='{ucs[0].get('name')}' 违反核心规范: "
                    f"第一推理单元不能是 worker/decode(ModelArts 请求都发送到 group 0,"
                    f"worker/decode 不具备接受请求功能);须为 master(single/multi_node)或 routeserver(PD 分离)"
                )
    # service_invoke 三项必填(缺任一项报 ModelArts.6400);A5 时 port 在 advanced_config
    si = (body.get("runtime_config") or {}).get("service_invoke") or {}
    if is_a5_body:
        for field in ("auth_type", "protocol"):
            if field not in si:
                problems.append(f"runtime_config.service_invoke.{field} 缺失")
        adv = gc0.get("advanced_config") or {}
        if adv.get("port") != 8080:
            problems.append("group_configs[0].advanced_config.port 缺失或非 8080(须与启动脚本 PORT 一致)")
    else:
        for field in ("port", "auth_type", "protocol"):
            if field not in si:
                problems.append(f"runtime_config.service_invoke.{field} 缺失")
    if problems:
        sys.exit("[错误] 请求体结构校验失败,未发起创建:\n  - " + "\n  - ".join(problems))
    print("[校验] 请求体结构校验通过")


def cmd_create(args):
    body = build_request_body(args)
    print("[构建] CreateInferService 请求体:")
    print(json.dumps(body, indent=2, ensure_ascii=False))
    validate_request_body(body)
    data = request_with_auth("POST", api_url(args.endpoint, args.project_id), args.token, body,
                             workspace_id=args.workspace_id)
    if data is None:
        sys.exit("[错误] 创建服务失败: 无响应")
    print("")
    print("================================================================")
    print("创建服务请求已提交!")
    # 新版 API 平铺响应: id / name / status(旧版可能是 service_id)
    print(f"  service_id: {data.get('service_id') or data.get('id', '未知')}")
    print(f"  状态: {data.get('status', '未知')}")
    print("  下一步: 用 show 子命令查询部署状态与调用端点 URL")
    print("================================================================")


def cmd_list(args):
    url = api_url(args.endpoint, args.project_id)
    # GET 接口须带双 workspace 查询参数(头 X-Workspace-Id 不起过滤作用)
    url = append_workspace_query(url, args.workspace_id)
    data = request_with_auth("GET", url, args.token, workspace_id=args.workspace_id)
    if data is None:
        sys.exit("[错误] 查询服务列表失败: 无响应")
    # GetServices 响应字段是 "data"(非 "services"),取错会误判无服务
    services = data.get("data", data.get("services", data if isinstance(data, list) else []))
    print("")
    print("================================================================")
    print("在线服务列表:")
    for s in services:
        print(f"  - {s.get('service_name') or s.get('name', '未知')}: "
              f"id={s.get('service_id', '未知')}, status={s.get('status', '未知')}")
    print("================================================================")


def cmd_show(args):
    url = api_url(args.endpoint, args.project_id, f"/{args.service_id}")
    # GET 接口须带双 workspace 查询参数(头 X-Workspace-Id 不起过滤作用)
    url = append_workspace_query(url, args.workspace_id)
    data = request_with_auth("GET", url, args.token, workspace_id=args.workspace_id)
    if data is None:
        sys.exit("[错误] 查询服务详情失败: 无响应")
    print("")
    print("================================================================")
    print("服务详情:")
    for key in ("service_id", "status", "access_address", "internal_path",
                "service_name", "name", "deployment_id"):
        if key in data:
            print(f"  {key}: {data[key]}")
    if "access_address" in data:
        print(f"  调用端点(OpenAI 兼容): {data['access_address']}/v1/chat/completions")
    print("================================================================")


def cmd_scale(args):
    # 新版扩缩容接口: UpdateInferDeploymentScale(路径随版本,默认按
    # /deployments/{deployment_id}/scale;若 404 可用 --scale-url 覆盖)
    if args.scale_url:
        url = args.scale_url
    else:
        url = api_url(args.endpoint, args.project_id,
                      f"/{args.service_id}/deployments/{args.deployment_id}/scale")
    body = {"replicas": args.replicas}
    data = request_with_auth("POST", url, args.token, body, workspace_id=args.workspace_id)
    if data is None:
        sys.exit("[错误] 扩缩容失败: 无响应")
    print(f"[OK] 扩缩容请求已提交: replicas={args.replicas}")


def parse_args():
    parser = argparse.ArgumentParser(description="ModelArts 新版推理 API 在线服务部署与生命周期管理")
    sub = parser.add_subparsers(dest="command", required=True)

    # 公共参数
    for cmd in ("create", "list", "show", "scale"):
        p = sub.add_parser(cmd)
        p.add_argument("--endpoint", required=True,
                       help="ModelArts 服务端点,如 https://modelarts.cn-north-4.myhuaweicloud.com")
        p.add_argument("--project-id", required=True, help="华为云项目 ID(Project ID)")
        # 安全设计: 禁止命令行直接传 token(ps//proc/<pid>/cmdline/Shell 历史均会明文暴露)。
        # 优先用环境变量 IAM_TOKEN,或 --token-file(权限须 600),否则交互式输入(不回显)。
        p.add_argument("--token-file", default="",
                       help="IAM Token 文件路径(文件仅含 token,权限须 600;亦可用环境变量 IAM_TOKEN)")
        p.add_argument("--workspace-id", default="",
                       help="Workspace ID(所有环境需要;POST 创建请求自动注入请求 body 顶层 "
                            "workspace_id 字段(非请求头/URL 查询参数,缺失报 8179);GET 接口自动拼接 "
                            "`?workspaceId={}&workspace_id={}` 双查询参数 + X-Workspace-Id 头)")

    # create 专属参数
    p = sub.choices["create"]
    p.add_argument("--service-name", required=True, help="服务名称,1-64 字符,同一地域唯一")
    p.add_argument("--replicas", type=int, default=1, help="(兼容保留)部署副本数,等价于 --group-replicas")
    p.add_argument("--group-replicas", type=int, default=None,
                   help="部署副本数(group_configs[].count,服务级部署副本,平台内置流量分发): "
                        "默认 1(单部署副本);除非用户主动提出修改,固定为 1。"
                        "与单元副本数 R(unit_configs[].group_count)、实例数 N(unit_configs[].count)正交独立")
    p.add_argument("--unit-replicas", type=int, default=None,
                   help="单元副本数 R(unit_configs[].group_count,原可靠性维度副本): "
                        "默认 1(单副本);可靠性需求时 >1(多副本,平台内置流量分发)。"
                        "与实例数 N(unit_configs[].count)正交独立")
    p.add_argument("--role", action="append", default=[],
                   help="推理单元,可重复: name=role-1,replicas=1。**单部署单元结构**: "
                        "所有 --role 收集到同一 group_configs[0].unit_configs[]——"
                        "单机部署传 1 个(name=master);多机部署传 2 个(name=master,replicas=1 name=worker,replicas=N-1);"
                        "PD 分离传 3 个(name=routeserver,replicas=1 name=prefill,replicas=N name=decode,replicas=M);"
                        "单元名即角色,决定 cmd 指向的专用脚本(master/worker → start_vllm_master.sh/start_vllm_worker.sh;"
                        "routeserver/prefill/decode → start_vllm_routeserver.sh/start_vllm_prefill.sh/start_vllm_decode.sh;"
                        "单 role → start_vllm.sh;非标准单元名回退统一脚本并提示);"
                        "unit_configs[].count(=replicas)为单元部署实例数 N(按部署形态自适应);"
                        "单元名仅允许小写字母/数字/连字符)")
    p.add_argument("--role-extra-json", default="",
                   help="按角色附加字段的 JSON(键为单元名,仅小写字母/数字/连字符),如 "
                        '{"routeserver":{"flavor":"modelarts.vm.arm.10u.1024g.npu.0"},'
                        '"prefill":{"image":"swr.xxx/vllm-ascend:v0.23.0"},'
                        '"decode":{"image":"swr.xxx/vllm-ascend:v0.23.0"}}'
                        "(PD 分离 routeserver 单元用 RouteServer 镜像(见 --routeserver-image),code 目录不再含二进制制品;"
                        "标准形态三单元无需注入任何 envs——角色由 cmd 指向 start_vllm_<role>.sh 区分,"
                        "PORT 已在脚本内按角色内置默认值 routeserver=8080/prefill=8080/decode=7100;"
                        "定制 PD 统一脚本场景经本参数逐单元覆盖 cmd 与 envs,"
                        '如 {"prefill":{"cmd":"bash /home/ma-user/code/start_vllm.sh","envs":{"VLLM_ROLE":"prefill"}}})')
    p.add_argument("--routeserver-custom-spec", default="",
                   help="PD 分离 routeserver 单元 custom_spec JSON(card=0,routeserver 不消耗 NPU,资源池无 0 卡预置 flavor 时必填),"
                        "如 '{\"arch\":\"arm64\",\"card\":0.0,\"cpu\":8,\"memory\":32768.0}'(统一 0卡 8u32g);"
                        "传入后自动注入到名为 routeserver 的 unit(custom_spec 替代 flavor;recovery/termination_grace 与其他单元一致,骨架默认 Instance+1s);"
                        "仅专属池——公共资源池不支持自定义规格,routeserver 改用公共池预置 CPU 规格 flavor(vcpus≥4/内存≥16GB),"
                        "经 --role-extra-json '{\"routeserver\":{\"flavor\":\"...\"}}' 注入")
    p.add_argument("--routeserver-image", default="",
                   help="PD 分离 routeserver 单元镜像地址(SWR,RouteServer 镜像,如 swr.cn-north-4.myhuaweicloud.com/<org>/hw_rs:0.1.0);"
                        "传入后自动注入到名为 routeserver 的 unit 的 image.swr_path(routeserver 单元从 vllm 镜像切换为 RouteServer 镜像);"
                        "prefill/decode 单元镜像仍经 --role-extra-json 的 image 字段提供;若 --role-extra-json 已显式给 routeserver.image 则以该值为准")
    p.add_argument("--chip-model", choices=["a2", "a3", "a5"], default="a2",
                   help="目标资源池芯片型号: a2(910B)/a3(910C)/a5(950 系列 snt9e)。"
                        "默认 a2,走 A2/A3 已验证的请求体骨架;选 a5 时补充 A5 特殊字段"
                        "(workload_type=LWS/async_scheduling=true/advanced_config/"
                        "termination_grace/npu_reset_enable/cpu_affinity/codes/models/dumps/"
                        "unit 级 secret_type/探针 name/runtime_config 扩展字段/tags/log_configs,"
                        "secret_type 用 dew)。"
                        "group_count(unit_configs[].group_count 单元副本数)为通用必填字段,所有芯片均注入,不属 A5 特殊字段")
    p.add_argument("--pool-id", default="",
                   help="专属资源池 ID(metadata.name,如 pool-xxxx-...);公共资源池部署不传"
                        "(请求体不含 pool_id,规格用公共池预置 flavor)。骨架路径填充 group_configs[].pool_id")
    p.add_argument("--model-obs-path", default="",
                   help="模型权重 OBS 路径(如 obs://bucket/prefix/model/<模型名>);骨架路径生成 "
                        "group_configs[].model 挂载(host_cache=true 本地加速)")
    p.add_argument("--code-obs-path", default="",
                   help="部署产物 code 目录 OBS 路径(如 obs://bucket/prefix/code);骨架路径生成 "
                        "unit_configs[].files[] 挂载(host_cache=true 本地加速)")
    p.add_argument("--raw-json", default="",
                   help="完整请求体 JSON(从 API Explorer 生成后粘贴,最高优先级,覆盖骨架)")

    # show 专属参数
    p = sub.choices["show"]
    p.add_argument("--service-id", required=True, help="服务 ID")

    # scale 专属参数
    p = sub.choices["scale"]
    p.add_argument("--service-id", required=True, help="服务 ID")
    p.add_argument("--deployment-id", default="", help="部署 ID(新版 /deployments 路径)")
    p.add_argument("--replicas", type=int, required=True, help="调整后的副本数")
    p.add_argument("--scale-url", default="", help="扩缩容接口完整 URL(默认自动拼接,404 时用此覆盖)")

    return parser.parse_args()


def main():
    args = parse_args()
    # 校验 project-id 必须为 32 位 UUID 格式(非 Project Name/region name 格式)。
    # ModelArts API 路径段 {project_id} 必须是 UUID,用 Project Name(如 cn-north-7)
    # 占位会被平台报 400 "token should contains projectId"(实测 GET /v1/cn-north-7/workspaces
    # 报错,改用 UUID 返回 200)。
    if not re.fullmatch(r"[0-9a-fA-F]{32}", args.project_id):
        sys.exit(
            f"[错误] --project-id 必须是 32 位 UUID(如 00000000000000000000000000000000),"
            f"当前值 '{args.project_id}' 非 UUID 格式(可能是 Project Name/region name)。"
            f"用 'GET <IAM_DOMAIN>/v3/auth/projects'(带 X-Auth-Token 头)按 name 匹配 "
            f"PROJECT_NAME 取 id 为 Project ID(UUID)"
        )
    # 安全获取 token(环境变量/--token-file/交互式),并挂到 args 供各子命令使用
    args.token = load_token(args)
    dispatch = {
        "create": cmd_create,
        "list": cmd_list,
        "show": cmd_show,
        "scale": cmd_scale,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
