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
  python3 infer_api.py --project-id <PID> service-log <SID> [--source auto|lts|ws]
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
        """raw REST GET（补 SDK 缺的接口）。返回解析后的 JSON。"""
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


def _lts_extra_flags(client, args):
    """LTS(hcloud) 通道的端点/证书附加参数。"""
    flags = []
    ep = (getattr(args, "lts_endpoint", "") or "").strip()
    if ep:
        flags.append(f"--cli-endpoint={ep}")
    if not client.verify:
        flags.append("--cli-skip-secure-verify=true")
    return flags


def _run_lts_logs(client, args, gid, strm):
    """执行 LTS 查询并打印运行日志（service-log 的 LTS 分支；需 KooCLI(hcloud)）。
    前提：服务已开启 LTS 上报（update_infer_service: lts_strategy=AUTO_CREATE, log_configs type=STDOUT status=ON）。"""
    import time
    import subprocess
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
    cmd.extend(_lts_extra_flags(client, args))
    if client.project_id:
        cmd.append(f"--cli-project-id={client.project_id}")
    if getattr(args, "keyword", None):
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


def _resolve_ws_targets(client, args):
    """V2 /log WebSocket 用的三级定位：instance_group(=部署 service_group_name) / instance_name / 真实 pod_name。
    复用 catalog 接口：list_infer_deployments -> list_infer_deployment_instances -> list_infer_deployment_pods。"""
    dep = None
    ig = getattr(args, "deployment_name", None)
    inst = getattr(args, "instance_name", None)
    pod = getattr(args, "pod_name", None)
    if not (ig and inst and pod):
        dps = client.call("list_infer_deployments", path_args={"service_id": args.service_id}, query={"limit": "50"})
        items = (dps.get("data") if isinstance(dps, dict) else dps) or []
        if not items:
            sys.exit("[错误] 未找到部署单元（deployments）；请确认服务存在部署。")
        dep = items[0]
    dep_id = (dep or {}).get("id") or ig
    instance_group = ig or (dep or {}).get("service_group_name") or (dep or {}).get("infer_name") or dep_id
    if not inst:
        ins = client.call("list_infer_deployment_instances",
                          path_args={"id": args.service_id, "name": dep_id}, query={"limit": "50"})
        lst = (ins.get("data") if isinstance(ins, dict) else ins) or []
        if not lst:
            sys.exit("[错误] 未找到实例（instances）。")
        inst = lst[0].get("instance_name") or lst[0].get("name")
    if not pod:
        ps = client.call("list_infer_deployment_pods",
                         path_args={"id": args.service_id, "deployment_name": dep_id, "name": inst},
                         query={"limit": "50"})
        pl = (ps.get("data") if isinstance(ps, dict) else ps) or []
        if not pl:
            sys.exit("[错误] 未找到 Pod；服务可能尚未调度出 Pod。")
        m = next((p for p in pl if str(p.get("pod_role_name")).lower() == "master"), None)
        sel = m or pl[0]
        pod = sel.get("pod_name") or sel.get("name")
    return instance_group, inst, pod


def _ws_handshake_headers(client, path, query):
    """生成 V2 /log WebSocket 握手鉴权头，复用 ApiClient 的 AK/SK 签名通道（SDK-HMAC-SHA256）。
    返回 (headers, uri)：aksk 时 uri 为已签名 path?query，bearer 时 uri 为 None。"""
    if client.auth_mode == "aksk":
        from urllib.parse import urlparse
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkcore.signer.signer import Signer
        from huaweicloudsdkcore.sdk_request import SdkRequest
        u = urlparse(client.endpoint)
        h = {"Host": u.netloc}
        if client.security_token:
            h["X-Security-Token"] = client.security_token
        req = SdkRequest(method="GET", schema=u.scheme, host=u.netloc, resource_path=path,
                         query_params=list(query.items()), header_params=h, body=None)
        signed = Signer(BasicCredentials(ak=client.ak, sk=client.sk, project_id=client.project_id)).sign(req)
        return dict(signed.header_params), signed.uri
    h = {}
    if client.token:
        h["Authorization"] = f"Bearer {client.token}"
    return h, None


def _run_ws_logs(client, args):
    """V2 /log（单数）WebSocket 拉取运行日志（AK/SK 握手；含部署中）。"""
    import json as _json
    try:
        import websocket  # websocket-client
    except ImportError:
        sys.exit("[错误] 需要 websocket-client（WebSocket 取日志）：pip install websocket-client")
    from urllib.parse import urlencode
    region = args.region or _region_of(client)
    if not region:
        sys.exit("[错误] 需要 --region（WebSocket 日志需要区域）")
    ig, inst, pod = _resolve_ws_targets(client, args)
    path = f"/v2/{client.project_id}/services/{args.service_id}/log"
    query = {"instance_group": ig, "instance_name": inst, "pod_name": pod,
             "follow": "true" if getattr(args, "follow", False) else "false",
             "tailLines": str(getattr(args, "tail_lines", 200))}
    headers, uri = _ws_handshake_headers(client, path, query)
    from urllib.parse import urlparse
    host = urlparse(client.endpoint).netloc or f"modelarts.{region}.myhuaweicloud.com"
    ws_url = f"wss://{host}{uri}" if uri else f"wss://{host}{path}?{urlencode(query)}"
    if client.dryrun:
        print(f"[dryrun] WSS {ws_url}")
        print("[dryrun] headers: " + _json.dumps({k: "***" for k in headers}, ensure_ascii=False))
        print(f"[dryrun] 定位: instance_group={ig} instance_name={inst} pod={pod}")
        return
    print(f"[WS] {region} service={args.service_id} pod={pod} follow={getattr(args, 'follow', False)}", file=sys.stderr)
    hdr = [f"{k}: {v}" for k, v in headers.items() if k.lower() != "host"]
    try:
        sslopt = None
        if not client.verify:
            import ssl
            sslopt = {"cert_reqs": ssl.CERT_NONE, "check_hostname": False}
        ws = websocket.create_connection(ws_url, header=hdr, timeout=args.timeout,
                                         suppress_origin=True, sslopt=sslopt)
    except websocket.WebSocketBadStatusException as e:
        sys.exit(f"[错误] WebSocket 握手失败：HTTP {getattr(e, 'status_code', '?')}（检查 pod_name/服务状态/权限）")
    except Exception as e:
        sys.exit(f"[错误] WebSocket 连接失败：{e}")
    try:
        while True:
            try:
                m = ws.recv()
            except Exception:
                break
            if m in (None, "", b"", "disconnect", b"disconnect"):
                break
            if isinstance(m, (bytes, bytearray)):
                m = m.decode("utf-8", "ignore")
            print(str(m).rstrip("\n"))
    except KeyboardInterrupt:
        pass
    finally:
        try:
            ws.close()
        except Exception:
            pass


def _resolve_ws_targets_soft(client, args):
    """同 _resolve_ws_targets，但资源未就绪时抛 RuntimeError（供持续跟随循环重试），不直接退出。"""
    ig = getattr(args, "deployment_name", None)
    inst = getattr(args, "instance_name", None)
    pod = getattr(args, "pod_name", None)
    dep = {}
    if not (ig and inst and pod):
        dps = client.call("list_infer_deployments", path_args={"service_id": args.service_id}, query={"limit": "50"})
        items = (dps.get("data") if isinstance(dps, dict) else dps) or []
        if not items:
            raise RuntimeError("部署单元(deployment)尚未创建")
        dep = items[0]
    dep_id = dep.get("id") or ig
    instance_group = ig or dep.get("service_group_name") or dep.get("infer_name") or dep_id
    if not inst:
        ins = client.call("list_infer_deployment_instances",
                          path_args={"id": args.service_id, "name": dep_id}, query={"limit": "50"})
        lst = (ins.get("data") if isinstance(ins, dict) else ins) or []
        if not lst:
            raise RuntimeError("实例(instance)尚未创建")
        inst = lst[0].get("instance_name") or lst[0].get("name")
    if not pod:
        ps = client.call("list_infer_deployment_pods",
                         path_args={"id": args.service_id, "deployment_name": dep_id, "name": inst},
                         query={"limit": "50"})
        pl = (ps.get("data") if isinstance(ps, dict) else ps) or []
        if not pl:
            raise RuntimeError("Pod 尚未创建/调度")
        m = next((p for p in pl if str(p.get("pod_role_name")).lower() == "master"), None)
        sel = m or pl[0]
        pod = sel.get("pod_name") or sel.get("name")
    return instance_group, inst, pod


def _open_ws_once(client, args):
    """解析 deployment/instance/pod 并建立一次已签名的 V2 /log WebSocket 连接。
    成功返回 (ws, pod)；资源未就绪/握手 400 时抛异常，由调用方决定重试。"""
    import websocket
    from urllib.parse import urlencode
    ig, inst, pod = _resolve_ws_targets_soft(client, args)
    path = f"/v2/{client.project_id}/services/{args.service_id}/log"
    query = {"instance_group": ig, "instance_name": inst, "pod_name": pod,
             "follow": "true" if getattr(args, "follow", False) else "false",
             "tailLines": str(getattr(args, "tail_lines", 200))}
    headers, uri = _ws_handshake_headers(client, path, query)
    region = args.region or _region_of(client)
    if not region:
        raise RuntimeError("需要 --region（WebSocket 日志需要区域）")
    from urllib.parse import urlparse
    host = urlparse(client.endpoint).netloc or f"modelarts.{region}.myhuaweicloud.com"
    ws_url = f"wss://{host}{uri}" if uri else f"wss://{host}{path}?{urlencode(query)}"
    hdr = [f"{k}: {v}" for k, v in headers.items() if k.lower() != "host"]
    sslopt = None
    if not client.verify:
        import ssl
        sslopt = {"cert_reqs": ssl.CERT_NONE, "check_hostname": False}
    ws = websocket.create_connection(ws_url, header=hdr, timeout=args.timeout,
                                     suppress_origin=True, sslopt=sslopt)
    return ws, pod


def _run_ws_follow(client, args):
    """持续跟随：pod 未就绪自动退避重试握手；连接断开自动重连并重新定位 pod（含 pod 变更）。
    等价于"等 pod 拉起→再读日志"+"断线续读"，可长时间挂着刷日志（Ctrl-C 退出）。"""
    import time
    try:
        import websocket
    except ImportError:
        sys.exit("[错误] 需要 websocket-client（WebSocket 取日志）：pip install websocket-client")
    if not (args.region or _region_of(client)):
        sys.exit("[错误] 需要 --region（WebSocket 日志需要区域）")
    interval = float(getattr(args, "retry_interval", 10) or 10)
    max_attempts = int(getattr(args, "max_attempts", 0) or 0)  # 0=无限
    print(f"[WS] 持续跟随 service={args.service_id}（就绪自动等待/断线自动重连，间隔 {interval}s，最大连续失败 {max_attempts or '∞'}）",
          file=sys.stderr)
    fail = 0
    try:
        while True:
            # ---- 等 pod 就绪并连接（未就绪/握手400/连接异常 → 退避重试）----
            try:
                ws, pod = _open_ws_once(client, args)
                fail = 0
                print(f"[WS] {time.strftime('%H:%M:%S')} 已连接 pod={pod}", file=sys.stderr)
            except websocket.WebSocketBadStatusException as e:
                fail += 1
                print(f"[WS] {time.strftime('%H:%M:%S')} 握手未就绪 HTTP {getattr(e, 'status_code', '?')}，重试 {fail}/{max_attempts or '∞'}…",
                      file=sys.stderr)
                if max_attempts and fail >= max_attempts:
                    sys.exit(f"[错误] 等待日志流就绪超过最大连续失败次数 {max_attempts}")
                time.sleep(interval)
                continue
            except Exception as e:
                fail += 1
                print(f"[WS] {time.strftime('%H:%M:%S')} 连接失败({e})，重试 {fail}/{max_attempts or '∞'}…", file=sys.stderr)
                if max_attempts and fail >= max_attempts:
                    sys.exit(f"[错误] 连接日志流失败超过最大连续失败次数 {max_attempts}")
                time.sleep(interval)
                continue
            # ---- 流式读取（follow=true）----
            try:
                while True:
                    try:
                        m = ws.recv()
                    except Exception:
                        break
                    if m in (None, "", b"", "disconnect", b"disconnect"):
                        break
                    if isinstance(m, (bytes, bytearray)):
                        m = m.decode("utf-8", "ignore")
                    print(str(m).rstrip("\n"), flush=True)
            except KeyboardInterrupt:
                print("\n[WS] 收到中断，停止跟随", file=sys.stderr)
                break
            finally:
                try:
                    ws.close()
                except Exception:
                    pass
            # ---- 断线重连（重连时会重新三级定位，跟随可能变化的 pod）----
            print(f"[WS] {time.strftime('%H:%M:%S')} 连接断开，{interval}s 后重连（将重新定位 pod）…", file=sys.stderr)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n[WS] 已停止跟随", file=sys.stderr)


def _run_lts_follow(client, args, gid, strm):
    """LTS 持续轮询：以递增时间窗（last_end→now）循环拉取增量日志并打印（Ctrl-C 退出）。"""
    import time
    import subprocess
    region = args.region or _region_of(client)
    if not region:
        sys.exit("[错误] 需要 --region（LTS 查询需要区域）")
    interval = float(getattr(args, "retry_interval", 10) or 10)
    # 起始回溯最近 --minutes 分钟；之后每次只拉取新增时间窗，避免重复
    last_end = int(time.time() * 1000) - int(float(args.minutes) * 60000)
    print(f"[LTS] 持续轮询 group={gid} stream={strm}（起始回溯 {args.minutes} 分钟，每 {interval}s 拉增量）",
          file=sys.stderr)
    try:
        while True:
            end = int(time.time() * 1000)
            cmd = ["hcloud", "LTS", "ListLogs", f"--cli-region={region}",
                   f"--log_group_id={gid}", f"--log_stream_id={strm}",
                   f"--start_time={last_end}", f"--end_time={end}",
                   f"--limit={args.limit}", "--is_desc=false", "--cli-output=json"]
            cmd.extend(_lts_extra_flags(client, args))
            if client.project_id:
                cmd.append(f"--cli-project-id={client.project_id}")
            if getattr(args, "keyword", None):
                cmd.append(f"--keywords={args.keyword}")
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            except FileNotFoundError:
                sys.exit("[错误] 未找到 hcloud(KooCLI)，LTS 查询需要先安装并配置 hcloud。")
            except KeyboardInterrupt:
                print("\n[LTS] 已停止跟随", file=sys.stderr)
                break
            if out.returncode != 0:
                print(f"[LTS] 查询失败: {(out.stderr or out.stdout)[:300]}，{interval}s 后重试", file=sys.stderr)
            else:
                try:
                    data = json.loads(out.stdout or "{}")
                except Exception:
                    data = {}
                logs = data.get("logs") or data.get("data") or []
                for it in logs:
                    line = it.get("content") if isinstance(it, dict) else it
                    print(str(line).rstrip("\n"), flush=True)
            last_end = end
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n[LTS] 已停止跟随", file=sys.stderr)


def _lts_probe(client, args, gid, strm, minutes=None):
    """探测某 LTS 日志流近期是否已有日志（用于 auto 兜底，避免选到尚未入库的空 LTS）。
    返回 True=有日志；False=空/查询失败/无 hcloud。"""
    import time
    import subprocess
    region = args.region or _region_of(client)
    if not region:
        return False
    window = float(minutes if minutes is not None else (getattr(args, "minutes", 15) or 15))
    end = int(time.time() * 1000)
    start = end - int(window * 60000)
    cmd = ["hcloud", "LTS", "ListLogs", f"--cli-region={region}",
           f"--log_group_id={gid}", f"--log_stream_id={strm}",
           f"--start_time={start}", f"--end_time={end}",
           "--limit=1", "--is_desc=true", "--cli-output=json"]
    cmd.extend(_lts_extra_flags(client, args))
    if client.project_id:
        cmd.append(f"--cli-project-id={client.project_id}")
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception:
        return False
    if out.returncode != 0:
        return False
    try:
        data = json.loads(out.stdout or "{}")
    except Exception:
        return False
    logs = data.get("logs") or data.get("data") or []
    return bool(logs)


def cmd_service_log(args, cat, client):
    """服务运行日志 —— 按服务是否开启 LTS 自动选后端。
    - 一次性（默认）：LTS 已开 → LTS 快照查询；未开 → V2 /log WebSocket 快照。
    - 持续（--follow --auto-retry）：pod 未就绪自动退避重试握手、断线自动重连并重新定位 pod；
      LTS 服务以递增时间窗循环拉增量。--source auto|lts|ws 可强制后端。"""
    source = getattr(args, "source", "auto")
    gid = strm = None
    if source in ("auto", "lts"):
        gid = getattr(args, "log_group_id", None)
        strm = getattr(args, "log_stream_id", None)
        if not (gid and strm):
            gid, strm = _find_lts_stream(client, args.service_id)

    follow_retry = bool(getattr(args, "follow", False)) and bool(getattr(args, "auto_retry", False))

    if follow_retry:
        if source == "lts":
            if not (gid and strm):
                sys.exit("[错误] 服务未开启 LTS 上报，无法用 LTS 取日志；请改用 --source ws 或 auto。")
            print("[route] service-log: --source lts → LTS 持续轮询", file=sys.stderr)
            _run_lts_follow(client, args, gid, strm)
            return
        if source == "ws":
            print("[route] service-log: --source ws → WS 持续跟随", file=sys.stderr)
            _run_ws_follow(client, args)
            return
        # auto：LTS 已开则先探测是否有入库日志，空（入库延迟/部署早期）自动回退 WS，避免"选到空 LTS 看起来没日志"
        if gid and strm:
            print("[route] service-log: 检测到 LTS → 探测是否有入库日志…", file=sys.stderr)
            if _lts_probe(client, args, gid, strm):
                print("[route] service-log: LTS 已有日志 → LTS 持续轮询", file=sys.stderr)
                _run_lts_follow(client, args, gid, strm)
            else:
                print("[route] service-log: LTS 暂无日志（可能入库延迟/部署早期）→ 回退 WS 持续跟随", file=sys.stderr)
                _run_ws_follow(client, args)
        else:
            print("[route] service-log: 未检测到 LTS → WS 持续跟随", file=sys.stderr)
            _run_ws_follow(client, args)
        return

    # ---- 一次性（保持原有行为）----
    if source == "lts":
        if not (gid and strm):
            sys.exit("[错误] 服务未开启 LTS 上报，无法用 LTS 取日志；请改用 --source ws（/log WebSocket）。")
        print("[route] service-log: --source lts → 走 LTS", file=sys.stderr)
        _run_lts_logs(client, args, gid, strm)
        return
    if source == "ws":
        print("[route] service-log: --source ws → 走 V2 /log WebSocket", file=sys.stderr)
        _run_ws_logs(client, args)
        return
    # auto
    if gid and strm:
        print("[route] service-log: 检测到 LTS 已开启 → 走 LTS", file=sys.stderr)
        _run_lts_logs(client, args, gid, strm)
    else:
        print("[route] service-log: 未检测到 LTS → 走 V2 /log WebSocket", file=sys.stderr)
        _run_ws_logs(client, args)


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
    p.add_argument("--lts-endpoint", help="LTS 端点（透传 hcloud --cli-endpoint）")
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

    sp = sub.add_parser("service-log", help="服务运行日志（LTS 已开启则走 LTS，否则 V2 /log WebSocket；--source 可强制）")
    sp.add_argument("service_id")
    sp.add_argument("--source", choices=["auto", "lts", "ws"], default="auto",
                    help="auto=按服务是否开启 LTS 自动选择；lts=强制 LTS；ws=强制 WebSocket")
    sp.add_argument("--log-group-id"); sp.add_argument("--log-stream-id")
    sp.add_argument("--minutes", type=float, default=15)
    sp.add_argument("--limit", type=int, default=100)
    sp.add_argument("--keyword")
    sp.add_argument("--no-desc", action="store_true", help="LTS：按时间正序（默认倒序）")
    sp.add_argument("--deployment-name", help="WebSocket：部署单元(instance_group)，缺省自动解析")
    sp.add_argument("--instance-name", help="WebSocket：实例名，缺省自动解析")
    sp.add_argument("--pod-name", help="WebSocket：真实 k8s pod 名，缺省用 pods 接口自动取")
    sp.add_argument("--follow", action="store_true", help="WebSocket：持续跟随（默认取快照）")
    sp.add_argument("--auto-retry", action="store_true",
                    help="持续模式：配合 --follow，pod 未就绪自动退避重试握手、断线自动重连并重新定位 pod；LTS 服务以递增时间窗轮询")
    sp.add_argument("--retry-interval", type=float, default=10,
                    help="持续模式的就绪/重连/轮询间隔秒数（默认 10）")
    sp.add_argument("--max-attempts", type=int, default=0,
                    help="持续模式等待就绪的最大连续失败次数（0=无限重试）")

    sp.add_argument("--tail-lines", type=int, default=200, help="WebSocket：尾部行数")
    sp.set_defaults(func=cmd_service_log, need_client=True)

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
