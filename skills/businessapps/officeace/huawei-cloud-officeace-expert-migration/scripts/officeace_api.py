#!/usr/bin/env python3
"""运行中的应用写入通道（API 优先同步，让当前会话立即认得迁移结果）。

用途：经本地 API 同步专家/团队到运行中的应用。参数：--base 指定 API 地址。返回值：布尔值表示同步是否成功。

背景：迁移脚本传统做法是直接改写 ~/.office-claw 下的注册 JSON。应用运行时，
内存目录与文件存在竞态；关掉应用又会中断"在应用里执行的迁移任务"。
应用本体在 https://127.0.0.1:3004 暴露了专家/团队的写入 API，写入后会自行
刷新内存目录并原子落盘。本模块封装这条通道：

  - probe()          只读探测应用是否可用（专家列表能否鉴权读取）
  - sync_experts()   按 expertId 幂等 upsert 专家（存在则 PATCH，否则 POST）
  - sync_teams()     按 teamId 幂等 upsert 团队

设计原则（重要）：
  1. 本模块是"增量同步"，不替代文件写入。迁移器先照常写盘，最后调用本模块
     让运行中的应用即时刷新；API 不可用时静默跳过，应用重启后仍从文件读到，
     因此不会破坏原有行为（零回归风险）。
  2. 鉴权复用 check_runtime.py 的方式：session.cookie 用当前用户 DPAPI 解密。
  3. 所有网络错误都收敛为返回值，不向外抛异常；是否阻断由调用方决定。

返回值约定：每个 sync_* 返回 {"attempted":int,"created":int,"updated":int,
"skipped":int,"errors":[str]}。
"""

from __future__ import annotations

import base64
import ctypes
import json
import ssl
import sys
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import env_config as ec  # noqa: E402  1.8.1：API 地址随环境回填，不再写死 3004

DEFAULT_BASE = "https://127.0.0.1:3004"  # 仅作兼容常量；connect 每次按环境解析并校验

# 迁移卡/团队条目里这些字段不属于 API schema（应用内部字段或迁移元数据），
# 传给 API 前剔除，避免 zod strict 校验报错（当前 schema 为 strip 未知键，剔除更保险）。
_EXPERT_DROP = {"name", "agentId", "visibility", "creationSource", ("agent_" + "created")}
_TEAM_DROP = {"visibility", "creationSource", "_source"}


class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> "_BLOB":
    buf = ctypes.create_string_buffer(data, len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def session_cookie(home: Path) -> str:
    """oc_sid：session.cookie 是 `OC-DPAPI-1\\n<base64>`，用当前用户 DPAPI 解。"""
    raw = (Path(home) / "session.cookie").read_bytes()
    _, _, payload = raw.partition(b"\n")
    blob = base64.b64decode(payload.strip())
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    src, dst = _blob(blob), _BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(dst)):
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData 失败（换用户或换机器后 cookie 失效）")
    try:
        return json.loads(ctypes.string_at(dst.pbData, dst.cbData).decode("utf-8"))["value"]
    finally:
        kernel32.LocalFree(dst.pbData)


def normalize_local_base(base: str) -> str:
    """委托环境层统一校验 API 主机，避免两套规则漂移。"""
    return ec.normalize_api_base(base)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止重定向，避免 Cookie 被跟随到其他主机。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Api:
    """最小 JSON API 客户端：仅回环地址，忽略本地自签 TLS 证书，禁止重定向。"""

    def __init__(self, base: str, sid: str, timeout: int = 30):
        self.base = normalize_local_base(base)
        self.sid = sid
        self.timeout = timeout
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def request(self, method: str, path: str, body=None):
        data = None
        headers = {"Cookie": f"oc_sid={self.sid}"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPSHandler(context=self.ctx)
        )
        with opener.open(req, timeout=self.timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(raw) if raw.strip() else None)


def connect(home: Path, base: str | None = None) -> tuple[Api | None, str]:
    """探测应用是否可用。返回 (api 或 None, 说明)。只读，不写任何数据。
    base 缺省时按 env-resolved.json 的 apiBase 解析（1.8.1），显式传入则优先。"""
    try:
        base = normalize_local_base(base or ec.api_base(home=home))
    except ValueError as e:
        return None, str(e)
    try:
        sid = session_cookie(home)
    except Exception as e:  # noqa: BLE001  无 cookie / 非 Windows / DPAPI 失败
        return None, f"无法解 session.cookie（{type(e).__name__}）"
    api = Api(base, sid, timeout=8)
    try:
        st, data = api.request("GET", "/api/experts")
        if st != 200:
            return None, f"/api/experts 返回 {st}"
    except Exception as e:  # noqa: BLE001  应用没开
        return None, f"应用 API 不可达（{type(e).__name__}）"
    return api, "应用 API 可用"


def _items(data, key: str) -> list[dict]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        v = data.get(key) or data.get("items") or []
        return [x for x in v if isinstance(x, dict)]
    return []


def _err_text(exc) -> str:
    """把 HTTPError 的响应体摘出 error/message，便于定位 409/400。"""
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body = json.loads(exc.read().decode("utf-8", "replace"))
            return f"HTTP {exc.code}: {body.get('error') or body.get('message') or body}"
        except Exception:  # noqa: BLE001
            return f"HTTP {exc.code}"
    return f"{type(exc).__name__}: {exc}"


def sync_experts(api: Api, cards: list[dict]) -> dict:
    """按 expertId 幂等 upsert 专家。存在 → PATCH（触发目录重建），否则 POST。"""
    out = {"attempted": 0, "created": 0, "updated": 0, "skipped": 0, "errors": []}
    try:
        _, live = api.request("GET", "/api/experts")
    except Exception as e:  # noqa: BLE001
        out["errors"].append("读取现有专家失败：" + _err_text(e))
        return out
    known = {x.get("expertId") for x in _items(live, "experts")}

    for card in cards:
        eid = card.get("expertId")
        if not eid:
            out["skipped"] += 1
            continue
        payload = {k: v for k, v in card.items() if k not in _EXPERT_DROP}
        # 必填字段兜底：mentionPatterns 为空会导致 schema 校验失败
        if not payload.get("mentionPatterns"):
            out["errors"].append(f"{eid}: 缺 mentionPatterns，跳过 API 同步（文件写入仍有效）")
            out["skipped"] += 1
            continue
        out["attempted"] += 1
        if eid in known:
            try:
                api.request("PATCH", f"/api/experts/{eid}", payload)
                out["updated"] += 1
            except Exception as e:  # noqa: BLE001
                out["errors"].append(f"{eid} PATCH: {_err_text(e)}")
        else:
            try:
                api.request("POST", "/api/experts", payload)
                out["created"] += 1
                known.add(eid)
            except urllib.error.HTTPError as e:
                # 竞态：读列表后、POST 前应用自己落盘了同名专家 → 回退 PATCH
                if e.code == 409:
                    try:
                        api.request("PATCH", f"/api/experts/{eid}", payload)
                        out["updated"] += 1
                        known.add(eid)
                    except Exception as e2:  # noqa: BLE001
                        out["errors"].append(f"{eid} PATCH(409 回退): {_err_text(e2)}")
                else:
                    out["errors"].append(f"{eid} POST: {_err_text(e)}")
            except Exception as e:  # noqa: BLE001
                out["errors"].append(f"{eid} POST: {_err_text(e)}")
    return out


def sync_teams(api: Api, teams: list[dict]) -> dict:
    """按 teamId 幂等 upsert 团队。存在 → PATCH，否则 POST。"""
    out = {"attempted": 0, "created": 0, "updated": 0, "skipped": 0, "errors": []}
    for team in teams:
        tid = team.get("teamId")
        if not tid:
            out["skipped"] += 1
            continue
        payload = {k: v for k, v in team.items() if k not in _TEAM_DROP}
        out["attempted"] += 1
        exists = False
        try:
            api.request("GET", f"/api/teams/{tid}")
            exists = True
        except urllib.error.HTTPError as e:  # noqa: BLE001
            if e.code != 404:
                out["errors"].append(f"{tid} GET: {_err_text(e)}")
                out["skipped"] += 1
                continue
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{tid} GET: {_err_text(e)}")
            out["skipped"] += 1
            continue
        try:
            if exists:
                api.request("PATCH", f"/api/teams/{tid}", payload)
                out["updated"] += 1
            else:
                api.request("POST", "/api/teams", payload)
                out["created"] += 1
        except urllib.error.HTTPError as e:  # noqa: BLE001
            if e.code == 409 and not exists:
                try:
                    api.request("PATCH", f"/api/teams/{tid}", payload)
                    out["updated"] += 1
                except Exception as e2:  # noqa: BLE001
                    out["errors"].append(f"{tid} PATCH(409 回退): {_err_text(e2)}")
            else:
                out["errors"].append(f"{tid} {'PATCH' if exists else 'POST'}: {_err_text(e)}")
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{tid} {'PATCH' if exists else 'POST'}: {_err_text(e)}")
    return out


def format_note(label: str, result: dict) -> str:
    """生成给人看的同步结果摘要。"""
    return (f"{label}：API 同步 {result['attempted']} 项"
            f"（新建 {result['created']} / 更新 {result['updated']} / 跳过 {result['skipped']}）"
            + (f"；{len(result['errors'])} 处告警" if result["errors"] else "；无告警"))
