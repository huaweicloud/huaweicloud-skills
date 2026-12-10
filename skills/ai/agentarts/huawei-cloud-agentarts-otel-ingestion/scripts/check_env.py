r"""AgentArts SDK 探针接入环境变量完整性校验（输出脱敏）。

按变量组校验 AgentArts 可观测接入所需环境变量是否齐全，缺失时给出
清单；所有敏感值仅以掩码形式展示（首尾各 4 位），输出可安全外发。

用法：
    bash:       python check_env.py [--env-file /path/to/agentarts.env]
    powershell: python check_env.py [--env-file <env文件路径>]

无 --env-file 时读取进程环境变量；指定 env 文件时解析之并与进程环境
合并（文件值优先）。env 文件支持 KEY=VALUE 行、成对单双引号、空行、
UTF-8 BOM，忽略 # 注释行。

退出码：0 = PASS（必填项齐全）；1 = FAIL（缺失必填项）；2 = 用法错误。
"""

import argparse
import os
import sys

# ---- 变量组定义（内置）----

# 基础必填（6 项）
BASIC_REQUIRED = (
    "agent_domain_id",
    "agentarts_project_id",
    "agent_resource_id",
    "resource_type",
    "agentarts_agentops_otel_agent_apm_enable",
    "agentarts_agentops_otel_agent_aom_enable",
)

# APM 组：Trace 上报（apm_enable=true 时必填，2 项）
APM_REQUIRED = (
    "agentarts_agentops_apm_token",
    "agentarts_agentops_apm_exporter_endpoint",
)

# AOM 组：Metric 上报（aom_enable=true 时必填，3 项）
AOM_REQUIRED = (
    "agentarts_agentops_aom_access_code",
    "agentarts_agentops_aom_exporter_endpoint",
    "agentarts_agentops_aom_prometheus_id",
)

# 可选已知项（仅提示存在与否，不参与失败判定）
OPTIONAL_KNOWN = (
    "agentarts_agent_name",
    "resource_version",
    "agent_name",
    "OTEL_EXPORTER_OTLP_PROTOCOL",
    "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
    "AGENTARTS_AGENTOPS_USER_ID",
)

ENV_APM_ENABLE = "agentarts_agentops_otel_agent_apm_enable"
ENV_AOM_ENABLE = "agentarts_agentops_otel_agent_aom_enable"


def parse_env_file(path):
    """解析 env 文件：KEY=VALUE 行，容忍成对引号/空行/BOM，忽略 # 注释。"""
    values = {}
    # utf-8-sig 编码读取，自动剥离 UTF-8 BOM
    with open(path, encoding="utf-8-sig") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            # 剥离成对的单/双引号
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key:
                values[key] = value
    return values


def is_plaintext_key(key):
    """开关类变量（*_enable、OTEL_*）明文展示，其余一律掩码。"""
    return key.endswith("_enable") or key.startswith("OTEL_")


def mask(value):
    """脱敏：长度 <=8 显示 ****；否则前 4 位 + ... + 后 4 位。"""
    if len(value) <= 8:
        return "****"
    return value[:4] + "..." + value[-4:]


def render(lookup, keys):
    """逐项输出 [OK]/[MISSING] 行，返回缺失变量列表。"""
    missing = []
    for key in keys:
        value = lookup(key).strip()
        if not value:
            print(f"[MISSING] {key}")
            missing.append(key)
        else:
            shown = value if is_plaintext_key(key) else mask(value)
            print(f"[OK] {key} = {shown}")
    return missing


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="AgentArts SDK 探针接入环境变量完整性校验（脱敏输出）"
    )
    parser.add_argument(
        "--env-file",
        metavar="PATH",
        default=None,
        help="env 文件路径（KEY=VALUE），文件值优先于进程环境",
    )
    # 用法错误由 argparse 处理，退出码 2
    args = parser.parse_args(argv)

    # 说明：Windows 进程环境键名会被大写归一化，逐键取值（大小写不敏感）
    # 比整体拷贝更稳妥；此处直接按键取值。
    file_values = {}
    if args.env_file:
        if not os.path.isfile(args.env_file):
            parser.error(f"env 文件不存在: {args.env_file}")
        try:
            file_values = parse_env_file(args.env_file)
        except OSError as exc:
            parser.error(f"env 文件读取失败: {exc}")

    def lookup(key):
        # 文件值优先，其次进程环境
        if key in file_values:
            return file_values[key]
        return os.environ.get(key, "")

    missing = []

    print("===== 基础必填（6 项）=====")
    missing += render(lookup, BASIC_REQUIRED)

    print("===== APM 组（Trace 上报，2 项）=====")
    if lookup(ENV_APM_ENABLE).strip().lower() == "true":
        missing += render(lookup, APM_REQUIRED)
    else:
        print("SKIP (apm disabled)")

    print("===== AOM 组（Metric 上报，3 项）=====")
    if lookup(ENV_AOM_ENABLE).strip().lower() == "true":
        missing += render(lookup, AOM_REQUIRED)
    else:
        print("SKIP (aom disabled)")

    print("===== 可选项（不参与失败判定）=====")
    for key in OPTIONAL_KNOWN:
        value = lookup(key).strip()
        if not value:
            print(f"[MISSING] {key}")
            continue
        shown = value if is_plaintext_key(key) else mask(value)
        print(f"[OK] {key} = {shown}")
        if key == "OTEL_EXPORTER_OTLP_PROTOCOL" and value.lower() != "grpc":
            print(
                f"[WARN] {key} 必须为 grpc，apm-access 网关仅开放 gRPC 通道"
                f"（当前值: {value}）"
            )

    print("===== 汇总 =====")
    if missing:
        for key in missing:
            print(f"- 缺失: {key}")
        print(f"RESULT: FAIL (missing {len(missing)} required variables)")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
