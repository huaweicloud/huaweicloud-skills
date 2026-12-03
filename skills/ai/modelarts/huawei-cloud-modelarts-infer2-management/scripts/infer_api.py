#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ModelArts V2 推理服务统一客户端（数据驱动）。

设计：全部 61 个 V2 接口由 scripts/api_catalog.json 描述（method/path/path_params/
query_params/header_params/body_type）。一个通用传输层 + 命令层覆盖全部接口。

鉴权双通道（--auth auto|bearer|aksk，默认 auto）：
  - aksk  ：环境有 HW_ACCESS_KEY/HW_SECRET_KEY(+HW_SECURITY_TOKEN) 时，用 SDK 的 Signer
            做 SDK-HMAC-SHA256 签名（DevSpace 自动注入，无需 IAM Token）。★本环境默认
  - bearer：环境有 IAM_TOKEN（或 --token-file）时，用 `Authorization: Bearer <token>`。
  auto：aksk 优先（有 AK/SK 就用），否则 bearer。

典型用法：
  python3 infer_api.py list-ops
  python3 infer_api.py show-op create_infer_service
  python3 infer_api.py --region cn-north-4 --project-id <PID> call list_infer_services --query limit=10
  python3 infer_api.py --project-id <PID> call show_infer_service --service-id <SID>
  python3 infer_api.py --project-id <PID> call update_infer_deployment_scale \
      --service-id <SID> --deployment-name <DN> --body-json '{"count":2}'
  python3 infer_api.py --project-id <PID> service-logs <SID> --limit 50
  python3 infer_api.py --dryrun --project-id <PID> call create_infer_service --body-file body.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(HERE, "api_catalog.json")

PATH_ALIASES = ["service_id", "deployment_id", "deployment_name", "version", "pool_name", "ckpt_warm_up_task_name",
                "key_id", "resource_id", "id"]


def load_catalog():
    with open(CATALOG_PATH, encoding="utf-8") as f:
        return json.load(f)


CATALOG = load_catalog()


# ───────────────────────────── 传输层 ─────────────────────────────
class ApiClient:
    def __init__(self, endpoint, project_id, auth_mode="aksk", token="",
                 ak="", sk="", security_token="", workspace_id="",
                 verify=True, timeout=120, dryrun=False):
        self.endpoint = endpoint.rstrip("/")
        self.project_id = project_id
        self.auth_mode = auth_mode
        self.token = token or ""
        self.ak = ak or ""
        self.sk = sk or ""
        self.security_token = security_token or ""
        self.workspace_id = workspace_id or ""
        self.verify = verify
        self.timeout = timeout
        self.dryrun = dryrun

    # 依据 catalog 组装 path / query / headers / body（不含鉴权头）
    def _prepare(self, op, path_args, query, headers, body):
        if op not in CATALOG:
            sys.exit(f"[错误] 未知接口 '{op}'。用 `list-ops` 查看全部 61 个接口名。")
        spec = CATALOG[op]
        path = spec["path"].replace("{project_id}", str(self.project_id))
        for pv in spec["path_params"]:
            if pv not in path_args:
                sys.exit(f"[错误] 缺少路径参数 {pv}（用 --path {pv}=<值>）")
            path = path.replace("{" + pv + "}", str(path_args[pv]))

        q = {k: str(v) for k, v in (query or {}).items()}
        method = spec["method"]
        if method == "GET" and self.workspace_id:
            q.setdefault("workspaceId", self.workspace_id)
            q.setdefault("workspace_id", self.workspace_id)

        h = {"Content-Type": spec.get("content_type", "application/json")}
        if method == "GET" and self.workspace_id:
            h["X-Workspace-Id"] = self.workspace_id
        for k in (spec.get("header_params") or []):
            if headers and k in headers:
                h[k] = headers[k]
        if headers:
            for k, v in headers.items():
                h.setdefault(k, v)

        if op in ("create_infer_service", "update_infer_service") and body is not None:
            if self.workspace_id and "workspace_id" not in body:
                print("[警告] 该接口要求 workspace_id 放在 body 顶层（非头/非 URL）；"
                      "当前 body 未包含，若失败请补 body.workspace_id。", file=sys.stderr)
        return method, path, q, h, body

    def _do_request(self, method, url, headers, data):
        import requests
        import urllib3
        urllib3.disable_warnings()
        print(f"[请求] {method} {url}", file=sys.stderr)
        try:
            resp = requests.request(method, url, headers=headers, data=data,
                                    timeout=self.timeout, verify=self.verify)
        except requests.exceptions.RequestException as e:
            sys.exit(f"[错误] 请求失败: {e}")
        print(f"[响应] HTTP {resp.status_code}", file=sys.stderr)
        if resp.status_code >= 300:
            sys.exit(f"[错误] HTTP {resp.status_code}: {resp.text[:800]}")
        if not resp.text:
            return {}
        try:
            return resp.json()
        except ValueError:
            return resp.text

    # AK/SK 签名（SDK-HMAC-SHA256），返回 (url, headers, body_bytes)
    def _aksk_sign(self, method, path, query, headers, body):
        from urllib.parse import urlparse
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkcore.signer.signer import Signer
        from huaweicloudsdkcore.sdk_request import SdkRequest
        u = urlparse(self.endpoint)
        h = dict(headers)
        h["Host"] = u.netloc
        if self.security_token:
            h["X-Security-Token"] = self.security_token
        body_str = json.dumps(body, ensure_ascii=False) if body is not None else None
        req = SdkRequest(method=method, schema=u.scheme, host=u.netloc, resource_path=path,
                         query_params=list(query.items()), header_params=h, body=body_str)
        signed = Signer(BasicCredentials(ak=self.ak, sk=self.sk, project_id=self.project_id)).sign(req)
        url = f"{u.scheme}://{u.netloc}{signed.uri}"
        return url, signed.header_params, signed.body

    def call(self, op, path_args=None, query=None, headers=None, body=None):
        method, path, q, h, body = self._prepare(op, path_args or {}, query, headers, body)

        if self.dryrun:
            from urllib.parse import urlencode
            url = self.endpoint + path + (("?" + urlencode(q)) if q else "")
            print(f"[dryrun] {method} {url}")
            print("[dryrun] headers: " + json.dumps(h, ensure_ascii=False))
            if body is not None:
                print("[dryrun] body: " + json.dumps(body, ensure_ascii=False))
            return {"dryrun": True, "method": method, "url": url}

        if self.auth_mode == "aksk":
            url, headers2, data = self._aksk_sign(method, path, q, h, body)
            return self._do_request(method, url, headers2, data)
        # bearer
        from urllib.parse import urlencode
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        url = self.endpoint + path + (("?" + urlencode(q)) if q else "")
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        return self._do_request(method, url, h, data)

    def raw_get(self, path, query, headers=None):
        """raw REST GET（补 SDK 缺的 /logs 等）。返回解析后的 JSON。"""
        query = query or {}
        if self.dryrun:
            from urllib.parse import urlencode
            url = self.endpoint + path + (("?" + urlencode(query)) if query else "")
            print(f"[dryrun] GET {url}")
            return {"dryrun": True, "url": url}
        if self.auth_mode == "aksk":
            h = {"Content-Type": "application/json"}
            if headers:
                h.update(headers)
            url, headers2, _ = self._aksk_sign("GET", path, query, h, None)
            return self._do_request("GET", url, headers2, None)
        from urllib.parse import urlencode
        h = {"Content-Type": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if headers:
            h.update(headers)
        url = self.endpoint + path + (("?" + urlencode(query)) if query else "")
        return self._do_request("GET", url, h, None)


# ───────────────────────────── 命令层 ─────────────────────────────
def _kv_list(pairs):
    d = {}
    for item in pairs or []:
        if "=" not in item:
            sys.exit(f"[错误] 参数需形如 key=value，收到: {item}")
        k, v = item.split("=", 1)
        d[k] = v
    return d


def _read_body(args):
    if args.body_file:
        with open(args.body_file, encoding="utf-8") as f:
            return json.load(f)
    if args.body_json:
        try:
            return json.loads(args.body_json)
        except json.JSONDecodeError as e:
            sys.exit(f"[错误] --body-json 不是合法 JSON: {e}")
    return None


def _emit(data, pretty):
    if isinstance(data, (dict, list)):
        print(json.dumps(data, ensure_ascii=False, indent=2 if pretty else None))
    else:
        print(data)


def resolve_auth(args):
    """返回 (mode, token, ak, sk, security_token)。"""
    mode = args.auth
    ak = os.environ.get("HW_ACCESS_KEY", "").strip()
    sk = os.environ.get("HW_SECRET_KEY", "").strip()
    st = os.environ.get("HW_SECURITY_TOKEN", "").strip()
    if mode == "auto":
        mode = "aksk" if (ak and sk) else "bearer"
    if mode == "aksk":
        if not (ak and sk):
            sys.exit("[错误] --auth aksk 需要 HW_ACCESS_KEY/HW_SECRET_KEY 环境变量")
        return mode, "", ak, sk, st
    # bearer
    from auth import load_token
    return mode, load_token(token_file=args.token_file), "", "", ""


def build_client(args):
    endpoint = args.endpoint
    if not endpoint:
        if not args.region:
            sys.exit("[错误] 需提供 --endpoint 或 --region")
        endpoint = f"https://modelarts.{args.region}.myhuaweicloud.com"
    if not args.project_id:
        sys.exit("[错误] 需要 --project-id")
    token = ""; ak = sk = st = ""
    if not args.dryrun:
        mode, token, ak, sk, st = resolve_auth(args)
    else:
        mode = args.auth
    return ApiClient(endpoint=endpoint, project_id=args.project_id, auth_mode=(mode if mode != "auto" else "bearer"),
                     token=token, ak=ak, sk=sk, security_token=st, workspace_id=args.workspace_id,
                     verify=args.verify, timeout=args.timeout, dryrun=args.dryrun)


def cmd_list_ops(args, cat):
    by = {}
    for op, d in cat.items():
        by.setdefault(d["method"], []).append(op)
    for method in sorted(by):
        print(f"\n{method} ({len(by[method])})")
        for op in sorted(by[method]):
            print(f"  {op:44s} {cat[op]['path']}")


def cmd_show_op(args, cat):
    if args.op not in cat:
        sys.exit(f"[错误] 未知接口 '{args.op}'")
    print(json.dumps(cat[args.op], ensure_ascii=False, indent=2))


def _path_from_aliases(args):
    p = dict(_kv_list(getattr(args, "path", [])))
    for alias in PATH_ALIASES:
        val = getattr(args, alias, None)
        if val is not None:
            p[alias] = val
    return p


def cmd_call(args, cat, client):
    data = client.call(args.op, path_args=_path_from_aliases(args),
                       query=_kv_list(args.query), headers=_kv_list(args.header),
                       body=_read_body(args))
    _emit(data, args.pretty)


def _region_of(client):
    try:
        host = client.endpoint.split("://", 1)[1].split("/", 1)[0]
        if host.startswith("modelarts."):
            return host.split(".")[1]
    except Exception:
        pass
    return None


def _find_lts_stream(client, sid):
    """从服务详情里定位其 LTS 日志组/流（type=STDOUT 且 status=ON）。"""
    d = client.call("show_infer_service", path_args={"service_id": sid})
    v = (d.get("version") or {})
    for lc in (v.get("log_configs") or []):
        if str(lc.get("status")).upper() == "ON" and lc.get("log_group_id") and lc.get("log_stream_id"):
            if lc.get("type") == "STDOUT":
                return lc["log_group_id"], lc["log_stream_id"]
    for lc in (v.get("log_configs") or []):
        if str(lc.get("status")).upper() == "ON" and lc.get("log_group_id") and lc.get("log_stream_id"):
            return lc["log_group_id"], lc["log_stream_id"]
    return None, None


def cmd_service_logs(args, cat, client):
    """服务运行日志 —— 通过 LTS 查询（纯 AK/SK，无需 Cookie）。
    前提：服务已开启 LTS 上报（update_infer_service: lts_strategy=AUTO_CREATE,
          log_configs type=STDOUT status=ON），系统会自动建日志流。
    依赖 KooCLI(hcloud) 的 LTS ListLogs。"""
    import time
    import subprocess
    gid, strm = args.log_group_id, args.log_stream_id
    if not (gid and strm):
        gid, strm = _find_lts_stream(client, args.service_id)
    if not (gid and strm):
        sys.exit("[错误] 未找到该服务的 LTS 日志流。请确认服务已开启 LTS 上报"
                 "（lts_strategy=AUTO_CREATE, log_configs {type:STDOUT,status:ON}），"
                 "或用 --log-group-id/--log-stream-id 显式指定。")
    region = args.region or _region_of(client)
    if not region:
        sys.exit("[错误] 需要 --region（LTS 查询需要区域）")
    end = int(time.time() * 1000)
    start = end - int(float(args.minutes) * 60000)
    cmd = ["hcloud", "LTS", "ListLogs", f"--cli-region={region}",
           f"--log_group_id={gid}", f"--log_stream_id={strm}",
           f"--start_time={start}", f"--end_time={end}",
           f"--limit={args.limit}", f"--is_desc={'false' if args.no_desc else 'true'}",
           "--cli-output=json"]
    if client.project_id:
        cmd.append(f"--cli-project-id={client.project_id}")
    if args.keyword:
        cmd.append(f"--keywords={args.keyword}")
    print(f"[LTS] {region} group={gid} stream={strm} 最近{args.minutes}分钟", file=sys.stderr)
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        sys.exit("[错误] 未找到 hcloud(KooCLI)，LTS 查询需要先安装并配置 hcloud。")
    if out.returncode != 0:
        sys.exit(f"[错误] LTS 查询失败: {(out.stderr or out.stdout)[:500]}")
    try:
        data = json.loads(out.stdout or "{}")
    except Exception:
        print((out.stdout or "")[:2000]); return
    logs = data.get("logs") or data.get("data") or []
    if not logs:
        print(f"(最近 {args.minutes} 分钟内该日志流无日志；服务可能未运行或 LTS 未开启)", file=sys.stderr)
        return
    for it in logs:
        line = it.get("content") if isinstance(it, dict) else it
        print(str(line).rstrip("\n"))


def cmd_service_events(args, cat, client):
    """服务事件（部署过程/失败原因），V2 可用的排障主接口。"""
    ev = client.call("list_infer_service_events",
                     path_args={"service_id": args.service_id}, query={"limit": str(args.limit)})
    _emit(ev, args.pretty)


def _alias(op):
    def run(args, cat, client):
        _emit(client.call(op, path_args=_path_from_aliases(args),
                          query=_kv_list(getattr(args, "query", [])), body=None), args.pretty)
    return run


def _alias_scale(args, cat, client):
    _emit(client.call("update_infer_deployment_scale",
                      path_args={"service_id": args.service_id, "deployment_name": args.deployment_name},
                      body={"count": args.count}), args.pretty)


def cmd_get_token(args, cat):
    """用账号名/用户名/密码换取 IAM Token，写入 600 权限文件（不打印明文）。"""
    from auth import get_iam_token
    iam_domain = args.iam_domain
    if not iam_domain:
        if not args.region:
            sys.exit("[错误] get-token 需要 --iam-domain 或 --region")
        iam_domain = f"https://iam.{args.region}.myhuaweicloud.com"
    pwd = os.environ.get("IAM_PASSWORD", "").strip()
    if not pwd:
        import getpass as _gp
        pwd = _gp.getpass("IAM 密码（不回显）: ").strip()
    if not pwd:
        sys.exit("[错误] 未提供密码：设置环境变量 IAM_PASSWORD 或交互输入")
    token = get_iam_token(args.domain_name, args.user_name, pwd,
                          args.project_name, iam_domain)
    out = os.path.expanduser(args.output)
    with open(out, "w", encoding="utf-8") as f:
        f.write(token)
    os.chmod(out, 0o600)
    print(f"[OK] IAM Token 已写入 {out}（长度 {len(token)}，权限 600）。")
    print(f"     用法: python3 infer_api.py --auth bearer --token-file {out} ...")
    print(f"     或:   export IAM_TOKEN=\"$(cat {out})\"")


def build_parser():
    p = argparse.ArgumentParser(description="ModelArts V2 推理服务统一客户端（61 接口，数据驱动）")
    p.add_argument("--endpoint", help="如 https://modelarts.cn-north-4.myhuaweicloud.com；缺省由 --region 推导")
    p.add_argument("--region", help="区域，如 cn-north-4")
    p.add_argument("--project-id", help="项目 ID")
    p.add_argument("--workspace-id", help="工作空间 ID；GET 自动加双查询参数+头，POST 需放 body 顶层")
    p.add_argument("--token-file", help="IAM Token 文件（须 600），bearer 通道用")
    p.add_argument("--auth", choices=["auto", "bearer", "aksk"], default="auto",
                   help="鉴权：auto(有AK/SK用aksk否则bearer)/bearer/aksk")
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--verify", action="store_true", help="严格校验 TLS 证书（默认关闭）")
    p.add_argument("--dryrun", action="store_true", help="只打印将发出的请求，不联网")
    p.add_argument("--pretty", action="store_true", default=True)

    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list-ops", help="列出全部 61 个接口").set_defaults(func=cmd_list_ops, need_client=False)
    sp = sub.add_parser("show-op", help="查看某接口定义"); sp.add_argument("op")
    sp.set_defaults(func=cmd_show_op, need_client=False)

    sp = sub.add_parser("call", help="通用调用任意接口")
    sp.add_argument("op")
    sp.add_argument("--path", action="append", default=[])
    sp.add_argument("--query", action="append", default=[])
    sp.add_argument("--header", action="append", default=[])
    sp.add_argument("--body-json"); sp.add_argument("--body-file")
    for alias in PATH_ALIASES:
        sp.add_argument("--" + alias.replace("_", "-"), dest=alias, default=None)
    sp.set_defaults(func=cmd_call, need_client=True)

    sp = sub.add_parser("service-logs", help="服务运行日志（LTS 查询；需服务已开 LTS 上报，无需 Cookie）")
    sp.add_argument("service_id")
    sp.add_argument("--log-group-id"); sp.add_argument("--log-stream-id")
    sp.add_argument("--minutes", type=float, default=15)
    sp.add_argument("--limit", type=int, default=100)
    sp.add_argument("--keyword")
    sp.add_argument("--no-desc", action="store_true", help="按时间正序（默认倒序）")
    sp.set_defaults(func=cmd_service_logs, need_client=True)

    sp = sub.add_parser("service-events", help="服务事件（部署/失败原因；排障主接口）")
    sp.add_argument("service_id"); sp.add_argument("--limit", type=int, default=50)
    sp.set_defaults(func=cmd_service_events, need_client=True)

    sp = sub.add_parser("list-services", help="= call list_infer_services")
    sp.add_argument("--query", action="append", default=[])
    sp.set_defaults(func=_alias("list_infer_services"), need_client=True)

    sp = sub.add_parser("show-service", help="= call show_infer_service")
    sp.add_argument("--service-id", dest="service_id", required=True)
    sp.set_defaults(func=_alias("show_infer_service"), need_client=True)

    sp = sub.add_parser("scale", help="= call update_infer_deployment_scale (PUT, body{count})")
    sp.add_argument("--service-id", dest="service_id", required=True)
    sp.add_argument("--deployment-name", dest="deployment_name", required=True)
    sp.add_argument("--count", type=int, required=True)
    sp.set_defaults(func=_alias_scale, need_client=True)

    sp = sub.add_parser("get-token", help="账号名/用户名/密码 → 换 IAM Token 并写入 600 文件（无 AK/SK 时用）")
    sp.add_argument("--domain-name", required=True, help="主账号名(domain.name)")
    sp.add_argument("--user-name", required=True, help="IAM 子用户名(user.name)")
    sp.add_argument("--project-name", required=True, help="project scope 的 project name")
    sp.add_argument("--iam-domain", help="如 https://iam.cn-north-4.myhuaweicloud.com；缺省由 --region 推导")
    sp.add_argument("--output", default="~/.iam_token", help="token 输出文件（默认 ~/.iam_token，自动 600）")
    sp.set_defaults(func=cmd_get_token, need_client=False)
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    cat = CATALOG
    if not getattr(args, "need_client", False):
        args.func(args, cat); return
    client = build_client(args)
    args.func(args, cat, client)


if __name__ == "__main__":
    main()
