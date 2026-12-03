#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""鉴权模块：为 ModelArts V2 推理接口提供 IAM Token（X-Auth-Token / Bearer）。

安全规范（与 huawei-cloud-modelarts-vllm-ascend-model-deploy 一致）：
  - IAM Token 严禁经命令行明文传参（ps /proc/<pid>/cmdline、shell history 会泄漏）。
  - 取 token 优先级：环境变量 IAM_TOKEN  >  --token-file <文件>(须 600)  >  交互式 getpass。
  - 任何场景都不打印 token 明文。

用法（被 infer_api.py 调用）：
    from auth import load_token
    token = load_token(token_file=args.token_file)
可选：账号密码换 token（不推荐把密码落盘；仅供无 DevSpace AK/SK 时临时用）
    from auth import get_iam_token
    token = get_iam_token(domain_name, user_name, password, project_name, iam_domain)
"""
import os
import sys
import stat

try:
    import getpass
except ImportError:  # pragma: no cover
    getpass = None


def load_token(token_file=None):
    """按安全优先级获取 IAM Token。返回非空字符串，失败则 sys.exit。"""
    token = os.environ.get("IAM_TOKEN", "").strip()
    if token:
        return token

    if token_file:
        try:
            mode = stat.S_IMODE(os.stat(token_file).st_mode)
        except OSError as e:
            sys.exit(f"[错误] 无法读取 token 文件 {token_file}: {e}")
        # 组/其他用户可读即拒绝（提示收紧到 600）
        if mode & (stat.S_IRGRP | stat.S_IROTH):
            sys.exit(f"[错误] token 文件 {token_file} 权限过宽(0o{mode:o})，其他用户可读。"
                     f"请执行: chmod 600 {token_file}")
        try:
            with open(token_file, encoding="utf-8") as f:
                token = f.read().strip()
        except OSError as e:
            sys.exit(f"[错误] 无法读取 token 文件 {token_file}: {e}")
        if not token:
            sys.exit(f"[错误] token 文件 {token_file} 内容为空")
        return token

    if getpass is None:
        sys.exit("[错误] 未提供 token：请设置环境变量 IAM_TOKEN 或 --token-file")
    try:
        token = getpass.getpass("IAM Token（输入不回显）: ").strip()
    except (EOFError, KeyboardInterrupt):
        sys.exit("\n[错误] 未提供 token")
    if not token:
        sys.exit("[错误] 未提供 token：请设置环境变量 IAM_TOKEN 或 --token-file")
    return token


def get_iam_token(domain_name, user_name, password, project_name, iam_domain,
                  verify=False, timeout=30, show=False):
    """用「主账号名 + IAM 子用户名 + 密码」换取 IAM Token（project scope）。

    强制点：
      - 必须 project scope（domain scope 会 400 ModelArts.6400 getProject() is null）；
      - project_name 必须是该 region 对应的真实 project 名（如 region cn-southwest-301.beta
        → project_name 常为 cn-southwest-301，去掉环境后缀）；
      - 用 Python requests 提交 JSON body（禁止 curl -d 拼字符串）；
      - 用正则从响应头完整取 X-Subject-Token（禁 shell 管道，长 token 会丢字符）。
    凭据收集顺序：主账号名(domain.name) → 子用户名(user.name) → 密码(password)。

    返回 token 字符串；失败 sys.exit。绝不打印 password / token（除 show=True 时打印长度）。
    """
    try:
        import requests
        import urllib3
        urllib3.disable_warnings()
    except ImportError:
        sys.exit("[错误] 缺少 requests，执行: pip install requests")

    url = f"{iam_domain.rstrip('/')}/v3/auth/tokens"
    payload = {
        "auth": {
            "identity": {
                "methods": ["password"],
                "password": {
                    "user": {
                        "name": user_name,
                        "password": password,
                        "domain": {"name": domain_name},
                    }
                },
            },
            "scope": {"project": {"name": project_name}},
        }
    }
    try:
        resp = requests.post(url, json=payload, verify=verify, timeout=timeout)
    except requests.exceptions.RequestException as e:
        sys.exit(f"[错误] IAM 请求失败: {e}")
    token = resp.headers.get("X-Subject-Token", "")
    if resp.status_code >= 300 or not token:
        sys.exit(f"[错误] 获取 IAM Token 失败: HTTP {resp.status_code}: {resp.text[:300]}")
    if show:
        print(f"[OK] 获取 IAM Token 成功（长度 {len(token)}），请通过环境变量 IAM_TOKEN 传入后续命令。")
    return token


if __name__ == "__main__":
    # 可直接运行做冒烟：仅验证三路取 token 逻辑（不打印 token）
    t = load_token(token_file=(sys.argv[1] if len(sys.argv) > 1 else None))
    print(f"token acquired, length={len(t)}")
