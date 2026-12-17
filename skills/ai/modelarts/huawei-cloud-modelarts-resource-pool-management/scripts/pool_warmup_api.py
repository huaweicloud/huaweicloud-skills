#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ModelArts 资源池 —— 模型预热(ckpt-warm-up-task) raw-REST 客户端（数据驱动）。

本 skill 主用 hcloud CLI。但下面两类接口 hcloud CLI 未暴露或不便表达，故仿照
huawei-cloud-modelarts-infer2-management 的实现方式，用通用 raw-REST 客户端直连：

  模型预热  ckpt-warm-up-task（hcloud 无该 Operation）—— POST/GET/PATCH/DELETE
  （镜像预热不走本客户端：hcloud CLI 已原生支持 `hcloud ModelArts PatchNodeConfig`，见 references/warm-up-api-schema.md）

全部接口由 scripts/warmup_catalog.json 描述，一个通用传输层覆盖，鉴权双通道：
  - aksk  ：环境有 HW_ACCESS_KEY/HW_SECRET_KEY(+HW_SECURITY_TOKEN) -> SDK-HMAC-SHA256 签名
  - bearer：环境有 IAM_TOKEN（或 --token-file）-> Authorization: Bearer <token>
  auto：有 AK/SK 用 aksk，否则 bearer。凭据只从环境变量读取，绝不打印/落盘。

典型用法：
  python3 pool_warmup_api.py list-ops
  python3 pool_warmup_api.py show-op create_ckpt_warm_up_task
  python3 pool_warmup_api.py --region cn-north-4 --project-id <PID> call list_ckpt_warm_up_tasks --pool-name <POOL>
  python3 pool_warmup_api.py --project-id <PID> call show_ckpt_warm_up_task --pool-name <POOL> --ckpt-warm-up-task-name <TASK>
  python3 pool_warmup_api.py --project-id <PID> call create_ckpt_warm_up_task --pool-name <POOL> --body-file body.json
  python3 pool_warmup_api.py --dryrun --project-id <PID> call create_ckpt_warm_up_task --pool-name <POOL> --body-json '{...}'
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(HERE, "warmup_catalog.json")
PATH_ALIASES = ["pool_name", "ckpt_warm_up_task_name"]


def load_catalog():
    with open(CATALOG_PATH, encoding="utf-8") as f:
        return json.load(f)


CATALOG = load_catalog()


# ----------------------------- 传输层 -----------------------------
class ApiClient:
    def __init__(self, endpoint, project_id, auth_mode="aksk", token="",
                 ak="", sk="", security_token="", verify=True, timeout=120, dryrun=False):
        self.endpoint = endpoint.rstrip("/")
        self.project_id = project_id
        self.auth_mode = auth_mode
        self.token = token or ""
        self.ak = ak or ""
        self.sk = sk or ""
        self.security_token = security_token or ""
        self.verify = verify
        self.timeout = timeout
        self.dryrun = dryrun

    # 依据 catalog 组装 path / query / headers / body（不含鉴权头）
    def _prepare(self, op, path_args, query, headers, body):
        if op not in CATALOG:
            sys.exit(f"[错误] 未知接口 '{op}'。用 `list-ops` 查看全部接口名。")
        spec = CATALOG[op]
        path = spec["path"].replace("{project_id}", str(self.project_id))
        for pv in spec["path_params"]:
            if pv not in path_args:
                sys.exit(f"[错误] 缺少路径参数 {pv}（用 --path {pv}=<值> 或对应别名）")
            path = path.replace("{" + pv + "}", str(path_args[pv]))

        q = {k: str(v) for k, v in (query or {}).items()}
        method = spec["method"]
        h = {"Content-Type": spec.get("content_type", "application/json")}
        for k in (spec.get("header_params") or []):
            if headers and k in headers:
                h[k] = headers[k]
        if headers:
            for k, v in headers.items():
                h.setdefault(k, v)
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
        _ak, _sk = self.ak, self.sk
        signed = Signer(BasicCredentials(_ak, _sk, self.project_id)).sign(req)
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
        from urllib.parse import urlencode
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        url = self.endpoint + path + (("?" + urlencode(q)) if q else "")
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        return self._do_request(method, url, h, data)


# ----------------------------- 命令层 -----------------------------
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
    """返回 (mode, token, ak, sk, security_token)。凭据仅来自环境变量/600 文件，绝不打印。"""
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
    return ApiClient(endpoint=endpoint, project_id=args.project_id,
                     auth_mode=(mode if mode != "auto" else "bearer"),
                     token=token, ak=ak, sk=sk, security_token=st,
                     verify=args.verify, timeout=args.timeout, dryrun=args.dryrun)


def cmd_list_ops(args, cat):
    by = {}
    for op, d in cat.items():
        by.setdefault(d["method"], []).append(op)
    for method in sorted(by):
        print(f"\n{method} ({len(by[method])})")
        for op in sorted(by[method]):
            print(f"  {op:40s} {cat[op]['path']}")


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


def build_parser():
    p = argparse.ArgumentParser(description="ModelArts 资源池模型预热(ckpt-warm-up-task)客户端（raw REST，数据驱动）")
    p.add_argument("--endpoint", help="缺省由 --region 推导为 https://modelarts.<region>.myhuaweicloud.com")
    p.add_argument("--region", help="区域，如 cn-north-4")
    p.add_argument("--project-id", help="项目 ID")
    p.add_argument("--token-file", help="IAM Token 文件（须 600），bearer 通道用")
    p.add_argument("--auth", choices=["auto", "bearer", "aksk"], default="auto",
                   help="鉴权：auto(有AK/SK用aksk否则bearer)/bearer/aksk")
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--verify", action="store_true", help="严格校验 TLS 证书（默认关闭）")
    p.add_argument("--dryrun", action="store_true", help="只打印将发出的请求，不联网")
    p.add_argument("--pretty", action="store_true", default=True)

    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list-ops", help="列出全部预热接口").set_defaults(func=cmd_list_ops, need_client=False)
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
